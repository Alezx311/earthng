"""Street parking (ROADS.streetParking, options.experimentalDetail): bays where the road's tags say."""
import math
import unittest

import test_generator


class StreetParkingTests(unittest.TestCase):
    def setUp(self):
        self.h = test_generator.GeneratorTests()
        self.h.setUp()

    def bays(self, tags, width=12, points=(), **opts):
        road = {'id': 'street', 'nodes': ['a', 'b'], 'width': width, 'tags': {'highway': 'residential', **tags},
                'points': [[0, 250, 10], [500, 250, 10]]}
        opts.setdefault('experimentalDetail', True)
        scene = self.h.build([{'roads': [road], 'points': list(points)}], 0, 0, terrainStep=100, maxTrees=0,
                             maxGrass=0, propSpacing=0, parkedCars=8, **opts)[1]
        return [tuple(b.values()) for b in (scene['parking'] or {}).values()]

    def test_off_by_default_and_only_where_tagged(self):
        self.assertEqual(self.bays({'parking:right': 'lane'}, experimentalDetail=False), [])
        self.assertEqual(self.bays({}), [])
        self.assertEqual(self.bays({'parking:both': 'no'}), [])
        self.assertEqual(self.bays({'parking:both': 'separate'}), [])

    def test_parked_cars_off_leaves_no_model_in_the_bays(self):
        # (issue #83: the setting took away the game's cars, the models in 70 % of the bays stayed)
        road = {'id': 'street', 'nodes': ['a', 'b'], 'width': 12, 'tags': {'highway': 'residential', 'parking:both': 'lane'},
                'points': [[0, 250, 10], [500, 250, 10]]}
        lot = {'id': 'lot', 'kind': 'parking', 'tags': {'amenity': 'parking'}, 'rings': [[[100, 300], [200, 300], [200, 380], [100, 380]]]}

        def cars(n):
            shapes = self.h.lua.table('art/shapes/e2r/a_parked_car.dae')
            scene = self.h.build([{'roads': [road], 'areas': [lot], 'points': []}], 0, 0, terrainStep=100, maxTrees=0, maxGrass=0,
                                 propSpacing=0, parkedCars=n, experimentalDetail=True, parkedShapes=shapes)[1]
            return sum(1 for item in scene['items'].values() if '_pk_' in str(item['name'])), len(scene['parking'] or {})
        models, bays = cars(8)
        self.assertGreater(models, 60)
        off, free = cars(0)
        self.assertEqual(off, 0)
        self.assertGreaterEqual(free, bays)

    def test_no_car_stands_at_a_level_crossing(self):
        point = {'id': 'x', 'kind': 'level_crossing', 'tags': {}, 'pos': [250, 250, 10]}
        near = lambda **o: min(abs(b[0] - 250) for b in self.bays({'parking:both': 'lane'}, points=[point], **o))
        self.assertGreater(near(), 17.2)               # 15 m from the rail to the car's end
        self.assertLess(near(), 24)
        self.assertLess(near(realStyle=False), 6)

    def test_a_parking_lane_on_the_right_edge_facing_the_traffic(self):
        bays = self.bays({'parking:right': 'lane'})
        self.assertGreater(len(bays), 60)
        for x, y, z, yaw in bays:
            # the right of the point order (south), inside the 12 m carriageway at its edge
            self.assertAlmostEqual(y, 250 - (6 - .95 - .1), places=3)
            self.assertAlmostEqual(math.cos(yaw), 1, places=6)
            self.assertAlmostEqual(z, 10 + .1, places=3)          # on the road's surface
        xs = sorted(b[0] for b in bays)
        self.assertAlmostEqual(xs[1] - xs[0], 6, places=3)

    def test_where_traffic_keeps_left_the_cars_face_the_traffic_of_their_side(self):
        bays = self.bays({'parking:left': 'lane'}, leftHand=True)
        self.assertTrue(bays)
        self.assertTrue(all(math.cos(yaw) > .99 for *_, yaw in bays), 'the left of the point order runs with it')
        bays = self.bays({'parking:right': 'lane'}, leftHand=True)
        self.assertTrue(all(math.cos(yaw) < -.99 for *_, yaw in bays))

    def test_astride_the_curb_where_the_moving_lanes_need_the_width(self):
        narrow = self.bays({'parking:both': 'lane'}, width=7)
        self.assertEqual(sorted({round(b[1], 2) for b in narrow}), [246.45, 253.55])
        self.assertEqual(self.bays({'parking:both': 'lane', 'parking:both:orientation': 'diagonal'}, width=7), [])
        wide = self.bays({'parking:both': 'lane'}, width=10)
        self.assertEqual(sorted({round(b[1], 2) for b in wide}), [246.05, 253.95])

    def test_cars_astride_the_kerb_leave_a_way_through(self):
        # (19.12, the user: parked cars must not block a yard's way) two rows astride the kerbs of a
        # 6 m street leave 4.2 m, ROADS.PARK.pass: they stay; of a 5 m one 3.2: they stand beside it
        six = self.bays({'parking:both': 'half_on_kerb', 'width': '6'}, width=6)
        self.assertEqual(sorted({round(b[1], 2) for b in six}), [246.95, 253.05])
        five = self.bays({'parking:both': 'half_on_kerb', 'width': '5'}, width=5)
        self.assertEqual(sorted({round(b[1], 2) for b in five}), [246.3, 253.7])

    def test_beside_the_road_on_the_left_and_the_older_scheme(self):
        side = self.bays({'parking:left': 'street_side', 'parking:left:orientation': 'perpendicular'})
        self.assertTrue(side)
        for x, y, z, yaw in side:
            self.assertAlmostEqual(y, 250 + 6 + .25 + 2.5, places=3)
            self.assertAlmostEqual(abs(math.sin(yaw)), 1, places=6)
        old = self.bays({'parking:lane:both': 'parallel', 'parking:lane:both:parallel': 'on_street'})
        self.assertEqual(sorted({round(b[1], 2) for b in old}), [245.05, 254.95])
        # the left row faces the other way on a two-way street
        left = [b for b in old if b[1] > 250]
        self.assertAlmostEqual(math.cos(left[0][3]), -1, places=6)

    def test_no_bays_along_the_turn_lanes_before_the_end(self):
        bays = self.bays({'parking:right': 'lane', 'turn:lanes:forward': 'left|right', 'lanes': '3'})
        self.assertTrue(bays)
        self.assertLess(max(b[0] for b in bays), 500 - 40 - 6 + 1e-6)
        left = self.bays({'parking:left': 'lane', 'turn:lanes:forward': 'left|right', 'lanes': '3'})
        self.assertGreater(max(b[0] for b in left), 480)       # the other side is not a turn lane

    def test_bays_keep_off_crossings_and_stops(self):
        points = [{'id': 'c', 'kind': 'crossing', 'tags': {'highway': 'crossing'}, 'pos': [200, 250, 10]},
                  {'id': 's', 'kind': 'stop', 'tags': {'highway': 'bus_stop'}, 'pos': [350, 244, 10]}]
        bays = self.bays({'parking:right': 'lane'}, points=points)
        self.assertTrue(bays)
        for x, y, *_ in bays:
            self.assertGreater(math.hypot(x - 200, y - 250), 10)     # PDR 15.9: 10 m of a crossing
            self.assertGreater(math.hypot(x - 350, y - 244), 30)     # and 30 m of a stop

    def test_bays_keep_off_a_side_street_joining_in_the_middle(self):
        road = {'id': 'street', 'nodes': ['a', 'm', 'b'], 'width': 12,
                'tags': {'highway': 'residential', 'parking:right': 'lane'},
                'points': [[0, 250, 10], [250, 250, 10], [500, 250, 10]]}
        side = {'id': 'side', 'nodes': ['m', 'c'], 'width': 7, 'tags': {'highway': 'residential'},
                'points': [[250, 250, 10], [250, 100, 10]]}
        drive = {'id': 'drive', 'nodes': ['d', 'e'], 'width': 4, 'tags': {'highway': 'service'},
                 'points': [[400, 250, 10], [400, 200, 10]]}
        road['points'].insert(2, [400, 250, 10])
        scene = self.h.build([{'roads': [road, side, drive], 'points': []}], 0, 0, terrainStep=100, maxTrees=0,
                             maxGrass=0, propSpacing=0, parkedCars=8, experimentalDetail=True)[1]
        bays = [tuple(b.values()) for b in (scene['parking'] or {}).values()]
        self.assertTrue(bays)
        self.assertTrue(all(abs(x - 250) > 10 for x, *_ in bays), 'a junction mid-way: 10 m of its edge')
        self.assertTrue(all(abs(x - 400) > 3 for x, *_ in bays), "a drive's mouth stays open")
        self.assertTrue(any(abs(x - 400) < 12 for x, *_ in bays), 'but not the 10 m of a junction')


if __name__ == '__main__':
    unittest.main()
