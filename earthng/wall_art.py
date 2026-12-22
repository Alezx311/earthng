"""A region's own walls and roofs from the picture library (earthng/assetlab): seamless photographs
of a wall or a roof become the materials buildings are made of (kit.lua's blocks of flats,
houses.lua's houses, generator.lua's outbuildings, sheds and roofs).

The kit had thirty walls and the houses forty-five, all made for the post-Soviet town first: a
British street was the kit's one London stock, a Dutch one had no clinker, a garage row no rusty
sheet. Here every family of countries gets the stock it is built of: flint, roughcast and red
Accrington brick in Britain, clinker and scratch render in Central Europe, clapboard, vinyl and
painted brick in North America, coral rag and earth plaster on the Swahili coast, limewash, logs
and shell limestone in a Ukrainian village, cinder block and welded sheet in a garage row; and
over them clay tile, beaver tail, slate, stone slate, shingle, shake, pantile, thatch, makuti,
turf, wave slate, seam metal, membrane and gravel.

A picture of the library's `wall` and `roof` classes is a square of a known size in metres. One
take a subject is chosen, the most even one (a single stain reads as a repeat every few metres),
and with it up to two more as even and of the same scale: the same brick in another quarter is
another picture (library2d.py on volumes; a tile's materials stay as many). They are written to wall_picks.json with its size and its mean colour: a planet build repeats the
choice, and fast_style and wall_lib.lua need no library to know the kinds.

    python earthng/wall_art.py --choose                 # choose the takes again (wall_picks.json)
    python earthng/wall_art.py --sheet out/lib140/walls # every kind tiled 4 x 4, for the eye
    python earthng/wall_art.py --lua                    # write wall_lib.lua

Without the library (data/library2d, not in Git) there are no such kinds: ready() is false, the
planet builds as before and the generator keeps its own walls and roofs.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))

import library2d  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE = library2d.raw()
PICKS = Path(__file__).resolve().with_name('wall_picks.json')
LUA = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r' / 'wall_lib.lua'
VERSION = '2'           # change whenever a map this module writes changes
TAKES_EACH = 3          # pictures of a subject at most: a quarter of a town draws one (generator.lua BLD.wallTakes)
SIZE, NORMAL = 1024, 512
GREY = .6               # the linear mean of a wall stored grey: its paints are factors over it
BRICK_COURSE = .077     # a 65 mm brick and its joint (kit_art's)
# roughness and metalness of a surface by its class
ROUGH = {'brick': (.93, 0), 'plaster': (.94, 0), 'concrete': (.93, 0), 'tile': (.4, 0), 'stone': (.85, 0), 'panel': (.6, 0),
         'metal': (.55, .35), 'wood': (.88, 0), 'clay': (.86, 0), 'slate': (.6, 0), 'thatch': (.97, 0), 'felt': (.92, 0),
         'sheet': (.5, .5), 'cement': (.9, 0), 'plastic': (.35, 0)}


def _w(cls, depth, roles='h', tints=None, subject=None, metres=None, px=SIZE, chroma=False, takes=TAKES_EACH):
    return {'cls': cls, 'depth': depth, 'roles': roles, 'tints': tints, 'subject': subject, 'metres': metres, 'px': px, 'chroma': chroma,
            'takes': takes}


_PAINT = {'white': (232, 230, 222), 'cream': (226, 214, 184), 'yellow': (222, 198, 136), 'ochre': (206, 170, 110),
          'peach': (226, 188, 152), 'pink': (212, 170, 158), 'grey': (172, 172, 166), 'green': (104, 138, 106),
          'blue': (118, 152, 180), 'brown': (124, 84, 62), 'red': (146, 58, 48), 'sage': (160, 176, 150),
          'tan': (192, 172, 142), 'mint': (176, 204, 184), 'dark': (74, 76, 80),
          'terracotta': (198, 134, 102), 'sand': (208, 188, 152)}


def _paints(*names, **own):
    out = {n: _PAINT[n] for n in names}
    out.update(own)
    return out


# A wall of the library: name -> its class (roughness), the depth of its relief (negative where
# the joints are lighter than the faces), where it goes ('h': a house's or a block's wall, kind
# hw_l_<name>; 'c': an outbuilding's or a shed's cladding, kind clad_o_l_<name>), its paints (the
# picture is then stored grey and each paint is a kind <name>_<paint>; '' is the plain name), the
# library's subject where the name differs, metres a repeat where the library's are not right,
# pixels. The two curtain walls of glass are left out: a wall of the kit has its own windows
# (library2d.UNUSED says so for the census).
WALLS = {
    # the post-Soviet town and village
    'cinder_block': _w('concrete', .5, 'hc'),
    'garage_metal': _w('metal', .25, 'c', _paints('green', 'brown', 'grey', 'blue'), chroma=True),
    'insulation_patch': _w('plaster', .12, 'h', _paints('cream', 'peach', 'yellow', 'white', 'pink', 'mint'), px=512),
    'limewash': _w('plaster', .3, 'h', {'': (234, 232, 222), 'blue': (190, 208, 224)}),
    'log': _w('wood', .9, 'h'),
    'plank': _w('wood', .6, 'h', _paints('green', 'blue', 'brown', 'ochre', 'white'), subject='log_painted'),
    'plaster_flaking': _w('plaster', .3, 'h', _paints('cream', 'yellow', 'grey', 'pink'), chroma=True),
    'shell_limestone': _w('stone', .4, 'h'),
    'siding_plastic': _w('panel', .4, 'h'),
    'tile_metro': _w('tile', .3, 'h'),
    'graffiti_wall': _w('plaster', .15, 'h'),
    'brick_silicate': _w('brick', .45, 'h'),
    'brick_yellow': _w('brick', .45, 'h'),
    'brick_red': _w('brick', .5, 'h'),
    'brick_old': _w('brick', .6, 'h'),
    'panel_pebble': _w('concrete', .5, 'h'),
    'panel_smooth': _w('concrete', .25, 'h'),
    'panel_tile': _w('tile', .35, 'h'),
    'whitewash': _w('plaster', .4, 'h'),
    # this century
    'alucobond': _w('panel', .2, 'h', _paints('white', 'grey', 'dark')),
    'ceramic_granite': _w('panel', .2, 'h', _paints('white', 'grey', beige=(204, 190, 164))),
    'hpl_wood': _w('panel', .2, 'h'),
    'sandwich': _w('metal', .3, 'c', _paints('white', 'grey', 'blue')),
    'brick_clinker': _w('brick', .5, 'h'),
    'fibre_panel': _w('panel', .25, 'h', _paints('white', 'grey', 'ochre', 'dark')),
    'corrugated': _w('metal', .5, 'hc', _paints('grey', 'blue', 'green', 'white')),
    # plasters of every age (a flat sheet: two takes are enough)
    'plaster_smooth': _w('plaster', .15, 'h', _paints('white', 'cream', 'yellow', 'peach', 'mint', 'grey'), px=512, takes=2),
    'plaster_rough': _w('plaster', .4, 'h', _paints('white', 'cream', 'ochre', 'grey'), px=512, takes=2),
    'plaster_aged': _w('plaster', .3, 'h', _paints('cream', 'yellow', 'ochre', 'pink', 'grey'), px=512),
    # Britain
    'brick_red_brit': _w('brick', .5, 'h'),
    'flint': _w('stone', -.6, 'h'),
    'plaster_roughcast': _w('plaster', .5, 'h', _paints('white', 'grey', cream=(206, 190, 154)), px=512),
    'rubble_stone': _w('stone', -.7, 'h'),
    'sandstone': _w('stone', .6, 'h'),
    'brick_london': _w('brick', .55, 'h'),
    # North America
    'brick_painted': _w('brick', .4, 'h', _paints('white', 'cream', slate=(160, 176, 190))),
    'brick_us': _w('brick', .5, 'h'),
    'brownstone': _w('stone', .4, 'h'),
    'shingle_cedar': _w('wood', .7, 'h'),
    'siding_clapboard': _w('wood', .6, 'h', _paints('white', 'yellow', 'blue', 'green', 'red', 'grey')),
    'siding_vinyl': _w('panel', .5, 'h', _paints('white', 'cream', 'grey', 'blue', 'sage', 'tan')),
    # Central and Western Europe
    # (a fat-jointed brick of 23 courses a sheet)
    'brick_dutch': _w('brick', -.4, 'h', metres=1.8),
    'brick_north_german': _w('brick', .5, 'h'),
    # (the library's frame is a lattice of 37 cm panels at its own 3 m: at 6.4 m a panel is 0.8 m)
    'half_timber': _w('plaster', .3, 'h', metres=6.4),
    'plaster_scratch': _w('plaster', .35, 'h', _paints('white', 'cream', 'ochre', 'grey', green=(176, 192, 168)), px=512),
    'slate_hung': _w('slate', .6, 'h'),
    'rustic': _w('stone', .6, 'h', {'': (196, 192, 182), 'sand': (208, 188, 152)}),
    'granite': _w('stone', .3, 'h'),
    'limestone': _w('stone', .4, 'h'),
    # the Mediterranean
    'med_rubble': _w('stone', -.6, 'h'),
    'travertine': _w('stone', .25, 'h'),
    'stucco_warm': _w('plaster', .3, 'h', _paints('terracotta', 'ochre', 'peach', 'pink', 'sand', 'white'), px=512),
    'azulejo': _w('tile', .15, 'h'),
    # the Swahili coast and the tropics
    'coral_stone': _w('stone', .35, 'h'),
    'mud_plaster': _w('plaster', .4, 'h'),
    # the North
    'boards_tarred': _w('wood', .6, 'h'),
    'boards_vertical': _w('wood', .6, 'h'),
    # anywhere
    'concrete_block': _w('concrete', .5, 'hc'),
    'concrete': _w('concrete', .35, 'hc'),
    'corrugated_rust': _w('metal', .7, 'hc'),
}


def _r(cls, depth, tints=None, px=SIZE):
    return {'cls': cls, 'depth': depth, 'tints': tints, 'px': px}


_ROOF_PAINT = {'red': (112, 38, 32), 'brown': (74, 52, 46), 'green': (40, 84, 62), 'grey': (120, 124, 124)}
# A roof of the library (kind roof_l_<name>): its class, the depth of its relief, its paints.
ROOFS = {
    'bitumen': _r('felt', .3), 'gravel_roof': _r('felt', .5, px=512), 'membrane': _r('plastic', .15, px=512),
    'seam_painted': _r('sheet', .5), 'metal_tile': _r('sheet', .6, dict(_ROOF_PAINT)),
    'profiled': _r('sheet', .5, dict(_ROOF_PAINT)), 'zinc': _r('sheet', .5, px=512), 'copper': _r('sheet', .5, px=512),
    'corrugated_roof': _r('sheet', .6), 'slate_wave': _r('cement', .6), 'polycarbonate': _r('plastic', .4, px=512),
    'clay_tile': _r('clay', .7), 'beaver_tail': _r('clay', .7), 'pantile': _r('clay', .8), 'concrete_tile': _r('clay', .7),
    'slate': _r('slate', .5), 'stone_slate': _r('stone', .7), 'asphalt_shingle': _r('felt', .5), 'cedar_shake': _r('wood', .7),
    'thatch': _r('thatch', .9), 'makuti': _r('thatch', .9), 'turf_roof': _r('thatch', .6),
}
# The take of a subject chosen by eye over the most even one (--choose): a flaking plaster with its
# flakes spread over the sheet, not the one take with none.
TAKES = {('wall', 'plaster_flaking'): 12}
JUDGE = '1'             # change whenever _rate() would say something else of a picture
# Takes that are not what the subject says, by eye.
REJECT = {'wall-brick_silicate-08', 'wall-plaster_aged-08', 'wall-corrugated_rust-13', 'wall-siding_clapboard-05', 'wall-mud_plaster-03',
          'wall-granite-03', 'roof-corrugated_roof-05'}


def subject(name):
    return WALLS[name]['subject'] or name


def picks():
    """What --choose wrote: {'wall': {name: {file, metres, mean}}, 'roof': {...}}."""
    if not PICKS.exists():
        return {'wall': {}, 'roof': {}}
    return json.loads(PICKS.read_text(encoding='utf8'))


def source(cls, name):
    return next(iter(sources(cls, name)), None)


def sources(cls, name):
    """The pictures of a wall or a roof, the first the one its size and its colour are of."""
    row = picks()[cls].get(name)
    return [SOURCE / cls / f for f in (row['file'], *row.get('more', ()))] if row else []


def ready():
    """The library has every chosen picture (it is not in Git: no library, no kinds)."""
    chosen = picks()
    return all(n in chosen[cls] and all((SOURCE / cls / f).exists() for f in (chosen[cls][n]['file'], *chosen[cls][n].get('more', ())))
               for cls, table in (('wall', WALLS), ('roof', ROOFS)) for n in table)


# ---------------------------------------------------------------------------------------------
# The choice
def evenness(path):
    """How uneven a take is (lower is better): the spread of the means of its 64 blocks, the one
    block furthest from the rest (a stain), the spread of their colour."""
    a = np.asarray(Image.open(path).convert('RGB').resize((256, 256), Image.BOX), np.float32) / 255
    blocks = a.reshape(8, 32, 8, 32, 3).mean(axis=(1, 3))
    grey = blocks.mean(axis=2)
    return float(grey.std() + np.abs(grey - np.median(grey)).max() + .5 * (blocks - blocks.mean(axis=(0, 1))).std())


def _linear(a):
    a = np.asarray(a, np.float64) / 255.
    return np.where(a <= .04045, a / 12.92, ((a + .055) / 1.055) ** 2.4)


def _encode(a):
    a = np.clip(a, 0, 1)
    return np.where(a <= .0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - .055) * 255


def courses(path):
    """Brick courses down a picture: the strongest period of its row means (kit_art.courses)."""
    rows = np.asarray(Image.open(path).convert('L'), np.float64).mean(axis=1)
    spectrum = np.abs(np.fft.rfft(rows - rows.mean()))
    return int(np.argmax(spectrum[8:80]) + 8)


def _rate(path):
    """What a take is judged by, for library2d.judged."""
    return {'even': evenness(path), 'courses': courses(path),
            'mean': [float(c) for c in _linear(np.asarray(Image.open(path).convert('RGB').resize((256, 256), Image.BOX))).reshape(-1, 3).mean(axis=0)]}


def _fold(n):
    return n / 2 if n > 50 else n


def others(takes, path, said, spec):
    """The takes that go with the chosen one: about as even, of its scale (a brick's courses) and
    near it in colour, the most even first."""
    first, out = said[str(path)], []
    for t in sorted(takes, key=lambda t: said[str(t)]['even']):
        c = said[str(t)]
        if t == path or t.stem in REJECT or c['even'] > max(1.7 * first['even'], first['even'] + .03):
            continue
        # (a joint lit from above counts twice: 64 courses are 32)
        if spec['cls'] == 'brick' and abs(_fold(c['courses']) - _fold(first['courses'])) > 2:
            continue
        if not spec['tints'] and max(abs(a - b) for a, b in zip(c['mean'], first['mean'])) > .16:
            continue
        out.append(t.name)
    return out[:spec.get('takes', TAKES_EACH) - 1]


def choose():
    """Choose the takes of every subject and write wall_picks.json."""
    jobs = [(str(t),) for cls, table in (('wall', WALLS), ('roof', ROOFS)) for name, spec in table.items()
            for t in sorted((SOURCE / cls).glob(f"{cls}-{spec.get('subject') or name}-[0-9][0-9].png"))]
    said = {job[0]: c for job, c in zip(jobs, library2d.judged('wall', JUDGE, _rate, jobs))}
    manifest = {}
    for line in (SOURCE / 'manifest.jsonl').read_text(encoding='utf8').splitlines():
        row = json.loads(line)
        if row['class'] in ('wall', 'roof'):
            manifest[(row['class'], row['key'])] = row['metres']
    out = {'wall': {}, 'roof': {}}
    for cls, table in (('wall', WALLS), ('roof', ROOFS)):
        for name, spec in table.items():
            sub = spec.get('subject') or name
            takes = sorted((SOURCE / cls).glob(f'{cls}-{sub}-[0-9][0-9].png'))
            want = TAKES.get((cls, sub))
            path = takes[want] if want is not None else min((t for t in takes if t.stem not in REJECT), key=lambda t: said[str(t)]['even'])
            metres = spec.get('metres') or manifest[(cls, sub)]
            if spec['cls'] == 'brick':
                # the courses say what a repeat is, where they agree with the library within a third
                counted = round(said[str(path)]['courses'] * BRICK_COURSE, 2)
                if abs(counted - metres) < metres / 3:
                    metres = counted
            mean = _encode(_linear(np.asarray(Image.open(path).convert('RGB'))).reshape(-1, 3).mean(axis=0))
            out[cls][name] = {'file': path.name, 'metres': metres, 'mean': [int(round(c)) for c in mean],
                              'more': others(takes, path, said, spec)}
    PICKS.write_text(json.dumps(out, indent=1, sort_keys=True) + '\n', encoding='utf8', newline='\n')
    return out


# ---------------------------------------------------------------------------------------------
# The kinds
def _kinds(cls, table, prefixes, takes):
    chosen, out = picks()[cls], {}
    for name, spec in table.items():
        row = chosen.get(name)
        if not row:
            continue
        for prefix in prefixes(spec):
            for tint, rgb in (spec['tints'] or {None: None}).items():
                kind = prefix + name + ('_' + tint if tint else '')
                for take in range(1 + (len(row.get('more', ())) if takes else 0)):
                    out[library2d.kind(kind, take + 1)] = (library2d.kind(TEXTURE[cls] + name, take + 1), rgb, row['metres'], spec['cls'],
                                                           tuple(rgb or row['mean']))
    return out


TEXTURE = {'wall': 'wl_', 'roof': 'rl_'}


def wall_kinds(takes=True):
    """kind -> (texture, sRGB paint or None, metres a repeat, class, the flat colour far away).
    A kind's other takes are kinds of their own, <kind>_2 and _3 (takes=False: without them)."""
    return _kinds('wall', WALLS, lambda spec: [p for role, p in (('h', 'hw_l_'), ('c', 'clad_o_l_')) if role in spec['roles']], takes)


def roof_kinds(takes=True):
    return _kinds('roof', ROOFS, lambda spec: ['roof_l_'], takes)


def textures():
    """texture -> (class, has paints): what build() writes, <texture>.color.png and .normal.png."""
    chosen, out = picks(), {}
    for cls, table in (('wall', WALLS), ('roof', ROOFS)):
        for n, s in table.items():
            for take in range(1 + len(chosen[cls].get(n, {}).get('more', ()))):
                out[library2d.kind(TEXTURE[cls] + n, take + 1)] = (s['cls'], bool(s['tints']))
    return out


def takes_of():
    """{kind: how many takes it has}, those with one left out (wall_lib.lua's `takes`)."""
    out = {}
    for cls, kinds in (('wall', wall_kinds(False)), ('roof', roof_kinds(False))):
        for kind, row in kinds.items():
            n = 1 + len(picks()[cls][row[0][3:]].get('more', ()))
            if n > 1:
                out[kind] = n
    return out


def normal(grey, depth):
    """A tangent normal map off a picture's light and dark, wrapping at its edges (paving_art's:
    green follows the height down the rows)."""
    h = np.asarray(grey.filter(ImageFilter.GaussianBlur(1.2)), np.float32) / 255
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * depth * 6
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * depth * 6
    n = np.dstack([-dx, dy, np.ones_like(h)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    return Image.fromarray(((n * .5 + .5) * 255).astype(np.uint8), 'RGB')


def maps(cls, name, path=None):
    """(colour, normal) of one wall or roof as the game wants it: a painted one grey with a linear
    mean of GREY (its stains keep their hue where `chroma` says), a wall upside down (its v runs
    up), a roof as photographed (its v runs down the slope from the ridge)."""
    spec = (WALLS if cls == 'wall' else ROOFS)[name]
    colour = Image.open(path or source(cls, name)).convert('RGB').resize((spec['px'], spec['px']), Image.LANCZOS)
    half = min(NORMAL, spec['px'])
    bump = normal(colour.convert('L').resize((half, half), Image.LANCZOS), spec['depth'])
    if spec['tints']:
        lin = _linear(np.asarray(colour))
        grey = lin @ np.array([.2126, .7152, .0722])
        if spec.get('chroma'):
            lin = lin * (GREY / grey.mean())
        else:
            lin = np.repeat((grey * GREY / grey.mean())[..., None], 3, axis=2)
        colour = Image.fromarray(_encode(lin).astype(np.uint8), 'RGB')
    if cls == 'wall':
        colour, bump = colour.transpose(Image.FLIP_TOP_BOTTOM), bump.transpose(Image.FLIP_TOP_BOTTOM)
    return colour, bump


def build(real):
    """wl_<name>.color.png / .normal.png of every wall and rl_<name> of every roof in `real`.
    Without the library, nothing."""
    if not ready():
        return False
    from concurrent.futures import ProcessPoolExecutor
    real = Path(real)
    with ProcessPoolExecutor(library2d.WORKERS) as pool:
        for future in [pool.submit(write, real, cls, name) for cls, table in (('wall', WALLS), ('roof', ROOFS)) for name in table]:
            future.result()
    (real / 'wall_lib.version').write_text(VERSION)
    return True


def write(real, cls, name):
    """The maps of every take of one wall or roof."""
    for take, path in enumerate(sources(cls, name)):
        colour, bump = maps(cls, name, path)
        texture = library2d.kind(TEXTURE[cls] + name, take + 1)
        colour.save(real / f'{texture}.color.png', compress_level=1)
        bump.save(real / f'{texture}.normal.png', compress_level=1)


# ---------------------------------------------------------------------------------------------
# Who builds of what. Words are 'name weight' as kit.lua's and houses.lua's own lists.
# Blocks of flats (kit.lua): a style's lists by the look's block ('*': every block that has no row
# of its own). A word is a wall's kind without 'hw_'. The Soviet panel series keeps its panels
# (they are mapped a bay and a floor a sheet); its flats' insulation and balconies take the
# library's.
_SCRATCH = 'l_plaster_scratch_white 2 l_plaster_scratch_cream 2 l_plaster_scratch_ochre 1 l_plaster_scratch_grey 1 l_plaster_scratch_green 1'
_PATCH = ('l_insulation_patch_cream 2 l_insulation_patch_peach 2 l_insulation_patch_yellow 2 l_insulation_patch_white 2 '
          'l_insulation_patch_pink 1 l_insulation_patch_mint 1')
_SMOOTH = 'l_plaster_smooth_white 2 l_plaster_smooth_cream 2 l_plaster_smooth_yellow 1 l_plaster_rough_white 1 l_plaster_rough_cream 1 l_plaster_rough_ochre 1'
_WARM = ('l_stucco_warm_ochre 3 l_stucco_warm_terracotta 2 l_stucco_warm_peach 2 l_stucco_warm_sand 2 l_stucco_warm_pink 1 l_stucco_warm_white 1 '
         'l_plaster_aged_ochre 2 l_plaster_aged_yellow 1')
# A block's own south, where its walls are others: block -> (latitude it lies below, longitude it lies
# west of or None, its row in KIT), the first that holds. Germany's and the Low Countries' brick ends
# at the Ardennes; Provence and the Adriatic are the Mediterranean's; California and Arizona are stucco.
BELTS = {'western': ((45.3, None, 'western-south'), (50.2, None, 'western-middle')),
         'central': ((45.5, 19.6, 'western-south'),),
         'north-america': ((42.0, -103.0, 'southwest'), (33.0, None, 'southwest'))}
KIT = {
    'panel': {'postsoviet': {'parapet': 'l_siding_plastic 3 l_panel_tile 1 l_corrugated_white 1', 'patch': _PATCH,
                             'plinthWall': 'l_panel_pebble 1 l_panel_smooth 1'},
              '*': {'patch': _PATCH}},
    'brick': {'postsoviet': {'walls': 'l_brick_silicate 4 l_brick_yellow 3 l_brick_red 3 l_brick_old 1', 'parapet': 'l_siding_plastic 3 l_panel_tile 1', 'patch': _PATCH, 'plinthWall': 'l_tile_metro 1 l_panel_pebble 1 l_granite 1', 'graffiti': 'l_graffiti_wall 1'},
              '*': {'patch': _PATCH}},
    'low': {'postsoviet': {'walls': 'l_plaster_flaking_cream 3 l_plaster_flaking_yellow 3 l_plaster_flaking_grey 2 l_plaster_flaking_pink 1 '
                                    'l_shell_limestone 1 l_siding_plastic 2 l_brick_painted_white 1 l_brick_silicate 3 l_brick_red 2 l_brick_old 2 '
                                    'l_plaster_aged_cream 2 l_plaster_aged_yellow 2 l_plaster_aged_grey 1',
                           'plinthWall': 'l_cinder_block 1', 'graffiti': 'l_graffiti_wall 1'},
            'africa': {'walls': 'l_coral_stone 6 l_mud_plaster 2 l_concrete_block 3'},
            '*': {'walls': 'l_concrete_block 3 l_brick_painted_white 2 l_brick_painted_cream 2 l_plaster_flaking_cream 2 l_plaster_flaking_yellow 1 '
                    'l_brick_red 2 l_plaster_aged_cream 2 l_plaster_aged_grey 1'}},
    'oldtown': {'*': {'walls': 'l_plaster_flaking_yellow 3 l_plaster_flaking_cream 3 l_plaster_flaking_pink 2 l_plaster_flaking_grey 1 '
                               'l_plaster_aged_yellow 3 l_plaster_aged_cream 2 l_plaster_aged_ochre 2 l_plaster_aged_pink 2 l_rustic_sand 1 l_brick_old 2',
                      'plinthWall': 'l_rustic 2 l_granite 1', 'graffiti': 'l_graffiti_wall 1'}},
    'modern': {'*': {'walls': 'l_alucobond_white 3 l_alucobond_grey 3 l_alucobond_dark 1 l_ceramic_granite_white 3 l_ceramic_granite_beige 2 '
                              'l_ceramic_granite_grey 2 l_hpl_wood 1 l_brick_clinker 3 l_fibre_panel_white 2 l_fibre_panel_grey 2 l_fibre_panel_ochre 1 l_fibre_panel_dark 1 '
                              'l_plaster_smooth_white 2 l_plaster_smooth_cream 1 l_plaster_smooth_grey 1',
                     'plinthWall': 'l_ceramic_granite_grey 1 l_brick_clinker 1 l_granite 1',
                     'parapet': 'l_alucobond_white 1 l_alucobond_grey 1 l_hpl_wood 1 l_ceramic_granite_white 1'}},
    'british': {'*': {'walls': 'l_brick_red_brit 5 l_brick_painted_white 1 l_brick_painted_cream 1 l_plaster_roughcast_cream 2 '
                               'l_plaster_roughcast_white 1 l_sandstone 3 l_flint 1 l_rubble_stone 1 l_brick_london 5 l_limestone 1',
                      'plinthWall': 'l_sandstone 1 l_rubble_stone 1 l_rustic 1'}},
    'american': {'*': {'walls': 'l_brick_painted_white 3 l_brick_painted_cream 2 l_brick_painted_slate 1 l_siding_clapboard_white 1 '
                                'l_siding_clapboard_grey 1 l_siding_vinyl_cream 1 l_brick_clinker 1 l_brick_us 7 l_brownstone 4 l_limestone 3',
                       'plinthWall': 'l_brownstone 1 l_limestone 1 l_granite 1'},
                 # (`only`: these in place of the style's own lists, not beside them)
                 'southwest': {'walls': 'l_plaster_smooth_white 3 l_plaster_smooth_cream 3 l_plaster_scratch_white 2 l_plaster_scratch_cream 2 '
                                        'l_plaster_scratch_grey 1 l_brick_painted_white 1 l_brick_us 1 ' + _WARM,
                               'plinthWall': 'l_limestone 1 l_travertine 1', 'only': '1'}},
    'euro': {'western': {'walls': 'l_brick_dutch 3 l_brick_north_german 3 l_brick_clinker 1 l_slate_hung 1 l_sandstone 2 l_half_timber 1 l_limestone 4 l_brick_red 1 '
                                  + _SMOOTH + ' ' + _SCRATCH, 'plinthWall': 'l_sandstone 1 l_rustic 2 l_granite 1'},
             'western-middle': {'walls': 'l_sandstone 2 l_rustic_sand 1 l_half_timber 1 l_limestone 5 l_slate_hung 1 l_plaster_aged_ochre 1 '
                                         + _SMOOTH + ' ' + _SCRATCH, 'plinthWall': 'l_sandstone 1 l_rustic 2 l_granite 1'},
             'western-south': {'walls': 'l_limestone 3 l_travertine 1 l_med_rubble 1 l_plaster_smooth_cream 2 l_plaster_smooth_yellow 1 ' + _WARM,
                               'plinthWall': 'l_travertine 1 l_med_rubble 1 l_limestone 2'},
             'central': {'walls': 'l_plaster_flaking_cream 2 l_plaster_flaking_yellow 1 l_brick_north_german 1 l_sandstone 1 l_plaster_aged_yellow 2 '
                                  'l_plaster_aged_ochre 1 l_rustic_sand 1 ' + _SMOOTH + ' ' + _SCRATCH, 'plinthWall': 'l_rustic 2 l_granite 1'},
             'nordic': {'walls': 'l_brick_north_german 4 l_brick_clinker 2 l_brick_painted_white 1 l_brick_red 2 ' + _SMOOTH + ' ' + _SCRATCH,
                        'plinthWall': 'l_granite 1 l_rustic 1'},
             '*': {'walls': _SMOOTH + ' ' + _SCRATCH}},
    'med': {'africa': {'walls': 'l_coral_stone 6 l_mud_plaster 1 l_travertine 1'},
            # (tiled fronts are Portugal's, Puebla's and Bahia's: the look knows Latin America, not a country of the south)
            'latin': {'walls': 'l_travertine 1 l_azulejo 2 ' + _WARM, 'plinthWall': 'l_travertine 1 l_azulejo 1'},
            '*': {'walls': 'l_travertine 3 l_med_rubble 3 l_limestone 2 ' + _WARM, 'plinthWall': 'l_travertine 1 l_med_rubble 1 l_limestone 1'}},
}
# The generator's facade a far tile draws for a library wall (kit.lua M.far): the nearest in colour.
FAR = {
    'plaster_flaking_cream': 'pls_cream', 'plaster_flaking_yellow': 'pls_yellow', 'plaster_flaking_grey': 'pls_grey',
    'plaster_flaking_pink': 'pls_peach', 'shell_limestone': 'pls_yellow', 'siding_plastic': 'pls_cream',
    'brick_painted_white': 'brk_white', 'brick_painted_cream': 'pls_cream', 'brick_painted_slate': 'pls_grey',
    'coral_stone': 'pls_cream', 'mud_plaster': 'pls_d_adobe', 'concrete_block': 'pls_grey',
    'alucobond_white': 'pls_d_new', 'alucobond_grey': 'off_grey', 'alucobond_dark': 'off_ribbon_dark',
    'ceramic_granite_white': 'pls_d_new', 'ceramic_granite_beige': 'pls_cream', 'ceramic_granite_grey': 'off_grey',
    'hpl_wood': 'brk_d_vic', 'brick_clinker': 'brk_d_dark', 'brick_red_brit': 'brk_d_vic',
    'plaster_roughcast_cream': 'pls_d_dash', 'plaster_roughcast_white': 'pls_d_white', 'sandstone': 'pls_d_ashlar',
    'flint': 'brk_d_dark', 'rubble_stone': 'pls_grey', 'siding_clapboard_white': 'pls_d_white', 'siding_clapboard_grey': 'pls_grey',
    'siding_vinyl_cream': 'pls_cream', 'brick_dutch': 'brk_d_dark', 'brick_north_german': 'brk_d_vic', 'slate_hung': 'brk_d_dark',
    'half_timber': 'pls_d_white', 'plaster_scratch_white': 'pls_d_white', 'plaster_scratch_cream': 'pls_cream',
    'plaster_scratch_ochre': 'pls_yellow', 'plaster_scratch_grey': 'pls_grey', 'plaster_scratch_green': 'pls_green',
    'travertine': 'pls_d_ashlar', 'med_rubble': 'pls_d_euro_warm',
    'brick_silicate': 'brk_white', 'brick_yellow': 'pls_yellow', 'brick_red': 'brk_d_vic', 'brick_old': 'pls_yellow',
    'brick_london': 'brk_d_dark', 'brick_us': 'brk_d_vic', 'brownstone': 'brk_d_vic', 'limestone': 'pls_d_ashlar',
    'rustic_sand': 'pls_d_ashlar', 'azulejo': 'pls_grey',
    'plaster_aged_cream': 'pls_cream', 'plaster_aged_yellow': 'pls_yellow', 'plaster_aged_ochre': 'pls_yellow',
    'plaster_aged_pink': 'pls_peach', 'plaster_aged_grey': 'pls_grey',
    'plaster_smooth_white': 'pls_d_white', 'plaster_smooth_cream': 'pls_cream', 'plaster_smooth_yellow': 'pls_yellow',
    'plaster_smooth_grey': 'pls_grey', 'plaster_rough_white': 'pls_d_white', 'plaster_rough_cream': 'pls_cream',
    'plaster_rough_ochre': 'pls_yellow', 'fibre_panel_white': 'pls_d_new', 'fibre_panel_grey': 'off_grey',
    'fibre_panel_ochre': 'pls_yellow', 'fibre_panel_dark': 'off_ribbon_dark', 'stucco_warm_ochre': 'pls_yellow',
    'stucco_warm_terracotta': 'pls_peach', 'stucco_warm_peach': 'pls_peach', 'stucco_warm_sand': 'pls_cream',
    'stucco_warm_pink': 'pls_peach', 'stucco_warm_white': 'pls_d_white',
}
# Houses (houses.lua): what a style's walls and roofs gain, as its own words (a wall without 'hw_',
# a roof without 'roof_'); flat: the kind of its flat roof.
HOUSES = {
    'ua_khata': ('l_limewash 6 l_limewash_blue 2 l_whitewash 3', 'l_slate_wave 5 l_thatch 1 l_seam_painted 1 l_metal_tile_brown 1'),
    'ua_wood': ('l_log 3 l_plank_green 3 l_plank_blue 2 l_plank_brown 2 l_plank_ochre 1 l_plank_white 1', 'l_slate_wave 5 l_seam_painted 2 l_metal_tile_green 1'),
    'ua_brick': ('l_shell_limestone 2 l_plaster_flaking_cream 1 l_plaster_flaking_grey 1 l_brick_silicate 3 l_brick_red 2 l_brick_yellow 1 l_brick_old 1', 'l_slate_wave 4 l_metal_tile_red 2 l_metal_tile_brown 2 l_profiled_red 1'),
    'ua_cottage': ('l_siding_vinyl_cream 1 l_siding_plastic 1 l_plaster_rough_cream 2 l_plaster_rough_ochre 1 l_plaster_smooth_peach 1 l_brick_yellow 1', 'l_metal_tile_red 4 l_metal_tile_brown 4 l_metal_tile_green 2 l_asphalt_shingle 1'),
    'ua_unfinished': ('l_shell_limestone 3 l_cinder_block 3', 'l_metal_tile_brown 2 l_slate_wave 2'),
    'ru_izba': ('l_log 5 l_plank_green 2 l_plank_blue 2 l_plank_ochre 1', 'l_seam_painted 3 l_slate_wave 4'),
    'bal_wood': ('l_plank_ochre 2 l_plank_green 1 l_boards_vertical 1 l_brick_silicate 1', 'l_slate_wave 3 l_seam_painted 1 l_clay_tile 1'),
    'cau_stone': ('l_rubble_stone 2 l_shell_limestone 2 l_limestone 1', 'l_corrugated_roof 2 l_seam_painted 2'),
    'ca_mud': ('l_mud_plaster 4 l_limewash 2 l_whitewash 1', 'l_slate_wave 3 l_corrugated_roof 2'),
    'mn_wood': ('l_log 2 l_plank_green 1 l_plank_blue 1', 'l_corrugated_roof 3'),
    'ce_cube': ('l_plaster_scratch_grey 3 l_plaster_scratch_ochre 2 l_plaster_scratch_green 1 l_plaster_aged_grey 1 l_plaster_aged_ochre 1', 'l_concrete_tile 2 l_beaver_tail 1'),
    'ce_village': ('l_plaster_scratch_white 2 l_plaster_scratch_cream 2 l_plaster_flaking_cream 1 l_plaster_aged_cream 1 l_plaster_aged_yellow 1 l_whitewash 1', 'l_beaver_tail 4 l_clay_tile 3 l_concrete_tile 1'),
    'ce_new': ('l_plaster_scratch_white 3 l_plaster_scratch_cream 2 l_brick_clinker 1 l_plaster_smooth_white 2 l_plaster_smooth_cream 1 l_plaster_smooth_yellow 1', 'l_concrete_tile 3 l_clay_tile 2 l_metal_tile_brown 1'),
    'bk_unfinished': ('l_concrete_block 2', 'l_clay_tile 3 l_pantile 2'),
    'bk_render': ('l_med_rubble 2 l_plaster_aged_cream 2 l_plaster_aged_ochre 1', 'l_pantile 3 l_clay_tile 3'),
    'we_render': ('l_plaster_scratch_white 4 l_plaster_scratch_cream 3 l_plaster_scratch_ochre 1 l_plaster_rough_white 2 l_plaster_rough_cream 2 l_plaster_rough_ochre 1', 'l_clay_tile 3 l_beaver_tail 3 l_concrete_tile 2 l_slate 1'),
    'we_brick': ('l_brick_dutch 5 l_brick_north_german 4 l_brick_clinker 2 l_brick_painted_white 1 l_brick_red 1', 'l_clay_tile 4 l_concrete_tile 2 l_thatch 1'),
    'we_timber': ('l_half_timber 7', 'l_beaver_tail 5 l_clay_tile 2 l_slate 1'),
    'we_stone': ('l_sandstone 3 l_rubble_stone 3 l_med_rubble 1 l_limestone 4 l_granite 1', 'l_slate 3 l_clay_tile 2 l_stone_slate 2'),
    'we_slate': ('l_slate_hung 5', 'l_slate 6'),
    'al_chalet': ('l_boards_tarred 3 l_shingle_cedar 1', 'l_cedar_shake 2 l_stone_slate 2 l_concrete_tile 1'),
    'we_modern': ('l_hpl_wood 1 l_boards_tarred 1 l_plaster_scratch_white 2 l_brick_clinker 1 l_plaster_smooth_white 2 l_fibre_panel_dark 1 l_fibre_panel_grey 1', 'l_zinc 2 l_concrete_tile 2', 'l_gravel_roof'),
    'uk_brick': ('l_brick_red_brit 6 l_brick_painted_white 1 l_brick_london 4', 'l_slate 6 l_concrete_tile 4'),
    'uk_dash': ('l_plaster_roughcast_cream 5 l_plaster_roughcast_white 3 l_plaster_roughcast_grey 2', 'l_concrete_tile 5 l_slate 4'),
    'uk_stone': ('l_sandstone 4 l_rubble_stone 4 l_flint 3', 'l_slate 4 l_stone_slate 5'),
    'uk_cottage': ('l_flint 3 l_half_timber 1 l_brick_painted_white 2', 'l_thatch 5 l_stone_slate 2 l_slate 1'),
    'nd_wood': ('l_boards_vertical 7 l_siding_clapboard_white 2 l_siding_clapboard_yellow 2', 'l_concrete_tile 3 l_clay_tile 2 l_zinc 1 l_turf_roof 1'),
    'nd_dark': ('l_boards_tarred 7', 'l_turf_roof 2 l_zinc 2 l_slate 1'),
    'nd_brick': ('l_brick_north_german 3 l_brick_painted_white 1 l_brick_red 2', 'l_clay_tile 3 l_thatch 1'),
    'nd_iceland': ('l_corrugated_white 2 l_corrugated_blue 1 l_corrugated_green 1', 'l_turf_roof 2 l_corrugated_roof 3'),
    'md_render': ('l_stucco_warm_ochre 3 l_stucco_warm_terracotta 2 l_stucco_warm_peach 2 l_stucco_warm_sand 2 l_stucco_warm_white 2', 'l_pantile 7'),
    'md_stone': ('l_med_rubble 6 l_travertine 1 l_limestone 3', 'l_pantile 6'),
    'md_white': ('l_whitewash 6', 'l_pantile 4'),
    'md_unfinished': ('l_concrete_block 3', 'l_pantile 3'),
    'md_basalt': ('l_whitewash 2', 'l_pantile 4'),
    'us_siding': ('l_siding_vinyl_white 4 l_siding_vinyl_cream 3 l_siding_vinyl_grey 3 l_siding_vinyl_blue 2 l_siding_vinyl_sage 2 l_siding_vinyl_tan 2 '
                  'l_siding_clapboard_white 3 l_siding_clapboard_yellow 1 l_siding_clapboard_blue 1 l_siding_clapboard_green 1 l_siding_clapboard_red 1',
                  'l_asphalt_shingle 9 l_cedar_shake 1'),
    'us_brick': ('l_brick_painted_white 3 l_brick_painted_cream 1 l_brick_painted_slate 1 l_brick_us 6', 'l_asphalt_shingle 7'),
    'us_stucco': ('l_stucco_warm_sand 3 l_stucco_warm_peach 2 l_stucco_warm_white 2', 'l_asphalt_shingle 2 l_pantile 3'),
    'us_adobe': ('l_mud_plaster 3', ''),
    'us_shingle': ('l_shingle_cedar 7 l_siding_clapboard_white 2 l_siding_clapboard_grey 2', 'l_cedar_shake 5 l_asphalt_shingle 3'),
    'us_cabin': ('l_log 5 l_shingle_cedar 1 l_boards_tarred 1', 'l_cedar_shake 3 l_profiled_green 2 l_asphalt_shingle 1'),
    'la_block': ('l_concrete_block 3', 'l_corrugated_roof 3'),
    'la_unfinished': ('l_concrete_block 4 l_concrete 1', 'l_corrugated_roof 3'),
    'la_colonial': ('l_stucco_warm_ochre 2 l_stucco_warm_terracotta 2 l_stucco_warm_pink 1 l_plaster_aged_yellow 1', 'l_pantile 6'),
    'la_adobe': ('l_mud_plaster 4', 'l_pantile 3 l_corrugated_roof 2 l_thatch 1'),
    'la_wood': ('l_siding_clapboard_blue 1 l_siding_clapboard_green 1', 'l_corrugated_roof 4'),
    'cn_tile': ('l_tile_metro 3 l_panel_tile 3', ''),
    'in_pucca': ('l_plaster_aged_pink 1 l_plaster_aged_yellow 1 l_plaster_aged_cream 1', 'l_corrugated_roof 2'),
    'in_brick': ('', 'l_corrugated_roof 2'),
    'in_kutcha': ('l_mud_plaster 4', 'l_thatch 3 l_corrugated_roof 2'),
    'hm_stone': ('l_rubble_stone 4', 'l_stone_slate 3 l_corrugated_roof 2'),
    'se_wood': ('', 'l_corrugated_roof 3 l_makuti 2'),
    'se_block': ('l_concrete_block 1 l_plaster_aged_cream 1 l_plaster_aged_grey 1', 'l_corrugated_roof 3'),
    'se_bamboo': ('', 'l_makuti 6'),
    'me_stone': ('l_travertine 2 l_med_rubble 2 l_limestone 4', ''),
    'me_mud': ('l_mud_plaster 5', ''),
    'me_unfinished': ('l_concrete_block 5 l_concrete 1', ''),
    'af_block': ('l_concrete_block 5', 'l_corrugated_roof 6'),
    'af_brick': ('l_brick_red 2', 'l_corrugated_roof 4 l_thatch 1'),
    'af_mud': ('l_mud_plaster 6', 'l_thatch 3 l_makuti 3 l_corrugated_roof 2'),
    'af_shack': ('l_corrugated_rust 6', 'l_corrugated_roof 5'),
    'zb_coral': ('l_coral_stone 7 l_mud_plaster 1', 'l_makuti 7 l_corrugated_roof 3'),
    'za_suburb': ('l_brick_red 2 l_plaster_rough_cream 1', 'l_concrete_tile 4'),
    'au_weatherboard': ('l_siding_clapboard_white 4 l_siding_clapboard_yellow 1 l_siding_clapboard_green 1', 'l_corrugated_roof 5 l_concrete_tile 1'),
    'au_brick': ('l_brick_red 2 l_brick_us 1', 'l_concrete_tile 4 l_clay_tile 2'),
}
# Outbuildings (generator.lua BLD.SMALL: the post-Soviet yard's, and any place without a style of
# houses): what a use's walls and roofs gain, as whole kinds.
SMALL = {
    'garage': ('clad_o_l_cinder_block 3 clad_o_l_garage_metal_green 2 clad_o_l_garage_metal_brown 2 clad_o_l_garage_metal_grey 2 '
               'clad_o_l_garage_metal_blue 1 clad_o_l_corrugated_rust 1', 'roof_l_bitumen 5 roof_l_slate_wave 2 roof_l_corrugated_roof 1'),
    'garages': ('clad_o_l_cinder_block 3 clad_o_l_concrete_block 1 clad_o_l_concrete 1 clad_o_l_garage_metal_green 2 clad_o_l_garage_metal_brown 1 '
                'clad_o_l_garage_metal_grey 1', 'roof_l_bitumen 5 roof_l_slate_wave 1'),
    'shed': ('clad_o_l_corrugated_green 1 clad_o_l_corrugated_grey 1 clad_o_l_corrugated_rust 2 clad_o_l_cinder_block 1 clad_o_l_garage_metal_grey 1', 'roof_l_slate_wave 3 roof_l_corrugated_roof 2 roof_l_bitumen 1'),
    'hut': ('', 'roof_l_slate_wave 3 roof_l_seam_painted 1'),
    'toilets': ('clad_o_l_cinder_block 2', 'roof_l_slate_wave 2'),
    'kiosk': ('clad_o_l_sandwich_white 2 clad_o_l_sandwich_blue 1', 'roof_l_profiled_grey 2 roof_l_polycarbonate 1'),
    'barn': ('clad_o_l_cinder_block 2 clad_o_l_concrete_block 1 clad_o_l_corrugated_rust 1', 'roof_l_slate_wave 4 roof_l_corrugated_roof 2 roof_l_profiled_grey 1'),
}
# A works' shed, a warehouse, a factory: three of five take the library's cladding.
INDUSTRIAL = ('clad_o_l_corrugated_grey 2 clad_o_l_corrugated_blue 1 clad_o_l_corrugated_white 1 clad_o_l_sandwich_white 3 clad_o_l_sandwich_grey 3 clad_o_l_sandwich_blue 1 clad_o_l_corrugated_rust 1 '
              'clad_o_l_concrete_block 1 clad_o_l_cinder_block 1 clad_o_l_concrete 2')
INDUSTRIAL_SHARE = 3
# Roofs by the look's block (generator.lua BLD.spec's names): what the pitched roofs of its
# buildings gain (BLD.region's `roofs`), and the flat roofs of its blocks (the kit's felt and the
# plain lid): {roofs, flat roofs, the flat roofs of a block of this century and of a works' shed}.
_FLAT, _NEW = 'roof_l_bitumen 5 roof_l_gravel_roof 2 roof_l_membrane 1', 'roof_l_membrane 3 roof_l_gravel_roof 3 roof_l_bitumen 2 roof_l_profiled_grey 1'
BLOCKS = {
    'postsoviet': ('roof_l_slate_wave 6 roof_l_seam_painted 3 roof_l_metal_tile_red 2 roof_l_metal_tile_brown 2 roof_l_zinc 1',
                   'roof_l_bitumen 8 roof_l_gravel_roof 1', _NEW),
    'nordic': ('roof_l_concrete_tile 3 roof_l_clay_tile 2 roof_l_zinc 2 roof_l_copper 1 roof_l_slate 1', _FLAT, _NEW),
    'british': ('roof_l_slate 6 roof_l_concrete_tile 3 roof_l_stone_slate 1', _FLAT, _NEW),
    'western': ('roof_l_clay_tile 4 roof_l_beaver_tail 3 roof_l_slate 2 roof_l_zinc 2 roof_l_copper 1', _FLAT, _NEW),
    'central': ('roof_l_beaver_tail 4 roof_l_clay_tile 4 roof_l_concrete_tile 1 roof_l_copper 1 roof_l_seam_painted 1', _FLAT, _NEW),
    'mediterranean': ('roof_l_pantile 8 roof_l_clay_tile 1', _FLAT, _NEW),
    'north-america': ('roof_l_asphalt_shingle 7 roof_l_cedar_shake 1 roof_l_profiled_grey 1', _FLAT, _NEW),
    'latin': ('roof_l_pantile 3 roof_l_corrugated_roof 3', _FLAT, _NEW),
    'east-asia': ('roof_l_concrete_tile 2 roof_l_profiled_grey 2', _FLAT, _NEW),
    'south-asia': ('roof_l_corrugated_roof 4 roof_l_clay_tile 1', _FLAT, _NEW),
    'southeast-asia': ('roof_l_corrugated_roof 4 roof_l_makuti 1', _FLAT, _NEW),
    'middle-east': ('roof_l_corrugated_roof 1', _FLAT, _NEW),
    'africa': ('roof_l_corrugated_roof 6 roof_l_makuti 1 roof_l_thatch 1', _FLAT, _NEW),
    'oceania': ('roof_l_corrugated_roof 3 roof_l_concrete_tile 3', _FLAT, _NEW),
    'general': ('', _FLAT, _NEW),
}


def words(spec):
    return [name for name, _ in (pair.split(' ') for pair in _pairs(spec))]


def _pairs(spec):
    parts = spec.split()
    return [f'{parts[k]} {parts[k + 1]}' for k in range(0, len(parts), 2)]


def used():
    """Every kind the tables above name (the unit test: each is a kind fast_style knows)."""
    out = set()
    for style in KIT.values():
        for lists in style.values():
            for key, spec in lists.items():
                if key != 'only':
                    out.update('hw_' + w for w in words(spec))
    for row in HOUSES.values():
        out.update('hw_' + w for w in words(row[0]))
        out.update('roof_' + w for w in words(row[1]))
        if len(row) > 2:
            out.add('roof_' + row[2])
    for walls, roofs in SMALL.values():
        out.update(words(walls) + words(roofs))
    out.update(words(INDUSTRIAL))
    for row in BLOCKS.values():
        for spec in row:
            out.update(words(spec))
    return out


def lua_text():
    """wall_lib.lua: the kinds with their metres, and who builds of what."""
    def q(s):
        return "'" + s + "'"
    walls, roofs = wall_kinds(False), roof_kinds(False)
    last = list(textures())[-1]
    lines = [
        '-- Generated by earthng/wall_art.py --lua: do not edit.',
        "-- A region's walls and roofs from the picture library. walls, roofs: kind = metres a repeat.",
        "-- kit: a style of kit.lua -> the look's block ('*': any other) -> what its lists gain, as words",
        "-- (a wall's kind without 'hw_'; `only`: in place of the style's own); belts: a block's own south, as",
        "-- rows of kit; far: the generator's facade a far tile draws for a word.",
        "-- houses: a style of houses.lua -> {walls, roofs[, flat roof]} in its own words. small: a use of",
        "-- BLD.SMALL -> {walls, roofs} as kinds. industrial: a shed's cladding, `share` of five. blocks: the",
        "-- look's block -> {pitched roofs, flat roofs, flat roofs of this century's blocks and of sheds}.",
        '-- takes: a kind -> its pictures, <kind>, <kind>_2 ...: a quarter of a town draws one (volumes.lua).',
        'return {',
        f'  version = {VERSION},',
        # (the last map built: a planet built before it reads as one without the library)
        f"  art = '/e2r_stream/fast-art/v10/real/{last}.color.dds',",
        '  walls = {',
        *[f'    {k} = {v[2]:g},' for k, v in sorted(walls.items())],
        '  },',
        '  roofs = {',
        *[f'    {k} = {v[2]:g},' for k, v in sorted(roofs.items())],
        '  },',
        '  takes = {' + ', '.join(f'{k} = {n}' for k, n in sorted(takes_of().items())) + '},',
        '  kit = {',
    ]
    for style, blocks in KIT.items():
        lines.append(f'    {style} = {{')
        for block, lists in blocks.items():
            lines.append(f"      ['{block}'] = {{" + ', '.join(f'{key} = {q(spec)}' for key, spec in lists.items()) + '},')
        lines.append('    },')
    lines += ['  },', '  belts = {']
    for block, rows in BELTS.items():
        lines.append(f"    ['{block}'] = {{" + ', '.join(f"{{lat = {lat:g}, " + (f'lon = {lon:g}, ' if lon is not None else '') + f"row = '{row}'}}"
                                                         for lat, lon, row in rows) + '},')
    lines += ['  },', '  far = {', *[f'    l_{k} = {q(v)},' for k, v in sorted(FAR.items())], '  },', '  houses = {']
    for style, row in HOUSES.items():
        lines.append(f'    {style} = {{' + ', '.join(q(s) for s in row) + '},')
    lines += ['  },', '  small = {']
    for use, row in SMALL.items():
        lines.append(f'    {use} = {{' + ', '.join(q(s) for s in row) + '},')
    lines += ['  },', f'  industrial = {q(INDUSTRIAL)}, share = {INDUSTRIAL_SHARE},', '  blocks = {']
    for block, row in BLOCKS.items():
        lines.append(f"    ['{block}'] = {{" + ', '.join(q(s) for s in row) + '},')
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def megabytes():
    """What the maps weigh in the planet: BC1 with mips, colour and normal."""
    def one(px):
        return px * px / 2 * 4 / 3 / 2 ** 20
    chosen = picks()
    return sum((one(s['px']) + one(min(NORMAL, s['px']))) * (1 + len(chosen[cls].get(n, {}).get('more', ())))
               for cls, table in (('wall', WALLS), ('roof', ROOFS)) for n, s in table.items())


def sheets(folder, px=192):
    """Every wall and roof as built, tiled 4 x 4, with its metres a repeat: for the eye."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    chosen = picks()
    for cls, table in (('wall', WALLS), ('roof', ROOFS)):
        names, per = list(table), 12
        for page in range(0, len(names), per):
            part = names[page:page + per]
            cell = 4 * px + 10
            sheet = Image.new('RGB', (4 * cell, -(-len(part) // 4) * (cell + 18)), (20, 20, 20))
            d = ImageDraw.Draw(sheet)
            for k, name in enumerate(part):
                takes = [maps(cls, name, path)[0] for path in sources(cls, name)]
                if cls == 'wall':
                    takes = [colour.transpose(Image.FLIP_TOP_BOTTOM) for colour in takes]
                tints = table[name]['tints']
                x, y = (k % 4) * cell, (k // 4) * (cell + 18)
                for i in range(4):
                    for j in range(4):
                        # (each take a quarter of the sheet, as far as they go)
                        tile = takes[(i // 2 + 2 * (j // 2)) % len(takes)].resize((px, px), Image.LANCZOS)
                        if tints:
                            # a painted one: each quarter of the sheet in one of its paints
                            rgb = list(tints.values())[(i // 2 + 2 * (j // 2)) % len(tints)]
                            lin = _linear(np.asarray(tile)) * (_linear(np.array(rgb)) / GREY)
                            tile = Image.fromarray(_encode(lin).astype(np.uint8), 'RGB')
                        sheet.paste(tile, (x + i * px, y + 18 + j * px))
                row = chosen[cls][name]
                d.text((x + 4, y + 3), f"{name}  {row['metres']:g} m  {' '.join(p.stem[-2:] for p in sources(cls, name))}  ({4 * row['metres']:g} m across)", fill=(255, 255, 255))
            sheet.save(folder / f'{cls}s-{page // per + 1}.jpg', quality=86)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--choose', action='store_true', help='choose the takes again and write wall_picks.json')
    ap.add_argument('--sheet', type=Path, help='a folder for the sheets of every kind tiled 4 x 4')
    ap.add_argument('--lua', action='store_true', help='write wall_lib.lua')
    ap.add_argument('--build', type=Path, help='write the maps (PNG) into this folder')
    a = ap.parse_args()
    if a.choose:
        choose()
        print(PICKS)
    if a.sheet:
        sheets(a.sheet)
    if a.build:
        a.build.mkdir(parents=True, exist_ok=True)
        print(build(a.build), f'{megabytes():.1f} MB as DDS')
    if a.lua:
        LUA.write_text(lua_text(), encoding='utf8', newline='\n')
        print(LUA)
