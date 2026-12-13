#!/usr/bin/env python3
"""Snowflake unused-procedure detection — Mapper W3 (2026-W50).

Compares a procedure inventory with W1 dependency edges and separates:

    observed       the procedure acted in the supplied window, or appeared
                   as the nested procedure another actor read
    candidate      the procedure is in inventory, but the supplied edges
                   contain no observed execution evidence for it
    dropped        W1 meta records a DROP for it in the window
    ambiguous      inventory has more than one entry for the name, while
                   W1 edges identify procedures by name only

This wording is deliberate. W1 does not emit a caller edge for a top-level
CALL row: the CALL defines the actor, and its inner statements emit the
procedure's read/write edges. So these inputs cannot prove who called a
procedure, and absence from one window cannot prove a procedure is safe
to delete. Every result therefore carries deletion_verdict="not_proven".

Inputs:
  --edges      W1 JSON: {"meta": {...}, "edges": [...]}
  --inventory  a JSON list, {"inventory": [...]}, or a W1 fixture object
               containing "inventory". Entries use W1's objectName /
               objectDomain fields; argument_signature is optional.

Stdlib only. No credentials, no network, deterministic output.
"""

import argparse
import json
import sys
from collections import defaultdict

EDGE_FIELDS = ("source", "source_domain", "target", "target_domain",
               "relation")
RELATIONS = {"reads", "writes"}


def norm_domain(domain):
    d = str(domain or "").strip()
    return d[:1].upper() + d[1:].lower() if d else "Unknown"


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def load_edges(path):
    data = load_json(path)
    if isinstance(data, dict):
        edges, meta = data.get("edges"), data.get("meta") or {}
    else:
        edges, meta = data, {}
    if not isinstance(edges, list):
        raise ValueError("edges input must be a list or an object with an edges list")
    for i, edge in enumerate(edges):
        if not isinstance(edge, dict):
            raise ValueError(f"edge {i} is not an object")
        missing = [f for f in EDGE_FIELDS if not edge.get(f)]
        if missing:
            raise ValueError(f"edge {i} is missing {', '.join(missing)}")
        if edge["relation"] not in RELATIONS:
            raise ValueError(f"edge {i} has unknown relation {edge['relation']!r}")
        edge = dict(edge)
        edge["source_domain"] = norm_domain(edge["source_domain"])
        edge["target_domain"] = norm_domain(edge["target_domain"])
        edges[i] = edge
    return edges, meta


def load_inventory(path):
    data = load_json(path)
    entries = data.get("inventory") if isinstance(data, dict) else data
    if not isinstance(entries, list):
        raise ValueError("inventory input must be a list or contain an inventory list")
    procedures = defaultdict(list)
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ValueError(f"inventory entry {i} is not an object")
        name = entry.get("objectName") or entry.get("object_name") or entry.get("name")
        domain = norm_domain(entry.get("objectDomain") or
                             entry.get("object_domain") or entry.get("domain"))
        if not name:
            raise ValueError(f"inventory entry {i} has no object name")
        if domain == "Procedure":
            procedures[name].append(entry.get("argument_signature"))
    return procedures


def edge_evidence(edges):
    """Name-level procedure evidence, plus W2-style output consumption."""
    actor = defaultdict(list)
    nested = defaultdict(list)
    outgoing = defaultdict(list)
    incoming = defaultdict(list)
    for edge in edges:
        source = (edge["source"], edge["source_domain"])
        target = (edge["target"], edge["target_domain"])
        outgoing[source].append(edge)
        incoming[target].append(edge)
        if edge["source_domain"] == "Procedure":
            actor[edge["source"]].append(edge)
        if edge["target_domain"] == "Procedure":
            nested[edge["target"]].append(edge)
    return actor, nested, outgoing, incoming


def consumed(node, outgoing, incoming):
    """W2 dead-end rule: an output is consumed if it feeds another edge
    or anything reads it. One ad-hoc reader is still a consumer."""
    return bool(outgoing.get(node)) or any(
        e["relation"] == "reads" for e in incoming.get(node, []))


