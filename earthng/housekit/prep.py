"""The sheets the modules are painted from, cut out of the picture library (earthng/assetlab).

  python earthng/housekit/prep.py [--out out/housekit]

Writes into <out>/art:
  hk_open.color / hk_open_r      one sheet of openings: what is behind a pane (the library's fixed
                                 windows without their frames, darkened to a room by day), leaves of
                                 doors and garage doors without theirs, a solar panel, a fan unit
  hk_trim.color / _r / _m        one sheet of small materials: joinery paints, metals, woods, louvres
  cells.json                     where each cell lies, and the wave of each tiled roof's picture
  <texture>.color / .normal      the walls and roofs the styles name, upright, for Blender only: the
                                 game has them already (wall_art.py), a house's own material points there

The frames, sashes, sills and doors' frames are geometry (modules.py): only the glass, the leaf and
the paint come from a picture.
"""
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import facade_art  # noqa: E402
import fast_tone  # noqa: E402
import library2d  # noqa: E402
import paving_art  # noqa: E402
import wall_art  # noqa: E402

ROOT = HERE.parents[1]
OUT = ROOT / 'out' / 'housekit'
SOURCE = library2d.raw()
VERSION = '1'                  # change whenever a sheet changes

# Panes: name -> (subject, take, how much of its light is left by day)
GLASS = {
    'glass_dark1': ('square_fixed', 0, .95), 'glass_dark2': ('full_height', 5, .62), 'glass_sky1': ('square_fixed', 16, .62),
    'glass_sky2': ('square_fixed', 2, .55), 'glass_net1': ('square_fixed', 13, .55), 'glass_net2': ('square_fixed', 24, .42),
    'glass_net3': ('square_fixed', 12, .62), 'glass_grey': ('square_fixed', 9, .62), 'glass_plant1': ('square_fixed', 31, .8),
    'glass_plant2': ('square_fixed', 33, .7), 'glass_blind': ('square_fixed', 22, .42), 'glass_blind2': ('square_fixed', 1, .5),
    'glass_curtain': ('square_fixed', 17, .45), 'glass_warm': ('square_fixed', 27, .7), 'glass_sky3': ('square_fixed', 5, .45),
    'glass_office': ('full_height', 11, .7),
}
# Leaves of doors: name -> (subject, take)
DOORS = {
    'door_modern1': ('ceu_modern', 0, .8, .8), 'door_modern2': ('ceu_modern', 1, .8, .8), 'door_modern3': ('ceu_modern', 12, .8, .8), 'door_modern4': ('ceu_modern', 16, .8, .8),
    'door_steel1': ('house_steel', 0), 'door_steel2': ('house_steel', 9), 'door_wood_brown': ('house_wood', 12), 'door_wood_white': ('house_wood', 3),
    'door_wood_blue': ('house_wood', 6), 'door_wood_black': ('house_wood', 18), 'door_nordic': ('nordic', 0), 'door_brit_red': ('brit_terrace', 3),
    'door_brit_blue': ('brit_terrace', 6), 'door_brit_green': ('brit_terrace', 15), 'door_brit_white': ('brit_terrace', 12), 'door_us_black': ('usa_craftsman', 3),
    'door_us_wood': ('usa_craftsman', 9), 'door_us_white': ('usa_panel', 0), 'door_med_wood': ('med_wood', 6), 'door_med_blue': ('med_blue', 0),
    'door_med_metal': ('med_metal', 0), 'door_carved': ('swahili_carved', 0), 'door_dutch': ('ceu_dutch', 0), 'door_plain': ('swahili_plain', 0),
}
GATES = {'gate_us_white': ('garage_usa', 0), 'gate_us_cream': ('garage_usa', 9), 'gate_wood': ('garage_wood', 0)}

