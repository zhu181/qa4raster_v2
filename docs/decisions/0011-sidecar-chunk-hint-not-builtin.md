---
status: ACCEPTED
date: 2025-01-25
source-of-truth: specs/SPEC-rust-core.md Resolved Decisions #1 (OQ1 = C)
---

# ADR-0011: Sidecar `chunk_hint.json`, not a built-in default

## Context

The streaming runner's pixel-batch size (ADR-0010) is the
dominant knob on throughput vs. memory. Three ways to set it:

1. **Hard-coded default in `rust-core`** — every dataset gets
   the same batch size. Simple, predictable, oblivious to
   dataset shape.
2. **CLI flag / `ValidationConfig` field** — every caller
   picks. Flexible, but adds a config dimension.
4. **Sidecar metadata** — `convert` writes
   `<dataset.zarr>/.q4r/chunk_hint.json`; `rust-core` reads it
   and uses it as the streaming batch size; falls back to a
   fixed default if absent.

The dataset's grid density varies wildly — ISMN point
measurements have ~10² pixels; SMAP global grids have ~10⁶
pixels. A batch size that's right for ISMN is wrong for SMAP.

`convert` already knows the dataset's grid density (it's
iterating over pixels to write the zarr); emitting a hint at
that point is cheap.

## Decision

`convert` writes a sidecar metadata file at
`<dataset.zarr>/.q4r/chunk_hint.json` that declares the
recommended pixel-chunk size for that dataset.

`rust-core` reads the hint and uses it as the streaming chunk
size. If the hint is absent, fall back to a fixed default of
`256` pixels per chunk.

The hint file format and fallback behavior are part of the
contract between `convert` and `rust-core`, and are
re-stated in `specs/SPEC-convert.md` § On-Disk Layout.

## Alternatives considered

### Hard-coded default in `rust-core`

- Pros: simplest; no sidecar to parse; no contract surface.
- Cons: wrong batch size on most real datasets; the whole
  point of `convert` is to be a format-aware layer that knows
  things the kernel can't.
- Rejected: wastes the format knowledge `convert` already has.

### CLI flag / `ValidationConfig` field

- Pros: caller-controlled; explicit; no implicit behavior.
- Cons: every caller has to know to set it; the right value
  is per-dataset, not per-run; the dataset doesn't change
  shape between runs.
- Rejected: moves the per-dataset knowledge to every caller;
  an inversion of the three-layer architecture's separation
  of concerns.

### Hint file written by the dataset author manually

- Pros: simple; no implicit behavior.
- Cons: the dataset author is usually the same person
  running `convert`; the hint is derivable from the dataset.
- Rejected: `convert` is the right place to derive it.

## Consequences

- **Positive:** the batch size is dataset-shaped, not
  user-shaped. SMAP gets a large batch; ISMN gets a small
  batch; the user doesn't think about it.
- **Positive:** the hint file is part of the zarr store and
  travels with the store — re-running a `convert` produces
  an updated hint for free.
- **Positive:** the absence fallback (256 pixels) is a sane
  default for any single-threaded per-pixel kernel; callers
  with extreme shapes can override via the hint file.
- **Negative:** the on-disk contract gains one sidecar; the
  schema-compatibility tests in `ref-tests` cover it.
- **Negative:** `rust-core` has to parse the hint file before
  it can start streaming. Cheap (one JSON file in the
  `.q4r/` dir).

## Cross-references

- `specs/SPEC-rust-core.md` Resolved Decisions #1.
- `specs/SPEC-convert.md` § On-Disk Layout of the Output
  Zarr — the sidecar format.
- `tools/convert/src/next_qa4raster_convert/chunk_hint.py` —
  hint computation.
- `crates/rust-core/src/stream/plan.rs` — hint consumption.
- ADR-0010 — the streaming model this hint governs.