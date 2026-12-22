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

Four atlases, the same for every region (a subject that belongs to one says so: SUBJECT_REGION),
three of them in volumes (library2d.py: a quarter of a town has the objects, the displays and the
murals of one, sign_body, sign_body_2 ...):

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

import library2d

import facade_art
import shop_art

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = library2d.raw()
LUA = ROOT / 'mod/lua/ge/extensions/e2r/sign_lib.lua'
CHOSEN = HERE / 'sign_art.json'             # what build() packs: written by --lua, so a planet build repeats it
VERSION = '2'                               # change whenever a cell, its place or its face changes
JUDGE = '2'                                 # change whenever body() would say something else of a picture
VOLUMES = {'body': 3, 'display': 3, 'mural': 2}
REF = 128
GUTTER = 12

# --- the objects -------------------------------------------------------------------------------
BODY_SIZE = (4096, 4096)
FINE = 1.35                                 # the cells' px over those named below: a board is read from the pavement
# subject: n takes; px its cell is tall; the least and most a usable cut is wide for its height;
# tall, m: how tall it stands in the world (the generator scales an awning to its window instead);
# face: its blank face takes letters or a poster (flat: all of it, it has no frame); glow: the face shines by night; holes: the
# background shows through it (a bracket's scrolls, an A-frame's legs); cls: its class of the library
BODIES = {
    'awning': dict(n=6, px=176, wide=(2.5, 6.5), tall=.95),
    'awning_plain': dict(n=6, px=176, wide=(2.5, 6.5), tall=.95),
    'canopy_dutch': dict(n=4, px=176, wide=(1.6, 6.5), tall=1.0, top=True),
    'blade': dict(n=6, px=192, wide=(.8, 1.7), tall=.62, glow=True),
    'blade_round': dict(n=6, px=208, wide=(.8, 1.6), tall=.85, holes=True),
    'cross': dict(n=3, px=192, wide=(.8, 1.25), tall=.6, glow=True, mark='cross'),
    'lightbox': dict(n=4, px=160, wide=(1.8, 4.2), tall=.75, face=True, glow=True),
    'lightbox_long': dict(n=4, px=144, wide=(2.6, 6.0), tall=.7, face=True, glow=True),
    'composite': dict(n=4, px=160, wide=(1.8, 4.6), tall=.8, face=True, flat=True),
    'board_wood': dict(n=4, px=160, wide=(1.8, 4.6), tall=.75, face=True),
    'board_old': dict(n=4, px=160, wide=(1.8, 4.6), tall=.75, face=True, flat=True),
    'banner': dict(n=4, px=160, wide=(1.8, 4.6), tall=.85, face=True, flat=True),
    'aframe': dict(n=6, px=256, wide=(.45, .9), tall=.95, holes=True),
    'chalk': dict(n=4, px=256, wide=(.45, .9), tall=1.0, holes=True),
    'citylight': dict(n=4, px=384, wide=(.35, .75), tall=2.45, face=True, glow=True),
    'poster_case': dict(n=4, px=320, wide=(.55, .9), tall=1.25, face=True, glow=True),
    'billboard': dict(n=3, px=224, wide=(1.5, 2.3), tall=3.2, face=True, glow=True),
    'atm': dict(n=3, px=256, wide=(.6, 1.0), tall=1.5, cls='detail'),
    'parcel_locker': dict(n=4, px=256, wide=(.9, 1.7), tall=1.9, cls='detail'),
}
# a subject that belongs to one region of the world (shop_art.BLOCKS); the rest are anywhere's
SUBJECT_REGION = {'board_old': 'eeu', 'mural_soviet': 'eeu', 'mural_flowers': 'eeu'}
VALANCE = .26                               # the share of an awning's picture, from its foot, that hangs
# file stems a look at the sheets threw out: an empty cut, a picture with a border, a market stall's
# curtain, a wall under the awning, canopies that are all window; a figure in a window's reflection
REJECT = {'signbody-aframe-04', 'signbody-blade_round-02', 'signbody-awning-05', 'signbody-awning_plain-03',
          'signbody-canopy_dutch-06', 'signbody-canopy_dutch-13', 'shopwindow-jewellery-01', 'shopwindow-greengrocer-03',
          'signbody-aframe-11', 'detail-atm-13', 'signbody-poster_case-06', 'detail-atm-01', 'detail-atm-09', 'detail-atm-15',
          'signbody-cross-08', 'signbody-awning_plain-21', 'signbody-canopy_dutch-23'}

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
MURALS = {'mural_nature': (0,), 'mural_flowers': (2, 3, 4, 8, 12, 20, 21), 'mural_soviet': (0, 1, 2, 7, 9, 15),
          'mural_geometric': (2, 0, 9, 10, 14, 12, 13, 18, 20, 22), 'mural_sea': (0, 9, 12, 1, 4), 'mural_city': (12,)}
