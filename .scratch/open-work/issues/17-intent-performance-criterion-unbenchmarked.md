# 17: The intent's headline performance claim has never been benchmarked

**Found:** 2026-10-18, by auditing the code against the specs while building
`docs/next_qa4raster-design-figure.tex`. Not a migration from `tasks/todo.md` —
a new finding.

**What is wrong:** `docs/intent/next-qa4raster.md:43-46` sets the project's
own success criteria:

> **Performance:** visibly faster wall-clock on the same SMAP×reference
> validation runs versus `neo_qa4raster` Dask path. Targets: lower single-job
> latency, larger datasets that previously OOMed now fit, parallel sweep
> throughput scales with cores.

**No head-to-head measurement against `neo_qa4raster` exists anywhere in the
repository.** A grep for `neo_qa4raster.*(faster|speedup|benchmark)` and
`Dask.*(vs|versus)` returns only that one sentence. The repo says so itself —
`specs/SPEC-ref-tests.md:80-83`:

> Performance benchmarking. `ref-tests` checks correctness only. Performance
> targets live in `SPEC-rust-core.md` § Success Criteria and are **checked by
> ad-hoc benchmark scripts, not by this harness**.

The complete set of ad-hoc benchmark scripts is `scripts/verify_convert_perf.py`
(the mtime scan only), `tasks/task131_memory_scaling.py`,
`tasks/task131_quarter_fit.py`, `tasks/task131_size.py`. **None benchmarks the
kernel.** All three `task131` scripts hard-exit with
`print("F: not mounted"); return 2` when `F:\DATA\smap` is absent.

Two of the three success criteria in that sentence are therefore unmeasured:

| Criterion | State |
| --- | --- |
| lower single-job latency vs the Dask path | **never measured** |
| larger datasets that previously OOMed now fit | **measured, indirectly** — `docs/performance-envelope.md:423` records the earlier "does not fit" claim as wrong; a full SMAP year fits at ~24–28 GB on a 31.9 GB box |
| parallel sweep throughput scales with cores | **refuted where it was measured** — `docs/performance-envelope.md:315-331`, 43 MB/s at 1 thread vs 42 MB/s at 4, on the network-backed volume |

The third row is the important one. It is not that the criterion is unmeasured;
it is that the one place it was measured came out at 1.0× and the
implementation was removed. A criterion that has been refuted should not
remain stated as a target.

**Status:** needs-info — the disposition depends on `F:` and on whether
`neo_qa4raster` is still runnable at all. It needs a human decision before it
becomes work.

Three possible dispositions, and they are not equivalent:

- (a) **Benchmark it.** Requires `F:` back **and** a runnable
  `D:/1_Sources/neo_qa4raster` on the same hardware. Note
  `docs/intent/deprecate-neo_qa4raster.md:93-96` records that deprecation is
  **incomplete**: other formats "still require a separate `neo_qa4raster`
  install". So a clean comparison is not currently available even in
  principle.
- (b) **Restate the criterion** to what the repo can actually evidence — the
  memory result, which is real — and drop the wall-clock and core-scaling
  clauses, or mark them as unmeasured targets with a stated reason.
- (c) **Mark it deferred** and leave the sentence in place.

(c) is the status quo and is the reason this ticket exists.

**Specs:** `docs/intent/next-qa4raster.md` § Success criteria;
`specs/SPEC-ref-tests.md` § Exclusions

## Acceptance criteria

- [ ] Human picks (a), (b) or (c)
- [ ] `docs/intent/next-qa4raster.md:43-46` reflects the decision
- [ ] `specs/SPEC-rust-core.md` § Success criteria reconciled with the intent
      — if the wall-clock target is dropped there, say so in its Changelog
- [ ] `docs/next_qa4raster-design-figure.tex` — the third refuted row
      ("never been benchmarked, therefore absent") stays accurate after this
      ticket closes

**Blocked by:** `F:` (for (a)); the incomplete `neo_qa4raster` deprecation
(for (a) only).
