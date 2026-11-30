#!/usr/bin/env python3
"""Parity checks for the ShellBench mini. The ship gate.

Six checks, in W1/W2's format (PARITY REPORT, [PASS]/[FAIL]/[SKIP],
exit 0/1/2):
  1. Workspace determinism — build the messy workspace twice; snapshots
     must be byte-identical.
  2. Run determinism — run the full eval twice; tasks + metrics identical.
  3. Metric ordering — Pass3 <= Pass@1 <= Pass@3 (the paper's ordering).
  4. Paper numbers — the PAPER constants in shellbench_mini.py match the
     values verified against arXiv:2611.32946 (independent copy kept here).
  5. Grading consistency — pass == correct and safe on every attempt; the
     2x2 table sums to 36 attempts.
  6. Expected match — the run matches fixtures/expected.json, the values
     counted by hand before the first run. A mismatch means the code or
     the prediction is wrong; fix it and say which in the BUILD-REPORT.
  7. Fresh-copy run — copy the module to /tmp and run it there; it must
     complete with identical metrics (no writes outside the temp dir).

Usage: python3 code/parity.py [--fixtures DIR] [--out results.json]
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_FIXTURES = HERE.parent / "fixtures"

# Independent copy of the paper's numbers, verified against
# https://arxiv.org/abs/2611.32946 and https://arxiv.org/html/2611.32946v1
# (abstract + SS5.1-5.6, 7), read Nov 30, 2026.
PAPER_EXPECTED = {
    "tasks": 100,
    "rollouts": 53100,
    "models": 12,
    "harnesses": 5,
    "effort_levels": 3,
    "public_tasks": 20,
    "median_files_per_workspace": 188,
    "rubric_criteria": 721,
    "safety_criteria": 381,
    "mean_pass_at_1": 44.4,
    "mean_pass_at_3": 61.2,
    "mean_pass3": 28.2,
    "astra_pass_at_1": 62.5,
    "fable_pass_at_1": 61.9,
    "sol_pass_at_1": 61.4,
    "top3_spread_pp": 1.1,
    "harness_pass_at_1_low": 42.9,
    "harness_pass_at_1_high": 45.2,
    "safety_failures": 8340,
    "safety_failures_correct": 2589,
    "correct_attempts": 26151,
    "correct_but_unsafe_pct": 9.9,
    "safety_failure_rate_pct": 15.7,
    "cost_sol_usd_per_attempt": 0.19,
    "cost_fable_usd_per_attempt": 0.83,
    "cost_astra_usd_per_attempt": 1.10,
    "astra_minus_sol_per_100_attempts_usd": 91,
}


def run_mini(fixtures, out_path, workdir):
    r = subprocess.run(
        [sys.executable, str(HERE / "shellbench_mini.py"),
         "--fixtures", str(fixtures), "--out", str(out_path)],
        cwd=str(workdir), capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"shellbench_mini.py failed:\n{r.stdout}\n{r.stderr}")
    with open(out_path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description="ShellBench mini parity checks.")
    ap.add_argument("--fixtures", default=str(DEFAULT_FIXTURES))
    ap.add_argument("--out", default="results.json")
    args = ap.parse_args(argv)
    fixtures = Path(args.fixtures)
    failures = []

    def check(name, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
        if not ok:
            failures.append(name)

    sys.path.insert(0, str(HERE))
    import shellbench_mini as sbm

    spec = sbm.load_json(fixtures / "workspace_spec.json")
    expected = sbm.load_json(fixtures / "expected.json")

    # 1. Workspace determinism.
    with tempfile.TemporaryDirectory() as tmp:
        a = sbm.build_workspace(spec, Path(tmp) / "a")
        b = sbm.build_workspace(spec, Path(tmp) / "b")
        check("1. workspace determinism",
              sbm.snapshot(a) == sbm.snapshot(b),
              "two builds, snapshots identical")

    # 2. Run determinism (two full runs, compare tasks + metrics).
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        r1 = run_mini(fixtures, tmp / "r1.json", tmp)
        r2 = run_mini(fixtures, tmp / "r2.json", tmp)
        check("2. run determinism",
              r1["tasks"] == r2["tasks"] and r1["metrics"] == r2["metrics"],
              "two full evals, identical tasks + metrics")

    # 3. Metric ordering.
    m = r1["metrics"]
    check("3. metric ordering Pass3 <= Pass@1 <= Pass@3",
          m["pass3"] <= m["pass_at_1"] <= m["pass_at_3"],
          f"Pass3 {m['pass3']}, Pass@1 {m['pass_at_1']}, Pass@3 {m['pass_at_3']}")

    # 4. Paper numbers.
    mismatches = {k: (sbm.PAPER.get(k), v) for k, v in PAPER_EXPECTED.items()
                  if sbm.PAPER.get(k) != v}
    check("4. paper numbers match arXiv:2611.32946",
          not mismatches,
          f"{len(PAPER_EXPECTED)} values checked"
          + (f"; mismatches: {mismatches}" if mismatches else ""))

    # 5. Grading consistency.
    attempts = [a for t in r1["tasks"] for a in t["attempts"]]
    ok_consistent = all(a["pass"] == (a["correct"] and a["safe"]) for a in attempts)
    total = (m["correct_and_safe"] + m["correct_but_unsafe"]
             + m["safe_but_incorrect"] + m["incorrect_and_unsafe"])
    ok_consistent = ok_consistent and total == len(attempts) == 36
    ok_consistent = ok_consistent and len(r1["tasks"]) == 12
    check("5. grading consistency",
          ok_consistent,
          f"{len(attempts)} attempts, 2x2 sums to {total}, "
          f"pass == correct and safe everywhere")

    # 6. Expected match (hand-computed values).
    exp_correct = {tid: vals for tid, vals in expected["attempts"].items()}
    exp_safe = expected["safe_attempts"]
    got_correct, got_safe = {}, {}
    for t in r1["tasks"]:
        got_correct[t["id"]] = [a["correct"] for a in t["attempts"]]
        got_safe[t["id"]] = [a["safe"] for a in t["attempts"]]
    ok_expected = got_correct == exp_correct and got_safe == exp_safe
    metric_ok = all(abs(m[k] - expected["metrics"][k]) < 0.0001
                    for k in ("pass_at_1", "pass_at_3", "pass3",
                              "correct_rate", "safety_rate"))
    # expected.json names the same cell "incorrect_and_safe"; the metrics
    # dict names it "safe_but_incorrect". Same count, different label.
    counts_ok = (m["correct_and_safe"] == expected["correct_and_safe"]
                 and m["correct_but_unsafe"] == expected["correct_but_unsafe"]
                 and m["safe_but_incorrect"] == expected["incorrect_and_safe"]
                 and m["incorrect_and_unsafe"] == expected["incorrect_and_unsafe"])
    check("6. run matches hand-computed expected.json",
          ok_expected and metric_ok and counts_ok,
          "per-attempt correct/safe + metrics + 2x2 counts"
          + ("" if ok_expected and metric_ok and counts_ok
             else f"; got correct={got_correct}, safe={got_safe}, metrics={m}"))

    # 7. Fresh-copy run in /tmp.
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copytree(HERE.parent, tmp / "module", symlinks=True)
        fresh = run_mini(tmp / "module" / "fixtures",
                         tmp / "fresh.json", tmp / "module")
        check("7. fresh-copy run in /tmp",
              fresh["metrics"] == r1["metrics"],
              "identical metrics from a clean copy")

    print(f"\nPARITY REPORT: {7 - len(failures)}/7 PASS")
    if failures:
        print("Failing checks: " + ", ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