def procedure_record(name, signatures, actor_edges, nested_edges,
                     outgoing, incoming, dropped):
    evidence = actor_edges + nested_edges
    writes = sorted({(e["target"], e["target_domain"])
                     for e in actor_edges if e["relation"] == "writes"})
    reads = sorted({(e["target"], e["target_domain"])
                    for e in actor_edges if e["relation"] == "reads"})
    reasons = []
    if name in dropped:
        status = "dropped_in_window"
        reasons.append("W1 meta records a DROP for this procedure")
    elif len(signatures) > 1:
        status = "ambiguous_name"
        reasons.append("inventory has multiple entries for this name; "
                       "W1 edges do not identify an argument signature")
    elif evidence:
        status = "observed"
        if actor_edges:
            reasons.append("procedure is the actor on supplied read/write edges")
        if nested_edges:
            reasons.append("procedure appears as a nested procedure target")
    else:
        status = "candidate_no_observed_execution"
        reasons.append("in inventory, with no actor or nested-procedure "
                       "evidence in the supplied edges")
    times = [e[k] for e in evidence for k in ("first_seen", "last_seen")
             if e.get(k)]
    return {
        "procedure": name,
        "status": status,
        "deletion_verdict": "not_proven",
        "reasons": reasons,
        "inventory_entries": len(signatures),
        "argument_signatures": sorted(s for s in signatures if s),
        "actor_edge_count": len(actor_edges),
        "nested_edge_count": len(nested_edges),
        "query_ids": sorted({q for e in evidence
                             for q in e.get("query_ids") or []}),
        "first_seen": min(times) if times else None,
        "last_seen": max(times) if times else None,
        "reads": [list(n) for n in reads],
        "writes": [list(n) for n in writes],
        "unconsumed_outputs": [list(n) for n in writes
                               if not consumed(n, outgoing, incoming)],
    }


def detect(edges, meta, inventory):
    actor, nested, outgoing, incoming = edge_evidence(edges)
    dropped = {d.get("object") for d in meta.get("ddl_operations") or []
               if (d.get("operation") or "").upper() == "DROP"
               and norm_domain(d.get("object_domain")) == "Procedure"}
    records = [procedure_record(name, inventory[name], actor.get(name, []),
                                nested.get(name, []), outgoing, incoming,
                                dropped)
               for name in sorted(inventory)]
    observed_names = set(actor) | set(nested)
    orphans = []
    for name in sorted(observed_names - set(inventory)):
        rec = procedure_record(name, [], actor.get(name, []),
                               nested.get(name, []), outgoing, incoming, set())
        rec["status"] = "observed_not_in_inventory"
        rec["reasons"] = ["observed in supplied edges but absent from inventory"]
        orphans.append(rec)
    counts = defaultdict(int)
    for rec in records:
        counts[rec["status"]] += 1
    return {
        "meta": {
            "edges": len(edges),
            "inventory_procedure_entries": sum(len(v) for v in inventory.values()),
            "inventory_procedure_names": len(inventory),
            "window": meta.get("fixture_window") or meta.get("window_covered"),
            "claim": "absence of observed execution evidence in supplied "
                     "edges; never proof that deletion is safe",
        },
        "summary": {
            "observed": counts["observed"],
            "candidates": counts["candidate_no_observed_execution"],
            "dropped_in_window": counts["dropped_in_window"],
            "ambiguous_names": counts["ambiguous_name"],
            "observed_not_in_inventory": len(orphans),
        },
        "procedures": records,
        "observed_not_in_inventory": orphans,
    }


def print_summary(result):
    s = result["summary"]
    print(f"inventory procedure names: "
          f"{result['meta']['inventory_procedure_names']}")
    print(f"observed: {s['observed']}")
    print(f"candidates (no observed execution): {s['candidates']}")
    for rec in result["procedures"]:
        if rec["status"] == "candidate_no_observed_execution":
            print(f"  candidate: {rec['procedure']} — deletion not proven")
    print(f"dropped in window: {s['dropped_in_window']}")
    print(f"ambiguous names: {s['ambiguous_names']}")
    print(f"observed not in inventory: {s['observed_not_in_inventory']}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--edges", required=True, help="W1 edges JSON")
    ap.add_argument("--inventory", required=True,
                    help="inventory JSON in W1 objectName/objectDomain shape")
    ap.add_argument("--out", default=None, help="write result JSON here")
    args = ap.parse_args(argv)
    try:
        edges, meta = load_edges(args.edges)
        inventory = load_inventory(args.inventory)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    result = detect(edges, meta, inventory)
    print_summary(result)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, sort_keys=True)
            f.write("\n")
        print(f"\nresult JSON written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
