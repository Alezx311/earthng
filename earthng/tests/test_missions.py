"""Jobs at the wheel (missions.lua, missionoffers.lua) and the navigator's legs (navigator.slice):
offers made from the pack's points round the car, one GPS owner, a stop counted only after the
car stood in its zone at the wheel, one summary, nothing left behind.

    .venv/Scripts/python.exe -m unittest discover -s earthng -p "test_missions.py"

docs/MISSIONS.md. Needs lupa.luajit21.
"""
import math
import re
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

import test_routing as tr

ROOT = Path(__file__).resolve().parents[2]
E2R = ROOT / 'mod/lua/ge/extensions/e2r'
OFFERS = (E2R / 'missionoffers.lua').read_text(encoding='utf8')
MISSIONS = (E2R / 'missions.lua').read_text(encoding='utf8')

# points round the car at (0, 0): kind, parent, x, y, name (metres east and north)
POINTS = [
    ('hotel', 'hotel', 400, 0, 'North Star'),
    ('hotel', 'hotel', -900, 300, 'Riverside Inn'),
    ('leisure_map/cinema', 'leisure_map', 0, 600, 'Lumiere'),
    ('leisure_map/cinema', 'leisure_map', 1200, -400, 'Odeon Hall'),
    ('food/restaurant', 'food', 700, 900, 'Green Fork'),
    ('food/cafe', 'food', -300, -800, 'Blue Cup'),
    ('food/cafe', 'food', 1500, 1100, 'Bean Corner'),
    ('service_map/post_office', 'service_map', -500, 500, 'Post 12'),
    ('parcel_locker', 'parcel_locker', 1800, 200, 'Locker East'),
    ('parcel_locker', 'parcel_locker', -1400, -600, 'Locker West'),
    ('school', 'school', 900, -1300, 'School 5'),
    ('sight/museum', 'sight', -600, 1400, 'Old Town Museum'),
    ('monument', 'monument', 1600, 1700, 'Founders Column'),
    ('sight', 'sight', -1700, 900, 'Watch Tower'),
    ('hospital', 'hospital', 2200, -900, 'City Hospital'),
    ('clinic', 'clinic', -2000, -1500, 'Family Clinic'),
    ('police', 'police', 300, -1800, 'Precinct 3'),
    ('mall', 'mall', -2400, 300, 'Grand Mall'),
    ('library', 'library', 2600, 600, 'Library'),
    ('sight/attraction', 'sight', 1000, 2400, 'Wheel'),
]


def offers_lua():
    lua = LuaRuntime()
    lua.globals().mo = lua.execute(OFFERS)
    return lua


def candidates(lua):
    """POINTS as the scan makes them (missions.lua scanJob)."""
    rows = []
    for k, (cat, parent, x, y, name) in enumerate(POINTS):
        rows.append(f"{{key = 't:{k + 1}', cat = '{cat}', parent = '{parent}', x = {x}, y = {y}, "
                    f"lat = {y / 1e5}, lon = {x / 1e5}, name = '{name}', nameEn = '{name}'}}")
    return lua.eval('{' + ', '.join(rows) + '}')


def listed(table):
    return [table[k] for k in range(1, len(table) + 1)] if table else []


