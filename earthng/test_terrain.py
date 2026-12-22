"""The ground's fine relief (terrain.lua, terrainlab): the game's Lua and the lab's Python are one
function, the generated library is what the lab's knowledge says, and the texture is what a
generator can use: continuous, bounded, the same at a point whoever asks."""
from pathlib import Path
import sys
import unittest

import numpy as np
from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[1]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
sys.path.insert(0, str(ROOT / 'terrainlab'))
from lab import synth  # noqa: E402
from tools import export_lua  # noqa: E402


def load():
    lua = LuaRuntime(unpack_returned_tuples=True)
    for name in ('terrain_lib', 'terrain'):
        lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
        lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
    return lua, lua.eval("package.loaded['ge/extensions/e2r/terrain']")


def lab_texture(lib, group, x, y, slope, least=0, most=1e9):
    rows = np.array([[v for v in row.values()] for row in lib.groups[group].values()])
    octaves, slopes, share = list(lib.octaves.values()), list(lib.slopes.values()), list(lib.share.values())
    xs, ys = np.array([x], np.float64), np.array([y], np.float64)
    h = 0.0
    for i, w in enumerate(octaves):
        if share[i] > 0 and least <= w <= most:
            a = float(np.interp(slope, slopes, rows[:, i])) * share[i]
            h += a * float(synth.octave(xs, ys, w, 17 + i)[0])
    sway = .55 + (1.45 - .55) * float(synth.value_noise(xs, ys, 180.0, 17 + 501)[0])
    return h * sway


class TerrainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lua, cls.terrain = load()

    def test_library_is_the_labs_knowledge(self):
        self.assertEqual(export_lua.main(['--check']), 0)

    def test_hash_is_the_labs(self):
        rng = np.random.default_rng(5)
        for seed, a, b in rng.integers(-2_000_000, 2_000_000, (200, 3)):
            seed = abs(int(seed)) % 5000
            want = int(synth.nhash(seed, np.int64(a), np.int64(b)))
            self.assertEqual(int(self.terrain.nhash(seed, int(a), int(b))), want)

    def test_noise_is_the_labs(self):
        rng = np.random.default_rng(7)
        for x, y in rng.uniform(-60000, 60000, (120, 2)):
            for cell in (2.48, 9.92, 23.0):
                want = float(synth.gradient_noise(np.array([x]), np.array([y]), cell, 31)[0])
                self.assertAlmostEqual(self.terrain.gradientNoise(float(x), float(y), cell, 31), want, places=9)
            want = float(synth.octave(np.array([x]), np.array([y]), 8, 19)[0])
            self.assertAlmostEqual(self.terrain.octave(float(x), float(y), 8, 19), want, places=9)

    def test_texture_is_the_labs(self):
        lib = self.terrain.lib
        rng = np.random.default_rng(11)
        for group in lib.groups:
            for x, y, slope in rng.uniform((-40000, -40000, 0), (40000, 40000, 45), (40, 3)):
                got = self.terrain.texture(float(x), float(y), float(slope), group)
                self.assertAlmostEqual(got, lab_texture(lib, group, x, y, slope), places=8)
                got = self.terrain.texture(float(x), float(y), float(slope), group, 4, 16)
                self.assertAlmostEqual(got, lab_texture(lib, group, x, y, slope, 4, 16), places=8)

    def test_texture_stays_within_its_reach_and_is_continuous(self):
        rng = np.random.default_rng(13)
        for group in ('grass', 'forest', 'rock'):
            for slope in (0, 6, 20, 38):
                reach = self.terrain.reach(slope, group, 4, 16)
                self.assertGreater(reach, 0)
                for x, y in rng.uniform(-30000, 30000, (150, 2)):
                    h = self.terrain.texture(float(x), float(y), slope, group, 4, 16)
                    self.assertLessEqual(abs(h), reach)
                    # a centimetre aside is the same ground
                    near = self.terrain.texture(float(x) + .01, float(y) - .01, slope, group, 4, 16)
                    self.assertLess(abs(near - h), .02 + reach * .02)

    def test_flat_field_texture_is_centimetres(self):
        hs = [self.terrain.texture(float(x), float(y), 1.0, 'grass', 4, 16) for x in range(0, 400, 7) for y in range(0, 400, 7)]
        rms = float(np.sqrt(np.mean(np.square(hs))))
        self.assertGreater(rms, .005)
        self.assertLess(rms, .06)

    def test_made_ground_has_no_texture(self):
        self.assertIsNone(self.terrain.groupOf('paved', 'temperate'))
        self.assertEqual(self.terrain.groupOf('farmland', 'desert'), 'dirt')
        self.assertEqual(self.terrain.groupOf('wood', 'temperate'), 'forest')
        self.assertEqual(self.terrain.texture(10.0, 20.0, 5.0, 'no such ground'), 0)

    REGIONS = ('alp', 'upland', 'prairie', 'scrub', 'savanna', 'medit')

    def test_the_library_has_the_ground_of_every_region(self):
        lib = self.lua.eval("package.loaded['ge/extensions/e2r/terrain_lib']")
        slopes, octaves = list(lib.slopes.values()), list(lib.octaves.values())
        for group in self.REGIONS:
            rows = lib.groups[group]
            self.assertIsNotNone(rows, group)
            table = np.array([[v for v in row.values()] for row in rows.values()])
            self.assertEqual(table.shape, (len(slopes), len(octaves)), group)
            self.assertTrue(np.isfinite(table).all() and (table >= 0).all(), group)
            # level natural grassland: centimetres at 4-16 m (measured, 1 m LiDAR), never a field of cones
            flat = table[0, [octaves.index(w) for w in (4, 8, 16)]]
            self.assertGreater(float(flat.min()), .01, group)
            self.assertLess(float(flat.max()), .25, group)

    def test_open_grass_is_the_ground_of_its_region(self):
        region = self.terrain.regionOf
        def of(cover, climate, over=None, west=False):
            got = region(cover, climate, over, west)
            return got if isinstance(got, tuple) else (got, None, None)
        for cover in ('meadow', 'heath', 'ground'):
            self.assertEqual(of(cover, 'temperate')[0], 'grass')
            self.assertEqual(of(cover, 'boreal')[0], 'grass')
            self.assertEqual(of(cover, 'steppe')[0], 'prairie')
            self.assertEqual(of(cover, 'steppe', west=True)[0], 'scrub')
            self.assertEqual(of(cover, 'savanna')[0], 'savanna')
            self.assertEqual(of(cover, 'rainforest')[0], 'savanna')
            self.assertEqual(of(cover, 'mediterranean')[0], 'medit')
            self.assertEqual(of(cover, 'tundra')[0], 'alp')
            # by the height over the tree line: the mountain grassland, the alpine belt over it
            self.assertEqual(of(cover, 'temperate', -1000), ('grass', None, None))
            self.assertEqual(of(cover, 'temperate', -300), ('upland', None, None))
            self.assertEqual(of(cover, 'temperate', 40), ('alp', None, None))
            self.assertEqual(of(cover, 'mediterranean', 200), ('alp', None, None))
            # a dry climate has no green belt under its line, a desert no grass at any height
            self.assertEqual(of(cover, 'steppe', -300), ('prairie', None, None))
            self.assertEqual(of(cover, 'steppe', 60), ('alp', None, None))
            self.assertEqual(of(cover, 'desert', 300)[0], self.terrain.groupOf(cover, 'desert'))
            self.assertIsNone(of(cover, 'desert', 300)[1])
        # made and wooded ground is what it was at every height
        for cover in ('farmland', 'park', 'forest', 'residential', 'bare_rock', 'sand', 'wetland'):
            for climate in ('temperate', 'steppe', 'savanna', 'tundra'):
                for over in (None, -300, 200):
                    self.assertEqual(of(cover, climate, over),
                                     (self.terrain.groupOf(cover, climate), None, None), (cover, climate, over))

    def test_two_regions_meet_without_a_step(self):
        region = self.terrain.regionOf
        def share(over, want):
            got = region('meadow', 'temperate', over, False)
            if not isinstance(got, tuple) or got[1] is None:
                first = got[0] if isinstance(got, tuple) else got
                return 1.0 if first == want else 0.0
            return float(got[2]) if got[1] == want else 1 - float(got[2])
        for want, lo, hi in (('upland', -720, -540), ('alp', -80, 60)):
            shares = [share(over, want) for over in np.arange(lo, hi + .5, 1.0)]
            self.assertEqual(shares[0], 0)
            self.assertEqual(shares[-1], 1)
            steps = np.diff(shares)
            self.assertGreaterEqual(float(steps.min()), 0)
            self.assertLess(float(steps.max()), .03)

    def test_a_regions_texture_is_a_slopes_not_a_cliffs(self):
        t = self.terrain
        for group in self.REGIONS:
            self.assertEqual(t.textureSlope(group, 12), 12)
            self.assertEqual(t.textureSlope(group, 40), t.REGION.steep)
        self.assertEqual(t.textureSlope('grass', 40), 40)
        self.assertEqual(t.textureSlope('rock', 60), 60)

    def test_regional_forms_are_bounded_continuous_and_marked(self):
        t = self.terrain
        fall = self.lua.eval('function(cx, cy) return .3, .1 end')
        rng = np.random.default_rng(11)
        points = rng.uniform(-30000, 30000, (1500, 2))
        marks = {}
        for group in self.REGIONS:
            reach = t.formReach(group, 'meadow')
            self.assertGreater(reach, 0, group)
            for slope in (3, 20):
                seen, got = [], set()
                for x, y in points:
                    h = t.forms(float(x), float(y), float(x) * .2, slope, group, 'meadow', fall)
                    got.add(int(t.mark))
                    self.assertLessEqual(abs(h), reach + 1e-9, (group, slope))
                    near = t.forms(float(x) + .01, float(y), float(x) * .2 + .002, slope, group, 'meadow', fall)
                    self.assertLess(abs(near - h), .05, (group, slope))
                    seen.append(h)
                self.assertGreater(float(np.std(seen)), .003, (group, slope))
                self.assertLessEqual(got, {-1, 0, 1, 2}, (group, slope))
                marks[group, slope] = got
        # level ground has its heaps (a prairie dog town's and a termite hill's are thrown-out soil),
        # a slope its rills; sagebrush has no heaps, its coppice mounds are the hummocks
        self.assertIn(1, marks['alp', 3])
        self.assertIn(1, marks['medit', 3])
        self.assertIn(2, marks['prairie', 3])
        self.assertIn(2, marks['savanna', 3])
        self.assertFalse(marks['scrub', 3] & {1, 2})
        for group in self.REGIONS:
            self.assertIn(-1, marks[group, 20], group)
            self.assertNotIn(-1, marks[group, 3], group)
        # the farm grass of a temperate lowland is what it was: no heaps, no marks on level ground
        for x, y in points[:300]:
            t.forms(float(x), float(y), 100.0, 3, 'grass', 'meadow', fall)
            self.assertEqual(int(t.mark), 0)


