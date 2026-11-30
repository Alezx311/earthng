"""Terrain materials that can be looked at, for the block that is the land itself (turf.lua M.GROUND).

    python research/terrain/ground_materials.py --planet out/terrain/planet.zip --out out/terrain/overlay

The planet's terrain layers (earthng/turf_art.py) are flat maps: the block was never drawn. This
writes an overlay (research/perf/patch_planet.py --overlay) with the same layers by name, each a
flat base colour of its own and the detail and macro maps of a stock terrain material of East Coast
USA (the game's shared /assets, referenced by path, not copied). The texture set's detail and macro
slots become those maps' size.
"""
import argparse
import io
import json
import struct
import zipfile
from pathlib import Path

from PIL import Image

GAME = Path(r'C:/Program Files (x86)/Steam/steamapps/common/BeamNG.drive')
STOCK = GAME / 'content/levels/east_coast_usa.zip'
STOCK_JSON = 'levels/east_coast_usa/art/terrains/main.materials.json'
TERRAINS = 'levels/e2r_world/art/terrains'
# layer: (stock material, base colour sRGB)
LAYERS = {
    'e2rTurfNone': ('Dirt', (112, 96, 74)),
    'e2rTurfGrass': ('Grass', (88, 106, 54)),
    'e2rTurfLush': ('Grass2', (76, 108, 50)),
    'e2rTurfDry': ('dirt_grass', (138, 128, 84)),
    'e2rTurfCrop': ('dirt_grass', (150, 136, 88)),
    'e2rTurfForest': ('forest_floor', (82, 72, 52)),
    'e2rTurfPine': ('forest_floor', (94, 78, 56)),
    'e2rTurfVerge': ('Grass', (94, 104, 60)),
}
FLAT = {'normal': (128, 128, 255), 'roughness': (236, 236, 236), 'ao': (255, 255, 255), 'height': (128, 128, 128)}
BASE_PX = 256


def png(rgb):
    out = io.BytesIO()
    Image.new('RGB', (BASE_PX, BASE_PX), rgb).save(out, 'PNG')
    return out.getvalue()


def stock_sizes(paths):
    """{path: (w, h)} of the stock maps, from whichever game archive holds them (PNG or DDS)."""
    want = {p.lstrip('/').rsplit('.', 1)[0] for p in paths}
    found = {}
    for archive in sorted((GAME / 'content').rglob('*.zip')):
        if 'assets' not in archive.parts and 'assets' not in archive.name:
            continue
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                stem = name.rsplit('.', 1)[0]
                if stem in want and stem not in found:
                    head = z.open(name).read(32)
                    if head[:8] == b'\x89PNG\r\n\x1a\n':
                        found[stem] = struct.unpack('>II', head[16:24])
                    elif head[:4] == b'DDS ':
                        h, w = struct.unpack('<II', head[12:20])
                        found[stem] = (w, h)
    return found


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--planet', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    with zipfile.ZipFile(a.planet) as z:
        ours = json.loads(z.read(f'{TERRAINS}/main.materials.json'))
    with zipfile.ZipFile(STOCK) as z:
        stock = {v.get('internalName'): v for v in json.loads(z.read(STOCK_JSON)).values() if v.get('class') == 'TerrainMaterial'}
    maps = set()
    files = {}
    for name, (source, colour) in LAYERS.items():
        mine, src = ours[name], stock[source]
        keep = {k: mine[k] for k in ('name', 'internalName', 'class', 'persistentId', 'groundmodelName')}
        m = dict(keep)
        for key, value in src.items():
            if key in keep or key == 'annotation':
                continue
            # the base maps span the whole block: flat ones of our own
            if 'Base' in key:
                continue
            m[key] = value
            if key.endswith('Tex') and isinstance(value, str):
                maps.add(value)
        base = f'{TERRAINS}/ground_b_{name}.png'
        files[base] = png(colour)
        m['baseColorBaseTex'], m['baseColorBaseTexSize'] = '/' + base, BASE_PX
        for slot, rgb in FLAT.items():
            path = f'{TERRAINS}/ground_{slot}.png'
            files[path] = png(rgb)
            m[f'{slot}BaseTex'], m[f'{slot}BaseTexSize'] = '/' + path, BASE_PX
        ours[name] = m
    sizes = stock_sizes(maps)
    distinct = sorted(set(sizes.values()))
    print('stock maps', len(maps), 'found', len(sizes), 'sizes', distinct)
    missing = sorted(m for m in maps if m.lstrip('/').rsplit('.', 1)[0] not in sizes)
    if missing:
        print('not found in the game archives:', missing[:6])
    side = distinct[-1][0] if distinct else 1024
    for value in ours.values():
        if value.get('class') == 'TerrainMaterialTextureSet':
            value['baseTexSize'] = [BASE_PX, BASE_PX]
            value['detailTexSize'] = [side, side]
            value['macroTexSize'] = [side, side]
    files[f'{TERRAINS}/main.materials.json'] = json.dumps(ours, indent=1).encode('utf8')
    for path, data in files.items():
        dst = a.out / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
    print('written', len(files), 'files to', a.out)


if __name__ == '__main__':
    main()
