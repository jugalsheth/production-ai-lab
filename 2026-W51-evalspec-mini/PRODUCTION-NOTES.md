# PRODUCTION-NOTES.md — EvalSpec mini

What this checker cannot see, and why `comparable` is a narrow claim.

## The claim, exactly

`comparable` means only this: both records carry every EvalSpec Required
field that applies to them, and the regime fields are equal as recorded.
It does not mean the benchmark measures what its name says, the data was
uncontaminated, the sample was large enough, or the score gap exceeds
noise. There is no significance test in this module.

`unknown` is not a soft fail to override. It is the paper's central
finding turned into a verdict: the record does not contain enough
procedure to decide.

## False mismatches

- **Aliases.** Equality is string equality. `model-a` vs `Model-A`, a
  harness renamed between releases, or a benchmark variant spelled two
  ways all read as different regimes. Normalize identifiers before
  checking; the paper's own name-normalization step is heuristic and it
  says so in its limitations.
- **Hash canonicalization.** `prompt_template_hash` only compares well if
  both sides hashed the same thing the same way — fully rendered prompt,
  system instruction and chat template included, per the paper. A hash of
  the task template alone will mismatch a conformant hash every time.
- **Cosmetic versions.** A harness patch release that changed a log line
  is `not_comparable` here. That is deliberately conservative: the
  checker cannot read changelogs, and the paper's parser case shows a
  version bump can move thousands of scores. A human can waive a named
  mismatch; the tool should not waive it silently.

## False comfort

- **Score scale.** The Required tier has no explicit scale or
  normalization field, so a raw score and a display-normalized score can
  pass if the variant string does not encode the difference. The paper's
  headline case is partly exactly this. Encode scale in
  `benchmark_variant`, or check it outside this module.
- **Recorded, not true.** The checker trusts the record. A pipeline
  default, a copied config, or a field inferred from documentation looks
  identical to a source-reported value here. The paper tags every value
  with one of five provenance tags; this mini does not implement them.
  That is the first thing a production version should add.
- **Reuse detection is shallow.** Only an identical score plus identical
  `provenance_url` is flagged. A copied score with a fresh URL, or a
  re-run of the same deterministic pipeline, passes without a warning.
  Run IDs would fix this; the records in the paper mostly lack them.
- **Recommended tier can still bite.** Temperature explained under 1% of
  GSM8K variance in the paper's grid, but that grid was four
  instruction-tuned models, 7B–14B, English benchmarks, subsampled test
  sets. Quantization or hardware differences may matter more elsewhere.
  Warnings are named so a reader can judge; they are not proof of safety.
- **Judge identity.** A judge model string does not pin a silently updated
  hosted judge. The rubric hash and score rule narrow the gap; they do
  not close it.

## Cost

Running the checker is free in practice: stdlib Python, no network, the
12-pair fixture finishes in well under a second. The expensive part is
metadata capture, and it is only cheap at evaluation time, when the
harness holds the full configuration. Reconstructing procedure later from
papers and documentation pages is the manual route the paper shows does
not scale. Budget accordingly: emit the record with the score, or accept
`unknown` forever.

## Where I would put it

At ingestion, before a score joins a table anyone ranks from. Store the
verdict, the mismatched fields, and the missing fields next to the score.
Rank only within a regime; show `unknown` as its own state in the UI
instead of sorting it anyway. A leaderboard that hides its unknowns is
how a 30-point protocol gap becomes a model claim.
