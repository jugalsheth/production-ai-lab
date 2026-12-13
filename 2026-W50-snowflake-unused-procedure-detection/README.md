# Snowflake unused-procedure detection — Mapper W3

## The idea

A procedure missing from one week of logs is a question, not a deletion.

Week 1 extracted dependency edges. Week 2 turned them into a graph and
found written tables nothing consumed. Week 3 compares a procedure
inventory with those edges and names exactly what the evidence supports:
observed, candidate, dropped, or ambiguous.

It never says safe to delete. Every record carries
`deletion_verdict: "not_proven"`.

## What I changed

Week 3 only. Detection and evidence, nothing else.

- `code/unused.py` — reads W1 edges plus an inventory in W1's
  `objectName` / `objectDomain` shape. A procedure is observed when it
  is the actor on a read/write edge or appears as a nested-procedure
  target. Inventory-only names become
  `candidate_no_observed_execution`. DROP records and overloaded names
  are separated instead of being called unused. Observed procedures
  missing from inventory are reported as orphans. Outputs use W2's
  consumption rule: one reader is still a consumer.
- `code/parity.py` — five checks: hand-counted fixture, W1 demo,
  determinism, safety invariants, malformed input failing closed.
- `fixtures/` — 9 synthetic W1-format edges and an 11-entry inventory:
  actor, nested helper, read-only procedure, dead output, two quiet
  procedures, a same-name table, a dropped procedure, two overload
  entries, and one observed orphan. All names are `LAB_DEMO.*`.
- `unused.example.json` — deterministic fixture output: 4 observed,
  3 candidates, 1 dropped, 1 ambiguous name, 1 orphan.

One limit shaped the design. W1 does not emit a caller edge for a
top-level CALL: the CALL defines the actor and its inner statements emit
the edges. These inputs can show observed execution evidence. They
cannot list callers.

## What breaks in prod

Read `PRODUCTION-NOTES.md` before investigating a candidate.

Short version: a monthly procedure looks quiet in a weekly window.
Failed and no-column queries are missing from ACCESS_HISTORY. The log
lags and has finite retention. A stale inventory creates false
candidates and orphans. W1 edges identify procedures by name, so
overloads are ambiguous. The supplied schema has no task, external
scheduler, or dynamic-call evidence fields, so this module cannot use
them to clear a name.

An observed procedure can also write an unconsumed table. That is a
separate finding, not proof the procedure is unused.

## Try it

```bash
cd 2026-W50-snowflake-unused-procedure-detection
python3 code/unused.py --edges fixtures/unused_sample_edges.json \
    --inventory fixtures/procedure_inventory.json --out unused.json
python3 code/parity.py --fixture fixtures/unused_sample_edges.json \
    --inventory fixtures/procedure_inventory.json \
    --expected fixtures/unused_expected.json
```

No credentials. No network. The parity check also reads the sibling W1
demo edges and inventory.

## Builds on

W1's extractor and W2's graph. The edges JSON and inventory shape are
the contract; this module stays self-contained.

## Next

Mapper W4: the audit kit and README. One place to run the slices and
see every gap they named.
