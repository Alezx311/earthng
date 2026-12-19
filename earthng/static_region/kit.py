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
    """One panel of the pedestrian guard rail: two posts and a cut-out sheet of rings (an
    alpha-tested texture, drawn from both sides), not hundreds of tubes."""
    m = Mesh()
    h = 1.05
    for x in (-length / 2, length / 2):
        m.box('metal_grey', x, 0, 0, 0.06, 0.06, h)
    sheet(m, 'rail_rings', length, 0.06, h - 0.02)
    return m


@lru_cache(None)
def yard_fence_panel(length=2.5, height=1.4, paint='metal_blue'):
    """A painted fence of bars round yards and school grounds: posts and a cut-out sheet."""
    m = Mesh()
    for x in (-length / 2, length / 2):
        m.box(paint, x, 0, 0, 0.07, 0.07, height + 0.1)
    sheet(m, 'fence_bars_' + paint.split('_')[1], length, 0.04, height)
    return m


def sheet(m, material, length, z0, z1):
    """A vertical quad along x, its texture covering it once, seen from both sides."""
    a, b = -length / 2, length / 2
    m.quad(material, (a, 0, z0), (b, 0, z0), (b, 0, z1), (a, 0, z1), uv=[(0, 1), (1, 1), (1, 0), (0, 0)])
    m.quad(material, (b, 0, z0), (a, 0, z0), (a, 0, z1), (b, 0, z1), uv=[(1, 1), (0, 1), (0, 0), (1, 0)])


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


TREE_HEIGHT = {0: 12.0, 1: 20.0, 2: 14.0}
TREE_SEEDS = 4


