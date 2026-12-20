"""Shop fronts from the picture library with the shop's name set on the fascia: an offline look at
what the game could draw, before any of it goes into the atlases and the generator.

    python earthng/assetlab/shoplab.py            # data/library2d/look/shops-*.jpg

A front of the library is a whole photographed shop front with a blank fascia. Here it is cut from
its background, its fascia is found (the flat band near the top), and the name is set on it the way
the game can: one quad a letter from a proportional font with the letter's own advance, a second
pass of the same letters as a soft shadow, the letters' colour picked against the fascia's. A
network's fascia is tinted to its colour with the photograph's own shading kept.

The faces are the open fonts the game ships (ui/common): no font file is added to the mod.
"""
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
LIB = ROOT / 'data' / 'library2d'
sys.path.insert(0, str(ROOT / 'earthng'))

FACES = {
    'cond': 'ui/common/Roboto/static/Roboto_Condensed-Bold.ttf',
    'sans': 'ui/common/Noto_Sans/static/NotoSans-ExtraBold.ttf',
    'slab': 'ui/common/Roboto_Slab/static/RobotoSlab-Bold.ttf',
    'display': 'ui/common/RussoOne-Regular.ttf',
    'play': 'ui/common/Play-Bold.ttf',
    'narrow': 'ui/common/Noto_Sans/static/NotoSans_ExtraCondensed-Bold.ttf',
}
# A traditional front (painted timber, stone) takes a slab serif in capitals, a modern one a sans.
CLASSIC = {'brit', 'med'}
NARROWER = {'sans': 'cond', 'slab': 'cond', 'display': 'cond', 'play': 'cond', 'cond': 'narrow'}
# The letters on a light fascia, by trade; cream or gold on a dark one.
INK = {'pharmacy': (0, 120, 84), 'grocery': (176, 30, 36), 'supermarket': (176, 30, 36), 'bakery': (120, 66, 30),
       'cafe': (84, 52, 34), 'restaurant': (120, 28, 30), 'butcher': (150, 24, 30), 'flowers': (150, 40, 100),
       'bank': (24, 48, 104), 'books': (40, 60, 90), 'hairdresser': (60, 60, 64), 'hardware': (190, 80, 20),
       'optician': (30, 90, 140), 'jewellery': (90, 70, 30), 'post': (190, 40, 30), 'electronics': (20, 90, 170)}
CREAM, GOLD, CHARCOAL = (244, 238, 222), (214, 178, 96), (38, 40, 44)
PX_M = 150                       # of a scene


def game_font(face, size):
    import fast_art
    return ImageFont.truetype(str(Path(fast_art.game_dir()) / FACES[face]), size)


