"""A place's palette from the vision model's reading of its street photos.

    python research/pryluzhna/palette.py out/pryluzhna out/ai-tile-20261218/photos

Reads photos-vlm.json (vlm_photos.py). For every facade the model boxed, the wall colour is
measured in the photo (median CIELAB of the box's middle, sky and deep shadow left out), and
the nearest wall of the generator's library in the same family is picked (fast_photo
PHOTO_WALLS: the tint of a panel photo, the paint of a drawn facade). A facade whose nearest
wall is far (dE > GAP) is a gap: a new wall of that family in the measured colour is proposed
(new_walls.json, for fast_photo's EARTHNG_EXTRA_WALLS) and goes into the palette under its own
name with --create. Writes palette.json ({'palette': words per family, 'picks': [...]}) and
palette_sheet.jpg (photo crop | measured colour | picked wall's colour).
"""
import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'earthng'))
import fast_photo  # noqa: E402

GAP = 14.0
FAMILY = {'concrete_panels': 'panel', 'panels_with_loggias': 'loggia', 'brick': 'brick', 'silicate_brick': 'brick',
          'render': 'plaster', 'tiles': 'plaster'}
PREFIX = {'panel': ('pnl_',), 'loggia': ('lgg_',), 'brick': ('brk_',), 'plaster': ('pls_',)}
FENCE = {'green_wire_mesh': 'fence_mesh', 'chain_link_grey': 'fence_mesh', 'metal_bars': 'fence_mesh',
         'decorative_metal': 'fence_mesh', 'concrete_slabs': 'fence_wall', 'corrugated_sheet': 'fence_prof_grey',
         'brick_pillars': 'fence_brick', 'wood_planks': 'fence_boards'}


def lab(rgb01):
    c = np.asarray(rgb01, np.float64)
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
    xyz = c @ m.T / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


LIGHT = {'white': 90, 'light_grey': 80, 'cream': 85, 'beige': 80, 'grey': 72, 'peach': 78, 'pink': 76, 'yellow': 80,
         'light_blue': 80, 'dark_grey': 55, 'brown': 45, 'red': 50, 'orange': 65, 'green': 65, 'blue': 55, 'black': 25}


def distance(a, b, said=None):
    """A photo is exposed as it is: its hue and chroma are scaled to the wall's lightness (chroma
    falls with light), and the lightness is the model's word for the wall, not the pixels'"""
    # a grey in the photo has a cast of the light, not of the wall: under 4.5 of chroma it is grey
    neutral = math.hypot(a[1], a[2]) < 4.5
    k = 0 if neutral else min(1.6, b[0] / max(a[0], 20))
    da, db = a[1] * k - b[1], a[2] * k - b[2]
    dl = (LIGHT.get(said, b[0]) - b[0]) * .6
    return math.sqrt(dl * dl + da * da + db * db)


# walls that belong in a post-Soviet city (the postsoviet block's lists in generator.lua BLD.spec
# and the plain tints): a colour match does not put Mediterranean shutters on a Kyiv kindergarten
REGION = {'pnl_grey', 'pnl_beige', 'pnl_pink', 'pnl_blue', 'pnl_white', 'lgg_cream', 'lgg_grey', 'lgg_pink',
          'brk_d_sil', 'brk_d_red', 'brk_d_old', 'brk_red', 'brk_white', 'brk_d_new',
          'pls_d_dash', 'pls_d_stalin', 'pls_d_stalin_red', 'pls_d_aged', 'pls_d_flake', 'pls_d_new',
          'pls_yellow', 'pls_cream', 'pls_peach', 'pls_green', 'pls_blue', 'pls_grey'}


def library(family):
    out = {}
    for name, (fam, colour, _m) in fast_photo.PHOTO_WALLS.items():
        if name.endswith('_end') or fam in ('end_panel', 'end_brick', 'end_facade', 'patched') or name not in REGION:
            continue
        if name.startswith(PREFIX[family]) and fam in ('panel', 'loggia', 'brick', 'plaster', 'facade'):
            out[name] = lab(colour)
    return out


