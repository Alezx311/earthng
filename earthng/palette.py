"""The colours of the land by place: palette_regions.json and the planet's palette_lib.lua.

    python earthng/palette.py --refs     # palette_regions.json from the measurements in data/refs
    python earthng/palette.py --lua      # palette_lib.lua from palette_regions.json (the default)

The planet's land is toned to one place, the fields round Vytachiv south of Kyiv (fast_tone.py,
turf_art.py LAND, far.lua CLASS, turf.lua TINT). mod/lua/ge/extensions/e2r/palette.lua gives every
place its own colours at run time as gains against that place: palette = what a place looks like
from above, base = what Vytachiv looks like in the same measurement, gain = palette / base, linear,
a channel.

The measurements (research/palette, written to data/refs, not committed; their numbers are kept
here in palette_regions.json, which is):
  * summer.json: Sentinel-2 L2A days of the local summers of 2019-2023 (Element 84's Earth Search
    on AWS; Copernicus data), the clearest and least hazy four, a pixel's median, by ESA WorldCover
    2021 class (CC BY 4.0), toned as s2_colour.albedo: research/palette/s2_summer.py;
  * worldcover.json: the same classes in the WorldCover composite, a year's median
    (research/palette/s2_worldcover.py). Used where no summer day is clear (a tropical island):
    a year there is the summer near enough. Its gain is taken against Vytachiv's year.

Both were toned with s2_colour.SATURATION (1.45: a year's median is flatter than a day); it is
taken back here (UNSATURATE), or a desert's sand came out salmon in game (dev session 5.12, Reno).

A place's palette by key (palette.lua M.KEYS): grass is the open land together (grass, crop,
shrub and bare classes, as a pack's untagged land), meadow, crop, forest and scrub their classes,
sand the bare class. A key's gain is taken to a power (POWER, DERIVED) where the planet's colour of
it is not what was measured: the planet's crop is a ripe field and its dry grass straw, where
Vytachiv's measured farmland is a green July one, and the full gain of green to a desert's tan
turned them orange; soil and rock follow the bare class softly (a quarry's sand is not a garden's
soil); the engine's grass blades and the far view's drawn maps follow the grass softly.
"""
import argparse
import json
import math
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REGIONS = HERE / 'palette_regions.json'
LUA = ROOT / 'mod/lua/ge/extensions/e2r/palette_lib.lua'
CLIMATE = ROOT / 'out/climate/1'
BASE = 'ua-forest-steppe'
VERSION = 1
# measured class -> palette key (a desert's 'wetland' is a salt flat: wetland follows the meadow)
KINDS = {'ground': 'grass', 'meadow': 'meadow', 'farmland': 'crop', 'forest': 'forest', 'scrub': 'scrub',
         'bare': 'sand'}
# a measured key's gain to a power
POWER = {'crop': .5, 'forest': .7, 'scrub': .8}
# derived keys: (from key, power of its gain)
DERIVED = {'lush': ('grass', .7), 'dry': ('grass', .6), 'soil': ('sand', .6), 'rock': ('sand', .6),
           'blades': ('grass', .7), 'farmap': ('grass', .7)}
UNSATURATE = 1 / 1.45   # s2_colour.SATURATION taken back
MISSING_BARE = .5       # the power of the open land's gain for bare ground where none was measured
MIN_SCENES = 2
# biome.lua GROUP (Köppen-Geiger class 1..30 of Beck et al. 2023 -> the planet's climate group)
GROUP = ['rainforest', 'rainforest', 'savanna', 'desert', 'desert', 'steppe', 'steppe',
         'mediterranean', 'mediterranean', 'mediterranean',
         'temperate', 'temperate', 'temperate', 'temperate', 'temperate', 'temperate',
         'temperate', 'temperate', 'boreal', 'boreal', 'temperate', 'temperate', 'boreal', 'boreal',
         'temperate', 'temperate', 'boreal', 'boreal', 'tundra', 'ice']
CODES = ['Af', 'Am', 'Aw', 'BWh', 'BWk', 'BSh', 'BSk', 'Csa', 'Csb', 'Csc', 'Cwa', 'Cwb', 'Cwc', 'Cfa', 'Cfb', 'Cfc',
         'Dsa', 'Dsb', 'Dsc', 'Dsd', 'Dwa', 'Dwb', 'Dwc', 'Dwd', 'Dfa', 'Dfb', 'Dfc', 'Dfd', 'ET', 'EF']


