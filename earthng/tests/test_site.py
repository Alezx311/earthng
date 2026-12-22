"""One description of a place's ground (mod/lua/ge/extensions/e2r/site.lua) and what the generator
does with it (generator.lua bio.site: the alpine and dry land's rock and scree, a mountain wood's
groups, clearings and torn upper line, the Carpathian belts by shelter).

The module alone on synthetic ground: a massif of two towers and a saddle, a flat plateau, a mesa
of a dry plateau, a slope with a gully and a ridge at one height, no data. Then the real generator
through LuaJIT over a synthetic climate block (test_biome.py's): a tower's faces bare and its
foot scree, a mapped meadow kept, a mountain wood's trees by its place, the switch.

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_site.py"
"""
from collections import Counter
import math
from pathlib import Path
import struct
import tempfile
import unittest

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua'
GEO = [0, 0, 20.5, 45.5, 1 / 78000, 0, 0, 1 / 111000]
SEA = 20


def towers(x, y):
    """Two towers 500 m apart over a 2000 m plinth, a saddle 150 m under their tops."""
    h = SEA + 2000 + 0.04 * y
    for cx in (250, 750):
        r = math.hypot(x - cx, y - 250)
        h += 420 / (1 + math.exp((r - 110) / 14))          # sheer sides from 110 m out
    return h


def mesa(x, y):
    """A mesa 200 m over a dry plain: a cliff ring at 150 m, a talus below it."""
    r = math.hypot(x - 250, y - 250)
    cliff = 200 / (1 + math.exp((r - 150) / 6))
    talus = 30 * max(0.0, 1 - (r - 150) / 120) if r > 150 else 30
    return SEA + 1200 + cliff + talus


def gully_ridge(x, y):
    """A slope rising north at 20 deg with a gully at x = 150 and a ridge at x = 350."""
    h = SEA + 1400 + math.tan(math.radians(20)) * y
    h -= 45 * math.exp(-((x - 150) ** 2) / (2 * 40 ** 2))
    h += 45 * math.exp(-((x - 350) ** 2) / (2 * 40 ** 2))
    return h


def scarp(x, y):
    """A basalt step the DEM smooths: 60 m over 100 m (some 31 deg) out of moor rising at 3 deg."""
    h = SEA + 300 + math.tan(math.radians(3)) * y
    return h + 60 / (1 + math.exp(-(y - 500) / 20))


def even_side(x, y):
    """A long even mountainside at 31 deg, 1 km of it."""
    return SEA + 300 + math.tan(math.radians(31)) * y


def escarpment(x, y):
    """A face 160 m high (35 deg as a DEM gives it) under a moor that climbs on at 18 deg."""
    h = SEA + 200 + math.tan(math.radians(18)) * y
    return h + 160 / (1 + math.exp(-(y - 500) / 55))


def ridge(x, y):
    """A ridge's crest at y = 500 with 35 deg sides: past the top the land falls."""
    return SEA + 600 - math.tan(math.radians(35)) * abs(y - 500)


def pitch(x, y):
    """A 35 deg pitch for 300 m under a mountainside that keeps on at 30."""
    t = math.tan(math.radians(35)) if y < 500 else math.tan(math.radians(30))
    return SEA + 200 + t * (y - 500)


