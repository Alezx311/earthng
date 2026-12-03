"""Detail a coarse elevation model lost, put back as a pure function of the place.

    H_final = H_base + H_detail

H_base is what a pack holds (a 25-30 m DEM) read smoothly. H_detail is a sum of octaves of
gradient noise, each with the amplitude the lab measured for the kind of ground and its slope,
plus forms that are not noise (rills down a slope). Everything is hashed from world metres with
the generator's own ihash, so the same square of the Earth gives the same ground on every
machine and on both sides of a tile's edge, and the code ports to Lua and Rust line by line.
"""
from __future__ import annotations

import numpy as np

from . import core

HMOD = 2147483647
OCTAVES = (2, 4, 8, 16, 32, 64)     # wavelengths (m) the detail is made of


def ihash(seed, a, b):
    """generator.lua's ihash on int64 arrays (every product stays under 2^53, as in Lua)."""
    h = (np.int64(seed) * 1000003 + a) % HMOD
    h = (h * 1000003 + b) % HMOD
    h = (h * 48271 + 11) % HMOD
    return (h * 48271 + 7) % HMOD


def nhash(seed, a, b):
    """ihash is affine in its last argument: neighbouring lattice points step by one constant,
    which shows in noise as rows. One quadratic round over its low 15 bits breaks that; still
    exact in doubles (the largest product is under 2^35)."""
    h = ihash(seed, a, b)
    lo, hi = h % 32768, h // 32768
    h = (lo * lo * 7 + hi * 40503 + lo * hi + 12345) % HMOD
    return (h * 48271 + 11) % HMOD


def gradient_noise(x: np.ndarray, y: np.ndarray, cell: float, seed: int) -> np.ndarray:
    """Perlin noise with `cell` m between lattice points, about -1..1, zero mean."""
    fx, fy = x / cell, y / cell
    gx, gy = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = fx - gx, fy - gy
    sx, sy = tx * tx * tx * (tx * (tx * 6 - 15) + 10), ty * ty * ty * (ty * (ty * 6 - 15) + 10)

    def corner(ix, iy, dx, dy):
        angle = nhash(seed, ix, iy) % 4096 * (2 * np.pi / 4096)
        return np.cos(angle) * dx + np.sin(angle) * dy
    a = corner(gx, gy, tx, ty)
    b = corner(gx + 1, gy, tx - 1, ty)
    c = corner(gx, gy + 1, tx, ty - 1)
    d = corner(gx + 1, gy + 1, tx - 1, ty - 1)
    top = a + (b - a) * sx
    return (top + (c + (d - c) * sx - top) * sy) * 1.5


def value_noise(x, y, cell: float, seed: int) -> np.ndarray:
    """Smooth 0..1 noise (RELIEF.noise's twin): for slow sways of an amplitude."""
    fx, fy = x / cell, y / cell
    gx, gy = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = fx - gx, fy - gy
    tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
    v = lambda ix, iy: nhash(seed, ix, iy) % 1000 / 1000   # noqa: E731
    a = v(gx, gy) + (v(gx + 1, gy) - v(gx, gy)) * tx
    b = v(gx, gy + 1) + (v(gx + 1, gy + 1) - v(gx, gy + 1)) * tx
    return a + (b - a) * ty


def octave(x, y, wavelength: float, seed: int) -> np.ndarray:
    """One octave of detail centred on `wavelength`: two lattices a third of a cell apart and
    turned, so the lattice's own axes do not show in a hillshade."""
    cell = wavelength * .62
    c, s = 0.8, 0.6
    u, v = x * c - y * s + 1000.5, x * s + y * c - 2000.25
    return (gradient_noise(x, y, cell, seed) + gradient_noise(u, v, cell * 1.13, seed + 7)) * .7071


