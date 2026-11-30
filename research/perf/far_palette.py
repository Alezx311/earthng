"""A far tile's walls in a few materials: families of the planet's materials and vertex colours.

  python research/perf/far_palette.py --planet out/perf/planet-base.zip --out out/perf/farpal

A new shape file costs the game ~1 ms for each of its materials (out/perf probe-matcost, 29.11:
0.88 ms untextured, 1.04 colour + normal, ~1.2 full PBR), and a far tile was ~7 files of ~45
materials, ~38 of them its buildings' walls in the near walls' own materials (research/perf
shape_census.py --far). At a far tile's distance a wall is its mean colour and the size of its
pattern, so the walls of one pattern size (generator.lua facadeScale) go into one material, the
brightest of them, and each mesh carries its own material's mean colour as a vertex colour (cdae.lua
colours; a vertColor material multiplies them in, probe-vcol: the bytes read as sRGB, as
baseColorFactor does).

For each family: base = a copy of the member whose texture is brightest, named e2rf_fv_<family>,
with vertColor on and baseColorFactor the grey that lets every member's colour fit under 1; each
member's vertex colour = its mean linear colour (texture mean x baseColorFactor) over the base's.
Materials that differ only in baseColorFactor (ground, meadow, ...) are a family of their own.

Writes into --out, as the planet's paths (research/perf/patch_planet.py --overlay):
  earthng/planet/materials.json      the planet's materials and the bases
  earthng/planet/far_palette.json    {material: [base, [r, g, b, 1]]} (sRGB 0..1, tileshapes.lua)
  e2r_stream/fast-art/v10/packs.json  each pack's fields for the bases (their member's)
and prints the families.
"""
import argparse
import copy
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))

MATERIALS = 'earthng/planet/materials.json'
PALETTE = 'earthng/planet/far_palette.json'
PACKS = 'e2r_stream/fast-art/v10/packs.json'


def family(name):
    """The family of a far wall material by its pattern (generator.lua facadeScale), or None."""
    k = name[5:] if name.startswith('e2rf_') else name
    if k.startswith('wall_'):
        if k.endswith('_end'):
            return 'end_brk' if k.startswith('wall_brk') else 'end'
        if '_d_' in k:
            return 'd_brk' if k.startswith('wall_brk_d_') else 'd_pls'
        if k.startswith('wall_pnl_'):
            return 'pnl'
        if k.startswith('wall_lgg_'):
            return 'lgg'
        if k.startswith(('wall_brk_', 'wall_brick')):
            return 'brk'
        if k.startswith(('wall_pls_', 'wall_plaster', 'wall_stucco')):
            return 'pls'
        if k.startswith(('wall_off_', 'wall_glass', 'wall_windows')):
            return 'off'
        if k.startswith('wall_shop_'):
            return 'shop'
        if k in ('wall_panel', 'wall_precast'):
            return 'panel6'
        return None
    if k.startswith(('hw_', 'clad_o_')):
        return 'hw'
    if k.startswith('door_'):
        return 'door'
    if k.startswith('plinth'):
        return 'plinth'
    if k in ('clad_metal', 'clad_tin'):
        return 'clad'
    return None


# --coarse: the families by pattern size alone (a far tile's walls in one file of <= 8 materials):
# the 12 m facades (panels, drawn brick and plaster), the 6 m ones, the blank ends, the 3 m pieces;
# the offices' glass bands stay their own (a skyline's towers)
COARSE = {'pnl': 'fs12', 'd_brk': 'fs12', 'd_pls': 'fs12', 'brk': 'fs6', 'pls': 'fs6', 'shop': 'fs6',
          'panel6': 'fs6', 'end': 'end', 'end_brk': 'end', 'door': 'fs3', 'clad': 'fs3', 'plinth': 'fs3'}
