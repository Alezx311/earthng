"""The П3 layer of the static map (the document's third queue): the rarer things, the seasons and
what a buyer asks for by hand. Every rule is written next to its function; the data comes first.
"""
import math

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon

import kit
from streets import KERB, MAIN, along, lines_of


def area_of(item):
    try:
        return Polygon(item['xy']).buffer(0)
    except Exception:
        return Polygon()


def centre_of(item):
    xy = item['xy']
    if isinstance(xy[0], (int, float)):
        return float(xy[0]), float(xy[1])
    c = area_of(item).centroid
    return (c.x, c.y) if not c.is_empty else (float(xy[0][0]), float(xy[0][1]))


def edges(poly):
    """Outer edges of a footprint, counter-clockwise, each with its outward normal."""
    ring = list(poly.exterior.coords)
    if not poly.exterior.is_ccw:
        ring = ring[::-1]
    for a, b in zip(ring, ring[1:]):
        L = math.dist(a, b)
        if L < 0.5:
            continue
        dx, dy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        yield a, b, L, dx, dy, dy, -dx


def roofs3(st, f, target, polys, rows, ground, count):
    """Solar panels where OSM maps them on a roof (generator:source=solar, generator:place=roof, or
    a building whose roof:material is solar panels), in rows facing south."""
    rng = st.rng
    spots = [Point(centre_of(i)) for i in f.tagged('generator:source', ('solar',)) if i['tags'].get('generator:place', 'roof') == 'roof']
    for poly, row in zip(polys, rows):
        tags = row.get('tags', {})
        if tags.get('roof:material') != 'solar_panels' and not any(poly.contains(p) for p in spots):
            continue
        xs, ys = np.array(poly.exterior.coords).T
        top = float(ground(xs, ys).min()) + row['height']
        inner = poly.buffer(-1.5)
        if inner.is_empty:
            continue
        x0, y0, x1, y1 = inner.bounds
        n = 0
        for y in np.arange(y0 + 0.6, y1, 2.2):
            for x in np.arange(x0 + 0.9, x1, 1.8):
                if inner.contains(Point(x, y).buffer(0.9)):
                    target.merge(kit.solar_panel(), offset=(float(x), float(y), top))
                    n += 1
        if n:
            count('solar panels', n)


def facades3(st, target, polys, rows, ground, count):
    """Drainpipes down the corners of brick five-storey blocks, houses and low service buildings
    (panel blocks drain inside); a fire ladder up one end wall of each brick five-storey block, from
    2.5 m to the roof, as on khrushchyovkas."""
    for poly, row in zip(polys, rows):
        kind = row['type']
        if kind not in ('brick5', 'house', 'service', 'church', 'modern') or row['height'] < 3:
            continue
        xs, ys = np.array(poly.exterior.coords).T
        base = float(ground(xs, ys).min())
        top = base + row['height']
        sides = list(edges(poly))
        for a, b, L, dx, dy, nx, ny in sides:
            if L < 4:
                continue
            x, y = a[0] + dx * 0.25 + nx * 0.1, a[1] + dy * 0.25 + ny * 0.1
            target.tube('metal_galv', (x, y, base + 0.2), (x, y, top - 0.3), 0.055, sides=6)
            target.tube('metal_galv', (x, y, top - 0.3), (x - nx * 0.1, y - ny * 0.1, top - 0.05), 0.055, sides=6)
            count('drainpipes')
        if kind == 'brick5' and sides:
            a, b, L, dx, dy, nx, ny = min(sides, key=lambda s: s[2] if s[2] > 6 else 1e9)
            if L > 6:
                cx, cy = (a[0] + b[0]) / 2 + nx * 0.25, (a[1] + b[1]) / 2 + ny * 0.25
                for s in (-0.25, 0.25):
                    target.tube('metal_dark', (cx + dx * s, cy + dy * s, base + 2.5), (cx + dx * s, cy + dy * s, top + 0.9), 0.025, sides=4)
                for z in np.arange(base + 2.8, top + 0.9, 0.4):
                    target.tube('metal_dark', (cx - dx * 0.25, cy - dy * 0.25, z), (cx + dx * 0.25, cy + dy * 0.25, z), 0.012, sides=3)
                count('fire ladders')


