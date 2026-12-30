"""Ріже кузов (вузол body) моделі сайту CarNG на поперечні перерізи для завдання «кузов одним каркасом».

python3 carng_sections.py URL OUT_DIR [N]
Переріз — опукла оболонка точок кузова в тонкому шарі навколо станції Y, у площині XZ, спрощена до ~18 точок.
Опукла оболонка закриває вікна й арки: це зовнішній силует, з якого Qwen4 робить суцільну оболонку.
"""
import gzip
import json
import pathlib
import struct
import sys
import urllib.request

url, out = sys.argv[1], pathlib.Path(sys.argv[2])
N = int(sys.argv[3]) if len(sys.argv) > 3 else 18
KEEP = int(sys.argv[4]) if len(sys.argv) > 4 else 18
req = urllib.request.Request(url, headers={"User-Agent": "earthng-gpu-lab"})
data = urllib.request.urlopen(req, timeout=120).read()
if data[:2] == b"\x1f\x8b":
    data = gzip.decompress(data)
size = struct.unpack_from("<I", data, 0)[0]
head = json.loads(data[4:4 + size].decode("utf-8"))
blob = memoryview(data)[4 + size:]


def columns(at, length, count):
    total = length // 2
    lo, hi = blob[at:at + total], blob[at + total:at + 2 * total]
    res, last = [0] * total, 0
    for i in range(total):
        if i % count == 0:
            last = 0
        z = lo[i] | (hi[i] << 8)
        last = (last + ((z >> 1) ^ -(z & 1))) & 65535
        res[i] = last
    return res


pts = []
body = next(n for n in head["nodes"] if n["id"] == "body")
for g in body.get("g", []):
    n, k, lo = g["n"], g["k"], g["lo"]
    p = columns(g["p"][0], g["p"][1], n)
    for i in range(n):
        pts.append((lo[0] + p[i] * k, lo[1] + p[n + i] * k, lo[2] + p[2 * n + i] * k))
xs, ys, zs = zip(*pts)
ymin, ymax = min(ys), max(ys)


def hull(points):
    points = sorted(set(points))
    if len(points) < 3:
        return points
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for q in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
            lower.pop()
        lower.append(q)
    for q in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
            upper.pop()
        upper.append(q)
    return lower[:-1] + upper[:-1]


def simplify(poly, keep=18):
    poly = list(poly)
    def area(a, b, c):
        return abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2
    while len(poly) > keep:
        i = min(range(len(poly)), key=lambda j: area(poly[j - 1], poly[j], poly[(j + 1) % len(poly)]))
        poly.pop(i)
    return poly


L = ymax - ymin
slab = L / (2 * N)
sections = []
for s in range(N):
    y = ymin + L * (0.02 + 0.96 * s / (N - 1))
    sl = [(round(x * 1000), round(z * 1000)) for x, yy, z in pts if abs(yy - y) <= slab]
    if len(sl) < 3:
        continue
    sections.append({"y_mm": round(y * 1000), "xz_mm": simplify(hull(sl), KEEP)})

ref = {"id": "body_shell", "size_mm": [round((max(xs) - min(xs)) * 1000, 1), round(L * 1000, 1), round((max(zs) - min(zs)) * 1000, 1)],
       "min_mm": [round(min(xs) * 1000), round(ymin * 1000), round(min(zs) * 1000)], "materials": ["golf1_paint"]}
wheels = head.get("wheels", {})
(out / "tasks").mkdir(parents=True, exist_ok=True)
lines = "\n".join(f"y={s['y_mm']}: " + " ".join(f"({x},{z})" for x, z in s["xz_mm"]) for s in sections)
task = f"""Build the outer body shell of a 1983 VW Golf MK1 hatchback as ONE watertight solid in Sculta. Units: millimetres.
It is the frame that doors, bonnet, lamps and wheels will later hang on, so the outer shape matters most.

Axes of the car: X = width (left-right), Y = length (front is negative Y), Z = up.
Bounding box of the original body: X {ref['size_mm'][0]:.0f} mm, Y {ref['size_mm'][1]:.0f} mm, Z {ref['size_mm'][2]:.0f} mm,
lowest corner at ({ref['min_mm'][0]}, {ref['min_mm'][1]}, {ref['min_mm'][2]}) mm. Keep those positions: do NOT recentre this part.

Cross-sections of the original body, measured from the model: for each station y, an outline in the XZ plane as (x, z) points in mm,
counter-clockwise. These are outer silhouettes: windows and wheel arches are filled in.
{lines}

Wheel centres (x, y, z in metres): front {wheels.get('F')}, rear {wheels.get('R')} (mirror x for the other side). Tyre diameter is about 530 mm.

Suggested way: loft through the sections (loft stacks its sections along its own Z axis, so loft over car Y and rotate the result
so that loft Z becomes car Y; check the bbox after rotating), then cut the four wheel arches with cylinders along X of radius ~300 mm
at the wheel centres. Finish with smooth(35) so the panels read as one surface. Keep it under 30000 faces.

When the eval report passes (WT=ok, one solid, size within 15 mm of the original on each axis), export with the export tool:
- body_shell.glb
- body_shell.png (4-view render)
- body_shell.sculta (the final script)
into the project root. Then answer with the final sizes from the report.
"""
(out / "tasks" / "body_shell.md").write_text(task, encoding="utf-8")
(out / "tasks" / "body_shell.json").write_text(json.dumps(ref), encoding="utf-8")
(out / "tasks" / "order.txt").write_text("body_shell\n", encoding="utf-8")
print(json.dumps(ref), len(pts), "points", len(sections), "sections")
print(task[:3000])
