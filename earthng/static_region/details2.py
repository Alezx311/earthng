"""The П2 layer of the static map (the document's second queue): what makes a district look
lived in when you walk it. Every rule is written next to its function; the data comes first.
"""
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

import kit
from streets import KERB, MAIN, along, lines_of


def area_of(item):
    try:
        return Polygon(item['xy']).buffer(0)
    except Exception:
        return Polygon()


def ground_scatter(st, f, forest, count):
    """Stones, fallen branches and stumps on forest floors; weeds along the foot of fences."""
    rng = st.rng
    woods = unary_union([area_of(i) for i in f.tagged('natural', ('wood', 'scrub'), kinds=('areas',))] +
                        [area_of(i) for i in f.tagged('landuse', ('forest',), kinds=('areas',))]).intersection(st.square)
    hard = [g for g in (getattr(st, 'carriage', None), getattr(st, 'pavement', None)) if g is not None]
    if hard:
        woods = woods.difference(unary_union(hard).buffer(0.5))
    n = int(woods.area / 40)
    if n:
        x0, y0, x1, y1 = woods.bounds
        xs, ys = rng.uniform(x0, x1, n * 2), rng.uniform(y0, y1, n * 2)
        ok = shapely.contains_xy(woods, xs, ys)
        for x, y in list(zip(xs[ok], ys[ok]))[:n]:
            r = rng.random()
            shape = f'stone_{int(rng.integers(0, 3))}' if r < 0.5 else (f'branch_{int(rng.integers(0, 3))}' if r < 0.85 else 'stump_0')
            forest.append({'shape': shape, 'pos': (float(x), float(y), 0.0), 'yaw': float(rng.uniform(0, math.tau)),
                           'scale': round(float(rng.uniform(0.7, 1.5)), 2)})
            count('forest floor pieces')
    for item in f.tagged('barrier', ('fence', 'wall'), kinds=('lines', 'areas')):
        line = LineString(item['xy']).intersection(st.square)
        for seg in lines_of(line):
            for p, ang in along(seg, 1.6, start=float(rng.uniform(0, 1.6))):
                if rng.random() < 0.55:
                    continue
                off = float(rng.uniform(-0.3, 0.3))
                x, y = p[0] - math.sin(ang) * off, p[1] + math.cos(ang) * off
                forest.append({'shape': f'tuft_{int(rng.integers(0, 3))}', 'pos': (x, y, st.height_at((x, y))),
                               'yaw': float(rng.uniform(0, math.tau)), 'scale': round(float(rng.uniform(0.9, 1.6)), 2)})
                count('weeds by fences')


