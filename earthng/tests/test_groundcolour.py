"""The measured colour of the bare land (earthng/tools/bare_colour.py and mod/lua/ge/extensions/e2r/
groundcolour.lua): which pixels are bare, a cell's numbers, the layer's lookup across degrees and its
confidence. Red rocks, 17.12.

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_groundcolour.py"
"""
import sys
import unittest
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parents[1]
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


class WallColourTests(unittest.TestCase):
    """(C1, release 1.3.4) The walls' colour stands apart from the floor's: one window of a 10 x 10
    grass field (cells=1, window=1) with n bare red sand pixels on a 45 degree slope."""
    RED_SAND, GRASS = BareColourTests.RED_SAND, BareColourTests.GRASS

    def cells(self, n, slope=45.0, red=None):
        refl = field(10, 10, self.GRASS)
        steep = np.zeros((10, 10), np.float32)
        for k in range(n):
            refl[k // 10, k % 10] = red or self.RED_SAND
            steep[k // 10, k % 10] = slope
        return bare_colour.cells_of(refl, cells=1, window=1, slope=steep)[0]

    def test_the_walls_thresholds(self):
        self.assertEqual(bare_colour.MIN_WALL, 6)
        self.assertEqual(bare_colour.MIN_BARE, 40)
        self.assertIsNone(self.cells(0))
        self.assertIsNone(self.cells(5))                   # under MIN_WALL: nothing
        for n in (6, 7, 39):                               # a wall colour, no floor colour
            c = self.cells(n)
            self.assertEqual(c[:3], [None, None, None], n)
            self.assertEqual(c[5:7], [None, None], n)
            self.assertEqual((c[3], c[4]), (n, n / 100), n)
            self.assertEqual(c[10], n)
            self.assertGreater(c[7] - c[9], 40, c)        # red sand: red walls
        for n in (40, 60):                                 # the floor's colour and the walls'
            c = self.cells(n)
            self.assertEqual(c[3], n)
            self.assertEqual(c[10], n)
            self.assertLessEqual(max(abs(a - b) for a, b in zip(c[:3], c[7:10])), 1)

    def test_bare_floor_without_walls_is_as_before(self):
        # flat bare land: no wall pixels; a floor under MIN_BARE stays nothing, as without --walls
        self.assertIsNone(self.cells(39, slope=0))
        c = self.cells(40, slope=0)
        self.assertEqual(c[7:], [None, None, None, 0])
        refl = field(10, 10, self.GRASS)
        refl[:4] = self.RED_SAND
        self.assertEqual(bare_colour.cells_of(refl, cells=1, window=1)[0], c[:7])

    def test_a_walls_shadow_and_too_little_lit_wall(self):
        # 10 wall pixels, 5 of them deep in shade: 5 lit ones are under MIN_WALL
        refl = field(10, 10, self.GRASS)
        steep = np.zeros((10, 10), np.float32)
        for k in range(10):
            refl[0, k] = np.array(self.RED_SAND, np.float32) * (.2 if k < 5 else 1)
            steep[0, k] = 60
        c = bare_colour.cells_of(refl, cells=1, window=1, slope=steep)[0]
        self.assertIsNone(c)

    def test_the_layer_names_its_wall_fields(self):
        refl = field(10, 10, self.GRASS)
        d = bare_colour.layer('N34W112', refl, np.zeros((10, 10), np.float32))
        self.assertEqual(d['fields'][7:], ['wallR', 'wallG', 'wallB', 'wall'])
        self.assertEqual(d['wallSlope'], bare_colour.WALL_SLOPE)
        old = bare_colour.layer('N34W112', refl)
        self.assertEqual(len(old['fields']), 7)
        self.assertNotIn('wallSlope', old)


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

    def test_the_walls_own_colour_whatever_the_floors_share(self):
        # (red rocks 18.12, C1) Bell Rock: 7 % bare, the floor unsure; its walls measured on the walls
        self.tile('N34W112', [146, 122, 106, 154, .07, 17, .07, 155, 129, 106, 60])
        c = self.G.at(-111.76, 34.8)
        self.assertLess(c.conf, .2)
        self.assertAlmostEqual(c.wall[1], 155, places=6)
        self.assertAlmostEqual(c.wall.conf, 1, places=6)
        # a wall with no sure floor at all: still the wall's
        self.files.clear(); self.G.reset()
        self.tile('N34W112', [146, 122, 106, 154, .01, 17, .07, 155, 129, 106, 33])
        c = self.G.at(-111.76, 34.8)
        self.assertEqual(c.conf, 0)
        self.assertGreater(c.wall.conf, .4)
        # too few wall pixels, or a layer without walls: no wall
        for cell in ([156, 119, 93, 1500, .9, 6, .03, None, None, None, 3], [156, 119, 93, 1500, .9, 6, .03]):
            self.files.clear(); self.G.reset()
            self.tile('N36W111', cell)
            self.assertIsNone(self.G.at(-110.5, 36.5).wall)

    def test_wall_pixels_are_steep_bare_ones(self):
        n = bare_colour.CELLS
        refl = field(n * 8, n * 8, BareColourTests.RED_SAND)
        slope = np.zeros((n * 8, n * 8), np.float32)
        cells = bare_colour.cells_of(refl, slope=slope)
        self.assertEqual(cells[0][7:], [None, None, None, 0])
        slope[:, : n * 4] = 60                # half the degree a wall
        mid = bare_colour.cells_of(refl, slope=slope)[(n // 2) * n + n // 2]
        self.assertGreaterEqual(mid[10], bare_colour.MIN_WALL)
        self.assertLessEqual(max(abs(a - b) for a, b in zip(mid[:3], mid[7:10])), 1)

    def test_a_walls_confidence_by_its_pixels(self):
        # (C1, release 1.3.4) M.WALL = {6, 60}: none at 6 wall pixels, a little at 7, all at 60
        def conf(count):
            return self.G.wallConfOf(self.lua.table_from([None, None, None, 30, .3, None, None, 160, 110, 80, count]))
        self.assertEqual(conf(6), 0)
        self.assertGreater(conf(7), 0)
        self.assertLess(conf(7), .01)
        self.assertLess(conf(39), conf(40))
        self.assertGreater(conf(39), .3)
        self.assertAlmostEqual(conf(60), 1)
        self.assertAlmostEqual(conf(400), 1)
        # no wall colour (under MIN_WALL), a layer of 17.12 without walls, no cell
        self.assertEqual(self.G.wallConfOf(self.lua.table_from([156, 119, 93, 1500, .9, 6, .03, None, None, None, 5])), 0)
        self.assertEqual(self.G.wallConfOf(self.lua.table_from([156, 119, 93, 1500, .9, 6, .03])), 0)
        self.assertEqual(self.G.wallConfOf(None), 0)

    def test_a_wall_without_a_floor_colour_is_the_walls_alone(self):
        # bare_colour.cells_of's entry for a window with walls and too little bare floor
        self.tile('N34W112', [None, None, None, 30, .03, None, None, 165, 120, 90, 39])
        c = self.G.at(-111.76, 34.8)
        self.assertEqual(c.conf, 0)
        self.assertEqual(c.share, 0)
        self.assertAlmostEqual(c.wall[1], 165, places=6)
        self.assertAlmostEqual(c.wall.conf, self.G.wallConfOf(self.lua.table_from([0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 39])), places=6)
        # a little sure wall: there, a little sure
        self.files.clear(); self.G.reset()
        self.tile('N34W112', [None, None, None, 30, .03, None, None, 165, 120, 90, 7])
        c = self.G.at(-111.76, 34.8)
        self.assertGreater(c.wall.conf, 0)
        self.assertLess(c.wall.conf, .01)
        # 6 pixels: nothing at all
        self.files.clear(); self.G.reset()
        self.tile('N34W112', [None, None, None, 30, .03, None, None, 165, 120, 90, 6])
        self.assertIsNone(self.G.at(-111.76, 34.8))

    def test_no_file_or_another_schema_is_nothing(self):
        self.assertIsNone(self.G.at(-111.76, 34.8))
        self.files['/earthng/groundcolour/N34W112.json'] = self.lua.table_from({
            'schema': 'earthng-bare-colour-v0', 'cells': 4,
            'data': self.lua.table_from([self.lua.table_from([165, 120, 90, 1500, .9, 6, .03, 165, 120, 90, 60])] * 16)})
        self.G.reset()
        self.assertIsNone(self.G.at(-111.76, 34.8))

    def test_no_layer_or_no_sure_cell_is_nothing(self):
        self.assertIsNone(self.G.at(-110.5, 36.5))
        self.tile('N36W111', [150, 110, 90, 10, .9, 6, .03])
        self.G.reset()
        self.assertIsNone(self.G.at(-110.5, 36.5))
        self.assertEqual(self.G.name(-23, -66), 'S23W066')


@unittest.skipIf(LuaRuntime is None, 'lupa')
class MeasuredLandTests(unittest.TestCase):
    """generator.lua VEG.measuredOf: the open ground's plants and bareness by the measured share."""

    @classmethod
    def setUpClass(cls):
        cls.lua = LuaRuntime(unpack_returned_tuples=True, encoding='latin-1')
        cls.lua.execute(f"package.path = '{MOD.as_posix()}/?.lua;' .. package.path")
        cls.lua.globals().jsonReadFile = lambda path: None
        cls.G = cls.lua.eval('dofile')((MOD / 'ge/extensions/e2r/generator.lua').as_posix())

    def test_a_green_or_half_bare_land_keeps_its_plants(self):
        for share in (None, .1, .5, .6):
            self.assertEqual(self.G.measuredOf(share, 1), (1, 0))
        self.assertEqual(self.G.measuredOf(.95, 0), (1, 0))      # not sure of it: nothing

    def test_a_bare_land_keeps_its_green_share_and_is_bare(self):
        keep, bare = self.G.measuredOf(.925, 1)                    # Monument Valley's floor
        self.assertAlmostEqual(keep, .075 / .4, places=6)
        self.assertGreater(bare, .55)                             # past the lawn's none: no tufts
        keep, _ = self.G.measuredOf(1, 1)
        self.assertAlmostEqual(keep, self.G.BARE_MEASURED.floor, places=9)   # a shrub now and then stays
        keep, bare = self.G.measuredOf(.925, .5)                  # half sure: halfway
        self.assertAlmostEqual(keep, 1 - .5 * (1 - .075 / .4), places=6)
        self.assertLess(bare, .4)

    def test_the_measure_thins_a_green_cover_not_a_deserts_shrubs(self):
        # (red rocks 18.12, B19) a 150 m pixel of a tenth's shrub cover reads bare: the bare share
        # says nothing of shrubs; tufts, a steppe's grass and trees are thinned as before
        T = self.G.measuredThins
        self.assertFalse(T('shrub'))
        self.assertTrue(T('tree'))
        self.assertTrue(T('grass'))
        self.assertFalse(T('layer', 'desert', 7))
        self.assertEqual([T('layer', 'steppe', h) for h in range(10)], [False] * 6 + [True] * 4)
        self.assertTrue(T('layer', 'savanna', 3))

    def test_the_dry_cover_stays_on_its_keep_share_in_patches(self):
        # a stub of bio: its measure (keep .2 everywhere) and the build's own noise (bio.noise)
        self.lua.execute('''
          stubBio = {measured = {}}
          function stubBio.measuredAt() return stubKeep, 0 end
          local function h(seed, a, b) local v = (seed * 73856093 + a * 19349663 + b * 83492791) % 2147483647
            v = (v * 48271) % 2147483647; return (v * 48271) % 2147483647 end
          function stubBio.noise(x, y, size, seed)
            local fx, fy = x / size, y / size
            local gx, gy = math.floor(fx), math.floor(fy)
            local tx, ty = fx - gx, fy - gy
            tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)
            local v00, v10 = h(seed, gx, gy) % 1000 / 1000, h(seed, gx + 1, gy) % 1000 / 1000
            local v01, v11 = h(seed, gx, gy + 1) % 1000 / 1000, h(seed, gx + 1, gy + 1) % 1000 / 1000
            local a, b = v00 + (v10 - v00) * tx, v01 + (v11 - v01) * tx
            return a + (b - a) * ty
          end''')
        share = self.lua.eval('''function(keep)
          stubKeep = keep
          local n, kept, runs, last = 0, 0, 0, nil
          for y = 1, 2000, 2 do for x = 1, 2000, 2 do
            local k = M_patch(stubBio, x, y)
            n = n + 1; if k then kept = kept + 1 end
            if x > 1 and k ~= last then runs = runs + 1 end; last = k
          end end
          return kept / n, runs / n end''')
        self.lua.globals().M_patch = self.G.measuredPatch
        for keep in (.1, .2, .5, .8):
            got, runs = share(keep)
            self.assertAlmostEqual(got, keep, delta=.04)
            self.assertLess(runs, .5 * 2 * keep * (1 - keep))      # patches: under half a speckle's changes
        self.assertTrue(self.G.measuredPatch(self.lua.eval('{}'), 3, 4))   # nothing measured: kept


if __name__ == '__main__':
    unittest.main()
