"""Core audit checks, lineage confidence scoring, blast-radius analysis,
change-impact simulation, and baseline drift diffing for Mapper W4.

All algorithms are deterministic, stdlib-only, and produce itemized findings
so an auditor can verify every count and score by hand.
"""

from __future__ import annotations

import sys
from collections import defaultdict, deque
from datetime import datetime
from typing import Any

from models import (
    EdgeRecord,
    EvidenceData,
    EvidenceEntry,
    GraphData,
    InputError,
    NodeKey,
    format_iso_utc,
    parse_graph_dict,
)
from policy import Waiver, match_active_waiver

VERDICT_RANK = {"SKIP": 0, "PASS": 1, "WARN": 2, "FAIL": 3}


def _worst_verdict(verdicts: list[str]) -> str:
    if not verdicts:
        return "PASS"
    return max(verdicts, key=lambda v: VERDICT_RANK.get(v, 0))


def _node_ref(key: NodeKey, show_domain: bool) -> dict[str, str]:
    out = {"object": key.name}
    if show_domain or key.domain != "Unknown":
        out["domain"] = key.domain
    return out


def _edge_ref(edge: EdgeRecord, show_domain: bool) -> dict[str, str]:
    out: dict[str, str] = {
        "source": edge.source.name,
        "target": edge.target.name,
        "relation": edge.relation,
    }
    if show_domain or edge.source.domain != "Unknown" or edge.target.domain != "Unknown":
        out["source_domain"] = edge.source.domain
        out["target_domain"] = edge.target.domain
    return out


def _match_evidence(
    graph: GraphData, evidence: EvidenceData
) -> tuple[
    dict[NodeKey, EvidenceEntry],
    list[NodeKey],
    list[EvidenceEntry],
    list[dict[str, Any]],
]:
    """Domain-aware evidence matching.

    Returns:
      matched: node -> evidence entry
      missing_evidence: graph nodes with no matched evidence (excluding ambiguous)
      unmapped_evidence: evidence entries matching no graph node
      ambiguities: flat evidence entries matching >1 domain in the graph
    """
    by_name = graph.nodes_by_name()
    matched: dict[NodeKey, EvidenceEntry] = {}
    unmapped: list[EvidenceEntry] = []
    ambiguities: list[dict[str, Any]] = []
    ambiguous_nodes: set[NodeKey] = set()

    for entry in evidence.entries:
        if entry.domain != "Unknown":
            target_key = NodeKey(entry.object_name, entry.domain)
            if target_key in graph.nodes:
                matched[target_key] = entry
            elif (
                not graph.has_explicit_domains
                and NodeKey(entry.object_name, "Unknown") in graph.nodes
            ):
                matched[NodeKey(entry.object_name, "Unknown")] = entry
            else:
                unmapped.append(entry)
        else:
            candidates = by_name.get(entry.object_name, [])
            if len(candidates) == 1:
                matched[candidates[0]] = entry
            elif len(candidates) > 1:
                ambiguities.append(
                    {
                        "object": entry.object_name,
                        "candidate_domains": sorted(c.domain for c in candidates),
                        "reason": (
                            "flat usage evidence without domain matches multiple graph domains; "
                            "refusing to guess which object owns the evidence"
                        ),
                    }
                )
                ambiguous_nodes.update(candidates)
            else:
                unmapped.append(entry)

    missing = sorted(
        k for k in graph.nodes if k not in matched and k not in ambiguous_nodes
    )
    unmapped.sort(key=lambda e: (e.object_name, e.domain))
    ambiguities.sort(key=lambda a: a["object"])
    return matched, missing, unmapped, ambiguities


def _build_dependency_adjacency(
    graph: GraphData,
) -> tuple[
    dict[NodeKey, set[NodeKey]],
    dict[NodeKey, set[NodeKey]],
    dict[NodeKey, int],
    dict[NodeKey, int],
    list[EdgeRecord],
    list[EdgeRecord],
    list[EdgeRecord],
    list[tuple[NodeKey, NodeKey]],
]:
    """Construct dependency direction maps and structural anomalies."""
    dep_out: dict[NodeKey, set[NodeKey]] = {k: set() for k in graph.nodes}
    dep_in: dict[NodeKey, set[NodeKey]] = {k: set() for k in graph.nodes}
    raw_in_deg: dict[NodeKey, int] = {k: 0 for k in graph.nodes}
    raw_out_deg: dict[NodeKey, int] = {k: 0 for k in graph.nodes}

    dangling: list[EdgeRecord] = []
    self_loops: list[EdgeRecord] = []
    duplicates: list[EdgeRecord] = []
    seen_edges: set[EdgeRecord] = set()

    reads_by_src: dict[NodeKey, set[NodeKey]] = defaultdict(set)
    writes_by_src: dict[NodeKey, set[NodeKey]] = defaultdict(set)

    for edge in graph.edges:
        if edge in seen_edges:
            duplicates.append(edge)
            continue
        seen_edges.add(edge)

        if edge.source not in graph.nodes or edge.target not in graph.nodes:
            dangling.append(edge)
            continue

        if edge.source == edge.target:
            self_loops.append(edge)
            raw_out_deg[edge.source] += 1
            raw_in_deg[edge.target] += 1
            continue

        raw_out_deg[edge.source] += 1
        raw_in_deg[edge.target] += 1

        if edge.relation == "reads":
            reads_by_src[edge.source].add(edge.target)
        elif edge.relation == "writes":
            writes_by_src[edge.source].add(edge.target)

        if edge.relation in ("depends_on", "reads"):
            # source depends on target -> target's downstream includes source
            dep_out[edge.target].add(edge.source)
            dep_in[edge.source].add(edge.target)
        else:
            # writes / feeds: target depends on source -> source's downstream includes target
            dep_out[edge.source].add(edge.target)
            dep_in[edge.target].add(edge.source)

    # W2-compatible read-modify-write detection (actor both reads and writes same target).
    rmw_pairs: list[tuple[NodeKey, NodeKey]] = []
    for actor in sorted(reads_by_src):
        for tgt in sorted(reads_by_src[actor] & writes_by_src.get(actor, set())):
            rmw_pairs.append((actor, tgt))

    return (
        dep_out,
        dep_in,
        raw_in_deg,
        raw_out_deg,
        dangling,
        self_loops,
        duplicates,
        rmw_pairs,
    )