def lin(c):
    c = c / 255
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def enc(c):
    c = max(0., c)
    v = 12.92 * c if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055
    return int(round(min(1., v) * 255))


def times(c, gain):
    return [enc(lin(c[i]) * gain[i]) for i in range(3)]


def unsaturate(c, share=UNSATURATE):
    """A colour's distance from its grey (same luminance, linear) times share."""
    a = [lin(v) for v in c]
    y = .2126 * a[0] + .7152 * a[1] + .0722 * a[2]
    return [enc(y + (v - y) * share) for v in a]


def gain(c, b, power=1.):
    return [(lin(c[i]) / max(lin(b[i]), 1e-4)) ** power for i in range(3)]


# --- the climate grid (earthng/build_climate.py) --------------------------------------------------

_blocks = {}


def _block(col, row):
    key = (col, row)
    if key not in _blocks:
        path = CLIMATE / f'{col}_{row}.bin'
        b = None
        if path.is_file():
            data = path.read_bytes()
            if data[:4] == b'EKG1':
                w, h = struct.unpack_from('<HH', data, 4)
                b = (w, h, data[8:])
        _blocks[key] = b
    return _blocks[key]


def climate_class(lon, lat):
    lon = (lon + 180) % 360 - 180
    col, row = math.floor((lon + 180) / 10), math.floor((lat + 90) / 10)
    b = _block(col, row)
    if not b:
        return 0
    w, h, cells = b
    x = min(w - 1, math.floor((lon + 180 - col * 10) / 10 * w))
    y = min(h - 1, math.floor((lat + 90 - row * 10) / 10 * h))
    return cells[y * w + x]


def climate(lon, lat):
    """The Köppen class at a point; on a shore the commonest round it (biome.lua M.regional)."""
    c = climate_class(lon, lat)
    if c:
        return c
    count = {}
    for r in (.04, .1, .2, .35, .5):
        for k in range(16):
            a = k * math.pi / 8
            v = climate_class(lon + r * math.cos(a) / max(.2, math.cos(math.radians(lat))), lat + r * math.sin(a))
            if v and v not in (29, 30):
                count[v] = count.get(v, 0) + 1
        if count and max(count.values()) >= 6:
            break
    return max(count, key=lambda v: (count[v], -v)) if count else 0


# --- the measurements -> palette_regions.json -----------------------------------------------------

def refs():
    summer = json.loads((ROOT / 'data/refs/summer.json').read_text(encoding='utf8'))
    year = json.loads((ROOT / 'data/refs/worldcover.json').read_text(encoding='utf8'))
    if not CLIMATE.is_dir():
        raise SystemExit(f'no climate grid in {CLIMATE}: python earthng/build_climate.py')
    old = json.loads(REGIONS.read_text(encoding='utf8')) if REGIONS.is_file() else {}
    places = {}
    for rid in sorted(set(summer) | set(year)):
        s, y = summer.get(rid), year.get(rid)
        ref = s or y
        cls = climate(ref['lon'], ref['lat'])
        entry = {'lat': ref['lat'], 'lon': ref['lon'], 'note': ref.get('note', ''), 'class': cls,
                 'code': CODES[cls - 1] if cls else '', 'group': GROUP[cls - 1] if cls else 'sea'}
        if s and len(s.get('scenes', [])) >= MIN_SCENES:
            entry['summer'] = {k: v['srgb'] for k, v in s['kinds'].items() if k in KINDS}
            entry['scenes'] = [sc['id'] for sc in s['scenes']]
            entry['tree'] = s['shares'].get('forest')
        if y:
            entry['year'] = {k: v['srgb'] for k, v in y['kinds'].items() if k in KINDS}
            entry.setdefault('tree', y['shares'].get('forest'))
        places[rid] = entry
    out = {'note': old.get('note') or ('Measured colours of the land by place, sRGB 0-255, toned as s2_colour.albedo. '
                                       'summer: Sentinel-2 L2A summer days 2019-2023 (Earth Search, Copernicus data); '
                                       'year: the ESA WorldCover 2021 composite; classes: ESA WorldCover 2021 (CC BY 4.0). '
                                       'Written by earthng/palette.py --refs.'),
           'base': BASE, 'places': places}
    REGIONS.write_text(json.dumps(out, indent=1, ensure_ascii=False) + '\n', encoding='utf8')
    print(f'{REGIONS.name}: {len(places)} places,', sum('summer' in p for p in places.values()), 'with summer days')


