"""earthng/leaf_colours.json's species colours from the crown colours measured in photos.

    .venv\\Scripts\\python.exe research\\palette\\leaf_from_refs.py [--refs data/refs/species/species.json] [--dry]

species_refs.py measured each species' summer crown in Commons photos (data/refs/species, not
committed). Of what it measured, only lightness and saturation tell species apart: the spread of
hue between ordinary broadleaves is the spread between photos of one species (its report, 5.12).
So a species keeps the hue the table has from forestry and botany, and takes from the photos
its lightness (as the difference from the species' mean, L points of HSL) and its saturation (as
the ratio to the species' mean), laid on the table's own means: a wood as a whole stays as light
as it was against the atlas. The crown column (the rows above the horizon, a looser mask) is
used: the strict one dropped dark and grey needles and sampled the lawn under conifers.

A species with fewer than MIN_PHOTOS photos, or none, keeps its colour; a young or a variant one
(oak_young, pine_young...) moves with its parent; sage (a sagebrush) follows sagebrush's photos.
Only what stands out of the photos' noise is taken (the report: the middle half of one
species' photos spans 9 L points, the species' medians differ by 3.3; the clear signals are the
extremes): a lightness more than L_BAND from the mean, a saturation more than S_BAND times or
less than 1 / S_BAND of it, in both of species_refs' masks (the strict and the crown one: where
they disagree, as for beech and chestnut, the photos' light or the lawn decided it), and only
toward where the photos point (a species the table has greyer than they ask stays). Otherwise the table's value stays, and with it the small differences
it has between the ordinary broadleaves (a wood of them is not one colour: the user, 5.12).
The dark conifers (KEEP_LIGHT) keep their lightness and take only the saturation: their photos
put spruce and fir lighter than oak, where a spruce or fir wood is darker than a broadleaved one
from above (its albedo); the strict mask dropped their dark needles, and their photos have beech
in them. Pine's photos agree with that (the darkest crown) and are taken.
"""
import argparse
import colorsys
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TABLE = ROOT / 'earthng' / 'leaf_colours.json'
REFS = ROOT / 'data' / 'refs' / 'species' / 'species.json'
MIN_PHOTOS = 6
ALIAS = {'sage': 'sagebrush'}
L_BAND, S_BAND = .04, 1.3
KEEP_LIGHT = {'spruce', 'fir', 'larch', 'juniper', 'thuja', 'cypress'}
PARENT = {'oak_young': 'oak', 'birch_young': 'birch', 'pine_young': 'pine', 'spruce_young': 'spruce'}


def hls(c):
    return colorsys.rgb_to_hls(*(v / 255 for v in c))


def rgb(h, l, s):
    return [int(round(min(1., max(0., v)) * 255)) for v in colorsys.hls_to_rgb(h, l, s)]


def measured(refs, column='crown_norm_rgb'):
    out = {}
    for name, entry in refs['species'].items():
        s = entry.get('summary') or {}
        if s.get('photos', 0) >= MIN_PHOTOS and s.get(column):
            out[name] = hls(s[column])
    return out


def signs(meas, keys):
    """{species: (lightness sign, saturation sign)} against the species' mean, 0 inside the band."""
    ml = sum(meas[ALIAS.get(k, k)][1] for k in keys) / len(keys)
    ms = sum(meas[ALIAS.get(k, k)][2] for k in keys) / len(keys)
    out = {}
    for k in keys:
        _, l, s = meas[ALIAS.get(k, k)]
        out[k] = ((l - ml > L_BAND) - (ml - l > L_BAND), (s / ms > S_BAND) - (s / ms < 1 / S_BAND))
    return out


def colours(table, refs):
    # (from the described colours: a species the photos moved keeps its own in 'described', so a
    # second run gives the same table)
    old = {**table['species'], **table.get('described', {})}
    meas, strict = measured(refs), measured(refs, 'norm_rgb')
    keys = [k for k in old if ALIAS.get(k, k) in meas and ALIAS.get(k, k) in strict]
    crown, other = signs(meas, keys), signs(strict, keys)
    # the means over the species both have: the photos' and the table's
    ml = sum(meas[ALIAS.get(k, k)][1] for k in keys) / len(keys)
    ms = sum(meas[ALIAS.get(k, k)][2] for k in keys) / len(keys)
    tl = sum(hls(old[k])[1] for k in keys) / len(keys)
    ts = sum(hls(old[k])[2] for k in keys) / len(keys)
    new = dict(old)
    for k in keys:
        h, l0, s0 = hls(old[k])
        _, l, s = meas[ALIAS.get(k, k)]
        dl, ds = (a if a == b else 0 for a, b in zip(crown[k], other[k]))
        light, sat = l0, s0
        if dl and k not in KEEP_LIGHT:
            light = (max if dl > 0 else min)(l0, tl + (l - ml))
        if ds:
            sat = (max if ds > 0 else min)(s0, ts * s / ms)
        new[k] = rgb(h, light, sat)
    for k, parent in PARENT.items():
        if k in old and parent in keys:
            h0, l0, s0 = hls(old[parent])
            h1, l1, s1 = hls(old[k])
            _, l, s = hls(new[parent])
            new[k] = rgb(h1, l + (l1 - l0), s * s1 / max(s0, 1e-6))
    described = {k: old[k] for k in new if new[k] != old[k]}
    return new, keys, described


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--refs', type=Path, default=REFS)
    p.add_argument('--dry', action='store_true', help='print, do not write')
    a = p.parse_args()
    table = json.loads(TABLE.read_text(encoding='utf8'))
    refs = json.loads(a.refs.read_text(encoding='utf8'))
    new, keys, described = colours(table, refs)
    for k, c in new.items():
        if c != table['species'][k]:
            print(f'{k:14s} {table["species"][k]} -> {c}')
    print(f'{len(keys)} species from photos')
    if not a.dry:
        table['species'] = new
        table['described'] = described
        text = json.dumps(table, indent=1, ensure_ascii=False)
        # (a species a line, as the table is kept)
        text = re.sub(r'\[\s*(\d+),\s*(\d+),\s*(\d+)\s*\]', r'[\1, \2, \3]', text)
        TABLE.write_text(text + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
