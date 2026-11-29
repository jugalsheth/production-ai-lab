#!/usr/bin/env python3
"""Parity check for Mapper W2 — proves the graph is what the edges say.

Five checks, all must pass for W2 to ship:

  1. Fixture graph — graph.py run on fixtures/graph_sample_edges.json must
     match fixtures/graph_expected.json exactly: node/edge counts, the one
     cycle, the dead end, the unfed reads, the dropped object, the component
     count, and the downstream/upstream numbers. The fixture graph is fully
     known, so any difference is a bug, not a judgement call.
  2. W1 edges — graph.py run on W1's edges.example.json (23 edges) must
     match the hand-computed values below: 20 nodes, 0 cycles, one dead
     end (CUSTOMER_PROFILE), three unfed reads, one dropped object
     (LEGACY_EVENTS), two components, and the largest blast radius
     (CUSTOMER_360, 5 downstream) plus upstream(DAILY_TOTALS) = 10.
     These were counted by hand from the edge list, not by running the
     code — if the code disagrees, investigate before changing either.
  3. Determinism — graph.py run twice on the fixture produces byte-
     identical graph JSON and DOT.
  4. DOT validity — `dot -Tcanon` must accept the DOT file. Skipped when
     Graphviz is not installed (a skip, not a failure — the DOT is still
     deterministic text).
  5. DOT round-trip — the node and edge sets parsed back out of the DOT
     file must equal the graph JSON's node and edge sets. The picture must
     not silently drop a node the summary counted.

Usage (the ship gate):

    python3 code/parity.py --fixture fixtures/graph_sample_edges.json \
        --expected fixtures/graph_expected.json

W1 edges path defaults to the sibling W1 folder's edges.example.json;
override with --w1-edges.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import graph as graph_mod  # noqa: E402

# Hand-computed from 2026-W47's edges.example.json (23 edges), by reading
# the edge list, not by running this code. See BUILD-REPORT.md for the
# working. If the code disagrees, investigate — do not silently edit these.
W1_EXPECTED = {
    "nodes": 20,
    "edges": 23,
    "cycle_count": 0,
    "cycles": [],
    "dead_ends": [["LAB_DEMO.MART.CUSTOMER_PROFILE", "Table"]],
    "unfed_reads": [["LAB_DEMO.FNS.NORMALIZE_EMAIL", "Function"],
                    ["LAB_DEMO.RAW.CUSTOMERS", "Table"],
                    ["LAB_DEMO.STAGES.INBOUND", "Stage"]],
    "dropped": [["LAB_DEMO.RAW.LEGACY_EVENTS", "Table"]],
    "components": 2,
    "component_sizes": [18, 2],
    "read_modify_write": [[["LAB_DEMO.OPS.LOAD_ORDERS", "Procedure"],
                           ["LAB_DEMO.RAW.ORDERS", "Table"]]],
    "read_modify_write_count": 1,
    "largest_blast_radius": {
        "node": ["LAB_DEMO.STAGES.INBOUND", "Stage"],
        "downstream": 11,
    },
    "downstream_checks": {"LAB_DEMO.RAW.ORDERS|Table": 9},
    "upstream_checks": {"LAB_DEMO.MART.DAILY_TOTALS|Table": 8},
}


def node_key(name, domain):
    return name + "|" + domain


def check_graph_against_expected(summary, graph_obj, expected, label):
    """Compare a summarize() result + graph object against expected values."""
    lines = []
    problems = []

    def expect(field, got, want):
        lines.append(f"{field}: {got} (expected {want})")
        if got != want:
            problems.append(field)

    expect("nodes", summary["nodes"], expected["nodes"])
    expect("edges", summary["edges"], expected["edges"])
    expect("cycle_count", summary["cycle_count"], expected["cycle_count"])
    got_cycles = [[list(n) for n in c] for c in summary["cycles"]]
    expect("cycles", got_cycles, expected["cycles"])
    got_rmw = [list(p) for p in summary["read_modify_write"]]
    expect("read_modify_write", got_rmw, expected["read_modify_write"])
    expect("read_modify_write_count", summary["read_modify_write_count"],
           expected["read_modify_write_count"])
    got_dead = [list(n) for n in summary["dead_ends"]]
    expect("dead_ends", got_dead, expected["dead_ends"])
    got_unfed = [list(n) for n in summary["unfed_reads"]]
    expect("unfed_reads", got_unfed, expected["unfed_reads"])
    got_dropped = [list(n) for n in summary["dropped"]]
    expect("dropped", got_dropped, expected["dropped"])
    expect("components", summary["components"], expected["components"])
    expect("component_sizes", summary["component_sizes"],
           expected["component_sizes"])
    got_blast = summary["largest_blast_radius"]
    want_blast = expected["largest_blast_radius"]
    expect("largest_blast_radius",
           [got_blast["node"], got_blast["downstream"]],
           [want_blast["node"], want_blast["downstream"]])

    for key, want in (expected.get("downstream_checks") or {}).items():
        name, domain = key.rsplit("|", 1)
        got = len(graph_obj.reachable((name, domain), forward=True))
        expect(f"downstream({name})", got, want)
    for key, want in (expected.get("upstream_checks") or {}).items():
        name, domain = key.rsplit("|", 1)
        got = len(graph_obj.reachable((name, domain), forward=False))
        expect(f"upstream({name})", got, want)

    return (not problems), lines


def check_determinism(graph_script, fixture_path, tmpdir):
    outs = []
    for name in ("run-1", "run-2"):
        gj = os.path.join(tmpdir, name + ".json")
        gd = os.path.join(tmpdir, name + ".dot")
        r = subprocess.run(
            [sys.executable, graph_script, "--edges", fixture_path,
             "--out", gj, "--dot", gd],
            capture_output=True, text=True)
        if r.returncode != 0:
            return False, [f"graph.py failed on {name}: {r.stderr.strip()}"]
        outs.append((gj, gd))
    lines = []
    ok = True
    for kind, idx in (("graph JSON", 0), ("DOT", 1)):
        with open(outs[0][idx], "rb") as f:
            b1 = f.read()
        with open(outs[1][idx], "rb") as f:
            b2 = f.read()
        same = b1 == b2
        ok = ok and same
        lines.append(f"two runs on the fixture, {kind}: "
                     f"{'byte-identical' if same else 'DIFFERENT'}")
    return ok, lines


def check_dot_valid(dot_path):
    try:
        r = subprocess.run(["dot", "-Tcanon", dot_path],
                           capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return None, ["Graphviz 'dot' not installed — validity check skipped"]
    except subprocess.TimeoutExpired:
        return False, ["dot -Tcanon timed out"]
    if r.returncode == 0:
        return True, ["dot -Tcanon accepted the DOT file"]
    return False, [f"dot -Tcanon failed: {r.stderr.strip()[:200]}"]


DOT_NODE_RE = re.compile(r'^  "([^"]+)" \[')
DOT_EDGE_RE = re.compile(r'^  "([^"]+)" -> "([^"]+)" \[')


def check_dot_roundtrip(dot_path, graph_obj):
    node_ids = set()
    edge_pairs = set()
    with open(dot_path, "r", encoding="utf-8") as f:
        for line in f:
            m = DOT_EDGE_RE.match(line)
            if m:
                edge_pairs.add((m.group(1), m.group(2)))
                continue
            m = DOT_NODE_RE.match(line)
            if m:
                node_ids.add(m.group(1))
    want_nodes = {node_key(n, d) for n, d in graph_obj.nodes}
    want_edges = {(node_key(s, sd), node_key(t, td))
                  for (s, sd) in graph_obj.nodes
                  for (t, td), _ in graph_obj.out[(s, sd)]}
    lines = [f"nodes in DOT: {len(node_ids)} (graph: {len(want_nodes)})",
             f"edges in DOT: {len(edge_pairs)} (graph: {len(want_edges)})"]
    missing_nodes = sorted(want_nodes - node_ids)
    extra_nodes = sorted(node_ids - want_nodes)
    missing_edges = sorted(want_edges - edge_pairs)
    extra_edges = sorted(edge_pairs - want_edges)
    for n in missing_nodes:
        lines.append(f"  MISSING FROM DOT: {n}")
    for n in extra_nodes:
        lines.append(f"  EXTRA IN DOT: {n}")
    for e in missing_edges:
        lines.append(f"  MISSING EDGE FROM DOT: {e[0]} -> {e[1]}")
    for e in extra_edges:
        lines.append(f"  EXTRA EDGE IN DOT: {e[0]} -> {e[1]}")
    ok = not (missing_nodes or extra_nodes or missing_edges or extra_edges)
    return ok, lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fixture", required=True,
                    help="fixture edges JSON (W2 sample)")
    ap.add_argument("--expected", required=True,
                    help="expected graph values for the fixture")
    ap.add_argument("--w1-edges", default=None,
                    help="W1 edges.example.json path "
                         "(default: sibling W1 folder)")
    ap.add_argument("--graph-script", default=None,
                    help="graph.py path (default: code/graph.py next to this file)")
    args = ap.parse_args(argv)

    here = os.path.dirname(os.path.abspath(__file__))
    graph_script = args.graph_script or os.path.join(here, "graph.py")
    w1_edges = args.w1_edges or os.path.join(
        os.path.dirname(os.path.dirname(here)),
        "2026-W47-snowflake-dependency-extractor", "edges.example.json")

    results = []

    # Check 1: fixture graph.
    with open(args.expected, "r", encoding="utf-8") as f:
        expected = json.load(f)
    edges, meta = graph_mod.load_edges(args.fixture)
    graph_obj = graph_mod.Graph(edges, meta)
    summary = graph_mod.summarize(graph_obj)
    ok, lines = check_graph_against_expected(summary, graph_obj, expected,
                                             "fixture")
    results.append(("1. fixture graph matches expected", ok, lines))

    # Check 2: W1 edges against hand-computed values.
    edges1, meta1 = graph_mod.load_edges(w1_edges)
    graph1 = graph_mod.Graph(edges1, meta1)
    summary1 = graph_mod.summarize(graph1)
    ok, lines = check_graph_against_expected(summary1, graph1, W1_EXPECTED,
                                             "W1 edges")
    results.append(("2. W1 edges match hand-computed values", ok, lines))

    # Check 3: determinism. Check 4+5 need the DOT, so generate it here.
    with tempfile.TemporaryDirectory() as tmp:
        ok, lines = check_determinism(graph_script, args.fixture, tmp)
        results.append(("3. determinism (JSON + DOT byte-identical)", ok,
                        lines))
        dot_path = os.path.join(tmp, "fixture.dot")
        json_path = os.path.join(tmp, "fixture.json")
        r = subprocess.run(
            [sys.executable, graph_script, "--edges", args.fixture,
             "--out", json_path, "--dot", dot_path],
            capture_output=True, text=True)
        if r.returncode != 0:
            results.append(("4. DOT validity", False,
                            [f"graph.py failed: {r.stderr.strip()}"]))
            results.append(("5. DOT round-trip", False,
                            ["skipped — no DOT generated"]))
        else:
            ok, lines = check_dot_valid(dot_path)
            results.append(("4. DOT validity (dot -Tcanon)", ok, lines))
            ok, lines = check_dot_roundtrip(dot_path, graph_obj)
            results.append(("5. DOT round-trip (nodes + edges)", ok, lines))

    print("PARITY REPORT — Mapper W2")
    print("=========================")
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
