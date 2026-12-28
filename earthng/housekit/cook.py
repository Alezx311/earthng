"""Cooks the houses for the planet: Blender's meshes (blend.py --export) into the game's shapes.

  python earthng/housekit/cook.py [--out out/housekit]

Writes into <data>/housekit/<VERSION> (data/ is not in git; build_mod.py takes the folder into the
planet as levels/e2r_world/art/houses, and a planet built without it has the drawn houses only):

  <name>.cdae            a house, its three levels of detail in one shape
  <name>_v2.cdae         the same in its second look (looks.py): other paint over the same mesh
  hk_open.color.dds ...  the two sheets of the kit
  houses.materials.json  the materials; walls, roofs and paving point at the planet's own maps

and the catalogue the generator picks from into the repository: e2r/housekit_lib.lua
"""
import argparse
import json
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import cdae  # noqa: E402
import fast_art  # noqa: E402
import fast_dds  # noqa: E402
import fast_tone  # noqa: E402

ROOT = HERE.parents[1]
OUT = ROOT / 'out' / 'housekit'
DATA = ROOT / 'data' / 'housekit'
LIB = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r' / 'housekit_lib.lua'
VERSION = '1'                         # change whenever a cooked file changes
FOLDER = 'art/houses'
PREFIX = 'e2r_hk_'
# Pixels a level is drawn down to. A house is a sphere of some 9 m: at 1080 lines and 60 degrees
# 170 px is 50 m off, 40 px 210 m, 5 px the far end of the near tiles.
SIZES = (170., 40., 4.)


def tangents(P, N, T):
    """(tangent, hand) a corner off the map's own direction (cdae.lua tangents)."""
    p, t = P.reshape(-1, 3, 3), T.reshape(-1, 3, 2)
    e1, e2 = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    d1, d2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.where(np.abs(det) > 1e-12, 1 / np.where(np.abs(det) > 1e-12, det, 1), 0)[:, None]
    along = np.repeat((d2[:, 1:] * e1 - d1[:, 1:] * e2) * r, 3, axis=0)
    down = np.repeat((d1[:, :1] * e2 - d2[:, :1] * e1) * r, 3, axis=0)
    along = along - N * (along * N).sum(1, keepdims=True)
    size = np.linalg.norm(along, axis=1, keepdims=True)
    other = np.cross(N, np.where(np.abs(N[:, :1]) < .9, [[1., 0, 0]], [[0, 1., 0]]))
    along = np.where(size > 1e-6, along / np.maximum(size, 1e-6), other / np.maximum(np.linalg.norm(other, axis=1, keepdims=True), 1e-6))
    hand = np.where((np.cross(N, along) * down).sum(1) < 0, -1., 1.)
    return np.concatenate([along, hand[:, None]], 1).astype(np.float32)


def level(data, k, words, upright, stretch):
    """One level of a house as cdae.write takes it; `stretch`: by word, its map's repeats to the
    ones the mesh was made with."""
    P, N, T, C, M = (data[f'{c}{k}'] for c in 'pntcm')
    corner = np.repeat(M, 3)
    T = (T * stretch[corner][:, None]).astype(np.float32)
    flip = ~np.isin(corner, upright)                 # (a wall's map lies upside down: its v runs up)
    T[flip, 1] = 1 - T[flip, 1]
    G = tangents(P, N, T)
    shade = np.clip(np.rint(C * 255), 0, 255).astype(np.uint8)
    key = np.concatenate([np.rint(P * 2000), np.rint(N * 500), np.rint(T * 4000), np.rint(G * 100), shade[:, None], corner[:, None]], 1).astype(np.int64)
    _, first, index = np.unique(key, axis=0, return_index=True, return_inverse=True)
    index = index.reshape(-1, 3)[:, [0, 2, 1]]       # clockwise from the front: the side the game draws
    colors = np.stack([shade[first]] * 3 + [np.full(len(first), 255, np.uint8)], 1)
    parts = [(PREFIX + words[m].replace(':', '_'), index[M == m].ravel().tolist()) for m in np.unique(M)]
    return {'name': 'house', 'positions': P[first].ravel().tolist(), 'normals': N[first].ravel().tolist(), 'uvs': T[first].ravel().tolist(),
            'tangents': G[first].ravel().tolist(), 'colors': colors.tobytes(), 'parts': parts}