def murals(st, f, target, polys, rows, ground, count):
    """A mural on the blank end wall of about one in twelve tall blocks, and on any wall where OSM
    maps one (tourism=artwork, artwork_type=mural). Our own subjects, never a copy of a real one."""
    rng = st.rng
    mapped = [Point(centre_of(i)) for i in f.tagged('artwork_type', ('mural', 'mosaic'))]
    k = 0
    for poly, row in zip(polys, rows):
        if row['type'] not in ('panel9', 'tower16', 'brick5') or row['height'] < 12:
            continue
        near = [p for p in mapped if poly.exterior.distance(p) < 4]
        if not near and rng.random() > 0.08:
            continue
        sides = [s for s in edges(poly) if 8 <= s[2] <= 18]
        if not sides:
            continue
        a, b, L, dx, dy, nx, ny = sides[0] if not near else min(sides, key=lambda s: Point(s[0]).distance(near[0]))
        xs, ys = np.array(poly.exterior.coords).T
        base = float(ground(xs, ys).min())
        w = L - 1.6
        h = min(row['height'] - 5, w * 1.6)
        cx, cy = (a[0] + b[0]) / 2 + nx * 0.06, (a[1] + b[1]) / 2 + ny * 0.06
        target.box(f'mural_{k % 3}', cx, cy, base + 3.0, w, 0.01, h, yaw=math.atan2(dy, dx), top=False, tile=max(w, h))
        k += 1
        count('murals')


def monuments(st, f, props, count):
    """historic=memorial/monument and tourism=artwork that is not a wall painting: a granite plinth
    with a stele, an obelisk or an abstract bronze figure, never a copy of the real thing."""
    for item in list(f.tagged('historic', ('memorial', 'monument'))) + list(f.tagged('tourism', ('artwork',))):
        t = item['tags']
        if t.get('artwork_type') in ('mural', 'mosaic', 'graffiti'):
            continue
        if t.get('memorial') in ('plaque', 'blue_plaque', 'stolperstein'):
            continue
        x, y = centre_of(item)
        if not st.square.contains(Point(x, y)):
            continue
        kind = 'artwork' if t.get('tourism') == 'artwork' else t.get('historic')
        props.merge(kit.monument(kind, seed=int(abs(x * 7 + y)) % 5), offset=(x, y, st.height_at((x, y))))
        count('monuments and sculptures')


def landmarks(f, count):
    """Recognisable buildings need a model from licensed photos, made by hand; here they are only
    counted, so the report says which buildings would need one."""
    names = []
    for item in f.areas:
        t = item['tags']
        if t.get('building') and (t.get('historic') or t.get('tourism') == 'attraction' or t.get('heritage')):
            names.append(t.get('name') or t.get('building'))
    if names:
        count('landmarks needing a hand-made model', len(names))
    return names


