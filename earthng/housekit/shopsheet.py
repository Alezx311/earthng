"""The third sheet of the kit, for the feet of blocks of flats (fronts.py): what stands behind the glass
of a shop, the leaves of its doors and of a block's entrances, posters, boxes and boards of a street wall,
and the pictograms of the shops' signs.

prep.py calls it: hk_shop.color / hk_shop_r and the cells' places. The photographs are the picture
library's (earthng/assetlab); the pictograms are drawn here and carry no words: a sign's name is
lettered by the generator in the language of the place.
"""
import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import library2d
import sign_art
from housekit.fronts import DISPLAYS

SOURCE = library2d.raw()
W, H = 4096, 4096

BOX = (.075, .085, .925, .925)          # of a picture: the glass alone
# leaf -> (class, subject, take, share of its colour a leaf loses, its light)
LEAVES = {
    'alu1': ('door', 'flats_modern', 0), 'alu2': ('door', 'flats_modern', 6), 'alu3': ('door', 'shop_glass', 3), 'alu4': ('door', 'shop_glass', 4),
    'frost1': ('door', 'shop_glass', 1), 'frost2': ('door', 'flats_modern', 4), 'bars1': ('door', 'flats_steel', 1), 'bars2': ('door', 'flats_steel', 5),
    'bars3': ('door', 'flats_steel', 10), 'steel1': ('door', 'flats_brown', 1, .25, .9), 'steel2': ('door', 'flats_brown', 4), 'steel3': ('door', 'usa_steel', 1),
    'service': ('door', 'service', 3), 'old1': ('door', 'flats_old', 2, .32, .8), 'old2': ('door', 'flats_old', 1, .32, .8), 'old3': ('door', 'prewar_double', 5, .32, .8),
    'town1': ('door', 'ceu_town', 1, .32, .8), 'town2': ('door', 'ceu_town', 6, .32, .8), 'french': ('door', 'ceu_french', 2), 'brown': ('door', 'usa_brownstone', 1, .15, .9),
    'brown2': ('door', 'usa_brownstone', 2, .15, .9), 'pub': ('door', 'brit_pub', 0), 'upvc': ('door', 'brit_upvc', 1), 'wood1': ('door', 'shop_wood', 1, .32, .8),
    'wood2': ('door', 'shop_wood', 7, .32, .8), 'wood3': ('door', 'shop_wood', 9, .32, .8), 'wood4': ('door', 'shop_wood', 11, .32, .8), 'carved': ('door', 'swahili_carved', 2, .32, .8),
    'roller': ('gate', 'shutter_shop', 0), 'cellar': ('door', 'cellar', 1), 'medwood': ('door', 'med_wood', 6, .32, .8), 'medmetal': ('door', 'med_metal', 0),
}
POSTERS = {'coffee1': ('poster_coffee', 1), 'coffee2': ('poster_coffee', 3), 'food1': ('poster_food', 0), 'food2': ('poster_food', 3),
           'fashion1': ('poster_fashion', 1), 'fashion2': ('poster_fashion', 4), 'phone1': ('poster_phone', 2), 'phone2': ('poster_phone', 4),
           'travel1': ('poster_travel', 0), 'travel2': ('poster_travel', 2), 'mountain': ('poster_mountain', 1), 'concert': ('poster_concert', 3)}
# name -> (class, subject, take, grey, light, size)
THINGS = {
    'intercom': ('detail', 'intercom', 1, None), 'intercom2': ('detail', 'intercom', 3, None), 'mail1': ('detail', 'mailboxes', 3, None), 'mail2': ('detail', 'mailboxes', 0, None),
    'electric': ('detail', 'meter_electric', 1, None), 'electric2': ('detail', 'meter_electric', 0, None), 'gas': ('detail', 'meter_gas', 1, None),
    'hydrant': ('detail', 'hydrant_plate', 0, None), 'vent': ('detail', 'vent', 1, (1., .8)), 'vent2': ('detail', 'vent', 3, (1., .8)), 'cellarvent': ('detail', 'vent_cellar', 1, None),
    'plaque': ('detail', 'plaque', 0, None), 'acold': ('detail', 'ac_old', 1, None),
}
TALL = {'locker1': ('detail', 'parcel_locker', 1, None, 512), 'locker2': ('detail', 'parcel_locker', 0, None, 512), 'vending': ('detail', 'vending', 2, None, 256),
        'atm': ('detail', 'atm', 3, None, 256), 'atm2': ('detail', 'atm', 2, None, 256), 'menu': ('signbody', 'menu', 1, None, 256)}

