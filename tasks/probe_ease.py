"""What are the EASE index layers actually doing?

The invariance check reports `EASE_row_index` changing by 65526 between
timesteps. Guessing at the sentinel (65535) did not match, so read the
values.
"""

import json
from pathlib import Path

import numpy as np

from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import build_reader

BASE = json.loads(
    Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json").read_text(encoding="utf-8")
)
BASE["time_range"] = ["2017-01-01", "2017-01-03"]
ro = dict(BASE["dataset"]["reader_options"])
ro["extras"] = {
    "EASE_row_index": {"path": "Soil_Moisture_Retrieval_Data_AM/EASE_row_index"},
    "surface_flag_am": {"path": "Soil_Moisture_Retrieval_Data_AM/surface_flag"},
}
BASE["dataset"]["reader_options"] = ro

p = Path(r"D:\1_Sources\next_qa4raster\tasks\_probe.json")
p.write_text(json.dumps(BASE, indent=2), encoding="utf-8")

cfg = load_config(p)
reader = build_reader(cfg)
out = reader._load_file(r"F:\DATA\smap\2017.01.01\SMAP_L3_SM_P_E_20170101_R19240_001.h5")
for name, arr in out.items():
    a = np.asarray(arr)
    print(f"\n{name}: shape={a.shape} dtype={a.dtype}")
    uniq = np.unique(a)
    print(f"  distinct={len(uniq)}  min={a.min()}  max={a.max()}")
    if len(uniq) <= 12:
        print(f"  values: {uniq.tolist()}")
    else:
        counts = np.bincount(a.astype(np.int64).ravel())
        top = np.argsort(-counts)[:6]
        print(f"  most common: {[(int(v), int(counts[v])) for v in top]}")
        print(f"  5 largest: {np.sort(uniq)[-5:].tolist()}")
        print(f"  count(65535)={int((a == 65535).sum())}  count(0)={int((a == 0).sum())}")
