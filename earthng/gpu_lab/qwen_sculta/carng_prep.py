"""Розбирає car.bin сайту CarNG (формат toolkit/web/web_model.py) на список деталей із розмірами.

python3 carng_prep.py URL OUT.json   — працює на VDS, лише стандартна бібліотека Python.
Для кожного вузла: id, трикутники, вершини, межі в метрах і розмір у мм, матеріали, шарнір.
"""
import collections
import gzip
import json
import struct
import sys
import urllib.request

url, out = sys.argv[1], sys.argv[2]
req = urllib.request.Request(url, headers={"User-Agent": "earthng-gpu-lab"})
data = urllib.request.urlopen(req, timeout=120).read()
if data[:2] == b"\x1f\x8b":
    data = gzip.decompress(data)
size = struct.unpack_from("<I", data, 0)[0]
head = json.loads(data[4:4 + size].decode("utf-8"))
blob = memoryview(data)[4 + size:]


def columns(at, length, count):
    total = length // 2
    lo = blob[at:at + total]
    hi = blob[at + total:at + 2 * total]
    res = [0] * total
    last = 0
    for i in range(total):
        if i % count == 0:
            last = 0
        z = lo[i] | (hi[i] << 8)
        last = (last + ((z >> 1) ^ -(z & 1))) & 65535
        res[i] = last
    return res


parts = []
for node in head["nodes"]:
    mn = [1e9] * 3
    mx = [-1e9] * 3
    tris = verts = 0
    mats = collections.Counter()
    for g in node.get("g", []):
        n = g["n"]
        p = columns(g["p"][0], g["p"][1], n)
        for k in range(3):
            col = p[k * n:(k + 1) * n]
            if not col:
                continue
            mn[k] = min(mn[k], g["lo"][k] + min(col) * g["k"])
            mx[k] = max(mx[k], g["lo"][k] + max(col) * g["k"])
        tris += g["t"]
        verts += n
        mats[g.get("m", "")] += g["t"]
    if verts == 0:
        continue
    parts.append({
        "id": node["id"], "tris": tris, "verts": verts,
        "min_m": [round(v, 4) for v in mn], "max_m": [round(v, 4) for v in mx],
        "size_mm": [round((mx[k] - mn[k]) * 1000, 1) for k in range(3)],
        "materials": [m for m, _ in mats.most_common(4)],
        "hinge": node.get("hinge"), "use": node.get("use"),
    })

meta = {"vehicle": head.get("vehicle"), "name": head.get("name"), "triangles": head.get("triangles"),
        "wheels": head.get("wheels"), "parts": len(parts)}
with open(out, "w", encoding="utf-8") as f:
    json.dump({"meta": meta, "parts": parts}, f, ensure_ascii=False, indent=1)
print(json.dumps(meta, ensure_ascii=False))
for p in sorted(parts, key=lambda q: -q["tris"]):
    s = p["size_mm"]
    print(f'{p["id"][:48]:48s} tris={p["tris"]:7d} size={s[0]:7.0f}x{s[1]:7.0f}x{s[2]:7.0f} mm  {",".join(p["materials"][:2])[:40]}')
