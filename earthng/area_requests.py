"""Pack requests for an area drawn on earthng.com: the area contract the site's Worker also checks.

The site (EarthNG-site `src/selection.ts`, `src/area-requests.ts`) writes a marker
`web-requests/v1/area-<key>.json` (schema earthng-area-request-v1). The build server reads it, checks it
again here (bounds, size, release, profile, the key itself) and builds the area with the pinned release
builder (`release_area.py`). Bounds are WGS84 [west, south, east, north]; a box whose west edge lies east
of its east edge crosses the antimeridian and is built as two parts.

python earthng/area_requests.py check MARKER.json
"""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 'earthng-area-request-v1'
MAX_AREA_KM2 = 2500
MIN_SIDE_M = 100
MAX_LATITUDE = 84
EARTH_RADIUS = 6_371_008.8
INPUTS = 'geofabrik-daily'
KEY = re.compile(r'^[0-9a-f]{24}$')
EDIT_REF = re.compile(r'^[a-z0-9][a-z0-9_-]{0,63}@[0-9a-f]{12}:[0-9a-f]{64}$')   # <layer>@<revision>:<zip sha256>
STAMP = re.compile(r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$')


class AreaError(ValueError):
    """The area breaks the contract; `problem` is one of invalid, empty, polar, too-large, too-small."""

    def __init__(self, problem, message):
        super().__init__(message)
        self.problem = problem


def pin(root=ROOT):
    return json.loads((Path(root) / 'cloud' / 'release-pin.json').read_text(encoding='utf-8'))


def _wrap(lon):
    return 180.0 if lon == 180 else ((lon + 540) % 360) - 180


def _round(value):
    # The same six decimals as Math.round(value * 1e6) / 1e6 in the browser for these magnitudes.
    return math.floor(value * 1e6 + 0.5) / 1e6


def area_km2(bounds):
    west, south, east, north = bounds
    width = math.radians(east - west if east >= west else east + 360 - west)
    band = abs(math.sin(math.radians(north)) - math.sin(math.radians(south)))
    return EARTH_RADIUS ** 2 * width * band / 1e6


def sides_m(bounds):
    west, south, east, north = bounds
    span = east - west if east >= west else east + 360 - west
    per_degree = math.pi * EARTH_RADIUS / 180
    widest = 1.0 if south <= 0 <= north else math.cos(math.radians(min(abs(south), abs(north))))
    return span * per_degree * widest, (north - south) * per_degree


def check_area(values, limit_km2=MAX_AREA_KM2):
    """Normalised bounds and the parts the builder makes, or AreaError."""
    if not isinstance(values, (list, tuple)) or len(values) != 4:
        raise AreaError('invalid', 'bounds need four numbers: west, south, east, north')
    numbers = []
    for value in values:
        if isinstance(value, str) and value.strip():
            try:
                value = float(value)
            except ValueError:
                raise AreaError('invalid', 'bounds need four numbers: west, south, east, north') from None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise AreaError('invalid', 'bounds need four finite numbers')
        numbers.append(float(value))
    west, south, east, north = numbers
    if abs(west) > 540 or abs(east) > 540 or abs(south) > 90 or abs(north) > 90 or south > north:
        raise AreaError('invalid', 'bounds are outside the globe or south lies north of north')
    if abs(south) > MAX_LATITUDE or abs(north) > MAX_LATITUDE:
        raise AreaError('polar', f'areas beyond {MAX_LATITUDE}° are outside the terrain sources')
    west, east = _round(_wrap(west)), _round(_wrap(east))
    south, north = _round(south), _round(north)
    if east == -180 and west > east:
        east = 180.0
    if west == 180 and east < west:
        west = -180.0
    if west == east or south == north:
        raise AreaError('empty', 'the area has no size')
    bounds = [west, south, east, north]
    if min(sides_m(bounds)) < MIN_SIDE_M:
        raise AreaError('too-small', f'each side needs at least {MIN_SIDE_M} m')
    km2 = area_km2(bounds)
    if km2 > limit_km2:
        raise AreaError('too-large', f'{km2:.0f} km² is more than the {limit_km2} km² of one request')
    crosses = west > east
    parts = [[west, south, 180.0, north], [-180.0, south, east, north]] if crosses else [bounds]
    return {'bounds': bounds, 'km2': round(km2, 2), 'crosses_antimeridian': crosses,
            'parts': [{'bounds': p, 'km2': round(area_km2(p), 2)} for p in parts]}


def _js_number(value):
    """A number as JavaScript's JSON.stringify writes it (1.0 -> 1, 30.36 -> 30.36)."""
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e21:
        return str(int(value))
    return json.dumps(value)


def canonical_json(value):
    """Keys sorted, no spaces, numbers as JavaScript writes them: the bytes src/selection.ts hashes."""
    if isinstance(value, dict):
        return '{' + ','.join(json.dumps(k, ensure_ascii=False) + ':' + canonical_json(value[k])
                              for k in sorted(value) if value[k] is not None) + '}'
    if isinstance(value, (list, tuple)):
        return '[' + ','.join(canonical_json(v) for v in value) + ']'
    if isinstance(value, bool) or value is None:
        return json.dumps(value)
    if isinstance(value, (int, float)):
        return _js_number(value)
    return json.dumps(value, ensure_ascii=False)


def build_key(bounds, *, release, profile, inputs=INPUTS, target='beamng', edits=()):
    """What a pack build depends on, and nothing about how the area was viewed."""
    checked = check_area(bounds, limit_km2=math.inf)
    text = canonical_json({'bounds': checked['bounds'], 'edits': list(edits), 'inputs': inputs,
                           'profile': profile, 'release': release, 'target': target})
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:24]


