"""The edit lab: sixteen real city blocks of the world on one small island, for testing edits fast.

    python earthng/edit_lab.py                   # out/edit_lab/earthng_editlab.zip
    python earthng/edit_lab.py --plan            # the plan alone: PBF, tiles.json, plan.png
    python earthng/edit_lab.py --refetch         # ask Overpass again instead of the cached blocks

A country pack is gigabytes and its places lie hours of driving apart. Here sixteen blocks of
420 x 420 m, each cut from a different region of the planet (PLACES: a panel district, canals, a
grid of towers, hanok lanes, a medina, a desert suburb...), stand on a 4 x 4 grid of game tiles on
an island in the South Pacific. A ring road runs round every block and short links join the rings,
so the car drives from Kyiv to Tokyo in a few seconds. The pack is a few megabytes and lands in
seconds; every block is built by its own place's rules: climate, ground, trees, houses and the
country's look (tour.lua, the grid form of the world tour's stops).

The blocks come from OpenStreetMap through Overpass (cached in data/edit_lab/<id>.json; ODbL,
the pack's credits say so). Each is moved, not turned, from its city into its tile: buildings
wholly inside the block, areas and lines clipped to its square, tagged points inside it. The
plan goes through the same cut, index and exporter as the proving ground (proving_ground.py).

In the game the pause menu's Proving ground tab lists the sixteen blocks and lands in one.
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from osm_tiles import BUFFER, CELL  # noqa: E402
import proving_ground as PG  # noqa: E402

ID = 'editlab'
TITLE = 'Edit lab · 16 blocks of the world'
VERSION = '0.1.0'
# OSM cells (0.05 degrees) of the package, half-open: 2 x 2 cells of the South Pacific, 1300 km
# from any land and 700 km north-west of the proving ground. The frame's origin is the middle of
# the package box (fast_sources.source_identity).
CELLS = (-2700, -900, -2698, -898)
CENTRE = (-44.95, -134.95)              # lat, lon
TILE = PG.TILE                          # 500 m: a block a game tile
COLS = ROWS = 4
I0, J0 = -2, -2                         # the grid's south-west tile
SIDE = 420.                             # a block's square, its ring road on the edge
FETCH = 240.                            # metres round a block's middle asked of Overpass
SHORE = 260.                            # the coastline this far outside the grid
CORNER = 300.
BASE = 12.
SUN = PG.SUN
LOOK = PG.LOOK
CACHE = ROOT / 'data' / 'edit_lab'
AGENT = 'EarthNG edit lab'

# (id: a world tour stop, which gives the country, look block and sign; Ukrainian, English title,
#  lat, lon of the block's middle). The order fills the grid from the south-west, row by row.
PLACES = (
    ('kyiv', 'Київ · Виноградар, панельки', 'Kyiv · Vynohradar panel blocks', 50.5070, 30.4210),
    ('amsterdam', 'Амстердам · канали', 'Amsterdam · canals', 52.3720, 4.8850),
    ('london', 'Лондон · Ноттінг-Гілл, терас-хауси', 'London · Notting Hill terraces', 51.5115, -0.2030),
    ('tromso', 'Тромсе · дерев’яне місто за полярним колом', 'Tromsø · wooden Arctic town', 69.6470, 18.9380),
    ('barcelona', 'Барселона · Ешампле', 'Barcelona · Eixample', 41.3925, 2.1650),
    ('marrakesh', 'Марракеш · медина', 'Marrakesh · medina', 31.6300, -7.9860),
    ('jaipur', 'Джайпур · старе місто', 'Jaipur · old city', 26.9230, 75.8230),
    ('seoul', 'Сеул · Іксон-дон, ханоки', 'Seoul · Ikseon-dong hanok', 37.5740, 126.9890),
    ('new-york', 'Нью-Йорк · Мідтаун', 'New York · Midtown', 40.7540, -73.9860),
    ('phoenix', 'Фінікс · Меса, передмістя в пустелі', 'Phoenix · Mesa desert suburb', 33.3900, -111.8200),
    ('havana', 'Гавана · Сентро', 'Havana · Centro', 23.1370, -82.3650),
    ('rio', 'Ріо-де-Жанейро · Лапа', 'Rio de Janeiro · Lapa', -22.9130, -43.1800),
    ('tokyo', 'Токіо · Сібуя', 'Tokyo · Shibuya', 35.6595, 139.7005),
    ('hanoi', 'Ханой · Старий квартал', 'Hanoi · Old Quarter', 21.0340, 105.8510),
    ('sydney', 'Сідней · Паддінгтон', 'Sydney · Paddington', -33.8850, 151.2265),
    ('cape-town', 'Кейптаун · Бо-Каап', 'Cape Town · Bo-Kaap', -33.9205, 18.4140),
)

# what makes a closed way an area (a closed highway, barrier or railway is a loop unless area=yes)
AREA_KEYS = ('building', 'building:part', 'landuse', 'natural', 'leisure', 'amenity', 'place', 'man_made',
             'shop', 'tourism', 'historic', 'aeroway', 'water', 'parking', 'area:highway', 'craft', 'office')
LINE_ONLY = {'natural': ('coastline', 'tree_row', 'cliff', 'ridge', 'arete'), 'man_made': ('embankment', 'pier', 'cutline')}
DROP = {'natural': ('coastline',), 'boundary': None, 'place': ('island', 'islet', 'city', 'town', 'county', 'state')}


def box():
    pad = BUFFER + 0.002
    x0, y0, x1, y1 = CELLS
    return [round(x0 * CELL - pad, 6), round(y0 * CELL - pad, 6), round(x1 * CELL + pad, 6), round(y1 * CELL + pad, 6)]


def frame():
    from fast_sources import Frame
    return Frame.at(CENTRE[1], CENTRE[0])


GRID = (I0 * TILE, J0 * TILE, (I0 + COLS) * TILE, (J0 + ROWS) * TILE)
OUTLINE = (GRID[0] - SHORE, GRID[1] - SHORE, GRID[2] + SHORE, GRID[3] + SHORE)


def inland(x, y):
    return PG.rounded_inside(x, y, OUTLINE, CORNER)


class Plan(PG.Plan):
    geo_frame = staticmethod(frame)
    package_box = staticmethod(box)
    generator = 'EarthNG edit lab'

    def height(self, x, y):
        import numpy as np
        x, y = np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)
        d = inland(x, y)
        land = .6 + (BASE - .6) * PG.smooth(d / 200.)
        return np.where(d >= 0, land, np.maximum(-60., -1.5 + d * .08))

    def catalogue(self):
        def geo(x, y, *rest):
            lon, lat = self.lonlat(x, y)
            return [round(lat, 7), round(lon, 7), *rest]
        tiles = []
        for name in sorted(self.tiles, key=lambda c: (self.tiles[c]['j'], self.tiles[c]['i'])):
            t = self.tiles[name]
            tiles.append({'code': name, 'i': t['i'], 'j': t['j'], 'block': 'world', 'zone': t['zone'], 'title': t['title'],
                          'titleEn': t['titleEn'], 'tags': t.get('tags', ''), 'at': geo(*t['at']), 'yaw': t.get('yaw', 90),
                          'views': [{'id': v['id'], 'eye': geo(*v['eye']), 'target': geo(*v['target']), 'fov': v.get('fov', 60)}
                                    for v in t['views']]})
        zones = [{'id': z['id'], 'title': z['title'], 'titleEn': z['titleEn'], 'at': geo(*z['start'])} for z in self.zones]
        blocks = [{'id': 'world', 'title': 'Квартали світу', 'titleEn': 'Blocks of the world', 'universe': None,
                   'cols': [I0, I0 + COLS - 1], 'rows': [J0, J0 + ROWS - 1]}]
        return {'tile': TILE, 'blocks': blocks, 'zones': zones, 'tiles': tiles, 'themes': {}, 'tour': grid_spec()}


# --- the blocks ------------------------------------------------------------------------------------
def slot(k):
    """The tile (i, j) of the k-th place: from the south-west, row by row."""
    return I0 + k % COLS, J0 + k // COLS


def code(i, j):
    return f'{chr(65 + i - I0)}{j - J0 + 1}'


def query(lat, lon, half=FETCH):
    dy = half / 111320
    dx = half / (111320 * math.cos(math.radians(lat)))
    b = f'{lat - dy:.6f},{lon - dx:.6f},{lat + dy:.6f},{lon + dx:.6f}'
    return (f'[out:json][timeout:180];(node({b})(if:count_tags()>0);way({b});'
            f'relation({b})["type"="multipolygon"];);out body geom;')


def fetch_block(place, refetch=False, emit=print):
    ident, _, en, lat, lon = place
    path = CACHE / f'{ident}.json'
    if path.is_file() and not refetch:
        return json.loads(path.read_text(encoding='utf-8'))
    emit(f'Overpass: {en}')
    answer = overpass(query(lat, lon), emit)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.part')
    tmp.write_text(json.dumps(answer), encoding='utf-8')
    tmp.replace(path)
    time.sleep(2)                       # one block at a time: the public servers are shared
    return answer


def overpass(text, emit=print, waits=(0, 60, 180, 300, 600, 900)):
    """Ask the public Overpass servers in turn (osm_update.OVERPASS). A dense block takes a server
    two or three minutes: the wait for an answer is long, and a busy server's HTML page is no answer."""
    import urllib.parse
    import urllib.request
    import osm_update
    data = urllib.parse.urlencode({'data': text}).encode()
    last = None
    for wait in waits:
        time.sleep(wait)
        for url in osm_update.OVERPASS:
            req = urllib.request.Request(url, data=data, headers={'User-Agent': AGENT})
            try:
                with urllib.request.urlopen(req, timeout=360) as r:
                    return json.loads(r.read().decode('utf8'))
            except (OSError, ValueError) as exc:
                last = f'{url}: {exc}'
                emit(f'  {last}')
    raise RuntimeError(f'no Overpass server answered: {last}')


