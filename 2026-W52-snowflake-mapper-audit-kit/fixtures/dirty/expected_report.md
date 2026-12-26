# Snowflake Mapper Audit Report (Mapper W4)

**Overall Verdict:** `FAIL` (exit code `1`)

## Provenance & Integrity

| Field | Value |
| --- | --- |
| Schema version | `mapper-w4-audit/1.0` |
| Reference clock (`as_of`) | `2026-12-25T00:00:00Z` (`evidence_extracted_at`) |
| Policy | `default-v1` (pack: `default`, sha256: `fee4a33e902fbb6c...`) |
| Graph SHA-256 | `df31c7f60e4ccccacd29dfd04860f3327916507559efafbd1c79754a0423a635` |
| Evidence SHA-256 | `3cad73ef95b88f8fe584f945430c4cba2fa55badcdf5b05d5347e53f91bebe6f` |
| Report SHA-256 | `60c9463fe92a40c0856991c7e627ea10ee5ae8a944355439427e1b491ce69771` |
| HMAC Attestation | `unsigned` |

## Executive Summary

- **Checks:** `1` PASS, `2` WARN, `5` FAIL, `1` SKIP
- **Graph:** `8` nodes, `7` edges
- **Coverage:** `1` missing-evidence node(s), `1` unmapped evidence entry(ies), `0` domain ambiguity(ies)
- **Staleness & Orphans:** `1` stale/never-used object(s), `1` orphan node(s)
- **Structure & Risk:** `1` dangling edge(s), `1` cycle(s), `1` risk-amplified high-blast-radius node(s)
- **Lineage Confidence:** mean `0.6730`
- **Waivers:** `0` active, `0` expired

## Check Verdicts

| Check | Verdict | Summary |
| --- | --- | --- |
| `evidence_integrity` | **FAIL** | FAIL: 1 integrity error(s), 0 warning(s), snapshot lag 0.0d |
| `coverage` | **FAIL** | FAIL: 1 graph node(s) missing evidence, 1 unmapped evidence entry(ies), 0 domain ambiguity(ies) |
| `staleness` | **WARN** | WARN: 1 stale object(s) (>90d), 0 never-used object(s) |
| `orphans` | **WARN** | WARN: 1 orphan node(s) with 0 incoming and 0 outgoing edges |
| `structural_integrity` | **FAIL** | FAIL: 1 dangling edge(s), 1 cycle(s), 0 self-loop(s), 0 duplicate edge(s) |
| `lineage_confidence` | **FAIL** | FAIL: mean confidence 0.6730, 3 node(s) below floor 0.50 (1 critical/high-blast-radius) |
| `blast_radius_risk` | **FAIL** | FAIL: 1 high-blast-radius node(s) (downstream>=2) carrying staleness/coverage/confidence risk |
| `waiver_hygiene` | **PASS** | PASS: 0 active waiver(s), 0 expired waiver(s) |
| `graph_drift` | **SKIP** | SKIP: no --baseline graph or prior audit report supplied |

## Detailed Findings

### `evidence_integrity` (FAIL)
- `count_without_timestamp` on `SYNTH_DB.MART.CORRUPT_METRIC`: call_count=12 but last_used is missing

### `coverage` (FAIL)
- `missing_evidence`: `SYNTH_DB.MART.UNTRACKED_KPI` — graph node has no matching usage evidence
- `unmapped_evidence`: `SYNTH_DB.LEGACY.GHOST_EXPORT` — usage evidence entry has no matching graph node

### `staleness` (WARN)
- `stale`: `SYNTH_DB.RAW.OLD_BACKFILL` — age `146.0d` (last_used `2026-08-01T00:00:00Z`, threshold `90d`)

### `orphans` (WARN)
- `orphan`: `SYNTH_DB.RAW.ORPHAN_SCRATCH` (in_degree=0, out_degree=0)

### `structural_integrity` (FAIL)
- `dangling_edge`: `SYNTH_DB.MART.UNTRACKED_KPI` -[depends_on]-> `SYNTH_DB.RAW.MISSING_UPSTREAM` (undeclared: SYNTH_DB.RAW.MISSING_UPSTREAM)
- `directed_cycle` (length 2): `SYNTH_DB.MART.CYCLE_A -> SYNTH_DB.MART.CYCLE_B -> SYNTH_DB.MART.CYCLE_A`

### `lineage_confidence` (FAIL)
- `SYNTH_DB.MART.CORRUPT_METRIC` score `0.2750` < floor `0.50` (downstream=0, criticality=normal)
- `SYNTH_DB.MART.UNTRACKED_KPI` score `0.2750` < floor `0.50` (downstream=0, criticality=normal)
- `SYNTH_DB.RAW.OLD_BACKFILL` score `0.4417` < floor `0.50` (downstream=4, criticality=high)

### `blast_radius_risk` (FAIL)
- `SYNTH_DB.RAW.OLD_BACKFILL` feeds `4` downstream node(s) while carrying risk: `stale, low_confidence(0.4417)`

## Node Confidence & Blast Radius

| Object | Criticality | Confidence | Recency | Volume | Upstream | Structure | Up | Down | Age (d) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `SYNTH_DB.MART.BACKFILL_REPORT (View)` | high | 0.8728 | 0.99 | 1.00 | 0.50 | 1.00 | 2 | 0 | 1.00 |
| `SYNTH_DB.MART.CORRUPT_METRIC (Table)` | normal | 0.2750 | 0.00 | 0.00 | 0.50 | 1.00 | 2 | 0 | n/a |
| `SYNTH_DB.MART.CYCLE_A (Table)` | normal | 0.9161 | 0.98 | 1.00 | 1.00 | 0.50 | 1 | 1 | 4.00 |
| `SYNTH_DB.MART.CYCLE_B (Table)` | normal | 0.9161 | 0.98 | 1.00 | 1.00 | 0.50 | 1 | 1 | 4.00 |
| `SYNTH_DB.MART.UNTRACKED_KPI (Table)` | normal | 0.2750 | 0.00 | 0.00 | 0.50 | 1.00 | 2 | 0 | n/a |
| `SYNTH_DB.RAW.OLD_BACKFILL (Table)` | high | 0.4417 | 0.19 | 0.46 | 0.50 | 1.00 | 0 | 4 | 146.00 |
| `SYNTH_DB.RAW.ORPHAN_SCRATCH (Table)` | normal | 0.9483 | 0.98 | 1.00 | 1.00 | 0.70 | 0 | 0 | 3.00 |
| `SYNTH_DB.STG.BACKFILL_CLEAN (Table)` | normal | 0.7389 | 0.97 | 1.00 | 0.00 | 1.00 | 1 | 3 | 5.00 |

## Scope & Non-Deletion Claim

> Audit verdicts reflect only supplied graph and telemetry snapshots. Absence of evidence or staleness is an investigation signal, never proof that an object is safe to drop (deletion_verdict: not_proven).