# The trim sheet: name -> (rgb, roughness, metal, pattern)
TRIM = {
    'white': ((226, 226, 222), .42, 0, 'paint'), 'cream': ((222, 210, 182), .5, 0, 'paint'), 'lightgrey': ((168, 172, 172), .45, 0, 'paint'),
    'anthracite': ((62, 68, 73), .42, .2, 'paint'), 'black': ((36, 38, 40), .45, .1, 'paint'), 'brown': ((78, 56, 47), .5, .1, 'paint'),
    'burgundy': ((98, 34, 34), .45, .2, 'paint'), 'green': ((42, 74, 56), .45, .1, 'paint'),
    'blue': ((56, 92, 134), .5, 0, 'paint'), 'red': ((136, 46, 36), .7, 0, 'paint'), 'ochre': ((190, 146, 82), .7, 0, 'paint'), 'mint': ((146, 184, 164), .55, 0, 'paint'),
    'steel': ((176, 180, 182), .3, .9, 'paint'), 'alu': ((186, 190, 192), .35, .8, 'paint'), 'zinc': ((132, 140, 146), .45, .7, 'paint'), 'copper': ((150, 92, 62), .4, .8, 'paint'),
    'graphite': ((74, 77, 80), .5, .4, 'paint'), 'concrete': ((164, 162, 156), .9, 0, 'grain'), 'stone': ((150, 148, 142), .8, 0, 'grain'), 'clay': ((166, 92, 66), .85, 0, 'grain'),
    'dark_stone': ((96, 94, 92), .8, 0, 'grain'), 'sand': ((200, 182, 148), .9, 0, 'grain'), 'limestone': ((206, 196, 172), .85, 0, 'grain'), 'terracotta': ((176, 104, 72), .85, 0, 'grain'),
    'wood': ((172, 118, 72), .7, 0, 'wood'), 'wood_dark': ((92, 62, 44), .7, 0, 'wood'), 'wood_grey': ((136, 130, 122), .85, 0, 'wood'), 'wood_white': ((222, 221, 215), .6, 0, 'wood'),
    'deck': ((128, 94, 70), .8, 0, 'boards'), 'soffit_wood': ((164, 112, 70), .65, 0, 'boards'), 'soffit_white': ((222, 222, 218), .5, 0, 'boards'), 'soffit_dark': ((70, 60, 54), .65, 0, 'boards'),
    'shut_white': ((220, 220, 215), .5, 0, 'louvre'), 'shut_green': ((48, 86, 66), .5, 0, 'louvre'), 'shut_blue': ((66, 104, 146), .5, 0, 'louvre'), 'shut_brown': ((92, 60, 44), .6, 0, 'louvre'),
    'shut_black': ((38, 40, 42), .5, 0, 'louvre'), 'shut_grey': ((132, 138, 140), .5, 0, 'louvre'), 'shut_red': ((128, 40, 36), .5, 0, 'louvre'), 'shut_wood': ((150, 102, 64), .7, 0, 'louvre'),
    # the feet of blocks of flats (fronts.py): the boards and the awnings of shops, tiles, rubber
    'sign_red': ((188, 40, 36), .4, 0, 'paint'), 'sign_orange': ((224, 122, 36), .4, 0, 'paint'), 'sign_yellow': ((232, 184, 48), .4, 0, 'paint'),
    'sign_green': ((38, 124, 70), .4, 0, 'paint'), 'sign_blue': ((32, 84, 156), .4, 0, 'paint'), 'sign_teal': ((32, 120, 128), .4, 0, 'paint'),
    'sign_plum': ((112, 46, 92), .4, 0, 'paint'), 'sign_navy': ((30, 42, 66), .45, 0, 'paint'), 'awn_red': ((158, 40, 38), .95, 0, 'grain'),
    'awn_green': ((38, 92, 62), .95, 0, 'grain'), 'awn_navy': ((38, 52, 82), .95, 0, 'grain'), 'awn_beige': ((216, 200, 168), .95, 0, 'grain'),
    'awn_grey': ((110, 114, 116), .95, 0, 'grain'), 'awn_orange': ((208, 116, 48), .95, 0, 'grain'), 'tile_white': ((214, 214, 208), .22, 0, 'tile'),
    'tile_black': ((44, 46, 50), .2, 0, 'tile'), 'tile_green': ((52, 98, 78), .2, 0, 'tile'), 'tile_beige': ((196, 180, 152), .35, 0, 'tile'),
    'rubber': ((52, 52, 52), .95, 0, 'grain'), 'lamp': ((250, 246, 232), .3, 0, 'paint'), 'wicker': ((172, 138, 96), .8, 0, 'weave'),
    'plant': ((74, 104, 50), .95, 0, 'leaf'), 'soil': ((70, 54, 42), 1., 0, 'grain'), 'brass': ((186, 146, 72), .3, .8, 'paint'),
}
TRIM_CELL, TRIM_COLS = 128, 8


