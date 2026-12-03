"""Airfields (issue #43): runways and taxiways paved and marked, aprons paved, no relief on them."""
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime
import fast_style as style

ROOT = Path(__file__).resolve().parents[1]
RUNWAY = {'aeroway': 'runway', 'ref': '08R/26L', 'surface': 'asphalt', 'width': '45'}


class PackTests(unittest.TestCase):
    def test_runways_and_taxiways_are_lines_and_aprons_paved(self):
        self.assertEqual(style.line_kind(RUNWAY), 'aeroway')
        self.assertEqual(style.line_kind({'aeroway': 'taxiway'}), 'aeroway')
        self.assertIsNone(style.line_kind({'aeroway': 'runway', 'area': 'yes'}))
        self.assertIsNone(style.line_kind({'aeroway': 'aerodrome'}))
        for tags in ({'aeroway': 'apron'}, {'aeroway': 'helipad'}, {'aeroway': 'runway', 'area': 'yes'}):
            with self.subTest(tags=tags):
                self.assertEqual(style.ground_kind(tags), 'paved')
        self.assertIsNone(style.ground_kind({'aeroway': 'apron', 'surface': 'grass'}))
        # the aerodrome itself stays what the land is
        self.assertIsNone(style.ground_kind({'aeroway': 'aerodrome'}))


class GeneratorTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.g = self.lua.execute((ROOT / 'mod/lua/ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k: self.table(v) for k, v in value.items()})
        if isinstance(value, list):
            return self.lua.table_from([self.table(v) for v in value])
        return value

    def build(self, lines, i=0, **options):
        options.setdefault('relief', False)
        cell = {'roads': [], 'lines': lines}
        return self.g.build(self.table([cell]), i, 0, self.table({"terrainStep": 100, "maxTrees": 0, "tune": {"lanes": 0},
                                                                   **options}))[:2]

    @staticmethod
    def way(points, tags, ident='w'):
        return {'id': ident, 'kind': 'aeroway', 'points': [[x, y, 0] for x, y in points], 'tags': dict(tags)}

    def corners(self, layers, material):
        out = []
        for layer in layers:
            for item in layer['items'].values():
                for mesh in (item.meshes or self.lua.table()).values():
                    if mesh.material == material:
                        for k in range(1, len(mesh.faces) + 1):
                            p = mesh.verts[mesh.faces[k].v + 1]
                            out.append((p.x + item.pos[1], p.y + item.pos[2], p.z + item.pos[3]))
        return out

    def test_a_runway_is_paved_and_marked(self):
        layers = self.build([self.way([[50, 250], [450, 250]], RUNWAY)])
        paved = self.corners(layers, 'e2rf_paved')
        self.assertTrue(paved)
        on = [p for p in paved if 60 < p[0] < 440]
        self.assertAlmostEqual(min(p[1] for p in on), 250 - 22.5, delta=.6)
        self.assertAlmostEqual(max(p[1] for p in on), 250 + 22.5, delta=.6)
        marks = self.corners(layers, 'e2rf_mark')
        # its edge lines
        self.assertTrue([p for p in marks if 200 < p[0] < 300 and 22 - .01 < p[1] - 250 < 22.5 + .01])
        self.assertTrue([p for p in marks if 200 < p[0] < 300 and 22 - .01 < 250 - p[1] < 22.5 + .01])
        # the centre line's dashes: from 66 m in, 30 m with 20 m between
        centre = sorted({round(p[0], 2) for p in marks if abs(p[1] - 250) < .46})
        self.assertGreaterEqual(min(centre), 50 + 66 - .01)
        self.assertLessEqual(max(centre), 450 - 66 + .01)
        self.assertTrue([x for x in centre if 200 < x < 300])
        gaps = [b - a for a, b in zip(centre, centre[1:]) if b - a > 9]
        self.assertTrue(gaps and all(abs(g - 20) < .01 for g in gaps), gaps)
        # the piano keys at both ends: 12 for 45 m, 30 m long from 6 m in
        keys = [p for p in marks if 56 - .01 <= p[0] <= 86 + .01 and .5 < abs(p[1] - 250) < 21]
        self.assertEqual(len({round(p[1], 2) for p in keys}), 2 * 12)
        self.assertTrue([p for p in marks if 414 - .01 <= p[0] <= 444 + .01 and abs(p[1] - 250) > 1])
        # nothing past the ends
        self.assertFalse([p for p in marks + paved if p[0] < 50 - .01 or p[0] > 450 + .01])

    def test_an_end_cut_by_the_pack_has_no_keys_and_the_dashes_run_on(self):
        layers = self.build([self.way([[-1000, 250], [450, 250]], RUNWAY)])
        marks = self.corners(layers, 'e2rf_mark')
        centre = [p for p in marks if abs(p[1] - 250) < .46]
        self.assertTrue([p for p in centre if p[0] < 40])
        self.assertFalse([p for p in marks if p[0] < 100 and 1 < abs(p[1] - 250) < 21])
        self.assertTrue([p for p in marks if p[0] < 40 and 21.5 < abs(p[1] - 250) < 22.6])    # the edge lines run on

    def test_a_taxiway_has_its_yellow_centre_line_and_grass_none(self):
        layers = self.build([self.way([[50, 100], [250, 100], [400, 300]], {'aeroway': 'taxiway'})])
        yellow = self.corners(layers, 'e2rf_mark_yellow')
        self.assertTrue(yellow)
        self.assertTrue(all(abs(p[1] - 100) < .2 for p in yellow if p[0] < 240))
        paved = self.corners(layers, 'e2rf_paved')
        self.assertTrue([p for p in paved if abs(p[0] - 250) < 12 and abs(p[1] - 100) < 12])
        grass = self.build([self.way([[50, 250], [450, 250]], {**RUNWAY, 'surface': 'grass'})])
        self.assertFalse(self.corners(grass, 'e2rf_mark'))
        self.assertFalse(self.corners(grass, 'e2rf_paved'))

    def test_the_ground_under_a_runway_is_level(self):
        # (on a row of the test's 100 m lattice: the ground between two rows is theirs)
        layers = self.build([self.way([[50, 300], [450, 300]], RUNWAY)], relief=True, reliefStrength=2)
        heights = [p[2] for p in self.corners(layers, 'e2rf_mark') if 100 < p[0] < 400 and abs(p[1] - 300) < .5]
        self.assertTrue(heights)
        self.assertLess(max(heights) - min(heights), .01)


if __name__ == '__main__':
    unittest.main()
