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
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))

import library2d  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE = library2d.raw()
VERSION = '5'           # change whenever a map this module writes changes
SIZE = 1024
# kind: (class, subject, which of its pictures (None: the evenest of them all, paving_chosen.json),
# metres a repeat, depth of its relief 0..1[, the material's grey over the picture: a pale stone in
# the sun was white; 1 where not said])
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
    # 1.4.0: the rest of the library's streets. A way takes one of several by its id (MORE), so two
    # yards side by side are not paved alike. Old asphalt of pavements and yards:
    'pave_walk': ('street', 'asphalt_sidewalk', None, 3, .3, .62),
    'pave_walkpatch': ('street', 'asphalt_sidewalk_patch', None, 4, .35, .8),
    'pave_yard': ('street', 'asphalt_yard', 15, 4, .35, .6),             # (cracks every way: no ruled rows at a repeat)
    'pave_patched': ('ground', 'asphalt_patched', 17, 6, .3, .6),
    'pave_cracked': ('ground', 'asphalt_cracked', None, 4, .4, .46),
    'pave_red': ('street', 'asphalt_red', None, 3, .3, .8),             # a Dutch or a Danish cycle track
    # stones and concrete
    'pave_fem': ('ground', 'paver_fem', None, 2, .7, .6),
    'pave_cobble': ('ground', 'cobble_granite', None, 2, .9, .8),
    'pave_fan': ('ground', 'cobble_fan', None, 3, .9, .8),
    'pave_basalt': ('ground', 'cobble_basalt', None, 2, .9),
    'pave_broom': ('street', 'concrete_broom', None, 3, .4, .62),
    'pave_exposed': ('street', 'concrete_exposed', None, 2, .5, .78),
    'pave_conroad': ('ground', 'concrete_road', None, 4, .4, .66),
    'pave_grass': ('street', 'paver_grass', None, 2, .7, .82),
    # a playground's rubber and sand, a railway's ballast
    'pave_rubber': ('ground', 'rubber_play', None, 3, .3),
    'pave_sandplay': ('street', 'sand_play', None, 2, .4, .8),
    'pave_ballast': ('ground', 'rail_ballast', None, 2, .8, .8),
    # unpaved roads, tracks and paths by their land
    'pave_dirt': ('ground', 'dirt_road', None, 3, .5, .56),
    'pave_dirtyard': ('street', 'dirt_yard', None, 3, .5, .7),
    'pave_path': ('street', 'dirt_path', None, 2, .5, .56),
    'pave_clay': ('street', 'clay_cracked', None, 2, .6, .62),
    'pave_gravel': ('ground', 'gravel', None, 2, .7, .72),
    'pave_pea': ('ground', 'gravel_pea', None, 2, .6, .6),
    'pave_laterite': ('ground', 'laterite', None, 3, .5, .86),         # East Africa's red roads
    'pave_coral': ('ground', 'coral_sand', None, 3, .4, .84),
    'pave_sand': ('ground', 'sand_track', None, 3, .4, .74),
    # 1.4.2: the asphalts, stones and earths no rule named yet
    'pave_new': ('ground', 'asphalt_new', 0, 5, .25),
    'pave_worn': ('ground', 'asphalt_worn', None, 5, .3, .5),
    'pave_seams': ('street', 'asphalt_seams', 4, 7, .35, .56),          # crack-sealed, an American car park's
    'pave_dusty': ('street', 'asphalt_dusty', None, 4, .25, .4),        # under the dust of a dry land
    'pave_coarse': ('ground', 'asphalt_coarse', None, 3, .5, .6),       # surface dressing: chippings rolled into tar
    'pave_round': ('ground', 'cobble_round', 10, 3, .9, .8),
    'pave_crush': ('ground', 'scree', None, 2, .9, .74),
    'pave_weeds': ('ground', 'weeds_gravel', 12, 4, .6, .8),
    'pave_weedy': ('street', 'gravel_weeds', 0, 5, .4, .54),
    'pave_crushed': ('street', 'gravel_coarse', None, 2.5, .5, .62),
    'pave_dirtgravel': ('street', 'dirt_gravel', None, 3, .4, .7),
    'pave_mud': ('ground', 'mud_dry', None, 3, .7, .62),
    'pave_mulch': ('street', 'bark_mulch', 12, 2, .8, .75),
    'pave_tactile': ('ground', 'tactile', 10, .6, .9, .7),              # the knobs before a crossing (ROADS.TACTILE)
}
# What the tyres feel on a kind (the material's groundType); asphalt where not said
FEEL = {'pave_dirt': 'DIRT', 'pave_dirtyard': 'DIRT', 'pave_path': 'DIRT', 'pave_clay': 'DIRT', 'pave_laterite': 'DIRT',
        'pave_gravel': 'GRAVEL', 'pave_pea': 'GRAVEL', 'pave_ballast': 'GRAVEL', 'pave_coral': 'SAND', 'pave_sand': 'SAND',
        'pave_sandplay': 'SAND', 'pave_grass': 'GRASS', 'pave_crush': 'GRAVEL', 'pave_weeds': 'GRAVEL', 'pave_weedy': 'GRAVEL',
        'pave_crushed': 'GRAVEL', 'pave_dirtgravel': 'DIRT', 'pave_mud': 'DIRT', 'pave_mulch': 'DIRT'}
