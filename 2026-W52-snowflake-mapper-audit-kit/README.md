# Snowflake dependency mapper audit kit — Mapper W4

## The idea

A dependency graph without an audit layer is a story you cannot verify.

Mapper W1 extracted dependency edges from `ACCESS_HISTORY`. W2 turned them
into a directed graph with cycles, dead ends, and blast radius. W3 compared
procedure inventories against observed execution without ever claiming
deletion is safe.

Mapper W4 closes the Q1 loop: **given a dependency graph and usage evidence,
can an auditor verify completeness, freshness, structural soundness, risk
concentration, drift from the last sign-off, and that the report itself has
not been tampered with?**

Every report carries an explicit non-deletion caveat
(`deletion_verdict: not_proven`), a pinned reference clock (`as_of`), SHA-256
digests of every input file and policy, and a canonical `report_sha256` (plus
optional HMAC-SHA256 attestation) verifiable offline via `--verify`.

## What the audit checks (and why each matters)

| Check | What it verifies | Why it matters in production |
| --- | --- | --- |
| `evidence_integrity` | Valid timestamps, non-negative counts, no future `last_used > as_of`, no count/timestamp contradictions (`call_count > 0` with `last_used = null`), and snapshot lag (`as_of - meta.extracted_at`). | Corrupted or stale telemetry invalidates every downstream check. Fail on bad evidence before trusting green counts. |
| `coverage` | Bidirectional diff: graph nodes missing usage evidence AND evidence entries missing from the graph, plus **domain-ambiguity** detection when flat evidence matches multiple domains in the graph. | Guarantees completeness in both directions and prevents a table's reads from silently clearing a same-name procedure. |
| `staleness` | Objects whose `last_used` age exceeds `stale_days` (default `90`) relative to the pinned `as_of` clock, plus explicit `never_used` (`call_count = 0`, `last_used = null`) records. | Surfaces dormant objects deterministically without drifting from day to day on wall-clock time. |
| `orphans` | Declared graph nodes with `in_degree = 0` and `out_degree = 0`. | Flags isolated objects disconnected from every mapped pipeline. |
| `structural_integrity` | Dangling edge endpoints (edges referencing undeclared nodes), self-loops, duplicate edges, duplicate nodes, and canonicalized directed cycles (separating W2 read-modify-write pairs from pipeline cycles). | Broken edges and cycles invalidate lineage and change-impact claims. |
| `lineage_confidence` | Deterministic 4-factor score in `[0.0, 1.0]` per node: recency (`0.40`), observation volume (`0.20`), **upstream completeness propagation** (`0.25`), and structural health (`0.15`). | Catches "poisoned upstream" risk where a fresh mart depends on an unverified or stale raw source. |
| `blast_radius_risk` | Transitive downstream reachability over dependency direction (`depends_on`, `reads`, `writes`, `feeds`); flags high-blast-radius nodes (`downstream >= 2` by default) carrying staleness, missing/corrupt evidence, low confidence, or cycle risk. | Separates low-risk cleanup debt from high-impact operational hazards. Also supports `--simulate-impact NODE`. |
| `waiver_hygiene` | Evaluates policy-declared exceptions (`node`, `check`, `owner`, `reason`, `expires_at`). Active waivers downgrade matching findings while keeping them visible; **expired waivers** trigger `FAIL`. | Gives teams a governed, expiring exception path instead of weakening global thresholds forever. |
| `graph_drift` | Optional `--baseline` diff against a prior graph or prior W4 audit report: added/removed nodes and edges, churn ratio, confidence delta, blast-radius expansion, and newly introduced regressions. Emits `SKIP` when no baseline is supplied. | Answers "what regressed since the last signed-off audit?" without pretending an unrun check passed. |

## How to read verdicts and exit codes

- **Check verdicts:** `PASS`, `WARN`, `FAIL`, and `SKIP` (`SKIP` is used only for `graph_drift` when no `--baseline` is passed and never fails a run).
- **Overall verdict:** worst verdict across all checks.
- **Exit codes:**
  - `0` — Overall `PASS` or `WARN` (zero `FAIL` checks), or `--verify` succeeded.
  - `1` — Overall `FAIL` (one or more checks failed).
  - `2` — Input, schema, policy, or CLI error (fail closed).
  - `3` — `--verify` detected report tampering, input digest mismatch, or invalid HMAC signature.

## Synthetic fixture results

All fixtures use synthetic `SYNTH_DB.*` names with pinned `as_of = 2026-12-25T00:00:00Z` (from `meta.extracted_at`):

