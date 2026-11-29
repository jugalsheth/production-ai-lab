# DELTA lesson — Lab Week 1: the dependency extractor (DRAFT for Fri Nov 20)

Format: THE DELTA daily issue, five short sections, each signed J.S.
Numbers below are the module's own measurements on its synthetic fixture
(16 access rows, 19 query-history entries, 23 edges, parity 4/4) — labelled
as such, not production numbers.

---

**Build — Your warehouse already knows your dependencies. You just never asked.**

There is a view in Snowflake called ACCESS_HISTORY. Every query, every
object it touched, every object it wrote. It has been sitting there the
whole time.

Week 1 of the lab turns it into edges: procedure → table, view → table,
table → table. Two commands, no credentials, runs on a checked-in fixture.
The code is in production-ai-lab, folder 2026-W47.

J.S.

**Signal — The gap is the product.**

19 queries ran. 16 appear in ACCESS_HISTORY. The missing 3 are not a bug —
one touched no columns, one failed, one was served from metadata. Snowflake
never logs those.

The parity check counts the gap and names each reason. A mapper that hides
its gap is another green dashboard.

J.S.

**Machine — Procedure attribution is a join, not a parse.**

A procedure's CALL is one row. Every statement it runs points back at that
row through root_query_id. No CALL parsing. No scraping query text.

That is straight from Snowflake's docs. The extractor trusts the log's own
bookkeeping instead of re-deriving it.

J.S.

**Map — What the log cannot see.**

Intermediate views in a chain are invisible. Query View_A, which sits on
View_B, which sits on a table — the log records View_A and the table.
View_B does not exist.

Your graph will be wrong in exactly this way. Know it before you draw it.

J.S.

**Wildcard — The wiki is always wrong. The log isn't.**

Every team has a dependency wiki. It was right the week someone wrote it.

The log is current by definition. Build the mapper on the log, and check the
mapper against the log. That is the whole week.

J.S.