def dropped(tags):
    for k, values in DROP.items():
        if k in tags and (values is None or tags[k] in values):
            return True
    return False


def is_area(tags, closed):
    if not closed or tags.get('area') == 'no':
        return False
    if tags.get('area') == 'yes':
        return True
    if any(k in tags for k in ('highway', 'barrier', 'railway', 'waterway', 'power', 'route')):
        return tags.get('waterway') == 'riverbank'
    for k, values in LINE_ONLY.items():
        if tags.get(k) in values:
            return False
    return any(k in tags for k in AREA_KEYS)


def project(lat0, lon0, cx, cy):
    kx = 111320 * math.cos(math.radians(lat0))

    def xy(lat, lon):
        return cx + (lon - lon0) * kx, cy + (lat - lat0) * 111320
    return xy


def add_polygon(plan, poly, tag):
    ext = [tuple(p) for p in poly.exterior.coords][:-1]
    if len(ext) < 3 or poly.area < 2:
        return 0
    holes = [[tuple(p) for p in r.coords][:-1] for r in poly.interiors if len(r.coords) > 3]
    if not holes:
        plan.area(ext, tag)
        return 1
    members = [('w', plan.area(ext, {}), 'outer')] + [('w', plan.area(h, {}), 'inner') for h in holes]
    plan.relations.append([members, dict(tag, type='multipolygon')])
    return 1


