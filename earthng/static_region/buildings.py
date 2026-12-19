"""Buildings from OSM footprints: walls in floor-high facade tiles, flat roofs with parapets,
balcony stacks on the long walls of tall blocks, entrance canopies and a domed church.

A type picks the facade texture and the details (TYPES); the type comes from the tags and the
height, the way a Kyiv district reads: 9-storey panel blocks with balcony stacks, 16-storey
towers, brick five-storey blocks, dark one-storey pavilions, garages and a church.
"""
import math

import numpy as np
from shapely.geometry import Polygon
from shapely.validation import make_valid

from mesh import Mesh, polygons

FLOOR = 2.8
# facade: material, metres a tile covers across and up (one window bay, one floor)
TYPES = {
    'tower16': {'facade': 'facade_panel_tower', 'bay': 3.0, 'plinth': 'plinth_tile', 'balconies': 0.5, 'roof': 'roof_bitumen'},
    'panel9': {'facade': 'facade_panel_9', 'bay': 3.0, 'plinth': 'plinth_tile', 'balconies': 0.5, 'roof': 'roof_bitumen'},
    'brick5': {'facade': 'facade_brick_5', 'bay': 3.2, 'plinth': 'plinth_concrete', 'balconies': 0.34, 'roof': 'roof_bitumen'},
    'modern': {'facade': 'facade_modern', 'bay': 3.4, 'plinth': 'plinth_tile', 'balconies': 0.0, 'roof': 'roof_bitumen'},
    'pavilion': {'facade': 'facade_pavilion', 'bay': 4.0, 'plinth': None, 'balconies': 0.0, 'roof': 'roof_bitumen'},
    'mall': {'facade': 'facade_mall', 'bay': 6.0, 'plinth': None, 'balconies': 0.0, 'roof': 'roof_bitumen'},
    'garage': {'facade': 'facade_garage', 'bay': 3.0, 'plinth': None, 'balconies': 0.0, 'roof': 'roof_metal'},
    'house': {'facade': 'facade_plaster', 'bay': 3.0, 'plinth': 'plinth_concrete', 'balconies': 0.0, 'roof': 'roof_metal'},
    'church': {'facade': 'facade_church', 'bay': 3.0, 'plinth': 'plinth_concrete', 'balconies': 0.0, 'roof': 'roof_metal'},
    'service': {'facade': 'facade_plaster', 'bay': 3.0, 'plinth': 'plinth_concrete', 'balconies': 0.0, 'roof': 'roof_bitumen'},
}


REPEAT = {'pavilion': (2, 0), 'mall': (2, 0), 'garage': (4, 0), 'church': (4, 3)}


def levels_of(tags):
    for key in ('building:levels', 'levels'):
        try:
            return max(1, int(float(tags[key].split(';')[0])))
        except (KeyError, ValueError):
            pass
    return None


def height_of(tags, levels):
    try:
        return float(tags['height'].split()[0].replace(',', '.'))
    except (KeyError, ValueError):
        return levels * FLOOR + 0.6


def type_of(tags, levels, area):
    b = tags.get('building', 'yes')
    if b in ('church', 'chapel', 'cathedral') or tags.get('amenity') == 'place_of_worship':
        return 'church'
    if b in ('garage', 'garages', 'carport'):
        return 'garage'
    if b in ('kiosk',) or tags.get('shop') == 'kiosk':
        return 'pavilion'
    if b in ('retail', 'commercial', 'supermarket') or tags.get('shop'):
        return 'mall' if area > 1500 else 'pavilion'
    if b in ('house', 'detached', 'semidetached_house', 'bungalow', 'shed', 'hut'):
        return 'house'
    if b in ('transformer_tower', 'service', 'industrial', 'warehouse'):
        return 'service'
    if levels >= 12:
        return 'tower16'
    if levels >= 7:
        return 'panel9'
    if levels >= 4:
        return 'brick5' if tags.get('building:material') != 'concrete' else 'panel9'
    if b in ('apartments', 'residential', 'dormitory', 'school', 'kindergarten', 'hospital', 'university'):
        return 'modern' if levels >= 2 else 'service'
    return 'pavilion' if levels <= 1 and area < 600 else 'service'


def default_levels(tags, area):
    b = tags.get('building', 'yes')
    if b in ('garage', 'garages', 'kiosk', 'shed', 'retail', 'carport', 'service', 'transformer_tower'):
        return 1
    if b in ('house', 'detached'):
        return 2
    if b in ('apartments', 'residential'):
        return 9 if area > 600 else 5
    return 1 if area < 300 else 2


