"""30.11: the player's five quality levels and the layers of the world (quality.lua M.LEVELS,
M.LAYERS; world.lua's options are checked in test_options.py); needs lupa.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_levels.py"
"""
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

LUA = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r'


class LevelTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.quality = self.lua.execute((LUA / 'quality.lua').read_text(encoding='utf8'))

    def test_five_levels_from_an_office_machine_to_the_top_of_the_old_scale(self):
        q = self.quality
        rows = [q.level(n) for n in range(1, 6)]
        self.assertEqual([r.level for r in rows], [1, 2, 3, 4, 5])
        # each level reaches at least as far and plants at least as much as the one below
        for key in ('nearM', 'farM', 'maxTrees', 'maxFarTrees', 'maxGrass', 'grassM', 'grassBudget'):
            values = [r[key] for r in rows]
            self.assertEqual(values, sorted(values), key)
        # the lowest is under anything the 0-100 scale had: its bottom is level 2
        low, potato = rows[0], q.preset(0)
        self.assertLess(low.nearM, potato.nearM)
        self.assertLess(low.maxTrees, potato.maxTrees)
        self.assertEqual((low.nearM, low.farM, low.maxGrass, low.propSpacing), (400, 800, 0, 0))
        # the middle and the top are the old scale's own rows, so what was measured there holds
        for n, old in ((3, 50), (4, 75), (5, 100)):
            row, was = q.level(n), q.preset(old)
            for key in ('nearM', 'farM', 'maxTrees', 'maxGrass', 'propSpacing', 'forestSpacing', 'detail', 'parkedCars'):
                self.assertEqual(row[key], was[key], (n, key))
        # the clamp of the game keeps every row as it is
        for n in range(1, 6):
            row, kept = q.level(n), q.clamp(q.level(n))
            for key in ('level', 'nearM', 'farM', 'maxTrees', 'maxGrass', 'propSpacing', 'grassM'):
                self.assertEqual(kept[key], row[key], (n, key))
        self.assertEqual([q.levelIndex(v) for v in (0, 1, 3.4, 9, None, 'x')], [1, 1, 3, 5, 3, 3])

    def test_a_tune_saved_on_the_old_scale_takes_the_level_of_its_quality(self):
        q = self.quality
        table = self.lua.table_from
        self.assertEqual([q.levelOf(table({'quality': v})) for v in (0, 15, 39, 40, 64, 65, 89, 90, 100)],
                         [2, 2, 2, 3, 3, 4, 4, 5, 5])
        # its own numbers stay (the player set them), and the page says they are not the level's
        old = q.clamp(q.migrate(table({'quality': 100, 'detail': 100, 'distance': 100, 'nearM': 4000, 'farM': 8000,
                                       'maxTrees': 800, 'rev': 2})))
        self.assertEqual((old.level, old.nearM, old.farM), (5, 4000, 8000))
        self.assertTrue(q.custom(old))
        self.assertFalse(q.custom(q.clamp(q.level(5))))
        self.assertFalse(q.custom(q.clamp(q.level(1))))
        # parked cars are their own setting: a level's row with another count is still the level
        row = q.level(3)
        row.parkedCars = 16
        self.assertFalse(q.custom(row))
        self.assertEqual(q.levelOf(None), 3)

    def test_the_layers_of_a_level_and_a_tune_without_the_ones_switched_off(self):
        q = self.quality
        names = list(q.LAYERS.values())
        self.assertEqual(names, ['trees', 'grass', 'props', 'facades', 'roadDetail', 'farDecor'])
        for n in range(1, 6):
            self.assertEqual(sorted(q.layers(n).keys()), sorted(names), n)
        self.assertEqual({k for k, v in q.layers(1).items() if v}, {'trees'})
        self.assertEqual({k for k, v in q.layers(2).items() if not v}, {'facades'})
        self.assertTrue(all(q.layers(3).values()))
        # a new table every time: a switch of the player's is not the level's
        mine = q.layers(3)
        mine.trees = False
        self.assertTrue(q.layers(3).trees)
        own = q.level(4)
        same = self.lua.eval('function(a, b) return rawequal(a, b) end')
        self.assertTrue(same(q.withLayers(own, q.layers(4)), own))
        bare = q.withLayers(own, self.lua.table_from({'trees': False, 'grass': False, 'props': False}))
        self.assertEqual((bare.maxTrees, bare.maxFarTrees, bare.groundTrees), (0, 0, False))
        self.assertEqual((bare.maxGrass, bare.grassBudget, bare.grassM, bare.maxRocks, bare.rockBudget, bare.rockM), (0,) * 6)
        self.assertEqual(bare.propSpacing, 0)
        self.assertEqual((bare.nearM, bare.farM), (own.nearM, own.farM))
        # the player's own tune keeps its numbers for when the layer comes back
        self.assertEqual((own.maxTrees, own.propSpacing), (q.preset(75).maxTrees, q.preset(75).propSpacing))
        self.assertEqual(q.clamp(bare).maxTrees, 0)

    def test_every_level_names_its_workers_and_its_most_traffic(self):
        q = self.quality
        levels = list(q.LEVELS.values())
        self.assertEqual(len(levels), 5)
        pools = [L.pool for L in levels]
        self.assertEqual(pools, sorted(pools))
        self.assertGreaterEqual(pools[0], 1)
        self.assertEqual(dict(levels[0].cap.items()),
                         {'walkers': 0, 'flow': 0, 'flowReal': 0, 'trafficAmount': 0, 'parkedCars': 0})
        self.assertEqual(len(dict(levels[2].cap.items())), 0)
        self.assertEqual([L.turf for L in levels], [False, False, True, True, True])
        for L in levels:
            self.assertTrue(L.name.uk and L.name.en)


