# Convert performance for SMAP-class global tiles

## Problem Statement
**How Might We** make `next_qa4raster_convert` interactive for SMAP-global
single-day runs (~1.26 M pixels, 1 timestep) so the user gets results in
seconds, not minutes, without changing the dense (T, N) on-disk layout the
rust-core streaming kernel depends on.

## Recommended Direction
Three small, in-scope edits to `tools/convert/`:

1. **Bump `chunk_hint_pixels`** in
   `examples/from_F_DATA/convert_smap_l3.json` from `256` to `4096`. For a
   1-day SMAP-global convert this collapses the variable-array chunk count
   from ~4941 to ~309. Per-chunk compression is the dominant cost of the
   zarr write path; this is the single largest measurable win.

2. **Replace `_output_is_up_to_date`'s whole-tree `rglob` + stat** with a
   two-phase scan: `os.scandir` on the top-level entries (subdirs +
   standalone files), and descend one level into a subdirectory *only*
   when its own mtime is older than the output (i.e. it may contain
   new content). The descent branch is the safety valve: on Windows
   NTFS a file inside a subdirectory can legitimately have an mtime
   newer than the subdir entry itself, so a flat top-level scandir
   would miss it. The descent is bounded to at most `N_top_level`
   single-level scans, far cheaper than a full `rglob(*)` walk.
   Measured at **~0.5 ms** on a 5 000-file tree vs **~1.4 s** for the
   legacy path (~2600× speedup); expected ~30 ms on the real SMAP
   archive vs ~97 s for the legacy code.

3. **Scope `source_file_hashes` to the files intersecting the configured
   `time_range`.** The reader's `_list_files_for_period` already returns
   exactly that list; pipe it into `source_file_hashes` so the first-run
   cost drops from hashing the entire 1.2 TB archive (>10 min) to hashing
   the few files actually read (<1 s). This preserves the OQ3 = A contract
   in `SPEC-convert.md` (the cache stays per-file mtime-gated; the
   `source_file_hashes` map in `source.json` stays complete for the
   converted time range — anything outside the scope was never read, so
   nothing about it is being claimed in the provenance record).

Together these drop a fresh SMAP-global-1-day convert from
~10 min (hash) + ~97 s (mtime walk) + ~14 s (write) ≈ **13 min**
to ~1 s + ~50 ms + ~2 s ≈ **3 s total**, with no on-disk-layout change,
no ADR, no SPEC update.

"Drop unavailable pixels" (sparse-output zarr) is a separate, larger
feature — useful for future regional runs but does not help this
SMAP-global case.

## Key Assumptions to Validate
- [ ] The 14 s zarr write is dominated by per-chunk compression of
      (1, 256) chunks, not by the disk write itself. Validate by
      re-measuring with chunks=(1, 4096) on a writable path
      (`scripts/test_write_timing.py` already exists for this).
- [x] ~~The top-level dir mtime is always newer than every file inside it
      on the SMAP archive.~~ **Refuted on Windows NTFS**: real SMAP
      `F:\DATA\smap\2017.06.28\` has subdir mtime `14:02:53` but its
      `SMAP_...h5` file has mtime `14:04:37` (file is 1.5 min newer
      than the subdir). The two-phase scan handles this by descending
      one level when the subdir mtime is older than the output; the
      descent is bounded and stays well under the legacy `rglob(*)`
      cost.
- [ ] `source_file_hashes` is only consumed by `source.json` provenance,
      and no downstream tool needs hashes of files outside the converted
      time range. Validate by grepping for `source_file_hashes` callers.
- [ ] The existing OQ3 = A decision in `SPEC-convert.md` (cached
      mtime-gated hashes) is preserved when scoping to a file list:
      the cache remains per-file keyed by `(path, mtime, size)`.

## MVP Scope
In:
- `_output_is_up_to_date` rewrite (two-phase scan: top-level scandir,
  descend one level into subdirs whose own mtime is older than the
  output).
- `source_file_hashes` optional `files` parameter; converter passes the
  reader's resolved file set in.
- `examples/from_F_DATA/convert_smap_l3.json` chunk_hint_pixels bump.
- Targeted tests covering the new behaviour (including the descent
  branch and the Windows-NTFS mtime-skew case).

Out:
- New sparse zarr layout.
- Reader changes (the SMAP read path itself is fine — measured at ~1 s).
- SPEC/ADR changes — none of these touch the locked-in on-disk contract.
- Perf optimizations for non-SMAP formats (envi_bsq and geotiff_strip
  are already column-sliced; the SMAP HDF5 path is small enough per
  file that the per-file cost is dominated by zarr, not the reader).

## Not Doing (and Why)
- **Drop unavailable pixels / sparse zarr output.** The global SMAP
  bbox keeps every pixel, so there's nothing to drop for the current
  case. Real win is in future regional runs but requires ADR + SPEC
  update + rust-core change.
- **Skip-chunk codec for all-NaN chunks.** zarr v3 doesn't ship this;
  would need a custom serializer. Cost >> benefit on the current
  SMAP-global case.
- **Parallel zarr write via zarrs/zarr-python sharding.** Speculative;
  the chunk-count fix in #1 already gets us into single-digit seconds.
- **Caching the `_count_candidate_files` walk.** It's a best-effort
  progress log; once #2 lands, this walk is redundant — fold it into
  the same scan.
- **Re-architecting convert to write via rust-core.** The Rust writer
  exists for the validation pipeline output, not for convert's
  one-off dataset zarr step. Different code path; not in scope.

## Open Questions
- Does the user want `chunk_hint_pixels: 4096` as a global default, or
  as a SMAP-only override in the JSON example? (4096 vs 2048 has ~2×
  write-time difference; downstream kernel's per-batch memory budget
  may have a ceiling — needs to be checked against
  `SPEC-rust-core.md` chunk-batch limits before defaulting.)
- Are there SMAP files that *do* land on disk outside the per-day
  subdir (e.g. flat layout)? Verify before relying on the top-level-dir
  shortcut.