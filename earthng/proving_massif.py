"""The proving ground's real mountains: a piece of the Hohe Tauern stood on the island's north.

    python earthng/proving_massif.py --fetch     # the heights and the map anew (network), into Git
    python earthng/proving_massif.py --fetch-colour    # its real colour anew (network), into Git
    python earthng/proving_massif.py --look DIR  # the relief as a picture, with the map over it

The range the island had was four smooth hills and a sine: nothing a road, a wood or a rock face
could be judged on. Here stands a real massif, metre for metre: the Fusch valley, the Grosses
Wiesbachhorn (3564 m), the glaciers over it and the Grossglockner High Alpine Road with its
hairpins, from Ferleiten to the Edelweissspitze and on to the pass. The heights are Austria's own
10 m model, the land cover, the roads, the streams, the huts and the peaks' names are OpenStreetMap's.

The piece is turned by half a circle, so the valley opens south, onto the main grid: what lay
north lies south. It stands REAL_FLOOR metres lower than on the Earth (the valley's floor is the
island's level), so a place's height on the island is its real height less that; the universe's
tree and snow lines (universe.lua 'mountains') are the Tauern's, lowered by the same.

Where the massif ends it falls to the sea, by two rules: its heights shrink over FALL metres toward
the island's edge (a ridge keeps its shape and becomes a headland), and the land sinks by DROWN
there, so the sea runs up the valleys. The coast is the line where the result is zero (coast()),
not a drawn one. Toward the flat blocks south of it the heights shrink over FOOT metres.

From afar it wears its real colour: one cloudless Sentinel-2 scene of August 2026 over the far
view's drawn map (add_colour). Under the car the ground is the generator's, as everywhere.

Three files in Git carry it, so the island is built without a network:
    proving_massif.png       heights in decimetres (16 bit), STEP m a pixel, already in the plan's frame
    proving_massif.json.gz   the map's elements (Overpass JSON, the tags the generator reads)
    proving_massif.jpg       the scene's own colours, COLOUR_STEP m a pixel, in the plan's frame
"""
import argparse
import functools
import gzip
import json
import math
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from proving_ground import BASE, BLOCK, LAND, SHORE, TILE, code, tags  # noqa: E402

HEIGHTS = HERE / 'proving_massif.png'
MAP = HERE / 'proving_massif.json.gz'
COLOUR = HERE / 'proving_massif.jpg'
COLOUR_STEP = 10.
# a scene without a cloud over the piece, the sun 55 deg high, the last winter's snow gone (the open
# bucket sentinel-cogs; the yearly composite of s2_colour.py is half cloud and holes here)
SCENE = 'https://sentinel-cogs.s3.us-west-2.amazonaws.com/sentinel-s2-l2a-cogs/33/T/UN/2026/8/S2C_33TUN_20260815_0_L2A/TCI.tif'
COLOUR_CREDIT = 'Contains modified Copernicus Sentinel data 2026'
# What the pack names beside the sources every pack has (build_country.CREDITS): it is shared without this repository
CREDITS = ({'source': '© offene Daten Österreichs – Digitales Geländemodell (DGM) Österreich', 'data': "the massif's heights",
            'url': 'https://github.com/tilezen/joerd/blob/master/docs/attribution.md'},
           {'source': COLOUR_CREDIT, 'data': "the massif's colour from afar", 'url': 'https://registry.opendata.aws/sentinel-2-l2a-cogs/'})
# the valley's mouth: a real place (Ferleiten) and where it stands on the plan
REAL = (47.1728, 12.8160)               # lat, lon
AT = (-3100., 4300.)                    # x, y
REAL_FLOOR = 1137.                      # m above the sea of the valley's floor there
STEP = 12.5
WINDOW = (-7300., 3200., 7300., 14200.)  # what the heights' file covers, m of the plan
# the massif's land: what the island's rectangle grows by in the north
NORTH = 13400.
EDGE = (LAND[0] - SHORE, LAND[2] + SHORE)       # the coast's west and east ends
FALL = 2500.                            # m from the island's edge over which the heights shrink
DROWN, DROWN_OVER = 300., 1700.         # m the land sinks at the edge, and how far in
FOOT = 1500.                            # m from a flat block over which the heights shrink
# the flat land south of it: the mountains' sample rows, the snow block, the spans, the ring's corner
FLAT = ((-4000., -1e5, 4000., 4000.), (-1e5, -1e5, -3990., 3120.), (3990., -1e5, 1e5, 6060.))
ROAD_Y = 4045.                          # the massif's map begins here; a link road runs along it
KEEP = .8                               # of FALL: nearer to the edge no road goes, the falling land tilts it
KX, KY = 111320 * math.cos(math.radians(REAL[0])), 111132.
AREA_KEYS = ('building', 'landuse', 'natural', 'leisure', 'amenity', 'tourism', 'man_made', 'water', 'historic')
# tags that say nothing to the generator (and make the file twice as large)
DROP_KEYS = ('wikidata', 'wikipedia', 'source', 'note', 'website', 'phone', 'opening_hours', 'description', 'image', 'url',
             'start_date', 'fixme', 'created_by', 'operator', 'ref', 'old_ref', 'int_ref', 'abandoned', 'email', 'attribution')
