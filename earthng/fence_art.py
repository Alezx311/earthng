"""Fences and gates from the picture library: photographed panels by region and use, one atlas.

  python earthng/fence_art.py --sheet out/lib140/fences   # the chosen panels and gates on a checker, to look at
  python earthng/fence_art.py --look out/lib140/fences    # runs of fences of each use, a region a picture
  python earthng/fence_art.py --lua                       # choose anew: fence_cells.json and fence_lib.lua

A fence of the generator was a strip of one of seven tiled textures, the same in every country
(fast_style 'fence_prof_green' ..., generator.lua BLD.fenceKind). The library (earthng/assetlab,
data/library2d/raw/fence and /gate, kept out of Git) has 26 fences and 20 gates and garage doors
photographed face on against magenta, each in 15 or 18 takes. Here the usable takes are cut from
their background WITH their holes (a picket fence is see-through: the background's colour goes
inside the object too, unlike shop_art.cut, which keeps a pane), trimmed to the panel, made to
repeat along their length and packed into one atlas:

  fence_lib.color      the panels and gates, each a cell; a cell's ends wrap into its gutter
  fence_lib_o.data     their opacity, at the colour's size (a picket's edge is the picture)

and fence_lib.lua says which fences a region has for each use (a yard, a garden, a school, a works,
a building site, a park's railing, a field, a road's edge), each kind's height in metres and its
cells with the metres a panel is long; which garage doors and yard gates a region has. The
generator draws a fence a panel a quad, u from 0 to 1 of a cell (generator.lua BLD.FENCE).

A take is used when it is whole in its picture, either a panel between its posts or a stretch from
the picture's left edge to its right, and a kind that is a wall has no holes in it (a wall painted
the background's colour is thrown out). REJECT names the ones a look at the sheet threw out.
A planet built where the library is absent has no atlas, and the generator keeps its strips.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

import library2d

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = library2d.raw()
LUA = ROOT / 'mod/lua/ge/extensions/e2r/fence_lib.lua'
CHOSEN = HERE / 'fence_cells.json'          # what build() packs: written by --lua, so a planet build repeats it
VERSION = '2'                               # change whenever a cell, its place or its metres change
KIND = 'fence_lib'                          # the material (fast_style) of the first volume; the others': library2d.kind
VOLUMES = 4                                 # atlases of every kind in other takes (library2d.py): a quarter of a town has one
JUDGE = '2'                                 # change whenever candidate() would say something else of a picture
SIZE, GUTTER = 4096, 8
PPM = 128                                   # px a metre of a panel at most; pack() takes less where the atlas is full
REF = 110                                   # the material's alpha test, of 255
TAKES, GATE_TAKES = 3, 3                    # how many takes of a fence and of a gate a volume holds at most

# A fence of the library: how tall it stands, m; what it is made of for the cutter ('wall': no holes;
# 'open': see-through between its bars or boards; 'wire': a welded mesh, its wire a pixel wide;
# 'strip': chain link, whose wire the atlas cannot hold at a third of a pixel: the generator draws
# it as the game's own chain-link strip, STRIP).
FENCES = {
    'concrete_slab': (2.5, 'wall'), 'corrugated': (2.0, 'wall'), 'picket': (1.2, 'open'), 'plank_old': (1.8, 'open'),
    'forged': (1.7, 'open'), 'mesh': (1.8, 'strip'), 'mesh_panel': (1.7, 'wire'), 'slats': (1.8, 'open'),
    'euro_picket': (1.6, 'open'), 'brick': (1.9, 'wall'), 'stone_dry': (1.2, 'wall'), 'brit_railing': (1.3, 'open'),
    'brit_panel': (1.8, 'wall'), 'ceu_wood': (1.1, 'open'), 'ceu_gabion': (1.5, 'wall'), 'med_stone': (1.6, 'wall'),
    'med_iron': (1.7, 'open'), 'usa_picket': (1.1, 'open'), 'usa_chain': (1.8, 'strip'), 'usa_privacy': (1.8, 'wall'),
    'swahili_coral': (1.9, 'wall'), 'swahili_makuti': (1.7, 'open'), 'site_hoarding': (2.2, 'wall'),
    'pipe_rail': (.9, 'open'),
    # (brit_hedge: a hedge is the game's own shrubs along its line, generator.lua SCATTER.rules 'hedge';
    # guard_rail: a road's rail is the generator's own sections that break away, ROADS.guardRail)
}
STRIP = 'fence_mesh'
# masonry: the generator keeps a wall's thickness for these, a fence's for the rest
SOLID = ('concrete_slab', 'brick', 'stone_dry', 'ceu_gabion', 'med_stone', 'swahili_coral')
# A gate or a door of the library: how wide it stands, m (its height by its picture), and its make
GATES = {
    'garage_rust': (2.5, 'wall'), 'garage_swing': (2.6, 'wall'), 'garage_shell': (2.8, 'wall'), 'garage_roller': (2.5, 'wall'),
    'garage_section': (2.6, 'wall'), 'garage_usa': (4.6, 'wall'), 'garage_brit': (2.3, 'wall'), 'garage_wood': (2.6, 'wall'),
    'yard_forged': (3.4, 'open'), 'yard_sheet': (3.4, 'wall'), 'yard_wood': (3.2, 'open'), 'yard_mesh': (3.6, 'wire'),
    'yard_sliding': (3.8, 'wall'), 'yard_usa': (3.6, 'wire'), 'yard_med': (3.4, 'open'), 'yard_brit': (3.0, 'open'),
    'barrier_boom': (3.2, 'open'), 'shutter_shop': (2.8, 'wall'), 'shutter_perforated': (2.8, 'wall'), 'warehouse': (3.6, 'wall'),
}
# the regional look of a block of countries (generator.lua BLD.spec); a block not named takes ELSE
BLOCKS = {'postsoviet': 'eeu', 'central': 'ceu', 'western': 'ceu', 'nordic': 'nordic', 'british': 'brit', 'oceania': 'brit',
          'mediterranean': 'med', 'latin': 'med', 'africa': 'swahili', 'middle-east': 'med', 'north-america': 'usa'}
ELSE = 'ceu'
# What fences a region has for each use, 'kind weight' words (the generator deals them by a fence's
# hash). yard: round a private house; flats: among blocks of flats (generator.lua BLD.FENCE_FLATS);
# garden: allotments and orchards; school: a school, a kindergarten, a hospital, a pitch; works:
# industry, depots, railway land; site: a building site; park: a park's or a cemetery's railing;
# farm: fields and farmyards.
USES = ('yard', 'flats', 'garden', 'school', 'works', 'site', 'park', 'farm')
REGIONS = {
    'eeu': {
        'yard': 'corrugated 5 euro_picket 3 picket 3 plank_old 2 forged 2 brick 1 mesh 1 slats 1',
        'flats': 'mesh_panel 4 pipe_rail 3 forged 2 mesh 2 euro_picket 1',
        'garden': 'mesh 4 picket 3 plank_old 3 corrugated 2',
        'school': 'mesh_panel 5 forged 3 euro_picket 2 concrete_slab 1',
        'works': 'concrete_slab 7 corrugated 2 mesh 1',
        'site': 'site_hoarding 5 corrugated 3 concrete_slab 2',
        'park': 'forged 6 pipe_rail 2 euro_picket 2',
        'farm': 'plank_old 4 mesh 3 picket 2 concrete_slab 1',
    },
    'ceu': {
        'yard': 'ceu_wood 4 mesh_panel 3 slats 2 ceu_gabion 1 forged 2 brick 1',
        'flats': 'mesh_panel 5 forged 2 slats 1',
        'garden': 'mesh_panel 4 ceu_wood 4 mesh 2',
        'school': 'mesh_panel 6 forged 2',
        'works': 'mesh_panel 5 mesh 3 concrete_slab 1 corrugated 1',
        'site': 'site_hoarding 6 mesh_panel 3',
        'park': 'forged 5 brit_railing 2 ceu_wood 2',
        'farm': 'ceu_wood 4 mesh 4 plank_old 1',
    },
    'nordic': {
        'yard': 'ceu_wood 5 picket 3 slats 2 mesh_panel 2',
        'flats': 'mesh_panel 5 slats 2',
        'garden': 'ceu_wood 5 mesh_panel 3',
        'school': 'mesh_panel 6 ceu_wood 1',
        'works': 'mesh_panel 5 mesh 3 corrugated 1',
        'site': 'site_hoarding 5 mesh_panel 4',
        'park': 'ceu_wood 4 forged 3',
        'farm': 'ceu_wood 5 mesh 3 plank_old 2',
    },
    'brit': {
        'yard': 'brit_panel 5 brick 4 brit_railing 3 stone_dry 1 usa_picket 1',
        'flats': 'brit_railing 5 brick 3 mesh_panel 2',
        'garden': 'brit_panel 5 mesh 3 stone_dry 1',
        'school': 'mesh_panel 5 brit_railing 4',
        'works': 'mesh_panel 4 usa_chain 3 brick 2 corrugated 1',
        'site': 'site_hoarding 7 mesh_panel 2',
        'park': 'brit_railing 7 stone_dry 2',
        'farm': 'stone_dry 6 mesh 2 brit_panel 1',
    },
    'med': {
        'yard': 'med_iron 5 med_stone 5 forged 2 brick 1 mesh 1',
        'flats': 'med_iron 5 med_stone 3 mesh_panel 1',
        'garden': 'med_stone 4 mesh 4 med_iron 1',
        'school': 'med_iron 5 mesh_panel 3 med_stone 2',
        'works': 'mesh 4 med_stone 3 concrete_slab 2 corrugated 1',
        'site': 'site_hoarding 5 corrugated 3 mesh 1',
        'park': 'med_iron 6 forged 2 med_stone 2',
        'farm': 'med_stone 5 mesh 4',
    },
    'usa': {
        'yard': 'usa_privacy 5 usa_chain 4 usa_picket 3 brick 1',
        'flats': 'usa_chain 5 forged 3 usa_privacy 1',
        'garden': 'usa_chain 4 usa_picket 3 usa_privacy 2',
        'school': 'usa_chain 8 forged 1',
        'works': 'usa_chain 8 corrugated 1 concrete_slab 1',
        'site': 'usa_chain 5 site_hoarding 4',
        'park': 'forged 4 usa_chain 3 usa_picket 1',
        'farm': 'mesh 5 plank_old 3 usa_picket 1',
    },
    'swahili': {
        'yard': 'swahili_coral 5 swahili_makuti 4 corrugated 2 brick 1 mesh 1',
        'flats': 'swahili_coral 4 med_iron 2 mesh 2',
        'garden': 'swahili_makuti 5 mesh 3 plank_old 1',
        'school': 'swahili_coral 4 mesh 4 med_iron 1',
        'works': 'swahili_coral 3 corrugated 3 mesh 3 concrete_slab 1',
        'site': 'corrugated 6 site_hoarding 2 swahili_makuti 1',
        'park': 'med_iron 4 swahili_coral 3',
        'farm': 'swahili_makuti 6 mesh 2',
    },
}
# What OSM says of a fence beyond its place: fence_type=* and wall=* name a kind in any region
# (a list: the first the atlas has); a region's own word first where it has one (TAG_REGION).
TAGS = {
    'fence_type': {
        'chain_link': ('mesh',), 'chain': ('mesh',), 'wire': ('mesh',), 'wire_mesh': ('mesh_panel', 'mesh'),
        'metal_mesh': ('mesh_panel', 'mesh'), 'welded_mesh': ('mesh_panel',), 'net': ('mesh',),
        'wood': ('plank_old', 'ceu_wood'), 'boards': ('plank_old',), 'wooden': ('plank_old',), 'panel': ('brit_panel', 'plank_old'),
        'close_boarded': ('brit_panel', 'usa_privacy'), 'picket': ('picket', 'usa_picket'), 'paling': ('picket',),
        'pole': ('pipe_rail',), 'split_rail': ('ceu_wood',), 'slatted': ('slats',), 'slat': ('slats',),
        'railing': ('forged', 'brit_railing'), 'bars': ('forged',), 'metal_bars': ('forged',), 'wrought_iron': ('forged',),
        'metal': ('corrugated', 'euro_picket'), 'corrugated_metal': ('corrugated',), 'sheet': ('corrugated',),
        'corrugated': ('corrugated',), 'profiled_sheet': ('corrugated',),
        'concrete': ('concrete_slab',), 'brick': ('brick',), 'stone': ('stone_dry', 'med_stone'), 'gabion': ('ceu_gabion',),
        'hoarding': ('site_hoarding',), 'temporary': ('site_hoarding', 'mesh_panel'), 'heras': ('mesh_panel',),
        'bamboo': ('swahili_makuti',), 'reed': ('swahili_makuti',), 'palm': ('swahili_makuti',), 'wicker': ('swahili_makuti',),
    },
    'wall': {
        'brick': ('brick',), 'dry_stone': ('stone_dry',), 'stone': ('med_stone', 'stone_dry'), 'gabion': ('ceu_gabion',),
        'concrete': ('concrete_slab',), 'noise_barrier': ('concrete_slab',), 'coral': ('swahili_coral',),
        'plastered': ('med_stone',), 'castle_wall': ('stone_dry',), 'flint': ('stone_dry',),
    },
}
# a region's own kind for a word, before TAGS'
TAG_REGION = {
    'brit': {'railing': 'brit_railing', 'bars': 'brit_railing', 'wood': 'brit_panel', 'stone': 'stone_dry'},
    'ceu': {'wood': 'ceu_wood', 'picket': 'ceu_wood'}, 'nordic': {'wood': 'ceu_wood', 'picket': 'ceu_wood'},
    'med': {'railing': 'med_iron', 'bars': 'med_iron', 'metal': 'med_iron', 'stone': 'med_stone'},
    'usa': {'wood': 'usa_privacy', 'picket': 'usa_picket', 'chain_link': 'usa_chain', 'wire': 'usa_chain', 'chain': 'usa_chain'},
    'swahili': {'stone': 'swahili_coral', 'wood': 'swahili_makuti'},
}
# a wall without a material (barrier=wall alone) by region
WALLS = {'eeu': 'concrete_slab 6 brick 2', 'ceu': 'brick 4 ceu_gabion 2 concrete_slab 2', 'nordic': 'brick 3 concrete_slab 3 ceu_gabion 1',
         'brit': 'brick 6 stone_dry 3', 'med': 'med_stone 8 brick 1', 'usa': 'brick 5 concrete_slab 3', 'swahili': 'swahili_coral 8 brick 1'}
# Which gates a region has: garage (a garage's door), yard (a private yard's gate), works (a service
# yard's), boom (a lift gate), shutter (a closed shop's or a workshop's roller shutter), warehouse.
GATE_USES = ('garage', 'yard', 'works', 'boom', 'shutter', 'warehouse')
GATE_REGIONS = {
    'eeu': {'garage': 'garage_rust 5 garage_swing 4 garage_shell 2 garage_roller 1 garage_section 1',
            'yard': 'yard_sheet 5 yard_forged 3 yard_wood 2', 'works': 'yard_sheet 4 yard_mesh 3 yard_sliding 2'},
    'ceu': {'garage': 'garage_section 4 garage_wood 3 garage_roller 2 garage_swing 1',
            'yard': 'yard_sliding 3 yard_mesh 3 yard_forged 3', 'works': 'yard_mesh 5 yard_sliding 4'},
    'nordic': {'garage': 'garage_section 5 garage_wood 3 garage_roller 1', 'yard': 'yard_mesh 3 yard_sliding 3 yard_brit 2',
               'works': 'yard_mesh 5 yard_sliding 4'},
    'brit': {'garage': 'garage_brit 6 garage_section 2 garage_wood 1', 'yard': 'yard_brit 4 yard_forged 3 yard_sliding 1',
             'works': 'yard_mesh 5 yard_sliding 3'},
    'med': {'garage': 'garage_roller 4 garage_section 3 garage_wood 2 garage_swing 1', 'yard': 'yard_med 6 yard_forged 2 yard_sliding 1',
            'works': 'yard_sliding 4 yard_mesh 3 yard_med 1'},
    'usa': {'garage': 'garage_usa 7 garage_section 2', 'yard': 'yard_usa 5 yard_forged 2 yard_sliding 1', 'works': 'yard_usa 7 yard_sliding 2'},
    'swahili': {'garage': 'garage_roller 4 garage_swing 3 garage_rust 2', 'yard': 'yard_med 3 yard_sheet 3 yard_wood 3',
                'works': 'yard_sheet 4 yard_mesh 3'},
}
GATE_ANY = {'boom': 'barrier_boom 1', 'shutter': 'shutter_shop 3 shutter_perforated 2', 'warehouse': 'warehouse 1'}
REJECT = set()          # file stems a look at the sheet threw out


def ready():
    return (SOURCE / 'fence').is_dir() and (SOURCE / 'gate').is_dir() and CHOSEN.exists()


def cut(path, make='open'):
    """RGBA of an object photographed on a flat colour, the background's colour gone inside it too;
    the share of it that had the background's colour; whether it reaches the picture's left and right
    edges. The alpha of a pixel at an edge or of a wire is how far its colour is from the background
    there, and its colour is taken back from the mix; deep inside the object a pixel is whole."""
    import cv2
    bgr = cv2.imread(str(path))
    if bgr is None:
        return None, 1., False
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    # (a fence runs from side to side: the background is sure only over and under it)
    edge = np.concatenate([hsv[:10].reshape(-1, 3), hsv[-10:].reshape(-1, 3)])
    bh, bs = np.median(edge[:, 0]), np.median(edge[:, 1])
    like = (np.abs((h - bh + 90) % 180 - 90) < 16) & (s > .45 * bs) & (v > 60)
    # the background's own colour at each place: it is lit unevenly, a corner a third darker
    # (found at a quarter of the size: it changes over hundreds of pixels)
    small = (rgb.shape[1] // 4, rgb.shape[0] // 4)
    w = cv2.resize(like.astype(np.float32), small, interpolation=cv2.INTER_AREA)
    tone = cv2.resize(rgb * like[..., None], small, interpolation=cv2.INTER_AREA)
    wb = cv2.GaussianBlur(w, (0, 0), 8)
    flat = np.median(rgb[like], axis=0) if like.any() else np.array((255, 0, 255), np.float32)
    back = np.where(wb[..., None] > .02, cv2.GaussianBlur(tone, (0, 0), 8) / np.maximum(wb, 1e-3)[..., None], flat)
    back = cv2.resize(back.astype(np.float32), (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_LINEAR)
    far = np.sqrt(((rgb - back) ** 2).sum(2))
    soft = np.clip((far - 30) / 130, 0, 1)
    # whole inside: what is not the background's colour, two pixels in from it
    body = cv2.erode((~like).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2)
    alpha = np.where(body > 0, 1., np.where(like & (soft < .25), 0., soft)).astype(np.float32)
    if make == 'wire':
        # a welded mesh's wire is a pixel wide and half the background's colour: a finer measure
        thin = np.clip((far - 20) / 40, 0, 1).astype(np.float32)
        thin = np.where(alpha >= .98, 0, thin)
        alpha = np.maximum(alpha, thin)
    # specks of the background's noise go: what is not joined to a piece of some size
    count, labels, stats, _ = cv2.connectedComponentsWithStats((alpha > .3).astype(np.uint8), connectivity=8)
    if count > 1:
        small = np.where(stats[:, cv2.CC_STAT_AREA] < 400)[0]
        alpha[np.isin(labels, small[small > 0])] = 0
    # The colour of a pixel that is partly background: the object's own beside it where there is
    # some (taking it back from the mix by a guessed alpha overshoots: grey boards got green
    # edges); a bar or a wire too thin to have a whole pixel is taken back from the mix, and what
    # is still the background's pink there is the grey of its own brightness.
    whole = (alpha >= .98).astype(np.float32)
    wn = cv2.GaussianBlur(whole, (0, 0), 2)
    beside = cv2.GaussianBlur(rgb * whole[..., None], (0, 0), 2) / np.maximum(wn, 1e-3)[..., None]
    mixed = back + (rgb - back) / np.maximum(alpha, .3)[..., None]
    pink = (mixed[..., 0] - mixed[..., 1] > 24) & (mixed[..., 2] - mixed[..., 1] > 24)
    green = (mixed[..., 1] - np.maximum(mixed[..., 0], mixed[..., 2]) > 10) & (rgb[..., 1] <= np.maximum(rgb[..., 0], rgb[..., 2]))
    grey = np.clip(mixed.min(2, keepdims=True), 30, 215)
    mixed = np.where((pink | green)[..., None], grey, mixed)
    colour = np.where(alpha[..., None] >= .98, rgb, np.where(wn[..., None] > .04, beside, mixed))
    if make == 'wire' and whole.any():
        # (a wire's own colour is lost in the mix: its posts' and frame's, a little darker)
        # (22.12: and whatever is still pink, whole pixels too: a yard gate's mesh hung as a pink net)
        def pinkish(c):
            return (c[..., 0] - c[..., 1] > 14) & (c[..., 2] - c[..., 1] > 14)
        frame = rgb[(whole > 0) & ~pinkish(rgb)]
        paint = np.median(frame if len(frame) else rgb[whole > 0], axis=0) * .85
        colour = np.where((thin > 0)[..., None] & (wn[..., None] <= .04), paint, colour)
        colour = np.where(pinkish(colour)[..., None], paint, colour)
    cols, rows = np.where((alpha > .5).sum(0) > 2)[0], np.where((alpha > .5).sum(1) > 4)[0]
    if not len(cols) or not len(rows):
        return None, 1., False
    W = alpha.shape[1]
    through = bool(cols.min() <= 6 and cols.max() >= W - 7)
    box = np.dstack([np.clip(colour, 0, 255), alpha * 255]).astype(np.uint8)[rows.min():rows.max() + 1, cols.min():cols.max() + 1]
    inside = float(like[rows.min():rows.max() + 1, cols.min():cols.max() + 1].mean())
    return Image.fromarray(box, 'RGBA'), inside, through


def repeat(im, through):
    """A cut fence made to repeat along its length; (picture, how badly its ends meet 0..1). A
    stretch that ran from edge to edge of its picture is cut where two columns near its ends are most
    alike (a picket fence: between two pickets) and its end fades into what came before its start; a
    panel between its own posts repeats as it is."""
    a = np.asarray(im).astype(np.float32)
    H, W = a.shape[:2]
    pre = a.copy()
    pre[..., :3] *= a[..., 3:] / 255
    if not through:
        return im, float(np.abs(pre[:, :6].mean(1) - pre[:, -6:].mean(1)).mean() / 255)
    m, band, over = 12, 6, 20
    lo = np.arange(m + over, int(.22 * W))
    hi = np.arange(int(.78 * W), W - m - band)
    strip = lambda x: pre[:, x:x + band].mean(1)                              # H x 4
    left = np.stack([strip(x) for x in lo])                                      # L x H x 4
    right = np.stack([strip(x) for x in hi])
    cost = np.abs(left[:, None] - right[None]).mean((2, 3))                      # L x R
    # (a cut through a board's middle repeats too, but a cut in a gap hides a pitch that drifts)
    cost += .15 * (left[..., 3].mean(1)[:, None] + right[..., 3].mean(1)[None]) / 2
    i, j = np.unravel_index(int(np.argmin(cost)), cost.shape)
    x0, x1 = int(lo[i]), int(hi[j])
    out = a[:, x0:x1].copy()
    t = np.linspace(0, 1, over, dtype=np.float32)[None, :, None]
    # what came before the start, as the end of the stretch before this one shows it
    out[:, :over] = pre[:, x1 - over:x1] * (1 - t) + pre[:, x0:x0 + over] * t
    alpha = np.maximum(out[:, :over, 3:], 1e-3)
    out[:, :over, :3] = out[:, :over, :3] / alpha * 255
    out[:, :over, 3] = a[:, x1 - over:x1, 3] * (1 - t[..., 0]) + a[:, x0:x0 + over, 3] * t[..., 0]
    out[:, over:, :] = a[:, x0 + over:x1]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), 'RGBA'), float(cost[i, j] / 255)


def candidate(path, cls, key):
    """A usable take: its picture cut and made to repeat, how good it is; or None."""
    if path.stem in REJECT:
        return None
    metres, make = (FENCES if cls == 'fence' else GATES)[key]
    im, inside, through = cut(path, make)
    if im is None:
        return None
    whole = Image.open(path).size
    if im.width < .45 * whole[0] or im.height < .12 * whole[1]:
        return None                                                # a fragment
    alpha = np.asarray(im)[..., 3].astype(np.float32) / 255
    cover = float(alpha.mean())
    # a wall has no holes in its middle (its posts and coping may stand out of its box)
    H, W = alpha.shape
    middle = float((alpha[int(.25 * H):int(.75 * H), int(.12 * W):int(.88 * W)] > .5).mean())
    if make == 'wall' and (middle < .985 or cover < .7):
        return None                                                # painted the background's colour, or not a wall
    if make == 'open' and not .12 < cover < .995:
        return None
    if make == 'wire' and not (middle > .12 and cover < .6):
        return None                                                # the mesh is lost (a frame alone), or a sheet
    seam = 0.
    if cls == 'fence':
        im, seam = repeat(im, through)
        aspect = im.width / im.height
        if not 1.0 <= aspect <= 7.5:
            return None
        # a panel between posts is itself; a stretch is good when its ends meet
        score = (1.2 if not through else 1.) - 2.5 * seam - (1 - middle if make == 'wall' else 0) * 4
    else:
        aspect = im.width / im.height
        if not .7 <= aspect <= 4.6 or through:
            return None
        # a door fills its picture squarely: its top and its sides are straight
        top = (alpha[:max(2, int(.04 * im.height))] > .5).mean()
        score = cover + .3 * top + 4 * (middle - 1) if make == 'wall' else 1 - abs(cover - .4)
    return {'path': path, 'class': cls, 'key': key, 'image': im, 'aspect': aspect, 'score': float(score), 'through': through,
            'seam': seam}


def _rate(path, cls, key):
    """candidate() without its picture, for library2d.judged."""
    c = candidate(Path(path), cls, key)
    return c and {'class': cls, 'key': key, 'aspect': c['aspect'], 'score': c['score'], 'through': c['through'], 'seam': c['seam']}


def choose(emit=None):
    """[[candidate] a volume]: the takes of every fence and every gate dealt over the volumes, the
    best first: the first volume has the best one, the second the next."""
    keys = [(cls, key) for cls, table in (('fence', FENCES), ('gate', GATES)) for key in table if table[key][1] != 'strip']
    jobs = [(str(p), cls, key) for cls, key in keys for p in sorted((SOURCE / cls).glob(f'{cls}-{key}-*.png'))]
    found = {ck: [] for ck in keys}
    for (path, cls, key), c in zip(jobs, library2d.judged('fence', JUDGE, _rate, jobs)):
        if c:
            found[cls, key].append({**c, 'path': Path(path)})
    out = [[] for _ in range(VOLUMES)]
    for (cls, key), cands in found.items():
        cands.sort(key=lambda c: -c['score'])
        for volume, own in zip(out, library2d.spread(cands, VOLUMES)):
            volume += [dict(c) for c in own[:TAKES if cls == 'fence' else GATE_TAKES]]
        if emit:
            emit(f'{cls} {key}: {len(cands)} usable, ' + ', '.join(f"{c['path'].stem[-2:]} {c['score']:.2f}" for c in cands))
    return out


def sizes(chosen, ppm):
    """(w, h) px of every chosen take at ppm px a metre: a fence by its height, a gate by its width."""
    out = []
    for c in chosen:
        if c['class'] == 'fence':
            h = FENCES[c['key']][0] * ppm
            w = h * c['aspect']
            if w > 1100:                                           # a long low rail: no more than this of a row
                w, h = 1100, 1100 / c['aspect']
        else:
            w = min(GATES[c['key']][0] * ppm, 420)
            h = w / c['aspect']
        out.append((max(16, round(w)), max(16, round(h))))
    return out


def pack(chosen):
    """Places for the chosen takes in the atlas, shelf by shelf, the tallest first, at the most px
    a metre that fits; sets each one's 'at' and 'px'."""
    for ppm in range(PPM, 40, -4):
        px = sizes(chosen, ppm)
        order = sorted(range(len(chosen)), key=lambda k: (-px[k][1], chosen[k]['class'], chosen[k]['key']))
        x = y = shelf = 0
        ok = True
        for k in order:
            w, h = px[k]
            if x + w + 2 * GUTTER > SIZE:
                x, y, shelf = 0, y + shelf, 0
            if y + h + 2 * GUTTER > SIZE:
                ok = False
                break
            chosen[k]['at'], chosen[k]['px'] = (x + GUTTER, y + GUTTER), (w, h)
            x, shelf = x + w + 2 * GUTTER, max(shelf, h + 2 * GUTTER)
        if ok:
            return ppm
    raise SystemExit('the chosen takes do not fit the atlas')


