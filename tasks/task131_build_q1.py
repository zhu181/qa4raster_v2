"""Task 131: build 2017-Q1 for real and verify it.

Proving one quarter end-to-end before scaling to 20 de-risks an hour of
compute. Kept (not deleted on the way out) so the store can be
spot-verified against raw afterwards.

Checks here are the ones that do not need the whole archive:
- the 4 rev-U arrays exist at the right width (#13, #14, #15)
- the timestep axis is the *real* days, with gaps preserved as gaps
- a manifest records every granule consumed
- a sample of stored values is bit-identical to the source

The bit-identity check is the load-bearing one: it re-reads the raw HDF5
for a few granules and compares the bytes at the land pixels, rather
than trusting that a float32 round trip was lossless.
"""

import json
import shutil
import time
from pathlib import Path

import numpy as np

from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import convert

OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores")
Q1 = OUT / "smap_qa_2017q1.zarr"
PRESET = Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json")
QUARTER = ("2017-01-01", "2017-03-31")

#: A day in the known 2019 gap and a day in a known degraded granule
#: are checked separately in the full run; Q1 is checked for day count.
EXPECTED_DAYS = 90
#: Declared source fill; the store holds NaN there.
SOURCE_FILL = np.float32(-9999.0)


def build() -> int:
    if not Path(r"F:\DATA\smap").exists():
        print("F: not mounted")
        return 2
    if Q1.exists():
        shutil.rmtree(Q1, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)

    blob = json.loads(PRESET.read_text(encoding="utf-8"))
    blob.pop("_doc", None)
    blob["time_range"] = list(QUARTER)
    blob["output"] = str(Q1)
    blob["idempotency"] = "off"
    p = OUT / "q1.json"
    p.write_text(json.dumps(blob, indent=2), encoding="utf-8")

    print(f"building {QUARTER[0]}..{QUARTER[1]} -> {Q1.name}")
    t0 = time.time()
    data = convert(load_config(p), dense=False)
    print(f"  built in {time.time() - t0:.0f} s, {data.n_timesteps} timesteps")
    return 0 if data.n_timesteps == EXPECTED_DAYS else 1


def verify() -> int:
    import zarr

    root = zarr.open_group(Q1, mode="r")
    fails = []

    def check(label, ok, detail=""):
        print(f"  {'OK  ' if ok else 'FAIL'} {label}{('  ' + detail) if detail else ''}")
        if not ok:
            fails.append(label)

    try:
        print("\n-- arrays (#13 float32, #14 uint16, #15 pass split) --")
        want = {
            "sm_am": "float32",
            "sm_pm": "float32",
            "surface_flag_am": "uint16",
            "surface_flag_pm": "uint16",
        }
        for k, dt in want.items():
            a = root[k] if k in root.array_keys() else None
            check(
                f"{k} is {dt}",
                a is not None and str(a.dtype) == dt and a.ndim == 2,
                f"{a.shape} {a.dtype}" if a is not None else "absent",
            )

        print("\n-- time axis is real days, gaps kept as gaps --")
        # `time` is int64 **nanoseconds** since the epoch. Casting int64
        # straight to `datetime64[D]` reinterprets the count as *days*,
        # which produced a 7.7e15-day span on the first attempt.
        t = root["time"][:]
        days = t.astype("datetime64[ns]").astype("datetime64[D]")
        uniq = np.unique(days)
        check("no duplicate days", len(uniq) == len(days), f"{len(days)} steps")
        check("sorted ascending", bool(np.all(np.diff(t) > 0)))
        span = (days.max() - days.min()).astype(int) + 1
        check(
            "gap-free quarter",
            len(days) == EXPECTED_DAYS and int(span) == EXPECTED_DAYS,
            f"{len(days)} days, {days[0]}..{days[-1]}, span {int(span)}",
        )

        print("\n-- coordinate axes agree on N --")
        n = root["land_pixel_id"].shape[0]
        for k in ("lat", "lon", "gpi", "land_pixel_id"):
            check(f"{k} has N={n}", root[k].shape[0] == n)
        check(
            "land_pixel_id strictly ascending",
            bool(np.all(np.diff(root["land_pixel_id"][:].astype(np.int64)) > 0)),
        )

        print("\n-- manifest records every granule (.q4r/source.json) --")
        # The manifest is a sidecar, not a group attribute — looking for
        # `q4r_provenance` in `root.attrs` is how the first attempt
        # "failed" on a store that had one.
        sidecar = Q1 / ".q4r" / "source.json"
        check("source.json present", sidecar.exists())
        if sidecar.exists():
            meta = json.loads(sidecar.read_text(encoding="utf-8"))
            files = meta.get("source_file_hashes", {})
            check(
                f"manifest names all {EXPECTED_DAYS} granules",
                len(files) == EXPECTED_DAYS,
                f"{len(files)} entries",
            )
            check(
                "manifest records no unreadable files",
                not meta.get("unreadable_files"),
                f"{len(meta.get('unreadable_files', []))} unreadable",
            )
            check(
                "manifest N matches the store",
                meta.get("n_pixels") == n and meta.get("n_timesteps") == len(days),
                f"manifest says {meta.get('n_pixels')}/{meta.get('n_timesteps')}",
            )
            for f in ("land_mask.json", "chunk_hint.json", "product_metadata.json"):
                check(f"sidecar {f}", (Q1 / ".q4r" / f).exists())
    finally:
        root.store.close()
    return 1 if fails else 0


