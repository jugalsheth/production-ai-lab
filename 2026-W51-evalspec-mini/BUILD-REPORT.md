# Build report — EvalSpec mini (built Mon Dec 14, 2026)

Status: BUILT and verified locally. Jugal picked B — EvalSpec mini from
the Dec 14 scout, over Mapper W4, which slips again and stays the Next
line. Nothing committed, pushed, published, posted, or sent. Public ship
needs his separate approval of the exact staged files and root README
update.

## What was built

`builds/2026-W51-evalspec-mini/` (Dec 14, 2026 is ISO week 2026-W51),
matching the W47–W50 layout.

- `code/evalspec_mini.py` — stdlib-only comparability checker on the
  EvalSpec field tiers in Psychias et al., arXiv:2612.11906, Table 2,
  verified against the paper's full text, not the scout summary.
  Verdicts: `comparable`, `not_comparable`, `unknown`, each with named
  mismatches, missing fields, and warnings.
- `code/parity.py` — six deterministic checks.
- `fixtures/pairs.json` — 12 synthetic pairs, all names `LAB_DEMO.*`,
  all scores invented and labelled as such. No paper or leaderboard data.
- `fixtures/expected.json` — hand-decided verdicts and mismatch fields.
- `results.example.json`, `README.md`, `PRODUCTION-NOTES.md`,
  `README-index-update.md`.

No DELTA or LinkedIn draft was created in this build task.

## Design calls

- The paper's tiers decide the votes. Required regime mismatch is
  `not_comparable`; missing Required is `unknown`, never a pass;
  Recommended differences (temperature, seed, hardware) warn without
  flipping the verdict.
- A proven mismatch wins over a gap: different shot count plus a missing
  harness version is still `not_comparable`.
- `model_id` and `evaluation_timestamp` must exist, not match.
- Conditional Required fields follow Table 2: answer parser for
  generation-scored results; judge prompt hash and score rule whenever a
  judge model is named. `judge_model: null` is a real answer; an absent
  key is not.
- Identical score plus identical provenance gets an independence warning,
  not an accusation.

## Verification

- Fixture: 12 pairs — 4 comparable, 6 not comparable, 2 unknown.
- Parity 6/6 PASS, exit 0: hand-decided verdicts; every Required field
  dropped in turn returns `unknown`; conditional parser/judge rules;
  Recommended tier warns only; byte-identical reruns; malformed
  scoring_mode / n_shot / timestamp exit 2.
- `py_compile` clean for both scripts. Fixture run well under a second.
- Paper claims in the README checked in the arXiv full text: 46,559
  records, 12 sources, 7,398 models, 1,954 benchmarks; 0.69% cross-source
  pairs, 58% differing by more than 5 points, harness unknown for 98% of
  disagreements above 1 point; GSM8K prompt format 27% of variance vs
  temperature under 1%; parser replacement +4.66 points average across
  3,751 models; no collected record satisfies the Required tier.

## Staging

Local ship staging and NUL-delimited manifests follow the W50 pattern.
The staged root README starts from the Dec 13 staging README; the remote
was read-only checked Dec 14 at commit
`d385b431f4c99f66c029d809e6ae5d6308ea6bf0` with Weeks through W50 and the
same Next line. Re-verify the remote README before any approved publish.
