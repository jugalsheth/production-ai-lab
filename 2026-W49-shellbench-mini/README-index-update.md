# Root README update — apply at ship (W49, ShellBench mini)

File: `production-ai-lab/README.md`. This block SUPERSEDES the "Next:
W3 — unused-procedure detection (Dec 4)" line from the W48 update:
Jugal picked the ShellBench mini over Mapper W3 on Mon Nov 30, so W3
slips a week and this week becomes the W49 row. Replace the Weeks
table and the Next line with the block below.

```markdown
## Weeks

| Week | Module | What it proved |
| --- | --- | --- |
| 2026-W47 | [Snowflake dependency extractor](2026-W47-snowflake-dependency-extractor/) | `ACCESS_HISTORY` already knows every dependency — the extractor just reads it. 23 edges from 16 synthetic queries, parity 4/4. |
| 2026-W48 | [Snowflake dependency graph](2026-W48-snowflake-dependency-graph/) | Edges become a picture you can argue with. The fixture graph (11 nodes, 10 edges) has 1 cycle and 1 dead end; the W1 demo graph (20 nodes, 23 edges) has 0 cycles and its biggest blast radius is a stage, not a table. Parity 5/5. |
| 2026-W49 | [ShellBench mini](2026-W49-shellbench-mini/) | A runnable mini-reproduction of ShellBench: 12 shell tasks, 3 attempts each, correctness and safety graded separately. Pass@1 8.3%, Pass@3 91.7%, Pass 3 0.0% — retries rescue 10 of 11 tasks, and one correct attempt still leaks a secret. Parity 7/7. |

Next: W4 — Mapper W3, unused-procedure detection.
```
