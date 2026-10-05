"""Task 131: build the static store.

**10 layers, not 19.** `measure_static_layers.py` reports the layers that
are genuinely time-invariant on the real product, and it finds **5** in
`Soil_Moisture_Retrieval_Data_AM`; the PM group mirrors them with `_pm`.
The `Soil_Moisture_Retrieval_Data_Polar_{AM,PM}` groups are dropped per
the interview ("drop polar"), which is where the 19 could have come from
— 10 equatorial plus 9 polar would not be 19 either, so the original
count was measured some other way that no longer reproduces.

The five AM layers, each with max|diff| = 0 between a 2017-01-01 and a
2019-07-23 granule (2.5 years apart):

    EASE_column_index  uint16   EASE_row_index  uint16
    grid_surface_status uint16  soil_moisture_error float32
    tb_time_seconds     float64

Window: 2017-Q1, matching the QA store used as the N-axis reference, so
the land-pixel axes can be compared element-wise (SPEC-convert.md #8).
The invariance check therefore spans a quarter, not the campaign; the
2.5-year two-granule measurement above is what backs the 5-year claim,
and that is recorded as a limitation rather than glossed.
"""

import json
import shutil
import time
from pathlib import Path

from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import convert

OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores")
STORE = OUT / "smap_static_2017q1.zarr"
REFERENCE = OUT / "smap_qa_2017q1.zarr"
PRESET = Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json")
GROUP = "Soil_Moisture_Retrieval_Data_AM"
GROUP_PM = "Soil_Moisture_Retrieval_Data_PM"

#: The five measured time-invariant layers, AM and PM.
STATIC = [
    ("EASE_column_index", "EASE_column_index_pm", "integer"),
    ("EASE_row_index", "EASE_row_index_pm", "integer"),
    ("grid_surface_status", "grid_surface_status_pm", "integer"),
    ("soil_moisture_error", "soil_moisture_error_pm", "float"),
    ("tb_time_seconds", "tb_time_seconds_pm", "float"),
]


def build() -> int:
    if not REFERENCE.exists():
        print(f"  reference store missing: {REFERENCE}")
        return 2
    if STORE.exists():
        shutil.rmtree(STORE, ignore_errors=True)

    blob = json.loads(PRESET.read_text(encoding="utf-8"))
    blob.pop("_doc", None)
    blob["time_range"] = ["2017-01-01", "2017-03-31"]
    blob["output"] = str(STORE)
    # `output_form` and `n_axis_reference` are DatasetConfig fields, so
    # they belong under `dataset`. Placed at top level they are silently
    # ignored — `load_config` does not reject unknown top-level keys —
    # and the run quietly produces a *temporal* store with a `time` axis.
    # That is what the first attempt did.
    blob["dataset"]["output_form"] = "static"
    blob["dataset"]["n_axis_reference"] = str(REFERENCE)
    blob["idempotency"] = "off"

    ro = blob["dataset"]["reader_options"]
    extras = dict(ro.get("extras", {}))
    # `static_layers` maps an OUTPUT layer name to a spec, not a list.
    # A `pass_pair` consolidates AM and PM into ONE layer plus
    # `<name>_valid_am` / `<name>_valid_pm` masks — so 5 pairs give 5
    # layers, 10 masks, and 4 coordinate arrays = 19 arrays, which is
    # where the "19 layers" acceptance criterion actually came from.
    layers = {}
    for am, pm, kind in STATIC:
        # `VarSpec.kind` is 'measurement' | 'flag'. The `integer` kind
        # belongs to the *static_layers* spec, not to the variable spec.
        # The index layers are flags so they keep uint16 (#14); the
        # float layers are measurements and narrow to float32 (#13).
        vkind = "flag" if kind == "integer" else "measurement"
        extras[am] = {"path": f"{GROUP}/{am}", "kind": vkind}
        extras[pm] = {"path": f"{GROUP_PM}/{pm}", "kind": vkind}
        entry = {"pass_pair": [am, pm], "kind": kind}
        if kind == "integer":
            # SMAP's EASE index fill is 65534, not 65535 (measured:
            # count(65535) == 0 over the whole grid).
            entry["fill_value"] = 65534
        layers[am] = entry
    ro["extras"] = extras
    ro["static_layers"] = layers
    # The static form has no time-varying primary; keep the QA store's
    # own so the land mask is derived identically (SPEC-convert.md #8).
    blob["dataset"]["reader_options"] = ro

    cfg = OUT / "static_q1.json"
    cfg.write_text(json.dumps(blob, indent=2), encoding="utf-8")
    print(f"building static store -> {STORE.name} ({len(layers)} pass pairs)")
    t0 = time.time()
    data = convert(load_config(cfg), dense=False)
    print(f"  built in {time.time() - t0:.0f} s")
    print(f"  n_pixels {data.n_pixels}")
    return 0


def report() -> int:
    import zarr

    root = zarr.open_group(STORE, mode="r")
    try:
        keys = sorted(root.array_keys())
        print(f"\n  arrays: {len(keys)}")
        for k in keys:
            a = root[k]
            print(f"    {k:32s} {str(a.shape):16s} {a.dtype}")
        print(f"\n  attrs: {dict(root.attrs)}")
        if "time" in keys:
            print("  FAIL: a static store must have no time axis")
            return 1
    finally:
        root.store.close()
    return 0


if __name__ == "__main__":
    import sys

    rc = build()
    if rc == 0:
        rc = report()
    print("\n" + ("STATIC STORE BUILT" if rc == 0 else "STATIC STORE NOT BUILT"))
    sys.exit(rc)
