"""Checkpoint C: build both stores from real SMAP data and open them.

Runs the full pipeline end to end against `F:/DATA/smap`:

1. a QA store  — temporal `(T, N)`, four rev-U arrays;
2. a static store — `(N,)`, no `time`, N axis checked against (1);
3. a negative control — a static store pointed at a *wrong* reference,
   which must be a `ConvertError` and not a store;
4. both open in the Python reader (`_read_back`).

The window is 3 days, not 1760: this is a correctness gate, not the
build (Task 131 does that). 3 granules is enough to exercise the
invariance check, the pass consolidation and the N-axis comparison,
while keeping the full-file hash walk to about 2 GB.
"""

import json
import shutil
import sys
from pathlib import Path

import numpy as np

from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import _read_back, convert
from next_qa4raster_convert.errors import ConvertError

OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_checkpoint_c")
QA = OUT / "smap_qa.zarr"
STATIC = OUT / "smap_static.zarr"

BASE = json.loads(
    Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json").read_text(encoding="utf-8")
)
WINDOW = ["2017-01-01", "2017-01-03"]


def write_cfg(path: Path, *, output: str | None = None, **dataset_overrides):
    """A scratch config derived from the shipped preset.

    `output` is a **top-level** key, not a `dataset` one — putting it in
    `dataset` silently wrote the store to the preset's own output path
    and left this directory empty, which looked exactly like the writer
    failing to produce anything.
    """
    blob = json.loads(json.dumps(BASE))  # deep copy
    blob["dataset"].update(dataset_overrides)
    blob["time_range"] = WINDOW
    blob["idempotency"] = "off"  # always rebuild; the cache is a 92-min cost
    blob.pop("_doc", None)
    if output is not None:
        blob["output"] = output
    path.write_text(json.dumps(blob, indent=2), encoding="utf-8")
    return path


def banner(text):
    print(f"\n{'=' * 70}\n{text}\n{'=' * 70}")


