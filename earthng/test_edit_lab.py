"""The edit lab (edit_lab.py): sixteen city blocks on a grid, each built by its own place's rules.

The plan's checks use made-up Overpass answers (no network); the Lua ones lupa (luajit21).
"""
from pathlib import Path
import unittest

from lupa.luajit21 import LuaRuntime

import edit_lab as lab

LUA = Path(__file__).resolve().parent.parent / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r'


def answer(lat, lon):
    """A small Overpass answer round a block's middle: a building inside, one across the edge, a
    road through the block and out, a park cut by the square, a shop point."""
    m = 1 / 111320.
    import math
    k = m / math.cos(math.radians(lat))

    def pt(dx, dy):
        return {'lat': lat + dy * m, 'lon': lon + dx * k}

    def ring(x0, y0, x1, y1):
        return [pt(x0, y0), pt(x1, y0), pt(x1, y1), pt(x0, y1), pt(x0, y0)]
    return {'elements': [
        {'type': 'way', 'id': 1, 'nodes': [1, 2, 3, 4, 1], 'tags': {'building': 'yes', 'building:levels': '5'},
         'geometry': ring(-30, -20, 30, 20)},
        {'type': 'way', 'id': 2, 'nodes': [5, 6, 7, 8, 5], 'tags': {'building': 'yes'}, 'geometry': ring(190, 0, 230, 30)},
        {'type': 'way', 'id': 3, 'nodes': [9, 10], 'tags': {'highway': 'residential', 'name': 'Main'},
         'geometry': [pt(-240, 50), pt(240, 50)]},
        {'type': 'way', 'id': 4, 'nodes': [11, 12, 13, 14, 11], 'tags': {'leisure': 'park'},
         'geometry': ring(100, -240, 240, -100)},
        {'type': 'way', 'id': 5, 'nodes': [15, 16, 17, 15], 'tags': {'natural': 'coastline'},
         'geometry': [pt(0, 0), pt(10, 0), pt(0, 10), pt(0, 0)]},
        {'type': 'node', 'id': 20, 'lat': lat + 60 * m, 'lon': lon, 'tags': {'shop': 'bakery'}},
        {'type': 'node', 'id': 21, 'lat': lat + 300 * m, 'lon': lon, 'tags': {'shop': 'kiosk'}},
    ]}


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        answers = {p[0]: answer(p[3], p[4]) for p in lab.PLACES}
        cls.plan = lab.make_plan(emit=lambda *_: None, answers=answers)

    def test_sixteen_places_of_different_regions(self):
        import proving_tour
        self.assertEqual(len(lab.PLACES), lab.COLS * lab.ROWS)
        stops = {s[0]: s for s in proving_tour.STOPS}
        blocks = {stops[p[0]][6] for p in lab.PLACES}
        self.assertGreaterEqual(len(blocks), 12)                 # look blocks: most regions once
        self.assertEqual(len({p[0] for p in lab.PLACES}), 16)

    def test_every_block_has_its_tile_and_landing(self):
        self.assertEqual(len(self.plan.tiles), 16)
        for k, p in enumerate(lab.PLACES):
            i, j = lab.slot(k)
            t = self.plan.tiles[lab.code(i, j)]
            self.assertEqual(t['zone'], p[0])
            x, y = t['at']
            self.assertTrue(i * lab.TILE <= x < (i + 1) * lab.TILE and j * lab.TILE <= y < (j + 1) * lab.TILE)

    def test_a_block_is_cut_to_its_square(self):
        h = lab.SIDE / 2
        buildings = [w for w in self.plan.ways if 'building' in w[1]]
        self.assertEqual(len(buildings), 16)                     # the one across the edge stays home
        for ids, tag in self.plan.ways:
            if tag.get('name') == 'Main' or tag.get('leisure') == 'park':
                for n in ids:
                    x, y = self.plan.points[n][:2]
                    i, j = int(x // lab.TILE), int(y // lab.TILE)
                    cx, cy = i * lab.TILE + lab.TILE / 2, j * lab.TILE + lab.TILE / 2
                    self.assertLessEqual(abs(x - cx), h + 1e-6)
                    self.assertLessEqual(abs(y - cy), h + 1e-6)
        shops = [p for p in self.plan.points if p[2].get('shop')]
        self.assertEqual({p[2]['shop'] for p in shops}, {'bakery'})

    def test_no_coastline_but_the_islands(self):
        coast = [w for w in self.plan.ways if w[1].get('natural') == 'coastline']
        self.assertEqual(len(coast), 1)

    def test_roads_of_a_block_meet_its_ring(self):
        ring = next(ids for ids, tag in self.plan.ways if tag.get('name', '').endswith(' ring'))
        main = [ids for ids, tag in self.plan.ways if tag.get('name') == 'Main']
        ends = {n for ids in main for n in (ids[0], ids[-1])}
        self.assertTrue(ends & set(ring))                        # welded: a junction, not a crossing

    def test_catalogue_names_every_stop_on_the_grid(self):
        cat = self.plan.catalogue()
        grid = cat['tour']
        self.assertTrue(grid['grid'])
        self.assertEqual((grid['cols'], grid['rows']), (lab.COLS, lab.ROWS))
        self.assertEqual([s['id'] for s in grid['stops']], [p[0] for p in lab.PLACES])
        self.assertEqual(len(cat['tiles']), 16)
        self.assertEqual(grid['stops'][0]['lat'], lab.PLACES[0][3])


class GridLuaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lua = LuaRuntime(unpack_returned_tuples=True)
        cls.lua.globals().source = (LUA / 'tour.lua').read_text(encoding='utf8')
        cls.T = cls.lua.execute("return assert(loadstring(source, 'tour'))()")
        cls.spec = cls.table(lab.grid_spec())

    @classmethod
    def table(cls, v):
        if isinstance(v, dict):
            return cls.lua.table_from({k: cls.table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return cls.lua.table_from([cls.table(x) for x in v])
        return v

    def middle(self, k):
        i, j = lab.slot(k)
        return i * lab.TILE + lab.TILE / 2, j * lab.TILE + lab.TILE / 2

    def test_a_point_is_in_its_block(self):
        self.assertTrue(self.T.valid(self.spec))
        for k, p in enumerate(lab.PLACES):
            x, y = self.middle(k)
            s, n = self.T.at(self.spec, x + 100, y - 100)
            self.assertEqual((s.id, n), (p[0], k + 1))
        self.assertIsNone(self.T.at(self.spec, lab.GRID[0] - 10, 0))
        self.assertIsNone(self.T.at(self.spec, 0, lab.GRID[3] + 10))

    def test_lonlat_is_the_place_with_the_offset_in_metres(self):
        k = 12
        x, y = self.middle(k)
        lon, lat = self.T.lonlat(self.spec, x, y)[:2]
        self.assertAlmostEqual(lat, lab.PLACES[k][3], places=6)
        self.assertAlmostEqual(lon, lab.PLACES[k][4], places=6)
        lat2 = self.T.lonlat(self.spec, x, y + 111.32)[1]
        self.assertAlmostEqual(lat2 - lat, .001, places=6)

    def test_slice_and_middle(self):
        x, y = self.middle(5)
        h = lab.TILE / 2
        part = self.T.slice(self.spec, x - h, y - h, x + h, y + h, 60)
        self.assertIsNotNone(part)
        self.assertEqual(self.T.middle(part, x - h, y - h, x + h, y + h).id, lab.PLACES[5][0])
        self.assertIsNone(self.T.slice(self.spec, 5000, 5000, 5500, 5500, 60))

    def test_the_road_tour_still_works(self):
        spec = self.table({'x0': 0., 'y': 0., 'step': 100., 'half': 50., 'stops': [{'id': 'a'}, {'id': 'b'}]})
        s, n = self.T.at(spec, 150, 10)
        self.assertEqual((s.id, n), ('b', 2))


if __name__ == '__main__':
    unittest.main()
