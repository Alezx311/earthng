"""Lanes carried over to the untagged sections of a road (fast_sources.infer_lanes)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fast_sources as fs
import numpy as np

KEY = fs.LANES_KEY
STEP = 0.01     # degrees of longitude a way: ~715 m at 50 N


def chain(tags_list, start=1, lon=30.0, lat=50.0, step=STEP):
    """Ways end to end along a parallel: {id: (tags, [(node, lon, lat), (node, lon, lat)])}."""
    roads = {}
    for k, tags in enumerate(tags_list):
        a, b = start * 1000 + k, start * 1000 + k + 1
        roads[start * 100 + k] = (dict(tags), [(a, lon + k * step, lat), (b, lon + (k + 1) * step, lat)])
    return roads


def lanes(roads):
    return [roads[w][0].get(KEY) for w in sorted(roads)]


class InferLanesTests(unittest.TestCase):
    def test_a_gap_between_two_tagged_stretches_takes_their_lanes(self):
        road = {'highway': 'primary', 'name': 'Проспект'}
        roads = chain([{**road, 'lanes': '4'}, road, road, {**road, 'lanes': '4'}])
        self.assertEqual(fs.infer_lanes(roads), 2)
        self.assertEqual(lanes(roads), [None, '4', '4', None])
        # the mapper's own tags are not touched
        self.assertEqual(roads[100][0]['lanes'], '4')

    def test_the_fewer_lanes_win_where_the_ends_differ(self):
        road = {'highway': 'secondary', 'ref': 'T-10-01'}
        roads = chain([{**road, 'lanes': '6'}, road, {**road, 'lanes:forward': '2', 'lanes:backward': '2'}])
        fs.infer_lanes(roads)
        self.assertEqual(lanes(roads), [None, '4', None])

    def test_a_long_untagged_road_keeps_its_default(self):
        road = {'highway': 'primary', 'name': 'Траса'}
        # ~715 m a way: five untagged ways are over LANE_GAP
        roads = chain([{**road, 'lanes': '4'}] + [road] * 5 + [{**road, 'lanes': '4'}])
        self.assertEqual(fs.infer_lanes(roads), 0)
        self.assertEqual(lanes(roads), [None] * 7)

    def test_a_short_tail_takes_the_lanes_before_it_and_a_long_one_does_not(self):
        road = {'highway': 'tertiary', 'name': 'Вулиця'}
        short = chain([{**road, 'lanes': '4'}, road], step=0.004)        # ~285 m
        fs.infer_lanes(short)
        self.assertEqual(lanes(short), [None, '4'])
        long = chain([{**road, 'lanes': '4'}, road])                     # ~715 m
        fs.infer_lanes(long)
        self.assertEqual(lanes(long), [None, None])

    def test_only_the_same_road_passes_its_lanes_on(self):
        a = {'highway': 'primary', 'name': 'Перша', 'lanes': '4'}
        for other in ({'highway': 'primary', 'name': 'Друга'},                       # another street
                      {'highway': 'secondary', 'name': 'Перша'},                     # another class
                      {'highway': 'primary', 'name': 'Перша', 'oneway': 'yes'},      # a carriageway of its own
                      {'highway': 'primary'},                                        # no name to go by
                      {'highway': 'primary', 'name': 'Перша', 'junction': 'roundabout'}):
            roads = chain([a, other, a], step=0.002)
            fs.infer_lanes(roads)
            self.assertIn(roads[101][0].get(KEY), (None, '2'), other)
            self.assertNotEqual(roads[101][0].get(KEY), '4', other)

    def test_a_fork_stops_the_line(self):
        road = {'highway': 'residential', 'name': 'Розвилка'}
        roads = chain([{**road, 'lanes': '4'}, road, {**road, 'lanes': '4'}], step=0.002)
        # a third way of the same street ends at the node between the first two
        roads[900] = (dict(road), [(1001, 30.002, 50.0), (9001, 30.002, 50.002)])
        fs.infer_lanes(roads)
        # the middle way is reached only from its far end now: a tail, short enough
        self.assertEqual(roads[101][0].get(KEY), '4')
        self.assertIsNone(roads[900][0].get(KEY))

    def test_a_ring_of_one_street_does_not_loop(self):
        road = {'highway': 'residential', 'name': 'Кільцева'}
        roads = {1: ({**road, 'lanes': '2'}, [(1, 30.0, 50.0), (2, 30.001, 50.0)]),
                 2: (dict(road), [(2, 30.001, 50.0), (3, 30.001, 50.001)]),
                 3: (dict(road), [(3, 30.001, 50.001), (1, 30.0, 50.0)])}
        fs.infer_lanes(roads)
        self.assertEqual([roads[w][0].get(KEY) for w in (2, 3)], ['2', '2'])

    def test_an_untagged_carriageway_of_a_main_road_is_two_lanes(self):
        roads = chain([{'highway': 'trunk', 'oneway': 'yes'}, {'highway': 'primary', 'oneway': 'yes'},
                       {'highway': 'secondary', 'oneway': 'yes'}, {'highway': 'primary'},
                       {'highway': 'primary', 'oneway': 'yes', 'lanes': '1'},
                       {'highway': 'primary', 'junction': 'roundabout'}, {'highway': 'trunk_link', 'oneway': 'yes'}])
        fs.infer_lanes(roads)
        self.assertEqual(lanes(roads), ['2', '2', None, None, None, None, None])

    def test_the_width_follows_the_carried_lanes_but_a_tag_wins(self):
        base = {'highway': 'primary', 'oneway': 'yes'}
        one = fs.road_width(base)
        self.assertEqual(one, 4.0 + .25 + .75)                              # a single lane and its shoulders
        self.assertEqual(fs.road_width({**base, KEY: '3'}), 3 * 3.5 + .25 + .75)
        self.assertEqual(fs.road_width({**base, KEY: '3', 'lanes': '2'}), 2 * 3.5 + .25 + .75)
        self.assertEqual(fs.road_width({**base, KEY: '3', 'width': '9'}), 9.0)
        two = {'highway': 'secondary', 'name': 'x'}
        self.assertEqual(fs.road_width({**two, KEY: '4'}), 4 * 3.25 + .5)

    def test_the_result_does_not_depend_on_the_order_of_the_ways(self):
        road = {'highway': 'primary', 'name': 'Проспект'}
        tags = [{**road, 'lanes': '6'}, road, road, {**road, 'lanes': '4'}, road, {**road, 'lanes': '2'}]
        first = chain(tags, step=0.003)
        fs.infer_lanes(first)
        second = dict(reversed(list(chain(tags, step=0.003).items())))
        fs.infer_lanes(second)
        self.assertEqual(lanes(first), lanes(second))
        self.assertEqual(lanes(first), [None, '4', '4', None, '2', None])


if __name__ == '__main__':
    unittest.main()


class SingleTrackTests(unittest.TestCase):
    PASS = (-5.70, 57.41)       # Bealach na Ba

    def width(self, tags, at=PASS):
        roads = chain([{'highway': 'unclassified', 'lanes': '1', **tags}], lon=at[0], lat=at[1])
        fs.single_tracks(roads)
        way, = roads.values()
        return fs.road_width(way[0])

    def test_one_lane_for_both_ways_is_a_single_track_in_the_british_isles(self):
        self.assertEqual(self.width({}), 3.5)
        self.assertEqual(self.width({'highway': 'residential'}), 4)
        self.assertEqual(self.width({}, at=(-9.5, 53.5)), 3.5)                   # Connemara
        self.assertEqual(self.width({'lanes': '', fs.LANES_KEY: '1'}), 3.5)      # carried over (infer_lanes)
        self.assertEqual(self.width({'est_width': '3'}), 3)
        self.assertEqual(self.width({'width': '2.9'}), 2.9)                      # the map's own width wins

    def test_elsewhere_only_with_passing_places(self):
        shared = self.width({}, at=(25.0, 58.5))
        self.assertGreater(shared, 4.5)
        self.assertEqual(self.width({}, at=(2.35, 48.85)), shared)
        self.assertEqual(self.width({'passing_places': 'yes'}, at=(7.0, 61.0)), 3.5)

    def test_other_roads_keep_their_width(self):
        for tags in ({'oneway': 'yes'}, {'lanes': '2'}, {'highway': 'service'}, {'junction': 'roundabout'}):
            tags = {'highway': 'unclassified', 'lanes': '1', **tags}
            self.assertEqual(self.width(tags), fs.road_width(dict(tags)), tags)


class InferWidthsTests(unittest.TestCase):
    """A main street's width read off the sidewalks either side (fast_sources.infer_widths)."""
    @staticmethod
    def street(tags, sides, lat=50.0, length=.004):
        """A way along a parallel, footways `sides` m north and south of it (m: negative is south)."""
        roads = {1: (dict(tags), [(1, 30.0, lat), (2, 30.0 + length, lat)])}
        walks = []
        for off in sides:
            dlat = off / 110540.
            walks.append((np.array([29.9995, 30.0005 + length]), np.array([lat + dlat, lat + dlat])))
        return roads, walks

    def test_the_sidewalks_either_side_give_a_main_streets_width(self):
        roads, feet = self.street({'highway': 'tertiary', 'lanes': '2', 'name': 'Прилужна'}, (6.8, -6.8))
        self.assertEqual(fs.infer_widths(roads, feet), 1)
        self.assertAlmostEqual(float(roads[1][0][fs.WIDTH_KEY]), 2 * (6.8 - fs.WIDTH_KERB), places=1)
        self.assertAlmostEqual(fs.road_width(roads[1][0]), 11.2, places=1)
        # a sidewalk behind a lawn says WIDTH_HALF at most; the class caps the whole
        roads, feet = self.street({'highway': 'tertiary', 'lanes': '2'}, (16, -15))
        fs.infer_widths(roads, feet)
        self.assertAlmostEqual(float(roads[1][0][fs.WIDTH_KEY]), 15, places=1)

    def test_no_width_without_both_sides_a_tag_or_a_gain(self):
        for tags, sides in (({'highway': 'tertiary'}, (6.8,)),                       # one side only
                            ({'highway': 'tertiary', 'width': '6'}, (6.8, -6.8)),    # the map's width wins
                            ({'highway': 'tertiary', 'lanes': '4'}, (6.8, -6.8)),    # four lanes say it already
                            ({'highway': 'tertiary', 'oneway': 'yes'}, (6.8, -6.8)),
                            ({'highway': 'residential'}, (6.8, -6.8)),               # not a main street
                            ({'highway': 'tertiary'}, (4.2, -4.2)),                  # 6 m: no more than its own
                            ({'highway': 'tertiary'}, (1.5, -1.5))):                 # the road's own footway
            roads, feet = self.street(tags, sides)
            self.assertEqual(fs.infer_widths(roads, feet), 0, (tags, sides))
            self.assertNotIn(fs.WIDTH_KEY, roads[1][0])
        # a crossing footway is no side
        roads, feet = self.street({'highway': 'tertiary'}, ())
        feet.append((np.array([30.002, 30.002]), np.array([49.9999, 50.0001])))
        self.assertEqual(fs.infer_widths(roads, feet), 0)
