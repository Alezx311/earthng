"""Small things on the ground from the picture library (earthng/assetlab): sheets of what lies on a
pavement, at a kerb and in a yard: leaves, twigs, stones, grit, litter, tufts of grass and weeds.

A `scatter` picture of the library holds many pieces lying apart on a flat colour. Each piece is cut
out (`pieces`) and the pieces are laid anew, at their true size, into square SHEETS of ground seen from
above (`compose`): a sheet is one quad for the generator and tens of details for the eye, which a quad
a leaf could never be. The sheets of one season make an atlas, `street_bits` (summer, the real pack)
and `street_bits_autumn` (the same cells under fallen leaves, the autumn pack's), cut by their outlines.

    python earthng/scatter_art.py --look out/street      # the cut pieces and the atlases, for the eye
    python earthng/scatter_art.py --lua                   # bits_lib.lua anew
"""
import argparse
import hashlib
import json
import math
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

import library2d  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SOURCE = library2d.raw()
LUA = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r' / 'bits_lib.lua'
VERSION = '5'                               # change whenever a sheet or its place changes
SIZE, CELL, PXM = 4096, 1024, 512           # the atlas, a sheet, pixels a metre: a sheet is 2 m square
SMALL = 2048                                # the outlines
REF = 128
STRIPS = 3                                  # a kerb's sheet is three strips side by side, each dense at its right edge
KINDS = ('street_bits', 'street_bits_autumn', 'street_covers', 'street_bits_b', 'street_bits_c', 'street_marks')

# A piece's longer side in metres, by its subject (the middle piece of a picture; the others keep
# their size against it). `thick`: it stands off the ground and has a shadow.
METRES = {'leaf_maple': .12, 'leaf_oak': .1, 'leaf_birch': .055, 'leaf_poplar': .1, 'leaf_green': .08, 'leaf_plane': .18,
          'leaf_rot': .1, 'leaf_pile': .6, 'needles': .16, 'cones': .08, 'twigs': .35, 'bark': .08, 'chestnuts': .04,
          'seeds': .04, 'petals': .022, 'apples': .06, 'pebbles': .032, 'stones': .25, 'chippings': .22, 'sand_drift': .8,
          'soil_clods': .06, 'mud_splat': .3, 'asphalt_bits': .1, 'brick_bits': .1, 'concrete_bits': .15, 'glass': .03,
          'butts': .035, 'caps': .03, 'cans': .12, 'bottles': .25, 'paper': .12, 'bags': .3, 'rags': .3, 'iron': .06,
          'planks': .7, 'bricks': .2, 'tyre_bits': .35, 'hubcaps': .38, 'grass_tufts': .28, 'grass_dry': .28,
          'dandelion': .24, 'plantain': .2, 'clover': .3, 'moss': .14, 'weeds_crack': .15, 'nettles': .5,
          'mushrooms': .06, 'thistle': .35, 'palm': 1.4, 'shells': .05, 'cactus_bits': .4, 'snow_lumps': .4,
          'puddle_leaves': .6, 'feathers': .08, 'leaves': .1, 'litter': .035}
THICK = {'stones', 'cans', 'bottles', 'bricks', 'planks', 'concrete_bits', 'brick_bits', 'asphalt_bits', 'cones',
         'apples', 'chestnuts', 'hubcaps', 'tyre_bits', 'mushrooms', 'pebbles'}