def street3(st, f, props, paint, forest, count, polys, rows, entrances, job):
    rng = st.rng

    def free(x, y):
        return st.square.contains(Point(x, y)) and not st.blocked(x, y, roads=True)

    # post boxes and bicycle parking where OSM has them, racks by schools and malls by rule
    for item in f.tagged('amenity', ('post_box',)):
        x, y = centre_of(item)
        props.merge(kit.post_box(), offset=(x, y, st.height_at((x, y))), yaw=float(rng.uniform(0, math.tau)))
        count('post boxes')
    racks = [centre_of(i) for i in f.tagged('amenity', ('bicycle_parking',))]
    for poly, row in zip(polys, rows):
        if row['type'] == 'mall' or row.get('tags', {}).get('amenity') in ('school',):
            p = poly.exterior.interpolate(0.1, normalized=True)
            racks.append((p.x + 2.5, p.y + 2.5))
    for item in f.tagged('amenity', ('school', 'kindergarten'), kinds=('areas',)):
        c = area_of(item).representative_point()
        racks.append((c.x, c.y))
    for x, y in racks:
        if free(x, y):
            props.merge(kit.bike_rack(4), offset=(x, y, st.height_at((x, y))), yaw=float(rng.uniform(0, math.pi)))
            count('bicycle racks')
    # cameras on the poles nearest each signalled junction; children signs on roads near schools
    poles = np.array([(p[0], p[1]) for p in st.poles]) if st.poles else np.zeros((0, 2))
    for item in f.tagged('highway', ('traffic_signals',), kinds=('points',)):
        x, y = item['xy']
        if len(poles):
            d = np.hypot(poles[:, 0] - x, poles[:, 1] - y)
            i = int(d.argmin())
            if d[i] < 35:
                px, py = poles[i]
                props.merge(kit.camera(), offset=(float(px), float(py), KERB + 6.2),
                            yaw=math.atan2(y - py, x - px) - math.pi / 2)
                count('cameras')
    schools = [area_of(i) for i in f.tagged('amenity', ('school', 'kindergarten'), kinds=('areas',))]
    for geom, tags, w in st.roads:
        if tags.get('highway') not in MAIN + ('residential', 'living_street', 'unclassified'):
            continue
        for s in schools:
            if s.distance(geom) > 60:
                continue
            d = geom.project(s.centroid)
            for side, dd in ((1, -40), (-1, 40)):
                q = geom.interpolate(min(max(d + dd, 0), geom.length))
                a, b = geom.interpolate(max(0, d + dd - 1)), geom.interpolate(min(geom.length, d + dd + 1))
                ang = math.atan2(b.y - a.y, b.x - a.x)
                nx, ny = -math.sin(ang) * side, math.cos(ang) * side
                x, y = q.x + nx * (w / 2 + 0.6), q.y + ny * (w / 2 + 0.6)
                if st.square.contains(Point(x, y)):
                    props.merge(kit.road_sign('children'), offset=(x, y, KERB), yaw=ang + (0 if side > 0 else math.pi))
                    count('children signs')
            break
    # notices: paper sheets taped round two poles in five, a few on every bus shelter's side
    for x, y, kind, yaw in st.poles:
        if rng.random() > 0.4:
            continue
        r = 0.16 if kind == 'pole' else 0.09
        a = float(rng.uniform(0, math.tau))
        props.box('notice_paper', x + math.cos(a) * r, y + math.sin(a) * r, KERB + float(rng.uniform(1.3, 1.8)),
                  0.22, 0.004, 0.3, yaw=a + math.pi / 2, top=False, tile=1.0)
        count('notices on poles')
    # abandoned things: a shop trolley by supermarkets, tyres and pallets by garages and works
    for item in f.tagged('shop', ('supermarket', 'convenience')):
        if rng.random() > 0.5:
            continue
        x, y = centre_of(item)
        a = float(rng.uniform(0, math.tau))
        x, y = x + math.cos(a) * 6, y + math.sin(a) * 6
        if free(x, y):
            props.merge(kit.shop_trolley(), offset=(x, y, st.height_at((x, y))), yaw=float(rng.uniform(0, math.tau)))
            count('abandoned trolleys')
    for poly, row in zip(polys, rows):
        if row['type'] != 'garage' and row.get('tags', {}).get('building') not in ('industrial', 'warehouse'):
            continue
        for a, b, L, dx, dy, nx, ny in edges(poly):
            if L < 5 or rng.random() > 0.4:
                continue
            x, y = a[0] + dx * L * 0.5 + nx * 1.0, a[1] + dy * L * 0.5 + ny * 1.0
            if not free(x, y):
                continue
            piece = kit.tyre_stack(int(rng.integers(2, 5))) if rng.random() < 0.5 else kit.pallet()
            props.merge(piece, offset=(x, y, st.height_at((x, y))), yaw=float(rng.uniform(0, math.tau)))
            count('tyres and pallets')
    for item in f.tagged('landuse', ('garages', 'industrial'), kinds=('areas',)):
        poly = area_of(item).intersection(st.square)
        for _ in range(int(poly.area / 1500)):
            p = poly.representative_point() if rng.random() < 0.2 else Point(*rng.uniform(poly.bounds[:2], poly.bounds[2:]))
            if poly.contains(p) and free(p.x, p.y):
                props.merge(kit.pallet() if rng.random() < 0.5 else kit.tyre_stack(3), offset=(p.x, p.y, st.height_at((p.x, p.y))),
                            yaw=float(rng.uniform(0, math.tau)))
                count('tyres and pallets')
    # generators by a quarter of the shops' doors, with a cable to the door; ATMs where OSM maps them
    for item in f.points:
        t = item['tags']
        if not t.get('shop') or rng.random() > 0.25:
            continue
        x, y = item['xy']
        gx, gy = x + 2.5, y - 1.5
        if free(gx, gy):
            z = st.height_at((gx, gy))
            props.merge(kit.generator(), offset=(gx, gy, z), yaw=float(rng.uniform(0, math.tau)))
            props.tube('metal_dark', (gx, gy, z + 0.02), (x, y, z + 0.02), 0.012, sides=3)
            count('generators')
    walls = [p.exterior for p in polys]
    for item in f.tagged('amenity', ('atm',), kinds=('points',)):
        p = Point(item['xy'])
        ext = min(walls, key=lambda e: e.distance(p), default=None)
        if ext is None:
            continue
        q = ext.interpolate(ext.project(p))
        if ext.distance(p) < 4:
            vx, vy = p.x - q.x, p.y - q.y
            n = math.hypot(vx, vy)
            if n < 1e-6 or Polygon(ext).contains(p):
                a, b = ext.interpolate(max(0, ext.project(p) - 0.5)), ext.interpolate(min(ext.length, ext.project(p) + 0.5))
                t = math.atan2(b.y - a.y, b.x - a.x)
                vx, vy = (math.sin(t), -math.cos(t)) if ext.is_ccw else (-math.sin(t), math.cos(t))
            else:
                vx, vy = vx / n, vy / n
            props.merge(kit.atm(), offset=(q.x, q.y, st.height_at((q.x, q.y))), yaw=math.atan2(vy, vx) - math.pi / 2)
        else:
            props.merge(kit.atm(), offset=(p.x, p.y, st.height_at((p.x, p.y))))
        count('ATMs')
    # cables across a street: only between buildings that face each other closer than 25 m with
    # shops in them (a centre-of-town thing; rare here)
    shops = [Point(i['xy']) for i in f.points if i['tags'].get('shop')]
    for geom, tags, w in st.roads:
        if tags.get('highway') not in MAIN:
            continue
        for seg in lines_of(geom.intersection(st.square)):
            for p, ang in along(seg, 30, start=15):
                nx, ny = -math.sin(ang), math.cos(ang)
                hits = []
                for s in (-1, 1):
                    ray = LineString([p, (p[0] + nx * s * 25, p[1] + ny * s * 25)])
                    best = None
                    for poly in polys:
                        if poly.intersects(ray):
                            q = ray.intersection(poly.exterior)
                            if not q.is_empty:
                                c = min((pt for pt in getattr(q, 'geoms', [q])), key=lambda pt: Point(p).distance(pt))
                                if best is None or Point(p).distance(c) < Point(p).distance(best):
                                    best = c
                    hits.append(best)
                if all(hits) and any(s.distance(h) < 15 for s in shops for h in hits):
                    props.tube('wire', (hits[0].x, hits[0].y, 7.5), (hits[1].x, hits[1].y, 7.5), 0.01, sides=3)
                    count('cables across the street')
    # leaves: piles and black bags on lawns near trees (late autumn), needles under pines
    trees = [i for i in forest if i['shape'].startswith('tree_')]
    for item in trees:
        x, y, z = item['pos']
        if item['shape'].startswith('tree_2'):
            disc = Point(x, y).buffer(2.2, quad_segs=4)
            paint.flat('forest_floor', disc.difference(st.carriage), z + 0.012, tile=3.0)
            count('needle litter')
            continue
        r = rng.random()
        if r > 0.12:
            continue
        a = float(rng.uniform(0, math.tau))
        px, py = x + math.cos(a) * 3.0, y + math.sin(a) * 3.0
        if not free(px, py):
            continue
        if r < 0.08:
            forest.append({'shape': f'leafpile_{int(rng.integers(0, 2))}', 'pos': (px, py, st.height_at((px, py))),
                           'yaw': float(rng.uniform(0, math.tau)), 'scale': round(float(rng.uniform(0.8, 1.4)), 2)})
            count('leaf piles')
        else:
            forest.append({'shape': 'leafbags_0', 'pos': (px, py, st.height_at((px, py))),
                           'yaw': float(rng.uniform(0, math.tau)), 'scale': 1.0})
            count('leaf bags')
    # what a buyer asks for by hand: checkpoints from the job, none by default
    for spot in job.get('checkpoints', []):
        x, y = spot['x'], spot['y']
        yaw = math.radians(spot.get('heading', 0))
        z = st.height_at((x, y))
        for k in range(-2, 3):
            props.merge(kit.hedgehog(), offset=(x + math.cos(yaw) * k * 2.2, y + math.sin(yaw) * k * 2.2, z), yaw=yaw)
        props.merge(kit.sandbag_wall(3.0, 4), offset=(x - math.sin(yaw) * 3, y + math.cos(yaw) * 3, z), yaw=yaw)
        count('checkpoints (by hand)')


