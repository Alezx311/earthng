"""How rough the ground of the stock levels is, by wavelength, material, slope and distance to a road.

For every extracted level (beamng_extractor.py) the heightmap is split into octave bands
(2 .. 256 m) and each band's amplitude is gathered by class:

    group   what the designer painted there (grass, forest, dirt, rocky, rock, sand, mud, asphalt)
    slope   of the ground with everything under 64 m smoothed away (deg)
    zone    road (on a drivable road), verge (to 6 m off its edge), near (to 20 m), open

The result is knowledge, not the levels' data: terrainlab/knowledge/beamng_bands.json holds
amplitudes in centimetres and sample counts only.

    python terrainlab/tools/terrain_analyzer.py                 every extracted level
    python terrainlab/tools/terrain_analyzer.py italy --table   and print the open-land table
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab import core  # noqa: E402

KNOWLEDGE = Path(__file__).resolve().parents[1] / 'knowledge'
GROUPS = ('grass', 'forest', 'dirt', 'rocky', 'rock', 'sand', 'mud', 'asphalt', 'other')
SLOPES = (0, 3, 8, 15, 25, 40)          # class k: SLOPES[k] <= slope < SLOPES[k + 1]
ZONES = ('road', 'verge', 'near', 'open')
VERGE, NEAR, BORDER = 6, 20, 96         # m off a road's edge; m of the map's rim left out
# levels that are a landscape (a test grid or an arena says nothing about ground)
NATURAL = ('italy', 'Utah', 'east_coast_usa', 'west_coast_usa', 'johnson_valley', 'jungle_rock_island',
           'small_island', 'Industrial', 'hirochi_raceway', 'automation_test_track', 'Cliff')


def group_of(material: dict) -> str:
    name = (material.get('name') or '').lower()
    model = (material.get('groundmodelName') or '').lower()
    both = name + ' ' + model
    if 'asphalt' in both or 'concrete' in both or 'cement' in both:
        return 'asphalt'
    if 'forest' in name:
        return 'forest'
    if 'mud' in both:
        return 'mud'
    if 'sand' in both:
        return 'sand'
    if 'rocky' in both or 'gravel' in both or 'rocks' in both:
        return 'rocky'
    if 'rock' in both or 'marble' in both or 'cliff' in both:
        return 'rock'
    if 'grass' in name:
        return 'grass'
    if 'dirt' in both:
        return 'dirt'
    if 'grass' in model:
        return 'grass'
    return 'other'


def drivable(road: dict) -> bool:
    d = road.get('drivability')
    nodes = road.get('nodes') or []
    return bool(d and d > 0 and len(nodes) >= 2 and len(nodes[0]) > 3 and nodes[0][3] >= 2.5)


def road_zones(meta: dict, shape) -> np.ndarray:
    """uint8 [n, n]: index into ZONES of every sample."""
    from PIL import Image, ImageDraw
    sq, (ox, oy, _) = meta['square'], meta['origin']
    zone = np.full(shape, ZONES.index('open'), np.uint8)
    for name, extra in (('near', NEAR), ('verge', VERGE), ('road', 0)):
        image = Image.new('L', (shape[1], shape[0]), 0)
        draw = ImageDraw.Draw(image)
        for road in meta['roads']:
            if not drivable(road):
                continue
            nodes = road['nodes']
            for a, b in zip(nodes, nodes[1:]):
                width = max(1, round(((a[3] + b[3]) / 2 + 2 * extra) / sq))
                p = ((a[0] - ox) / sq, (a[1] - oy) / sq)
                q = ((b[0] - ox) / sq, (b[1] - oy) / sq)
                draw.line((p, q), fill=1, width=width)
                r = width / 2
                draw.ellipse((q[0] - r, q[1] - r, q[0] + r, q[1] + r), fill=1)
        zone[np.asarray(image) > 0] = ZONES.index(name)
    return zone


def analyse(level: str) -> dict:
    h, layers, meta = core.load(level)
    sq = meta['square']
    groups = np.array([GROUPS.index(group_of(m)) for m in meta['materials']] + [GROUPS.index('other')] * 256, np.uint8)
    group = groups[layers]
    slope = core.slope_deg(core.lowpass(h, sq, 64), sq)
    slope_class = (np.digitize(slope, SLOPES) - 1).astype(np.uint8)
    zone = road_zones(meta, h.shape)
    nG, nS, nZ = len(GROUPS), len(SLOPES), len(ZONES)
    cls = (group.astype(np.int32) * nS + slope_class) * nZ + zone
    keep = np.ones(h.shape, bool)
    rim = max(1, round(BORDER / sq))
    keep[:rim], keep[-rim:], keep[:, :rim], keep[:, -rim:] = False, False, False, False
    keep &= layers != 255
    for water in meta['waters']:
        # a sea or lake plane: the bed under it is not ground anyone sees
        if water['class'] == 'WaterPlane' and water.get('position'):
            keep &= h > water['position'][2] + .2
    cls = cls[keep]
    size = nG * nS * nZ
    count = np.bincount(cls, minlength=size)
    out = {'level': level, 'square': sq, 'km2': float(keep.sum() * sq * sq / 1e6),
           'wavelengths': [w for w in core.WAVELENGTHS if w >= 2 * sq], 'classes': []}
    rms, mean_abs = {}, {}
    f, freq, shape = core.spectrum(h, sq, 128)
    for w in out['wavelengths']:
        band = np.fft.irfft2(f * core.band_weight(freq, w), s=shape)[128:-128, 128:-128][keep]
        rms[w] = np.sqrt(np.bincount(cls, weights=band * band, minlength=size) / np.maximum(count, 1))
        mean_abs[w] = np.bincount(cls, weights=np.abs(band), minlength=size) / np.maximum(count, 1)
    for index in np.nonzero(count >= 2000)[0]:
        g, rest = divmod(int(index), nS * nZ)
        s, z = divmod(rest, nZ)
        out['classes'].append({
            'group': GROUPS[g], 'slope': SLOPES[s], 'zone': ZONES[z], 'm2': float(count[index] * sq * sq),
            'rms_cm': [round(float(rms[w][index]) * 100, 2) for w in out['wavelengths']],
            'abs_cm': [round(float(mean_abs[w][index]) * 100, 2) for w in out['wavelengths']],
        })
    return out


def table(result: dict, zone: str = 'open') -> str:
    lines = [f"{result['level']}  ({result['km2']:.1f} km2, {result['square']:g} m squares), zone {zone}: RMS cm by wavelength",
             f"{'group':8} {'slope':>5} {'ha':>7} " + ' '.join(f'{w:>6}m' for w in result['wavelengths'])]
    for c in sorted(result['classes'], key=lambda c: (GROUPS.index(c['group']), c['slope'])):
        if c['zone'] == zone:
            lines.append(f"{c['group']:8} {c['slope']:>4}+ {c['m2'] / 1e4:7.1f} " + ' '.join(f'{v:7.1f}' for v in c['rms_cm']))
    return '\n'.join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('levels', nargs='*')
    parser.add_argument('--table', action='store_true')
    parser.add_argument('--zone', default='open')
    args = parser.parse_args(argv)
    have = core.levels()
    wanted = args.levels or [name for name in NATURAL if name in have]
    if args.levels == ['lidar']:
        wanted = core.levels('lidar')
    for level in wanted:
        # stock levels, LiDAR sites and EarthNG's own samples are kept apart
        source = core.source_of(level)
        path = KNOWLEDGE / f'{source}_bands.json'
        known = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'levels': {}}
        result = analyse(level)
        known['levels'][level] = result
        print(table(result, args.zone) if args.table else f"{level}: {len(result['classes'])} classes over {result['km2']:.1f} km2")
        known.update(groups=GROUPS, slopes=SLOPES, zones=ZONES,
                     note={'beamng': 'amplitudes of octave bands of stock BeamNG terrain, cm; derived statistics only',
                           'lidar': 'amplitudes of octave bands of real ground (USGS 3DEP 1 m), cm',
                           'earthng': 'amplitudes of octave bands of EarthNG ground as generated, cm'}[source])
        KNOWLEDGE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(known, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