def parts(geom, kind):
    """The pieces of a clipped geometry of one kind ('Polygon' or 'LineString')."""
    if geom.is_empty:
        return []
    if geom.geom_type == kind:
        return [geom]
    return [g for g in getattr(geom, 'geoms', []) for g in parts(g, kind)]


def ring_polygons(lines):
    import shapely
    from shapely.ops import linemerge, polygonize
    if not lines:
        return None
    merged = linemerge(lines)
    polys = list(polygonize(merged))
    return shapely.unary_union(polys) if polys else None


def place_block(plan, place, answer, i, j):
    """One place's map, moved into tile (i, j) and cut to its square. Returns counts by kind."""
    import shapely
    ident, title, title_en, lat, lon = place
    cx, cy = i * TILE + TILE / 2, j * TILE + TILE / 2
    xy = project(lat, lon, cx, cy)
    h = SIDE / 2
    square = shapely.box(cx - h, cy - h, cx + h, cy + h)
    inner = shapely.box(cx - h + 7, cy - h + 7, cx + h - 7, cy + h - 7)     # houses keep off the ring road
    count = {'buildings': 0, 'areas': 0, 'lines': 0, 'points': 0}
    for el in answer.get('elements', []):
        tags = dict(el.get('tags') or {})
        if not tags or dropped(tags):
            continue
        kind = el.get('type')
        if kind == 'node':
            x, y = xy(el['lat'], el['lon'])
            if inner.contains(shapely.Point(x, y)):
                plan.node(x, y, tags)
                count['points'] += 1
            continue
        if kind == 'way':
            pts = [xy(p['lat'], p['lon']) for p in el.get('geometry') or [] if p]
            if len(pts) < 2:
                continue
            closed = el.get('nodes') and el['nodes'][0] == el['nodes'][-1] and len(pts) >= 4
            if is_area(tags, closed):
                poly = shapely.make_valid(shapely.Polygon(pts))
                if 'building' in tags or 'building:part' in tags:
                    if inner.contains(poly):
                        count['buildings'] += add_polygon(plan, poly, tags)
                    continue
                for piece in parts(poly.intersection(square), 'Polygon'):
                    count['areas'] += add_polygon(plan, piece, tags)
            else:
                for piece in parts(shapely.LineString(pts).intersection(square), 'LineString'):
                    coords = [tuple(p) for p in piece.coords]
                    if len(coords) >= 2 and piece.length > 1:
                        plan.way(coords, tags)
                        count['lines'] += 1
            continue
        if kind == 'relation':
            tags.pop('type', None)
            if not tags or not any(k in tags for k in AREA_KEYS + ('waterway',)):
                continue
            outer, holes = [], []
            for m in el.get('members') or []:
                if m.get('type') != 'way' or not m.get('geometry'):
                    continue
                line = shapely.LineString([xy(p['lat'], p['lon']) for p in m['geometry'] if p])
                (holes if m.get('role') == 'inner' else outer).append(line)
            area = ring_polygons(outer)
            if area is None:
                continue
            gaps = ring_polygons(holes)
            if gaps is not None:
                area = area.difference(gaps)
            area = shapely.make_valid(area)
            if 'building' in tags or 'building:part' in tags:
                if inner.contains(area):
                    for piece in parts(area, 'Polygon'):
                        count['buildings'] += add_polygon(plan, piece, tags)
                continue
            for piece in parts(area.intersection(square), 'Polygon'):
                count['areas'] += add_polygon(plan, piece, tags)
    return count


