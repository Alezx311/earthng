"""The lab's terrain function, version 3: what the detail of a piece of ground is made of.

    H = H_base                     the pack's DEM read smoothly (C1)
      + cuts                       where the base's own water gathers (erode.incise)
      + texture                    the small unevenness every piece of this ground has (synth octaves
                                   up to 16 m at the measured robust amplitude, half of it at 32 m)

Noise alone at the amplitude a DEM loses reads as orange peel (compare.py, in the game): most of
what is lost on real ground is sparse and follows lines. The lines the lab can find by itself are
the water's; the rest (ditches, field borders, embankments) follow the map and belong to the
generator that has the map.
"""
from __future__ import annotations

import numpy as np

from . import erode, synth

# how the water cuts each kind of ground (erode.incise): depth m per (m2 ^ exponent), the catchment
# a cut starts from, the catchment the DEM already shows, the half widths of shallow .. deep cuts
EROSION = {
    'grass': {'depth': .022, 'start_m2': 2500.0, 'cap_m2': 8.0e4, 'widths': (2.0, 3.5, 6.0)},
    'forest': {'depth': .035, 'start_m2': 800.0, 'cap_m2': 6.0e4, 'widths': (1.5, 3.0, 5.0)},
    'rock': {'depth': .05, 'start_m2': 150.0, 'cap_m2': 4.0e4, 'widths': (1.5, 3.0, 6.0)},
    'dirt': {'depth': .05, 'start_m2': 120.0, 'cap_m2': 4.0e4, 'widths': (1.2, 2.5, 5.0)},
    'sand': {'depth': .02, 'start_m2': 1500.0, 'cap_m2': 6.0e4, 'widths': (3.0, 5.0, 8.0)},
    'mud': {'depth': .0, 'start_m2': 1.0e9, 'cap_m2': 1.0e9, 'widths': (3.0,)},
    'other': {'depth': .0, 'start_m2': 1.0e9, 'cap_m2': 1.0e9, 'widths': (3.0,)},
}
TEXTURE_SHARE = {2: 1, 4: 1, 8: 1, 16: 1, 32: .5, 64: 0}


def texture_profile(profile: dict) -> dict:
    """The profile with its long octaves damped and no rills: the texture part alone."""
    share = [TEXTURE_SHARE.get(w, 0) for w in profile['octaves']]
    return {**profile, 'amplitude_cm': [[a * s for a, s in zip(row, share)] for row in profile['amplitude_cm']], 'gully_cm': None}


def detail(base: np.ndarray, square: float, origin, profile: dict, seed: int = 17, parts: bool = False):
    cuts = np.zeros(base.shape, np.float32)
    erosion = profile.get('erosion') or EROSION.get(profile.get('group', 'grass'), EROSION['grass'])
    if erosion['depth'] > 0:
        cuts = erode.incise(base, square, origin, seed=seed + 14, **erosion)
    texture = synth.detail(base, square, origin, texture_profile(profile), seed)
    return (cuts, texture) if parts else cuts + texture