# The sheets, in the atlas's order (four a row). use: where the generator lays it. A recipe is
# (subject, pieces a sheet); a kerb's recipe is a strip's.
SHEETS = (
    ('kerb', (('chippings', 1), ('pebbles', 14), ('soil_clods', 8), ('asphalt_bits', 4), ('leaf_rot', 3), ('twigs', 1))),
    ('kerb', (('leaf_oak', 8), ('leaf_green', 10), ('twigs', 2), ('seeds', 14), ('bark', 3), ('pebbles', 6), ('leaf_birch', 8))),
    ('kerb', (('butts', 14), ('caps', 4), ('paper', 2), ('leaf_rot', 5), ('glass', 7), ('pebbles', 8), ('leaf_green', 4), ('cans', 1))),
    ('kerb', (('mud_splat', 1), ('puddle_leaves', 1), ('asphalt_bits', 6), ('leaf_rot', 6), ('soil_clods', 8), ('pebbles', 8), ('weeds_crack', 2))),
    ('walk', (('leaf_birch', 26), ('leaf_green', 14), ('seeds', 24), ('twigs', 3), ('leaf_oak', 5), ('pebbles', 8))),
    ('walk', (('weeds_crack', 12), ('moss', 14), ('moss_patch', 2), ('grass_tufts', 2), ('dandelion', 2), ('pebbles', 10), ('leaf_green', 6))),
    ('walk', (('butts', 18), ('caps', 5), ('paper', 3), ('feathers', 4), ('glass', 8), ('gum', 26), ('leaf_green', 8), ('pebbles', 8))),
    ('walk', (('pebbles', 30), ('chippings', 1), ('soil_clods', 12), ('petals', 60), ('twigs', 2), ('leaf_green', 8))),
    ('yard', (('grass_tufts', 9), ('dandelion', 6), ('plantain', 6), ('clover', 3), ('nettles', 2), ('pebbles', 12), ('twigs', 2))),
    ('yard', (('brick_bits', 9), ('concrete_bits', 6), ('asphalt_bits', 9), ('bricks', 1), ('iron', 5), ('stones', 2), ('pebbles', 14), ('weeds_crack', 4))),
    ('yard', (('twigs', 9), ('bark', 10), ('cones', 8), ('needles', 8), ('planks', 1), ('leaf_green', 12), ('moss', 5), ('grass_tufts', 2))),
    ('yard', (('cans', 3), ('caps', 6), ('bags', 1), ('paper', 4), ('butts', 14), ('rags', 1), ('glass', 9), ('grass_tufts', 3), ('weeds_crack', 5))),
    ('road', (('tar_seal', 2), ('asphalt_bits', 5), ('pebbles', 6))),
    ('road', (('tyre', 2), ('pebbles', 8), ('leaf_rot', 2), ('asphalt_bits', 3))),
    ('road', (('mud_tracks', 2), ('soil_clods', 12), ('pebbles', 8))),
    ('road', (('tar_seal', 1), ('asphalt_bits', 8), ('pebbles', 10), ('leaf_rot', 3), ('leaf_green', 3))),
)
# the sheets (from 0) of what the woods and fields drop as well: an earth path takes only these
WILD = {4, 7, 8, 10}
# 1.4.0: two more atlases of the same layout (a row a use), so a tile's streets are not its
# neighbour's: a tile takes one atlas by its climate and its own number (generator.lua ROADS.bitsLib).
# A kerb's sheet may be a zone's own (a third word): it lies only where the tile's climate is that.
# The second of the temperate lands: what the first has none of (chestnuts, apples, poplar and plane
# leaves, mushrooms, bottles, hub caps, shreds of tyres), and the lumps a cleared street's snow leaves.
SHEETS_B = (
    ('kerb', (('chestnuts', 9), ('leaf_plane', 3), ('leaf_rot', 5), ('twigs', 1), ('pebbles', 10), ('seeds', 10), ('bark', 3))),
    ('kerb', (('apples', 5), ('leaf_poplar', 9), ('leaf_green', 6), ('soil_clods', 6), ('pebbles', 8), ('twigs', 1))),
    ('kerb', (('bottles', 1), ('cans', 2), ('bags', 1), ('butts', 10), ('caps', 4), ('glass', 6), ('pebbles', 8), ('leaf_rot', 3))),
    ('kerb', (('snow_lumps', 5), ('pebbles', 10), ('asphalt_bits', 4), ('chippings', 1)), 'snow'),
    ('walk', (('leaf_poplar', 14), ('leaf_plane', 4), ('seeds', 20), ('petals', 40), ('twigs', 2), ('pebbles', 8))),
    ('walk', (('chestnuts', 10), ('leaf_oak', 8), ('feathers', 5), ('gum', 20), ('butts', 8), ('pebbles', 10))),
    ('walk', (('grass_tufts', 3), ('plantain', 4), ('weeds_crack', 10), ('moss', 10), ('clover', 2), ('soil_clods', 8), ('pebbles', 8))),
    ('walk', (('sand_drift', 1), ('pebbles', 26), ('chippings', 1), ('caps', 4), ('paper', 2), ('leaf_green', 10), ('glass', 5))),
    ('yard', (('apples', 9), ('leaf_green', 14), ('twigs', 4), ('grass_tufts', 5), ('dandelion', 4), ('mushrooms', 6), ('bark', 4))),
    ('yard', (('leaf_pile', 1), ('leaf_rot', 10), ('twigs', 6), ('mushrooms', 8), ('moss', 8), ('cones', 5), ('needles', 5))),
    ('yard', (('tyre_bits', 2), ('hubcaps', 1), ('bottles', 2), ('rags', 1), ('iron', 6), ('planks', 1), ('grass_dry', 4), ('weeds_crack', 6), ('pebbles', 10))),
    ('yard', (('nettles', 3), ('thistle', 2), ('grass_dry', 6), ('plantain', 5), ('stones', 2), ('bricks', 1), ('pebbles', 12))),
    ('road', (('tyre_bits', 2), ('pebbles', 10), ('asphalt_bits', 6), ('glass', 6))),
    ('road', (('hubcaps', 1), ('chippings', 1), ('pebbles', 8), ('leaf_rot', 3), ('soil_clods', 6))),
    ('road', (('sand_drift', 1), ('pebbles', 12), ('asphalt_bits', 4), ('twigs', 1))),
    ('road', (('mud_splat', 1), ('soil_clods', 14), ('pebbles', 8), ('leaf_green', 4))),
)
# The warm lands' (the tropics, the dry and the Mediterranean): sand and dry grass for leaves and moss;
# palm litter and shells at a tropical kerb, bits of cactus and thistles at a dry one.
SHEETS_C = (
    ('kerb', (('palm', 1), ('shells', 9), ('sand_drift', 1), ('pebbles', 10), ('leaf_rot', 3), ('seeds', 8)), 'tropic'),
    ('kerb', (('shells', 14), ('sand_drift', 1), ('palm', 1), ('caps', 3), ('pebbles', 8), ('twigs', 1)), 'tropic'),
    ('kerb', (('cactus_bits', 2), ('sand_drift', 1), ('pebbles', 12), ('grass_dry', 2), ('stones', 1), ('asphalt_bits', 3)), 'dry'),
    ('kerb', (('thistle', 1), ('grass_dry', 3), ('sand_drift', 1), ('pebbles', 14), ('chippings', 1), ('cans', 1)), 'dry'),
    ('walk', (('sand_drift', 1), ('pebbles', 24), ('leaf_plane', 5), ('seeds', 16), ('petals', 30))),
    ('walk', (('butts', 12), ('caps', 5), ('paper', 3), ('glass', 6), ('pebbles', 12), ('leaf_plane', 3), ('feathers', 3))),
    ('walk', (('grass_dry', 4), ('weeds_crack', 8), ('pebbles', 16), ('soil_clods', 8), ('twigs', 2))),
    ('walk', (('sand_drift', 2), ('shells', 6), ('pebbles', 18), ('chippings', 1), ('seeds', 10))),
    ('yard', (('grass_dry', 9), ('thistle', 2), ('stones', 2), ('pebbles', 14), ('twigs', 3))),
    ('yard', (('palm', 1), ('leaf_plane', 6), ('twigs', 5), ('bark', 6), ('grass_dry', 4), ('seeds', 10))),
    ('yard', (('bricks', 1), ('brick_bits', 7), ('concrete_bits', 5), ('bottles', 2), ('cans', 2), ('bags', 1), ('grass_dry', 3), ('pebbles', 10))),
    ('yard', (('sand_drift', 2), ('stones', 3), ('grass_dry', 5), ('rags', 1), ('planks', 1), ('pebbles', 12))),
    ('road', (('sand_drift', 2), ('pebbles', 10), ('asphalt_bits', 4))),
    ('road', (('tyre', 2), ('sand_drift', 1), ('pebbles', 8))),
    ('road', (('tyre_bits', 1), ('pebbles', 10), ('chippings', 1), ('grass_dry', 1))),
    ('road', (('tar_seal', 2), ('sand_drift', 1), ('asphalt_bits', 6), ('pebbles', 6))),
)
WILD_B, WILD_C = {4, 6, 8, 9}, {4, 6, 8, 9}
# (the atlas's kind, the climate it lies in, its sheets, its wild ones)
SETS = (('street_bits', 'temperate', SHEETS, WILD), ('street_bits_b', 'temperate', SHEETS_B, WILD_B),
        ('street_bits_c', 'warm', SHEETS_C, WILD_C))
