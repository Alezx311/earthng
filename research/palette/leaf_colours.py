"""Mean leaf colour of every species of the built flora pack (data/flora/all): the leaf atlas under
its opacity, times the material's colour factor, in sRGB; and hue, saturation, lightness.

    .venv\\Scripts\\python.exe research\\palette\\leaf_colours.py [--json data/refs/leaves.json]
"""
import argparse
import colorsys
import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / 'data/flora/all'
LEAVES = ('_leaves', '_needles', '_foliage', '_fronds', '_leaf')


def lin(c):
    c = np.asarray(c, float)
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def enc(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= .0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - .055)


def species(folder='trees'):
    out = {}
    for m in sorted((PACK / 'art/shapes/earthng/flora' / folder).glob('*/main.materials.json')):
        sp = m.parent.name
        d = json.loads(m.read_text(encoding='utf8'))
        seen = set()
        for name, v in d.items():
            if not isinstance(v, dict) or not any(w in name for w in LEAVES):
                continue
            st = v['Stages'][0]
            bp = PACK / st.get('baseColorMap', '').lstrip('/')
            op = PACK / st['opacityMap'].lstrip('/') if st.get('opacityMap') else None
            if not bp.is_file() or bp in seen:
                continue
            seen.add(bp)
            a = np.asarray(Image.open(bp).convert('RGB').resize((128, 128)), float) / 255
            if op and op.is_file():
                mask = np.asarray(Image.open(op).convert('L').resize((128, 128))) > 128
            else:
                mask = np.ones(a.shape[:2], bool)
            if mask.sum() < 30:
                continue
            f = st.get('baseColorFactor', [1, 1, 1, 1])
            rgb = enc(lin(a[mask]).mean(axis=0) * lin(np.array(f[:3])))
            h, l, s = colorsys.rgb_to_hls(*rgb)
            out.setdefault(sp, []).append({'material': name, 'srgb': [int(round(x * 255)) for x in rgb],
                                           'hue': round(h * 360), 'sat': round(s, 3), 'light': round(l, 3),
                                           'map': str(bp.relative_to(PACK)).replace('\\', '/')})
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--json', type=Path)
    a = p.parse_args()
    result = {'trees': species('trees'), 'groundcover': species('groundcover')}
    for group, rows in result.items():
        print('==', group)
        for sp, mats in rows.items():
            print(f'{sp:14s} ' + ' | '.join(f"{m['srgb']} h{m['hue']} s{m['sat']:.2f} l{m['light']:.2f}" for m in mats[:2]))
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(result, indent=1), encoding='utf8')


if __name__ == '__main__':
    main()
