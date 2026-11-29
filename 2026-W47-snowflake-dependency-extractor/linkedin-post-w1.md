# LinkedIn proof post — Lab Week 1 (DRAFT for Fri Nov 20)

Post after Friday approval. Needs an image (1200x627) — make one before
posting; every LinkedIn post carries an image. Numbers are the module's own
fixture measurements, labelled as such.

---

Your warehouse already knows which procedure writes which table.

It just never tells you.

I spent this week building a Snowflake dependency extractor for the lab.
It reads ACCESS_HISTORY — the view Snowflake already maintains — and turns
it into edges: procedure → table, view → table, table → table.

No SQL parsing by hand.
No wiki to keep current.
The wiki is always wrong. The log isn't.

The interesting part isn't the extraction. It's the parity check.

19 queries ran in the test fixture. 16 appear in ACCESS_HISTORY.
The missing 3 aren't a bug — one touched no columns, one failed, one was
served from metadata. Snowflake never logs those.

The parity report counts the gap and names each reason.
Four checks, all passing on the fixture.

A mapper that can't say what it missed is another green dashboard.

Code is in production-ai-lab, week 2026-W47. Runs offline in two commands,
no credentials. Next week: the graph.

What does your team use to answer "what breaks if I change this table"?

---

CTA note for the post: link the repo in the first comment, not the post
body, so the post itself stays clean.
