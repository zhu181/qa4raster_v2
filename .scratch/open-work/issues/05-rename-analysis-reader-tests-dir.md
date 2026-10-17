# 05: Rename `tests/analysis_reader/`

**Migrated from:** `tasks/todo.md` L14997, "Task 142 [PENDING]" — ADR-0050 follow-on.

**What to build:** a directory whose name is wrong. After ADR-0050 it holds `test_config.py`, `test_e2e.py`, `test_ismn_aggregates.py` and `test_cli.py` — none of which test the reader, which now lives in `next_qa4raster_analysis`.

**Blocked by:** None (can start immediately).

**Status:** ready-for-agent

**Specs:** `specs/SPEC-analysis-reader.md`
**ADRs:** ADR-0050 (extract the analysis surface into `next_qa4raster_analysis`)

## Acceptance criteria

- [ ] The directory is renamed to something that describes its contents.
- [ ] Every reference to the old path is updated — pytest config, CI
      workflow files, `pyproject.toml` test paths, and any `pytest.importorskip`
      guard keyed on it.
- [ ] The full suite passes at the same test count as before the rename.
      **Record the before and after counts.** The rename is exactly the kind
      of change that silently drops tests, and Task 89's recorded test counts
      are already known to be stale.

## Why it was deferred rather than done

Deferred out of the ADR-0050 extraction commit so the extraction diff reads
as *movement*. A rename mixed into it would be easy to miss and easy to
revert by accident. That reasoning expires now that the extraction has
landed — this is the follow-up slot for it.

## Guard

None currently. After the rename, confirm the new name is what a new
contributor would search for: the directory tests the **analysis surface**,
not the reader.

## Comments
