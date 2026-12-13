# PRODUCTION-NOTES.md — Mapper W3

What this detector cannot see, and why no result is a deletion verdict.

## The claim, exactly

`candidate_no_observed_execution` means only this: the name is in the
supplied inventory, and the supplied W1 edges contain neither an actor
edge nor a nested-procedure target edge for that name and domain.

It does not mean nothing calls it. W1 emits no caller edge for a
top-level CALL row. The CALL defines the actor; inner statements emit
read/write edges. Caller identity is outside this input contract.

## False candidates

- **Window too short.** Monthly, quarterly, incident-only, and seasonal
  procedures can be absent from a weekly extract.
- **ACCESS_HISTORY gaps carried from W1.** Failed queries and queries
  that touch no columns do not appear. A procedure whose supplied
  window contains only such work can leave no actor edge.
- **Lag and retention.** W1 documented up to 3 hours of lag and 365 days
  of retention. A fresh run can miss the newest execution; an old
  window can return nothing.
- **Stale or partial inventory.** Inventory and edges must describe the
  same scope and a known point in time. Orphans are reported because a
  mismatch should be visible, not silently absorbed.
- **No scheduler evidence in the schema.** W1 edges and the inventory
  shape have no task, external-scheduler, application, or dynamic-call
  fields. This module does not invent support for them. Check those
  systems separately before any retirement decision.
- **Nested attribution.** W1 attributes inner statements to the root
  procedure. A nested procedure is cleared only when it appears as a
  procedure target in the supplied edges.

## Ambiguity is a result

W1 edges carry procedure names, not argument signatures. If inventory
contains multiple entries for one name, the result is `ambiguous_name`,
even when name-level evidence exists. Assigning that evidence to one
overload would be a guess.

Domains stay attached. Evidence for a table does not clear a procedure
with the same name.

## Dropped and orphaned names

A DROP in W1 meta explains a name for that window and removes it from
candidates. It does not prove the current inventory is fresh. A
procedure observed in edges but absent from inventory is listed under
`observed_not_in_inventory`; scope mismatch and stale inventory are
both possible.

## Dead output is not unused code

`unconsumed_outputs` reuses W2's rule: a written object with no outgoing
edge and no incoming read. The procedure still ran. External consumers
and readers outside the window remain invisible. Investigate the output
and the procedure separately.

## Before retiring anything

Widen the window, refresh inventory, inspect scheduler and application
references outside these inputs, check owners and incident runbooks,
and use the account's normal change process. This module produces an
investigation list. It does not drop, disable, or recommend deletion.

## Live status

Verified only on synthetic fixtures and W1's synthetic demo. No real
Snowflake account was accessed. Local compute only; the cost and access
limits are W1's extract plus however the inventory was produced.