def measure(img, box):
    w, h = img.size
    x0, y0, x1, y1 = [max(0, min(1000, v)) for v in box]
    if x1 - x0 < 30 or y1 - y0 < 30:
        return None, None
    # the middle of the box: its edges are sky, trees and the next building
    mx, my = (x1 - x0) * .2, (y1 - y0) * .2
    px = (int((x0 + mx) * w / 1000), int((y0 + my) * h / 1000), int((x1 - mx) * w / 1000), int((y1 - my) * h / 1000))
    crop = img.crop(px)
    a = np.asarray(crop.convert('RGB'), np.float64).reshape(-1, 3) / 255
    L = lab(a)
    keep = (L[:, 0] > 25) & ~((L[:, 2] < -12) & (L[:, 0] > 55)) & ~((L[:, 1] < -6) & (L[:, 2] > 8))   # shadow, sky, leaves
    if keep.sum() < 50:
        return None, crop
    return np.median(L[keep], 0), crop


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root', type=Path)
    ap.add_argument('photos', type=Path)
    ap.add_argument('--create', action='store_true', help='gaps get a new wall of their own in the palette')
    a = ap.parse_args()
    vlm = json.loads((a.root / 'photos-vlm.json').read_text(encoding='utf-8'))
    picks, counts, fences, trees, ground, new_walls = [], {}, Counter(), Counter(), Counter(), {}
    tiles = []
    for key, row in sorted(vlm.items()):
        ans = row.get('a') or {}
        img = Image.open(a.photos / f'{key}.jpg')
        for f in ans.get('fences', []):
            fences[FENCE.get(f, 'fence_mesh')] += 1
        trees.update(ans.get('trees', []))
        ground.update(ans.get('ground', []))
        seen = set()
        for b in ans.get('buildings', []):
            # the model repeats a building with the same box now and then: once a photo
            if tuple(b.get('box') or ()) in seen:
                continue
            seen.add(tuple(b.get('box') or ()))
            family = FAMILY.get(b.get('wall'))
            if not family or b.get('kind') in ('garage', 'kiosk_or_booth', 'industrial', 'church'):
                continue
            measured, crop = measure(img, b.get('box') or [0, 0, 0, 0])
            if measured is None:
                continue
            tall = b.get('kind') == 'apartment_tower' or (b.get('floors') or 0) >= 14
            slot = 'new' if family == 'plaster' and tall else family
            lib = library(family)
            name, d = min(((n, distance(measured, c, b.get('wall_colour'))) for n, c in lib.items()), key=lambda t: t[1])
            pick = {'photo': key, 'family': family, 'slot': slot, 'said': b.get('wall_colour'), 'accent': b.get('accent_colour'),
                    'lab': [round(float(v), 1) for v in measured], 'wall': name, 'dE': round(d, 1)}
            if d > GAP:
                # a gap: this family's base art in the measured colour (fast_photo tints it)
                Lw = LIGHT.get(b.get('wall_colour'), 75)
                k = Lw / max(measured[0], 20)
                rgb = tuple(round(float(v), 3) for v in lab_to_rgb((Lw, measured[1] * k, measured[2] * k)))
                base = {'panel': 'pnl', 'loggia': 'lgg', 'brick': 'brk', 'plaster': 'pls'}[family]
                fam = 'brick' if family == 'brick' else fast_photo.PHOTO_WALLS[name][0]
                new = f'{base}_k_{"".join(f"{round(v * 255):02x}" for v in rgb)}'
                new_walls[new] = [fam, list(rgb), fast_photo.PHOTO_WALLS[name][2]]
                pick['new'] = new
                if a.create:
                    name = new
            pick['use'] = name
            picks.append(pick)
            counts.setdefault(slot, Counter())[name] += 1
            tiles.append((crop, measured, name))
    palette = {slot: ' '.join(f'{n} {min(99, c)}' for n, c in c_.most_common()) for slot, c_ in counts.items()}
    share = Counter(p['slot'] for p in picks)
    if share:
        palette['share'] = ' '.join(f'{n} {min(99, c)}' for n, c in share.most_common())
    if fences:
        palette['fences'] = ' '.join(f'{n} {min(99, c)}' for n, c in fences.most_common())
    out = {'palette': palette, 'picks': picks, 'trees': dict(trees), 'ground': dict(ground), 'new_walls': new_walls}
    (a.root / 'palette.json').write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding='utf-8')
    (a.root / 'new_walls.json').write_text(json.dumps(new_walls, indent=1), encoding='utf-8')
    sheet(tiles, a.root / 'palette_sheet.jpg')
    print(json.dumps({'palette': palette, 'gaps': len(new_walls), 'facades': len(picks),
                      'median_dE': float(np.median([p['dE'] for p in picks])) if picks else None,
                      'trees': dict(trees), 'ground': dict(ground)}, ensure_ascii=False, indent=1))


def lab_to_rgb(L3):
    L, a, b = L3
    fy = (L + 16) / 116
    fx, fz = fy + a / 500, fy - b / 200
    f = np.array([fx, fy, fz])
    xyz = np.where(f ** 3 > 0.008856, f ** 3, (f - 16 / 116) / 7.787) * np.array([0.9505, 1.0, 1.089])
    m = np.array([[3.2406, -1.5372, -0.4986], [-0.9689, 1.8758, 0.0415], [0.0557, -0.2040, 1.0570]])
    c = np.clip(m @ xyz, 0, 1)
    return np.where(c > 0.0031308, 1.055 * c ** (1 / 2.4) - 0.055, 12.92 * c)


def sheet(tiles, path):
    W, H = 3 * 160, 160
    im = Image.new('RGB', (W * 2, H * max(1, (len(tiles) + 1) // 2)), 'white')
    d = ImageDraw.Draw(im)
    for i, (crop, measured, name) in enumerate(tiles):
        x, y = (i % 2) * W, (i // 2) * H
        if crop is not None:
            c = crop.copy()
            c.thumbnail((156, 156))
            im.paste(c, (x, y))
        d.rectangle([x + 160, y, x + 316, y + 120], fill=tuple(int(v * 255) for v in lab_to_rgb(measured)))
        colour = fast_photo.PHOTO_WALLS[name][1] if name in fast_photo.PHOTO_WALLS else lab_to_rgb(measured)
        d.rectangle([x + 320, y, x + 476, y + 120], fill=tuple(int(v * 255) for v in colour))
        d.text((x + 162, y + 124), 'measured', fill='black')
        d.text((x + 322, y + 124), name, fill='black')
    im.save(path, quality=88)


if __name__ == '__main__':
    main()