def cut(path):
    """(RGBA, share of the object that has the background's colour) of an object photographed on a
    flat colour: only the background joined to the picture's edge is removed, so a pane or a panel
    of the same colour inside the object stays."""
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
    rgba = np.dstack([cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), alpha])[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return Image.fromarray(rgba, 'RGBA'), inside


def fascia(front):
    """(x0, y0, x1, y1, colour) of the blank band near the top of a cut front, or None."""
    a = np.asarray(front)
    rgb, alpha = a[..., :3].astype(float), a[..., 3]
    H, W = alpha.shape
    lum = rgb @ (.299, .587, .114)
    c0, c1 = int(.22 * W), int(.78 * W)
    flat = lum[:, c0:c1].std(1) < 11
    tone = np.median(rgb[:, c0:c1], axis=1)
    best, y = None, 0
    while y < int(.5 * H):
        if not flat[y] or alpha[y, W // 2] < 250:
            y += 1
            continue
        end = y
        while (end + 1 < int(.55 * H) and flat[end + 1] and np.abs(tone[end + 1] - tone[end]).max() < 7
               and np.abs(tone[end + 1] - tone[y]).max() < 44):       # a light gradient down the board is one band
            end += 1
        if end - y >= .05 * H and (best is None or end - y > best[1] - best[0]):
            best = (y, end)
        y = end + 1
    if not best:
        return None
    y0, y1 = best
    colour = np.median(rgb[y0:y1 + 1, c0:c1].reshape(-1, 3), axis=0)
    band = rgb[y0:y1 + 1]
    same = (np.abs(np.median(band, axis=0) - colour).max(1) < 26) & (lum[y0:y1 + 1].std(0) < 14)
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


def tint(front, band, colour):
    """The fascia repainted: the new colour times the photograph's own shading."""
    x0, y0, x1, y1, old = band
    a = np.asarray(front).astype(float)
    part = a[y0:y1 + 1, x0:x1 + 1, :3]
    near = (np.abs(part - old).max(2) < 40)[..., None]
    shade = (part @ (.299, .587, .114) / max(1., float(np.dot(old, (.299, .587, .114)))))[..., None]
    a[y0:y1 + 1, x0:x1 + 1, :3] = np.where(near, np.clip(np.array(colour) * shade, 0, 255), part)
    return Image.fromarray(a.astype(np.uint8), 'RGBA'), (x0, y0, x1, y1, tuple(colour))


def luminance(rgb):
    return .299 * rgb[0] + .587 * rgb[1] + .114 * rgb[2]


def letters(text, face, height, room, track=.04):
    """(mask, face used): the name as the game would lay it: a glyph after a glyph by its advance,
    `track` of the height between them, the cap height `height`, narrowed or shrunk to `room`."""
    while True:
        size = 40
        font = game_font(face, size)
        cap = font.getbbox('Н')[3] - font.getbbox('Н')[1]
        font = game_font(face, max(8, round(size * height / cap)))
        gap = track * height
        width = sum(font.getlength(ch) for ch in text) + gap * (len(text) - 1)
        if width <= room or face not in NARROWER or face == 'narrow':
            break
        face = NARROWER[face]
    if width > room:
        height *= room / width
        return letters(text, face, height, room * 1.001, track)
    top, bottom = font.getbbox('ÀЇр')[1], font.getbbox('ÀЇр')[3]
    mask = Image.new('L', (int(width) + 8, bottom - top + 8), 0)
    d, x = ImageDraw.Draw(mask), 4.0
    for ch in text:
        d.text((x, 4 - top), ch, font=font, fill=255)
        x += font.getlength(ch) + gap
    return mask.crop(mask.getbbox()), face


def name_on(front, band, name, trade, region, ink=None):
    """The name on the fascia: letters with the fascia's shading and a soft shadow under them."""
    x0, y0, x1, y1, colour = band
    w, h = x1 - x0, y1 - y0
    classic = region in CLASSIC
    text = name.upper() if classic or len(name) <= 14 else name
    seed = int(hashlib.sha1(name.encode()).hexdigest()[:6], 16)
    face = 'slab' if classic else ('sans', 'display', 'cond', 'play')[seed % 4]
    short = len(text) <= 6
    mask, face = letters(text, face, h * ((.5 if classic else .56) + (.08 if short else 0)), w * .86,
                         (.09 if classic else .04) + (.08 if short else 0))
    lum = luminance(colour)
    if ink is None:
        ink = INK.get(trade, CHARCOAL) if lum > 165 else ((GOLD if classic else CREAM) if lum < 120 else CHARCOAL)
    a = np.asarray(front).astype(float)
    px, py = x0 + (w - mask.width) // 2, y0 + (h - mask.height) // 2
    m = np.zeros(a.shape[:2])
    m[py:py + mask.height, px:px + mask.width] = np.asarray(mask) / 255.
    drop = max(1., mask.height * .05)
    under = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(drop * .7))) / 255.
    under = np.roll(under, (int(round(drop)), int(round(drop * .6))), (0, 1)) * (.5 if lum > 120 else .7)
    shade = np.clip(cv2.GaussianBlur(a[..., :3] @ (.299, .587, .114), (0, 0), 2) / max(1., lum), .84, 1.1)[..., None]
    a[..., :3] *= (1 - under)[..., None]
    a[..., :3] = a[..., :3] * (1 - m[..., None]) + np.array(ink) * shade * m[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), 'RGBA'), face