if __name__ == '__main__':
    unittest.main()


class GeneratorDetailTests(unittest.TestCase):
    """options.terrainDetail and options.groundPhysics in a build (generator.lua VEG.fine)."""

    def setUp(self):
        import test_generator
        self.h = test_generator.GeneratorTests()
        lua = self.h.lua = LuaRuntime(unpack_returned_tuples=True)
        for name in ('terrain_lib', 'terrain'):
            lua.globals().source = (LUA / f'{name}.lua').read_text(encoding='utf8')
            lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = assert(loadstring(source, '{name}'))()")
        self.h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))

    @staticmethod
    def slope(rise):
        """A 500 m cell that climbs `rise` m to the east."""
        return {'terrain': {'rect': [0, 0, 500, 500], 'nx': 2, 'ny': 2, 'heights': [100, 100 + rise, 100, 100 + rise]}}

    def grid(self, cells, i=0, **options):
        """The road's grid for the engine's block (generator.lua VEG.groundGrid): {(x, y): (z, flag)} a
        sample, with its relief (m) as a third value."""
        road = self.h.build(cells, i=i, maxTrees=0, maxRocks=0, groundBlock=True, **options)[0]
        g = road.ground
        self.assertIsNotNone(g)
        lua = self.h.lua
        unpack = lua.eval("""function(g, name, w, signed)
          local s, t = g[name], {}
          for i = 1, #s, w do
            local v = 0
            for b = w - 1, 0, -1 do v = v * 256 + s:byte(i + b) end
            if signed and v >= 128 then v = v - 256 end
            t[#t + 1] = v
          end
          return t
        end""")
        n, step = int(g.n), float(g.step)
        h, l = list(unpack(g, 'heights', 2).values()), list(unpack(g, 'layers', 1).values())
        r = list(unpack(g, 'relief8', 1, True).values())
        codes = list(g.codes.values())
        out = {}
        for k in range(n * n):
            if l[k] == g.hole:
                continue
            x, y = g.x0 + (k % n) * step, g.y0 + (k // n) * step
            out[(x, y)] = (g.base + h[k] * g.range / 65535, int(codes[l[k]]), r[k] * g.relief)
        return out

    def squares(self, cells, **options):
        return {k: v[:2] for k, v in self.grid(cells, **options).items()}

    def test_detail_moves_the_open_squares_within_its_reach(self):
        cell = self.slope(30)
        plain, fine = self.squares([cell]), self.squares([cell], terrainDetail=True)
        self.assertEqual(set(plain), set(fine))
        self.assertGreater(len(plain), 50000)
        moves = np.array([fine[k][0] - plain[k][0] for k in plain])
        terrain = self.h.lua.eval("package.loaded['ge/extensions/e2r/terrain']")
        self.assertLessEqual(float(np.abs(moves).max()), terrain.reach(8, 'grass', 4, 16))
        self.assertGreater(float(np.sqrt((moves ** 2).mean())), .01)
        # the same square of the Earth in the tile beside it is the same ground
        again = self.squares([cell], terrainDetail=True)
        self.assertEqual(fine, again)

    def test_the_height_less_its_relief_is_the_lattices_own(self):
        # (red rocks 18.12) relief8 held 2.54 m at .02 m: a stronger relief left the block's edge
        # standing off the lattice beside it where it fades out (West Mitten's plinth). The unit is the grid's own.
        cell = self.slope(30)
        plain = self.grid([cell])
        for strength in (2, 12):
            fine = self.grid([cell], terrainDetail=True, reliefStrength=strength, reliefForms=4)
            off = np.array([fine[k][0] - fine[k][2] - plain[k][0] for k in plain])
            self.assertLess(float(np.abs(off).max()), .01, strength)
        self.assertGreater(max(abs(v[2]) for v in fine.values()), 2.6)   # past the old i8's reach

    def test_no_detail_beside_the_asphalt(self):
        cell = self.slope(30)
        cell['roads'] = [{'id': 'r', 'width': 7, 'tags': {'highway': 'secondary'}, 'points': [[0, 250, 100], [500, 250, 130]]}]
        plain, fine = self.squares([cell]), self.squares([cell], terrainDetail=True)
        near = [k for k in plain if k in fine and abs(k[1] - 250) < 5.5]
        far = [k for k in plain if k in fine and abs(k[1] - 250) > 40]
        self.assertTrue(near)
        # (the heights are 16 bits over the tile's range: a millimetre)
        self.assertEqual([k for k in near if abs(fine[k][0] - plain[k][0]) > 2e-3], [])
        self.assertTrue(any(abs(fine[k][0] - plain[k][0]) > .005 for k in far))

    def test_a_slope_too_steep_for_a_lawn_is_rock(self):
        steep = self.slope(430)       # 40.7 deg
        plain, fine = self.squares([steep]), self.squares([steep], terrainDetail=True)
        self.assertFalse([f for _, f in plain.values() if f >= 8192])
        flags = [f for _, f in fine.values()]
        self.assertGreater(sum(1 for f in flags if f == 8192) / len(flags), .5)
        gentle = self.squares([self.slope(30)], terrainDetail=True)
        self.assertFalse([f for _, f in gentle.values() if f in (8192, 16384, 131072)])

    def test_a_meadow_has_worn_patches_and_no_other_bare_ground(self):
        gentle = self.squares([self.slope(30)], terrainDetail=True)
        flags = [f for _, f in gentle.values()]
        worn = sum(1 for f in flags if f == 262144) / len(flags)
        self.assertGreater(worn, .005)
        self.assertLess(worn, .12)
        plain = self.squares([self.slope(30)])
        self.assertFalse([f for _, f in plain.values() if f >= 8192])

    def test_the_settings_scale_the_relief(self):
        cell = self.slope(60)
        plain = self.squares([cell])
        def rms(**options):
            fine = self.squares([cell], terrainDetail=True, **options)
            both = [k for k in plain if k in fine and fine[k][1] == plain[k][1]]
            return float(np.sqrt(np.mean([(fine[k][0] - plain[k][0]) ** 2 for k in both])))
        self.assertLess(rms(reliefStrength=0, reliefForms=0), 1e-3)
        texture, forms = rms(reliefStrength=1, reliefForms=0), rms(reliefStrength=0, reliefForms=1)
        self.assertGreater(texture, .01)
        self.assertGreater(forms, .005)
        self.assertAlmostEqual(rms(reliefStrength=2, reliefForms=0), 2 * texture, delta=texture * .02)

    def test_forms_are_bounded_and_belong_to_their_ground(self):
        terrain = self.h.lua.eval("package.loaded['ge/extensions/e2r/terrain']")
        fall = self.h.lua.eval('function(cx, cy) return .3, .1 end')
        rng = np.random.default_rng(3)
        cases = (('sand', 'dune', 3), ('grass', 'farmland', 2), ('grass', 'meadow', 30), ('forest', 'forest', 10),
                 ('rock', 'bare_rock', 35), ('dirt', 'bare_ground', 25), ('mud', 'wetland', 1))
        for group, cover, slope in cases:
            reach = terrain.formReach(group, cover)
            self.assertGreater(reach, 0, group)
            seen = []
            for x, y in rng.uniform(-20000, 20000, (400, 2)):
                h = terrain.forms(float(x), float(y), float(x) * .2, slope, group, cover, fall)
                self.assertLessEqual(abs(h), reach + 1e-9, (group, cover))
                near = terrain.forms(float(x) + .01, float(y), float(x) * .2 + .002, slope, group, cover, fall)
                self.assertLess(abs(near - h), .05, (group, cover))
                seen.append(h)
            self.assertGreater(float(np.std(seen)), .003, (group, cover))
        # a lawn of a park has no tussocks, level sand has dunes, a level field its lands
        park = [terrain.forms(float(x), 7.0, 100.0, 2, 'grass', 'park', None) for x in range(0, 300, 3)]
        self.assertEqual(max(abs(v) for v in park), 0)

    def test_the_tile_beside_has_the_same_samples_on_the_shared_edge(self):
        # one cell over two tiles, a road across both and a meadow over the edge
        cell = {'terrain': {'rect': [0, 0, 1000, 500], 'nx': 3, 'ny': 2, 'heights': [100, 130, 120, 100, 125, 140]},
                'roads': [{'id': 'r', 'width': 7, 'tags': {'highway': 'secondary'},
                           'points': [[100, 240, 0], [900, 270, 0]]}],
                'areas': [{'id': 'm', 'kind': 'meadow', 'tags': {'landuse': 'meadow'},
                           'rings': [[[400, 0, 0], [600, 0, 0], [600, 200, 0], [400, 200, 0]]]}]}
        west, east = self.grid([cell], i=0, terrainDetail=True), self.grid([cell], i=1, terrainDetail=True)
        edge = [k for k in west if k[0] == 500]
        self.assertEqual(len(edge), 251)
        self.assertEqual(sorted(edge), sorted(k for k in east if k[0] == 500))
        self.assertLess(max(abs(west[k][0] - east[k][0]) for k in edge), 2e-3)
        self.assertEqual([k for k in edge if west[k][1] != east[k][1]], [])

    def test_the_paving_lies_under_the_road_and_has_no_relief(self):
        cell = self.slope(30)
        cell['roads'] = [{'id': 'r', 'width': 7, 'tags': {'highway': 'secondary'}, 'points': [[0, 250, 100], [500, 250, 130]]}]
        grid = self.grid([cell], terrainDetail=True)
        under = [k for k in grid if abs(k[1] - 250) <= 2 and 20 < k[0] < 480]
        self.assertEqual(len(under), 3 * 229)
        # on the asphalt the block is bare, smooth and 6 cm under the ground at the paving's edge
        for x, y in under:
            z, flag, rel = grid[(x, y)]
            self.assertEqual((flag, rel), (4096, 0))
            self.assertAlmostEqual(grid[(x, 246)][0] - z, .06, delta=.005)

    def test_no_square_of_the_block_runs_into_a_tunnels_tube(self):
        # Mexico City, Supervía Poniente (19.3305, -99.2372): the road walks into a hill in a cutting,
        # the ground seated on it 7 m under the DEM. The tube was asked for at the DEM's height alone,
        # over its roof: the block's land stood in the first metres of the tunnel.
        cell = {'terrain': {'rect': [0, 0, 500, 500], 'nx': 2, 'ny': 2, 'heights': [27.] * 4}, 'roads': [
            {'id': 'w', 'nodes': ['w', 'a'], 'width': 8, 'tags': {'highway': 'secondary'}, 'points': [[0, 250, 20], [150, 250, 20]]},
            {'id': 't', 'nodes': ['a', 'b'], 'width': 8, 'tags': {'highway': 'secondary', 'tunnel': 'yes', 'layer': '-1'},
             'points': [[150, 250, 20], [350, 250, 20]]},
            {'id': 'e', 'nodes': ['b', 'e'], 'width': 8, 'tags': {'highway': 'secondary'}, 'points': [[350, 250, 20], [500, 250, 20]]}]}
        grid = self.grid([cell])
        inside = {(x, y) for x in range(152, 350, 2) for y in range(246, 256, 2)}
        self.assertEqual(sorted(k for k in inside if k in grid and grid[k][0] < 24.5), [])
        # ... nor a square with one corner in it (a sample's layer is the square north-east of it):
        # the holes begin one sample south of the tube's wall and end with its last sample north
        wall = 4 + .6 + .4 - .05        # half the road, ROADS.portal's side and shell, ROADS.BORE.inset
        tube = [y for y in range(230, 272, 2) if abs(y - 250) <= wall]
        self.assertEqual([y for y in range(230, 272, 2) if (200, y) not in grid], [tube[0] - 2] + tube)
        # deep in the hill the land over the roof is whole
        self.assertIn((250., 250.), grid)

    def test_the_land_does_not_stand_through_a_deck(self):
        # Mexico City, Supervía Poniente (19.3337, -99.2382): a link's bridge along a hillside, the
        # DEM 0.7 m over its deck. A deck did not press the ground, and humps of earth lay across it.
        cell = {'terrain': {'rect': [0, 0, 500, 500], 'nx': 2, 'ny': 2, 'heights': [21.] * 4}, 'roads': [
            {'id': 'w', 'nodes': ['w', 'a'], 'width': 6, 'tags': {'highway': 'secondary'}, 'points': [[0, 250, 21], [150, 250, 20]]},
            {'id': 'b', 'nodes': ['a', 'b'], 'width': 6, 'tags': {'highway': 'secondary', 'bridge': 'yes', 'layer': '1'},
             'points': [[150, 250, 20], [350, 250, 20]]},
            {'id': 'e', 'nodes': ['b', 'e'], 'width': 6, 'tags': {'highway': 'secondary'}, 'points': [[350, 250, 20], [500, 250, 21]]}]}
        grid = self.grid([cell])
        under = [grid[(x, y)][0] for x in range(160, 342, 2) for y in (248, 250, 252) if (x, y) in grid]
        self.assertTrue(under)
        self.assertLess(max(under), 20 - .25)
        # away from the deck the land is the DEM's
        self.assertAlmostEqual(grid[(250, 400)][0], 21, delta=.2)

    def test_the_grid_goes_out_right_after_the_road(self):
        cell = self.slope(30)
        seen = []
        road_ready = lambda road, nav: seen.append(('road', road.ground))
        ground_ready = lambda grid: seen.append(('ground', grid))
        scene_ready = lambda scene: seen.append(('scene', None))
        self.h.build([cell], maxTrees=0, maxRocks=0, groundBlock=True, roadReady=road_ready, groundReady=ground_ready,
                     sceneReady=scene_ready)
        self.assertEqual([kind for kind, _ in seen], ['road', 'ground', 'scene'])
        self.assertIsNone(seen[0][1])
        self.assertEqual(int(seen[1][1].n), 251)
        # without the block, groundReady still follows the road (the worker parks there), with no grid
        seen.clear()
        self.h.build([cell], maxTrees=0, maxRocks=0, roadReady=road_ready, groundReady=ground_ready)
        self.assertEqual(seen, [('road', None), ('ground', None)])
        # a build without the road early (a landing's tile) has the grid in its road
        road = self.h.build([cell], maxTrees=0, maxRocks=0, groundBlock=True)[0]
        self.assertEqual(int(road.ground.n), 251)

    def test_the_collision_net_lies_under_the_squares(self):
        cell = self.slope(60)
        road = self.h.build([cell], maxTrees=0, maxRocks=0, groundBlock=True, terrainDetail=True, groundPhysics=True)[0]
        plain = self.h.build([cell], maxTrees=0, maxRocks=0, groundBlock=True)[0]
        def top(manifest):
            zs = []
            for item in manifest['items'].values():
                for mesh in (item['meshes'] or self.h.lua.table()).values():
                    if 'col_ground' in str(mesh.material):
                        zs += [(v.x + item.pos[1], v.y + item.pos[2], v.z + item.pos[3]) for v in mesh.verts.values()]
            return {(round(x, 3), round(y, 3)): z for x, y, z in zs}
        net, ground = top(road), top(plain)
        self.assertEqual(set(net), set(ground))
        self.assertTrue(net)
        drops = [ground[k] - net[k] for k in net]
        self.assertGreaterEqual(min(drops), .4)
        self.assertLess(max(drops), 3)