# The kinds drawn at half the size: soft ground with no joints, and asphalt (a quarter of the planet's megabytes)
SMALL = {'pave_walk', 'pave_walkpatch', 'pave_yard', 'pave_patched', 'pave_cracked', 'pave_red', 'pave_conroad', 'pave_rubber', 'pave_sandplay',
         'pave_ballast', 'pave_dirt', 'pave_dirtyard', 'pave_path', 'pave_clay', 'pave_gravel', 'pave_pea', 'pave_laterite',
         'pave_coral', 'pave_sand', 'pave_new', 'pave_worn', 'pave_seams', 'pave_dusty', 'pave_coarse', 'pave_crush', 'pave_weeds',
         'pave_weedy', 'pave_crushed', 'pave_dirtgravel', 'pave_mud', 'pave_mulch', 'pave_tactile'}
CHOSEN = Path(__file__).with_name('paving_chosen.json')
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
# More of a role's pavings (1.4.0): a street, a square, a car park takes one of its role's list by its
# own id, so neighbours differ; the first is the role's own of BLOCKS, and a kind named twice lies
# twice as often. By block (a country reads its block's), `any` where a block has no word. A
# post-Soviet town's first two are street_art's sheets, named here as they are.
MORE = {
    'any': {5: ('pave_lot', 'pave_cracked', 'pave_worn', 'pave_grass', 'pave_new'), 6: ('pave_conc', 'pave_exposed', 'pave_worn', 'pave_crushed')},
    'postsoviet': {1: ('sidewalk_tile', 'pave_fem', 'sidewalk_tile'), 2: ('sidewalk_asphalt', 'pave_walk', 'pave_walkpatch', 'sidewalk_asphalt'),
                   3: ('pave_plate', 'pave_cobble', 'pave_plate', 'pave_fem'), 4: ('pave_hex', 'pave_fem', 'pave_walk', 'pave_hex'),
                   5: ('pave_lot', 'pave_yard', 'pave_patched', 'pave_worn', 'pave_new'), 6: ('pave_slabs', 'pave_patched', 'pave_slabs')},
    'north-america': {1: ('pave_usa', 'pave_broom', 'pave_usa'), 2: ('pave_usa', 'pave_broom'), 4: ('pave_usa', 'pave_broom'),
                      5: ('pave_lot', 'pave_seams', 'pave_new', 'pave_cracked', 'pave_worn'), 6: ('pave_conc', 'pave_conroad', 'pave_broom')},
    'oceania': {1: ('pave_usa', 'pave_broom', 'pave_usa'), 2: ('pave_usa', 'pave_broom'), 6: ('pave_conc', 'pave_conroad')},
    'british': {3: ('pave_york', 'pave_cobble', 'pave_york'), 5: ('pave_lot', 'pave_cracked', 'pave_coarse', 'pave_new')},
    'western': {1: ('pave_granite', 'pave_exposed', 'pave_granite'), 3: ('pave_granite', 'pave_fan', 'pave_cobble', 'pave_round')},
    'central': {3: ('pave_tram', 'pave_fan', 'pave_cobble', 'pave_round'), 4: ('pave_mix', 'pave_redgrey', 'pave_mix')},
    'nordic': {3: ('pave_granite', 'pave_cobble', 'pave_round')},
    'mediterranean': {3: ('pave_terra', 'pave_basalt', 'pave_cobble', 'pave_round'), 4: ('pave_square', 'pave_basalt', 'pave_square')},
    'latin': {3: ('pave_redgrey', 'pave_basalt', 'pave_round'), 5: ('pave_lot', 'pave_dusty', 'pave_cracked'), 6: ('pave_conc', 'pave_conroad')},
    'middle-east': {3: ('pave_terra', 'pave_basalt'), 5: ('pave_lot', 'pave_dusty', 'pave_worn')},
    'africa': {5: ('pave_lot', 'pave_dusty', 'pave_cracked')},
    'south-asia': {5: ('pave_lot', 'pave_dusty', 'pave_cracked')},
}
# What a way or an area is surfaced with besides its paving, by name: a list a block, one of it by the
# way's id; None in a list: as the generator draws it without the library.
#   yard: the asphalt of a yard's driveway (highway=service); cycle: a cycle track; sett, paving,
#   grasspave: a carriageway of surface=sett/cobblestone, =paving_stones, =grass_paver; gravel, dirt,
#   sand: an unpaved road by its surface (roadGrade 2, 3, surface=sand); path: an earth footpath;
#   play: a playground's ground; ballast: a railway's yard.
GROUND = {
    'any': {'yard': (None, None, 'pave_cracked', 'pave_worn', 'pave_new'), 'sett': ('pave_cobble', 'pave_round'), 'paving': ('pave_block',), 'grasspave': ('pave_grass',),
            'gravel': (None, 'pave_gravel', 'pave_crushed', 'pave_weedy'), 'dirt': (None, 'pave_dirt', 'pave_dirtgravel'), 'sand': ('pave_sand',),
            'path': (None, None, 'pave_path', 'pave_dirtgravel'), 'play': ('pave_sandplay', 'pave_rubber'),
            'ballast': ('pave_ballast', 'pave_crush')},
    'postsoviet': {'yard': (None, 'pave_yard', 'pave_patched', 'pave_cracked', 'pave_worn'), 'sett': ('pave_cobble', 'pave_round'), 'paving': ('pave_fem', 'pave_block'),
                   'gravel': (None, 'pave_gravel', 'pave_weeds', 'pave_crushed'), 'dirt': (None, 'pave_dirtyard', 'pave_dirt', 'pave_dirtgravel'), 'play': ('pave_sandplay', 'pave_sandplay', 'pave_rubber')},
    'british': {'yard': (None, 'pave_coarse', 'pave_worn'), 'gravel': (None, 'pave_gravel', 'pave_pea', 'pave_weedy'), 'path': (None, 'pave_pea', 'pave_path'),
                'play': ('pave_rubber', 'pave_mulch', 'pave_sandplay')},
    'western': {'sett': ('pave_fan', 'pave_cobble'), 'play': ('pave_rubber', 'pave_sandplay')},
    'central': {'sett': ('pave_fan', 'pave_cobble'), 'cycle': (None, 'pave_red'), 'play': ('pave_sandplay', 'pave_rubber')},
    'nordic': {'yard': (None, 'pave_coarse', 'pave_new'), 'sett': ('pave_cobble', 'pave_round'), 'play': ('pave_rubber', 'pave_mulch')},
    'mediterranean': {'sett': ('pave_basalt', 'pave_cobble', 'pave_round'), 'dirt': ('pave_clay', 'pave_dirt', 'pave_mud', None)},
    'middle-east': {'yard': (None, 'pave_dusty'), 'sett': ('pave_basalt',), 'dirt': ('pave_clay', 'pave_sand', 'pave_mud'), 'path': ('pave_clay', None)},
    'latin': {'yard': (None, 'pave_dusty', 'pave_cracked'), 'sett': ('pave_basalt', 'pave_round'), 'dirt': ('pave_dirt', 'pave_clay', 'pave_mud')},
    'north-america': {'yard': (None, 'pave_seams', 'pave_new', 'pave_worn'), 'play': ('pave_mulch', 'pave_rubber', 'pave_sandplay')},
    'oceania': {'yard': (None, 'pave_coarse', 'pave_new'), 'play': ('pave_mulch', 'pave_rubber')},
    'africa': {'dirt': ('pave_laterite',), 'gravel': ('pave_laterite', 'pave_gravel'), 'sand': ('pave_coral',),
               'path': ('pave_laterite', 'pave_path'), 'yard': (None, 'pave_cracked', 'pave_dusty')},
    # a land of its own in its block: the red cycle tracks and the brick streets of the Low Countries
    'netherlands': {'cycle': ('pave_red',), 'paving': ('pave_dutch', 'pave_brick', 'pave_dutch'), 'sett': ('pave_dutch', 'pave_cobble'),
                    'play': ('pave_rubber', 'pave_sandplay')},
    'belgium': {'cycle': ('pave_red', None), 'paving': ('pave_dutch', 'pave_brick'), 'sett': ('pave_cobble', 'pave_fan')},
    'denmark': {'cycle': ('pave_red', None), 'sett': ('pave_cobble', 'pave_fan')},
}
NAMES = ('yard', 'cycle', 'sett', 'paving', 'grasspave', 'gravel', 'dirt', 'sand', 'path', 'play', 'ballast')


