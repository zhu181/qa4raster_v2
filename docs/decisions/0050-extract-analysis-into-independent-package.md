# ADR-0050: Extract the analysis surface into `next_qa4raster_analysis`

- **Status:** Accepted
- **Date:** 2026-10-07
- **Deciders:** repository owner (confirmed via `interview-me`; see
  [`docs/intent/next-qa4raster-analysis.md`](../intent/next-qa4raster-analysis.md))
- **Supersedes:** nothing
- **Relates to:** ADR-0001 (the three-layer architecture), ADR-0024
  (superseded by ADR-0029), ADR-0049 (grid selection)

## Context

`SPEC.md` defines eight modules in a closed dependency graph, and module
7 of 8 is `SPEC-analysis-reader.md` — the user-facing Python surface that
reads result stores. The approved map states plainly that the reader
consumes the Rust kernel's output.

That has always been true, and until recently it was fine. What changed is
who actually needs the reader. The NSMC figure work made `analysis/` the
*only* part of this repository a figure-reproducer needs: a reader and a
reviewer want to open a published result store and regenerate a panel.
Today that requires building the Rust extension with maturin and running
the pipeline, neither of which a reader has any reason to do.

The cost is not merely install weight, it is **release coupling**. A bug
in the kernel currently blocks a release of a module that does not use the
kernel, because they share a version and a repository. For a
paper-facing analysis package that has to be usable on its own timeline,
that coupling is the problem.

Two facts make the extraction technically clean rather than a research
project:

1. `SPEC-analysis-reader.md` already forbids reaching into
   `next_qa4raster._native`. The reader consumes result zarr and nothing
   else, so it has no compile-time dependency on the Rust crates.
2. The reader, the selectors and the figure primitives have no runtime
   dependency on the pipeline. `SPEC-convert.md` is explicit that the
   reader does not do per-dataset conversion.

So the hard part was never the code. It is the dependency *direction*, and
that is an architecture change to an approved document.

## Decision

The analysis surface leaves this repository and becomes an independent
distribution, **`next_qa4raster_analysis`**, with its own version and
release life.

**The boundary is: can you import and read a result store without ever
running the pipeline?**

| Moves | Stays |
|---|---|
| `src/next_qa4raster/analysis/` (4 files, 1 344 lines) | `config/` (pydantic models, deprecation adapter) |
| `scripts/figures/` (8 files, 1 458 lines) | `pipeline/`, convert, align, preprocess |
| `tests/analysis_reader/test_reader.py`, `build_fixtures.py`, `conftest.py` | the pipeline CLI |
| `specs/SPEC-analysis-reader.md` | `crates/` |
| | **the other 4 test files in `tests/analysis_reader/`** — see below |

**The test suite did not move as a block, and that is the finding.**
`tests/analysis_reader/` looks like one thing and is actually two. Only
`test_reader.py` imports the analysis surface; the rest exercise the
pipeline and belong here:

| Test file | Tests | Imports | Goes |
|---|---|---|---|
| `test_reader.py` | **43** | `analysis` | **moves** |
| `test_ismn_aggregates.py` | 47 | `pipeline`, `config`, `errors` | stays |
| `test_config.py` | 29 | `config`, `errors` | stays |
| `test_e2e.py` | 9 | `pipeline`, `config`, `errors` | stays |
| `test_cli.py` | 8 | none — subprocess `python -m next_qa4raster validate` | stays |

**93 of the 136 tests do not move.** They are named
`analysis_reader` because they were written alongside the reader, not
because they test it. `test_cli.py` is the sharpest case: it imports
nothing from the package at all, and it stays behind because it exercises
the *pipeline* CLI by subprocess.

### The source surface is clean, and that is verified, not assumed

`reader.py` is the only moving module with an outward import, and it is
`if TYPE_CHECKING:` only:

```python
if TYPE_CHECKING:
    import pandas as pd
    import xarray as xr
    from next_qa4raster._native import RunSummary as NativeRunSummary
```

So the reader's compiled-extension dependency is erased at runtime by
the type checker. This is the single fact that makes the install light,
and it is why ADR-0050's original claim — that the whole of
`tests/analysis_reader/` moves — was wrong. The *source* never touched
the pipeline; the *tests* did.