@lru_cache(None)
def tree(kind=0, height=11.0, seed=0):
    """A street tree: a tapering trunk with limbs, and a crown of crossed leaf cards (alpha-tested,
    drawn from both sides) filling an ellipsoid. kind 1 is a poplar (tall, narrow), kind 2 a pine
    (a red-brown trunk, a flat dark crown high up)."""
    import numpy as np
    rng = np.random.default_rng(seed * 31 + kind)
    m = Mesh()
    if kind == 1:
        trunk, crown, leaf, rx, rz, zc = height * 0.55, (0.5, 0.95), 'leaf_card', 1.7, height * 0.33, height * 0.6
    elif kind == 2:
        trunk, crown, leaf, rx, rz, zc = height * 0.8, (0.62, 0.98), 'needle_card', 2.6, height * 0.16, height * 0.8
    else:
        trunk, crown, leaf, rx, rz, zc = height * 0.5, (0.35, 0.98), 'leaf_card', height * 0.27, height * 0.28, height * 0.64
    m.prism('bark_pine' if kind == 2 else 'bark', 0, 0, 0, trunk, 0.06 + height * 0.014, sides=7, radius_top=0.05)
    for k in range(3 if kind != 1 else 2):
        a = rng.uniform(0, 6.283)
        z0 = trunk * rng.uniform(0.55, 0.85)
        top = (rx * 0.6 * np.cos(a), rx * 0.6 * np.sin(a), zc + rz * rng.uniform(-0.1, 0.3))
        m.tube('bark_pine' if kind == 2 else 'bark', (0, 0, z0), top, 0.05 + height * 0.004, sides=5)
    cards = 72 if kind != 1 else 48
    for k in range(cards):
        # a point in the ellipsoid, nearer its skin (where leaves are)
        d = rng.normal(size=3)
        d /= np.linalg.norm(d)
        r = rng.uniform(0.55, 1.0)
        c = np.array([d[0] * rx * r, d[1] * rx * r, zc + d[2] * rz * r])
        size = rng.uniform(1.2, 2.0) * (1.0 if kind != 1 else 0.8) * (height / 12) ** 0.5
        yaw = rng.uniform(0, 6.283)
        tilt = rng.uniform(-0.6, 0.6)
        u = np.array([np.cos(yaw), np.sin(yaw), 0.0]) * size / 2
        v = np.array([-np.sin(yaw) * np.sin(tilt), np.cos(yaw) * np.sin(tilt), np.cos(tilt)]) * size / 2
        cell = int(rng.integers(0, 4))
        u0, v0 = (cell % 2) * 0.5, (cell // 2) * 0.5
        m.quad(leaf, c - u - v, c + u - v, c + u + v, c - u + v,
               uv=[(u0, v0), (u0 + 0.5, v0), (u0 + 0.5, v0 + 0.5), (u0, v0 + 0.5)])
    return m


@lru_cache(None)
def bush(seed=0):
    """A clump of leaf cards near the ground."""
    import numpy as np
    rng = np.random.default_rng(seed + 100)
    m = Mesh()
    for k in range(14):
        c = np.array([rng.uniform(-0.7, 0.7), rng.uniform(-0.7, 0.7), rng.uniform(0.3, 0.9)])
        yaw = rng.uniform(0, 6.283)
        u = np.array([np.cos(yaw), np.sin(yaw), 0]) * 0.6
        v = np.array([0, 0, 0.55])
        cell = int(rng.integers(0, 4))
        u0, v0 = (cell % 2) * 0.5, (cell // 2) * 0.5
        m.quad('leaf_card', c - u - v, c + u - v, c + u + v, c - u + v,
               uv=[(u0, v0), (u0 + 0.5, v0), (u0 + 0.5, v0 + 0.5), (u0, v0 + 0.5)])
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


@lru_cache(None)
def manhole():
    m = Mesh()
    m.prism('iron_cast', 0, 0, 0.0, 0.012, 0.33, sides=12)
    return m


@lru_cache(None)
def drain():
    m = Mesh()
    m.box('iron_grate', 0, 0, 0.0, 0.8, 0.4, 0.01)
    return m


@lru_cache(None)
def crossing_sign():
    """A pole with the square blue pedestrian-crossing sign, facing +y."""
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 2.9, 0.035, sides=6)
    m.box('sign_crossing', 0, 0.05, 2.15, 0.6, 0.02, 0.6, top=False)
    m.box('metal_grey', 0, 0.03, 2.15, 0.6, 0.015, 0.6, top=False)
    return m


@lru_cache(None)
def dumpster(seed=0):
    m = Mesh()
    paint = ('metal_green', 'metal_blue', 'metal_grey')[seed % 3]
    m.box(paint, 0, 0, 0.12, 1.4, 1.0, 1.1)
    m.box('metal_dark', 0, 0, 1.22, 1.45, 1.05, 0.06)
    for x in (-0.55, 0.55):
        for y in (-0.38, 0.38):
            m.box('tyre', x, y, 0, 0.1, 0.1, 0.12, top=False)
    return m


# ---------------------------------------------------------------- П1: roads, yards, entrances

@lru_cache(None)
def guard_rail_w(length=4.0):
    """A highway W-beam guard rail section on two posts."""
    m = Mesh()
    for x in (-length / 2 + 0.1, length / 2 - 0.1):
        m.box('metal_grey', x, -0.1, 0, 0.12, 0.08, 0.75)
    m.box('metal_galv', 0, 0.0, 0.45, length, 0.06, 0.32)
    return m


@lru_cache(None)
def jersey(length=3.0):
    m = Mesh()
    m.box('concrete', 0, 0, 0, length, 0.6, 0.3)
    m.box('concrete', 0, 0, 0.3, length, 0.25, 0.5)
    return m


@lru_cache(None)
def wall_panel(length=3.0, height=2.0, material='wall_concrete'):
    m = Mesh()
    m.box(material, 0, 0, 0, length, 0.2, height, tile=2.0)
    return m


@lru_cache(None)
def hedge(length=2.0):
    m = Mesh()
    m.box('hedge_leaves', 0, 0, 0, length, 0.8, 1.1, tile=1.0)
    return m


@lru_cache(None)
def gate(width=3.5, kind='gate'):
    """A swing gate of bars between two posts, or a red-and-white lift barrier with its box."""
    m = Mesh()
    if kind == 'lift_gate':
        m.box('metal_grey', -width / 2, 0, 0, 0.35, 0.35, 1.0)
        m.box('paint_redwhite', 0.15, 0, 0.9, width, 0.07, 0.07, tile=1.0)
        return m
    for x in (-width / 2, width / 2):
        m.box('metal_dark', x, 0, 0, 0.1, 0.1, 1.9)
    sheet(m, 'fence_bars_dark', width - 0.12, 0.05, 1.75)
    return m


@lru_cache(None)
def bollard_post():
    m = Mesh()
    m.prism('metal_dark', 0, 0, 0, 0.9, 0.07, sides=8)
    m.prism('paint_yellow', 0, 0, 0.75, 0.82, 0.072, sides=8, top=False)
    return m


@lru_cache(None)
def step_block(width=2.0, rise=0.16, run=0.3):
    m = Mesh()
    m.box('concrete', 0, 0, 0, width, run, rise)
    return m


@lru_cache(None)
def slide():
    m = Mesh()
    m.box('metal_blue', -1.2, 0, 0, 0.8, 0.8, 1.3)
    m.box('wood', -1.2, 0, 1.3, 0.9, 0.9, 0.06)
    m.quad('metal_galv', (-0.8, -0.3, 1.3), (-0.8, 0.3, 1.3), (1.2, 0.3, 0.2), (1.2, -0.3, 0.2),
           uv=[(0, 0), (1, 0), (1, 1), (0, 1)])
    for k in range(4):
        m.box('metal_grey', -1.7, 0, 0.3 * k, 0.05, 0.6, 0.04)
    return m


@lru_cache(None)
def sandbox():
    m = Mesh()
    for x, y, sx, sy in ((0, -1.5, 3.2, 0.2), (0, 1.5, 3.2, 0.2), (-1.5, 0, 0.2, 3.2), (1.5, 0, 0.2, 3.2)):
        m.box('wood', x, y, 0, sx, sy, 0.3)
    m.box('sand', 0, 0, 0, 2.8, 2.8, 0.18, tile=1.0)
    return m


@lru_cache(None)
def climber():
    m = Mesh()
    for x in (-1, 1):
        for y in (-0.6, 0.6):
            m.tube('metal_red', (x, y, 0), (x * 0.3, y * 0.3, 2.0), 0.04)
    for z in (0.5, 1.0, 1.5):
        m.tube('metal_red', (-1 + z * 0.35, -0.6 + z * 0.15, z), (1 - z * 0.35, -0.6 + z * 0.15, z), 0.03)
        m.tube('metal_red', (-1 + z * 0.35, 0.6 - z * 0.15, z), (1 - z * 0.35, 0.6 - z * 0.15, z), 0.03)
    return m


@lru_cache(None)
def fitness_bars():
    m = Mesh()
    for x in (-1.0, 0.0, 1.0):
        m.prism('metal_grey', x, 0, 0, 2.3 - abs(x) * 0.4, 0.04, sides=6)
    m.tube('metal_grey', (-1.0, 0, 1.9), (0.0, 0, 2.3), 0.025)
    m.tube('metal_grey', (0.0, 0, 2.3), (1.0, 0, 1.9), 0.025)
    for y in (-0.25, 0.25):
        m.tube('metal_grey', (1.6, y, 1.2), (2.8, y, 1.2), 0.025)
    for x in (1.6, 2.8):
        for y in (-0.25, 0.25):
            m.prism('metal_grey', x, y, 0, 1.2, 0.03, sides=5)
    return m


@lru_cache(None)
def ping_pong():
    m = Mesh()
    m.box('concrete', 0, 0, 0, 0.5, 1.2, 0.7)
    m.box('paint_green_table', 0, 0, 0.7, 2.74, 1.52, 0.06, tile=1.0)
    m.box('metal_grey', 0, 0, 0.76, 0.03, 1.6, 0.15)
    return m


@lru_cache(None)
def goal(width=3.0):
    m = Mesh()
    for x in (-width / 2, width / 2):
        m.prism('metal_white', x, 0, 0, 2.0, 0.04, sides=6)
    m.tube('metal_white', (-width / 2, 0, 2.0), (width / 2, 0, 2.0), 0.04)
    sheet(m, 'net_cutout', width, 0.0, 2.0)
    return m


@lru_cache(None)
def hoop():
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 3.4, 0.06, sides=6)
    m.box('metal_white', 0, 0.35, 2.9, 1.2, 0.04, 0.9)
    m.tube('metal_red', (0, 0.4, 3.05), (0, 0.85, 3.05), 0.012)
    return m