DROP_PREFIX = ('name:', 'alt_name', 'old_name', 'official_name', 'wikipedia:', 'source:', 'contact:', 'addr:', 'ref:', 'survey',
               'check_date', 'mapillary', 'wikimedia', 'at_bev', 'geonam', 'openGeoDB', 'description:', 'note:', 'heritage')
DROP_VALUES = {'natural': ('coastline', 'ridge', 'arete', 'crevasse', 'valley'), 'place': None, 'boundary': None, 'type': None,
               'man_made': ('survey_point', 'cutline', 'pipeline'), 'waterway': ('pressurised', 'dam', 'weir'), 'power': None, 'route': None, 'aerialway': ('goods', 'station', 'pylon')}


def plan_of(lat, lon):
    """A real place in the plan's metres: moved to the island and turned by half a circle."""
    return AT[0] - (lon - REAL[1]) * KX, AT[1] - (lat - REAL[0]) * KY


def real_of(x, y):
    return REAL[0] - (y - AT[1]) / KY, REAL[1] - (x - AT[0]) / KX


def smooth(t):
    import numpy as np
    t = np.clip(t, 0., 1.)
    return t * t * (3 - 2 * t)


# --- the heights --------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def heights():
    """The massif over WINDOW, metres above the valley's floor: rows from the south, STEP apart."""
    import numpy as np
    from PIL import Image
    with Image.open(HEIGHTS) as im:
        return (np.asarray(im, dtype=np.float64) / 10. - REAL_FLOOR)[::-1]


def relief(x, y):
    """The massif's own height over the valley's floor at plan points (arrays), 0 outside WINDOW."""
    import numpy as np
    g = heights()
    u, v = (x - WINDOW[0]) / STEP, (y - WINDOW[1]) / STEP
    inside = (u >= 0) & (v >= 0) & (u < g.shape[1] - 1) & (v < g.shape[0] - 1)
    u, v = np.where(inside, u, 0.), np.where(inside, v, 0.)
    i, j = u.astype(int), v.astype(int)
    a, b = u - i, v - j
    z = (g[j, i] * (1 - a) + g[j, i + 1] * a) * (1 - b) + (g[j + 1, i] * (1 - a) + g[j + 1, i + 1] * a) * b
    return np.where(inside, z, 0.)


def off_flat(x, y, near, far):
    """0 within `near` m of a flat block, 1 from `far` m on: a product over the blocks, so the land
    between two of them has no crease where the nearest one changes."""
    import numpy as np
    out = np.ones(np.shape(x))
    for x0, y0, x1, y1 in FLAT:
        d = np.hypot(np.maximum(np.maximum(x0 - x, x - x1), 0), np.maximum(np.maximum(y0 - y, y - y1), 0))
        out = out * smooth((d - near) / (far - near))
    return out


def from_edge(x, y):
    """Metres inside the island's north, west and east edges (negative in the open sea); the edge
    itself wanders by a few hundred metres, so no coast runs straight."""
    import numpy as np
    from proving_ground import rounded_inside
    d = rounded_inside(x, y, (EDGE[0], -1e5, EDGE[1], NORTH), 1800.)
    wander = 150. * np.sin(x / 910. + 1.3) * np.sin(y / 1130. + .4) + 90. * np.sin(x / 370. + y / 510.)
    return d + (wander - 60.) * smooth((y - 4600.) / 1500.) * smooth((2600. - d) / 1500.)


def share(x, y):
    """How much of the real height stands at a point: 1 in the massif, 0 at the flat land and the sea."""
    return off_flat(x, y, 0., FOOT) * smooth(from_edge(x, y) / FALL)


def apply(x, y, h):
    """The island's flat land h with the massif on it."""
    import numpy as np
    if not np.any(y > 3000.):
        return h
    edge = from_edge(x, y)
    w = off_flat(x, y, 0., FOOT) * smooth(edge / FALL)
    out = h + w * relief(x, y) - DROWN * (1. - smooth(edge / DROWN_OVER)) * off_flat(x, y, 150., 1150.)
    # past the edge the sea bed goes on down, but for the shore of the flat blocks
    bed = np.minimum(out, np.maximum(-60., edge * .08 - 1.5))
    off = off_flat(x, y, 60., 500.)
    return np.where(edge < 0, bed * off + np.minimum(out, h) * (1 - off), out)