def main():
    if not Path(r"F:\DATA\smap").exists():
        print("F: not mounted; Checkpoint C cannot run")
        return 2
    if OUT.exists():
        shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)

    # --- 1. the QA store -----------------------------------------------------
    banner("1. QA store (temporal, four rev-U arrays)")
    qa_cfg = write_cfg(OUT / "qa.json", output=str(QA))
    cfg = load_config(qa_cfg)
    data = convert(cfg, dense=False)
    print(f"  T={data.n_timesteps}  N={data.n_pixels}")
    print(f"  values={sorted(data.values)}  flags={sorted(data.flags)}")
    for k, v in sorted({**data.values, **data.flags}.items()):
        print(f"    {k:18s} {str(v.shape):16s} {v.dtype}")

    # --- 2. the static store -------------------------------------------------
    banner("2. Static store ((N,), no time, N axis checked against the QA store)")
    st_cfg = write_cfg(
        OUT / "static.json",
        output=str(STATIC),
        short_name="smap_spl3smpe_static_2017",
        output_form="static",
        n_axis_reference=str(QA),
    )
    st = load_config(st_cfg)
    ro = dict(st.dataset.reader_options)
    # Measured, not guessed: on the 326 448 shared land pixels of
    # 2017-01-01 vs 2019-07-23 these are exactly invariant (0.000 % of
    # pixels moved, max|diff| = 0). `surface_flag` is deliberately NOT
    # here — it moves on 51.5 % of the grid by up to 2047 bits, so the
    # collapse would refuse it. That refusal is the point: it is a
    # weather-dependent QA variable, not a static one.
    # Measured on the real granule, not assumed: the product's fill for
    # the EASE index layers is **65534** (count(65535) == 0), and it
    # occupies 2 969 480 pixels — the unobserved footprint. Guessing
    # 65535 was wrong and left the invariance check still failing.
    #
    # The matching `surface_flag` fill is **2047** — all twelve bits set.
    # An unobserved pixel therefore reads as "every flag raised", which
    # is the most alarming value a QA consumer can see, and it is why
    # the flags are stored unfiltered but must be masked before use.
    ro["static_layers"] = {
        "EASE_row_index": {"source": "EASE_row_index", "kind": "integer", "fill_value": 65534},
        "EASE_column_index": {"source": "EASE_column_index", "kind": "integer", "fill_value": 65534},
        "grid_surface_status": {"source": "grid_surface_status", "kind": "flag", "fill_value": 65534},
    }
    # The static form's layers have to actually be read, so ask for them
    # as extras as well; they are the same three HDF5 members.
    ro["extras"] = {
        "EASE_row_index": {"path": "Soil_Moisture_Retrieval_Data_AM/EASE_row_index"},
        "EASE_column_index": {"path": "Soil_Moisture_Retrieval_Data_AM/EASE_column_index"},
        "grid_surface_status": {"path": "Soil_Moisture_Retrieval_Data_AM/grid_surface_status"},
    }
    st.dataset.reader_options = ro
    sdata = convert(st, dense=False)
    print(f"  N={sdata.n_pixels}  (no time axis)")
    print(f"  values={sorted(sdata.values)}  flags={sorted(sdata.flags)}")
    for k, v in sorted({**sdata.values, **sdata.flags}.items()):
        print(f"    {k:18s} {str(v.shape):16s} {v.dtype}")

    # --- 3. negative control: a wrong N-axis reference ------------------------
    banner("3. Negative control — a static store whose land set differs")
    # The reference is a QA store over a *narrower* box, so its land
    # pixels are a strict subset of the static store's. The N-axis check
    # must refuse. An earlier version shrank `n_rows` by one, which only
    # tripped grid validation and never reached the N-axis comparison —
    # it "passed" for the wrong reason, which is worse than failing.
    narrow = OUT / "narrow.zarr"
    convert(
        load_config(write_cfg(OUT / "qa_narrow.json", output=str(narrow),
                              bbox=[45.0, -180.0, 90.0, 180.0])),
        dense=False,
    )
    bad = OUT / "bad.zarr"
    bad_cfg = write_cfg(
        OUT / "static_bad.json",
        output=str(bad),
        short_name="smap_static_bad",
        output_form="static",
        n_axis_reference=str(narrow),
    )
    bcfg = load_config(bad_cfg)
    bro = dict(bcfg.dataset.reader_options)
    bro["static_layers"] = dict(ro["static_layers"])
    bro["extras"] = dict(ro["extras"])
    bcfg.dataset.reader_options = bro
    try:
        convert(bcfg, dense=False)
        print("  FAIL: the mismatched N axis was accepted")
        return 1
    except ConvertError as exc:
        first = str(exc).split(".")[0]
        print(f"  refused, as required: {first[:120]}")
        if "N axis" not in str(exc) and "land_pixel_id" not in str(exc):
            print(f"  FAIL: refused, but not by the N-axis check: {str(exc)[:200]}")
            return 1
    if bad.exists():
        print("  FAIL: a store was written despite the refusal")
        return 1
    print("  no store was written")

    # --- 4. both open in the Python reader -----------------------------------
    banner("4. Both stores open in the Python reader")
    for name, path, expect_time in (("QA", QA, True), ("static", STATIC, False)):
        rb = _read_back(path, load_config(OUT / ("qa.json" if name == "QA" else "static.json")))
        # `ConvertedData.time_ns` is empty for a static store by design —
        # there is no time axis — so its absence is the assertion, not a
        # missing field to be inferred from `__dict__`.
        has_time = rb.time_ns.size > 0
        print(f"  {name:7s} N={rb.n_pixels}  values={sorted(rb.values)}  "
              f"flags={sorted(rb.flags)}  time_axis={has_time}")
        if has_time != expect_time:
            print(f"  FAIL: {name} time axis = {has_time}, expected {expect_time}")
            return 1
    # The flags must come back as flags, at source width (#14) — this is
    # the check that would have caught the float32 widening.
    qa_back = _read_back(QA, load_config(OUT / "qa.json"))
    for flag in ("surface_flag_am", "surface_flag_pm"):
        if flag not in qa_back.flags:
            print(f"  FAIL: {flag} read back as a value, not a flag")
            return 1
        if qa_back.flags[flag].dtype != np.uint16:
            print(f"  FAIL: {flag} narrowed/widened to {qa_back.flags[flag].dtype}")
            return 1
    print("  flags read back as uint16 flags, not measurements")

    banner("ALL CHECKPOINT C GATES PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
