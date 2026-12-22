"""EarthNG for other mods: e2r/api.lua and the extension `earthng` that forwards to it
(docs/API.md); needs lupa.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_api.py"
"""
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions'

HOST = '''
  world = {state = 'driving', lang = 'en', pos = {x = 100, y = 200, z = 30}, vel = {x = 10, y = 0, z = 0}}
  loc = {under = nil, country = 'Ukraine', region = 'Kyiv Oblast', town = {0, 0, 0, 'Kyiv', 'Київ'}, part = nil,
    near = nil, main = 'Khreshchatyk Street', ref = nil}
  nav = {state = 'none'}
  hooks = {}
  -- a frame a degree is 100 km in: x east, y north of 50 N, 30 E
  native = {toGeo = function(x, y) return 50 + y / 100000, 30 + x / 100000 end,
    localPoint = function(lat, lon) return (lon - 30) * 100000, (lat - 50) * 100000 end}
  points = {
    {name = 'Fuel A', cat = 'fuel', lat = 50.002, lon = 30.001, tags = {{'brand', 'OKKO'}, {'opening_hours', '24/7'}}},
    {name = 'Cafe', cat = 'cafe', lat = 50.0021, lon = 30.0012},
    {name = 'Fuel far', cat = 'fuel', lat = 50.05, lon = 30.001},
    {name = 'Fuel B', cat = 'fuel', lat = 50.004, lon = 30.001}}
  entry = {ready = true}
  index = {SCAN = 1500,
    entries = function() return {entry} end,
    collect = function(w, s, e, n, per, enabled, add)
      for i, p in ipairs(points) do
        if p.lon >= w and p.lon <= e and p.lat >= s and p.lat <= n and enabled[p.cat] then add(entry, i, 1) end
      end
    end,
    category = function(e, i) return points[i].cat end,
    position = function(e, i) return points[i].lat, points[i].lon end,
    name = function(e, i, lang) return points[i].name .. (lang == 'en' and '' or ' (uk)') end,
    details = function(e, i) return points[i].tags end}
  navigated = {}
  api.bind({
    driving = function() return world.state == 'driving' end,
    focus = function() return world.pos, world.vel end,
    location = function() return loc end,
    navigator = {info = function() return nav.state, nav.route, nav.along, nav.dest end,
      clear = function() nav = {state = 'none'} end},
    native = native,
    poiindex = function() return index end,
    lang = function() return world.lang end,
    pack = function() return 'kyiv-oblast' end,
    latin = function(text) return 'L:' .. text end,
    tilePoints = function(visit) for _, rec in ipairs(tilePoints or {}) do visit(rec) end end,
    navigate = function(lat, lon) navigated[#navigated + 1] = {lat, lon}; return true end,
    missionActive = function() return missionOn == true end,
    hook = function(name, ...) hooks[#hooks + 1] = {name, ...} end})
'''


