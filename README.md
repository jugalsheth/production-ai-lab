# production-ai-lab — The Compounding Lab

One small proof a week. Each week, one piece of top AI work — reproduced or hardened through a production lens — so that in weeks it reads as a habit, in months as a body of work, and in a year as a corpus.

## The question every module answers

Does this survive contact with reality?

Parity checks. Failure modes. Cost. Latency. If it only works in the demo, it doesn't count.

## How it works

- **One folder per week** — `2026-W47-<slug>/` — runnable code, a README, and a `PRODUCTION-NOTES.md`.
- **Quarterly arcs** — one theme per quarter, so the work compounds instead of scattering.
- **A shared kit** — `lab-kit/` holds the reusable pieces: an eval harness, a cost logger, a parity checker. Each week reuses and extends it.
- **Every week links to the last** — each module's README ends with "Builds on Week N".

## Q1: Proof & evals

Does the AI actually work, and how would you know? Flagship: an open-source Snowflake dependency mapper, built in four weekly slices.

## Weeks

| Week | Module | What it proved |
| --- | --- | --- |
| 2026-W47 | [Snowflake dependency extractor](2026-W47-snowflake-dependency-extractor/) | `ACCESS_HISTORY` already knows every dependency — the extractor just reads it. 23 edges from 16 synthetic queries, parity 4/4. |
| 2026-W48 | [Snowflake dependency graph](2026-W48-snowflake-dependency-graph/) | Edges become a picture you can argue with. The fixture graph (11 nodes, 10 edges) has 1 cycle and 1 dead end; the W1 demo graph (20 nodes, 23 edges) has 0 cycles and its biggest blast radius is a stage, not a table. Parity 5/5. |
| 2026-W49 | [ShellBench mini](2026-W49-shellbench-mini/) | A runnable mini-reproduction of ShellBench: 12 shell tasks, 3 attempts each, correctness and safety graded separately. Pass@1 8.3%, Pass@3 91.7%, Pass 3 0.0% — retries rescue 10 of 11 tasks, and one correct attempt still leaks a secret. Parity 7/7. |
| 2026-W50 | [Snowflake unused-procedure detection](2026-W50-snowflake-unused-procedure-detection/) | Missing from one window is a candidate, not a deletion. The synthetic fixture separates 4 observed procedures, 3 candidates, 1 dropped, 1 ambiguous overloaded name, and 1 orphan. Parity 5/5. |
| 2026-W51 | [EvalSpec mini](2026-W51-evalspec-mini/) | Two scores under one benchmark name can be comparable, not comparable, or unanswerable. An original checker on EvalSpec's field tiers (arXiv:2612.11906): 12 synthetic pairs split 4 / 6 / 2, and missing metadata never passes. Parity 6/6. |
| 2026-W52 | [raven-audit mini](2026-W52-raven-audit-mini/) | Grading a compressed summary instead of the full agent run: a stand-in audit plants 45 labelled defects in synthetic trajectories and judges them full-text vs 128-token chunk projection. The projection keeps tool-sequence defects (18/18) and is blind to defects carried in dropped fields — arguments, results, costs (0/27) — at 14% of the tokens. Parity 6/6. |
| 2026-W52 | [Snowflake mapper audit kit](2026-W52-snowflake-mapper-audit-kit/) | A dependency graph without an audit layer is a story you cannot verify. Nine deterministic checks over the W1–W3 graph and usage evidence — coverage, staleness, orphans, drift, blast radius — with tamper-evident provenance: SHA-256 input digests and a canonical report hash, verifiable offline with `--verify`. Clean fixture 8 PASS / 0 FAIL; dirty fixture catches 5 FAILs including a corrupt evidence record. Parity 6/6, 14/14 tests. |

Next: Q2 — Agents that don't lie. Q1 rollup: [quarters/Q1-proof-and-evals.md](quarters/Q1-proof-and-evals.md).


## The rule

Original work, in my own code. Green jobs lie — the lab is where I prove it, one week at a time.