def frame_roads(plan):
    """A ring road round every block, links across the gaps between them, the meadow in the gaps
    (untagged land grows woods) and the island's coast."""
    PG_tags = PG.tags
    h = SIDE / 2
    for k, place in enumerate(PLACES):
        i, j = slot(k)
        cx, cy = i * TILE + TILE / 2, j * TILE + TILE / 2
        square = [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h)]
        plan.area(square, PG_tags('highway=residential lanes=2', name=f'{place[2]} ring'))
        # town ground under the block: land the place's map leaves untagged would grow woods
        # (residential is the lowest cover, nature.PRIORITY: the block's parks and yards win)
        plan.area(square, PG_tags('landuse=residential'))
    gap = (TILE - SIDE) / 2
    for i in range(I0, I0 + COLS):
        for j in range(J0, J0 + ROWS):
            cx, cy = i * TILE + TILE / 2, j * TILE + TILE / 2
            if i + 1 < I0 + COLS:
                plan.way([(cx + h, cy), (cx + h + 2 * gap, cy)], PG_tags('highway=tertiary lanes=2', name='Lab link'))
            if j + 1 < J0 + ROWS:
                plan.way([(cx, cy + h), (cx, cy + h + 2 * gap)], PG_tags('highway=tertiary lanes=2', name='Lab link'))
    # the meadow: the island's land less the blocks (a multipolygon)
    o = (GRID[0] - 60, GRID[1] - 60, GRID[2] + 60, GRID[3] + 60)
    members = [('w', plan.area([(o[0], o[1]), (o[2], o[1]), (o[2], o[3]), (o[0], o[3])], {}), 'outer')]
    for k in range(len(PLACES)):
        i, j = slot(k)
        cx, cy = i * TILE + TILE / 2, j * TILE + TILE / 2
        members.append(('w', plan.area([(cx - h, cy - h), (cx - h, cy + h), (cx + h, cy + h), (cx + h, cy - h)], {}), 'inner'))
    plan.relations.append([members, {'type': 'multipolygon', 'landuse': 'meadow'}])
    coast = []
    for side in 'senw':
        coast += _round(plan, side, OUTLINE, CORNER)[:-1]
    plan.area(coast, PG_tags('natural=coastline'))