def plain(value):
    if hasattr(value, 'items') and not isinstance(value, dict):
        items = dict(value.items())
        if items and all(isinstance(k, int) for k in items) and sorted(items) == list(range(1, len(items) + 1)):
            return [plain(items[k]) for k in sorted(items)]
        return {k: plain(v) for k, v in items.items()}
    return value


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.api = self.lua.execute((LUA / 'e2r/api.lua').read_text(encoding='utf8'))
        self.lua.globals().api = self.api
        self.lua.execute(HOST)

    def hooks(self):
        out = [plain(h) for h in self.lua.eval('hooks').values()]
        self.lua.execute('hooks = {}')
        return out

    def test_position_and_frames(self):
        api = self.api
        self.assertEqual(api.version(), 1)
        self.assertTrue(api.active())
        lat, lon = api.toGeo(100, 200)
        self.assertAlmostEqual(lat, 50.002)
        self.assertAlmostEqual(lon, 30.001)
        x, y = api.toWorld(lat, lon)
        self.assertAlmostEqual(x, 100, places=3)
        self.assertAlmostEqual(y, 200, places=3)
        p = plain(api.position())
        self.assertEqual((p['x'], p['y'], p['z'], p['speed']), (100, 200, 30, 10))
        self.assertAlmostEqual(p['heading'], 90)                     # driving east
        self.lua.execute('world.vel = {x = 0, y = 0, z = 0}')
        self.assertNotIn('heading', plain(api.position()))           # standing still: no heading
        self.assertIsNone(api.toGeo('x', 1))

    def test_the_road_its_limit_and_a_tunnel(self):
        api = self.api
        self.assertIsNone(api.road())                                 # off the roads
        self.assertIsNone(api.speedLimit())
        self.assertIsNone(api.inTunnel())
        self.lua.execute("loc.under = {names = {n = 'Хрещатик', e = 'Khreshchatyk', r = 'T1001', l = '50', h = 'primary'}}")
        road = plain(api.road())
        self.assertEqual((road['name'], road['nameEn'], road['ref'], road['class'], road['limit'], road['unit'],
                          road['limitKmh'], road['tunnel'], road['link']),
                         ('Хрещатик', 'Khreshchatyk', 'T1001', 'primary', 50, 'km/h', 50, False, False))
        self.assertEqual(api.speedLimit(), (50, 'km/h', 50))
        self.assertIs(api.inTunnel(), False)
        # a British road: the sign's own number and unit, and the same in km/h
        self.lua.execute("loc.under = {names = {r = 'A40', l = '30', m = true, h = 'trunk', t = true, k = true}}")
        value, unit, kmh = api.speedLimit()
        self.assertEqual((value, unit, round(kmh, 1)), (30, 'mph', 48.3))
        self.assertIs(api.inTunnel(), True)
        self.assertTrue(plain(api.road())['link'])
        # a road the map names nothing of is still a road: no limit, not a tunnel
        self.lua.execute('loc.under = {}')
        road = plain(api.road())
        self.assertEqual((road.get('limit'), road['tunnel']), (None, False))
        self.assertIsNone(api.speedLimit())

    def test_the_place(self):
        place = plain(self.api.place())
        self.assertEqual((place['country'], place['region'], place['town'], place['street'], place['pack']),
                         ('L:Ukraine', 'L:Kyiv Oblast', 'Kyiv', 'Khreshchatyk Street', 'kyiv-oblast'))
        self.assertAlmostEqual(place['lat'], 50.002)
        self.lua.execute("world.lang = 'uk'")
        place = plain(self.api.place())
        self.assertEqual((place['town'], place['country']), ('Київ', 'Ukraine'))

    def test_the_route_and_a_destination(self):
        api = self.api
        self.assertIsNone(api.route())
        self.assertTrue(api.setDestination(50.01, 30.02))
        self.assertEqual(plain(self.lua.eval('navigated')), [[50.01, 30.02]])
        self.assertFalse(api.setDestination('nowhere', None))
        self.lua.execute('''
          nav = {state = 'ok', along = 250, dest = {x = 2000, y = 1000, lat = 50.01, lon = 30.02},
            route = {points = {0, 0, 600, 0, 600, 400}, cum = {0, 600, 1000}, length = 1000, time = 100,
              steps = {{at = 600, turn = 90, name = 'Side Street'}, {at = 900, turn = -40, ref = 'M06', ring = true}}}}
        ''')
        route = plain(api.route())
        self.assertEqual((route['state'], route['length'], route['time'], route['remaining'], route['remainingTime']),
                         ('ok', 1000, 100, 750, 75))
        self.assertEqual(route['destination'], {'x': 2000, 'y': 1000, 'lat': 50.01, 'lon': 30.02})
        self.assertEqual([(s['at'], s['ahead'], s['turn'], s.get('name'), s.get('ref'), s['roundabout']) for s in route['steps']],
                         [(600, 350, 90, 'Side Street', None, False), (900, 650, -40, None, 'M06', True)])
        self.assertNotIn('points', route)
        with_points = plain(api.route(True))
        self.assertEqual(with_points['points'], [0, 0, 600, 0, 600, 400])
        # the caller's own copy: changing it does not touch the route in hand
        self.lua.execute('local r = api.route(true); r.points[1] = 99; r.steps[1].at = 1')
        self.assertEqual(self.lua.eval('nav.route.points[1]'), 0)
        self.assertEqual(self.lua.eval('nav.route.steps[1].at'), 600)
        # a job at the wheel holds the GPS: no other mod clears it (docs/MISSIONS.md)
        self.lua.execute('missionOn = true')
        self.assertFalse(api.clearDestination())
        self.assertIsNotNone(api.route())
        self.lua.execute('missionOn = nil')
        self.assertTrue(api.clearDestination())
        self.assertIsNone(api.route())
        # a search that found nothing is told with its reason
        self.lua.execute("nav = {state = 'noroute', dest = {x = 1, y = 2, lat = 50, lon = 30}}")
        self.assertEqual(plain(api.route())['state'], 'noroute')

    def test_places_near_a_point(self):
        api = self.api
        found, ready = api.placesNear(50.002, 30.001, 500)
        found = plain(found)
        self.assertTrue(ready)
        self.assertEqual([p['name'] for p in found], ['Fuel A', 'Cafe', 'Fuel B'])       # the nearest first
        self.assertEqual(found[0]['distance'], 0)
        self.assertEqual(found[0]['tags'], {'brand': 'OKKO', 'opening_hours': '24/7'})
        self.assertNotIn('tags', found[1])
        self.assertTrue(200 < found[2]['distance'] < 240)
        fuel = plain(api.placesNear(50.002, 30.001, 500, 'fuel')[0])
        self.assertEqual([p['name'] for p in fuel], ['Fuel A', 'Fuel B'])
        self.assertEqual(len(plain(api.placesNear(50.002, 30.001, 500, None, 1)[0])), 1)
        self.assertEqual(plain(api.placesNear(50.002, 30.001, 50, 'fuel')[0])[0]['name'], 'Fuel A')
        self.assertEqual(len(plain(api.placesNear(50.002, 30.001, 10000, 'fuel')[0])), 3)
        # the map's own names: a broad category, a finer kind of it, or the whole name
        self.lua.execute("points[1].cat = 'service_map/fuel'; points[4].cat = 'service_map/car_wash'; points[2].cat = 'food/cafe'")
        names = lambda cat: [p['name'] for p in plain(api.placesNear(50.002, 30.001, 500, cat)[0])]
        self.assertEqual(names('fuel'), ['Fuel A'])
        self.assertEqual(names('service_map'), ['Fuel A', 'Fuel B'])
        self.assertEqual(names('service_map/car_wash'), ['Fuel B'])
        self.assertEqual(names('food'), ['Cafe'])
        self.assertEqual(names('map'), [])
        # the points of the tiles round the car join in (a pack without an index of points has only
        # them): once each, the one the index has too is not told twice, names in Latin for English
        self.lua.execute("""
          points = {{name = 'Indexed', cat = 'monument', lat = 50.002, lon = 30.001}}
          tilePoints = {{x = 100, y = 200, label = 'Індексований', cat = 'monument'},
                        {x = 130, y = 200, label = [[Пам'ятник]], cat = 'monument'},
                        {x = 100, y = 260, label = 'Кафе', cat = 'food'},
                        {x = 5000, y = 200, label = 'Далеко', cat = 'monument'}}""")
        found, ready = api.placesNear(50.002, 30.001, 500)
        found = plain(found)
        self.assertTrue(ready)
        self.assertEqual([(p['name'], p['category'], round(p['distance'])) for p in found],
                         [('Indexed', 'monument', 0), ("L:Пам'ятник", 'monument', 30), ('L:Кафе', 'food', 60)])
        self.assertAlmostEqual(found[1]['lon'], 30.0013)
        self.assertEqual(names('food'), ['L:Кафе'])
        self.lua.execute("world.lang = 'uk'")
        self.assertEqual(names('food'), ['Кафе'])
        self.lua.execute("world.lang = 'en'; tilePoints = {}")
        # the index is still being read: an empty answer that says so
        self.lua.execute('entry.ready = false; points = {}')
        found, ready = api.placesNear(50.002, 30.001, 500)
        self.assertEqual((plain(found), ready), ({}, False))

    def test_nothing_outside_a_drive(self):
        api = self.api
        self.lua.execute("world.state = 'pick'")
        self.assertFalse(api.active())
        for name in ('position', 'road', 'speedLimit', 'inTunnel', 'place', 'route'):
            self.assertIsNone(api[name](), name)
        self.assertIsNone(api.toGeo(1, 2))
        self.assertFalse(api.setDestination(50, 30))
        found, ready = api.placesNear(50, 30, 500)
        self.assertEqual((plain(found), ready), ({}, False))

    def test_the_hooks(self):
        api = self.api
        api.step(0)
        first = self.hooks()
        self.assertEqual([h[0] for h in first], ['onEarthNGLanded', 'onEarthNGRoadChanged', 'onEarthNGPlaceChanged',
                                                 'onEarthNGRouteChanged'][:1] + [h[0] for h in first[1:]])
        self.assertEqual(first[0][1]['pack'], 'kyiv-oblast')
        self.assertIn('onEarthNGPlaceChanged', [h[0] for h in first])
        # nothing changed: nothing told, however many frames pass
        for frame in range(1, 40):
            api.step(frame * .016)
        self.assertEqual(self.hooks(), [])
        # a new road is told once, at the next look (four a second)
        self.lua.execute("loc.under = {names = {n = 'Main', l = '50', h = 'primary'}}")
        api.step(.7)
        self.assertEqual(self.hooks(), [])                            # within POLL of the last look
        api.step(1.0)
        told = self.hooks()
        self.assertEqual([h[0] for h in told], ['onEarthNGRoadChanged'])
        self.assertEqual(told[0][1]['name'], 'Main')
        # the same road's other piece (another table, the same words) is not a change
        self.lua.execute("loc.under = {names = {n = 'Main', l = '50', h = 'primary'}}")
        api.step(2.0)
        self.assertEqual(self.hooks(), [])
        self.lua.execute("loc.under.names.l = '70'")
        api.step(3.0)
        self.assertEqual(self.hooks()[0][1]['limit'], 70)
        # the route: found, then dropped
        self.lua.execute("nav = {state = 'ok', along = 0, route = {points = {0, 0, 10, 0}, cum = {0, 10}, length = 10, time = 1, steps = {}}}")
        api.step(4.0)
        told = self.hooks()
        self.assertEqual((told[0][0], told[0][1]['state']), ('onEarthNGRouteChanged', 'ok'))
        self.lua.execute("nav = {state = 'none'}")
        api.step(5.0)
        told = self.hooks()
        self.assertEqual((told[0][0], len(told[0])), ('onEarthNGRouteChanged', 1))       # no route: no table
        self.lua.execute("loc.town = {0, 0, 0, 'Irpin', 'Ірпінь'}")
        api.step(6.0)
        self.assertEqual(self.hooks()[0][1]['town'], 'Irpin')
        # the drive ends: told at once, and the next landing tells everything again
        self.lua.execute("world.state = 'pick'")
        api.step(6.01)
        self.assertEqual([h[0] for h in self.hooks()], ['onEarthNGLeft'])
        self.lua.execute("world.state = 'driving'")
        api.step(7.0)
        self.assertEqual(self.hooks()[0][0], 'onEarthNGLanded')