def rng(name):
    return np.random.default_rng(int.from_bytes(name.encode()[:8].ljust(8, b'x'), 'little') % 2 ** 32)


def smooth(noise, blur):
    a = Image.fromarray((np.clip(noise * .5 + .5, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(blur))
    a = np.asarray(a, np.float32) / 255
    a -= a.mean()
    return a / max(1e-4, np.abs(a).max())


def trim_cell(name, spec, size=TRIM_CELL):
    """One paint or wood: v is the grain's way across, u along it."""
    rgb, rough, metal, pattern = spec
    rgb = wall_art._encode(np.array(toned(lin(rgb), 'trim')))
    r = rng(name)
    shade = np.ones((size, size), np.float32)
    shade += .025 * smooth(r.normal(0, .5, (size, size)), 9)
    if pattern == 'grain':
        shade += .10 * smooth(r.normal(0, .5, (size, size)), 1.2) + .07 * smooth(r.normal(0, .5, (size, size)), 6)
    if pattern in ('wood', 'boards'):
        streak = np.repeat(r.normal(0, .5, (size, 8)), size // 8, axis=1)
        shade += .16 * smooth(streak, 1.1) + .1 * smooth(np.repeat(r.normal(0, .5, (size, 2)), size // 2, axis=1), 4)
    if pattern == 'boards':
        for k in range(0, size, size // 8):
            shade[k:k + 2] *= .45
            shade[k + 2:k + size // 8] *= 1 + r.uniform(-.08, .08)
    if pattern == 'tile':                                # glazed tiles in a running bond, their joints
        row = np.arange(size) // (size // 8)
        for k in range(0, size, size // 8):
            shade[k:k + 2] *= .72
        for k in range(8):
            for x in range(0, size, size // 4):
                shade[row == k, (x + (size // 8 if k % 2 else 0)) % size] *= .72
        shade *= 1 + .05 * np.repeat(np.repeat(r.normal(0, 1, (8, 4)), size // 8, 0), size // 4, 1)
    if pattern == 'weave':
        a = np.arange(size) // 8
        shade *= np.where((a[:, None] + a[None]) % 2 == 0, 1.08, .72)
    if pattern == 'leaf':                                # clipped box: light tips over dark gaps
        spots = smooth(r.normal(0, .5, (size, size)), 1.6)
        shade *= np.clip(.95 + 1.1 * spots + .3 * smooth(r.normal(0, .5, (size, size)), 5), .35, 1.7)
    if pattern == 'louvre':
        n = 16
        y = (np.arange(size) % (size / n)) / (size / n)
        slat = np.interp(y, [0, .12, .3, 1], [.35, .55, 1.08, .92])
        shade *= slat[None, :]                              # the slats lie across the long side
        edge = np.ones(size)
        edge[:9] = edge[-9:] = 0
        shade = np.where(edge[:, None] > 0, shade, .97)
    img = np.clip(np.array(rgb, np.float32)[None, None] * shade[..., None], 0, 255).astype(np.uint8)
    return img, rough, metal


def crop_pane(name, spec):
    key, take, light = spec
    path = SOURCE / 'window' / f'window-{key}-{take:02d}.png'
    got = facade_art.cut(path)
    rgb, alpha, box = got[0], got[1], got[2]
    x0, y0, x1, y1 = facade_art.core(alpha, box)
    w, h = x1 - x0, y1 - y0
    i = .115
    a = rgb[int(y0 + h * i):int(y1 - h * (i + .02)), int(x0 + w * i):int(x1 - w * i)].astype(np.float32)
    # what the background bled into the glass
    lin = wall_art._linear(a) * light ** 1.6
    grey = lin.mean(axis=2, keepdims=True)
    lin = grey + (lin - grey) * .8
    # a room is darker towards its ceiling and its floor than at the pane's middle
    return Image.fromarray(wall_art._encode(lin).astype(np.uint8)).resize((512, 512), Image.LANCZOS)


def crop_leaf(cls, spec, size, trim=.035):
    key, take, *grey = spec                                  # grey: how much of its colour a leaf loses
    files = sorted((SOURCE / cls).glob(f'{cls}-{key}-*.png'))
    order = files[take:] + files[:take]
    for path in order:
        got = facade_art.cut(path)
        if not got or got[3] > .03 or got[4] > .1:
            continue
        rgb, alpha, box = got[0], got[1], got[2]
        x0, y0, x1, y1 = facade_art.core(alpha, box)
        w, h = x1 - x0, y1 - y0
        a = rgb[int(y0 + h * trim):int(y1 - h * .015), int(x0 + w * trim * 1.6):int(x1 - w * trim * 1.6)]
        if grey:
            light = a.astype(np.float32).mean(axis=2, keepdims=True)
            a = np.clip(light * grey[1] + (a - light) * (1 - grey[0]), 0, 255).astype(np.uint8)
        lit = wall_art._linear(a)
        top = np.percentile(lit.mean(axis=2), 90)
        if top > .56:                                    # a white leaf under the same ceiling as the frames
            a = wall_art._encode(lit * .56 / top).astype(np.uint8)
        return Image.fromarray(a).resize(size, Image.LANCZOS), path.name
    raise FileNotFoundError(f'{cls}-{key}')


def solar(size):
    img = Image.new('RGB', size, (24, 30, 46))
    d = ImageDraw.Draw(img)
    w, h = size
    for k in range(7):
        d.line([(w * k / 6, 0), (w * k / 6, h)], fill=(70, 78, 96), width=3)
    for k in range(13):
        d.line([(0, h * k / 12), (w, h * k / 12)], fill=(58, 66, 84), width=2)
    for k in range(37):
        d.line([(w * k / 36, 0), (w * k / 36, h)], fill=(36, 44, 62), width=1)
    d.rectangle([0, 0, w - 1, h - 1], outline=(150, 154, 158), width=8)
    return img


def openings(out):
    """The openings sheet: 2048 x 4096, its cells and their roughness."""
    W, H = 2048, 4096
    sheet, rough = Image.new('RGB', (W, H), (60, 64, 68)), Image.new('L', (W, H), 128)
    cells, jobs = {}, []
    for k, (name, spec) in enumerate(GLASS.items()):
        jobs.append((name, (k % 4 * 512, k // 4 * 512, 512, 512), lambda n=name, s=spec: crop_pane(n, s), 18))
    for k, (name, spec) in enumerate(DOORS.items()):
        jobs.append((name, (k % 8 * 256, 2048 + k // 8 * 512, 256, 512), lambda s=spec: crop_leaf('door', s, (256, 512))[0], 120))
    for k, (name, spec) in enumerate(GATES.items()):
        jobs.append((name, (k * 512, 3584, 512, 384), lambda s=spec: crop_leaf('gate', s, (512, 384))[0], 120))
    jobs.append(('solar', (1536, 3584, 256, 384), lambda: solar((256, 384)), 30))
    jobs.append(('ac', (1792, 3584, 256, 176), lambda: crop_leaf('detail', ('ac_unit', 0), (256, 176), trim=.01)[0], 120))
    with ThreadPoolExecutor(6) as pool:
        pictures = list(pool.map(lambda j: j[2](), jobs))
    for (name, (x, y, w, h), _, r), picture in zip(jobs, pictures):
        sheet.paste(picture, (x, y))
        rough.paste(r, (x, y, x + w, y + h))
        g = 3                                                # the rim a mip may blend with its neighbour
        cells[name] = [(x + g) / W, (y + g) / H, (x + w - g) / W, (y + h - g) / H]
    sheet.save(out / 'hk_open.color.png', compress_level=1)
    rough.save(out / 'hk_open_r.data.png', compress_level=1)
    return cells


def trims(out):
    rows = (len(TRIM) + TRIM_COLS - 1) // TRIM_COLS
    H = 1
    while H < rows * TRIM_CELL:
        H *= 2
    W = TRIM_CELL * TRIM_COLS
    sheet = Image.new('RGB', (W, H), (128, 128, 128))
    rough, metal = Image.new('L', (W, H), 128), Image.new('L', (W, H), 0)
    cells = {}
    for k, (name, spec) in enumerate(TRIM.items()):
        x, y = k % TRIM_COLS * TRIM_CELL, k // TRIM_COLS * TRIM_CELL
        img, r, me = trim_cell(name, spec)
        sheet.paste(Image.fromarray(img), (x, y))
        rough.paste(int(r * 255), (x, y, x + TRIM_CELL, y + TRIM_CELL))
        metal.paste(int(me * 255), (x, y, x + TRIM_CELL, y + TRIM_CELL))
        g = 8
        cells[name] = [(x + g) / W, (y + g) / H, (x + TRIM_CELL - g) / W, (y + TRIM_CELL - g) / H]
    sheet.save(out / 'hk_trim.color.png')
    rough.save(out / 'hk_trim_r.data.png')
    metal.save(out / 'hk_trim_m.data.png')
    return cells


def wave_of(image, metres, lo=.14, hi=.42):
    """(metres a wave, metres to its first crest, how strong) of a tiled roof's picture: the
    strongest period of its column means."""
    cols = np.asarray(image.convert('L'), np.float64).mean(axis=0)
    n = len(cols)
    spectrum = np.fft.rfft((cols - cols.mean()) * 1.)
    k0, k1 = max(1, int(metres / hi)), int(metres / lo) + 1
    k = k0 + int(np.argmax(np.abs(spectrum[k0:k1])))
    pitch = metres / k
    phase = (-np.angle(spectrum[k]) / (2 * np.pi)) % 1 * pitch
    return round(pitch, 4), round(float(phase), 4), round(float(np.abs(spectrum[k]) * 2 / n / cols.std()), 2)


# The house's own range of tone: what fast_tone holds the planet's walls and roofs to, with a little
# more colour left in the paints (a house is one spot of colour in a street, not a street)
TONE = {'wall': (.85, .42, .30, .60, .52, False), 'roof': (.92, .56, .18, .60, .30, False), 'trim': (.95, .6, .30, .60, .56, False)}
fast_tone.CLASSES.update({'house_' + k: v for k, v in TONE.items()})


def toned(rgb, cls):
    return fast_tone._class_target([max(1e-4, c) for c in rgb], 'house_' + cls)


def lin(rgb):
    return [float(c) for c in wall_art._linear(np.array(rgb, np.float64))]


# A repeat of the pictures whose boards come out too wide beside a real window (a clapboard shows
# 10-12 cm); the UV of a house is its own, the planet's walls keep theirs.
METRES = {'siding_clapboard': 1.05, 'siding_vinyl': 1.15, 'plank': 1.6, 'boards_vertical': 1.7}


def material(word):
    """What a material word stands for: its texture in the planet, the metres a repeat, its class,
    and `gain`, the linear colour its map is multiplied by to come out in the word's paint."""
    from housekit import styles
    where, name, *paint = word.split(':')
    paint = styles.PAINT[paint[0]] if paint else None
    if where == 'p':
        _, _, _, metres, *_ = paving_art.MATERIALS[name]
        return {'texture': name, 'cls': 'pave', 'metres': metres, 'rough': .9, 'metal': 0, 'gain': [1, 1, 1], 'paint': None}
    cls = {'w': 'wall', 'r': 'roof'}[where]
    spec, row = (wall_art.WALLS if cls == 'wall' else wall_art.ROOFS)[name], wall_art.picks()[cls][name]
    grey = bool(spec['tints'])
    mean = [wall_art.GREY] * 3 if grey else lin(row['mean'])
    if paint is None and grey:
        raise ValueError(f'{word}: the map is stored grey, name a paint')
    want = lin(paint) if paint else mean
    gain = [t / m for t, m in zip(toned(want, cls), mean)]
    rough, metal = wall_art.ROUGH[spec['cls']]
    if cls == 'roof':                               # painted steel is paint: half a mirror turned dark roofs white against the sun
        rough, metal = max(rough, .72), 0
    out = {'texture': wall_art.TEXTURE[cls] + name, 'cls': cls, 'metres': METRES.get(name, row['metres']), 'rough': rough, 'metal': metal, 'gain': gain,
           'paint': list(paint) if paint else None}
    if cls == 'roof':
        out['wave'] = wave_of(Image.open(wall_art.source('roof', name)), row['metres'])
    return out


def kinds(names, out):
    """The words' table, and their pictures for Blender: the game's own maps, a wall's turned back
    upright (wall_art.maps stores it upside down, its v runs up)."""
    names = sorted(names)
    with ThreadPoolExecutor(6) as pool:
        table = dict(zip(names, pool.map(material, names)))

        def picture(word):
            row = table[word]
            files = [out / f"{row['texture']}.{end}.png" for end in ('color', 'normal')]
            if all(f.exists() for f in files):
                return
            if row['cls'] == 'pave':
                colour = Image.open(paving_art.source(row['texture'])).convert('RGB').resize((1024, 1024), Image.LANCZOS)
                bump = paving_art.normal(colour.convert('L'), paving_art.MATERIALS[row['texture']][4])
            else:
                colour, bump = wall_art.maps(row['cls'], word.split(':')[1])
            if row['cls'] == 'wall':
                colour, bump = colour.transpose(Image.FLIP_TOP_BOTTOM), bump.transpose(Image.FLIP_TOP_BOTTOM)
            colour.save(files[0], compress_level=1)
            bump.save(files[1], compress_level=1)
        list(pool.map(picture, {table[n]['texture']: n for n in names}.values()))
    return table


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--out', type=Path, default=OUT)
    args = p.parse_args()
    art = args.out / 'art'
    art.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(HERE.parent))
    from housekit import fronts, shopsheet, styles
    names = styles.kinds() | fronts.kinds()
    with ThreadPoolExecutor(3) as pool:
        a, b, c = pool.submit(openings, art), pool.submit(trims, art), pool.submit(shopsheet.sheet, art, crop_leaf)
        table = kinds(names, art)
        data = {'version': VERSION, 'open': a.result(), 'trim': b.result(), 'shop': c.result(), 'kinds': table}
    (art / 'cells.json').write_text(json.dumps(data, indent=1), encoding='utf8')
    print(f"{art}: {len(data['open'])} openings, {len(data['trim'])} trims, {len(table)} walls and roofs")
    for kind, row in table.items():
        if row['cls'] == 'roof':
            print(' ', kind, row['metres'], row['wave'])


if __name__ == '__main__':
    main()