**Corrected consequence.** This repository loses **43 tests**, not 136,
against a 486-test main suite — a 9% reduction. The earlier figure of 136
would have been a 28% drop, and it would have been wrong.

**Four properties of the split, each decided deliberately:**

- **No shim.** No `next_qa4raster.analysis` compatibility module. The old
  import path raises `ImportError`.
- **No dependency, in either direction.** `next_qa4raster` does not depend
  on `next_qa4raster_analysis`, and vice versa.
- **Clean history.** A fresh initial commit, not a subtree split. The ADRs
  are the archaeological record.
- **The spec moves with the code.** `SPEC-analysis-reader.md` travels to
  the new repository, because a spec that stays behind describing code
  that is no longer here is worse than no spec: it reads as authoritative
  and is not.

`specs/SPEC.md`'s capability map is edited **when the code moves**, not
before — until then the map is still accurate. That edit replaces module 7
with a pointer to the successor and records that the reader is now a
downstream external consumer of this repository's output.

## Alternatives considered

### Keep everything in place; document the light-install path instead

- **Pros:** no break, no second repository, no capability-map edit.
- **Cons:** does not solve the actual problem. Release coupling persists,
  and every reader still resolves the same install weight. This addresses
  the symptom the owner named second, not the one they named first.
- **Rejected:** the driver was independent release and version life, not
  install size.

### Carry the history with `git filter-repo` / subtree split

- **Pros:** commit-level provenance for the reader's schema evolution
  survives in the new repository.
- **Cons:** `analysis/` has no self-contained import graph — `reader.py`
  imports from `next_qa4raster.config`, and `figures.py` reaches back
  into `next_qa4raster.analysis` — so the history split and the import
  rewrite are one piece of work, not two, and the rewritten history is
  harder to trust than a clean one.
- **Rejected** in favour of a clean history, with the ADRs carrying the
  archaeological load. The trade is explicit: schema provenance moves out
  of `git log` and into `docs/decisions/`.

### Split out the figures only

- **Pros:** smallest possible surface; the figure scripts are the part
  with no other consumer.
- **Cons:** leaves `ResultReader` behind, which is the part a third party
  most plausibly wants. A package of plotting scripts that cannot open a
  store on its own would still import from this repository.
- **Rejected:** the boundary that answers the actual question — *can you
  read a store without the pipeline* — puts the reader on the moving side.

### Keep a deprecation shim for one release

- **Pros:** no immediate break for anyone on the current import path.
- **Cons:** a re-export shim keeps a permanent indirection in the
  repository the split exists to lighten, and it needs a removal date that
  nothing enforces.
- **Rejected:** the owner accepted the break. This is recorded so the cost
  is visible rather than rediscovered when someone reports the
  `ImportError`.

## Consequences

- **Positive:** a reader installs `next_qa4raster_analysis` and gets the
  reader, the selectors, the figure primitives and the panel scripts —
  with no Rust toolchain, no `maturin`, and no `F:\DATA` mount.
- **Positive:** the analysis package versions and releases independently
  of the kernel. A kernel bug no longer blocks an analysis release, which
  is the coupling the split exists to remove.
- **Positive:** the dependency graph in `SPEC.md` stops pretending to be
  closed. Making an external consumer explicit is more honest than an
  in-repo module that happens to be a consumer.

### Found during implementation: the pipeline used the reader back

The "no dependency in either direction" property above **could not be
achieved as first written.** Surveying call sites before moving anything
turned up two runtime imports of `ResultReader` from
`pipeline/run_validation.py`, which stays:

```python
# RunResult.reader — a convenience property
from next_qa4raster.analysis.reader import ResultReader

# _write_ismn_aggregate_sidecar — writes .q4r/ismn_aggregates.json
from next_qa4raster.analysis.reader import ResultReader
```

The second is not a convenience. The pipeline **writes
`.q4r/ismn_aggregates.json` using `ResultReader` methods**, and that was
deliberate: the docstring says the tables are *"produced by the same
`ResultReader` methods users call, so the sidecar and an interactive
`result.open()` can never disagree"*, and `SPEC-analysis-reader.md` and
`SPEC-align.md` both pin the producer.

