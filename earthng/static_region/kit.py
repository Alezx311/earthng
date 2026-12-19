"""Street furniture made by code: each piece is a Mesh at the origin, facing +y, standing on z=0.

The pieces follow what a walk along a Kyiv avenue shows (photos of Prylužna, 19.12.2026): concrete
lamp poles with a curved arm, wooden utility poles strung with wires, ring-pattern guard rails
between the road and the pavement, blue painted yard fences, traffic lights on an arm, bus
shelters, dark pavilions (MAF) and benches. Nothing here copies a photo: shapes are generic.
"""
import math
from functools import lru_cache

from mesh import Mesh


@lru_cache(None)
def street_lamp(height=9.0, arm=1.8):
    """A concrete-grey pole, an arm curving over the road (+y) and a flat lamp head."""
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, height, 0.11, sides=8, radius_top=0.07)
    # the arm: three straight pieces that read as a curve
    pts = [(0, 0, height - 0.6), (0, arm * 0.35, height + 0.05), (0, arm * 0.75, height + 0.25), (0, arm, height + 0.25)]
    for a, b in zip(pts, pts[1:]):
        m.tube('metal_grey', a, b, 0.045, sides=5)
    m.box('metal_grey', 0, arm + 0.25, height + 0.12, 0.28, 0.6, 0.12)
    m.box('lamp_glass', 0, arm + 0.25, height + 0.10, 0.22, 0.5, 0.02, top=False, bottom=True)
    return m


@lru_cache(None)
def utility_pole(height=10.5):
    """A concrete pole with two cross arms (the wires are strung between poles by the street)."""
    m = Mesh()
    m.prism('concrete', 0, 0, 0, height, 0.16, sides=6, radius_top=0.1)
    for z in (height - 0.4, height - 1.3):
        m.box('metal_grey', 0, 0, z, 1.6, 0.08, 0.08)
    m.box('metal_grey', 0.12, 0, height - 3.2, 0.25, 0.3, 0.45)          # a junction box
    return m


WIRE_HEIGHTS = ((-0.7, 10.1), (0.0, 10.1), (0.7, 10.1), (-0.6, 9.2), (0.6, 9.2))


