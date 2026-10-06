"""Do the archive and raw paths agree on *values*, before any regrid?

SPEC-convert.md rev V requires an archive convert to be bit-identical to
the raw convert. Parity needs the same source values, the same axes and
the same interpolation. The axes were half a pixel apart until 5e34449.

This checks the remaining precondition: the values.

`geo_raster_file` applies `fill_value` AND `valid_range` to a measurement
(`_apply_fill`, readers/geo_raster_file.py:1205). presets/convert/
nsmc_2017.json sets `fill_value: -9999.0` and `valid_range: [0.0, 0.7]`.

`ArchiveReader._normalise` maps only the *array's declared* fill sentinel,
which for NSMC is NaN -- so it is a documented no-op, and it never applies
a valid range at all.

If that is true, the two paths cannot be bit-identical: the raw path turns
every out-of-range value into NaN and the archive keeps it. This measures
how large that difference is on a real slice, rather than asserting it.
"""

from __future__ import annotations

import sys

import numpy as np
import zarr

SLICE = r"F:\DATA\archive\nsmc\nsmc_2018.zarr"
VAR = "soil_moisture"
LO, HI = 0.0, 0.7  # valid_range from presets/convert/nsmc_2017.json
FILL = -9999.0  # fill_value from the same preset


def main() -> int:
    g = zarr.open_group(SLICE, mode="r")
    arr = g[VAR]
    print(f"slice      : {SLICE}")
    print(f"array      : {VAR}  shape={arr.shape} dtype={arr.dtype}")
    print(f"declared fill_value : {arr.fill_value!r}")

    # A few days, not the year -- this is about how common the disagreement
    # is, and one year of 6.48 M pixels is 2.4 G values to count.
    days = np.array([0, 100, 200, 300])
    block = np.asarray(arr[days, :, :], dtype=np.float64)  # (4, 1800, 3600)
    total = block.size
    print(f"\nsampled days {days.tolist()} -> {total:,} values\n")

    finite = np.isfinite(block)
    n_finite = int(finite.sum())
    print(f"finite                : {n_finite:,} ({100 * n_finite / total:.3f}%)")
    print(f"NaN                   : {total - n_finite:,}")

    fv = block[finite]
    out_of_range = (fv < LO) | (fv > HI)
    n_oor = int(out_of_range.sum())
    print(
        f"\nfinite outside [{LO}, {HI}]  : {n_oor:,} "
        f"({100 * n_oor / max(n_finite, 1):.5f}% of finite)"
    )
    if n_oor:
        print(f"  min {fv.min():.6f}   max {fv.max():.6f}")
        print("  these are values the raw path would have turned into NaN")
        print("  and the archive path keeps.")
        # The values that survive a raw-path convert: fill first, then range.
        kept = fv[~out_of_range]
        print(
            f"  after valid_range the mean shifts by "
            f"{fv.mean() - kept.mean():+.6e} m3/m3 "
            f"({100 * abs(fv.mean() - kept.mean()) / abs(fv.mean()):.3f}%)"
        )
    else:
        print("  none -- the two paths would agree on values for this sample")

    n_fill = int((block == FILL).sum())
    print(f"\nvalues == fill_value ({FILL}) : {n_fill:,}")

    print("\n" + "=" * 68)
    verdict = "DISAGREE" if n_oor else "agree (on this sample)"
    print(f"archive vs raw, on values: {verdict}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
