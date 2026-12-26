#!/usr/bin/env python3
"""Snowflake Dependency Mapper Audit Kit — Mapper W4 (2026-W52).

Tamper-evident, deterministic, policy-driven audit layer over mapper outputs
(dependency graph JSON + usage evidence JSON).

Capabilities:
  - 9 deterministic checks: evidence_integrity, coverage, staleness, orphans,
    structural_integrity, lineage_confidence, blast_radius_risk, waiver_hygiene,
    and optional baseline graph_drift.
  - Pinned reference clock (--as-of) for byte-identical replay.
  - Cryptographic SHA-256 input provenance, report digest, optional HMAC-SHA256
    attestation, and offline --verify mode.
  - Change-impact simulation (--simulate-impact NODE).
  - Policy packs (default, strict, lenient), custom policy JSON, and expiring waivers.

Exit codes:
  0  Audit passed (all checks PASS, WARN, or SKIP; zero FAIL) / --verify succeeded
  1  Audit failed (one or more checks FAIL)
  2  Input, schema, policy, or CLI error (fail closed)
  3  Verification failed (--verify detected tampering, hash mismatch, or bad signature)

Stdlib only, Python 3.11+. No credentials, no network, no Snowflake account needed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Allow running directly via `python3 code/audit.py` from any working directory.
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from checks import run_all_checks  # noqa: E402
from models import (  # noqa: E402
    InputError,
    format_iso_utc,
    load_evidence,
    load_graph,
    load_json_file,
    parse_iso_utc,
)
from policy import POLICY_PACKS, resolve_policy  # noqa: E402
from provenance import (  # noqa: E402
    load_signing_key,
    seal_report,
    sha256_file,
    sha256_json_object,
    verify_report,
)
from render import render_console, render_markdown  # noqa: E402

SCHEMA_VERSION = "mapper-w4-audit/1.0"
TOOL_VERSION = "1.0.0"


def resolve_clock(
    as_of_arg: str | None,
    evidence_extracted_at: datetime | None,
) -> tuple[datetime, str]:
    if as_of_arg is not None:
        return parse_iso_utc(as_of_arg, field_name="--as-of"), "cli_as_of"
    if evidence_extracted_at is not None:
        return evidence_extracted_at, "evidence_extracted_at"
    return datetime.now(timezone.utc).replace(microsecond=0), "wall_clock"


def run_audit(
    graph_path: str | Path,
    evidence_path: str | Path,
    as_of: str | None = None,
    policy_pack: str = "default",
    policy_path: str | Path | None = None,
    stale_days: int | None = None,
    max_snapshot_lag_days: int | None = None,
    high_blast_radius: int | None = None,
    baseline_path: str | Path | None = None,
    simulate_impact: list[str] | None = None,
    signing_key: bytes | None = None,
) -> dict[str, Any]:
    """Run the full audit pipeline and return the sealed, deterministic report dict."""
    graph = load_graph(graph_path)
    evidence = load_evidence(evidence_path)
    resolved_policy, waivers = resolve_policy(
        pack_name=policy_pack,
        policy_path=policy_path,
        stale_days_override=stale_days,
        max_snapshot_lag_override=max_snapshot_lag_days,
        high_blast_radius_override=high_blast_radius,
    )
    ref_dt, clock_source = resolve_clock(as_of, evidence.extracted_at)

    baseline_raw = (
        load_json_file(baseline_path, label="baseline") if baseline_path is not None else None
    )

    body = run_all_checks(
        graph=graph,
        evidence=evidence,
        as_of=ref_dt,
        policy=resolved_policy,
        waivers=waivers,
        baseline_raw=baseline_raw,
        simulate_targets=simulate_impact or [],
    )

    inputs_provenance: dict[str, Any] = {
        "graph_sha256": sha256_file(graph_path),
        "evidence_sha256": sha256_file(evidence_path),
    }
    if policy_path is not None:
        inputs_provenance["policy_file_sha256"] = sha256_file(policy_path)
    if baseline_path is not None:
        inputs_provenance["baseline_sha256"] = sha256_file(baseline_path)

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "provenance": {
            "as_of": format_iso_utc(ref_dt),
            "clock_source": clock_source,
            "policy_pack": policy_pack,
            "policy_id": resolved_policy["policy_id"],
            "policy_sha256": sha256_json_object(resolved_policy),
            "resolved_policy": resolved_policy,
            "inputs": inputs_provenance,
            "evidence_meta": evidence.meta,
            "graph_meta": graph.meta,
        },
        **body,
    }
    return seal_report(payload, signing_key=signing_key)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="audit.py",
        description="Mapper W4 — Tamper-evident Snowflake dependency mapper audit kit.",
    )
    ap.add_argument("--graph", help="Dependency graph JSON path")
    ap.add_argument("--evidence", help="Usage evidence JSON path")
    ap.add_argument(
        "--as-of",
        default=None,
        help="Pinned reference UTC timestamp (ISO-8601, e.g. 2026-12-25T00:00:00Z)",
    )
    ap.add_argument(
        "--policy-pack",
        choices=sorted(POLICY_PACKS.keys()),
        default="default",
        help="Built-in policy pack (default: default)",
    )
    ap.add_argument("--policy", default=None, help="Optional custom policy JSON override")
    ap.add_argument("--stale-days", type=int, default=None, help="Override staleness threshold in days")
    ap.add_argument(
        "--max-snapshot-lag-days",
        type=int,
        default=None,
        help="Override maximum allowed evidence snapshot lag in days",
    )
    ap.add_argument(
        "--high-blast-radius",
        type=int,
        default=None,
        help="Override minimum downstream count considered high blast radius",
    )
    ap.add_argument(
        "--baseline",
        default=None,
        help="Prior graph JSON or Mapper W4 audit report JSON for incremental drift check",
    )
    ap.add_argument(
        "--simulate-impact",
        action="append",
        default=[],
        metavar="NODE",
        help="Simulate downstream change impact for NODE (repeatable)",
    )
    ap.add_argument(
        "--signing-key-file",
        default=None,
        help="Optional HMAC-SHA256 signing key file (or set MAPPER_AUDIT_SIGNING_KEY)",
    )
    ap.add_argument("--out-json", default=None, help="Write deterministic JSON audit report here")
    ap.add_argument("--out-md", default=None, help="Write deterministic Markdown audit report here")
    ap.add_argument("--quiet", action="store_true", help="Suppress stdout summary")

    # Verification mode
    ap.add_argument(
        "--verify",
        default=None,
        metavar="REPORT_JSON",
        help="Offline tamper-evidence verification mode for an existing audit JSON report",
    )
    ap.add_argument(
        "--require-signature",
        action="store_true",
        help="In --verify mode, fail if the report does not contain a valid HMAC signature",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)

    try:
        signing_key = load_signing_key(
            key_file=args.signing_key_file,
            env_value=os.environ.get("MAPPER_AUDIT_SIGNING_KEY"),
        )

        if args.verify is not None:
            res = verify_report(
                report_path=args.verify,
                graph_path=args.graph,
                evidence_path=args.evidence,
                policy_path=args.policy,
                baseline_path=args.baseline,
                signing_key=signing_key,
                require_signature=args.require_signature,
            )
            if not args.quiet:
                status = "VERIFIED" if res.valid else "TAMPERED / INVALID"
                print(f"VERIFICATION: {status}")
                for chk in res.checks:
                    mark = "OK" if chk["ok"] else "FAIL"
                    print(f"  [{mark:4s}] {chk['check']}")
                for err in res.errors:
                    print(f"  ERROR: {err}", file=sys.stderr)
            return 0 if res.valid else 3

        if not args.graph or not args.evidence:
            raise InputError("--graph and --evidence are required unless using --verify")

        report = run_audit(
            graph_path=args.graph,
            evidence_path=args.evidence,
            as_of=args.as_of,
            policy_pack=args.policy_pack,
            policy_path=args.policy,
            stale_days=args.stale_days,
            max_snapshot_lag_days=args.max_snapshot_lag_days,
            high_blast_radius=args.high_blast_radius,
            baseline_path=args.baseline,
            simulate_impact=args.simulate_impact,
            signing_key=signing_key,
        )
    except InputError as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2

    if args.out_json:
        out_json = Path(args.out_json)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        with open(out_json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, sort_keys=True)
            fh.write("\n")

    if args.out_md:
        out_md = Path(args.out_md)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        with open(out_md, "w", encoding="utf-8") as fh:
            fh.write(render_markdown(report))

    if not args.quiet:
        sys.stdout.write(render_console(report))

    return int(report["overall"]["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
