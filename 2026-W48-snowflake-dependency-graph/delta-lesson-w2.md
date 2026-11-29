# DELTA lesson — Lab Week 2: the dependency graph (DRAFT for Fri Nov 27)

Format: THE DELTA daily issue, five short sections, each signed J.S.
Numbers below are the module's own measurements on its synthetic fixtures
— the W2 fixture (11 nodes, 10 edges) and the W1 demo edges (20 nodes,
23 edges) — labelled as such, not production numbers.

---

**Build — Edges are a list. A graph answers the question.**

Week 1 turned the log into edges. Edges are a list, and a list does not
answer the question the mapper exists for: what breaks if I change this
table?

Week 2 turns the edges into a graph and asks it three questions. Is there
a cycle? What is dead? What is the blast radius? Then it draws the
picture — Graphviz DOT, shapes by domain, cycles red, dead ends
red-bordered.

The code is in production-ai-lab, folder 2026-W48. Two commands, no
credentials, runs on a checked-in fixture.

J.S.

**Signal — The biggest blast radius is a stage, not a table.**

In the W1 demo graph (20 nodes, 23 edges), the object with the most
downstream dependents is INBOUND — a landing stage — with 11. The raw
ORDERS table is next, with 9.

Nobody thinks about the stage. It is where files land before anyone
looks at them. But one query reads it and writes ORDERS, and ORDERS feeds
everything. Change what lands in the stage and eleven things change.

The load-bearing object is rarely the one with the name on it.

J.S.

**Machine — A "reads" edge and a "writes" edge point in opposite directions.**

This is the bug the parity check caught this week, and it is worth
knowing because every mapper gets it wrong the same way.

A "writes" edge points source → target: the target is built from the
source. A "reads" edge points reader → object: the reader depends on the
object. Same arrow, opposite meaning.

The first version of the graph followed the arrows naively and said 11
objects sit upstream of DAILY_TOTALS. The correct answer is 8 — the
naive walk counted three queries that read ORDERS as if they fed
DAILY_TOTALS. They consume ORDERS. They do not feed it.

The fix is one idea: walk the dependency direction, not the arrow
direction. And the parity check now pins the corrected numbers, so the
next person who touches the walk cannot silently re-break it.

J.S.

**Map — A view's downstream is empty, and that is a lie by omission.**

In this graph, CUSTOMER_360's downstream is 0. Nothing depends on the
view.

That is not true. It is an artifact of how week 1 extracts: a view read
emits view → base table edges, and the query that read the view
disappears. The graph shows what the view reads, not who reads the view.

Know it before you trust the picture. A view with no downstream in this
graph is a view whose readers were never recorded — not a view nobody
uses.

J.S.

**Wildcard — A dead end is a candidate, not a verdict.**

CUSTOMER_PROFILE is written by two writers and read by nobody in the
window. The graph flags it as a dead end.

"Never read" means never read in this window, in this log. A table read
monthly looks dead. A table consumed outside Snowflake looks dead. A
table read by one ad-hoc query is not dead at all — DAILY_TOTALS has
exactly one reader, and the first version of the check flagged it anyway.

The flag starts the investigation. It is not the investigation.

J.S.
