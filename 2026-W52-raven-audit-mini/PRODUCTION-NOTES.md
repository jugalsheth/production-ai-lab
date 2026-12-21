# Production notes — raven-audit mini

Where this toy audit stops matching the real world, stated plainly.

## The judges are rules, not models

The full judge scores 57/57 because the planted defects were written
in exactly the forms its rules check. That is circular by design —
the full judge is the ceiling that defines "visible in principle."
A real LLM judge reading the full trajectory would miss things these
rules catch (long-context attention loss, ambiguous errors) and
catch things these rules cannot (semantic wrongness in free text).
Never quote the 57/57 or the 30/57 outside this corpus.

## The projection is one choice among many

This projection keeps tool names in order plus each chunk's last
line. raven-1's projection is a learned 70M model producing compact
representations trained for the decision step; it will keep some
things this projection drops (an error's *meaning*, when the error
dominates its chunk) and may drop some things this one keeps. The
audit method transfers — plant known defects, grade both ways,
slice misses by type — the specific blind spots do not.

## Chunk tails and boundaries

Tail assignment here walks rendered lines in order and credits each
line to the chunk its first token falls in; a line straddling a
chunk boundary is a tail approximation, not an exact replay of any
real system. The silent-failure result (0/9) is sensitive to this:
with roughly 9 lines per 128-word chunk, an error line is a tail
about one time in nine by chance, and this seeded corpus happened
to draw zero. A different seed moves that number; the structural
point — a mid-chunk error is usually gone — does not depend on it.

## Words are not tokens

Chunking counts whitespace-separated words. Real tokenizers split
differently (roughly 0.75 words per token for English text, worse
for code and JSON), so a real 128-token chunk holds less text than
a 128-word chunk here. Compression ratios and boundary effects
shift accordingly; the direction of the findings does not.

## What a production version of this audit needs

- Real trajectories (with consent and redaction), not synthetic
  ones, and defects labelled by humans who did not plant them.
- The actual projection under test, run as-is, not a re-creation.
- Miss rates reported per defect type with counts, never a single
  accuracy number — the aggregate hides exactly the blindness this
  mini exists to show.
- A cost model in dollars and latency per judged trajectory, so the
  trade-off is stated in the units the buyer pays.
- Fail-closed reporting: a defect class the input format cannot
  express is reported as "not measurable," never folded into a
  pass rate.
