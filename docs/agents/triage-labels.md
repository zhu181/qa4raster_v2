# Triage Labels

The skills speak in terms of five canonical triage roles. This file maps those roles to the actual label strings used in this repo's issue tracker.

| Label in mattpocock/skills | Label in our tracker | Meaning                                  |
| -------------------------- | -------------------- | ---------------------------------------- |
| `needs-triage`             | `needs-triage`       | Maintainer needs to evaluate this issue  |
| `needs-info`               | `needs-info`         | Waiting on reporter for more information |
| `ready-for-agent`          | `ready-for-agent`    | Fully specified, ready for an AFK agent  |
| `ready-for-human`          | `ready-for-human`    | Requires human implementation            |
| `wontfix`                  | `wontfix`            | Will not be actioned                     |

When a skill mentions a role (e.g. "apply the AFK-ready triage label"), use the corresponding label string from this table.

Edit the "Label in our tracker" column to match whatever vocabulary you actually use.

---

## How these surface in this repo

The tracker is local markdown (`docs/agents/issue-tracker.md`), so these are
strings on a `Status:` line near the top of each ticket file — there is no
label API and nothing to create.

Two repo-specific uses, both of which the roles happen to fit exactly:

- **`needs-triage` = an AGENTS.md "Ask first" gate is undischarged.**
  A ticket that adds a dependency, changes a documented `pub` surface, adds
  or removes a metric, bumps the Python ABI floor, or deviates from the
  three-layer architecture stays `needs-triage` until a human approves the
  design. The ticket is not agent-grabbable, and it is not `ready-for-human`
  either, because the human owes a *decision*, not the implementation.
  `.scratch/open-work/issues/04-run-json-comparison-identity.md` is the
  worked example.

- **`ready-for-human` = the work needs a human's judgement, not their
  typing.** Measured-disposition calls where the data can't settle the
  question — e.g. "the source no longer exists, so is this criterion
  verifiable?" — are `ready-for-human`. A mechanical edit a human would
  rather not make is `ready-for-agent`.

## Frontier

A ticket is on the frontier when its `Blocked by:` list is empty (or every
listed ticket is `Status: resolved`) and it is `ready-for-agent`. Claim it by
setting `Status: claimed` before starting, per `docs/agents/issue-tracker.md`.