def roads2(st, f, paint, props, count):
    """Bus stop bays painted yellow, potholes on worn service roads, speed bumps near schools and
    kindergartens, oil stains in parking bays, sand and leaves in the gutters of main roads,
    tactile paving at crossing kerbs, cycleways in their red surface."""
    rng = st.rng
    for item in f.tagged('highway', ('bus_stop',), kinds=('points',)):
        p = Point(item['xy'])
        road = min(st.roads, key=lambda r: r[0].distance(p), default=None)
        if road is None or road[0].distance(p) > 25 or not st.square.contains(p):
            continue
        g, _, w = road
        d = g.project(p)
        q = g.interpolate(d)
        a, b = g.interpolate(max(0, d - 1)), g.interpolate(min(g.length, d + 1))
        ang = math.atan2(b.y - a.y, b.x - a.x)
        side = 1 if ((p.x - q.x) * -math.sin(ang) + (p.y - q.y) * math.cos(ang)) > 0 else -1
        nx, ny = -math.sin(ang) * side, math.cos(ang) * side
        cx, cy = q.x + nx * (w / 2 - 1.6), q.y + ny * (w / 2 - 1.6)
        for k in range(-5, 6):
            # a zig-zag of yellow along the stop's 20 m
            x0, y0 = cx + math.cos(ang) * k * 2, cy + math.sin(ang) * k * 2
            off = 0.8 if k % 2 else -0.8
            x1, y1 = cx + math.cos(ang) * (k + 1) * 2 + nx * off, cy + math.sin(ang) * (k + 1) * 2 + ny * off
            x0, y0 = x0 - nx * off, y0 - ny * off
            L = math.dist((x0, y0), (x1, y1))
            paint.box('paint_yellow', (x0 + x1) / 2, (y0 + y1) / 2, 0.014, L, 0.12, 0.006,
                      yaw=math.atan2(y1 - y0, x1 - x0), tile=1.0)
        count('bus stop markings')
    for geom, tags, w in st.roads:
        if tags.get('highway') != 'service':
            continue
        for seg in lines_of(geom.intersection(st.square)):
            for p, ang in along(seg, 14, start=float(rng.uniform(2, 14))):
                if rng.random() < 0.55:
                    continue
                off = float(rng.uniform(-w / 3, w / 3))
                x, y = p[0] - math.sin(ang) * off, p[1] + math.cos(ang) * off
                blob = Point(x, y).buffer(float(rng.uniform(0.25, 0.6)), quad_segs=3)
                paint.flat('pothole', blob, 0.008, tile=1.0)
                count('potholes')
    schools = [area_of(i) for i in f.tagged('amenity', ('school', 'kindergarten'), kinds=('areas',))]
    for geom, tags, w in st.roads:
        if tags.get('highway') not in ('service', 'residential', 'living_street'):
            continue
        near = [s for s in schools if s.distance(geom) < 40]
        if not near:
            continue
        for seg in lines_of(geom.intersection(st.square)):
            d = seg.project(near[0].centroid)
            q = seg.interpolate(d)
            a, b = seg.interpolate(max(0, d - 1)), seg.interpolate(min(seg.length, d + 1))
            ang = math.atan2(b.y - a.y, b.x - a.x)
            props.merge(kit.speed_bump(w), offset=(q.x, q.y, 0.0), yaw=ang + math.pi / 2)
            count('speed bumps')
    for item in f.tagged('amenity', ('parking',), kinds=('areas',)):
        poly = area_of(item).intersection(st.square)
        n = int(poly.area / 60)
        if not n:
            continue
        x0, y0, x1, y1 = poly.bounds
        xs, ys = rng.uniform(x0, x1, n * 2), rng.uniform(y0, y1, n * 2)
        ok = shapely.contains_xy(poly, xs, ys)
        for x, y in list(zip(xs[ok], ys[ok]))[:n]:
            blob = Point(x, y).buffer(float(rng.uniform(0.3, 0.8)), quad_segs=3)
            paint.flat('oil_stain', blob, 0.026, tile=1.0)
            count('oil stains')
    for geom, tags, w in st.roads:
        if tags.get('highway') not in MAIN:
            continue
        for seg in lines_of(geom.intersection(st.square)):
            for s in (-1, 1):
                try:
                    gutter = seg.offset_curve(s * (w / 2 - 0.2))
                except Exception:
                    continue
                for g in lines_of(gutter):
                    for p, ang in along(g, 3.0, start=float(rng.uniform(0, 3))):
                        if rng.random() < 0.6:
                            continue
                        # a ragged drift of leaves against the kerb, not a strip
                        L = float(rng.uniform(0.8, 2.4))
                        pts = []
                        for k in range(9):
                            t = k / 8
                            pts.append((p[0] + math.cos(ang) * (t - 0.5) * L, p[1] + math.sin(ang) * (t - 0.5) * L))
                        blob = LineString(pts).buffer(float(rng.uniform(0.12, 0.3)), quad_segs=2)
                        jitter = shapely.Polygon([(x + rng.uniform(-0.08, 0.08), y + rng.uniform(-0.08, 0.08))
                                                  for x, y in blob.exterior.coords[:-1]]).buffer(0)
                        if not jitter.is_empty:
                            paint.flat('gutter_leaves', jitter, 0.01, tile=1.0)
                        count('gutter leaves')
    for item in f.tagged('highway', ('crossing',), kinds=('points',)):
        p = Point(item['xy'])
        road = min(st.roads, key=lambda r: r[0].distance(p), default=None)
        if road is None or road[0].distance(p) > 5 or road[1].get('highway') not in MAIN + ('residential',):
            continue
        g, _, w = road
        d = g.project(p)
        a, b = g.interpolate(max(0, d - 1)), g.interpolate(min(g.length, d + 1))
        ang = math.atan2(b.y - a.y, b.x - a.x)
        for s in (-1, 1):
            nx, ny = -math.sin(ang) * s, math.cos(ang) * s
            x, y = p.x + nx * (w / 2 + 0.4), p.y + ny * (w / 2 + 0.4)
            paint.box('tactile', x, y, KERB + 0.004, 3.0, 0.6, 0.006, yaw=ang, tile=0.6)
            count('tactile strips')
    for geom, tags in st.foot:
        if tags.get('highway') != 'cycleway':
            continue
        band = geom.buffer(1.0, cap_style=2).intersection(st.square)
        paint.flat('cycle_red', band, KERB + 0.006 if st.height_at(geom.interpolate(0.5, normalized=True).coords[0]) > 0.1 else 0.01,
                   tile=4.0)
        count('cycleways')