POSTER_SIZE = (4096, 2048)
POSTER_TALL = (398, 512)                    # a city-light's sheet
POSTER_WIDE = (768, 384)                    # a billboard's, 2 : 1
POSTERS_TALL = {'poster_circus': (0, 2), 'poster_coffee': (1, 3), 'poster_concert': (3, 4), 'poster_fashion': (10, 4),
                'poster_film': (0, 13), 'poster_food': (0, 3), 'poster_mountain': (1, 3), 'poster_phone': (2, 4),
                'poster_travel': (0, 2)}
# (most of the cars wear a badge, one of them a real maker's: the one whose grille is bare)
POSTERS_WIDE = {'poster_car': (1,), 'poster_fruit': (0, 2, 6), 'poster_house': (0, 3), 'poster_food': (1, 3), 'poster_mountain': (2, 5)}
PAPER = 10                                  # px of white paper round a poster


def ready():
    return all((SOURCE / c).is_dir() for c in ('signbody', 'shopwindow', 'picture')) and CHOSEN.exists()


def kinds():
    """The materials of the atlases there are (sign_art.json): every volume's and the posters'."""
    if not ready():
        return ()
    return tuple(library2d.kind(f'sign_{what}', n + 1) for what in ('body', 'display', 'mural')
                 for n in range(len(chosen()[what]))) + ('sign_poster',)


def source(cls, subject, take):
    return SOURCE / cls / f'{cls}-{subject}-{take:02d}.png'


def cut(path, holes=False):
    """(RGBA, share of the object that has the background's colour) of facade_art.cut, which keeps a
    bracket's thin bars; `holes`: the background seen through the object goes too (a wrought-iron
    bracket, the legs of an A-frame). (None, 1) where the picture has a white border round it."""
    c = facade_art.cut(path, open_=holes)
    if c is None:
        return None, 1.0
    rgb, alpha, (x0, y0, x1, y1), inside, _, _ = c
    return Image.fromarray(np.dstack([rgb, alpha])[y0:y1, x0:x1], 'RGBA'), 0.0 if holes else inside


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
    path = source(spec.get('cls', 'signbody'), subject, take)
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
    px = round(spec['px'] * FINE / 4) * 4
    k = px / obj.height
    obj = obj.resize((max(8, round(obj.width * k)), px), Image.LANCZOS)
    out = {'img': obj, 'face': None, 'colour': None}
    a = np.asarray(obj)[..., 3]
    if (a[int(.35 * obj.height):int(.55 * obj.height), int(.35 * obj.width):int(.65 * obj.width)] > 200).mean() < .97:
        return None                                                # its face is the background's own pink
    if spec.get('face'):
        f = face(obj)
        if spec.get('flat'):
            x, y = int(.03 * obj.width), int(.06 * obj.height)
            tone = np.median(np.asarray(obj)[y:-y, x:-x, :3].reshape(-1, 3), axis=0)
            f = (x, y, obj.width - x, obj.height - y, tuple(int(c) for c in tone))
        if not f:
            return None
        out['face'], out['colour'] = list(f[:4]), list(f[4])
    return out


def _rate(path, subject):
    """body() without its picture, for library2d.judged."""
    c = body(subject, int(Path(path).stem[-2:]))
    return c and {'w': c['img'].width, 'h': c['img'].height, 'face': c['face'], 'colour': c['colour']}


