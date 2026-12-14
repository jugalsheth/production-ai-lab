#!/usr/bin/env python3
"""Parity check for EvalSpec mini.

Six checks: hand-decided fixture verdicts; missing metadata never passes;
conditional Required fields (parser for generation, judge trio); the
Recommended tier warns without flipping a verdict; determinism; malformed
input failing closed.
"""
import argparse
import copy
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evalspec_mini as mod  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pairs", required=True)
    ap.add_argument("--expected", required=True)
    args = ap.parse_args(argv)
    here = os.path.dirname(os.path.abspath(__file__))
    data = mod.load_json(args.pairs)
    expected = mod.load_json(args.expected)
    result = mod.check_pairs(data)
    by_id = {r["id"]: r for r in result["results"]}
    base = data["pairs"][0]["a"]
    results = []

    ok = result["summary"] == expected["summary"]
    ok &= {i: r["verdict"] for i, r in by_id.items()} == expected["verdicts"]
    for pair_id, fields in expected["mismatch_fields"].items():
        ok &= [m["field"] for m in by_id[pair_id]["mismatches"]] == fields
    results.append(("1. fixture matches hand-decided verdicts", ok,
                    [f"summary: {result['summary']}"]))

    # Drop each Required field in turn from an otherwise comparable pair:
    # the verdict must never stay comparable.
    ok = True
    for field in mod.REQUIRED_BASE:
        a = copy.deepcopy(base)
        a.pop(field, None)
        ok &= mod.compare("drop", a, copy.deepcopy(base))["verdict"] \
            == "unknown"
    ok &= by_id["known-mismatch-plus-missing"]["verdict"] == "not_comparable"
    results.append(("2. missing metadata fails closed", ok,
                    ["every dropped Required field -> unknown; a proven "
                     "mismatch still wins over a gap"]))

    gen = copy.deepcopy(base); gen.pop("answer_parser_version")
    ll = copy.deepcopy(base)
    ll.update(scoring_mode="log-likelihood"); ll.pop("answer_parser_version")
    ok = (mod.compare("g", gen, copy.deepcopy(base))["verdict"] == "unknown"
          and mod.compare("l", ll, copy.deepcopy(ll))["verdict"]
          == "comparable"
          and by_id["judge-name-only"]["missing"]["b"]
          == ["judge_prompt_hash", "judge_score_rule"]
          and by_id["judge-fully-specified"]["verdict"] == "comparable")
    results.append(("3. conditional Required fields", ok,
                    ["parser required for generation only; a judge name "
                     "alone is unknown"]))

    temp = by_id["temperature-differs-only"]
    ok = (temp["verdict"] == "comparable"
          and any("temperature differs" in w for w in temp["warnings"])
          and any("random_seed" in w for w in temp["warnings"])
          and any(w.startswith("independence:")
                  for w in by_id["identical-score-same-provenance"]
                  ["warnings"]))
    results.append(("4. Recommended tier warns, does not verdict", ok,
                    ["temperature/seed gaps and possible score reuse are "
                     "named as warnings"]))

    with tempfile.TemporaryDirectory() as tmp:
        outs = []
        for name in ("a.json", "b.json"):
            path = os.path.join(tmp, name)
            r = subprocess.run(
                [sys.executable, os.path.join(here, "evalspec_mini.py"),
                 "--pairs", args.pairs, "--out", path],
                capture_output=True, text=True)
            outs.append(open(path, "rb").read() if r.returncode == 0 else b"")
        results.append(("5. determinism", outs[0] == outs[1] and bool(outs[0]),
                        ["two runs byte-identical"]))

        bad = os.path.join(tmp, "bad.json")
        malformed_ok = True
        for mutate in ({"scoring_mode": "vibes"}, {"n_shot": "3"},
                       {"evaluation_timestamp": "last Tuesday"}):
            a = copy.deepcopy(base); a.update(mutate)
            with open(bad, "w", encoding="utf-8") as f:
                json.dump({"pairs": [{"id": "bad", "a": a, "b": base}]}, f)
            r = subprocess.run(
                [sys.executable, os.path.join(here, "evalspec_mini.py"),
                 "--pairs", bad], capture_output=True, text=True)
            malformed_ok &= r.returncode == 2 and "error:" in r.stderr
    results.append(("6. malformed input fails closed", malformed_ok,
                    ["bad scoring_mode / n_shot / timestamp exit 2 with a "
                     "named error"]))

    print("PARITY REPORT — EvalSpec mini")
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
