"""Task 131: is a rebuild byte-identical?

Rebuilds 2017-Q1 to a second path and compares the two stores.

**Byte-identity has to be defined carefully, or this test is theatre.**
`.q4r/source.json` carries `converted_at`, a wall-clock timestamp, so
two runs can never be byte-identical in that field — demanding it
would mean deleting a field the spec requires. What must be identical
is everything that describes the *data*: every array's raw chunk
bytes, the shape/dtype/compression metadata, and the sidecars once
`converted_at` is normalised away.

Comparing decompressed arrays would be weaker and would hide a
compressor or chunk-layout change; this hashes the stored chunk files
as they sit on disk.
"""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

import zarr

OUT = Path(r"D:\1_Sources\next_qa4raster\tasks\_task131_stores")
A = OUT / "smap_qa_2017q1.zarr"
B = OUT / "smap_qa_2017q1_rebuild.zarr"
CFG = OUT / "q1.json"
PRESET = Path(r"..\..\presets\convert\smap\smap_spl3smpe_2017.json")

#: Fields that legitimately differ between two runs of the same input.
VOLATILE = {"converted_at"}


def build_rebuild() -> bool:
    if B.exists():
        print(f"  reusing existing rebuild: {B.name}")
        return True
    if not A.exists():
        print(f"  original store missing: {A}")
        return False
    blob = json.loads(PRESET.read_text(encoding="utf-8"))
    blob.pop("_doc", None)
    blob["time_range"] = ["2017-01-01", "2017-03-31"]
    blob["output"] = str(B)
    blob["idempotency"] = "off"
    cfg = OUT / "q1_rebuild.json"
    cfg.write_text(json.dumps(blob, indent=2), encoding="utf-8")
    proc = subprocess.run(
        [
            sys.executable, "-c",
            "import sys;from next_qa4raster_convert.config import load_config\n"
            "from next_qa4raster_convert.converter import convert\n"
            "d=convert(load_config(sys.argv[1]),dense=False)\n"
            "print('T',d.n_timesteps)\n",
            str(cfg),
        ],
        cwd=str(Path(__file__).resolve().parents[1] / "tools" / "convert"),
        capture_output=True, text=True,
    )
    if proc.returncode:
        print(proc.stderr[-600:])
        return False
    print(f"  rebuilt in place: {B.name}")
    return True


def chunk_hashes(store: Path) -> dict[str, str]:
    """Hash every stored chunk file, keyed by its path inside the store."""
    out = {}
    for f in sorted(store.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(store).as_posix()
        if rel.startswith(".q4r/"):
            continue  # sidecars compared separately
        out[rel] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out


def array_meta(store: Path) -> dict:
    root = zarr.open_group(store, mode="r")
    try:
        meta = {}
        for k in sorted(root.array_keys()):
            a = root[k]
            # `compressor` / `filters` / `order` raise TypeError on zarr
            # v3 arrays. The v3 codec pipeline lives in the store's
            # `zarr.json`, which `chunk_hashes` already compares as an
            # ordinary file — so the chunk comparison covers it.
            meta[k] = {
                "shape": list(a.shape),
                "dtype": str(a.dtype),
                "chunks": list(a.chunks) if a.chunks else None,
            }
        meta["__attrs__"] = {k: str(v) for k, v in sorted(dict(root.attrs).items())}
        return meta
    finally:
        root.store.close()


def sidecars(store: Path) -> dict:
    q4r = store / ".q4r"
    out = {}
    for f in sorted(q4r.glob("*.json")):
        doc = json.loads(f.read_text(encoding="utf-8"))
        for k in VOLATILE:
            doc.pop(k, None)
        out[f.name] = doc
    return out


def main() -> int:
    if not A.exists():
        print(f"  original store missing: {A}")
        return 2
    if not build_rebuild():
        return 2

    print("\n-- stored chunk bytes --")
    ha, hb = chunk_hashes(A), chunk_hashes(B)
    only_a = sorted(set(ha) - set(hb))
    only_b = sorted(set(hb) - set(ha))
    differ = sorted(k for k in set(ha) & set(hb) if ha[k] != hb[k])
    print(f"  chunk files: {len(ha)} vs {len(hb)}")
    for label, keys in (("only in original", only_a), ("only in rebuild", only_b),
                        ("differing", differ)):
        print(f"  {label}: {len(keys)}")
        for k in keys[:6]:
            print(f"    {k}")

    print("\n-- array metadata (shape/dtype/chunks/compressor) --")
    ma, mb = array_meta(A), array_meta(B)
    meta_bad = [k for k in set(ma) | set(mb) if ma.get(k) != mb.get(k)]
    print(f"  arrays: {len(ma)}  differing: {len(meta_bad)}")
    for k in sorted(meta_bad)[:6]:
        print(f"    {k}: {ma.get(k)} != {mb.get(k)}")

    print("\n-- sidecars, minus converted_at --")
    sa, sb = sidecars(A), sidecars(B)
    print(f"  sidecars: {sorted(set(sa) | set(sb))}")
    side_bad = [k for k in set(sa) | set(sb) if sa.get(k) != sb.get(k)]
    for k in sorted(side_bad):
        print(f"    DIFFERS: {k}")
    if not side_bad:
        print("    all sidecars identical")

    ok = not (only_a or only_b or differ or meta_bad or side_bad)
    print("\n" + ("BIT-REPRODUCIBLE" if ok else "NOT BIT-REPRODUCIBLE"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