def buildings2(st, f, target, props, count, polys, rows, ground, entrances):
    """On roofs: vent shafts, stair exits and aerials; round the block: a concrete apron; on the
    walls of pre-1990 blocks: the yellow gas pipe along the plinth with risers at the ends,
    damp streaks under the gutters, provider boxes by the doors; graffiti on garages and plinths."""
    rng = st.rng
    old = ('panel9', 'tower16', 'brick5')
    for poly, row in zip(polys, rows):
        if row['type'] in ('house',):
            continue
        xs, ys = np.array(poly.exterior.coords).T
        base = float(ground(xs, ys).min())
        top = base + row['height']
        if row['type'] in old + ('modern', 'service', 'mall') and poly.area > 80:
            inner = poly.buffer(-2.0)
            if not inner.is_empty:
                for k in range(max(1, int(poly.area / 400))):
                    x0, y0, x1, y1 = inner.bounds
                    for _ in range(10):
                        x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
                        if inner.contains(Point(x, y)):
                            target.merge(kit.roof_vent(int(rng.integers(0, 3))), offset=(x, y, top), yaw=float(rng.uniform(0, math.tau)))
                            count('roof details')
                            break
        if row['type'] in old + ('modern',):
            apron = poly.buffer(0.8, join_style=2).difference(poly).intersection(st.square)
            apron = apron.difference(st.carriage)
            props.flat('concrete', apron, 0.04, tile=2.0)
            count('aprons')
        ring = list(poly.exterior.coords)
        if not poly.exterior.is_ccw:
            ring = ring[::-1]
        for a, b in zip(ring, ring[1:]):
            L = math.dist(a, b)
            if L < 6:
                continue
            dx, dy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            nx, ny = dy, -dx
            yaw = math.atan2(ny, nx) - math.pi / 2
            if row['type'] in old:
                target.tube('paint_yellow', (a[0] + nx * 0.12, a[1] + ny * 0.12, base + 2.3),
                            (b[0] + nx * 0.12, b[1] + ny * 0.12, base + 2.3), 0.04, sides=5)
                count('gas pipe runs')
                if rng.random() < 0.3:
                    target.merge(kit.gas_riser(), offset=(a[0] + dx * 0.6, a[1] + dy * 0.6, base), yaw=yaw)
                    count('gas risers')
                # damp streaks under the roof's corners and gutters
                for t in (0.15, 0.85):
                    if rng.random() < 0.5:
                        x, y = a[0] + dx * L * t + nx * 0.02, a[1] + dy * L * t + ny * 0.02
                        target.box('damp_streak', x, y, base + 0.3, 1.2, 0.01, row['height'] * 0.6, yaw=math.atan2(dy, dx),
                                   top=False, tile=4.0)
                        count('damp streaks')
            if row['type'] in ('garage', 'service', 'pavilion') or (row['type'] in old and rng.random() < 0.15):
                if rng.random() < 0.5:
                    t = rng.uniform(0.2, 0.8)
                    x, y = a[0] + dx * L * t + nx * 0.03, a[1] + dy * L * t + ny * 0.03
                    target.box(f'graffiti_{int(rng.integers(0, 3))}', x, y, base + 0.2, min(L * 0.5, 4.0), 0.01, 1.4,
                               yaw=math.atan2(dy, dx), top=False, tile=4.0)
                    count('graffiti')
    for (x, y) in entrances:
        p = Point(x, y)
        poly = min(polys, key=lambda q: q.exterior.distance(p), default=None)
        if poly is None or poly.exterior.distance(p) > 3:
            continue
        ext = poly.exterior
        d = ext.project(p)
        q = ext.interpolate(d)
        a, b = ext.interpolate(max(0, d - 0.5)), ext.interpolate(min(ext.length, d + 0.5))
        L = math.dist(a.coords[0], b.coords[0]) or 1
        dx, dy = (b.x - a.x) / L, (b.y - a.y) / L
        nx, ny = (dy, -dx) if ext.is_ccw else (-dy, dx)
        yaw = math.atan2(ny, nx) - math.pi / 2
        base = float(ground(*np.array(ext.coords).T).min())
        target.merge(kit.wall_box(), offset=(q.x + dx * 2.2, q.y + dy * 2.2, base + 2.0), yaw=yaw)
        count('provider boxes')
        if rng.random() < 0.2:
            target.merge(kit.ramp(), offset=(q.x - dx * 2.0 + nx * 0.4, q.y - dy * 2.0 + ny * 0.4, base), yaw=yaw)
            count('ramps')
        if rng.random() < 0.3:
            target.merge(kit.wall_plate('shelter_plate'), offset=(q.x + dx * 1.6, q.y + dy * 1.6, base + 1.6), yaw=yaw)
            count('shelter signs')
        if rng.random() < 0.35:
            props.merge(kit.flower_bed(), offset=(q.x + nx * 3.0 + dx * 3, q.y + ny * 3.0 + dy * 3, 0.0), yaw=yaw)
            count('flower beds')