# --- the coast ----------------------------------------------------------------------------------
def rings(field, x0, y0, step):
    """The closed lines where a grid (rows from the south) crosses zero, linear along each cell's
    edges: [[(x, y), ...], ...]. The grid's own border counts as sea."""
    import numpy as np
    f = np.pad(np.where(np.abs(field) < 1e-9, 1e-9, field), 1, constant_values=-1.)
    pos = f > 0
    kind = pos[:-1, :-1] * 1 + pos[:-1, 1:] * 2 + pos[1:, 1:] * 4 + pos[1:, :-1] * 8
    # a cell's edges: s, e, n, w; the pieces of the line through it, the land on their left
    pieces = {1: ((3, 0),), 2: ((0, 1),), 3: ((3, 1),), 4: ((1, 2),), 5: ((3, 0), (1, 2)), 6: ((0, 2),), 7: ((3, 2),),
              8: ((2, 3),), 9: ((2, 0),), 10: ((0, 1), (2, 3)), 11: ((2, 1),), 12: ((1, 3),), 13: ((1, 0),), 14: ((0, 3),)}
    nxt, at = {}, {}

    def edge(i, j, side):
        a, b = {0: ((j, i), (j, i + 1)), 1: ((j, i + 1), (j + 1, i + 1)), 2: ((j + 1, i), (j + 1, i + 1)), 3: ((j, i), (j + 1, i))}[side]
        key = (a, b)
        if key not in at:
            fa, fb = f[a], f[b]
            t = min(.999, max(.001, fa / (fa - fb)))
            at[key] = (x0 + (a[1] - 1 + (b[1] - a[1]) * t) * step, y0 + (a[0] - 1 + (b[0] - a[0]) * t) * step)
        return key
    js, is_ = np.nonzero((kind > 0) & (kind < 15))
    for j, i in zip(js.tolist(), is_.tolist()):
        for a, b in pieces[int(kind[j, i])]:
            nxt[edge(i, j, b)] = edge(i, j, a)
    out = []
    while nxt:
        first = next(iter(nxt))
        line, key = [], first
        while key in nxt:
            line.append(at[key])
            key = nxt.pop(key)
        if len(line) > 3:
            out.append(line)
    return out


def coast(height, main, y0=2500., step=STEP, least=2500.):
    """The island's coast as polygons: `main` (its drawn outline, open to the north at y0 + 200) and
    the land over the sea north of that. height: Plan.height. least: m2 of an islet worth a line."""
    import numpy as np
    import shapely
    xs = np.arange(EDGE[0] - 300, EDGE[1] + 300 + step, step)
    ys = np.arange(y0, NORTH + 400 + step, step)
    gx, gy = np.meshgrid(xs, ys)
    field = height(gx, gy)
    polys = [shapely.Polygon(r) for r in rings(field, xs[0], ys[0], step)]
    outer = [p if p.is_valid else p.buffer(0) for p in polys if p.exterior.is_ccw]
    land = shapely.unary_union(outer + [main])      # (a hole is a basin under the sea's level: height() fills it)
    parts = [shapely.Polygon(g.exterior) for g in getattr(land, 'geoms', [land])]
    parts = [p.simplify(1.5) for p in parts if p.area >= least]
    return sorted((shapely.geometry.polygon.orient(p) for p in parts), key=lambda p: -p.area)


# --- the map ------------------------------------------------------------------------------------
def elements():
    with gzip.open(MAP, 'rt', encoding='utf8') as f:
        return json.load(f)['elements']


def kept(t):
    """An element's tags the plan takes, {} for one that has no place on the island."""
    for key, values in DROP_VALUES.items():
        if key in t and key != 'type' and (values is None or t[key] in values):
            return {}
    return {k: v for k, v in t.items() if k not in DROP_KEYS and k != 'type' and not k.startswith(DROP_PREFIX)}


def is_area(t, closed):
    if not closed or t.get('area') == 'no' or t.get('natural') in ('cliff', 'tree_row'):
        return False
    if t.get('area') == 'yes':
        return True
    return not any(k in t for k in ('highway', 'barrier', 'waterway', 'aerialway')) and any(k in t for k in AREA_KEYS)


def level(plan, poly):
    """Whether the ground under a lake is level enough to hold it (the shrunk foot of the massif tilts)."""
    import numpy as np
    p = np.asarray(poly.exterior.coords)
    z = plan.height(p[:, 0], p[:, 1])
    return float(np.percentile(z, 90) - np.percentile(z, 10)) < 4. and float(z.min()) > 2.