def footprint(item):
    pts = item['xy']
    if len(pts) < 4:
        return None
    poly = Polygon(pts, [h for h in item.get('holes', []) if len(h) > 3])
    if not poly.is_valid:
        poly = make_valid(poly)
        parts = polygons(poly)
        if not parts:
            return None
        poly = max(parts, key=lambda p: p.area)
    if poly.area < 4:
        return None
    return poly.simplify(0.15, preserve_topology=True)


def ccw(ring):
    pts = list(ring.coords)[:-1]
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    return pts if area > 0 else pts[::-1]


def build(item, mesh, rng, entrances=(), ground=None, shops=()):
    """One building into mesh. Returns a summary row (type, levels, height, triangles)."""
    poly = footprint(item)
    if poly is None:
        return None
    tags = item['tags']
    if tags.get('building') in ('roof', 'no') or tags.get('location') == 'underground':
        return None
    levels = levels_of(tags) or default_levels(tags, poly.area)
    kind = type_of(tags, levels, poly.area)
    t = TYPES[kind]
    height = height_of(tags, levels)
    base = 0.0
    try:
        base = float(tags.get('min_height', 0))
    except ValueError:
        base = 0.0
    sink = 0.0
    if ground is not None:
        xs, ys = np.array(poly.exterior.coords).T
        hs = ground(xs, ys)
        # the building stands on its lowest corner; the plinth goes down to meet the slope
        base += float(hs.min())
        sink = float(hs.max() - hs.min())
    before = mesh.triangles()
    ring = ccw(poly.exterior)
    floor_h = (height - 0.6) / max(levels, 1) if kind not in ('mall', 'church', 'garage') else height / max(levels, 1)
    # a facade image holds several bays and floors (textures.CATALOG 'tile'): 4 x 3 for blocks,
    # 2 shop fronts for a pavilion, 4 doors for garages, the whole height for a mall's wall
    across, up = REPEAT.get(kind, (4, 3))
    tile = (t['bay'] * across, floor_h * up if up else height)
    plinth = 0.9 if t['plinth'] and kind not in ('pavilion', 'garage') else 0.0
    if sink > 0.05:
        # on a slope: a plinth (or the facade's own lowest band) from below the lowest corner
        for i in range(len(ring)):
            p0, p1 = ring[i], ring[(i + 1) % len(ring)]
            mesh.wall(t['plinth'] or t['facade'], p0, p1, base - 0.3, base + 0.01, tile=(2.0, 1.0))
    u = 0.0
    for i in range(len(ring)):
        p0, p1 = ring[i], ring[(i + 1) % len(ring)]
        length = math.dist(p0, p1)
        if plinth:
            mesh.wall(t['plinth'], p0, p1, base, base + plinth, tile=(2.0, 1.0), u0=u)
        mesh.wall(t['facade'], p0, p1, base + plinth, base + height, tile=tile, u0=u)
        u += length
    for hole in poly.interiors:
        pts = ccw(hole)[::-1]           # a courtyard's walls face inward
        for i in range(len(pts)):
            mesh.wall(t['facade'], pts[i], pts[(i + 1) % len(pts)], base, base + height, tile=tile)
    roof = poly
    shape = tags.get('roof:shape') or ('gabled' if kind == 'house' else 'flat')
    colour = ROOF_COLOUR.get(tags.get('roof:colour', '').lower())
    roof_mat = colour or t['roof']
    if shape in ('gabled', 'hipped', 'half-hipped', 'pyramidal', 'gambrel') and poly.area < 900:
        pitched(mesh, poly, base + height, shape, roof_mat, t['facade'])
    elif shape in ('dome', 'onion', 'round') and poly.area < 900:
        c = poly.centroid
        r = math.sqrt(poly.area / math.pi)
        mesh.flat(roof_mat, roof, base + height, tile=4.0)
        mesh.blob('dome_gold' if shape == 'onion' else roof_mat, c.x, c.y, base + height, r * 0.9, r * 0.9, r * 0.8, detail=2)
    else:
        mesh.flat(roof_mat, roof, base + height, tile=4.0)
        if kind not in ('house', 'garage', 'church') and poly.area > 40:
            parapet(mesh, poly, base + height, 0.6 if levels > 3 else 0.35)
    if kind in ('tower16', 'panel9') and poly.area > 300:
        # a lift and stair housing on the roof
        c = poly.centroid
        mesh.box('facade_plaster', c.x, c.y, base + height, 5.5, 4.0, 2.6, yaw=main_angle(ring), tile=2.0)
    if t['balconies'] and levels >= 4:
        balconies(mesh, ring, base, plinth, floor_h, levels, t['bay'], t['balconies'], rng)
    if kind in ('panel9', 'tower16', 'brick5') and rng.random() < 0.35:
        patches(mesh, ring, base, height, rng)
    for e in entrances:
        canopy(mesh, ring, e, base)
    for k, sp in enumerate(shops):
        storefront(mesh, ring, sp, base, k)
    if kind == 'church':
        dome(mesh, poly, base + height, rng)
    return {'id': item['id'], 'type': kind, 'levels': levels, 'height': round(height, 1),
            'area': round(poly.area), 'triangles': mesh.triangles() - before, 'tags': item['tags']}


