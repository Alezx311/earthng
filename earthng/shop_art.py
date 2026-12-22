"""Shop fronts from the picture library: whole photographed fronts with a blank fascia, by trade and region.

  python earthng/shop_art.py --sheet out/shop    # the chosen fronts of every region, to look at
  python earthng/shop_art.py --lua               # mod/lua/ge/extensions/e2r/shop_lib.lua

The drawn fronts (fast_storefront) and the twelve fal ones (pin_art) are bays of 3 m, the same in
every country, under a flat coloured band with the name on it (20.12, the user: it looks stuck on).
The library (earthng/assetlab, data/library2d/raw/front, kept out of Git like pin_art's sources)
has a front photographed whole for each of 24 trades in five regional looks, its fascia blank.
Here the usable ones are chosen, cut from their background, and packed an atlas a region:

  shop_front_<region>.color      the fronts, ROW px tall, side by side in rows
  shop_front_<region>_o.data     their outlines (a cornice is wider than the glass under it)
  shop_front_<region>.glow       the glass and what is behind it, for the night

and shop_lib.lua says, per region and trade, where each front lies, how wide it is for its height,
and where its fascia is: the generator stands the front on the pavement at its own proportions and
sets the shop's name on that fascia (generator.lua BLD.libFront).

A front is used when it is whole in its picture, not painted the background's colour, and has a
fascia wide enough for a name (cut, fascia). REJECT names the ones a look at the sheet threw out.
A planet built where the library is absent has no atlas, and the generator keeps the old fronts.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops

import library2d

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = library2d.raw() / 'front'
LUA = ROOT / 'mod/lua/ge/extensions/e2r/shop_lib.lua'
CHOSEN = HERE / 'shop_fronts.json'          # what build() packs: written by --lua, so a planet build repeats it
VERSION = '3'                               # change whenever a front, its place or its fascia changes
JUDGE = '1'                                 # change whenever candidate() would say something else of a picture
VOLUMES = 5                                 # atlases of a region at most (library2d.py): a quarter of a town has one
SIZE, ROW, GUTTER = 4096, 512, 12
SMALL = 2048                                # the outlines and the glow: half the colour's size
WIDEST = 1400                               # px of a front ROW px tall: 2.7 times as wide as tall
REF = 128
BOARD = 120                                 # of 255: how strongly a sign board is lit at night, the room being 255
# how tall a region's front stands, m, where the floor over it leaves the room
TALL = {'eeu': 3.5, 'ceu': 3.7, 'brit': 3.6, 'med': 3.7, 'usa': 3.9}
# the regional look of a block of countries (generator.lua BLD.spec); a block not named takes `else`
BLOCKS = {'postsoviet': 'eeu', 'central': 'ceu', 'western': 'ceu', 'nordic': 'ceu', 'british': 'brit', 'oceania': 'brit',
          'mediterranean': 'med', 'latin': 'med', 'africa': 'med', 'middle-east': 'med', 'north-america': 'usa'}
ELSE = 'ceu'
# a region without its own atlas borrows another's (none does since the fronts of rounds 04 to 11)
BORROW = {}
# what a trade of the library is in OSM: shop= and amenity= values
TRADES = {
    'grocery': {'shop': ('convenience', 'grocery', 'general', 'deli', 'dairy', 'food')},
    'supermarket': {'shop': ('supermarket',)},
    'bakery': {'shop': ('bakery', 'pastry', 'confectionery')},
    'pharmacy': {'amenity': ('pharmacy',)},
    'cafe': {'amenity': ('cafe', 'ice_cream'), 'shop': ('coffee', 'tea')},
    'restaurant': {'amenity': ('restaurant', 'fast_food', 'food_court')},
    'clothes': {'shop': ('clothes', 'boutique', 'fashion', 'fabric', 'tailor')},
    'shoes': {'shop': ('shoes', 'bag', 'leather')},
    'hairdresser': {'shop': ('hairdresser', 'beauty', 'massage', 'tattoo')},
    'flowers': {'shop': ('florist', 'garden_centre')},
    'butcher': {'shop': ('butcher', 'seafood')},
    'electronics': {'shop': ('electronics', 'mobile_phone', 'computer', 'hifi', 'appliance', 'photo')},
    'books': {'shop': ('books', 'stationery', 'newsagent', 'gift')},
    'hardware': {'shop': ('hardware', 'doityourself', 'paint', 'houseware', 'trade')},
    'pet': {'shop': ('pet', 'pet_grooming')},
    'alcohol': {'shop': ('alcohol', 'wine', 'beverages', 'tobacco')},
    'greengrocer': {'shop': ('greengrocer', 'farm', 'health_food')},
    'chemist': {'shop': ('chemist', 'cosmetics', 'perfumery', 'medical_supply')},
    'bank': {'amenity': ('bank',)},
    'jewellery': {'shop': ('jewelry', 'watches', 'antiques')},
    'toys': {'shop': ('toys', 'baby_goods', 'games')},
    'furniture': {'shop': ('furniture', 'interior_decoration', 'bed', 'kitchen', 'carpet', 'curtain')},
    'optician': {'shop': ('optician', 'hearing_aids')},
    'post': {'amenity': ('post_office',)},
}
REJECT = set()          # file stems a look at the sheet threw out


def ready():
    return SOURCE.is_dir() and CHOSEN.exists()


def cut(path):
    """(RGBA, share of the object that has the background's colour) of an object photographed on a
    flat colour: only the background joined to the picture's edge goes, so a pane of that colour
    inside the object stays."""
    import cv2
    bgr = cv2.imread(str(path))
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    edge = np.concatenate([hsv[:12].reshape(-1, 3), hsv[-12:].reshape(-1, 3), hsv[:, :12].reshape(-1, 3),
                           hsv[:, -12:].reshape(-1, 3)])
    bh, bs = np.median(edge[:, 0]), np.median(edge[:, 1])
    like = ((np.abs((h - bh + 90) % 180 - 90) < 14) & (s > .4 * bs) & (v > 50)).astype(np.uint8)
    count, labels = cv2.connectedComponents(like, connectivity=4)
    rim = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    back = np.isin(labels, rim[rim > 0]) & (like > 0)
    solid = (~back).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if count > 1:                                                  # the object: the largest piece
        solid = (labels == 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))).astype(np.uint8)
    inside = float((like > 0)[solid > 0].mean()) if solid.any() else 1.0
    solid = cv2.erode(solid, np.ones((3, 3), np.uint8), iterations=2)
    alpha = cv2.GaussianBlur(solid * 255, (0, 0), 1.0)
    ys, xs = np.where(alpha > 16)
    if not len(ys):
        return None, 1.0
    rgba = np.dstack([cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), alpha])[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return Image.fromarray(rgba, 'RGBA'), inside


def fascia(front):
    """(x0, y0, x1, y1, colour) of the blank band near the top of a cut front, or None: rows that
    are flat across the middle and follow one another closely (a cornice's shadow fading down the
    board is one band), then the columns that follow the board's own profile down."""
    a = np.asarray(front)
    rgb, alpha = a[..., :3].astype(float), a[..., 3]
    H, W = alpha.shape
    lum = rgb @ (.299, .587, .114)
    c0, c1 = int(.22 * W), int(.78 * W)
    flat = lum[:, c0:c1].std(1) < 11
    tone = np.median(rgb[:, c0:c1], axis=1)
    best, y = None, 0
    while y < int(.3 * H):                                         # lower is glass: a dark empty pane is flat too
        if not flat[y] or alpha[y, W // 2] < 250:
            y += 1
            continue
        end = y
        while (end + 1 < int(.36 * H) and flat[end + 1] and np.abs(tone[end + 1] - tone[end]).max() < 7
               and np.abs(tone[end + 1] - tone[y]).max() < 72):
            end += 1
        if end - y >= .05 * H and (best is None or end - y > best[1] - best[0]):
            best = (y, end)
        y = end + 1
    if not best:
        return None
    y0, y1 = best
    colour = np.median(rgb[y0:y1 + 1, c0:c1].reshape(-1, 3), axis=0)
    band = rgb[y0:y1 + 1]
    away = np.abs(band - np.median(band[:, c0:c1], axis=1)[:, None, :]).max(2)
    same = (away.mean(0) < 14) & (np.percentile(away, 90, axis=0) < 34)
    gap = max(2, int(.03 * W))                                     # a stain or a joint does not end the board
    x0 = x1 = W // 2
    while x0 > 0 and same[max(0, x0 - gap):x0].any():
        x0 -= 1
    while x1 < W - 1 and same[x1 + 1:x1 + 1 + gap].any():
        x1 += 1
    while x0 < x1 and not same[x0]:
        x0 += 1
    while x1 > x0 and not same[x1]:
        x1 -= 1
    if x1 - x0 < .35 * W:
        return None
    return x0, y0, x1, y1, tuple(int(c) for c in colour)


def glazing(front, band):
    """Opacity of what shines at night: the glass and the goods behind it, found as the busy or
    dark part of the front below its fascia (frames, riser and fascia are flat); a white frame
    is lit from behind and shines little."""
    import cv2
    a = np.asarray(front)
    rgb = a[..., :3].astype(int)
    lum = (a[..., :3].astype(np.float32) @ np.array((.299, .587, .114), np.float32))
    mean = cv2.blur(lum, (15, 15))
    busy = np.sqrt(np.maximum(cv2.blur(lum * lum, (15, 15)) - mean * mean, 0)) > 9
    board = .299 * band[4][0] + .587 * band[4][1] + .114 * band[4][2]
    m = ((busy | (lum < .55 * max(60., board))) & (a[..., 3] > 200)).astype(np.uint8)
    m[:band[3] + 4] = 0
    m[int(.93 * m.shape[0]):] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    lit = cv2.GaussianBlur(m * 255, (0, 0), 1.5).astype(float)
    pale = (rgb.min(2) > 175) & (rgb.max(2) - rgb.min(2) < 30)
    lit *= np.where(cv2.dilate(pale.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0, .3, 1.)
    return Image.fromarray(lit.astype(np.uint8))


def candidate(path):
    """A usable front of a library picture, ROW px tall: its picture, its fascia, how good it is; or None."""
    if path.stem in REJECT:
        return None
    front, inside = cut(path)
    whole = Image.open(path).size
    if front is None or inside >= .06 or front.width * front.height < .2 * whole[0] * whole[1]:
        return None                                                # painted the background's colour, or cut to a fragment
    k = ROW / front.height
    if front.width * k > WIDEST or front.width * k < .9 * ROW:
        return None
    front = front.resize((round(front.width * k), ROW), Image.LANCZOS)
    band = fascia(front)
    if not band:
        return None
    x0, y0, x1, y1, colour = band
    if y1 - y0 < .09 * ROW:
        return None                                                # too thin a board for letters read from a car
    return {'path': path, 'front': front, 'band': band,
            'score': (x1 - x0) / front.width * min(1., (y1 - y0) / (.2 * ROW))}


def _rate(path):
    """candidate() without its picture, for library2d.judged."""
    c = candidate(Path(path))
    return c and {'w': c['front'].width, 'band': [*c['band'][:4], list(c['band'][4])], 'score': c['score']}


def choose(emit=None):
    """{atlas: [(trade, variant, front)]}, an atlas a volume of a region (library2d.kind): the
    fronts of every trade dealt over the volumes, the best first; a volume has a front of every
    trade that has any, then second and third ones while its rows have room. A region with fronts
    for under half the trades has no atlas."""
    jobs = [(str(p),) for region in TALL for trade in TRADES for p in sorted(SOURCE.glob(f'front-{trade}_{region}-*.png'))]
    said = {job[0]: c for job, c in zip(jobs, library2d.judged('front', JUDGE, _rate, jobs)) if c}
    out = {}
    for region in TALL:
        found = {}
        for trade in TRADES:
            cands = [{**said[str(p)], 'path': p} for p in sorted(SOURCE.glob(f'front-{trade}_{region}-*.png')) if str(p) in said]
            found[trade] = sorted(cands, key=lambda c: -c['score'])
        if sum(1 for c in found.values() if c) < len(TRADES) / 2:
            if emit:
                emit(f'{region}: fronts for {sum(1 for c in found.values() if c)} trades of {len(TRADES)}, no atlas')
            continue
        full = sum(c['w'] + GUTTER for cands in found.values() for c in cands) / (SIZE * (SIZE // ROW))
        volumes, used = max(1, min(VOLUMES, round(full))), set()
        for volume in range(volumes):
            picked, rows = [], [0] * (SIZE // ROW)
            dealt = {trade: library2d.spread(cands, volumes)[volume] for trade, cands in found.items()}
            for variant in range(6):
                for trade in TRADES:
                    if variant >= len(dealt[trade]):
                        continue
                    c = dict(dealt[trade][variant])
                    row = next((r for r in range(len(rows)) if rows[r] + c['w'] + GUTTER <= SIZE), None)
                    if row is None:
                        continue
                    c['at'] = (rows[row] + GUTTER // 2, row * ROW)
                    rows[row] += c['w'] + GUTTER
                    picked.append((trade, variant, c))
                    used.add(c['path'].name)
            name = library2d.kind(region, volume + 1)
            out[name] = picked
            if emit:
                emit(f'{name}: {len(picked)} fronts, {len({t for t, _, _ in picked})} trades')
        if emit:
            emit(f'{region}: {volumes} volumes, {len(used)} of {sum(len(c) for c in found.values())} usable fronts')
    return out


def region_of(atlas):
    """The region of an atlas: eeu of eeu_2."""
    return atlas.split('_')[0]


def spread(rgba):
    """The colours pushed out past the outline, so the mips and the alpha test's edge take the
    front's own colour and not the background's."""
    import cv2
    a = np.asarray(rgba).astype(np.float32)
    rgb, alpha = a[..., :3], a[..., 3:] / 255
    out = rgb * alpha
    weight = alpha.copy()
    for sigma in (2, 6, 18, 54):
        blur = cv2.GaussianBlur(rgb * alpha, (0, 0), sigma)
        w = cv2.GaussianBlur(alpha, (0, 0), sigma)
        w = w[..., None] if w.ndim == 2 else w
        fill = blur / np.maximum(w, 1e-4)
        take = (weight < .999) & (w > .02)
        out = np.where(take, out + fill * (1 - weight), out)
        weight = np.where(take, 1., weight)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), 'RGB')


def records(chosen):
    """What shop_lib.lua and shop_fronts.json say of the chosen fronts."""
    out = {}
    for region, picked in chosen.items():
        for trade, variant, c in picked:
            x0, y0, x1, y1, colour = c['band']
            w, (ax, ay) = c['w'], c['at']
            out.setdefault(region, {}).setdefault(trade, []).append({
                'file': c['path'].name, 'at': [ax, ay], 'w': w,
                'fascia': [x0, y0, x1, y1], 'colour': list(colour)})
    return out


def atlas(region, fronts):
    """(colour, outlines, glow) of a region from its records (shop_fronts.json)."""
    colour = Image.new('RGB', (SIZE, SIZE), (90, 90, 90))
    alpha = Image.new('L', (SIZE, SIZE), 0)
    glow = Image.new('RGB', (SIZE, SIZE), (0, 0, 0))
    for trade, variants in fronts.items():
        for v in variants:
            front, _ = cut(SOURCE / v['file'])
            front = front.resize((v['w'], ROW), Image.LANCZOS)
            band = (*v['fascia'], tuple(v['colour']))
            at = tuple(v['at'])
            box = (max(0, at[0] - GUTTER // 2), at[1], min(SIZE, at[0] + v['w'] + GUTTER // 2), at[1] + ROW)
            padded = Image.new('RGBA', (box[2] - box[0], ROW), (0, 0, 0, 0))
            padded.paste(front, (at[0] - box[0], 0))
            colour.paste(spread(padded), box[:2])
            alpha.paste(front.getchannel('A'), at)
            lit = glazing(front, band)
            # the sign board is lit at night, weaker than the room behind the glass, so that the
            # shop's name reads on it
            x0, y0, x1, y1 = v['fascia']
            board = Image.new('L', front.size, 0)
            board.paste(BOARD, (x0, y0, x1, y1))
            lit = ImageChops.lighter(lit, ImageChops.multiply(board, front.getchannel('A')))
            glow.paste(front.convert('RGB'), at, lit)
    return colour, alpha, glow


def build(r):
    """The atlases of every region of shop_fronts.json, flipped like the facades so v grows upward.
    Without the library there is no file."""
    if not ready():
        return False
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(write, r, region, fronts) for region, fronts in json.loads(CHOSEN.read_text(encoding='utf8')).items()]:
            future.result()
    (r / 'shop_front.version').write_text(VERSION)
    return True


def write(r, region, fronts):
    """The maps of one atlas."""
    colour, alpha, glow = atlas(region, fronts)
    flip = Image.FLIP_TOP_BOTTOM
    colour.transpose(flip).save(r / f'shop_front_{region}.color.png', compress_level=1)
    alpha.resize((SMALL, SMALL), Image.LANCZOS).convert('RGB').transpose(flip).save(r / f'shop_front_{region}_o.data.png')
    glow.resize((SMALL, SMALL), Image.LANCZOS).transpose(flip).save(r / f'shop_front_{region}.glow.png')


def regions():
    """The atlases (shop_fronts.json: every volume of every region), for the materials."""
    return list(json.loads(CHOSEN.read_text(encoding='utf8'))) if CHOSEN.exists() else []


def lua_text(fronts=None):
    import fast_style
    fronts = fronts if fronts is not None else json.loads(CHOSEN.read_text(encoding='utf8'))
    lines = ['-- Generated by earthng/shop_art.py --lua from the picture library; do not edit.',
             '-- Whole shop fronts by region and trade (generator.lua BLD.libFront). A front: its box in the',
             '-- atlas {u0, v0, u1, v1} (v grows upward), how many times wider than tall it is, its fascia',
             "-- {x0, y0, x1, y1} as shares of the front's width from its left and of its height from its foot,",
             '-- and whether the fascia is pale (dark letters on it).',
             'return {',
             f'  version = {VERSION},',
             '  -- the regional look of a block of countries, and whose atlas a region without one borrows',
             '  blocks = {' + ', '.join(f"['{b}'] = '{r}'" for b, r in BLOCKS.items()) + '},',
             f"  other = '{ELSE}', borrow = {{" + ', '.join(f"{a} = '{b}'" for a, b in BORROW.items()) + '},',
             '  -- the trade of a shop= or amenity= value',
             '  shop = {' + ', '.join(f"['{v}'] = '{t}'" for t, tags in TRADES.items() for v in tags.get('shop', ())) + '},',
             '  amenity = {' + ', '.join(f"['{v}'] = '{t}'" for t, tags in TRADES.items() for v in tags.get('amenity', ())) + '},',
             '  regions = {']
    for region, trades in fronts.items():
        lines.append(f"    {region} = {{art = '{fast_style.ART}/real/shop_front_{region}.color.dds', tall = {TALL[region_of(region)]:g}, fronts = {{")
        for trade, variants in trades.items():
            rows = []
            for v in variants:
                (ax, ay), w = v['at'], v['w']
                x0, y0, x1, y1 = v['fascia']
                pale = .299 * v['colour'][0] + .587 * v['colour'][1] + .114 * v['colour'][2] > 150
                rows.append('{{uv = {{{:.5f}, {:.5f}, {:.5f}, {:.5f}}}, aspect = {:.4f}, fascia = {{{:.4f}, {:.4f}, {:.4f}, {:.4f}}}, pale = {}}}'.format(
                    ax / SIZE, 1 - (ay + ROW) / SIZE, (ax + w) / SIZE, 1 - ay / SIZE, w / ROW,
                    x0 / w, 1 - (y1 + 1) / ROW, (x1 + 1) / w, 1 - y0 / ROW, 'true' if pale else 'false'))
            lines.append(f'      {trade} = {{' + ', '.join(rows) + '},')
        lines.append('    }},')
    volumes = {}
    for region in fronts:
        volumes.setdefault(region_of(region), []).append(region)
    lines += ['  },', "  -- the volumes of a region's atlas (volumes.lua): the same trades in other fronts",
              '  volumes = {' + ', '.join(f'{r} = {{' + ', '.join(f"'{a}'" for a in names) + '}' for r, names in volumes.items()) + '},',
              '}', '']
    return '\n'.join(lines)


def sheet(chosen, out):
    """A picture a region of the chosen fronts with their fascias marked, to look at."""
    from PIL import ImageDraw
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for region, picked in chosen.items():
        im = Image.new('RGB', (SIZE, SIZE), (255, 0, 255))
        d = ImageDraw.Draw(im)
        for trade, variant, c in picked:
            front, _ = cut(c['path'])
            front = front.resize((c['w'], ROW), Image.LANCZOS)
            im.paste(front, c['at'], front)
            x0, y0, x1, y1, _ = c['band']
            d.rectangle((c['at'][0] + x0, c['at'][1] + y0, c['at'][0] + x1, c['at'][1] + y1), outline=(0, 255, 0), width=3)
            d.text((c['at'][0] + 8, c['at'][1] + ROW - 22), f"{c['path'].stem[6:]}", fill=(255, 255, 0))
        im.resize((SIZE // 2, SIZE // 2), Image.LANCZOS).save(out / f'fronts-{region}.jpg', quality=88)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--lua', action='store_true', help='choose the fronts anew, rewrite shop_fronts.json and shop_lib.lua')
    ap.add_argument('--sheet', help='write a picture a region of the chosen fronts to this folder')
    a = ap.parse_args()
    if not SOURCE.is_dir():
        raise SystemExit(f'no picture library at {SOURCE}')
    chosen = choose(print)
    if a.sheet:
        sheet(chosen, a.sheet)
    if a.lua:
        fronts = records(chosen)
        CHOSEN.write_text(library2d.dump(fronts), encoding='utf8', newline='\n')
        LUA.write_text(lua_text(fronts), encoding='utf8', newline='\n')
        print(CHOSEN, LUA)


if __name__ == '__main__':
    main()
