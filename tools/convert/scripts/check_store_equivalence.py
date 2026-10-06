"""End-to-end: is an archive-built store the same store the raw path built?

Task 116's parity test compares readers. The bit-identity check in
check_archive_parity.py compares the regrid call. Neither writes a store,
and the claim the paper's figures rest on is about the *store*: the
existing `nsmc_*.zarr` files were built from raw on 2026-09-29, and the
provenance audit found the figure results trace to those rather than to
the archive. If the two stores are identical, that provenance question is
retired and nothing needs re-running. If they are not, every figure does.

So this runs the whole pipeline once, from the archive, on a bounded window
of a year the raw path already covers, and compares it to the existing
store value by value.

The window is January 2018 rather than the full year: the pipeline is
linear in days, a month exercises every stage, and the full year would
write another 1.96 GB to prove the same thing. 31 days is enough -- the
regrid, the normalisation and the time axis all behave identically at any
length, and the month includes the time axis the store actually has.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import zarr

REPO = Path(__file__).resolve().parents[3]
RAW_PRESET = REPO / "presets" / "convert" / "nsmc_2017.json"
REFERENCE = Path(r"F:\DATA\zarr\nsmc_2018.zarr")
SLICE = Path(r"F:\DATA\archive\nsmc\nsmc_2018.zarr")
WINDOW = ("2018-01-01", "2018-01-31")


def build_config(out: Path) -> dict:
    """The raw preset, with the source swapped and the window bounded.

    Everything else -- `variable`, `bbox`, `regrid_target_grid`,
    `fill_value`, `valid_range`, `chunk_hint_pixels` -- is copied
    verbatim, because the whole question is whether the *source* is the
    only thing that differs. Changing anything else would make a mismatch
    ambiguous between the archive and this script.
    """
    cfg = json.loads(RAW_PRESET.read_text(encoding="utf-8"))
    ds = cfg["dataset"]
    # `envi_bsq` needs a raw path template and a date regex; the archive
    # carries its own manifest and time axis, and passing them would be
    # meaningless. Everything else is reader-agnostic.
    for key in (
        "format",
        "path_template",
        "filename_glob",
        "date_regex",
        "date_groups",
        "date_format",
        "parallel_io",
    ):
        ds["reader_options"].pop(key, None)
    # The one name difference the readers allow: raw calls the band `sm`,
    # the archive calls it `soil_moisture`. The reader maps short_name onto
    # the array name, so the stored `sm` array comes out the same either
    # way -- the array *name* in the store follows the request, not the
    # source. Recorded here so a mismatch is never mistaken for a defect.
    ds["variable"] = "soil_moisture"
    ds["short_name"] = "nsmc_2018"
    ds["reader"] = "archive"
    # The archive reader reads `reader_options.archive_path` and never
    # touches `storage_path`, but the config parser still requires the key
    # to be non-empty. Pointed at the slice so the value is at least true.
    ds["storage_path"] = str(SLICE)
    ds["reader_options"]["archive_path"] = str(SLICE)
    cfg["time_range"] = list(WINDOW)
    cfg["output"] = str(out)
    return cfg


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="qa4r_e2e_"))
    cfg_path = tmp / "nsmc_2018_archive.json"
    out = tmp / "nsmc_2018_archive.zarr"
    try:
        cfg_path.write_text(json.dumps(build_config(out), indent=2), encoding="utf-8")

        print(f"raw preset copied : {RAW_PRESET.name}")
        print(f"archive slice     : {SLICE}")
        print(f"reference store   : {REFERENCE}")
        print(f"window            : {WINDOW[0]} .. {WINDOW[1]}")
        print(f"output            : {out}\n")

        print("converting from the archive ...", flush=True)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "next_qa4raster_convert.cli",
                "convert",
                "--config",
                str(cfg_path),
            ],
            cwd=REPO,
            capture_output=True,
            text=True,
            env={**__import__("os").environ, "PYTHONPATH": str(REPO / "tools" / "convert" / "src")},
        )
        if proc.returncode != 0:
            print("CONVERT FAILED")
            print(proc.stdout[-3000:])
            print(proc.stderr[-3000:])
            return 1
        print("convert ok\n")

        new = zarr.open_group(out, mode="r")
        ref = zarr.open_group(REFERENCE, mode="r")

        # Which array name did each store use? The request asked for
        # `soil_moisture`, so the reference -- built from a preset asking
        # for `sm` -- still carries its own name. This is the one
        # difference the readers explicitly allow.
        new_name = "soil_moisture" if "soil_moisture" in new else "sm"
        ref_name = "sm" if "sm" in ref else "soil_moisture"

        print(f"built  array name  : {new_name}")
        print(f"ref    array name  : {ref_name}")
        print(f"built  time axis : {new['time'].shape[0]} steps")
        print(f"ref    time axis : {ref['time'].shape[0]} steps")
        print(f"built  pixels    : {new[new_name].shape[1]:,}")
        print(f"ref    pixels    : {ref[ref_name].shape[1]:,}\n")

        if new[new_name].shape[1] != ref[ref_name].shape[1]:
            print("FAIL: the N axes differ -- not the same destination grid")
            return 1

        # Align the two time axes by value, not by position: the reference
        # is a full year, so the window is a slice of it.
        t_new = np.asarray(new["time"][:])
        t_ref = np.asarray(ref["time"][:])
        mask = np.isin(t_ref, t_new)
        idx_ref = np.flatnonzero(mask)
        print(f"reference days matching the window : {idx_ref.size} of {t_new.size}")

        mismatched = []
        for name in ("land_pixel_id", "lat", "lon", "gpi"):
            if name in new and name in ref:
                a = np.asarray(new[name][:])
                b = np.asarray(ref[name][:])[idx_ref if name in ("time",) else slice(None)]
                if name != "time":
                    b = np.asarray(ref[name][:])
                    ok = np.array_equal(a, b)
                    print(f"{name:>15} identical : {ok}")
                    if not ok:
                        mismatched.append(name)

        a_vals = np.asarray(new[new_name][:])
        b_vals = np.asarray(ref[ref_name])[idx_ref]
        nan_a = np.isnan(a_vals.astype(np.float64))
        nan_b = np.isnan(b_vals.astype(np.float64))
        pos_mismatch = int((nan_a ^ nan_b).sum())
        fin = ~nan_a & ~nan_b
        diff = np.abs(a_vals.astype(np.float64)[fin] - b_vals.astype(np.float64)[fin])
        same_dtype = a_vals.dtype == b_vals.dtype
        if same_dtype:
            bits_same = np.array_equal(
                a_vals.view(a_vals.dtype).tobytes(), b_vals.view(b_vals.dtype).tobytes()
            )
        else:
            # `view()` across a dtype mismatch is meaningless: viewing a
            # float64 array as float32 doubles its element count, so the
            # shapes stop broadcasting and the comparison fails on shape
            # before it compares a single value. An earlier version of this
            # script did exactly that and printed "values differ" for a
            # store pair whose values are identical to the last bit.
            bits_same = None

        print(f"\n{new_name:>15} dtypes         : {a_vals.dtype} vs {b_vals.dtype}")
        print(f"   shape built/ref      : {a_vals.shape} / {b_vals.shape}")
        print(f"   elements compared    : {a_vals.size:,}")
        print(f"   NaN positions differ : {pos_mismatch:,}")
        print(f"   finite compared      : {int(fin.sum()):,}")
        print(
            f"   max |difference|     : {diff.max():.3e}" if diff.size else "   (no finite values)"
        )
        print(f"   differing values     : {int((diff > 0).sum()):,}")
        print(f"   bit-identical        : {bits_same if same_dtype else 'n/a (dtypes differ)'}")

        values_match = pos_mismatch == 0 and (diff.size == 0 or diff.max() == 0.0)

        print("\n" + "=" * 70)
        if values_match and not mismatched:
            print("VERDICT: VALUE-IDENTICAL to the store the raw path built.")
            print("         Provenance is not a correctness problem: re-running from")
            print("         the archive would reproduce these numbers, not change them.")
            if not same_dtype:
                print(f"\n         One difference remains: dtype {a_vals.dtype} vs")
                print(f"         {b_vals.dtype}. That is staleness, not disagreement --")
                print("         the existing store predates the narrowing in rev U.")
        else:
            print("VERDICT: NOT identical.")
            if mismatched:
                print(f"  differing metadata arrays: {mismatched}")
            if not values_match:
                print(
                    f"  {int((diff > 0).sum()):,} values differ, "
                    f"{pos_mismatch:,} NaN positions differ"
                )
            print("  Find the cause before using these results.")
            return 1
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
