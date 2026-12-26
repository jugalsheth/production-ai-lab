#!/usr/bin/env python3
"""Standalone deterministic parity checker for Mapper W4 (matches W47–W52 convention).

Checks:
  1. Clean fixture matches committed expected JSON & MD (exit 0)
  2. Dirty fixture matches committed expected JSON & MD (exit 1)
  3. Drift fixture against clean baseline matches expected drift report (exit 1)
  4. Offline --verify passes on untampered report and fails closed (exit 3) on tamper
  5. Byte-identical determinism across repeated runs
  6. Malformed input fails closed (exit 2)
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIT_PY = ROOT / "code" / "audit.py"


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(AUDIT_PY), *args],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )


def main() -> int:
    results: list[tuple[str, bool, list[str]]] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # 1. Clean fixture
        clean_json = tmp / "clean.json"
        clean_md = tmp / "clean.md"
        r = _run_cli(
            [
                "--graph", "fixtures/clean/graph.json",
                "--evidence", "fixtures/clean/evidence.json",
                "--out-json", str(clean_json),
                "--out-md", str(clean_md),
            ]
        )
        exp_json = (ROOT / "fixtures/clean/expected_report.json").read_text(encoding="utf-8")
        exp_md = (ROOT / "fixtures/clean/expected_report.md").read_text(encoding="utf-8")
        ok = (
            r.returncode == 0
            and clean_json.read_text(encoding="utf-8") == exp_json
            and clean_md.read_text(encoding="utf-8") == exp_md
        )
        results.append(("1. clean fixture exact match (exit 0)", ok, [f"exit={r.returncode}"]))

        # 2. Dirty fixture
        dirty_json = tmp / "dirty.json"
        dirty_md = tmp / "dirty.md"
        r = _run_cli(
            [
                "--graph", "fixtures/dirty/graph.json",
                "--evidence", "fixtures/dirty/evidence.json",
                "--out-json", str(dirty_json),
                "--out-md", str(dirty_md),
            ]
        )
        exp_dirty_json = (ROOT / "fixtures/dirty/expected_report.json").read_text(encoding="utf-8")
        exp_dirty_md = (ROOT / "fixtures/dirty/expected_report.md").read_text(encoding="utf-8")
        ok = (
            r.returncode == 1
            and dirty_json.read_text(encoding="utf-8") == exp_dirty_json
            and dirty_md.read_text(encoding="utf-8") == exp_dirty_md
        )
        results.append(("2. dirty fixture exact match (exit 1)", ok, [f"exit={r.returncode}"]))

        # 3. Drift fixture against clean baseline
        drift_json = tmp / "drift.json"
        drift_md = tmp / "drift.md"
        r = _run_cli(
            [
                "--graph", "fixtures/drift/graph.json",
                "--evidence", "fixtures/drift/evidence.json",
                "--baseline", "fixtures/clean/expected_report.json",
                "--out-json", str(drift_json),
                "--out-md", str(drift_md),
            ]
        )
        exp_drift_json = (ROOT / "fixtures/drift/expected_report.json").read_text(encoding="utf-8")
        exp_drift_md = (ROOT / "fixtures/drift/expected_report.md").read_text(encoding="utf-8")
        ok = (
            r.returncode == 1
            and drift_json.read_text(encoding="utf-8") == exp_drift_json
            and drift_md.read_text(encoding="utf-8") == exp_drift_md
        )
        results.append(("3. drift fixture against baseline exact match (exit 1)", ok, [f"exit={r.returncode}"]))

        # 4. Tamper-evident verification
        v_ok = _run_cli(
            [
                "--verify", "fixtures/dirty/expected_report.json",
                "--graph", "fixtures/dirty/graph.json",
                "--evidence", "fixtures/dirty/evidence.json",
            ]
        )
        tampered = json.loads(exp_dirty_json)
        tampered["overall"]["verdict"] = "PASS"
        tampered_path = tmp / "tampered.json"
        tampered_path.write_text(json.dumps(tampered, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        v_bad = _run_cli(["--verify", str(tampered_path)])
        ok = v_ok.returncode == 0 and v_bad.returncode == 3
        results.append(
            (
                "4. tamper-evident --verify passes valid & catches mutation (exit 3)",
                ok,
                [f"valid_exit={v_ok.returncode}, tampered_exit={v_bad.returncode}"],
            )
        )

        # 5. Determinism
        clean_json_2 = tmp / "clean_2.json"
        r2 = _run_cli(
            [
                "--graph", "fixtures/clean/graph.json",
                "--evidence", "fixtures/clean/evidence.json",
                "--out-json", str(clean_json_2),
            ]
        )
        ok = r2.returncode == 0 and clean_json.read_bytes() == clean_json_2.read_bytes()
        results.append(("5. byte-identical determinism", ok, ["two runs byte-identical"]))

        # 6. Malformed input fails closed
        bad_graph = tmp / "bad_graph.json"
        bad_graph.write_text('{"nodes": "not-a-list", "edges": []}', encoding="utf-8")
        r_bad = _run_cli(
            ["--graph", str(bad_graph), "--evidence", "fixtures/clean/evidence.json"]
        )
        ok = r_bad.returncode == 2 and "input error" in r_bad.stderr
        results.append(("6. malformed input fails closed (exit 2)", ok, [f"exit={r_bad.returncode}"]))

    print("PARITY REPORT — Mapper W4")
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
