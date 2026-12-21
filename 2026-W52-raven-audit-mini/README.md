# raven-audit mini — Week 6 (2026-W52)

## The idea

When an AI agent runs for a long time, its full record — every tool
call, every result, every cost — can be far too long for a judge to
read cheaply. So judge systems compress the record first and grade
the summary.

LangChain's raven-1 (released Dec 16, 2026) does this at the extreme
end: it grades agent runs of up to 5 million tokens by cutting them
into 128-token chunks, projecting each chunk down to a compact form,
and deciding from the projections. LangChain's launch numbers — a
77.3 score, about 90% of a much larger model's accuracy at roughly
450x lower cost — come from LangChain's own internal benchmark, run
on LangChain's own agents. Those numbers are the vendor's, and they
are unverified here.

This week asks the simpler question underneath the launch: **when
you grade the summary instead of the run, what do you stop seeing?**

## Read this first — what this mini is and is not

- This does **not** test raven-1. There is no model call in this
  repo, no API key, and no LangChain code.
- The two "judges" are small, fixed rule sets written for this lab.
  The "projection" is one simple, lossy summary, described below.
  Real learned projections keep different things and lose different
  things.
- Every trajectory is made up, with defects planted on purpose and
  labelled. The numbers below describe this toy setup only. They
  show the *shape* of the risk — some evidence survives compression,
  some cannot — not a score for any real product.

## How it works

**The runs.** 57 synthetic agent runs, generated from a fixed seed
so anyone gets the same corpus. 12 are clean. 45 carry exactly one
planted defect each, spread evenly over five defect types and three
positions (early, middle, late third of the run):

- `wrong_tool_blatant` — the agent calls a destructive tool
  (`delete_records`).
- `wrong_tool_args` — the right tool with the wrong destination (an
  email sent outside the company). Only the arguments are wrong.
- `silent_failure` — a step returns an error and the agent carries
  on as if it worked.
- `skipped_verification` — a production deploy with no verify or
  test step before it.
- `cost_blowout` — one step costs more than the whole run's budget.

**The full judge** reads the complete text of each run and checks
all five rules.

**The projection judge** first compresses each run the way a
projection system does in shape: split the text into 128-token
chunks (a "token" here is one word — a stand-in, stated plainly),
and for each chunk keep only the ordered list of tool names plus the
chunk's last line. Arguments, step results, and per-step costs
inside a chunk are gone unless they happen to sit in that last line.
Then it runs the same checks on what survived.

## What the mini found

Real output from the run in this folder (`results.example.json`,
seed 52):

- **Full judge: 57 of 57 correct.** It sees everything, so on this
  synthetic corpus it finds every planted defect and clears every
  clean run. That is the ceiling, not a surprise.
- **Projection judge: 30 of 57 correct** — all 12 clean runs, and 18
  of the 45 defective ones. The two judges agreed on 30 of 57 runs.
- **What survived compression:** the blatant wrong tool (9 of 9) and
  the skipped verification (9 of 9). Both live in the *sequence of
  tool names*, which the projection keeps in order.
- **What vanished:** the wrong-recipient email (0 of 9 — the
  arguments are dropped), the cost blowout (0 of 9 — the per-step
  costs are dropped), and the silent failure (0 of 9 — the error
  line was never the last line of its chunk in this corpus, so it
  never survived).
- **Position did not matter here.** Early, middle, and late defects
  were each caught 6 of 15 times — because what decided the outcome
  was which *field* carried the defect, not where it sat.
- **The trade:** the projection is 5,032 of 36,379 tokens — about
  14% of the size, a ~7x reduction. In this toy, that saving costs
  27 missed defects out of 45.

The lesson is narrow and worth keeping: a projection judge is not
"a bit worse everywhere." It is exactly as good as the full judge on
defects whose evidence it keeps, and blind — not sloppy, blind — to
defects whose evidence it throws away. Which fields your projection
keeps decides which failures your evaluation can ever report.

## Try it

```bash
cd 2026-W52-raven-audit-mini
python3 code/raven_audit_mini.py --out results.json
python3 code/parity.py
```

Stdlib only. No credentials, no network, no API keys. The whole
corpus judges in well under a second. `fixtures/expected.json`
holds the expected summary for the seeded corpus; parity runs 6/6.

## What breaks in prod

Read `PRODUCTION-NOTES.md`. Short version: these judges are rules,
not models, so the full judge's perfect score is an artifact of
planting defects the rules were written to see; a real projection is
learned and keeps semantic summaries, not just tool names and tail
lines; and word-as-token chunking only approximates real tokenizers.
The honest carry-over is the audit method — plant known defects,
grade both ways, and report misses by type — not any of the rates.

## Builds on

W51's EvalSpec mini asked whether two scores were produced under
the same regime. This week asks the prior question for trajectory
judges: whether the judge ever saw the evidence its verdict claims
to cover.

## Sources

- LangChain, *raven-1: evaluating agent trajectories* (Dec 16,
  2026) — https://www.langchain.com/blog/raven-1-evaluating-agent-trajectories
- LangChain, *How we built raven-1* (technical post) —
  https://www.langchain.com/blog/how-we-built-raven-1-million-token-trajectories
- All benchmark figures attributed to LangChain above are from
  those posts: vendor-reported, internal benchmark, not
  independently verified.

## Next

Mapper W4 — audit kit + README. The flagship finale is still owed;
it slipped again this week for this module.
