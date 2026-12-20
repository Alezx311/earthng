"""A region's own pavements from the picture library (earthng/assetlab): seamless photographs of
paving seen from above become the materials of sidewalks (generator.lua ROADS.YARD.paving).

The game's one concrete slab lay on every sidewalk of the world outside the post-Soviet towns. Here
each family of countries has the paving its streets have: poured concrete squares in North America,
flagstones in Britain, small limestone cubes in Portugal, clinker and concrete blocks in Central
Europe. A picture of the library's `ground` and `street` classes is a square of a known size in
metres; its normal map is read off its own light and dark (joints are dark and deep).

    python earthng/paving_art.py --sheet out/street/paving.jpg     # every kind tiled twice, for the eye

Without the library (data/library2d, not in Git) there are no such kinds: ready() is false, and
the generator keeps the game's slab.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data' / 'library2d' / 'raw'
VERSION = '3'           # change whenever a map this module writes changes
SIZE = 1024
# kind: (class, subject, which of its pictures, metres a repeat, depth of its relief 0..1[, the
# material's grey over the picture: a pale stone in the sun was white; 1 where not said])
MATERIALS = {
    'pave_usa': ('ground', 'usa_sidewalk', 0, 3, .5),
    'pave_flag': ('ground', 'brit_slab', 0, 3, .6),
    'pave_york': ('ground', 'york_stone', 0, 3, .9),
    'pave_calcada': ('ground', 'calcada', 0, 2, .7),
    'pave_brick': ('ground', 'brick_sidewalk', 0, 2, .9),
    'pave_granite': ('ground', 'paver_big', 0, 3, .3),
    'pave_block': ('ground', 'paver_brick', 0, 2, .7),
    'pave_square': ('ground', 'paver_square', 0, 2, .8),
    'pave_slab': ('ground', 'concrete_slabs', 0, 6, .5),
    # squares and footpaths (the library's `street` class)
    'pave_plate': ('street', 'slab_big_worn', 0, 3, .6, .62),
    'pave_hex': ('street', 'paver_hex', 0, 2, .6, .58),
    'pave_mix': ('street', 'paver_old_mix', 0, 2, .7, .58),
    'pave_tram': ('street', 'tram_paving', 0, 2, .7),
    'pave_dutch': ('street', 'paver_dutch', 0, 2, .8),
    'pave_redgrey': ('street', 'paver_red_grey', 0, 2.5, .6),
    'pave_terra': ('street', 'paver_terracotta', 0, 2.5, .5),
    # car parks and other paved ground: asphalt with oil drops, concrete with cracks and rust
    'pave_lot': ('street', 'asphalt_oil', 4, 4, .3, .6),
    'pave_conc': ('street', 'concrete_yard', 3, 5, .6, .64),
    'pave_slabs': ('street', 'concrete_yard', 2, 6, .7, .62),
}
# Which paving a block of countries (generator.lua BLD.countries, look.block) lays along a main
# street, along the rest, over a pedestrian square, along a footpath, over a car park and over other
# paved ground (a works' yard, a station's, an apron); a country's own where it differs from its
# block (the last two are every block's own, ROLES_LOT: added to a row of four). None: the game's own (a slab on a sidewalk, plain concrete on a square,
# the drawn hexagons on a path). A post-Soviet town's sidewalks are street_art's, so its first two
# are never read.
BLOCKS = {
    'postsoviet': (None, None, 'pave_plate', 'pave_hex'),
    'north-america': ('pave_usa', 'pave_usa', 'pave_usa', 'pave_usa'), 'oceania': ('pave_usa', 'pave_usa', 'pave_usa', 'pave_usa'),
    'british': ('pave_york', 'pave_flag', 'pave_york', 'pave_flag'),
    'western': ('pave_granite', 'pave_square', 'pave_granite', 'pave_mix'),
    'central': ('pave_square', 'pave_block', 'pave_tram', 'pave_mix'),
    'nordic': ('pave_granite', 'pave_square', 'pave_granite', 'pave_square'),
    'mediterranean': ('pave_granite', 'pave_square', 'pave_terra', 'pave_square'),
    'latin': ('pave_slab', 'pave_usa', 'pave_redgrey', 'pave_usa'), 'east-asia': ('pave_square', 'pave_square', 'pave_plate', 'pave_square'),
    'south-asia': ('pave_block', None, 'pave_redgrey', None), 'southeast-asia': ('pave_block', None, 'pave_redgrey', None),
    'middle-east': ('pave_block', 'pave_square', 'pave_terra', 'pave_square'), 'africa': ('pave_block', None, 'pave_redgrey', None),
}
# a car park's asphalt and the concrete of other paved ground: a post-Soviet yard's is of slabs
ROLES_LOT = {'postsoviet': ('pave_lot', 'pave_slabs')}
LOT = ('pave_lot', 'pave_conc')


def roles(name, row, block=None):
    """A row of six: its own four and the car park's and the yard's of its block."""
    return tuple(row[:4]) + (row[4:6] if len(row) >= 6 else ROLES_LOT.get(block or name, LOT))


COUNTRIES = {
    'portugal': ('pave_calcada',) * 4, 'azores': ('pave_calcada',) * 4,
    'netherlands': ('pave_brick', 'pave_square', 'pave_dutch', 'pave_dutch'), 'belgium': ('pave_brick', 'pave_square', 'pave_dutch', 'pave_dutch'),
    'denmark': ('pave_granite', 'pave_flag', 'pave_granite', 'pave_flag'), 'ireland': ('pave_york', 'pave_flag', 'pave_york', 'pave_flag'),
}


def source(kind):
    cls, subject, index = MATERIALS[kind][:3]
    found = sorted((SOURCE / cls).glob(f'{cls}-{subject}-*.png'))
    return found[index] if index < len(found) else None


def tint(kind):
    """The material's colour over the picture in the real pack (fast_style TINT), or None: the picture's own."""
    row = MATERIALS[kind]
    return [row[5], row[5], round(row[5] * .97, 3), 1] if len(row) > 5 else None


def ready():
    return all(source(kind) is not None for kind in MATERIALS)


def normal(grey, depth):
    """A tangent normal map (DirectX's green) off a picture's light and dark, wrapping at its edges."""
    h = np.asarray(grey.filter(ImageFilter.GaussianBlur(1.2)), np.float32) / 255
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * depth * 6
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * depth * 6
    n = np.dstack([-dx, dy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return Image.fromarray(((n * .5 + .5) * 255).astype(np.uint8), 'RGB')


def build(real):
    """<kind>.color.png, <kind>.normal.png and <kind>.data.png (roughness: joints rougher than
    faces) of every kind in `real`. Without the library, nothing."""
    if not ready():
        return False
    for kind, row in MATERIALS.items():
        depth = row[4]
        colour = Image.open(source(kind)).convert('RGB').resize((SIZE, SIZE), Image.LANCZOS)
        colour.save(real / f'{kind}.color.png')
        grey = colour.convert('L')
        normal(grey, depth).save(real / f'{kind}.normal.png')
        g = np.asarray(grey, np.float32)
        rough = np.clip(235 - (g - g.mean()) * .5, 190, 250).astype(np.uint8)
        Image.fromarray(rough, 'L').convert('RGB').save(real / f'{kind}.data.png')
    (real / 'paving.version').write_text(VERSION)
    return True


def lua_text():
    """paving_lib.lua: the pavings by block and by country."""
    def row(name, roles):
        return f"    ['{name}'] = {{" + ', '.join(f"'{k}'" if k else 'false' for k in roles) + '},'
    return '\n'.join([
        '-- Generated by earthng/paving_art.py --lua: do not edit.',
        "-- A region's pavements from the picture library: {along a main street, along the rest, over a",
        "-- pedestrian square, along a footpath, over a car park, over other paved ground}; false: the game's",
        "-- own. metres: a repeat of each kind's sheet.",
        'return {',
        f'  version = {VERSION},',
        # (the last kind's art: a planet built before it reads as one without the library)
        f"  art = '/e2r_stream/fast-art/v10/real/{list(MATERIALS)[-1]}.color.dds',",
        '  metres = {' + ', '.join(f'{k} = {m[3]:g}' for k, m in MATERIALS.items()) + '},',
        '  blocks = {',
        *[row(name, roles(name, pair)) for name, pair in BLOCKS.items()],
        '  },',
        '  countries = {',
        *[row(name, roles(name, pair, 'western')) for name, pair in COUNTRIES.items()],
        '  },',
        '}',
        ''])


LUA = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r' / 'paving_lib.lua'

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--sheet', type=Path, help='every kind tiled twice each way')
    ap.add_argument('--lua', action='store_true', help='write paving_lib.lua')
    a = ap.parse_args()
    if a.sheet:
        px = 320
        out = Image.new('RGB', (len(MATERIALS) * (px * 2 + 6), px * 2), (20, 20, 20))
        for k, kind in enumerate(MATERIALS):
            tile = Image.open(source(kind)).convert('RGB').resize((px, px), Image.LANCZOS)
            for i in range(2):
                for j in range(2):
                    out.paste(tile, (k * (px * 2 + 6) + i * px, j * px))
        a.sheet.parent.mkdir(parents=True, exist_ok=True)
        out.save(a.sheet, quality=88)
    if a.lua:
        LUA.write_text(lua_text(), encoding='utf8', newline='\n')
        print(LUA)