def yards2(st, f, props, forest, count, polys, rows):
    """Chain-link round pitches; fences and vegetable beds round private houses; a booth by the
    lift barriers; low pipe guards along lawn edges; stumps and half-buried tyres; substations'
    fences; garage rows where land is for garages but OSM has no garages drawn; construction
    sites with cones and barriers."""
    rng = st.rng
    for item in f.tagged('leisure', ('pitch',), kinds=('areas',)):
        poly = area_of(item).intersection(st.square)
        if poly.is_empty or poly.area < 100:
            continue
        for g in getattr(poly, 'geoms', [poly]):
            for p, ang in along(g.exterior, 2.5, start=1.25):
                props.merge(kit.yard_fence_panel(2.5, 3.0, 'metal_green'), offset=(p[0], p[1], 0.0), yaw=ang)
                count('pitch fence panels')
    fenced = [LineString(i['xy']) for i in f.tagged('barrier', ('fence', 'wall', 'hedge'), kinds=('lines', 'areas'))]
    for poly, row in zip(polys, rows):
        if row['type'] != 'house':
            continue
        plot = poly.minimum_rotated_rectangle.buffer(6, join_style=2)
        if any(l.distance(poly) < 8 for l in fenced) or plot.intersects(st.carriage):
            plot = plot.difference(st.carriage.buffer(1))
        for g in getattr(plot, 'geoms', [plot]):
            if g.geom_type != 'Polygon':
                continue
            for p, ang in along(g.exterior, 2.5, start=1.25):
                if poly.buffer(1).contains(Point(p)):
                    continue
                props.merge(kit.yard_fence_panel(2.5, 1.6, 'metal_dark' if row['id'] % 2 else 'metal_green'),
                            offset=(p[0], p[1], 0.0), yaw=ang)
                count('house plot fences')
        c = poly.centroid
        for k in range(2):
            props.merge(kit.garden_bed(), offset=(c.x + 7 + k * 1.6, c.y + 2, 0.0), yaw=0.0)
            count('vegetable beds')
    for item in f.tagged('barrier', ('lift_gate',), kinds=('points',)):
        x, y = item['xy']
        if not st.blocked(x + 3, y, roads=True):
            props.merge(kit.guard_booth(), offset=(x + 3, y, st.height_at((x + 3, y))))
            count('guard booths')
    lawns = st.verge
    for g in getattr(lawns, 'geoms', [lawns]):
        if g.geom_type != 'Polygon' or g.area < 30:
            continue
        if rng.random() < 0.25:
            for p, ang in along(g.exterior, 2.0, start=1.0):
                props.merge(kit.pipe_rail(), offset=(p[0], p[1], KERB), yaw=ang)
                count('lawn pipe guards')
        elif rng.random() < 0.2:
            for p, ang in along(g.exterior, 0.9, start=0.45):
                props.merge(kit.half_tyre(), offset=(p[0], p[1], KERB), yaw=ang)
                count('half-buried tyres')
    for k in range(int(st.square.area / 25000)):
        x, y = rng.uniform(-st.half, st.half), rng.uniform(-st.half, st.half)
        if not st.blocked(x, y, roads=True) and not st._raised.contains(Point(x, y)):
            forest.append({'shape': 'stump_0', 'pos': (float(x), float(y), 0.0), 'yaw': 0.0, 'scale': 1.0})
            count('stumps')
    for item in f.tagged('power', ('substation',), kinds=('areas',)):
        poly = area_of(item).intersection(st.square)
        if poly.is_empty:
            continue
        for g in getattr(poly, 'geoms', [poly]):
            for p, ang in along(g.exterior.buffer(0.5).exterior if g.area < 20 else g.exterior, 2.5, start=1.25):
                props.merge(kit.yard_fence_panel(2.5, 1.8, 'metal_grey'), offset=(p[0], p[1], 0.0), yaw=ang)
                count('substation fences')
    houses = unary_union(polys) if polys else Polygon()
    for item in f.tagged('landuse', ('garages',), kinds=('areas',)):
        poly = area_of(item).intersection(st.square).difference(houses.buffer(2))
        if poly.is_empty or poly.area < 60:
            continue
        rect = poly.minimum_rotated_rectangle
        pts = list(rect.exterior.coords)
        e = max(range(4), key=lambda i: math.dist(pts[i], pts[i + 1]))
        ang = math.atan2(pts[e + 1][1] - pts[e][1], pts[e + 1][0] - pts[e][0])
        c = poly.centroid
        for k in range(-8, 9):
            x, y = c.x + math.cos(ang) * k * 3.2, c.y + math.sin(ang) * k * 3.2
            if poly.buffer(-1.5).contains(Point(x, y)):
                props.box('facade_garage', x, y, 0.0, 3.0, 6.0, 2.6, yaw=ang + math.pi / 2, tile=12.0)
                props.box('roof_metal', x, y, 2.6, 3.1, 6.2, 0.05, yaw=ang + math.pi / 2)
                count('garage boxes (rule)')
    for item in list(f.tagged('landuse', ('construction',), kinds=('areas',))) + list(f.tagged('highway', ('construction',), kinds=('lines',))):
        geom = area_of(item) if item in f.areas else LineString(item['xy']).buffer(4)
        geom = geom.intersection(st.square)
        if geom.is_empty:
            continue
        ring = geom.exterior if geom.geom_type == 'Polygon' else max(geom.geoms, key=lambda g: g.area).exterior
        for p, ang in along(ring, 3.0, start=1.5):
            props.merge(kit.work_barrier() if rng.random() < 0.5 else kit.cone(), offset=(p[0], p[1], st.height_at(p)), yaw=ang)
            count('road works pieces')


