# Build report — Mapper W2 (built Mon Nov 23, 2026)

Status: BUILT, verified on the fixture and on W1's demo edges. Nothing
committed, pushed, or published. Ship Fri Nov 27 only after Jugal's
approval — together with W1, which was built Nov 17 and never shipped.

## What was built

Staged at `builds/2026-W48-snowflake-dependency-graph/`. Layout matches
W1's layout.

- `code/graph.py` — stdlib-only. Reads W1's edges JSON, builds the
  directed graph. Cycle detection (stored-direction pipeline cycles),
  read-modify-write detection, dead ends, unfed reads, dropped-object
  flagging, weakly-connected components, downstream/upstream by BFS over
  the dependency direction, DOT output. `--blast` / `--upstream` print
  one node's sets; `--drop-queries` drops query nodes and prints how
  many; `--max-cycle-length` caps cycle enumeration.
- `code/parity.py` — the 5 checks. Fixture mode is the ship gate; the W1
  demo edges are check 2. Mirrors W1's parity.py format
  (PARITY REPORT, [PASS]/[FAIL]/[SKIP], exit 0/1/2).
- `fixtures/graph_sample_edges.json` — 10 hand-built edges in W1's
  format: one cycle, one dead end, two unfed reads, one dropped object.
  All names LAB_DEMO.* (synthetic).
- `fixtures/graph_expected.json` — expected values, counted by hand.
- `graph.example.json`, `graph.example.dot` — expected output on the
  fixture.
- `README.md`, `PRODUCTION-NOTES.md` — Jugal's voice.
- `README-index-update.md` — combined W1+W2 block for the repo root
  README. Supersedes W1's `README-index-update.md` (which covered W1
  only and said "Next: W2").
- `delta-lesson-w2.md`, `linkedin-post-w2.md` — Friday distribution drafts.

## Verification (all done Nov 23)

- **Parity 5/5 PASS (exit 0).**
  - Check 1, fixture graph: 11 nodes, 10 edges, 1 cycle
    (CYCLE_A → CYCLE_B → CYCLE_C → CYCLE_A), 0 read-modify-write,
    1 dead end (DEAD_END), 2 unfed reads (SOURCE_A, ORPHAN_READ),
    1 dropped (GONE_TABLE), 3 components (sizes 7, 2, 2), largest blast
    radius SOURCE_A (6 downstream). Downstream: CYCLE_A 4, LOAD_CYCLE 5,
    SOURCE_A 6. Upstream(DEAD_END) 5.
  - Check 2, W1 demo edges: 20 nodes, 23 edges, 0 cycles,
    1 read-modify-write (LOAD_ORDERS ↔ ORDERS), 1 dead end
    (CUSTOMER_PROFILE), 3 unfed reads (CUSTOMERS, INBOUND,
    NORMALIZE_EMAIL), 1 dropped (LEGACY_EVENTS), 2 components
    (sizes 18, 2), largest blast radius INBOUND (Stage, 11 downstream).
    Downstream(ORDERS) 9. Upstream(DAILY_TOTALS) 8.
  - Check 3, determinism: graph JSON + DOT byte-identical across two runs.
  - Check 4, DOT validity: `dot -Tcanon` accepted the DOT file
    (Graphviz 2.43.0, installed here for validation).
  - Check 5, DOT round-trip: 11 nodes and 10 edges in the DOT, matching
    the graph.
- **Rendered both DOTs to PNG** (`dot -Tpng`): the fixture graph and the
  W1 demo graph both render. The W1 render reads as intended — dead end
  red-bordered (CUSTOMER_PROFILE), dropped object grey and dashed
  (LEGACY_EVENTS), read-modify-write edges orange
  (LOAD_ORDERS → ORDERS), query nodes grey diamonds, procedures boxes,
  tables cylinders, view ellipse, stage folder, function hexagon.
- **Fresh-copy run** (simulated fresh clone in /tmp, W1 + W2 folders):
  graph + parity in 0.35s total, parity 5/5 PASS. Limit 10 min.
- **Secret/name sweep clean:** no keys, no Vayner, no account URLs, no
  literal passwords. All fixture names LAB_DEMO.*.
- py_compile clean on both scripts.

## Two bugs the parity check caught (both fixed, both documented)

1. **Blast radius walked the wrong direction.** W1's edges mix two
   directions: "reads" points reader → object, "writes" points source →
   target. The first version followed stored edges naively and reported
   upstream(DAILY_TOTALS) = 11. The correct answer is 8 — the naive walk
   counted three queries that read ORDERS as if they fed DAILY_TOTALS.
   Fixed by walking the dependency direction (`dep_out` / `dep_in` in
   `graph.py`), and the parity check now pins the corrected numbers for
   both the fixture and the W1 edges. The direction lesson is written up
   in PRODUCTION-NOTES.md and is the Machine section of the DELTA lesson.
2. **Dead ends ignored incoming reads.** The first version flagged any
   written table with no outgoing edges as dead — which flagged
   DAILY_TOTALS, a table read by exactly one query (q15). A table with
   one consumer is not dead. Fixed: a dead end needs incoming writes,
   no outgoing edges, AND no incoming reads. The parity check caught
   that too.

## Open questions — resolved

1. Cycle semantics: RESOLVED — cycles are found on the stored edges,
   which for W1's format is exactly the pipeline ordering cycle (only
   tables can sit in a stored cycle; a table's outgoing edges are always
   writes). Read-modify-write is reported separately. Dependency-direction
   cycles that are not stored cycles (query writes upstream, reads
   downstream) are a documented gap for W3.
2. Query nodes: RESOLVED — kept by default (dropping a read to make the
   graph prettier is the silent loss W1 exists to catch). `--drop-queries`
   removes them and prints the count.
3. lab-kit promotion: NOT promoted. W2 stays self-contained, like W1.
   The two modules share only the edges JSON format, which is a contract,
   not code. Promoting a kit is a W4/rollup decision, once a third module
   reuses something real.

## Open for Friday (W1+W2 ship)

- Ship is one action: upload both folders via web UI as Jugal, apply the
  combined `README-index-update.md` (in this folder — it supersedes W1's
  index update) to the repo root README, then DELTA + LinkedIn post after
  approval.
- LinkedIn post needs a 1200x627 image before posting. The rendered W1
  graph PNG is the natural image — crop it to 1200x627; the full render
  is wide, so check the labels stay legible at that crop.
- Live mode: there is none in W2. The first live graph needs a real W1
  extract plus an inventory. Until then, all numbers are the modules' own
  measurements on synthetic fixtures, labelled as such.
- Graphviz is installed on this machine (2.43.0) for DOT validation, but
  it is not bundled in the module — the machine that renders the picture
  needs `dot` installed.
