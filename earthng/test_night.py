"""1.12: light seen at night (generator.lua YARD.glow, YARD.farLights; world.lua LIMIT.night):
a lit lantern on every lamp of a near tile and a far tile's lit streets as points of light,
both meshes of their own that the world shows from dusk to dawn; needs lupa.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_night.py"
"""
import re
import unittest
from pathlib import Path

import test_generator as tg

LUA = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r'
FLAT = {'rect': [-500, -500, 1500, 1500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}


def street(tags, y=250, rid='r'):
    return {'id': rid, 'nodes': [rid + 'a', rid + 'b'], 'width': 9, 'points': tg.line(20, y, 480, y), 'tags': tags}


class NightTests(unittest.TestCase):
    def setUp(self):
        self.g = tg.GeneratorTests('test_road_centre_clears_conflicting_buildings_only')
        self.g.setUp()

    def near(self, roads, **options):
        options.setdefault('propSpacing', 12)
        return self.g.build([{'roads': roads, 'terrain': FLAT}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0, **options)[1]

    def far(self, roads, **options):
        options.setdefault('farDecor', True)
        return self.g.build([{'roads': roads, 'terrain': FLAT}], 0, 0, far=True, **options)[2]

    def night(self, manifest):
        return [item for item in manifest['items'].values() if item['night']]

    def points(self, items):
        out = []
        for item in items:
            for mesh in item['meshes'].values():
                for k in range(1, len(mesh.verts) + 1):
                    v = mesh.verts[k]
                    out.append((v.x + item['pos'][1], v.y + item['pos'][2], v.z + item['pos'][3]))
        return out

    def test_every_lamp_of_a_near_tile_has_a_lantern_of_its_own_mesh(self):
        scene = self.near([street({'highway': 'secondary', 'lit': 'yes'})])
        lamps = [item for item in scene['items'].values() if item['shape'] and 'lamp1' in item['shape']]
        self.assertGreater(len(lamps), 8)
        glow = self.night(scene)
        self.assertTrue(glow)
        for item in glow:
            self.assertTrue(item['decor'])
            self.assertEqual({str(m) for m in item['mats'].values()}, {'e2rf_lens_yellow'})
        pts = self.points(glow)
        # a lantern on the head of each lamp: within its half width of the lamp's foot, 7 m up
        for lamp in lamps:
            x, y, z = lamp['pos'][1], lamp['pos'][2], lamp['pos'][3]
            mine = [p for p in pts if abs(p[0] - x) < .3 and abs(p[1] - y) < .3]
            self.assertTrue(mine, (x, y))
            self.assertAlmostEqual(min(p[2] for p in mine) - z, 7.05, places=2)
            self.assertAlmostEqual(max(p[2] for p in mine) - z, 7.6, places=2)
        # nothing glows away from a lamp
        for p in pts:
            self.assertTrue(any(abs(p[0] - lamp['pos'][1]) < .3 and abs(p[1] - lamp['pos'][2]) < .3 for lamp in lamps), p)

    def test_no_lamps_no_lanterns_and_the_switch(self):
        self.assertEqual(self.night(self.near([street({'highway': 'residential'})], propSpacing=0)), [])
        lit = [street({'highway': 'secondary', 'lit': 'yes'})]
        self.assertEqual(self.night(self.near(lit, night=False)), [])

    def test_a_far_tiles_lit_streets_are_points_of_light(self):
        far = self.far([street({'highway': 'secondary'})])
        glow = self.night(far)
        self.assertTrue(glow)
        pts = self.points(glow)
        # one every 60 m of 460 m of street, 8 m over it, 3.4 m across: each light's points lie
        # within 1.7 m of its middle
        centres = []
        for x in sorted({round(p[0], 1) for p in pts}):
            if centres and x - centres[-1][-1] < 5:
                centres[-1].append(x)
            else:
                centres.append([x])
        centres = [(c[0] + c[-1]) / 2 for c in centres]
        self.assertTrue(6 <= len(centres) <= 9, centres)
        steps = [b - a for a, b in zip(centres, centres[1:])]
        self.assertTrue(all(abs(s - 60) < .2 for s in steps), steps)
        zs = [p[2] for p in pts]
        self.assertAlmostEqual((max(zs) + min(zs)) / 2, 20 + 8, delta=.6)
        self.assertAlmostEqual(max(zs) - min(zs), 3.4, delta=.01)
        self.assertEqual({str(m) for item in glow for m in item['mats'].values()}, {'e2rf_lens_yellow'})

    def test_which_streets_are_lit_from_afar(self):
        count = lambda tags, **options: len(self.points(self.night(self.far([street(tags)], **options))))
        self.assertGreater(count({'highway': 'residential', 'lit': 'yes'}), 0)
        self.assertGreater(count({'highway': 'primary'}), 0)
        self.assertEqual(count({'highway': 'residential'}), 0)            # a side street nobody mapped as lit
        self.assertEqual(count({'highway': 'primary', 'lit': 'no'}), 0)
        self.assertEqual(count({'highway': 'motorway'}), 0)               # an open motorway is dark unless mapped lit
        self.assertGreater(count({'highway': 'motorway', 'lit': 'yes'}), 0)
        # (a tunnel under flat ground is drawn as an open road, ROADS.span.open, and lit as one: a
        # tunnel's own lamps are its ceiling's, generator.lua ROADS.bore)
        # a far tile without its buildings (the player's layer off) has no lights either
        self.assertEqual(count({'highway': 'primary'}, farDecor=False), 0)
        self.assertEqual(count({'highway': 'primary'}, night=False), 0)
        # two streets' lights do not line up: each starts by its own id
        a = self.points(self.night(self.far([street({'highway': 'primary'}, rid='one')])))
        b = self.points(self.night(self.far([street({'highway': 'primary'}, rid='two')])))
        self.assertNotEqual(sorted(round(p[0], 1) for p in a), sorted(round(p[0], 1) for p in b))


class WiringTests(unittest.TestCase):
    """What the files say to each other about the night: read, not run (the world needs the game)."""

    def test_a_night_mesh_stays_an_object_of_its_own(self):
        shapes = (LUA / 'tileshapes.lua').read_text(encoding='utf8')
        self.assertRegex(shapes, r'if not meshes or it\.proxy or lens or it\.lens or it\.night or')
        world = (LUA / 'world.lua').read_text(encoding='utf8')
        self.assertIn('if it.night then LIMIT.night.add(obj) end', world)
        self.assertIn('LIMIT.night.step()', world)

    def test_night_is_between_dusk_and_dawn_of_the_games_clock(self):
        world = (LUA / 'world.lua').read_text(encoding='utf8')
        found = re.search(r'LIMIT\.night = \{from = ([\d.]+), to = ([\d.]+)', world)
        low, high = float(found.group(1)), float(found.group(2))
        # the game's time: 0 noon, .25 about sunset, .5 midnight, .75 about sunrise; a landing starts
        # at dawn (.757, world.lua LIMIT.DAWN), in daylight
        self.assertTrue(.25 < low < .27 and .73 < high < .757, (low, high))

    def test_every_level_names_its_lights(self):
        from lupa.luajit21 import LuaRuntime
        quality = LuaRuntime().execute((LUA / 'quality.lua').read_text(encoding='utf8'))
        lights = [level.lights for level in quality.LEVELS.values()]
        self.assertEqual(lights, sorted(lights))
        self.assertEqual(lights[0], 0)                                     # the lowest lights nothing
        self.assertTrue(all(isinstance(n, int) for n in lights))


if __name__ == '__main__':
    unittest.main()