def _find_cycles(
    nodes: list[NodeKey],
    dep_out: dict[NodeKey, set[NodeKey]],
    rmw_pairs: list[tuple[NodeKey, NodeKey]],
    max_cycle_length: int = 20,
) -> list[list[NodeKey]]:
    """Canonicalized elementary directed cycles over dependency edges (excluding RMW pairs)."""
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 10000))
    rmw_edge_set = {(t, a) for a, t in rmw_pairs} | {(a, t) for a, t in rmw_pairs}
    sorted_nodes = sorted(nodes)
    adjacency = {
        n: sorted(t for t in dep_out.get(n, set()) if (n, t) not in rmw_edge_set)
        for n in sorted_nodes
    }

    cycles: set[tuple[NodeKey, ...]] = set()
    for start in sorted_nodes:
        stack = [start]
        on_stack = {start}

        def dfs(current: NodeKey) -> None:
            for nxt in adjacency[current]:
                if nxt == start:
                    if len(stack) > 1:
                        cycles.add(tuple(stack))
                elif (
                    nxt not in on_stack
                    and nxt > start
                    and len(stack) < max_cycle_length
                ):
                    on_stack.add(nxt)
                    stack.append(nxt)
                    dfs(nxt)
                    stack.pop()
                    on_stack.discard(nxt)

        dfs(start)
    return [list(c) for c in sorted(cycles)]


def _bfs_hops(start: NodeKey, adj: dict[NodeKey, set[NodeKey]]) -> dict[NodeKey, int]:
    """Shortest hop distance to all reachable nodes excluding start."""
    hops: dict[NodeKey, int] = {}
    queue: deque[tuple[NodeKey, int]] = deque()
    for nxt in sorted(adj.get(start, set())):
        if nxt != start:
            hops[nxt] = 1
            queue.append((nxt, 1))
    while queue:
        cur, dist = queue.popleft()
        for nxt in sorted(adj.get(cur, set())):
            if nxt != start and nxt not in hops:
                hops[nxt] = dist + 1
                queue.append((nxt, dist + 1))
    return hops


def _compute_confidence_score(
    node: NodeKey,
    entry: EvidenceEntry | None,
    age_days: float | None,
    stale_days: int,
    upstream_nodes: set[NodeKey],
    healthy_nodes: set[NodeKey],
    in_cycle: bool,
    is_orphan: bool,
    is_ambiguous: bool,
) -> dict[str, Any]:
    """Transparent 4-factor confidence score in [0.0, 1.0]."""
    has_corrupt_evidence = entry is not None and bool(entry.anomalies)

    # 1. Recency (weight 0.40)
    if entry is None or has_corrupt_evidence or age_days is None or age_days < 0:
        recency = 0.0
    elif stale_days == 0:
        recency = 1.0 if age_days == 0 else 0.0
    elif age_days <= stale_days:
        recency = 1.0 - 0.5 * (age_days / float(stale_days))
    else:
        recency = max(0.0, 0.5 * (1.0 - (age_days - stale_days) / float(stale_days)))

    # 2. Observation volume (weight 0.20)
    if entry is None or has_corrupt_evidence or entry.call_count is None or entry.call_count <= 0:
        volume = 0.0
    elif entry.call_count >= 10:
        volume = 1.0
    else:
        volume = 0.3 + 0.7 * ((entry.call_count - 1) / 9.0)

    # 3. Upstream completeness propagation (weight 0.25)
    if not upstream_nodes:
        upstream_score = 1.0 if node in healthy_nodes else 0.5
    else:
        healthy_up = sum(1 for u in upstream_nodes if u in healthy_nodes)
        upstream_score = healthy_up / float(len(upstream_nodes))

    # 4. Structural health (weight 0.15)
    structural = 1.0
    if in_cycle:
        structural -= 0.5
    if is_ambiguous:
        structural -= 0.5
    if is_orphan:
        structural -= 0.3
    structural = max(0.0, min(1.0, structural))

    total = round(
        0.40 * recency + 0.20 * volume + 0.25 * upstream_score + 0.15 * structural,
        4,
    )
    return {
        "score": total,
        "factors": {
            "recency": round(recency, 4),
            "volume": round(volume, 4),
            "upstream_completeness": round(upstream_score, 4),
            "structural": round(structural, 4),
        },
    }


def _extract_baseline_state(
    baseline_raw: Any,
) -> tuple[GraphData, dict[str, Any] | None]:
    """Load baseline as either a prior W4 audit report or a raw graph JSON."""
    if not isinstance(baseline_raw, dict):
        raise InputError("baseline file must be a JSON object")
    if "graph_snapshot" in baseline_raw and "checks" in baseline_raw:
        graph = parse_graph_dict(baseline_raw["graph_snapshot"])
        return graph, baseline_raw
    graph = parse_graph_dict(baseline_raw)
    return graph, None