def read_marker(doc, root=ROOT):
    """A request marker checked against the contract and the pinned release; ValueError otherwise.
    The key is computed again here: a marker cannot name an area other than its key's."""
    if not isinstance(doc, dict) or doc.get('schema') != SCHEMA or doc.get('kind') != 'area':
        raise ValueError('not an area request')
    release = pin(root)
    if doc.get('target') != 'beamng':
        raise ValueError('unsupported target')
    if doc.get('release') != release['release'] or doc.get('profile') != release['profile']['id']:
        raise ValueError(f"the request is for {doc.get('release')} / {doc.get('profile')}, the server builds "
                         f"{release['release']} / {release['profile']['id']}")
    if doc.get('inputs') != INPUTS:
        raise ValueError('unsupported inputs')
    if not isinstance(doc.get('submitted'), str) or not STAMP.match(doc['submitted']):
        raise ValueError('bad submission time')
    checked = check_area(doc.get('bounds'))
    edits = doc.get('edits', [])
    if not isinstance(edits, list) or len(edits) > 8 or not all(isinstance(e, str) and EDIT_REF.match(e) for e in edits) \
            or len({e.split('@')[0] for e in edits}) != len(edits):
        raise ValueError('bad edits')
    if edits and not (release['minimum'].get('editsLayer') or {}).get('planet'):
        raise ValueError(f"the pinned release {release['release']} does not apply edit layers")
    key = build_key(checked['bounds'], release=doc['release'], profile=doc['profile'], edits=edits)
    if doc.get('key') != key or doc.get('id') != 'area-' + key:
        raise ValueError('the key does not match the area')
    sources = doc.get('sources')
    if not isinstance(sources, list) or not all(isinstance(s, str) and re.fullmatch(r'[a-z0-9-]{1,80}', s) for s in sources):
        raise ValueError('bad sources')
    return dict(checked, key=key, id=doc['id'], release=doc['release'], profile=doc['profile'],
                submitted=doc['submitted'], sources=sources, edits=edits)


def covering_sources(area, boundaries, available):
    """The smallest Geofabrik extract that holds each part (real polygons, not the site's boxes)."""
    import places
    found = []
    for part in area['parts']:
        key = places.smallest_covering(boundaries, part['bounds'], available)
        if key is None:
            raise ValueError('no single regional source covers this area')
        found.append(key)
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    c = sub.add_parser('check', help='check a request marker')
    c.add_argument('marker')
    k = sub.add_parser('key', help='the build key of bounds under the pinned release')
    k.add_argument('bounds', help='west,south,east,north')
    args = parser.parse_args(argv)
    if args.command == 'check':
        area = read_marker(json.loads(Path(args.marker).read_text(encoding='utf-8')))
        print(json.dumps(area, indent=1))
        return 0
    release = pin()
    print(build_key(args.bounds.split(','), release=release['release'], profile=release['profile']['id']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