def chosen(cache={}):
    """The picture of each kind that names none: paving_chosen.json, written by choose()."""
    if 'rows' not in cache:
        cache['rows'] = json.loads(CHOSEN.read_text(encoding='utf8')) if CHOSEN.exists() else {}
    return cache['rows']


def source(kind):
    cls, subject, index = MATERIALS[kind][:3]
    if index is None:
        path = SOURCE / cls / chosen().get(kind, '-')
        return path if path.exists() else None
    found = sorted((SOURCE / cls).glob(f'{cls}-{subject}-*.png'))
    return found[index] if index < len(found) else None


def evenness(path):
    """How unevenly a picture is lit and how badly its opposite rims meet: the less, the better it tiles."""
    picture = Image.open(path).convert('RGB')
    coarse = np.asarray(picture.resize((16, 16), Image.BOX), np.float32)
    fine = np.asarray(picture.resize((256, 256), Image.BOX), np.float32)
    seam = (np.abs(fine[0] - fine[-1]).mean() + np.abs(fine[:, 0] - fine[:, -1]).mean()) / 2
    inner = (np.abs(fine[1:] - fine[:-1]).mean() + np.abs(fine[:, 1:] - fine[:, :-1]).mean()) / 2
    return float(coarse.mean(axis=2).std() + coarse.std(axis=(0, 1)).mean() * .5 + max(0, seam - inner) * 2)


