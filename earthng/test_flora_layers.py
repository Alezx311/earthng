"""The wood's floor and the still mode: turf.lua's layers and definitions, detail.lua's tufts."""
from pathlib import Path
import unittest

from lupa.luajit21 import LuaRuntime

LUA = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r'


class TurfLayersTest(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.turf = self.lua.execute((LUA / 'turf.lua').read_text(encoding='utf8'))
        self.turf.readyState = True
        self.point = self.lua.eval('function(x, y, z) return {x = x, y = y, z = z or 0} end')

    def test_a_woods_floor_has_its_own_layers(self):
        layer = self.turf.layerOf
        self.assertEqual([layer(f) for f in (512, 1024, 512 + 16, 1024 + 32)], [5, 6, 5, 6])
        self.assertEqual(self.turf.LAYERS[layer(512) + 1], 'e2rTurfForest')
        self.assertEqual(self.turf.LAYERS[layer(1024) + 1], 'e2rTurfPine')
        # a planet without those layers: the floor is no layer at all
        self.turf.woodLayers = False
        self.assertEqual(layer(512), 0)
        self.assertEqual(layer(1024), 0)
        self.assertEqual(layer(16), 2)

    def test_the_lawns_grass_is_a_tinted_copy_and_the_stock_material_stays(self):
        stock = self.lua.eval('''{name = 'm_grass_green_short_01', mapTo = 'm_grass_green_short_01', alphaTest = true,
          persistentId = 'abc', Stages = {{baseColorMap = 'grass_b.png', baseColorFactor = {.88, .89, .82, 1}}, {}, {}, {}}}''')
        copy = self.turf.tinted(stock, 'e2rTurf_m_grass_green_short_01', self.turf.TINT)
        self.assertEqual((copy.name, copy.mapTo, copy.persistentId), ('e2rTurf_m_grass_green_short_01',) * 2 + (None,))
        self.assertTrue(copy.alphaTest)
        self.assertEqual(copy.Stages[1].baseColorMap, 'grass_b.png')
        factor = list(copy.Stages[1].baseColorFactor.values())
        # less green, more red and blue: towards the olive the land has from above
        self.assertGreater(factor[0], .88)
        self.assertLess(factor[1], .89)
        self.assertGreater(factor[2], .82)
        self.assertEqual(list(stock.Stages[1].baseColorFactor.values()), [.88, .89, .82, 1])
        # only the common and the lush grass: flowers, ferns, dry grass and a town's lawn keep their materials
        self.assertEqual(set(self.turf.TINT_LAYERS), {'e2rTurfGrass', 'e2rTurfLush', 'e2rTurfVerge'})
        self.assertEqual(set(self.turf.TINTED), {'m_grass_green_short_01', 'm_grass_green_long_01'})

    def test_every_definition_names_a_layer_and_a_source(self):
        layers = set(self.turf.LAYERS.values())
        names = set()
        for d in self.turf.DEFS.values():
            self.assertIn(d.layer, layers)
            self.assertIsNotNone(self.turf.SOURCES[d.source], d.source)
            name = d.name or d.src
            self.assertNotIn(name, names, 'two objects of one name would replace each other')
            names.add(name)
            self.assertGreater(d.share, 0)

    def test_every_layer_that_grows_has_something_to_drive_past(self):
        # (the stones of the bare layers are the land's ready-made pieces': M.STONES, off without them)
        moving = {d.layer for d in self.turf.DEFS.values() if not d.still and not d.stones}
        self.assertEqual(moving, set(self.turf.LAYERS.values()) - set(self.turf.BARE.keys()))

    def test_standing_still_adds_definitions_and_moving_takes_them_back(self):
        every = list(self.turf.DEFS.values())
        defs = [d for d in every if not d.stones]
        self.assertEqual(len(every) - len(defs), 6)
        self.assertFalse(any(self.turf.wanted(d) for d in every if d.stones))
        moving = [d for d in defs if self.turf.wanted(d)]
        self.assertTrue(all(not d.still for d in moving))
        self.turf.still = True
        standing = [d for d in defs if self.turf.wanted(d)]
        self.assertEqual(len(standing), len(defs))
        self.assertGreater(len(standing), 2 * len(moving))
        # an older planet: the wood's definitions wait for its layers
        self.turf.woodLayers = False
        old = [d for d in defs if self.turf.wanted(d)]
        self.assertTrue(all(d.layer not in ('e2rTurfForest', 'e2rTurfPine') for d in old))
        self.assertLess(len(old), len(standing))
        # the stones: with the pieces on, and only on layers the planet has
        self.turf.stones = True
        self.assertEqual(len([d for d in every if d.stones and self.turf.wanted(d)]), 6)
        self.turf.rockLayers = False
        self.assertEqual({d.layer for d in every if d.stones and self.turf.wanted(d)}, {'e2rTurfScree', 'e2rTurfWorn', 'e2rTurfTrod'})
        # (a planet without the bare layers has no town layers either: they come after them)
        self.turf.bareLayers, self.turf.townLayers = False, False
        self.assertEqual([d for d in every if d.stones and self.turf.wanted(d)], [])

    def drive(self, x, t, speed, seconds, step=.05):
        """Move at `speed` m/s for `seconds`; the answers of every step, the place and the time."""
        answers = []
        for _ in range(round(seconds / step)):
            t += step
            x += speed * step
            answers.append(bool(self.turf.motion(self.point(x, 0), t)))
        return answers, x, t

    def test_the_full_layers_are_a_standing_cars(self):
        # 1.12 (the user: the grass is drawn again all the time): they came under 50 km/h and went
        # over 60, so a town's pace made and dropped them at every touch of the pedal
        still = self.turf.STILL
        self.assertLess(still.slow, 1)
        # a town's 40 km/h, a crawl: what a moving car reads, however long
        for speed in (25, 11, 3):
            answers, x, t = self.drive(0, 0, speed, 4)
            self.assertFalse(any(answers), speed)
        # standing: full after STILL.after seconds, not at once
        answers, x, t = self.drive(x, t, 0, 1)
        self.assertFalse(any(answers))
        answers, x, t = self.drive(x, t, 0, 1)
        self.assertTrue(answers[-1])

    def test_the_layers_go_by_the_distance_not_by_the_speed(self):
        answers, x, t = self.drive(0, 0, 0, 2)
        self.assertTrue(answers[-1])
        # pulling away at 80 km/h: kept while the place they grew at is in sight (STILL.leaveM)
        answers, x, t = self.drive(x, t, 22, 5)
        self.assertTrue(all(answers[:-1]))
        self.assertLess(x, self.turf.STILL.leaveM)
        # past it they go, out of their own reach, and no pace brings them back but a stand
        answers, x, t = self.drive(x, t, 22, 3)
        self.assertFalse(answers[-1])
        for speed in (15.3, 5):
            answers, x, t = self.drive(x, t, speed, 3)
            self.assertFalse(any(answers), speed)
        answers, x, t = self.drive(x, t, 0, 2)
        self.assertTrue(answers[-1])

    def test_a_standing_cameras_jump_keeps_the_layers_and_asks_for_them_there(self):
        motion, point = self.turf.motion, self.point
        motion(point(0, 0), 0)
        motion(point(0, 0), 1)
        self.assertTrue(motion(point(0, 0), 2.5))
        self.turf.stale = False
        # a view 300 m away, in one frame: no drive (its speed is not one), the layers stay on
        self.assertTrue(motion(point(300, 40), 2.52))
        self.assertTrue(motion(point(300, 40), 3))
        # and are to be grown at the new place (the stand's flush, M.stale)
        self.assertTrue(self.turf.stale)
        self.assertAlmostEqual(self.turf.stillAt.x, 300)


class DetailWoodTest(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute(f"package.path = '{(LUA.parents[2]).as_posix()}/?.lua;' .. package.path")
        self.detail = self.lua.execute((LUA / 'detail.lua').read_text(encoding='utf8'))

    def patch(self, flags):
        samples = []
        for slot in range(16):
            samples += [slot + flags, 100.0, 0.0, 0.0]
        return self.lua.table_from({'x': 0, 'y': 0, 'samples': self.lua.table_from(samples)})

    def test_the_tufts_leave_a_woods_floor_to_the_engines_grass(self):
        for flags in (512, 1024):
            for level in (0, 1, 2, 3):
                self.assertEqual(self.detail.patchCount(self.patch(flags), level)[0], 0)
        self.assertGreater(self.detail.patchCount(self.patch(0), 0)[0], 0)
        slot, lush, thin, crop, wood = self.detail.sampleOf(5 + 1024)
        self.assertEqual((slot, lush, thin, crop, wood), (5, False, False, None, True))
        self.assertFalse(self.detail.sampleOf(5 + 256 + 128)[4])


if __name__ == '__main__':
    unittest.main()
