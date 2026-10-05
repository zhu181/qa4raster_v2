"""Get the real traceback for the 2020-Q1 failure.

The wrapped message said "failed to write sparse dataset zarr", which is
the blanket handler in writer.py and says nothing about the cause. The
detail inside it was an HDF5 error, so the failure is somewhere in the
write/provenance phase, not the read. This prints the cause chain and
the innermost frames rather than guessing.
"""

import json
import traceback
from pathlib import Path

from next_qa4raster_convert.config import load_config
from next_qa4raster_convert.converter import convert

OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_diag")
OUT.mkdir(parents=True, exist_ok=True)

blob = json.loads(
    Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json").read_text(encoding="utf-8")
)
blob.pop("_doc", None)
blob["time_range"] = ["2020-01-01", "2020-01-11"]
blob["output"] = str(OUT / "tr.zarr")
blob["idempotency"] = "off"
cfg = OUT / "tr.json"
cfg.write_text(json.dumps(blob, indent=2), encoding="utf-8")

try:
    convert(load_config(cfg), dense=False)
    print("  no failure")
except Exception as exc:  # noqa: BLE001 - diagnostic
    node = exc
    while node is not None:
        print(f"  >> {type(node).__name__}: {str(node)[:220]}")
        node = node.__cause__
    print("  --- innermost frames ---")
    frames = traceback.format_exc()
    for line in frames:
        if True:
            print("   ", line.strip()[:160])