class OfferTests(unittest.TestCase):
    def test_offers_follow_the_roles_and_the_seed(self):
        lua = offers_lua()
        cands = candidates(lua)
        lua.globals().cands = cands
        made = listed(lua.eval("mo.make(cands, {x = 0, y = 0}, 7)"))
        self.assertTrue(made)
        self.assertLessEqual(len(made), lua.eval('mo.MOST'))
        per = {}
        for offer in made:
            per[offer.role] = per.get(offer.role, 0) + 1
            role = lua.eval(f"mo.ROLES['{offer.role}']")
            stops = listed(offer.stops)
            pick = set(listed(role.pick))
            self.assertTrue(stops[0].cat in pick or stops[0].parent in pick, offer.id)
            reach = math.hypot(stops[0].x, stops[0].y)
            self.assertGreaterEqual(reach, role.reach[1])
            self.assertLessEqual(reach, role.reach[2])
            drops = stops[1:-1] if role.back else stops[1:]
            self.assertEqual(len(drops), role.drops, offer.id)
            drop = set(listed(role.drop))
            prev = stops[0]
            for s in drops:
                self.assertTrue(s.cat in drop or s.parent in drop, offer.id)
                m = math.hypot(s.x - prev.x, s.y - prev.y)
                self.assertTrue(role.leg[1] <= m <= role.leg[2], (offer.id, m))
                prev = s
            names = [s.name for s in drops] + [stops[0].name]
            self.assertEqual(len(names), len(set(names)), offer.id)
            if role.back:
                self.assertEqual(stops[-1].key, stops[0].key)
        self.assertTrue(all(n <= lua.eval('mo.PER_ROLE') for n in per.values()))
        # the same seed, the same offers; one role only when asked
        again = [o.id for o in listed(lua.eval("mo.make(cands, {x = 0, y = 0}, 7)"))]
        self.assertEqual(again, [o.id for o in made])
        taxi = listed(lua.eval("mo.make(cands, {x = 0, y = 0}, 7, 'taxi')"))
        self.assertTrue(taxi)
        self.assertTrue(all(o.role == 'taxi' for o in taxi))
        seeds = {tuple(o.id for o in listed(lua.eval(f"mo.make(cands, {{x = 0, y = 0}}, {s})"))) for s in range(1, 9)}
        self.assertGreater(len(seeds), 1)

    def test_no_points_no_offers(self):
        lua = offers_lua()
        self.assertEqual(len(listed(lua.eval("mo.make({}, {x = 0, y = 0}, 1)"))), 0)

    def test_words_name_the_stops_in_both_languages(self):
        lua = offers_lua()
        lua.globals().cands = candidates(lua)
        for offer in listed(lua.eval("mo.make(cands, {x = 0, y = 0}, 3)")):
            lua.globals().o = offer
            for lang in ('uk', 'en'):
                title, text, hint = lua.eval(f"{{mo.words(o, '{lang}')}}").values()
                self.assertTrue(title and text and hint)
                for s in listed(offer.stops):
                    self.assertIn(s.name, text, (offer.id, lang))
                for k in range(1, len(offer.stops) + 1):
                    self.assertTrue(lua.eval(f"mo.stopWord(o, {k}, '{lang}')"))

    def test_points_and_the_tip(self):
        lua = offers_lua()
        lua.execute("o = {role = 'taxi', stops = {{}, {}}}")
        points, tip = lua.eval("{mo.points(o, 2.5, false, 0)}").values()
        self.assertGreater(points, 0)
        self.assertGreater(tip, 0)
        late, _ = lua.eval("{mo.points(o, 2.5, true, 0)}").values()
        self.assertLess(late, points)
        self.assertEqual(lua.eval("({mo.points(o, 2.5, false, 2)})[2]"), 0)

    def test_working_code_carries_no_test_data(self):
        """No order names, ids or demo buttons of the acceptance run in the mod (the task's rule)."""
        mod = '\n'.join(p.read_text(encoding='utf8') for p in E2R.glob('*.lua'))
        for word in ('Жовтень', 'Zhovten', 'Fairmont', 'Контрактов', 'Kontraktov', 'n11264865955', 'w45588164',
                     'n7104807495'):
            self.assertNotIn(word, mod, word)
        self.assertIsNone(re.search(r'(?i)demo order|test order|тестове замовлення', mod))