@lru_cache(None)
def mesh_tank():
    """A wire-mesh cage for plastic bottles, next to the bins."""
    m = Mesh()
    for x in (-0.6, 0.6):
        for y in (-0.5, 0.5):
            m.box('metal_green', x, y, 0, 0.05, 0.05, 1.6)
    for side in range(4):
        pass
    m.box('cage_cutout', 0, 0, 0.1, 1.2, 1.0, 1.5, top=False)
    return m


@lru_cache(None)
def lattice_tower(height=28.0):
    """A high-voltage lattice tower: four legs, bracing, three cross arms."""
    m = Mesh()
    b, t = 3.2, 1.0
    legs = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    for sx, sy in legs:
        m.tube('metal_galv', (sx * b, sy * b, 0), (sx * t, sy * t, height), 0.07, sides=4)
    for k in range(7):
        z0, z1 = height * k / 7, height * (k + 1) / 7
        w0, w1 = b + (t - b) * k / 7, b + (t - b) * (k + 1) / 7
        for i in range(4):
            a, c = legs[i], legs[(i + 1) % 4]
            m.tube('metal_galv', (a[0] * w0, a[1] * w0, z0), (c[0] * w1, c[1] * w1, z1), 0.03, sides=3)
    for z, w in ((height * 0.72, 7.5), (height * 0.85, 6.0), (height, 4.0)):
        m.tube('metal_galv', (-w, 0, z), (w, 0, z), 0.08, sides=4)
    return m


