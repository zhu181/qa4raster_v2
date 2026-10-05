"""What format is the archive actually in?

The raw `.img` source that every `presets/convert/{nsmc,fy3*}` config
points at no longer exists on `F:`. If the archive holds the only
surviving copy, its layout decides whether the directive-converted
stores can be regenerated at all.
"""

import zarr

PATHS = [
    r"F:\DATA\archive\nsmc\nsmc_2010.zarr",
    r"F:\DATA\archive\nsmc\nsmc_2024.zarr",
    r"F:\DATA\archive\fy3b\fy3b_mwri_2011.zarr",
]

for p in PATHS:
    name = p.split("\\")[-1]
    try:
        g = zarr.open_group(p, mode="r")
    except Exception as exc:  # noqa: BLE001 - review script
        print(f"{name}: cannot open: {type(exc).__name__}: {str(exc)[:80]}")
        continue
    try:
        print(f"{name}")
        for k in sorted(g.array_keys()):
            a = g[k]
            print(f"   {k:20s} {str(a.shape):20s} {a.dtype}")
        print(f"   attrs: {dict(g.attrs)}")
    finally:
        g.store.close()
    print()