# trade -> (its sign's ground, its ink, pictogram)
SIGNS = {
    'cafe': ((74, 48, 36), (240, 226, 204), 'cup'), 'restaurant': ((112, 34, 36), (244, 236, 222), 'fork'), 'bakery': ((206, 142, 62), (255, 250, 238), 'bread'),
    'grocery': ((44, 128, 66), (252, 252, 246), 'basket'), 'supermarket': ((196, 52, 40), (252, 252, 248), 'cart'), 'pharmacy': ((22, 138, 84), (250, 252, 250), 'cross'),
    'chemist': ((30, 104, 168), (250, 252, 252), 'drop'), 'flowers': ((142, 60, 116), (252, 240, 248), 'flower'), 'hairdresser': ((36, 38, 42), (238, 212, 172), 'scissors'),
    'clothes': ((28, 28, 30), (244, 240, 234), 'shirt'), 'shoes': ((120, 78, 48), (250, 244, 234), 'shoe'), 'electronics': ((28, 86, 160), (246, 250, 252), 'phone'),
    'hardware': ((222, 118, 30), (40, 38, 36), 'wrench'), 'alcohol': ((92, 26, 48), (240, 220, 186), 'bottle'), 'optician': ((30, 126, 142), (250, 252, 252), 'glasses'),
    'pet': ((236, 158, 40), (58, 42, 30), 'paw'), 'books': ((44, 78, 62), (242, 234, 214), 'book'), 'furniture': ((104, 86, 70), (246, 240, 230), 'sofa'),
    'jewellery': ((24, 40, 66), (232, 206, 142), 'gem'), 'toys': ((224, 78, 62), (255, 244, 200), 'star'), 'post': ((224, 172, 30), (46, 40, 34), 'parcel'),
    'greengrocer': ((74, 138, 48), (252, 250, 238), 'apple'), 'butcher': ((150, 36, 38), (250, 240, 236), 'steak'), 'bank': ((26, 74, 130), (246, 248, 252), 'coin'),
    'dentist': ((36, 148, 178), (252, 254, 254), 'tooth'), 'beauty': ((196, 92, 130), (254, 246, 250), 'nail'), 'office': ((62, 70, 80), (240, 242, 244), 'case'),
    'sale': ((206, 36, 40), (255, 250, 240), 'percent'), 'day': ((34, 40, 58), (252, 212, 74), 'clock'), 'parking': ((30, 88, 170), (250, 250, 250), 'bike'),
}


