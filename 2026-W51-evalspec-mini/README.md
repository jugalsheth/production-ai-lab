# EvalSpec mini — Week 5 (2026-W51)

## The idea

Two benchmark scores under the same name are not automatically two
measurements of the same thing.

Psychias et al., *LLM Evaluation Discrepancies and How to Prevent Them*
([arXiv:2612.11906](https://arxiv.org/abs/2612.11906?context=cs), Dec 7,
2026), harmonized 46,559 evaluation records from 12 public sources —
7,398 models, 1,954 benchmarks — and audited what procedure each record
kept. Their findings, not mine:

- No source records the **scoring mode** as a field, and none of the ten
  leaderboard interfaces identifies the **evaluation harness**.
- Only 0.69% of model–benchmark pairs appear in more than one source;
  58% of those differ by more than 5 percentage points, some by over 30.
  For 98% of disagreements above 1 point, the harness is unknown, so the
  cause cannot be traced from the records.
- On GSM8K, prompt format alone explained 27% of score variance.
  Sampling temperature accounted for less than 1%.
- One leaderboard parser replacement raised scores by 4.66 points on
  average across 3,751 models. The records carried neither a timestamp
  nor a parser version.
- No collected record satisfies their Required tier.

Their fix is **EvalSpec**: a minimum reporting specification in three
tiers — Required for comparability, Recommended for reproducibility, Full
for audit (paper, Table 2).

This week is a small original checker built on those tiers. Not the
authors' code, not their dataset, no leaderboard records. It answers one
production question before a score enters a ranking, a procurement note,
or a model-choice memo: **were these two numbers produced under the same
regime, and can anyone tell?**

## The rule

- **`not_comparable`** — a known mismatch on a Required regime field:
  benchmark and variant, scoring mode, harness name or version, shot
  count, prompt-template hash, judge model, plus the answer parser for
  generation-scored results and the judge prompt and score rule for
  judge-scored ones. A proven mismatch wins even if other fields are
  missing.
- **`unknown`** — no proven mismatch, but a Required field is missing.
  Missing metadata never passes. A judge name alone lands here: without
  the rubric hash and the score rule, the measurement is not fixed.
- **`comparable`** — every Required field present, every regime field
  equal. `model_id` may differ; that comparison is the point. The
  timestamp must exist, not match.

Recommended-tier differences — temperature, top-p, seed, quantization,
hardware — are warnings, not verdicts. That follows the paper's tiering,
and its GSM8K result is why temperature does not get the same vote as
prompt format. An identical score with identical provenance gets an
independence warning: it may be one measurement reported twice.

## What the mini found

12 synthetic pairs (`fixtures/pairs.json`, every name `LAB_DEMO.*`, every
score invented): **4 comparable, 6 not comparable, 2 unknown**. Parity
6/6, including dropping each Required field in turn — every drop returns
`unknown`, never `comparable`.

The useful result is the middle verdict. Most score comparisons in the
wild are not proven wrong; they are unanswerable from the record. A
checker that only says pass or fail would hide that.

## What breaks in prod

Read `PRODUCTION-NOTES.md`. Short version: equality here is string
equality, so aliases and uncanonicalized hashes produce false mismatches;
a cosmetic harness version bump reads as a regime change; score scale or
display normalization is invisible unless the record encodes it; and
`comparable` means same recorded regime, not valid, uncontaminated, or
statistically distinguishable.

## Try it

```bash
cd 2026-W51-evalspec-mini
python3 code/evalspec_mini.py --pairs fixtures/pairs.json --out results.json
python3 code/parity.py --pairs fixtures/pairs.json \
    --expected fixtures/expected.json
```

Stdlib only. No credentials, no network, no API keys. The fixture runs in
well under a second. The real cost is upstream: capturing the fields when
the evaluation runs, which is exactly the paper's adoption argument — the
harness already holds the configuration in memory.

## Builds on

W49's ShellBench mini graded correctness and safety separately. This week
asks the prior question: before grading a difference between two scores,
check the scores were measuring the same thing.

## Source

Psychias, Hubarava, Opitz, von Däniken & Michail, *LLM Evaluation
Discrepancies and How to Prevent Them*, arXiv:2612.11906 (Dec 7, 2026).
EvalSpec is released by its authors under the MIT license; this checker
is an original implementation of the published field tiers.

## Next

Mapper W4 — audit kit + README. It slipped a week for this module; the
flagship finale is still owed.
