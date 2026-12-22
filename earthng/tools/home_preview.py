"""A picture of the houses homes.lua builds, outside the game.

  python earthng/tools/home_preview.py --country ukraine --out out/homes/ukraine.png [--n 6] [--detail 75]
  python earthng/tools/home_preview.py --all --out out/homes            # a sheet a country

A row of houses on flat ground, built by generator.lua in the tests' runtime and drawn by a small
z-buffer of its own: every triangle in a flat colour of its material (fast_style.KINDS, the paint
atlas by its cell), lit from the south-west. A single-sided material is not drawn from behind,
as in the game, so a face wound the wrong way is a hole here too; --both draws backs in magenta.
It shows where the parts stand and what shape they are, not the textures: the look is the game's
to show (dev.py shot, test_world.py).
"""
import argparse
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
sys.path.insert(1, str(Path(__file__).resolve().parents[1] / 'tests'))  # test_homes' scene
import fast_art  # noqa: E402
import fast_style  # noqa: E402
import test_homes  # noqa: E402

COUNTRIES = ('ukraine', 'us', 'great-britain', 'germany', 'japan', 'spain', 'australia', 'india', 'sweden', 'egypt',
             'brazil', 'china', 'indonesia', 'kenya', 'switzerland', 'france', 'kazakhstan')
SKY, GROUND = (176, 204, 228), (112, 140, 84)
PICTURES = {16: (36, 48, 84), 17: (86, 112, 138), 18: (182, 186, 188), 19: (36, 36, 38), 20: (46, 96, 170),
            21: (214, 212, 204), 22: (96, 66, 44), 23: (58, 102, 70), 24: (62, 104, 152), 25: (150, 152, 152),
            26: (150, 176, 190), 27: (178, 96, 64), 28: (128, 72, 44), 29: (150, 132, 100), 30: (84, 52, 38), 31: (56, 60, 66)}


def paint(material, uv):
    name = material.removeprefix('e2rf_')
    if name == 'home_trim':
        cell = min(7, int(uv[0] * 8)) + 8 * min(3, int(uv[1] * 4))
        return fast_art.HOME_PAINTS[cell] if cell < 16 else PICTURES[cell]
    if name == 'home_deco':
        return (88, 118, 96)
    if name.startswith(('house_cells', 'kit_cells', 'win_')):
        return (92, 112, 134)
    if name.startswith('door'):
        return (104, 78, 56)
    kind = fast_style.KINDS.get(name)
    if kind and max(kind[1][:3]) - min(kind[1][:3]) > .02 or kind and name.startswith(('hw_', 'roof', 'plinth', 'gable', 'chimney', 'parapet')):
        return tuple(int(255 * c) for c in kind[1][:3])
    if name.startswith('roof'):
        return (128, 84, 70)
    if name.startswith('hw_') or name.startswith('clad'):
        return (206, 192, 168)
    if 'ground' in name or 'grass' in name or 'meadow' in name or 'land' in name or 'verge' in name:
        return GROUND
    if 'road' in name or 'asphalt' in name:
        return (86, 86, 90)
    return (150, 150, 150)


def two_sided(material):
    name = material.removeprefix('e2rf_')
    return fast_style.EXTRA.get(name, {}).get('doubleSided', False) or name.startswith('roof')


def triangles(h, manifest):
    out = []
    for item, mesh in h.meshes(manifest):
        if mesh.material.startswith('e2rf_col_'):
            continue
        ox, oy, oz = item.pos[1], item.pos[2], item.pos[3]
        verts = [(v.x + ox, v.y + oy, v.z + oz) for v in mesh.verts.values()]
        uvs = [(t.u, t.v) for t in mesh.uvs.values()] if mesh.uvs else []
        faces = list(mesh.faces.values())
        for k in range(0, len(faces) - 2, 3):
            f = faces[k:k + 3]
            uv = uvs[f[0].u] if uvs else (0, 0)
            uv2 = uvs[f[1].u] if uvs else (0, 0)
            uv3 = uvs[f[2].u] if uvs else (0, 0)
            out.append((mesh.material, [verts[f[0].v], verts[f[1].v], verts[f[2].v]],
                        ((uv[0] + uv2[0] + uv3[0]) / 3, (uv[1] + uv2[1] + uv3[1]) / 3)))
    return out