def records(chosen):
    """What fence_cells.json says of the chosen takes: enough for build() to make the atlas again."""
    out = {'fence': {}, 'gate': {}}
    for c in chosen:
        out[c['class']].setdefault(c['key'], []).append({
            'file': c['path'].name, 'at': list(c['at']), 'px': list(c['px']), 'aspect': round(c['aspect'], 4),
            'through': c['through']})
    return out


def spread(rgba):
    """The colours pushed out past the outline, so the mips and the alpha test's edge take the
    object's own colour and not black."""
    import cv2
    a = np.asarray(rgba).astype(np.float32)
    rgb, alpha = a[..., :3], a[..., 3:] / 255
    out = rgb * alpha
    weight = alpha.copy()
    for sigma in (1.5, 4, 12, 36):
        blur = cv2.GaussianBlur(rgb * alpha, (0, 0), sigma)
        w = cv2.GaussianBlur(alpha, (0, 0), sigma)
        w = w[..., None] if w.ndim == 2 else w
        fill = blur / np.maximum(w, 1e-4)
        take = (weight < .999) & (w > .02)
        out = np.where(take, out + fill * (1 - weight), out)
        weight = np.where(take, 1., weight)
    return np.dstack([np.clip(out, 0, 255), a[..., 3]]).astype(np.uint8)


