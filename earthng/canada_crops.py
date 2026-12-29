"""Canada's Annual Crop Inventory (AAFC) for a pack: the fields and woods OSM lacks, the crops and the trees.

OSM knows few fields in Canada (3,572 in all of Saskatchewan, 33 with their crop); ground nobody mapped is
drawn as wooded hills. The inventory names the crop of every 30 m of farmland in the ten provinces and Yukon,
every year. enrich() makes a copy of the source tiles in which

- farmland, pasture, grassland, orchards and vineyards stand where OSM has no area of its own;
- a field OSM has without a crop gets the one that covers at least half of it;
- woods stand where OSM has no area of its own, and beside the tiles lies the share of conifers of every 90 m
  of wood (build_woods.py save), by which the woods OSM does not describe are planted. The inventory tells
  coniferous, broadleaf and mixed: within .04 of Nova Scotia's air-photo inventory at both ends.
- a field ends beside a road where people draw its edge. The inventory's roads are one to three pixels of
  "developed" land: what no house stands by goes to the land beside it, and the road's own strip is grass, as
  the ditch is. Left to nobody it would be the region's wild plants: sagebrush and junipers on the prairie.

What OSM already says always wins; nothing goes back to OSM. A field is as square as 30 m pixels let it be, and
its crop is that of YEAR: crops change place every year, fields hardly do.

Data: Agriculture and Agri-Food Canada, Annual Crop Inventory, Open Government Licence - Canada, read from their
image service in sheets of 30 x 30 km. Needs rasterio (requirements-nature.txt) besides requirements-fast.txt.
"""
import argparse
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import shutil
import time
import urllib.parse
import urllib.request

import numpy as np

VERSION = 'canada-crops-5'
YEAR = 2025
SERVICE = f'https://agriculture.canada.ca/imagery-images/rest/services/annual_crop_inventory/{YEAR}/ImageServer/exportImage'
AGENT = 'EarthNG/0.1 (+https://github.com/Alezx311/earthng)'
CREDIT = {'source': 'Agriculture and Agri-Food Canada', 'data': f'Annual Crop Inventory {YEAR}',
          'license': 'Open Government Licence - Canada',
          'url': 'https://open.canada.ca/data/en/dataset/89073037-d2fc-4a6d-9ce9-f0b1bcb48745'}
SYNTHETIC = 9_000_000_000_000    # ids of what is added, over all that is there already: readers want them in order
PIXEL, SHEET = 30, 1000          # m a pixel, pixels a sheet, in EPSG:3979
SPECK = 11                       # pixels: a smaller patch (1 ha) belongs to what surrounds it
SMOOTH = 60.0                    # m: the corners of the pixels a field's outline may cut
LEAST, NARROW = 5000.0, 6.0      # m2 and m (area over half the outline) of a piece worth a field
CUT = 5000.0                     # m: a larger piece is cut along lines this far apart (a forest can cross a whole territory)
COVERED = .5                     # share of an OSM field a crop must cover to name it
TRIES = 4
DEVELOPED = 34
DITCH = {'landuse': 'grass'}
VERGE = 300.0                     # m2 of a ditch worth an area
STREET, HOME = 45.0, 45.0        # m from a road its pixels lie, and from a house the ground is its yard
# m from the middle of a road or a track to the field: the median of the fields drawn by hand in OSM's Nova Scotia
# and Saskatchewan (5,700 of them, 73,000 places). A dual carriageway is two lines, so its median strip goes as well
BESIDE = {'motorway': 30, 'trunk': 30, 'primary': 22, 'secondary': 17, 'tertiary': 15, 'unclassified': 12, 'residential': 14,
          'motorway_link': 15, 'trunk_link': 15, 'primary_link': 15, 'secondary_link': 15, 'tertiary_link': 15, 'rail': 20}
