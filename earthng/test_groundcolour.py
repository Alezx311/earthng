"""The measured colour of the bare land (earthng/bare_colour.py and mod/lua/ge/extensions/e2r/
groundcolour.lua): which pixels are bare, a cell's numbers, the layer's lookup across degrees and its
confidence. Red rocks, 17.12.

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_groundcolour.py"
"""
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import bare_colour  # noqa: E402

try:
    from lupa.luajit21 import LuaRuntime
except ImportError:
    LuaRuntime = None

MOD = HERE.parent / 'mod/lua'


def field(h, w, refl):
    """A degree's pixels all of one reflectance (r, g, b, nir)."""
    return np.tile(np.array(refl, np.float32), (h, w, 1))


class BareColourTests(unittest.TestCase):
    RED_SAND = (.20, .12, .07, .26)      # a red desert floor: little green (NDVI ~.13)
    GREY = (.14, .14, .13, .17)
    GRASS = (.05, .09, .04, .35)          # NDVI ~.75
    WATER = (.03, .05, .06, .02)
    SNOW = (.75, .78, .85, .76)       # NIR as high as green: not water

    def test_bare_land_is_dry_ground_not_water_grass_or_snow(self):
        refl = np.stack([field(1, 1, v)[0, 0] for v in (self.RED_SAND, self.GRASS, self.WATER, self.SNOW)])[None]
        land, bare, colour, lum = bare_colour.classify(refl)
        self.assertEqual(list(land[0]), [True, True, False, True])
        self.assertEqual(list(bare[0]), [True, False, False, False])

    def test_a_red_floor_reads_red_and_a_grey_one_grey(self):
        n = bare_colour.CELLS
        for refl, red in ((self.RED_SAND, True), (self.GREY, False)):
            cells = bare_colour.cells_of(field(n * 8, n * 8, refl))
            c = cells[(n // 2) * n + n // 2]
            self.assertIsNotNone(c)
            rb = c[0] - c[2]
            if red:
                self.assertGreater(rb, 40, c)
            else:
                self.assertLess(abs(rb), 15, c)
            self.assertEqual(c[4], 1.0)        # all the land is bare
            self.assertLess(c[5], 3)           # one colour: no spread

    def test_green_land_has_no_colour(self):
        n = bare_colour.CELLS
        cells = bare_colour.cells_of(field(n * 8, n * 8, self.GRASS))
        self.assertTrue(all(c is None for c in cells))

    def test_a_cliffs_shadow_is_not_the_rocks_colour(self):
        n = bare_colour.CELLS
        refl = field(n * 8, n * 8, self.RED_SAND)
        dark = refl.copy()
        dark[:, : n * 4] *= .3                # half the degree in shade, same hue, much darker
        lit = bare_colour.cells_of(refl)[(n // 2) * n + n // 2]
        shaded = bare_colour.cells_of(dark)[(n // 2) * n + n // 2]
        self.assertLessEqual(max(abs(a - b) for a, b in zip(lit[:3], shaded[:3])), 2)

    def test_the_tiles_round_a_point(self):
        self.assertEqual(bare_colour.tile_name(36.98, -110.1), 'N36W111')
        self.assertEqual(bare_colour.tile_of('N36W111'), (36, -111))
        self.assertEqual(bare_colour.tile_of('S23W066'), (-23, -66))
        self.assertIn('N37W111', bare_colour.tiles_round(36.98, -110.1, 60))
        self.assertEqual(bare_colour.tiles_round(36.5, -110.5, 10), ['N36W111'])


@unittest.skipIf(LuaRuntime is None, 'needs lupa')
class GroundColourLuaTests(unittest.TestCase):
    def setUp(self):
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{MOD.as_posix()}/?.lua;' .. package.path")
        self.G = lua.eval("require('ge/extensions/e2r/groundcolour')")
        self.G.reset()
        self.files = {}
        self.G.readJson = lambda path: self.files.get(path)

    def tile(self, name, cell):
        n = 4
        data = [list(cell) for _ in range(n * n)]
        self.files[f'/earthng/groundcolour/{name}.json'] = self.lua.table_from({
            'schema': 'earthng-bare-colour-v1', 'cells': n,
            'data': self.lua.table_from([self.lua.table_from(c) for c in data])})

    def test_a_sure_cell_and_an_unsure_one(self):
        sure = [156, 119, 93, 1500, .9, 6, .03]
        self.assertAlmostEqual(self.G.confOf(self.lua.table_from(sure)), 1)
        for weak in ([156, 119, 93, 20, .9, 6, .03],      # few bare pixels
                     [156, 119, 93, 1500, .01, 6, .03],   # a sliver of the land
                     [156, 119, 93, 1500, .9, 80, .03]):  # two grounds of other colours
            self.assertEqual(self.G.confOf(self.lua.table_from(weak)), 0)

    def test_inside_a_degree_and_across_its_edge(self):
        self.tile('N36W111', [150, 110, 90, 1500, .9, 6, .03])
        self.tile('N36W110', [170, 130, 100, 1500, .9, 6, .03])
        c = self.G.at(-110.5, 36.5)
        self.assertAlmostEqual(c[1], 150, places=6)
        self.assertAlmostEqual(c.conf, 1, places=6)
        # on the meridian between them: half of each
        c = self.G.at(-110.0, 36.5)
        self.assertAlmostEqual(c[1], 160, places=6)
        self.assertAlmostEqual(c.share, .9, places=6)

    def test_no_layer_or_no_sure_cell_is_nothing(self):
        self.assertIsNone(self.G.at(-110.5, 36.5))
        self.tile('N36W111', [150, 110, 90, 10, .9, 6, .03])
        self.G.reset()
        self.assertIsNone(self.G.at(-110.5, 36.5))
        self.assertEqual(self.G.name(-23, -66), 'S23W066')


if __name__ == '__main__':
    unittest.main()
