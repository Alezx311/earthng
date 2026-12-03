"""Terrain profiles from samples: what a 30 m DEM loses, by kind of ground and slope.

For every sample (a LiDAR site or a stock level) the tool makes the pair the plan's stage 4 asks
for: the ground as it is, and what a pack would hold of it (30 m block means, read smoothly).
The difference is the lost detail. Its octave bands are measured by slope class and split in two:

    texture   what every piece of this ground has (a robust width of each band, blind to sparse
              forms): becomes the amplitudes of the synthesiser's noise octaves
    rills     what the texture does not explain on slopes from 8 deg: becomes the amplitudes of
              the synthesiser's rills down the slope

On flat ground the unexplained part is ditches, field borders and embankments: forms that follow
the map, not the slope; the profile keeps their size (lost_rms_cm against texture_rms_cm) for the
generators that will draw them from OSM.

    python terrainlab/tools/learn_profiles.py                 every LiDAR site
    python terrainlab/tools/learn_profiles.py iowa_crop italy named samples

Output: terrainlab/knowledge/profiles.json (the terrain knowledge library, version 1).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab import core, synth, terrain  # noqa: E402

KNOWLEDGE = Path(__file__).resolve().parents[1] / 'knowledge'
SLOPES = (0, 3, 8, 15, 25, 40)
MIN_SAMPLES = 20000
RIM = 96
STEEP = 8      # deg: from this slope class up the rills are measured


def learn(level: str, transfer: np.ndarray, gully_transfer: np.ndarray) -> dict | None:
    truth, layers, meta = core.load(level)
    sq = meta['square']
    if meta.get('coarse'):
        return None
    base, (n0, n1) = synth.base_of(truth, sq)
    truth = truth[:n0, :n1]
    lost = truth - base
    slope = core.slope_deg(core.lowpass(base, sq, 64), sq)
    cls = np.digitize(slope, SLOPES) - 1
    rim = round(RIM / sq)
    keep = np.zeros(truth.shape, bool)
    keep[rim:-rim, rim:-rim] = True
    keep &= layers[:n0, :n1] != 255
    octaves = [w for w in synth.OCTAVES if w >= 2 * sq]
    pick = [synth.OCTAVES.index(w) for w in octaves]
    parts = core.bands(lost, sq, octaves)
    lo, hi = synth.GULLY_SLOPE
    on = np.clip((slope - lo) / (hi - lo), 0, 1)
    on = on * on * (3 - 2 * on)
    rows, counts = [], []
    for k in range(len(SLOPES)):
        mask = keep & (cls == k)
        counts.append(int(mask.sum()))
        if counts[-1] < MIN_SAMPLES:
            rows.append(None)
            continue
        rms = np.array([np.sqrt((parts[w][mask] ** 2).mean()) for w in octaves])
        tex = np.minimum(np.array([np.median(np.abs(parts[w][mask])) * 1.4826 for w in octaves]), rms)
        amp = synth.solve_amplitudes(tex, transfer[np.ix_(pick, pick)])
        row = {'rms_cm': [round(float(v) * 100, 2) for v in rms], 'tex_cm': [round(float(v) * 100, 2) for v in tex],
               'amp_cm': [round(float(v) * 100, 2) for v in amp], 'gully_cm': [0.0] * len(synth.GULLIES)}
        if SLOPES[k] >= STEEP:
            excess = np.sqrt(np.maximum(rms ** 2 - tex ** 2, 0)) / max(float(np.sqrt((on[mask] ** 2).mean())), .2)
            gully = synth.solve_amplitudes(np.maximum(excess, 1e-5), np.maximum(gully_transfer[pick], 1e-6))
            row['gully_cm'] = [round(float(v) * 100, 2) for v in gully]
        rows.append(row)
    # slope classes without enough ground take the nearest measured one
    have = [k for k, row in enumerate(rows) if row]
    if not have:
        return None
    filled = [rows[min(have, key=lambda h: abs(h - k))] for k in range(len(SLOPES))]
    steep = [k for k in have if SLOPES[k] >= STEEP]
    none = [0.0] * len(synth.GULLIES)
    gully = [rows[min(steep, key=lambda h: abs(h - k))]['gully_cm'] if steep else none for k in range(len(SLOPES))]
    source = core.source_of(level)
    group = meta['materials'][0]['name'] if source == 'lidar' else 'mixed'
    # (the rills' amplitudes solved above are not kept: the excess is ill-conditioned against four
    # spacings and gave metres. The water's cuts are erode.incise's, by the kind of ground.)
    del gully
    return {
        'id': level, 'source': source, 'group': group,
        'what': meta.get('what', ''), 'octaves': octaves, 'slopes': list(SLOPES),
        'amplitude_cm': [row['amp_cm'] for row in filled],
        'erosion': dict(terrain.EROSION.get(group, terrain.EROSION['grass'])),
        'lost_rms_cm': [row['rms_cm'] for row in filled], 'texture_rms_cm': [row['tex_cm'] for row in filled],
        'measured': [k in have for k in range(len(SLOPES))], 'ha': [round(c * sq * sq / 1e4, 1) for c in counts],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('samples', nargs='*')
    args = parser.parse_args(argv)
    wanted = args.samples or core.levels('lidar')
    path = KNOWLEDGE / 'profiles.json'
    known = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'version': 1, 'profiles': {}}
    transfer, gully_transfer = synth.transfer(), synth.gully_transfer()
    known['transfer'] = np.round(transfer, 4).tolist()
    known['gully_transfer'] = np.round(gully_transfer, 4).tolist()
    for level in wanted:
        profile = learn(level, transfer, gully_transfer)
        if not profile:
            print(f'{level}: no fine ground to learn from')
            continue
        known['profiles'][level] = profile
        print(f"{level} ({profile['group']}): texture amplitude cm by octave {profile['octaves']}")
        for k, s in enumerate(SLOPES):
            mark = ' ' if profile['measured'][k] else '~'
            print(f"  {mark}{s:>3}+ deg {profile['ha'][k]:7.1f} ha  " + ' '.join(f'{v:6.1f}' for v in profile['amplitude_cm'][k]))
    known['note'] = ('amplitude_cm[slope class][octave]: amplitudes of lab/synth.py octaves that give the texture a 30 m DEM '
                     'loses on this ground; erosion: how lab/erode.py cuts it; lost_rms_cm against texture_rms_cm: the '
                     'sparse forms the texture does not explain')
    KNOWLEDGE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(known, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
