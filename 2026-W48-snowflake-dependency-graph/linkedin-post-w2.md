# LinkedIn proof post — Lab Week 2 (DRAFT for Fri Nov 27)

Post after Friday approval. Needs an image (1200x627) — the rendered W1
graph PNG is the natural image; crop it to 1200x627 and check the labels
stay legible at that crop. Every LinkedIn post carries an image. Numbers
are the module's own fixture measurements, labelled as such.

---

Week 1 turned the log into edges. Edges are a list.

A list does not answer the question the mapper exists for: what breaks if
I change this table?

Week 2 turns the edges into a graph and asks it three questions.

Is there a cycle? What is dead? What is the blast radius?

The fixture graph has one cycle on purpose and one dead end. The W1 demo
graph — 20 nodes, 23 edges — has zero cycles, one dead end, and one
table that is written and never read.

The surprise is the blast radius.

The object with the most downstream dependents is not a table. It is
INBOUND — a landing stage — with 11. The raw ORDERS table is next, with
9.

Nobody thinks about the stage. It is where files land before anyone
looks at them. But one query reads it and writes ORDERS, and ORDERS feeds
everything.

The load-bearing object is rarely the one with the name on it.

The interesting part, again, is the parity check.

A "reads" edge and a "writes" edge point in opposite directions. The
first version of the graph followed the arrows naively and said 11
objects sit upstream of DAILY_TOTALS. The correct answer is 8.

The check caught it. That is the whole point of the lab.

Code is in production-ai-lab, week 2026-W48. Runs offline in two
commands, no credentials. Next week: unused-procedure detection.

What is the most load-bearing object in your warehouse — and is it the
one you would have guessed?

---

CTA note for the post: link the repo in the first comment, not the post
body, so the post itself stays clean.