HARNESS = r'''
  local offersSrc, missionsSrc = ...
  package.preload['ge/extensions/e2r/missionoffers'] = function() return loadstring(offersSrc)() end
  mi = loadstring(missionsSrc)()
  -- a navigator that records what it was asked: previews wait until the test answers them
  gps = {owner = nil, state = 'none', adopted = 0, set = 0, cleared = 0}
  waiting, nextId = {}, 0
  nav = {
    preview = function(x, y, stops, lang, done)
      nextId = nextId + 1
      waiting[nextId] = {x = x, y = y, stops = stops, done = done}
      return nextId
    end,
    cancelPreview = function(id)
      if id == nil then waiting = {} else waiting[id] = nil end
    end,
    slice = function(route, k)
      local a, b = route.cuts[k], route.cuts[k + 1]
      return {points = {a.x, a.y, b.x, b.y}, length = math.sqrt((b.x - a.x) ^ 2 + (b.y - a.y) ^ 2), stopsAt = {1}}
    end,
    adopt = function(leg, list, lang, owner) gps.owner, gps.state, gps.leg = owner, 'route', leg; gps.adopted = gps.adopted + 1; gps.to = list[1] end,
    setStops = function(list, car, lang, owner) gps.owner, gps.state = owner, 'route'; gps.set = gps.set + 1; gps.to = list[1] end,
    owner = function() return gps.owner end,
    state = function() return {state = gps.state, owner = gps.owner} end,
    clear = function() gps.owner, gps.state = nil, 'none'; gps.cleared = gps.cleared + 1 end,
  }
  -- the answer to preview id: a route through its stops ('ok') or a failure
  function answer(id, state)
    local w = waiting[id]
    waiting[id] = nil
    if state ~= 'ok' then w.done(state, nil); return end
    local cuts, length = {{x = w.x, y = w.y}}, 0
    for k, s in ipairs(w.stops) do
      cuts[k + 1] = {x = s.x, y = s.y}
      length = length + math.sqrt((s.x - cuts[k].x) ^ 2 + (s.y - cuts[k].y) ^ 2)
    end
    w.done('ok', {cuts = cuts, length = length})
  end
  function lastPreview() local id = 0; for k in pairs(waiting) do id = math.max(id, k) end; return id end
  car = {x = 0, y = 0, lat = 0, lon = 0, speed = 0, vx = 0, vy = 0, id = 1}
  flags = {}
  saved = nil
  env = {navigator = nav, lang = function() return 'en' end, car = function() return car end,
    flags = function() return flags end, toLocal = function(lat, lon) return lon * 1e5, lat * 1e5 end,
    read = function() return saved end, write = function(t) saved = t end, index = function() return nil end}
  mi.attach(env)
  now = 0
  -- game time: n steps of dt s with the car where it is
  function run(n, dt)
    for _ = 1, n do now = now + dt; mi.step(now, dt) end
  end
  -- the car driven to (x, y) at 10 m/s in steps of .1 s, then standing
  function driveTo(x, y)
    local d = math.sqrt((x - car.x) ^ 2 + (y - car.y) ^ 2)
    local n = math.max(1, math.ceil(d / 1))
    local x0, y0 = car.x, car.y
    for i = 1, n do
      car.x, car.y = x0 + (x - x0) * i / n, y0 + (y - y0) * i / n
      car.speed, car.vx, car.vy = 10, 10 * (x - x0) / d, 10 * (y - y0) / d
      now = now + .1
      mi.step(now, .1)
    end
    car.speed, car.vx, car.vy = 0, 0, 0
  end
'''


