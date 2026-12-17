"""The land's ready-made pieces (mod/lua/ge/extensions/e2r/groundkit.lua; needs lupa).

    .venv\\Scripts\\python.exe -m unittest discover -s earthng -p "test_groundkit.py"
"""
import math
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

import test_road_seat

LUA = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r'
JV = '/levels/johnson_valley/art/shapes/rocks/'
MOSS = '/assets/meshes/rocks/snowy_mountain/s_rocks_desert_moss/'
TONE = '/temp/e2r_groundkit/'


class Lay(unittest.TestCase):
    """groundkit.lua alone: the pieces of a rectangle of land."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.kit = self.lua.execute((LUA / 'groundkit.lua').read_text(encoding='utf8'))
        # the land is the plane z = ax * x + ay * y; one kind and one family everywhere
        self.run = self.lua.eval('''function(kit, rect, o)
          local ax, ay = o.ax or 0, o.ay or 0
          local len = math.sqrt(ax * ax + ay * ay + 1)
          local out, capped = kit.lay({rect = rect, most = o.most or 1e6, families = o.families,
            ground = function(x, y) return ax * x + ay * y end,
            normal = function() return -ax / len, -ay / len, 1 / len end,
            classAt = function(x, y, slope)
              if o.from and slope < o.from then return nil end
              return o.class, o.family or 'plain'
            end,
            blocked = function(x, y, r) return o.blockedWest and x - r < o.blockedWest or false end,
            hash = function(seed, a, b)
              local h = (seed * 73856093 + a * 19349663 + b * 83492791) % 2147483647
              return (h * 48271) % 2147483647
            end})
          local rows = {}
          for k, p in ipairs(out) do
            rows[k] = {p[1], p[2], p[3], p.shape, p.yaw, p.pitch, p.roll, p.scale, p.still or false, p.piece, p.family}
          end
          return rows, capped
        end''')

    def pieces(self, rect, **o):
        rows, capped = self.run(self.kit, self.lua.table_from(rect), self.lua.table_from(
            {k: (self.lua.table_from(v) if isinstance(v, dict) else v) for k, v in o.items()}))
        return [tuple(row.values()) for row in rows.values()], capped

    def test_nothing_lies_where_the_land_has_no_kind(self):
        self.assertEqual(self.pieces([0, 0, 500, 500])[0], [])
        self.assertTrue(self.pieces([0, 0, 500, 500], **{'class': 'scree'})[0])

    def test_two_tiles_lay_what_one_rectangle_does(self):
        whole, _ = self.pieces([0, 0, 1000, 500], **{'class': 'scree'})
        west, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'})
        east, _ = self.pieces([500, 0, 1000, 500], **{'class': 'scree'})
        self.assertEqual(sorted(whole), sorted(west + east))
        self.assertTrue(all(0 <= p[0] < 500 for p in west) and all(500 <= p[0] < 1000 for p in east))
        self.assertEqual(len(set((p[0], p[1], p[9]) for p in whole)), len(whole))

    def test_a_kind_has_its_own_pieces_and_a_face_its_sheets_only_when_steep(self):
        kinds = lambda rows: {p[9] for p in rows}
        self.assertEqual(kinds(self.pieces([0, 0, 500, 500], **{'class': 'alp'})[0]), {'boulder', 'slab', 'stone'})
        self.assertEqual(kinds(self.pieces([0, 0, 500, 500], **{'class': 'snow'})[0]), {'block', 'boulder'})
        flat = kinds(self.pieces([0, 0, 500, 500], **{'class': 'rock'})[0])
        steep = kinds(self.pieces([0, 0, 500, 500], **{'class': 'rock'}, ax=1)[0])      # 45 deg
        self.assertNotIn('sheet', flat)
        self.assertIn('sheet', steep)
        # rubble does not lie on a slope it would slide off
        self.assertIn('rubble', flat)
        self.assertNotIn('rubble', steep)

    def test_a_lying_piece_follows_the_land_and_a_standing_one_sits_in_it(self):
        a = math.tan(math.radians(20))
        rows, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'}, ax=a)
        lying = [p for p in rows if p[9] in ('rubble', 'field', 'heap')]
        standing = [p for p in rows if p[9] in ('block', 'boulder', 'stone')]
        self.assertTrue(lying and standing)
        for x, y, z, shape, yaw, pitch, roll, *_ in lying:
            self.assertAlmostEqual(z, a * x, places=9)
            # along its heading the land rises by a * cos(yaw); across it by a * sin(yaw)
            self.assertAlmostEqual(math.tan(pitch), a * math.cos(yaw), places=9)
            self.assertAlmostEqual(math.tan(roll) / math.cos(pitch), a * math.sin(yaw), places=9)
        flat, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'})
        self.assertTrue(all(p[5] == 0 and p[6] == 0 for p in flat if p[9] in ('rubble', 'field', 'heap')))
        # a standing piece: its lowest point under the land, deeper on the slope than on the flat
        shapes = self.kit.SHAPE
        depth = lambda p, slope: slope * p[0] - (p[2] + shapes[p[3].rsplit('/', 1)[1][:-4]].low * p[7])
        on_slope = {(p[0], p[1]): depth(p, a) for p in standing}
        on_flat = {(p[0], p[1]): depth(p, 0) for p in flat if p[9] in ('block', 'boulder', 'stone')}
        self.assertEqual(set(on_slope), set(on_flat))
        self.assertTrue(all(on_slope[k] > on_flat[k] > 0 for k in on_slope))

    def test_a_car_drives_through_rubble_stones_and_sheets_only(self):
        # (17.12) the small stones and the sheets on a crag are not in the static collision: every
        # tile's arrival rebuilds it, and with them it led the drive's frames over 33 ms
        rows, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'})
        self.assertEqual({p[9] for p in rows if p[8]}, {'rubble', 'stone'})
        self.assertTrue({'block', 'boulder'} <= {p[9] for p in rows if not p[8]})
        rock, _ = self.pieces([0, 0, 500, 500], ax=1, **{'class': 'rock'})
        self.assertIn('sheet', {p[9] for p in rock if p[8]})
        self.assertTrue({'block', 'slab'} <= {p[9] for p in rock if not p[8]})

    def test_a_family_the_game_or_the_shape_lacks_is_the_plain_one(self):
        dirs = lambda rows: {p[3].rsplit('/', 1)[0] + '/' for p in rows}
        rows, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'}, family='moss')
        self.assertEqual(dirs(rows), {JV})
        rows, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'}, family='moss', families={'moss': True})
        self.assertEqual(dirs(rows), {JV, MOSS})
        # the heaps are the plain family's alone
        self.assertEqual({p[3].startswith(JV) for p in rows if p[9] == 'heap'}, {True})
        self.assertEqual({p[3].startswith(MOSS) for p in rows if p[9] == 'boulder'}, {True})
        # the plain family in the place's colour where its copies stand; the moss stays moss
        rows, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'}, family='moss', families={'moss': True, 'tone': True})
        self.assertEqual(dirs(rows), {TONE, MOSS})
        rows, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'}, families={'tone': True})
        self.assertEqual(dirs(rows), {TONE})

    def test_no_piece_reaches_a_road_and_a_tile_has_a_cap(self):
        rows, capped = self.pieces([0, 0, 500, 500], **{'class': 'scree'}, blockedWest=250)
        self.assertFalse(capped)
        self.assertTrue(rows and all(p[0] > 250 for p in rows))
        few, capped = self.pieces([0, 0, 500, 500], **{'class': 'scree'}, most=80)
        self.assertTrue(capped)
        self.assertEqual(len(few), 80)
        # the large pieces are laid first: a cap takes the stones away, not the blocks
        every, _ = self.pieces([0, 0, 500, 500], **{'class': 'scree'})
        blocks = [p for p in every if p[9] == 'block']
        self.assertEqual([p for p in few if p[9] == 'block'], blocks)


class Tone(unittest.TestCase):
    """The plain family under a material of EarthNG's own (M.TONE)."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.kit = self.lua.execute((LUA / 'groundkit.lua').read_text(encoding='utf8'))

    def test_the_name_is_replaced_in_place(self):
        name, new = self.kit.TONE['from'], self.kit.TONE.name
        self.assertEqual(len(name), len(new))
        self.assertTrue(new.startswith('e2r'))                 # palette.lua tones only EarthNG's own materials
        stock = 'head\x00' + name + '\x00tail'
        self.assertEqual(self.kit.toned(stock), 'head\x00' + new + '\x00tail')
        self.assertIsNone(self.kit.toned('no material here'))
        self.assertIsNone(self.kit.toned(stock + stock))

    def test_the_material_is_the_stock_one_under_the_new_name(self):
        make = self.lua.eval('''function(kit)
          local stock = {rocks_desert_ca = {name = 'rocks_desert_ca', mapTo = 'rocks_desert_ca', persistentId = 'x',
            Stages = {{baseColorMap = 'b.png', baseColorFactor = {.9, .9, .9, 1}}, {}}, groundType = 'ROCK'}}
          local out = kit.tonedMaterial(stock)
          local m = out[kit.TONE.name]
          return m.name, m.mapTo, m.persistentId, m.groundType, m.Stages[1].baseColorMap, m.Stages[1].baseColorFactor[1],
            stock.rocks_desert_ca.Stages[1].baseColorFactor[1], kit.tonedMaterial({})
        end''')
        name, map_to, pid, ground, colour, factor, stock_factor, none = make(self.kit)
        self.assertEqual((name, map_to, pid, ground, colour), (self.kit.TONE.name,) * 2 + (None, 'ROCK', 'b.png'))
        self.assertEqual(factor, self.kit.TONE.factor[1])
        self.assertEqual(stock_factor, .9)                     # the stock table is left as it was
        self.assertIsNone(none)

    def ensure(self, files):
        run = self.lua.eval('''function(kit, files)
          local wrote, loaded = {}, {}
          local n, why = kit.toneEnsure({
            exists = function(path) return files[path] ~= nil end,
            size = function(path) return files[path] and #files[path] end,
            read = function(path) return files[path] end,
            write = function(path, bytes) files[path] = bytes; wrote[#wrote + 1] = path end,
            mkdir = function() end,
            readJson = function() return {rocks_desert_ca = {name = 'rocks_desert_ca', Stages = {{}}}} end,
            writeJson = function(path, t) files[path] = 'json' end,
            loadMaterials = function(path) loaded[#loaded + 1] = path end})
          return n, why, #wrote, #loaded, kit.toneReady
        end''')
        return run(self.kit, files)

    def stock(self):
        return self.lua.table_from({JV + name + '.cdae': 'mesh ' + name + ' rocks_desert_ca end' for name in self.kit.SHAPE})

    def test_the_copies_are_written_once(self):
        files = self.stock()
        shapes = len(list(self.kit.SHAPE))
        n, why, wrote, loaded, ready = self.ensure(files)
        self.assertEqual((n, why, wrote, loaded, ready), (shapes, None, shapes, 1, True))
        self.assertIn('e2rk_rock_toned', files[TONE + 's_rocks_desert_medium_03.cdae'])
        self.assertNotIn('rocks_desert_ca', files[TONE + 's_rocks_desert_medium_03.cdae'])
        self.assertEqual(self.ensure(files)[:3], (0, None, 0))   # a session asks once
        # another session over the same profile: the copies stand, none is written again
        self.kit.toneReady = None
        self.assertEqual(self.ensure(files)[:3], (0, None, 0))
        # a stock file of another size (a game update): its copy is made again
        self.kit.toneReady = None
        files[JV + 's_rocks_desert_medium_03.cdae'] = 'a longer mesh rocks_desert_ca end'
        self.assertEqual(self.ensure(files)[:3], (1, None, 1))

    def test_the_shipped_imposters_are_laid_where_the_engine_looks(self):
        # (17.12) without them the engine rendered 44 imposters at a landing with the kit, and the GPU
        # was lost seconds after in two runs of fifteen
        files = {}
        for name in self.kit.SHAPE:
            for suffix in ('.dae.imposter.dds', '.dae.imposter_normals.dds'):
                files[JV + name + suffix] = 'dds ' + name + suffix
        files = self.lua.table_from(files)
        run = self.lua.eval('''function(kit, files, families)
          local made = {}
          local n = kit.seedImposters({
            exists = function(path) return files[path] ~= nil end,
            read = function(path) return files[path] end,
            write = function(path, bytes) files[path] = bytes end,
            mkdir = function(dir) made[#made + 1] = dir end}, families)
          return n, #made
        end''')
        fam = self.lua.table_from({'plain': True, 'tone': True, 'moss': True})
        n, dirs = run(self.kit, files, fam)
        shapes = list(self.kit.SHAPE)
        own = [k for k in shapes if self.kit.SHAPE[k].own]
        self.assertEqual(n, 2 * len(shapes) + 2 * (len(shapes) - len(own)))
        self.assertEqual(dirs, 2)
        tone = '/temp' + TONE + 's_rocks_desert_medium_03.dae.imposter.dds'
        self.assertEqual(files[tone], 'dds s_rocks_desert_medium_03.dae.imposter.dds')
        moss = '/temp/assets/meshes/rocks/snowy_mountain/s_rocks_desert_moss/s_rocks_desert_small_02.dae.imposter_normals.dds'
        self.assertEqual(files[moss], 'dds s_rocks_desert_small_02.dae.imposter_normals.dds')
        # the plain family keeps its own, and a sheet is the plain family's alone
        self.assertIsNone(files['/temp' + JV + 's_rocks_desert_medium_03.dae.imposter.dds'])
        self.assertIsNone(files['/temp/assets/meshes/rocks/snowy_mountain/s_rocks_desert_moss/s_rocks_desert_huge_sheet_1.dae.imposter.dds'])
        self.assertEqual(run(self.kit, files, fam)[0], 0)      # once a session

    def test_no_tone_from_a_mesh_of_another_layout(self):
        files = self.stock()
        files[JV + 's_rocks_desert_medium_03.cdae'] = 'no material name'
        n, why, _, loaded, ready = self.ensure(files)
        self.assertIsNone(n)
        self.assertIn('medium_03', why)
        self.assertEqual((loaded, ready), (0, False))

    def test_off_unless_asked_for(self):
        self.assertIs(self.kit.DEFAULT, False)
        self.assertIs(self.kit.wanted(), False)
        self.assertIs(self.kit.wanted(False), False)
        self.assertIs(self.kit.wanted(True), False)            # no game files here: no families


