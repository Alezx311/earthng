"""The П1 layer of the static map (the document's first queue) beyond streets.py: what stands on
roads and yards, on the walls of houses, by the entrances, and on the roads themselves.

Each function takes the Streets of the square (st), the OSM features, the meshes and a counter;
placement follows the data where it has the thing and a rule where it does not, the rules
written down next to each function.
"""
import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

import kit
from streets import KERB, MAIN, along, lines_of


def roads(st, f, paint, props, count):
    """Edge lines on main roads, stop lines at signals, patches on the asphalt, parking bays."""
    rng = st.rng
    for geom, tags, w in st.roads:
        kind = tags.get('highway')
        seg_all = lines_of(geom.intersection(st.square))
        if kind in MAIN and w >= 7:
            for seg in seg_all:
                for s in (-1, 1):
                    edge(paint, seg, s * (w / 2 - 0.35), 0.15)
        # patches: dark rectangles of newer asphalt, more on busy roads
        every = 18 if kind in MAIN else 30
        for seg in seg_all:
            for p, ang in along(seg, every, start=float(rng.uniform(2, every))):
                if rng.random() < 0.5:
                    continue
                off = float(rng.uniform(-w / 3, w / 3))
                x, y = p[0] - math.sin(ang) * off, p[1] + math.cos(ang) * off
                L, W = float(rng.uniform(1.0, 4.0)), float(rng.uniform(0.6, 2.0))
                paint.box('asphalt_patch', x, y, 0.006, L, W, 0.004, yaw=ang + float(rng.normal(0, 0.1)), tile=4.0)
                count('asphalt patches')
    for item in f.tagged('highway', ('traffic_signals',), kinds=('points',)):
        p = Point(item['xy'])
        road = min(st.roads, key=lambda r: r[0].distance(p), default=None)
        if road is None or road[0].distance(p) > 20 or not st.square.contains(p):
            continue
        g, _, w = road
        d = g.project(p)
        for s in (-1, 1):
            q = g.interpolate(min(g.length, max(0, d + s * 12)))
            a, b = g.interpolate(max(0, d - 1)), g.interpolate(min(g.length, d + 1))
            ang = math.atan2(b.y - a.y, b.x - a.x)
            # the stop line across the lanes that come towards the signal
            nx, ny = -math.sin(ang) * s, math.cos(ang) * s
            cx, cy = q.x + nx * w / 4, q.y + ny * w / 4
            paint.box('road_paint', cx, cy, 0.012, 0.4, w / 2 - 0.4, 0.008, yaw=ang, tile=1.0)
            count('stop lines')
    for item in f.tagged('amenity', ('parking',), kinds=('areas',)):
        if item['tags'].get('parking') in ('underground', 'multi-storey'):
            continue
        poly = Polygon(item['xy']).buffer(0).intersection(st.square)
        if poly.is_empty or poly.area < 120:
            continue
        rect = poly.minimum_rotated_rectangle
        pts = list(rect.exterior.coords)
        e = max(range(4), key=lambda i: math.dist(pts[i], pts[i + 1]))
        (x0, y0), (x1, y1) = pts[e], pts[e + 1]
        ang = math.atan2(y1 - y0, x1 - x0)
        L = math.dist(pts[e], pts[e + 1])
        nx, ny = -math.sin(ang), math.cos(ang)
        # two rows of bays 5 m deep along the long side, lines every 2.6 m
        for row in (2.5, -2.5):
            for k in range(int(L / 2.6) + 1):
                t = k * 2.6
                cx = x0 + math.cos(ang) * t + nx * row * (1 if poly.contains(Point(x0 + nx * 3, y0 + ny * 3)) else -1)
                cy = y0 + math.sin(ang) * t + ny * row * (1 if poly.contains(Point(x0 + nx * 3, y0 + ny * 3)) else -1)
                if poly.contains(Point(cx, cy)):
                    paint.box('road_paint', cx, cy, 0.03, 0.12, 4.6, 0.008, yaw=ang, tile=1.0)
                    count('parking bay lines')


