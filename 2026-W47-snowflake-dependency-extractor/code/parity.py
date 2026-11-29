#!/usr/bin/env python3
"""Parity check for Mapper W1 — proves the extraction is complete.

Four checks, all must pass for W1 to ship:

  1. Query-count reconciliation — QUERY_HISTORY rows over the window vs
     ACCESS_HISTORY rows read. ACCESS_HISTORY only covers queries that touch
     columns, so a gap is expected; every missing query must carry a reason
     (no_objects / failed / metadata_only). An unexplained gap fails.
  2. Object inventory — every object in the emitted edges must resolve in
     the inventory, or be listed as dropped with a reason. Unexplained
     orphans fail.
  3. Independent re-derivation — a deliberately naive regex extraction over
     the query text (3-part fully-qualified names, string literals stripped)
     must not find any object the main extractor missed. Objects the main
     extractor found that regex cannot see must be base-only objects
     (visible only via base_objects_accessed, e.g. tables behind a view).
  4. Idempotency — running extract.py twice on the same input produces
     byte-identical output.

Usage (fixture mode — the ship gate):

    python3 code/parity.py --fixture fixtures/access_history_sample.json \
        --edges edges.example.json

Usage (live mode — after a live extract):

    python3 code/extract.py --live --out out/edges.json \
        --dump-rows out/access_rows.json
    python3 code/parity.py --access-rows out/access_rows.json \
        --query-history-count <N> --edges out/edges.json \
        [--inventory inventory.json]

In live mode without an inventory file, check 2 reports SKIPPED and the
overall verdict is INCOMPLETE rather than PASS — an inventory is the only
way to tell a dropped object from a missed one.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import os

GAP_REASONS = {"no_objects", "failed", "metadata_only", "other"}

# Deliberately naive: 3-part fully-qualified names only. Two-part references
# (schema.object) and alias-qualified columns (t.col) are invisible to it —
# that is the point of "naive". String literals are stripped first, so a
# name inside quotes (a file format, a date) is not mistaken for an object.
NAME_RE = re.compile(r"@?([A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*"
                     r"\.[A-Za-z_][A-Za-z0-9_$]*)")
LITERAL_RE = re.compile(r"'[^']*'")


def naive_objects(query_texts):
    found = set()
    for text in query_texts:
        stripped = LITERAL_RE.sub("", text or "")
        for m in NAME_RE.findall(stripped):
            found.add(m)
    return found


def edge_endpoints(edges):
    """(name, domain) pairs appearing in edges, excluding query nodes."""
    out = set()
    for e in edges:
        for key in ("source", "target"):
            domain = e[key + "_domain"]
            if domain != "Query":
                out.add((e[key], domain))
    return out


def check_query_count(qh_entries, ah_rows):
    qh_ids = {e["query_id"] for e in qh_entries}
    ah_ids = {r["query_id"] for r in ah_rows}
    missing = sorted(qh_ids - ah_ids)
    extra = sorted(ah_ids - qh_ids)
    unexplained = []
    explained = []
    by_id = {e["query_id"]: e for e in qh_entries}
    for qid in missing:
        reason = by_id[qid].get("gap_reason")
        if reason in GAP_REASONS:
            explained.append((qid, reason))
        else:
            unexplained.append(qid)
    lines = [f"QUERY_HISTORY rows: {len(qh_ids)}",
             f"ACCESS_HISTORY rows: {len(ah_ids)}",
             f"gap: {len(missing)} queries in QUERY_HISTORY but not ACCESS_HISTORY"]
    for qid, reason in explained:
        lines.append(f"  explained: {qid} — {reason}")
    for qid in unexplained:
        lines.append(f"  UNEXPLAINED: {qid} — no gap_reason")
    for qid in extra:
        lines.append(f"  EXTRA: {qid} in ACCESS_HISTORY but not QUERY_HISTORY")
    ok = not unexplained and not extra
    return ok, lines


def check_inventory(edges, inventory, known_dropped):
    endpoints = edge_endpoints(edges)
    have = {(o["objectName"], o["objectDomain"]) for o in (inventory or [])}
    dropped = {o["objectName"]: o.get("reason", "") for o in (known_dropped or [])}
    unexplained = sorted(n for n, d in endpoints
                         if (n, d) not in have and n not in dropped)
    lines = [f"objects in edges: {len(endpoints)}",
             f"resolved in inventory: {len(endpoints & have)}"]
    for name in sorted(n for n, _ in endpoints if n in dropped):
        lines.append(f"  orphan, explained: {name} — {dropped[name]}")
    for name in unexplained:
        lines.append(f"  ORPHAN, unexplained: {name}")
    if inventory is None:
        return None, lines + ["no inventory supplied — cannot resolve orphans"]
    return (not unexplained), lines


def check_rederivation(query_texts, edges, ah_rows):
    naive = naive_objects(query_texts)
    main = {name for name, _ in edge_endpoints(edges)}
    missing_in_main = sorted(naive - main)
    extra_in_main = sorted(main - naive)
    # Objects the naive pass cannot see: they appear only in
    # base_objects_accessed, never in any query text.
    base_only = set()
    for row in ah_rows:
        for obj in row.get("base_objects_accessed") or []:
            if isinstance(obj, str):
                obj = json.loads(obj)
            base_only.add(obj.get("objectName"))
    base_only -= naive
    unexplained_extra = sorted(set(extra_in_main) - base_only)
    lines = [f"objects found by naive regex over query text: {len(naive)}",
             f"objects in extractor edges: {len(main)}"]
    for name in missing_in_main:
        lines.append(f"  MISSED BY EXTRACTOR: {name} (regex found it, edges lack it)")
    for name in sorted(set(extra_in_main) & base_only):
        lines.append(f"  base-only, expected: {name} (behind a view, regex cannot see it)")
    for name in unexplained_extra:
        lines.append(f"  UNEXPLAINED EXTRA: {name} (in edges, not in text, not base-only)")
    ok = not missing_in_main and not unexplained_extra
    return ok, lines


def check_idempotency(extract_script, fixture_path, out_path):
    with tempfile.TemporaryDirectory() as tmp:
        first = os.path.join(tmp, "edges-1.json")
        second = os.path.join(tmp, "edges-2.json")
        for out in (first, second):
            r = subprocess.run(
                [sys.executable, extract_script, "--fixture", fixture_path,
                 "--out", out],
                capture_output=True, text=True)
            if r.returncode != 0:
                return False, [f"extract.py failed: {r.stderr.strip()}"]
        with open(first, "rb") as f:
            b1 = f.read()
        with open(second, "rb") as f:
            b2 = f.read()
    ok = b1 == b2
    return ok, [f"two runs on the fixture: "
                f"{'byte-identical' if ok else 'DIFFERENT'}" +
                ("" if ok else f" ({len(b1)} vs {len(b2)} bytes)")]


def load_edges(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data["edges"] if isinstance(data, dict) else data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fixture", help="fixture JSON (fixture mode)")
    ap.add_argument("--edges", required=True, help="edges JSON to check")
    ap.add_argument("--extract-script", default=None,
                    help="extract.py path (fixture mode idempotency check)")
    ap.add_argument("--access-rows", help="dumped ACCESS_HISTORY rows (live mode)")
    ap.add_argument("--query-history-count", type=int, default=None,
                    help="QUERY_HISTORY count over the window (live mode)")
    ap.add_argument("--inventory", help="inventory JSON list (live mode)")
    args = ap.parse_args(argv)

    edges = load_edges(args.edges)
    results = []

    if args.fixture:
        with open(args.fixture, "r", encoding="utf-8") as f:
            fix = json.load(f)
        qh_entries = fix["query_history"]
        ah_rows = fix["access_history"]
        inventory = fix.get("inventory")
        known_dropped = fix.get("known_dropped")
        query_texts = [e.get("query_text") for e in qh_entries]
        extract_script = args.extract_script or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "extract.py")
        idem_args = (extract_script, args.fixture, args.edges)
    else:
        if not args.access_rows or args.query_history_count is None:
            ap.error("live mode needs --access-rows and --query-history-count")
        with open(args.access_rows, "r", encoding="utf-8") as f:
            ah_rows = json.load(f)
        qh_entries = [{"query_id": r["query_id"],
                       "gap_reason": None} for r in ah_rows]
        # Live check 1 compares counts only: the count query already counted
        # QUERY_HISTORY, so synthesize the gap as count minus rows and let
        # the report name it (reasons need a manual look in live mode).
        qh_count = args.query_history_count
        inventory = None
        known_dropped = None
        if args.inventory:
            with open(args.inventory, "r", encoding="utf-8") as f:
                inventory = json.load(f)
        query_texts = [r.get("query_text") for r in ah_rows]
        idem_args = None
        # Patch check 1 for live mode: without the QUERY_HISTORY id list the
        # gap cannot be explained per query, so report the counts and skip
        # the verdict. A full live check 1 needs the id list (W2 hardening).
        results.append(("1. query-count reconciliation",
                        None,
                        [f"QUERY_HISTORY rows: {qh_count}",
                         f"ACCESS_HISTORY rows: {len(ah_rows)}",
                         f"gap: {qh_count - len(ah_rows)} queries — "
                         "expected: no-object / failed / metadata-only queries "
                         "never appear in ACCESS_HISTORY (see PRODUCTION-NOTES). "
                         "If the gap is larger than those three buckets, "
                         "investigate before trusting the edges."]))

    if args.fixture:
        ok, lines = check_query_count(qh_entries, ah_rows)
        results.append(("1. query-count reconciliation", ok, lines))

    ok, lines = check_inventory(edges, inventory, known_dropped)
    results.append(("2. object inventory", ok, lines))

    ok, lines = check_rederivation(query_texts, edges, ah_rows)
    results.append(("3. independent re-derivation", ok, lines))

    if idem_args is not None:
        ok, lines = check_idempotency(*idem_args)
        results.append(("4. idempotency", ok, lines))
    else:
        results.append(("4. idempotency", None,
                        ["skipped in live mode — re-run extract.py twice and "
                         "diff the outputs"]))

    print("PARITY REPORT")
    print("=============")
    verdicts = []
    for title, ok, lines in results:
        status = "PASS" if ok is True else ("SKIP" if ok is None else "FAIL")
        verdicts.append(ok)
        print(f"\n[{status}] {title}")
        for line in lines:
            print(f"  {line}")

    passed = sum(1 for v in verdicts if v is True)
    total = len(verdicts)
    if all(v is True for v in verdicts):
        print(f"\nPARITY: PASS ({passed}/{total})")
        return 0
    if any(v is False for v in verdicts):
        print(f"\nPARITY: FAIL ({passed}/{total} passed)")
        return 1
    print(f"\nPARITY: INCOMPLETE ({passed}/{total} passed, rest skipped)")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
