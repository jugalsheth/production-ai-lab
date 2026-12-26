"""Comprehensive pytest suite for Mapper W4 — Snowflake Dependency Mapper Audit Kit.

Run from 2026-W52-snowflake-mapper-audit-kit/:
    python -m pytest -v
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIT_PY = ROOT / "code" / "audit.py"
PARITY_PY = ROOT / "code" / "parity.py"


def run_cli(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(AUDIT_PY), *args],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        env=env,
    )


def checks_by_id(report: dict) -> dict[str, dict]:
    return {c["id"]: c for c in report["checks"]}


def test_clean_fixture_matches_expected(tmp_path: Path) -> None:
    out_json = tmp_path / "clean.json"
    out_md = tmp_path / "clean.md"
    res = run_cli(
        "--graph", "fixtures/clean/graph.json",
        "--evidence", "fixtures/clean/evidence.json",
        "--out-json", str(out_json),
        "--out-md", str(out_md),
    )
    assert res.returncode == 0, res.stderr

    expected_json_text = (ROOT / "fixtures/clean/expected_report.json").read_text(encoding="utf-8")
    expected_md_text = (ROOT / "fixtures/clean/expected_report.md").read_text(encoding="utf-8")
    assert out_json.read_text(encoding="utf-8") == expected_json_text
    assert out_md.read_text(encoding="utf-8") == expected_md_text

    report = json.loads(out_json.read_text(encoding="utf-8"))
    by_id = checks_by_id(report)
    assert report["overall"]["verdict"] == "PASS"
    assert report["overall"]["exit_code"] == 0
    assert report["overall"]["check_verdict_counts"] == {
        "PASS": 8,
        "WARN": 0,
        "FAIL": 0,
        "SKIP": 1,
    }
    assert by_id["coverage"]["verdict"] == "PASS"
    assert by_id["staleness"]["verdict"] == "PASS"
    assert by_id["orphans"]["verdict"] == "PASS"
    assert by_id["graph_drift"]["verdict"] == "SKIP"


def test_dirty_fixture_matches_expected(tmp_path: Path) -> None:
    out_json = tmp_path / "dirty.json"
    out_md = tmp_path / "dirty.md"
    res = run_cli(
        "--graph", "fixtures/dirty/graph.json",
        "--evidence", "fixtures/dirty/evidence.json",
        "--out-json", str(out_json),
        "--out-md", str(out_md),
    )
    assert res.returncode == 1, res.stderr

    expected_json_text = (ROOT / "fixtures/dirty/expected_report.json").read_text(encoding="utf-8")
    expected_md_text = (ROOT / "fixtures/dirty/expected_report.md").read_text(encoding="utf-8")
    assert out_json.read_text(encoding="utf-8") == expected_json_text
    assert out_md.read_text(encoding="utf-8") == expected_md_text

    report = json.loads(out_json.read_text(encoding="utf-8"))
    by_id = checks_by_id(report)
    assert report["overall"]["verdict"] == "FAIL"
    assert report["overall"]["exit_code"] == 1
    assert by_id["evidence_integrity"]["verdict"] == "FAIL"
    assert by_id["coverage"]["verdict"] == "FAIL"
    assert by_id["coverage"]["counts"]["missing_evidence"] == 1
    assert by_id["coverage"]["counts"]["unmapped_evidence"] == 1
    assert by_id["staleness"]["verdict"] == "WARN"
    assert by_id["staleness"]["counts"]["stale"] == 1
    assert by_id["staleness"]["findings"][0]["age_days"] == 146.0
    assert by_id["orphans"]["verdict"] == "WARN"
    assert by_id["orphans"]["counts"]["orphans"] == 1
    assert by_id["structural_integrity"]["verdict"] == "FAIL"
    assert by_id["structural_integrity"]["counts"]["dangling_edges"] == 1
    assert by_id["structural_integrity"]["counts"]["cycles"] == 1
    assert by_id["lineage_confidence"]["verdict"] == "FAIL"
    assert by_id["blast_radius_risk"]["verdict"] == "FAIL"
    assert by_id["blast_radius_risk"]["counts"]["risk_amplified_nodes"] == 1
    assert by_id["waiver_hygiene"]["verdict"] == "PASS"
    assert by_id["graph_drift"]["verdict"] == "SKIP"


def test_drift_fixture_matches_expected(tmp_path: Path) -> None:
    out_json = tmp_path / "drift.json"
    out_md = tmp_path / "drift.md"
    res = run_cli(
        "--graph", "fixtures/drift/graph.json",
        "--evidence", "fixtures/drift/evidence.json",
        "--baseline", "fixtures/clean/expected_report.json",
        "--out-json", str(out_json),
        "--out-md", str(out_md),
    )
    assert res.returncode == 1, res.stderr

    expected_json_text = (ROOT / "fixtures/drift/expected_report.json").read_text(encoding="utf-8")
    expected_md_text = (ROOT / "fixtures/drift/expected_report.md").read_text(encoding="utf-8")
    assert out_json.read_text(encoding="utf-8") == expected_json_text
    assert out_md.read_text(encoding="utf-8") == expected_md_text

    report = json.loads(out_json.read_text(encoding="utf-8"))
    by_id = checks_by_id(report)
    assert by_id["graph_drift"]["verdict"] == "FAIL"
    assert by_id["graph_drift"]["counts"]["added_nodes"] == 2
    assert by_id["graph_drift"]["counts"]["removed_nodes"] == 0
    assert report["drift"]["confidence_delta"] < 0
    reg_kinds = {r["kind"] for r in report["drift"]["regressions"]}
    assert {"newly_missing_evidence", "newly_stale", "newly_orphaned", "blast_radius_expansion"} <= reg_kinds


def test_verify_untampered_and_tampered_report(tmp_path: Path) -> None:
    # Untampered report + matching inputs -> exit 0
    ok = run_cli(
        "--verify", "fixtures/dirty/expected_report.json",
        "--graph", "fixtures/dirty/graph.json",
        "--evidence", "fixtures/dirty/evidence.json",
    )
    assert ok.returncode == 0
    assert "VERIFIED" in ok.stdout

    # Mutating a verdict in the report -> exit 3
    tampered = json.loads((ROOT / "fixtures/dirty/expected_report.json").read_text(encoding="utf-8"))
    tampered["overall"]["verdict"] = "PASS"
    tampered_path = tmp_path / "tampered.json"
    tampered_path.write_text(json.dumps(tampered, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    bad = run_cli("--verify", str(tampered_path))
    assert bad.returncode == 3
    assert "hash mismatch" in bad.stderr

    # Mutating an input file after the audit -> exit 3
    mod_graph = tmp_path / "mod_graph.json"
    mod_graph.write_text(
        (ROOT / "fixtures/dirty/graph.json").read_text(encoding="utf-8") + " ",
        encoding="utf-8",
    )
    bad_input = run_cli(
        "--verify", "fixtures/dirty/expected_report.json",
        "--graph", str(mod_graph),
    )
    assert bad_input.returncode == 3
    assert "input graph digest mismatch" in bad_input.stderr


def test_hmac_signing_and_verification(tmp_path: Path) -> None:
    key_file = tmp_path / "audit.key"
    key_file.write_text("synthetic-test-hmac-secret-key\n", encoding="utf-8")
    wrong_key = tmp_path / "wrong.key"
    wrong_key.write_text("different-key\n", encoding="utf-8")
    signed_report = tmp_path / "signed.json"

    res = run_cli(
        "--graph", "fixtures/clean/graph.json",
        "--evidence", "fixtures/clean/evidence.json",
        "--signing-key-file", str(key_file),
        "--out-json", str(signed_report),
    )
    assert res.returncode == 0
    data = json.loads(signed_report.read_text(encoding="utf-8"))
    assert data["integrity"]["signed"] is True
    assert len(data["integrity"]["hmac_sha256"]) == 64

    v_ok = run_cli(
        "--verify", str(signed_report),
        "--signing-key-file", str(key_file),
        "--require-signature",
    )
    assert v_ok.returncode == 0

    v_wrong = run_cli(
        "--verify", str(signed_report),
        "--signing-key-file", str(wrong_key),
    )
    assert v_wrong.returncode == 3

    v_unsigned = run_cli(
        "--verify", "fixtures/clean/expected_report.json",
        "--require-signature",
    )
    assert v_unsigned.returncode == 3


def test_active_and_expired_waivers(tmp_path: Path) -> None:
    out_json = tmp_path / "waived.json"
    res = run_cli(
        "--graph", "fixtures/dirty/graph.json",
        "--evidence", "fixtures/dirty/evidence.json",
        "--policy", "fixtures/dirty/policy_with_waivers.json",
        "--out-json", str(out_json),
    )
    assert res.returncode == 1
    report = json.loads(out_json.read_text(encoding="utf-8"))
    by_id = checks_by_id(report)

    # Active waiver clears ORPHAN_SCRATCH from orphans WARN -> PASS, while keeping audit trail.
    assert by_id["orphans"]["verdict"] == "PASS"
    assert by_id["orphans"]["counts"]["orphans"] == 0
    assert by_id["orphans"]["counts"]["waived"] == 1
    assert by_id["orphans"]["waived_findings"][0]["object"] == "SYNTH_DB.RAW.ORPHAN_SCRATCH"

    # Expired waiver does NOT waive OLD_BACKFILL staleness AND fails waiver_hygiene.
    assert by_id["staleness"]["verdict"] == "WARN"
    assert by_id["staleness"]["counts"]["stale"] == 1
    assert by_id["waiver_hygiene"]["verdict"] == "FAIL"
    assert by_id["waiver_hygiene"]["counts"]["active_waivers"] == 1
    assert by_id["waiver_hygiene"]["counts"]["expired_waivers"] == 1


def test_policy_packs_and_cli_overrides(tmp_path: Path) -> None:
    strict_out = tmp_path / "strict.json"
    r_strict = run_cli(
        "--graph", "fixtures/dirty/graph.json",
        "--evidence", "fixtures/dirty/evidence.json",
        "--policy-pack", "strict",
        "--out-json", str(strict_out),
    )
    assert r_strict.returncode == 1
    strict_checks = checks_by_id(json.loads(strict_out.read_text(encoding="utf-8")))
    assert strict_checks["staleness"]["verdict"] == "FAIL"
    assert strict_checks["orphans"]["verdict"] == "FAIL"

    relaxed_out = tmp_path / "relaxed.json"
    r_rel = run_cli(
        "--graph", "fixtures/dirty/graph.json",
        "--evidence", "fixtures/dirty/evidence.json",
        "--stale-days", "200",
        "--out-json", str(relaxed_out),
    )
    assert r_rel.returncode == 1
    rel_checks = checks_by_id(json.loads(relaxed_out.read_text(encoding="utf-8")))
    assert rel_checks["staleness"]["verdict"] == "PASS"


def test_as_of_clock_and_snapshot_lag(tmp_path: Path) -> None:
    # 11 days after extracted_at -> exceeds max_snapshot_lag_days=7 -> FAIL
    lag_out = tmp_path / "lag.json"
    r_lag = run_cli(
        "--graph", "fixtures/clean/graph.json",
        "--evidence", "fixtures/clean/evidence.json",
        "--as-of", "2027-01-05T00:00:00Z",
        "--out-json", str(lag_out),
    )
    assert r_lag.returncode == 1
    lag_chk = checks_by_id(json.loads(lag_out.read_text(encoding="utf-8")))["evidence_integrity"]
    assert lag_chk["verdict"] == "FAIL"
    assert any(f["code"] == "stale_evidence_snapshot" for f in lag_chk["findings"])

    # as-of earlier than last_used -> future_timestamp -> FAIL
    fut_out = tmp_path / "fut.json"
    r_fut = run_cli(
        "--graph", "fixtures/clean/graph.json",
        "--evidence", "fixtures/clean/evidence.json",
        "--as-of", "2026-12-24T00:00:00Z",
        "--out-json", str(fut_out),
    )
    assert r_fut.returncode == 1
    fut_chk = checks_by_id(json.loads(fut_out.read_text(encoding="utf-8")))["evidence_integrity"]
    assert fut_chk["verdict"] == "FAIL"
    assert any(f["code"] == "future_timestamp" for f in fut_chk["findings"])


def test_domain_collision_refuses_to_guess(tmp_path: Path) -> None:
    graph_path = tmp_path / "dom_graph.json"
    ev_path = tmp_path / "dom_ev.json"
    out_path = tmp_path / "dom_out.json"
    graph_path.write_text(
        json.dumps(
            {
                "nodes": [
                    {"name": "SYNTH_DB.OPS.SHARED_OBJ", "domain": "Table"},
                    {"name": "SYNTH_DB.OPS.SHARED_OBJ", "domain": "Procedure"},
                ],
                "edges": [
                    {
                        "source": "SYNTH_DB.OPS.SHARED_OBJ",
                        "source_domain": "Procedure",
                        "target": "SYNTH_DB.OPS.SHARED_OBJ",
                        "target_domain": "Table",
                        "relation": "writes",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    ev_path.write_text(
        json.dumps(
            {
                "meta": {"extracted_at": "2026-12-25T00:00:00Z"},
                "objects": {
                    "SYNTH_DB.OPS.SHARED_OBJ": {
                        "last_used": "2026-12-24T00:00:00Z",
                        "call_count": 20,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    res = run_cli("--graph", str(graph_path), "--evidence", str(ev_path), "--out-json", str(out_path))
    assert res.returncode == 1
    cov = checks_by_id(json.loads(out_path.read_text(encoding="utf-8")))["coverage"]
    assert cov["verdict"] == "FAIL"
    assert cov["counts"]["domain_ambiguities"] == 1
    assert cov["counts"]["covered_nodes"] == 0


def test_change_impact_simulation(tmp_path: Path) -> None:
    out_json = tmp_path / "sim.json"
    res = run_cli(
        "--graph", "fixtures/clean/graph.json",
        "--evidence", "fixtures/clean/evidence.json",
        "--simulate-impact", "SYNTH_DB.RAW.EVENTS_A",
        "--out-json", str(out_json),
    )
    assert res.returncode == 0
    sims = json.loads(out_json.read_text(encoding="utf-8"))["impact_simulation"]
    assert len(sims) == 1
    sim = sims[0]
    assert sim["direct_dependents"] == 1
    assert sim["total_downstream"] == 3
    assert sim["active_downstream"] == 3
    assert sim["critical_downstream"] == 2
    hops = {a["object"]: a["hops"] for a in sim["affected_nodes"]}
    assert hops == {
        "SYNTH_DB.STG.EVENTS_CLEAN": 1,
        "SYNTH_DB.MART.DAILY_METRICS": 2,
        "SYNTH_DB.MART.EXEC_SUMMARY_V": 3,
    }

    bad = run_cli(
        "--graph", "fixtures/clean/graph.json",
        "--evidence", "fixtures/clean/evidence.json",
        "--simulate-impact", "SYNTH_DB.RAW.DOES_NOT_EXIST",
    )
    assert bad.returncode == 2


def test_w2_graph_format_and_rmw_compatibility(tmp_path: Path) -> None:
    # W2-style reads/writes graph where a Procedure both reads and writes TABLE_A (RMW, not a cycle)
    # plus flat Issue #1 evidence map.
    g_path = tmp_path / "w2_graph.json"
    e_path = tmp_path / "flat_ev.json"
    out_path = tmp_path / "w2_out.json"
    g_path.write_text(
        json.dumps(
            {
                "nodes": [
                    {"name": "SYNTH_DB.OPS.INCR_LOAD", "domain": "Procedure"},
                    {"name": "SYNTH_DB.MART.LEDGER_A", "domain": "Table"},
                ],
                "edges": [
                    {
                        "source": "SYNTH_DB.OPS.INCR_LOAD",
                        "source_domain": "Procedure",
                        "target": "SYNTH_DB.MART.LEDGER_A",
                        "target_domain": "Table",
                        "relation": "reads",
                    },
                    {
                        "source": "SYNTH_DB.OPS.INCR_LOAD",
                        "source_domain": "Procedure",
                        "target": "SYNTH_DB.MART.LEDGER_A",
                        "target_domain": "Table",
                        "relation": "writes",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    e_path.write_text(
        json.dumps(
            {
                "SYNTH_DB.OPS.INCR_LOAD": {"last_used": "2026-12-24T00:00:00Z", "call_count": 20},
                "SYNTH_DB.MART.LEDGER_A": {"last_used": "2026-12-24T00:00:00Z", "call_count": 40},
            }
        ),
        encoding="utf-8",
    )
    res = run_cli(
        "--graph", str(g_path),
        "--evidence", str(e_path),
        "--as-of", "2026-12-25T00:00:00Z",
        "--out-json", str(out_path),
    )
    assert res.returncode == 0, res.stderr
    report = json.loads(out_path.read_text(encoding="utf-8"))
    si = checks_by_id(report)["structural_integrity"]
    assert si["verdict"] == "PASS"
    assert si["counts"]["cycles"] == 0
    assert si["counts"]["read_modify_write_pairs"] == 1


def test_byte_identical_determinism(tmp_path: Path) -> None:
    a_json, b_json = tmp_path / "a.json", tmp_path / "b.json"
    a_md, b_md = tmp_path / "a.md", tmp_path / "b.md"
    for j, m in ((a_json, a_md), (b_json, b_md)):
        r = run_cli(
            "--graph", "fixtures/dirty/graph.json",
            "--evidence", "fixtures/dirty/evidence.json",
            "--out-json", str(j),
            "--out-md", str(m),
        )
        assert r.returncode == 1
    assert a_json.read_bytes() == b_json.read_bytes()
    assert a_md.read_bytes() == b_md.read_bytes()


def test_malformed_inputs_fail_closed(tmp_path: Path) -> None:
    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    r1 = run_cli("--graph", str(bad_json), "--evidence", "fixtures/clean/evidence.json")
    assert r1.returncode == 2
    assert "input error:" in r1.stderr

    bad_policy = tmp_path / "bad_policy.json"
    bad_policy.write_text(json.dumps({"unknown_key": 123}), encoding="utf-8")
    r2 = run_cli(
        "--graph", "fixtures/clean/graph.json",
        "--evidence", "fixtures/clean/evidence.json",
        "--policy", str(bad_policy),
    )
    assert r2.returncode == 2
    assert "unknown top-level keys" in r2.stderr

    r3 = run_cli("--graph", "fixtures/clean/graph.json")
    assert r3.returncode == 2


def test_parity_script_passes() -> None:
    r = subprocess.run(
        [sys.executable, str(PARITY_PY)],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
    )
    assert r.returncode == 0, r.stdout + r.stderr
    assert "6/6 checks pass" in r.stdout
