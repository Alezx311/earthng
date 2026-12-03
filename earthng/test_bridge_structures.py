"""Bridge structures (generator.lua ROADS.structures): bridge:structure drawn from the way's own geometry."""
import math
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

SOURCE = Path(__file__).resolve().parents[1] / 'mod/lua/ge/extensions/e2r/generator.lua'
LIFT = .1                   # a road's asphalt over its pack height
DECK = 20 + LIFT
STEEL, CABLE, WALL = 'e2rf_bridge_steel', 'e2rf_bridge_cable', 'e2rf_fence_wall'
FLAT = {'rect': [0, 0, 1000, 500], 'nx': 3, 'ny': 2, 'heights': [0.] * 6}


def line(x0, y0, x1, y1, z=20):
    n = math.ceil(math.hypot(x1 - x0, y1 - y0) / 20)
    return [[x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, z] for k in range(n + 1)]


def bridge(structure=None, x0=50, x1=450, y=250, way='b', width=8, **tags):
    t = {'highway': 'primary', 'bridge': 'yes', 'layer': '1', 'sidewalk': 'no', **tags}
    if structure:
        t['bridge:structure'] = structure
    return {'id': way, 'nodes': [way + 'a', way + 'b'], 'width': width, 'tags': t, 'points': line(x0, y, x1, y)}


class StructureTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.generator = self.lua.execute(SOURCE.read_text(encoding='utf8'))

    def table(self, value):
        if isinstance(value, dict):
            return self.lua.table_from({k: self.table(v) for k, v in value.items()})
        if isinstance(value, list):
            return self.lua.table_from([self.table(v) for v in value])
        return value

    def build(self, roads, i=0, far=False):
        options = {'relief': False, 'tune': {'lanes': 0, 'crown': 0, 'ruts': 0}}
        if far:
            options['far'] = True
        built = self.generator.build(self.table([{'roads': roads, 'terrain': FLAT}]), i, 0, self.table(options))
        return built[2] if far and len(built) > 2 and built[2] else built[1]

    def triangles(self, manifest, material):
        for item in manifest['items'].values():
            for mesh in (item['meshes'] or self.lua.table()).values():
                if mesh.material == material:
                    for k in range(1, len(mesh.faces) + 1, 3):
                        yield [[mesh.verts[mesh.faces[n].v + 1].x + item.pos[1], mesh.verts[mesh.faces[n].v + 1].y + item.pos[2],
                                mesh.verts[mesh.faces[n].v + 1].z + item.pos[3]] for n in range(k, k + 3)]

    def members(self, scene):
        return list(self.triangles(scene, STEEL)) + list(self.triangles(scene, CABLE))

    def piers(self, scene, x0=60, x1=440):
        """The concrete standing on the ground inside (x0, x1): piers and towers' legs."""
        return [t for t in self.triangles(scene, WALL) if min(p[2] for p in t) < 5 and x0 < sum(p[0] for p in t) / 3 < x1]

    def test_a_level_span_is_a_tied_arch_over_its_deck_and_no_pier_stands_under_it(self):
        plain = self.build([bridge()])
        self.assertTrue(self.piers(plain))                       # a slab stands on piers
        self.assertFalse(self.members(plain))
        scene = self.build([bridge('arch', x0=190, x1=310)])
        steel = list(self.triangles(scene, STEEL))
        self.assertTrue(steel)
        top = max(p[2] for t in steel for p in t)
        rib = 120 / 70
        self.assertAlmostEqual(top, DECK + 120 / 6.5 + rib, delta=.3)   # the crown, a rib's depth over it
        crown = [p for t in steel for p in t if p[2] > top - 3]
        self.assertTrue(all(abs(p[0] - 250) < 30 for p in crown))
        self.assertFalse(self.piers(scene, 200, 300))
        self.assertTrue(list(self.triangles(scene, CABLE)))      # hangers

    def test_a_long_arch_is_a_row_of_concrete_arches_on_piers(self):
        # Kyiv's Metro bridge: 683 m, arches under its deck; 400 m make four arches of 100 m
        scene = self.build([bridge('arch')])
        self.assertFalse(self.members(scene))
        legs = sorted({round(sum(p[0] for p in t) / 3 / 10) * 10 for t in self.piers(scene)})
        self.assertEqual(legs, [150, 250, 350])
        # a pier up to the springings 100 / 8 m under the soffit (the 1.5 m girder and 0.3 m)
        self.assertAlmostEqual(max(p[2] for t in self.piers(scene) for p in t), DECK - 1.8 - 12.5 + .05, delta=.05)
        # the ring's spandrel columns up to the soffit
        columns = [t for t in self.triangles(scene, WALL) if min(p[2] for p in t) > 6 and max(p[2] for p in t) < DECK - 1
                   and abs(sum(p[0] for p in t) / 3 - 200) < 20 and max(p[2] for p in t) - min(p[2] for p in t) > 2]
        self.assertTrue(columns)

    def test_a_short_arch_carries_its_road_on_its_back(self):
        scene = self.build([bridge('arch', x0=220, x1=260)])
        self.assertFalse(list(self.triangles(scene, STEEL)))
        walls = [t for t in self.triangles(scene, WALL) if all(219 < p[0] < 261 and abs(p[1] - 250) < 4.5 and p[2] > 5 for p in t)]
        lows = [min(p[2] for p in t) for t in walls]
        # the intrados: an eighth of the span under the soffit (a primary road's 1.5 m girder) at its
        # springings, its crown 0.3 m under the soffit
        self.assertAlmostEqual(min(lows), DECK - 1.5 - .3 - 40 / 8, delta=.2)
        crown = [min(p[2] for p in t) for t in walls if all(abs(p[0] - 240) < 3 for p in t)]
        self.assertAlmostEqual(min(crown), DECK - 1.5 - .3, delta=.2)
        self.assertFalse(self.piers(scene, 222, 258))

    def test_nothing_of_a_structure_stands_in_the_traffic(self):
        for structure, x0, x1 in (('arch', 50, 450), ('truss', 50, 450), ('truss', 230, 260), ('cable-stayed', 100, 400),
                                  ('suspension', 50, 450), ('arch', 220, 260)):
            scene = self.build([bridge(structure, x0=x0, x1=x1)])
            for t in self.members(scene) + list(self.triangles(scene, WALL)):
                cx, cy, cz = (sum(p[k] for p in t) / 3 for k in range(3))
                # the parapet's kerb wall stands on the deck's outer 0.3 m (ROADS.deck.thick)
                if x0 + 1 < cx < x1 - 1 and abs(cy - 250) < 4 - .4:
                    self.assertFalse(DECK + .05 < cz < DECK + 5.6, (structure, x0, x1, t))

    def test_a_member_across_a_seam_is_two_halves_that_meet(self):
        def area(t):
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t
            ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
            return math.sqrt((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2) / 2
        for structure in ('arch', 'truss', 'cable-stayed', 'suspension'):
            road = bridge(structure, x0=300, x1=700)
            west, east = self.build([road], 0), self.build([road], 1)
            whole = self.build([bridge(structure, x0=50, x1=450)], 0)
            for material in (STEEL, CABLE, WALL):
                w, e = list(self.triangles(west, material)), list(self.triangles(east, material))
                self.assertTrue(all(p[0] <= 500 + 1e-6 for t in w for p in t), (structure, material))
                self.assertTrue(all(p[0] >= 500 - 1e-6 for t in e for p in t), (structure, material))
                # nothing lost or drawn twice: the halves come to what one tile drawing all of it draws
                self.assertAlmostEqual(sum(map(area, w)) + sum(map(area, e)), sum(map(area, self.triangles(whole, material))),
                                       delta=1e-3 * max(1, sum(map(area, w)) + sum(map(area, e))), msg=(structure, material))

    def test_a_pier_on_a_seam_is_drawn_whole(self):
        # a plain deck from 300 to 700 m has a pier at 500 m, on the seam: the faces are clipped to the
        # tile, and the tile its centre stands in drew half of it while the other did not draw it at all
        def area(t):
            (ax, ay, az), (bx, by, bz), (cx, cy, cz) = t
            ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
            return math.sqrt((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2) / 2
        road = bridge(x0=300, x1=700)
        halves = [self.piers(self.build([road], i), 0, 1000) for i in (0, 1)]
        self.assertTrue([t for t in halves[1] if min(p[0] for p in t) < 500 - .5])
        whole = self.piers(self.build([bridge(x0=50, x1=450)], 0), 0, 1000)
        self.assertAlmostEqual(sum(map(area, halves[0] + halves[1])), sum(map(area, whole)), delta=.01)

    def test_a_twin_deck_is_inside_one_structure(self):
        scene = self.build([bridge('arch', x0=190, x1=310, way='n', y=262), bridge('arch', x0=190, x1=310, way='s', y=250)])
        steel = list(self.triangles(scene, STEEL))
        ys = [p[1] for t in steel for p in t]
        self.assertLess(min(ys), 250 - 4 - .3)
        self.assertGreater(max(ys), 262 + 4 + .3)
        # one arch, not two: its ribs (narrow across, high over the decks) stand outside the pair only
        ribs = {round(sum(p[1] for p in t) / 3) for t in steel
                if min(p[2] for p in t) > DECK + 10 and max(p[1] for p in t) - min(p[1] for p in t) < 4}
        self.assertTrue(ribs)
        self.assertFalse([y for y in ribs if 246 < y < 266], ribs)

    def test_a_long_truss_stands_on_piers_at_its_joints(self):
        scene = self.build([bridge('truss')])
        steel = list(self.triangles(scene, STEEL))
        self.assertAlmostEqual(max(p[2] for t in steel for p in t), DECK + 100 / 8, delta=1)
        legs = sorted({round(sum(p[0] for p in t) / 3 / 10) * 10 for t in self.piers(scene)})
        self.assertEqual(legs, [150, 250, 350])

    def test_towers_rise_over_the_deck_and_the_cable_hangs_low_at_mid_span(self):
        # 300 m: a main span of 90 m on one pylon 0.38 of it over the deck, the span round the middle
        stayed = self.build([bridge('cable-stayed', x0=100, x1=400)])
        towers = self.piers(stayed, 200, 300)
        self.assertTrue(towers)
        self.assertTrue(all(abs(sum(p[0] for p in t) / 3 - 205) < 5 for t in towers))
        self.assertAlmostEqual(max(p[2] for t in towers for p in t), DECK + 90 * .38, delta=.5)
        stays = list(self.triangles(stayed, CABLE))
        self.assertGreater(len(stays), 20)
        suspension = self.build([bridge('suspension')])
        legs = self.piers(suspension)
        main = 400 * (1 - 2 * .35 / 1.7)
        self.assertAlmostEqual(max(p[2] for t in legs for p in t), DECK + max(15, main / 9), delta=.5)
        mid = [p for t in self.triangles(suspension, CABLE) for p in t if abs(p[0] - 250) < 6 and p[2] > DECK + 1]
        self.assertAlmostEqual(min(p[2] for p in mid), DECK + 3 - 1, delta=1.2)

    def test_a_long_cable_stayed_way_has_one_pylon_by_its_crest(self):
        # 900 m with its crest at 650 m (over the channel): a main span of 270 m round the crest,
        # the pylon at its end on the longer side, 0.38 of it over the deck
        def z(x):
            return 20 + 6 * max(0, 1 - abs(x - 650) / 200)
        points = [[x, 250, z(x)] for x in range(50, 951, 20)]
        road = {'id': 'p', 'nodes': ['pa', 'pb'], 'width': 8, 'points': points,
                'tags': {'highway': 'trunk', 'bridge': 'yes', 'layer': '1', 'sidewalk': 'no', 'bridge:structure': 'cable-stayed'}}
        legs = [t for i in (0, 1) for t in self.piers(self.build([road], i), 0, 1000)
                if max(p[2] for p in t) > 60]
        self.assertTrue(legs)
        self.assertTrue(all(abs(sum(p[0] for p in t) / 3 - 515) < 8 for t in legs), sorted({round(sum(p[0] for p in t) / 3) for t in legs}))
        self.assertAlmostEqual(max(p[2] for t in legs for p in t), z(515) + LIFT + 270 * .38, delta=1)

    def test_a_far_tile_draws_the_structure_without_its_hangers(self):
        near = self.build([bridge('arch', x0=190, x1=310)])
        far = self.build([bridge('arch', x0=190, x1=310)], far=True)
        self.assertTrue(list(self.triangles(far, STEEL)))
        self.assertTrue(list(self.triangles(near, CABLE)))
        self.assertFalse(list(self.triangles(far, CABLE)))


if __name__ == '__main__':
    unittest.main()