def edge(mesh, line, offset, width):
    try:
        shifted = line.offset_curve(offset)
    except Exception:
        return
    for seg in lines_of(shifted):
        coords = list(seg.coords)
        for a, b in zip(coords, coords[1:]):
            L = math.dist(a, b)
            if L < 0.3:
                continue
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            mesh.box('road_paint', (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0.012, L + 0.05, width, 0.008, yaw=ang, tile=1.0)


def steps(st, f, props, count, ground):
    """Stairs where OSM has highway=steps: a flight of concrete steps that climbs as the ground
    does, as wide as tagged (else 2 m), with a handrail."""
    for item in f.tagged('highway', ('steps',), kinds=('lines',)):
        line = LineString(item['xy']).intersection(st.square)
        try:
            width = float(item['tags'].get('width', 2.0))
        except ValueError:
            width = 2.0
        for seg in lines_of(line):
            if seg.length < 1.5:
                continue
            a, b = seg.coords[0], seg.coords[-1]
            za, zb = float(ground(*a)), float(ground(*b))
            rise = abs(zb - za)
            n = max(3, int(max(rise / 0.16, seg.length / 0.33)))
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            for k in range(n):
                t = (k + 0.5) / n
                p = seg.interpolate(t, normalized=True)
                # each step's top at the straight line between the ends' heights (relative to the drape)
                z_line = za + (zb - za) * t
                z_ground = float(ground(p.x, p.y))
                props.box('concrete', p.x, p.y, z_line - z_ground - 0.25, width, seg.length / n + 0.02, 0.4,
                          yaw=ang + math.pi / 2)
            for s in (-1, 1):
                nx, ny = -math.sin(ang) * s * width / 2, math.cos(ang) * s * width / 2
                props.tube('metal_grey', (a[0] + nx, a[1] + ny, 0.95 + za - float(ground(*a))),
                           (b[0] + nx, b[1] + ny, 0.95 + zb - float(ground(*b))), 0.025)
            count('stairs')


def barriers(st, f, props, count):
    """Guard rails, jersey barriers, walls, hedges, gates and lift barriers from OSM; bollards on
    the pavement edge by marked crossings."""
    table = {'guard_rail': (kit.guard_rail_w(), 4.0), 'jersey_barrier': (kit.jersey(), 3.0),
             'wall': (kit.wall_panel(), 3.0), 'retaining_wall': (kit.wall_panel(3.0, 1.2), 3.0),
             'hedge': (kit.hedge(), 2.0)}
    for item in f.tagged('barrier', tuple(table), kinds=('lines', 'areas')):
        piece, step = table[item['tags']['barrier']]
        line = LineString(item['xy']).intersection(st.square)
        for seg in lines_of(line):
            for p, ang in along(seg, step, start=step / 2):
                props.merge(piece, offset=(p[0], p[1], st.height_at(p)), yaw=ang)
                count(item['tags']['barrier'].replace('_', ' ') + ' pieces')
    lines = [LineString(i['xy']) for i in f.tagged('barrier', None, kinds=('lines', 'areas'))
             if i['tags']['barrier'] in ('fence', 'wall', 'hedge')]
    for item in f.tagged('barrier', ('gate', 'swing_gate', 'lift_gate', 'sliding_gate'), kinds=('points',)):
        p = Point(item['xy'])
        if not st.square.contains(p):
            continue
        near = min(lines, key=lambda l: l.distance(p), default=None)
        road = min(st.roads, key=lambda r: r[0].distance(p), default=None)
        ang = 0.0
        if road is not None and road[0].distance(p) < 3:
            g = road[0]
            d = g.project(p)
            a, b = g.interpolate(max(0, d - 1)), g.interpolate(min(g.length, d + 1))
            ang = math.atan2(b.y - a.y, b.x - a.x) + math.pi / 2       # across the road
        elif near is not None:
            d = near.project(p)
            a, b = near.interpolate(max(0, d - 1)), near.interpolate(min(near.length, d + 1))
            ang = math.atan2(b.y - a.y, b.x - a.x)
        kind = 'lift_gate' if item['tags']['barrier'] == 'lift_gate' else 'gate'
        props.merge(kit.gate(3.5, kind), offset=(p.x, p.y, st.height_at((p.x, p.y))), yaw=ang)
        count('gates and barriers')
    for item in f.tagged('barrier', ('bollard',), kinds=('points',)):
        props.merge(kit.bollard_post(), offset=(*item['xy'], st.height_at(item['xy'])))
        count('bollards')
    # rule: three bollards on the pavement edge either side of a marked crossing on a main road
    for item in f.tagged('highway', ('crossing',), kinds=('points',)):
        p = Point(item['xy'])
        road = min(st.roads, key=lambda r: r[0].distance(p), default=None)
        if road is None or road[1].get('highway') not in MAIN or road[0].distance(p) > 5 or not st.square.contains(p):
            continue
        g, _, w = road
        d = g.project(p)
        a, b = g.interpolate(max(0, d - 1)), g.interpolate(min(g.length, d + 1))
        ang = math.atan2(b.y - a.y, b.x - a.x)
        for s in (-1, 1):
            nx, ny = -math.sin(ang) * s, math.cos(ang) * s
            for k in (-1, 1):
                for j in (1, 2):
                    x = p.x + nx * (w / 2 + 0.4) + math.cos(ang) * k * (2.4 + j * 1.3)
                    y = p.y + ny * (w / 2 + 0.4) + math.sin(ang) * k * (2.4 + j * 1.3)
                    if not st.blocked(x, y):
                        props.merge(kit.bollard_post(), offset=(x, y, KERB))
                        count('bollards')


def yards(st, f, props, forest, count, entrances, polys, rows):
    """Playground kit, fitness stations, pitches, waste sites by rule, grass tufts on lawns."""
    rng = st.rng
    for item in f.tagged('leisure', ('playground',), kinds=('areas',)):
        poly = Polygon(item['xy']).buffer(0)
        if not st.square.contains(poly.representative_point()) or poly.area < 20:
            continue
        inner = poly.buffer(-2)
        pieces = [kit.slide(), kit.sandbox(), kit.climber()]
        for k, piece in enumerate(pieces[: 1 + int(poly.area // 150)]):
            for _ in range(15):
                x0, y0, x1, y1 = (inner if not inner.is_empty else poly).bounds
                x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
                if (inner if not inner.is_empty else poly).contains(Point(x, y)):
                    props.merge(piece, offset=(x, y, 0.02), yaw=float(rng.uniform(0, math.tau)))
                    count('playground pieces')
                    break
    for item in f.tagged('leisure', ('fitness_station',), kinds=('points', 'areas')):
        xy = item['xy'] if 'nodes' not in item or isinstance(item['xy'][0], (int, float)) else None
        if xy is None or not isinstance(xy[0], (int, float)):
            xy = Polygon(item['xy']).representative_point().coords[0]
        if st.square.contains(Point(xy)):
            props.merge(kit.fitness_bars(), offset=(xy[0], xy[1], 0.02), yaw=float(rng.uniform(0, math.tau)))
            count('fitness stations')
    for item in f.tagged('sport', ('table_tennis',), kinds=('points',)):
        if st.square.contains(Point(item['xy'])):
            props.merge(kit.ping_pong(), offset=(*item['xy'], 0.02), yaw=float(rng.uniform(0, math.tau)))
            count('table tennis')
    for item in f.tagged('leisure', ('pitch',), kinds=('areas',)):
        poly = Polygon(item['xy']).buffer(0)
        if not st.square.contains(poly.representative_point()) or poly.area < 100:
            continue
        rect = poly.minimum_rotated_rectangle
        pts = list(rect.exterior.coords)
        e = max(range(4), key=lambda i: math.dist(pts[i], pts[i + 1]))
        (x0, y0), (x1, y1) = pts[e], pts[e + 1]
        ang = math.atan2(y1 - y0, x1 - x0)
        c = poly.centroid
        L = math.dist(pts[e], pts[e + 1])
        sport = item['tags'].get('sport', 'soccer')
        for s in (-1, 1):
            x, y = c.x + math.cos(ang) * s * (L / 2 - 1), c.y + math.sin(ang) * s * (L / 2 - 1)
            piece = kit.hoop() if sport == 'basketball' else kit.goal()
            props.merge(piece, offset=(x, y, 0.02), yaw=ang + (math.pi / 2 if s > 0 else -math.pi / 2))
            count('goals and hoops')
    # rule: a waste site (three bins and a bottle cage) for every 3 entrances when OSM has none near
    sites = [i['xy'] if isinstance(i['xy'][0], (int, float)) else Polygon(i['xy']).centroid.coords[0]
             for i in f.tagged('amenity', ('waste_disposal', 'recycling'), kinds=('points', 'areas'))]
    for k, (x, y) in enumerate(entrances):
        if k % 3 or any(math.dist((x, y), s) < 80 for s in sites):
            continue
        a = rng.uniform(0, math.tau)
        for r in range(8, 30, 3):
            px, py = x + math.cos(a) * r, y + math.sin(a) * r
            if not st.blocked(px, py, roads=True):
                for j in range(3):
                    props.merge(kit.dumpster(j + k), offset=(px + math.cos(a + 1.57) * j * 1.6, py + math.sin(a + 1.57) * j * 1.6,
                                                             st.height_at((px, py))), yaw=a)
                props.merge(kit.mesh_tank(), offset=(px + math.cos(a + 1.57) * 5, py + math.sin(a + 1.57) * 5,
                                                     st.height_at((px, py))), yaw=a)
                sites.append((px, py))
                count('waste sites (rule)')
                break
    # grass tufts on lawns and verges, as forest items (no collision), denser at edges
    lawns = unary_union([st.verge] + [Polygon(i['xy']).buffer(0) for i in f.tagged('landuse', ('grass',), kinds=('areas',))]
                        + [Polygon(i['xy']).buffer(0) for i in f.tagged('leisure', ('park',), kinds=('areas',))])
    lawns = lawns.intersection(st.square).difference(st.carriage).difference(st.pavement)
    import shapely
    n = int(lawns.area / 6)
    if n:
        x0, y0, x1, y1 = lawns.bounds
        xs, ys = rng.uniform(x0, x1, n * 2), rng.uniform(y0, y1, n * 2)
        inside = shapely.contains_xy(lawns, xs, ys)
        for x, y in list(zip(xs[inside], ys[inside]))[:n]:
            forest.append({'shape': f'tuft_{int(rng.integers(0, 3))}', 'pos': (float(x), float(y), st.height_at((x, y))),
                           'yaw': float(rng.uniform(0, math.tau)), 'scale': round(float(rng.uniform(0.7, 1.3)), 2)})
        count('grass tufts', min(n, int(inside.sum())))


def walls(st, f, props, count, polys, rows, entrances, ground):
    """On the walls of houses: air conditioners and satellite dishes under windows, grates on the
    ground floor's windows, basement vents along the plinth; at entrances an intercom, a lamp,
    a notice board and an ashtray bin; a number plate at a corner (addr:housenumber)."""
    rng = st.rng
    by_type = {'panel9': (0.06, 0.02), 'tower16': (0.05, 0.015), 'brick5': (0.08, 0.03), 'modern': (0.05, 0.01)}
    for poly, row in zip(polys, rows):
        if row['type'] not in by_type:
            continue
        ac_share, dish_share = by_type[row['type']]
        ring = list(poly.exterior.coords)
        if not poly.exterior.is_ccw:
            ring = ring[::-1]
        xs, ys = np.array(ring).T
        base = float(ground(xs, ys).min()) if ground else 0.0
        floor_h = (row['height'] - 0.6) / max(row['levels'], 1)
        for a, b in zip(ring, ring[1:]):
            L = math.dist(a, b)
            if L < 6:
                continue
            dx, dy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            nx, ny = dy, -dx
            yaw = math.atan2(ny, nx) - math.pi / 2           # kit pieces face +y: turn +y to the outward normal
            bays = int(L / 3.0)
            for k in range(bays):
                t = (k + 0.5) * L / bays
                for fl in range(row['levels']):
                    r = rng.random()
                    z = base + 0.9 + fl * floor_h
                    x, y = a[0] + dx * t, a[1] + dy * t
                    if r < ac_share:
                        props.merge(kit.air_conditioner(), offset=(x + dx * 0.9, y + dy * 0.9, z + 0.1), yaw=yaw)
                        count('air conditioners')
                    elif r < ac_share + dish_share:
                        props.merge(kit.satellite_dish(), offset=(x - dx * 0.9, y - dy * 0.9, z + floor_h * 0.6), yaw=yaw)
                        count('satellite dishes')
                if row['type'] in ('brick5', 'panel9') and rng.random() < 0.25:
                    props.merge(kit.window_grate(), offset=(x + nx * 0.05, y + ny * 0.05, base + 1.2), yaw=yaw)
                    count('window grates')
                if k % 3 == 1:
                    props.merge(kit.basement_vent(), offset=(x + nx * 0.02, y + ny * 0.02, base + 0.05), yaw=yaw)
                    count('basement vents')
    for (x, y) in entrances:
        p = Point(x, y)
        poly = min(polys, key=lambda q: q.exterior.distance(p), default=None)
        if poly is None or poly.exterior.distance(p) > 3:
            continue
        ext = poly.exterior
        d = ext.project(p)
        q = ext.interpolate(d)
        a, b = ext.interpolate(max(0, d - 0.5)), ext.interpolate(min(ext.length, d + 0.5))
        dx, dy = b.x - a.x, b.y - a.y
        L = math.hypot(dx, dy) or 1
        nx, ny = dy / L, -dx / L
        if not ext.is_ccw:
            nx, ny = -nx, -ny
        yaw = math.atan2(ny, nx) - math.pi / 2
        z = float(ground(*np.array(poly.exterior.coords).T).min()) if ground else 0.0
        side = (dx / L, dy / L)
        props.merge(kit.intercom(), offset=(q.x + side[0] * 0.95, q.y + side[1] * 0.95, z), yaw=yaw)
        props.merge(kit.wall_lamp(), offset=(q.x, q.y, z + 2.45), yaw=yaw)
        props.merge(kit.notice_board(), offset=(q.x - side[0] * 1.1, q.y - side[1] * 1.1, z), yaw=yaw)
        props.merge(kit.ashtray_bin(), offset=(q.x + nx * 1.4 + side[0] * 1.5, q.y + ny * 1.4 + side[1] * 1.5, z))
        count('entrance sets')
        if rng.random() < 0.4:
            props.merge(kit.tyre_bed(), offset=(q.x + nx * 2.5 - side[0] * 2.5, q.y + ny * 2.5 - side[1] * 2.5, z))
            count('tyre flower beds')


def house_numbers(st, f, props, count, polys, ground):
    """addr:housenumber on a plate at the corner of the building that faces the nearest road."""
    done = 0
    for item in f.tagged('addr:housenumber', None, kinds=('areas',)):
        num = item['tags']['addr:housenumber'].strip()[:6]
        if not num or not item['tags'].get('building'):
            continue
        poly = Polygon(item['xy']).buffer(0)
        if not st.square.contains(poly.representative_point()):
            continue
        road = min(st.roads, key=lambda r: r[0].distance(poly), default=None)
        if road is None:
            continue
        ext = poly.exterior
        target = road[0].interpolate(road[0].project(poly.centroid))
        d = ext.project(target)
        q = ext.interpolate(d)
        a, b = ext.interpolate(max(0, d - 0.5)), ext.interpolate(min(ext.length, d + 0.5))
        dx, dy = b.x - a.x, b.y - a.y
        L = math.hypot(dx, dy) or 1
        nx, ny = dy / L, -dx / L
        if not ext.is_ccw:
            nx, ny = -nx, -ny
        z = float(ground(*np.array(ext.coords).T).min()) if ground else 0.0
        safe = ''.join(c if c.isalnum() else '_' for c in num)
        props.merge(kit.number_plate(safe), offset=(q.x, q.y, z + 2.9), yaw=math.atan2(ny, nx) - math.pi / 2)
        done += 1
    count('house number plates', done)


def power(st, f, props, count):
    """High-voltage towers where OSM maps them, and their wires along power=line."""
    towers = [i['xy'] for i in f.tagged('power', ('tower',), kinds=('points',))]
    for x, y in towers:
        if abs(x) < st.half and abs(y) < st.half:
            line = min((LineString(l['xy']) for l in f.tagged('power', ('line',), kinds=('lines',))),
                       key=lambda l: l.distance(Point(x, y)), default=None)
            ang = 0.0
            if line is not None:
                d = line.project(Point(x, y))
                a, b = line.interpolate(max(0, d - 2)), line.interpolate(min(line.length, d + 2))
                ang = math.atan2(b.y - a.y, b.x - a.x) + math.pi / 2
            props.merge(kit.lattice_tower(), offset=(x, y, 0.0), yaw=ang)
            count('power towers')
    for item in f.tagged('power', ('line',), kinds=('lines',)):
        pts = [p for p in item['xy']]
        for a, b in zip(pts, pts[1:]):
            if max(abs(a[0]), abs(a[1]), abs(b[0]), abs(b[1])) > st.half + 200:
                continue
            ang = math.atan2(b[1] - a[1], b[0] - a[0])
            nx, ny = -math.sin(ang), math.cos(ang)
            for off, z in ((-7.0, 20.0), (7.0, 20.0), (-6.0, 23.8), (6.0, 23.8), (-4, 28.0), (4, 28.0)):
                prev = None
                L = math.dist(a, b)
                for k in range(13):
                    t = k / 12
                    x, y = a[0] + (b[0] - a[0]) * t + nx * off, a[1] + (b[1] - a[1]) * t + ny * off
                    zz = z - 4 * t * (1 - t) * L / 60
                    if prev:
                        props.tube('wire', prev, (x, y, zz), 0.02, sides=3)
                    prev = (x, y, zz)
            count('power line spans')


def trolley(st, f, props, count):
    """Trolleybus contact wires over roads tagged trolley_wire=yes: two wires per direction,
    hung from span wires between poles on both kerbs every 30 m."""
    for geom, tags, w in st.roads:
        if tags.get('trolley_wire') != 'yes':
            continue
        for seg in lines_of(geom.intersection(st.square)):
            prev = None
            for p, ang in along(seg, 30, start=6):
                nx, ny = -math.sin(ang), math.cos(ang)
                left = (p[0] + nx * (w / 2 + 1.0), p[1] + ny * (w / 2 + 1.0))
                right = (p[0] - nx * (w / 2 + 1.0), p[1] - ny * (w / 2 + 1.0))
                for q in (left, right):
                    if not st.blocked(*q):
                        props.merge(kit.trolley_pole(), offset=(q[0], q[1], KERB))
                props.tube('wire', (*left, 7.6), (*right, 7.6), 0.012, sides=3)
                cur = []
                for off in (-w / 4 - 0.3, -w / 4 + 0.3, w / 4 - 0.3, w / 4 + 0.3):
                    cur.append((p[0] + nx * off, p[1] + ny * off, 6.0 + KERB))
                if prev:
                    for a, b in zip(prev, cur):
                        props.tube('wire', a, b, 0.012, sides=3)
                prev = cur
                count('trolley wire spans')


def signs(st, f, props, count):
    """Give way where a minor road meets a main one, a speed limit where a main road enters the
    square, a bus stop sign at each stop, no parking on main roads by stops."""
    for geom, tags, w in st.roads:
        kind = tags.get('highway')
        if kind not in ('residential', 'service', 'unclassified', 'living_street'):
            continue
        if tags.get('service') in ('parking_aisle', 'driveway'):
            continue
        for end in (geom.coords[0], geom.coords[-1]):
            p = Point(end)
            if not st.square.contains(p):
                continue
            main = [r for r in st.roads if r[1].get('highway') in MAIN and r[0].distance(p) < r[2] / 2 + 3]
            if not main:
                continue
            d = 0.0 if end == geom.coords[0] else geom.length
            back = geom.interpolate(abs(d - 8))
            ang = math.atan2(p.y - back.y, p.x - back.x)
            nx, ny = math.sin(ang), -math.cos(ang)          # the right side of the way in
            x, y = back.x + nx * (w / 2 + 0.7), back.y + ny * (w / 2 + 0.7)
            if not st.blocked(x, y):
                props.merge(kit.road_sign('give_way'), offset=(x, y, KERB), yaw=ang + math.pi / 2)
                count('give way signs')
    for geom, tags, w in st.roads:
        if tags.get('highway') not in MAIN:
            continue
        for end in (geom.coords[0], geom.coords[-1]):
            if abs(end[0]) > st.half + 5 or abs(end[1]) > st.half + 5:
                inside = geom.intersection(st.square)
                for seg in lines_of(inside):
                    p = seg.interpolate(15 if Point(seg.coords[0]).distance(Point(end)) < 60 else seg.length - 15)
                    nx, ny = -1, 0
                    props.merge(kit.road_sign('speed50'), offset=(p.x + (w / 2 + 0.8), p.y, KERB), yaw=0.0)
                    count('speed limit signs')
                    break
    for item in f.tagged('highway', ('bus_stop',), kinds=('points',)):
        x, y = item['xy']
        if not st.blocked(x, y) and st.square.contains(Point(x, y)):
            props.merge(kit.road_sign('bus_stop'), offset=(x, y, st.height_at((x, y))), yaw=0.0)
            count('bus stop signs')


def kiosks(st, f, props, count):
    """A kiosk (MAF) beside four bus stops in ten, back from the kerb, facing the stop."""
    rng = st.rng
    for item in f.tagged('highway', ('bus_stop',), kinds=('points',)):
        if rng.random() > 0.4:
            continue
        x, y = item['xy']
        for r in (6, 8, 10):
            a = rng.uniform(0, math.tau)
            px, py = x + math.cos(a) * r, y + math.sin(a) * r
            if not st.blocked(px, py, roads=True):
                props.merge(kit.kiosk(), offset=(px, py, st.height_at((px, py))), yaw=math.atan2(y - py, x - px) - math.pi / 2)
                count('kiosks by stops')
                break


def bins_near(st, f, props, count):
    """A bin beside each mapped bench and bus stop, and by shop doors."""
    for item in list(f.tagged('amenity', ('bench',), kinds=('points',))) + list(f.tagged('highway', ('bus_stop',), kinds=('points',))):
        x, y = item['xy']
        px, py = x + 1.3, y + 0.4
        if not st.blocked(px, py, roads=True):
            props.merge(kit.bin_(), offset=(px, py, st.height_at((px, py))))
            count('bins')


def cables(st, props, count, polys, rows, ground):
    """Internet provider cables between neighbouring blocks less than 45 m apart, roof to roof."""
    blocks = [(p, r) for p, r in zip(polys, rows) if r['type'] in ('panel9', 'tower16', 'brick5', 'modern')]
    centres = [p.centroid for p, _ in blocks]
    done = set()
    for i, (p, r) in enumerate(blocks):
        near = sorted(range(len(blocks)), key=lambda j: centres[i].distance(centres[j]))[1:3]
        for j in near:
            key = (min(i, j), max(i, j))
            if key in done:
                continue
            q, s = blocks[j]
            if p.distance(q) > 45 or p.distance(q) < 6:
                continue
            done.add(key)
            a = p.exterior.interpolate(p.exterior.project(centres[j]))
            b = q.exterior.interpolate(q.exterior.project(centres[i]))
            za = min(r['height'], s['height']) * 0.5 + (float(ground(a.x, a.y)) if ground else 0)
            zb = min(r['height'], s['height']) * 0.5 + (float(ground(b.x, b.y)) if ground else 0)
            prev = None
            for k in range(9):
                t = k / 8
                pt = (a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t, za + (zb - za) * t - 1.2 * 4 * t * (1 - t))
                if prev:
                    props.tube('wire', prev, pt, 0.01, sides=3)
                prev = pt
            count('cables between blocks')


def water(st, f, ground_mesh, count, ground):
    """Ponds and lakes: a water surface at the lowest ground of the shore, a little lower than the
    land round it (the ground under it is drawn too, so the bed shows through the shallow edge)."""
    import shapely
    found = []
    for item in f.tagged('natural', ('water',), kinds=('areas',)):
        rings = item.get('rings') or [item['xy']]
        try:
            poly = unary_union([Polygon(r).buffer(0) for r in rings if len(r) > 3]).intersection(st.square)
        except Exception:
            continue
        if poly.is_empty or poly.area < 30:
            continue
        xs, ys = np.array(poly.exterior.coords if poly.geom_type == 'Polygon' else
                          [c for g in poly.geoms for c in g.exterior.coords]).T
        level = float(ground(xs, ys).min()) - 0.4
        found.append({'poly': poly, 'z': level})
        count('water surfaces')
    return found


def puddles(st, f, paint, count):
    """Puddles after rain: dark glossy shapes on yard asphalt, parking and dirt (low spots are not
    known from the coarse relief, so by chance, more on worn surfaces)."""
    import shapely
    rng = st.rng
    worn = [Polygon(i['xy']).buffer(0) for i in f.tagged('amenity', ('parking',), kinds=('areas',))]
    worn += [g.buffer(2.5) for g, t, w in st.roads if t.get('highway') == 'service']
    area = unary_union(worn).intersection(st.square) if worn else None
    if area is None or area.is_empty:
        return
    n = int(area.area / 220)
    x0, y0, x1, y1 = area.bounds
    xs, ys = rng.uniform(x0, x1, n * 3), rng.uniform(y0, y1, n * 3)
    ok = shapely.contains_xy(area, xs, ys)
    for x, y in list(zip(xs[ok], ys[ok]))[:n]:
        r = float(rng.uniform(0.6, 2.2))
        blob = Point(x, y).buffer(r, quad_segs=4)
        blob = shapely.affinity.scale(blob, float(rng.uniform(0.6, 1.6)), 1.0)
        paint.flat('puddle', blob, 0.02 + (KERB if st.height_at((x, y)) > 0.1 else 0), tile=2.0)
        count('puddles')


def junk(st, props, count, sites):
    """Now and then an old sofa or a cupboard left by the bins."""
    rng = st.rng
    for (x, y) in sites:
        if rng.random() < 0.3:
            props.box('sofa', x + 2.5, y - 1.5, 0.05, 1.9, 0.85, 0.45, yaw=float(rng.uniform(0, 3)))
            props.box('sofa', x + 2.5, y - 1.85, 0.45, 1.9, 0.2, 0.45, yaw=float(rng.uniform(0, 3)))
            count('old furniture by bins')