def _round(plan, side, rect, r):
    x0, y0, x1, y1 = rect
    a, b, c, d = x0 + r, y0 + r, x1 - r, y1 - r
    corners = {'s': ((a, b, 225, 270), (c, b, 270, 315)), 'e': ((c, b, 315, 360), (c, d, 0, 45)),
               'n': ((c, d, 45, 90), (a, d, 90, 135)), 'w': ((a, d, 135, 180), (a, b, 180, 225))}
    out = []
    for x, y, a0, a1 in corners[side]:
        out += plan.arc(x, y, r, a0, a1)
    return out


def register(plan, place, i, j):
    ident, title, title_en = place[:3]
    cx, cy = i * TILE + TILE / 2, j * TILE + TILE / 2
    h = SIDE / 2
    at = (cx - 150, cy - h - 1.6)            # on the ring's south side, driving east
    plan.tiles[code(i, j)] = {
        'i': i, 'j': j, 'zone': ident, 'title': title, 'titleEn': title_en, 'tags': '', 'at': at, 'yaw': 90,
        'views': [{'id': 'street', 'eye': (cx - h + 4, cy - h + 4, 2.4), 'target': (cx, cy, 6.), 'fov': 60},
                  {'id': 'over', 'eye': (cx, cy - h - 120, 170), 'target': (cx, cy, 0), 'fov': 60},
                  {'id': 'top', 'eye': (cx, cy - 1, 560), 'target': (cx, cy, 0), 'fov': 55}]}
    plan.zones.append({'id': ident, 'title': title, 'titleEn': title_en, 'start': at})


def grid_spec():
    """The blocks as world tour stops on a grid (tour.lua): each tile built by its place's rules."""
    import proving_tour
    stops = {s['id']: s for s in proving_tour.catalogue()['stops']}
    out = []
    for ident, title, title_en, lat, lon in PLACES:
        s = dict(stops[ident], lat=lat, lon=lon, name=title.split(' · ')[0], nameEn=title_en.split(' · ')[0])
        out.append(s)
    return {'grid': True, 'x0': I0 * TILE, 'y0': J0 * TILE, 'step': TILE, 'cols': COLS, 'rows': ROWS, 'stops': out}


def make_plan(refetch=False, emit=print, answers=None):
    plan = Plan()
    for k, place in enumerate(PLACES):
        i, j = slot(k)
        answer = (answers or {}).get(place[0]) or fetch_block(place, refetch, emit)
        got = place_block(plan, place, answer, i, j)
        emit(f"{code(i, j)} {place[2]}: {got['buildings']} buildings, {got['areas']} areas, {got['lines']} lines, "
             f"{got['points']} points")
        register(plan, place, i, j)
    frame_roads(plan)
    plan.weld()
    return plan