@lru_cache(None)
def trolley_pole():
    """A trolleybus wire pole: a steel pole with a bracket arm over the road (+y)."""
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 9.0, 0.13, sides=8, radius_top=0.1)
    return m


@lru_cache(None)
def road_sign(kind):
    """A pole with a sign face (sign_<kind>), facing +y, 2.2 m to the sign's centre."""
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 2.6, 0.035, sides=6)
    w = 0.7 if kind in ('give_way', 'stop', 'speed50', 'no_parking') else 0.6
    m.box(f'sign_{kind}', 0, 0.05, 1.9, w, 0.02, w, top=False)
    m.box('metal_grey', 0, 0.03, 1.9, w, 0.015, w, top=False)
    return m


# ---------------------------------------------------------------- П1: on the wall of a house

@lru_cache(None)
def air_conditioner():
    m = Mesh()
    m.box('ac_white', 0, 0.2, 0, 0.8, 0.3, 0.55)
    m.box('metal_dark', 0, 0.36, 0.08, 0.45, 0.02, 0.4, top=False)
    return m


@lru_cache(None)
def satellite_dish():
    m = Mesh()
    m.tube('metal_grey', (0, 0, 0), (0, 0.4, 0), 0.02)
    m.blob('ac_white', 0, 0.45, 0.05, 0.3, 0.06, 0.3, detail=1)
    m.tube('metal_grey', (0, 0.5, 0.05), (0, 0.75, -0.05), 0.01, sides=3)
    return m


@lru_cache(None)
def window_grate(width=1.4, height=1.5):
    m = Mesh()
    sheet(m, 'grate_cutout', width, 0.0, height)
    return m


@lru_cache(None)
def intercom():
    m = Mesh()
    m.box('intercom_face', 0, 0.03, 1.3, 0.22, 0.05, 0.32)
    return m


@lru_cache(None)
def wall_lamp():
    m = Mesh()
    m.box('metal_dark', 0, 0.1, 0, 0.1, 0.2, 0.05)
    m.box('lamp_glass', 0, 0.22, -0.12, 0.2, 0.15, 0.15)
    return m


@lru_cache(None)
def notice_board():
    m = Mesh()
    m.box('notice_paper', 0, 0.02, 1.2, 0.7, 0.03, 0.5, top=False)
    return m


