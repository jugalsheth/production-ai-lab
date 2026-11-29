# PRODUCTION-NOTES.md — Mapper W1

What the extractor gets wrong, what it cannot see, and what it costs. Read
this before you trust `edges.json`.

## What ACCESS_HISTORY misses (verified against Snowflake's docs)

The parity report quantifies the gap. This is what is in it.

- **Queries that touch no columns never appear.** `SELECT 1`. A
  metadata-only `SELECT COUNT(*)`. If a query reads no column, Snowflake does
  not log it in `ACCESS_HISTORY`. It is in `QUERY_HISTORY`, and parity
  check 1 counts it and names the reason.
- **Failed queries never appear.** A failed `INSERT` is in `QUERY_HISTORY`
  and nowhere else. A mapper built only on `ACCESS_HISTORY` cannot tell a
  failed write from a write that never happened.
- **Snowflake-provided table functions, Account Usage views, `RESULT_SCAN`.**
  Not logged. Queries against the usage views themselves are invisible.
- **Sequences, stream updates, replication.** A sequence used to generate
  values leaves no record (DDL on a sequence does). Stream maintenance and
  replication movement are not logged.
- **Intermediate views in a chain.** Query `View_A`, which sits on `View_B`,
  which sits on `View_C`, which sits on a table. The log records `View_A`
  and the base table. `View_B` and `View_C` do not exist as far as the
  extractor is concerned. The graph will show a view reading a table it
  never directly touched. That is a Snowflake limitation, not an extractor
  bug — but your graph will be wrong in exactly this way, so know it.
- **Nested UDFs.** A UDF mentioned inside another UDF's definition is not
  recorded in `direct_objects_accessed`.
- **Short queries against hybrid tables only.** These go to
  `AGGREGATE_QUERY_HISTORY` / `AGGREGATE_ACCESS_HISTORY` instead. If your
  account is heavy on hybrid tables, W1's numbers are incomplete.
- **Native App queries can be redacted.** Some rows come back with the SQL
  hidden. The access record still exists; the text does not.

## Latency and retention

- **Lag: up to 3 hours.** The docs say latency for the view "may be up to
  180 minutes". The newest rows are never "now". The extractor prints the
  window it actually covered and the max `QUERY_START_TIME` seen. If the max
  is three hours old, that is normal, not a bug.
- **Retention: 365 days.** Data starts Feb 22, 2021. A window older than a
  year returns nothing, silently. Keep windows inside the year.
- **Parent/root query ids only exist from Jan 2024.** `parent_query_id` and
  `root_query_id` started recording Jan 15–16, 2024 (2023_08 bundle).
  Procedure attribution by `root_query_id` does not work on older history.
  For W1 that does not matter — windows are days, not years.

## Procedure attribution — resolved

How a query is attributed to its calling procedure: **by `root_query_id`,
not by parsing the CALL.**

When a procedure runs, the CALL is one `ACCESS_HISTORY` row, and every SQL
statement the procedure executes gets its own row with `root_query_id` set
to the CALL's `query_id`. The procedure itself appears in the CALL row's
`direct_objects_accessed` with `objectDomain` = `Procedure`. So the
attribution is a join: `root_query_id` → CALL row → procedure name. No
`CALL` parsing, no `QUERY_HISTORY` text scraping.

Limits: nested procedure calls attribute to the outermost CALL (the root),
not the intermediate one. A procedure invoked from inside another procedure
shows up as an object the outer procedure read, not as its own actor. W2
may split that out if the graph needs it.

Source: Snowflake docs, ACCESS_HISTORY view — `parent_query_id` /
`root_query_id` column definitions and usage notes, accessed Nov 17, 2026.
Also confirmed in practice by community write-ups that filter
`ACCESS_HISTORY` on `root_query_id` to get a procedure's inner statements.

## What the edges do and do not mean

- **An UPDATE that reads and writes the same table is one `writes` edge.**
  The extractor does not emit a separate `reads` edge for it. The table is
  connected; the read side of that same statement is not separately recorded.
- **A view read emits `view → base table` edges, not `query → view`.** The
  query node disappears when a view explains the access. The graph shows
  what the data went through, not who asked.
- **COPY loads are `query → stage` plus `query → table`.** There is no
  direct `stage → table` edge in W1. The path exists through the query node.
- **Query nodes are leaves.** A standalone read with no procedure to own it
  becomes `query:<id> → object`. They never dedup across queries — two
  identical SELECTs are two different queries, so they are two edges. W2
  may fold them; W1 keeps them, because dropping a read to make the graph
  prettier is exactly the kind of silent loss this lab exists to catch.
- **`objectDomain` is kept on every edge.** A procedure, a view, and a table
  can share a name. Flattening domains away is how mappers produce edges
  that look right and mean nothing.

## Access and cost

- **Enterprise Edition or higher.** `ACCESS_HISTORY` is not available on
  Standard.
- **Role:** ACCOUNTADMIN by default, or a role with `IMPORTED PRIVILEGES`
  on the `SNOWFLAKE` database.
- **Cost:** the extract query scans `ACCESS_HISTORY` over a bounded window.
  Filter on `query_start_time` and keep windows narrow — the docs warn
  about this, and the SQL does it. A 7-day window over a busy account is a
  metadata scan, not a warehouse-burner. The query itself runs on whatever
  warehouse the role uses; use the smallest one you have. No numbers here
  because cost depends on the account — measure it on the first live run
  and write it down.
- **The `USING` clause lies.** Specifying `USING` in a join can cause
  non-referenced columns to appear in `direct_objects_accessed`. Snowflake's
  own workaround: write `JOIN ... ON ...` instead.

## Live mode status

Written from the docs, not yet run against a real account. The fixture path
is fully verified (parity 4/4). The live path needs a first real run with
an ACCOUNTADMIN-adjacent role, and that run's numbers go here when it
happens. Until then, treat live edges as unproven.

## Known gaps for W2

- Live parity check 1 needs the `QUERY_HISTORY` id list to explain the gap
  per query. Currently it reports counts and skips the verdict.
- Intermediate views are invisible (see above). W2's graph should label
  `view → table` edges that skip levels, not pretend the chain is complete.
- No inventory source in live mode yet. Check 2 needs an object list to
  resolve orphans — without it, a dropped object and a missed object look
  the same.
