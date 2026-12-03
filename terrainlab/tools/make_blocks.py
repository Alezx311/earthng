"""Lab terrain as engine TerrainBlocks, to be looked at and driven in the game.

Writes an unpacked mod (default: the development profile's mods/unpacked/terrainlab) with

    levels/e2r_world/art/terrains/main.materials.json   the planet's terrain layers and the lab's:
                                                        stock East Coast USA terrain materials by
                                                        path (nothing of the game is copied), each
                                                        with a flat base colour of its own
    terrainlab/<set>/<block>.ter                        heights at 1 m and the layer of every square
    terrainlab/<set>/blocks.json                        what probes/p_blocks.lua stands in the world

A set is one place three ways, side by side: `truth` (the LiDAR sample), `base` (what a pack holds
of it: 30 m read smoothly), `synth` (base + the lab's detail). The layers are painted by the
ground's own form (materials()): rock where it is steep, dirt in the thalwegs, lush grass in the
hollows, dry on the crests.

    python terrainlab/tools/make_blocks.py vermont_farm --at 640 640 [--size 1024] [--profile vermont_farm]
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
import uuid
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(ROOT / 'research' / 'terrain'))
from lab import core, synth, terrain  # noqa: E402
import ground_materials as gm  # noqa: E402

KNOWLEDGE = Path(__file__).resolve().parents[1] / 'knowledge'
PLANET = ROOT / 'out' / 'dev' / 'planet' / 'earthng_planet.zip'
UNPACKED = ROOT / 'out' / 'dev' / 'session' / 'user' / 'current' / 'mods' / 'unpacked' / 'terrainlab'
# the lab's layers in the order of a block's layer map: (name, stock East Coast material, base colour sRGB)
LAYERS = (
    ('labGrass', 'Grass', (88, 106, 54)),
    ('labGrassLush', 'Grass2', (74, 104, 48)),
    ('labGrassDry', 'dirt_grass', (132, 124, 80)),
    ('labDirt', 'Dirt', (112, 96, 74)),
    ('labRockyDirt', 'RockyDirt', (118, 106, 90)),
    ('labRock', 'ROCK', (122, 118, 112)),
    ('labMud', 'Mud', (84, 70, 54)),
    ('labForest', 'forest_floor', (82, 72, 52)),
)
INDEX = {name: k for k, (name, _, _) in enumerate(LAYERS)}
# The layers of the block that is the land itself (turf.lua M.LAYERS, earthng/turf_art.py): the stock
# East Coast material each one borrows its detail and macro maps from, and its own base colour.
# The colours are a meadow's and a wood's of the temperate zone seen from above, a step less
# saturated than the first set (the field of 1.12 read as lime): grass three ways, two wood floors,
# and the bare grounds apart from each other in hue as well as in value.
TURF = (
    ('e2rTurfNone', 'Dirt', (104, 90, 70)),
    ('e2rTurfGrass', 'Grass', (82, 96, 54)),
    ('e2rTurfLush', 'Grass2', (66, 92, 46)),
    ('e2rTurfDry', 'dirt_grass', (114, 112, 70)),
    ('e2rTurfCrop', 'dirt_grass', (148, 132, 84)),
    ('e2rTurfForest', 'forest_floor', (76, 66, 48)),
    ('e2rTurfPine', 'forest_floor', (90, 72, 50)),
    ('e2rTurfVerge', 'Grass', (92, 98, 60)),
    ('e2rTurfRock', 'ROCK', (120, 118, 114)),
    ('e2rTurfRocky', 'RockyDirt', (112, 100, 84)),
    ('e2rTurfSand', 'Dirt', (192, 174, 134)),
    ('e2rTurfMud', 'Mud', (78, 66, 52)),
    ('e2rTurfScree', 'rocks_large', (128, 124, 116)),
    ('e2rTurfWorn', 'dirt_grass', (118, 104, 74)),
)


def materials_overlay(planet: Path, out: Path) -> None:
    """The level's terrain materials with the lab's layers added."""
    with zipfile.ZipFile(planet) as z:
        ours = json.loads(z.read(f'{gm.TERRAINS}/main.materials.json'))
    with zipfile.ZipFile(gm.STOCK) as z:
        stock = {v.get('internalName'): v for v in json.loads(z.read(gm.STOCK_JSON)).values() if v.get('class') == 'TerrainMaterial'}
    files, maps = {}, set()
    for value in ours.values():
        for key, tex in value.items():
            if key.endswith('Tex') and isinstance(tex, str) and 'Base' not in key and tex.startswith('/levels/east_coast_usa'):
                maps.add(tex)
    # the block that is the land itself (turf.lua M.GROUND): the planet's own layers with the stock
    # maps (research/terrain/ground_materials.py), and the two bare slopes' layers a planet built
    # before them does not have
    # (the planet's own layers are left as the planet has them: its drawn family, earthng/turf_art.py
    # LAND, is the block's since 1.12; a planet built before it has none, and the land is not drawn)
    for name, source, colour in list(LAYERS):
        src = stock[source]
        mine = ours.get(name)
        if mine:
            m = {k: mine[k] for k in ('name', 'internalName', 'class', 'persistentId', 'groundmodelName')}
        elif name.startswith('e2rTurf'):
            # as earthng/turf_art.py names them
            m = {'name': name, 'internalName': name, 'class': 'TerrainMaterial',
                 'persistentId': str(uuid.uuid5(uuid.NAMESPACE_URL, 'earthng/turf/' + name)),
                 'groundmodelName': src.get('groundmodelName', 'ROCK')}
        else:
            pid = str(uuid.uuid5(uuid.NAMESPACE_URL, 'earthng-terrainlab/' + name))
            m = {'name': f'{name}-{pid}', 'internalName': name, 'class': 'TerrainMaterial', 'persistentId': pid,
                 'groundmodelName': src.get('groundmodelName', 'GRASS')}
        for key, value in src.items():
            if key in m or key == 'annotation' or 'Base' in key:
                continue
            m[key] = value
            if key.endswith('Tex') and isinstance(value, str):
                maps.add(value)
        base = f'{gm.TERRAINS}/lab_b_{name}.png'
        files[base] = gm.png(colour)
        m['baseColorBaseTex'], m['baseColorBaseTexSize'] = '/' + base, gm.BASE_PX
        for slot, rgb in gm.FLAT.items():
            path = f'{gm.TERRAINS}/lab_{slot}.png'
            files[path] = gm.png(rgb)
            m[f'{slot}BaseTex'], m[f'{slot}BaseTexSize'] = '/' + path, gm.BASE_PX
        ours[m['name']] = m
    sizes = sorted(set(gm.stock_sizes(maps).values()))
    side = sizes[-1][0] if sizes else 1024
    for value in ours.values():
        if value.get('class') == 'TerrainMaterialTextureSet':
            # only grow: the planet's own layers keep the sizes they were made for
            for key in ('detailTexSize', 'macroTexSize'):
                have = value.get(key) or [0, 0]
                value[key] = [max(side, have[0]), max(side, have[1])]
    files[f'{gm.TERRAINS}/main.materials.json'] = json.dumps(ours, indent=1).encode('utf8')
    for path, data in files.items():
        dst = out / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
    print(f'materials: {len(LAYERS)} lab layers, stock maps {side} px, {len(files)} files')


def materials(h: np.ndarray, square: float, forest: bool = False) -> np.ndarray:
    """The layer of every square from the ground's own form (material generator, version 0)."""
    slope = core.slope_deg(core.lowpass(h, square, 6), square)
    # where the ground stands against its surroundings: negative in a hollow, positive on a crest
    local = core.lowpass(h, square, 12) - core.lowpass(h, square, 48)
    wide = core.lowpass(h, square, 48) - core.lowpass(h, square, 200)
    # a thalweg: a narrow hollow, deeper than its banks by more than a little
    narrow = core.lowpass(h, square, 4) - core.lowpass(h, square, 16)
    ny, nx = h.shape
    ys, xs = np.mgrid[0:ny, 0:nx].astype(np.float64) * square
    patch = synth.value_noise(xs, ys, 23.0, 911) + .5 * synth.value_noise(xs, ys, 7.0, 913)
    layer = np.full(h.shape, INDEX['labForest' if forest else 'labGrass'], np.uint8)
    if not forest:
        layer[(local < -.12) | (wide < -.6)] = INDEX['labGrassLush']
        layer[(local > .15) & (patch > .8)] = INDEX['labGrassDry']
    layer[(narrow < -.10 - .004 * slope) & (slope > 3)] = INDEX['labDirt']
    layer[(slope > 24 + 6 * patch)] = INDEX['labRockyDirt']
    layer[(slope > 36 + 5 * patch)] = INDEX['labRock']
    return layer


