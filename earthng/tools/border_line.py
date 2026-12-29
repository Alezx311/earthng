"""The US-Canada boundary as the short table signstyle.lua keeps (M.CANADA), and how good it is.

  python earthng/tools/border_line.py lsib_us_ca.geojson            # the table's rows, to paste
  python earthng/tools/border_line.py lsib_us_ca.geojson --check    # the table in signstyle.lua is these rows

The line is the U.S. Department of State's Large Scale International Boundaries (LSIB; public
domain, its US-Canada record "Line from IBC", the International Boundary Commission). Its record
as GeoJSON, two parts (Bay of Fundy to Juan de Fuca, Dixon Entrance to the Arctic):

  https://services2.arcgis.com/FiaPA4ga0iQKduv3/arcgis/rest/services/ngda_intb_v1/FeatureServer/0/query
    ?where=CC1='CA' AND CC2='US' OR CC1='US' AND CC2='CA'&outFields=*&outSR=4326&f=geojson

Nothing is downloaded here and the game reads no file: the rows are part of signstyle.lua.
"""
import argparse
import json
import math
from pathlib import Path
import re
import sys

STYLES = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/signstyle.lua'
METRES = 111320.0          # a degree of latitude
TOLERANCE = 300            # m the short line may leave the surveyed one: under a 500 m tile
SCALE = 1000               # the table's unit: a thousandth of a degree


def simplify(points, tolerance):
    """Douglas-Peucker in metres, longitude scaled at each piece's own latitude."""
    keep, stack = {0, len(points) - 1}, [(0, len(points) - 1)]
    while stack:
        first, last = stack.pop()
        (x0, y0), (x1, y1) = points[first], points[last]
        kx = METRES * math.cos(math.radians((y0 + y1) / 2))
        dx, dy = (x1 - x0) * kx, (y1 - y0) * METRES
        square = dx * dx + dy * dy
        worst, at = tolerance, None
        for k in range(first + 1, last):
            px, py = (points[k][0] - x0) * kx, (points[k][1] - y0) * METRES
            t = max(0, min(1, (px * dx + py * dy) / square)) if square else 0
            away = math.hypot(px - t * dx, py - t * dy)
            if away > worst:
                worst, at = away, k
        if at is not None:
            keep.add(at)
            stack += [(first, at), (at, last)]
    return [points[k] for k in sorted(keep)]


def parts(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    lines = []
    for feature in data['features']:
        shape = feature['geometry']
        lines += shape['coordinates'] if shape['type'] == 'MultiLineString' else [shape['coordinates']]
    main, alaska = sorted(lines, key=len, reverse=True)
    if main[0][0] < main[-1][0]:
        main = main[::-1]            # east to west
    if alaska[0][1] > alaska[-1][1]:
        alaska = alaska[::-1]        # south to north
    return main, alaska


def rows(line, tolerance=TOLERANCE, width=112):
    """'lon lat' of the first point, then each point's step from the last, in thousandths."""
    points = [(round(x * SCALE), round(y * SCALE)) for x, y in simplify([tuple(p[:2]) for p in line], tolerance)]
    words, last = [], (0, 0)
    for p in points:
        if p != last:
            words.append(f'{p[0] - last[0]} {p[1] - last[1]}')
        last = p
    out = ['']
    for word in words:
        if out[-1] and len(out[-1]) + len(word) + 1 > width:
            out.append('')
        out[-1] += (' ' if out[-1] else '') + word
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('geojson')
    parser.add_argument('--check', action='store_true', help='compare with the table in signstyle.lua')
    args = parser.parse_args(argv)
    found = [rows(line) for line in parts(args.geojson)]
    if args.check:
        blocks = re.findall(r'\[\[([-\d\s]+)\]\]', STYLES.read_text(encoding='utf-8'))
        same = [b.split() for b in blocks] == [' '.join(r).split() for r in found]
        print('the table is this line' if same else 'the table differs from this line')
        return 0 if same else 1
    for block in found:
        print('\n'.join('    ' + row for row in block) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
