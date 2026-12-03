"""30.11: a route that keeps off motorways, a route through stops, and the roads-driven record
(routing.lua, navigator.lua, driven.lua); needs lupa.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_route_options.py"
"""
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

import test_routing as tr

ROOT = Path(__file__).resolve().parents[1]
DRIVEN = (ROOT / 'mod/lua/ge/extensions/e2r/driven.lua').read_text(encoding='utf8')


def listed(table):
    return [table[k] for k in range(1, len(table) + 1)]


class AvoidTests(unittest.TestCase):
    """A motorway straight from A (1) to B (2), and a residential way round through C (3)."""

    def load(self, roads):
        lua = LuaRuntime()
        lua.globals().routing = lua.execute(tr.SRC)
        lua.globals().blob = tr.rf.encode(tr.rf.graph(roads))
        lua.execute('graph = routing.graph({routing.decode(blob)})')
        lua.execute('''
          function go(avoid)
            local from, to = routing.nearest(graph, 0, 0), routing.nearest(graph, 1000, 0)
            return routing.route(graph, from, to, 'en', nil, avoid)
          end''')
        return lua

    def roads(self, detour=True):
        # (a motorway is one-way: the street on from B gives B a way out, so it can be a destination)
        roads = [tr.road(1, 1, 2, [(0, 0), (1000, 0)], highway='motorway', name='M1'),
                 tr.road(9, 2, 4, [(1000, 0), (1000, -200)], name='On')]
        if detour:
            roads += [tr.road(2, 1, 3, [(0, 0), (500, 300)], name='Old Road'),
                      tr.road(3, 3, 2, [(500, 300), (1000, 0)], name='Old Road')]
        return roads

    def test_a_route_takes_the_motorway_unless_asked_to_keep_off_it(self):
        lua = self.load(self.roads())
        fast = lua.eval('go()')
        self.assertEqual(listed(fast.ids), ['1', '2'])
        self.assertAlmostEqual(fast.time, 1000 / (110 / 3.6), places=2)
        slow = lua.eval('go({motorway = true})')
        self.assertEqual(listed(slow.ids), ['1', '3', '2'])
        # the time is the drive's own, not the search's weighted one
        length = 2 * (500 ** 2 + 300 ** 2) ** .5
        self.assertAlmostEqual(slow.length, length, places=0)
        self.assertAlmostEqual(slow.time, length / (40 / 3.6), places=1)
        # asking for nothing is the same as not asking, and the next search is not weighted
        self.assertEqual(listed(lua.eval('go({})').ids), ['1', '2'])
        self.assertEqual(listed(lua.eval('go()').ids), ['1', '2'])

    def test_where_there_is_no_other_way_the_motorway_is_taken(self):
        lua = self.load(self.roads(detour=False))
        route = lua.eval('go({motorway = true})')
        self.assertEqual(listed(route.ids), ['1', '2'])
        self.assertAlmostEqual(route.time, 1000 / (110 / 3.6), places=2)

    def test_a_way_round_many_times_longer_is_not_worth_it(self):
        # the way round is 40 km at 40 km/h against 1 km of motorway: over AVOID times the time
        roads = [tr.road(1, 1, 2, [(0, 0), (1000, 0)], highway='motorway', name='M1'),
                 tr.road(9, 2, 4, [(1000, 0), (1000, -200)], name='On'),
                 tr.road(2, 1, 3, [(0, 0), (500, 20000)], name='Far Road'),
                 tr.road(3, 3, 2, [(500, 20000), (1000, 0)], name='Far Road')]
        lua = self.load(roads)
        self.assertEqual(listed(lua.eval('go({motorway = true})').ids), ['1', '2'])