FARM = {120: None, 121: None, 130: 'fallow', 131: 'fallow', 132: 'cereal', 133: 'barley', 134: 'grain', 135: 'millet',
        136: 'oat', 137: 'rye', 138: 'spelt', 139: 'triticale', 140: 'wheat', 141: 'switchgrass', 142: 'sorghum',
        143: 'quinoa', 145: 'wheat', 146: 'wheat', 147: 'maize', 148: 'tobacco', 149: 'ginseng', 150: 'oilseed',
        151: 'borage', 152: 'camelina', 153: 'canola', 154: 'flax', 155: 'mustard', 156: 'safflower', 157: 'sunflower',
        158: 'soybean', 159: 'oilseed', 160: 'pea', 161: 'pea', 162: 'pea', 163: 'chickpea', 167: 'bean', 168: 'bean',
        174: 'lentil', 175: 'vegetable', 176: 'tomato', 177: 'potato', 178: 'sugar_beet', 179: 'vegetable', 180: 'fruit',
        181: 'berry', 182: 'blueberry', 183: 'cranberry', 185: 'berry', 191: 'hop', 193: 'herb', 195: 'buckwheat',
        196: 'canary_seed', 197: 'hemp', 198: 'vetch', 199: None}
WOODS = (200, 210, 220, 230)     # not known which, coniferous, broadleaf, mixed
PURE = (.1, .95)                 # the conifers of a broadleaf and of a coniferous pixel, measured in Nova Scotia
LAND = {**{code: {'natural': 'wood'} for code in WOODS},
        110: {'natural': 'grassland'}, 122: {'landuse': 'meadow'}, 188: {'landuse': 'orchard'}, 189: {'landuse': 'orchard'},
        190: {'landuse': 'vineyard'}, 192: {'landuse': 'grass'},
        **{code: {'landuse': 'farmland', **({'crop': crop} if crop else {})} for code, crop in FARM.items()}}


def require():
    """Say what is missing before the build starts, not in the middle of it."""
    from importlib.util import find_spec
    if find_spec('rasterio') is None:
        raise RuntimeError('the Canadian crops need rasterio: .venv\\Scripts\\python.exe -m pip install -r requirements-nature.txt')


def _open(url):
    import tls
    request = urllib.request.Request(url, headers={'User-Agent': AGENT})
    with urllib.request.urlopen(request, timeout=90, context=tls.context()) as response:
        return response.read()


def sheet(e, n, cache, opener=_open, wait=time.sleep):
    """The class codes of sheet (e, n), north up: SHEET x SHEET uint8, 0 where nothing is known."""
    from rasterio.io import MemoryFile
    from rasterio.errors import RasterioError
    path = Path(cache) / 'canada' / 'crops' / str(YEAR) / f'{e}_{n}.npz'
    if path.exists():
        with np.load(path) as kept:
            return kept['codes']
    side = PIXEL * SHEET
    url = SERVICE + '?' + urllib.parse.urlencode({
        'bbox': f'{e * side},{n * side},{(e + 1) * side},{(n + 1) * side}', 'bboxSR': 3979, 'imageSR': 3979,
        'size': f'{SHEET},{SHEET}', 'format': 'tiff', 'pixelType': 'U8', 'interpolation': 'RSP_NearestNeighbor',
        'renderingRule': '{"rasterFunction":"None"}', 'f': 'image'})
    for attempt in range(1, TRIES + 1):
        try:
            with MemoryFile(opener(url)) as held, held.open() as image:
                codes = image.read(1)
            if codes.shape != (SHEET, SHEET) or codes.dtype != np.uint8:
                raise ValueError(f'an image of {codes.shape} {codes.dtype}')
            break
        except (OSError, http.client.HTTPException, RasterioError, ValueError) as exc:     # a busy server answers in JSON
            if attempt == TRIES:
                raise RuntimeError(f'Canadian crops: the crop inventory did not answer ({exc}). Run the same command again later') from exc
            wait(2 ** attempt)
    path.parent.mkdir(parents=True, exist_ok=True)
    held = io.BytesIO()
    np.savez_compressed(held, codes=codes)
    part = path.with_suffix(f'.{os.getpid()}.part')
    part.write_bytes(held.getvalue())
    os.replace(part, path)
    return codes