def choose():
    """Writes paving_chosen.json: of each kind with no picture named, the evenest of its subject's.
    A planet's build reads the file and chooses nothing, so the same pictures lie in every planet."""
    rows = {}
    for kind, row in MATERIALS.items():
        if row[2] is None:
            found = sorted((SOURCE / row[0]).glob(f'{row[0]}-{row[1]}-*.png'))
            if found:
                rows[kind] = min(found, key=lambda p: (round(evenness(p), 3), p.name)).name
    CHOSEN.write_text(json.dumps(rows, indent=1, sort_keys=True) + '\n', encoding='utf8', newline='\n')
    chosen.__defaults__[0].clear()
    return rows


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
        size = SIZE // 2 if kind in SMALL else SIZE
        colour = Image.open(source(kind)).convert('RGB').resize((size, size), Image.LANCZOS)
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

    def lists(name, table, key=str):
        return (f"    ['{name}'] = {{" + ', '.join(
            f"{key(k)} = {{" + ', '.join(f"'{v}'" if v else 'false' for v in kinds) + '}' for k, kinds in table.items()) + '},')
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
        "  -- more of a role's pavings, one by the way's id: [block] = {[role] = {kinds}}; `any` where a block has none",
        '  more = {',
        *[lists(name, table, key=lambda k: f'[{k}]') for name, table in MORE.items()],
        '  },',
        "  -- what a way or an area is surfaced with, by name: [block or country] = {name = {kinds; false: the generator's own}}",
        '  ground = {',
        *[lists(name, table) for name, table in GROUND.items()],
        '  },',
        '}',
        ''])


LUA = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r' / 'paving_lib.lua'

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--sheet', type=Path, help='every kind tiled twice each way')
    ap.add_argument('--look', type=Path, help='a folder: every kind tiled three times each way under its tint, a page of twelve')
    ap.add_argument('--choose', action='store_true', help='write paving_chosen.json anew (the evenest picture of each subject)')
    ap.add_argument('--lua', action='store_true', help='write paving_lib.lua')
    a = ap.parse_args()
    if a.choose:
        print(choose())
    if a.look:
        from PIL import ImageDraw
        a.look.mkdir(parents=True, exist_ok=True)
        kinds, px = list(MATERIALS), 132
        for page in range(0, len(kinds), 12):
            out = Image.new('RGB', (4 * (px * 3 + 8), 3 * (px * 3 + 26)), (20, 20, 20))
            for n, kind in enumerate(kinds[page:page + 12]):
                tile = np.asarray(Image.open(source(kind)).convert('RGB').resize((px, px), Image.LANCZOS), np.float32) / 255
                grey = tint(kind)
                if grey:                                                    # (the factor is of linear light)
                    tile = (tile ** 2.2 * np.array(grey[:3])) ** (1 / 2.2)
                tile = Image.fromarray((tile * 255).astype(np.uint8))
                x, y = n % 4 * (px * 3 + 8), n // 4 * (px * 3 + 26)
                for i in range(3):
                    for j in range(3):
                        out.paste(tile, (x + i * px, y + 20 + j * px))
                ImageDraw.Draw(out).text((x + 2, y + 4), f'{kind}  {MATERIALS[kind][1]}  {MATERIALS[kind][3]:g} m x3', fill=(235, 235, 235))
            out.save(a.look / f'paving-{page // 12 + 1}.jpg', quality=88)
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
