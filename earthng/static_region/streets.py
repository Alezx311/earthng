"""The ground of the square: roads, kerbs, pavements, verges, yards, parks, and what stands on them.

Placed from the data: roads, footways, crossings, traffic signals, bus stops, trees and tree rows,
fences, benches, playgrounds, kiosks. Placed by rule where the data is silent: lamps along every
road, utility poles with wires along the main roads, guard rails at the kerb of main roads, street
trees on wide verges, bushes and trees in yards and parks, benches at entrances.
"""
import math

import numpy as np
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union, linemerge, polygonize

import kit
from mesh import Mesh, polygons

# carriageway width (m) by highway class, when lanes/width are not tagged
WIDTH = {'motorway': 22, 'trunk': 20, 'primary': 16, 'secondary': 12, 'tertiary': 9.5, 'unclassified': 7,
         'residential': 7, 'living_street': 6, 'service': 4.5, 'track': 3.5, 'busway': 7, 'road': 6}
MAIN = ('motorway', 'trunk', 'primary', 'secondary', 'tertiary')
FOOT = ('footway', 'path', 'pedestrian', 'steps', 'cycleway', 'bridleway', 'corridor')
SIDEWALK = 2.8           # pavement along roads with no mapped footway beside them
VERGE = {'primary': 4.0, 'trunk': 4.0, 'secondary': 3.0}
KERB = 0.15


def width_of(tags):
    for key in ('width', 'est_width'):
        try:
            return float(tags[key].split()[0].replace(',', '.'))
        except (KeyError, ValueError):
            pass
    kind = tags.get('highway')
    try:
        lanes = int(tags['lanes'])
        return max(WIDTH.get(kind, 6) * 0.6, lanes * 3.3 + (1.0 if kind in MAIN else 0))
    except (KeyError, ValueError):
        return WIDTH.get(kind, 6)


