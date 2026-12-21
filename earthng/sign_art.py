"""What stands off a shop's wall, what shows behind its glass, and the pictures of a town's blank surfaces.

  python earthng/sign_art.py --sheet out/lib140/signs    # the four atlases with their cells marked, to look at
  python earthng/sign_art.py --lua                       # choose anew: sign_art.json and e2r/sign_lib.lua

A library shop front (shop_art) is a flat photograph on a wall, and so were the older fronts (21.12,
the user: shops look pasted on). Three classes of the picture library (earthng/assetlab,
data/library2d/raw, kept out of Git) give a shop what stands off its wall and a town its pictures:

  signbody    objects on magenta: awnings and canopies (a sloped sheet and its valance over the
              window), blade signs and the pharmacy's green box (out on a bracket, two faces), blank
              boards and lightboxes (the shop's name on their face where its front has no fascia),
              pavement boards, city-light panels and poster cases (a poster on their white face)
  shopwindow  a shop window with the goods of a trade behind the glass: the display of a front
              that is not the library's (the drawn bays of fast_storefront)
  picture     murals for the blank gable end of a block of flats, and wordless posters for
              billboards, city-lights, poster cases and advertising columns

Four atlases, the same for every region (a subject that belongs to one says so: SUBJECT_REGION):

  sign_body.color / _o.data / .glow    the cut objects, their outlines, what shines by night
  sign_display.color                   a cell a trade and take
  sign_mural.color                     the murals, 1008 px
  sign_poster.color                    posters upright (city-lights, cases, columns) and wide (billboards)

sign_lib.lua tells the generator (generator.lua BLD.SIGN) where each lies. The model was asked for no
words, brands or people; a take that shows any is in REJECT, and the two trades whose every window has
a shopkeeper in it (butcher, greengrocer) keep the goods and the ceiling and lose the band between.
A planet built where the library is absent has no atlas, and the generator draws as before.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import shop_art

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / 'data' / 'library2d' / 'raw'
LUA = ROOT / 'mod/lua/ge/extensions/e2r/sign_lib.lua'
CHOSEN = HERE / 'sign_art.json'             # what build() packs: written by --lua, so a planet build repeats it
VERSION = '1'                               # change whenever a cell, its place or its face changes
REF = 128
GUTTER = 12
KINDS = ('sign_body', 'sign_display', 'sign_mural', 'sign_poster')

# --- the objects -------------------------------------------------------------------------------
BODY_SIZE = (4096, 2048)
# subject: n takes; px its cell is tall; the least and most a usable cut is wide for its height;
# tall, m: how tall it stands in the world (the generator scales an awning to its window instead);
# face: its blank face takes letters or a poster; glow: the face shines by night; holes: the
# background shows through it (a bracket's scrolls, an A-frame's legs)
BODIES = {
    'awning': dict(n=6, px=176, wide=(2.5, 6.5), tall=.95),
    'awning_plain': dict(n=6, px=176, wide=(2.5, 6.5), tall=.95),
    'canopy_dutch': dict(n=4, px=176, wide=(1.6, 6.5), tall=1.0, top=True),
    'blade': dict(n=6, px=192, wide=(.8, 1.7), tall=.62, glow=True),
    'blade_round': dict(n=6, px=208, wide=(.8, 1.6), tall=.85, holes=True),
    'cross': dict(n=3, px=192, wide=(.8, 1.25), tall=.6, glow=True, mark='cross'),
    'lightbox': dict(n=4, px=160, wide=(1.8, 4.2), tall=.75, face=True, glow=True),
    'lightbox_long': dict(n=4, px=144, wide=(2.6, 6.0), tall=.7, face=True, glow=True),
    'composite': dict(n=4, px=160, wide=(1.8, 4.6), tall=.8, face=True),
    'board_wood': dict(n=4, px=160, wide=(1.8, 4.6), tall=.75, face=True),
    'board_old': dict(n=4, px=160, wide=(1.8, 4.6), tall=.75, face=True),
    'banner': dict(n=4, px=160, wide=(1.8, 4.6), tall=.85, face=True),
    'aframe': dict(n=6, px=256, wide=(.45, .9), tall=.95, holes=True),
    'chalk': dict(n=4, px=256, wide=(.45, .9), tall=1.0, holes=True),
    'citylight': dict(n=4, px=384, wide=(.35, .75), tall=2.45, face=True, glow=True),
    'poster_case': dict(n=4, px=320, wide=(.55, .9), tall=1.25, face=True, glow=True),
}
# a subject that belongs to one region of the world (shop_art.BLOCKS); the rest are anywhere's
SUBJECT_REGION = {'board_old': 'eeu', 'mural_soviet': 'eeu', 'mural_flowers': 'eeu'}
VALANCE = .26                               # the share of an awning's picture, from its foot, that hangs
# file stems a look at the sheets threw out: an empty cut, a picture with a border, a market stall's
# curtain, a wall under the awning, canopies that are all window; a figure in a window's reflection
REJECT = {'signbody-aframe-04', 'signbody-blade_round-02', 'signbody-awning-05', 'signbody-awning_plain-03',
          'signbody-canopy_dutch-06', 'signbody-canopy_dutch-13', 'shopwindow-jewellery-01', 'shopwindow-greengrocer-03'}

# --- the displays ------------------------------------------------------------------------------
DISPLAY_SIZE = (4096, 2048)
DISPLAY_COLS, DISPLAY_ROWS = 12, 8
DISPLAY_TAKES = 4
DISPLAY_BOX = (.045, .06, .955, .95)        # of a picture: the window without the wall round it
# every take of these has a shopkeeper behind the counter: the goods and the ceiling, not the band between
# (so do a restaurant's back tables and a bakery's back room)
NO_KEEPER = {'butcher': ((.08, .36), (.72, .94)), 'greengrocer': ((.08, .27), (.60, .95)),
             'restaurant': ((.08, .42), (.60, .95)), 'bakery': ((.06, .15), (.36, .95))}
# every hairdresser's mirror but this one shows who took the picture, and a bank's empty glass who walked by
DISPLAY_ONLY = {'hairdresser': (5,), 'bank': (), 'bakery': (2, 3)}

# --- the pictures ------------------------------------------------------------------------------
MURAL_SIZE = (4096, 4096)
MURAL_PX = 1008                             # a mural's longer side
# chosen by eye (out/lib140/signs/look-*.jpg): most 'forests' and 'skylines' are photographs, not murals
MURALS = {'mural_nature': (0,), 'mural_flowers': (2, 3, 12, 20), 'mural_soviet': (0, 2, 7, 9, 15),
          'mural_geometric': (2, 9, 10, 14), 'mural_sea': (0, 9, 12), 'mural_city': (12,)}
POSTER_SIZE = (4096, 2048)
POSTER_TALL = (398, 512)                    # a city-light's sheet
POSTER_WIDE = (768, 384)                    # a billboard's, 2 : 1
POSTERS_TALL = {'poster_circus': (0, 2), 'poster_coffee': (1, 3), 'poster_concert': (3, 4), 'poster_fashion': (1, 4),
                'poster_film': (0, 3), 'poster_food': (0, 3), 'poster_mountain': (1, 3), 'poster_phone': (2, 4),
                'poster_travel': (0, 2)}
# (most of the cars wear a badge, one of them a real maker's: the one whose grille is bare)
POSTERS_WIDE = {'poster_car': (1,), 'poster_fruit': (0, 2, 6), 'poster_house': (0, 3), 'poster_food': (1, 3), 'poster_mountain': (2, 5)}
PAPER = 10                                  # px of white paper round a poster


def ready():
    return all((SOURCE / c).is_dir() for c in ('signbody', 'shopwindow', 'picture')) and CHOSEN.exists()


def source(cls, subject, take):
    return SOURCE / cls / f'{cls}-{subject}-{take:02d}.png'


def cut(path, holes=False):
    """(RGBA, share of the object that has the background's colour) as shop_art.cut; `holes`: the
    background seen through the object goes too (a wrought-iron bracket, the legs of an A-frame)."""
    if not holes:
        return shop_art.cut(path)
    import cv2
    bgr = cv2.imread(str(path))
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    edge = np.concatenate([hsv[:12].reshape(-1, 3), hsv[-12:].reshape(-1, 3), hsv[:, :12].reshape(-1, 3),
                           hsv[:, -12:].reshape(-1, 3)])
    bh, bs = np.median(edge[:, 0]), np.median(edge[:, 1])
    like = (np.abs((h - bh + 90) % 180 - 90) < 14) & (s > .4 * bs) & (v > 50)
    solid = (~like).astype(np.uint8)
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if count > 1:                                                  # the object and what hangs with it, not specks
        big = stats[1:, cv2.CC_STAT_AREA].max()
        keep = [k for k in range(1, count) if stats[k, cv2.CC_STAT_AREA] > .02 * big]
        solid = np.isin(labels, keep).astype(np.uint8)
    solid = cv2.erode(solid, np.ones((3, 3), np.uint8), iterations=1)
    alpha = cv2.GaussianBlur(solid * 255, (0, 0), 1.0)
    ys, xs = np.where(alpha > 16)
    if not len(ys):
        return None, 1.0
    rgba = np.dstack([cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), alpha])[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return Image.fromarray(rgba, 'RGBA'), 0.0


def canopy_top(obj):
    """A canopy without the window under it: the rows from its top that keep the cloth's colour."""
    a = np.asarray(obj)
    rgb, alpha = a[..., :3].astype(float), a[..., 3]
    H, W = alpha.shape
    mid = slice(int(.2 * W), int(.8 * W))
    tone = np.array([np.median(rgb[y, mid][alpha[y, mid] > 200], axis=0) if (alpha[y, mid] > 200).sum() > 8 else (np.nan,) * 3
                     for y in range(H)])
    cloth = np.nanmedian(tone[int(.04 * H):int(.22 * H)], axis=0)
    away = np.abs(tone - cloth).max(1)
    away[np.isnan(away)] = 255
    end, miss = 0, 0
    for y in range(H):
        if away[y] < 60:
            end, miss = y, 0
        else:
            miss += 1
            if miss > max(6, .04 * H):
                break
    if end < .12 * H:
        return None
    return obj.crop((0, 0, W, end + 1))


def face(obj):
    """(x0, y0, x1, y1, colour) of the flat face in the middle of a cut object, or None: the
    columns and rows through its centre that keep the centre's colour."""
    a = np.asarray(obj)
    rgb, alpha = a[..., :3].astype(float), a[..., 3]
    H, W = alpha.shape
    core = rgb[int(.4 * H):int(.6 * H), int(.4 * W):int(.6 * W)].reshape(-1, 3)
    colour = np.median(core, axis=0)
    same = (np.abs(rgb - colour).max(2) < 46) & (alpha > 240)
    cols = same[int(.35 * H):int(.65 * H)].mean(0) > .85
    rows = same[:, int(.35 * W):int(.65 * W)].mean(1) > .85
    x0 = x1 = W // 2
    y0 = y1 = H // 2
    if not cols[x0] or not rows[y0]:
        return None
    while x0 > 0 and cols[x0 - 1]:
        x0 -= 1
    while x1 < W - 1 and cols[x1 + 1]:
        x1 += 1
    while y0 > 0 and rows[y0 - 1]:
        y0 -= 1
    while y1 < H - 1 and rows[y1 + 1]:
        y1 += 1
    if x1 - x0 < .45 * W or y1 - y0 < .35 * H:
        return None
    pad = max(2, int(.012 * max(W, H)))
    return x0 + pad, y0 + pad, x1 - pad, y1 - pad, tuple(int(c) for c in colour)


def body(subject, take):
    """A usable object of a library picture at its cell's height: {img, face, colour} or None."""
    spec = BODIES[subject]
    path = source('signbody', subject, take)
    if path.stem in REJECT or not path.exists():
        return None
    obj, inside = cut(path, spec.get('holes', False))
    whole = Image.open(path).size
    if obj is None or inside >= .06 or obj.width * obj.height < .08 * whole[0] * whole[1]:
        return None
    if spec.get('top'):
        obj = canopy_top(obj)
        if obj is None:
            return None
    lo, hi = spec['wide']
    if not lo <= obj.width / obj.height <= hi:
        return None                                                # a market stall's curtain, a wall under the awning
    k = spec['px'] / obj.height
    obj = obj.resize((max(8, round(obj.width * k)), spec['px']), Image.LANCZOS)
    out = {'img': obj, 'face': None, 'colour': None}
    if spec.get('face'):
        f = face(obj)
        if not f:
            return None
        out['face'], out['colour'] = list(f[:4]), list(f[4])
    return out


def choose_bodies(emit=None):
    """{subject: [record]} with every cell's place: shelves of the atlas, the tallest cells first."""
    found = {}
    for subject, spec in BODIES.items():
        got = []
        for take in range(24):
            if len(got) >= spec['n']:
                break
            c = body(subject, take)
            if c:
                c['take'] = take
                got.append(c)
        found[subject] = got
        if emit:
            emit(f'signbody {subject}: {len(got)} of {spec["n"]} wanted')
    cells = sorted(((s, c) for s, got in found.items() for c in got), key=lambda e: (-e[1]['img'].height, e[0], e[1]['take']))
    x = y = shelf = 0
    out = {}
    for subject, c in cells:
        w, h = c['img'].size
        if x + w + GUTTER > BODY_SIZE[0]:
            x, y, shelf = 0, y + shelf + GUTTER, 0
        if y + h + GUTTER > BODY_SIZE[1]:
            raise SystemExit('the sign bodies do not fit their atlas')
        c['at'] = [x + GUTTER // 2, y + GUTTER // 2]
        x, shelf = x + w + GUTTER, max(shelf, h)
        out.setdefault(subject, []).append({'file': source('signbody', subject, c['take']).name, 'at': c['at'], 'w': w, 'h': h,
                                            'face': c['face'], 'colour': c['colour']})
    return {s: out[s] for s in BODIES if s in out}


def body_image(subject, v):
    """The cut object of a record at its cell's size (the same steps as body())."""
    spec = BODIES[subject]
    obj, _ = cut(SOURCE / 'signbody' / v['file'], spec.get('holes', False))
    if spec.get('top'):
        obj = canopy_top(obj)
    obj = obj.resize((v['w'], v['h']), Image.LANCZOS)
    if spec.get('mark') == 'cross':
        # the pharmacy's cross on the green box (a sign, not a word)
        d = ImageDraw.Draw(obj)
        cx, cy, r = v['w'] / 2, v['h'] / 2, .27 * min(v['w'], v['h'])
        for box in ((cx - r, cy - r * .36, cx + r, cy + r * .36), (cx - r * .36, cy - r, cx + r * .36, cy + r)):
            d.rectangle(box, fill=(250, 252, 248, 255))
    return obj


def body_atlas(bodies):
    """(colour, outlines, glow) of the objects from their records."""
    colour = Image.new('RGB', BODY_SIZE, (90, 90, 90))
    alpha = Image.new('L', BODY_SIZE, 0)
    glow = Image.new('RGB', BODY_SIZE, (0, 0, 0))
    for subject, cells in bodies.items():
        spec = BODIES[subject]
        for v in cells:
            obj = body_image(subject, v)
            at = tuple(v['at'])
            box = (max(0, at[0] - GUTTER // 2), max(0, at[1] - GUTTER // 2),
                   min(BODY_SIZE[0], at[0] + v['w'] + GUTTER // 2), min(BODY_SIZE[1], at[1] + v['h'] + GUTTER // 2))
            padded = Image.new('RGBA', (box[2] - box[0], box[3] - box[1]), (0, 0, 0, 0))
            padded.paste(obj, (at[0] - box[0], at[1] - box[1]))
            colour.paste(shop_art.spread(padded), box[:2])
            alpha.paste(obj.getchannel('A'), at)
            if spec.get('glow'):
                # a lightbox shines through its face; a box without a found face, all of it but its rim
                lit = Image.new('L', obj.size, 0)
                f = v['face'] or [int(.08 * v['w']), int(.08 * v['h']), int(.92 * v['w']), int(.92 * v['h'])]
                lit.paste(235, tuple(f))
                glow.paste(obj.convert('RGB'), at, Image.composite(lit, Image.new('L', obj.size, 0), obj.getchannel('A')))
    return colour, alpha, glow


# --- displays ----------------------------------------------------------------------------------
def display_cell():
    return DISPLAY_SIZE[0] // DISPLAY_COLS, DISPLAY_SIZE[1] // DISPLAY_ROWS


def cover(im, size):
    """im scaled and cut about its middle to fill size."""
    k = max(size[0] / im.width, size[1] / im.height)
    im = im.resize((max(size[0], round(im.width * k)), max(size[1], round(im.height * k))), Image.LANCZOS)
    x, y = (im.width - size[0]) // 2, (im.height - size[1]) // 2
    return im.crop((x, y, x + size[0], y + size[1]))


def display(trade, file):
    """A trade's window as its cell: the glass and its frame, without the wall round it."""
    im = Image.open(SOURCE / 'shopwindow' / file).convert('RGB')
    W, H = im.size
    x0, y0, x1, y1 = DISPLAY_BOX
    if trade in NO_KEEPER:
        (a0, a1), (b0, b1) = NO_KEEPER[trade]
        top = im.crop((int(x0 * W), int(a0 * H), int(x1 * W), int(a1 * H)))
        low = im.crop((int(x0 * W), int(b0 * H), int(x1 * W), int(b1 * H)))
        feather = 28
        both = Image.new('RGB', (top.width, top.height + low.height - feather))
        both.paste(top, (0, 0))
        ramp = Image.new('L', low.size, 255)
        ramp.paste(Image.linear_gradient('L').resize((low.width, feather)), (0, 0))
        both.paste(low, (0, top.height - feather), ramp)
        return cover(both, display_cell())
    return cover(im.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H))), display_cell())


def choose_displays(emit=None):
    """{trade: [{file, cell}]}: the first takes of each trade that a look did not throw out."""
    out, k = {}, 0
    for trade in shop_art.TRADES:
        files = [p.name for p in sorted((SOURCE / 'shopwindow').glob(f'shopwindow-{trade}-*.png')) if p.stem not in REJECT]
        if trade in DISPLAY_ONLY:
            files = [source('shopwindow', trade, t).name for t in DISPLAY_ONLY[trade]]
        out[trade] = []
        for name in files[:DISPLAY_TAKES]:
            out[trade].append({'file': name, 'cell': k})
            k += 1
        if emit and len(out[trade]) < DISPLAY_TAKES and trade not in DISPLAY_ONLY:
            emit(f'shopwindow {trade}: {len(out[trade])} of {DISPLAY_TAKES}')
    return out


def display_atlas(displays):
    cw, ch = display_cell()
    colour = Image.new('RGB', DISPLAY_SIZE, (40, 40, 44))
    for trade, cells in displays.items():
        for v in cells:
            colour.paste(display(trade, v['file']), (v['cell'] % DISPLAY_COLS * cw, v['cell'] // DISPLAY_COLS * ch))
    return colour


# --- pictures ----------------------------------------------------------------------------------
def content(im):
    """A picture without the white paper it was photographed on: the box of the rows and columns
    that are mostly not white (a canvas on a white wall with its shadow), a little inside it."""
    a = np.asarray(im.convert('RGB')).astype(int)
    ink = (a.min(2) < 222) | (a.max(2) - a.min(2) > 26)
    cols, rows = np.where(ink.mean(0) > .5)[0], np.where(ink.mean(1) > .5)[0]
    if not len(cols) or not len(rows):
        return None
    x0, x1, y0, y1 = cols[0], cols[-1] + 1, rows[0], rows[-1] + 1
    if x1 - x0 > .97 * im.width and y1 - y0 > .97 * im.height:
        return im
    pad = int(.02 * max(im.size))                                 # the canvas's shadow and its edge
    return im.crop((x0 + pad, y0 + pad, x1 - pad, y1 - pad))


def mural(file):
    im = content(Image.open(SOURCE / 'picture' / file))
    k = MURAL_PX / max(im.size)
    return im.resize((round(im.width * k), round(im.height * k)), Image.LANCZOS)


def poster(file, wide):
    """A poster on its paper: upright as a city-light's sheet, or the busiest 2 : 1 band of it for a billboard."""
    im = Image.open(SOURCE / 'picture' / file).convert('RGB')        # white round its subject is the poster's paper
    size = POSTER_WIDE if wide else POSTER_TALL
    inner = (size[0] - 2 * PAPER, size[1] - 2 * PAPER)
    if wide and im.width / im.height < inner[0] / inner[1]:
        # the band of the picture's own width with the most in it
        tall = round(im.width * inner[1] / inner[0])
        lum = np.asarray(im.convert('L')).astype(float)
        busy = np.abs(np.diff(lum, axis=0)).sum(1) + np.abs(np.diff(lum, axis=1)).sum(1)[:-1]
        run = np.convolve(busy, np.ones(tall), 'valid')
        y = int(np.argmax(run))
        im = im.crop((0, y, im.width, y + tall))
    sheet = Image.new('RGB', size, (246, 246, 242))
    sheet.paste(cover(im, inner), (PAPER, PAPER))
    return sheet


def shelves(items, size):
    """Places for (w, h) boxes in rows from the top, in order; raises when they do not fit."""
    x = y = shelf = 0
    out = []
    for w, h in items:
        if x + w + GUTTER > size[0]:
            x, y, shelf = 0, y + shelf + GUTTER, 0
        if y + h + GUTTER > size[1]:
            raise SystemExit('the pictures do not fit their atlas')
        out.append([x + GUTTER // 2, y + GUTTER // 2])
        x, shelf = x + w + GUTTER, max(shelf, h)
    return out


def choose_pictures(emit=None):
    murals = []
    for subject, takes in MURALS.items():
        for take in takes:
            path = source('picture', subject, take)
            if path.stem in REJECT:
                continue
            im = mural(path.name)
            murals.append({'file': path.name, 'subject': subject, 'w': im.width, 'h': im.height})
    murals.sort(key=lambda m: (-m['h'], m['file']))
    for m, at in zip(murals, shelves([(m['w'], m['h']) for m in murals], MURAL_SIZE)):
        m['at'] = at
    tall = [{'file': source('picture', s, t).name, 'subject': s} for s, takes in POSTERS_TALL.items() for t in takes
            if source('picture', s, t).stem not in REJECT]
    wide = [{'file': source('picture', s, t).name, 'subject': s} for s, takes in POSTERS_WIDE.items() for t in takes
            if source('picture', s, t).stem not in REJECT]
    places = shelves([POSTER_TALL] * len(tall) + [POSTER_WIDE] * len(wide), POSTER_SIZE)
    for p, at in zip(tall + wide, places):
        p['at'] = at
    if emit:
        emit(f'pictures: {len(murals)} murals, {len(tall)} upright posters, {len(wide)} wide ones')
    return murals, {'tall': tall, 'wide': wide}


def mural_atlas(murals):
    colour = Image.new('RGB', MURAL_SIZE, (120, 120, 118))
    for m in murals:
        im = mural(m['file']).convert('RGB')
        # the picture's own edge pushed into the gutter, for the mips
        colour.paste(im.resize((m['w'] + GUTTER, m['h'] + GUTTER)), (m['at'][0] - GUTTER // 2, m['at'][1] - GUTTER // 2))
        colour.paste(im, tuple(m['at']))
    return colour


def poster_atlas(posters):
    colour = Image.new('RGB', POSTER_SIZE, (246, 246, 242))
    for wide in (False, True):
        for p in posters['wide' if wide else 'tall']:
            colour.paste(poster(p['file'], wide), tuple(p['at']))
    return colour


# --- the whole ---------------------------------------------------------------------------------
def choose(emit=None):
    murals, posters = choose_pictures(emit)
    return {'bodies': choose_bodies(emit), 'displays': choose_displays(emit), 'murals': murals, 'posters': posters}


def chosen():
    return json.loads(CHOSEN.read_text(encoding='utf8'))


def atlases(records):
    """{file stem: image} of everything build() writes, unflipped."""
    colour, alpha, glow = body_atlas(records['bodies'])
    half = (BODY_SIZE[0] // 2, BODY_SIZE[1] // 2)
    return {'sign_body.color': colour, 'sign_body_o.data': alpha.resize(half, Image.LANCZOS).convert('RGB'),
            'sign_body.glow': glow.resize(half, Image.LANCZOS),
            'sign_display.color': display_atlas(records['displays']),
            'sign_mural.color': mural_atlas(records['murals']),
            'sign_poster.color': poster_atlas(records['posters'])}


def build(r):
    """The atlases of sign_art.json, flipped like the facades so v grows upward. Without the
    library there is no file."""
    if not ready():
        return False
    for name, im in atlases(chosen()).items():
        im.transpose(Image.FLIP_TOP_BOTTOM).save(r / f'{name}.png')
    (r / 'sign_art.version').write_text(VERSION)
    return True


def box(at, w, h, size, inset=0):
    """u0, v0, u1, v1 of a cell (v grows upward)."""
    return ((at[0] + inset) / size[0], 1 - (at[1] + h - inset) / size[1], (at[0] + w - inset) / size[0], 1 - (at[1] + inset) / size[1])


def lua_text(records=None):
    import fast_style
    R = records if records is not None else chosen()
    art = f'{fast_style.ART}/real'
    fmt = '{:.5f}, {:.5f}, {:.5f}, {:.5f}'
    lines = ['-- Generated by earthng/sign_art.py --lua from the picture library; do not edit.',
             "-- What stands off a shop's wall, what shows behind its glass, and a town's pictures",
             '-- (generator.lua BLD.SIGN). A box is {u0, v0, u1, v1} in its atlas, v growing upward.',
             'return {',
             f'  version = {VERSION},',
             '  -- a subject that belongs to one regional look (shop_lib.blocks); the rest are anywhere\'s',
             '  only = {' + ', '.join(f"{s} = '{r}'" for s, r in SUBJECT_REGION.items()) + '},',
             '  -- the cut objects (kind sign_body): `tall` m as it stands; a cell: its box, how many times wider',
             "  -- than tall, its blank face {x0, y0, x1, y1} as shares of its width from the left and of its",
             '  -- height from its foot, whether the face is pale (dark letters on it)',
             f"  body = {{art = '{art}/sign_body.color.dds', valance = {VALANCE},"]
    for subject, cells in R['bodies'].items():
        spec = BODIES[subject]
        rows = []
        for v in cells:
            row = 'uv = {' + fmt.format(*box(v['at'], v['w'], v['h'], BODY_SIZE)) + '}, aspect = ' + f"{v['w'] / v['h']:.4f}"
            if v['face']:
                x0, y0, x1, y1 = v['face']
                c = v['colour']
                pale = .299 * c[0] + .587 * c[1] + .114 * c[2] > 150
                row += ', face = {' + fmt.format(x0 / v['w'], 1 - (y1 + 1) / v['h'], (x1 + 1) / v['w'], 1 - y0 / v['h']) + '}'
                row += ', pale = ' + ('true' if pale else 'false')
            rows.append('{' + row + '}')
        lines.append(f"    {subject} = {{tall = {spec['tall']:g}, glow = {'true' if spec.get('glow') else 'false'}, "
                     + ', '.join(rows) + '},')
    lines.append('  },')
    cw, ch = display_cell()
    lines += ['  -- the displays (kind sign_display): a grid of cells, the cells of each trade (shop_lib.shop / amenity)',
              f"  display = {{art = '{art}/sign_display.color.dds', cols = {DISPLAY_COLS}, rows = {DISPLAY_ROWS}, aspect = {cw / ch:.4f}, trades = {{"]
    for trade, cells in R['displays'].items():
        lines.append(f'    {trade} = {{' + ', '.join(str(v['cell']) for v in cells) + '},')
    lines += ['  }},',
              '  -- the murals (kind sign_mural), each at its own proportions',
              f"  mural = {{art = '{art}/sign_mural.color.dds',"]
    for m in R['murals']:
        lines.append("    {subject = '" + m['subject'] + "', uv = {" + fmt.format(*box(m['at'], m['w'], m['h'], MURAL_SIZE, 1))
                     + '}, aspect = ' + f"{m['w'] / m['h']:.4f}" + '},')
    lines += ['  },',
              '  -- the posters (kind sign_poster) on their paper: upright ones and wide ones (a billboard\'s 2 : 1)',
              f"  poster = {{art = '{art}/sign_poster.color.dds', tallAspect = {POSTER_TALL[0] / POSTER_TALL[1]:.4f}, "
              f'wideAspect = {POSTER_WIDE[0] / POSTER_WIDE[1]:.4f},']
    for key, size in (('tall', POSTER_TALL), ('wide', POSTER_WIDE)):
        lines.append(f'    {key} = {{')
        for p in R['posters'][key]:
            lines.append('      {' + fmt.format(*box(p['at'], size[0], size[1], POSTER_SIZE, 1)) + '},')
        lines.append('    },')
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def used():
    """{class: (pictures used, pictures there)} for the record."""
    R = chosen()
    there = {c: len(list((SOURCE / c).glob('*.png'))) for c in ('signbody', 'shopwindow', 'picture')}
    return {'signbody': (sum(len(v) for v in R['bodies'].values()), there['signbody']),
            'shopwindow': (sum(len(v) for v in R['displays'].values()), there['shopwindow']),
            'picture': (len(R['murals']) + len(R['posters']['tall']) + len(R['posters']['wide']), there['picture'])}


def sheet(records, out):
    """The atlases with their cells named and the faces marked, to look at."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    ims = atlases(records)
    body = Image.new('RGB', BODY_SIZE, (255, 0, 255))
    body.paste(ims['sign_body.color'], (0, 0), ims['sign_body_o.data'].resize(BODY_SIZE).convert('L'))
    d = ImageDraw.Draw(body)
    for subject, cells in records['bodies'].items():
        for v in cells:
            x, y = v['at']
            if v['face']:
                x0, y0, x1, y1 = v['face']
                d.rectangle((x + x0, y + y0, x + x1, y + y1), outline=(0, 255, 0), width=2)
            d.text((x + 3, y + 3), v['file'][9:-4], fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0))
    body.save(out / 'sheet-body.jpg', quality=88)
    ims['sign_body.glow'].save(out / 'sheet-body-glow.jpg', quality=85)
    disp = ims['sign_display.color'].copy()
    d = ImageDraw.Draw(disp)
    cw, ch = display_cell()
    for trade, cells in records['displays'].items():
        for v in cells:
            d.text((v['cell'] % DISPLAY_COLS * cw + 4, v['cell'] // DISPLAY_COLS * ch + 4), v['file'][11:-4], fill=(255, 255, 0),
                   stroke_width=2, stroke_fill=(0, 0, 0))
    disp.resize((DISPLAY_SIZE[0] // 2, DISPLAY_SIZE[1] // 2), Image.LANCZOS).save(out / 'sheet-display.jpg', quality=85)
    ims['sign_mural.color'].resize((1536, 1536), Image.LANCZOS).save(out / 'sheet-mural.jpg', quality=85)
    ims['sign_poster.color'].resize((POSTER_SIZE[0] // 2, POSTER_SIZE[1] // 2), Image.LANCZOS).save(out / 'sheet-poster.jpg', quality=85)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--lua', action='store_true', help='choose anew, rewrite sign_art.json and sign_lib.lua')
    ap.add_argument('--sheet', help='write pictures of the atlases to this folder')
    a = ap.parse_args()
    if not (SOURCE / 'signbody').is_dir():
        raise SystemExit(f'no picture library at {SOURCE}')
    records = choose(print) if a.lua or not CHOSEN.exists() else chosen()
    if a.lua:
        CHOSEN.write_text(json.dumps(records, indent=1), encoding='utf8', newline='\n')
        LUA.write_text(lua_text(records), encoding='utf8', newline='\n')
        print(CHOSEN, LUA)
    if a.sheet:
        sheet(records, a.sheet)
    for cls, (n, of) in (used().items() if CHOSEN.exists() else ()):
        print(f'{cls}: {n} of {of} pictures')


if __name__ == '__main__':
    main()
