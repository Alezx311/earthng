"""Один рядок JSON на деталь: час, виклики, файли, розміри GLB проти оригіналу."""
import json
import pathlib
import struct
import sys

pid, root, ref_file, code, secs = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
ref = json.load(open(ref_file))
row = {"id": pid, "exit": code, "seconds": secs, "ref_mm": ref["size_mm"]}
rep = root / "report.json"
if rep.exists():
    r = json.loads(rep.read_text())
    row["tool_calls"] = r.get("tool_calls")
row["files"] = sorted(p.name for p in root.glob(f"{pid}.*"))
glb = root / f"{pid}.glb"
if glb.exists():
    b = glb.read_bytes()
    n = struct.unpack_from("<I", b, 12)[0]
    gltf = json.loads(b[20:20 + n])
    lo, hi = [1e18] * 3, [-1e18] * 3
    for m in gltf.get("meshes", []):
        for prim in m.get("primitives", []):
            acc = gltf["accessors"][prim["attributes"]["POSITION"]]
            for k in range(3):
                lo[k] = min(lo[k], acc["min"][k])
                hi[k] = max(hi[k], acc["max"][k])
    size = [hi[k] - lo[k] for k in range(3)]
    # glTF is Y-up in metres: report it back as X, Z-up Y, Z in mm
    row["glb_mm_xyz"] = [round(size[0] * 1000, 1), round(size[2] * 1000, 1), round(size[1] * 1000, 1)]
print(json.dumps(row))