class SiteModule(unittest.TestCase):
    """site.lua alone."""

    @classmethod
    def setUpClass(cls):
        cls.lua = LuaRuntime(unpack_returned_tuples=True)
        cls.lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
        cls.site = cls.lua.eval('require')('ge/extensions/e2r/site')

    def at(self, ground, x, y, **o):
        r = self.site.at(ground, x, y, self.lua.table_from({'brink': True, **o}))
        return None if r is None else dict(r)

    def test_a_tower_is_rock_its_foot_is_scree_the_saddle_is_sheltered(self):
        face = self.at(towers, 250 + 110, 250)              # the tower's side
        top = self.at(towers, 250, 250)                      # its flat top
        foot = self.at(towers, 250 + 185, 250)               # under the wall, where the slope eases
        saddle = self.at(towers, 500, 250)
        self.assertGreater(face['slope'], 45)
        self.assertGreater(face['rock'], .8)
        self.assertLess(foot['rock'], .3)
        self.assertGreater(foot['debris'], .35, foot)
        self.assertLess(top['debris'], .05)
        self.assertGreater(saddle['shelter'], top['shelter'])
        # the top's brow (convex over 40 m) on a flat top is not rock: it is not a slope
        self.assertLess(top['rock'], .2)

    def test_a_flat_plateau_is_nothing_but_open_ground(self):
        flat = lambda x, y: SEA + 1500.0
        r = self.at(flat, 123, 456, treeline=2000, sea=SEA)
        self.assertEqual(r['rock'], 0)
        self.assertEqual(r['debris'], 0)
        self.assertAlmostEqual(r['shelter'], .5)
        self.assertAlmostEqual(r['shade'], .5)
        self.assertEqual(r['trees'], 1)
        self.assertEqual(r['lift'], 0)
        self.assertLess(abs(r['cool']), 40)

    def test_a_mesa_has_a_cliff_and_a_talus_apron(self):
        cliff = self.at(mesa, 250 + 150, 250)
        apron = self.at(mesa, 250 + 200, 250)
        plain = self.at(mesa, 250 + 400, 250)
        top = self.at(mesa, 250, 250)
        self.assertGreater(cliff['rock'], .8)
        self.assertGreater(apron['debris'], plain['debris'] + .3, (apron, plain))
        self.assertEqual(top['rock'], 0)
        self.assertEqual(plain['rock'], 0)

    def test_a_step_out_of_gentle_land_is_a_scarp_an_even_mountainside_is_not(self):
        # (16.12) the Quiraing's basalt step, smoothed by the DEM to 30 deg, kept no stone under a
        # humid sky: the step stands out of the land 500 m round, a mountainside of the same
        # slope does not
        step = self.at(scarp, 250, 500)
        side = self.at(even_side, 250, 500)
        moor = self.at(scarp, 250, 150)
        self.assertGreater(step['slope'], 25)
        self.assertAlmostEqual(side['slope'], 31, delta=1)
        self.assertGreater(step['scarp'], .7, step)
        self.assertLess(side['scarp'], .05, side)
        self.assertEqual(moor['scarp'], 0)
        self.assertLess(step['rslope'], step['slope'] - 15)
        self.assertAlmostEqual(side['rslope'], side['slope'], delta=.5)

    def test_the_wall_under_a_moors_edge_is_a_brink_a_crest_and_a_mountainside_are_not(self):
        # (16.12) the DEM smooths the Quiraing's face to 35 deg under a moor climbing at 20: the
        # band under the edge is the crag, a ridge's sides and a long pitch are not
        wall = self.at(escarpment, 250, 470)
        foot = self.at(escarpment, 250, 260)
        moor = self.at(escarpment, 250, 800)
        side = self.at(ridge, 250, 400)
        under = self.at(pitch, 250, 400)
        self.assertGreater(wall['slope'], 30, wall)
        self.assertGreater(wall['brink'], .7, wall)
        self.assertGreater(wall['scarp'], .7, wall)
        self.assertLess(foot['brink'], .05, foot)
        self.assertEqual(moor['brink'], 0)
        self.assertGreater(side['slope'], 30)
        self.assertEqual(side['brink'], 0, side)
        self.assertGreater(under['slope'], 30)
        self.assertEqual(under['brink'], 0, under)
        # off unless asked: its held-out round failed (16.12)
        self.assertEqual(dict(self.site.at(escarpment, 250, 470, self.lua.table_from({})))['brink'], 0)

    def test_the_tree_line_climbs_a_gully_and_drops_on_a_ridge(self):
        y = 400
        e = gully_ridge(250, y) - SEA                        # the line where the slope's middle is
        gully = self.at(gully_ridge, 150, y, treeline=e, sea=SEA)
        ridge = self.at(gully_ridge, 350, y, treeline=e, sea=SEA)
        self.assertGreater(gully['lift'], 60)
        self.assertLess(ridge['lift'], -60)
        # at one height the gully holds its trees, the ridge is open
        self.assertGreater(gully['trees'], .7)
        self.assertLess(ridge['trees'], .3)
        self.assertGreater(gully['moist'], ridge['moist'])
        self.assertGreater(gully['cool'], ridge['cool'])

    def test_a_high_basin_keeps_the_spruce_lower(self):
        bowl = lambda x, y: SEA + 1000 + 300 * min(1.0, math.hypot(x, y) / 600) ** 2
        floor = self.at(bowl, 0, 0)
        rim = self.at(bowl, 700, 0)
        self.assertGreater(floor['basin'], 200)
        self.assertGreater(floor['cool'], rim['cool'] + 100)

    def test_a_slope_facing_north_is_shaded_south_of_the_equator_the_other(self):
        north = lambda x, y: SEA + 1000 - 0.4 * y        # falls to the north: faces north
        self.assertGreater(self.at(north, 0, 0)['shade'], .8)
        self.assertLess(self.at(north, 0, 0, south=True)['shade'], .2)

    def test_no_data_is_no_answer(self):
        nothing = lambda x, y: None
        self.assertIsNone(self.at(nothing, 0, 0))
        edge = lambda x, y: None if x > 20 else SEA + 100.0    # the point has data, its east does not
        self.assertIsNone(self.at(edge, 0, 0))
        read = self.site.lattice(nothing, self.lua.table_from({}))
        self.assertIsNone(read(5, 5, 'rock'))

    def test_two_tiles_read_one_lattice_whatever_the_order(self):
        o = self.lua.table_from({'treeline': 2300, 'sea': SEA})
        a, b = self.site.lattice(towers, o), self.site.lattice(towers, o)
        points = [(x * 7.3 + 1, y * 11.1 + 2) for x in range(0, 70, 7) for y in range(0, 45, 5)]
        first = [a(x, y, 'rock') for x, y in points]
        second = [b(x, y, 'rock') for x, y in reversed(points)][::-1]
        self.assertEqual(first, second)
        # on a node the lattice is the point's own answer
        self.assertAlmostEqual(a(256, 240, 'debris'), self.at(towers, 256, 240, treeline=2300, sea=SEA)['debris'])

    def test_a_place_function_gives_each_node_its_tree_line(self):
        calls = []

        def place(x, y):
            calls.append((x, y))
            return self.lua.table_from({'treeline': 1000 + x, 'sea': SEA})
        wrap = self.lua.eval('function(f) return function(x, y) return f(x, y) end end')
        read = self.site.lattice(gully_ridge, wrap(place))
        read(40, 40, 'trees')
        self.assertEqual(sorted(set(calls)), [(32, 32), (32, 48), (48, 32), (48, 48)])


