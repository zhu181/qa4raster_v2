"""A convert preset must not write over a store a validate preset reads.

**This is the guard for the defect that destroyed
`smap_spl3smpe_2017.zarr` on 2026-10-05.**

What happened: `presets/convert/smap/smap_spl3smpe_2017.json` builds the
per-pass QA layout (`sm_am` / `sm_pm` / `surface_flag_am` /
`surface_flag_pm`) and wrote to `F:/DATA/zarr/smap_spl3smpe_2017.zarr` —
the same path that `nsmc_vs_smap_2017.json` and four other validate
presets read with `variable: "sm"`. The rebuild replaced a good store
with one that has no `sm` array, and the raw granules were already gone,
so the store could not be recovered. 2017 lost its only record.

Nothing in the pipeline caught it. `convert` happily overwrites, and
`validate` fails much later, in the `align` stage, with a bare
``KeyError: 'sm'`` that does not name the preset that caused it. The
failure mode is silent until it is irreversible, which is why it is
worth a test.

The rule: **if a convert preset writes path P, and any validate preset
reads P asking for variable V, then the convert preset must provide V.**
A convert preset that provides a disjoint variable set is a store that
cannot satisfy that reader, and the two presets are describing different
artifacts that happen to share a name.

The converse is also checked — no two convert presets may claim the same
output path — because `smap_2017.json` and
`smap/smap_spl3smpe_2017.json` once did, differing only in
`chunk_hint_pixels`, so whichever ran last silently decided the store's
layout.

Implements the intent recorded in ``presets/convert/smap_qa/README.md``
and `tasks/todo.md` Task 134.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]

CONVERT_PRESETS = sorted((ROOT / "presets" / "convert").rglob("*.json"))
VALIDATE_PRESETS = sorted((ROOT / "presets" / "validate").rglob("*.json")) + sorted(
    (ROOT / "examples").rglob("*.json")
)

# `presets/*` is git-ignored by design (.gitignore:74) — those configs
# hold absolute machine paths — so a fresh CI clone has none of them and
# this module has nothing to check. The guard is real wherever presets
# exist, which is where the 2017 store was actually lost, so it skips
# rather than failing. Do not "fix" this by tracking `presets/`: see
# `tasks/todo.md` Task 136.
needs_presets = pytest.mark.skipif(
    not CONVERT_PRESETS or not VALIDATE_PRESETS,
    reason="presets/ is git-ignored, so a fresh clone has none to check",
)


def _norm(path: str) -> str:
    """Path comparison must not care about the separator.

    The presets mix ``F:/DATA/zarr/ismn_2010_2024.zarr`` and
    ``F:\\DATA\\zarr\\nsmc_2018.zarr`` in the same file, so a naive
    string compare would call a real collision a non-collision and the
    test would pass vacuously.
    """
    return path.replace("\\", "/").rstrip("/").lower()


def _provided(preset: dict) -> set[str]:
    """Variable names the store this preset builds will contain."""
    dataset = preset.get("dataset", {})
    names = {dataset.get("variable")}
    names |= set((dataset.get("reader_options") or {}).get("extras") or {})
    return {n for n in names if n}


def _requests(validate: dict) -> list[tuple[str, str, str]]:
    """(store path, variable, kind) for every dataset a validate preset reads."""
    out: list[tuple[str, str, str]] = []
    ref = validate.get("reference")
    if isinstance(ref, dict) and ref.get("dataset_zarr"):
        out.append((ref["dataset_zarr"], ref.get("variable", ""), "reference"))
    for comp in validate.get("comparisons") or []:
        if comp.get("dataset_zarr"):
            out.append((comp["dataset_zarr"], comp.get("variable", ""), "comparison"))
    return out


def _load(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _ids(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


#: Every (convert output, requested variable, reading preset) triple that
#: a convert preset would clobber. Built once, at import, so each case
#: shows up as its own named test rather than one opaque assertion.
MISMATCHES: list[tuple[str, str, str, str]] = []
for _conv in CONVERT_PRESETS:
    _cblob = _load(_conv)
    if not _cblob or not _cblob.get("output"):
        continue
    _out = _norm(_cblob["output"])
    _have = _provided(_cblob)
    for _val in VALIDATE_PRESETS:
        _vblob = _load(_val)
        if not _vblob:
            continue
        for _path, _want, _kind in _requests(_vblob):
            if _norm(_path) != _out or not _want:
                continue
            if _want not in _have:
                MISMATCHES.append((_ids(_conv), _ids(_val), _want, sorted(_have)))


#: Stores two convert presets write with *disagreeing* content. The SMAP
#: pair is fixed (both `_doc`s now say so); these three FY-3 pairs are
#: the same bug and were found by this test on 2026-10-05, but they are
#: outside Task 134's scope — they describe stores the FY-3 campaign
#: already built. Filed as Task 135 in `tasks/todo.md`; delete the entry
#: when it is fixed, and the test will refuse a stale one.
KNOWN_CONFLICTS = {
    # presets/convert/fy3/fy3b_mwri_2017.json (4096)
    #   vs presets/convert/fy3b_2017.json (256)
    "f:/data/zarr/fy3b_mwri_2017.zarr",
    # presets/convert/fy3/fy3c_mwri_2017.json (4096)
    #   vs presets/convert/fy3c_2017.json (256)
    "f:/data/zarr/fy3c_mwri_2017.zarr",
    # presets/convert/fy3/fy3d_mwri_2018.json (4096)
    #   vs presets/convert/fy3d_2018.json (256)
    "f:/data/zarr/fy3d_mwri_2018.zarr",
}


@needs_presets
def test_the_glob_actually_found_presets() -> None:
    """A glob that matches nothing makes every test below vacuous."""
    assert len(CONVERT_PRESETS) >= 20, f"only {len(CONVERT_PRESETS)} convert presets"
    assert len(VALIDATE_PRESETS) >= 5, f"only {len(VALIDATE_PRESETS)} validate presets"


@needs_presets
def test_no_convert_preset_breaks_a_validate_reader() -> None:
    """Running any convert preset would leave a validate preset stranded.

    ``hdf5_smap`` treats a missing member as a warning plus an absent
    array, and the align stage fails much later with a bare
    ``KeyError: 'sm'`` that does not name the preset that caused it. The
    failure is silent until it is irreversible, which is why this is
    checked here — and why 2017 is frozen pairwise-only.
    """
    assert not MISMATCHES, "\n".join(
        f"{c} writes a store that {v} reads asking for {w!r}, but the convert "
        f"preset only provides {p}. Give the convert preset a distinct output name."
        for c, v, w, p in MISMATCHES
    )


@needs_presets
@pytest.mark.parametrize(
    ("convert_id", "validate_id", "wanted", "provided"),
    MISMATCHES,
    ids=[f"{c}->{v}" for c, v, _, _ in MISMATCHES],
)
def test_each_known_mismatch_is_named(
    convert_id: str, validate_id: str, wanted: str, provided: list[str]
) -> None:
    """One named failure per clash, so the report says which preset.

    This always fails when it runs — it exists so that a clash listed by
    ``test_no_convert_preset_breaks_a_validate_reader`` is also a test id
    you can select and read, instead of one long string in a summary.
    """
    pytest.fail(
        f"{convert_id} writes a store that {validate_id} reads asking for "
        f"{wanted!r}, but the convert preset only provides {provided}. "
        f"Running it replaces a good store with one the reader cannot use. "
        f"Give the convert preset a distinct output name."
    )


@needs_presets
def test_no_two_convert_presets_claim_the_same_output() -> None:
    """Same path, two presets that **disagree**: whichever ran last wins.

    ``smap_2017.json`` and ``smap/smap_spl3smpe_2017.json`` differed in
    exactly one field — ``chunk_hint_pixels``, 4096 against 256 — and
    both wrote ``smap_spl3smpe_2017.zarr``.

    Two presets sharing a path is only a *hazard* when they disagree.
    Byte-equivalent copies are harmless redundancy: whichever runs
    produces the same store. So this asserts on the disagreement, not
    the duplication, which is both the real failure mode and a rule
    that can hold for the whole repo rather than only for SMAP.
    """
    by_output: dict[str, list[Path]] = {}
    for conv in CONVERT_PRESETS:
        blob = _load(conv)
        if not blob or not blob.get("output"):
            continue
        by_output.setdefault(_norm(blob["output"]), []).append(conv)

    conflicts: dict[str, list[str]] = {}
    for out, paths in by_output.items():
        if len(paths) < 2:
            continue
        if len({_skeleton(p) for p in paths}) == 1:
            continue  # identical copies: harmless redundancy
        a, b = _flat(_load(paths[0])), _flat(_load(paths[1]))
        differing = [
            f"{k}: {a.get(k)!r} != {b.get(k)!r}"
            for k in sorted(set(a) | set(b))
            if a.get(k) != b.get(k)
        ]
        conflicts[out] = [f"{_ids(paths[0])} vs {_ids(paths[1])}: {', '.join(differing)}"]

    unresolved = {k: v for k, v in conflicts.items() if k not in KNOWN_CONFLICTS}
    assert not unresolved, (
        "two convert presets write the same store and disagree, so run order "
        f"decides its content: {unresolved}"
    )
    # Keep the allowlist honest: every entry must still be a real conflict,
    # or it is stale and should be deleted.
    for out in KNOWN_CONFLICTS:
        assert out in conflicts, (
            f"KNOWN_CONFLICTS lists {out!r} but the presets now agree; remove the entry"
        )


def _flat(d: dict | None, prefix: str = "") -> dict:
    out: dict = {}
    for k, v in (d or {}).items():
        key = f"{prefix}{k}"
        out.update(_flat(v, key + ".") if isinstance(v, dict) else {key: v})
    return out


def _skeleton(path: Path) -> str:
    flat = _flat(_load(path))
    for volatile in ("_doc", "output", "time_range"):
        flat.pop(volatile, None)
    flat.pop("dataset.short_name", None)
    return json.dumps(flat, sort_keys=True)


@needs_presets
def test_no_convert_preset_writes_into_the_results_directory() -> None:
    """``F:/DATA/zarr/results`` holds results, not inputs.

    A convert run pointed there would put a store where the reader looks
    for the output of a validate run, and the two are cleaned up on
    entirely different schedules.
    """
    offenders = []
    for conv in CONVERT_PRESETS:
        blob = _load(conv)
        if not blob or not blob.get("output"):
            continue
        if "/zarr/results/" in _norm(blob["output"]):
            offenders.append(_ids(conv))
    assert not offenders, f"convert presets writing into the results dir: {offenders}"
