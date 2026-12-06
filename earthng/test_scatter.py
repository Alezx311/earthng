"""30.11: places furnished by rule (generator.lua YARD.scatter): pitches by their sport,
cemeteries, mown fields, hedges and piers, each thing a recipe of primitives or a stock shape;
needs lupa.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_scatter.py"
"""
import math
import unittest

import test_generator as tg

FLAT = {'rect': [-500, -500, 1500, 1500], 'nx': 2, 'ny': 2, 'heights': [20] * 4}
GROUND = 20.04      # where a thing stands on that land: the generator lifts the ground 4 cm


def box(x0, y0, x1, y1):
    return [[[x0, y0, 0], [x1, y0, 0], [x1, y1, 0], [x0, y1, 0]]]


class ScatterTests(unittest.TestCase):
    def setUp(self):
        self.g = tg.GeneratorTests('test_road_centre_clears_conflicting_buildings_only')
        self.g.setUp()

    def build(self, cell, i=0, j=0, **options):
        cell = dict(cell, terrain=FLAT)
        options.setdefault('propSpacing', 12)
        scene = self.g.build([cell], i, j, terrainStep=100, maxTrees=0, maxGrass=0, **options)[1]
        report = scene['scatter']
        # (a Lua table of names has no length: it is not empty because it is falsy)
        return scene, {} if report is None else {key: report[key] for key in report.keys()}

    def yard(self, scene, where=None):
        triangles = list(self.g.triangles(scene, 'e2rf_yard'))
        if where:
            triangles = [t for t in triangles if all(where(p) for p in t)]
        return triangles

    def statics(self, scene, kind):
        return [item for item in scene['items'].values() if item['streetKind'] == kind]

    def test_a_football_pitch_has_a_goal_at_each_end_and_its_lines(self):
        pitch = {'id': 'p1', 'kind': 'meadow', 'tags': {'leisure': 'pitch', 'sport': 'soccer'}, 'rings': box(200, 200, 300, 264)}
        scene, done = self.build({'areas': [pitch]})
        self.assertEqual(done, {'pitch': 2})
        # the crossbars: 2.44 m up, 7.32 m wide, one near each end line, inside the pitch
        high = self.yard(scene, lambda p: p[2] > GROUND + 2.3)
        xs = sorted({round(p[0]) for t in high for p in t})
        self.assertTrue(xs and xs[0] in (200, 201, 202) and xs[-1] in (298, 299, 300), xs)
        ys = [p[1] for t in high for p in t]
        self.assertAlmostEqual(max(ys) - min(ys), 7.32 + .12, delta=.2)
        self.assertAlmostEqual((max(ys) + min(ys)) / 2, 232, delta=.2)          # in the middle of the end line
        # the lines lie on the ground: the outline and the halfway line
        flat = self.yard(scene, lambda p: abs(p[2] - (GROUND + .035)) < .001)
        self.assertGreater(len(flat), 40)
        mid = [t for t in flat if all(abs(p[0] - 250) < .2 for p in t)]
        self.assertTrue(mid)
        # the stays behind a goal are outside the field of play
        self.assertLess(min(p[0] for t in self.yard(scene) for p in t), 201)

    def test_the_sport_says_what_stands_on_a_court(self):
        def court(sport, x0=200, y0=200, x1=228, y1=215, **more):
            tags = {'leisure': 'pitch', **({'sport': sport} if sport else {}), **more}
            return {'id': 'c-' + str(sport), 'kind': 'paved', 'tags': tags, 'rings': box(x0, y0, x1, y1)}
        scene, done = self.build({'areas': [court('basketball')]})
        self.assertEqual(done, {'pitch': 2})
        boards = self.yard(scene, lambda p: 22.9 - .01 <= p[2] <= 23.95 + .01 and abs(p[1] - 207.5) < 1)
        self.assertTrue(boards)                                               # a board 2.9-3.95 m up at each end
        self.assertEqual({round(min(p[0] for p in t)) > 214 for t in boards}, {True, False})
        scene, done = self.build({'areas': [court('tennis', 200, 200, 236, 218)]})
        self.assertEqual(done, {'pitch': 1})
        net = self.yard(scene, lambda p: abs(p[0] - 218) < .1 and p[2] > 20.05)
        self.assertTrue(net)                                                  # across the middle
        self.assertLess(max(p[2] for t in net for p in t), 20 + 1.3)
        scene, done = self.build({'areas': [court('volleyball')]})
        top = max(p[2] for t in self.yard(scene, lambda p: abs(p[0] - 214) < .1) for p in t)
        self.assertGreater(top, 20 + 2.2)
        # a sport nobody plays with goals or a net, a tiny court without a sport, a shape that is
        # not a court: left as the ground they are
        for area in (court('skateboard'), court(None, 200, 200, 215, 212), court('chess')):
            self.assertEqual(self.build({'areas': [area]})[1], {})
        ell = {'id': 'ell', 'kind': 'meadow', 'tags': {'leisure': 'pitch', 'sport': 'soccer'},
               'rings': [[[200, 200, 0], [300, 200, 0], [300, 220, 0], [220, 220, 0], [220, 300, 0], [200, 300, 0]]]}
        self.assertEqual(self.build({'areas': [ell]})[1], {})
        # a kickabout pitch without a sport takes small goals
        scene, done = self.build({'areas': [court(None, 200, 200, 245, 228)]})
        self.assertEqual(done, {'pitch': 2})
        high = self.yard(scene, lambda p: p[2] > 21.5)
        ys = [p[1] for t in high for p in t]
        self.assertLess(max(ys) - min(ys), 7.32 * .5)

    def test_a_pitch_across_two_tiles_is_whole(self):
        # a tile's mesh is cut at its edge: each tile draws the pitch and keeps its own part
        pitch = {'id': 'edge', 'kind': 'meadow', 'tags': {'leisure': 'pitch', 'sport': 'soccer'}, 'rings': box(450, 200, 560, 268)}
        west, done_west = self.build({'areas': [pitch]}, 0, 0)
        east, done_east = self.build({'areas': [pitch]}, 1, 0)
        self.assertEqual((done_west, done_east), ({'pitch': 2}, {'pitch': 2}))
        west_x = [p[0] for t in self.yard(west) for p in t]
        east_x = [p[0] for t in self.yard(east) for p in t]
        self.assertLess(min(west_x), 452)                                      # the west goal
        self.assertLessEqual(max(west_x), 500 + .001)
        self.assertGreaterEqual(min(east_x), 500 - .001)
        self.assertGreater(max(east_x), 558)                                   # the east goal
        # the touchlines meet at the edge
        line = lambda xs_scene: sorted(round(p[0], 2) for t in self.yard(xs_scene, lambda p: abs(p[2] - (GROUND + .035)) < .001) for p in t)
        self.assertEqual(line(west)[-1], 500)
        self.assertEqual(line(east)[0], 500)

    def test_a_pitch_that_comes_in_pieces_is_one_pitch(self):
        # a tile reads its own cells and a pad of the ones beside it, and a pack cuts an area at a
        # cell's edge: the whole pitch from one cell, a sliver of the same id from the cell beside
        tags = {'leisure': 'pitch', 'sport': 'soccer'}
        whole = {'id': 'p1', 'kind': 'meadow', 'tags': tags, 'rings': box(200, 200, 300, 264)}
        sliver = {'id': 'p1', 'kind': 'meadow', 'tags': tags, 'rings': box(290, 200, 300, 264)}
        one = self.build({'areas': [whole]})
        both = self.build({'areas': [whole, sliver]})
        self.assertEqual(both[1], {'pitch': 2})
        key = lambda scene: sorted((round(p[0], 2), round(p[1], 2), round(p[2], 2)) for t in self.yard(scene) for p in t)
        self.assertEqual(key(one[0]), key(both[0]))
        # (of two areas with one id the generator keeps the first: the whole, read from the tile's own cell)
        # two halves the pack cut round another area ('id:cover:n'), each longer across than along,
        # are the same court as the whole
        halves = [dict(whole, id='p1:cover:0', rings=box(200, 200, 250, 264)),
                  dict(whole, id='p1:cover:1', rings=box(250, 200, 300, 264))]
        cut = self.build({'areas': halves})
        self.assertEqual(cut[1], {'pitch': 2})
        self.assertEqual(key(one[0]), key(cut[0]))

    def test_a_pitch_running_past_what_the_tile_has_read_keeps_its_middle_bare(self):
        # 40 m past the tile's edge is all a tile knows of a pitch: the tile beside would lay the
        # halfway line of what it knows elsewhere, so neither lays it; each end is furnished by its tile
        tags = {'leisure': 'pitch', 'sport': 'soccer'}
        known = {'id': 'long', 'kind': 'meadow', 'tags': tags, 'rings': box(430, 200, 540, 264)}    # cut at the pad
        scene, done = self.build({'areas': [known]})
        flat = self.yard(scene, lambda p: abs(p[2] - (GROUND + .035)) < .001)
        self.assertTrue(flat)                                                 # the outline
        middle = [t for t in flat if all(abs(p[0] - 485) < .3 for p in t)]
        self.assertEqual(middle, [])
        self.assertTrue(self.yard(scene, lambda p: p[2] > GROUND + 2.3))      # the goal at its end here

    def test_a_cemetery_read_from_two_cells_has_each_grave_once(self):
        tags = {'landuse': 'cemetery'}
        whole = {'id': 'c1', 'kind': 'park', 'tags': tags, 'rings': box(100, 100, 200, 180)}
        again = {'id': 'c1', 'kind': 'park', 'tags': tags, 'rings': box(150, 100, 200, 180)}
        one = self.build({'areas': [whole]})
        both = self.build({'areas': [whole, again]})
        self.assertEqual(one[1], both[1])
        self.assertEqual(len(self.yard(one[0])), len(self.yard(both[0])))

    def test_a_cemetery_is_the_same_graves_in_every_tile_that_holds_a_part_of_it(self):
        yard = {'id': 'cem', 'kind': 'park', 'tags': {'landuse': 'cemetery'}, 'rings': box(380, 100, 620, 300)}
        left, done_left = self.build({'areas': [yard]}, 0, 0)
        right, done_right = self.build({'areas': [yard]}, 1, 0)
        self.assertGreater(done_left['graves'], 200)
        self.assertGreater(done_right['graves'], 200)
        # about one a lattice cell (3.6 x 2.4 m) of the part, less the edge and the share left out
        self.assertLess(done_left['graves'], 120 * 200 / (3.6 * 2.4))
        # each tile keeps its own side, cut at the edge
        self.assertLessEqual(max(p[0] for t in self.yard(left) for p in t), 500 + .001)
        self.assertGreaterEqual(min(p[0] for t in self.yard(right) for p in t), 500 - .001)
        # the same ground again is the same graves; another cemetery is not
        again, _ = self.build({'areas': [yard]}, 0, 0)
        key = lambda scene: sorted((round(p[0], 2), round(p[1], 2), round(p[2], 2)) for t in self.yard(scene) for p in t)
        self.assertEqual(key(left), key(again))
        other = dict(yard, id='cem2')
        self.assertNotEqual(key(left), key(self.build({'areas': [other]}, 0, 0)[0]))
        # graves keep off a road through it and off its edge
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 6, 'points': tg.line(380, 200, 620, 200),
                'tags': {'highway': 'service', 'sidewalk': 'no'}}
        through, _ = self.build({'areas': [yard], 'roads': [road]}, 0, 0)
        near_road = [t for t in self.yard(through) if any(abs(p[1] - 200) < 3.2 for p in t)]
        self.assertEqual(near_road, [])
        self.assertGreater(min(p[1] for t in self.yard(left) for p in t), 100 + .4)

    def test_a_cemetery_larger_than_the_budget_is_thinned_evenly(self):
        # a tile wholly inside a great cemetery: ~25 000 lattice points, 2200 things at the middle level
        yard = {'id': 'great', 'kind': 'park', 'tags': {'landuse': 'cemetery'}, 'rings': box(-200, -200, 700, 700)}
        scene, done = self.build({'areas': [yard]}, detail=50)
        self.assertTrue(1500 < done['graves'] <= 2200, done)
        quarters = [0, 0, 0, 0]
        for t in self.yard(scene):
            x, y = t[0][0], t[0][1]
            quarters[(1 if x >= 250 else 0) + (2 if y >= 250 else 0)] += 1
        self.assertGreater(min(quarters), max(quarters) * .7, quarters)     # not one corner full and the rest bare
        # a lower level's tile has fewer, a higher one's more
        low = self.build({'areas': [yard]}, detail=20)[1]['graves']
        high = self.build({'areas': [yard]}, detail=75)[1]['graves']
        self.assertTrue(low < done['graves'] < high, (low, done, high))
        self.assertLessEqual(high, 4000)

    def test_one_field_in_four_lies_with_its_bales_out(self):
        counts = []
        for n in range(24):
            field = {'id': f'field{n}', 'kind': 'farmland', 'tags': {'landuse': 'farmland'}, 'rings': box(50, 50, 450, 450)}
            counts.append(self.build({'areas': [field]})[1].get('bales', 0))
        mown = [c for c in counts if c]
        self.assertTrue(2 <= len(mown) <= 12, counts)
        self.assertTrue(all(20 < c < 160 for c in mown), mown)
        # a field with a mapped crop is that crop, not straw
        named = [self.build({'areas': [{'id': f'field{n}', 'kind': 'farmland', 'tags': {'landuse': 'farmland', 'crop': 'maize'},
                                         'rings': box(50, 50, 450, 450)}]})[1] for n in range(8)]
        self.assertTrue(all(done == {} for done in named))

    def test_a_hedge_is_planted_along_its_line(self):
        hedge = {'id': 'h1', 'kind': 'hedge', 'tags': {'barrier': 'hedge'}, 'points': [[100, 100, 0], [200, 100, 0], [200, 160, 0]]}
        scene, done = self.build({'lines': [hedge]})
        placed = self.statics(scene, 'hedge')
        self.assertEqual(done, {'hedge': len(placed)})
        step = 2.38 * .7
        self.assertAlmostEqual(len(placed), 160 / step, delta=3)
        for item in placed:
            x, y = item['pos'][1], item['pos'][2]
            self.assertLess(min(abs(y - 100) if 100 <= x <= 200 else 9, abs(x - 200) if 100 <= y <= 160 else 9), .01, (x, y))
            self.assertIn('hedge', item['shape'])
        # a taller hedge is the same shape larger; one across a road leaves the road open
        tall = dict(hedge, id='h2', tags={'barrier': 'hedge', 'height': '4'})
        big = self.statics(self.build({'lines': [tall]})[0], 'hedge')
        self.assertGreater(big[0]['scale'], placed[0]['scale'] * 1.5)
        road = {'id': 'r', 'nodes': ['a', 'b'], 'width': 6, 'points': tg.line(150, 20, 150, 300),
                'tags': {'highway': 'residential', 'sidewalk': 'no'}}
        crossing = self.statics(self.build({'lines': [hedge], 'roads': [road]})[0], 'hedge')
        self.assertTrue(all(abs(item['pos'][1] - 150) > 3 or item['pos'][2] > 101 for item in crossing))
        self.assertLess(len(crossing), len(placed))

    def test_a_pier_is_a_deck_on_piles(self):
        pier = {'id': 'pier', 'kind': 'path', 'tags': {'man_made': 'pier', 'highway': 'footway', 'width': '4'},
                'points': [[100, 250, 0], [160, 250, 0]]}
        scene, done = self.build({'lines': [pier]})
        self.assertEqual(done, {'pier': 1})
        deck = self.yard(scene, lambda p: abs(p[2] - (GROUND + .25)) < .001)
        ys = [p[1] for t in deck for p in t]
        xs = [p[0] for t in deck for p in t]
        self.assertAlmostEqual(max(ys) - min(ys), 4, delta=.01)
        self.assertEqual((round(min(xs)), round(max(xs))), (100, 160))
        # the piles go three metres down from the deck, through the water to the bed
        piles = [t for t in self.yard(scene) if min(p[2] for p in t) < GROUND - 2]
        self.assertGreater(len(piles), 2 * 15 * 6)                            # a pair every 4 m, six sides each

    def test_a_pier_mapped_as_an_area_is_a_deck_at_its_height_with_its_benches_on_it(self):
        # issue #45, Rocky Point Pier: area=yes, man_made=pier, height=5; its benches and lamps
        # stood under the water (the pack had no pier at all)
        pier = {'id': 'rp', 'kind': 'pier', 'rings': box(100, 240, 160, 252),
                'tags': {'man_made': 'pier', 'area': 'yes', 'highway': 'footway', 'height': '5'}}
        bench = {'id': 'b1', 'kind': 'bench', 'pos': [130, 246, 20], 'tags': {'amenity': 'bench'}}
        scene, done = self.build({'areas': [pier], 'points': [bench]})
        self.assertEqual(done.get('pier'), 1)
        top = GROUND + 5
        deck = self.yard(scene, lambda p: abs(p[2] - top) < .001)
        xs = [p[0] for t in deck for p in t]
        ys = [p[1] for t in deck for p in t]
        self.assertEqual((round(min(xs)), round(max(xs)), round(min(ys)), round(max(ys))), (100, 160, 240, 252))
        # piles down through the water to the bed, a railing a metre over the deck
        self.assertTrue([t for t in self.yard(scene) if min(p[2] for p in t) < GROUND - .5])
        self.assertTrue(self.yard(scene, lambda p: abs(p[2] - (top + 1.05)) < .1))
        benches = [item for item in scene['items'].values() if str(item['name'] or '').endswith('point_b1')]
        self.assertEqual(len(benches), 1)
        self.assertAlmostEqual(benches[0]['pos'][3], top, delta=.01)
        # the land's grass stays: the pier is no cover of its own
        self.assertFalse(list(self.g.triangles(scene, 'e2rf_pier')))

    def test_a_running_track_has_its_lanes_and_their_lines(self):
        # issue #46: leisure=track, sport=athletics, lanes=8, surface=tartan
        track = {'id': 't1', 'kind': 'paved', 'rings': box(100, 100, 260, 190),
                 'tags': {'leisure': 'track', 'sport': 'athletics', 'lanes': '8', 'surface': 'tartan'}}
        scene, done = self.build({'areas': [track]})
        self.assertEqual(done.get('track'), 1)
        rubber = (11 + .5) / 16                           # YARD.cell.rubber
        corners = list(self.g.uv_corners(scene, 'e2rf_yard'))
        band = [c for c in corners if abs(c[3] - rubber) < 1e-6]
        self.assertTrue(band)
        # the band is 8 x 1.22 m wide inside the outline, the infield stays bare
        self.assertTrue(all(c[0] <= 100 + 9.77 or c[0] >= 260 - 9.77 or c[1] <= 100 + 9.77 or c[1] >= 190 - 9.77 for c in band))
        self.assertFalse([c for c in corners if 120 < c[0] < 240 and 120 < c[1] < 170])
        white = (10 + .5) / 16
        lines = {round(c[1] - 100, 2) for c in corners if abs(c[4] - .5) < 1e-6 and abs(c[3] - white) < 1e-6 and 150 < c[0] < 200 and c[1] < 140}
        for k in range(9):                                # nine lines for eight lanes, on the near side
            self.assertTrue(any(abs(v - k * 1.22) < .06 for v in lines), (k, sorted(lines)))
        # a grass track: lines alone
        track['tags'] = dict(track['tags'], surface='grass')
        scene, _ = self.build({'areas': [track]})
        self.assertFalse([c for c in self.g.uv_corners(scene, 'e2rf_yard') if abs(c[3] - rubber) < 1e-6])

    def test_an_outdoor_pool_is_level_water_in_its_coping(self):
        pool = {'id': 'sp', 'kind': 'pool', 'rings': box(300, 300, 325, 312), 'tags': {'leisure': 'swimming_pool'}}
        scene, done = self.build({'areas': [pool]})
        self.assertEqual(done.get('pool'), 1)
        blue = (2 + .5) / 16
        water = [c for c in self.g.uv_corners(scene, 'e2rf_yard') if abs(c[3] - blue) < 1e-6]
        self.assertTrue(water)
        self.assertTrue(all(abs(c[2] - (GROUND + .05)) < .001 for c in water))
        concrete = (12 + .5) / 16
        rim = [c for c in self.g.uv_corners(scene, 'e2rf_yard') if abs(c[3] - concrete) < 1e-6]
        self.assertAlmostEqual(max(c[2] for c in rim), GROUND + .05 + .14, delta=.001)

    RAIL = {'id': 'r1', 'kind': 'rail', 'tags': {'railway': 'rail', 'gauge': '1520'}, 'points': [[50, 200.2, 0], [450, 200.2, 0]]}

    def test_a_platform_is_a_slab_with_its_edge_marked_where_it_faces_the_track(self):
        # 6 m wide, its near edge 1.8 m off the track's axis
        platform = {'id': 'pl', 'kind': 'paved', 'tags': {'railway': 'platform', 'public_transport': 'platform'},
                    'rings': box(100, 202, 300, 208)}
        scene, done = self.build({'areas': [platform], 'lines': [self.RAIL]})
        self.assertEqual(done, {'platform': 1})
        top = GROUND + .55
        slab = self.yard(scene, lambda p: abs(p[2] - top) < .001)
        xs, ys = [p[0] for t in slab for p in t], [p[1] for t in slab for p in t]
        self.assertEqual((round(min(xs)), round(max(xs)), round(min(ys)), round(max(ys))), (100, 300, 202, 208))
        # the sides reach down into the ground all round
        for side in (lambda p: abs(p[1] - 208) < .001, lambda p: abs(p[0] - 100) < .001):
            wall = self.yard(scene, side)
            self.assertTrue(wall)
            self.assertAlmostEqual(min(p[2] for t in wall for p in t), GROUND - .3, delta=.001)
            self.assertAlmostEqual(max(p[2] for t in wall for p in t), top, delta=.001)
        # the coping and the yellow line: on the top, along the track's edge only
        marks = self.yard(scene, lambda p: abs(p[2] - (top + .01)) < .001)
        self.assertTrue(marks)
        self.assertTrue(all(202 - .001 <= p[1] <= 202.65 + .001 for t in marks for p in t))
        self.assertEqual(sorted({round(p[1], 2) for t in marks for p in t}), [202, 202.4, 202.55, 202.65])
        # its own height, held to what a platform is
        high = dict(platform, tags={'railway': 'platform', 'height': '1.1'})
        self.assertTrue(self.yard(self.build({'areas': [high]})[0], lambda p: abs(p[2] - (GROUND + 1.1)) < .001))
        silly = dict(platform, tags={'railway': 'platform', 'height': '12'})
        self.assertFalse(self.yard(self.build({'areas': [silly]})[0], lambda p: p[2] > GROUND + 1.5 + .001))
        # away from any track: a slab, no marks; the same piece read twice is raised once
        scene, done = self.build({'areas': [platform, dict(platform)]})
        self.assertEqual(done, {'platform': 1})
        self.assertFalse(self.yard(scene, lambda p: abs(p[2] - (top + .01)) < .001))

    def test_a_platform_under_the_ground_raises_nothing_on_the_street(self):
        # Kyiv's Akademmistechko (6.12): the metro station's platform, mapped where it lies on the
        # map, stood as a concrete slab across the junction over it
        tags = {'railway': 'platform', 'public_transport': 'platform', 'subway': 'yes', 'covered': 'yes'}
        for more in ({'location': 'underground'}, {'layer': '-2'}, {'level': '-1'}, {'tunnel': 'yes'}, {'layer': ' -1;0'}):
            with self.subTest(more=more):
                platform = {'id': 'pl', 'kind': 'paved', 'tags': dict(tags, **more), 'rings': box(100, 202, 300, 208)}
                line = {'id': 'pll', 'kind': 'platform', 'tags': dict(tags, **more), 'points': [[100, 230, 0], [200, 230, 0]]}
                scene, done = self.build({'areas': [platform], 'lines': [line, self.RAIL]})
                self.assertEqual(done, {})
                self.assertFalse(self.yard(scene, lambda p: True))
        # a covered one on the ground, a station on the surface, a layer over it: slabs as before
        for more in ({}, {'layer': '0'}, {'layer': '1'}, {'level': '0'}, {'tunnel': 'no'}, {'location': 'overground'}):
            with self.subTest(more=more):
                platform = {'id': 'pl', 'kind': 'paved', 'tags': dict(tags, **more), 'rings': box(100, 202, 300, 208)}
                self.assertEqual(self.build({'areas': [platform]})[1], {'platform': 1})

    def test_a_platform_mapped_as_a_line_is_a_strip_along_it(self):
        line = {'id': 'pll', 'kind': 'platform', 'tags': {'railway': 'platform', 'width': '5'},
                'points': [[100, 204.5, 0], [200, 204.5, 0], [260, 230, 0]]}
        scene, done = self.build({'lines': [line, self.RAIL]})
        self.assertEqual(done, {'platform': 1})
        slab = self.yard(scene, lambda p: abs(p[2] - (GROUND + .55)) < .001)
        first = [p for t in slab for p in t if p[0] < 190]
        self.assertAlmostEqual(min(p[1] for p in first), 202, delta=.001)
        self.assertAlmostEqual(max(p[1] for p in first), 207, delta=.001)
        self.assertGreater(max(p[0] for t in slab for p in t), 259)              # round the bend
        # the edge along the track is marked; the bend's leg, away from it, is not
        marks = self.yard(scene, lambda p: abs(p[2] - (GROUND + .56)) < .001)
        self.assertTrue(marks)
        self.assertLess(max(p[0] for t in marks for p in t), 202)

    def test_a_stadium_without_mapped_stands_gets_terraces_round_its_pitch(self):
        # 120 x 80 m: min(14, floor(80 * .16 / .85)) = 14 rows of stands
        stadium = {'id': 'st', 'kind': 'residential', 'tags': {'leisure': 'stadium'}, 'rings': box(100, 100, 220, 180)}
        scene, done = self.build({'areas': [stadium]})
        self.assertEqual(done, {'stands': 4})
        yard = self.yard(scene)
        top = max(p[2] for t in yard for p in t)
        self.assertAlmostEqual(top - GROUND, 14 * .45, delta=.01)
        # the highest seats against the outline, the lowest 14 treads in, the middle clear
        high = [p for t in yard for p in t if abs(p[2] - top) < .001]
        self.assertTrue(all(min(p[0] - 100, 220 - p[0], p[1] - 100, 180 - p[1]) < .86 for p in high))
        inner = 14 * .85
        self.assertFalse(self.yard(scene, lambda p: 100 + inner + .01 < p[0] < 220 - inner - .01
                                   and 100 + inner + .01 < p[1] < 180 - inner - .01))
        # its corners are open: nothing within the stands' depth of a corner on both sides
        self.assertFalse(self.yard(scene, lambda p: p[0] < 100 + inner - .01 and p[1] < 100 + inner - .01))
        # a side whose stands are mapped as a building is left to it; a small stadium has none
        stand = {'id': 'gs', 'height': 12, 'tags': {'building': 'grandstand'}, 'rings': box(110, 101, 210, 112)}
        scene, done = self.build({'areas': [stadium], 'buildings': [stand]})
        self.assertEqual(done, {'stands': 3})
        self.assertFalse(self.yard(scene, lambda p: 115 < p[0] < 205 and p[1] < 100 + inner))
        small = dict(stadium, rings=box(100, 100, 140, 140))
        self.assertEqual(self.build({'areas': [small]})[1], {})

    def test_the_layer_off_leaves_the_places_bare(self):
        cell = {'areas': [{'id': 'cem', 'kind': 'park', 'tags': {'landuse': 'cemetery'}, 'rings': box(100, 100, 160, 160)},
                          {'id': 'p1', 'kind': 'meadow', 'tags': {'leisure': 'pitch', 'sport': 'soccer'}, 'rings': box(320, 100, 420, 164)}],
                'lines': [{'id': 'h1', 'kind': 'hedge', 'tags': {}, 'points': [[100, 400, 0], [300, 400, 0]]}]}
        scene, done = self.build(cell)
        self.assertEqual(set(done), {'graves', 'pitch', 'hedge'})
        for options in ({'propSpacing': 0}, {'scatter': False}, {'yard': False}):
            scene, done = self.build(cell, **options)
            self.assertEqual(done, {}, options)
            self.assertEqual(self.statics(scene, 'hedge'), [])
        # sparser furniture is sparser graves too
        few = self.build(cell, propSpacing=30)[1]
        self.assertLess(few['graves'], self.build(cell)[1]['graves'] * .6)

    def test_every_recipe_draws(self):
        recipes = self.g.generator.YARD.scatter.recipes
        draw = self.g.lua.eval('''function(scatter, name)
          local count = 0
          local mesh = {polygon = function(material, poly) assert(material == 'yard' and #poly >= 3); count = count + 1 end}
          local c, s = 1, 0
          local T = function(px, py, pz, u, v) return {px, py, pz, u, v} end
          for h = 0, 5 do scatter.draw(mesh, T, scatter.recipes[name], h, 1, 1) end
          return count
        end''')
        names = sorted(recipes.keys())
        self.assertEqual(names, ['bale', 'cross', 'goal', 'hoop', 'netPost', 'obelisk', 'pile', 'railed', 'slab', 'stack'])
        for name in names:
            self.assertGreater(draw(self.g.generator.YARD.scatter, name), 5, name)
            self.assertGreater(recipes[name].r, 0, name)


if __name__ == '__main__':
    unittest.main()
