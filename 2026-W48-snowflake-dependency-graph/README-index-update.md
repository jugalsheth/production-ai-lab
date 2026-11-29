# Root README update — apply at Friday ship (Nov 27, W1+W2 together)

File: `production-ai-lab/README.md`. This block SUPERSEDES W1's
`README-index-update.md` (which covered W1 only and said "Next: W2").
Insert the block below under `## Q1: Proof & evals`, after the line
"Does the AI actually work, and how would you know? Flagship: an
open-source Snowflake dependency mapper, built in four weekly slices."

```markdown
## Weeks

| Week | Module | What it proved |
| --- | --- | --- |
| 2026-W47 | [Snowflake dependency extractor](2026-W47-snowflake-dependency-extractor/) | `ACCESS_HISTORY` already knows every dependency — the extractor just reads it. 23 edges from 16 synthetic queries, parity 4/4. |
| 2026-W48 | [Snowflake dependency graph](2026-W48-snowflake-dependency-graph/) | Edges become a picture you can argue with. The fixture graph (11 nodes, 10 edges) has 1 cycle and 1 dead end; the W1 demo graph (20 nodes, 23 edges) has 0 cycles and its biggest blast radius is a stage, not a table. Parity 5/5. |

Next: W3 — unused-procedure detection (Dec 4).
```