ROOF_COLOUR = {'red': 'roof_red', 'brown': 'roof_red', 'green': 'roof_green', 'grey': 'roof_metal', 'gray': 'roof_metal',
               'blue': 'roof_blue', 'darkred': 'roof_red', 'maroon': 'roof_red'}


def pitched(mesh, poly, z, shape, material, wall_material):
    """A pitched roof over the footprint's oriented rectangle: a ridge along the long side
    (gabled: gable walls at the ends; hipped: the ridge shortened, four slopes; pyramidal: an apex)."""
    rect = poly.minimum_rotated_rectangle
    pts = list(rect.exterior.coords)[:4]
    e = max(range(4), key=lambda i: math.dist(pts[i], pts[(i + 1) % 4]))
    a, b = pts[e], pts[(e + 1) % 4]
    c_, d = pts[(e + 2) % 4], pts[(e + 3) % 4]
    length, width = math.dist(a, b), math.dist(b, c_)
    rise = min(width * 0.45, 3.5)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    m1 = ((a[0] + d[0]) / 2, (a[1] + d[1]) / 2)          # the middle of the short side at a
    m2 = ((b[0] + c_[0]) / 2, (b[1] + c_[1]) / 2)
    inset = 0.0 if shape == 'gabled' else (width / 2 if shape != 'pyramidal' else length / 2) * (0.5 if shape == 'half-hipped' else 1)
    r1 = (m1[0] + ux * inset, m1[1] + uy * inset, z + rise)
    r2 = (m2[0] - ux * inset, m2[1] - uy * inset, z + rise)
    A, B, C, D = (a[0], a[1], z), (b[0], b[1], z), (c_[0], c_[1], z), (d[0], d[1], z)
    # orientation: a b c d is counter-clockwise or not; make the slopes face out either way
    ccw = ((b[0] - a[0]) * (c_[1] - a[1]) - (b[1] - a[1]) * (c_[0] - a[0])) > 0
    def tri_or_quad(p, q, r, s=None):
        pts3 = [p, q, r] + ([s] if s else [])
        if not ccw:
            pts3 = pts3[::-1]
        if len(pts3) == 4:
            mesh.quad(material, *pts3, uv=[(x / 3, y / 3) for x, y, _ in pts3])
        else:
            n = np.cross(np.subtract(pts3[1], pts3[0]), np.subtract(pts3[2], pts3[0]))
            n = n / (np.linalg.norm(n) or 1)
            mesh.add(material, pts3, [n] * 3, [(x / 3, y / 3) for x, y, _ in pts3], [(0, 1, 2)])
    tri_or_quad(A, B, r2, r1)                 # the long slope over a-b
    tri_or_quad(C, D, r1, r2)                 # the long slope over c-d
    if inset > 0.01:
        tri_or_quad(B, C, r2)
        tri_or_quad(D, A, r1)
    else:
        # gable walls (in the wall's material)
        for p, q, r in ((B, C, r2), (D, A, r1)):
            pts3 = [p, q, r] if ccw else [q, p, r]
            n = np.cross(np.subtract(pts3[1], pts3[0]), np.subtract(pts3[2], pts3[0]))
            n = n / (np.linalg.norm(n) or 1)
            mesh.add(wall_material, pts3, [n] * 3, [(0, 0), (1, 0), (0.5, 0.4)], [(0, 1, 2)])
    mesh.flat(material, poly, z - 0.02, tile=4.0)      # the ceiling under it, closes the box