@lru_cache(None)
def ashtray_bin():
    m = Mesh()
    m.prism('metal_dark', 0, 0, 0, 0.6, 0.18, sides=8)
    m.prism('metal_grey', 0, 0, 0.6, 0.66, 0.2, sides=8)
    return m


@lru_cache(None)
def basement_vent():
    m = Mesh()
    m.box('iron_grate', 0, 0.02, 0.15, 0.5, 0.04, 0.3, top=False)
    return m


@lru_cache(None)
def tyre_bed():
    """A flower bed made of a painted car tyre half dug in."""
    m = Mesh()
    m.prism('tyre_paint', 0, 0, 0, 0.25, 0.36, sides=10)
    m.blob('leaves', 0, 0, 0.28, 0.28, 0.28, 0.08, detail=1)
    return m


@lru_cache(None)
def number_plate(text):
    m = Mesh()
    m.box(f'num_{text}', 0, 0.03, 0, 0.5, 0.03, 0.35, top=False)
    return m


@lru_cache(None)
def tuft(seed=0):
    """A tuft of grass: three crossed cards of the grass cut-out."""
    m = Mesh()
    for k in range(3):
        a = k * math.pi / 3 + seed
        dx, dy = math.cos(a) * 0.3, math.sin(a) * 0.3
        m.quad('grass_cutout', (-dx, -dy, 0), (dx, dy, 0), (dx, dy, 0.35), (-dx, -dy, 0.35),
               uv=[(0, 1), (1, 1), (1, 0), (0, 0)])
    return m


# ---------------------------------------------------------------- П2 pieces

@lru_cache(None)
def stone(seed=0):
    m = Mesh()
    m.blob('stone', 0, 0, 0.08, 0.25, 0.2, 0.15, detail=1, seed=seed + 50)
    return m


@lru_cache(None)
def branch(seed=0):
    m = Mesh()
    m.tube('bark', (-0.8, 0, 0.05), (0.8, 0.1 * seed, 0.06), 0.04, sides=5)
    m.tube('bark', (0.1, 0, 0.05), (0.5, 0.4, 0.05), 0.02, sides=4)
    return m


@lru_cache(None)
def roof_vent(kind=0):
    """On a flat roof: a vent shaft (0), a stair exit with a door (1), a TV antenna mast (2)."""
    m = Mesh()
    if kind == 0:
        m.box('roof_parapet', 0, 0, 0, 1.2, 0.8, 1.4)
        m.box('roof_metal', 0, 0, 1.4, 1.5, 1.1, 0.08)
    elif kind == 1:
        m.box('facade_plaster', 0, 0, 0, 2.6, 2.2, 2.4, tile=2.0)
        m.box('door', 0, 1.11, 0, 0.9, 0.02, 2.0, top=False)
    else:
        m.prism('metal_grey', 0, 0, 0, 4.0, 0.03, sides=5)
        for z in (3.0, 3.5, 3.9):
            m.tube('metal_grey', (-0.6, 0, z), (0.6, 0, z), 0.008, sides=3)
    return m


@lru_cache(None)
def flower_bed(seed=0):
    m = Mesh()
    m.box('concrete', 0, 0, 0, 2.4, 1.2, 0.3)
    m.box('flowers', 0, 0, 0.3, 2.2, 1.0, 0.08, tile=1.0)
    return m


@lru_cache(None)
def garden_bed():
    m = Mesh()
    m.box('dirt', 0, 0, 0, 4.0, 1.2, 0.15, tile=1.0)
    return m


@lru_cache(None)
def cabinet():
    m = Mesh()
    m.box('metal_grey', 0, 0, 0, 0.8, 0.4, 1.3)
    return m


@lru_cache(None)
def billboard():
    """A roadside billboard 6 x 3 m on a single post, a plain poster both sides."""
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 5.5, 0.18, sides=8)
    m.box('metal_dark', 0, 0, 5.0, 6.2, 0.4, 3.2)
    m.box('poster_a', 0, 0.21, 5.1, 6.0, 0.01, 3.0, top=False)
    m.box('poster_b', 0, -0.21, 5.1, 6.0, 0.01, 3.0, top=False)
    return m


