"""The stop lines painted at traffic lights."""
import unittest

import test_generator

STYLES = test_generator.SOURCE.parent / 'signstyle.lua'
PLAIN = {'highway': 'residential', 'lane_markings': 'no', 'sidewalk': 'no'}


class StopLineTests(unittest.TestCase):
    def setUp(self):
        self.h = test_generator.GeneratorTests()
        self.h.setUp()
        self.h.generator.setSignStyles(self.h.lua.execute(STYLES.read_text(encoding='utf8')))

    def bars(self, *points, tags=None, width=8, **opts):
        """Bars across the street along x at y = 250, which another crosses at x = 250: [x, y from, y to]"""
        tags = {**PLAIN, **(tags or {})}
        roads = [{'id': 'w', 'nodes': ['a', 'j'], 'width': width, 'tags': tags,
                  'points': [[50, 250, 10], [225, 250, 10], [230, 250, 10], [236, 250, 10], [250, 250, 10]]},
                 {'id': 'e', 'nodes': ['j', 'b'], 'width': width, 'tags': tags,
                  'points': [[250, 250, 10], [264, 250, 10], [450, 250, 10]]},
                 {'id': 's', 'nodes': ['c', 'j'], 'width': 8, 'tags': PLAIN, 'points': [[250, 50, 10], [250, 250, 10]]},
                 {'id': 'n', 'nodes': ['j', 'd'], 'width': 8, 'tags': PLAIN, 'points': [[250, 250, 10], [250, 450, 10]]}]
        opts = {'experimentalDetail': True, 'country': 'ukraine', **opts}
        scene = self.h.build([{'roads': roads, 'points': list(points)}], **opts)[0]
        found = {}
        for t in self.h.triangles(scene, 'e2rf_mark'):
            xs, ys = [p[0] for p in t], [p[1] for p in t]
            if .5 < max(xs) - min(xs) < .7 and max(abs(y - 250) for y in ys) < width / 2 + .1:
                (ax, ay, _), (bx, by, _), (cx, cy, _) = t
                bar = found.setdefault(round((min(xs) + max(xs)) / 2, 1), [[], 0])
                bar[0] += ys
                bar[1] += abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2
        for ys, area in found.values():
            self.assertAlmostEqual(area, (max(ys) - min(ys)) * .58, delta=.02, msg='one line without a gap')
        return [(x, round(min(ys), 1), round(max(ys), 1)) for x, (ys, _) in sorted(found.items())]

    @staticmethod
    def light(x, **tags):
        return {'id': 'light%d' % x, 'kind': 'signal', 'pos': [x, 250, 10], 'tags': {'highway': 'traffic_signals', **tags}}

    @staticmethod
    def crossing(x, **tags):
        return {'id': 'cross%d' % x, 'kind': 'crossing', 'pos': [x, 250, 10], 'tags': {'highway': 'crossing', **tags}}

    def test_a_junctions_light_stops_each_way_in_on_its_own_side(self):
        west, east = self.bars(self.light(250))
        self.assertLess(west[0], 246, 'before the side street')
        self.assertGreater(east[0], 254)
        self.assertAlmostEqual(250 - west[0], east[0] - 250, places=1)
        self.assertEqual((west[1:], east[1:]), ((246, 250), (250, 254)), 'who drives on the right')
        west, east = self.bars(self.light(250), leftHand=True)
        self.assertEqual((west[1:], east[1:]), ((250, 254), (246, 250)), 'who drives on the left')

    def test_a_light_on_the_way_stops_only_who_drives_at_the_junction(self):
        [line] = self.bars(self.light(230))
        self.assertAlmostEqual(line[0], 227, places=1)
        self.assertEqual(line[1:], (246, 250))
        self.assertEqual(self.bars(self.light(230, **{'traffic_signals:direction': 'backward'}))[0][1:], (250, 254))

    def test_the_line_goes_before_the_crossing(self):
        # the crossing's stripes run from 3 / 2 m before its node; 1.2 m clear and half the bar
        for points in ((self.light(230), self.crossing(230)), (self.light(236), self.crossing(230)),
                       (self.crossing(230, crossing='traffic_signals'), self.crossing(264, crossing='traffic_signals'))):
            line = self.bars(*points)[0]
            self.assertAlmostEqual(line[0], 230 - 1.5 - 1.2 - .2, delta=.15)
        # one well past the light moves nothing
        [line] = self.bars(self.light(225), self.crossing(236))
        self.assertAlmostEqual(line[0], 222, places=1)

    def test_it_spans_the_lanes_that_drive_at_the_light(self):
        three = {'lanes': '3', 'lanes:forward': '2', 'lanes:backward': '1'}
        [line] = self.bars(self.light(230), tags=three, width=12)
        self.assertEqual(line[1:], (244, 252))
        [line] = self.bars(self.light(230), tags={'oneway': 'yes'})
        self.assertEqual(line[1:], (246, 254))

    def test_no_line_without_its_light(self):
        self.assertEqual(self.bars(self.crossing(230)), [])
        self.assertEqual(self.bars(self.light(250), realStyle=False), [], 'the old look')
        self.assertEqual(self.bars(self.light(250), experimentalDetail=False), [], 'no lights stand there')


if __name__ == '__main__':
    unittest.main()