def choose_bodies(emit=None):
    """[{subject: [record]}], a dictionary a volume, with every cell's place: shelves of the atlas,
    the tallest cells first."""
    jobs = [(str(p), subject) for subject, spec in BODIES.items()
            for p in sorted((SOURCE / spec.get('cls', 'signbody')).glob(f"{spec.get('cls', 'signbody')}-{subject}-[0-9][0-9].png"))]
    said = library2d.judged('sign', JUDGE, _rate, jobs)
    found = {subject: [{**c, 'file': Path(p).name} for (p, s), c in zip(jobs, said) if s == subject and c] for subject in BODIES}
    volumes = []
    for volume in range(VOLUMES['body']):
        cells = []
        for subject, spec in BODIES.items():
            cells += [(subject, c) for c in library2d.spread(found[subject], VOLUMES['body'])[volume][:spec['n']]]
        cells.sort(key=lambda e: (-e[1]['h'], e[0], e[1]['file']))
        out = {}
        for (subject, c), at in zip(cells, shelves([(c['w'], c['h']) for _, c in cells], BODY_SIZE)):
            out.setdefault(subject, []).append({'file': c['file'], 'at': at, 'w': c['w'], 'h': c['h'], 'face': c['face'], 'colour': c['colour']})
        volumes.append({s: out[s] for s in BODIES if s in out})
    if emit:
        for subject, spec in BODIES.items():
            emit(f"{subject}: {len(found[subject])} usable, {len({v['file'] for vol in volumes for v in vol.get(subject, ())})} used")
    return volumes


def body_image(subject, v):
    """The cut object of a record at its cell's size (the same steps as body())."""
    spec = BODIES[subject]
    obj, _ = cut(SOURCE / spec.get('cls', 'signbody') / v['file'], spec.get('holes', False))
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
    """[{trade: [{file, cell}]}], a dictionary a volume: the takes of each trade that a look did not
    throw out, dealt over the volumes."""
    volumes = []
    for volume in range(VOLUMES['display']):
        out, k = {}, 0
        for trade in shop_art.TRADES:
            files = [p.name for p in sorted((SOURCE / 'shopwindow').glob(f'shopwindow-{trade}-*.png')) if p.stem not in REJECT]
            if trade in DISPLAY_ONLY:
                files = [source('shopwindow', trade, t).name for t in DISPLAY_ONLY[trade]]
            out[trade] = []
            for name in library2d.spread(files, VOLUMES['display'])[volume][:DISPLAY_TAKES]:
                out[trade].append({'file': name, 'cell': k})
                k += 1
            if emit and len(out[trade]) < DISPLAY_TAKES and trade not in DISPLAY_ONLY:
                emit(f'shopwindow {trade}: {len(out[trade])} of {DISPLAY_TAKES}')
        volumes.append(out)
    return volumes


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
    # (dealt a subject at a time: every volume has some of each)
    order = sorted(murals, key=lambda m: m['subject'])
    volumes = [sorted(order[k::VOLUMES['mural']], key=lambda m: (-m['h'], m['file'])) for k in range(VOLUMES['mural'])]
    for volume in volumes:
        for m, at in zip(volume, shelves([(m['w'], m['h']) for m in volume], MURAL_SIZE)):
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
    return volumes, {'tall': tall, 'wide': wide}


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
    return {'body': choose_bodies(emit), 'display': choose_displays(emit), 'mural': murals, 'posters': posters}


def chosen():
    return json.loads(CHOSEN.read_text(encoding='utf8'))