**So the analysis surface is not purely downstream. The pipeline consumes
it to produce data.** The premise behind this ADR — that the reader sits
below the pipeline and nothing flows back — was wrong, and the interview
that produced the intent inherited it.

Three options were put to the owner on 2026-10-07:

| Option | Effect |
|---|---|
| **A — move the sidecar contract to the analysis package** | **Chosen.** `run_validation` stops writing it; `next_qa4raster_analysis.write_ismn_aggregates(result_zarr, aggregate_by=...)` does |
| B — let the pipeline depend on the analysis package | Preserves both specs; reverses the independence being bought |
| C — duplicate the aggregation routine in the pipeline | Preserves both specs and the independence; reintroduces exactly the drift the "can never disagree" design prevented |

**A was chosen.** It is the only option that delivers the independence
this ADR exists to create, and the invariant it trades away was defended
by duplication rather than by architecture — with a single producer,
"can never disagree" becomes structural instead of maintained.

**What A costs, stated plainly:** a result store written by
`run_validation` **no longer contains `.q4r/ismn_aggregates.json`.** That
is a user-visible output change. `ismn_aggregate_by` stays in the config
schema and is still recorded, so a run stays reproducible — the
aggregates are now an explicit post-hoc step rather than a by-product.

`SPEC-analysis-reader.md` § *ISMN re-bucketing config* and
`SPEC-align.md` § *ISMN must be a comparison* were updated in the same
commit as the producer moved, per AGENTS.md "update the spec before
changing the code". `RunResult.reader` is removed for the same reason as
the sidecar: it is the other half of the same back-dependency, and
keeping it would have left the pipeline importing the analysis package for
convenience.
- **Negative:** the import path `next_qa4raster.analysis` breaks. Anyone
  on it gets an `ImportError` with no deprecation message, because there
  is no shim to carry one. This is the accepted cost.
- **Negative:** this repository's test suite loses **43 tests**
  (`test_reader.py` only), measured 2026-10-07 against a current
  main-suite total of 486 — a 9% reduction. The remaining 93 tests in
  `tests/analysis_reader/` stay, because they exercise the pipeline rather
  than the reader.
- **Negative:** `tests/analysis_reader/` is left as a directory whose name
  is now wrong. It holds `test_config`, `test_e2e`, `test_ismn_aggregates`
  and `test_cli`, none of which test the reader. Renaming it is out of
  scope here and is flagged in `tasks/todo.md` rather than done
  silently.
- **Negative:** the reader's schema history becomes greppable and reviewed
  rather than `git blame`-able. See the rejected `filter-repo` alternative.
- **Negative:** two documents briefly describe one codebase if the new
  repository is created before the code moves. **During the transition,
  `specs/SPEC-analysis-reader.md` in this repository is authoritative**;
  once the code moves, the copy in the new repository is.

## Cross-references

- [`docs/intent/next-qa4raster-analysis.md`](../intent/next-qa4raster-analysis.md)
  — the confirmed intent this implements
- [`specs/SPEC-analysis-reader.md`](../specs/SPEC-analysis-reader.md) —
  the surface being extracted; moves to the new repository
- [`specs/SPEC.md`](../specs/SPEC.md) — capability map; edited at move time
- [`specs/SPEC-convert.md`](../specs/SPEC-convert.md) § Boundaries — the
  reader does not convert, which is what makes the boundary clean
- `src/next_qa4raster/analysis/` — `reader.py`, `selectors.py`,
  `figures.py`, `__init__.py` (4 files, 1 344 lines)
- `tests/analysis_reader/` — `test_reader.py`, `build_fixtures.py`,
  `conftest.py` move (**43 tests**, 1 211 lines); `test_config.py`,
  `test_e2e.py`, `test_ismn_aggregates.py`, `test_cli.py` stay
  (93 tests, 1 714 lines)
- `scripts/figures/` — 5 panels, 2 checks, 1 seasonal trace (8 files,
  1 458 lines)
- `pyproject.toml` — gains no dependency on the new package, by decision