# Snowflake dependency graph — Mapper W2

## The idea

Week 1 turned the log into edges. Edges are a list. A list does not answer
the question the mapper exists for: **what breaks if I change this table?**

Week 2 turns the edges into a graph and asks it three questions.

- **Is there a cycle?** A table feeding a table that feeds it back is a
  pipeline that can never be reasoned about in order. The fixture has one
  on purpose. The W1 demo graph has none.
- **What is dead?** A table that is written and consumed by nothing is a
  candidate for removal — W3's unused-procedure detection starts here.
- **What is the blast radius?** Change one object, count everything that
  depends on it. In the W1 demo graph the answer is not the table you
  would guess. It is the stage.

And it draws the picture. `graph.py` emits Graphviz DOT — shapes by
domain, writes solid, reads dashed, cycles red, dead ends red-bordered,
dropped objects grey. The picture is the demo for the Dec 10 dbt talk.

The graph also shows its work. `parity.py` runs five checks and prints
the gaps instead of hiding them. A mapper that can't say what it missed
is another green dashboard.

## What I changed

Week 2 only. Graph, nothing else.

- `code/graph.py` — reads W1's edges JSON, builds the directed graph.
  Cycle detection, dead-end detection, unfed reads, dropped-object
  flagging, weakly-connected components, downstream/upstream by BFS, DOT
  output. Stdlib only. Deterministic — same input, byte-identical output.
- `code/parity.py` — the proof. Five checks: the fixture graph matches
  the expected values exactly; the W1 demo edges match hand-computed
  values; determinism (two runs byte-identical); DOT validity
  (`dot -Tcanon`); DOT round-trip (the picture contains exactly the nodes
  and edges the summary counted). All five pass.
- `fixtures/graph_sample_edges.json` — 10 hand-built edges in W1's format.
  One cycle, one dead end, two unfed reads, one dropped object. All names
  LAB_DEMO.* (synthetic).
- `fixtures/graph_expected.json` — the expected values for the fixture,
  counted by hand.
- `graph.example.json`, `graph.example.dot` — the expected output on the
  fixture.

One thing the build caught, and the parity check caught it: W1's edges mix
two directions. A "reads" edge points reader → object. A "writes" edge
points source → target. Following stored edges naively to answer "what
breaks" gives the wrong answer — the first version said 11 objects sit
upstream of DAILY_TOTALS. The correct answer is 8. The graph now walks
the dependency direction (a writes edge means the target depends on the
source; a reads edge means the source depends on the target), and the
parity check pins the corrected numbers. That is the whole point of the
lab: the check is the product.

## What breaks in prod

Plenty. Read `PRODUCTION-NOTES.md` before trusting the picture.

Short version: the graph only knows what ACCESS_HISTORY saw, so W1's gaps
carry over — no-column queries, failed queries, intermediate views
invisible, 3-hour lag, 365-day retention. A view's downstream is empty in
this graph, because W1's extractor replaces query→view edges with
view→table edges: the graph shows what the view reads, not who reads the
view. A dead end is a candidate, not a verdict — "never read" means
never read in this window, in this log. And cycle enumeration is
exponential in the worst case; on a large real graph, run it on a filtered
subgraph or cap the length with `--max-cycle-length`.

The parity report names every one of those gaps with a number. That is
the whole point.

## Try it

```bash
cd 2026-W48-snowflake-dependency-graph
python3 code/graph.py --edges fixtures/graph_sample_edges.json \
    --out graph.json --dot graph.dot
python3 code/parity.py --fixture fixtures/graph_sample_edges.json \
    --expected fixtures/graph_expected.json
```

No credentials. No network. Two commands, under a second.

The W1 demo graph, from last week's edges:

```bash
python3 code/graph.py \
    --edges ../2026-W47-snowflake-dependency-extractor/edges.example.json \
    --out w1-graph.json --dot w1-graph.dot
python3 code/graph.py \
    --edges ../2026-W47-snowflake-dependency-extractor/edges.example.json \
    --blast LAB_DEMO.RAW.ORDERS
dot -Tpng w1-graph.dot -o w1-graph.png
```

The DOT renders with Graphviz (`dot`). It is not bundled — install it on
the machine that renders the picture.

## Builds on

Week 1 of the mapper — the extractor. W2 reads W1's edges JSON unchanged.
No W1 code was modified.

## Next

W3: unused-procedure detection (Dec 4). The dead-end list is the starting
point — which procedures write tables nothing reads, and which of those
are safe to retire.
