"""Load the corrected SMAP preset and read a real granule through it.

Task 130's verification is "the preset loads and a window converts with
the corrected grid". This does exactly that against the real product on
F:, rather than a fixture.
"""

import numpy as np
from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import build_reader

cfg = load_config(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json")
print("config loads OK; format =", cfg.dataset.reader_options["format"])

reader = build_reader(cfg)
grid = reader._opts.grid
print(f"grid: {grid.n_cols} x {grid.n_rows}")
print("extras:", {k: v.kind for k, v in reader._opts.extras.items()})

p = r"F:\DATA\smap\2017.01.01\SMAP_L3_SM_P_E_20170101_R19240_001.h5"
out = reader._load_file(p)
print(f"read {p}")
for k, v in out.items():
    finite = int(np.isfinite(v.astype(np.float64)).sum())
    print(f"  {k:18s} {str(v.shape):14s} {v.dtype}  finite={finite}/{v.size}")
