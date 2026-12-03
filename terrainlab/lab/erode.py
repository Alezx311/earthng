"""Detail that follows the water: the incisions a coarse DEM smooths away.

A hillside's small forms are not noise. Water gathers along lines, and those lines are cut in:
a swale across a field, a gully down a bank, a ravine. A 30 m DEM keeps the valley and loses the
cut. This puts cuts back where the base itself sends the water:

    receivers   every cell drains to its steepest neighbour (D8)
    area        the ground above every cell
    cut         the stream power law, solved implicitly from the outlets up: a cell is pulled
                towards the cell it drains to, the harder the more ground drains through it

and keeps of the result only what is shorter than `keep_m`: the valleys a DEM already has stay
where the DEM has them. numpy and plain loops: a lab tool, not the runtime.
"""
from __future__ import annotations

import numpy as np

from . import core, synth

NEIGHBOURS = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


def receivers(h: np.ndarray, square: float, origin=(0, 0), seed: int = 0, wander: float = .7):
    """(flat index of the cell each cell drains to (itself in a pit), distance to it).

    The steepest of eight neighbours alone sends water in eight directions only: a plane tilted
    20 deg off an axis drains in ruled parallel lines. Each direction's drop is weighed by a hash
    of the cell and the direction (wander: by how much), so the choice sways between the two
    directions the true fall line lies between, and the lines wander and meet."""
    n0, n1 = h.shape
    pad = np.pad(h, 1, mode='edge')
    best = np.zeros(h.shape, np.float32)
    recv = np.arange(h.size, dtype=np.int64).reshape(h.shape)
    dist = np.full(h.shape, square, np.float32)
    index = np.arange(h.size, dtype=np.int64).reshape(h.shape)
    gy = (np.arange(n0, dtype=np.int64) + int(round(origin[1] / square)))[:, None] + np.zeros((1, n1), np.int64)
    gx = (np.arange(n1, dtype=np.int64) + int(round(origin[0] / square)))[None, :] + np.zeros((n0, 1), np.int64)
    for k, (dy, dx) in enumerate(NEIGHBOURS):
        length = square * (1.41421356 if dx and dy else 1)
        other = pad[1 + dy:1 + dy + n0, 1 + dx:1 + dx + n1]
        drop = (h - other) / length
        weight = 1 + wander * (synth.nhash(seed + 17 * k, gx, gy) % 1024 / 1024 - .5)
        score = np.where(drop > 0, drop * weight, 0)
        # the rim drains off the grid, not along it
        ok = np.ones(h.shape, bool)
        if dy > 0: ok[-1, :] = False
        if dy < 0: ok[0, :] = False
        if dx > 0: ok[:, -1] = False
        if dx < 0: ok[:, 0] = False
        take = ok & (score > best)
        best = np.where(take, score, best)
        recv = np.where(take, index + dy * n1 + dx, recv)
        dist = np.where(take, length, dist)
    return recv.ravel(), dist.ravel()


def banks(h: np.ndarray, square: float, slope: float, reach: int) -> np.ndarray:
    """No bank steeper than `slope` (rise over run) within `reach` cells of a cut: a one-cell slot
    becomes a V as wide as it is deep over the slope."""
    for _ in range(reach):
        pad = np.pad(h, 1, mode='edge')
        low = h
        for dy, dx in NEIGHBOURS:
            length = square * (1.41421356 if dx and dy else 1)
            low = np.minimum(low, pad[1 + dy:1 + dy + h.shape[0], 1 + dx:1 + dx + h.shape[1]] + slope * length)
        h = low
    return h


def drainage(h: np.ndarray, square: float, origin=(0, 0), seed: int = 0):
    """(cells above every cell incl. itself, receivers, distances, the order from high to low)."""
    recv, dist = receivers(h, square, origin, seed)
    order = np.argsort(h.ravel(), kind='stable')[::-1]
    area = [1.0] * h.size
    to = recv.tolist()
    for i in order.tolist():
        r = to[i]
        if r != i:
            area[r] += area[i]
    return np.asarray(area, np.float64), recv, dist, order


def incise(base: np.ndarray, square: float, origin=(0, 0), depth: float = .022, exponent: float = .4,
           start_m2: float = 2500.0, cap_m2: float = 8.0e4, widths=(1.5, 3.0, 6.0), flat_deg: float = 8.0,
           work_m: float = 2.0, seed: int = 31) -> np.ndarray:
    """H_detail of the water's cuts for a base grid (m), at the base's own squares.

    A cell is cut by depth * (area^exponent - start^exponent) m, area being the ground that
    drains through it (m2, counted up to cap_m2: the DEM has the valleys of larger catchments
    already; nothing under start_m2: tilled land heals its small rills, a bare slope keeps them),
    less on ground flatter than flat_deg. The one-cell lines of cuts are then spread to valleys:
    the shallow ones widths[0] m to a side, the deepest widths[-1], each keeping its depth at
    its thalweg. One pass over the base's own drainage, so a cut neither steps nor deepens on
    itself."""
    step = max(1, round(work_m / square))
    h0 = core.lowpass(base, square, 2 * step * square)[::step, ::step].astype(np.float64) if step > 1 else base.astype(np.float64)
    sq = square * step
    n0, n1 = h0.shape
    ys = (np.arange(n0, dtype=np.float64) * sq + origin[1])[:, None] + np.zeros((1, n1))
    xs = (np.arange(n1, dtype=np.float64) * sq + origin[0])[None, :] + np.zeros((n0, 1))
    # the water's way over ground this smooth is decided by what the DEM does not show
    h = h0 + (synth.octave(xs, ys, 24, seed) * .06 + synth.octave(xs, ys, 9, seed + 1) * .025)
    area, _, _, _ = drainage(h, sq, origin, seed)
    area = area.reshape(h.shape) * sq * sq
    cut = depth * np.maximum(np.minimum(area, cap_m2) ** exponent - start_m2 ** exponent, 0)
    slope = core.slope_deg(core.lowpass(h0.astype(np.float32), sq, 40), sq)
    cut *= np.clip(slope / flat_deg, .25, 1)
    most = depth * (cap_m2 ** exponent - start_m2 ** exponent)
    out = np.zeros(h.shape, np.float32)
    edges = np.linspace(0, most, len(widths) + 1)
    for k, width in enumerate(widths):
        part = np.where((cut > edges[k]) & (cut <= edges[k + 1] + (1e-9 if k == len(widths) - 1 else 0)), cut, 0).astype(np.float32)
        sigma = max(width, sq * .75)
        # a line one cell wide keeps its depth at its middle after the blur
        out += core.lowpass(part, sq, sigma / .1325) * (sigma * 2.5066 / sq)
    out = -np.minimum(out, most * 1.2)
    if step > 1:
        out = synth.upsample_cubic(out, step, base.shape)
    return out.astype(np.float32)
