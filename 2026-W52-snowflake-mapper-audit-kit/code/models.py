"""Input loaders, validators, and canonical graph/evidence models for Mapper W4.

Supports both:
- Issue #1 base format:
    graph:    {"nodes": [...], "edges": [{"source": ..., "target": ..., "relation": "depends_on"}]}
    evidence: {"DB.SCHEMA.OBJ": {"last_used": "ISO-8601", "call_count": 10}}
              or {"meta": {"extracted_at": "..."}, "objects": {...}}
- Mapper W2 graph format:
    graph:    {"nodes": [{"name": ..., "domain": ...}],
               "edges": [{"source": ..., "source_domain": ..., "target": ..., "target_domain": ..., "relation": "reads"|"writes"}]}

Syntactic / structural JSON errors raise InputError (exit code 2, fail closed).
Semantic telemetry defects (future timestamps, negative counts, count/timestamp
contradictions) are preserved as structured anomalies for the evidence_integrity check.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_RELATIONS = {"depends_on", "reads", "writes", "feeds"}
VALID_CRITICALITIES = {"normal", "high", "critical"}


class InputError(ValueError):
    """Raised on malformed JSON, missing required fields, or invalid schema."""


def norm_domain(domain: Any) -> str:
    if domain is None:
        return "Unknown"
    text = str(domain).strip()
    if not text:
        return "Unknown"
    return text[:1].upper() + text[1:].lower()


def parse_iso_utc(raw: Any, field_name: str = "timestamp") -> datetime:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime."""
    if not isinstance(raw, str) or not raw.strip():
        raise InputError(f"{field_name} must be a non-empty ISO-8601 string")
    text = raw.strip()
    # Support date-only YYYY-MM-DD deterministically as midnight UTC.
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text = text + "T00:00:00+00:00"
    elif text.endswith("Z") or text.endswith("z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError as exc:
        raise InputError(f"invalid ISO-8601 {field_name}: {raw!r}") from exc
    if dt.tzinfo is None:
        raise InputError(
            f"{field_name} {raw!r} has no timezone offset (UTC or explicit offset required)"
        )
    return dt.astimezone(timezone.utc)


def format_iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json_file(path: str | Path, label: str = "input") -> Any:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except OSError as exc:
        raise InputError(f"cannot read {label} file {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {label} file {path}: {exc}") from exc


@dataclass(frozen=True, order=True)
class NodeKey:
    name: str
    domain: str = "Unknown"

    def label(self, show_domain: bool = True) -> str:
        if show_domain and self.domain != "Unknown":
            return f"{self.name} ({self.domain})"
        return self.name

    def to_dict(self) -> dict[str, str]:
        return {"name": self.name, "domain": self.domain}


@dataclass(frozen=True)
class NodeRecord:
    key: NodeKey
    criticality: str = "normal"


@dataclass(frozen=True)
class EdgeRecord:
    source: NodeKey
    target: NodeKey
    relation: str


@dataclass
class GraphData:
    nodes: dict[NodeKey, NodeRecord]
    edges: list[EdgeRecord]
    meta: dict[str, Any] = field(default_factory=dict)
    duplicate_nodes: list[NodeKey] = field(default_factory=list)
    has_explicit_domains: bool = False

    def nodes_by_name(self) -> dict[str, list[NodeKey]]:
        index: dict[str, list[NodeKey]] = {}
        for key in sorted(self.nodes):
            index.setdefault(key.name, []).append(key)
        return index


@dataclass
class EvidenceEntry:
    object_name: str
    domain: str  # "Unknown" when flat name-only evidence is supplied
    last_used_raw: Any
    last_used: datetime | None
    call_count: int | None
    source: str | None = None
    query_ids: list[str] = field(default_factory=list)
    anomalies: list[dict[str, Any]] = field(default_factory=list)

    @property
    def key(self) -> NodeKey:
        return NodeKey(self.object_name, self.domain)


@dataclass
class EvidenceData:
    entries: list[EvidenceEntry]
    meta: dict[str, Any] = field(default_factory=dict)
    extracted_at: datetime | None = None
    extracted_at_raw: str | None = None
    global_anomalies: list[dict[str, Any]] = field(default_factory=list)


def load_graph(path: str | Path) -> GraphData:
    data = load_json_file(path, label="graph")
    return parse_graph_dict(data)


def parse_graph_dict(data: Any) -> GraphData:
    if not isinstance(data, dict):
        raise InputError("graph input must be a JSON object with 'nodes' and 'edges'")
    raw_nodes = data.get("nodes")
    raw_edges = data.get("edges")
    if not isinstance(raw_nodes, list):
        raise InputError("graph input must contain a 'nodes' list")
    if not isinstance(raw_edges, list):
        raise InputError("graph input must contain an 'edges' list")

    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    nodes: dict[NodeKey, NodeRecord] = {}
    duplicate_nodes: list[NodeKey] = []
    has_explicit_domains = False

    for i, item in enumerate(raw_nodes):
        if isinstance(item, str):
            name = item.strip()
            if not name:
                raise InputError(f"graph node {i} is an empty string")
            domain = "Unknown"
            criticality = "normal"
        elif isinstance(item, dict):
            name = str(item.get("name") or item.get("id") or item.get("object") or "").strip()
            if not name:
                raise InputError(f"graph node {i} is missing 'name'")
            raw_domain = item.get("domain") or item.get("object_domain")
            domain = norm_domain(raw_domain)
            if domain != "Unknown":
                has_explicit_domains = True
            criticality = str(item.get("criticality") or "normal").strip().lower()
            if criticality not in VALID_CRITICALITIES:
                raise InputError(
                    f"graph node {i} ({name}) has invalid criticality {criticality!r}; "
                    f"expected one of {sorted(VALID_CRITICALITIES)}"
                )
        else:
            raise InputError(f"graph node {i} must be a string or object")

        key = NodeKey(name=name, domain=domain)
        if key in nodes:
            duplicate_nodes.append(key)
        else:
            nodes[key] = NodeRecord(key=key, criticality=criticality)

    # Map name -> unique domain when edges omit domain on unambiguous nodes.
    by_name: dict[str, list[NodeKey]] = {}
    for k in nodes:
        by_name.setdefault(k.name, []).append(k)

    edges: list[EdgeRecord] = []
    for i, item in enumerate(raw_edges):
        if not isinstance(item, dict):
            raise InputError(f"graph edge {i} must be an object")
        src_name = str(item.get("source") or item.get("from") or "").strip()
        tgt_name = str(item.get("target") or item.get("to") or "").strip()
        if not src_name or not tgt_name:
            raise InputError(f"graph edge {i} is missing 'source' or 'target'")

        rel = str(item.get("relation") or "depends_on").strip().lower()
        if rel not in VALID_RELATIONS:
            raise InputError(
                f"graph edge {i} has unknown relation {rel!r}; "
                f"expected one of {sorted(VALID_RELATIONS)}"
            )

        src_dom_raw = item.get("source_domain")
        tgt_dom_raw = item.get("target_domain")
        src_dom = norm_domain(src_dom_raw)
        tgt_dom = norm_domain(tgt_dom_raw)
        if src_dom != "Unknown" or tgt_dom != "Unknown":
            has_explicit_domains = True

        # If edge omitted domain and node name uniquely resolves to one declared node, align domain.
        if src_dom == "Unknown" and len(by_name.get(src_name, [])) == 1:
            src_dom = by_name[src_name][0].domain
        if tgt_dom == "Unknown" and len(by_name.get(tgt_name, [])) == 1:
            tgt_dom = by_name[tgt_name][0].domain

        edges.append(
            EdgeRecord(
                source=NodeKey(src_name, src_dom),
                target=NodeKey(tgt_name, tgt_dom),
                relation=rel,
            )
        )

    return GraphData(
        nodes=nodes,
        edges=edges,
        meta=meta,
        duplicate_nodes=sorted(set(duplicate_nodes)),
        has_explicit_domains=has_explicit_domains,
    )


def _parse_single_evidence(
    obj_name: str,
    raw_val: Any,
    explicit_domain: str | None = None,
) -> EvidenceEntry:
    anomalies: list[dict[str, Any]] = []
    domain = norm_domain(explicit_domain)
    last_used_raw: Any = None
    last_used: datetime | None = None
    call_count: int | None = None
    source: str | None = None
    query_ids: list[str] = []

    if isinstance(raw_val, dict):
        if raw_val.get("domain") or raw_val.get("object_domain"):
            domain = norm_domain(raw_val.get("domain") or raw_val.get("object_domain"))
        last_used_raw = raw_val.get("last_used")
        if "call_count" in raw_val and raw_val["call_count"] is not None:
            raw_cc = raw_val["call_count"]
            if isinstance(raw_cc, bool) or not isinstance(raw_cc, int):
                anomalies.append(
                    {
                        "code": "invalid_call_count_type",
                        "object": obj_name,
                        "domain": domain,
                        "detail": f"call_count must be an integer, got {raw_cc!r}",
                    }
                )
            else:
                call_count = raw_cc
                if call_count < 0:
                    anomalies.append(
                        {
                            "code": "negative_call_count",
                            "object": obj_name,
                            "domain": domain,
                            "detail": f"call_count is negative ({call_count})",
                        }
                    )
        if last_used_raw is not None:
            try:
                last_used = parse_iso_utc(last_used_raw, field_name="last_used")
            except InputError as exc:
                anomalies.append(
                    {
                        "code": "invalid_timestamp",
                        "object": obj_name,
                        "domain": domain,
                        "detail": str(exc),
                    }
                )
        if isinstance(raw_val.get("source"), str):
            source = raw_val["source"]
        if isinstance(raw_val.get("query_ids"), list):
            query_ids = sorted(str(q) for q in raw_val["query_ids"])
    elif isinstance(raw_val, str):
        last_used_raw = raw_val
        try:
            last_used = parse_iso_utc(raw_val, field_name="last_used")
        except InputError as exc:
            anomalies.append(
                {
                    "code": "invalid_timestamp",
                    "object": obj_name,
                    "domain": domain,
                    "detail": str(exc),
                }
            )
    elif isinstance(raw_val, int) and not isinstance(raw_val, bool):
        call_count = raw_val
        if call_count < 0:
            anomalies.append(
                {
                    "code": "negative_call_count",
                    "object": obj_name,
                    "domain": domain,
                    "detail": f"call_count is negative ({call_count})",
                }
            )
    elif raw_val is None:
        anomalies.append(
            {
                "code": "empty_evidence_record",
                "object": obj_name,
                "domain": domain,
                "detail": "evidence record is null",
            }
        )
    else:
        raise InputError(f"evidence entry for {obj_name!r} has unsupported type {type(raw_val).__name__}")

    # Cross-field consistency checks:
    if call_count is not None and call_count > 0 and last_used is None and not any(
        a["code"] == "invalid_timestamp" for a in anomalies
    ):
        anomalies.append(
            {
                "code": "count_without_timestamp",
                "object": obj_name,
                "domain": domain,
                "detail": f"call_count={call_count} but last_used is missing",
            }
        )
    if call_count == 0 and last_used is not None:
        anomalies.append(
            {
                "code": "zero_count_with_timestamp",
                "object": obj_name,
                "domain": domain,
                "detail": f"call_count=0 contradicts last_used={last_used_raw!r}",
            }
        )

    return EvidenceEntry(
        object_name=obj_name,
        domain=domain,
        last_used_raw=last_used_raw,
        last_used=last_used,
        call_count=call_count,
        source=source,
        query_ids=query_ids,
        anomalies=anomalies,
    )


def load_evidence(path: str | Path) -> EvidenceData:
    data = load_json_file(path, label="evidence")
    return parse_evidence_dict(data)


def parse_evidence_dict(data: Any) -> EvidenceData:
    if not isinstance(data, dict):
        raise InputError("evidence input must be a JSON object")

    meta: dict[str, Any] = {}
    raw_entries: Any
    global_anomalies: list[dict[str, Any]] = []

    if "objects" in data or "evidence" in data:
        if isinstance(data.get("meta"), dict):
            meta = data["meta"]
        raw_entries = data.get("objects") if "objects" in data else data.get("evidence")
        if not isinstance(raw_entries, (dict, list)):
            raise InputError("evidence 'objects'/'evidence' field must be an object or list")
    else:
        # Flat Issue #1 map: {"DB.SCHEMA.OBJ": {"last_used": ..., "call_count": ...}}
        raw_entries = {k: v for k, v in data.items() if k != "meta"}
        if isinstance(data.get("meta"), dict):
            meta = data["meta"]

    extracted_at: datetime | None = None
    extracted_at_raw: str | None = None
    if meta.get("extracted_at") is not None:
        extracted_at_raw = str(meta["extracted_at"])
        try:
            extracted_at = parse_iso_utc(meta["extracted_at"], field_name="meta.extracted_at")
        except InputError as exc:
            global_anomalies.append(
                {
                    "code": "invalid_extracted_at",
                    "object": "<evidence.meta>",
                    "domain": "Meta",
                    "detail": str(exc),
                }
            )

    entries: list[EvidenceEntry] = []
    seen_keys: set[NodeKey] = set()

    if isinstance(raw_entries, dict):
        for name in sorted(raw_entries):
            clean_name = str(name).strip()
            if not clean_name:
                raise InputError("evidence map contains an empty object key")
            entry = _parse_single_evidence(clean_name, raw_entries[name])
            if entry.key in seen_keys:
                global_anomalies.append(
                    {
                        "code": "duplicate_evidence_entry",
                        "object": entry.object_name,
                        "domain": entry.domain,
                        "detail": "duplicate evidence entry for same (object, domain)",
                    }
                )
            else:
                seen_keys.add(entry.key)
                entries.append(entry)
    else:
        for i, item in enumerate(raw_entries):
            if not isinstance(item, dict):
                raise InputError(f"evidence list item {i} must be an object")
            obj_name = str(item.get("object") or item.get("name") or "").strip()
            if not obj_name:
                raise InputError(f"evidence list item {i} is missing 'object' or 'name'")
            entry = _parse_single_evidence(obj_name, item)
            if entry.key in seen_keys:
                global_anomalies.append(
                    {
                        "code": "duplicate_evidence_entry",
                        "object": entry.object_name,
                        "domain": entry.domain,
                        "detail": "duplicate evidence entry for same (object, domain)",
                    }
                )
            else:
                seen_keys.add(entry.key)
                entries.append(entry)

    entries.sort(key=lambda e: (e.object_name, e.domain))
    return EvidenceData(
        entries=entries,
        meta=meta,
        extracted_at=extracted_at,
        extracted_at_raw=extracted_at_raw,
        global_anomalies=global_anomalies,
    )
