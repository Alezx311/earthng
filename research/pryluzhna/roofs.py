"""Roofs of the square from the orthophoto: one shift that puts OSM outlines on their roofs,
the roof's median colour, and a crop of every low building's roof for the vision model.

    python research/pryluzhna/roofs.py out/pryluzhna

Reads buildings.json (OSM, buildings.py), overture.json (overture.py) and ortho/. Writes
roofs.json: one entry per building of the square (OSM ones by their id, Microsoft ML outlines
that no OSM outline covers as 'ms<n>'), with the shift used, the roof's median sRGB and CIELAB,
the share of its pixels in shadow, and the crop file under roofs/ for buildings of up to
three floors. The shift is found on low buildings only: a tower's roof leans away from the
image centre by its height, a house's by under a metre.
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ortho  # noqa: E402

LOW = 3            # floors: a roof the photo shows where its outline is (after the shift)
SHIFT = 40         # pixels (7.6 m) searched each way
DARK = 0.13        # linear luminance under which a pixel is shadow


def levels_of(tags):
    try:
        return float(tags.get('building:levels'))
    except (TypeError, ValueError):
        return None


def area_m2(ring):
    lat0 = ring[0][0]
    kx, ky = 111320 * math.cos(math.radians(lat0)), 110540
    pts = [((lo - ring[0][1]) * kx, (la - lat0) * ky) for la, lo in ring]
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))) / 2


def mask(meta, ring, shape, dx=0.0, dy=0.0, erode=0):
    m = Image.new('L', (shape[1], shape[0]), 0)
    pts = [ortho.pixel(meta, la, lo) for la, lo in ring]
    ImageDraw.Draw(m).polygon([(x + dx, y + dy) for x, y in pts], fill=255)
    a = np.asarray(m) > 0
    for _ in range(erode):
        a = a & np.roll(a, 1, 0) & np.roll(a, -1, 0) & np.roll(a, 1, 1) & np.roll(a, -1, 1)
    return a


def linear(rgb):
    c = rgb / 255.0
    return np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)


def lab(rgb):
    c = linear(np.asarray(rgb, np.float64))
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return [116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])]


def window(img, meta, ring, pad):
    pts = np.array([ortho.pixel(meta, la, lo) for la, lo in ring])
    x0, y0 = np.floor(pts.min(0)).astype(int) - pad
    x1, y1 = np.ceil(pts.max(0)).astype(int) + pad
    x0, y0 = max(x0, 0), max(y0, 0)
    x1, y1 = min(x1, img.shape[1]), min(y1, img.shape[0])
    return x0, y0, x1, y1


def best_shift(img, meta, ring):
    """The shift that makes the roof most even: a roof is one colour, a yard is many"""
    x0, y0, x1, y1 = window(img, meta, ring, SHIFT + 2)
    sub = img[y0:y1, x0:x1].astype(np.float32)
    local = [[la, lo] for la, lo in ring]
    meta_local = dict(meta, x0=meta['x0'] + x0 / ortho.SIZE, y0=meta['y0'] + y0 / ortho.SIZE)
    best, where = None, (0, 0)
    for dy in range(-SHIFT, SHIFT + 1, 2):
        for dx in range(-SHIFT, SHIFT + 1, 2):
            m = mask(meta_local, local, sub.shape, dx, dy, erode=1)
            if m.sum() < 30:
                continue
            spread = sub[m].std(0).mean()
            if best is None or spread < best:
                best, where = spread, (dx, dy)
    return where, best


def main(root):
    root = Path(root)
    meta = json.loads((root / 'ortho' / 'mosaic.json').read_text(encoding='utf-8'))
    img = np.asarray(Image.open(root / 'ortho' / 'mosaic_z19.jpg').convert('RGB'))
    osm = json.loads((root / 'buildings.json').read_text(encoding='utf-8'))
    ms = [b for b in json.loads((root / 'overture.json').read_text(encoding='utf-8'))
          if any(s.get('dataset') == 'Microsoft ML Buildings' for s in b['sources'])]
    lat, lon, km = meta['center'][0], meta['center'][1], 1.0
    dlat, dlon = km / 2 / 111.32, km / 2 / (111.32 * math.cos(math.radians(lat)))

    def inside(ring):
        cy = sum(p[0] for p in ring) / len(ring)
        cx = sum(p[1] for p in ring) / len(ring)
        return abs(cy - lat) <= dlat and abs(cx - lon) <= dlon

    # 1. one shift for the photo: the median of the best shifts of low OSM buildings
    shifts = []
    for b in osm:
        lv = levels_of(b['tags'])
        if (lv is not None and lv <= 2) or (lv is None and area_m2(b['ring']) < 200):
            (dx, dy), spread = best_shift(img, meta, b['ring'])
            shifts.append((dx, dy))
    sx, sy = (float(np.median([s[0] for s in shifts])), float(np.median([s[1] for s in shifts]))) if shifts else (0, 0)
    print(f'shift from {len(shifts)} low buildings: {sx:+.0f}, {sy:+.0f} px '
          f'({sx * meta["m_per_px"]:+.1f}, {sy * meta["m_per_px"]:+.1f} m); spread of the votes '
          f'{np.std([s[0] for s in shifts]):.0f}, {np.std([s[1] for s in shifts]):.0f} px')

    # 2. Microsoft outlines no OSM outline covers (the photo puts both on the same roofs only
    # after the shift, so compare in the OSM frame: a Microsoft outline is drawn from Bing)
    osm_masks = Image.new('L', (img.shape[1], img.shape[0]), 0)
    d = ImageDraw.Draw(osm_masks)
    for b in osm:
        d.polygon([ortho.pixel(meta, la, lo) for la, lo in b['ring']], fill=255)
    osm_a = np.asarray(osm_masks) > 0
    extra = []
    for i, b in enumerate(ms):
        if not inside(b['ring']):
            continue
        m = mask(meta, b['ring'], img.shape)
        # Microsoft outlines sit on the photo's roofs; OSM outlines sit shift pixels off them
        moved = np.roll(np.roll(osm_a, int(round(sx)), 1), int(round(sy)), 0)
        if m.sum() and (moved & m).sum() / m.sum() > 0.2:
            continue
        extra.append({'id': f'ms{i}', 'tags': {'building': 'yes'}, 'ring': b['ring'], 'source': 'Microsoft ML Buildings', 'ms': True})
    print(f'{len(ms)} Microsoft outlines near, {len(extra)} in the square with no OSM outline on them')

    # 3. every building: roof colour and, for low ones, a crop
    (root / 'roofs').mkdir(exist_ok=True)
    out = []
    for b in [x for x in osm if inside(x['ring'])] + extra:
        lv = levels_of(b['tags'])
        low = (lv is not None and lv <= LOW) or (lv is None and area_m2(b['ring']) < 400)
        dx, dy = (0.0, 0.0) if b.get('ms') else (sx, sy)
        m = mask(meta, b['ring'], img.shape, dx, dy, erode=2)
        px = img[m].astype(np.float64)
        e = {'id': b['id'], 'ms': bool(b.get('ms')), 'tags': b['tags'], 'ring': b['ring'], 'area': round(area_m2(b['ring'])),
             'levels': lv, 'low': low, 'shift': [dx, dy], 'pixels': int(m.sum())}
        if len(px) >= 20:
            lum = linear(px) @ np.array([0.2126, 0.7152, 0.0722])
            lit = px[lum >= DARK]
            e['shadow'] = round(float((lum < DARK).mean()), 2)
            use = lit if len(lit) >= 20 else px
            rgb = np.median(use, 0)
            e['rgb'] = [int(v) for v in rgb]
            e['lab'] = [round(float(v), 1) for v in lab(rgb)]
        if low:
            pts = np.array([ortho.pixel(meta, la, lo) for la, lo in b['ring']]) + [dx, dy]
            x0, y0 = np.floor(pts.min(0)).astype(int) - 12
            x1, y1 = np.ceil(pts.max(0)).astype(int) + 12
            crop = Image.fromarray(img[max(y0, 0):y1, max(x0, 0):x1])
            if crop.width >= 16 and crop.height >= 16:
                side = max(crop.size)
                if side < 224:
                    crop = crop.resize((crop.width * 224 // side, crop.height * 224 // side), Image.LANCZOS)
                e['crop'] = f'roofs/{b["id"]}.jpg'
                crop.save(root / e['crop'], quality=92)
        out.append(e)
    (root / 'roofs.json').write_text(json.dumps({'shift_px': [sx, sy], 'm_per_px': meta['m_per_px'], 'buildings': out},
                                                ensure_ascii=False), encoding='utf-8')
    print(f'{len(out)} buildings, {sum(1 for e in out if "crop" in e)} roof crops')


if __name__ == '__main__':
    main(*sys.argv[1:])