def draw_map(plan, land):
    """The massif's map on the plan, clipped to its land. Returns counts by kind."""
    import shapely
    from edit_lab import add_polygon, parts, ring_polygons
    from fast_sources import DRIVABLE
    x0, x1 = EDGE
    ground = land.buffer(-20).intersection(shapely.union_all([
        shapely.box(x0, ROAD_Y, 3990, NORTH + 500), shapely.box(x0, 3200, -4040, ROAD_Y + 1), shapely.box(3900, 6100, x1, NORTH + 500)]))
    shapely.prepare(ground)
    # (the dams' service roads in the east have no way to the rest of the net here)
    drivable = ground.intersection(interior(KEEP * FALL)).difference(shapely.box(3500, 0, 1e5, 6500))
    count = {'buildings': 0, 'areas': 0, 'lines': 0, 'points': 0, 'dry lakes': 0}

    def surface(poly, t):
        if 'building' in t:
            if ground.contains(poly):
                count['buildings'] += add_polygon(plan, poly, t)
            return
        wet = t.get('natural') == 'water'
        for piece in parts(poly.intersection(ground), 'Polygon'):
            if piece.area < 40:
                continue
            if wet and not (ground.contains(poly) and level(plan, piece)):
                count['dry lakes'] += 1
                continue
            count['areas'] += add_polygon(plan, piece, t)
    for el in elements():
        t = kept(el.get('tags') or {})
        if not t:
            continue
        if el['type'] == 'node':
            x, y = plan_of(el['lat'], el['lon'])
            if ground.contains(shapely.Point(x, y)):
                if t.get('natural') == 'peak' or 'ele' in t:
                    t['ele'] = str(round(float(plan.height(x, y))))      # the island's height, not the Earth's
                plan.node(x, y, t)
                count['points'] += 1
        elif el['type'] == 'way':
            pts = [plan_of(*p) for p in el['points']]
            if len(pts) < 2:
                continue
            if is_area(t, len(pts) > 3 and pts[0] == pts[-1]):
                surface(shapely.make_valid(shapely.Polygon(pts)), t)
                continue
            for piece in parts(shapely.LineString(pts).intersection(drivable if t.get('highway') in DRIVABLE else ground), 'LineString'):
                if piece.length > 4:
                    plan.way([tuple(p) for p in piece.coords], t)
                    count['lines'] += 1
        else:
            outer = ring_polygons([shapely.LineString([plan_of(*p) for p in m]) for m in el['outer'] if len(m) > 1])
            if outer is None or not any(k in t for k in AREA_KEYS):
                continue
            inner = ring_polygons([shapely.LineString([plan_of(*p) for p in m]) for m in el['inner'] if len(m) > 1])
            surface(shapely.make_valid(outer.difference(inner) if inner is not None else outer), t)
    return count


def interior(d, step=50.):
    """The land at least d m inside the island's edge, as one polygon."""
    import numpy as np
    import shapely
    xs, ys = np.arange(EDGE[0], EDGE[1] + step, step), np.arange(3000., NORTH + step, step)
    gx, gy = np.meshgrid(xs, ys)
    return shapely.Polygon(max(rings(from_edge(gx, gy) - d, xs[0], ys[0], step), key=len)).buffer(0)


def main_road(plan):
    """The way numbers of the High Alpine Road's pieces and the point where it enters the island."""
    pieces = [k for k, (ids, t) in enumerate(plan.ways) if t.get('highway') in ('tertiary', 'secondary', 'primary')
              and max(plan.points[n][1] for n in ids) > ROAD_Y and 'Ring' not in t.get('name', '') and t.get('massif') is None]
    ends = [(plan.points[n][:2], n) for k in pieces for n in (plan.ways[k][0][0], plan.ways[k][0][-1])]
    entry = min((e for e in ends if abs(e[0][1] - ROAD_Y) < .5), key=lambda e: abs(e[0][0] - AT[0]), default=None)
    return pieces, entry