class StopsTests(unittest.TestCase):
    """navigator.lua over test_routing's grid of streets 100 m apart."""

    def make(self):
        harness = tr.NavigatorTests()
        lua, nav = harness.make()
        return harness, lua, nav

    def drive(self, lua, nav, t):
        """Along the route's own line, a point each half second; returns the time after."""
        points = listed(self.state(lua).route.points)
        for k in range(0, len(points) - 1, 2):
            lua.globals().car.x, lua.globals().car.y = points[k], points[k + 1]
            t += .5
            nav.step(lua.globals().focus, t, 'en')
            if not self.state(lua).route:
                break
        return t

    def state(self, lua):
        return tr.NavigatorTests().state(lua)

    def test_a_stop_is_one_more_point_after_the_destination(self):
        harness, lua, nav = self.make()
        lua.execute("nav.setDestination(500, 0, 0, .005, car, 'en')")
        t = harness.run_until(lua, 'to go')
        self.assertEqual(len(listed(lua.eval('nav.stops()'))), 1)
        one = self.state(lua).route.length
        self.assertTrue(lua.eval("nav.addStop(500, 500, .005, .005, car, 'en')"))
        # the route in hand stays until the new one is found
        self.assertIsNotNone(self.state(lua).route)
        for k in range(200):
            nav.step(lua.globals().focus, t + k * .016, 'en')
            if len(listed(self.state(lua).route.stopsAt)) == 2:
                break
        route = self.state(lua).route
        at = listed(route.stopsAt)
        self.assertEqual(len(at), 2)
        self.assertAlmostEqual(at[0], one, places=0)                  # the first leg is the old route
        self.assertGreater(at[1], at[0] + 400)
        self.assertEqual((route.ids[1], route.ids[len(route.ids)]), ('1000', '1035'))
        # the line and the junction list run on: no doubled joint
        ids = listed(route.ids)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(listed(route.at), sorted(listed(route.at)))
        self.assertEqual([s.stop for s in listed(route.steps) if s.stop], [1])
        self.assertEqual(lua.eval('nav.destination().x'), 500)
        self.assertEqual(lua.eval('nav.destination().y'), 500)
        line = lua.eval('nav.lines(L)[1]')
        self.assertIn('to the stop (1 left)', line)
        self.assertIn('to go', line)
        # driving it: the stop leaves the list as it is passed, the trip ends at the destination
        calls = lua.eval('#calls')
        t = self.drive(lua, nav, t + 4)
        self.assertGreater(lua.eval('#calls'), calls)
        self.assertIn('arrived', lua.eval('nav.lines(L)[1]'))

    def test_a_passed_stop_is_not_driven_to_again(self):
        harness, lua, nav = self.make()
        lua.execute("nav.setDestination(300, 0, 0, .003, car, 'en')")
        t = harness.run_until(lua, 'to go')
        lua.execute("nav.addStop(300, 400, .004, .003, car, 'en')")
        for k in range(200):
            nav.step(lua.globals().focus, t + k * .016, 'en')
            if len(listed(self.state(lua).route.stopsAt)) == 2:
                break
        self.assertEqual(len(listed(lua.eval('nav.stops()'))), 2)
        # at the first stop
        lua.globals().car.x, lua.globals().car.y = 300, 0
        nav.step(lua.globals().focus, t + 10, 'en')
        stops = listed(lua.eval('nav.stops()'))
        self.assertEqual([(s.x, s.y) for s in stops], [(300, 400)])
        self.assertNotIn('to the stop', lua.eval('nav.lines(L)[1]'))
        # off the line past the stop: the new route goes straight to what is left
        lua.globals().car.x, lua.globals().car.y = 450, 150
        t += 10
        for k in range(12):
            t += .5
            nav.step(lua.globals().focus, t, 'en')
        harness.run_until(lua, 'to go', now=t)
        route = self.state(lua).route
        self.assertEqual(len(listed(route.stopsAt)), 1)
        self.assertEqual(route.ids[len(route.ids)], '1027')            # the junction at (300, 400)

    def test_without_a_route_a_stop_is_a_destination_and_the_list_has_an_end(self):
        harness, lua, nav = self.make()
        self.assertTrue(lua.eval("nav.addStop(500, 500, .005, .005, car, 'en')"))
        harness.run_until(lua, 'to go')
        self.assertEqual(len(listed(lua.eval('nav.stops()'))), 1)
        most = lua.eval('nav.STOPS_MOST')
        for k in range(most - 1):
            self.assertTrue(lua.eval(f"nav.addStop({100 * (k % 5)}, {100 * (k % 4)}, 0, 0, car, 'en')"))
        self.assertFalse(lua.eval("nav.addStop(0, 0, 0, 0, car, 'en')"))
        self.assertEqual(len(listed(lua.eval('nav.stops()'))), most)
        lua.execute('nav.clear()')
        self.assertEqual(len(listed(lua.eval('nav.stops()'))), 0)

    def test_what_a_route_keeps_off_is_asked_of_the_search_and_a_route_in_hand_is_found_again(self):
        harness, lua, nav = self.make()
        lua.execute('''
          asked = {}
          local routing = require('ge/extensions/e2r/routing')
          local route = routing.route
          routing.route = function(g, from, to, lang, pause, avoid)
            asked[#asked + 1] = avoid and avoid.motorway or false
            return route(g, from, to, lang, pause, avoid)
          end''')
        lua.execute("nav.setDestination(500, 500, .005, .005, car, 'en')")
        t = harness.run_until(lua, 'to go')
        self.assertEqual(listed(lua.eval('asked')), [False])
        lua.execute('nav.setAvoid({motorway = true})')
        for k in range(50):
            nav.step(lua.globals().focus, t + k * .016, 'en')
        self.assertEqual(listed(lua.eval('asked')), [False, True])
        # the same word again asks for nothing
        lua.execute('nav.setAvoid({motorway = true})')
        for k in range(50):
            nav.step(lua.globals().focus, t + 1 + k * .016, 'en')
        self.assertEqual(len(listed(lua.eval('asked'))), 2)
        lua.execute('nav.setAvoid(nil)')
        for k in range(50):
            nav.step(lua.globals().focus, t + 2 + k * .016, 'en')
        self.assertEqual(listed(lua.eval('asked')), [False, True, False])