def atlas(records, what, volume=0):
    """{file stem: image} of one atlas, unflipped. what: body, display, mural or poster."""
    name = library2d.kind(f'sign_{what}', volume + 1)
    if what == 'body':
        colour, alpha, glow = body_atlas(records['body'][volume])
        half = (BODY_SIZE[0] // 2, BODY_SIZE[1] // 2)
        return {f'{name}.color': colour, f'{name}_o.data': alpha.resize(half, Image.LANCZOS).convert('RGB'),
                f'{name}.glow': glow.resize(half, Image.LANCZOS)}
    if what == 'poster':
        return {f'{name}.color': poster_atlas(records['posters'])}
    return {f'{name}.color': (display_atlas if what == 'display' else mural_atlas)(records[what][volume])}


def every(records):
    """(what, volume) of every atlas."""
    return [(what, n) for what in ('body', 'display', 'mural') for n in range(len(records[what]))] + [('poster', 0)]


def write(r, what, volume):
    for name, im in atlas(chosen(), what, volume).items():
        im.transpose(Image.FLIP_TOP_BOTTOM).save(r / f'{name}.png', compress_level=1)


def build(r):
    """The atlases of sign_art.json, flipped like the facades so v grows upward. Without the
    library there is no file."""
    if not ready():
        return False
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(write, r, what, n) for what, n in every(chosen())]:
            future.result()
    (r / 'sign_art.version').write_text(VERSION)
    return True


def box(at, w, h, size, inset=0):
    """u0, v0, u1, v1 of a cell (v grows upward)."""
    return ((at[0] + inset) / size[0], 1 - (at[1] + h - inset) / size[1], (at[0] + w - inset) / size[0], 1 - (at[1] + inset) / size[1])


def _body_lua(bodies, kind, art):
    fmt = '{:.5f}, {:.5f}, {:.5f}, {:.5f}'
    lines = [f"body = {{art = '{art}/{kind}.color.dds', kind = '{kind}', valance = {VALANCE},"]
    for subject, cells in bodies.items():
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
        lines.append(f"  {subject} = {{tall = {spec['tall']:g}, glow = {'true' if spec.get('glow') else 'false'}, " + ', '.join(rows) + '},')
    return lines + ['},']


def _display_lua(displays, kind, art):
    cw, ch = display_cell()
    lines = [f"display = {{art = '{art}/{kind}.color.dds', kind = '{kind}', cols = {DISPLAY_COLS}, rows = {DISPLAY_ROWS}, aspect = {cw / ch:.4f}, trades = {{"]
    for trade, cells in displays.items():
        lines.append(f'  {trade} = {{' + ', '.join(str(v['cell']) for v in cells) + '},')
    return lines + ['}},']


def _mural_lua(murals, kind, art):
    fmt = '{:.5f}, {:.5f}, {:.5f}, {:.5f}'
    lines = [f"mural = {{art = '{art}/{kind}.color.dds', kind = '{kind}',"]
    for m in murals:
        lines.append("  {subject = '" + m['subject'] + "', uv = {" + fmt.format(*box(m['at'], m['w'], m['h'], MURAL_SIZE, 1))
                     + '}, aspect = ' + f"{m['w'] / m['h']:.4f}" + '},')
    return lines + ['},']


