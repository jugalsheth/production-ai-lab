"""Deterministic Markdown and console renderers for Mapper W4 audit reports."""

from __future__ import annotations

from typing import Any


def render_console(report: dict[str, Any]) -> str:
    overall = report["overall"]
    prov = report["provenance"]
    integ = report["integrity"]
    lines = [
        f"MAPPER W4 AUDIT REPORT — OVERALL: {overall['verdict']} (exit {overall['exit_code']})",
        f"as_of: {prov['as_of']} (source: {prov['clock_source']}) | policy: {prov['policy_id']}",
        f"report_sha256: {integ['report_sha256']}"
        + (" [HMAC-SIGNED]" if integ.get("signed") else ""),
        "",
        "Checks:",
    ]
    for chk in report["checks"]:
        lines.append(f"  [{chk['verdict']:4s}] {chk['id']:22s} — {chk['one_line']}")

    vc = overall["check_verdict_counts"]
    lines.append("")
    lines.append(
        f"Summary: {vc['PASS']} PASS, {vc['WARN']} WARN, {vc['FAIL']} FAIL, {vc['SKIP']} SKIP"
    )
    sc = overall["summary_counts"]
    lines.append(
        f"Metrics: {sc['graph_nodes']} nodes, {sc['graph_edges']} edges, "
        f"missing_evidence={sc['missing_evidence']}, unmapped_evidence={sc['unmapped_evidence']}, "
        f"stale={sc['stale_objects']}, orphans={sc['orphan_nodes']}, "
        f"risk_amplified={sc['risk_amplified_nodes']}, mean_confidence={sc['mean_confidence']:.4f}"
    )
    return "\n".join(lines) + "\n"


