import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

import canada_crops as crops

try:
    import shapely
    from pyproj import Transformer
    from osmium_compat import osmium
except ImportError:
    shapely = None
try:
    import rasterio
except ImportError:            # an authoring-only requirement
    rasterio = None

WHEAT, SPRING, CANOLA, PASTURE, SPRUCE, MAPLE, MIXED, TOWN = 145, 146, 153, 122, 210, 220, 230, 34


class CreditTests(unittest.TestCase):
    def test_the_credit_follows_the_tiles(self):
        self.assertIsNone(crops.credit({}))
        self.assertIsNone(crops.credit({'crop_inventory': {'added': 0, 'crops': 0}}))
        self.assertEqual(crops.credit({'crop_inventory': {'added': 0, 'crops': 2}}), crops.CREDIT)


@unittest.skipUnless(shapely and rasterio, 'shapely, pyproj, osmium and rasterio')
class FieldTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.to = Transformer.from_crs(4326, 3979, always_xy=True)
        x, y = self.to.transform(-108.0, 51.55)
        self.west, self.north = round(x / 30) * 30, round(y / 30) * 30

    def codes(self, *patches, size=100, fill=TOWN):
        out = np.full((size, size), fill, np.uint8)
        for r0, r1, c0, c1, code in patches:
            out[r0:r1, c0:c1] = code
        return out

    def ring(self, r0, r1, c0, c1):
        """The corners of a block of pixels in degrees."""
        at = [(self.west + c * 30, self.north - r * 30) for r, c in ((r0, c0), (r0, c1), (r1, c1), (r1, c0))]
        return [self.to.transform(*p, direction='INVERSE') for p in at]

    def tiles(self, areas=(), size=100, split=False):
        """areas: [(corners, tags)], as closed ways, a road's not. split: the same data as two tiles, west and east."""
        from osmium.osm import mutable
        folder = self.root / 'tiles'
        folder.mkdir()
        around = np.array(self.ring(0, size, 0, size))
        (w, s), (e, n) = around.min(0), around.max(0)
        covers = {'a': [w, s, e, n]} if not split else {'a': [w, s, (w + e) / 2, n], 'b': [(w + e) / 2, s, e, n]}
        for name in covers:
            writer = osmium.SimpleWriter(str(folder / f'{name}.osm.pbf'))
            for i, (points, _) in enumerate(areas):
                for k, p in enumerate(points):
                    writer.add_node(mutable.Node(id=i * 10 + k + 1, location=p, version=1))
            for i, (points, tags) in enumerate(areas):
                refs = [i * 10 + k + 1 for k in range(len(points))]
                writer.add_way(mutable.Way(id=i + 1, nodes=refs if 'highway' in tags else refs + refs[:1], version=1, tags=tags))
            writer.close()
        (folder / 'index.json').write_text(json.dumps({'package_box': [w, s, e, n], 'tiles': {
            name: {'file': f'{name}.osm.pbf', 'coverage': cover} for name, cover in covers.items()}}))
        return folder

    def km2(self, polygon):
        return shapely.transform(polygon, lambda p: np.c_[self.to.transform(*p.T)]).area / 1e6

    def read(self, folder, name='a'):
        """{(kind, id): (tags, polygon in degrees)} of a tile's areas, as fast_sources reads them."""
        found, factory = {}, osmium.geom.WKBFactory()

        class Reader(osmium.SimpleHandler):
            def area(self, a):
                found['w' if a.from_way() else 'r', a.orig_id()] = dict(a.tags), shapely.from_wkb(factory.create_multipolygon(a))
        Reader().apply_file(str(folder / f'{name}.osm.pbf'), locations=True)
        return found

    def service(self, codes):
        """An image service that has `codes` at (west, north) and nothing elsewhere."""
        from urllib.parse import parse_qs, urlsplit
        from affine import Affine
        from rasterio.io import MemoryFile
        self.asked = []

        def opener(url):
            left, bottom, right, top = map(float, parse_qs(urlsplit(url).query)['bbox'][0].split(','))
            self.asked.append((left, top))
            image = np.zeros((crops.SHEET, crops.SHEET), np.uint8)
            r0, c0 = round((top - self.north) / 30), round((self.west - left) / 30)
            for r in range(codes.shape[0]):
                for c in range(codes.shape[1]):
                    if 0 <= r + r0 < crops.SHEET and 0 <= c + c0 < crops.SHEET:
                        image[r + r0, c + c0] = codes[r, c]
            with MemoryFile() as held:
                with held.open(driver='GTiff', width=crops.SHEET, height=crops.SHEET, count=1, dtype='uint8', crs='EPSG:3979',
                               transform=Affine(30, 0, left, 0, -30, top)) as out:
                    out.write(image, 1)
                return held.read()
        return opener

    def test_neighbours_share_one_line_and_specks_belong_to_the_field(self):
        codes = self.codes((10, 60, 10, 40, WHEAT), (10, 60, 40, 80, CANOLA))
        codes[10:60, 25:40] = SPRING                    # one wheat to look at
        codes[30:32, 20:23] = CANOLA                    # 6 pixels
        for r in range(10, 60):                         # a slanting edge comes in stairs
            codes[r, 80:80 + (r - 10) // 5] = CANOLA
        shapes, kinds = crops.fields(codes, self.west, self.north)
        self.assertEqual(sorted(crops.LAND[k]['crop'] for k in kinds), ['canola', 'wheat'])
        self.assertLess(shapely.intersection(*shapes).area, 1)
        self.assertAlmostEqual(shapely.intersection(shapely.boundary(shapes[0]), shapely.boundary(shapes[1])).length, 1500, delta=60)
        self.assertLess(shapely.get_num_coordinates(shapes).sum(), 24)
        self.assertAlmostEqual(shapely.area(shapes).sum() / 900, np.isin(codes, list(crops.LAND)).sum(), delta=40)
        self.assertEqual(len(crops.fields(self.codes(), self.west, self.north)[0]), 0)

    def test_osm_wins_and_its_own_field_gets_the_crop_that_covers_it(self):
        wood = self.ring(10, 60, 10, 30), {'natural': 'wood'}
        field = self.ring(60, 80, 10, 40), {'landuse': 'farmland'}
        named = self.ring(80, 95, 10, 40), {'landuse': 'farmland', 'crop': 'hop'}
        mixed = self.ring(62, 80, 50, 90), {'landuse': 'farmland'}
        codes = self.codes((10, 95, 10, 40, CANOLA), (62, 80, 50, 66, WHEAT), (62, 80, 66, 82, CANOLA), (5, 40, 50, 90, PASTURE))
        lent, new, counts = crops.plan(self.tiles([wood, field, named, mixed]), codes, self.west, self.north)
        self.assertEqual(lent, {('w', 2): {'crop': 'canola'}})
        self.assertEqual(sorted(tags.get('crop', tags['landuse']) for _, tags in new), ['canola', 'meadow'])
        self.assertAlmostEqual(sum(self.km2(p) for p, t in new if 'crop' in t), 50 * 10 * 900 / 1e6, delta=.03)
        self.assertEqual(counts, {'known': 3, 'crops': 1, 'added': 2, 'woods': 0})

    def test_a_field_ends_beside_the_road_not_at_its_pixels(self):
        codes = self.codes((10, 90, 10, 49, WHEAT), (10, 90, 49, 51, TOWN), (10, 90, 51, 90, CANOLA))
        codes[60:64, 45:55] = TOWN                          # a farm with its yard, across the road
        road = self.ring(10, 90, 50, 50)[:3:2], {'highway': 'unclassified'}
        home = self.ring(61, 62, 52, 52.4), {'building': 'house'}
        _, new, _ = crops.plan(self.tiles([road, home]), codes, self.west, self.north)
        flat = lambda p: shapely.transform(p, lambda q: np.c_[self.to.transform(*q.T)])
        middle, yard = (shapely.LineString([(self.west + c * 30, self.north - r * 30) for r, c in ends]) for ends in
                        (((15, 50), (55, 50)), ((61.5, 51.5), (61.5, 53))))
        found = {tags['crop']: flat(p) for p, tags in new if 'crop' in tags}
        self.assertEqual(sorted(found), ['canola', 'wheat'])
        for shape in found.values():
            self.assertAlmostEqual(shape.distance(middle), crops.BESIDE['unclassified'], delta=1)
        self.assertGreater(found['canola'].distance(yard), 5, 'the yard is no field')
        # what lies between is the ditch's grass, up to the road, and not under a second area
        ditches = [flat(p) for p, tags in new if tags['landuse'] == 'grass']
        self.assertLess(shapely.union_all(ditches).distance(middle), 1)
        self.assertGreater(shapely.union_all(ditches).intersection(middle.buffer(10)).area, .9 * middle.buffer(10).area)
        self.assertLess(max(shapely.union_all(ditches).intersection(p).area for p in found.values()), 1)
        # the pixels of a street nobody drew stay what they are
        self.assertTrue((crops.roadless(codes, self.west, self.north, [], []) == codes).all())

    def test_the_rows_lie_along_the_whole_field(self):
        codes = self.codes((10, 90, 10, 30, WHEAT), (40, 60, 35, 95, CANOLA))
        _, new, _ = crops.plan(self.tiles(), codes, self.west, self.north)
        self.assertEqual({t['crop']: t['e2r:rows'] for _, t in new}, {'wheat': 'y', 'canola': 'x'})

    def test_the_tiles_hold_the_fields_with_their_holes(self):
        codes = self.codes((10, 90, 10, 90, CANOLA), (40, 60, 40, 60, TOWN))
        source = self.tiles([(self.ring(2, 6, 2, 6), {'building': 'yes'})], split=True)
        said, before = [], {p.name: p.read_bytes() for p in source.iterdir()}
        out = crops.enrich(source, self.root / 'cache', said.append, self.service(codes))
        for name in 'ab':
            found = self.read(out, name)
            (key, (tags, shape)), = ((k, v) for k, v in found.items() if 'crop' in v[0])
            self.assertEqual((key[0], tags['landuse'], tags['crop'], tags['source']), ('r', 'farmland', 'canola', 'AAFC'))
            self.assertAlmostEqual(self.km2(shape), (80 * 80 - 20 * 20) * 900 / 1e6, delta=.05)
            self.assertIn(('w', 1), found)
            ids = [(o.type_str(), o.id) for o in osmium.FileProcessor(str(out / f'{name}.osm.pbf'))]
            self.assertEqual(ids, sorted(ids, key=lambda o: ('nwr'.index(o[0]), o[1])))     # the area reader insists
        index = json.loads((out / 'index.json').read_text())
        self.assertEqual(crops.credit(index), crops.CREDIT)
        self.assertEqual(index['tiles']['a']['bytes'], (out / 'a.osm.pbf').stat().st_size)
        self.assertEqual({p.name: p.read_bytes() for p in source.iterdir()}, before)       # the source stays as it was
        asked = len(self.asked)
        self.assertEqual(crops.enrich(source, self.root / 'cache', said.append, self.service(codes)), out)
        self.assertEqual((asked > 0, self.asked), (True, []))                               # kept sheets are not asked for again

    def test_woods_osm_lacks_stand_whole_and_osm_keeps_its_own(self):
        codes = self.codes((10, 50, 10, 50, SPRUCE), (10, 50, 50, 90, MIXED), (50, 90, 10, 90, MAPLE))
        lake = self.ring(20, 40, 20, 40), {'natural': 'water'}
        _, new, counts = crops.plan(self.tiles([lake]), codes, self.west, self.north)
        self.assertEqual([t for _, t in new], [{'natural': 'wood', 'source': 'AAFC'}])      # one wood, whatever grows where
        self.assertAlmostEqual(self.km2(new[0][0]), (80 * 80 - 20 * 20) * 900 / 1e6, delta=.05)
        self.assertEqual((counts['woods'], counts['added']), (1, 0))

    def test_a_wood_of_many_kilometres_comes_in_pieces(self):
        whole = shapely.box(1200, 700, 14000, 6000).difference(shapely.box(6000, 1000, 6500, 1500))
        pieces = crops._cut(whole)
        self.assertEqual(len(pieces), 6)
        self.assertAlmostEqual(sum(p.area for p in pieces), whole.area)
        self.assertTrue(all(max(p.bounds[2] - p.bounds[0], p.bounds[3] - p.bounds[1]) <= crops.CUT for p in pieces))

    def test_the_trees_reach_the_regions_own_grid(self):
        import struct
        import build_woods
        import fast_sources
        codes = self.codes((0, 100, 0, 50, SPRUCE), (0, 100, 50, 100, MAPLE), (40, 60, 40, 60, MIXED))
        out = crops.enrich(self.tiles(), self.root / 'cache', lambda *_: None, self.service(codes))
        index = json.loads((out / 'index.json').read_text())
        self.assertEqual(crops.credit(index), crops.CREDIT)
        lon, lat = self.to.transform(self.west + 1500, self.north - 1500, direction='INVERSE')
        frame = fast_sources.Frame.at(lon, lat)
        cells = [(i, j) for i in (-1, 0) for j in (-1, 0)]
        data = build_woods.region_file(out / index['woods'], frame, cells, 1000)
        magic, x, y, step, w, h = struct.unpack('<4siiHHH', data[:18])
        self.assertEqual((magic, x, y, step, w, h, len(data)), (b'EWG1', -1000, -1000, 100, 20, 20, 18 + 400))

        def share(px, py):
            x, y = frame.local(*[[v] for v in self.to.transform(self.west + px * 30, self.north - py * 30, direction='INVERSE')])
            return (data[18 + int((y[0] + 1000) // 100) * 20 + int((x[0] + 1000) // 100)] - 1) / 20
        self.assertEqual((share(30, 30), share(70, 70)), (.95, .1))
        self.assertAlmostEqual(share(50, 50), .5, delta=.06)
        self.assertIsNone(build_woods.region_file(out / index['woods'], frame, [(500, 500)], 1000))

    def test_a_service_that_answers_with_words_is_asked_again_then_said(self):
        waits = []
        with self.assertRaisesRegex(RuntimeError, 'did not answer'):
            crops.sheet(0, 0, self.root, lambda url: b'{"error":{"code":500}}', waits.append)
        self.assertEqual(waits, [2, 4, 8])
        self.assertFalse(list(self.root.rglob('*.npz')))
        answers = [OSError('reset'), None]
        good = self.service(self.codes())

        def once(url):
            if answers.pop(0):
                raise OSError('reset')
            return good(url)
        self.assertEqual(crops.sheet(0, 0, self.root, once, waits.append).shape, (crops.SHEET, crops.SHEET))


if __name__ == '__main__':
    unittest.main()