def footpaths(st, at):
    """Walking routes for people in the level: every footway, path and pavement edge, with heights."""
    out = []
    for geom, tags in st.foot:
        for seg in lines_of(geom.intersection(st.square)):
            pts = [(round(x, 2), round(y, 2)) for x, y in seg.coords]
            xs, ys = np.array(pts).T
            zs = at(xs, ys) if callable(at) else np.zeros(len(pts))
            out.append({'kind': tags.get('highway'), 'pts': [[x, y, round(float(z), 2)] for (x, y), z in zip(pts, np.atleast_1d(zs))]})
    for geom, tags, w in st.roads:
        if tags.get('highway') not in MAIN + ('residential',):
            continue
        for s in (-1, 1):
            try:
                side = geom.offset_curve(s * (w / 2 + 1.2))
            except Exception:
                continue
            for seg in lines_of(side.intersection(st.square)):
                pts = [(round(x, 2), round(y, 2)) for x, y in seg.coords]
                if len(pts) < 2:
                    continue
                xs, ys = np.array(pts).T
                zs = at(xs, ys) if callable(at) else np.zeros(len(pts))
                out.append({'kind': 'sidewalk', 'pts': [[x, y, round(float(z), 2)] for (x, y), z in zip(pts, np.atleast_1d(zs))]})
    return out