# --- palette_regions.json -> palette_lib.lua ------------------------------------------------------

def measured(colours):
    return {k: unsaturate(v) for k, v in colours.items()}


def palette_of(entry, base):
    """{key: sRGB} of a place, in the base's summer terms."""
    bs = measured(base['summer'])
    if 'summer' in entry:
        src, ref = measured(entry['summer']), bs
    elif 'year' in entry:
        src, ref = measured(entry['year']), measured(base['year'])
    else:
        return None
    if 'ground' not in src or 'ground' not in ref:
        return None
    # a class the place has too little of to measure takes the open land's gain, to its own power
    # (and the bare ground the open land's, to MISSING_BARE)
    def ratio(kind, power):
        if kind in src and kind in ref:
            return gain(src[kind], ref[kind], power)
        return gain(src['ground'], ref['ground'], power * (MISSING_BARE if kind == 'bare' else 1.))
    out = {}
    for kind, key in KINDS.items():
        if kind in bs:
            out[key] = times(bs[kind], ratio(kind, POWER.get(key, 1.)))
    for key, (frm, power) in DERIVED.items():
        kind = next(k for k, v in KINDS.items() if v == frm)
        if kind in bs:
            out[key] = times(bs[kind], ratio(kind, power))
    return out


def base_palette(base):
    bs = measured(base['summer'])
    out = {key: list(bs[kind]) for kind, key in KINDS.items() if kind in bs}
    for key, (frm, _) in DERIVED.items():
        if frm in out:
            out[key] = list(out[frm])
    return out


def lawn():
    import turf_art
    return list(turf_art.LAWN)


def layers():
    import turf_art
    return {turf_art.land_name(name): list(turf_art.LAND[name[len('e2rTurf'):]][1]) for name, _ in turf_art.LAYERS}


def rgb(c):
    return '{' + ', '.join(str(int(v)) for v in c) + '}'


def lua_text(regions):
    base = regions['places'][regions['base']]
    lines = ['-- Generated by earthng/palette.py (--lua) from earthng/palette_regions.json. Do not edit.',
             '-- The land\'s colours by place (palette.lua): sRGB 0-255 by key, in the terms of the base place',
             f"-- ({regions['base']}: what the planet is toned to). Classes: ESA WorldCover 2021 (CC BY 4.0); colours:",
             '-- Copernicus Sentinel-2 (Element 84 Earth Search, ESA WorldCover composite).',
             f'return {{version = {VERSION},',
             '  base = {' + ', '.join(f'{k} = {rgb(v)}' for k, v in sorted(base_palette(base).items())) + '},',
             '  -- the drawn ground\'s layers as the planet has them (earthng/turf_art.py LAND)',
             '  layers = {' + ', '.join(f'{k} = {rgb(v)}' for k, v in sorted(layers().items())) + '},',
             '  -- a town lawn painted green (turf_art.LAWN; palette.lua M.lawnPaint)',
             '  lawn = ' + rgb(lawn()) + ',',
             '  places = {']
    for rid, entry in sorted(regions['places'].items()):
        pal = palette_of(entry, base)
        if not pal or not entry.get('class'):
            continue
        lines.append(f"    {{id = '{rid}', lat = {entry['lat']:g}, lon = {entry['lon']:g}, class = {entry['class']}, "
                     f"group = '{entry['group']}', colours = {{" + ', '.join(f'{k} = {rgb(v)}' for k, v in sorted(pal.items())) + '}},')
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--refs', action='store_true', help='rewrite palette_regions.json from data/refs')
    p.add_argument('--lua', action='store_true', help='rewrite palette_lib.lua (the default)')
    a = p.parse_args()
    if a.refs:
        refs()
    if a.lua or not a.refs:
        regions = json.loads(REGIONS.read_text(encoding='utf8'))
        LUA.write_text(lua_text(regions), encoding='utf8', newline='\n')
        print(f'{LUA.name}: {len(regions["places"])} places')


if __name__ == '__main__':
    import sys
    sys.path.insert(0, str(HERE))
    main()