# Marks of the library's `mark` class, drawn dark on white: cut by their ink, not by their outline
MARKS = {'tar_seal': 1.7, 'tyre': 1.9, 'mud_tracks': 1.9, 'moss_patch': .3, 'gum': .03}
METRES.update(MARKS)
SOLID = {'glass', 'caps', 'cans', 'bricks', 'brick_bits', 'concrete_bits', 'asphalt_bits', 'stones', 'pebbles', 'apples', 'chestnuts', 'hubcaps'}
ALONG = {'tyre', 'mud_tracks'}              # lie along the road, never across it
# a mark's colour drawn toward the asphalt's dark (colour, share): rubber and tar are no black paint
TONE = {'tyre': ((44, 44, 46), .7), 'tar_seal': ((26, 26, 28), .6), 'gum': ((150, 148, 140), .5)}
# The covers' atlas: sixteen cells a metre square, a cover in the middle of each.
# (group, subject, how many looks, the cover's longer side in metres)
# 1.4.0: twenty-five cells, five a row (a metre is 408 px), and the subjects no rule laid: a kerb's
# drain and a telecom hatch. `old`: a post-Soviet town's cast iron, laid only there.
COVER_KIND, COVER_SIZE, COVER_CELL = 'street_covers', 4096, 512
COVER_COLS = COVER_SIZE // COVER_CELL
COVERS = (('old', 'manhole_old', 9, .7), ('manhole', 'manhole_concrete', 6, .74), ('manhole', 'manhole_round', 9, .66),
          ('hatch', 'manhole_square', 8, .62), ('hatch', 'plate_steel', 5, .9),
          ('valve', 'valve_cover', 6, .24), ('grate', 'drain_grate', 7, .5), ('kerbdrain', 'drain_kerb', 5, .6),
          ('telecom', 'hatch_telecom', 3, .8), ('tree', 'tree_grate', 6, 1.2))
COVER_ROOM = .95        # a cell's metre holds so much: a larger thing is drawn smaller in it, and laid at its size
SEEN = 24
# The marks' atlas (the library's `mark` class: a mark drawn dark on a plain pale surface): sixty-four
# cells, eight a row, a mark in each, its longer side upright. (subject, the takes that read as one from
# above, the mark's longer side in metres). A ground mark lies on asphalt as a flat quad (generator.lua ROADS.MARKS);
# the last four are a wall's, for a facade to lay (ROADS.MARKS.cell).
MARK_KIND, MARK_SIZE, MARK_CELL = 'street_marks', 4096, 512
MARK_COLS = MARK_SIZE // MARK_CELL
MARK_SHEET = (('crack_branch', (2, 4, 5, 6, 7, 11), 1.7), ('crack_long', (3, 7, 8, 10), 2.6), ('crack_net', (3, 4, 5, 7, 8), 1.6),
              ('pothole', (5, 6, 7, 9, 11), .8), ('patch_edge', (2, 5, 7, 9, 11), 1.9), ('tar_seal', (2, 3, 5, 10), 2.4),
              ('oil', (3, 5, 6, 8, 10, 11), .9), ('oil_drips', (2, 5, 8, 10), .8), ('tyre', (3, 4, 5, 7, 10), 2.6),
              ('puddle_dry', (7, 10, 11), 1.7), ('mud_tracks', (4, 7, 8, 10), 2.4), ('paint_splash', (3, 8, 11), .6),
              ('damp', (4, 5, 6, 10), 2.4), ('rust_run', (3, 5, 11), 1.5), ('moss_patch', (2, 5, 9), .8))
MARK_THIN = {'crack_branch', 'crack_long', 'crack_net'}     # a line of a pixel or two: drawn half as wide again
MARK_TRACK = {'tyre': 1.75, 'mud_tracks': 1.8}              # two tracks drawn away from the eye: laid flat, so far apart
# A wall's: in their own colour, upright as they were drawn, a soft edge broken into blots (the atlas
# is cut by its outline, not blended). subject: how far from the wall's colour a pixel is whole
MARK_WALL = {'damp': 62, 'rust_run': 105, 'moss_patch': 80}
MARK_TALL = {'damp': 1.9}     # drawn that much taller than its picture's band, which is a hand high
# the asphalt a mark is drawn on: its dark is the asphalt's own grey times the mark's shade of its paper
MARK_GROUND = (86, 86, 85)
# The first pictures of a subject each class is cut from: the library still grows on rented GPUs, and
# a longer list moves the sheets, the atlas and the table in the mod (test_scatter_art). Raise one
# with VERSION when the new pictures are wanted.
FIRST = {'scatter': 18, 'mark': 12, 'cover': SEEN}
# What autumn adds to every sheet (a strip of a kerb's takes a third)
AUTUMN = (('leaf_maple', 30), ('leaf_oak', 18), ('leaf_birch', 26), ('leaf_poplar', 12), ('leaf_rot', 8), ('leaves', 10))
AUTUMN_ROAD = (('leaf_maple', 6), ('leaf_birch', 8), ('leaf_rot', 4), ('leaves', 4))     # a carriageway's cars blow them off
# A subject asked on white before the scatter class stands in for one not drawn yet
ALSO = {'leaf_maple': ('mark', 'mark-leaves'), 'leaves': ('mark', 'mark-leaves'), 'litter': ('mark', 'mark-litter'),
        'butts': ('mark', 'mark-litter')}


def side_by_side(work, items):
    """[work(item)] in their order, a few at a time (numpy and OpenCV leave the interpreter free)."""
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(work, items))


def ready():
    return (SOURCE / 'scatter').is_dir() and LUA.exists()


def seen(cls, pattern):
    """The pictures of a class that the art is cut from: the first FIRST[cls] of each subject."""
    out, count = [], {}
    for path in sorted((SOURCE / cls).glob(pattern)):
        subject = path.stem.rsplit('-', 1)[0]
        count[subject] = count.get(subject, 0) + 1
        if count[subject] <= FIRST[cls]:
            out.append(path)
    return out


def named():
    """The names of the pictures the atlases may draw of, for the census of the library (library2d.named):
    every take of a scattered thing and of a cover, the marks by number."""
    things = {key for _, _, sheets, _ in SETS for sheet in sheets for key, _ in sheet[1]} | {key for key, _ in AUTUMN + AUTUMN_ROAD}
    out = [f'scatter-{key}-{k:02d}' for key in things for k in range(FIRST['scatter'])]
    out += [f'cover-{name}-{k:02d}' for _, name, count, _ in COVERS for k in range(count)]
    out += [f'mark-{name}-{k:02d}' for name, takes, _ in MARK_SHEET for k in takes]
    out += [f'{name}-{k:02d}' for _, name in ALSO.values() for k in range(FIRST['mark'])]
    return out


