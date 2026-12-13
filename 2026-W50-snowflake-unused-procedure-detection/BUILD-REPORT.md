# Build report — Mapper W3 (built Sun Dec 13, 2026)

Status: BUILT and verified locally. Jugal picked Mapper W3 on Dec 13.
Nothing committed, pushed, published, posted, or sent. Public ship needs
his separate approval of the exact staged files and root README update.

## What was built

`builds/2026-W50-snowflake-unused-procedure-detection/`, matching the
Dec 7 W50 scout and the W47/W48 layout.

- `code/unused.py` — stdlib-only detector over W1 edges and a W1-shaped
  inventory. Statuses: observed, candidate_no_observed_execution,
  dropped_in_window, ambiguous_name, plus observed-not-in-inventory
  orphans. Evidence includes actor/nested edge counts, query ids,
  first/last seen, reads, writes, unconsumed outputs, and reasons.
- `code/parity.py` — five deterministic checks.
- `fixtures/unused_sample_edges.json` — 9 synthetic edges.
- `fixtures/procedure_inventory.json` — 11 entries, including a
  same-name table and two overload entries.
- `fixtures/unused_expected.json` — hand-counted statuses and outputs.
- `unused.example.json`, `README.md`, `PRODUCTION-NOTES.md`,
  `README-index-update.md`.

No DELTA or LinkedIn draft was created in this build task.

## Design call

W1 emits no top-level caller edge, so the module does not claim to list
callers or prove nothing calls a procedure. It reports observed
execution evidence in supplied edges. Every record says
`deletion_verdict: not_proven`. Nested targets clear a name; dropped and
overloaded names are not candidates; domain is preserved; dead output
does not make an observed procedure unused.

## Verification

- Example: 9 inventory procedure names; 4 observed, 3 candidates,
  1 dropped, 1 ambiguous, 1 observed not in inventory.
- Parity 5/5 PASS, exit 0: fixture exact; W1 demo 2 observed and
  0 candidates with CUSTOMER_PROFILE kept as REFRESH_MART's unconsumed
  output; byte-identical reruns; safety invariants; malformed edges
  exit 2.
- `py_compile` clean for both scripts.
- Synthetic `LAB_DEMO.*` names only. No real Snowflake access.

## Staging

Local ship staging and NUL-delimited manifests follow the W49 pattern.
The staged root README starts from the Nov 30 local staging README, so
the remote README must be re-verified before any approved publish.