def cell(cls, key, record):
    """The picture of a record at its size in the atlas, RGBA, its colours spread past its outline."""
    make = (FENCES if cls == 'fence' else GATES)[key][1]
    im, _, through = cut(SOURCE / cls / record['file'], make)
    if cls == 'fence':
        im, _ = repeat(im, through)
    im = im.resize(tuple(record['px']), Image.LANCZOS)
    return Image.fromarray(spread(im), 'RGBA')


def atlas(cells):
    """(colour, opacity) from the records. A fence's cell wraps into its gutter at both ends (the
    next panel begins where this one ends, and a filter across the cell's end must find it there);
    under every cell its lowest row goes on, so the foot stays whole in the mips."""
    colour = np.zeros((SIZE, SIZE, 3), np.uint8) + 96
    alpha = np.zeros((SIZE, SIZE), np.uint8)
    for cls in ('fence', 'gate'):
        for key, takes in cells[cls].items():
            for record in takes:
                im = np.asarray(cell(cls, key, record))
                (x, y), (w, h) = record['at'], record['px']
                g = GUTTER
                tile = np.concatenate([im[:, -g:], im, im[:, :g]], 1) if cls == 'fence' else np.pad(im, ((0, 0), (g, g), (0, 0)), mode='edge')
                if cls == 'gate':
                    tile[:, :g, 3] = 0
                    tile[:, -g:, 3] = 0
                tile = np.concatenate([np.repeat(tile[:1], g, 0), tile, np.repeat(tile[-1:], g, 0)], 0)
                tile[:g, :, 3] = 0                                 # over the top: its colour, see-through
                colour[y - g:y + h + g, x - g:x + w + g] = tile[..., :3]
                alpha[y - g:y + h + g, x - g:x + w + g] = tile[..., 3]
    return Image.fromarray(colour, 'RGB'), Image.fromarray(alpha, 'L')