def wall(kind, size):
    """A stretch of wall from a material of the library, 3 m a repeat."""
    files = sorted((LIB / 'raw' / 'wall').glob(f'wall-{kind}-*.png'))
    tile = Image.open(files[0]).convert('RGB').resize((3 * PX_M, 3 * PX_M), Image.LANCZOS)
    out = Image.new('RGB', size)
    for x in range(0, size[0], tile.width):
        for y in range(size[1] - tile.height, -tile.height, -tile.height):
            out.paste(tile, (x, y))
    return out


def scene(front, kind='plaster_smooth', metres=(8.4, 5.2), height=3.5, windows=()):
    """The front in a wall on a pavement, `height` m tall, upper windows of the library over it."""
    W, H = round(metres[0] * PX_M), round(metres[1] * PX_M)
    out = wall(kind, (W, H))
    ground = round(.22 * PX_M)
    ImageDraw.Draw(out).rectangle((0, H - ground, W, H), fill=(118, 116, 112))
    k = height * PX_M / front.height
    f = front.resize((round(front.width * k), round(front.height * k)), Image.LANCZOS)
    for n, path in enumerate(windows):
        win, inside = cut(path)
        if inside > .06:
            continue
        kw = 1.45 * PX_M / win.height
        win = win.resize((round(win.width * kw), round(win.height * kw)), Image.LANCZOS)
        x = round(W * (n + 1) / (len(windows) + 1) - win.width / 2)
        out.paste(win, (x, round(.12 * PX_M)), win)
    at = ((W - f.width) // 2, H - ground - f.height)
    halo = Image.new('L', out.size, 0)
    halo.paste(f.getchannel('A'), (at[0] + round(.03 * PX_M), at[1] + round(.07 * PX_M)))
    halo = halo.filter(ImageFilter.GaussianBlur(.07 * PX_M)).point(lambda v: round(v * .42))
    out.paste((0, 0, 0), (0, 0), halo)
    out.paste(f, at, f)
    return out


def today(name, trade, kind='plaster_smooth', metres=(8.4, 5.2)):
    """The same shop as the game draws it now: two drawn bays (fast_storefront) and a lightbox with
    the name in Arial (fast_art._lightbox), 3 m long, on a fascia band."""
    import fast_art
    import fast_storefront
    W, H = round(metres[0] * PX_M), round(metres[1] * PX_M)
    out = wall(kind, (W, H))
    ground = round(.22 * PX_M)
    d = ImageDraw.Draw(out)
    d.rectangle((0, H - ground, W, H), fill=(118, 116, 112))
    cls = {'grocery': 'shop', 'supermarket': 'shop', 'pharmacy': 'pharmacy', 'cafe': 'cafe', 'bank': 'bank'}.get(trade, 'shop')
    colour = {'pharmacy': fast_art.SERVICE_CLASS['pharmacy'], 'cafe': fast_art.SERVICE_CLASS['food']}.get(trade, (38, 92, 62))
    side = 3 * PX_M
    x = (W - 2 * side) // 2
    for n, door in enumerate((False, True)):
        bay = fast_storefront.bay(cls, door, fast_art._shop_font)[0].resize((side, side), Image.LANCZOS)
        out.paste(bay, (x + n * side, H - ground - side))
    d.rectangle((x, H - ground - side - round(.9 * PX_M), x + 2 * side, H - ground - side), fill=colour)
    sign = fast_art._lightbox(colour, name.upper(), (255, 255, 255)).resize((3 * PX_M, round(.75 * PX_M)), Image.LANCZOS)
    out.paste(sign, ((W - sign.width) // 2, H - ground - side - round(.82 * PX_M)))
    return out


SHOPS = [
    # trade, region, name, wall, a network's fascia colour (and its letters)
    ('grocery', 'eeu', 'Продукти', 'panel_tile', None),
    ('pharmacy', 'eeu', 'Аптека Доброго Дня', 'plaster_smooth', None),
    ('cafe', 'eeu', "Кав'ярня на розі", 'brick_silicate', None),
    ('hairdresser', 'eeu', 'Перукарня Наталі', 'panel_smooth', None),
    ('flowers', 'eeu', 'Квіти', 'plaster_aged', None),
    ('supermarket', 'eeu', 'АТБ', 'plaster_smooth', ((19, 69, 151), (255, 255, 255))),
    ('bakery', 'ceu', 'Bäckerei Müller', 'plaster_scratch', None),
    ('books', 'brit', 'Hartley & Sons Books', 'brick_london', None),
    ('butcher', 'brit', 'J. Whitfield Family Butcher', 'brick_red_brit', None),
    ('hardware', 'usa', "Joe's Hardware", 'brick_us', None),
    ('pharmacy', 'med', 'Farmacia San Marco', 'limewash', None),
    ('restaurant', 'med', 'Trattoria da Luigi', 'plaster_aged', None),
]


def front_of(trade, region):
    """The first front of the library for this trade and region that is not painted the
    background's colour and has a fascia."""
    for path in sorted((LIB / 'raw' / 'front').glob(f'front-{trade}_{region}-*.png')):
        front, inside = cut(path)
        band = fascia(front)
        if inside < .06 and band:
            return path, front, band
    return None, None, None


def main():
    out = LIB / 'look'
    out.mkdir(exist_ok=True)
    cells, notes = [], []
    for trade, region, name, kind, network in SHOPS:
        path, front, band = front_of(trade, region)
        if not front:
            notes.append({'shop': name, 'front': None})
            continue
        ink = None
        if network:
            front, band = tint(front, band, network[0])
            ink = network[1]
        front, face = name_on(front, band, name, trade, region, ink)
        kind = kind if list((LIB / 'raw' / 'wall').glob(f'wall-{kind}-*.png')) else 'plaster_smooth'
        windows = sorted((LIB / 'raw' / 'window').glob('window-*-00.png'))
        pick = int(hashlib.sha1(name.encode()).hexdigest()[:4], 16)
        cells.append(scene(front, kind, windows=[windows[pick % len(windows)], windows[(pick // 7) % len(windows)]]))
        notes.append({'shop': name, 'front': path.name, 'face': face, 'fascia': band[:4], 'colour': band[4]})
    for n in range(0, len(cells), 6):
        part = cells[n:n + 6]
        w, h = part[0].size
        sheet = Image.new('RGB', (3 * (w + 12), 2 * (h + 12)), (24, 24, 24))
        for k, im in enumerate(part):
            sheet.paste(im, ((k % 3) * (w + 12), (k // 3) * (h + 12)))
        sheet.save(out / f'shops-{n // 6}.jpg', quality=90)
    pairs = []
    for trade, region, name, kind, network in SHOPS[:3]:
        k = [n['shop'] for n in notes if n.get('front')].index(name)
        pairs += [today(name, trade, kind), cells[k]]
    w, h = pairs[0].size
    sheet = Image.new('RGB', (2 * (w + 12), 3 * (h + 12)), (24, 24, 24))
    for k, im in enumerate(pairs):
        sheet.paste(im, ((k % 2) * (w + 12), (k // 2) * (h + 12)))
    sheet.save(out / 'shops-before-after.jpg', quality=90)
    (out / 'shops.json').write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding='utf8')
    print(len(cells), 'shops,', sum(1 for n in notes if not n.get('front')), 'without a front')


if __name__ == '__main__':
    main()