def draw(plan, path, size=2400):
    from PIL import Image, ImageDraw
    west, south, east, north = OUTLINE[0] - 80, OUTLINE[1] - 80, OUTLINE[2] + 80, OUTLINE[3] + 80
    scale = size / (east - west)
    image = Image.new('RGB', (size, round((north - south) * scale)), (36, 78, 110))
    pen = ImageDraw.Draw(image)

    def px(x, y):
        return (x - west) * scale, (north - y) * scale
    for ids, tag in plan.ways:
        pts = [px(*plan.points[n][:2]) for n in ids]
        if tag.get('natural') == 'coastline':
            pen.polygon(pts, fill=(196, 206, 170))
    for ids, tag in plan.ways:
        pts = [px(*plan.points[n][:2]) for n in ids]
        closed = ids[0] == ids[-1] and len(ids) > 3
        if 'building' in tag and closed:
            pen.polygon(pts, fill=(200, 150, 120), outline=(90, 70, 60))
        elif tag.get('natural') == 'water' and closed:
            pen.polygon(pts, fill=(90, 150, 200))
        elif 'highway' in tag:
            pen.line(pts, fill=(250, 250, 250), width=2)
        elif 'railway' in tag:
            pen.line(pts, fill=(30, 30, 30), width=2)
    for name, t in plan.tiles.items():
        x0, y0 = px(t['i'] * TILE, (t['j'] + 1) * TILE)
        pen.text((x0 + 4, y0 + 3), f"{name} {t['titleEn']}", fill=(255, 210, 0))
    image.save(path)
    return path


def build(out=ROOT / 'out' / 'edit_lab', jobs=2, emit=print, plan_only=False, refetch=False):
    import os
    out = Path(out)
    work = out / 'work'
    plan = make_plan(refetch, emit)
    emit(f'plan: {len(plan.points)} nodes, {len(plan.ways)} ways, {len(plan.tiles)} blocks')
    if work.exists():
        shutil.rmtree(work)
    pbf = plan.write_pbf(work / f'{ID}.osm.pbf')
    catalogue = plan.catalogue()
    out.mkdir(parents=True, exist_ok=True)
    (out / 'tiles.json').write_text(json.dumps(catalogue, ensure_ascii=False, indent=1), encoding='utf-8')
    draw(plan, out / 'plan.png')
    if plan_only:
        return pbf
    import build_country
    import country_fetch
    import fast_style
    os.environ['EARTHNG_POIS'] = '1'
    fast_style.POIS = True
    tiles = country_fetch.cut_tiles(pbf, work / ID, box(), jobs, emit)
    index = json.loads((tiles / 'index.json').read_text(encoding='utf-8'))
    w, s, e, n = index['package_box']
    centre = (round((s + n) / 2, 6), round((w + e) / 2, 6))
    if centre != CENTRE:
        raise RuntimeError(f'the cut kept {index["package_box"]}: its middle {centre} is not the plan origin {CENTRE}')
    dem = work / 'dem'
    emit(f'DEM: {plan.write_dem(index, dem)} tiles from the plan')
    regions = build_country.grid_regions(tiles, dem, work / 'world', emit=emit)
    from build_map import build as build_map
    map_data = build_map(pbf, work / 'map', emit=emit)
    lon, lat = plan.lonlat(*plan.zones[0]['start'])
    return build_country.build_country(ID, TITLE, VERSION, regions, out, emit=emit, jobs=jobs, landing=(lat, lon),
                                       look=LOOK, map_data=map_data, experiments={'detail': True, 'shopfront': True},
                                       extra={'polygon': catalogue, 'sun': {'lat': SUN[0], 'lon': SUN[1]}})


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--out', type=Path, default=ROOT / 'out' / 'edit_lab')
    p.add_argument('--jobs', type=int, default=2)
    p.add_argument('--plan', action='store_true', help='write the plan (PBF, tiles.json, plan.png) and stop')
    p.add_argument('--refetch', action='store_true', help='ask Overpass again for every block')
    a = p.parse_args()
    print(build(a.out, a.jobs, plan_only=a.plan, refetch=a.refetch))


if __name__ == '__main__':
    main()