class LayerBuildTests(unittest.TestCase):
    """A town tile built as level 3 draws and as level 1 does: the generator takes every layer
    off without an error, and the tile is a fraction of the work."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.generator = self.lua.execute((LUA / 'generator.lua').read_text(encoding='utf8'))
        self.quality = self.lua.execute((LUA / 'quality.lua').read_text(encoding='utf8'))

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k: self.table(v) for k, v in value.items()})
        if isinstance(value, list):
            return self.lua.table_from([self.table(v) for v in value])
        return value

    def cell(self):
        def line(y):
            return [[x, y, 20] for x in range(0, 501, 20)]
        roads = [{'id': 'main', 'nodes': ['a', 'b'], 'width': 10, 'points': line(250),
                  'tags': {'highway': 'secondary', 'lit': 'yes', 'maxspeed': '50', 'name': 'Main'}},
                 {'id': 'side', 'nodes': ['c', 'd'], 'width': 6, 'points': line(120),
                  'tags': {'highway': 'residential', 'name': 'Side'}}]
        buildings = []
        for k in range(6):
            x = 30 + k * 75
            buildings.append({'id': f'flat{k}', 'tags': {'building': 'apartments', 'building:levels': '5'},
                              'rings': [[[x, 275, 0], [x + 55, 275, 0], [x + 55, 290, 0], [x, 290, 0]]]})
            buildings.append({'id': f'house{k}', 'tags': {'building': 'house'},
                              'rings': [[[x, 135, 0], [x + 10, 135, 0], [x + 10, 145, 0], [x, 145, 0]]]})
        areas = [{'id': 'wood', 'kind': 'forest', 'tags': {'landuse': 'forest'},
                  'rings': [[[0, 340, 0], [500, 340, 0], [500, 500, 0], [0, 500, 0]]]},
                 {'id': 'town', 'kind': 'residential', 'tags': {'landuse': 'residential'},
                  'rings': [[[0, 100, 0], [500, 100, 0], [500, 320, 0], [0, 320, 0]]]},
                 {'id': 'lawn', 'kind': 'meadow', 'tags': {'landuse': 'meadow'},
                  'rings': [[[0, 0, 0], [500, 0, 0], [500, 90, 0], [0, 90, 0]]]}]
        return {'roads': roads, 'buildings': buildings, 'areas': areas,
                'terrain': {'rect': [0, 0, 500, 500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}}

    def build(self, tune, **options):
        keys = ('maxTrees', 'maxFarTrees', 'maxGrass', 'maxRocks', 'forestSpacing', 'groundSpacing', 'groundTrees',
                'propSpacing', 'parkedCars', 'detail')
        options.update({key: tune[key] for key in keys})
        road, scene = self.generator.build(self.table([self.cell()]), 0, 0, self.table(options))[:2]
        count = {'triangles': 0, 'statics': 0}
        for manifest in (road, scene):
            for item in manifest['items'].values():
                count['triangles'] += item['triangles'] or 0
                if item['shape']:
                    count['statics'] += 1
        return count

    def test_a_tile_of_level_one_is_a_fraction_of_level_three(self):
        q = self.quality
        full = self.build(q.withLayers(q.level(3), q.layers(3)), hyper=True)
        low_layers = q.layers(1)
        bare = self.build(q.withLayers(q.level(1), low_layers), kit=False, yard=False)
        self.assertGreater(full['triangles'], 0)
        self.assertGreater(bare['triangles'], 0)                        # the road, the ground, the houses
        # (the facade kit's art is not in a test planet, so the walls are plain both ways: what the
        # mesh loses here is the windows' frames and the furniture; the planted things nearly all go)
        self.assertLess(bare['triangles'], full['triangles'], (bare, full))
        self.assertLess(bare['statics'], full['statics'] * .1, (bare, full))
        # every layer off at once: nothing planted or placed at all
        nothing = self.build(q.withLayers(q.level(1), self.table({'trees': False, 'grass': False, 'props': False})),
                             kit=False, yard=False)
        self.assertLessEqual(nothing['statics'], bare['statics'])
        self.assertLessEqual(nothing['triangles'], bare['triangles'])


if __name__ == '__main__':
    unittest.main()
