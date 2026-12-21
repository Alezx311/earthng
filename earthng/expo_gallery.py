"""The gallery of the exhibition (proving_expo.py): every picture of the raw asset library, the kept
and the passed over, as small prints on long walls.

    .venv/Scripts/python.exe earthng/expo_gallery.py --index           # after the library grows
    .venv/Scripts/python.exe earthng/expo_gallery.py --build OUT.zip   # earthng_gallery.zip

The library (data/library2d/raw/<class>/*.png, 15 GB) is not in Git; its index is
(expo_gallery.json: the classes, how many pictures each has, and their proportions), so the island's
plan is the same on every machine. The prints lie in the order of the index, a cell each, in 8K
atlases of a zip of their own: the planet and the proving ground's pack stay small, and without the
zip the walls say what is missing (expo.lua S.gallery).
"""
import zlib
import argparse
import itertools
import json
import tempfile
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = Path(__file__).with_name('expo_gallery.json')
FOLDER = 'art/shapes/earthng/gallery'
# a print's cell in an atlas; its picture leaves `rim` texels that repeat its edge, for the mips
SIDE, CELL, RIM = 8192, 168, 2
COLS = SIDE // CELL
CLASSES = {'window': 'Windows', 'window_night': 'Windows at night', 'door': 'Doors', 'balcony': 'Balconies', 'detail': 'Fittings',
           'front': 'Shop fronts', 'shopwindow': 'Shop displays', 'signbody': 'Sign bodies', 'picture': 'Murals and posters',
           'wall': 'Walls', 'roof': 'Roofs', 'fence': 'Fences', 'gate': 'Gates and garage doors', 'street': 'Street surfaces',
           'ground': 'Ground', 'plant': 'Plants', 'scatter': 'Leaves and litter', 'mark': 'Cracks and stains', 'cover': 'Covers and drains'}
GLASS = (70, 62, 54)          # an unglazed pane of a window (BGR)
# paints of the shop fronts drawn in the background's colour: hue (OpenCV), of its saturation, of its value
PAINTS = ((62, .75, .62), (108, .8, .6), (18, .7, .85), (4, .85, .72), (95, .45, .8), (30, .3, .95), (0, .06, .55), (85, .6, .6))
PAPER = 196                         # the grey a cut-out's magenta becomes


def source():
    """The raw library: this checkout's, or the main checkout's beside a worktree."""
    for root in (ROOT, *ROOT.parents):
        folder = root / 'data' / 'library2d' / 'raw'
        if folder.is_dir():
            return folder
    raise SystemExit('no data/library2d/raw here')


def pictures(folder):
    """[(class, file, width by height)] in the gallery's order: by class, by proportion, by name."""
    from PIL import Image
    out = []
    for name in CLASSES:
        group = []
        for path in sorted((folder / name).glob('*.png')):
            with Image.open(path) as im:
                group.append((name, path, round(im.width / im.height, 4)))
        out += sorted(group, key=lambda p: (-p[2], p[1].name))
    return out


def index(listed):
    classes = [[CLASSES[name], len(list(group))] for name, group in itertools.groupby(listed, key=lambda p: p[0])]
    runs = [[len(list(group)), aspect] for (_, aspect), group in itertools.groupby(listed, key=lambda p: (p[0], p[2]))]
    return {'classes': classes, 'runs': runs}


def catalogue():
    """What the game reads (expo.lua M.PRINT, S.gallery)."""
    data = json.loads(INDEX.read_text(encoding='utf8'))
    return {'cell': CELL / SIDE, 'inset': RIM / CELL, 'cols': COLS, 'rows': COLS, 'materials': f'/{FOLDER}/main.materials.json', **data}


