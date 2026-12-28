"""Cooks the feet and balconies of blocks of flats (fronts.py) for the planet, as cook.py does the houses.

  python earthng/housekit/cook_fronts.py [--out out/housekit]

Writes into <data>/frontkit/<VERSION> (not in git; build_mod.py takes it into the planet as
levels/e2r_world/art/fronts) and the catalogue the generator picks from: e2r/frontkit_lib.lua.
The sheets of joinery and glass are the houses' own (data/housekit), made again here: they hold
the cells of both.
"""
import argparse
import json
import shutil
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import cdae  # noqa: E402
import fast_dds  # noqa: E402
from housekit import cook  # noqa: E402

DATA = cook.ROOT / 'data' / 'frontkit'
LIB = cook.LIB.with_name('frontkit_lib.lua')
VERSION = '1'                         # change whenever a cooked file changes
FOLDER = 'art/fronts'
PREFIX = 'e2r_hf_'
# Pixels a level is drawn down to, by group: a front is a ball of some 3 m, so the first level
# reaches about 30 m, the second 110 m; the last goes where the piece is a few pixels.
SIZES = {'shop': (95., 26., 3.), 'ent': (95., 26., 3.), 'annex': (95., 26., 3.), 'bal': (60., 20., 2.), 'terrace': (110., 34., 7.), 'foot': (80., 26., 7.)}


def one(job):
    path, out, group = job
    data = np.load(path)
    words = [str(w) for w in data['words']]
    upright = [i for i, w in enumerate(words) if w.startswith('w:')]
    keep = cook.PREFIX
    cook.PREFIX = PREFIX
    levels = [cook.level(data, k, words, upright, np.ones(len(words))) for k in range(3) if len(data[f'm{k}'])]
    cook.PREFIX = keep
    sizes = list(SIZES[group])
    if len(levels) < 3:                              # (a cooler has no third level: it goes with the second)
        sizes[1] = 8.
    size = len(cdae.write(out / f'{path.stem}.cdae', [levels[0]], sizes[0], lower=[(s, [v]) for s, v in zip(sizes[1:], levels[1:])]))
    p = data['p0']
    return path.stem, {'words': words, 'bytes': size, 'anchors': json.loads(str(data['anchors'])), 'triangles': [len(data[f'm{k}']) for k in range(3)],
                       'box': [round(float(v), 2) for v in (*p.min(0), *p.max(0))]}


def row(name, c, spec):
    """What the generator knows of a piece: x along the wall, its outside at -y."""
    b = c['box']
    out = {'n': name, 'w': round(spec['w'], 2), 'x0': b[0], 'x1': b[3], 'o': round(-b[1], 2), 'h': b[5]}
    for a in c['anchors']:
        if a['kind'] in ('sign', 'no'):
            out[a['kind']] = [round(v, 3) for v in (a['x0'], a['x1'], a['z0'], a['z1'], a['out'])] + [a.get('ink', 'light')]
        elif a['kind'] == 'door':
            out['door'] = [round(a['x'], 2), round(a['z0'], 2)]
        elif a['kind'] == 'col':
            out.setdefault('c', []).append([round(v, 2) for v in a['box']])
    return out


def lua(table):
    def word(v):
        if isinstance(v, bool):
            return 'true' if v else 'false'
        if isinstance(v, str):
            return "'" + v + "'"
        if isinstance(v, list):
            return '{' + ', '.join(word(x) for x in v) + '}'
        if isinstance(v, dict):
            return '{' + ', '.join(f'{k} = {word(x)}' for k, x in v.items()) + '}'
        return f'{v:g}'
    out = ['-- Made by earthng/housekit/cook_fronts.py: do not edit. The feet and the balconies of blocks of flats.',
           '-- n file, w metres along the wall, x0..x1 all it takes of it, o how far out it reaches, h height,',
           '-- sign / no the face for a name / the entrance\'s number: x0, x1, z0, z1, how far out, ink;',
           '-- door its middle and its floor\'s height, c the boxes a car meets: x0, y0, x1, y1, z, s styles of kit.lua,',
           '-- p how many streets of a hundred-and-some have the trade without the map saying so (blockkit.lua)',
           f"return {{version = '{VERSION}', dir = '/levels/e2r_world/{FOLDER}/',"]
    for group, regions in table.items():
        out.append(f'  {group} = {{')
        for region, rows in regions.items():
            out.append(f'    {region} = {{')
            out += ['      ' + word(r) + ',' for r in rows]
            out.append('    },')
        out.append('  },')
    return '\n'.join(out + ['}', ''])


