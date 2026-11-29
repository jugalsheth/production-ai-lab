# Snowflake dependency extractor — Mapper W1

## The idea

Your warehouse knows which procedure writes which table. It just never tells you.

`ACCESS_HISTORY` already records every query, every object it touched, every
object it wrote. The extractor reads that view and turns it into edges:
procedure → table, view → table, table → table. No parsing SQL by hand. No
asking the team to keep a wiki current. The wiki is always wrong. The log
isn't.

And it shows its work. `parity.py` runs four checks on every extraction and
prints the gaps instead of hiding them. A mapper that can't say what it
missed is another green dashboard.

## What I changed

Week 1 only. Extraction, nothing else.

- `code/extract.py` — reads `ACCESS_HISTORY`, emits `edges.json`. Two modes:
  `--fixture` runs offline on the checked-in sample, `--live` runs the
  worksheet query against a real account. Credentials come from env vars
  only. The output is byte-identical on re-runs.
- `code/parity.py` — the proof. Four checks: query-count reconciliation,
  object inventory, independent re-derivation, idempotency. All four pass on
  the fixture. The report is in the repo, not in my head.
- `code/queries/access_history_extract.sql` — the live query, runnable in a
  worksheet. Includes the `QUERY_HISTORY` count parity check 1 needs.
- `fixtures/access_history_sample.json` — 16 synthetic access rows, 19
  query-history entries. A procedure writing a table, a view over two tables,
  a CTAS, a dropped object, a query with no objects at all. All names
  invented. Nothing real in here.

Procedure attribution works off `root_query_id`, not CALL parsing. A
procedure's CALL is one row. Every statement it runs points back at that
row. That is straight from Snowflake's own docs.

## What breaks in prod

Plenty. Read `PRODUCTION-NOTES.md` before trusting the edges.

Short version: `ACCESS_HISTORY` misses queries that touch no columns, failed
queries, and anything on a Standard account. It lags up to 3 hours. It only
goes back 365 days. Intermediate views in a chain are invisible — you see
the view you queried and the base table, nothing in between. And an UPDATE
that reads and writes the same table shows up as a write only.

The parity report names every one of those gaps with a number. That is the
whole point.

## Try it

```bash
cd 2026-W47-snowflake-dependency-extractor
python3 code/extract.py --fixture fixtures/access_history_sample.json --out edges.json
python3 code/parity.py --fixture fixtures/access_history_sample.json --edges edges.json
```

No credentials. No network. Two commands, under a minute.

Live mode:

```bash
export SNOWFLAKE_ACCOUNT=... SNOWFLAKE_USER=... SNOWFLAKE_PASSWORD=...
python3 code/extract.py --live --window-days 7 --out edges.json \
    --dump-rows access_rows.json
```

The live path is written from Snowflake's docs and has not been run against a
real account yet. First live run is a W1 follow-up, not a claim.

## Builds on

Week 1 of the mapper. There is no previous week.

## Next

W2: the graph. Edges become a picture you can argue with.
