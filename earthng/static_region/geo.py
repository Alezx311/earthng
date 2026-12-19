"""OpenStreetMap for a small square: fetched once from Overpass, kept as JSON, read as local metres.

The square's centre is (0, 0); x points east, y north, metres on the ground (an equirectangular
projection round the centre: for a square of 1-2 km the error is millimetres).
"""
import json
import math
import time
import urllib.parse
import urllib.request
from pathlib import Path

OVERPASS = ('https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter')
NOMINATIM = 'https://nominatim.openstreetmap.org/search'
AGENT = 'EarthNG static region builder (https://github.com/Alezx311/earthng)'
R = 6378137.0


class Frame:
    """lat/lon <-> local metres round a centre."""

    def __init__(self, lat, lon):
        self.lat, self.lon = lat, lon
        self.kx = math.radians(1) * R * math.cos(math.radians(lat))
        self.ky = math.radians(1) * R

    def xy(self, lat, lon):
        return ((lon - self.lon) * self.kx, (lat - self.lat) * self.ky)

    def ll(self, x, y):
        return (self.lat + y / self.ky, self.lon + x / self.kx)

    def bbox(self, half):
        s, w = self.ll(-half, -half)
        n, e = self.ll(half, half)
        return s, w, n, e


def _post(url, query, timeout=240):
    data = urllib.parse.urlencode({'data': query}).encode()
    request = urllib.request.Request(url, data=data, headers={'User-Agent': AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        return json.loads(answer.read())


def overpass(query, tries=3):
    last = None
    for attempt in range(tries):
        for url in OVERPASS:
            try:
                return _post(url, query)
            except Exception as error:      # a busy server: the other one, then again later
                last = error
        time.sleep(10 * (attempt + 1))
    raise RuntimeError(f'Overpass did not answer: {last}')


def find_street(name, city='Київ'):
    """The middle of a named street: the centre of all its ways' nodes (Overpass, then Nominatim)."""
    query = f'''[out:json][timeout:60];
area["name"="{city}"]["boundary"="administrative"]->.c;
way(area.c)["highway"]["name"="{name}"];
out geom;'''
    try:
        found = overpass(query)
        points = [(p['lat'], p['lon']) for el in found.get('elements', []) for p in el.get('geometry', [])]
        if points:
            # the middle of the street, not of its nodes' density: the middle of its extent
            lats, lons = [p[0] for p in points], [p[1] for p in points]
            return (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2, len(found['elements'])
    except Exception:
        pass
    url = NOMINATIM + '?' + urllib.parse.urlencode({'q': f'{name}, {city}', 'format': 'json', 'limit': 1})
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': AGENT}), timeout=60) as answer:
        hits = json.loads(answer.read())
    if not hits:
        raise SystemExit(f'street not found: {name}, {city}')
    return float(hits[0]['lat']), float(hits[0]['lon']), 0


def fetch(frame, half, out):
    """Everything in the square (and 60 m round it, so a road at the edge keeps its shape)."""
    s, w, n, e = frame.bbox(half + 60)
    box = f'{s:.6f},{w:.6f},{n:.6f},{e:.6f}'
    query = f'''[out:json][timeout:180];
(
  way({box});
  node({box})[~"."~"."];
  relation({box})["type"="multipolygon"];
);
out body geom;'''
    data = overpass(query)
    data['frame'] = {'lat': frame.lat, 'lon': frame.lon, 'half': half}
    data['fetched'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    Path(out).write_text(json.dumps(data, ensure_ascii=False), encoding='utf8')
    return data


class Features:
    """The fetched elements as local geometry: points, lines and areas with their tags."""

    def __init__(self, data):
        f = data['frame']
        self.frame = Frame(f['lat'], f['lon'])
        self.half = f['half']
        self.points, self.lines, self.areas = [], [], []
        for el in data.get('elements', []):
            tags = el.get('tags') or {}
            if el['type'] == 'node':
                if tags:
                    self.points.append({'id': el['id'], 'tags': tags, 'xy': self.frame.xy(el['lat'], el['lon'])})
            elif el['type'] == 'way' and el.get('geometry'):
                xy = [self.frame.xy(p['lat'], p['lon']) for p in el['geometry'] if p]
                g = el['geometry']
                nodes = el.get('nodes') or []
                closed = len(xy) > 3 and ((nodes[0] == nodes[-1]) if nodes else
                                          (g[0]['lat'], g[0]['lon']) == (g[-1]['lat'], g[-1]['lon']))
                item = {'id': el['id'], 'tags': tags, 'xy': xy, 'nodes': el.get('nodes', [])}
                if closed and is_area(tags):
                    self.areas.append(item)
                else:
                    self.lines.append(item)
            elif el['type'] == 'relation':
                outer = [m for m in el.get('members', []) if m.get('role') == 'outer' and m.get('geometry')]
                inner = [m for m in el.get('members', []) if m.get('role') == 'inner' and m.get('geometry')]
                rings = [[self.frame.xy(p['lat'], p['lon']) for p in m['geometry'] if p] for m in outer]
                holes = [[self.frame.xy(p['lat'], p['lon']) for p in m['geometry'] if p] for m in inner]
                if rings:
                    self.areas.append({'id': -el['id'], 'tags': tags, 'xy': rings[0], 'rings': rings, 'holes': holes})

    def tagged(self, key, values=None, kinds=('points', 'lines', 'areas')):
        for kind in kinds:
            for item in getattr(self, kind):
                v = item['tags'].get(key)
                if v is not None and (values is None or v in values):
                    yield item


AREA_KEYS = ('building', 'landuse', 'leisure', 'natural', 'amenity', 'area', 'place', 'man_made', 'shop')


def is_area(tags):
    if tags.get('area') == 'no':
        return False
    if tags.get('highway') and tags.get('area') != 'yes':
        return False
    if tags.get('barrier') and not tags.get('building') and not tags.get('area') == 'yes':
        return False
    return any(k in tags for k in AREA_KEYS)