def fetch(box, cache, emit=print, opener=_open, wait=time.sleep):
    """(codes, west, north): the class codes over a (w, s, e, n) box in degrees and their corner in EPSG:3979."""
    from pyproj import Transformer
    left, bottom, right, top = Transformer.from_crs(4326, 3979, always_xy=True).transform_bounds(*map(float, box), densify_pts=21)
    # a margin round the box: a field cut by the window's edge is smoothed there, outside the pack
    x0, x1 = int(left // PIXEL) - 20, int(right // PIXEL) + 21
    y0, y1 = int(bottom // PIXEL) - 20, int(top // PIXEL) + 21
    codes = np.zeros((y1 - y0, x1 - x0), np.uint8)
    keys = [(e, n) for e in range(x0 // SHEET, (x1 - 1) // SHEET + 1) for n in range(y0 // SHEET, (y1 - 1) // SHEET + 1)]
    emit(f'Canadian crops: {len(keys)} sheets of the {YEAR} inventory')
    for e, n in keys:
        got = sheet(e, n, cache, opener, wait)[::-1]                # south up, as y runs
        a0, a1 = max(x0, e * SHEET), min(x1, (e + 1) * SHEET)
        b0, b1 = max(y0, n * SHEET), min(y1, (n + 1) * SHEET)
        codes[b0 - y0:b1 - y0, a0 - x0:a1 - x0] = got[b0 - n * SHEET:b1 - n * SHEET, a0 - e * SHEET:a1 - e * SHEET]
    return codes[::-1].copy(), x0 * PIXEL, y1 * PIXEL


def fields(codes, west, north):
    """([polygon in EPSG:3979], [class code]): neighbours keep one line between them."""
    from affine import Affine
    from rasterio.features import shapes, sieve
    import shapely
    if not np.isin(codes, list(LAND)).any():
        return np.array([]), []
    # one look, one field: winter and spring wheat are both wheat
    looks = [json.dumps(LAND[c], sort_keys=True) for c in LAND]
    first = {look: code for look, code in reversed(list(zip(looks, LAND)))}
    same = np.arange(256, dtype=np.uint8)
    for code, look in zip(LAND, looks):
        same[code] = first[look]
    codes = sieve(same[codes], SPECK, connectivity=4)
    found = list(shapes(codes, mask=np.isin(codes, list(LAND)), transform=Affine(PIXEL, 0, west, 0, -PIXEL, north)))
    if not found:
        return np.array([]), []
    outlines = np.array([shapely.geometry.shape(g) for g, _ in found])
    return shapely.make_valid(shapely.coverage_simplify(outlines, SMOOTH)), [int(code) for _, code in found]


def trees(codes):
    """The conifers of the inventory's woods by squares of 3 x 3 pixels (build_woods.py codes), the same corner."""
    import build_woods
    h, w = (n // 3 for n in codes.shape)
    squares = codes[:h * 3, :w * 3]
    halves, wood = np.zeros((h, w), np.int64), np.zeros((h, w), np.int64)
    for a in range(3):
        for b in range(3):
            of = squares[a::3, b::3]
            halves += (of == 210) * 2 + (of == 230)
            wood += (of >= 210) & (of <= 230)
    return build_woods.codes(halves, wood, PURE, enough=3)


def roadless(codes, west, north, roads, homes):
    """The codes with a road's own pixels given to the land beside it, but where a home stands by."""
    from affine import Affine
    from rasterio.features import rasterize
    import shapely
    if not len(roads) or not (codes == DEVELOPED).any():
        return codes
    near = lambda shapes, by: rasterize(shapely.buffer(shapes, by, quad_segs=2), codes.shape, transform=Affine(PIXEL, 0, west, 0, -PIXEL, north)) > 0
    open_ = (codes == DEVELOPED) & near(roads, STREET)
    if len(homes):
        open_ &= ~near(homes, HOME)
    codes, open_ = np.pad(codes, 1), np.pad(open_, 1)
    for _ in range(3):                                  # from both sides in, a pixel at a time
        found, still = codes.copy(), open_.copy()
        for axis, by in ((0, 1), (0, -1), (1, 1), (1, -1)):
            take = still & ~np.roll(open_, by, axis)
            found[take] = np.roll(codes, by, axis)[take]
            still &= ~take
        codes, open_ = found, still
    return codes[1:-1, 1:-1]


def _read(path, to):
    """([(('w'|'r', id), tags, polygon) of OSM's fields], [every other area that has a ground of its own],
    {id: (line, metres to the field)} of its roads, [a corner of each building]) in EPSG:3979."""
    from osmium_compat import osmium
    import fast_style
    import shapely
    factory, farms, others, roads, homes = osmium.geom.WKBFactory(), [], [], {}, []

    class Reader(osmium.SimpleHandler):
        def way(self, w):
            if 'building' in w.tags:
                homes.append((w.nodes[0].location.lon, w.nodes[0].location.lat))
            by = BESIDE.get(w.tags.get('highway') or w.tags.get('railway'))
            if by and all(w.tags.get(k, 'no') == 'no' for k in ('bridge', 'tunnel')) and len(w.nodes) > 1:
                roads[w.id] = [(n.location.lon, n.location.lat) for n in w.nodes], by

        def area(self, a):
            tags = dict(a.tags)
            kind = fast_style.ground_kind(tags) or ('water' if tags.get('natural') == 'water' or tags.get('waterway') == 'riverbank' else None)
            if not kind:
                return
            try:
                shape = shapely.from_wkb(factory.create_multipolygon(a))
            except RuntimeError:
                return                                              # a broken ring: fast_sources skips it as well
            shape = shapely.make_valid(shapely.transform(shape, lambda p: np.c_[to.transform(*p.T)]))
            others.append(shape)
            if kind == 'farmland':
                farms.append((('w' if a.from_way() else 'r', a.orig_id()), tags, shape))

    Reader().apply_file(str(path), locations=True)
    metres = lambda p: np.c_[to.transform(*p.T)]
    return (farms, others, {i: (shapely.transform(shapely.LineString(line), metres), by) for i, (line, by) in roads.items()},
            metres(np.array(homes)) if homes else np.zeros((0, 2)))


def _polygons(shape):
    if shape.geom_type == 'Polygon':
        return [] if shape.is_empty else [shape]
    return [p for part in getattr(shape, 'geoms', ()) for p in _polygons(part)]


def _cut(shape):
    """shape in pieces of at most CUT x CUT metres, along the same lines everywhere."""
    import shapely
    w, s, e, n = shape.bounds
    if max(e - w, n - s) <= CUT:
        return [shape]
    shapely.prepare(shape)
    pieces = []
    for i in range(int(w // CUT), int(e // CUT) + 1):
        for j in range(int(s // CUT), int(n // CUT) + 1):
            box = shapely.box(i * CUT, j * CUT, (i + 1) * CUT, (j + 1) * CUT)
            if shape.intersects(box):
                pieces.append(box if shape.contains(box) else shapely.intersection(shape, box))
    return pieces


def plan(tiles, codes, west, north):
    """({(kind, id): {'crop': ...}}, new areas [(polygon in degrees, tags)], counts)."""
    import fast_style
    import shapely
    from pyproj import Transformer
    to = Transformer.from_crs(4326, 3979, always_xy=True)
    index = json.loads((Path(tiles) / 'index.json').read_text(encoding='utf-8'))
    lent, mapped, known, others, roads, homes = {}, set(), [], [], {}, []
    for tile in index['tiles'].values():
        farms, areas, lines, corners = _read(Path(tiles) / tile['file'], to)
        known.append(farms)
        others += areas
        roads.update(lines)
        homes.append(corners)
    lines, away = np.array([line for line, _ in roads.values()], object), np.array([by for _, by in roads.values()], float)
    shapes, kinds = fields(roadless(codes, west, north, lines, shapely.points(np.concatenate(homes)) if homes else []), west, north)
    tree = shapely.STRtree(shapes)
    for farms in known:
        for key, tags, polygon in farms:
            mapped.add(key)
            if 'crop' in tags or key in lent or not polygon.area:
                continue
            share = {}
            for k in tree.query(polygon, predicate='intersects'):
                crop = LAND[kinds[k]].get('crop')
                if crop:
                    share[crop] = share.get(crop, 0) + shapely.intersection(shapes[k], polygon).area / polygon.area
            if share and max(share.values()) >= COVERED:
                lent[key] = {'crop': max(share, key=share.get)}
    strips = shapely.buffer(shapely.simplify(lines, 2.0), away, quad_segs=2) if len(lines) else []
    new, ditches, taken, beside = [], 0, shapely.STRtree(others), shapely.STRtree(strips)
    box = shapely.box(*index['package_box'])
    for shape, code in ((piece, code) for shape, code in zip(shapes, kinds) for piece in _cut(shape)):
        near = taken.query(shape, predicate='intersects')
        if len(near):
            shape = shapely.difference(shape, shapely.union_all([others[k] for k in near]))
        parts = [(part, LAND[code]) for part in _polygons(shape)]
        near = beside.query(shape, predicate='intersects') if 'meadow' != fast_style.ground_kind(LAND[code]) else ()
        if len(near):               # (a pasture is grass up to the road as it is)
            strip = shapely.union_all([strips[k] for k in near])
            parts = [(part, LAND[code]) for part in _polygons(shapely.difference(shape, strip))]
            parts += [(part, DITCH) for part in _polygons(shapely.intersection(shape, strip))]
        for part, land in parts:
            if part.area < VERGE if land is DITCH else part.area < LEAST or part.area < NARROW * part.length / 2:
                continue
            for piece in _polygons(shapely.intersection(shapely.transform(part, lambda p: np.c_[to.transform(*p.T, direction='INVERSE')]), box)):
                w, s, e, n = piece.bounds
                tags = {**land, 'source': 'AAFC'}
                if 'crop' in tags:      # its rows, the same way in every cell that has a part of it (generator.lua FIELD)
                    tags['e2r:rows'] = 'y' if n - s > (e - w) * np.cos(np.radians((s + n) / 2)) else 'x'
                ditches += land is DITCH
                new.append((piece, tags))
    woods = sum(tags.get('natural') == 'wood' for _, tags in new)
    return lent, new, {'known': len(mapped), 'crops': len(lent), 'added': len(new) - ditches - woods, 'woods': woods}


def _write_tile(src, dst, updates, areas):
    """src copied to dst with the updates, and the areas after its own objects: [(rings [(way id, [(node id, lon, lat),
    ...]), ...] outer first, relation id, tags), ...]. One ring is a closed way, more are a multipolygon."""
    from osmium_compat import osmium
    from osmium.osm import mutable
    counts = {'nodes': 0, 'ways': 0, 'relations': 0}
    part = Path(str(dst) + '.part')
    part.unlink(missing_ok=True)
    writer = osmium.SimpleWriter(osmium.io.File(str(part), 'pbf'))
    phase = ['n']

    def flush(to):
        if phase[0] == 'n' and to != 'n':
            for rings, _, _ in areas:
                for _, nodes in rings:
                    for i, lon, lat in nodes:
                        writer.add_node(mutable.Node(id=i, location=(lon, lat), version=1))
                    counts['nodes'] += len(nodes)
            phase[0] = 'w'
        if phase[0] == 'w' and to not in ('n', 'w'):
            for rings, _, tags in areas:
                for i, nodes in rings:
                    refs = [p[0] for p in nodes]
                    writer.add_way(mutable.Way(id=i, nodes=refs + refs[:1], version=1, tags=tags if len(rings) == 1 else {}))
                counts['ways'] += len(rings)
            phase[0] = 'r'
        if to is None:
            for rings, i, tags in areas:
                if len(rings) > 1:
                    members = [('w', way, 'inner' if k else 'outer') for k, (way, _) in enumerate(rings)]
                    writer.add_relation(mutable.Relation(id=i, members=members, version=1, tags={'type': 'multipolygon', **tags}))
                    counts['relations'] += 1

    try:
        for obj in osmium.FileProcessor(str(src)):
            kind = obj.type_str()
            flush(kind)
            add = updates.get((kind, obj.id))
            if add:
                obj = obj.replace(tags={**dict(obj.tags), **add})
            {'n': writer.add_node, 'w': writer.add_way, 'r': writer.add_relation}[kind](obj)
            counts[{'n': 'nodes', 'w': 'ways', 'r': 'relations'}[kind]] += 1
        flush(None)
    finally:
        writer.close()
    part.replace(dst)
    return counts


def enrich(tiles, cache, emit=print, opener=_open):
    """The source tiles directory with the inventory's fields joined on, built once next to tiles."""
    require()
    import shapely
    tiles = Path(tiles)
    index = json.loads((tiles / 'index.json').read_text(encoding='utf-8'))
    codes, west, north = fetch(index['package_box'], cache, emit, opener)
    digest = hashlib.sha256((VERSION + json.dumps([YEAR, index['tiles'], west, north], sort_keys=True)).encode() + codes.tobytes()).hexdigest()[:8]
    out = tiles.with_name(f'{tiles.name}-crops-{digest}')
    if (out / 'index.json').is_file():
        emit(f'Canadian crops: reusing {out.name}')
        return out
    updates, new, counts = plan(tiles, codes, west, north)
    emit('Canadian crops: {added} fields and pastures added to the {known} fields OSM has, {crops} of those got their crop; '
         '{woods} woods added'.format(**counts))
    ident, areas = SYNTHETIC, []
    for piece, tags in new:
        rings = []
        for ring in (piece.exterior, *piece.interiors):
            nodes = [(ident + k, lon, lat) for k, (lon, lat) in enumerate(list(ring.coords)[:-1], 1)]
            ident += len(nodes) + 1
            rings.append((ident, nodes))
        ident += 1
        areas.append((rings, ident, tags))
    bounds = shapely.STRtree([piece for piece, _ in new])
    work = out.with_name(out.name + '.part')
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    for tile in index['tiles'].values():
        dst = work / tile['file']
        inside = [areas[k] for k in sorted(bounds.query(shapely.box(*tile['coverage']), predicate='intersects').tolist())]
        tile.update(_write_tile(tiles / tile['file'], dst, updates, inside),
                    bytes=dst.stat().st_size, sha256=hashlib.sha256(dst.read_bytes()).hexdigest())
    found = trees(codes)
    if found.any():
        import build_woods
        build_woods.save(work / 'woods.npz', found, west, north, 3 * PIXEL, 3979)
        index['woods'] = 'woods.npz'
    index['crop_inventory'] = {'version': VERSION, 'year': YEAR, **counts,
                               'attribution': f"{CREDIT['source']}, {CREDIT['data']} ({CREDIT['license']})"}
    (work / 'index.json').write_text(json.dumps(index, indent=1), encoding='utf-8')
    if out.exists():
        shutil.rmtree(out)
    import sysmem
    sysmem.replace_dir(work, out)
    return out


def credit(index):
    """CREDIT where the tiles hold the inventory's fields, else None."""
    found = index.get('crop_inventory') or {}
    return CREDIT if any(found.get(k) for k in ('added', 'crops', 'woods')) else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('tiles', type=Path, help='source tiles directory (osm_tiles index.json)')
    parser.add_argument('--cache', type=Path, required=True, help='where the inventory\'s sheets are kept')
    a = parser.parse_args()
    started = time.time()
    print(enrich(a.tiles, a.cache), f'{time.time() - started:.0f} s')


if __name__ == '__main__':
    main()