class DrivenTests(unittest.TestCase):
    """driven.lua: a 200 m street from junction 20 to junction 10, along x at y = 0."""

    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.driven = self.lua.execute(DRIVEN)
        self.lua.globals().D = self.driven
        self.lua.execute('''
          toGeo = function(x, y) return 50 + y / 100000, 30 + x / 100000 end
          function street(a, b, x0, x1, y)
            local s = {'seg', a, b, '-+', 13, 3.5, 1}
            for x = x0, x1, 50 do s[#s + 1], s[#s + 2], s[#s + 3] = x, y, 20 end
            return {s = s}
          end
          main, side = street('20', '10', 0, 200, 0), street('10', '30', 200, 400, 0)
          t = D.new()''')

    def step(self, seg, x, y=0, speed=10):
        return self.lua.eval('function(seg, x, y, speed) return D.step(t, seg, x, y, speed, toGeo) end')(seg, x, y, speed)

    def test_a_piece_is_driven_once_half_of_it_is(self):
        main = self.lua.eval('main')
        self.assertIsNone(self.step(main, 0))                         # met: nothing driven yet
        self.assertIsNone(self.step(main, 40))
        self.assertIsNone(self.step(main, 80))
        edge = self.step(main, 120)                                   # past half of 200 m
        self.assertEqual((edge.key, edge.metres), ('10|20', 200))     # the smaller id first
        self.assertEqual(len(listed(edge.geo)), 10)                   # five points, lat and lon
        self.assertAlmostEqual(edge.geo[2], 30.0)
        self.assertAlmostEqual(edge.geo[10], 30.002)
        self.assertIsNone(self.step(main, 160))                       # told once
        stats = self.driven.stats(self.lua.eval('t'))
        self.assertEqual((stats.edges, stats.metres), (1, 200))
        self.assertTrue(self.lua.eval('t.dirty'))

    def test_crossing_parking_and_teleporting_do_not_count(self):
        main, side = self.lua.eval('main'), self.lua.eval('side')
        # across the junction onto the next street after 60 m: neither is driven
        for x in (140, 170, 200):
            self.step(main, x)
        self.assertIsNone(self.step(side, 210))
        self.assertEqual(self.driven.stats(self.lua.eval('t')).edges, 0)
        # creeping at parking speed
        self.lua.execute('t = D.new()')
        for x in range(0, 200, 10):
            self.assertIsNone(self.step(main, x, speed=1))
        # beside the road, past its edge (the carriageway is 3.5 m to each side)
        for x in range(0, 200, 20):
            self.assertIsNone(self.step(main, x, y=12))
        # a jump of the camera
        self.step(main, 0)
        self.assertIsNone(self.step(main, 190))
        self.assertEqual(self.driven.stats(self.lua.eval('t')).edges, 0)
        # off the roads the piece in hand is forgotten
        self.assertIsNone(self.step(None, 0))
        self.assertIsNone(self.lua.eval('t.cur'))

    def test_a_long_piece_is_driven_after_a_stretch_of_it(self):
        self.lua.execute("long = street('1', '2', 0, 5000, 0)")
        long = self.lua.eval('long')
        told = None
        for x in range(0, 400, 30):
            told = told or self.step(long, x)
        self.assertIsNotNone(told)                                    # 150 m, not half of 5 km
        self.assertEqual(told.metres, 5000)
        self.assertEqual(len(listed(told.geo)), 2 * self.driven.POINTS)

    def test_the_record_comes_back_from_its_file(self):
        main, side = self.lua.eval('main'), self.lua.eval('side')
        for x in range(0, 200, 30):
            self.step(main, x)
        for x in range(200, 400, 30):
            self.step(side, x)
        text = self.driven.save(self.lua.eval('t'))
        self.assertFalse(self.lua.eval('t.dirty'))
        lines = text.strip().split('\n')
        self.assertEqual(lines[0], 'earthng roads 1')
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[1].startswith('10|20\t200.0\t50.00000,30.00000;'))
        again = self.driven.new()
        self.assertEqual(self.driven.load(again, text + 'rubbish\n10|20\t5\t1,2;3,4\n'), 2)   # a line twice: once
        stats = self.driven.stats(again)
        self.assertEqual((stats.edges, stats.metres), (2, 400))
        self.assertFalse(again.dirty)
        # a piece read from the file is not told as new when driven again
        self.lua.globals().t = again
        for x in range(0, 200, 30):
            self.assertIsNone(self.step(main, x))
        self.assertEqual(self.driven.load(self.driven.new(), None), 0)

    def test_the_atlas_draws_what_is_in_view(self):
        main, side = self.lua.eval('main'), self.lua.eval('side')
        for x in range(0, 200, 30):
            self.step(main, x)
        for x in range(200, 400, 30):
            self.step(side, x)
        self.lua.execute('''
          lines = 0
          im = {ImVec2 = function(x, y) return {x = x, y = y} end,
                ImDrawList_AddLine = function() lines = lines + 1 end}
          merc = function(lat, lon, z) return (lon - 30) * 1e6, (50 - lat) * 1e6 end
          function draw(n, w, s, e) return D.draw(t, im, nil, 14, 0, 0, merc, 0, n, w, s, e, 1) end''')
        self.assertGreater(self.lua.eval('draw(51, 29, 49, 31)'), 0)
        both = self.lua.eval('lines')
        self.lua.execute('lines = 0')
        self.assertGreater(self.lua.eval('draw(51, 29, 49, 30.0019)'), 0)     # the second street is east of the view
        self.assertLess(self.lua.eval('lines'), both)
        self.assertEqual(self.lua.eval('draw(49, 29, 48, 31)'), 0)            # nothing so far south


if __name__ == '__main__':
    unittest.main()