def winter(st, f, snow, count, polys, entrances):
    """The winter variant's own geometry: drifts ploughed onto the pavement edge of main roads, heaps
    at the ends of car parks and yards, and white salt stains by doors. Lives in its own layer, so the
    summer level leaves it out."""
    rng = st.rng
    for geom, tags, w in st.roads:
        if tags.get('highway') not in MAIN + ('residential',):
            continue
        for seg in lines_of(geom.intersection(st.square)):
            for s in (-1, 1):
                for p, ang in along(seg, 5.5, start=float(rng.uniform(0, 5))):
                    if rng.random() < 0.3:
                        continue
                    nx, ny = -math.sin(ang) * s, math.cos(ang) * s
                    x, y = p[0] + nx * (w / 2 + 0.5), p[1] + ny * (w / 2 + 0.5)
                    if not st.square.contains(Point(x, y)):
                        continue
                    snow.merge(kit.snowdrift(int(rng.integers(0, 3))), offset=(x, y, KERB), yaw=ang,
                               scale=float(rng.uniform(0.8, 1.3)))
                    count('snowdrifts by kerbs')
    for item in f.tagged('amenity', ('parking',), kinds=('areas',)):
        poly = area_of(item).intersection(st.square)
        if poly.is_empty or poly.area < 200:
            continue
        for k in range(max(1, int(poly.area / 800))):
            p = poly.exterior.interpolate(float(rng.uniform(0, 1)), normalized=True) if poly.geom_type == 'Polygon' else poly.representative_point()
            snow.merge(kit.snowdrift(k % 3), offset=(p.x, p.y, 0.0), yaw=float(rng.uniform(0, math.tau)), scale=2.0)
            count('snow heaps')
    for x, y in entrances:
        for _ in range(3):
            a, r = float(rng.uniform(0, math.tau)), float(rng.uniform(0.5, 3.0))
            sx, sy = x + math.cos(a) * r, y + math.sin(a) * r
            blob = Point(sx, sy).buffer(float(rng.uniform(0.3, 0.7)), quad_segs=3)
            snow.flat('salt_stain', blob, 0.03, tile=1.5)
            count('salt stains')
