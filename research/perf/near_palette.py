"""A near tile's colour variants in one material each: the planet's sets of materials that differ only in colour.

  python research/perf/near_palette.py --planet out/perf/planet-base.zip --overlay out/perf/farpal-c --out out/perf/nearpal

A new shape file costs the frame it loads in ~1.1 ms a material (out/perf p36: frame = 20.9 ms +
1.13 a material + 0.14 a thousand triangles), and a town scene tile is ~9 files of ~72 materials.
The planet has 65 sets of materials with the same maps and other colours (house walls hw_* 117,
roofs 38, kit walls kw_* 32, cladding, doors, paints, signs): a member is its set's material with its
own colour as vertex colours (cdae.lua colours; a vertColor material multiplies them in, the bytes
read as sRGB as baseColorFactor is, out/perf probe-vcol). The same texture under the same factor, so
the look is the planet's to a level of the bytes (unlike far_palette.py's families by pattern).

For each set: base = a copy of its first member, named e2rf_tv_<member>, vertColor on, a grey
baseColorFactor = the brightest channel of the members' linear colours; each member's vertex colour =
its linear colour over that grey. Only the look pack the planet's materials are ('real'): another
pack's colours of the members are not kept (a release needs a palette per pack).

Reads materials.json and packs.json from --overlay where they are (far_palette.py's out: its bases
kept) and writes into --out, as the planet's paths (research/perf/patch_planet.py --overlay):
  earthng/planet/materials.json       the materials, the far bases and the near ones
  earthng/planet/near_palette.json    {material: [base, [r, g, b, 1]]} (sRGB 0..1, tileshapes.lua)
  earthng/planet/far_palette.json     --overlay's, with the land's levels
  e2r_stream/fast-art/v10/packs.json  each pack's fields for the bases (their first member's)
"""
import argparse
import copy
import json
import re
import zipfile
from pathlib import Path

import numpy as np

MATERIALS = 'earthng/planet/materials.json'
NEAR = 'earthng/planet/near_palette.json'
FAR = 'earthng/planet/far_palette.json'
PACKS = 'e2r_stream/fast-art/v10/packs.json'


def lin(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def enc(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.maximum(c, 0), 1 / 2.4) - 0.055)


def factor(stage):
    f = stage.get('baseColorFactor') or [1, 1, 1, 1]
    if isinstance(f, str):
        f = [float(x) for x in f.split()]
    return np.asarray(f[:3], dtype=np.float64)


def colour_key(d):
    """A material without its name and colour: equal for the members of a set."""
    d = copy.deepcopy(d)
    for k in ('name', 'mapTo', 'e2rFallback', 'persistentId'):
        d.pop(k, None)
    for st in d.get('Stages') or []:
        if st:
            st.pop('baseColorFactor', None)
    return json.dumps(d, sort_keys=True)


def legacy(d):
    """A version 1.5 material coloured by diffuseColor (pipes, plates, signs, lenses): left as it is."""
    return any(st and 'diffuseColor' in st for st in d.get('Stages') or [])


def read(planet, overlay, rel):
    if overlay and (overlay / rel).exists():
        return json.loads((overlay / rel).read_text(encoding='utf8'))
    with zipfile.ZipFile(planet) as z:
        return json.loads(z.read(rel))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--planet', type=Path, required=True)
    p.add_argument('--overlay', type=Path, help="far_palette.py's out (its materials and packs)")
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    mats = read(a.planet, a.overlay, MATERIALS)
    packs = read(a.planet, a.overlay, PACKS)
    sets = {}
    for name in sorted(mats):
        if name.startswith('e2rf_') and not name.startswith(('e2rf_fv_', 'e2rf_tv_')) and not legacy(mats[name]):
            sets.setdefault(colour_key(mats[name]), []).append(name)
    palette, bases, report = {}, {}, []
    for members in sets.values():
        if len(members) < 2:
            continue
        cols = {n: lin(factor((mats[n].get('Stages') or [{}])[0])) for n in members}
        scale = max(float(np.max(c)) for c in cols.values())
        scale = max(scale, 1e-3)
        rep = members[0]
        base = 'e2rf_tv_' + rep[5:]
        d = copy.deepcopy(mats[rep])
        d['name'] = d['mapTo'] = base
        d.pop('persistentId', None)
        st = d['Stages'][0]
        f_enc = float(enc(scale))
        st['baseColorFactor'] = [round(f_enc, 4)] * 3 + [1]
        st['vertColor'] = True
        if isinstance(d.get('e2rFallback'), dict):
            fb = d['e2rFallback']
            fb['name'] = fb['mapTo'] = base
            for fst in fb.get('Stages') or []:
                if fst:
                    fst['vertColor'] = True
        bases[base] = d
        for n in members:
            vc = enc(np.clip(cols[n] / scale, 0, 1))
            palette[n] = [base, [round(float(x), 4) for x in vc] + [1]]
        report.append((base, len(members), f_enc))
        for pack, fields in (packs.get('fields') or {}).items():
            src = fields.get(rep)
            if src is None:
                continue
            g = dict(src)
            bf = g.get('baseColorFactor')
            if isinstance(bf, str):
                # (the pack's own colour of the first member: the grey over it, as the planet's)
                v = lin([float(x) for x in bf.split()[:3]])
                g['baseColorFactor'] = ' '.join(f'{float(x):.4f}' for x in enc(np.full(3, scale) * v / np.maximum(cols[rep], 1e-4))) + ' 1'
            fields[base] = g
    # the land's levels (generator.lua cut_<land><level>, fade_<land><level>): one blend mask under six
    # alphaRef. A vertex alpha does not reach the alpha test (out/perf probe-p38view valpha: the rows
    # with it all cut as the base), so near tiles keep the six; a far tile's land, seen from 500 m on,
    # takes two of them (1-3 -> 2, 4-6 -> 5): its material plain, white vertex colours (no vertColor)
    far = read(a.planet, a.overlay, FAR) if a.overlay and (a.overlay / FAR).exists() else {}
    levels = 0
    for name in sorted(mats):
        m = re.match(r'^e2rf_(cut|fade)_([a-z]+)(\d)$', name)
        if m:
            k = int(m.group(3))
            to = f'e2rf_{m.group(1)}_{m.group(2)}{2 if k <= 3 else 5}'
            if to in mats and to != name:
                far[name] = [to, [1, 1, 1, 1]]
                levels += 1
    report.append(('far land levels', levels, 0))
    out = dict(mats)
    out.update(bases)
    writes = [(MATERIALS, out), (NEAR, palette), (PACKS, packs)]
    if far:
        writes.append((FAR, far))
    for rel, data in writes:
        dst = a.out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(dst.suffix + '.tmp')
        tmp.write_text(json.dumps(data), encoding='utf8')
        tmp.replace(dst)
    for base, n, f_enc in sorted(report, key=lambda r: -r[1]):
        print(f'{base:40s} {n:3d} members  factor {f_enc:.3f}')
    print(f'{len(bases)} bases, {len(palette)} materials mapped')


if __name__ == '__main__':
    main()