- **Clean (`fixtures/clean/`):** 6 nodes, 5 edges -> **8 PASS, 0 WARN, 0 FAIL, 1 SKIP** (`graph_drift`), mean confidence `0.9989`, exit `0`.
- **Dirty (`fixtures/dirty/`):** 8 nodes, 7 edges -> **1 PASS, 2 WARN, 5 FAIL, 1 SKIP**, mean confidence `0.6730`, exit `1`:
  - `evidence_integrity` (`FAIL`): 1 corrupt record (`SYNTH_DB.MART.CORRUPT_METRIC`, `call_count=12`, `last_used=null`).
  - `coverage` (`FAIL`): 1 missing-evidence node (`SYNTH_DB.MART.UNTRACKED_KPI`) + 1 unmapped evidence entry (`SYNTH_DB.LEGACY.GHOST_EXPORT`).
  - `staleness` (`WARN`): 1 stale object (`SYNTH_DB.RAW.OLD_BACKFILL`, age `146.0d` > `90d`).
  - `orphans` (`WARN`): 1 orphan (`SYNTH_DB.RAW.ORPHAN_SCRATCH`).
  - `structural_integrity` (`FAIL`): 1 dangling edge (`MISSING_UPSTREAM`) + 1 cycle (`CYCLE_A <-> CYCLE_B`).
  - `lineage_confidence` (`FAIL`): 3 nodes below floor `0.50` (including high-blast-radius `OLD_BACKFILL` at `0.4417`; downstream `STG.BACKFILL_CLEAN` drops to `0.7389` from upstream poisoning).
  - `blast_radius_risk` (`FAIL`): `OLD_BACKFILL` feeds 4 downstream nodes while stale and low-confidence.
- **Drift (`fixtures/drift/` vs `fixtures/clean/expected_report.json`):** 8 nodes, 6 edges -> **3 PASS, 3 WARN, 3 FAIL, 0 SKIP**, `+2/-0` nodes (`33.33%` churn), mean confidence delta `-0.1328`, 8 regressions (`newly_missing_evidence`, `newly_stale`, `newly_orphaned`, and 5 blast-radius expansions), exit `1`.

## Try it

```bash
cd 2026-W52-snowflake-mapper-audit-kit

# 1. Clean audit (exits 0)
python3 code/audit.py \
    --graph fixtures/clean/graph.json \
    --evidence fixtures/clean/evidence.json \
    --out-json /tmp/clean.json \
    --out-md /tmp/clean.md

# 2. Dirty audit (exits 1)
python3 code/audit.py \
    --graph fixtures/dirty/graph.json \
    --evidence fixtures/dirty/evidence.json

# 3. Incremental drift audit against a prior signed-off report (exits 1)
python3 code/audit.py \
    --graph fixtures/drift/graph.json \
    --evidence fixtures/drift/evidence.json \
    --baseline fixtures/clean/expected_report.json

# 4. Change-impact simulation
python3 code/audit.py \
    --graph fixtures/clean/graph.json \
    --evidence fixtures/clean/evidence.json \
    --simulate-impact SYNTH_DB.RAW.EVENTS_A

# 5. Offline tamper-evidence verification (exits 0 if untampered, 3 if modified)
python3 code/audit.py \
    --verify fixtures/dirty/expected_report.json \
    --graph fixtures/dirty/graph.json \
    --evidence fixtures/dirty/evidence.json

# 6. Run full test suite and parity runner
python -m pytest -v
python3 code/parity.py
```

Python 3.11+ standard library only. No Snowflake account, no credentials, no network.

## What breaks in prod

Read `PRODUCTION-NOTES.md` before trusting a green report on a real warehouse.
Short version: this kit proves that a report faithfully reflects the supplied
JSON snapshots — it cannot prove that upstream `ACCESS_HISTORY` extraction
saw dynamic SQL, external readers, failed/zero-column queries, or seasonal
annual jobs outside the telemetry window.

## Builds on

- Mapper W1 ([`2026-W47-snowflake-dependency-extractor`](../2026-W47-snowflake-dependency-extractor/)) — `ACCESS_HISTORY` edge extraction contract and telemetry caveats.
- Mapper W2 ([`2026-W48-snowflake-dependency-graph`](../2026-W48-snowflake-dependency-graph/)) — `(name, domain)` graph semantics, dependency direction, cycles vs read-modify-write, and blast radius.
- Mapper W3 ([`2026-W50-snowflake-unused-procedure-detection`](../2026-W50-snowflake-unused-procedure-detection/)) — domain separation, ambiguity handling, and the `deletion_verdict: not_proven` discipline.
