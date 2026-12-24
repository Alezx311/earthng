"""tools/lidar_check.py: a right pack passes, and each thing it looks for fails it."""
from pathlib import Path
import sys
import unittest
import unittest.mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import lidar_check as check  # noqa: E402

LIFT = 20.


class Hill:
    """The scan of a slope of 5 % eastwards, unknown past x = `edge`."""

    def __init__(self, edge=1e9):
        self.edge = edge

    def at(self, x, y):
        return np.where(np.asarray(x) < self.edge, 50 + .05 * np.asarray(x), np.nan)


def cell(road=lambda x: 0., ground=0., tree=(200., 520.), **tags):
    nodes = [(x, y) for y in range(0, 1001, 10) for x in range(0, 1001, 10)]
    return {'terrain': {'rect': [0, 0, 1000, 1000], 'nx': 101, 'ny': 101, 'heights': [50 + .05 * x + LIFT + ground for x, _ in nodes]},
            'roads': [{'id': 'r', 'width': 8., 'tags': {'highway': 'primary', **tags},
                       'points': [[x, 500., 50 + .05 * x + LIFT + road(x)] for x in range(0, 1001, 20)]}],
            'points': [{'id': 't', 'kind': 'tree', 'pos': [*tree, 0.], 'tags': {'source': 'NRCan HRDEM'}}], 'buildings': []}


class LidarCheck(unittest.TestCase):
    def outside(self, source, scan=None):
        found = {'ground': [], 'road': [], 'grade': [], 'trees': 0, 'on_road': {}, 'buildings': 0, 'with_height': 0, 'known': 0, 'samples': 0, 'km': 0.}
        check.measure_cell(source, lambda points: np.array([p[:2] for p in points], float).T, scan or Hill(), LIFT, found)
        return check.verdict(found)

    def test_a_pack_like_the_scan_passes(self):
        self.assertEqual(self.outside(cell()), (True, []))

    def test_each_fault_is_named(self):
        self.assertEqual(self.outside(cell(ground=3.)), (False, ['ground_p90_m']))
        self.assertEqual(self.outside(cell(road=lambda x: 2.5)), (False, ['road_p90_m']))
        self.assertEqual(self.outside(cell(road=lambda x: 1.2 * np.sin(x / 32))), (False, ['grade_p90_pct']))
        self.assertEqual(self.outside(cell(tree=(200., 503.9))), (False, ['trees_on_roads']))
        self.assertEqual(self.outside(cell(tree=(200., 504.1))), (True, []))

    def test_a_bridge_stands_over_the_ground(self):
        self.assertEqual(self.outside(cell(road=lambda x: 8., bridge='yes')), (True, []))

    def test_a_dug_bed_is_no_fault_but_drowned_land_is(self):
        class Sea:
            def at(self, x, y):
                return np.full(np.shape(x), self.height)
        sea, bed = Sea(), cell()
        bed['roads'], bed['points'] = [], []
        bed['terrain']['heights'] = [LIFT - 7.] * 101 ** 2
        sea.height = -2.
        self.assertEqual(self.outside(bed, sea), (True, []))
        sea.height = 8.
        self.assertEqual(self.outside(bed, sea), (False, ['ground_p90_m']))
        # a lake over the sea, by its outline; the same hole without one
        bed['terrain']['heights'] = [LIFT + 40.] * 101 ** 2
        sea.height = 45.
        self.assertEqual(self.outside(bed, sea)[0], False)
        bed['areas'] = [{'kind': 'water', 'rings': [[[0, 0], [1000, 0], [1000, 1000], [0, 1000]]]}]
        self.assertEqual(self.outside(bed, sea), (True, []))

    def test_without_a_scan_it_does_not_say_right(self):
        self.assertEqual(self.outside(cell(), Hill(edge=300))[0], None)


if __name__ == '__main__':
    unittest.main()