def street2(st, f, props, paint, count, polys, rows):
    """Street cabinets by crossings and entrances, billboards along main roads every ~160 m and
    city-lights at stops, vending machines, fountains, planters by shop doors, litter where
    people wait, cracked paving by trees, timetables on shelters."""
    rng = st.rng
    for geom, tags, w in st.roads:
        if tags.get('highway') not in MAIN:
            continue
        for seg in lines_of(geom.intersection(st.square)):
            for p, ang in along(seg, 160, start=float(rng.uniform(30, 120))):
                nx, ny = -math.sin(ang), math.cos(ang)
                s = 1 if rng.random() < 0.5 else -1
                x, y = p[0] + nx * s * (w / 2 + 7), p[1] + ny * s * (w / 2 + 7)
                if not st.blocked(x, y, roads=True):
                    props.merge(kit.billboard(), offset=(x, y, st.height_at((x, y))), yaw=ang)
                    count('billboards')
    for item in f.tagged('highway', ('bus_stop',), kinds=('points',)):
        x, y = item['xy']
        for px, py in ((x + 3.5, y), (x - 3.5, y)):
            if not st.blocked(px, py, roads=True):
                props.merge(kit.citylight(), offset=(px, py, st.height_at((px, py))), yaw=float(rng.uniform(0, 6.28)))
                count('city-lights')
                break
        for _ in range(12):
            a, r = rng.uniform(0, math.tau), rng.uniform(0.5, 4)
            lx, ly = x + math.cos(a) * r, y + math.sin(a) * r
            if not st._carriage.contains(Point(lx, ly)):
                paint.box('litter', lx, ly, st.height_at((lx, ly)) + 0.012, 0.25, 0.25, 0.004, yaw=float(a), tile=0.25)
                count('litter bits')
    for item in f.tagged('highway', ('crossing', 'traffic_signals'), kinds=('points',)):
        if rng.random() < 0.3:
            x, y = item['xy']
            for px, py in ((x + 4, y + 4), (x - 4, y - 4)):
                if not st.blocked(px, py, roads=True) and st.square.contains(Point(px, py)):
                    props.merge(kit.cabinet(), offset=(px, py, st.height_at((px, py))), yaw=float(rng.uniform(0, 6.28)))
                    count('street cabinets')
                    break
    for item in f.tagged('amenity', ('vending_machine',), kinds=('points',)):
        props.merge(kit.vending(), offset=(*item['xy'], st.height_at(item['xy'])), yaw=0.0)
        count('vending machines')
    for item in f.tagged('amenity', ('fountain',), kinds=('points', 'areas')):
        xy = item['xy'] if isinstance(item['xy'][0], (int, float)) else area_of(item).centroid.coords[0]
        props.merge(kit.fountain(), offset=(xy[0], xy[1], st.height_at(xy)))
        count('fountains')
    for item in f.points:
        t = item['tags']
        if not (t.get('shop') or t.get('amenity') in ('cafe', 'pharmacy', 'restaurant')):
            continue
        x, y = item['xy']
        for k in range(2):
            px, py = x + (k * 2 - 1) * 2.2, y + 1.5
            if not st.blocked(px, py, roads=True) and st.square.contains(Point(px, py)):
                props.merge(kit.planter(), offset=(px, py, st.height_at((px, py))))
                count('planters')
    # cracks in old pavements: short zig-zag dark lines, one per ~120 m2
    pav = st.pavement
    n = int(pav.area / 120)
    if n:
        x0, y0, x1, y1 = pav.bounds
        xs, ys = rng.uniform(x0, x1, n * 3), rng.uniform(y0, y1, n * 3)
        ok = shapely.contains_xy(pav, xs, ys)
        for x, y in list(zip(xs[ok], ys[ok]))[:n]:
            ang = float(rng.uniform(0, math.tau))
            pts = [(x, y)]
            for k in range(int(rng.integers(3, 7))):
                ang += float(rng.uniform(-0.7, 0.7))
                step = float(rng.uniform(0.3, 0.8))
                pts.append((pts[-1][0] + math.cos(ang) * step, pts[-1][1] + math.sin(ang) * step))
            crack = LineString(pts).buffer(0.015, quad_segs=1).intersection(pav)
            if not crack.is_empty:
                paint.flat('pothole', crack, 0.006, tile=1.0)
                count('pavement cracks')