class JobTests(unittest.TestCase):
    def make(self, role='taxi', stops=((300, 0), (1100, 0))):
        lua = LuaRuntime()
        lua.execute(HARNESS, OFFERS, MISSIONS)
        rows = ', '.join(f"{{key = 'k{k}', x = {x}, y = {y}, lat = {y / 1e5}, lon = {x / 1e5}, name = 'P{k}', "
                         f"nameEn = 'P{k}', cat = 'hotel'}}" for k, (x, y) in enumerate(stops, 1))
        lua.execute(f"offer = mi.offers.offer('{role}', {{{rows}}}, car); mi.state.offers = {{offer}}; mi.state.k = 1")
        return lua

    def accept(self, lua):
        self.assertTrue(lua.eval('mi.accept()'))
        lua.execute("answer(lastPreview(), 'ok')")
        self.assertTrue(lua.eval('mi.active()'))

    def test_accept_waits_for_the_route_and_a_failure_keeps_the_gps(self):
        lua = self.make()
        lua.execute("gps.owner, gps.state = 'player', 'route'")
        self.assertTrue(lua.eval('mi.accept()'))
        # the search runs: the GPS is the player's still
        self.assertEqual(lua.eval('gps.owner'), 'player')
        self.assertFalse(lua.eval('mi.active()'))
        lua.execute("answer(lastPreview(), 'noroute')")
        self.assertFalse(lua.eval('mi.active()'))
        self.assertEqual(lua.eval('gps.owner'), 'player')
        self.assertEqual(lua.eval('mi.state.acceptFailed'), 'noroute')
        # found: the first leg goes to the GPS, owned by the job
        self.accept(lua)
        self.assertEqual(lua.eval('gps.owner'), 'mission')
        self.assertEqual(lua.eval('gps.adopted'), 1)
        self.assertEqual(lua.eval('mi.offerCount()'), 0)

    def test_a_looked_at_offer_never_touches_the_gps(self):
        lua = self.make()
        lua.execute("gps.owner, gps.state = 'player', 'route'; mi.state.lookedAt = 0; mi.state.cands = {}")
        lua.execute('run(3, .1)')
        self.assertEqual(lua.eval('lastPreview()'), 1)
        lua.execute("answer(1, 'ok')")
        self.assertTrue(lua.eval('offer.route ~= nil'))
        self.assertEqual(lua.eval('gps.owner'), 'player')
        self.assertEqual(lua.eval('gps.adopted + gps.set'), 0)

    def test_a_stop_counts_after_standing_two_seconds_in_its_zone(self):
        lua = self.make()
        self.accept(lua)
        lua.execute('driveTo(290, 0)')
        lua.execute('run(19, .1)')
        self.assertEqual(lua.eval('mi.state.job.k'), 1)
        lua.execute('run(2, .1)')
        self.assertEqual(lua.eval('mi.state.job.k'), 2)
        self.assertEqual(lua.eval('gps.to.name'), 'P2')

    def test_rolling_pause_camera_and_replay_do_not_count(self):
        lua = self.make()
        self.accept(lua)
        lua.execute('driveTo(295, 0)')
        lua.execute('car.speed = .3; run(40, .1); car.speed = 0')
        self.assertEqual(lua.eval('mi.state.job.k'), 1)
        lua.execute('run(100, 0)')                       # the game paused: no time passes
        self.assertEqual(lua.eval('mi.state.job.k'), 1)
        lua.execute('flags.freeCam = true; run(40, .1); flags.freeCam = nil')
        self.assertEqual(lua.eval('mi.state.job.k'), 1)
        lua.execute('flags.replay = true; run(40, .1); flags.replay = nil')
        self.assertEqual(lua.eval('mi.state.job.k'), 1)
        # (each interruption started the hold again)
        lua.execute('run(15, .1)')
        self.assertEqual(lua.eval('mi.state.job.k'), 1)
        lua.execute('run(6, .1)')
        self.assertEqual(lua.eval('mi.state.job.k'), 2)

    def test_a_teleport_or_another_car_must_drive_first(self):
        lua = self.make()
        self.accept(lua)
        lua.execute('car.x, car.y = 298, 0; run(40, .1)')   # 298 m in .1 s: a jump
        self.assertEqual(lua.eval('mi.state.job.k'), 1)
        self.assertGreater(lua.eval('mi.state.job.mustDrive'), 0)
        self.assertEqual(lua.eval('mi.hud().words'), 'Drive in yourself')
        lua.execute('driveTo(230, 0); driveTo(300, 0); run(21, .1)')
        self.assertEqual(lua.eval('mi.state.job.k'), 2)
        # another car at the next stop counts as a jump too
        lua.execute('driveTo(1100, 0); car.id = 2; run(40, .1)')
        self.assertEqual(lua.eval('mi.state.job.k'), 2)
        self.assertTrue(lua.eval('mi.active()'))

    def test_the_last_stop_gives_one_summary(self):
        lua = self.make()
        self.accept(lua)
        lua.execute('driveTo(300, 0); run(21, .1); driveTo(1100, 0); run(21, .1)')
        self.assertFalse(lua.eval('mi.active()'))
        summary = lua.eval('mi.state.summary')
        self.assertIsNotNone(summary)
        self.assertGreater(summary.points, 0)
        self.assertGreater(summary.tip, 0)                 # driven smoothly
        self.assertAlmostEqual(summary.km, 1.1, places=1)
        self.assertEqual(lua.eval('mi.state.totals.done'), 1)
        self.assertEqual(lua.eval('gps.owner'), None)
        self.assertEqual(lua.eval('saved.totals.done'), 1)
        self.assertTrue(lua.eval('mi.hud().toast'))
        self.assertTrue(lua.eval('mi.wantsTab()'))
        # standing on: no second summary, no second count
        lua.execute('run(50, .1)')
        self.assertEqual(lua.eval('mi.state.totals.done'), 1)
        lua.execute('run(200, .1)')                        # the toast goes in time
        self.assertIsNone(lua.eval('mi.hud()'))
        lua.execute('mi.endShift()')
        self.assertFalse(lua.eval('mi.wantsTab()'))
        self.assertEqual(lua.eval('mi.offerCount()'), 0)

    def test_hard_braking_costs_the_tip(self):
        lua = self.make()
        self.accept(lua)
        lua.execute('driveTo(300, 0); run(21, .1); driveTo(700, 0)')
        # 10 m/s to 0 within .1 s, held: a hard stop
        lua.execute('car.speed, car.vx = 10, 10; run(1, .1); car.speed, car.vx = 0, 0; run(1, .1)'
                    'car.speed, car.vx = 10, 10; run(1, .1); car.speed, car.vx = 0, 0; run(4, .1)')
        lua.execute('driveTo(1100, 0); run(21, .1)')
        summary = lua.eval('mi.state.summary')
        self.assertGreater(summary.hard, 0)
        self.assertEqual(summary.tip, 0)

    def test_cancel_frees_the_gps_and_gives_no_summary(self):
        lua = self.make()
        self.accept(lua)
        lua.execute('mi.cancel()')
        self.assertFalse(lua.eval('mi.active()'))
        self.assertIsNone(lua.eval('mi.state.summary'))
        self.assertEqual(lua.eval('gps.owner'), None)
        self.assertEqual(lua.eval('mi.state.totals.cancelled'), 1)
        self.assertEqual(lua.eval('saved.totals.cancelled'), 1)

    def test_a_player_route_is_not_cleared_by_the_job(self):
        lua = self.make()
        self.accept(lua)
        lua.execute("gps.owner = 'player'; mi.cancel()")
        self.assertEqual(lua.eval('gps.owner'), 'player')

    def test_courier_drops_in_either_order(self):
        for first, second in ((2, 3), (3, 2)):
            lua = self.make('courier', ((300, 0), (1000, 0), (1000, 800)))
            self.accept(lua)
            lua.execute('driveTo(300, 0); run(21, .1)')
            self.assertEqual(lua.eval('mi.state.job.k'), 2)
            at = {2: (1000, 0), 3: (1000, 800)}
            lua.execute(f'driveTo({at[first][0]}, {at[first][1]}); run(21, .1)')
            self.assertTrue(lua.eval(f'mi.state.job.done[{first}] ~= nil'), first)
            self.assertEqual(lua.eval('gps.to.name'), f'P{second}')
            lua.execute(f'driveTo({at[second][0]}, {at[second][1]}); run(21, .1)')
            self.assertFalse(lua.eval('mi.active()'), (first, second))
            self.assertEqual(lua.eval('mi.state.totals.done'), 1)

    def test_other_roles_keep_their_order(self):
        lua = self.make('patrol', ((300, 0), (1000, 0), (1000, 800)))
        self.accept(lua)
        lua.execute('driveTo(300, 0); run(21, .1); driveTo(1000, 800); run(30, .1)')
        self.assertEqual(lua.eval('mi.state.job.k'), 2)
        self.assertTrue(lua.eval('mi.state.job.done[3] == nil'))

    def test_the_level_end_leaves_nothing_behind(self):
        lua = self.make()
        lua.execute('mi.state.lookedAt = 0; mi.state.cands = {}; run(2, .1)')
        self.assertEqual(lua.eval('lastPreview()'), 1)
        self.accept(lua)
        lua.execute("mi.state.offers = {offer}; offer.route = nil; offer.pending = nav.preview(0, 0, offer.stops, 'en', function() end)")
        lua.execute('mi.stop()')
        self.assertFalse(lua.eval('mi.active()'))
        self.assertEqual(lua.eval('gps.owner'), None)
        self.assertEqual(lua.eval('next(waiting)'), None)
        self.assertEqual(lua.eval('#mi.state.offers'), 0)

    def test_totals_are_read_back(self):
        lua = LuaRuntime()
        lua.execute(HARNESS.replace('saved = nil', 'saved = {totals = {done = 4, points = 230, cancelled = 1}}'),
                    OFFERS, MISSIONS)
        self.assertEqual(lua.eval('mi.state.totals.points'), 230)


