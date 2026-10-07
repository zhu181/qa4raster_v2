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
| `src/next_qa4raster/analysis/` | `config.py` (also backs the pipeline CLI schema) |
| `scripts/figures/` | the pipeline CLI |
| `tests/analysis_reader/` | convert / align / preprocess |
| `specs/SPEC-analysis-reader.md` | `crates/` |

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
- **Negative:** the import path `next_qa4raster.analysis` breaks. Anyone
  on it gets an `ImportError` with no deprecation message, because there
  is no shim to carry one. This is the accepted cost.
- **Negative:** this repository's test suite loses
  `tests/analysis_reader/` — **136 tests**, measured 2026-10-07, against a
  current main-suite total of 486. That is a 28% reduction and it will
  look like a coverage regression in CI; it is not, it is the move. The
  same commit that removes them adds them to the new repository.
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
  `figures.py` (4 files, 1 344 lines)
- `tests/analysis_reader/` — moves with the code (8 files, 2 925 lines,
  **136 tests**)
- `scripts/figures/` — panel and check scripts (6 files, 1 014 lines)
- `pyproject.toml` — gains no dependency on the new package, by decision