# --- the plan -----------------------------------------------------------------------------------
# What the pause menu lands in and looks at: a real place (lat, lon), its titles, and its cameras:
# (id, eye, target) as real (lat, lon) and metres over the ground there.
PLACES = (
    ('Ферлайтен, долина', 'Ferleiten, the valley', 47.16890, 12.81360,
     (('street', (47.1700, 12.8140, 2.), (47.1560, 12.7990, 60.)), ('valley', (47.1735, 12.8175, 60.), (47.1400, 12.7950, 0.)))),
    ('Серпантин Глокнерштрасе', 'Glockner Road hairpins', 47.1310, 12.8130,
     (('hairpins', (47.1385, 12.8020, 60.), (47.1290, 12.8160, 0.)), ('wall', (47.1310, 12.8130, 3.), (47.1565, 12.7553, 0.)))),
    ('Едельвайсшпітце', 'Edelweissspitze', 47.12360, 12.83060,
     (('summit', (47.12360, 12.83060, 8.), (47.1450, 12.7700, 0.)), ('road', (47.1190, 12.8260, 90.), (47.1240, 12.8300, 0.)))),
    ('Фушер-Терль, перевал', 'Fuscher Törl pass', 47.1170, 12.8265,
     (('pass', (47.1168, 12.8262, 3.), (47.1300, 12.7800, 0.)), ('air', (47.1130, 12.8330, 160.), (47.1215, 12.8240, 0.)))),
    ('Фушер-Лаке, гірське озеро', 'Fuscher Lacke tarn', 47.1090, 12.8290,
     (('lake', (47.1100, 12.8300, 4.), (47.1060, 12.8260, 0.)), ('air', (47.1125, 12.8340, 120.), (47.1075, 12.8270, 0.)))),
    ('Гросес-Візбаххорн', 'Grosses Wiesbachhorn', 47.1565, 12.7553,
     (('face', (47.1600, 12.7950, 900.), (47.1565, 12.7553, 0.)), ('summit', (47.1590, 12.7600, 250.), (47.1450, 12.7450, 0.)))),
    ('Льодовики під Клокерін', 'Glaciers under the Klockerin', 47.1400, 12.7480,
     (('ice', (47.1430, 12.7620, 500.), (47.1360, 12.7420, 0.)), ('air', (47.1480, 12.7700, 1200.), (47.1370, 12.7400, 0.)))),
    ('Кар і осипи Кефертальбаха', 'Käfertal head wall and screes', 47.1230, 12.7870,
     (('screes', (47.1330, 12.7930, 40.), (47.1190, 12.7830, 100.)), ('wall', (47.1400, 12.7990, 300.), (47.1180, 12.7760, 0.)))),
)


def build(plan, named):
    """The massif's roads, land and names on the plan, and the link from the island's meridian."""
    import proving_zones as z
    count = draw_map(plan, plan.land)
    pieces, entry = main_road(plan)
    if not entry:
        raise RuntimeError('the High Alpine Road does not reach the island\'s flat land')
    (ex, ey), node = entry
    # where the pass road leaves the piece: closed, as the real one is from November to April
    top = max((n for k in pieces for n in (plan.ways[k][0][0], plan.ways[k][0][-1])), key=lambda n: plan.points[n][1])
    plan.points[top][2].update(tags('barrier=lift_gate access=no', name='Зимова перерва', name__en='Closed for winter'))
    link = tags('highway=secondary lanes=2 surface=asphalt', name='Дорога до гір')
    plan.way([(z.MERIDIAN, 4000.), (z.MERIDIAN, ey), (ex + 60, ey), node], link)
    for uk, en, lat, lon, views in PLACES:
        x, y = plan_of(lat, lon)
        i, j = math.floor(x / TILE), math.floor(y / TILE)
        named[(i, j)] = (uk, en, *drive_to(plan, i, j, x, y))
        named[(i, j, 'views')] = [{'id': v, 'eye': (*plan_of(*eye[:2]), eye[2]), 'target': (*plan_of(*to[:2]), to[2]), 'fov': 60}
                                  for v, eye, to in views]
    return count


def drive_to(plan, i, j, x, y):
    """The point of a road in tile (i, j) nearest to (x, y), kept inside the tile; (x, y) without one."""
    import shapely
    box = shapely.box(i * TILE + 20, j * TILE + 20, i * TILE + TILE - 20, j * TILE + TILE - 20)
    best = None
    for ids, t in plan.ways:
        if t.get('highway') in ('tertiary', 'secondary', 'unclassified', 'service', 'track') and t.get('tunnel', 'no') == 'no':
            line = shapely.LineString([plan.points[n][:2] for n in ids]).intersection(box)
            if not line.is_empty:
                p = line.interpolate(line.project(shapely.Point(x, y))) if line.geom_type == 'LineString' else line.representative_point()
                d = (t['highway'] == 'track') * 300 + p.distance(shapely.Point(x, y))
                if best is None or d < best[0]:
                    best = (d, p.x, p.y)
    return best[1:] if best else (x, y)


def register(plan, block_id, named):
    """The named places of an open block: only they are tiles of the list, the rest of the block is
    land under its universe (world.lua polygonUniverse)."""
    import proving_zones as z
    i0, i1, j0, j1 = BLOCK[block_id]['tiles']
    for key, entry in named.items():
        if len(key) == 2 and i0 <= key[0] < i1 and j0 <= key[1] < j1:
            i, j = key
            title, title_en, x, y = entry
            z.register(plan, i, j, 'massif', title, title_en)
            plan.tiles[code(i, j)]['at'] = (x, y)


