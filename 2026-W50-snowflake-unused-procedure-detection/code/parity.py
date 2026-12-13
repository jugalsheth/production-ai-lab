#!/usr/bin/env python3
"""Parity check for Mapper W3.

Five checks: hand-counted fixture; W1 demo edges + inventory; determinism;
safety invariants (nested/dropped/ambiguous are not candidates, domains do
not leak, deletion is never proven); malformed input fails closed.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unused as mod  # noqa: E402


def run(edges_path, inventory_path):
    edges, meta = mod.load_edges(edges_path)
    return mod.detect(edges, meta, mod.load_inventory(inventory_path))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fixture", required=True)
    ap.add_argument("--inventory", required=True)
    ap.add_argument("--expected", required=True)
    ap.add_argument("--w1-edges", default=None)
    ap.add_argument("--w1-fixture", default=None)
    args = ap.parse_args(argv)
    here = os.path.dirname(os.path.abspath(__file__))
    sibling = os.path.join(os.path.dirname(os.path.dirname(here)),
                           "2026-W47-snowflake-dependency-extractor")
    w1_edges = args.w1_edges or os.path.join(sibling, "edges.example.json")
    w1_fixture = args.w1_fixture or os.path.join(
        sibling, "fixtures", "access_history_sample.json")
    expected = mod.load_json(args.expected)
    result = run(args.fixture, args.inventory)
    by_name = {r["procedure"]: r for r in result["procedures"]}
    results = []

    lines = [f"summary: {result['summary']}"]
    ok = result["summary"] == expected["summary"]
    ok &= {n: r["status"] for n, r in by_name.items()} == expected["statuses"]
    ok &= [r["procedure"] for r in result["observed_not_in_inventory"]] == expected["orphans"]
    for name, want in expected["unconsumed_outputs"].items():
        ok &= by_name[name]["unconsumed_outputs"] == want
        lines.append(f"unconsumed({name}): {by_name[name]['unconsumed_outputs']}")
    results.append(("1. fixture matches hand-counted expected", ok, lines))

    w1 = run(w1_edges, w1_fixture)
    w1_by = {r["procedure"]: r for r in w1["procedures"]}
    ok = (w1["summary"] == {"observed": 2, "candidates": 0,
                            "dropped_in_window": 0, "ambiguous_names": 0,
                            "observed_not_in_inventory": 0}
          and w1_by["LAB_DEMO.OPS.REFRESH_MART"]["unconsumed_outputs"]
          == [["LAB_DEMO.MART.CUSTOMER_PROFILE", "Table"]])
    results.append(("2. W1 demo: both procedures observed, dead output kept",
                    ok, [f"summary: {w1['summary']}",
                         "REFRESH_MART unconsumed: CUSTOMER_PROFILE"]))

    with tempfile.TemporaryDirectory() as tmp:
        outs = []
        for name in ("a.json", "b.json"):
            path = os.path.join(tmp, name)
            r = subprocess.run(
                [sys.executable, os.path.join(here, "unused.py"),
                 "--edges", args.fixture, "--inventory", args.inventory,
                 "--out", path], capture_output=True, text=True)
            outs.append(open(path, "rb").read() if r.returncode == 0 else b"")
        results.append(("3. determinism", outs[0] == outs[1] and bool(outs[0]),
                        ["two runs byte-identical"]))

        bad = os.path.join(tmp, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"edges": [{"source": "X"}]}, f)
        r = subprocess.run(
            [sys.executable, os.path.join(here, "unused.py"), "--edges", bad,
             "--inventory", args.inventory], capture_output=True, text=True)
        malformed_ok = r.returncode == 2 and "missing" in r.stderr

    candidates = {n for n, r in by_name.items()
                  if r["status"] == "candidate_no_observed_execution"}
    ok = (all(r["deletion_verdict"] == "not_proven"
              for r in result["procedures"] + result["observed_not_in_inventory"])
          and "LAB_DEMO.OPS.HELPER_NESTED" not in candidates
          and "LAB_DEMO.OPS.DROPPED_PROC" not in candidates
          and "LAB_DEMO.OPS.OVERLOADED" not in candidates
          and "LAB_DEMO.OPS.SAME_NAME" in candidates)
    results.append(("4. safety invariants", ok,
                    ["nested/dropped/ambiguous excluded; table evidence "
                     "does not clear same-name procedure; deletion never proven"]))
    results.append(("5. malformed input fails closed", malformed_ok,
                    ["missing edge fields exit 2 with a named error"]))

    print("PARITY REPORT — Mapper W3")
    failed = 0
    for label, passed, lines in results:
        print(f"\n[{'PASS' if passed else 'FAIL'}] {label}")
        for line in lines:
            print(f"  {line}")
        failed += not passed
    print(f"\n{len(results) - failed}/{len(results)} checks pass")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
