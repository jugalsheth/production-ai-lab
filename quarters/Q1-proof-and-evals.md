# Q1: Proof & evals — rollup

## The quarter's question

Does the AI actually work, and how would you know?

Q1's answer, built one week at a time: you know by checking — parity against a fixture you control, evidence you can re-verify, and a report that proves it hasn't been tampered with after the fact.

## What was built, week by week

| Week | Module | What the evidence showed |
| --- | --- | --- |
| 2026-W47 | Snowflake dependency extractor (Mapper W1) | `ACCESS_HISTORY` already knows every dependency — the extractor just reads it. 23 edges from 16 synthetic queries. Parity 4/4. |
| 2026-W48 | Snowflake dependency graph (Mapper W2) | Edges become a picture you can argue with. Fixture graph (11 nodes, 10 edges): 1 cycle, 1 dead end. W1 demo graph (20 nodes, 23 edges): 0 cycles, biggest blast radius is a stage, not a table. Parity 5/5. |
| 2026-W49 | ShellBench mini | A runnable mini-reproduction of ShellBench: 12 shell tasks, 3 attempts each, correctness and safety graded separately. Pass@1 8.3%, Pass@3 91.7% — retries rescue 10 of 11 tasks, and one correct attempt still leaks a secret. Parity 7/7. |
| 2026-W50 | Snowflake unused-procedure detection (Mapper W3) | Missing from one window is a candidate, not a deletion. The fixture separates 4 observed procedures, 3 candidates, 1 dropped, 1 ambiguous overloaded name, 1 orphan. Parity 5/5. |
| 2026-W51 | EvalSpec mini | Two scores under one benchmark name can be comparable, not comparable, or unanswerable. 12 synthetic pairs split 4 / 6 / 2, and missing metadata never passes. Parity 6/6. |
| 2026-W52 | raven-audit mini | Grading a compressed summary instead of the full run: the 128-token chunk-projection judge keeps tool-sequence defects (18/18) and is blind to defects carried in dropped fields — arguments, results, costs (0/27) — at 14% of the tokens. Full-text judge 57/57, projection judge 30/57. Parity 6/6. |
| 2026-W52 | Snowflake mapper audit kit (Mapper W4) | The flagship's closing slice: 9 deterministic checks over the W1–W3 graph and usage evidence, tamper-evident provenance (SHA-256 input digests + canonical `report_sha256`, optional HMAC), offline `--verify`, expiring waivers, policy packs. 14/14 pytest, parity 6/6. |

## The flagship, end to end

The Snowflake dependency mapper is one chain, not four projects:

1. **Extract** (W1) — read the dependency edges the warehouse already recorded.
2. **Graph** (W2) — make the edges arguable: cycles, dead ends, blast radius.
3. **Detect** (W3) — compare inventory against observed execution, and refuse to call absence proof: every report carries `deletion_verdict: not_proven`.
4. **Audit** (W4) — verify the graph's completeness, freshness, structural soundness, drift from the last sign-off, and that the report itself is untampered.

W4's fixture results: clean fixture 8 PASS / 0 WARN / 0 FAIL / 1 SKIP, mean lineage confidence 0.9989, exit 0; dirty fixture 1 PASS / 2 WARN / 5 FAIL / 1 SKIP, mean confidence 0.6730, exit 1; drift fixture vs the clean baseline 3 PASS / 3 WARN / 3 FAIL, 33.33% churn, 8 regressions, exit 1. W4's loaders accept W2's `(name, domain)` graph schema directly — the slices compose by design, not by glue code written afterwards.

## Fresh end-to-end re-verification (Dec 28, 2026)

The whole chain was re-run from a fresh checkout of `main` (HEAD `968c31b`, the W4 merge) — not the build-time numbers restated:

| Check | Build time (Dec 25) | Fresh re-run (Dec 28) |
| --- | --- | --- |
| W1 extractor parity | 4/4 | 4/4 PASS |
| W2 graph parity | 5/5 | 4/5 PASS + 1 SKIP (see note) |
| W3 unused-procedure parity | 5/5 | 5/5 PASS |
| W4 audit-kit parity | 6/6 | 6/6 PASS |
| W4 pytest | 14/14 | 14/14 PASS |
| W4 clean / dirty / drift fixtures | 8P/0F/1S · 1P/2W/5F/1S · 3P/3W/3F, churn 33.33%, 8 regressions | identical, incl. mean confidence 0.9989 / 0.6730 |
| W4 provenance `--verify` | passes valid, exit 3 on tamper | VERIFIED on all three freshly generated reports; tamper still exits 3 |

Note on the W2 SKIP: parity check 4 validates the DOT output with Graphviz (`dot -Tcanon`) and skips when Graphviz is not installed. The re-run machine has no Graphviz, so the check reported SKIP — a skip, not a pass, per the lab's own discipline. The other four W2 checks (fixture match, W1-edges hand-computed values, determinism, DOT round-trip) all passed.

## What Q1 proved

- **A green check is a claim, not a fact.** Every module ships a parity runner that re-derives its headline numbers from fixtures, so the claim can be re-tested by anyone, any time.
- **Absence is not evidence.** W3's discipline — a missing procedure is a candidate, never a deletion — is the same discipline W4 applies to drift: an unrun check reports `SKIP`, never `PASS`.
- **Compression loses exactly the fields that matter.** raven-audit showed a cheaper judge going blind to arguments, results, and costs — the fields where failures hide.
- **A report you can't verify is a story.** W4 closes the quarter by making the audit itself auditable: pinned reference clock, input digests, canonical report hash, offline verification.

## Honest gaps

- All fixtures are synthetic. No live warehouse was touched in any week; scale behaviour (e.g. cycle enumeration on 10k+ node graphs) is untested.
- W4's lineage-confidence weights (0.40 / 0.20 / 0.25 / 0.15) are transparent, hand-verifiable defaults — not calibrated against historical incident data.
- Vendor numbers quoted in individual weeks (e.g. benchmark authors' own results) are labelled as reported, never re-verified by the lab.

## Next

Q2: Agents that don't lie — tool use, retries, idempotency, guardrails. The mapper's `deletion_verdict: not_proven` discipline is the seed: an agent's "done" should carry the same burden of proof as an audit report.
