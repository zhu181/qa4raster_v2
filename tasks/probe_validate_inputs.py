"""What the three validation inputs actually contain."""

import zarr

PATHS = [
    r"F:\DATA\zarr\nsmc_2017_w01.zarr",
    r"F:\DATA\zarr\fy3c_mwri_2017_w01.zarr",
    r"F:\DATA\zarr\smap_spl3smpe_2017_w01.zarr",
]

for p in PATHS:
    name = p.split("\\")[-1]
    r = zarr.open_group(p, mode="r")
    try:
        print(name)
        for k in sorted(r.array_keys()):
            a = r[k]
            if a.ndim == 2:
                print(f"   {k:18s} {str(a.shape):18s} {a.dtype}")
        role = r.attrs.get("q4r_role")
        print(f"   q4r_role = {role}")
    finally:
        r.store.close()
    print()