def print_of(path):
    """One picture as a cell: the whole picture, whatever its proportions, its magenta as paper."""
    import cv2
    import numpy as np
    side = CELL - 2 * RIM
    bgr = cv2.imread(str(path))
    # (a white border drawn round the picture is not part of it)
    inner = (bgr.min(axis=2) < 236)
    ys, xs = np.where(inner.mean(axis=1) > .5)[0], np.where(inner.mean(axis=0) > .5)[0]
    if len(ys) > bgr.shape[0] * .6 and len(xs) > bgr.shape[1] * .6:
        framed = bgr[ys[0] + 3:ys[-1] - 2, xs[0] + 3:xs[-1] - 2]
        if magenta(framed) is not None:
            bgr = framed
    bgr = cv2.resize(bgr, (side * 2, side * 2), interpolation=cv2.INTER_AREA)
    tone = magenta(bgr)
    if tone:
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
        hue, sat = tone
        like = ((np.abs((hsv[..., 0] - hue + 90) % 180 - 90) < 14) & (hsv[..., 1] > max(60, .4 * sat))
                & (hsv[..., 2] > 60)).astype(np.uint8)
        # only the background joined to the rim: a brown board or a red petal of its hue stays
        kind = Path(path).parent.name
        _, labels = cv2.connectedComponents(like, connectivity=4)
        rim = np.unique(np.concatenate([labels[:12].ravel(), labels[-12:].ravel(), labels[:, :12].ravel(), labels[:, -12:].ravel()]))
        around = np.isin(labels, rim[rim > 0]) & (like > 0)
        if kind == 'front' or kind in ('door', 'gate') and around.mean() > .94:
            # a front's paint has the wall's hue (some doors' too): the wall ends at the first edge, and
            # the paint gets a colour of its own by the picture's name
            mask = np.zeros((like.shape[0] + 2, like.shape[1] + 2), np.uint8)
            soft = cv2.GaussianBlur(bgr, (3, 3), 0)
            for x in (2, like.shape[1] // 2, like.shape[1] - 3):
                for y in (2, like.shape[0] - 3):
                    if not mask[y + 1, x + 1]:
                        cv2.floodFill(soft, mask, (x, y), 0, (3, 3, 3), (3, 3, 3), 4 | cv2.FLOODFILL_MASK_ONLY | (1 << 8))
            around = mask[1:-1, 1:-1] > 0
            around = cv2.morphologyEx(around.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0
            paint = (np.abs((hsv[..., 0] - hue + 90) % 180 - 90) < 16) & (hsv[..., 1] > 24) & ~around
            shade = PAINTS[zlib.crc32(Path(path).stem.encode()) % len(PAINTS)]
            dyed = np.stack([np.full(like.shape, shade[0]), np.clip(hsv[..., 1] * shade[1], 0, 255), hsv[..., 2] * shade[2]], -1)
            bgr = np.where(paint[..., None], cv2.cvtColor(dyed.astype(np.uint8), cv2.COLOR_HSV2BGR), bgr)
        else:
            if kind not in ('plant', 'scatter', 'cover', 'ground') and around.any():
                # what is seen of it through a railing or an unglazed pane: its own tone, not a shade of it
                level = np.median(hsv[..., 2][around])
                shut = (like > 0) & ~around & (hsv[..., 1] > .75 * sat) & (hsv[..., 2] > .62 * level) & (np.abs((hsv[..., 0] - hue + 90) % 180 - 90) < 9)
                shut = cv2.morphologyEx(shut.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8)) > 0
                if shut.mean() > .004:
                    if kind.startswith('window') or kind == 'door':
                        wide = cv2.dilate(shut.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
                        bgr = np.where(wide[..., None], np.array(GLASS, np.uint8), bgr)
                    else:
                        around |= shut
        like = around.astype(np.uint8)
        like = cv2.dilate(like, np.ones((3, 3), np.uint8))          # and its light on the subject's rim
        key = cv2.GaussianBlur(like.astype(np.float32), (3, 3), 0)[..., None]
        bgr = np.clip(bgr * (1 - key) + PAPER * key, 0, 255).astype(np.uint8)
    a = cv2.cvtColor(cv2.resize(bgr, (side, side), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    return np.pad(a, ((RIM, RIM), (RIM, RIM), (0, 0)), mode='edge')


def magenta(bgr):
    """(hue, saturation) of the flat magenta a subject was drawn on, None where the rim is not it."""
    import cv2
    import numpy as np
    band = max(4, min(bgr.shape[:2]) // 50)
    rim = np.concatenate([a.reshape(-1, 3) for a in (bgr[:band], bgr[-band:], bgr[:, :band], bgr[:, -band:])])
    hsv = cv2.cvtColor(rim[None], cv2.COLOR_BGR2HSV)[0].astype(int)
    pink = (hsv[:, 1] > 70) & (hsv[:, 0] >= 135) & (hsv[:, 0] <= 178)
    return (np.median(hsv[pink, 0]), np.median(hsv[pink, 1])) if pink.mean() > .5 else None


def atlas(job):
    """One atlas: its prints' files -> its DDS. (A process of its own.)"""
    import numpy as np
    from PIL import Image
    import fast_dds
    files, out = job
    sheet = np.full((SIDE, SIDE, 3), PAPER, np.uint8)
    for k, path in enumerate(files):
        x, y = k % COLS * CELL, k // COLS * CELL
        sheet[y:y + CELL, x:x + CELL] = print_of(path)
    fast_dds.save(Image.fromarray(sheet), out)
    return out


def material(k):
    name = f'e2rf_gallery_{k}'
    return {'name': name, 'mapTo': name, 'class': 'Material', 'version': 1.5, 'groundType': 'ROCK', 'doubleSided': False,
            'Stages': [{'baseColorMap': f'/{FOLDER}/gallery_{k}.color.dds', 'roughnessFactor': .85}, {}, {}, {}]}


def build(out, workers=4):
    listed = pictures(source())
    if index(listed) != json.loads(INDEX.read_text(encoding='utf8')):
        raise SystemExit('the library is not the one of expo_gallery.json: run --index, then build the proving ground again')
    files = [p[1] for p in listed]
    per = COLS * COLS
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as folder:
        jobs = [(files[a:a + per], str(Path(folder) / f'gallery_{k}.color.dds')) for k, a in enumerate(range(0, len(files), per))]
        with ProcessPoolExecutor(workers) as pool:
            done = list(pool.map(atlas, jobs))
        part = out.with_suffix('.part')
        with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.writestr(f'{FOLDER}/main.materials.json', json.dumps({f'e2rf_gallery_{k}': material(k) for k in range(len(done))}, indent=1))
            for path in done:
                z.write(path, f'{FOLDER}/{Path(path).name}')
        part.replace(out)
    print(f'{out}: {len(files)} pictures, {len(done)} atlases, {out.stat().st_size / 1e6:.0f} MB')


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--index', action='store_true')
    parser.add_argument('--build')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    if args.index:
        data = index(pictures(source()))
        INDEX.write_text(json.dumps(data) + '\n', encoding='utf8')
        print(sum(n for _, n in data['classes']), 'pictures in', len(data['classes']), 'classes,', len(data['runs']), 'runs')
    if args.build:
        build(args.build, args.workers)


if __name__ == '__main__':
    main()
