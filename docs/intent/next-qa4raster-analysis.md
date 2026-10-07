# `next_qa4raster_analysis` — independent analysis package — Confirmed Intent

> Captured via the `interview-me` skill. Confirmed by user on 2026-10-07.
> This document records **why** the analysis surface is leaving this
> repository and **what crosses the boundary**. The decision itself is
> [ADR-0050](../decisions/0050-extract-analysis-into-independent-package.md);
> the new repository's own spec records its public surface.
>
> Supersedes nothing. Sits alongside [`next-qa4raster.md`](next-qa4raster.md),
> which remains the intent for the pipeline that produces the result
> stores this package reads.

## Outcome

The analysis surface leaves `next_qa4raster` and becomes an independent
repository and distribution, **`next_qa4raster_analysis`**, with its own
version and release life. It is installable and fully functional without
building the Rust kernel.

## User

Paper readers and reviewers reproducing published figures, and anyone
who only ever reads result stores. Neither group should need a six-hour
conversion or a compiled extension to get to the numbers.

## Why now

The figure work made it concrete. After the NSMC panels, `analysis/` is
the only part of this repository a figure-reproducer actually needs — and
it is currently trapped behind maturin and the pipeline. Before that,
`analysis/` was one consumer among several and extraction would have been
premature; it is now the whole value for anyone outside the pipeline.

## Success

```
pip install next_qa4raster_analysis
```

yields `ResultReader`, the selectors, the figure primitives and the panel
scripts. `next_qa4raster` no longer contains `analysis/` at all.

A reader can open a published result store and reproduce a figure without
a Rust toolchain, without `F:\DATA`, and without running the pipeline.

## The boundary

**The line is: can you import and read a result store without ever
running the pipeline?**

That is the test every file was assigned against. It is worth stating
because the alternative — "move the analysis layer" — is ambiguous, and
the ambiguity is where this kind of split goes wrong.

### Moves

| What | From |
|---|---|
| `ResultReader`, selectors, figure primitives | `src/next_qa4raster/analysis/` |
| Panel and check scripts | `scripts/figures/` |
| Reader tests | `tests/analysis_reader/` |
| The spec that defines that surface | `specs/SPEC-analysis-reader.md` |

### Stays

| What | Why |
|---|---|
| `config.py` (pydantic models, deprecation adapter) | Also backs the pipeline CLI's own schema; taking it would recreate the coupling being removed |
| The pipeline CLI | Reads configs, runs the pipeline — the opposite of the boundary |
| convert / align / preprocess | They *produce* stores; they do not read results |
| `crates/` | The kernel, which the new package consumes only through its output |

The new package's dependency set is therefore `numpy`, `zarr`, `pandas`,
`xarray`, `pytesmo` — and crucially **not** the compiled extension. That
absence is the whole point: it is what makes the install light.

## What this repository owes the change

An ADR recording the decision and its costs, and an edit to
`specs/SPEC.md`'s capability map. Module 7 of 8 leaves the closed graph of
eight modules and becomes a downstream external consumer; the approved
map currently states the reader consumes the Rust kernel, and that
statement stops being true.

The capability-map edit belongs **with the code move**, not before it —
until the code has actually moved, the map is still accurate.

## History

Fresh initial commit. Not a subtree split.

An earlier draft of this discussion assumed history should carry over, on
the reasoning that the reader's evolution explains why its schema looks
the way it does. That was rejected in favour of a clean history on the
understanding that **the ADRs become the archaeological record** instead.
This is a trade, not a free win: commit-level provenance for the reader's
schema decisions moves out of `git log` and into `docs/decisions/`. The
ADRs are already thorough on the load-bearing choices (tie-handling,
shape-2 keys, ISMN sensor-level keys), so the record survives — but it
survives in a form that is greppable and reviewed, not in one that is
`git blame`-able.

## Out of scope

- **No shim** for the old `next_qa4raster.analysis` import path.
- **No dependency** from `next_qa4raster` to `next_qa4raster_analysis`, in
  either direction. A dependency would relocate the coupling rather than
  remove it.
- Anything on the pipeline side. The 2017-2021 satellite validation run
  and the seasonal trace are separate work, not part of this split.

## Known costs

Named here so they are not discovered at review.

1. **The import path breaks.** Anyone doing
   `from next_qa4raster.analysis import ResultReader` on the current path
   gets an `ImportError`. This is deliberate and the alternative — a
   deprecation shim for one release — was considered and declined, since
   a shim would keep a permanent indirection alive in the repository the
   split exists to lighten.
2. **This repository's suite shrinks by 136 tests** (measured 2026-10-07,
   against a 486-test main suite — a 28% reduction). That will look like a
   coverage regression in CI and is not one.
3. **Two specs describe one codebase** briefly, if the new repository is
   created before the code moves. During the transition
   `specs/SPEC-analysis-reader.md` in this repository is authoritative;
   once the code moves, the copy in the new repository is.

## Scale of the move

Measured 2026-10-07, so the estimate is a count and not an impression.

| What | Files | Lines |
|---|---|---|
| `src/next_qa4raster/analysis/` | 4 | 1 344 |
| `tests/analysis_reader/` | 8 | 2 925 |
| `scripts/figures/` | 6 | 1 014 |
| `specs/SPEC-analysis-reader.md` | 1 | — |
| **total** | **19** | **5 283** |

## Open

- Where the new repository lives on disk, and its git remote.
- Whether the panel scripts ship inside the distribution or as a
  repository-only extra. They are large and paper-specific; shipping them
  makes figures reproducible, omitting them makes the install lighter.