def transfer(square: float = 1.0, n: int = 1024, octaves=OCTAVES) -> np.ndarray:
    """T[i, j]: RMS in analysis band octaves[i] of one unit of synthesis octave octaves[j]."""
    ys, xs = np.mgrid[0:n, 0:n].astype(np.float64) * square
    out = np.zeros((len(octaves), len(octaves)))
    for j, w in enumerate(octaves):
        parts = core.bands(octave(xs, ys, w, 100 + j).astype(np.float32), square, octaves, pad=0)
        for i, v in enumerate(octaves):
            if v in parts:
                out[i, j] = float(np.sqrt((parts[v] ** 2).mean()))
    return out


def solve_amplitudes(target_rms, t: np.ndarray) -> np.ndarray:
    """Octave amplitudes a >= 0 with sum_j T[i, j]^2 a_j^2 ~ target_i^2 (independent octaves add
    in power). Multiplicative updates of a non-negative least squares on relative error."""
    m = t ** 2
    want = np.asarray(target_rms, np.float64) ** 2
    weight = 1 / np.maximum(want, 1e-12)
    p = np.full(m.shape[1], max(float(want.mean() / max(m.mean(), 1e-12)), 1e-12))
    for _ in range(600):
        got = m @ p
        p *= (m.T @ (weight * want)) / np.maximum(m.T @ (weight * got), 1e-30)
    return np.sqrt(p)


def upsample_cubic(low: np.ndarray, factor: int, shape) -> np.ndarray:
    """Catmull-Rom back to `shape` (samples at block centres): a C1 base without the facets and
    the ramps a bilinear read of a DEM gives."""
    def axis(n, m):
        pos = (np.arange(n) + .5) / factor - .5
        i = np.floor(pos).astype(int)
        t = (pos - i).astype(np.float32)
        w = np.stack([((-t + 2) * t - 1) * t / 2, ((3 * t - 5) * t * t + 2) / 2, ((-3 * t + 4) * t + 1) * t / 2, (t - 1) * t * t / 2])
        idx = np.clip(np.stack([i - 1, i, i + 1, i + 2]), 0, m - 1)
        return idx, w
    iy, wy = axis(shape[0], low.shape[0])
    ix, wx = axis(shape[1], low.shape[1])
    rows = sum(low[:, ix[k]] * wx[k][None, :] for k in range(4))
    return sum(rows[iy[k]] * wy[k][:, None] for k in range(4)).astype(np.float32)


def base_of(truth: np.ndarray, square: float, dem_m: float = 30.0):
    """What a pack would know of this ground (block means every dem_m) and its smooth read."""
    factor = max(2, round(dem_m / square))
    low = core.downsample(truth, factor)
    n0, n1 = low.shape[0] * factor, low.shape[1] * factor
    return upsample_cubic(low, factor, (n0, n1)), (n0, n1)


GULLIES = (64, 32, 16, 8)           # spacings (m) of the rills and gullies down a slope
GULLY_SLOPE = (2.0, 14.0)           # deg: no rills on flatter ground, all of them from here


def gully_field(x, y, grad_at, spacing: float, seed: int) -> np.ndarray:
    """Rills that run down the slope, `spacing` m apart, 0 (the thalweg) .. 1 (the crest between).

    A lattice of 1.6 spacings: every corner takes the contour's direction at its own place and a
    phase of its own, and lays a wave across the slope; the four waves round a point are blended.
    Where the corners disagree the rills fork and die out, as they do on a hillside. A function
    of the place and of the base's slope there, nothing else."""
    cell = spacing * 1.6
    fx, fy = x / cell, y / cell
    gx, gy = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = fx - gx, fy - gy
    total = np.zeros(x.shape, np.float64)
    for dj in (0, 1):
        for di in (0, 1):
            ix, iy = gx + di, gy + dj
            cx, cy = ix * cell, iy * cell
            sx, sy = grad_at(cx, cy)
            norm = np.hypot(sx, sy) + 1e-9
            # across the slope: along the contour
            ax, ay = -sy / norm, sx / norm
            phase = nhash(seed, ix, iy) % 4096 * (2 * np.pi / 4096)
            wx, wy = 1 - np.abs(tx - di), 1 - np.abs(ty - dj)
            w = wx * wx * (3 - 2 * wx) * wy * wy * (3 - 2 * wy)
            total += w * np.cos(((x - cx) * ax + (y - cy) * ay) * (np.pi / spacing) + phase)
    # |wave|: zero lines are the thalwegs, two a period
    return np.abs(total) ** .8


