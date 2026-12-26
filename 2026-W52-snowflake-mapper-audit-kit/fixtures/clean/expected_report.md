# Snowflake Mapper Audit Report (Mapper W4)

**Overall Verdict:** `PASS` (exit code `0`)

## Provenance & Integrity

| Field | Value |
| --- | --- |
| Schema version | `mapper-w4-audit/1.0` |
| Reference clock (`as_of`) | `2026-12-25T00:00:00Z` (`evidence_extracted_at`) |
| Policy | `default-v1` (pack: `default`, sha256: `fee4a33e902fbb6c...`) |
| Graph SHA-256 | `5be8e6c787cf9318330a2378794509867875ad034542d033673868f3e6c17c32` |
| Evidence SHA-256 | `c5866233afd5c0fbb674b03cdc5346ec9768459d4dc95263183a8b1976fd7680` |
| Report SHA-256 | `ace5f2f588da8f69c24feba580e5a95486ff4a0919e0318f965bf102ad9a7de6` |
| HMAC Attestation | `unsigned` |

## Executive Summary

- **Checks:** `8` PASS, `0` WARN, `0` FAIL, `1` SKIP
- **Graph:** `6` nodes, `5` edges
- **Coverage:** `0` missing-evidence node(s), `0` unmapped evidence entry(ies), `0` domain ambiguity(ies)
- **Staleness & Orphans:** `0` stale/never-used object(s), `0` orphan node(s)
- **Structure & Risk:** `0` dangling edge(s), `0` cycle(s), `0` risk-amplified high-blast-radius node(s)
- **Lineage Confidence:** mean `0.9989`
- **Waivers:** `0` active, `0` expired

## Check Verdicts

| Check | Verdict | Summary |
| --- | --- | --- |
| `evidence_integrity` | **PASS** | PASS: 0 integrity error(s), 0 warning(s), snapshot lag 0.0d |
| `coverage` | **PASS** | PASS: 0 graph node(s) missing evidence, 0 unmapped evidence entry(ies), 0 domain ambiguity(ies) |
| `staleness` | **PASS** | PASS: 0 stale object(s) (>90d), 0 never-used object(s) |
| `orphans` | **PASS** | PASS: 0 orphan node(s) with 0 incoming and 0 outgoing edges |
| `structural_integrity` | **PASS** | PASS: 0 dangling edge(s), 0 cycle(s), 0 self-loop(s), 0 duplicate edge(s) |
| `lineage_confidence` | **PASS** | PASS: mean confidence 0.9989, 0 node(s) below floor 0.50 (0 critical/high-blast-radius) |
| `blast_radius_risk` | **PASS** | PASS: 0 high-blast-radius node(s) (downstream>=2) carrying staleness/coverage/confidence risk |
| `waiver_hygiene` | **PASS** | PASS: 0 active waiver(s), 0 expired waiver(s) |
| `graph_drift` | **SKIP** | SKIP: no --baseline graph or prior audit report supplied |

## Node Confidence & Blast Radius

| Object | Criticality | Confidence | Recency | Volume | Upstream | Structure | Up | Down | Age (d) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `SYNTH_DB.MART.DAILY_METRICS (Table)` | critical | 0.9998 | 1.00 | 1.00 | 1.00 | 1.00 | 4 | 1 | 0.08 |
| `SYNTH_DB.MART.EXEC_SUMMARY_V (View)` | high | 0.9999 | 1.00 | 1.00 | 1.00 | 1.00 | 5 | 0 | 0.04 |
| `SYNTH_DB.RAW.EVENTS_A (Table)` | high | 0.9989 | 1.00 | 1.00 | 1.00 | 1.00 | 0 | 3 | 0.50 |
| `SYNTH_DB.RAW.USERS_B (Table)` | high | 0.9983 | 1.00 | 1.00 | 1.00 | 1.00 | 0 | 3 | 0.75 |
| `SYNTH_DB.STG.EVENTS_CLEAN (Table)` | normal | 0.9994 | 1.00 | 1.00 | 1.00 | 1.00 | 1 | 2 | 0.25 |
| `SYNTH_DB.STG.USERS_CLEAN (Table)` | normal | 0.9972 | 0.99 | 1.00 | 1.00 | 1.00 | 1 | 2 | 1.25 |

## Scope & Non-Deletion Claim

> Audit verdicts reflect only supplied graph and telemetry snapshots. Absence of evidence or staleness is an investigation signal, never proof that an object is safe to drop (deletion_verdict: not_proven).
