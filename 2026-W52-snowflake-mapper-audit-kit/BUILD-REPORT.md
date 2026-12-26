# Build report — Mapper W4 (built Fri Dec 25, 2026)

Status: BUILT and verified locally on branch `antigravity/mapper-w4-audit-kit`.
Design posted on Issue #1: [ENHANCED DESIGN — Mapper W4](https://github.com/jugalsheth/production-ai-lab/issues/1#issuecomment-8082696052).
Pull request opened for Muse review; not merged.

## What was built

All deliverables live under `2026-W52-snowflake-mapper-audit-kit/` (zero changes outside this folder):

- `code/models.py` — Input loaders and validators supporting both Issue #1's flat `(nodes, edges)` + usage-map schema and Mapper W2's `(name, domain)` + `reads`/`writes` schema. Syntactic errors fail closed (`InputError`, exit 2); semantic telemetry anomalies are captured for `evidence_integrity`.
- `code/policy.py` — Declarative policy packs (`default`, `strict`, `lenient`), custom JSON policy overrides (fail-closed on unknown keys), CLI overrides (`--stale-days`, `--max-snapshot-lag-days`, `--high-blast-radius`), and expiring waiver governance.
- `code/provenance.py` — Canonical JSON serialization (`sort_keys=True`, compact UTF-8), SHA-256 input file digests, tamper-evident `report_sha256`, optional HMAC-SHA256 attestation (`--signing-key-file` / `MAPPER_AUDIT_SIGNING_KEY`), and offline `--verify` engine (exit 3 on tamper/mismatch).
- `code/checks.py` — All 9 deterministic checks (`evidence_integrity`, `coverage`, `staleness`, `orphans`, `structural_integrity`, `lineage_confidence`, `blast_radius_risk`, `waiver_hygiene`, `graph_drift`), 4-factor per-node confidence scoring with upstream completeness propagation, BFS blast-radius analysis, `--simulate-impact`, and baseline regression diffing.
- `code/render.py` — Deterministic Markdown (`--out-md`) and console renderers.
- `code/audit.py` — Main CLI entry point (`audit`, `--simulate-impact`, `--baseline`, `--verify`).
- `code/parity.py` — Standalone 6-check parity runner matching the W47–W52 lab convention.
- `fixtures/clean/` — Clean synthetic graph (6 nodes, 5 edges) + usage evidence + committed `expected_report.json` & `expected_report.md`.
- `fixtures/dirty/` — Dirty synthetic graph (8 nodes, 7 edges) + usage evidence + `policy_with_waivers.json` + committed `expected_report.json` & `expected_report.md`.
- `fixtures/drift/` — Drifted synthetic graph (8 nodes, 6 edges) + usage evidence evaluated against `fixtures/clean/expected_report.json` + committed `expected_report.json` & `expected_report.md`.
- `tests/test_audit.py` — 14 pytest tests covering all fixtures, verdicts, counts, exit codes, tamper verification, HMAC signing, active/expired waivers, policy packs, clock/snapshot lag, domain collisions, change-impact simulation, W2 read-modify-write compatibility, determinism, fail-closed errors, and `parity.py`.
- `README.md`, `BUILD-REPORT.md`, `PRODUCTION-NOTES.md`.

## Where the enhanced design went beyond Issue #1

1. **9 checks instead of 3:** Kept `coverage`, `staleness`, and `orphans` as first-class checks and added `evidence_integrity`, `structural_integrity`, `lineage_confidence`, `blast_radius_risk`, `waiver_hygiene`, and `graph_drift`.
2. **Explicit `SKIP` verdict:** Added `SKIP` (non-failing) for `graph_drift` when no `--baseline` is passed so an unexecuted check is never misrepresented as `PASS`.
3. **Pinned reference clock (`--as-of`):** Defaults cleanly to `evidence.meta.extracted_at` when present (or explicit `--as-of`), preventing daily wall-clock drift on reruns.
4. **Tamper-evident provenance & `--verify`:** Every JSON report embeds input SHA-256 hashes, policy hash, canonical `report_sha256`, and optional HMAC-SHA256 signature; `--verify` fails closed with exit `3` on any mutation.
5. **Domain-collision protection & W2 compatibility:** Preserves `(name, domain)` tuples so flat evidence matching multiple domains triggers `domain_ambiguity` instead of silently crediting the wrong object, and separates W2 read-modify-write pairs from pipeline cycles.
6. **Expiring waivers & policy packs:** Supports `default`, `strict`, and `lenient` packs plus owner-attributed waivers that automatically fail `waiver_hygiene` once expired.
7. **Structured exit codes (`0`/`1`/`2`/`3`):** Preserves `0` (no FAIL) and `1` (any FAIL), adding `2` for malformed inputs/CLI errors and `3` for `--verify` tamper failures.

## What was deliberately cut

- Live Snowflake connectivity and SQL AST parsing (offline stdlib-only JSON contract).
- Asymmetric PKI / KMS / Sigstore signing (stdlib HMAC-SHA256 + SHA-256 instead; clean swap point in `provenance.py`).
- Multi-run persistent audit database (single `--baseline` diff instead of a history ledger).
- Column-level lineage and PII taint propagation (object-level graph only).
- Alerting webhooks or automated remediation (strictly read-only; CI wraps exit codes).

## Verification results

Fresh test run from `2026-W52-snowflake-mapper-audit-kit/` on Python 3.12.16 (`pytest 9.2.0`):

- `python -m pytest -v` -> **14 passed in 2.16s** (exit `0`).
- `python3 code/parity.py` -> **6/6 checks pass** (exit `0`).
- `python3 -m py_compile code/*.py` -> clean (exit `0`).
- Clean fixture CLI: exit `0` (`8 PASS, 0 WARN, 0 FAIL, 1 SKIP`, mean confidence `0.9989`).
- Dirty fixture CLI: exit `1` (`1 PASS, 2 WARN, 5 FAIL, 1 SKIP`, mean confidence `0.6730`).
- Drift fixture CLI (vs clean baseline): exit `1` (`3 PASS, 3 WARN, 3 FAIL, 0 SKIP`, `33.33%` churn, `8` regressions).

## Uncertainties and honest gaps

- **Synthetic fixtures only:** No live Snowflake warehouse was touched. Real `ACCESS_HISTORY` extracts at scale (10k+ nodes) may need a tighter `max_cycle_length` cap in `_find_cycles` because elementary cycle enumeration is exponential in dense cyclic graphs.
- **Confidence weights are opinionated defaults:** The `0.40 / 0.20 / 0.25 / 0.15` weighting in `lineage_confidence` is transparent and hand-verifiable, but not yet calibrated against historical warehouse incident data.
- **Root README untouched:** Per Issue #1 rules, the root `README.md` index update is left for a separate post-review step.
