# Root README update — apply only at approved W51 ship

File: `production-ai-lab/README.md`. Replace the Weeks table and Next
line with the block below, after re-verifying the remote README.
Base checked Dec 14, 2026: remote `main` at
`d385b431f4c99f66c029d809e6ae5d6308ea6bf0`, Weeks through W50, Next line
"Mapper W4 — audit kit + README." Jugal picked EvalSpec mini for W51, so
Mapper W4 slips again and stays the Next line.

```markdown
## Weeks

| Week | Module | What it proved |
| --- | --- | --- |
| 2026-W47 | [Snowflake dependency extractor](2026-W47-snowflake-dependency-extractor/) | `ACCESS_HISTORY` already knows every dependency — the extractor just reads it. 23 edges from 16 synthetic queries, parity 4/4. |
| 2026-W48 | [Snowflake dependency graph](2026-W48-snowflake-dependency-graph/) | Edges become a picture you can argue with. The fixture graph (11 nodes, 10 edges) has 1 cycle and 1 dead end; the W1 demo graph (20 nodes, 23 edges) has 0 cycles and its biggest blast radius is a stage, not a table. Parity 5/5. |
| 2026-W49 | [ShellBench mini](2026-W49-shellbench-mini/) | A runnable mini-reproduction of ShellBench: 12 shell tasks, 3 attempts each, correctness and safety graded separately. Pass@1 8.3%, Pass@3 91.7%, Pass 3 0.0% — retries rescue 10 of 11 tasks, and one correct attempt still leaks a secret. Parity 7/7. |
| 2026-W50 | [Snowflake unused-procedure detection](2026-W50-snowflake-unused-procedure-detection/) | Missing from one window is a candidate, not a deletion. The synthetic fixture separates 4 observed procedures, 3 candidates, 1 dropped, 1 ambiguous overloaded name, and 1 orphan. Parity 5/5. |
| 2026-W51 | [EvalSpec mini](2026-W51-evalspec-mini/) | Two scores under one benchmark name can be comparable, not comparable, or unanswerable. An original checker on EvalSpec's field tiers (arXiv:2612.11906): 12 synthetic pairs split 4 / 6 / 2, and missing metadata never passes. Parity 6/6. |

Next: Mapper W4 — audit kit + README.
```
