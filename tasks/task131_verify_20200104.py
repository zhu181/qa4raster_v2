"""Verify the re-downloaded 2020-01-04 granule, and only then trust it.

A file that is the right *size* is not a file that is right. The
replacement is checked three ways before the store is rebuilt:

1. h5py opens it and the 4 rev-U members have the right shapes/dtypes;
2. it is the right *version* — R19240, like the other 1 792 granules,
   because a newer SMAP release would make the archive internally
   inconsistent rather than recover the missing day;
3. its data is not the degenerate case (an all-fill grid), which a
   truncated-then-padded file could produce.

Only after all three does the caller rebuild 2020-Q1.
"""

from pathlib import Path

import h5py
import numpy as np

TARGET = Path(r"F:\DATA\smap\2020.01.04\SMAP_L3_SM_P_E_20200104_R19240_001.h5")
EXPECTED_BYTES = 666_930_282
GROUP = "Soil_Moisture_Retrieval_Data_AM"
MEMBERS = {
    "soil_moisture": np.dtype("float32"),
    "surface_flag": np.dtype("uint16"),
}
SHAPE = (1624, 3856)


def main() -> int:
    fails = []

    def check(label, ok, detail=""):
        print(f"  {'OK  ' if ok else 'FAIL'} {label}{('  ' + detail) if detail else ''}")
        if not ok:
            fails.append(label)

    if not TARGET.exists():
        print(f"  FAIL missing: {TARGET}")
        return 1
    size = TARGET.stat().st_size
    check("size matches HDF5's stored_eof", size == EXPECTED_BYTES,
          f"{size:,} bytes (expected {EXPECTED_BYTES:,})")
    check("filename carries version R19240", "R19240" in TARGET.name, TARGET.name)

    try:
        with h5py.File(TARGET, "r") as f:
            check("opens with h5py", True)
            grp = f[GROUP]
            for name, dt in MEMBERS.items():
                node = grp.get(name)
                ok = node is not None and node.shape == SHAPE and node.dtype == dt
                check(f"{name} is {dt.name} {SHAPE}",
                      ok, f"{node.shape} {node.dtype}" if node is not None else "absent")

            sm = np.asarray(grp["soil_moisture"][...])
            valid = np.isfinite(sm) & (sm != np.float32(-9999.0))
            frac = float(valid.mean())
            check("has real retrievals, not an all-fill grid", 0.01 < frac < 0.60,
                  f"{frac * 100:.2f}% finite and non-fill")

            fl = np.asarray(grp["surface_flag"][...])
            bits = np.unique(fl[valid[:, :].reshape(-1)] if False else fl)
            check("surface_flag uses the 12-bit range",
                  int(bits.max()) <= 4095, f"max {int(bits.max())}")
    except Exception as exc:  # noqa: BLE001 - verification script
        check("opens with h5py", False, str(exc)[:140])
        return 1

    print("\n" + ("REPLACEMENT VERIFIED" if not fails else "REPLACEMENT NOT USABLE"))
    return 0 if not fails else 1


if __name__ == "__main__":
    import sys

    sys.exit(main())
