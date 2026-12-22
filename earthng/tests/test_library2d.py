"""The picture library in the game (library2d.py): every subject is drawn or has a reason, the volumes of
the atlases, and what the library adds to a street: tactile slabs, tree grates, weather on the walls."""
import sys
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import library2d  # noqa: E402
import library_census  # noqa: E402
import test_road_seat  # noqa: E402
from test_road_seat import blocks  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod' / 'lua' / 'ge' / 'extensions' / 'e2r'
MARKS, COVERS, TACTILE = 'e2rf_street_marks', 'e2rf_street_covers', 'e2rf_pave_tactile'


class Census(unittest.TestCase):
    def test_every_subject_is_drawn_or_has_a_reason_and_not_both(self):
        found = library_census.census()
        self.assertEqual(library_census.forgotten(found), ([], []))
        self.assertEqual(len(found), 19)

    def test_most_of_the_library_is_in_the_game(self):
        rows = [r for subjects in library_census.census().values() for r in subjects.values()]
        self.assertGreater(sum(r['used'] for r in rows), 6500)
        # a region's windows, doors, plants and shop fronts (many British fronts show their street in the glass)
        for cls in ('window', 'front', 'door', 'plant'):
            by = {}
            for r in library_census.census()[cls].values():
                have, used = by.get(r['region'], (0, 0))
                by[r['region']] = (have + r['have'], used + r['used'])
            for region, (have, used) in by.items():
                self.assertGreaterEqual(used / have, .25 if cls == 'front' else .4, (cls, region))

    def test_a_reason_names_a_subject_of_the_library(self):
        found = library_census.census()
        known = {f'{cls}-{key}' for cls, subjects in found.items() for key in subjects}
        self.assertEqual(sorted(set(library2d.UNUSED) - known), [])


