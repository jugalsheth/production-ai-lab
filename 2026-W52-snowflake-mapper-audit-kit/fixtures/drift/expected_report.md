# Snowflake Mapper Audit Report (Mapper W4)

**Overall Verdict:** `FAIL` (exit code `1`)

## Provenance & Integrity

| Field | Value |
| --- | --- |
| Schema version | `mapper-w4-audit/1.0` |
| Reference clock (`as_of`) | `2026-12-25T00:00:00Z` (`evidence_extracted_at`) |
| Policy | `default-v1` (pack: `default`, sha256: `fee4a33e902fbb6c...`) |
| Graph SHA-256 | `0a11e6ac32a23e16781fb52f0c4148bc57799a837e1be3393d32769d732fd84f` |
| Evidence SHA-256 | `34b72380211904b8f1de94a1f4a96cd7bcf5cddb34f7d4816717a7269670a267` |
| Baseline SHA-256 | `9f6e55a16a09fc745cbe18920864aff5dfb56da9c99662a580a7dea1c17cceef` |
| Report SHA-256 | `2ebadc8326e13243ac89afdded7ebf1cb9ce2f10d5a55bd766786c02883d498a` |
| HMAC Attestation | `unsigned` |

## Executive Summary

- **Checks:** `3` PASS, `3` WARN, `3` FAIL, `0` SKIP
- **Graph:** `8` nodes, `6` edges
- **Coverage:** `1` missing-evidence node(s), `0` unmapped evidence entry(ies), `0` domain ambiguity(ies)
- **Staleness & Orphans:** `1` stale/never-used object(s), `1` orphan node(s)
- **Structure & Risk:** `0` dangling edge(s), `0` cycle(s), `1` risk-amplified high-blast-radius node(s)
- **Lineage Confidence:** mean `0.8661`
- **Waivers:** `0` active, `0` expired

## Check Verdicts

| Check | Verdict | Summary |
| --- | --- | --- |
| `evidence_integrity` | **PASS** | PASS: 0 integrity error(s), 0 warning(s), snapshot lag 0.0d |
| `coverage` | **FAIL** | FAIL: 1 graph node(s) missing evidence, 0 unmapped evidence entry(ies), 0 domain ambiguity(ies) |
| `staleness` | **WARN** | WARN: 1 stale object(s) (>90d), 0 never-used object(s) |
| `orphans` | **WARN** | WARN: 1 orphan node(s) with 0 incoming and 0 outgoing edges |
| `structural_integrity` | **PASS** | PASS: 0 dangling edge(s), 0 cycle(s), 0 self-loop(s), 0 duplicate edge(s) |
| `lineage_confidence` | **WARN** | WARN: mean confidence 0.8661, 1 node(s) below floor 0.50 (0 critical/high-blast-radius) |
| `blast_radius_risk` | **FAIL** | FAIL: 1 high-blast-radius node(s) (downstream>=2) carrying staleness/coverage/confidence risk |
| `waiver_hygiene` | **PASS** | PASS: 0 active waiver(s), 0 expired waiver(s) |
| `graph_drift` | **FAIL** | FAIL: +2/-0 nodes (churn 33.33%), +1/-0 edges, 8 regression(s) |

## Detailed Findings

### `coverage` (FAIL)
- `missing_evidence`: `SYNTH_DB.MART.NEW_DASHBOARD_V` — graph node has no matching usage evidence

### `staleness` (WARN)
- `stale`: `SYNTH_DB.STG.USERS_CLEAN` — age `115.0d` (last_used `2026-09-01T00:00:00Z`, threshold `90d`)

### `orphans` (WARN)
- `orphan`: `SYNTH_DB.RAW.DRIFT_ORPHAN` (in_degree=0, out_degree=0)

### `lineage_confidence` (WARN)
- `SYNTH_DB.MART.NEW_DASHBOARD_V` score `0.3500` < floor `0.50` (downstream=0, criticality=normal)

### `blast_radius_risk` (FAIL)
- `SYNTH_DB.STG.USERS_CLEAN` feeds `3` downstream node(s) while carrying risk: `stale`

### `graph_drift` (FAIL)
- `newly_missing_evidence`: `SYNTH_DB.MART.NEW_DASHBOARD_V`
- `newly_stale`: `SYNTH_DB.STG.USERS_CLEAN`
- `newly_orphaned`: `SYNTH_DB.RAW.DRIFT_ORPHAN`
- `blast_radius_expansion` on `SYNTH_DB.MART.DAILY_METRICS`: `1` -> `2` downstream
- `blast_radius_expansion` on `SYNTH_DB.RAW.EVENTS_A`: `3` -> `4` downstream
- `blast_radius_expansion` on `SYNTH_DB.RAW.USERS_B`: `3` -> `4` downstream
- `blast_radius_expansion` on `SYNTH_DB.STG.EVENTS_CLEAN`: `2` -> `3` downstream
- `blast_radius_expansion` on `SYNTH_DB.STG.USERS_CLEAN`: `2` -> `3` downstream

## Node Confidence & Blast Radius

| Object | Criticality | Confidence | Recency | Volume | Upstream | Structure | Up | Down | Age (d) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `SYNTH_DB.MART.DAILY_METRICS (Table)` | critical | 0.9373 | 1.00 | 1.00 | 0.75 | 1.00 | 4 | 2 | 0.08 |
| `SYNTH_DB.MART.EXEC_SUMMARY_V (View)` | high | 0.9499 | 1.00 | 1.00 | 0.80 | 1.00 | 5 | 0 | 0.04 |
| `SYNTH_DB.MART.NEW_DASHBOARD_V (View)` | normal | 0.3500 | 0.00 | 0.00 | 0.80 | 1.00 | 5 | 0 | n/a |
| `SYNTH_DB.RAW.DRIFT_ORPHAN (Table)` | normal | 0.9506 | 0.99 | 1.00 | 1.00 | 0.70 | 0 | 0 | 2.00 |
| `SYNTH_DB.RAW.EVENTS_A (Table)` | high | 0.9989 | 1.00 | 1.00 | 1.00 | 1.00 | 0 | 4 | 0.50 |
| `SYNTH_DB.RAW.USERS_B (Table)` | high | 0.9983 | 1.00 | 1.00 | 1.00 | 1.00 | 0 | 4 | 0.75 |
| `SYNTH_DB.STG.EVENTS_CLEAN (Table)` | normal | 0.9994 | 1.00 | 1.00 | 1.00 | 1.00 | 1 | 3 | 0.25 |
| `SYNTH_DB.STG.USERS_CLEAN (Table)` | normal | 0.7444 | 0.36 | 1.00 | 1.00 | 1.00 | 1 | 3 | 115.00 |

## Baseline Drift Summary

- Baseline type: `audit_report`
- Added nodes (2): `SYNTH_DB.MART.NEW_DASHBOARD_V`, `SYNTH_DB.RAW.DRIFT_ORPHAN`
- Removed nodes (0): none
- Added edges: `1` | Removed edges: `0`
- Node churn ratio: `33.33%`
- Mean confidence delta: `-0.1328`
- Worsened checks:
  - `coverage`: `PASS` -> `FAIL`
  - `staleness`: `PASS` -> `WARN`
  - `orphans`: `PASS` -> `WARN`
  - `lineage_confidence`: `PASS` -> `WARN`
  - `blast_radius_risk`: `PASS` -> `FAIL`

## Scope & Non-Deletion Claim

> Audit verdicts reflect only supplied graph and telemetry snapshots. Absence of evidence or staleness is an investigation signal, never proof that an object is safe to drop (deletion_verdict: not_proven).