COARSE_NAMES = {'e2rf_wall_block': 'fs3'}
# --ground (with --coarse): a far tile in ~5 materials of buildings and a few of ground (out/perf p37-long:
# far files were 941 of a 10-minute drive's 2949, 242 of its 445 shape frames over 33 ms). The blank ends,
# loggias and house walls go with the 3 m pieces; every roof is one family (a far roof is its colour);
# and what is left of the opaque materials goes into a family by its groundType: a far tile's ground
# and roads are met (collision.lua), and the wheels take their ground from the material
GROUND_WALLS = {'end': 'fs3', 'lgg': 'fs3', 'hw': 'fs3'}
ROOF = ('e2rf_roof', 'e2rf_parapet', 'e2rf_gable', 'e2rf_chimney', 'e2rf_kw_zinc')


def lin(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def enc(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(np.maximum(c, 0), 1 / 2.4) - 0.055)


class Textures:
    def __init__(self, planet):
        self.zip = zipfile.ZipFile(planet)
        self.names = set(self.zip.namelist())
        self.cache = {}
        self.game = None

    def image(self, path):
        rel = path.lstrip('/')
        if rel in self.names:
            data = bytearray(self.zip.read(rel))
            # DX10 BC1_UNORM_SRGB (72): Pillow reads it as BC1_UNORM (71); the bytes are the same
            if data[84:88] == b'DX10' and int.from_bytes(data[128:132], 'little') in (72, 99):
                data[128:132] = (71 if int.from_bytes(data[128:132], 'little') == 72 else 98).to_bytes(4, 'little')
            return Image.open(io.BytesIO(bytes(data))).convert('RGB')
        if rel.startswith('assets/'):
            if self.game is None:
                import fast_art  # noqa: E402  (the game's asset zips)
                self.game = fast_art
            return self.game.game_texture(path)
        return None

    def mean(self, path):
        """The mean linear colour of a texture (what its smallest mip shows), or None."""
        if path in self.cache:
            return self.cache[path]
        value = None
        try:
            im = self.image(path)
        except Exception as e:  # noqa: BLE001
            print('  unreadable', path, e)
            im = None
        if im is not None:
            im.thumbnail((256, 256))
            a = np.asarray(im, dtype=np.float64) / 255
            value = lin(a).reshape(-1, 3).mean(axis=0)
        self.cache[path] = value
        return value


def opaque_skip(d):
    """Not for a ground family: see-through (alpha test, translucent, an opacity map: the land's levels,
    cards, decals), a version 1.5 material coloured by diffuseColor, glowing, or glass."""
    st = (d.get('Stages') or [{}])[0] or {}
    if d.get('alphaTest') or d.get('translucent') or st.get('opacityMap'):
        return True
    if any(x and 'diffuseColor' in x for x in d.get('Stages') or []):
        return True
    em = st.get('emissiveFactor')
    if st.get('emissiveMap') or (em and any(float(v) > 0 for v in (em.split() if isinstance(em, str) else em)[:3])):
        return True
    return str(d.get('groundType')) == 'GLASS'


def factor(stage):
    f = stage.get('baseColorFactor') or [1, 1, 1, 1]
    if isinstance(f, str):
        f = [float(x) for x in f.split()]
    return np.asarray(f[:3], dtype=np.float64)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--planet', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--coarse', action='store_true', help='families by pattern size alone (COARSE)')
    p.add_argument('--ground', action='store_true', help='with --coarse: fewer wall families, the roofs, the rest by groundType')
    a = p.parse_args()
    tex = Textures(a.planet)
    mats = json.loads(tex.zip.read(MATERIALS))
    packs = json.loads(tex.zip.read(PACKS))
    # families by pattern, then the rest by everything but their colour
    fams = {}
    for name in sorted(mats):
        f = family(name)
        if a.coarse:
            f = COARSE_NAMES.get(name) or COARSE.get(f, f)
        if a.ground:
            f = GROUND_WALLS.get(f, f)
            if f is None and name.startswith(ROOF) and not opaque_skip(mats[name]):
                f = 'roof'
        if f:
            fams.setdefault(f, []).append(name)
    # (the ground families before the colour sets: a colour set of ground goes into its family)
    if a.ground:
        taken = {n for ms in fams.values() for n in ms}
        by = {}
        for name in sorted(mats):
            if name.startswith('e2rf_') and name not in taken and not opaque_skip(mats[name]) and mats[name].get('groundType'):
                by.setdefault('g_' + str(mats[name]['groundType']).lower(), []).append(name)
        for fam, ms in by.items():
            if len(ms) >= 2:
                fams[fam] = ms
    taken = {n for ms in fams.values() for n in ms}

    def shape_key(d):
        d = copy.deepcopy(d)
        for k in ('name', 'mapTo', 'e2rFallback'):
            d.pop(k, None)
        for st in d.get('Stages') or []:
            st.pop('baseColorFactor', None)
        return json.dumps(d, sort_keys=True)

    same = {}
    for name in sorted(mats):
        if name in taken or not name.startswith('e2rf_'):
            continue
        same.setdefault(shape_key(mats[name]), []).append(name)
    for key, ms in same.items():
        if len(ms) >= 2:
            fams['t_' + ms[0][5:]] = ms

    palette, bases, report = {}, {}, []
    for fam, members in sorted(fams.items()):
        rows = []
        for name in members:
            st = (mats[name].get('Stages') or [{}])[0]
            path = st.get('baseColorMap')
            m = tex.mean(path) if path else np.ones(3)
            if m is None:
                continue
            rows.append((name, m, lin(factor(st)) * m))
        if len(rows) < 2:
            continue
        # the base: the brightest texture (a tint can only darken it); its grey factor lifts it to
        # the brightest member's colour
        rep, rep_mean, _ = max(rows, key=lambda r: float(r[1] @ np.array([.2126, .7152, .0722])))
        need = max(float(np.max(t / np.maximum(rep_mean, 1e-4))) for _, _, t in rows)
        scale = max(need, 1e-3)
        base = 'e2rf_fv_' + fam
        d = copy.deepcopy(mats[rep])
        d['name'] = d['mapTo'] = base
        st = d['Stages'][0]
        f_enc = float(enc(scale))
        st['baseColorFactor'] = [round(f_enc, 3)] * 3 + [1]
        st['vertColor'] = True
        if isinstance(d.get('e2rFallback'), dict):
            fb = d['e2rFallback']
            fb['name'] = fb['mapTo'] = base
            for fst in fb.get('Stages') or []:
                if fst:
                    fst['vertColor'] = True
        bases[base] = d
        for name, m, t in rows:
            vc = enc(np.clip(t / (rep_mean * scale), 0, 1))
            palette[name] = [base, [round(float(x), 4) for x in vc] + [1]]
        report.append((fam, len(rows), rep, f_enc))
        # each pack's fields: the member's, its factor scaled as the base's
        for pack, fields in (packs.get('fields') or {}).items():
            src = fields.get(rep)
            if src is None:
                continue
            g = dict(src)
            bf = g.get('baseColorFactor')
            if isinstance(bf, str):
                v = [float(x) for x in bf.split()]
                g['baseColorFactor'] = ' '.join(f'{x * f_enc:.3f}' for x in v[:3]) + ' 1'
            fields[base] = g
    out = dict(mats)
    out.update(bases)
    for rel, data in ((MATERIALS, out), (PALETTE, palette), (PACKS, packs)):
        dst = a.out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(dst.suffix + '.tmp')
        tmp.write_text(json.dumps(data), encoding='utf8')
        tmp.replace(dst)
    for fam, n, rep, f_enc in report:
        print(f'{fam:24s} {n:4d} members  base {rep:32s} factor {f_enc:.3f}')
    print(f'{len(bases)} bases, {len(palette)} materials mapped')


if __name__ == '__main__':
    main()