def main():
    from housekit import fronts
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--out', type=Path, default=cook.OUT)
    args = p.parse_args()
    target = DATA / VERSION
    if target.exists():
        shutil.rmtree(target)                        # (this module's own output)
    target.mkdir(parents=True)
    cells = json.loads((args.out / 'art' / 'cells.json').read_text(encoding='utf8'))
    rows = {r[0]: r for r in fronts.models()}
    files = [f for f in sorted((args.out / 'mesh_fronts').glob('*.npz')) if f.stem in rows]
    missing = sorted(set(rows) - {f.stem for f in files})
    if missing:
        print(f'{len(missing)} pieces are not exported: {" ".join(missing[:8])}')
    with ProcessPoolExecutor(6) as pool:
        cooked = dict(pool.map(one, [(f, target, rows[f.stem][2]) for f in files], chunksize=8))
    houses = cook.DATA / cook.VERSION
    houses.mkdir(parents=True, exist_ok=True)
    for sheet, folder in [('hk_shop.color', target), ('hk_shop_r.data', target)] + [(s, houses) for s in ('hk_open.color', 'hk_open_r.data', 'hk_trim.color', 'hk_trim_r.data', 'hk_trim_m.data')]:
        fast_dds.save(Image.open(args.out / 'art' / f'{sheet}.png'), folder / f'{sheet}.dds')
    mats = {}
    for word in sorted({w for c in cooked.values() for w in c['words']}):
        name = PREFIX + word.replace(':', '_')
        if word == 'shop':
            root = f'/levels/e2r_world/{FOLDER}/'
            stage = {'vertColor': True, 'baseColorMap': root + 'hk_shop.color.dds', 'roughnessMap': root + 'hk_shop_r.data.dds', 'roughnessFactor': 1, 'metallicFactor': 0}
            mats[name] = {'name': name, 'mapTo': name, 'class': 'Material', 'version': 1.5, 'Stages': [stage, {}, {}, {}], 'groundType': 'CONCRETE', 'annotation': 'BUILDINGS'}
        else:
            (mat,) = cook.materials([word], cells).values()
            mats[name] = dict(mat, name=name, mapTo=name)
    (target / 'fronts.materials.json').write_text(json.dumps(mats, indent=1), encoding='utf8')
    table = {}
    for name, (_, region, group, what, plan, spec) in rows.items():
        if name not in cooked:
            continue
        r = row(name, cooked[name], spec)
        if group == 'ent':
            styles = what.split()
            r['s'] = {k: True for k in styles if k != 'flat'}
            if 'flat' in styles:
                r['flat'] = True
        elif group in ('shop', 'annex'):
            r['t'], r['p'] = what, fronts.TRADES.get(what, 0)
        elif group in ('foot', 'bal'):
            r['t'] = what
            if group == 'bal':
                r['d'] = spec.get('d', 1.1)
        elif group == 'terrace':
            r['from'] = spec.get('from', .75)
        table.setdefault(group, {}).setdefault(region, []).append(r)
    LIB.write_text(lua(table), encoding='utf8', newline='\n')
    total = sum(f.stat().st_size for f in target.iterdir())
    tri = sorted(c['triangles'][0] for c in cooked.values())
    print(f'{target}: {len(cooked)} pieces, {len(mats)} materials, {total / 1e6:.0f} MB; triangles near {tri[0]}..{tri[len(tri) // 2]}..{tri[-1]}')


def level_files(level_name):
    """The pieces for the planet's ZIP: {path: bytes}, {} when nothing is cooked."""
    folder = DATA / VERSION
    if not (folder / 'fronts.materials.json').is_file():
        return {}
    return {f'levels/{level_name}/{FOLDER}/{f.name}': f.read_bytes() for f in sorted(folder.iterdir()) if f.is_file()}


if __name__ == '__main__':
    main()