class SliceTests(unittest.TestCase):
    """navigator.slice over test_routing's grid: a route through a stop cut into its legs."""

    def test_legs_meet_at_the_stop_and_add_up(self):
        harness = tr.NavigatorTests()
        lua, nav = harness.make()
        lua.execute("nav.setStops({{x = 300, y = 0, lat = 0, lon = .003}, {x = 300, y = 400, lat = .004, lon = .003}}, car, 'en')")
        harness.run_until(lua, 'to go')
        route = harness.state(lua).route
        at = listed(route.stopsAt)
        self.assertEqual(len(at), 2)
        lua.globals().r = route
        one, two = lua.eval('nav.slice(r, 1)'), lua.eval('nav.slice(r, 2)')
        self.assertIsNone(lua.eval('nav.slice(r, 3)'))
        self.assertAlmostEqual(one.length + two.length, route.length, places=3)
        p1, p2 = listed(one.points), listed(two.points)
        self.assertAlmostEqual(p1[-2], p2[0], places=3)
        self.assertAlmostEqual(p1[-1], p2[1], places=3)
        self.assertAlmostEqual(p1[-2], 300, delta=1)
        self.assertAlmostEqual(p1[-1], 0, delta=1)
        self.assertAlmostEqual(p2[-2], 300, delta=1)
        self.assertAlmostEqual(p2[-1], 400, delta=1)
        self.assertEqual(listed(one.stopsAt), [one.length])
        # each leg is a route of its own: prepared, its steps and ids measured from its start
        for leg in (one, two):
            self.assertTrue(leg.cum and leg.chunks)
            for step in listed(leg.steps):
                self.assertTrue(0 <= step.at <= leg.length + .5)
                self.assertFalse(step.stop)
            for m in listed(leg.at):
                self.assertTrue(-.5 <= m <= leg.length + .5)


if __name__ == '__main__':
    unittest.main()