def lua_text(records=None):
    import fast_style
    R = records if records is not None else chosen()
    art = f'{fast_style.ART}/real'
    fmt = '{:.5f}, {:.5f}, {:.5f}, {:.5f}'
    parts = (('body', _body_lua), ('display', _display_lua), ('mural', _mural_lua))

    def part(what, write_, n, indent):
        return [indent + line for line in write_(R[what][n], library2d.kind(f'sign_{what}', n + 1), art)]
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
             *part('body', _body_lua, 0, '  '),
             '  -- the displays (kind sign_display): a grid of cells, the cells of each trade (shop_lib.shop / amenity)',
             *part('display', _display_lua, 0, '  '),
             '  -- the murals (kind sign_mural), each at its own proportions',
             *part('mural', _mural_lua, 0, '  '),
             '  -- the posters (kind sign_poster) on their paper: upright ones and wide ones (a billboard\'s 2 : 1); what each shows',
             f"  poster = {{art = '{art}/sign_poster.color.dds', kind = 'sign_poster', tallAspect = {POSTER_TALL[0] / POSTER_TALL[1]:.4f}, "
             f'wideAspect = {POSTER_WIDE[0] / POSTER_WIDE[1]:.4f},']
    for key, size in (('tall', POSTER_TALL), ('wide', POSTER_WIDE)):
        lines.append(f'    {key} = {{')
        for p in R['posters'][key]:
            what = p['file'].split('-')[1].replace('poster_', '')
            lines.append('      {' + fmt.format(*box(p['at'], size[0], size[1], POSTER_SIZE, 1)) + f", what = '{what}'}},")
        lines.append('    },')
    lines += ['  },', '  -- the other volumes (volumes.lua): the same subjects and trades in other takes', '  more = {']
    for n in range(1, max(len(R[what]) for what, _ in parts)):
        lines.append('    {')
        for what, write_ in parts:
            if n < len(R[what]):
                lines += part(what, write_, n, '      ')
        lines.append('    },')
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def used():
    """{class: (pictures used, pictures there)} for the record."""
    R = chosen()
    there = {c: len(list((SOURCE / c).glob('*.png'))) for c in ('signbody', 'shopwindow', 'picture')}
    names = {'signbody': {v['file'] for vol in R['body'] for s, cells in vol.items() for v in cells if 'cls' not in BODIES[s]},
             'shopwindow': {v['file'] for vol in R['display'] for cells in vol.values() for v in cells},
             'picture': {m['file'] for vol in R['mural'] for m in vol} | {p['file'] for key in ('tall', 'wide') for p in R['posters'][key]}}
    return {c: (len(names[c]), there[c]) for c in there}


def sheet_of(records, out, what, n):
    """One atlas with its cells named and the faces marked, to look at."""
    ims = atlas(records, what, n)
    name = library2d.kind(f'sign_{what}', n + 1)
    size = {'body': BODY_SIZE, 'display': DISPLAY_SIZE, 'mural': MURAL_SIZE, 'poster': POSTER_SIZE}[what]
    im = ims[f'{name}.color'].copy()
    d = ImageDraw.Draw(im)

    def label(at, text):
        d.text((at[0] + 3, at[1] + 3), text, fill=(255, 255, 0), stroke_width=2, stroke_fill=(0, 0, 0), font_size=22)
    if what == 'body':
        back = Image.new('RGB', size, (255, 0, 255))
        back.paste(im, (0, 0), ims[f'{name}_o.data'].resize(size).convert('L'))
        im = back
        d = ImageDraw.Draw(im)
        for subject, cells in records['body'][n].items():
            for v in cells:
                x, y = v['at']
                if v['face']:
                    x0, y0, x1, y1 = v['face']
                    d.rectangle((x + x0, y + y0, x + x1, y + y1), outline=(0, 255, 0), width=2)
                label(v['at'], Path(v['file']).stem.split('-', 1)[1])
    elif what == 'display':
        cw, ch = display_cell()
        for trade, cells in records['display'][n].items():
            for v in cells:
                label((v['cell'] % DISPLAY_COLS * cw, v['cell'] // DISPLAY_COLS * ch), Path(v['file']).stem.split('-', 1)[1])
    im.resize((size[0] // 2, size[1] // 2), Image.LANCZOS).save(out / f'sheet-{name}.jpg', quality=87)


def sheet(records, out):
    from concurrent.futures import ProcessPoolExecutor
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(sheet_of, records, out, what, n) for what, n in every(records)]:
            future.result()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--lua', action='store_true', help='choose anew, rewrite sign_art.json and sign_lib.lua')
    ap.add_argument('--sheet', help='write pictures of the atlases to this folder')
    a = ap.parse_args()
    if not (SOURCE / 'signbody').is_dir():
        raise SystemExit(f'no picture library at {SOURCE}')
    records = choose(print) if a.lua or not CHOSEN.exists() else chosen()
    if a.lua:
        CHOSEN.write_text(library2d.dump(records), encoding='utf8', newline='\n')
        LUA.write_text(lua_text(records), encoding='utf8', newline='\n')
        print(CHOSEN, LUA)
    if a.sheet:
        sheet(records, a.sheet)
    for cls, (n, of) in (used().items() if CHOSEN.exists() else ()):
        print(f'{cls}: {n} of {of} pictures')


if __name__ == '__main__':
    main()
