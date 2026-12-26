"""Policy packs, threshold evaluation, and expiring waiver governance for Mapper W4.

Built-in packs:
  - default : balanced production audit rules
  - strict  : zero-tolerance governance (SOX / regulated warehouse)
  - lenient : onboarding / advisory mode (most findings warn; only corruption/cycles/blast-risk fail)

Custom policy JSON files merge cleanly on top of a chosen pack and fail closed
on unknown keys or invalid waiver entries.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from models import InputError, format_iso_utc, load_json_file, parse_iso_utc

WAIVABLE_CHECKS = {
    "coverage",
    "staleness",
    "orphans",
    "structural_integrity",
    "lineage_confidence",
    "blast_radius_risk",
}

POLICY_PACKS: dict[str, dict[str, Any]] = {
    "default": {
        "policy_id": "default-v1",
        "stale_days": 90,
        "max_snapshot_lag_days": 7,
        "warn_snapshot_lag_days": 3,
        "high_blast_radius_min": 2,
        "thresholds": {
            "evidence_integrity": {"warn_at": 1, "fail_at": 1},
            "coverage": {
                "missing_evidence_warn_at": 1,
                "missing_evidence_fail_at": 1,
                "unmapped_evidence_warn_at": 1,
                "unmapped_evidence_fail_at": 3,
                "domain_ambiguity_fail_at": 1,
            },
            "staleness": {"warn_at": 1, "fail_at": 2},
            "orphans": {"warn_at": 1, "fail_at": 2},
            "structural_integrity": {
                "dangling_fail_at": 1,
                "cycle_fail_at": 1,
                "self_loop_fail_at": 1,
                "duplicate_edge_warn_at": 1,
            },
            "lineage_confidence": {
                "mean_warn_below": 0.75,
                "mean_fail_below": 0.60,
                "node_floor": 0.50,
                "low_confidence_warn_at": 1,
                "critical_low_confidence_fail_at": 1,
            },
            "blast_radius_risk": {"warn_at": 1, "fail_at": 1},
            "waiver_hygiene": {"expired_warn_at": 1, "expired_fail_at": 1},
            "graph_drift": {
                "regression_warn_at": 1,
                "regression_fail_at": 1,
                "churn_ratio_warn_at": 0.25,
                "churn_ratio_fail_at": 0.50,
            },
        },
        "waivers": [],
    },
    "strict": {
        "policy_id": "strict-v1",
        "stale_days": 60,
        "max_snapshot_lag_days": 3,
        "warn_snapshot_lag_days": 1,
        "high_blast_radius_min": 1,
        "thresholds": {
            "evidence_integrity": {"warn_at": 1, "fail_at": 1},
            "coverage": {
                "missing_evidence_warn_at": 1,
                "missing_evidence_fail_at": 1,
                "unmapped_evidence_warn_at": 1,
                "unmapped_evidence_fail_at": 1,
                "domain_ambiguity_fail_at": 1,
            },
            "staleness": {"warn_at": 1, "fail_at": 1},
            "orphans": {"warn_at": 1, "fail_at": 1},
            "structural_integrity": {
                "dangling_fail_at": 1,
                "cycle_fail_at": 1,
                "self_loop_fail_at": 1,
                "duplicate_edge_warn_at": 1,
            },
            "lineage_confidence": {
                "mean_warn_below": 0.85,
                "mean_fail_below": 0.75,
                "node_floor": 0.60,
                "low_confidence_warn_at": 1,
                "critical_low_confidence_fail_at": 1,
            },
            "blast_radius_risk": {"warn_at": 1, "fail_at": 1},
            "waiver_hygiene": {"expired_warn_at": 1, "expired_fail_at": 1},
            "graph_drift": {
                "regression_warn_at": 1,
                "regression_fail_at": 1,
                "churn_ratio_warn_at": 0.15,
                "churn_ratio_fail_at": 0.30,
            },
        },
        "waivers": [],
    },
    "lenient": {
        "policy_id": "lenient-v1",
        "stale_days": 120,
        "max_snapshot_lag_days": 14,
        "warn_snapshot_lag_days": 7,
        "high_blast_radius_min": 3,
        "thresholds": {
            "evidence_integrity": {"warn_at": 1, "fail_at": 1},
            "coverage": {
                "missing_evidence_warn_at": 1,
                "missing_evidence_fail_at": 5,
                "unmapped_evidence_warn_at": 1,
                "unmapped_evidence_fail_at": 10,
                "domain_ambiguity_fail_at": 1,
            },
            "staleness": {"warn_at": 1, "fail_at": 10},
            "orphans": {"warn_at": 1, "fail_at": 10},
            "structural_integrity": {
                "dangling_fail_at": 1,
                "cycle_fail_at": 1,
                "self_loop_fail_at": 1,
                "duplicate_edge_warn_at": 1,
            },
            "lineage_confidence": {
                "mean_warn_below": 0.65,
                "mean_fail_below": 0.45,
                "node_floor": 0.40,
                "low_confidence_warn_at": 1,
                "critical_low_confidence_fail_at": 2,
            },
            "blast_radius_risk": {"warn_at": 1, "fail_at": 2},
            "waiver_hygiene": {"expired_warn_at": 1, "expired_fail_at": 3},
            "graph_drift": {
                "regression_warn_at": 1,
                "regression_fail_at": 3,
                "churn_ratio_warn_at": 0.35,
                "churn_ratio_fail_at": 0.70,
            },
        },
        "waivers": [],
    },
}

TOP_LEVEL_POLICY_KEYS = set(POLICY_PACKS["default"].keys()) | {"base_pack"}


@dataclass(frozen=True)
class Waiver:
    node: str
    check: str
    owner: str
    reason: str
    expires_at: datetime
    expires_at_raw: str

    def is_expired(self, as_of: datetime) -> bool:
        return self.expires_at < as_of

    def to_dict(self, as_of: datetime) -> dict[str, Any]:
        return {
            "node": self.node,
            "check": self.check,
            "owner": self.owner,
            "reason": self.reason,
            "expires_at": format_iso_utc(self.expires_at),
            "status": "expired" if self.is_expired(as_of) else "active",
        }


def _merge_thresholds(base: dict[str, Any], override: Any) -> dict[str, Any]:
    if not isinstance(override, dict):
        raise InputError("policy 'thresholds' must be an object")
    merged = copy.deepcopy(base)
    for check_id, rules in override.items():
        if check_id not in merged:
            raise InputError(f"unknown check {check_id!r} in policy thresholds")
        if not isinstance(rules, dict):
            raise InputError(f"policy thresholds for {check_id!r} must be an object")
        for key, val in rules.items():
            if key not in merged[check_id]:
                raise InputError(f"unknown threshold {key!r} for check {check_id!r}")
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise InputError(f"threshold {check_id}.{key} must be numeric")
            if val < 0:
                raise InputError(f"threshold {check_id}.{key} must be non-negative")
            merged[check_id][key] = val
    return merged


def _parse_waivers(raw_waivers: Any) -> list[Waiver]:
    if not isinstance(raw_waivers, list):
        raise InputError("policy 'waivers' must be a list")
    waivers: list[Waiver] = []
    for i, item in enumerate(raw_waivers):
        if not isinstance(item, dict):
            raise InputError(f"waiver {i} must be an object")
        node = str(item.get("node") or "").strip()
        check = str(item.get("check") or "").strip()
        owner = str(item.get("owner") or "").strip()
        reason = str(item.get("reason") or "").strip()
        expires_raw = item.get("expires_at")
        if not node or not check or not owner or not reason or not expires_raw:
            raise InputError(
                f"waiver {i} must specify non-empty node, check, owner, reason, and expires_at"
            )
        if check not in WAIVABLE_CHECKS:
            raise InputError(
                f"waiver {i} references non-waivable or unknown check {check!r}; "
                f"allowed: {sorted(WAIVABLE_CHECKS)}"
            )
        expires_at = parse_iso_utc(expires_raw, field_name=f"waiver[{i}].expires_at")
        waivers.append(
            Waiver(
                node=node,
                check=check,
                owner=owner,
                reason=reason,
                expires_at=expires_at,
                expires_at_raw=format_iso_utc(expires_at),
            )
        )
    waivers.sort(key=lambda w: (w.check, w.node, w.expires_at_raw, w.owner))
    return waivers


def resolve_policy(
    pack_name: str = "default",
    policy_path: str | Path | None = None,
    stale_days_override: int | None = None,
    max_snapshot_lag_override: int | None = None,
    high_blast_radius_override: int | None = None,
) -> tuple[dict[str, Any], list[Waiver]]:
    """Build the fully resolved policy dict + validated Waiver objects."""
    if pack_name not in POLICY_PACKS:
        raise InputError(
            f"unknown policy pack {pack_name!r}; expected one of {sorted(POLICY_PACKS)}"
        )

    custom: dict[str, Any] = {}
    if policy_path is not None:
        raw = load_json_file(policy_path, label="policy")
        if not isinstance(raw, dict):
            raise InputError("custom policy file must be a JSON object")
        unknown = set(raw.keys()) - TOP_LEVEL_POLICY_KEYS
        if unknown:
            raise InputError(f"unknown top-level keys in policy file: {sorted(unknown)}")
        custom = raw
        if "base_pack" in custom:
            base_pack = str(custom["base_pack"])
            if base_pack not in POLICY_PACKS:
                raise InputError(f"unknown base_pack {base_pack!r} in policy file")
            pack_name = base_pack

    resolved = copy.deepcopy(POLICY_PACKS[pack_name])
    if "policy_id" in custom:
        resolved["policy_id"] = str(custom["policy_id"]).strip() or resolved["policy_id"]

    for int_field in ("stale_days", "max_snapshot_lag_days", "warn_snapshot_lag_days", "high_blast_radius_min"):
        if int_field in custom:
            val = custom[int_field]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise InputError(f"policy field {int_field!r} must be a non-negative integer")
            resolved[int_field] = val

    if "thresholds" in custom:
        resolved["thresholds"] = _merge_thresholds(resolved["thresholds"], custom["thresholds"])

    waivers = _parse_waivers(custom.get("waivers", []))

    if stale_days_override is not None:
        if stale_days_override < 0:
            raise InputError("--stale-days must be non-negative")
        resolved["stale_days"] = stale_days_override
    if max_snapshot_lag_override is not None:
        if max_snapshot_lag_override < 0:
            raise InputError("--max-snapshot-lag-days must be non-negative")
        resolved["max_snapshot_lag_days"] = max_snapshot_lag_override
    if high_blast_radius_override is not None:
        if high_blast_radius_override < 1:
            raise InputError("--high-blast-radius must be >= 1")
        resolved["high_blast_radius_min"] = high_blast_radius_override

    resolved["waivers"] = [
        {
            "node": w.node,
            "check": w.check,
            "owner": w.owner,
            "reason": w.reason,
            "expires_at": w.expires_at_raw,
        }
        for w in waivers
    ]
    return resolved, waivers


def match_active_waiver(
    node_name: str,
    check_id: str,
    waivers: list[Waiver],
    as_of: datetime,
) -> Waiver | None:
    for w in waivers:
        if w.check == check_id and w.node == node_name and not w.is_expired(as_of):
            return w
    return None