class Build(unittest.TestCase):
    """options.groundKit in a tile (generator.lua VEG.KIT, VEG.kitClass)."""

    def setUp(self):
        self.h = test_road_seat.RoadSeatTests()
        lua = self.h.lua = LuaRuntime(unpack_returned_tuples=True)
        lua.globals().source = (LUA / 'groundkit.lua').read_text(encoding='utf8')
        lua.execute("package.loaded['ge/extensions/e2r/groundkit'] = assert(loadstring(source, 'groundkit'))()")
        self.h.generator = lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
        # a 45 deg slope to the east with a road across it, and level land
        self.steep = {'roads': [self.h.road('r', 250)], 'terrain': {'rect': [-500, -500, 1000, 1000], 'nx': 2, 'ny': 2,
                                                                   'heights': [0, 1500, 0, 1500]}}
        self.level = self.h.cell(self.h.road('r', 250))

    def kit(self, cell, **options):
        out = self.h.build([cell], maxTrees=0, **options)
        parts = [out[1]] + ([out[4]] if len(out) > 4 and out[4] is not None else [])
        return [it for part in parts for it in part['items'].values() if it.kit]

    def test_a_steep_slope_is_a_rock_face_and_level_land_has_no_piece(self):
        kit = self.kit(self.steep, maxRocks=200, groundKit={'plain': True})
        self.assertGreater(len(kit), 100)
        self.assertTrue(all(it.prop and it.shape.startswith(JV) and 0 <= it.pos[1] < 500 and 0 <= it.pos[2] < 500 for it in kit))
        self.assertTrue(any('huge_sheet' in it.shape for it in kit))
        # a piece a car can hit is solid; the rubble sheet is not
        self.assertEqual({it.collision for it in kit if not it.still}, {'Collision Mesh'})
        self.assertEqual({it.collision for it in kit if it.still}, {'None'} if any(it.still for it in kit) else set())
        # none on the road or beside it
        self.assertTrue(all(abs(it.pos[2] - 250) > 2.5 + 1.5 for it in kit))
        self.assertEqual(self.kit(self.level, maxRocks=200, groundKit={'plain': True}), [])

    def test_the_families_of_the_game_reach_the_pieces(self):
        kit = self.kit(self.steep, maxRocks=200, groundKit={'plain': True, 'tone': True})
        self.assertTrue(kit and all(it.shape.startswith(TONE) for it in kit))

    def test_fewer_pieces_at_a_lower_density_and_none_without_the_switch(self):
        full = self.kit(self.steep, maxRocks=200, groundKit={'plain': True})
        half = self.kit(self.steep, maxRocks=20, groundKit={'plain': True})
        self.assertLess(len(half), len(full))
        self.assertLessEqual(len(half), 110)
        for options in ({'maxRocks': 200}, {'maxRocks': 0, 'groundKit': {'plain': True}},
                        {'maxRocks': 200, 'groundKit': {'plain': True}, 'realStyle': False},
                        {'maxRocks': 200, 'groundKit': {'plain': True}, 'far': True}):
            with self.subTest(options=options):
                self.assertEqual(self.kit(self.steep, **options), [])


if __name__ == '__main__':
    unittest.main()
