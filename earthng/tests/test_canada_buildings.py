import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest

import numpy as np

import canada_buildings as national

try:
    import shapely
    from pyproj import Transformer
    from osmium_compat import osmium
except ImportError:
    shapely = None
try:
    import duckdb
except ImportError:            # an authoring-only requirement
    duckdb = None


class HeightTests(unittest.TestCase):
    def test_a_houses_ridge_and_a_halls_roof_are_at_the_measured_top(self):
        house = national.height_tags(6.0, 120)
        self.assertAlmostEqual(float(house['height']) + float(house['roof:height']), 6.0, delta=.11)
        self.assertEqual(national.height_tags(14.0, 2000), {'height': '14.0'})
        self.assertEqual(national.height_tags(0, 120), {})
        self.assertEqual(national.height_tags(-5, 120), {})

    def test_the_credit_follows_the_tiles(self):
        self.assertIsNone(national.credit({}))
        self.assertIsNone(national.credit({'national_buildings': {'added': 0, 'heights': 0}}))
        self.assertEqual(national.credit({'national_buildings': {'added': 0, 'heights': 3}}), national.CREDIT)


@unittest.skipUnless(shapely, 'shapely, pyproj and osmium')
class TileTests(unittest.TestCase):
    def setUp(self):
        self.to = Transformer.from_crs(4326, 3979, always_xy=True)
        self.back = Transformer.from_crs(3979, 4326, always_xy=True)
        self.cx, self.cy = self.to.transform(-63.65, 44.655)
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)

    def box(self, x, y, w, h):
        return [self.back.transform(self.cx + a, self.cy + b) for a, b in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]

    def outline(self, x, y, w, h, top=6.0):
        return shapely.Polygon(self.box(x, y, w, h)), top

    def tiles(self, buildings, roads=(), split=False):
        """buildings: [(corners, tags)]; roads: [(x0, y0, x1, y1)]. split: the same data as two tiles, west and east."""
        from osmium.osm import mutable
        tiles = self.root / 'tiles'
        tiles.mkdir()
        lon, lat = self.back.transform(self.cx, self.cy)
        whole = [lon - .003, lat - .002, lon + .003, lat + .002]
        parts = {'a': whole} if not split else {'a': [*whole[:2], lon, whole[3]], 'b': [lon, *whole[1:]]}
        index = {'package_box': whole, 'tiles': {}}
        for name, cover in parts.items():
            path = tiles / f'{name}.osm.pbf'
            writer = osmium.SimpleWriter(str(path))
            ways = [(c + c[:1], t) for c, t in buildings] + [
                ([self.back.transform(self.cx + x, self.cy + y) for x, y in ((a, b), (c, d))], {'highway': 'residential'}) for a, b, c, d in roads]
            for i, (points, _) in enumerate(ways):
                for k, p in enumerate(points):
                    writer.add_node(mutable.Node(id=i * 10 + k + 1, location=p, version=1))
            for i, (points, tags) in enumerate(ways):
                refs = [i * 10 + k + 1 for k in range(len(points))]
                if 'highway' not in tags:
                    refs[-1] = refs[0]
                writer.add_way(mutable.Way(id=i + 1, nodes=refs, tags=tags, version=1))
            writer.close()
            index['tiles'][name] = {'file': path.name, 'coverage': cover, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        (tiles / 'index.json').write_text(json.dumps(index))
        return tiles

    def test_only_what_osm_lacks_is_added_and_never_on_a_road(self):
        tiles = self.tiles([(self.box(0, 0, 10, 10), {'building': 'house'})], [(-60, 50, 60, 50)])
        lent, new, counts = national.plan(tiles, [
            self.outline(2, 1, 9, 10), self.outline(40, 0, 10, 12), self.outline(80, 0, 3, 4), self.outline(-20, 46, 9, 9),
            self.outline(41, 1, 8, 9), self.outline(-60, -40, 10, 10)])
        self.assertEqual(len(new), 2, 'not the known one, the shed, the one on the road or the second survey of one house')
        self.assertEqual((counts['added'], counts['known'], counts['tiny']), (2, 1, 1))
        self.assertTrue(all(tags['building'] == 'yes' and tags['source'] == 'NRCan' and 'height' in tags for _, tags in new))
        self.assertEqual(list(lent), [('w', 1)])
        # with the scan at hand the heights are its business
        lent, new, _ = national.plan(tiles, [self.outline(2, 1, 9, 10), self.outline(40, 0, 10, 12)], heights=False)
        self.assertEqual((lent, new[0][1]), ({}, {'building': 'yes', 'source': 'NRCan'}))

    def test_nothing_is_added_in_a_pond(self):
        tiles = self.tiles([(self.box(0, 0, 40, 30), {'natural': 'water'}), (self.box(100, 0, 8, 8), {'building': 'yes'})])
        _, new, counts = national.plan(tiles, [
            self.outline(10, 10, 12, 10), self.outline(-4, 0, 10, 10), self.outline(-7, 15, 10, 10), self.outline(60, 0, 10, 10)])
        self.assertEqual((len(new), counts['wet']), (2, 2), 'one with its feet wet stands, one mostly in the water does not')

    def test_a_house_with_a_notch_gets_the_rectangle_a_roof_needs(self):
        at = lambda *corners: (shapely.Polygon([self.back.transform(self.cx + x, self.cy + y) for x, y in corners]), 6.0)
        notch = ((0, 0), (12, 0), (12, 5), (8, 5), (8, 10), (0, 10))                # 100 of 120 m2
        tiles = self.tiles([(self.box(60, 0, 8, 8), {'building': 'yes'})])
        flat = lambda ring: shapely.transform(shapely.Polygon(ring), lambda p: np.c_[self.to.transform(*p.T)])
        _, new, _ = national.plan(tiles, [at(*notch)])
        self.assertEqual(len(new[0][0]), 4)
        self.assertAlmostEqual(flat(new[0][0]).area, 100, delta=.5)
        self.assertGreater(flat(new[0][0]).intersection(shapely.Polygon([(self.cx + x, self.cy + y) for x, y in notch])).area, 80)
        # an L stays one, and so does one whose rectangle would reach into a neighbour
        _, new, _ = national.plan(tiles, [at((0, 0), (12, 0), (12, 4), (4, 4), (4, 12), (0, 12))])
        self.assertEqual(len(new[0][0]), 6)
        _, new, _ = national.plan(tiles, [at((54, 0), (59.5, 0), (59.5, 8.5), (64, 8.5), (64, 14), (54, 14))])
        self.assertEqual(len(new[0][0]), 6)

    def test_what_osm_says_of_a_height_stays(self):
        tiles = self.tiles([(self.box(0, 0, 10, 10), {'building': 'yes', 'building:levels': '3'}),
                            (self.box(30, 0, 10, 10), {'building': 'yes', 'roof:height': '1'}),
                            (self.box(60, 0, 40, 40), {'building': 'yes'}), (self.box(-40, 0, 10, 10), {'building': 'roof'})])
        lent, new, _ = national.plan(tiles, [self.outline(0, 0, 10, 10), self.outline(30, 0, 10, 10), self.outline(60, 0, 10, 10),
                                             self.outline(-40, 0, 10, 10)])
        self.assertEqual(new, [])
        self.assertEqual({k: sorted(v) for k, v in lent.items()}, {('w', 2): ['height']}, 'a corner says nothing of the whole')

    @unittest.skipUnless(duckdb, 'duckdb is an authoring-only requirement')
    def test_the_tiles_get_them_once_and_the_source_stays(self):
        source = self.root / 'national.parquet'
        x, y = self.to.transform(-63.65, 44.6545)       # due south of the middle: the grid lies aslant here
        rows = [self.outline(0, 0, 10, 10, 7.0), self.outline(x - self.cx - 6, y - self.cy - 5, 12, 10, 9.0), self.outline(9000, 0, 10, 10)]
        values = ', '.join(f"('id{k}', '{g.wkt}'::geometry, {h}, {{'xmin': {g.bounds[0]}::float, 'ymin': {g.bounds[1]}::float, "
                           f"'xmax': {g.bounds[2]}::float, 'ymax': {g.bounds[3]}::float}})" for k, (g, h) in enumerate(rows))
        with duckdb.connect() as db:
            db.execute(f"copy (select * from (values {values}) t(feature_id, geometry, heightmax, geometry_bbox)) to '{source.as_posix()}' (format parquet)")
        tiles = self.tiles([(self.box(0, 0, 10, 10), {'building': 'yes', 'name': 'Home'})], split=True)
        data = (tiles / 'a.osm.pbf').read_bytes()
        said = []
        out = national.enrich(tiles, self.root, said.append, source=source.as_posix())
        self.assertEqual((tiles / 'a.osm.pbf').read_bytes(), data)
        index = json.loads((out / 'index.json').read_text())
        self.assertEqual({k: index['national_buildings'][k] for k in ('outlines', 'added', 'heights')}, {'outlines': 2, 'added': 1, 'heights': 1})
        found = []
        for name in 'ab':                               # it stands across the seam: whole in both tiles, under one id
            self.assertEqual(index['tiles'][name]['sha256'], hashlib.sha256((out / f'{name}.osm.pbf').read_bytes()).hexdigest())
            ways = {o.id: (dict(o.tags), len(o.nodes)) for o in osmium.FileProcessor(str(out / f'{name}.osm.pbf')) if o.is_way()}
            self.assertEqual((ways[1][0]['name'], 'height' in ways[1][0]), ('Home', True))
            found.append({i: w for i, w in ways.items() if i > national.SYNTHETIC})
        self.assertEqual(len(found[0]), 1)
        self.assertEqual(found[0], found[1])
        self.assertEqual(next(iter(found[0].values()))[1], 5)
        self.assertEqual(national.enrich(tiles, self.root, said.append, source=source.as_posix()), out)
        # the server is down: a piece that is here serves, however old; without one it says so
        piece = next((self.root / 'canada').glob('buildings-*.parquet'))
        source.unlink()
        old = time.time() - 400 * 86400
        os.utime(piece, (old, old))
        box = json.loads((tiles / 'index.json').read_text())['package_box']
        self.assertEqual(len(national.fetch(box, self.root, source.as_posix(), said.append, lambda s: None)), 2)
        piece.unlink()
        with self.assertRaisesRegex(RuntimeError, 'again later'):
            national.fetch(box, self.root, source.as_posix(), said.append, lambda s: None)


if __name__ == '__main__':
    unittest.main()
