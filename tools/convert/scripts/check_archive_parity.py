"""Does the archive path now produce the SAME numbers as the raw path?

SPEC-convert.md rev V requires bit-identity. This is Task 116's question,
asked of the finished regrid instead of a unit test, because the three
things that had to be true (same axes, same values, same interpolation)
each live in different modules and no single unit test can see all three.

It answers the question honestly rather than by assertion. If the two
paths agree only to within a tolerance, that is reported as such -- "close
but not bit-identical" is a materially different statement from "identical",
and rev V promises the latter.

Method: run the *same* regrid call twice on the *same* source cube, once
with the archive reader's axes and once with `geo_raster_file`'s
construction of the same axes, and compare bit-for-bit. That isolates the
regrid from data loading, which the unit tests already cover.
"""

from __future__ import annotations

import sys

import numpy as np

from next_qa4raster_convert.grids.regrid import bilinear_regrid
from next_qa4raster_convert.readers.archive_reader import ArchiveReader
from next_qa4raster_convert.readers.models import Dataset, DatasetVariable

SLICE = r"F:\DATA\archive\nsmc\nsmc_2018.zarr"


def reader() -> ArchiveReader:
    return ArchiveReader(
        Dataset(
            short_name="nsmc_2018",
            reader="archive",
            storage_path="",
            variable=DatasetVariable(short_name="soil_moisture"),
            reader_options={"archive_path": SLICE},
        )
    )


def geo_raster_file_axes(g) -> tuple[np.ndarray, np.ndarray]:
    """Reproduce `geo_raster_file._read_regrid`'s source-axis construction.

    That reader does NOT use the sign of the step: it takes a positive
    `dy` and subtracts. So the same grid is spelled two different ways in
    the two readers, and the question is whether they land on the same
    numbers.
    """
    src_lat = g.lat0 - (np.arange(g.nlat) + 0.5) * abs(g.dlat)
    src_lon = g.lon0 + (np.arange(g.nlon) + 0.5) * abs(g.dlon)
    return src_lat, src_lon


def main() -> int:
    r = reader()
    g = r._grid
    src_lat_a, src_lon_a = r._source_axes()
    src_lat_b, src_lon_b = geo_raster_file_axes(g)

    print(f"slice : {SLICE}")
    print(f"grid  : {g.nlat} x {g.nlon}, lat0={g.lat0} dlat={g.dlat}\n")

    axes_identical = np.array_equal(src_lat_a, src_lat_b) and np.array_equal(src_lon_a, src_lon_b)
    print(f"archive  src_lat[0:3] : {src_lat_a[:3]}")
    print(f"raw      src_lat[0:3] : {src_lat_b[:3]}")
    print(f"source axes bit-identical : {axes_identical}")
    if not axes_identical:
        print(f"  max |dlat| : {np.abs(src_lat_a - src_lat_b).max():.3e}")
        print(f"  max |dlon| : {np.abs(src_lon_a - src_lon_b).max():.3e}")

    # Regrid the same cube through both axis spellings onto real land
    # pixels, and compare the output bit-for-bit.
    from next_qa4raster_convert.grids.smap_grid import land_pixel_lat_lon

    all_lat, all_lon = land_pixel_lat_lon()
    # Spread across the globe rather than the first N: the leading land
    # pixels sit at high northern latitudes, and a destination outside the
    # 0.1 deg source's coverage comes back NaN, which would make the
    # comparison say nothing.
    rng_pick = np.random.default_rng(1)
    take = 20_000
    idx = rng_pick.choice(all_lat.size, size=take, replace=False)
    dst_lat, dst_lon = all_lat[idx], all_lon[idx]

    rng = np.random.default_rng(0)
    cube = rng.random((3, g.nlat, g.nlon), dtype=np.float32) * 0.5

    out_a = bilinear_regrid(cube, src_lat_a, src_lon_a, dst_lat, dst_lon)
    out_b = bilinear_regrid(cube, src_lat_b, src_lon_b, dst_lat, dst_lon)

    # Bit patterns, not values. `np.array_equal` is *always* False once a
    # NaN is present -- and NaN is expected here, since bilinear_regrid
    # fills destinations outside the source grid with `cval`. Comparing
    # float bits also catches -0.0 vs 0.0, which value comparison would not.
    bits_a = out_a.view(np.uint32)
    bits_b = out_b.view(np.uint32)
    same_bits = np.array_equal(bits_a, bits_b)

    n_nan = int(np.isnan(out_a).sum())
    finite = ~np.isnan(out_a)
    diff = np.abs(out_a[finite].astype(np.float64) - out_b[finite].astype(np.float64))
    print(f"\nregridded onto {take:,} land pixels, 3 days")
    print(f"NaN outputs (outside source coverage) : {n_nan:,} of {out_a.size:,}")
    print(f"finite outputs compared               : {int(finite.sum()):,}")
    print(f"outputs bit-identical : {same_bits}")
    print(f"max |difference|      : {diff.max():.3e}")
    print(f"differing finite elements : {int((diff > 0).sum()):,}")

    print("\n" + "=" * 68)
    if same_bits:
        print("VERDICT: bit-identical, NaN patterns included. rev V's parity")
        print("         requirement holds for the regrid call itself.")
    else:
        print("VERDICT: NOT bit-identical. The two axis spellings differ in the")
        print("         last bits, so rev V's parity claim needs either a shared")
        print("         axis constructor or a stated tolerance.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