def write_ter(path: Path, h: np.ndarray, layer: np.ndarray, floor: float, top: float) -> None:
    raw = np.clip(np.rint((h - floor) * (65535.0 / top)), 0, 65535).astype('<u2')
    names = b''.join(bytes([len(name)]) + name.encode('ascii') for name, _, _ in LAYERS)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(struct.pack('<BI', 9, h.shape[0]) + raw.tobytes() + layer.astype(np.uint8).tobytes()
                     + struct.pack('<I', len(LAYERS)) + names)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('sample')
    parser.add_argument('--at', type=int, nargs=2, default=(512, 512), help='the south-west sample of the crop')
    parser.add_argument('--size', type=int, default=1024)
    parser.add_argument('--profile')
    parser.add_argument('--seed', type=int, default=17)
    parser.add_argument('--out', type=Path, default=UNPACKED)
    parser.add_argument('--planet', type=Path, default=PLANET)
    parser.add_argument('--only-materials', action='store_true')
    args = parser.parse_args(argv)
    materials_overlay(args.planet, args.out)
    if args.only_materials:
        return 0
    truth, _, meta = core.load(args.sample)
    sq = meta['square']
    if sq != 1.0:
        raise SystemExit('the lab blocks are 1 m: resample the sample first')
    base, (n0, n1) = synth.base_of(truth, sq)
    profiles = json.loads((KNOWLEDGE / 'profiles.json').read_text(encoding='utf-8'))['profiles']
    profile = profiles[args.profile or args.sample]
    made = base + terrain.detail(base, sq, meta['origin'], profile, args.seed)
    x, y = args.at
    n = args.size
    crop = (slice(y, y + n), slice(x, x + n))
    forest = meta['materials'][0]['name'] == 'forest'
    variants = {'truth': truth[:n0, :n1][crop], 'base': base[crop], 'synth': made[crop]}
    floor = min(float(v.min()) for v in variants.values()) - 1
    top = max(float(v.max()) for v in variants.values()) - floor + 1
    folder = args.out / 'terrainlab' / args.sample
    # two places to look at, the same in every variant: where the pack lost the most, and the middle
    lost = core.lowpass(np.abs(variants['truth'] - variants['base']), sq, 40)
    rim = 160
    py, px = np.unravel_index(np.argmax(lost[rim:-rim, rim:-rim]), (n - 2 * rim, n - 2 * rim))
    places = {'a': (int(px) + rim, int(py) + rim), 'b': (n // 2, n // 2)}
    blocks = []
    for index, (name, h) in enumerate(variants.items()):
        layer = materials(h, sq, forest)
        write_ter(folder / f'{name}.ter', h, layer, floor, top)
        share = np.bincount(layer.ravel(), minlength=len(LAYERS)) / layer.size
        views = []
        for tag, (cx, cy) in places.items():
            def ground(dx, dy, cx=cx, cy=cy):
                return float(h[int(np.clip(cy + dy, 0, n - 1)), int(np.clip(cx + dx, 0, n - 1))] - floor)
            # (name, camera east / north of the place and m over its own ground, target east / north / over the place's ground)
            for view, (ex, ey, up, tx, ty, tz) in {'eye': (-9, -12, 1.7, 30, 40, .5), 'low': (-28, -36, 7, 0, 0, 0),
                                                   'air': (-90, -120, 70, 0, 0, 0), 'top': (0, -4, 320, 0, 0, 0)}.items():
                views.append({'name': f'{tag}-{view}', 'cam': [cx + ex, cy + ey, ground(ex, ey) + up],
                              'look': [cx + tx, cy + ty, ground(tx, ty) + tz]})
        blocks.append({'name': name, 'file': f'/terrainlab/{args.sample}/{name}.ter', 'n': n, 'square': sq, 'maxHeight': top,
                       'slot': index, 'relief': float(h.max() - h.min()), 'views': views,
                       'spawn': [places['b'][0], places['b'][1], float(h[places['b'][1], places['b'][0]] - floor)],
                       'layers': {LAYERS[k][0]: round(float(share[k]), 3) for k in range(len(LAYERS)) if share[k] > .001}})
        print(f"{name}: relief {blocks[-1]['relief']:.1f} m, layers {blocks[-1]['layers']}")
    (folder / 'blocks.json').write_text(json.dumps({'sample': args.sample, 'at': [x, y], 'size': n, 'blocks': blocks}, indent=1), encoding='utf-8')
    print(f'written {folder}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