@lru_cache(None)
def citylight():
    m = Mesh()
    m.box('metal_dark', 0, 0, 0, 1.3, 0.3, 2.2)
    m.box('poster_a', 0, 0.16, 0.3, 1.2, 0.01, 1.75, top=False)
    return m


@lru_cache(None)
def vending():
    m = Mesh()
    m.box('vending_face', 0, 0, 0, 1.0, 0.8, 1.9)
    return m


@lru_cache(None)
def pipe_rail(length=2.0):
    """A low lawn guard of bent pipes."""
    m = Mesh()
    for x in (-length / 2, length / 2):
        m.tube('metal_green', (x, 0, 0), (x, 0, 0.45), 0.025, sides=5)
    m.tube('metal_green', (-length / 2, 0, 0.45), (length / 2, 0, 0.45), 0.025, sides=5)
    return m


@lru_cache(None)
def cone():
    m = Mesh()
    m.prism('cone_orange', 0, 0, 0, 0.75, 0.18, sides=10, radius_top=0.03)
    m.box('cone_orange', 0, 0, 0, 0.42, 0.42, 0.04)
    return m


@lru_cache(None)
def work_barrier():
    m = Mesh()
    for x in (-0.9, 0.9):
        m.tube('metal_grey', (x, -0.3, 0), (x, 0, 1.0), 0.02)
        m.tube('metal_grey', (x, 0.3, 0), (x, 0, 1.0), 0.02)
    m.box('paint_redwhite', 0, 0, 0.8, 2.0, 0.03, 0.25)
    return m


@lru_cache(None)
def ramp(width=1.2, length=3.0, rise=0.45):
    """A steel ramp with handrails beside an entrance's step."""
    m = Mesh()
    m.quad('metal_galv', (-width / 2, 0, rise), (width / 2, 0, rise), (width / 2, length, 0), (-width / 2, length, 0),
           uv=[(0, 0), (1, 0), (1, 2), (0, 2)])
    for x in (-width / 2, width / 2):
        m.tube('metal_grey', (x, 0, rise + 0.9), (x, length, 0.9), 0.025)
        for y in (0.1, length - 0.1):
            m.tube('metal_grey', (x, y, 0), (x, y, 0.9 + rise * (1 - y / length)), 0.02)
    return m


@lru_cache(None)
def guard_booth():
    m = Mesh()
    m.box('ac_white', 0, 0, 0, 2.0, 2.0, 2.4)
    m.box('shop_glass', 0, 1.01, 1.0, 1.6, 0.02, 1.0, top=False)
    m.box('roof_metal', 0, 0, 2.4, 2.3, 2.3, 0.08)
    return m


@lru_cache(None)
def gas_riser():
    """A yellow gas pipe that comes out of the ground and into the wall."""
    m = Mesh()
    m.tube('paint_yellow', (0, 0.5, 0), (0, 0.5, 1.8), 0.05, sides=6)
    m.tube('paint_yellow', (0, 0.5, 1.8), (0, 0.0, 1.8), 0.05, sides=6)
    m.box('paint_yellow', 0, 0.5, 1.0, 0.3, 0.2, 0.35)
    return m


@lru_cache(None)
def planter():
    m = Mesh()
    m.prism('concrete', 0, 0, 0, 0.6, 0.45, sides=10, radius_top=0.5)
    m.blob('leaves', 0, 0, 0.75, 0.45, 0.45, 0.3, detail=1)
    return m


@lru_cache(None)
def stump(seed=0):
    m = Mesh()
    m.prism('bark', 0, 0, 0, 0.35, 0.25 + 0.05 * seed, sides=7)
    return m


@lru_cache(None)
def half_tyre():
    m = Mesh()
    m.tube('tyre', (-0.3, 0, 0), (-0.25, 0, 0.3), 0.08, sides=5)
    m.tube('tyre', (-0.25, 0, 0.3), (0.25, 0, 0.3), 0.08, sides=5)
    m.tube('tyre', (0.25, 0, 0.3), (0.3, 0, 0), 0.08, sides=5)
    return m


@lru_cache(None)
def speed_bump(width=6.0):
    m = Mesh()
    m.box('paint_yellow', 0, 0, 0, width, 0.5, 0.06)
    return m


