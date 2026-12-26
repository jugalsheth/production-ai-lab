# PRODUCTION-NOTES.md — Mapper W4

What this audit kit proves, what it **still cannot catch**, and what a real
production deployment needs next.

## What the audit actually proves (and nothing more)

A green (`PASS`) report with a valid `--verify` signature proves only this:

1. The supplied graph JSON and usage-evidence JSON were evaluated
   deterministically under the recorded policy and `as_of` clock.
2. Neither the report nor the pinned input files were altered after the audit
   ran.
3. Within those supplied snapshots, the recorded checks met the policy
   thresholds.

It does **not** prove the graph is complete with respect to the live Snowflake
account, nor that any stale or orphan object is safe to drop
(`deletion_verdict: not_proven`).

## Failure modes this audit still cannot catch

### 1. Upstream extraction blind spots (garbage-in before hashing)
- **Dynamic SQL & string-constructed queries:** Stored procedures or external
  orchestrators that build SQL dynamically may reference objects that never
  appear in static lineage or only appear on rare branches.
- **Snowflake `ACCESS_HISTORY` gaps (carried from W1–W3):**
  - Failed queries and queries touching no columns do not emit rows.
  - Up to ~3 hours of view lag and 365-day retention bounds.
  - External consumers (BI extracts, reverse-ETL tools reading via shares,
    `COPY INTO` stages, Snowpipe, or replication targets) may leave weak or
    indirect trails depending on how W1 extracted edges.
- **Poisoned upstream extractors:** SHA-256 provenance proves the input file
  did not change *after* the audit ran. If the upstream exporter itself dropped
  half the warehouse tables before writing `graph.json` and `evidence.json`
  consistently, both files can agree with each other and still pass `coverage`!
  (`graph_drift` against a prior signed-off baseline partially catches sudden
  drops, but cannot catch a blind spot that existed from day one.)

### 2. Window & seasonality traps
- **Annual / quarterly / incident-only jobs:** A 90-day staleness threshold
  marks year-end tax tables, quarterly close procedures, and disaster-recovery
  scripts as stale. Expiring waivers help document known seasonal exceptions,
  but someone must still discover and register them.
- **Silent single-hit queries:** An ad-hoc `SELECT * LIMIT 10` resets
  `last_used` and makes a dead table look fresh. Our `volume` confidence factor
  dampens `call_count = 1` (`0.30` vs `1.00` at `>= 10`), which lowers
  confidence, but does not distinguish human ad-hoc peeks from production jobs.

### 3. Object-level vs column-level and signature-level limits
- **No column-level lineage:** A table may be actively read for columns `A, B`
  while column `C` (and the upstream pipeline computing `C`) is completely
  dead. Object-level graphs hide column-level dead weight and PII taint.
- **Overloaded procedures (carried from W3):** When upstream inputs identify
  procedures by name without argument signatures, domain-aware matching
  prevents Table/Procedure collisions but cannot disambiguate two overloaded
  procedures with the same name.

### 4. Cryptographic & operational limits of stdlib HMAC
- **Shared-secret symmetry:** Stdlib HMAC-SHA256 requires both the CI runner
  (signer) and the auditor (verifier) to share the same secret key. Anyone who
  can verify an HMAC-signed report with that key could also forge a new report.
- **Wall-clock fallback:** If neither `--as-of` nor `evidence.meta.extracted_at`
  is supplied, the tool falls back to UTC wall clock (`clock_source: "wall_clock"`).
  Production CI should enforce `--as-of` or require `meta.extracted_at` and
  reject `clock_source == "wall_clock"`.

### 5. Graph scale limits
- **Cycle enumeration complexity:** Elementary directed cycle enumeration in
  `_find_cycles` is worst-case exponential on dense cyclic subgraphs (bounded
  here by `max_cycle_length = 20`). Large production warehouses (10k+ objects)
  should decompose via Tarjan's strongly connected components (SCCs) first and
  report SCCs before enumerating elementary cycles.

## What a real production deployment needs next

1. **Asymmetric signing & transparency log:** Replace HMAC-SHA256 in
   `code/provenance.py` with KMS / HSM / Sigstore keyless signing so CI can
   sign with a private identity and auditors verify with a public key.
2. **Independent catalog cross-check:** Compare `graph.json` node counts
   against `SNOWFLAKE.ACCOUNT_USAGE.TABLES` / `VIEWS` / `PROCEDURES` directly
   so a silently truncated extractor cannot pass `coverage`.
3. **Persistent audit ledger & trend alerts:** Store sealed JSON reports in
   immutable object storage (WORM / S3 Object Lock) and automatically feed the
   last signed-off report into `--baseline` on every scheduled run.
4. **Role/user-aware usage telemetry:** Separate service-account production
   reads from human ad-hoc exploration in `evidence.json` so one developer's
   `SELECT` cannot mask a dead production table.
5. **SCC-first cycle detection & column-level extension:** Upgrade cycle
   reporting to SCC decomposition for 100k-edge graphs and extend the input
   contract to `base_objects_accessed[].columns` when column-level governance
   is needed.

## Live status

Verified only on synthetic `SYNTH_DB.*` fixtures. No real Snowflake account,
production schema, or external network service was accessed.