class Volumes(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.V = self.lua.execute((LUA / 'volumes.lua').read_text(encoding='utf8'))

    def test_a_place_has_one_volume_and_its_neighbours_others(self):
        for n in (2, 3, 4, 5):
            seen = set()
            for i in range(-6, 7):
                for j in range(-6, 7):
                    here = self.V.at(i * 500 + 3, j * 500 + 3, n)
                    seen.add(here)
                    self.assertEqual(here, self.V.at(i * 500 + 497, j * 500 + 480, n))
                    self.assertNotEqual(here, self.V.at(i * 500 + 503, j * 500 + 3, n), (n, i, j))
                    if n > 3:
                        self.assertNotEqual(here, self.V.at(i * 500 + 3, j * 500 + 503, n), (n, i, j))
            self.assertEqual(seen, set(range(1, n + 1)))

    def test_a_low_detail_or_the_switch_keeps_the_first(self):
        table = self.lua.table_from
        for options in ({'detail': 25}, {'volumes': 1}):
            self.assertEqual({self.V.at(k * 500 + 1, 0, 5, table(options)) for k in range(9)}, {1})
        self.assertEqual({self.V.at(k * 500 + 1, 0, 5, table({'volumes': 2, 'detail': 65})) for k in range(9)}, {1, 2})

    def test_a_planet_without_the_other_volumes_draws_the_first(self):
        rows = self.lua.table_from([self.lua.table_from({'art': f'/a{k}.dds'}) for k in range(3)])
        self.lua.execute("FS = {fileExists = function(_, art) return art == '/a0.dds' end}")
        self.assertEqual({self.V.pick(rows, k * 500 + 1, 0).art for k in range(6)}, {'/a0.dds'})
        self.assertEqual({self.V.pick(rows, k * 500 + 1, 0, None, True).art for k in range(6)}, {'/a0.dds', '/a1.dds', '/a2.dds'})


class Belts(unittest.TestCase):
    """A wide region's own south (wall_art.BELTS, kit.lua M.libRow)."""
    def setUp(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        wall = lua.eval('function(s) return assert(loadstring(s))() end')((LUA / 'wall_lib.lua').read_text(encoding='utf8'))
        lua.globals().wall = wall
        lua.execute("package.loaded['ge/extensions/e2r/wall_lib'] = wall")
        self.lua, self.kit = lua, lua.eval('function(s) return assert(loadstring(s))() end')((LUA / 'kit.lua').read_text(encoding='utf8'))

    def walls(self, style, block, lat, lon):
        self.kit.lat, self.kit.lon = lat, lon
        own = self.kit.styles[style].walls
        return set(self.kit.libList(style, block, 'walls', own, self.lua.table_from({'wallLib': True})).values())

    def test_brick_is_the_north_of_western_europe_and_stucco_its_south(self):
        hamburg, bern, monaco = (self.walls('euro', 'western', *at) for at in ((53.5, 10), (46.9, 7.4), (43.7, 7.4)))
        self.assertIn('l_brick_dutch', hamburg)
        self.assertIn('l_sandstone', bern)
        self.assertIn('l_stucco_warm_ochre', monaco)
        for place in (bern, monaco):
            self.assertFalse([w for w in place if 'brick' in w], place)
        # a pack that knows no place keeps the block's own row; the Adriatic is not Warsaw
        self.assertEqual(self.walls('euro', 'western', None, None), hamburg)
        self.assertIn('l_stucco_warm_ochre', self.walls('euro', 'central', 43.5, 16.4))
        self.assertNotIn('l_stucco_warm_ochre', self.walls('euro', 'central', 44.8, 20.5))

    def test_california_has_no_brownstone(self):
        york, angeles = self.walls('american', 'north-america', 40.7, -74), self.walls('american', 'north-america', 34, -118.2)
        self.assertIn('l_brownstone', york)
        self.assertFalse({w for w in angeles if 'brownstone' in w}, angeles)
        self.assertEqual(self.walls('american', 'north-america', 47.6, -122.3), york)

    def test_boards_stay_on_low_houses(self):
        options = self.lua.table_from({'wallLib': True})
        own = self.kit.styles.american.walls
        low, tall = (set(self.kit.libList('american', 'north-america', 'walls', own, options, h).values()) for h in (10, 24))
        self.assertIn('l_siding_clapboard_white', low)
        self.assertEqual({w for w in low - tall}, {w for w in low if 'siding' in w})
        self.assertTrue(tall)

    def test_every_belt_is_a_row_of_the_kit(self):
        import wall_art
        for block, rows in wall_art.BELTS.items():
            for _, _, row in rows:
                self.assertTrue([1 for style in wall_art.KIT.values() if row in style], (block, row))


class WarmSet(unittest.TestCase):
    """The library's textures a landing loads ahead: its own region's (warmset.lua)."""

    @classmethod
    def setUpClass(cls):
        cls.lua = LuaRuntime(unpack_returned_tuples=True)
        cls.lua.globals().source = lambda name: (LUA / f"{name.split('/')[-1]}.lua").read_text(encoding='utf8')
        cls.warm = cls.lua.execute("""
            local loaded = {}
            require = function(name)
              if loaded[name] == nil then loaded[name] = assert(loadstring(source(name), name))() end
              return loaded[name]
            end
            return require('ge/extensions/e2r/warmset')""")

    def foreign(self, block, country, kinds):
        """The kinds of `kinds` ({kind: its map}) a landing there leaves for later."""
        fields = self.lua.table_from({f'e2rf_{k}': self.lua.table_from({'baseColorMap': m}) for k, m in kinds.items()})
        left = self.warm.foreign(fields, block, country)
        return [k for k in kinds if left(f'e2rf_{k}')]

    KINDS = {k: k for k in ('road', 'kw_brick_red', 'kit_lib_eeu', 'kit_lib_eeu_2', 'kit_lib_usa', 'kit_lib_usa_2', 'kit_lit_usa',
                            'shop_front_eeu_2', 'shop_front_usa', 'plant_lib_eeu', 'hw_l_brownstone', 'hw_l_brownstone_2',
                            'hw_l_panel_pebble', 'hw_h_coral', 'pave_usa', 'pave_calcada', 'roof_l_bitumen')}

    def test_a_region_loads_its_own(self):
        usa = ['kit_lib_usa', 'kit_lib_usa_2', 'kit_lit_usa', 'shop_front_usa', 'hw_l_brownstone', 'hw_l_brownstone_2', 'pave_usa']
        eeu = ['kit_lib_eeu', 'kit_lib_eeu_2', 'shop_front_eeu_2', 'plant_lib_eeu', 'hw_l_panel_pebble']
        self.assertEqual(self.foreign('postsoviet', 'ukraine', self.KINDS), [k for k in self.KINDS if k in usa + ['hw_h_coral', 'pave_calcada']])
        self.assertEqual(self.foreign('north-america', 'us-new-york', self.KINDS), [k for k in self.KINDS if k in eeu + ['hw_h_coral', 'pave_calcada']])
        self.assertNotIn('pave_calcada', self.foreign('mediterranean', 'portugal', self.KINDS))
        self.assertNotIn('hw_h_coral', self.foreign('africa', 'zanzibar', self.KINDS))

    def test_a_map_of_two_paints_is_loaded_for_either(self):
        # the warm-up names one paint of a map: New York's own paint keeps the other's
        kinds = {'hw_l_brownstone': 'one', 'hw_l_mud_plaster': 'one', 'hw_l_coral_stone': 'two'}
        self.assertEqual(self.foreign('north-america', 'us-new-york', kinds), ['hw_l_coral_stone'])

    def test_a_place_of_no_block_loads_all(self):
        self.assertEqual(self.foreign(None, 'proving-ground', self.KINDS), [])

    def test_a_pack_that_repeats_a_map_is_not_warmed_again(self):
        import fast_art
        seen, base = set(), '/e2r_stream/fast-art/v10/real/x'
        self.assertEqual(len(fast_art.warm_defs('real', {'e2rf_x': {'baseColorMap': base + '.color.png'}}, seen)), 1)
        self.assertEqual(fast_art.warm_defs('night', {'e2rf_x': {'baseColorMap': base + '.color.dds'}}, seen), {})


class Warm(unittest.TestCase):
    """The landing's quad of each material a drive will meet (world.lua matWarmShape)."""

    def test_a_met_atlas_brings_its_other_volumes_after_all_that_was_met(self):
        source = (LUA / 'world.lua').read_text(encoding='utf8')
        start = source.index('LIMIT.matWarm = {')
        body = source[start:source.index('function M.matWarmSave()', start)]
        lua = LuaRuntime(unpack_returned_tuples=True)
        warm = lua.execute("""
            local M, S, LIMIT, result, writeFile = {}, {knownMats = {}}, {forestWarm = {file = '/warm.json'}}, {}, function() end
            local names = {}
            FS = {fileExists = function() return true end, directoryCreate = function() end}
            function jsonReadFile() return {mats = {e2rf_kit_lib_eeu_3 = 4, e2rf_road = 9, e2rf_hw_l_brick_red = 2, e2rf_gone = 5}} end
            local builder = {add = function(_, _, mesh) names[#names + 1] = mesh.material end, encodeParts = function() return {'x'} end, release = function() end}
            require = function() return {builder = function() return builder end} end
            """ + body + """
            return function(known, max)
              names, S.knownMats = {}, known
              LIMIT.matWarm.max = max
              M.matWarmShape()
              return names
            end""")
        known = [f'e2rf_kit_lib_eeu{v}' for v in ('', '_2', '_3', '_4', '_5')] + ['e2rf_kit_lib_ceu', 'e2rf_kit_lib_ceu_2', 'e2rf_road',
                 'e2rf_hw_l_brick_red', 'e2rf_hw_l_brick_red_2', 'e2rf_hw_l_brick_red_3', 'e2rf_drain']
        got = list(warm(lua.table_from({k: True for k in known}), 420).values())
        self.assertEqual(got[:4], ['e2rf_drain', 'e2rf_road', 'e2rf_kit_lib_eeu_3', 'e2rf_hw_l_brick_red'])
        self.assertEqual(sorted(got[4:]), ['e2rf_hw_l_brick_red_2', 'e2rf_hw_l_brick_red_3', 'e2rf_kit_lib_eeu', 'e2rf_kit_lib_eeu_2',
                                           'e2rf_kit_lib_eeu_4', 'e2rf_kit_lib_eeu_5'])
        # the cap keeps what was met
        self.assertEqual(list(warm(lua.table_from({k: True for k in known}), 4).values()), got[:4])


class Street(test_road_seat.RoadSeatTests):
    """Runs none of the seat's own tests: only its helpers are used."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        for name in ('bits_lib', 'paving_lib'):
            self.lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = (function() "
                             + (LUA / f'{name}.lua').read_text(encoding='utf8') + ' end)()')
        self.generator = self.lua.execute(test_road_seat.SOURCE.read_text(encoding='utf8'))

    def town(self, country='ukraine', points=(), areas=(), part=0, **options):
        """A tile's roads (part 0) or its buildings (1)."""
        street = {'id': 's', 'width': 7, 'points': [[-400, 264, 20], [250, 264, 20], [900, 264, 20]], 'tags': {'highway': 'residential', 'sidewalk': 'both'}}
        return self.build([self.cell(street, buildings=blocks(y0=(190, 300)), points=list(points), areas=list(areas))],
                          country=country, **options)[part]

    def test_yellow_slabs_lie_at_both_kerbs_of_a_zebra(self):
        zebra = {'id': 'z', 'kind': 'crossing', 'pos': [250, 264.05, 20], 'tags': {'highway': 'crossing', 'crossing': 'zebra'}}
        paint = {'tune': {'lanes': 1}}
        self.assertFalse(self.triangles(self.town(**paint), (TACTILE,)))
        slabs = self.triangles(self.town(points=[zebra], **paint), (TACTILE,))
        for low, high in ((267.4, 268.4), (259.6, 260.6)):              # the street's kerbs stand at 267.5 and 260.5
            side = [t for t in slabs if all(low <= p[1] <= high for p in t)]
            self.assertGreaterEqual(len(side), 2, (low, high, slabs[:4]))
            xs = [p[0] for t in side for p in t]
            self.assertTrue(246 < min(xs) and max(xs) < 254 and max(xs) - min(xs) > 2.4, (min(xs), max(xs)))
        # by the way a land lays them: a German street has them in the pavement's own colour
        self.assertFalse(self.triangles(self.town('germany', points=[zebra], **paint), (TACTILE,)))

    def test_a_tree_in_a_pavement_or_a_square_stands_in_a_grate(self):
        cells = [c['uv'] for c in self.covers('tree')]

        def grates(road):
            out = []
            for tri, uvs in self.with_uv(road, COVERS):
                if any(all(u0 - 1e-3 <= u <= u1 + 1e-3 and v0 - 1e-3 <= v <= v1 + 1e-3 for u, v in uvs) for u0, v0, u1, v1 in cells):
                    out.append(tri)
            return out
        square = {'id': 'sq', 'kind': 'paved', 'tags': {'highway': 'pedestrian'}, 'rings': [[[40, 40], [140, 40], [140, 110], [40, 110]]]}
        walk = [{'id': f'w{k}', 'kind': 'tree', 'pos': [20 + 11 * k, 268.5, 20]} for k in range(40)]
        plaza = [{'id': f'p{k}', 'kind': 'tree', 'pos': [50 + 2 * k, 75, 20]} for k in range(40)]
        lawn = [{'id': f'l{k}', 'kind': 'tree', 'pos': [200 + 5 * k, 120, 20]} for k in range(40)]
        found = grates(self.town('germany', points=walk + plaza + lawn, areas=[square]))
        on_walk = {t[0][0] // 11 for t in found if 267.5 < t[0][1] < 269.6}
        on_square = [t for t in found if 73 < t[0][1] < 77]
        self.assertGreater(len(on_walk), 20)
        self.assertGreater(len(on_square), 40)
        self.assertEqual(len(found), len([t for t in found if t[0][1] > 267.5]) + len(on_square))       # none on the grass
        # under the tree: the grate's middle is its trunk
        middle = sum(p[1] for t in on_square for p in t) / (3 * len(on_square))
        self.assertAlmostEqual(middle, 75, delta=.1)
        self.assertFalse(grates(self.town('germany', points=walk, streetBits=False)))

    def test_damp_and_moss_lie_on_the_walls_of_a_town(self):
        city = {'look': {'block': 'postsoviet'}, 'experimentalDetail': True, 'detail': 65}
        marks = self.triangles(self.town(part=1, **city), (MARKS,))
        self.assertGreater(len(marks), 20)
        for tri in marks:
            x, y, z = (sum(p[k] for p in tri) / 3 for k in range(3))
            self.assertLess(abs(z - 21), 27)
            self.assertGreater(max(p[2] for p in tri) - min(p[2] for p in tri), .15)
            near = min(abs(y - edge) for edge in (190, 205, 300, 315))
            side = min(abs((x + 100) % 70 - edge) for edge in (0, 60, 70))
            self.assertLess(min(near, side), .3, (x, y))                # on a wall of a block
        self.assertFalse(self.triangles(self.town(part=1, wallMarks=False, **city), (MARKS,)))

    # --- helpers
    def covers(self, name):
        lib = self.lua.eval("package.loaded['ge/extensions/e2r/bits_lib']")
        return [{'uv': list(c.uv.values())} for c in lib.covers[name].values()]

    def with_uv(self, manifest, material):
        for item in (manifest['items'] or self.lua.table()).values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material == material:
                    faces = [mesh.faces[k] for k in range(1, len(mesh.faces) + 1)]
                    for k in range(0, len(faces), 3):
                        tri = faces[k:k + 3]
                        yield ([(mesh.verts[f.v + 1].x + item.pos[1], mesh.verts[f.v + 1].y + item.pos[2], mesh.verts[f.v + 1].z + item.pos[3]) for f in tri],
                               [(mesh.uvs[f.u + 1].u, mesh.uvs[f.u + 1].v) for f in tri])


for name in [n for n in dir(test_road_seat.RoadSeatTests) if n.startswith('test_')]:
    if name not in Street.__dict__:
        setattr(Street, name, None)

if __name__ == '__main__':
    unittest.main()