class Streets:
    def __init__(self, features, half, rng):
        self.f, self.half, self.rng = features, half, rng
        self.square = box(-half, -half, half, half)
        self.roads = []          # (LineString, tags, width)
        self.foot = []
        self.poles = []          # (x, y, kind) of lamps and utility poles, for what hangs on them
        for line in features.lines:
            tags = line['tags']
            kind = tags.get('highway')
            if not kind or len(line['xy']) < 2 or tags.get('area') == 'yes':
                continue
            if tags.get('tunnel') in ('yes', 'building_passage') and kind in FOOT:
                continue
            geom = LineString(line['xy'])
            if not geom.intersects(self.square.buffer(30)):
                continue
            if kind in FOOT:
                self.foot.append((geom, tags))
            elif kind in WIDTH:
                self.roads.append((geom, tags, width_of(tags)))
        self.carriage = unary_union([g.buffer(w / 2, cap_style=2, join_style=1) for g, _, w in self.roads]) \
            if self.roads else Polygon()
        self.carriage = self.carriage.intersection(self.square)
        main = [g.buffer(w / 2 + VERGE.get(t.get('highway'), 0), cap_style=2) for g, t, w in self.roads
                if t.get('highway') in VERGE]
        side = [g.buffer(w / 2 + VERGE.get(t.get('highway'), 0) + SIDEWALK, cap_style=2)
                for g, t, w in self.roads if t.get('highway') in MAIN + ('residential',)]
        self.verge = (unary_union(main).difference(self.carriage) if main else Polygon()).intersection(self.square)
        footways = unary_union([g.buffer(float(t.get('width', 2.4)) / 2 if t.get('width', '').replace('.', '').isdigit()
                                         else 1.3, cap_style=2) for g, t in self.foot]) if self.foot else Polygon()
        walk = unary_union([unary_union(side) if side else Polygon(), footways])
        self.pavement = walk.difference(self.carriage).difference(self.verge).intersection(self.square)
        self.buildings = Polygon()
        self.litter = Mesh()

    def set_buildings(self, polys):
        from shapely.prepared import prep
        self.buildings = unary_union(polys) if polys else Polygon()
        self.pavement = self.pavement.difference(self.buildings)
        self._near_building = prep(self.buildings.buffer(0.5))
        self._near_road = prep(self.carriage.buffer(0.8))
        self._raised = prep(unary_union([self.pavement, self.verge]))
        self._carriage = prep(self.carriage)
        self._inside_building = prep(self.buildings)

    # ------------------------------------------------------------------ surfaces
    def surfaces(self, ground, report, grid=None):
        """The ground: carriageway, raised pavements with kerbs, verges, land use, the rest. grid: cut
        into cells so the relief can bend it (the caller drapes it)."""
        ground.flat('asphalt_road', self.carriage, 0.0, tile=6.0, grid=grid)
        ground.flat('pavement_tiles', self.pavement, KERB, tile=2.0, grid=grid)
        ground.flat('grass_verge', self.verge, KERB, tile=4.0, grid=grid)
        raised = unary_union([self.pavement, self.verge])
        self.kerbs(ground, raised)
        used = unary_union([self.carriage, raised, self.buildings])
        zones = self.landuse()
        for material, area in zones:
            part = area.difference(used).intersection(self.square)
            ground.flat(material, part, 0.02, tile=4.0, grid=grid)
            used = used.union(part)
        rest = self.square.difference(used)
        ground.flat('grass_yard', rest, 0.0, tile=4.0, grid=grid)
        report['surfaces'] = {'carriage_m2': round(self.carriage.area), 'pavement_m2': round(self.pavement.area),
                              'verge_m2': round(self.verge.area), 'buildings_m2': round(self.buildings.area)}

    def kerbs(self, mesh, raised):
        """A kerb stone face where a raised surface meets the road or the yard."""
        for poly in polygons(raised):
            for ring in [poly.exterior] + list(poly.interiors):
                pts = list(ring.coords)
                if ring.is_ccw != (ring is poly.exterior):
                    pts = pts[::-1]
                for a, b in zip(pts, pts[1:]):
                    if math.dist(a, b) < 0.05:
                        continue
                    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                    if abs(mid[0]) > self.half - 0.05 or abs(mid[1]) > self.half - 0.05:
                        continue
                    mesh.wall('kerb', a, b, 0.0, KERB, tile=(1.0, 0.3))

    def landuse(self):
        out = []
        table = (('amenity', ('parking',), 'asphalt_yard'), ('landuse', ('garages',), 'asphalt_yard'),
                 ('leisure', ('playground',), 'playground_rubber'), ('leisure', ('pitch',), 'pitch_rubber'),
                 ('landuse', ('construction', 'brownfield'), 'dirt'), ('natural', ('sand',), 'sand'),
                 ('natural', ('wood', 'scrub'), 'forest_floor'), ('landuse', ('forest',), 'forest_floor'),
                 ('leisure', ('park', 'garden'), 'grass_park'), ('landuse', ('grass', 'recreation_ground', 'meadow'),
                                                                 'grass_park'))
        for key, values, material in table:
            polys = []
            for item in self.f.tagged(key, values, kinds=('areas',)):
                try:
                    rings = item.get('rings') or [item['xy']]
                    p = unary_union([Polygon(r).buffer(0) for r in rings if len(r) > 3])
                    if item.get('holes'):
                        p = p.difference(unary_union([Polygon(h).buffer(0) for h in item['holes'] if len(h) > 3]))
                    polys.append(p)
                except Exception:
                    continue
            if polys:
                out.append((material, unary_union(polys)))
        # service roads inside yards were drawn as carriageway; parking aisles too
        return out

    # ------------------------------------------------------------------ markings
    def markings(self, mesh):
        for geom, tags, w in self.roads:
            kind = tags.get('highway')
            if kind not in MAIN + ('residential',) or w < 6:
                continue
            line = geom.intersection(self.square)
            for seg in lines_of(line):
                if kind in MAIN and tags.get('oneway') != 'yes':
                    dash_line(mesh, seg, 0.0, 0.15, 3.0, 0.0 if kind in ('primary', 'trunk') else 6.0)
                if w >= 12:
                    lanes = max(2, int(w // 3.4))
                    for k in range(1, lanes // 2):
                        off = k * w / lanes
                        for s in (-1, 1):
                            dash_line(mesh, seg, s * off, 0.12, 3.0, 9.0)
        for item in self.f.tagged('highway', ('crossing',), kinds=('points',)):
            p = Point(item['xy'])
            if not self.carriage.contains(p):
                continue
            road = min(self.roads, key=lambda r: r[0].distance(p), default=None)
            if road is None:
                continue
            g, _, w = road
            d = g.project(p)
            a, b = g.interpolate(max(0, d - 1)), g.interpolate(min(g.length, d + 1))
            ang = math.atan2(b.y - a.y, b.x - a.x)
            ux, uy = math.cos(ang), math.sin(ang)
            nx, ny = -uy, ux
            n = int(w / 1.0)
            for k in range(n):
                off = -w / 2 + (k + 0.5) * w / n
                if k % 2:
                    continue
                cx, cy = p.x + nx * off, p.y + ny * off
                mesh.box('road_paint', cx, cy, 0.012, 4.0, 0.5, 0.01, yaw=ang, tile=1.0)

    # ------------------------------------------------------------------ things that stand
    def furniture(self, props, forest, report, entrances):
        counts = {}

        def count(k, n=1):
            counts[k] = counts.get(k, 0) + n
        rng = self.rng
        lamp, pole = kit.street_lamp(), kit.utility_pole()
        for geom, tags, w in self.roads:
            kind = tags.get('highway')
            if kind in ('service', 'track') and tags.get('service') in ('parking_aisle', 'driveway'):
                continue
            spacing = 32 if kind in MAIN else 38
            sides = (-1, 1) if (kind in MAIN and w >= 12) else (1,)
            for seg in lines_of(geom.intersection(self.square)):
                for s in sides:
                    for p, ang in along(seg, spacing, start=spacing * 0.4):
                        nx, ny = -math.sin(ang) * s, math.cos(ang) * s
                        x, y = p[0] + nx * (w / 2 + 0.8), p[1] + ny * (w / 2 + 0.8)
                        if self.blocked(x, y) or self.mapped_lamp_near(x, y):
                            continue
                        props.merge(lamp, offset=(x, y, KERB), yaw=math.atan2(-ny, -nx) - math.pi / 2)
                        self.poles.append((x, y, 'lamp', math.atan2(-ny, -nx) - math.pi / 2))
                        count('lamps')
                if kind in ('primary', 'secondary', 'trunk', 'tertiary'):
                    # utility poles on the far edge of the pavement, strung with wires
                    off = w / 2 + VERGE.get(kind, 0) + SIDEWALK - 0.4
                    prev = None
                    for p, ang in along(seg, 36, start=10):
                        nx, ny = -math.sin(ang), math.cos(ang)
                        x, y = p[0] - nx * off, p[1] - ny * off
                        if self.blocked(x, y):
                            prev = None
                            continue
                        props.merge(pole, offset=(x, y, KERB), yaw=ang)
                        self.poles.append((x, y, 'pole', ang))
                        count('utility poles')
                        if prev:
                            kit.wires(props, prev, (x, y))
                        prev = (x, y)
                if kind in ('primary', 'trunk', 'secondary') and w >= 12:
                    self.guard_rails(props, seg, w, count)
        # mapped things
        for item in self.f.tagged('highway', ('street_lamp',), kinds=('points',)):
            p = Point(item['xy'])
            if not self.square.contains(p):
                continue
            road = min(self.roads, key=lambda r: r[0].distance(p), default=None)
            yaw = 0.0
            if road is not None and road[0].distance(p) < 25:
                q = road[0].interpolate(road[0].project(p))
                yaw = math.atan2(q.y - p.y, q.x - p.x) - math.pi / 2       # the arm (+y) towards the road
            props.merge(lamp, offset=(p.x, p.y, self.height_at((p.x, p.y))), yaw=yaw)
            count('lamps (mapped)')
        for item in self.f.tagged('highway', ('traffic_signals',), kinds=('points',)):
            p = Point(item['xy'])
            road = min(self.roads, key=lambda r: r[0].distance(p), default=None)
            if road is None or road[0].distance(p) > 20 or not self.square.contains(p):
                continue
            g, _, w = road
            d = g.project(p)
            a, b = g.interpolate(max(0, d - 2)), g.interpolate(min(g.length, d + 2))
            ang = math.atan2(b.y - a.y, b.x - a.x)
            for s in (-1, 1):
                nx, ny = -math.sin(ang) * s, math.cos(ang) * s
                x, y = p.x + nx * (w / 2 + 1.0) - math.cos(ang) * s * 8, p.y + ny * (w / 2 + 1.0) - math.sin(ang) * s * 8
                props.merge(kit.traffic_light(min(6.0, w / 2)), offset=(x, y, KERB), yaw=math.atan2(-ny, -nx) - math.pi / 2)
                count('traffic lights')
        for item in self.f.tagged('highway', ('bus_stop',), kinds=('points',)):
            self.at_road(props, item['xy'], kit.bus_shelter(), 1.6, count, 'bus shelters')
        for item in self.f.tagged('amenity', ('bench',), kinds=('points',)):
            self.place(props, item['xy'], kit.bench(), count, 'benches')
        for item in self.f.tagged('amenity', ('waste_basket', 'waste_disposal'), kinds=('points',)):
            self.place(props, item['xy'], kit.bin_(), count, 'bins')
        for item in self.f.tagged('shop', None, kinds=('points',)):
            if item['tags'].get('shop') == 'kiosk' or item['tags'].get('building') == 'kiosk':
                self.place(props, item['xy'], kit.kiosk(), count, 'kiosks')
        for item in self.f.tagged('leisure', ('playground',), kinds=('areas',)):
            poly = Polygon(item['xy']).buffer(0)
            c = poly.representative_point()
            if self.square.contains(c):
                props.merge(kit.swing(), offset=(c.x, c.y, 0.02), yaw=float(rng.random() * math.pi))
                count('swings')
                for k in range(2):
                    q = poly.exterior.interpolate(rng.random() * poly.exterior.length)
                    props.merge(kit.bench(), offset=(q.x, q.y, 0.02), yaw=float(rng.random() * math.tau))
                    count('benches')
        for item in self.f.tagged('barrier', ('fence', 'railing', 'guard_rail'), kinds=('lines', 'areas')):
            line = LineString(item['xy']).intersection(self.square)
            # the paint: a tagged colour, else one of the usual ones, the same along one fence
            colour = item['tags'].get('colour', '')
            paint = {'blue': 'metal_blue', 'green': 'metal_green', 'grey': 'metal_grey', 'gray': 'metal_grey',
                     'black': 'metal_dark'}.get(colour) or ('metal_blue', 'metal_green', 'metal_grey', 'metal_dark')[item['id'] % 4]
            height = 1.4 if item['tags'].get('fence_type') != 'chain_link' else 1.8
            for seg in lines_of(line):
                for p, ang in along(seg, 2.5, start=1.25):
                    props.merge(kit.yard_fence_panel(2.5, height, paint), offset=(p[0], p[1], self.height_at(p)), yaw=ang)
                    count('fence panels')
        for x, y in entrances:
            for k, piece in enumerate((kit.bench(), kit.bin_())):
                a = rng.random() * math.tau
                px, py = x + math.cos(a) * (3 + k), y + math.sin(a) * (3 + k)
                if not self.blocked(px, py, roads=True):
                    props.merge(piece, offset=(px, py, 0.02), yaw=float(rng.random() * math.tau))
                    count('benches' if k == 0 else 'bins')
        # under foot: manholes on the carriageway, drain grates along the kerb of main roads
        for geom, tags, w in self.roads:
            kind = tags.get('highway')
            if kind in ('track',):
                continue
            for seg in lines_of(geom.intersection(self.square)):
                for p, ang in along(seg, 47, start=float(rng.uniform(5, 30))):
                    off = float(rng.uniform(-w / 4, w / 4))
                    props.merge(kit.manhole(), offset=(p[0] - math.sin(ang) * off, p[1] + math.cos(ang) * off, 0.0))
                    count('manholes')
                if kind in MAIN:
                    for s_ in (-1, 1):
                        for p, ang in along(seg, 28, start=12):
                            nx, ny = -math.sin(ang) * s_, math.cos(ang) * s_
                            x, y = p[0] + nx * (w / 2 - 0.25), p[1] + ny * (w / 2 - 0.25)
                            if self._carriage.contains(Point(x, y)):
                                props.merge(kit.drain(), offset=(x, y, 0.0), yaw=ang)
                                count('drain grates')
        # the blue crossing sign on both kerbs of a marked crossing
        for item in self.f.tagged('highway', ('crossing',), kinds=('points',)):
            p = Point(item['xy'])
            if item['tags'].get('crossing') in ('unmarked', 'no') or not self.square.contains(p):
                continue
            road = min(self.roads, key=lambda r: r[0].distance(p), default=None)
            if road is None or road[0].distance(p) > 6 or road[1].get('highway') in ('service',):
                continue
            g, _, w = road
            d = g.project(p)
            a, b = g.interpolate(max(0, d - 1)), g.interpolate(min(g.length, d + 1))
            ang = math.atan2(b.y - a.y, b.x - a.x)
            for s_ in (-1, 1):
                nx, ny = -math.sin(ang) * s_, math.cos(ang) * s_
                x, y = p.x + nx * (w / 2 + 0.6), p.y + ny * (w / 2 + 0.6)
                if not self.blocked(x, y):
                    props.merge(kit.crossing_sign(), offset=(x, y, KERB), yaw=ang + (0 if s_ > 0 else math.pi))
                    count('crossing signs')
        for item in self.f.tagged('amenity', ('waste_disposal', 'recycling'), kinds=('points', 'areas')):
            xy = item['xy'] if item in self.f.points else Polygon(item['xy']).representative_point().coords[0]
            for k in range(3):
                q = (xy[0] + k * 1.6, xy[1])
                if not self.blocked(*q):
                    props.merge(kit.dumpster(k + item['id']), offset=(q[0], q[1], self.height_at(q)), yaw=0.0)
                    count('dumpsters')
        self.trees(forest, count)
        report['furniture'] = counts

    def guard_rails(self, props, seg, w, count):
        crossings = [Point(i['xy']) for i in self.f.tagged('highway', ('crossing', 'traffic_signals'), kinds=('points',))]
        for s in (-1, 1):
            for p, ang in along(seg, 2.5, start=1.25):
                q = Point(p)
                if any(q.distance(c) < 9 for c in crossings):
                    continue
                nx, ny = -math.sin(ang) * s, math.cos(ang) * s
                x, y = p[0] + nx * (w / 2 + 0.35), p[1] + ny * (w / 2 + 0.35)
                if self._carriage.contains(Point(x, y)) or self._inside_building.contains(Point(x, y)):
                    continue
                props.merge(kit.guard_rail_panel(), offset=(x, y, KERB), yaw=ang)
                count('guard rail panels')

    def trees(self, forest, count):
        rng = self.rng
        placed = []

        def plant(x, y, kind=None):
            if abs(x) > self.half or abs(y) > self.half:
                return
            if self.blocked(x, y, roads=True):
                return
            k = kind if kind is not None else int(rng.choice([0, 0, 0, 1, 2]))
            base = kit.TREE_HEIGHT[k]
            h = float(rng.uniform(8, 15)) if k != 1 else float(rng.uniform(16, 24))
            seed = int(rng.integers(0, kit.TREE_SEEDS))
            forest.append({'shape': f'tree_{k}_{seed}', 'pos': (x, y, self.height_at((x, y))),
                           'yaw': float(rng.random() * math.tau), 'scale': round(h / base, 3)})
            placed.append((x, y))
            count('trees')
            # fallen leaves round the trunk, lying flat (December: most of them are down)
            z0 = self.height_at((x, y)) + 0.015
            for _ in range(8):
                a, r = float(rng.uniform(0, math.tau)), float(rng.uniform(0.5, 3.5))
                lx, ly = x + r * math.cos(a), y + r * math.sin(a)
                if self._carriage.contains(Point(lx, ly)):
                    continue
                sz, yaw = float(rng.uniform(0.4, 0.8)), float(rng.uniform(0, math.tau))
                c, s_ = math.cos(yaw) * sz / 2, math.sin(yaw) * sz / 2
                cell = int(rng.integers(0, 4))
                u0, v0 = (cell % 2) * 0.5, (cell // 2) * 0.5
                zz = self.height_at((lx, ly)) + 0.015
                self.litter.quad('leaf_card', (lx - c + s_, ly - s_ - c, zz), (lx + c + s_, ly + s_ - c, zz),
                                 (lx + c - s_, ly + s_ + c, zz), (lx - c - s_, ly - s_ + c, zz),
                                 uv=[(u0, v0), (u0 + 0.5, v0), (u0 + 0.5, v0 + 0.5), (u0, v0 + 0.5)])
        for item in self.f.tagged('natural', ('tree',), kinds=('points',)):
            leaf = item['tags'].get('leaf_type')
            plant(*item['xy'], kind=2 if leaf == 'needleleaved' else None)
        for item in self.f.tagged('natural', ('tree_row',), kinds=('lines',)):
            for p, _ in along(LineString(item['xy']), 8, start=4):
                plant(*p)
        # street trees on wide verges
        for poly in polygons(self.verge):
            if poly.area < 50:
                continue
            for p, _ in along(poly.exterior, 11, start=5):
                q = Point(p)
                inner = poly.buffer(-1.2)
                if not inner.is_empty and inner.contains(q):
                    plant(*p)
        # parks, woods and yards: scattered by density, with bushes
        dense = []
        for key, values, every in (('natural', ('wood',), 60), ('landuse', ('forest',), 60), ('leisure', ('park',), 150),
                                   ('landuse', ('grass',), 400)):
            for item in self.f.tagged(key, values, kinds=('areas',)):
                dense.append((Polygon(item['xy']).buffer(0), every))
        yards = self.square.difference(unary_union([self.carriage, self.pavement, self.verge,
                                                    self.buildings.buffer(5)]))
        dense.append((yards, 420))
        from shapely.prepared import prep
        for poly, every in dense:
            poly = poly.intersection(self.square)
            inside = prep(poly)
            n = int(poly.area / every)
            if n <= 0:
                continue
            minx, miny, maxx, maxy = poly.bounds
            tries = 0
            while n > 0 and tries < n * 20:
                tries += 1
                x, y = rng.uniform(minx, maxx), rng.uniform(miny, maxy)
                if not inside.contains(Point(x, y)):
                    continue
                if any((x - a) ** 2 + (y - b) ** 2 < 16 for a, b in placed[-400:]):
                    continue
                if rng.random() < 0.25:
                    forest.append({'shape': f'bush_{int(rng.integers(0, 4))}', 'pos': (x, y, 0.0),
                                   'yaw': float(rng.random() * math.tau), 'scale': round(float(rng.uniform(0.7, 1.4)), 3)})
                    count('bushes')
                else:
                    plant(x, y)
                n -= 1

    # ------------------------------------------------------------------ helpers
    def mapped_lamp_near(self, x, y, radius=25):
        if not hasattr(self, '_lamps'):
            self._lamps = [i['xy'] for i in self.f.tagged('highway', ('street_lamp',), kinds=('points',))]
        return any((x - a) ** 2 + (y - b) ** 2 < radius * radius for a, b in self._lamps)

    def height_at(self, p):
        return KERB if self._raised.contains(Point(p)) else 0.0

    def blocked(self, x, y, roads=False):
        if abs(x) > self.half or abs(y) > self.half:
            return True
        q = Point(x, y)
        if self._near_building.contains(q):
            return True
        if roads and self._near_road.contains(q):
            return True
        return abs(x) > self.half or abs(y) > self.half

    def place(self, props, xy, piece, count, label):
        if abs(xy[0]) > self.half or abs(xy[1]) > self.half:
            return
        props.merge(piece, offset=(xy[0], xy[1], self.height_at(xy)), yaw=float(self.rng.random() * math.tau))
        count(label)

    def at_road(self, props, xy, piece, back, count, label):
        p = Point(xy)
        if not self.square.contains(p):
            return
        road = min(self.roads, key=lambda r: r[0].distance(p), default=None)
        if road is None:
            return self.place(props, xy, piece, count, label)
        g, _, w = road
        q = g.interpolate(g.project(p))
        dx, dy = p.x - q.x, p.y - q.y
        d = math.hypot(dx, dy) or 1
        nx, ny = dx / d, dy / d
        x, y = q.x + nx * (w / 2 + back), q.y + ny * (w / 2 + back)
        # the piece faces +y: turn +y to point at the road (-n)
        props.merge(piece, offset=(x, y, KERB), yaw=math.atan2(-ny, -nx) - math.pi / 2)
        count(label)


def lines_of(geom):
    if geom.is_empty:
        return []
    if geom.geom_type == 'LineString':
        return [geom]
    if geom.geom_type == 'MultiLineString':
        return list(geom.geoms)
    if hasattr(geom, 'geoms'):
        return [g for g in geom.geoms if g.geom_type == 'LineString']
    return []


def along(line, spacing, start=0.0):
    """Points every spacing metres along a line, each with the line's direction there."""
    length = line.length
    d = start
    while d <= length:
        a = line.interpolate(max(0, d - 0.5))
        b = line.interpolate(min(length, d + 0.5))
        p = line.interpolate(d)
        yield (p.x, p.y), math.atan2(b.y - a.y, b.x - a.x)
        d += spacing


def dash_line(mesh, line, offset, width, dash, gap):
    """Paint along a line, shifted sideways by offset; gap 0 is a solid line."""
    try:
        shifted = line.offset_curve(offset) if offset else line
    except Exception:
        return
    for seg in lines_of(shifted):
        if gap <= 0:
            pieces = [(0, seg.length)]
        else:
            pieces, d = [], 0.0
            while d < seg.length:
                pieces.append((d, min(seg.length, d + dash)))
                d += dash + gap
        for a, b in pieces:
            pa, pb = seg.interpolate(a), seg.interpolate(b)
            L = math.hypot(pb.x - pa.x, pb.y - pa.y)
            if L < 0.3:
                continue
            ang = math.atan2(pb.y - pa.y, pb.x - pa.x)
            mesh.box('road_paint', (pa.x + pb.x) / 2, (pa.y + pb.y) / 2, 0.012, L, width, 0.008, yaw=ang, tile=1.0)