def stamp():
    """What the built atlases answer to: the version and the pictures they are cut from. The library
    still grows, and a new picture of a cover moves the others in the atlas (the table in the mod
    goes with it: test_scatter_art)."""
    seen = hashlib.sha1()
    for cls in ('scatter', 'cover', 'mark'):
        for path in globals()['seen'](cls, '*.png'):
            seen.update(f'{path.name}:{path.stat().st_size};'.encode())
    return f'{VERSION}:{SEEN}:{seen.hexdigest()[:12]}'


def background(bgr):
    """Mask of the flat colour a picture's things lie on: what is like the picture's rim and joined
    to it. Magenta and cyan are told by hue, white and grey by nearness to the rim's colour."""
    import cv2
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    rim = np.concatenate([hsv[:10].reshape(-1, 3), hsv[-10:].reshape(-1, 3), hsv[:, :10].reshape(-1, 3),
                          hsv[:, -10:].reshape(-1, 3)])
    bh, bs, bv = np.median(rim[:, 0]), np.median(rim[:, 1]), np.median(rim[:, 2])
    if bs > 90:
        like = (np.abs((h - bh + 90) % 180 - 90) < 14) & (s > .4 * bs) & (v > 50)
    else:
        like = (s < bs + 28) & (np.abs(v - bv) < 26)
    like = like.astype(np.uint8)
    count, labels = cv2.connectedComponents(like, connectivity=4)
    edge = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    # a pocket of the colour shut inside a piece (between a twig's forks) is background too when large
    back = np.isin(labels, edge[edge > 0]) & (like > 0)
    sizes = np.bincount(labels.ravel())
    pockets = np.isin(labels, np.where(sizes > 60)[0][1:]) & (like > 0)
    return back | pockets, bs > 90, bh


def pieces(path, least=.0006, most=.5, whole=False):
    """The separate things of a scatter picture as RGBA images, their colour kept clean of the
    background at the rim. least, most: a piece's share of the picture's area."""
    import cv2
    bgr = cv2.imread(str(path))
    if bgr is None:
        return []
    back, vivid, hue = background(bgr)
    solid = (~back).astype(np.uint8)
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    area = bgr.shape[0] * bgr.shape[1]
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    if vivid:
        # the background seen through glass and thrown onto white plastic: its grey, not its colour
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
        tinted = (np.abs((hsv[..., 0] - hue + 90) % 180 - 90) < 20) & (hsv[..., 1] > 12)
        grey = rgb.max(axis=2, keepdims=True) * .92
        rgb = np.where(tinted[..., None], grey, rgb).astype(np.uint8)
    else:
        tinted = np.zeros(bgr.shape[:2], bool)
    out = []
    for k in range(1, count):
        x, y, w, h, n = stats[k]
        if n < least * area or n > most * area or x == 0 or y == 0 or x + w >= bgr.shape[1] or y + h >= bgr.shape[0]:
            continue                                    # dust, a merged heap, or a piece cut by the picture's edge
        pad = 3
        x0, y0, x1, y1 = max(0, x - pad), max(0, y - pad), min(bgr.shape[1], x + w + pad), min(bgr.shape[0], y + h + pad)
        mask = (labels[y0:y1, x0:x1] == k).astype(np.uint8)
        mask = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=1 if vivid else 2)
        if mask.sum() < least * area * .5:
            continue
        # clear glass and plastic are the background itself: no piece. Nor is a splinter of a solid thing.
        if (tinted[y0:y1, x0:x1] & (mask > 0)).sum() > .5 * mask.sum() or (whole and mask.sum() < .45 * mask.size):
            continue
        alpha = cv2.GaussianBlur(mask * 255, (0, 0), .8)
        colour = rgb[y0:y1, x0:x1].copy()
        # the background's colour bleeds into the rim: take the rim's colour from inside the piece
        inner = cv2.erode(mask, np.ones((5, 5), np.uint8))
        if inner.any():
            blur = cv2.blur(colour.astype(np.float32) * inner[..., None], (9, 9))
            weight = cv2.blur(inner.astype(np.float32), (9, 9))[..., None]
            near = blur / np.maximum(weight, 1e-4)
            rim = (inner == 0) & (weight[..., 0] > .02)
            colour = np.where(rim[..., None], near, colour).astype(np.uint8)
        out.append(Image.fromarray(np.dstack([colour, alpha]), 'RGBA'))
    return out