def cameras(plan, named):
    """The places' own cameras after the tile's three."""
    for key, views in named.items():
        if len(key) == 3 and code(*key[:2]) in plan.tiles:
            plan.tiles[code(*key[:2])]['views'] += views


# --- the files in Git ---------------------------------------------------------------------------
def trim(answer):
    """Overpass' answer as what draw_map() reads: tags the plan takes, points of 0.1 m."""
    out = []
    for el in answer['elements']:
        t = kept(el.get('tags') or {})
        if not t:
            continue
        points = lambda g: [[round(p['lat'], 6), round(p['lon'], 6)] for p in g or [] if p]
        if el['type'] == 'node':
            out.append({'type': 'node', 'lat': round(el['lat'], 6), 'lon': round(el['lon'], 6), 'tags': t})
        elif el['type'] == 'way':
            out.append({'type': 'way', 'points': points(el.get('geometry')), 'tags': t})
        elif el['type'] == 'relation':
            ways = [m for m in el.get('members') or [] if m.get('type') == 'way' and m.get('geometry')]
            out.append({'type': 'relation', 'tags': t, 'outer': [points(m['geometry']) for m in ways if m.get('role') != 'inner'],
                        'inner': [points(m['geometry']) for m in ways if m.get('role') == 'inner']})
    return {'source': 'OpenStreetMap contributors, ODbL 1.0', 'box': 'Hohe Tauern, Austria', 'elements': out}


