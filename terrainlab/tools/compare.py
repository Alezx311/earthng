"""Does the synthesiser give back what a DEM lost? Base, synthesis and truth side by side.

    python terrainlab/tools/compare.py iowa_crop [--profile iowa_crop] [--at X Y] [--size 768]

The sample is reduced to what a pack would hold (30 m), detailed with a profile from
knowledge/profiles.json, and set beside the real ground: one hillshade sheet
(out/terrainlab/compare/<sample>-<profile>.png: base | synthesis | truth) and the band spectra
of the two details. --profile takes another sample's profile (a held-out test: the profile has
never seen this ground).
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('sample')
    parser.add_argument('--profile')
    parser.add_argument('--at', type=int, nargs=2)
    parser.add_argument('--size', type=int, default=768)
    parser.add_argument('--seed', type=int, default=17)
    args = parser.parse_args(argv)
    profiles = json.loads((KNOWLEDGE / 'profiles.json').read_text(encoding='utf-8'))['profiles']
    name = args.profile or args.sample
    profile = profiles[name]
    truth, layers, meta = core.load(args.sample)
    sq = meta['square']
    base, (n0, n1) = synth.base_of(truth, sq)
    truth = truth[:n0, :n1]
    made = base + terrain.detail(base, sq, meta['origin'], profile, args.seed)
    octaves = [w for w in synth.OCTAVES if w >= 2 * sq]
    rim = round(96 / sq)
    inner = (slice(rim, -rim), slice(rim, -rim))
    lost, given = core.bands(truth - base, sq, octaves), core.bands(made - base, sq, octaves)
    print(f"{args.sample} with profile {name}: detail RMS cm by octave {octaves}")
    print('  lost  ' + ' '.join(f'{np.sqrt((lost[w][inner] ** 2).mean()) * 100:6.1f}' for w in octaves))
    print('  given ' + ' '.join(f'{np.sqrt((given[w][inner] ** 2).mean()) * 100:6.1f}' for w in octaves))
    n = round(args.size / sq)
    x, y = args.at or ((n1 - n) // 2, (n0 - n) // 2)
    crop = (slice(y, y + n), slice(x, x + n))
    gap = np.ones((n, 6), np.float32)
    sheet = np.concatenate([core.hillshade(base[crop], sq), gap, core.hillshade(made[crop], sq), gap, core.hillshade(truth[crop], sq)], 1)
    path = core.OUT / 'compare' / f'{args.sample}-{name}.png'
    core.save_gray(path, sheet)
    print(f'  sheet {path}  (base | synthesis | truth, {args.size} m each)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