@lru_cache(None)
def fountain():
    m = Mesh()
    m.prism('concrete', 0, 0, 0, 0.5, 3.0, sides=16)
    m.prism('water_surface', 0, 0, 0.35, 0.4, 2.8, sides=16)
    m.prism('concrete', 0, 0, 0.4, 1.4, 0.3, sides=8)
    return m


@lru_cache(None)
def wall_box():
    m = Mesh()
    m.box('metal_grey', 0, 0.1, 0, 0.4, 0.2, 0.5)
    return m


@lru_cache(None)
def wall_plate(material):
    m = Mesh()
    m.box(material, 0, 0.02, 0, 0.6, 0.03, 0.4, top=False)
    return m


# ---------------------------------------------------------------- П3

@lru_cache(None)
def solar_panel():
    """One 1.7 x 1.0 m panel on a low frame, tilted 30 degrees towards -y (south when yaw is 0)."""
    m = Mesh()
    t = math.radians(30)
    h = 1.0 * math.sin(t)
    m.quad('solar_cell', (-0.85, -0.5 * math.cos(t), 0.25), (0.85, -0.5 * math.cos(t), 0.25),
           (0.85, 0.5 * math.cos(t), 0.25 + h), (-0.85, 0.5 * math.cos(t), 0.25 + h))
    for x in (-0.75, 0.75):
        m.tube('metal_galv', (x, -0.45, 0), (x, -0.45, 0.25), 0.02, sides=3)
        m.tube('metal_galv', (x, 0.42, 0), (x, 0.42, 0.25 + h), 0.02, sides=3)
    return m


@lru_cache(None)
def monument(kind, seed=0):
    """No copy of any real monument: a granite plinth with a stele (memorial), an obelisk (monument)
    or an abstract bronze figure (artwork)."""
    m = Mesh()
    m.box('granite', 0, 0, 0, 3.2, 3.2, 0.3)
    m.box('granite', 0, 0, 0.3, 2.4, 2.4, 0.3)
    if kind == 'memorial':
        m.box('granite', 0, 0, 0.6, 1.6, 0.4, 2.2)
        m.box('bronze', 0, -0.21, 1.2, 0.9, 0.02, 0.6, top=False)
    elif kind == 'monument':
        m.box('granite', 0, 0, 0.6, 1.4, 1.4, 1.6)
        m.prism('granite', 0, 0, 2.2, 7.5, 0.5, sides=4, radius_top=0.2)
    else:
        m.box('granite', 0, 0, 0.6, 1.2, 1.2, 1.2)
        m.blob('bronze', 0, 0, 2.6, 0.5, 0.45, 0.9, detail=1, seed=seed + 7)
        m.blob('bronze', 0.25, 0.1, 3.6, 0.25, 0.25, 0.3, detail=1, seed=seed + 8)
    return m


@lru_cache(None)
def post_box():
    m = Mesh()
    m.prism('metal_grey', 0, 0, 0, 0.9, 0.04, sides=6)
    m.box('paint_yellow', 0, 0, 0.9, 0.45, 0.3, 0.55)
    m.box('metal_dark', 0, -0.16, 1.3, 0.25, 0.01, 0.03, top=False)
    return m


@lru_cache(None)
def bike_rack(n=4):
    """Sheffield stands, 0.9 m apart along x."""
    m = Mesh()
    for k in range(n):
        x = (k - (n - 1) / 2) * 0.9
        a, b, c, d = (x, -0.35, 0), (x, -0.35, 0.8), (x, 0.35, 0.8), (x, 0.35, 0)
        m.tube('metal_galv', a, b, 0.025, sides=5)
        m.tube('metal_galv', b, c, 0.025, sides=5)
        m.tube('metal_galv', c, d, 0.025, sides=5)
    return m


@lru_cache(None)
def camera():
    """A traffic or CCTV camera on a short arm, for the top of a pole (z is the mount height)."""
    m = Mesh()
    m.tube('metal_grey', (0, 0, 0), (0, 0.6, 0), 0.025, sides=4)
    m.box('metal_white', 0, 0.75, -0.1, 0.14, 0.32, 0.14)
    m.box('metal_dark', 0, 0.92, -0.08, 0.1, 0.01, 0.08, top=False)
    return m