def run_all_checks(
    graph: GraphData,
    evidence: EvidenceData,
    as_of: datetime,
    policy: dict[str, Any],
    waivers: list[Waiver],
    baseline_raw: Any | None = None,
    simulate_targets: list[str] | None = None,
) -> dict[str, Any]:
    """Execute all 9 checks, node scoring, impact simulation, and optional drift diff."""
    show_domain = graph.has_explicit_domains
    stale_days = int(policy["stale_days"])
    max_lag = int(policy["max_snapshot_lag_days"])
    warn_lag = int(policy["warn_snapshot_lag_days"])
    high_blast_min = int(policy["high_blast_radius_min"])
    thresholds = policy["thresholds"]

    # ------------------------------------------------------------------
    # 1. EVIDENCE INTEGRITY & SNAPSHOT FRESHNESS
    # ------------------------------------------------------------------
    integrity_errors: list[dict[str, Any]] = list(evidence.global_anomalies)
    integrity_warnings: list[dict[str, Any]] = []
    snapshot_lag_days: float | None = None

    if evidence.extracted_at is not None:
        lag_sec = (as_of - evidence.extracted_at).total_seconds()
        snapshot_lag_days = round(lag_sec / 86400.0, 2)
        if lag_sec < 0:
            integrity_errors.append(
                {
                    "code": "future_extracted_at",
                    "object": "<evidence.meta>",
                    "domain": "Meta",
                    "detail": (
                        f"evidence meta.extracted_at ({format_iso_utc(evidence.extracted_at)}) "
                        f"is after reference clock as_of ({format_iso_utc(as_of)})"
                    ),
                }
            )
        elif snapshot_lag_days > max_lag:
            integrity_errors.append(
                {
                    "code": "stale_evidence_snapshot",
                    "object": "<evidence.meta>",
                    "domain": "Meta",
                    "detail": (
                        f"evidence snapshot is {snapshot_lag_days} days old "
                        f"(exceeds max_snapshot_lag_days={max_lag})"
                    ),
                }
            )
        elif snapshot_lag_days > warn_lag:
            integrity_warnings.append(
                {
                    "code": "aging_evidence_snapshot",
                    "object": "<evidence.meta>",
                    "domain": "Meta",
                    "detail": (
                        f"evidence snapshot is {snapshot_lag_days} days old "
                        f"(exceeds warn_snapshot_lag_days={warn_lag})"
                    ),
                }
            )

    for entry in evidence.entries:
        for anom in entry.anomalies:
            integrity_errors.append(anom)
        if entry.last_used is not None and entry.last_used > as_of:
            anom = {
                "code": "future_timestamp",
                "object": entry.object_name,
                "domain": entry.domain,
                "detail": (
                    f"last_used ({format_iso_utc(entry.last_used)}) is in the future "
                    f"relative to as_of ({format_iso_utc(as_of)})"
                ),
            }
            entry.anomalies.append(anom)
            integrity_errors.append(anom)

    integrity_errors.sort(key=lambda x: (x["code"], x["object"], x.get("domain", "")))
    integrity_warnings.sort(key=lambda x: (x["code"], x["object"], x.get("domain", "")))

    ei_thr = thresholds["evidence_integrity"]
    if len(integrity_errors) >= ei_thr["fail_at"]:
        ei_verdict = "FAIL"
    elif len(integrity_errors) >= ei_thr["warn_at"] or integrity_warnings:
        ei_verdict = "WARN"
    else:
        ei_verdict = "PASS"

    check_evidence_integrity = {
        "id": "evidence_integrity",
        "verdict": ei_verdict,
        "one_line": (
            f"{ei_verdict}: {len(integrity_errors)} integrity error(s), "
            f"{len(integrity_warnings)} warning(s)"
            + (
                f", snapshot lag {snapshot_lag_days}d"
                if snapshot_lag_days is not None
                else ""
            )
        ),
        "counts": {
            "errors": len(integrity_errors),
            "warnings": len(integrity_warnings),
            "snapshot_lag_days": snapshot_lag_days,
        },
        "thresholds": {
            **ei_thr,
            "warn_snapshot_lag_days": warn_lag,
            "max_snapshot_lag_days": max_lag,
        },
        "findings": integrity_errors + integrity_warnings,
        "waived_findings": [],
    }

    # ------------------------------------------------------------------
    # 2. COVERAGE (bidirectional + domain ambiguity)
    # ------------------------------------------------------------------
    matched_evidence, missing_nodes, unmapped_entries, domain_ambiguities = _match_evidence(
        graph, evidence
    )
    ambiguous_name_set = {a["object"] for a in domain_ambiguities}

    cov_missing_active: list[dict[str, Any]] = []
    cov_waived: list[dict[str, Any]] = []
    for key in missing_nodes:
        rec = {
            "kind": "missing_evidence",
            **_node_ref(key, show_domain),
            "reason": "graph node has no matching usage evidence",
        }
        w = match_active_waiver(key.name, "coverage", waivers, as_of)
        if w is not None:
            cov_waived.append({**rec, "waiver": w.to_dict(as_of)})
        else:
            cov_missing_active.append(rec)

    cov_unmapped_active: list[dict[str, Any]] = []
    for entry in unmapped_entries:
        rec = {
            "kind": "unmapped_evidence",
            "object": entry.object_name,
            **({"domain": entry.domain} if show_domain or entry.domain != "Unknown" else {}),
            "reason": "usage evidence entry has no matching graph node",
        }
        w = match_active_waiver(entry.object_name, "coverage", waivers, as_of)
        if w is not None:
            cov_waived.append({**rec, "waiver": w.to_dict(as_of)})
        else:
            cov_unmapped_active.append(rec)

    cov_ambig_findings = [
        {"kind": "domain_ambiguity", **a} for a in domain_ambiguities
    ]

    cov_thr = thresholds["coverage"]
    cov_verdict = "PASS"
    if (
        len(cov_missing_active) >= cov_thr["missing_evidence_fail_at"]
        or len(cov_unmapped_active) >= cov_thr["unmapped_evidence_fail_at"]
        or len(cov_ambig_findings) >= cov_thr["domain_ambiguity_fail_at"]
    ):
        cov_verdict = "FAIL"
    elif (
        len(cov_missing_active) >= cov_thr["missing_evidence_warn_at"]
        or len(cov_unmapped_active) >= cov_thr["unmapped_evidence_warn_at"]
    ):
        cov_verdict = "WARN"

    check_coverage = {
        "id": "coverage",
        "verdict": cov_verdict,
        "one_line": (
            f"{cov_verdict}: {len(cov_missing_active)} graph node(s) missing evidence, "
            f"{len(cov_unmapped_active)} unmapped evidence entry(ies), "
            f"{len(cov_ambig_findings)} domain ambiguity(ies)"
        ),
        "counts": {
            "graph_nodes": len(graph.nodes),
            "evidence_entries": len(evidence.entries),
            "covered_nodes": len(matched_evidence),
            "missing_evidence": len(cov_missing_active),
            "unmapped_evidence": len(cov_unmapped_active),
            "domain_ambiguities": len(cov_ambig_findings),
            "waived": len(cov_waived),
        },
        "thresholds": cov_thr,
        "findings": cov_missing_active + cov_unmapped_active + cov_ambig_findings,
        "waived_findings": cov_waived,
    }

    # ------------------------------------------------------------------
    # 3. STALENESS (pinned against --as-of)
    # ------------------------------------------------------------------
    node_ages: dict[NodeKey, float | None] = {}
    stale_nodes_set: set[NodeKey] = set()
    stale_active: list[dict[str, Any]] = []
    stale_waived: list[dict[str, Any]] = []
    never_used_active: list[dict[str, Any]] = []

    for key in sorted(graph.nodes):
        entry = matched_evidence.get(key)
        if entry is None:
            node_ages[key] = None
            continue
        if entry.last_used is None:
            node_ages[key] = None
            if entry.call_count == 0 and not entry.anomalies:
                rec = {
                    "kind": "never_used",
                    **_node_ref(key, show_domain),
                    "last_used": None,
                    "age_days": None,
                    "call_count": 0,
                    "reason": "explicitly recorded with 0 calls and no last_used timestamp",
                }
                w = match_active_waiver(key.name, "staleness", waivers, as_of)
                if w is not None:
                    stale_waived.append({**rec, "waiver": w.to_dict(as_of)})
                else:
                    never_used_active.append(rec)
                    stale_nodes_set.add(key)
            continue

        delta_sec = (as_of - entry.last_used).total_seconds()
        age_days = round(delta_sec / 86400.0, 2)
        node_ages[key] = age_days
        if delta_sec > stale_days * 86400.0:
            rec = {
                "kind": "stale",
                **_node_ref(key, show_domain),
                "last_used": format_iso_utc(entry.last_used),
                "age_days": age_days,
                "call_count": entry.call_count,
                "threshold_days": stale_days,
            }
            w = match_active_waiver(key.name, "staleness", waivers, as_of)
            if w is not None:
                stale_waived.append({**rec, "waiver": w.to_dict(as_of)})
            else:
                stale_active.append(rec)
                stale_nodes_set.add(key)

    stale_total = len(stale_active) + len(never_used_active)
    st_thr = thresholds["staleness"]
    if stale_total >= st_thr["fail_at"]:
        st_verdict = "FAIL"
    elif stale_total >= st_thr["warn_at"]:
        st_verdict = "WARN"
    else:
        st_verdict = "PASS"

    check_staleness = {
        "id": "staleness",
        "verdict": st_verdict,
        "one_line": (
            f"{st_verdict}: {len(stale_active)} stale object(s) (>{stale_days}d), "
            f"{len(never_used_active)} never-used object(s)"
        ),
        "counts": {
            "stale": len(stale_active),
            "never_used": len(never_used_active),
            "total_flagged": stale_total,
            "waived": len(stale_waived),
        },
        "thresholds": {"stale_days": stale_days, **st_thr},
        "findings": stale_active + never_used_active,
        "waived_findings": stale_waived,
    }

    # ------------------------------------------------------------------
    # 4 & 5. ORPHANS + STRUCTURAL INTEGRITY
    # ------------------------------------------------------------------
    (
        dep_out,
        dep_in,
        raw_in_deg,
        raw_out_deg,
        dangling_edges,
        self_loops,
        duplicate_edges,
        rmw_pairs,
    ) = _build_dependency_adjacency(graph)

    orphan_keys = sorted(
        k for k in graph.nodes if raw_in_deg[k] == 0 and raw_out_deg[k] == 0
    )
    orphan_set = set(orphan_keys)
    orphan_active: list[dict[str, Any]] = []
    orphan_waived: list[dict[str, Any]] = []
    for key in orphan_keys:
        rec = {
            "kind": "orphan",
            **_node_ref(key, show_domain),
            "in_degree": 0,
            "out_degree": 0,
            "reason": "graph node has no incoming and no outgoing edges",
        }
        w = match_active_waiver(key.name, "orphans", waivers, as_of)
        if w is not None:
            orphan_waived.append({**rec, "waiver": w.to_dict(as_of)})
        else:
            orphan_active.append(rec)

    or_thr = thresholds["orphans"]
    if len(orphan_active) >= or_thr["fail_at"]:
        or_verdict = "FAIL"
    elif len(orphan_active) >= or_thr["warn_at"]:
        or_verdict = "WARN"
    else:
        or_verdict = "PASS"

    check_orphans = {
        "id": "orphans",
        "verdict": or_verdict,
        "one_line": f"{or_verdict}: {len(orphan_active)} orphan node(s) with 0 incoming and 0 outgoing edges",
        "counts": {
            "orphans": len(orphan_active),
            "waived": len(orphan_waived),
        },
        "thresholds": or_thr,
        "findings": orphan_active,
        "waived_findings": orphan_waived,
    }

    cycles = _find_cycles(list(graph.nodes.keys()), dep_out, rmw_pairs)
    cycle_node_set = {n for cyc in cycles for n in cyc}

    struct_findings: list[dict[str, Any]] = []
    for edge in sorted(dangling_edges, key=lambda e: (e.source, e.target, e.relation)):
        missing_eps = []
        if edge.source not in graph.nodes:
            missing_eps.append(edge.source.name)
        if edge.target not in graph.nodes:
            missing_eps.append(edge.target.name)
        struct_findings.append(
            {
                "kind": "dangling_edge",
                **_edge_ref(edge, show_domain),
                "missing_endpoints": missing_eps,
            }
        )
    for edge in sorted(self_loops, key=lambda e: (e.source, e.relation)):
        struct_findings.append({"kind": "self_loop", **_edge_ref(edge, show_domain)})
    for cyc in cycles:
        struct_findings.append(
            {
                "kind": "directed_cycle",
                "length": len(cyc),
                "nodes": [_node_ref(n, show_domain) for n in cyc],
            }
        )
    for edge in sorted(duplicate_edges, key=lambda e: (e.source, e.target, e.relation)):
        struct_findings.append({"kind": "duplicate_edge", **_edge_ref(edge, show_domain)})
    for dup_node in graph.duplicate_nodes:
        struct_findings.append(
            {"kind": "duplicate_node", **_node_ref(dup_node, show_domain)}
        )

    si_thr = thresholds["structural_integrity"]
    if (
        len(dangling_edges) >= si_thr["dangling_fail_at"]
        or len(cycles) >= si_thr["cycle_fail_at"]
        or len(self_loops) >= si_thr["self_loop_fail_at"]
    ):
        si_verdict = "FAIL"
    elif len(duplicate_edges) >= si_thr["duplicate_edge_warn_at"] or graph.duplicate_nodes:
        si_verdict = "WARN"
    else:
        si_verdict = "PASS"

    check_structural = {
        "id": "structural_integrity",
        "verdict": si_verdict,
        "one_line": (
            f"{si_verdict}: {len(dangling_edges)} dangling edge(s), {len(cycles)} cycle(s), "
            f"{len(self_loops)} self-loop(s), {len(duplicate_edges)} duplicate edge(s)"
        ),
        "counts": {
            "dangling_edges": len(dangling_edges),
            "cycles": len(cycles),
            "self_loops": len(self_loops),
            "duplicate_edges": len(duplicate_edges),
            "duplicate_nodes": len(graph.duplicate_nodes),
            "read_modify_write_pairs": len(rmw_pairs),
        },
        "thresholds": si_thr,
        "findings": struct_findings,
        "waived_findings": [],
    }

    # ------------------------------------------------------------------
    # 6 & 7. LINEAGE CONFIDENCE SCORING + BLAST-RADIUS RISK AMPLIFICATION
    # ------------------------------------------------------------------
    healthy_nodes: set[NodeKey] = set()
    for key in graph.nodes:
        entry = matched_evidence.get(key)
        age = node_ages.get(key)
        if (
            entry is not None
            and not entry.anomalies
            and age is not None
            and 0 <= age <= stale_days
        ):
            healthy_nodes.add(key)

    upstream_map: dict[NodeKey, dict[NodeKey, int]] = {}
    downstream_map: dict[NodeKey, dict[NodeKey, int]] = {}
    for key in sorted(graph.nodes):
        upstream_map[key] = _bfs_hops(key, dep_in)
        downstream_map[key] = _bfs_hops(key, dep_out)

    node_scores: list[dict[str, Any]] = []
    node_score_by_key: dict[NodeKey, float] = {}
    for key in sorted(graph.nodes):
        entry = matched_evidence.get(key)
        age = node_ages.get(key)
        up_keys = set(upstream_map[key].keys())
        down_keys = set(downstream_map[key].keys())
        conf = _compute_confidence_score(
            node=key,
            entry=entry,
            age_days=age,
            stale_days=stale_days,
            upstream_nodes=up_keys,
            healthy_nodes=healthy_nodes,
            in_cycle=key in cycle_node_set,
            is_orphan=key in orphan_set,
            is_ambiguous=key.name in ambiguous_name_set,
        )
        node_score_by_key[key] = conf["score"]
        node_scores.append(
            {
                **_node_ref(key, show_domain),
                "criticality": graph.nodes[key].criticality,
                "confidence_score": conf["score"],
                "factors": conf["factors"],
                "upstream_count": len(up_keys),
                "downstream_count": len(down_keys),
                "age_days": age,
                "call_count": entry.call_count if entry is not None else None,
            }
        )

    mean_conf = (
        round(sum(n["confidence_score"] for n in node_scores) / len(node_scores), 4)
        if node_scores
        else 1.0
    )
    lc_thr = thresholds["lineage_confidence"]
    node_floor = float(lc_thr["node_floor"])

    low_conf_findings: list[dict[str, Any]] = []
    low_conf_waived: list[dict[str, Any]] = []
    critical_low_count = 0

    for item in node_scores:
        if item["confidence_score"] < node_floor:
            is_critical_or_high_br = (
                item["criticality"] in ("high", "critical")
                or item["downstream_count"] >= high_blast_min
            )
            rec = {
                "kind": "low_confidence_node",
                "object": item["object"],
                **({"domain": item["domain"]} if "domain" in item else {}),
                "confidence_score": item["confidence_score"],
                "node_floor": node_floor,
                "downstream_count": item["downstream_count"],
                "criticality": item["criticality"],
                "factors": item["factors"],
            }
            w = match_active_waiver(item["object"], "lineage_confidence", waivers, as_of)
            if w is not None:
                low_conf_waived.append({**rec, "waiver": w.to_dict(as_of)})
            else:
                low_conf_findings.append(rec)
                if is_critical_or_high_br:
                    critical_low_count += 1

    if (
        mean_conf < float(lc_thr["mean_fail_below"])
        or critical_low_count >= int(lc_thr["critical_low_confidence_fail_at"])
    ):
        lc_verdict = "FAIL"
    elif (
        mean_conf < float(lc_thr["mean_warn_below"])
        or len(low_conf_findings) >= int(lc_thr["low_confidence_warn_at"])
    ):
        lc_verdict = "WARN"
    else:
        lc_verdict = "PASS"

    check_confidence = {
        "id": "lineage_confidence",
        "verdict": lc_verdict,
        "one_line": (
            f"{lc_verdict}: mean confidence {mean_conf:.4f}, "
            f"{len(low_conf_findings)} node(s) below floor {node_floor:.2f} "
            f"({critical_low_count} critical/high-blast-radius)"
        ),
        "counts": {
            "mean_confidence": mean_conf,
            "below_floor": len(low_conf_findings),
            "critical_below_floor": critical_low_count,
            "waived": len(low_conf_waived),
        },
        "thresholds": lc_thr,
        "findings": low_conf_findings,
        "waived_findings": low_conf_waived,
    }

    # Blast-radius risk amplification
    br_findings: list[dict[str, Any]] = []
    br_waived: list[dict[str, Any]] = []
    largest_br_node: NodeKey | None = None
    largest_br_count = -1

    for key in sorted(graph.nodes):
        down_hops = downstream_map[key]
        down_count = len(down_hops)
        if down_count > largest_br_count:
            largest_br_node = key
            largest_br_count = down_count

        if down_count < high_blast_min:
            continue

        risk_reasons: list[str] = []
        if key not in matched_evidence:
            risk_reasons.append("missing_evidence")
        elif matched_evidence[key].anomalies:
            risk_reasons.append("corrupt_evidence")
        if key in stale_nodes_set:
            risk_reasons.append("stale")
        if node_score_by_key[key] < node_floor:
            risk_reasons.append(f"low_confidence({node_score_by_key[key]:.4f})")
        if key in cycle_node_set:
            risk_reasons.append("in_directed_cycle")

        if risk_reasons:
            rec = {
                "kind": "risk_amplified_node",
                **_node_ref(key, show_domain),
                "downstream_count": down_count,
                "downstream_objects": [
                    {**_node_ref(dk, show_domain), "hops": hop}
                    for dk, hop in sorted(down_hops.items(), key=lambda x: (x[1], x[0]))
                ],
                "risk_reasons": risk_reasons,
                "confidence_score": node_score_by_key[key],
            }
            w = match_active_waiver(key.name, "blast_radius_risk", waivers, as_of)
            if w is not None:
                br_waived.append({**rec, "waiver": w.to_dict(as_of)})
            else:
                br_findings.append(rec)

    br_thr = thresholds["blast_radius_risk"]
    if len(br_findings) >= int(br_thr["fail_at"]):
        br_verdict = "FAIL"
    elif len(br_findings) >= int(br_thr["warn_at"]):
        br_verdict = "WARN"
    else:
        br_verdict = "PASS"

    check_blast_radius = {
        "id": "blast_radius_risk",
        "verdict": br_verdict,
        "one_line": (
            f"{br_verdict}: {len(br_findings)} high-blast-radius node(s) "
            f"(downstream>={high_blast_min}) carrying staleness/coverage/confidence risk"
        ),
        "counts": {
            "risk_amplified_nodes": len(br_findings),
            "largest_blast_radius": max(0, largest_br_count),
            "largest_blast_radius_node": (
                largest_br_node.name if largest_br_node is not None else None
            ),
            "waived": len(br_waived),
        },
        "thresholds": {"high_blast_radius_min": high_blast_min, **br_thr},
        "findings": br_findings,
        "waived_findings": br_waived,
    }

    # ------------------------------------------------------------------
    # 8. WAIVER HYGIENE
    # ------------------------------------------------------------------
    active_waivers = [w.to_dict(as_of) for w in waivers if not w.is_expired(as_of)]
    expired_waivers = [w.to_dict(as_of) for w in waivers if w.is_expired(as_of)]

    wh_thr = thresholds["waiver_hygiene"]
    if len(expired_waivers) >= int(wh_thr["expired_fail_at"]):
        wh_verdict = "FAIL"
    elif len(expired_waivers) >= int(wh_thr["expired_warn_at"]):
        wh_verdict = "WARN"
    else:
        wh_verdict = "PASS"

    check_waivers = {
        "id": "waiver_hygiene",
        "verdict": wh_verdict,
        "one_line": (
            f"{wh_verdict}: {len(active_waivers)} active waiver(s), "
            f"{len(expired_waivers)} expired waiver(s)"
        ),
        "counts": {
            "total_waivers": len(waivers),
            "active_waivers": len(active_waivers),
            "expired_waivers": len(expired_waivers),
        },
        "thresholds": wh_thr,
        "findings": expired_waivers,
        "waived_findings": [],
        "active_waivers": active_waivers,
    }

    # ------------------------------------------------------------------
    # 9. GRAPH DRIFT (optional --baseline)
    # ------------------------------------------------------------------
    drift_block: dict[str, Any] | None = None
    if baseline_raw is None:
        check_drift = {
            "id": "graph_drift",
            "verdict": "SKIP",
            "one_line": "SKIP: no --baseline graph or prior audit report supplied",
            "counts": {
                "added_nodes": 0,
                "removed_nodes": 0,
                "added_edges": 0,
                "removed_edges": 0,
                "regressions": 0,
                "churn_ratio": None,
            },
            "thresholds": thresholds["graph_drift"],
            "findings": [],
            "waived_findings": [],
        }
    else:
        base_graph, base_report = _extract_baseline_state(baseline_raw)
        cur_node_names = {k.name for k in graph.nodes}
        base_node_names = {k.name for k in base_graph.nodes}
        added_nodes = sorted(cur_node_names - base_node_names)
        removed_nodes = sorted(base_node_names - cur_node_names)

        cur_edge_sigs = {(e.source.name, e.target.name, e.relation) for e in graph.edges}
        base_edge_sigs = {(e.source.name, e.target.name, e.relation) for e in base_graph.edges}
        added_edges = [
            {"source": s, "target": t, "relation": r}
            for s, t, r in sorted(cur_edge_sigs - base_edge_sigs)
        ]
        removed_edges = [
            {"source": s, "target": t, "relation": r}
            for s, t, r in sorted(base_edge_sigs - cur_edge_sigs)
        ]
        churn_ratio = round(
            (len(added_nodes) + len(removed_nodes)) / float(max(1, len(base_node_names))),
            4,
        )

        regressions: list[dict[str, Any]] = []
        confidence_delta: float | None = None
        verdict_transitions: list[dict[str, Any]] = []

        if base_report is not None:
            base_checks = {c["id"]: c for c in base_report.get("checks", [])}
            base_missing = {
                f["object"]
                for f in base_checks.get("coverage", {}).get("findings", [])
                if f.get("kind") == "missing_evidence"
            }
            cur_missing = {f["object"] for f in cov_missing_active}
            for obj in sorted(cur_missing - base_missing):
                regressions.append({"kind": "newly_missing_evidence", "object": obj})

            base_stale = {
                f["object"]
                for f in base_checks.get("staleness", {}).get("findings", [])
            }
            cur_stale = {f["object"] for f in stale_active + never_used_active}
            for obj in sorted(cur_stale - base_stale):
                regressions.append({"kind": "newly_stale", "object": obj})

            base_orphans = {
                f["object"]
                for f in base_checks.get("orphans", {}).get("findings", [])
            }
            cur_orphans = {f["object"] for f in orphan_active}
            for obj in sorted(cur_orphans - base_orphans):
                regressions.append({"kind": "newly_orphaned", "object": obj})

            base_scores = {
                n["object"]: n for n in base_report.get("node_scores", [])
            }
            for item in node_scores:
                prev = base_scores.get(item["object"])
                if prev is not None and item["downstream_count"] > prev["downstream_count"]:
                    regressions.append(
                        {
                            "kind": "blast_radius_expansion",
                            "object": item["object"],
                            "baseline_downstream": prev["downstream_count"],
                            "current_downstream": item["downstream_count"],
                        }
                    )

            base_mean = base_checks.get("lineage_confidence", {}).get("counts", {}).get(
                "mean_confidence"
            )
            if isinstance(base_mean, (int, float)):
                confidence_delta = round(mean_conf - float(base_mean), 4)

            cur_check_map = {
                "evidence_integrity": ei_verdict,
                "coverage": cov_verdict,
                "staleness": st_verdict,
                "orphans": or_verdict,
                "structural_integrity": si_verdict,
                "lineage_confidence": lc_verdict,
                "blast_radius_risk": br_verdict,
                "waiver_hygiene": wh_verdict,
            }
            for cid, cur_v in cur_check_map.items():
                prev_v = base_checks.get(cid, {}).get("verdict")
                if prev_v and VERDICT_RANK.get(cur_v, 0) > VERDICT_RANK.get(prev_v, 0):
                    verdict_transitions.append(
                        {"check": cid, "from": prev_v, "to": cur_v}
                    )

        gd_thr = thresholds["graph_drift"]
        if (
            len(regressions) >= int(gd_thr["regression_fail_at"])
            or churn_ratio >= float(gd_thr["churn_ratio_fail_at"])
        ):
            gd_verdict = "FAIL"
        elif (
            len(regressions) >= int(gd_thr["regression_warn_at"])
            or churn_ratio >= float(gd_thr["churn_ratio_warn_at"])
        ):
            gd_verdict = "WARN"
        else:
            gd_verdict = "PASS"

        drift_block = {
            "baseline_type": "audit_report" if base_report is not None else "graph",
            "added_nodes": added_nodes,
            "removed_nodes": removed_nodes,
            "added_edges": added_edges,
            "removed_edges": removed_edges,
            "churn_ratio": churn_ratio,
            "confidence_delta": confidence_delta,
            "regressions": regressions,
            "verdict_transitions": verdict_transitions,
        }
        check_drift = {
            "id": "graph_drift",
            "verdict": gd_verdict,
            "one_line": (
                f"{gd_verdict}: +{len(added_nodes)}/-{len(removed_nodes)} nodes "
                f"(churn {churn_ratio:.2%}), +{len(added_edges)}/-{len(removed_edges)} edges, "
                f"{len(regressions)} regression(s)"
            ),
            "counts": {
                "added_nodes": len(added_nodes),
                "removed_nodes": len(removed_nodes),
                "added_edges": len(added_edges),
                "removed_edges": len(removed_edges),
                "regressions": len(regressions),
                "churn_ratio": churn_ratio,
            },
            "thresholds": gd_thr,
            "findings": regressions,
            "waived_findings": [],
        }

    # ------------------------------------------------------------------
    # OPTIONAL CHANGE-IMPACT SIMULATION (--simulate-impact)
    # ------------------------------------------------------------------
    impact_simulations: list[dict[str, Any]] = []
    if simulate_targets:
        by_name = graph.nodes_by_name()
        for target_name in simulate_targets:
            matches = by_name.get(target_name, [])
            if not matches:
                raise InputError(f"--simulate-impact target {target_name!r} not found in graph")
            for key in matches:
                down_hops = downstream_map[key]
                affected = []
                active_consumers = 0
                critical_consumers = 0
                for dk, hop in sorted(down_hops.items(), key=lambda x: (x[1], x[0])):
                    is_active = dk in healthy_nodes
                    if is_active:
                        active_consumers += 1
                    if graph.nodes[dk].criticality in ("high", "critical"):
                        critical_consumers += 1
                    affected.append(
                        {
                            **_node_ref(dk, show_domain),
                            "hops": hop,
                            "criticality": graph.nodes[dk].criticality,
                            "active_evidence": is_active,
                            "confidence_score": node_score_by_key[dk],
                        }
                    )
                impact_simulations.append(
                    {
                        "target": _node_ref(key, show_domain),
                        "direct_dependents": sum(1 for h in down_hops.values() if h == 1),
                        "total_downstream": len(down_hops),
                        "active_downstream": active_consumers,
                        "critical_downstream": critical_consumers,
                        "affected_nodes": affected,
                    }
                )

    checks = [
        check_evidence_integrity,
        check_coverage,
        check_staleness,
        check_orphans,
        check_structural,
        check_confidence,
        check_blast_radius,
        check_waivers,
        check_drift,
    ]

    verdict_counts = {"PASS": 0, "WARN": 0, "FAIL": 0, "SKIP": 0}
    for c in checks:
        verdict_counts[c["verdict"]] += 1

    overall_verdict = _worst_verdict([c["verdict"] for c in checks])
    exit_code = 1 if overall_verdict == "FAIL" else 0

    graph_snapshot = {
        "nodes": [
            {
                "name": k.name,
                "domain": k.domain,
                "criticality": graph.nodes[k].criticality,
            }
            for k in sorted(graph.nodes)
        ],
        "edges": [
            {
                "source": e.source.name,
                "source_domain": e.source.domain,
                "target": e.target.name,
                "target_domain": e.target.domain,
                "relation": e.relation,
            }
            for e in sorted(
                graph.edges, key=lambda e: (e.source, e.target, e.relation)
            )
        ],
    }

    return {
        "overall": {
            "verdict": overall_verdict,
            "exit_code": exit_code,
            "check_verdict_counts": verdict_counts,
            "summary_counts": {
                "graph_nodes": len(graph.nodes),
                "graph_edges": len(graph.edges),
                "evidence_entries": len(evidence.entries),
                "evidence_integrity_errors": len(integrity_errors),
                "missing_evidence": len(cov_missing_active),
                "unmapped_evidence": len(cov_unmapped_active),
                "domain_ambiguities": len(cov_ambig_findings),
                "stale_objects": stale_total,
                "orphan_nodes": len(orphan_active),
                "cycles": len(cycles),
                "dangling_edges": len(dangling_edges),
                "risk_amplified_nodes": len(br_findings),
                "mean_confidence": mean_conf,
                "active_waivers": len(active_waivers),
                "expired_waivers": len(expired_waivers),
            },
            "non_deletion_claim": (
                "Audit verdicts reflect only supplied graph and telemetry snapshots. "
                "Absence of evidence or staleness is an investigation signal, never proof "
                "that an object is safe to drop (deletion_verdict: not_proven)."
            ),
        },
        "checks": checks,
        "node_scores": node_scores,
        "impact_simulation": impact_simulations,
        "drift": drift_block,
        "graph_snapshot": graph_snapshot,
    }