class SpruceBanks(unittest.TestCase):
    """flora.lua: a bank in the Carpathians' spruce belt is the spruce with alder among it."""

    def test_a_mountain_lake_has_spruce_down_to_the_water(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
        flora = lua.eval('require')('ge/extensions/e2r/flora')
        zone = flora.ZONES.carpathians
        def q(e):
            return lua.table_from({'zone': 'carpathians', 'e': e, 'wet': True})
        high = flora.stand(q(1500), 100, 100)
        low = flora.stand(q(300), 100, 100)
        if high is None or low is None:
            self.skipTest('no flora pack models here')
        self.assertTrue(high.conifer)
        self.assertFalse(low.conifer)
        names = [zone.wet_spruce[k][1] for k in range(1, len(zone.wet_spruce) + 1)]
        self.assertEqual(names[0], 'spruce')
        self.assertIn('alder', names)
        # (release 1.3.4) another style's bank is the alder and willow of 1.3.0 at any height
        other = lua.table_from({'zone': 'carpathians', 'e': 1500, 'wet': True, 'real': False})
        self.assertFalse(flora.stand(other, 100, 100).conifer)


def climate(folder, cls):
    """The 10 degree block 20-30 E, 40-50 N, every cell of class cls (test_biome.py's)."""
    w = h = 600
    (folder / '20_13.bin').write_bytes(b'EKG1' + struct.pack('<HH', w, h) + bytes([cls]) * (w * h))


class SiteInTheGenerator(unittest.TestCase):
    """generator.lua bio.site: one tile built by the real generator."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)

    def tearDown(self):
        self.dir.cleanup()

    def generator(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
        gen = lua.execute((LUA / 'ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
        module = lua.eval('require')('ge/extensions/e2r/biome')
        module.ROOT = self.root.as_posix() + '/'
        module.present = True
        return lua, gen

    def build(self, lua, gen, height, areas=(), **extra):
        def table(v):
            if isinstance(v, dict):
                return lua.table_from({k: table(x) for k, x in v.items()})
            if isinstance(v, list):
                return lua.table_from([table(x) for x in v])
            return v
        n = 81
        heights = [height(-250 + (k % n) * 12.5, -250 + (k // n) * 12.5) for k in range(n * n)]
        cells = [dict(roads=[], junctions=[], buildings=[], areas=list(areas), lines=[], points=[],
                      terrain=dict(rect=[-250, -250, 750, 750], nx=n, ny=n, heights=heights))]
        options = dict(tileSize=500, seaLevel=SEA, latitude=45.5, maxTrees=2400, maxGrass=0, maxRocks=0,
                       geo=GEO, relief=False)
        options.update(extra)
        # a far tile's land is the third manifest (the far one)
        out = gen.build(table(cells), 0, 0, table(options))[:3]
        ground, trees = Counter(), []
        for manifest in out:
            if manifest is None or not manifest['items']:
                continue
            for item in manifest['items'].values():
                if item.kind == 'proc':
                    for mesh in item.meshes.values():
                        ground[mesh.material] += len(mesh.faces) // 3
                elif item.kind == 'static' and '_tree_' in item.name:
                    trees.append((item.pos[1], item.pos[2], item.scale))
        return ground, trees

    def test_an_alpine_tower_is_bare_rock_with_scree_round_its_foot(self):
        climate(self.root, 29)                               # ET: all of it over the tree line
        lua, gen = self.generator()
        on, _ = self.build(lua, gen, towers)
        off, _ = self.build(lua, gen, towers, site=False)
        self.assertGreater(on['e2rf_bare_rock'], 0)
        self.assertGreater(on['e2rf_scree'], 0)
        # the turf between the towers stays turf where the site sees no wall over it
        self.assertGreater(on['e2rf_alpine'] + on['e2rf_tundra'] + on['e2rf_steppe'], 0)
        self.assertNotEqual(on, off)

    def test_a_wall_of_bare_rock_is_the_cliffs_stone(self):
        climate(self.root, 29)
        lua, gen = self.generator()
        on, _ = self.build(lua, gen, towers, cliff=True)
        off, _ = self.build(lua, gen, towers, cliff=True, site=False)
        toon, _ = self.build(lua, gen, towers, cliff=True, realStyle=False)
        plain, _ = self.build(lua, gen, towers)
        self.assertGreater(on['e2rf_cliff'], 0)
        # the gentler rock round the walls stays bare_rock; switched off, another pack or not asked
        # for (the default since the game's frames of 16.12): no cliff
        self.assertGreater(on['e2rf_bare_rock'], 0)
        self.assertEqual(off['e2rf_cliff'], 0)
        self.assertEqual(toon['e2rf_cliff'], 0)
        self.assertEqual(plain['e2rf_cliff'], 0)
        on['e2rf_bare_rock'] += on.pop('e2rf_cliff')
        self.assertEqual(on, plain)

    def test_a_far_wood_is_its_crowns_not_its_litter(self):
        climate(self.root, 15)                               # Dfb: woods below the line
        lua, gen = self.generator()
        wood = {'id': 'w', 'kind': 'forest', 'tags': {}, 'rings': [[[-250, -250], [750, -250], [750, 750], [-250, 750]]]}
        flat = lambda x, y: SEA + 400
        on, _ = self.build(lua, gen, flat, areas=[wood], far=True, maxTrees=0)
        self.assertGreater(on['e2rf_forest_far'], 0)
        self.assertEqual(on['e2rf_forest'], 0)
        # switched off, another pack (the seasons, toon): the wood's own floor
        for extra in ({'site': False}, {'realStyle': False}):
            off, _ = self.build(lua, gen, flat, areas=[wood], far=True, maxTrees=0, **extra)
            self.assertEqual(off['e2rf_forest_far'], 0)
            self.assertGreater(off['e2rf_forest'], 0)
        # a near tile keeps the floor under its trees
        near, _ = self.build(lua, gen, flat, areas=[wood], maxTrees=0)
        self.assertEqual(near['e2rf_forest_far'], 0)

    def test_a_mapped_meadow_keeps_its_own_rule(self):
        climate(self.root, 29)
        lua, gen = self.generator()
        meadow = {'id': 'm', 'kind': 'meadow', 'tags': {}, 'rings': [[[-250, -250], [750, -250], [750, 750], [-250, 750]]]}
        on, _ = self.build(lua, gen, towers, areas=[meadow])
        off, _ = self.build(lua, gen, towers, areas=[meadow], site=False)
        self.assertEqual(on, off)

    def test_a_mountain_wood_climbs_the_gully_and_leaves_the_ridge(self):
        climate(self.root, 26)                               # Dfb
        lua, gen = self.generator()
        biome = lua.eval('require')('ge/extensions/e2r/biome')
        line = biome.at(lua.table_from(GEO), 250, 250).treeline
        # the slope's middle at the climate's tree line
        shift = line + SEA - gully_ridge(250, 250)
        height = lambda x, y: gully_ridge(x, y) + shift
        wood = {'id': 'w', 'kind': 'forest', 'tags': {}, 'rings': [[[-250, -250], [750, -250], [750, 750], [-250, 750]]]}
        _, on = self.build(lua, gen, height, areas=[wood])
        _, off = self.build(lua, gen, height, areas=[wood], site=False)

        def band(trees, x0, x1):
            return sum(1 for x, y, _ in trees if x0 <= x < x1 and 250 <= y < 500)
        # over the line's height (the upper half of the tile) the gully holds trees, the ridge fewer
        self.assertGreater(band(on, 110, 190), 2 * band(on, 310, 390) + 5, (band(on, 110, 190), band(on, 310, 390)))
        self.assertGreater(band(on, 110, 190), band(off, 110, 190))
        # a wood on a mountain is groups and clearings: its 25 m squares differ more than without
        def spread(trees):
            counts = Counter((int(x // 25), int(y // 25)) for x, y, _ in trees if 0 <= x < 500 and 0 <= y < 250)
            values = [counts.get((i, j), 0) for i in range(20) for j in range(10)]
            mean = sum(values) / len(values)
            return (sum((v - mean) ** 2 for v in values) / len(values)) ** .5 / max(mean, 1e-9)
        self.assertGreater(spread(on), spread(off))

    def test_a_mountain_woods_glade_is_grass_near_and_crowns_far(self):
        climate(self.root, 26)                               # Dfb
        lua, gen = self.generator()
        biome = lua.eval('require')('ge/extensions/e2r/biome')
        line = biome.at(lua.table_from(GEO), 250, 250).treeline
        # the whole slope 400 m under the line: a wood, not its torn upper edge
        shift = line - 400 + SEA - gully_ridge(250, 250)
        height = lambda x, y: gully_ridge(x, y) + shift
        wood = {'id': 'w', 'kind': 'forest', 'tags': {}, 'rings': [[[-250, -250], [750, -250], [750, 750], [-250, 750]]]}
        on, _ = self.build(lua, gen, height, areas=[wood], maxTrees=0, glade=True)
        off, _ = self.build(lua, gen, height, areas=[wood], maxTrees=0, glade=True, site=False)
        self.assertGreater(on['e2rf_meadow'], 0)
        self.assertEqual(off['e2rf_meadow'], 0)
        # most of the wood keeps its floor
        self.assertGreater(on['e2rf_forest'], 2 * on['e2rf_meadow'])
        far, _ = self.build(lua, gen, height, areas=[wood], maxTrees=0, glade=True, far=True)
        self.assertEqual(far['e2rf_meadow'], 0)
        # not asked for (the default: no glade showed in the night's frames): the floor as before
        plain, _ = self.build(lua, gen, height, areas=[wood], maxTrees=0)
        self.assertEqual(plain['e2rf_meadow'], 0)

    def test_flat_land_builds_what_it_built_before(self):
        climate(self.root, 26)
        lua, gen = self.generator()
        flat = lambda x, y: SEA + 140 + 0.02 * x
        wood = {'id': 'w', 'kind': 'forest', 'tags': {}, 'rings': [[[0, 0], [250, 0], [250, 500], [0, 500]]]}
        self.assertEqual(self.build(lua, gen, flat, areas=[wood]), self.build(lua, gen, flat, areas=[wood], site=False))

    def test_another_look_than_real_is_left_as_it_was(self):
        climate(self.root, 29)
        lua, gen = self.generator()
        self.assertEqual(self.build(lua, gen, towers, realStyle=False),
                         self.build(lua, gen, towers, realStyle=False, site=False))


if __name__ == '__main__':
    unittest.main()
