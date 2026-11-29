# Build report — Mapper W1 (built Tue Nov 17, 2026)

Status: BUILT, verified on the fixture. Nothing committed, pushed, or
published. Ship Fri Nov 20 only after Jugal's approval.

## What was built

Staged at `builds/2026-W47-snowflake-dependency-extractor/` (no local clone
of production-ai-lab existed, so the module is staged here for web-UI upload
on Friday). Layout matches the brief exactly.

- `code/extract.py` — stdlib-only in fixture mode; snowflake-connector lazy
  import for live mode. `--fixture` / `--live` (env-var credentials only).
- `code/parity.py` — the 4 checks. Fixture mode is the ship gate; live mode
  supported with `--access-rows` + `--query-history-count` (+ optional
  `--inventory`).
- `code/queries/access_history_extract.sql` — live query + QUERY_HISTORY
  count query. Joins QUERY_HISTORY for QUERY_TEXT (the brief's design).
- `fixtures/access_history_sample.json` — 16 access rows, 19 query-history
  entries, inventory, known-dropped. All names LAB_DEMO.* (synthetic).
- `edges.example.json` — expected output on the fixture: 23 edges.
- `README.md`, `PRODUCTION-NOTES.md` — Jugal's voice.
- `README-index-update.md` — exact block to add to the repo root README.
- `delta-lesson-w1.md`, `linkedin-post-w1.md` — Friday distribution drafts.

## Verification (all done Nov 17)

- Parity 4/4 PASS on the fixture (exit 0). Report output is in the parent
  agent's build report.
- Fresh-copy run (simulated fresh clone in /tmp): extract 0.05s + parity
  0.16s = 0.21s total, limit 10 min. Output byte-identical across runs and
  matches edges.example.json.
- Secret/name sweep clean: no keys, no Vayner, no account URLs, no literal
  passwords. All fixture names LAB_DEMO.*.
- py_compile clean on both scripts.

## Open questions — resolved

1. Procedure attribution: RESOLVED — `root_query_id` join, not CALL parsing.
   Source: Snowflake docs, ACCESS_HISTORY view (parent_query_id /
   root_query_id, populated since Jan 2024). Nested calls attribute to the
   outermost CALL; noted in PRODUCTION-NOTES.
2. What ACCESS_HISTORY misses: RESOLVED and documented — no-column queries,
   failed queries, Snowflake-provided functions / usage views / RESULT_SCAN,
   sequences, stream updates, replication, intermediate views in a chain,
   nested UDFs, hybrid-table-only queries (go to AGGREGATE_* views), redacted
   Native App queries. Lag up to 3h, retention 365 days, Enterprise+ only.
   Source: Snowflake docs ACCESS_HISTORY usage notes, accessed Nov 17, 2026.
3. lab-kit promotion: NOT promoted. W1 stays self-contained; parity.py is a
   W2 decision (W2 will reuse it unchanged for graph output — promote then).

## Open for Friday

- Live mode is written from the docs and NOT yet run against a real account.
  First live run is a follow-up, not a claim. README + PRODUCTION-NOTES say
  so plainly.
- LinkedIn post needs a 1200x627 image before posting.
- Live parity check 1 needs the QUERY_HISTORY id list for per-query gap
  reasons (currently counts + skip). W2 hardening item.
- Live check 2 needs an inventory file to resolve orphans.
- Ship: upload folder via web UI as Jugal, apply README-index-update.md to
  the root README, then DELTA + LinkedIn post after approval.