def fetch(osm=None, emit=print):
    """The two files anew: Terrain Tiles z13 (Austria's 10 m model) and the map from Overpass, or
    from an answer already on disk."""
    from concurrent.futures import ThreadPoolExecutor
    import io
    import urllib.request
    import numpy as np
    from PIL import Image
    corners = [real_of(x, y) for x in (WINDOW[0], WINDOW[2]) for y in (WINDOW[1], WINDOW[3])]
    n = 256 * 2 ** 13
    px = lambda lon: (np.asarray(lon) + 180) / 360 * n
    py = lambda lat: (1 - np.arcsinh(np.tan(np.radians(lat))) / np.pi) / 2 * n
    tx = [int(px(c[1]) // 256) for c in corners]
    ty = [int(py(c[0]) // 256) for c in corners]
    x0, y0 = min(tx), min(ty)
    grid = np.empty(((max(ty) - y0 + 1) * 256, (max(tx) - x0 + 1) * 256))

    def tile(at):
        a, b = at
        url = f'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/13/{a}/{b}.png'
        with urllib.request.urlopen(url, timeout=60) as r:
            rgb = np.asarray(Image.open(io.BytesIO(r.read())).convert('RGB'), dtype=float)
        grid[(b - y0) * 256:(b - y0 + 1) * 256, (a - x0) * 256:(a - x0 + 1) * 256] = \
            rgb[..., 0] * 256 + rgb[..., 1] + rgb[..., 2] / 256 - 32768
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(tile, [(a, b) for a in range(x0, max(tx) + 1) for b in range(y0, max(ty) + 1)]))
    gx, gy = np.meshgrid(np.arange(WINDOW[0], WINDOW[2] + 1, STEP), np.arange(WINDOW[1], WINDOW[3] + 1, STEP)[::-1])
    lat, lon = real_of(gx, gy)
    u, v = px(lon) - x0 * 256, py(lat) - y0 * 256
    i, j = np.clip(u.astype(int), 0, grid.shape[1] - 2), np.clip(v.astype(int), 0, grid.shape[0] - 2)
    a, b = u - i, v - j
    h = (grid[j, i] * (1 - a) + grid[j, i + 1] * a) * (1 - b) + (grid[j + 1, i] * (1 - a) + grid[j + 1, i + 1] * a) * b
    Image.fromarray(np.round(h * 10).astype(np.uint16)).save(HEIGHTS, optimize=True)
    emit(f'{HEIGHTS.name}: {h.shape[1]} x {h.shape[0]}, {h.min():.0f}..{h.max():.0f} m, {HEIGHTS.stat().st_size >> 10} KB')
    if osm:
        answer = json.loads(Path(osm).read_text(encoding='utf8'))
    else:
        from edit_lab import overpass
        s, w = min(c[0] for c in corners), min(c[1] for c in corners)
        nn, e = max(c[0] for c in corners), max(c[1] for c in corners)
        box = f'{s:.4f},{w:.4f},{nn:.4f},{e:.4f}'
        answer = overpass(f'[out:json][timeout:180];(node({box})(if:count_tags()>0);way({box});'
                          f'relation({box})["type"="multipolygon"];);out body geom;', emit)
    data = json.dumps(trim(answer), ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode('utf8')
    with open(MAP, 'wb') as f, gzip.GzipFile(fileobj=f, mode='wb', mtime=0, filename='') as z:
        z.write(data)
    emit(f'{MAP.name}: {len(json.loads(data)["elements"])} elements, {MAP.stat().st_size >> 10} KB')


def fetch_colour(emit=print):
    """proving_massif.jpg anew: the scene's window over the piece, turned into the plan's frame."""
    import numpy as np
    import pyproj
    import rasterio
    from rasterio.windows import Window
    from PIL import Image
    import s2_colour
    x0, y0, x1, y1 = WINDOW
    w, h = int((x1 - x0) / COLOUR_STEP), int((y1 - y0) / COLOUR_STEP)
    x, y = np.meshgrid(x0 + (np.arange(w) + .5) * COLOUR_STEP, y1 - (np.arange(h) + .5) * COLOUR_STEP)
    lat, lon = real_of(x, y)
    with s2_colour.Source()._env(), rasterio.open('/vsicurl/' + SCENE) as ds:
        e, n = pyproj.Transformer.from_crs('EPSG:4326', ds.crs, always_xy=True).transform(lon.ravel(), lat.ravel())
        t = ds.transform
        col, row = (np.asarray(e) - t.c) / t.a - .5, (np.asarray(n) - t.f) / t.e - .5
        c0, r0 = int(col.min()), int(row.min())
        window = np.moveaxis(ds.read(window=Window(c0, r0, int(col.max()) - c0 + 2, int(row.max()) - r0 + 2)), 0, -1)
    rgb = s2_colour.bilinear(window, col - c0, row - r0).reshape(h, w, 3)
    Image.fromarray((rgb + .5).astype(np.uint8)).save(COLOUR, quality=88, optimize=True)
    emit(f'{COLOUR.name}: {w} x {h}, {COLOUR.stat().st_size / 1024:.0f} KB')


# What the generator's own ground looks like (sRGB, the pack's meadow, wood and rock under the car):
# the scene gives the pattern and its light and shade, these the hue, so the far slope and the near
# one are one mountain. The scene alone is a pale beige rock and a bottle-green meadow beside them.
TONES = {'wood': (50, 64, 46), 'meadow': (118, 122, 78), 'rock': (128, 122, 114), 'snow': (222, 227, 233)}


def toned(rgb):
    """The scene's colours (... x 3, 0..255) as the ground's own, sRGB 0..1."""
    import numpy as np
    import s2_colour
    low, high = rgb.min(axis=-1), np.maximum(rgb.max(axis=-1), 1.)
    light = s2_colour._linear(rgb / 255.) @ np.array([.2126, .7152, .0722])
    tone = {k: s2_colour._linear(np.array(v) / 255.) for k, v in TONES.items()}
    # bright and without a hue: ice and snow (pale gravel is bright too, but yellow)
    snow = smooth((low - 165.) / 60.) * smooth((low / high - .86) / .08)
    green = smooth(((rgb[..., 1] - rgb[..., 0]) / high + .02) / .16)         # (gravel is redder than green)
    open_land = smooth((light - .022) / .05)
    plant = tone['wood'] + (tone['meadow'] - tone['wood']) * open_land[..., None]
    plant = plant * np.clip(light / np.where(open_land > .5, .075, .02), .5, 2.)[..., None] ** .4
    rock = tone['rock'] * np.clip(light / .36, .12, 2.)[..., None] ** .75
    out = rock + (plant - rock) * green[..., None]
    # a part of the scene's own hue at the same light: red schist, blue shade; less of a meadow's,
    # whose green is a bottle's beside the generator's
    own = s2_colour._linear(rgb / 255.)
    own = own * ((out @ np.array([.2126, .7152, .0722])) / np.maximum(light, 1e-4))[..., None]
    part = (.32 - .22 * green)[..., None]
    out = out * (1 - part) + own * part
    out = out + (tone['snow'] - out) * snow[..., None]
    return s2_colour._srgb(np.clip(out, 0, 1))


def far_colour(raster, drawn, rough):
    """The far view's colour map with the massif in its real colour: an image twice the drawn
    map's size. raster: s2_colour.far_raster; drawn, rough: the drawn maps' DDS bytes. Water keeps
    the drawn colour; toward the flat land and the sea the two pass into each other as the real
    heights do (share)."""
    import numpy as np
    from PIL import Image
    import s2_colour
    u0, v0, nu, nv, step = raster
    base = Image.fromarray(s2_colour.dds_image(drawn))
    width, height = base.size[0] * 2, base.size[1] * 2
    base = np.asarray(base.resize((width, height), Image.BICUBIC), np.float32) / 255
    x, y = np.meshgrid((u0 + (np.arange(width) + .5) * nu / width) * step, (v0 + nv - (np.arange(height) + .5) * nv / height) * step)
    with Image.open(COLOUR) as im:
        scene = np.asarray(im.convert('RGB'))
    col, row = (x - WINDOW[0]) / COLOUR_STEP - .5, (WINDOW[3] - y) / COLOUR_STEP - .5
    inside = (col >= 0) & (row >= 0) & (col < scene.shape[1] - 1) & (row < scene.shape[0] - 1)
    real = np.zeros((height, width, 3), np.float32)
    real[inside] = s2_colour.bilinear(scene, col[inside], row[inside])
    real = toned(real)
    water = np.asarray(Image.fromarray(s2_colour.dds_image(rough)[..., 0]).resize((width, height), Image.BILINEAR)) < 128
    part = np.where(inside & ~water, smooth(share(x, y) * 2.5), 0.)[..., None]
    return Image.fromarray(((base * (1 - part) + real * part) * 255 + .5).astype(np.uint8))


def add_colour(pack, emit=print):
    """The real colour beside every far map of a built pack (far.lua takes it in the drawn one's place)."""
    import zipfile
    import s2_colour
    out = {}
    with zipfile.ZipFile(pack) as archive:
        for name in archive.namelist():
            if '/far/' in name and name.endswith('.bin') and name[:-4] + '.color.dds' in archive.namelist():
                stem = name[:-4]
                image = far_colour(s2_colour.far_raster(archive.read(name)), archive.read(stem + '.color.dds'),
                                   archive.read(stem + '_r.data.dds'))
                out[stem + '.s2.color.dds'] = s2_colour.dds_bytes(image)
    with zipfile.ZipFile(pack, 'a', zipfile.ZIP_DEFLATED) as archive:
        for name, data in out.items():
            archive.writestr(name, data)
    emit(f'the massif in its real colour: {len(out)} far map(s), {sum(map(len, out.values())) / 1e6:.1f} MB')
    return list(out)


def look(folder, step=10.):
    """The massif as it stands on the island: a shaded relief with the plan's roads and water."""
    import numpy as np
    from PIL import Image, ImageDraw
    import proving_ground as ground
    plan = ground.make_plan()
    xs, ys = np.arange(-7300, 7300, step), np.arange(2600, 14000, step)[::-1]
    gx, gy = np.meshgrid(xs, ys)
    h = plan.height(gx, gy)
    dy, dx = np.gradient(h, step)
    slope = np.arctan(np.hypot(dx, dy))
    light = np.sin(np.radians(42)) * np.cos(slope) + np.cos(np.radians(42)) * np.sin(slope) * np.cos(np.radians(225) - np.arctan2(-dx, dy))
    t = np.clip(h / 2400, 0, 1)[..., None]
    land = np.array([.42, .55, .33]) * (1 - t) + np.array([.93, .93, .95]) * t
    colour = np.where(h[..., None] > 0, land * (.3 + .8 * np.clip(light, 0, 1))[..., None], np.array([.13, .3, .42]))
    image = Image.fromarray((np.clip(colour, 0, 1) * 255).astype(np.uint8))
    pen = ImageDraw.Draw(image)
    for ids, t in plan.ways:
        line = [((plan.points[n][0] - xs[0]) / step, (ys[0] - plan.points[n][1]) / step) for n in ids]
        if t.get('natural') == 'coastline':
            pen.line(line, fill=(255, 255, 0))
        elif t.get('natural') == 'water':
            pen.polygon(line, fill=(40, 110, 200))
        elif t.get('highway') in ('tertiary', 'secondary', 'residential', 'unclassified', 'service'):
            pen.line(line, fill=(255, 70, 0), width=2)
        elif 'waterway' in t:
            pen.line(line, fill=(60, 130, 230))
    for name, t in plan.tiles.items():
        if t['zone'] == 'massif' or t['block'] == 'mountains':
            pen.ellipse([(t['at'][0] - xs[0]) / step - 3, (ys[0] - t['at'][1]) / step - 3, (t['at'][0] - xs[0]) / step + 3,
                         (ys[0] - t['at'][1]) / step + 3], fill=(255, 0, 200))
    path = Path(folder) / 'massif.png'
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--fetch', action='store_true', help='download the heights and the map anew')
    p.add_argument('--osm', type=Path, help='with --fetch: an Overpass answer already on disk')
    p.add_argument('--fetch-colour', action='store_true', help='download the real colour anew')
    p.add_argument('--look', type=Path, help='write massif.png into this folder')
    a = p.parse_args()
    if a.fetch:
        fetch(a.osm)
    if a.fetch_colour:
        fetch_colour()
    if a.look:
        print(look(a.look))


if __name__ == '__main__':
    main()