def unit_gully(xs, ys, grad_at, spacing: float, seed: int) -> np.ndarray:
    """One spacing of rills at amplitude one: a hillside has them here and none there."""
    patch = value_noise(xs, ys, spacing * 9, seed + 601)
    patch = np.clip((patch - .3) / .4, 0, 1)
    return (patch * (gully_field(xs, ys, grad_at, spacing, seed + 701) - .62)).astype(np.float32)


def gully_transfer(square: float = 1.0, n: int = 1024, octaves=OCTAVES, gullies=GULLIES) -> np.ndarray:
    """T[i, j]: RMS in analysis band octaves[i] of one unit of rills gullies[j] on a hillside
    whose direction turns slowly."""
    ys, xs = np.mgrid[0:n, 0:n].astype(np.float64) * square

    def grad_at(cx, cy):
        return .27 + .1 * np.cos(cx / 300) * np.cos(cy / 250), -.1 * np.sin(cx / 300) * np.sin(cy / 250) + .05
    out = np.zeros((len(octaves), len(gullies)))
    for j, spacing in enumerate(gullies):
        parts = core.bands(unit_gully(xs, ys, grad_at, spacing, 300 + j), square, octaves, pad=0)
        for i, v in enumerate(octaves):
            if v in parts:
                out[i, j] = float(np.sqrt((parts[v] ** 2).mean()))
    return out


def slope_amplitudes(profile: dict, slope_deg: np.ndarray, index: int, key: str = 'amplitude_cm') -> np.ndarray:
    """A profile's amplitude (m) of octave `index` at every sample, read between its slope classes."""
    slopes = np.asarray(profile['slopes'], np.float64)
    values = np.asarray([row[index] for row in profile[key]], np.float64) / 100
    return np.interp(slope_deg, slopes, values).astype(np.float32)


def detail(base: np.ndarray, square: float, origin, profile: dict, seed: int = 17, parts: bool = False):
    """H_detail for a base grid whose sample [0, 0] is at world `origin` (x, y) metres: the
    texture every piece of this ground has, and the rills its slopes have."""
    n0, n1 = base.shape
    ys = (np.arange(n0, dtype=np.float64) * square + origin[1])[:, None] + np.zeros((1, n1))
    xs = (np.arange(n1, dtype=np.float64) * square + origin[0])[None, :] + np.zeros((n0, 1))
    smooth = core.lowpass(base, square, 64)
    slope = core.slope_deg(smooth, square)
    sway_cfg = profile.get('sway', {'cell': 180.0, 'low': .55, 'high': 1.45})
    sway = (sway_cfg['low'] + (sway_cfg['high'] - sway_cfg['low']) * value_noise(xs, ys, sway_cfg['cell'], seed + 501)).astype(np.float32)
    texture = np.zeros(base.shape, np.float32)
    for index, w in enumerate(profile['octaves']):
        if w < 2 * square:
            continue
        texture += slope_amplitudes(profile, slope, index) * sway * octave(xs, ys, w, seed + index).astype(np.float32)
    rills = np.zeros(base.shape, np.float32)
    if profile.get('gully_cm'):
        gy_field, gx_field = np.gradient(smooth, square)

        def grad_at(cx, cy):
            ix = np.clip(np.rint((cx - origin[0]) / square).astype(np.int64), 0, n1 - 1)
            iy = np.clip(np.rint((cy - origin[1]) / square).astype(np.int64), 0, n0 - 1)
            return gx_field[iy, ix], gy_field[iy, ix]
        lo, hi = GULLY_SLOPE
        on = np.clip((slope - lo) / (hi - lo), 0, 1)
        on = on * on * (3 - 2 * on)
        for index, spacing in enumerate(profile['gullies']):
            if spacing < 3 * square:
                continue
            rills += slope_amplitudes(profile, slope, index, 'gully_cm') * on * unit_gully(xs, ys, grad_at, spacing, seed + index)
    return (texture, rills) if parts else texture + rills