def render(tris, eye, target, size=(1280, 720), fov=48, both=False):
    w, h = size
    eye, target = np.array(eye, float), np.array(target, float)
    fwd = target - eye
    fwd /= np.linalg.norm(fwd)
    right = np.cross(fwd, (0, 0, 1.0))
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    focal = (w / 2) / math.tan(math.radians(fov) / 2)
    colour = np.empty((h, w, 3), np.uint8)
    colour[:] = SKY
    depth = np.full((h, w), np.inf)
    sun = np.array((-.45, -.55, .7))
    sun /= np.linalg.norm(sun)
    for material, pts, uv in tris:
        p = np.array(pts, float)
        n = np.cross(p[1] - p[0], p[2] - p[0])
        length = np.linalg.norm(n)
        if length < 1e-9:
            continue
        n = -n / length       # (the scene's triangles are wound clockwise from their front)
        facing = np.dot(n, eye - p[0]) > 0
        rgb = paint(material, uv)
        if not facing:
            if two_sided(material):
                n = -n
            elif both:
                rgb = (255, 0, 255)
                n = -n
            else:
                continue
        rel = p - eye
        z = rel @ fwd
        if z.min() < .3:
            continue
        sx = w / 2 + (rel @ right) / z * focal
        sy = h / 2 - (rel @ up) / z * focal
        x0, x1 = int(max(0, math.floor(sx.min()))), int(min(w - 1, math.ceil(sx.max())))
        y0, y1 = int(max(0, math.floor(sy.min()))), int(min(h - 1, math.ceil(sy.max())))
        if x1 < x0 or y1 < y0:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + .5, np.arange(y0, y1 + 1) + .5)
        d = (sy[1] - sy[2]) * (sx[0] - sx[2]) + (sx[2] - sx[1]) * (sy[0] - sy[2])
        if abs(d) < 1e-9:
            continue
        a = ((sy[1] - sy[2]) * (gx - sx[2]) + (sx[2] - sx[1]) * (gy - sy[2])) / d
        b = ((sy[2] - sy[0]) * (gx - sx[2]) + (sx[0] - sx[2]) * (gy - sy[2])) / d
        c = 1 - a - b
        inside = (a >= -1e-4) & (b >= -1e-4) & (c >= -1e-4)
        if not inside.any():
            continue
        zz = 1 / (a / z[0] + b / z[1] + c / z[2])
        block = depth[y0:y1 + 1, x0:x1 + 1]
        win = inside & (zz < block)
        if not win.any():
            continue
        block[win] = zz[win]
        light = .5 + .5 * max(0, float(n @ sun)) + (.08 if n[2] > .5 else 0)
        colour[y0:y1 + 1, x0:x1 + 1][win] = [min(255, int(v * light)) for v in rgb]
    return Image.fromarray(colour)


def houses(n, depth_of=lambda k: 8 + (k * 37 % 5), length_of=lambda k: 9 + (k * 53 % 6)):
    """n houses along a street (the road runs along y = 60), 22 m apart, a few of them an L."""
    out = []
    for k in range(n):
        x, y, length, depth = 30 + k * 22, 72, length_of(k), depth_of(k)
        ring = [[x, y, 20], [x + length, y, 20], [x + length, y + depth, 20], [x, y + depth, 20]]
        tags = {'building': 'house', 'building:levels': '2' if k % 4 == 3 else '1'}
        out.append({'id': f'p{k}', 'tags': tags, 'rings': [ring]})
    return out


def sheet(country, n=6, detail=75, both=False, homes=True, size=(1100, 520), seed=0):
    t = test_homes.HomeTests
    if not hasattr(t, 'h'):
        t.setUpClass()
    x = t('test_a_village_gains_its_parts')
    report = x.lua.table()
    blds = houses(n)
    for k, b in enumerate(blds):
        b['id'] = f'p{seed}_{k}'
    manifest = x.build(blds, country=country, detail=detail, homes=homes, homeReport=report)
    tris = triangles(x.h, manifest)
    span = 22 * n
    # the ground and the road, which the decor layer does not hold
    for gx in range(-40, 30 + 22 * n + 60, 6):
        for gy in range(20, 150, 4):
            kind = 'road' if 56 <= gy < 64 else 'ground'
            z = 19.99 if kind == 'road' else 19.97
            tris.append((kind, [(gx, gy, z), (gx + 6, gy + 4, z), (gx + 6, gy, z)], (0, 0)))
            tris.append((kind, [(gx, gy, z), (gx, gy + 4, z), (gx + 6, gy + 4, z)], (0, 0)))
    views = []
    for k in range(0, n, 2):                                                 # two houses a frame, from the street
        cx = 30 + k * 22 + 16
        views.append(((cx - 9, 44, 24.5), (cx, 76, 22.2)))
    for k in range(0, n, 3):                                                 # three a frame, from the yards
        cx = 30 + k * 22 + 27
        views.append(((cx + 10, 112, 27), (cx, 76, 21.5)))
    images = [render(tris, eye, target, size, both=both) for eye, target in views]
    out = Image.new('RGB', (size[0], size[1] * len(images)))
    for k, im in enumerate(images):
        out.paste(im, (0, k * size[1]))
    d = ImageDraw.Draw(out)
    parts = ', '.join(f'{k} {v}' for k, v in sorted(dict(report.parts or {}).items()))
    d.text((8, 6), f'{country}  detail {detail}  {len(tris)} tris  |  {parts}', fill=(0, 0, 0))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--country', default='ukraine')
    p.add_argument('--all', action='store_true')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--n', type=int, default=6)
    p.add_argument('--detail', type=int, default=75)
    p.add_argument('--seed', type=int, default=0)
    p.add_argument('--both', action='store_true', help='draw the backs of single-sided faces in magenta')
    p.add_argument('--plain', action='store_true', help='without homes.lua: the houses as they were')
    a = p.parse_args()
    if a.all:
        a.out.mkdir(parents=True, exist_ok=True)
        for country in COUNTRIES:
            sheet(country, a.n, a.detail, a.both, not a.plain, seed=a.seed).save(a.out / f'{country}.png')
            print(a.out / f'{country}.png')
    else:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        sheet(a.country, a.n, a.detail, a.both, not a.plain, seed=a.seed).save(a.out)
        print(a.out)


if __name__ == '__main__':
    main()
