# Build report — raven-audit mini (built Mon Dec 21, 2026)

Status: BUILT and verified locally. Jugal picked B — raven-1
trajectory judge audit from the Dec 21 scout, over Mapper W4, which
slips again and stays the Next line. Nothing committed, pushed,
published, posted, or sent. Public ship needs his separate approval
of the exact staged files.

## What was built

`builds/2026-W52-raven-audit-mini/`, matching the W47–W51 layout.

- `code/raven_audit_mini.py` — stdlib-only audit harness: seeded
  synthetic trajectory generator (57 runs: 12 clean, 45 with one
  planted defect across 5 types x 3 positions), a full-text rule
  judge, a 128-token chunk-projection judge (per chunk: ordered
  tool names + tail line), and a summary report (agreement, misses
  by defect type and position, token trade-off). No model calls, no
  API keys, no network.
- `code/parity.py` — six deterministic checks.
- `fixtures/expected.json` — expected summary for the seeded corpus.
- `results.example.json` — real output of the run below.
- `README.md`, `PRODUCTION-NOTES.md`, this report.

No DELTA or LinkedIn draft was created in this build task.

## Design calls

- The projection drops arguments, step results, and per-step costs
  by construction, so blindness to those defect classes is
  structural and checkable, not anecdotal. Tool-name sequence is
  kept, so sequence defects remain visible.
- Fail-closed honesty: the README's first section states this
  audits the projection method on synthetic data with a
  deterministic stand-in judge — not raven-1 — and that
  LangChain's launch numbers are vendor-reported and unverified.
- Benign step costs are capped (60–220) so a clean run's total
  (max ~15,400) can never cross the 20,000 budget on its own; only
  the planted 26,000 step can.
- Defect detectability is decided by which field carries the
  evidence; position is recorded and reported, and in this corpus
  it did not change outcomes (6/15 at every position).

## Verification

- Run (seed 52, well under a second): full judge 57/57 correct;
  projection judge 30/57 (12/12 clean, 18/45 defective).
  By type — full/projection: wrong_tool_blatant 9/9, 9/9;
  skipped_verification 9/9, 9/9; wrong_tool_args 9/9, 0/9;
  silent_failure 9/9, 0/9; cost_blowout 9/9, 0/9.
  Tokens: 36,379 full vs 5,032 projected (ratio 0.138).
  Judges agreed on 30/57 runs.
- Parity 6/6 PASS, exit 0: corpus shape; full judge exact;
  projection always misses args/cost defects; projection keeps
  tool-sequence defects; compression + byte-identical reruns;
  unparseable input raises instead of passing.
- `py_compile` clean for both scripts.