@lru_cache(None)
def shop_trolley():
    m = Mesh()
    m.box('cage_cutout', 0, 0, 0.45, 0.5, 0.85, 0.45)
    for x in (-0.2, 0.2):
        for y in (-0.35, 0.35):
            m.tube('metal_galv', (x, y, 0.08), (x, y, 0.45), 0.012, sides=3)
            m.prism('tyre', x, y, 0.0, 0.08, 0.05, sides=6)
    m.tube('metal_red', (-0.28, 0.45, 0.95), (0.28, 0.45, 0.95), 0.02, sides=4)
    return m


@lru_cache(None)
def pallet():
    m = Mesh()
    for y in (-0.5, 0, 0.5):
        m.box('wood', 0, y, 0, 1.2, 0.1, 0.1)
    for x in (-0.5, -0.25, 0, 0.25, 0.5):
        m.box('wood', x, 0, 0.1, 0.12, 1.0, 0.02)
    return m


@lru_cache(None)
def tyre_stack(n=3):
    m = Mesh()
    for k in range(n):
        m.prism('tyre', 0, 0, k * 0.2, k * 0.2 + 0.19, 0.32, sides=10)
    return m


@lru_cache(None)
def leaf_pile(seed=0):
    m = Mesh()
    m.blob('gutter_leaves', 0, 0, 0.05, 0.9, 0.7, 0.3, detail=1, seed=seed + 30)
    return m


@lru_cache(None)
def leaf_bags(n=3, seed=0):
    m = Mesh()
    for k in range(n):
        m.blob('bag_black', k * 0.55 - 0.5, (k % 2) * 0.2, 0.32, 0.28, 0.26, 0.36, detail=1, seed=seed + k)
    return m


@lru_cache(None)
def generator():
    """A portable petrol generator in an open frame."""
    m = Mesh()
    m.box('generator_body', 0, 0, 0.08, 0.6, 0.45, 0.42)
    for x in (-0.32, 0.32):
        for y in (-0.25, 0.25):
            m.tube('metal_dark', (x, y, 0), (x, y, 0.58), 0.015, sides=3)
    m.tube('metal_dark', (-0.32, -0.25, 0.58), (0.32, -0.25, 0.58), 0.015, sides=3)
    m.tube('metal_dark', (-0.32, 0.25, 0.58), (0.32, 0.25, 0.58), 0.015, sides=3)
    return m


@lru_cache(None)
def atm():
    """A cash machine set into a wall: its face 0.05 m out of the wall (+y out)."""
    m = Mesh()
    m.box('metal_grey', 0, 0.05, 0.75, 0.75, 0.1, 1.15)
    m.box('atm_face', 0, 0.105, 0.85, 0.6, 0.01, 0.9, top=False)
    return m


@lru_cache(None)
def snowdrift(seed=0):
    m = Mesh()
    m.blob('snow_ground', 0, 0, -0.05, 2.4, 0.7, 0.4, detail=2, seed=seed + 60)
    return m


@lru_cache(None)
def hedgehog():
    """Three crossed steel beams, the kind put on roads at checkpoints."""
    m = Mesh()
    for a, b in (((-0.7, -0.7, 0.0), (0.7, 0.7, 1.3)), ((0.7, -0.7, 0.0), (-0.7, 0.7, 1.3)), ((0, -0.9, 0.65), (0, 0.9, 0.65))):
        m.tube('metal_dark', a, b, 0.07, sides=4)
    return m


@lru_cache(None)
def sandbag_wall(length=3.0, rows=4):
    m = Mesh()
    k = 0
    for r in range(rows):
        n = int(length / 0.6)
        for i in range(n):
            x = -length / 2 + 0.3 + i * 0.6 + (0.3 if r % 2 else 0)
            if x > length / 2:
                continue
            m.blob('sandbag', x, 0, 0.12 + r * 0.22, 0.32, 0.22, 0.12, detail=0, seed=k)
            k += 1
    return m