def ink(path, key):
    """The separate marks of a picture drawn dark on white, as RGBA: what differs from the paper,
    near strokes joined into one mark (a tyre's track is hundreds of tread blocks)."""
    import cv2
    bgr = cv2.imread(str(path))
    if bgr is None:
        return []
    rim = np.concatenate([bgr[:8].reshape(-1, 3), bgr[-8:].reshape(-1, 3), bgr[:, :8].reshape(-1, 3), bgr[:, -8:].reshape(-1, 3)])
    paper = np.median(rim, axis=0)
    # (the paper is unevenly lit: a blurred picture of it is the local white)
    local = cv2.GaussianBlur(np.where((np.abs(bgr.astype(int) - paper).max(axis=2) < 30)[..., None], bgr, paper).astype(np.float32), (0, 0), 25)
    far = np.abs(bgr.astype(np.float32) - local).max(axis=2)
    alpha = np.clip((far - 22) / 30, 0, 1)
    joined = cv2.dilate((alpha > .5).astype(np.uint8), np.ones((15, 15), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
    if key in TONE:
        colour, share = TONE[key]
        rgb = rgb * (1 - share) + np.array(colour, np.float32) * share
    out, area = [], bgr.shape[0] * bgr.shape[1]
    for k in range(1, count):
        x, y, w, h, n = stats[k]
        if n < .0004 * area or n > .6 * area:
            continue
        a = alpha[y:y + h, x:x + w] * (labels[y:y + h, x:x + w] == k)
        if (a > .5).sum() < .00015 * area or (key == 'tar_seal' and max(w, h) < 2.5 * min(w, h)):
            continue                                # dust; a whole grid of seals drawn as one (a single line is long and narrow)
        out.append(Image.fromarray(np.dstack([rgb[y:y + h, x:x + w], a * 255]).astype(np.uint8), 'RGBA'))
    return out


def square(rgba, outer):
    """(picture, True) of a four-cornered cover seen at a slant, its trapezium made a rectangle; (None, False)
    where its outline has no four corners."""
    import cv2
    hull = cv2.convexHull(outer)
    for part in (.02, .03, .045, .06):
        quad = cv2.approxPolyDP(hull, part * cv2.arcLength(hull, True), True)
        if len(quad) == 4:
            break
    if len(quad) != 4 or not .94 < cv2.contourArea(hull) / max(1., cv2.contourArea(quad)) < 1.06:       # (a round one: 1.57)
        return None, False
    pts = quad.reshape(4, 2).astype(np.float32)
    pts = pts[np.argsort(pts[:, 1])]
    (a, b), (d, c) = sorted(pts[:2].tolist()), sorted(pts[2:].tolist())
    src = np.float32([a, b, c, d])
    w = int((np.hypot(b[0] - a[0], b[1] - a[1]) + np.hypot(c[0] - d[0], c[1] - d[1])) / 2)
    h = int((np.hypot(d[0] - a[0], d[1] - a[1]) + np.hypot(c[0] - b[0], c[1] - b[1])) / 2)
    turn = cv2.getPerspectiveTransform(src, np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    return cv2.warpPerspective(rgba, turn, (w, h), flags=cv2.INTER_LINEAR), True


def cover(path):
    """A cover photographed from above on a flat colour, as (RGBA, how much of it the background's
    colour tints). What shows through its holes is the dark of the pit, not the road."""
    import cv2
    bgr = cv2.imread(str(path))
    if bgr is None:
        return None, 1
    back, vivid, _ = background(bgr)
    solid = cv2.morphologyEx((~back).astype(np.uint8), cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    contours, _ = cv2.findContours(solid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None, 1
    outer = max(contours, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(outer)
    if x <= 1 or y <= 1 or x + w >= bgr.shape[1] - 1 or y + h >= bgr.shape[0] - 1 or cv2.contourArea(outer) < .05 * bgr.shape[0] * bgr.shape[1]:
        return None, 1                              # cut by the picture's edge, or not a cover
    hull = np.zeros(bgr.shape[:2], np.uint8)
    cv2.drawContours(hull, [outer], -1, 1, -1)
    hull = cv2.erode(hull, np.ones((3, 3), np.uint8), iterations=2)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
    rim = np.concatenate([hsv[:10].reshape(-1, 3), hsv[-10:].reshape(-1, 3)])
    hue = np.median(rim[:, 0])
    tinted = (np.abs((hsv[..., 0] - hue + 90) % 180 - 90) < 24) & (hsv[..., 1] > 45) & (hull > 0)
    holes = tinted & (hsv[..., 1] > 150) & (hsv[..., 2] > 120)
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
    grey = rgb.mean(axis=2, keepdims=True)
    rgb = np.where(tinted[..., None], grey * .9, rgb)                   # a reflection of the background: its grey
    rgb = np.where(holes[..., None], np.array([16, 15, 14], np.float32), rgb)
    alpha = cv2.GaussianBlur(hull * 255, (0, 0), 1)
    whole = np.dstack([rgb, alpha]).astype(np.uint8)
    flatted, done = square(whole, outer)
    if done:
        return Image.fromarray(flatted, 'RGBA'), float(tinted.sum() - holes.sum()) / max(1, hull.sum())
    piece = Image.fromarray(whole, 'RGBA').crop((x, y, x + w, y + h))
    # (how round or square it stands: a cover seen at a slant is a trapezium)
    fill = cv2.contourArea(outer) / max(1, w * h)
    slant = abs(w - h) / max(w, h)
    return piece, float(tinted.sum() - holes.sum()) / max(1, hull.sum()) + (0 if fill > .7 else 1) + slant * .3


def covers(cache={}):
    """The covers of the atlas in its cells' order: (group, RGBA or None, metres)."""
    if 'list' not in cache:
        out = []
        for group, subject, count, metres in COVERS:
            found = []
            # (the first SEEN of a subject's pictures: the library still grows, and the best of a
            # longer list would move the covers' cells, and the table in the mod with them)
            for piece, bad in side_by_side(cover, seen('cover', f'cover-{subject}-*.png')):
                if piece is not None:
                    found.append((bad, len(found), piece))
            found.sort(key=lambda e: e[:2])
            for k in range(count):
                out.append((group, found[k][2] if k < len(found) else None, metres))
        cache['list'] = out
    return cache['list']


def cover_atlas():
    """(colour, outline) of the covers' atlas."""
    import shop_art
    rgba = Image.new('RGBA', (COVER_SIZE, COVER_SIZE), (0, 0, 0, 0))
    for index, (_, piece, metres) in enumerate(covers()):
        if piece is None:
            continue
        scale = min(metres, COVER_ROOM) * COVER_CELL / max(piece.size)
        p = piece.resize((max(2, round(piece.width * scale)), max(2, round(piece.height * scale))), Image.LANCZOS)
        cx, cy = index % COVER_COLS * COVER_CELL + COVER_CELL // 2, index // COVER_COLS * COVER_CELL + COVER_CELL // 2
        rgba.paste(p, (cx - p.width // 2, cy - p.height // 2), p)
    return shop_art.spread(rgba), rgba.getchannel('A')


def flat(bgr, metres, long):
    """Two tracks drawn running away from the eye, seen from above: the outer edges of the pair made parallel."""
    import cv2
    grey = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    on = np.median(grey) - cv2.GaussianBlur(grey, (0, 0), 2) > 24
    rows = [y for y in range(on.shape[0]) if on[y].sum() > 6]
    if len(rows) < on.shape[0] // 2:
        return None

    def edge(at):
        xs, ys = np.array([np.flatnonzero(on[y])[at] for y in rows], float), np.array(rows, float)
        line = np.polyfit(ys, xs, 1)
        for _ in range(6):                          # (less the rows whose outermost pixel is a speck)
            off = np.abs(np.polyval(line, ys) - xs)
            near = off <= max(3., np.median(off) * 1.5)
            xs, ys = xs[near], ys[near]
            line = np.polyfit(ys, xs, 1)
        return line
    left, right = edge(0), edge(-1)
    y0, y1, h, w = rows[0], rows[-1], 1000, int(1000 * metres / long)
    pad = int(w * .04)
    src = np.float32([[np.polyval(left, y0), y0], [np.polyval(right, y0), y0], [np.polyval(right, y1), y1], [np.polyval(left, y1), y1]])
    dst = np.float32([[pad, 0], [w - pad, 0], [w - pad, h], [pad, h]])
    return cv2.warpPerspective(bgr, cv2.getPerspectiveTransform(src, dst), (w, h), flags=cv2.INTER_AREA, borderMode=cv2.BORDER_REPLICATE)


def mark(path, subject='', metres=1.):
    """A mark of the library as RGBA, or None: what differs from its plain surface, its colour the
    asphalt's grey times the mark's shade of that surface (dark multiplies), its longer side upright."""
    import cv2
    bgr = cv2.imread(str(path))
    if bgr is None:
        return None
    if subject in MARK_TRACK:
        bgr = flat(bgr, MARK_TRACK[subject], metres)
        if bgr is None:
            return None
    rim = np.concatenate([bgr[:8].reshape(-1, 3), bgr[-8:].reshape(-1, 3), bgr[:, :8].reshape(-1, 3), bgr[:, -8:].reshape(-1, 3)])
    paper = np.median(rim if subject not in MARK_TRACK else bgr[:, bgr.shape[1] // 2 - 20:bgr.shape[1] // 2 + 20].reshape(-1, 3), axis=0)
    plain = np.abs(bgr.astype(int) - paper).max(axis=2) < 30
    local = cv2.GaussianBlur(np.where(plain[..., None], bgr, paper).astype(np.float32), (0, 0), 25)
    far = np.abs(bgr.astype(np.float32) - local).max(axis=2)
    alpha = np.clip((far - 14) / 30, 0, 1)
    if subject in MARK_THIN:
        alpha = cv2.dilate(alpha, np.ones((3, 3), np.uint8))
    alpha = cv2.GaussianBlur(alpha, (0, 0), 1.2)
    reach = 9 if subject in MARK_THIN else 21
    solid = cv2.dilate((alpha > (.7 if subject in MARK_THIN else .5)).astype(np.uint8), np.ones((reach, reach), np.uint8))
    # (specks of the plain surface away from the mark are none of it, and make its cell no wider)
    n, label, stats, _ = cv2.connectedComponentsWithStats(solid)
    if n > 2:
        keep = np.flatnonzero(stats[:, cv2.CC_STAT_AREA] >= (.25 if subject in MARK_THIN else .04) * stats[1:, cv2.CC_STAT_AREA].max())
        solid = np.isin(label, keep[keep > 0]).astype(np.uint8)
        alpha = alpha * solid
    if solid.sum() < (.0015 if subject in MARK_THIN else .004) * solid.size or solid.sum() > .9 * solid.size:
        return None                                 # nothing drawn, or a picture with no plain surface
    ys, xs = np.nonzero(solid)
    x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    shade = np.clip(bgr.astype(np.float32) / np.maximum(local, 1), 0, 1.6)[..., ::-1]
    rgb = np.clip(shade * np.array(MARK_GROUND, np.float32), 0, 255)
    piece = Image.fromarray(np.dstack([rgb, alpha * 255]).astype(np.uint8), 'RGBA').crop((x0, y0, x1, y1))
    return piece.transpose(Image.ROTATE_90) if piece.width > piece.height else piece


def wall_mark(path, subject):
    """A wall's mark as RGBA in its own colour, or None: the picture less the plain wall behind it. What
    is half there is there in half of its pixels."""
    import cv2
    bgr = cv2.imread(str(path))
    if bgr is None:
        return None
    img = bgr.astype(np.float32)
    h, w = img.shape[:2]
    wall = np.median(img[h // 8:h // 2, :w // 8].reshape(-1, 3), axis=0)
    share = np.clip((np.abs(img - wall).max(axis=2) - 9) / MARK_WALL[subject], 0, 1)
    share = cv2.GaussianBlur(share, (0, 0), w / 700)
    # its colour less the wall's that shows through; taken before the ends are thinned
    part = np.maximum(share[..., None], .4)
    own = np.clip((img - (1 - part) * wall) / part, 0, 255)
    if subject == 'damp':                           # the band at the wall's foot, thinning to its two ends
        band = share[int(h * .72):]
        if band[band.shape[0] // 2:].mean() < .1:
            return None
        ends = np.clip(np.minimum(np.arange(w), np.arange(w)[::-1]) / (w * .16), 0, 1)
        y0, y1, x0, x1 = int(h * .8), int(h * .985), 0, w        # (less the joint with the ground)
        share = share * ends
    else:
        solid = cv2.dilate((share > .3).astype(np.uint8), np.ones((15, 15), np.uint8))
        if not .012 * solid.size < solid.sum() < .7 * solid.size:
            return None
        ys, xs = np.nonzero(solid)
        y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
        if subject == 'rust_run':                   # it runs out downwards, not at the picture's edge
            share = share * np.clip((h - np.arange(h)) / (h * .35), 0, 1)[:, None]
    # blots of a few sizes, not specks: specks of a texel are gone from the second mip on
    rng = np.random.default_rng(int(hashlib.sha1(path.name.encode()).hexdigest()[:8], 16))
    noise = sum(k * cv2.resize(rng.random((h // cell + 2, w // cell + 2), np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
                for cell, k in ((w // 14, .45), (w // 40, .35), (w // 110, .2)))
    noise = (noise - noise.mean()) / noise.std() * .2 + .4
    alpha = np.where(share > np.clip(noise, .08, .9), 255, 0).astype(np.uint8)
    out = Image.fromarray(np.dstack([own[..., ::-1].astype(np.uint8), alpha]), 'RGBA').crop((x0, y0, x1, y1))
    return out.resize((out.width, round(out.height * MARK_TALL[subject])), Image.LANCZOS) if subject in MARK_TALL else out


def marks(cache={}):
    """The marks of the atlas in its cells' order: (subject, RGBA or None, metres)."""
    if 'list' not in cache:
        out = []
        jobs = [(subject, SOURCE / 'mark' / f'mark-{subject}-{take:02d}.png', metres) for subject, takes, metres in MARK_SHEET for take in takes]
        cut = side_by_side(lambda job: wall_mark(job[1], job[0]) if job[0] in MARK_WALL else mark(job[1], job[0], job[2]), jobs)
        out = [(subject, piece, metres) for (subject, _, metres), piece in zip(jobs, cut)]
        cache['list'] = out
    return cache['list']


def mark_atlas():
    """(colour, outline) of the marks' atlas: a mark in the middle of its cell, as large as the cell lets."""
    import shop_art
    rgba = Image.new('RGBA', (MARK_SIZE, MARK_SIZE), (0, 0, 0, 0))
    for index, (_, piece, _) in enumerate(marks()):
        if piece is None:
            continue
        scale = (MARK_CELL - 24) / max(piece.size)
        p = piece.resize((max(2, round(piece.width * scale)), max(2, round(piece.height * scale))), Image.LANCZOS)
        cx, cy = index % MARK_COLS * MARK_CELL + MARK_CELL // 2, index // MARK_COLS * MARK_CELL + MARK_CELL // 2
        rgba.paste(p, (cx - p.width // 2, cy - p.height // 2), p)
    return shop_art.spread(rgba), rgba.getchannel('A')


def stock(key, cache={}):
    """Every cut piece of a subject, from all its pictures, in the pictures' order."""
    if key not in cache:
        found = []
        for part in side_by_side(lambda path: pieces(path, whole=key in SOLID), seen('scatter', f'scatter-{key}-*.png')):
            found.extend(part)
        if not found and key in MARKS:
            for path in seen('mark', f'mark-{key}-*.png'):
                found.extend(ink(path, key))
        if not found and key in ALSO:
            for path in seen(ALSO[key][0], ALSO[key][1] + '-*.png'):
                found.extend(pieces(path))
        if found:
            # the middle piece is the subject's size; the others keep theirs against it, within reason
            mid = sorted(max(p.size) for p in found)[len(found) // 2]
            found = [(p, min(2., max(.5, max(p.size) / mid))) for p in found]
        cache[key] = found
    return cache[key]


def lay(sheet, shade, key, count, r, box, dense):
    """Lays `count` pieces of a subject into box (x0, y0, x1, y1) of the sheet; dense: toward the
    box's right edge (a kerb's strip: what the wind and the water bring lies against the kerb)."""
    found = stock(key)
    if not found:
        return 0
    x0, y0, x1, y1 = box
    for _ in range(count):
        piece, rel = found[r.randrange(len(found))]
        side = METRES.get(key, .1) * rel * r.uniform(.85, 1.15) * PXM
        scale = side / max(piece.size)
        p = piece.resize((max(2, round(piece.width * scale)), max(2, round(piece.height * scale))), Image.LANCZOS)
        p = p.rotate(r.choice((0, 180)) + r.uniform(-3, 3) if key in ALONG else r.uniform(0, 360), Image.BICUBIC, expand=True)
        if r.random() < .5:
            p = p.transpose(Image.FLIP_LEFT_RIGHT)
        if p.width >= x1 - x0 - 4 or p.height >= y1 - y0 - 4:
            continue
        if dense:
            x = x1 - p.width - 2 - int((x1 - x0 - p.width - 4) * r.random() ** 2.2)
        else:
            x = r.randint(x0 + 2, x1 - p.width - 2)
        y = r.randint(y0 + 2, y1 - p.height - 2)
        if key in THICK:
            # what stands off the ground darkens it beside itself
            a = np.asarray(p.getchannel('A'))
            under = Image.fromarray(a)
            d = min(4, max(2, round(side * .03)))
            shade.paste(Image.new('RGBA', p.size, (34, 34, 36, 255)), (x + d, y + d), under)
        sheet.paste(p, (x, y), p)
    return count


def compose(index, autumn, sheets=SHEETS, name=''):
    """Sheet `index` of an atlas's sheets as (RGBA of the pieces, RGBA of their shadows)."""
    use, recipe = sheets[index][:2]
    r = random.Random(int(hashlib.sha1(f'{VERSION}:{name}:{index}:{int(autumn)}'.encode()).hexdigest()[:8], 16))
    sheet = Image.new('RGBA', (CELL, CELL), (0, 0, 0, 0))
    shade = Image.new('RGBA', (CELL, CELL), (0, 0, 0, 0))
    boxes = [(k * CELL // STRIPS, 0, (k + 1) * CELL // STRIPS, CELL) for k in range(STRIPS)] if use == 'kerb' else [(0, 0, CELL, CELL)]
    for box in boxes:
        # the large pieces first, the small ones lie on them
        plan = list(recipe) + ([(k, max(1, n // len(boxes))) for k, n in (AUTUMN_ROAD if use == 'road' else AUTUMN)] if autumn else [])
        for key, count in sorted(plan, key=lambda e: -METRES.get(e[0], .1)):
            lay(sheet, shade, key, count, r, box, use == 'kerb')
    return sheet, shade


def atlas(autumn=False, sheets=SHEETS, name=''):
    """(colour, outline) of a season: the sheets four a row, their shadows under the pieces."""
    import shop_art
    rgba = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    for index in range(len(sheets)):
        sheet, shade = compose(index, autumn, sheets, name)
        at = (index % 4 * CELL, index // 4 * CELL)
        rgba.paste(shade, at, shade)
        rgba.paste(sheet, at, sheet)
    return shop_art.spread(rgba), rgba.getchannel('A')


def build(r):
    """The atlases, flipped like every sheet of the planet so v grows upward. Without the library
    there is no file."""
    if not ready():
        return False
    flip = Image.FLIP_TOP_BOTTOM
    made = [('street_bits', atlas(False)), ('street_bits_autumn', atlas(True))]
    made += [(kind, atlas(False, sheets, kind)) for kind, _, sheets, _ in SETS[1:]]
    made.append((MARK_KIND, mark_atlas()))
    for kind, (colour, alpha) in made:
        colour.transpose(flip).save(r / f'{kind}.color.png')
        alpha.resize((SMALL, SMALL), Image.LANCZOS).convert('RGB').transpose(flip).save(r / f'{kind}_o.data.png')
    colour, alpha = cover_atlas()
    colour.transpose(flip).save(r / f'{COVER_KIND}.color.png')
    alpha.convert('RGB').transpose(flip).save(r / f'{COVER_KIND}_o.data.png')
    (r / 'street_bits.version').write_text(stamp())
    return True


def lua_text():
    """bits_lib.lua: where each sheet lies in the atlas and what it is for."""
    def sheet_rows(sheets, wild, pad):
        out = []
        for index, sheet in enumerate(sheets):
            u0, v1 = index % 4 / 4, 1 - index // 4 / 4
            more = (', wild = true' if index in wild else '') + (f", zone = '{sheet[2]}'" if len(sheet) > 2 else '')
            out.append(f"{pad}{{use = '{sheet[0]}', uv = {{{u0:g}, {v1 - .25:g}, {u0 + .25:g}, {v1:g}}}{more}}},")
        return out
    rows = sheet_rows(SHEETS, WILD, '    ')
    set_rows = [f"    {{kind = '{SETS[0][0]}', zone = '{SETS[0][1]}'}},"]
    for kind, zone, sheets, wild in SETS[1:]:
        set_rows += [f"    {{kind = '{kind}', zone = '{zone}', sheets = {{", *sheet_rows(sheets, wild, '      '), '    }},']
    groups = {}
    cell = COVER_CELL / COVER_SIZE                                              # a cell of the atlas, a metre of the street
    for index, (group, piece, metres) in enumerate(covers()):
        if piece is None:
            continue
        scale = metres / max(piece.size)
        w, h = piece.width * scale + .04, piece.height * scale + .04           # (metres, with a rim for the mips)
        cu, cv = (index % COVER_COLS + .5) * cell, 1 - (index // COVER_COLS + .5) * cell
        k = cell * min(1, COVER_ROOM / metres)                                  # (what is larger than its cell is drawn smaller there)
        groups.setdefault(group, []).append(
            f"      {{size = {{{w:.3f}, {h:.3f}}}, uv = {{{cu - w / 2 * k:.4f}, {cv - h / 2 * k:.4f}, {cu + w / 2 * k:.4f}, {cv + h / 2 * k:.4f}}}}},")
    cover_rows = []
    for group in sorted(groups):
        cover_rows += [f'    {group} = {{', *groups[group], '    },']
    mark_groups = {}
    for index, (subject, piece, metres) in enumerate(marks()):
        if piece is None:
            continue
        # (the mark as it lies in its cell: its longer side `metres`, upright)
        fit = (MARK_CELL - 24) / max(piece.size)
        pw, ph = piece.width * fit / MARK_SIZE, piece.height * fit / MARK_SIZE
        cu, cv = (index % MARK_COLS + .5) / MARK_COLS, 1 - (index // MARK_COLS + .5) / MARK_COLS
        w, h = metres * piece.width / max(piece.size), metres * piece.height / max(piece.size)
        mark_groups.setdefault(subject, []).append(
            f"      {{size = {{{w:.3f}, {h:.3f}}}, uv = {{{cu - pw / 2:.4f}, {cv - ph / 2:.4f}, {cu + pw / 2:.4f}, {cv + ph / 2:.4f}}}}},")
    mark_rows = []
    for subject, _, _ in MARK_SHEET:
        if subject in mark_groups:
            mark_rows += [f'    {subject} = {{', *mark_groups[subject], '    },']
    return '\n'.join([
        '-- Generated by earthng/scatter_art.py --lua: do not edit.',
        '-- Sheets of small things on the ground (leaves, grit, litter, weeds) in the atlas street_bits:',
        '-- a sheet is `metres` square; a kerb\'s sheet is `strips` strips side by side, each `metres` long',
        '-- and dense at its right edge (u grows toward the kerb).',
        'return {',
        f'  version = {VERSION},',
        f"  kind = 'street_bits', art = '/e2r_stream/fast-art/v10/real/street_bits.color.dds',",
        f'  metres = {CELL / PXM:g}, strips = {STRIPS},',
        '  sheets = {',
        *rows,
        '  },',
        "  -- more atlases of the same layout: a tile takes one by its climate (zone) and its own number; the",
        "  -- first is the table above. A kerb's sheet with a zone of its own lies only in that climate.",
        '  sets = {',
        *set_rows,
        '  },',
        '  -- covers in the asphalt and the pavement, from above, in the atlas street_covers: size in metres',
        "  -- (old: a post-Soviet town's cast iron)",
        f"  coverKind = '{COVER_KIND}',",
        '  covers = {',
        *cover_rows,
        '  },',
        '  -- marks on asphalt (cracks, sealed seams, potholes, oil, tyres, dried puddles) and on walls (damp,',
        "  -- rust runs, moss: upright, v up the wall) in the atlas street_marks: size in metres, a ground mark's longer side along v",
        f"  markKind = '{MARK_KIND}', markArt = '/e2r_stream/fast-art/v10/real/{MARK_KIND}.color.dds',",
        '  marks = {',
        *mark_rows,
        '  },',
        '}',
        ''])


def look(out):
    """Contact sheets of the cut pieces, a class of things a sheet, and the atlases on asphalt's grey."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    keys = sorted({k for _, _, sheets, _ in SETS for sheet in sheets for k, _ in sheet[1]} | {k for k, _ in AUTUMN})
    for old in out.glob('pieces-*.jpg'):
        old.unlink()
    missing = []
    for key in keys:
        found = stock(key)
        if not found:
            missing.append(key)
            continue
        sheet = Image.new('RGB', (1600, 500), (96, 96, 98))
        x = y = row = 0
        for p, _ in found:
            p = p.resize((max(1, p.width // 2), max(1, p.height // 2)), Image.LANCZOS)
            if x + p.width > sheet.width:
                x, y, row = 0, y + row + 6, 0
            if y + p.height > sheet.height:
                break
            sheet.paste(p, (x, y), p)
            x, row = x + p.width + 6, max(row, p.height)
        sheet.save(out / f'pieces-{key}.jpg', quality=88)
    for kind, made in (('street_bits', atlas(False)), ('street_bits_autumn', atlas(True)), (COVER_KIND, cover_atlas()),
                       *[(kind, atlas(False, sheets, kind)) for kind, _, sheets, _ in SETS[1:]], (MARK_KIND, mark_atlas())):
        colour, alpha = made
        ground = Image.new('RGB', colour.size, (96, 96, 98))
        ground.paste(colour, (0, 0), alpha.point(lambda v: 255 if v >= REF else 0))
        ground.resize((2048, 2048), Image.LANCZOS).save(out / f'{kind}.jpg', quality=88)
    print('no pictures yet:', ', '.join(missing) or 'none')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--look', help='write contact sheets of the cut pieces and the atlases into this folder')
    p.add_argument('--lua', action='store_true', help='write bits_lib.lua')
    a = p.parse_args()
    if a.look:
        look(a.look)
    if a.lua:
        LUA.write_text(lua_text(), encoding='utf8', newline='\n')
        print(LUA)