def main_angle(ring):
    best, angle = 0, 0.0
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        length = math.hypot(x1 - x0, y1 - y0)
        if length > best:
            best, angle = length, math.atan2(y1 - y0, x1 - x0)
    return angle


def parapet(mesh, poly, z, h):
    inner = poly.buffer(-0.3, join_style=2)
    for part in polygons(inner):
        ring = ccw(part.exterior)[::-1]              # the inner face looks inward
        for i in range(len(ring)):
            mesh.wall('roof_parapet', ring[i], ring[(i + 1) % len(ring)], z, z + h, tile=(2.0, 1.0))
    outer = ccw(poly.exterior)
    for i in range(len(outer)):
        mesh.wall('roof_parapet', outer[i], outer[(i + 1) % len(outer)], z, z + h, tile=(2.0, 1.0))
    top = poly.difference(inner)
    mesh.flat('roof_parapet', top, z + h, tile=1.0)


def balconies(mesh, ring, base, plinth, floor_h, levels, bay, share, rng):
    """Stacks of balconies on walls longer than 12 m: a slab, a front parapet and a glazed top
    half on every floor above the first, in every n-th bay (share of the bays)."""
    every = max(1, round(1 / share))
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 12:
            continue
        dx, dy = (x1 - x0) / length, (y1 - y0) / length
        nx, ny = dy, -dx                      # outward of a counter-clockwise ring
        bays = int(length / bay)
        start = (length - bays * bay) / 2
        offset = int(rng.integers(0, every))
        for k in range(bays):
            if (k + offset) % every or k == 0 or k == bays - 1:
                continue
            along = start + (k + 0.5) * bay
            cx, cy = x0 + dx * along + nx * 0.6, y0 + dy * along + ny * 0.6
            yaw = math.atan2(dy, dx)
            stack = rng.random()
            for f in range(1, levels):
                z = base + plinth + f * floor_h - 0.15
                mesh.box('balcony_slab', cx, cy, z, bay * 0.86, 1.2, 0.14, yaw=yaw)
                fx, fy = cx + nx * 0.58, cy + ny * 0.58
                # each flat chose its own: most Kyiv balconies are glazed, some open with a railing,
                # a few open with a solid front; the top floor's often has a canopy
                kind = rng.random()
                if stack < 0.25:
                    kind = 0.95                          # an open stack, as built
                if kind < 0.65:
                    mesh.box('balcony_front', fx, fy, z + 0.14, bay * 0.86, 0.06, 1.0, yaw=yaw)
                    mesh.box('balcony_glass', fx, fy, z + 1.14, bay * 0.86, 0.04, floor_h - 1.3, yaw=yaw, top=False)
                elif kind < 0.85:
                    mesh.box('balcony_front', fx, fy, z + 0.14, bay * 0.86, 0.06, 1.0, yaw=yaw)
                else:
                    mesh.box('metal_grey', fx, fy, z + 1.1, bay * 0.86, 0.05, 0.05, yaw=yaw)
                    rail(mesh, fx, fy, z + 0.14, bay * 0.86, yaw)
                if f == levels - 1 and rng.random() < 0.5:
                    mesh.box('roof_metal', cx + nx * 0.1, cy + ny * 0.1, z + floor_h - 0.1, bay * 0.9, 1.4, 0.05, yaw=yaw)
                if rng.random() < 0.06:
                    # laundry on a line along an open balcony
                    mesh.box('laundry', fx - nx * 0.3, fy - ny * 0.3, z + 0.9, bay * 0.6, 0.02, 0.6, yaw=yaw, top=False)


def rail(mesh, x, y, z, width, yaw):
    """An open balcony's railing: a cut-out sheet of bars, both sides."""
    c, s = math.cos(yaw), math.sin(yaw)
    a = (x - c * width / 2, y - s * width / 2)
    b = (x + c * width / 2, y + s * width / 2)
    mesh.quad('fence_bars_grey', (a[0], a[1], z), (b[0], b[1], z), (b[0], b[1], z + 1.0), (a[0], a[1], z + 1.0),
              uv=[(0, 1), (1, 1), (1, 0), (0, 0)])
    mesh.quad('fence_bars_grey', (b[0], b[1], z), (a[0], a[1], z), (a[0], a[1], z + 1.0), (b[0], b[1], z + 1.0),
              uv=[(1, 1), (0, 1), (0, 0), (1, 0)])