def build(r):
    """The atlas of fence_cells.json, flipped like the facades so v grows upward. Without the
    library there is no file."""
    if not ready():
        return False
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(write, r, name, cells) for name, cells in zip(kinds(), chosen_cells())]:
            future.result()
    (r / 'fence_lib.version').write_text(VERSION)
    return True


def write(r, name, cells):
    """The maps of one volume."""
    colour, alpha = atlas(cells)
    flip = Image.FLIP_TOP_BOTTOM
    colour.transpose(flip).save(r / f'{name}.color.png', compress_level=1)
    alpha.convert('RGB').transpose(flip).save(r / f'{name}_o.data.png')


def chosen_cells():
    """The records of every volume (fence_cells.json)."""
    return json.loads(CHOSEN.read_text(encoding='utf8')) if CHOSEN.exists() else []


def kinds():
    """The materials of the volumes."""
    return tuple(library2d.kind(KIND, n + 1) for n in range(len(chosen_cells())))


def words(text):
    return [(k, int(n)) for k, n in zip(text.split()[::2], text.split()[1::2])]


def lua_text(volumes=None):
    import fast_style
    volumes = volumes if volumes is not None else chosen_cells()
    cells = volumes[0]
    have, gates = cells['fence'], cells['gate']
    strips = [k for k, (_, make) in FENCES.items() if make == 'strip']
    known = set(have) | set(strips)

    def dealt(text, table):
        """'kind weight' words as a Lua list a kind repeated by its weight, the kinds the atlas has"""
        return '{' + ', '.join(f"'{k}'" for k, n in words(text) if k in table for _ in range(n)) + '}'

    def uv(record):
        (x, y), (w, h) = record['at'], record['px']
        return '{:.5f}, {:.5f}, {:.5f}, {:.5f}'.format(x / SIZE, 1 - (y + h) / SIZE, (x + w) / SIZE, 1 - y / SIZE)
    lines = ['-- Generated by earthng/fence_art.py --lua from the picture library; do not edit.',
             '-- Photographed fences and gates (generator.lua BLD.FENCE). A fence kind: how tall it stands, m;',
             '-- solid where it is masonry; its cells, each {u0, v0, u1, v1, metres a panel is long} (v grows',
             '-- upward; u runs once along a panel, and the next panel begins where this one ends), or `strip`:',
             "-- the generator's own tiled kind it is drawn with (chain link: its wire is too thin for the atlas). A gate:",
             '-- its cells {u0, v0, u1, v1, metres wide, metres tall}.',
             'return {',
             f'  version = {VERSION},',
             f"  art = '{fast_style.ART}/real/{KIND}.color.dds', kind = '{KIND}',",
             '  -- the regional look of a block of countries',
             '  blocks = {' + ', '.join(f"['{b}'] = '{r}'" for b, r in BLOCKS.items()) + '},',
             f"  other = '{ELSE}',",
             '  kinds = {']
    def fence_cells(key, takes):
        return ', '.join('{{{}, {:.2f}}}'.format(uv(t), FENCES[key][0] * t['aspect']) for t in takes)

    def gate_cells(key, takes):
        return ', '.join('{{{}, {:.2f}, {:.2f}}}'.format(uv(t), GATES[key][0], GATES[key][0] / t['aspect']) for t in takes)
    for key, takes in have.items():
        tall, make = FENCES[key]
        rows = fence_cells(key, takes)
        lines.append(f"    {key} = {{tall = {tall:g}, solid = {'true' if key in SOLID else 'false'}, cells = {{{rows}}}}},")
    for key in strips:
        lines.append(f"    {key} = {{tall = {FENCES[key][0]:g}, solid = false, strip = '{STRIP}'}},")
    lines += ['  },', '  -- a region: the fences of each use, a kind as many times as it weighs; `wall`: a wall without a material',
              '  regions = {']
    for region, uses in REGIONS.items():
        lines.append(f'    {region} = {{')
        for use in USES:
            lines.append(f'      {use} = {dealt(uses[use], known)},')
        lines.append(f'      wall = {dealt(WALLS[region], known)},')
        lines.append('    },')
    lines += ['  },', '  -- fence_type=* and wall=*: the kinds a word names, the first the atlas has; a region\'s own word first',
              '  tags = {']
    for tag, table in TAGS.items():
        lines.append(f'    {tag} = {{' + ', '.join(
            f"['{word}'] = '{next(k for k in kinds if k in known)}'" for word, kinds in table.items() if any(k in known for k in kinds)) + '},')
    lines += ['  },', '  own = {']
    for region, table in TAG_REGION.items():
        lines.append(f'    {region} = {{' + ', '.join(f"['{word}'] = '{k}'" for word, k in table.items() if k in known) + '},')
    lines += ['  },', '  gates = {']
    for key, takes in gates.items():
        lines.append(f'    {key} = {{{gate_cells(key, takes)}}},')
    lines += ['  },', '  -- a region\'s gates by use', '  gateRegions = {']
    for region, uses in GATE_REGIONS.items():
        lines.append(f'    {region} = {{' + ', '.join(f'{use} = {dealt({**GATE_ANY, **uses}[use], gates)}' for use in GATE_USES) + '},')
    lines += ['  },', '  -- the further volumes: the same kinds and gates in other takes (volumes.lua), an atlas each',
              '  more = {']
    for name, other in zip(kinds()[1:], volumes[1:]):
        lines.append(f"    {{art = '{fast_style.ART}/real/{name}.color.dds', kind = '{name}', cells = {{")
        lines += [f'      {key} = {{{fence_cells(key, takes)}}},' for key, takes in other['fence'].items()]
        lines.append('    }, gates = {')
        lines += [f'      {key} = {{{gate_cells(key, takes)}}},' for key, takes in other['gate'].items()]
        lines.append('    }},')
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def checker(w, h, size=16):
    ys, xs = np.mgrid[0:h, 0:w]
    c = np.where(((xs // size) + (ys // size)) % 2 == 0, 150, 190).astype(np.uint8)
    return Image.fromarray(np.dstack([c, c, c]), 'RGB')


def sheet(cells, out):
    """The atlas over a checker, as the alpha test cuts it, each cell with its name."""
    from PIL import ImageDraw
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    colour, alpha = atlas(cells)
    im = checker(SIZE, SIZE, 32)
    im.paste(colour, (0, 0), alpha.point(lambda v: 255 if v >= REF else 0))
    d = ImageDraw.Draw(im)
    for cls in ('fence', 'gate'):
        for key, takes in cells[cls].items():
            for t in takes:
                d.text((t['at'][0] + 4, t['at'][1] + 2), f"{key} {t['file'][-6:-4]}", fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
    im.save(out / 'atlas.jpg', quality=88)
    im.resize((SIZE // 2, SIZE // 2), Image.LANCZOS).save(out / 'atlas-half.jpg', quality=88)
    return out / 'atlas.jpg'


def look(cells, out, regions=('eeu', 'brit', 'usa', 'med', 'ceu', 'swahili', 'nordic'), run=34., scale=40):
    """A region a picture: a run of fence of each use as the generator deals it (a kind a run, its
    takes one after another), a man 1.75 m tall beside it, and the region's gates."""
    from PIL import ImageDraw
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    colour, alpha = atlas(cells)
    rgba = colour.convert('RGBA')
    rgba.putalpha(alpha.point(lambda v: 255 if v >= REF else 0))

    def piece(record, w, h, share=1.):
        (x, y), (pw, ph) = record['at'], record['px']
        return rgba.crop((x, y, x + max(1, round(pw * share)), y + ph)).resize((max(1, round(w * scale * share)), max(1, round(h * scale))), Image.BILINEAR)
    for region in regions:
        uses = REGIONS[region]
        rows = [(use, [k for k, n in words(uses[use]) if k in cells['fence']]) for use in USES]
        band = int(3.4 * scale)
        im = Image.new('RGB', (int((run + 9) * scale), band * (len(rows) + 2)), (176, 196, 214))
        d = ImageDraw.Draw(im)
        for r, (use, kinds) in enumerate(rows):
            foot = (r + 1) * band - int(.35 * scale)
            d.rectangle((0, foot, im.width, (r + 1) * band), fill=(112, 124, 96))
            d.text((6, r * band + 4), f'{region} {use}: ' + ', '.join(kinds), fill=(20, 20, 20))
            d.rectangle((int(.5 * scale), foot - int(1.75 * scale), int(.5 * scale) + int(.45 * scale), foot), fill=(70, 60, 60))
            x = 1.5
            for kind in kinds[:4]:
                tall = FENCES[kind][0]
                takes = cells['fence'][kind]
                length, n = min(run / min(4, len(kinds)) - .6, 12), 0
                s = 0.
                while s < length - 1e-6:
                    t = takes[n % len(takes)]
                    long = tall * t['aspect']
                    share = min(1., (length - s) / long)
                    p = piece(t, long, tall, share)
                    im.paste(p, (int((x + s) * scale), foot - p.height), p)
                    s, n = s + long, n + 1
                x += length + .6
        # the gates
        gates = {**GATE_ANY, **GATE_REGIONS[region]}
        x, foot = 1.5, (len(rows) + 2) * band - int(.35 * scale)
        d.rectangle((0, foot, im.width, im.height), fill=(112, 124, 96))
        d.text((6, len(rows) * band + 4), f'{region} gates', fill=(20, 20, 20))
        for use in GATE_USES:
            for kind in [k for k, n in words(gates[use]) if k in cells['gate']]:
                for t in cells['gate'][kind][:1]:
                    wide = GATES[kind][0]
                    if (x + wide + .4) * scale > im.width:
                        break
                    p = piece(t, wide, wide / t['aspect'])
                    im.paste(p, (int(x * scale), foot - p.height), p)
                    d.text((int(x * scale), foot + 2), f'{use}: {kind}', fill=(255, 255, 255))
                    x += wide + .4
        im.save(out / f'look-{region}.jpg', quality=88)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--lua', action='store_true', help='choose the takes anew, rewrite fence_cells.json and fence_lib.lua')
    ap.add_argument('--sheet', help='write the atlas on a checker to this folder')
    ap.add_argument('--look', help='write runs of fences by use, a region a picture, to this folder')
    a = ap.parse_args()
    if not (SOURCE / 'fence').is_dir():
        raise SystemExit(f'no picture library at {SOURCE}')
    if a.lua:
        chosen = choose(print)
        for n, volume in enumerate(chosen):
            ppm = pack(volume)
            print(f'volume {n + 1}: {len(volume)} cells at {ppm} px a metre')
        volumes = [records(volume) for volume in chosen]
        CHOSEN.write_text(library2d.dump(volumes), encoding='utf8', newline='\n')
        LUA.write_text(lua_text(volumes), encoding='utf8', newline='\n')
        print(CHOSEN, LUA)
    for name, cells in zip(kinds(), chosen_cells()):
        if a.sheet:
            print(sheet(cells, Path(a.sheet) / name))
        if a.look:
            look(cells, Path(a.look) / name)
            print(Path(a.look) / name)


if __name__ == '__main__':
    main()