def pictogram(name, ground, ink, size=256):
    """One wordless sign, drawn four times as large and brought down."""
    S = 1024
    im = Image.new('RGB', (S, S), ground)
    d = ImageDraw.Draw(im)

    def P(*pts): return [(x * S, y * S) for x, y in pts]
    def line(w, *pts): d.line(P(*pts), fill=ink, width=int(w * S), joint='curve')
    def dot(x, y, r, fill=ink): d.ellipse([(x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S], fill=fill)
    def ell(x0, y0, x1, y1, fill=ink): d.ellipse([x0 * S, y0 * S, x1 * S, y1 * S], fill=fill)
    def rect(x0, y0, x1, y1, fill=ink, r=0): d.rounded_rectangle([x0 * S, y0 * S, x1 * S, y1 * S], r * S, fill=fill)
    def poly(*pts, fill=ink): d.polygon(P(*pts), fill=fill)
    def arc(x0, y0, x1, y1, a, b, w): d.arc([x0 * S, y0 * S, x1 * S, y1 * S], a, b, fill=ink, width=int(w * S))
    g = ground
    if name == 'cup':
        rect(.24, .40, .66, .72, r=.1); rect(.24, .40, .66, .52); arc(.58, .43, .80, .64, 250, 110, .045); rect(.2, .76, .72, .8, r=.02)
        for x in (.35, .45, .55): line(.03, (x, .33), (x + .03, .28), (x, .23), (x + .03, .18))
    elif name == 'fork':
        for x in (.31, .36, .41): line(.025, (x, .2), (x, .38))
        rect(.295, .36, .425, .44, r=.05); line(.045, (.36, .4), (.36, .8)); poly((.60, .2), (.70, .26), (.70, .52), (.60, .54)); line(.045, (.625, .5), (.625, .8))
    elif name == 'bread':
        rect(.2, .38, .8, .68, r=.15)
        for x in (.34, .48, .62): line(.035, (x, .6), (x + .07, .44)) if False else d.line(P((x, .6), (x + .07, .45)), fill=g, width=int(.035 * S))
    elif name in ('basket', 'cart'):
        poly((.22, .42), (.78, .42), (.70, .68), (.30, .68))
        for x in (.4, .5, .6): d.line(P((x, .46), (x, .64)), fill=g, width=int(.022 * S))
        if name == 'basket': line(.035, (.32, .42), (.45, .24)); line(.035, (.68, .42), (.55, .24))
        else: line(.035, (.12, .3), (.2, .3), (.28, .6)); dot(.37, .76, .045); dot(.63, .76, .045)
    elif name == 'cross':
        rect(.41, .2, .59, .8); rect(.2, .41, .8, .59)
    elif name == 'drop':
        poly((.5, .18), (.68, .52), (.32, .52)); dot(.5, .58, .195)
    elif name == 'flower':
        for k in range(6): a = k * math.pi / 3; dot(.5 + .16 * math.cos(a), .42 + .16 * math.sin(a), .1)
        dot(.5, .42, .075, g); line(.035, (.5, .58), (.5, .84)); ell(.52, .66, .68, .76)
    elif name == 'scissors':
        line(.045, (.34, .2), (.60, .64)); line(.045, (.66, .2), (.40, .64)); arc(.24, .60, .44, .80, 0, 360, .04); arc(.56, .60, .76, .80, 0, 360, .04)
    elif name == 'shirt':
        poly((.36, .24), (.64, .24), (.84, .38), (.75, .5), (.68, .46), (.68, .78), (.32, .78), (.32, .46), (.25, .5), (.16, .38)); ell(.42, .18, .58, .32, g)
    elif name == 'shoe':
        poly((.18, .36), (.36, .36), (.5, .52), (.76, .58), (.84, .66), (.84, .7), (.18, .7)); rect(.18, .72, .84, .76)
    elif name == 'phone':
        rect(.35, .18, .65, .82, r=.05); rect(.385, .25, .615, .71, g); dot(.5, .765, .022, g)
    elif name == 'wrench':
        line(.09, (.36, .64), (.68, .32)); dot(.68, .32, .125); dot(.75, .25, .075, g); dot(.33, .67, .08); dot(.33, .67, .035, g)
    elif name == 'bottle':
        rect(.33, .42, .49, .8, r=.03); rect(.38, .2, .44, .45); poly((.33, .46), (.38, .36), (.44, .36), (.49, .46)); ell(.56, .4, .76, .64); rect(.56, .38, .76, .48, g); rect(.645, .6, .675, .78); rect(.6, .77, .72, .8)
    elif name == 'glasses':
        arc(.16, .38, .46, .66, 0, 360, .045); arc(.54, .38, .84, .66, 0, 360, .045); line(.04, (.45, .48), (.55, .48))
    elif name == 'paw':
        ell(.34, .48, .66, .76)
        for x, y in ((.27, .46), (.41, .32), (.59, .32), (.73, .46)): ell(x - .065, y - .085, x + .065, y + .085)
    elif name == 'book':
        poly((.18, .3), (.48, .36), (.48, .76), (.18, .7)); poly((.82, .3), (.52, .36), (.52, .76), (.82, .7))
    elif name == 'sofa':
        rect(.28, .34, .72, .58, r=.06); rect(.18, .46, .3, .7, r=.05); rect(.7, .46, .82, .7, r=.05); rect(.26, .58, .74, .7); rect(.25, .7, .29, .76); rect(.71, .7, .75, .76)
    elif name == 'gem':
        poly((.32, .28), (.68, .28), (.82, .44), (.5, .78), (.18, .44)); d.line(P((.18, .44), (.82, .44)), fill=g, width=int(.018 * S)); d.line(P((.4, .44), (.5, .78), (.6, .44), (.5, .28), (.4, .44)), fill=g, width=int(.018 * S))
    elif name == 'star':
        poly(*[(.5 + (.32 if k % 2 == 0 else .135) * math.sin(k * math.pi / 5), .52 - (.32 if k % 2 == 0 else .135) * math.cos(k * math.pi / 5)) for k in range(10)])
    elif name == 'parcel':
        poly((.5, .2), (.8, .34), (.8, .66), (.5, .8), (.2, .66), (.2, .34))
        for a, b in (((.2, .34), (.5, .48)), ((.8, .34), (.5, .48)), ((.5, .48), (.5, .8)), ((.35, .27), (.65, .41))): d.line(P(a, b), fill=g, width=int(.024 * S))
    elif name == 'apple':
        dot(.41, .54, .18); dot(.59, .54, .18); rect(.4, .5, .6, .74, r=.06); line(.035, (.5, .4), (.54, .24)); ell(.54, .22, .72, .32)
    elif name == 'steak':
        ell(.2, .3, .8, .72); ell(.3, .4, .46, .56, g); dot(.38, .48, .04)
    elif name == 'coin':
        poly((.5, .2), (.82, .38), (.18, .38)); rect(.2, .72, .8, .78)
        for x in (.27, .42, .54, .69): rect(x, .42, x + .06, .69)
    elif name == 'tooth':
        dot(.38, .38, .15); dot(.62, .38, .15); rect(.3, .3, .7, .5); poly((.24, .42), (.44, .5), (.42, .78), (.35, .78)); poly((.76, .42), (.56, .5), (.58, .78), (.65, .78))
    elif name == 'nail':
        rect(.42, .44, .58, .8, r=.03); rect(.45, .2, .55, .42, r=.03); rect(.42, .5, .58, .53, g)
    elif name == 'case':
        rect(.2, .38, .8, .74, r=.04); arc(.38, .26, .62, .5, 180, 360, .04); d.line(P((.2, .55), (.8, .55)), fill=g, width=int(.02 * S)); rect(.46, .51, .54, .59, g)
    elif name == 'percent':
        line(.07, (.66, .24), (.34, .76)); arc(.2, .22, .44, .46, 0, 360, .06); arc(.56, .54, .8, .78, 0, 360, .06)
    elif name == 'clock':
        arc(.2, .2, .8, .8, 0, 360, .055); line(.05, (.5, .32), (.5, .52), (.64, .6))
    elif name == 'bike':
        arc(.12, .48, .40, .76, 0, 360, .035); arc(.60, .48, .88, .76, 0, 360, .035); line(.032, (.26, .62), (.4, .38), (.64, .38), (.74, .62)); line(.032, (.4, .4), (.5, .62), (.26, .62)); line(.032, (.5, .62), (.64, .38), (.62, .3), (.7, .3))
    a = np.asarray(im.resize((size, size), Image.LANCZOS), np.float32)
    a *= np.linspace(1.05, .95, size)[:, None, None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def chalkboard(seed, size):
    """A cafe's slate: strokes of chalk where its words would be, a cup over them."""
    S = 4
    w, h = size[0] * S, size[1] * S
    r = np.random.default_rng(seed)
    im = Image.new('RGB', (w, h), (38, 42, 40))
    d = ImageDraw.Draw(im)
    ink = (212, 212, 204)
    cx, cy, u = w * .5, h * .2, w * .16
    d.arc([cx - u, cy - u * .9, cx + u, cy + u * 1.1], 0, 180, fill=ink, width=7)
    d.line([(cx - u, cy), (cx + u, cy)], fill=ink, width=7)
    d.arc([cx + u * .7, cy - u * .1, cx + u * 1.6, cy + u * .7], 260, 100, fill=ink, width=6)
    y = h * .42
    for k in range(7):
        x, tint = w * .12, ((240, 214, 120) if k in (0, 4) else ink)
        end = w * r.uniform(.5, .66)
        pts = [(x, y)]
        while pts[-1][0] < end:
            pts.append((pts[-1][0] + r.uniform(8, 20), y + r.uniform(-9, 9)))
        d.line(pts, fill=tint, width=6, joint='curve')
        d.line([(w * .74, y + 4), (w * .8, y - 8), (w * .84, y + 6), (w * .88, y - 6)], fill=tint, width=6, joint='curve')
        y += h * .078
    a = np.asarray(im.resize(size, Image.LANCZOS), np.float32)
    dust = Image.fromarray((r.random((size[1], size[0])) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(7))
    a += (np.asarray(dust, np.float32)[..., None] - 127) * .5
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def display(trade, take, size):
    path = SOURCE / 'shopwindow' / f'shopwindow-{trade}-{take:02d}.png'
    if trade in sign_art.NO_KEEPER and trade != 'bakery':
        im = sign_art.display(trade, path.name)
        im = im.crop((int(im.width * .035), int(im.height * .03), int(im.width * .965), int(im.height * .97)))
    else:
        im = Image.open(path).convert('RGB')
        im = im.crop(tuple(int(v * s) for v, s in zip(BOX, (*im.size, *im.size))))
    return sign_art.cover(im, size)


def sheet(out, leaf):
    """Writes the sheet; leaf(class, spec, size, trim) is prep.crop_leaf. Returns the cells."""
    jobs, y = [], 0
    k = 0
    for trade, takes in DISPLAYS.items():
        for n, take in enumerate(takes):
            jobs.append((f'in_{trade}{n + 1}', (k % 8 * 512, k // 8 * 384, 512, 384), lambda t=trade, i=take: display(t, i, (512, 384)), 38))
            k += 1
    y = (k + 7) // 8 * 384
    for k, (name, (cls, key, take, *grey)) in enumerate(LEAVES.items()):
        jobs.append((name, (k % 16 * 256, y + k // 16 * 512, 256, 512), lambda c=cls, s=(key, take, *grey): leaf(c, s, (256, 512))[0], 110))
    y += (len(LEAVES) + 15) // 16 * 512
    for k, (name, (key, take)) in enumerate(POSTERS.items()):
        jobs.append((name, (k * 192, y, 192, 256), lambda s=key, t=take: poster(s, t, (192, 256)), 70))
    for k in range(4):
        jobs.append((f'chalk{k + 1}', (len(POSTERS) * 192 + k * 192, y, 192, 256), lambda s=k: chalkboard(s + 3, (192, 256)), 220))
    y += 256
    x = 0
    for name, (cls, key, take, grey, w) in TALL.items():
        jobs.append((name, (x, y, w, 320), lambda c=cls, s=(key, take, *(grey or ())), w=w: leaf(c, s, (w, 320), .02)[0], 110))
        x += w
    for k, (name, (cls, key, take, grey)) in enumerate(THINGS.items()):
        cols = (W - x) // 128
        jobs.append((name, (x + k % cols * 128, y + k // cols * 160, 128, 160), lambda c=cls, s=(key, take, *(grey or ())): leaf(c, s, (128, 160), .015)[0], 110))
    y += 320
    for k, (name, (ground, ink, what)) in enumerate(SIGNS.items()):
        jobs.append(('sign_' + name, (k % 16 * 256, y + k // 16 * 256, 256, 256), lambda w=what, g=ground, i=ink: pictogram(w, g, i), 90))
    y += (len(SIGNS) + 15) // 16 * 256
    assert y <= H, y
    with ThreadPoolExecutor(8) as pool:
        pictures = list(pool.map(lambda j: j[2](), jobs))
    colour, rough, cells = Image.new('RGB', (W, H), (70, 72, 74)), Image.new('L', (W, H), 128), {}
    for (name, (x, y, w, h), _, r), picture in zip(jobs, pictures):
        colour.paste(picture, (x, y))
        rough.paste(r, (x, y, x + w, y + h))
        g = 3
        cells[name] = [(x + g) / W, (y + g) / H, (x + w - g) / W, (y + h - g) / H]
    colour.save(out / 'hk_shop.color.png', compress_level=1)
    rough.save(out / 'hk_shop_r.data.png', compress_level=1)
    return cells


def poster(subject, take, size):
    im = Image.open(SOURCE / 'picture' / f'picture-{subject}-{take:02d}.png').convert('RGB')
    im = im.crop((int(im.width * .05), int(im.height * .05), int(im.width * .95), int(im.height * .95)))
    return sign_art.cover(im, size)