def render_markdown(report: dict[str, Any]) -> str:
    overall = report["overall"]
    prov = report["provenance"]
    integ = report["integrity"]
    sc = overall["summary_counts"]
    vc = overall["check_verdict_counts"]

    lines: list[str] = [
        "# Snowflake Mapper Audit Report (Mapper W4)",
        "",
        f"**Overall Verdict:** `{overall['verdict']}` (exit code `{overall['exit_code']}`)",
        "",
        "## Provenance & Integrity",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Schema version | `{report['schema_version']}` |",
        f"| Reference clock (`as_of`) | `{prov['as_of']}` (`{prov['clock_source']}`) |",
        f"| Policy | `{prov['policy_id']}` (pack: `{prov['policy_pack']}`, sha256: `{prov['policy_sha256'][:16]}...`) |",
        f"| Graph SHA-256 | `{prov['inputs']['graph_sha256']}` |",
        f"| Evidence SHA-256 | `{prov['inputs']['evidence_sha256']}` |",
    ]
    if prov["inputs"].get("baseline_sha256"):
        lines.append(f"| Baseline SHA-256 | `{prov['inputs']['baseline_sha256']}` |")
    if prov["inputs"].get("policy_file_sha256"):
        lines.append(f"| Policy File SHA-256 | `{prov['inputs']['policy_file_sha256']}` |")
    lines.append(f"| Report SHA-256 | `{integ['report_sha256']}` |")
    lines.append(
        f"| HMAC Attestation | `{'signed' if integ.get('signed') else 'unsigned'}` |"
    )

    lines.extend(
        [
            "",
            "## Executive Summary",
            "",
            f"- **Checks:** `{vc['PASS']}` PASS, `{vc['WARN']}` WARN, `{vc['FAIL']}` FAIL, `{vc['SKIP']}` SKIP",
            f"- **Graph:** `{sc['graph_nodes']}` nodes, `{sc['graph_edges']}` edges",
            f"- **Coverage:** `{sc['missing_evidence']}` missing-evidence node(s), `{sc['unmapped_evidence']}` unmapped evidence entry(ies), `{sc['domain_ambiguities']}` domain ambiguity(ies)",
            f"- **Staleness & Orphans:** `{sc['stale_objects']}` stale/never-used object(s), `{sc['orphan_nodes']}` orphan node(s)",
            f"- **Structure & Risk:** `{sc['dangling_edges']}` dangling edge(s), `{sc['cycles']}` cycle(s), `{sc['risk_amplified_nodes']}` risk-amplified high-blast-radius node(s)",
            f"- **Lineage Confidence:** mean `{sc['mean_confidence']:.4f}`",
            f"- **Waivers:** `{sc['active_waivers']}` active, `{sc['expired_waivers']}` expired",
            "",
            "## Check Verdicts",
            "",
            "| Check | Verdict | Summary |",
            "| --- | --- | --- |",
        ]
    )
    for chk in report["checks"]:
        lines.append(f"| `{chk['id']}` | **{chk['verdict']}** | {chk['one_line']} |")

    # Detailed Findings for every check that has findings or waived findings
    non_empty = [
        c for c in report["checks"] if c.get("findings") or c.get("waived_findings")
    ]
    if non_empty:
        lines.extend(["", "## Detailed Findings"])
        for chk in non_empty:
            lines.extend(["", f"### `{chk['id']}` ({chk['verdict']})"])
            for f in chk.get("findings", []):
                lines.append(f"- {_format_finding(chk['id'], f)}")
            if chk.get("waived_findings"):
                lines.append("")
                lines.append("**Waived findings (active waivers):**")
                for wf in chk["waived_findings"]:
                    w = wf["waiver"]
                    lines.append(
                        f"- `{wf.get('object', '<unknown>')}` waived until `{w['expires_at']}` "
                        f"by `{w['owner']}` — {w['reason']}"
                    )

    # Node Confidence & Blast Radius Table
    if report.get("node_scores"):
        lines.extend(
            [
                "",
                "## Node Confidence & Blast Radius",
                "",
                "| Object | Criticality | Confidence | Recency | Volume | Upstream | Structure | Up | Down | Age (d) |",
                "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
        )
        for n in report["node_scores"]:
            obj_lbl = (
                f"{n['object']} ({n['domain']})"
                if n.get("domain") and n["domain"] != "Unknown"
                else n["object"]
            )
            f = n["factors"]
            age_str = f"{n['age_days']:.2f}" if n["age_days"] is not None else "n/a"
            lines.append(
                f"| `{obj_lbl}` | {n['criticality']} | {n['confidence_score']:.4f} | "
                f"{f['recency']:.2f} | {f['volume']:.2f} | {f['upstream_completeness']:.2f} | "
                f"{f['structural']:.2f} | {n['upstream_count']} | {n['downstream_count']} | {age_str} |"
            )

    # Change-Impact Simulation
    if report.get("impact_simulation"):
        lines.extend(["", "## Change-Impact Simulation"])
        for sim in report["impact_simulation"]:
            tgt = sim["target"]["object"]
            lines.extend(
                [
                    "",
                    f"### Target: `{tgt}`",
                    f"- Direct dependents (1 hop): `{sim['direct_dependents']}`",
                    f"- Total downstream blast radius: `{sim['total_downstream']}` "
                    f"(`{sim['active_downstream']}` active, `{sim['critical_downstream']}` high/critical)",
                ]
            )
            for aff in sim["affected_nodes"]:
                lines.append(
                    f"  - hop {aff['hops']}: `{aff['object']}` "
                    f"(criticality={aff['criticality']}, active={aff['active_evidence']}, "
                    f"confidence={aff['confidence_score']:.4f})"
                )

    # Drift section
    if report.get("drift") is not None:
        d = report["drift"]
        lines.extend(
            [
                "",
                "## Baseline Drift Summary",
                "",
                f"- Baseline type: `{d['baseline_type']}`",
                f"- Added nodes ({len(d['added_nodes'])}): {', '.join(f'`{x}`' for x in d['added_nodes']) or 'none'}",
                f"- Removed nodes ({len(d['removed_nodes'])}): {', '.join(f'`{x}`' for x in d['removed_nodes']) or 'none'}",
                f"- Added edges: `{len(d['added_edges'])}` | Removed edges: `{len(d['removed_edges'])}`",
                f"- Node churn ratio: `{d['churn_ratio']:.2%}`",
            ]
        )
        if d.get("confidence_delta") is not None:
            lines.append(f"- Mean confidence delta: `{d['confidence_delta']:+.4f}`")
        if d.get("verdict_transitions"):
            lines.append("- Worsened checks:")
            for vt in d["verdict_transitions"]:
                lines.append(f"  - `{vt['check']}`: `{vt['from']}` -> `{vt['to']}`")

    lines.extend(
        [
            "",
            "## Scope & Non-Deletion Claim",
            "",
            f"> {overall['non_deletion_claim']}",
            "",
        ]
    )
    return "\n".join(lines)


def _format_finding(check_id: str, f: dict[str, Any]) -> str:
    if check_id == "evidence_integrity":
        return f"`{f['code']}` on `{f['object']}`: {f['detail']}"
    if check_id == "coverage":
        if f.get("kind") == "domain_ambiguity":
            return (
                f"`domain_ambiguity` on `{f['object']}` "
                f"(domains: {', '.join(f['candidate_domains'])}) — {f['reason']}"
            )
        return f"`{f['kind']}`: `{f['object']}` — {f['reason']}"
    if check_id == "staleness":
        if f.get("kind") == "never_used":
            return f"`never_used`: `{f['object']}` (call_count=0, last_used=null)"
        return (
            f"`stale`: `{f['object']}` — age `{f['age_days']}d` "
            f"(last_used `{f['last_used']}`, threshold `{f['threshold_days']}d`)"
        )
    if check_id == "orphans":
        return f"`orphan`: `{f['object']}` (in_degree=0, out_degree=0)"
    if check_id == "structural_integrity":
        kind = f["kind"]
        if kind == "directed_cycle":
            chain = " -> ".join(n["object"] for n in f["nodes"])
            return f"`directed_cycle` (length {f['length']}): `{chain} -> {f['nodes'][0]['object']}`"
        if kind == "dangling_edge":
            return (
                f"`dangling_edge`: `{f['source']}` -[{f['relation']}]-> `{f['target']}` "
                f"(undeclared: {', '.join(f['missing_endpoints'])})"
            )
        if kind in ("self_loop", "duplicate_edge"):
            return f"`{kind}`: `{f['source']}` -[{f['relation']}]-> `{f['target']}`"
        return f"`{kind}`: `{f.get('object', '')}`"
    if check_id == "lineage_confidence":
        return (
            f"`{f['object']}` score `{f['confidence_score']:.4f}` < floor `{f['node_floor']:.2f}` "
            f"(downstream={f['downstream_count']}, criticality={f['criticality']})"
        )
    if check_id == "blast_radius_risk":
        reasons = ", ".join(f["risk_reasons"])
        return (
            f"`{f['object']}` feeds `{f['downstream_count']}` downstream node(s) "
            f"while carrying risk: `{reasons}`"
        )
    if check_id == "waiver_hygiene":
        return (
            f"expired waiver for `{f['node']}` on `{f['check']}` "
            f"(expired `{f['expires_at']}`, owner `{f['owner']}`)"
        )
    if check_id == "graph_drift":
        if f.get("kind") == "blast_radius_expansion":
            return (
                f"`blast_radius_expansion` on `{f['object']}`: "
                f"`{f['baseline_downstream']}` -> `{f['current_downstream']}` downstream"
            )
        return f"`{f['kind']}`: `{f['object']}`"
    return str(f)