class ExtensionTests(unittest.TestCase):
    """lua/ge/extensions/earthng.lua: what another mod calls."""

    def load(self):
        lua = LuaRuntime(unpack_returned_tuples=True)
        ext = lua.execute((LUA / 'earthng.lua').read_text(encoding='utf8'))
        return lua, ext

    def test_every_function_of_the_api_is_forwarded(self):
        lua, ext = self.load()
        api = lua.execute((LUA / 'e2r/api.lua').read_text(encoding='utf8'))
        import lupa.luajit21 as lupa
        functions = lambda t: {name for name, value in t.items() if lupa.lua_type(value) == 'function'}
        public = functions(api) - {'bind', 'step', 'inCategory'}
        forwarded = functions(ext) - {'onExtensionLoaded'}
        self.assertEqual(public, forwarded)
        # no metatable: the game asks an extension for its hooks by name, and must get nil
        self.assertIsNone(lua.eval('getmetatable')(ext))
        self.assertIsNone(ext.onUpdate)

    def test_without_the_world_it_answers_and_does_nothing(self):
        lua, ext = self.load()
        self.assertFalse(ext.active())
        self.assertEqual(ext.version(), 1)
        self.assertIsNone(ext.speedLimit())
        self.assertIsNone(ext.road())
        self.assertFalse(ext.setDestination(50, 30))
        found, ready = ext.placesNear(50, 30, 100)
        self.assertEqual((len(found), ready), (0, False))
        ext.onExtensionLoaded()                                       # no engine here: nothing to call

    def test_with_the_world_it_is_the_api(self):
        lua, ext = self.load()
        api = lua.execute((LUA / 'e2r/api.lua').read_text(encoding='utf8'))
        lua.globals().api = api
        lua.execute(HOST)
        lua.execute('e2r_world = {api = api}')
        lua.execute("loc.under = {names = {l = '30', m = true, t = true}}")
        self.assertTrue(ext.active())
        self.assertEqual(ext.speedLimit()[:2], (30, 'mph'))
        self.assertIs(ext.inTunnel(), True)
        self.assertEqual(plain(ext.place())['country'], 'L:Ukraine')
        self.assertEqual(len(plain(ext.placesNear(50.002, 30.001, 500)[0])), 3)


if __name__ == '__main__':
    unittest.main()