def body(data, words):
    """What a car meets of a house: (the walls' box x0, y0, x1, y1; the eaves' height; the roof's
    crown x0, y0, x1, y1 and its height). A porch, a terrace and a chimney are not in it."""
    p, m = data['p0'].reshape(-1, 3, 3), data['m0']
    wall = np.isin(m, [i for i, w in enumerate(words) if w.startswith('w:')])
    t = p[wall & (p[:, :, 2].min(1) < 1.4) & (p[:, :, 2].max(1) > 2.0)].reshape(-1, 3)
    x0, y0, x1, y1 = t[:, 0].min(), t[:, 1].min(), t[:, 0].max(), t[:, 1].max()
    q = p[np.isin(m, [i for i, w in enumerate(words) if w[:2] in ('w:', 'r:')])]
    # the height of the house over a net of points, by the triangles over each
    gx, gy = np.meshgrid(np.linspace(x0 + .15, x1 - .15, 26), np.linspace(y0 + .15, y1 - .15, 26), indexing='ij')
    top = np.zeros(gx.shape)
    for a, b, c in q:
        d = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
        if abs(d) < 1e-6:
            continue
        u = ((gx - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (gy - a[1])) / d
        v = ((b[0] - a[0]) * (gy - a[1]) - (gx - a[0]) * (b[1] - a[1])) / d
        z = np.where((u >= -.001) & (v >= -.001) & (u + v <= 1.001), a[2] + u * (b[2] - a[2]) + v * (c[2] - a[2]), 0)
        top = np.maximum(top, z)
    rim = np.concatenate([top[0], top[-1], top[:, 0], top[:, -1]])
    eaves, high = float(np.quantile(rim, .3)), float(np.quantile(top, .99))
    crown = top > high - max(.25, .1 * (high - eaves))
    box = [gx[crown].min(), gy[crown].min(), gx[crown].max(), gy[crown].max()]
    return [round(float(v), 2) for v in (x0, y0, x1, y1, max(2.2, eaves), *box, max(2.3, high))]


def cook(job):
    path, out, change, metres = job
    data = np.load(path)
    words = [str(w) for w in data['words']]
    upright = [i for i, w in enumerate(words) if w.startswith('w:')]
    size, worn = 0, []
    for end, new in (('', {}), ('_v2', change)):
        if end and not new:
            continue
        look = [new.get(w, w) for w in words]
        stretch = np.array([metres[a] / metres[b] if a != b else 1. for a, b in zip(words, look)])
        levels = [level(data, k, look, upright, stretch) for k in range(3)]
        size += len(cdae.write(out / f'{path.stem}{end}.cdae', [levels[0]], SIZES[0], lower=[(SIZES[1], [levels[1]]), (SIZES[2], [levels[2]])]))
        worn += look
    top = float(data['p0'][:, 2].max())
    low = data['p0'][(data['p0'][:, 2] > -.1) & (data['p0'][:, 2] < 1.6)]
    out_ = [round(float(v), 2) for v in (*low[:, :2].min(0), *low[:, :2].max(0))]
    return path.stem, {'h': round(top, 2), 'body': body(data, words), 'out': out_, 'bytes': size, 'words': worn, 'looks': 2 if change else None, 'anchors': json.loads(str(data['anchors'])),
                       'triangles': [len(data[f'm{k}']) for k in range(3)], 'vertices': len(levels[0]['positions']) // 3}


def materials(words, cells):
    """The game's materials of the words, over the planet's maps and the kit's two sheets."""
    root = f'/levels/e2r_world/{FOLDER}/'
    shared = f'/e2r_stream/fast-art/{fast_art.VERSION}/real/'
    out = {}
    for word in sorted(words):
        name = PREFIX + word.replace(':', '_')
        stage = {'vertColor': True}
        if word == 'guard':                         # smoked glass: a solid sheet, dark, or it reads as a painted board
            stage.update(baseColorFactor=[.30, .36, .38, 1], roughnessFactor=.12, metallicFactor=0)
        elif word == 'open':
            stage.update(baseColorMap=root + 'hk_open.color.dds', roughnessMap=root + 'hk_open_r.data.dds', roughnessFactor=1, metallicFactor=0)
        elif word == 'trim':
            stage.update(baseColorMap=root + 'hk_trim.color.dds', roughnessMap=root + 'hk_trim_r.data.dds', roughnessFactor=1,
                         metallicMap=root + 'hk_trim_m.data.dds', metallicFactor=1)
        else:
            row = cells['kinds'][word]
            stage.update(baseColorMap=shared + row['texture'] + '.color.dds', normalMap=shared + row['texture'] + '.normal.dds', roughnessFactor=row['rough'],
                         metallicFactor=row['metal'], baseColorFactor=[round(min(1.6, float(fast_tone._enc(g))), 3) for g in row['gain']] + [1])
        out[name] = {'name': name, 'mapTo': name, 'class': 'Material', 'version': 1.5, 'Stages': [stage, {}, {}, {}],
                     'groundType': 'CONCRETE', 'annotation': 'BUILDINGS'}
    return out


def lua(regions):
    """The catalogue as the generator reads it (housekit.lua): in the repository, so the tests and
    the tile workers have it without the planet."""
    def word(v):
        if isinstance(v, bool):
            return 'true' if v else 'false'
        if isinstance(v, str):
            return "'" + v + "'"
        if isinstance(v, list):
            return '{' + ', '.join(word(x) for x in v) + '}'
        return f'{v:g}'
    out = ['-- Made by earthng/housekit/cook.py: do not edit. The houses of the kit by region.',
           '-- n name, l and w metres along and across (its street is at -y), h height, f floors, flat its roof,',
           '-- b what a car meets: the walls\' x0, y0, x1, y1, the eaves\' height, the roof\'s crown x0, y0, x1, y1, z,',
           '-- o all it has on the ground, its porch, terrace and drive too: x0, y0, x1, y1,',
           '-- car where one stands on its drive: x, y, yaw, v how many looks it has (n_v2 is the second)', f"return {{version = '{VERSION}', dir = '/levels/e2r_world/{FOLDER}/', regions = {{"]
    for region, rows in regions.items():
        out.append(f'  {region} = {{')
        out += ['    {' + ', '.join(f'{k} = {word(v)}' for k, v in row.items()) + '},' for row in rows]
        out.append('  },')
    return '\n'.join(out + ['}}', ''])


def main():
    from housekit import looks, prep, styles
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--out', type=Path, default=OUT)
    args = p.parse_args()
    target = DATA / VERSION
    if target.exists():
        shutil.rmtree(target)                        # (this module's own output)
    target.mkdir(parents=True)
    cells = json.loads((args.out / 'art' / 'cells.json').read_text(encoding='utf8'))
    rows = {r[0]: r for r in styles.models()}
    files = [f for f in sorted((args.out / 'mesh').glob('*.npz')) if f.stem in rows]
    missing = sorted(set(rows) - {f.stem for f in files})
    if missing:
        print(f'{len(missing)} houses are not exported: {" ".join(missing[:8])}')
    second = looks.second(list(rows.values()))
    for word in {w for change in second.values() for w in change.values()} - set(cells['kinds']):
        cells['kinds'][word] = prep.material(word)
    metres = {w: row['metres'] for w, row in cells['kinds'].items()}
    with ProcessPoolExecutor(6) as pool:
        cooked = dict(pool.map(cook, [(f, target, second.get(f.stem, {}), metres) for f in files], chunksize=8))
    for sheet in ('hk_open.color', 'hk_open_r.data', 'hk_trim.color', 'hk_trim_r.data', 'hk_trim_m.data'):
        fast_dds.save(Image.open(args.out / 'art' / f'{sheet}.png'), target / f'{sheet}.dds')
    mats = materials({w for c in cooked.values() for w in c['words']}, cells)
    (target / 'houses.materials.json').write_text(json.dumps(mats, indent=1), encoding='utf8')
    regions = {}
    for name, (_, plan, (L, W), style, options, seed, block) in rows.items():
        if name not in cooked:
            continue
        c = cooked[name]
        floors = options.get('floors', 2 if plan == 'cube' else 1)
        car = next((a for a in c['anchors'] if a['kind'] == 'car'), None)
        row = {'n': name[len(block) + 1:], 'l': L, 'w': W, 'h': c['h'], 'f': floors, 'flat': plan == 'cube' or None, 'b': c['body'], 'o': c['out']}
        if car:
            row['car'] = [round(car['x'], 2), round(car['y'], 2), round(car['yaw'], 3)]
        row['v'] = c['looks']
        regions.setdefault(block, []).append({k: v for k, v in row.items() if v is not None})
    LIB.write_text(lua(regions), encoding='utf8', newline='\n')
    total = sum(f.stat().st_size for f in target.iterdir())
    tri = sorted(c['triangles'][0] for c in cooked.values())
    print(f'{target}: {len(cooked)} houses, {len(second)} in two looks, {len(mats)} materials, {total / 1e6:.0f} MB; triangles near {tri[0]}..{tri[len(tri) // 2]}..{tri[-1]}')


def level_files(level_name):
    """The houses for the planet's ZIP: {path: bytes}, {} when nothing is cooked."""
    folder = DATA / VERSION
    if not (folder / 'houses.materials.json').is_file():
        return {}
    return {f'levels/{level_name}/{FOLDER}/{f.name}': f.read_bytes() for f in sorted(folder.iterdir()) if f.is_file()}


if __name__ == '__main__':
    main()