def wires(mesh, a, b, height_scale=1.0, sag=0.45, pieces=6):
    """Wires between two poles at a and b (x, y), each a thin tube with a catenary-like sag."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length < 3 or length > 80:
        return
    nx, ny = -dy / length, dx / length
    for offset, z in WIRE_HEIGHTS:
        z *= height_scale
        prev = None
        for k in range(pieces + 1):
            t = k / pieces
            x = a[0] + dx * t + nx * offset
            y = a[1] + dy * t + ny * offset
            zz = z - sag * 4 * t * (1 - t) * (length / 40)
            if prev:
                mesh.tube('wire', prev, (x, y, zz), 0.012, sides=3)
            prev = (x, y, zz)


@lru_cache(None)
def traffic_light(arm=5.5):
    """A grey pole with an arm over the road (+y) and a signal head on the arm and on the pole."""
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 6.2, 0.12, sides=8, radius_top=0.09)
    m.tube('metal_grey', (0, 0, 5.8), (0, arm, 5.9), 0.07, sides=6)
    for y, z in ((arm - 0.4, 5.0), (0.25, 2.4)):
        m.box('signal_black', 0, y, z, 0.32, 0.3, 0.95)
        for k, mat in enumerate(('signal_red', 'signal_amber', 'signal_green')):
            m.box(mat, 0, y + 0.16, z + 0.72 - k * 0.28, 0.17, 0.02, 0.17)
    return m


@lru_cache(None)
def guard_rail_panel(length=2.5):
    """One panel of the pedestrian guard rail: top and bottom bars, posts, a row of rings."""
    m = Mesh()
    h = 1.05
    for x in (-length / 2, length / 2):
        m.box('metal_grey', x, 0, 0, 0.06, 0.06, h)
    m.tube('metal_grey', (-length / 2, 0, h), (length / 2, 0, h), 0.025, sides=4)
    m.tube('metal_grey', (-length / 2, 0, 0.12), (length / 2, 0, 0.12), 0.02, sides=4)
    rings = int(length / 0.42)
    for k in range(rings):
        cx = -length / 2 + (k + 0.5) * length / rings
        r = 0.19
        prev = None
        for s in range(9):
            t = 2 * math.pi * s / 8
            p = (cx + r * math.cos(t), 0, 0.58 + r * math.sin(t))
            if prev:
                m.tube('metal_grey', prev, p, 0.012, sides=3)
            prev = p
    return m


@lru_cache(None)
def yard_fence_panel(length=2.5, height=1.4):
    """A blue painted fence of vertical bars, the kind round yards and school grounds."""
    m = Mesh()
    for x in (-length / 2, length / 2):
        m.box('metal_blue', x, 0, 0, 0.07, 0.07, height + 0.1)
    for z in (0.15, height - 0.1):
        m.box('metal_blue', 0, 0, z, length, 0.04, 0.04)
    bars = int(length / 0.14)
    for k in range(1, bars):
        x = -length / 2 + k * length / bars
        m.box('metal_blue', x, 0, 0.05, 0.02, 0.02, height - 0.05, top=False)
    return m


@lru_cache(None)
def bench():
    m = Mesh()
    for x in (-0.8, 0.8):
        m.box('concrete', x, 0, 0, 0.12, 0.45, 0.42)
    for k in range(3):
        m.box('wood', 0, -0.15 + k * 0.15, 0.42, 1.9, 0.11, 0.04)
    for k in range(2):
        m.box('wood', 0, -0.26, 0.62 + k * 0.16, 1.9, 0.03, 0.11)
    return m


@lru_cache(None)
def bin_():
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 0.8, 0.24, sides=8, radius_top=0.27)
    return m


@lru_cache(None)
def bus_shelter():
    """A steel frame with a glass back and sides, a roof and a bench, facing +y (the road)."""
    m = Mesh()
    w, d, h = 4.2, 1.5, 2.5
    for x in (-w / 2, w / 2):
        for y in (-d / 2, d / 2):
            m.box('metal_grey', x, y, 0, 0.08, 0.08, h)
    m.box('metal_grey', 0, 0, h, w + 0.3, d + 0.4, 0.1)
    m.box('shelter_glass', 0, -d / 2, 0.15, w, 0.02, h - 0.25, top=False)
    for x in (-w / 2, w / 2):
        m.box('shelter_glass', x, -0.1, 0.15, 0.02, d - 0.4, h - 0.25, top=False)
    m.merge(bench(), offset=(0, -d / 2 + 0.4, 0))
    return m


@lru_cache(None)
def kiosk(width=3.0, depth=2.4):
    """A small pavilion: dark panels, a glass front with a counter window, a flat roof lip."""
    m = Mesh()
    h = 2.9
    m.box('pavilion_wall', 0, 0, 0, width, depth, h)
    m.box('shop_glass', 0, depth / 2 + 0.01, 0.9, width * 0.8, 0.02, 1.4, top=False)
    m.box('pavilion_wall', 0, 0.2, h, width + 0.4, depth + 0.6, 0.18)
    return m


@lru_cache(None)
def bollard():
    m = Mesh()
    m.prism('paint_yellow', 0, 0, 0, 0.35, 0.16, sides=8, radius_top=0.12)
    return m


@lru_cache(None)
def tree(kind=0, height=11.0, seed=0):
    """A deciduous street tree: a tapering trunk, two limbs and a few lumpy crowns. kind 1 is a
    poplar (tall, narrow), kind 2 a pine (a red-brown trunk, flat dark crowns high up)."""
    m = Mesh()
    if kind == 1:
        m.prism('bark', 0, 0, 0, height * 0.6, 0.22, sides=6, radius_top=0.12)
        for k in range(3):
            m.blob('leaves', 0, 0, height * (0.45 + k * 0.18), 1.6 - k * 0.3, 1.6 - k * 0.3, height * 0.16,
                   detail=1, seed=seed + k)
        return m
    if kind == 2:
        m.prism('bark_pine', 0, 0, 0, height * 0.85, 0.2, sides=6, radius_top=0.1)
        for k in range(3):
            a = seed * 1.7 + k * 2.1
            m.blob('needles', 1.1 * math.cos(a), 1.1 * math.sin(a), height * (0.7 + k * 0.09), 2.2, 2.0, 0.9,
                   detail=1, seed=seed + k)
        return m
    m.prism('bark', 0, 0, 0, height * 0.45, 0.2, sides=6, radius_top=0.14)
    for k in range(2):
        a = seed * 2.3 + k * math.pi
        top = (1.6 * math.cos(a), 1.6 * math.sin(a), height * 0.62)
        m.tube('bark', (0, 0, height * 0.4), top, 0.1, sides=5)
    for k in range(4):
        a = seed * 1.3 + k * math.pi / 2
        r = 1.5 if k else 0.0
        m.blob('leaves', r * math.cos(a), r * math.sin(a), height * (0.68 + 0.06 * (k % 2)),
               height * 0.22, height * 0.22, height * 0.2, detail=1, seed=seed * 7 + k)
    return m


@lru_cache(None)
def bush(seed=0):
    m = Mesh()
    m.blob('leaves', 0, 0, 0.55, 0.9, 0.9, 0.6, detail=1, seed=seed)
    return m


@lru_cache(None)
def swing():
    m = Mesh()
    for x in (-1.2, 1.2):
        m.tube('metal_blue', (x, -0.8, 0), (x, 0, 2.3), 0.04)
        m.tube('metal_blue', (x, 0.8, 0), (x, 0, 2.3), 0.04)
    m.tube('metal_blue', (-1.2, 0, 2.3), (1.2, 0, 2.3), 0.05)
    for x in (-0.5, 0.5):
        m.tube('metal_grey', (x - 0.2, 0, 2.3), (x - 0.2, 0, 0.5), 0.008, sides=3)
        m.tube('metal_grey', (x + 0.2, 0, 2.3), (x + 0.2, 0, 0.5), 0.008, sides=3)
        m.box('wood', x, 0, 0.47, 0.5, 0.2, 0.04)
    return m


@lru_cache(None)
def car_parked(seed=0):
    """A plain box car for a parked row: no brand, no detail, only the bulk of a car."""
    m = Mesh()
    colours = ('car_white', 'car_grey', 'car_dark', 'car_red', 'car_blue')
    paint = colours[seed % len(colours)]
    m.box(paint, 0, 0, 0.3, 1.8, 4.4, 0.7)
    m.box(paint, 0, -0.2, 1.0, 1.6, 2.3, 0.5)
    m.box('car_glass', 0, -0.2, 1.02, 1.62, 2.1, 0.42, top=False)
    for x in (-0.8, 0.8):
        for y in (-1.4, 1.4):
            m.box('tyre', x, y, 0, 0.25, 0.6, 0.6, top=False)
    return m
