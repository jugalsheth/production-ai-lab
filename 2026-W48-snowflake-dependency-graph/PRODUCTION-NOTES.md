# PRODUCTION-NOTES.md — Mapper W2

What the graph gets wrong, what it cannot see, and what it costs. Read
this before you trust the picture.

## The direction problem (resolved, and why it matters)

W1's edges mix two directions, and the blast-radius question needs the
dependency one.

- A "writes" edge `A -> B` means **B depends on A**. B is built from A.
- A "reads" edge `A -> B` means **A depends on B**. A consumes B.

Following stored edges naively to answer "what breaks if I change this
table" gives the wrong answer. The first version of this module did
exactly that, and said 11 objects sit upstream of DAILY_TOTALS. The
correct answer is 8 — the naive walk counted three queries that read
ORDERS as if they fed DAILY_TOTALS. They consume ORDERS; they do not feed
it. `graph.py` now walks the dependency direction (`dep_out` / `dep_in`
in the code), and `parity.py` pins the corrected numbers for both the
fixture and the W1 demo edges. The check caught the bug. That is the
whole point of the lab.

Consequences that follow from the same fact:

- **A view's downstream is empty in this graph.** W1's extractor replaces
  `query -> view` edges with `view -> base table` edges, so the graph
  shows what the view reads, not who reads the view. CUSTOMER_360's
  downstream is 0 — not because nothing uses the view, but because the
  extractor drops the readers. Do not conclude a view is unused from this
  graph. Recovering `query -> view` edges is a W3/W4 hardening item; it
  is also what gives views a real blast radius.
- **A procedure that reads a table it writes is a 2-node dependency
  cycle.** LOAD_ORDERS reads ORDERS and writes ORDERS. That is normal for
  an incremental load — read the current rows, write new ones — so it is
  reported separately as read-modify-write, not as a pipeline cycle. It
  is named, not hidden, and not mistaken for a loop you have to break.

## What the cycle finder does and does not find

- It finds cycles on the stored edges. For W1's edge format only tables
  can sit in a stored cycle, and a table's outgoing edges are always
  "writes", so a stored cycle is exactly a pipeline ordering cycle: a
  table feeding a table that feeds it back. The fixture has one
  (CYCLE_A -> CYCLE_B -> CYCLE_C -> CYCLE_A). The W1 demo graph has none.
- It does **not** find dependency-direction cycles that are not stored
  cycles. A query that writes an upstream table and reads a downstream
  one is a real circular dependency with no stored cycle. That pattern
  needs a dependency-direction cycle finder — a W3 hardening item.
- **Cycle enumeration is exponential in the worst case.** A dense graph
  with many overlapping cycles will take a long time. On a large real
  account, run it on a filtered subgraph (one schema, one pipeline) or
  cap the length with `--max-cycle-length`. The cap is deterministic.
- Long chains can exceed Python's default recursion limit; `find_cycles`
  raises it to 10000. A chain longer than that still breaks it. Same
  remedy: filter first.

## What "dead end" does and does not mean

A dead end is a data object with incoming writes and no consumers — no
outgoing edges, and no incoming "reads" edge. CUSTOMER_PROFILE is the one
in the W1 demo graph: written by REFRESH_MART and by CUSTOMERS, read by
nobody in the window.

It is a candidate, not a verdict.

- "Never read" means never read **in this window, in this log**. A table
  read monthly, or read before the window, looks dead. Widen the window
  before concluding anything.
- A table read by one ad-hoc query is **not** dead. DAILY_TOTALS is
  written by two writers and read by exactly one query (q15) — it has
  one consumer, so it is not a dead end. The first version of the dead-end
  check ignored incoming reads and flagged it. The parity check caught
  that too.
- A table consumed outside Snowflake (an unload, a replication target)
  leaves no read edge. The graph cannot see it. W3 investigates each dead
  end before anything is retired — nothing is dropped on the strength of
  this flag alone.

## What "unfed" does and does not mean

An unfed read is a data object that is read but never written in the
window. RAW sources are supposed to look like this — their data comes
from outside the window or outside the warehouse. CUSTOMERS, INBOUND and
NORMALIZE_EMAIL are unfed in the W1 demo graph, and all three are
expected: a raw table, a landing stage, a function. Flagged, not an
error.

Views are excluded from the unfed list on purpose. A view is a
definition, not a data store, and in W1's graph a view is never written —
flagging every view as unfed would be noise. Procedures and queries are
excluded too: they are actors, not data.

## What W1's gaps do to the graph

Everything W1 cannot see, W2 cannot draw. From W1's PRODUCTION-NOTES:

- **Intermediate views are invisible.** Query View_A, which sits on
  View_B, which sits on a table — the log records View_A and the table.
  The graph shows the view reading a table it never directly touched.
  Your picture is wrong in exactly this way, so know it.
- **No-column queries, failed queries, Standard accounts, 3-hour lag,
  365-day retention.** The graph is a picture of a window, not of the
  warehouse.
- **Dropped objects are flagged, not resolved.** W1's meta lists the
  DROP; W2 marks the endpoint grey and dashed and excludes it from the
  unfed list. A dropped object and a missed object still look the same
  without an inventory — check 2 of W1's parity report is the guardrail.

## Access and cost

- **This module costs nothing to run.** It is local compute on a JSON
  file. The cost is W1's extract query, not this module. A 7-day window
  over a busy account is a metadata scan; use the smallest warehouse you
  have. No numbers here because cost depends on the account — measure it
  on the first live run and write it down.
- **Graphviz is not bundled.** Rendering the DOT needs `dot` installed
  on the machine that renders the picture. Validated here with
  graphviz 2.43.0. The DOT itself is deterministic text; the round-trip
  check in parity.py proves the picture contains exactly the nodes and
  edges the summary counted, with or without Graphviz installed.

## Live mode status

There is no live mode in W2. The W1 demo graph runs on W1's synthetic
fixture edges (20 nodes, 23 edges), not a real account. The first live
graph needs a real W1 extract plus an inventory, and its numbers go here
when it happens. Until then, treat live graphs as unproven — and treat
the fixture numbers as what they are: the module's own measurements on
synthetic data, labelled as such.

## Known gaps for W3

- Query → view edges are dropped by W1's extractor. Views have no
  downstream and no real blast radius until they are recovered.
- Dependency-direction cycle detection (query writes upstream, reads
  downstream) is not implemented. The stored-direction finder covers
  pipeline cycles only.
- Dead ends are candidates. W3's job is to investigate each one — who
  wrote it, when it was last read outside the window, whether anything
  downstream of the warehouse consumes it — before any retirement call.
- No inventory source in live mode yet. W1's check 2 needs an object
  list to resolve orphans; without it, a dropped object and a missed
  object look the same.