def spot_check_against_raw() -> int:
    """Re-read raw HDF5 and compare bytes at the land pixels.

    The regrid for the SMAP HDF5 path is ``gpi = row * n_cols + col``
    over the *native* 1624x3856 array — a row-major flat index, not a
    lat/lon nearest-neighbour. Reconstructing it from lat/lon instead
    would test a different mapping than the one the reader used.
    """
    import h5py
    import zarr

    root = zarr.open_group(Q1, mode="r")
    try:
        days = root["time"][:].astype("datetime64[ns]").astype("datetime64[D]")
        sm_am = root["sm_am"]
        flag_am = root["surface_flag_am"]
        gpi = root["gpi"][:].astype(np.int64)
        fails = 0
        for i in (0, len(days) // 2, len(days) - 1):
            day = str(days[i])
            comp = day.replace("-", "")
            folder = Path(r"F:\DATA\smap") / day.replace("-", ".")
            src = folder / f"SMAP_L3_SM_P_E_{comp}_R19240_001.h5"
            if not src.exists():
                print(f"  SKIP {day}: {src.name} not present")
                continue
            with h5py.File(src, "r") as f:
                native_sm = f["Soil_Moisture_Retrieval_Data_AM/soil_moisture"][:]
                native_fl = f["Soil_Moisture_Retrieval_Data_AM/surface_flag"][:]
            flat_sm = native_sm.reshape(-1)
            flat_fl = native_fl.reshape(-1)
            in_range = (gpi >= 0) & (gpi < flat_sm.size)
            safe = np.where(in_range, gpi, 0)

            want_sm = np.full(gpi.shape, np.nan, np.float32)
            want_fl = np.zeros(gpi.shape, np.uint16)
            want_sm[in_range] = flat_sm[safe[in_range]].astype(np.float32)
            want_fl[in_range] = flat_fl[safe[in_range]].astype(np.uint16)

            # The source fill is -9999; the store holds NaN there by
            # design (#13 / the convert fill convention). Comparing the
            # raw -9999 against a stored NaN reported ~1.1 M "mismatches"
            # on a correct store — N minus the observed count, which is
            # the giveaway that it was the fill, not the data.
            want_sm = np.where(want_sm == SOURCE_FILL, np.nan, want_sm)

            got_sm = sm_am[i]
            got_fl = flag_am[i]
            # Exact equality: both sides are float32 of the same source
            # value, so anything less would hide a bug in the regrid.
            sm_bad = int((~np.isclose(got_sm, want_sm, rtol=0, atol=0, equal_nan=True)).sum())
            fl_bad = int((got_fl != want_fl).sum())
            same = sm_bad == 0 and fl_bad == 0
            print(
                f"  {'OK  ' if same else 'FAIL'} {day}: sm_am {sm_bad} mismatches, "
                f"surface_flag_am {fl_bad} mismatches  (of {gpi.size:,})"
            )
            fails += 0 if same else 1
        return 1 if fails else 0
    finally:
        root.store.close()


if __name__ == "__main__":
    import sys

    if "--verify-only" not in sys.argv:
        rc = build()
        if rc:
            print("Q1 NOT VERIFIED")
            sys.exit(rc)
    rc = verify()
    print("\n-- bit-identity against raw --")
    rc |= spot_check_against_raw()
    print("\n" + ("Q1 VERIFIED" if rc == 0 else "Q1 NOT VERIFIED"))
    sys.exit(rc)