def patches(mesh, ring, base, height, rng):
    """Insulation put up flat by flat: light plaster rectangles, 1-3 bays by 1-2 floors, a few
    centimetres proud of the wall."""
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 10:
            continue
        dx, dy = (x1 - x0) / L, (y1 - y0) / L
        nx, ny = dy, -dx
        for _ in range(int(rng.integers(0, 4))):
            w = 3.0 * int(rng.integers(1, 4))
            h = 2.8 * int(rng.integers(1, 3))
            t = rng.uniform(w / 2, max(w / 2 + 0.1, L - w / 2))
            z = base + 2.8 * int(rng.integers(1, max(2, int(height / 2.8) - 1)))
            cx, cy = x0 + dx * t + nx * 0.05, y0 + dy * t + ny * 0.05
            mesh.box(rng.choice(['insulation_plaster', 'insulation_peach']), cx, cy, z, w, 0.08, h, yaw=math.atan2(dy, dx), tile=3.0)


def canopy(mesh, ring, point, base):
    """A concrete canopy and a door over an entrance node: the nearest wall, its outward side."""
    px, py = point
    best = None
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 2:
            continue
        t = max(0, min(L, ((px - x0) * (x1 - x0) + (py - y0) * (y1 - y0)) / L))
        qx, qy = x0 + (x1 - x0) * t / L, y0 + (y1 - y0) * t / L
        d = math.hypot(px - qx, py - qy)
        if best is None or d < best[0]:
            best = (d, qx, qy, (x1 - x0) / L, (y1 - y0) / L)
    if best is None or best[0] > 3:
        return
    _, qx, qy, dx, dy = best
    nx, ny = dy, -dx
    yaw = math.atan2(dy, dx)
    mesh.box('door', qx + nx * 0.02, qy + ny * 0.02, base, 1.4, 0.04, 2.2, yaw=yaw, top=False)
    mesh.box('balcony_slab', qx + nx * 0.75, qy + ny * 0.75, base + 2.6, 2.4, 1.5, 0.15, yaw=yaw)
    mesh.box('concrete', qx + nx * 0.9, qy + ny * 0.9, base, 2.4, 1.6, 0.3, yaw=yaw)   # the step


def dome(mesh, poly, z, rng):
    c = poly.centroid
    r = min(5.0, math.sqrt(poly.area) * 0.22)
    mesh.prism('facade_church', c.x, c.y, z, z + r * 1.4, r * 0.75, sides=12)
    mesh.blob('dome_gold', c.x, c.y, z + r * 1.4, r * 0.8, r * 0.8, r * 0.95, detail=2, seed=1)
    mesh.prism('dome_gold', c.x, c.y, z + r * 2.3, z + r * 2.3 + 2.2, 0.08, sides=6)
    mesh.box('dome_gold', c.x, c.y, z + r * 2.3 + 1.5, 0.9, 0.08, 0.08)


def storefront(mesh, ring, point, base, k):
    """A shop on the ground floor: a glazed band on the wall nearest the shop's point and a plain
    signboard above it (a colour, no words or logos)."""
    px, py = point
    best = None
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 5:
            continue
        t = max(3, min(L - 3, ((px - x0) * (x1 - x0) + (py - y0) * (y1 - y0)) / L))
        qx, qy = x0 + (x1 - x0) * t / L, y0 + (y1 - y0) * t / L
        d = math.hypot(px - qx, py - qy)
        if best is None or d < best[0]:
            best = (d, qx, qy, (x1 - x0) / L, (y1 - y0) / L, min(8.0, L - 2))
    if best is None or best[0] > 25:
        return
    _, qx, qy, dx, dy, width = best
    nx, ny = dy, -dx
    yaw = math.atan2(dy, dx)
    mesh.box('shop_glass', qx + nx * 0.04, qy + ny * 0.04, base + 0.35, width, 0.06, 2.6, yaw=yaw, top=False)
    mesh.box('metal_dark', qx + nx * 0.06, qy + ny * 0.06, base + 0.25, width + 0.2, 0.08, 0.1, yaw=yaw)
    mesh.box(f'sign_board_{k % 4}', qx + nx * 0.12, qy + ny * 0.12, base + 3.05, width * 0.9, 0.12, 0.7, yaw=yaw)
