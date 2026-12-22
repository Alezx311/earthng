"""The traffic flow (mod/lua/ge/extensions/e2r/flow.lua) in LuaJIT: cars keep their gaps, junctions
queue, obstacles stop the cars behind them, the graph follows the tiles."""
import time
import unittest
from pathlib import Path

from lupa.luajit21 import LuaRuntime

FLOW = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/flow.lua'
HANDOFF = FLOW.with_name('handoff.lua')

# a grid of two-way streets, `n` x `n` crossings `step` m apart; segment ids 'h<i>_<j>' / 'v<i>_<j>'
GRID = '''
function grid(n, step, lanes, speed)
  local segs = {}
  local function add(id, a, b, x0, y0, x1, y1)
    local s = {id, a, b, lanes or '-+', speed or 13.9, 3.5, 1}
    for k = 0, 4 do
      local f = k / 4
      s[#s + 1], s[#s + 2], s[#s + 3] = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f, 0
    end
    segs[id] = {s = s, x = (x0 + x1) / 2, y = (y0 + y1) / 2}
  end
  for i = 0, n - 1 do
    for j = 0, n - 1 do
      local here = i .. '_' .. j
      if i < n - 1 then add('h' .. here, here, (i + 1) .. '_' .. j, i * step, j * step, (i + 1) * step, j * step) end
      if j < n - 1 then add('v' .. here, here, i .. '_' .. (j + 1), i * step, j * step, i * step, (j + 1) * step) end
    end
  end
  return segs
end
function overlaps(F)
  local bad = 0
  for _, link in pairs(F.links) do
    for _, list in ipairs(link.cars) do
      for k = 2, #list do
        if list[k].s < list[k - 1].s then bad = bad + 1000 end
        if list[k].s - list[k - 1].s < flow.LEN - 0.3 then bad = bad + 1 end
      end
    end
  end
  return bad
end
'''


class FlowTests(unittest.TestCase):
    def lua(self):
        lua = LuaRuntime()
        lua.globals().flow = lua.execute(FLOW.read_text(encoding='utf8'))
        lua.globals().handoff = lua.execute(HANDOFF.read_text(encoding='utf8'))
        lua.execute(GRID)
        return lua

    def test_separate_reverse_way_is_not_chosen_over_a_continuation(self):
        lua = self.lua()
        result = lua.execute('''
          local function road(id, a, b, x0, y0, x1, y1)
            local s = {id, a, b, '+', 13, 3.5, 1, x0, y0, 0,
                       (x0+x1)/2, (y0+y1)/2, 0, x1, y1, 0}
            return {s=s, x=(x0+x1)/2, y=(y0+y1)/2}
          end
          local incoming = road('in', 'A', 'B', -100, 0, 0, 0)
          local back = road('back', 'B', 'C', 0, 0, -100, 2)
          local ahead = road('ahead', 'B', 'D', 0, 0, 100, 0)
          local F = flow.new{seed=9}
          flow.sync(F, {incoming=incoming, back=back, ahead=ahead})
          local wrong = 0
          for i=1, 50 do
            local car = flow.spawn(F, F.links['incoming+'], 0, 1, 0)
            if car.next.id ~= 'ahead+' then wrong = wrong + 1 end
            flow.take(F, car)
          end
          local G = flow.new{seed=9}
          flow.sync(G, {incoming=incoming, back=back})
          local car = flow.spawn(G, G.links['incoming+'], 0, 1, 0)
          return {wrong, car.next.id}
        ''')
        self.assertEqual(result[1], 0)
        self.assertEqual(result[2], 'back+')  # a hairpin with no alternative remains connected

    def test_a_car_turns_round_at_a_dead_end_and_leaves_at_the_edge_of_the_graph(self):
        lua = self.lua()
        out = lua.execute('''
          local function road(id, a, b, x0, x1)
            return {s = {id, a, b, '-+', 13, 3.5, 1, x0, 0, 0, (x0 + x1) / 2, 0, 0, x1, 0, 0}, x = (x0 + x1) / 2, y = 0}
          end
          local function run(dead)
            local F = flow.new{seed = 3, dead = dead}
            flow.sync(F, {r = road('r', 'A', 'B', 0, 200)})
            local car = flow.spawn(F, F.links['r+'], 150, 1, 10)
            local next = car.next and car.next.id or 'none'
            for t = 1, 300 do flow.step(F, 1 / 30) end
            return next, F.stats.uturn, F.stats.edge, car.dead and true or false
          end
          local out = {}
          -- the tiles say B is a dead end: the car turns round there and stays
          out[1] = {run({B = true})}
          -- they say nothing of B: the road runs on out of the loaded graph, the car leaves there
          out[2] = {run({})}
          -- no word from the tiles at all (an older caller): every lone end is a dead end
          out[3] = {run(nil)}
          return out
        ''')
        self.assertEqual(list(out[1].values()), ['r-', 1, 0, False])
        self.assertEqual(list(out[2].values()), ['none', 0, 1, True])
        self.assertEqual(list(out[3].values()), ['r-', 2, 0, False])       # (A as well, picked once it is on r-)

    def test_a_car_drives_an_arc_through_a_junction(self):
        lua = self.lua()
        out = lua.execute('''
          local function road(id, a, b, x0, y0, x1, y1)
            return {s = {id, a, b, '+', 13, 3.5, 1, x0, y0, 0, (x0 + x1) / 2, (y0 + y1) / 2, 0, x1, y1, 0}, x = 0, y = 0}
          end
          -- a one-way street east into a left turn north, nothing else at the corner
          local F = flow.new{seed = 1}
          flow.sync(F, {a = road('a', 'A', 'B', -100, 0, 0, 0), b = road('b', 'B', 'C', 0, 0, 0, 100)})
          local car = flow.spawn(F, F.links['a+'], 70, 1, 8)
          local track, plain = {}, 0
          for t = 1, 200 do
            flow.step(F, 1 / 30)
            if car.dead then break end
            local x, y, z, yaw = flow.carPose(F, car)
            local px, py = flow.pose(F, car.link, car.s, car.lane)
            plain = math.max(plain, math.sqrt((x - px) ^ 2 + (y - py) ^ 2))
            track[#track + 1] = {x, y, yaw}
          end
          local jump, turnStep = 0, 0
          for k = 2, #track do
            local a, b = track[k - 1], track[k]
            jump = math.max(jump, math.sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2))
            local d = math.abs(b[3] - a[3]) % (2 * math.pi)
            turnStep = math.max(turnStep, math.min(d, 2 * math.pi - d))
          end
          return {jump, turnStep, plain, #track, flow.ARC}
        ''')
        jump, turn_step, plain, steps, arc = (out[k] for k in range(1, 6))
        self.assertGreater(steps, 100)
        # at 8-13 m/s a step of 1/30 s is under half a metre: no leap at the node
        self.assertLess(jump, .6)
        # the heading turns a little a step, never the corner's quarter turn at once
        self.assertLess(turn_step, .25)
        # and the arc does leave the lane lines' corner
        self.assertGreater(plain, .5)
        self.assertEqual(arc, 9)

    def test_cars_drive_without_overlap_and_keep_the_target(self):
        lua = self.lua()
        out = lua.execute('''
          local F = flow.new{seed = 7, paints = {1, 1, 1}}
          flow.sync(F, grid(6, 120))
          F.target = 120
          local worst, moving = 0, 0
          for t = 1, 1800 do
            flow.step(F, 1 / 30)
            worst = math.max(worst, overlaps(F))
          end
          for _, car in pairs(F.cars) do if car.v > 2 then moving = moving + 1 end end
          return {F.count, worst, moving, F.stats.spawned}
        ''')
        count, worst, moving, spawned = out[1], out[2], out[3], out[4]
        self.assertEqual(count, 120)
        self.assertEqual(worst, 0)
        self.assertGreater(moving, 30)
        self.assertGreaterEqual(spawned, 120)

    def test_in_batches_every_car_is_one_copy_of_its_shape_and_only_moved_cars_are_placed(self):
        lua = self.lua()
        out = lua.execute('''
          -- a shapebatch.lua pool as a table: copies by shape, places and drops counted
          local P = {live = 0, adds = 0, moves = 0, drops = 0, warmed = {}, ticks = 0, level = true}
          function P:kind(shape) return {shape = shape} end
          function P:warm(K) self.warmed[K.shape] = true end
          function P:tick() self.ticks = self.ticks + 1 end
          function P:add(K, x, y, z, dx, dy, dz, colour)
            self.live, self.adds = self.live + 1, self.adds + 1
            if dz ~= 0 or math.abs(dx * dx + dy * dy - 1) > 1e-9 then self.level = false end
            return {shape = K.shape, colour = colour}, self.adds
          end
          P.addSolid = P.add
          function P:move(B, i, x, y, z, dx, dy, dz)
            self.moves = self.moves + 1
            if dz ~= 0 or math.abs(dx * dx + dy * dy - 1) > 1e-9 then self.level = false end
          end
          function P:drop(B, i) self.live, self.drops = self.live - 1, self.drops + 1 end
          function ColorF(r, g, b, a) return {r, g, b, a} end
          local shapes = {paintable = {}}
          for b = 1, 4 do
            shapes[b] = {}
            for k = 1, 8 do shapes[b][k] = 'car_' .. b .. '_' .. k end
            shapes.paintable[b] = 'car_' .. b .. '_paint'
          end
          local F = flow.new{seed = 7, paints = {1, 1, 1, 1, 1, 1, 1, 1}, bodies = {1, 1, 1, 1}}
          flow.sync(F, grid(6, 120))
          local V = flow.view(F, shapes, nil, P)
          local warmed = 0
          for _ in pairs(P.warmed) do warmed = warmed + 1 end
          F.target = 120
          local placed, frames = 0, 0
          for t = 1, 900 do
            flow.step(F, 1 / 30, 300, 300)
            placed = placed + flow.draw(F, V, 300, 300)
            frames = frames + 1
          end
          local cars, wrongShape = 0, 0
          for _, car in pairs(F.cars) do
            cars = cars + 1
            -- one batch a body, the paint as the copy's colour
            local c = car.batch and car.batch.colour
            if not car.batch or car.batch.shape ~= shapes.paintable[car.body] or not c
              or c[1] ~= flow.PAINT_RGB[car.paint][1] or c[3] ~= flow.PAINT_RGB[car.paint][3] then
              wrongShape = wrongShape + 1
            end
          end
          local yaw, nose, seen = flow.poseCheck(F, V, 40)
          local live = P.live
          flow.setTarget(F, 0)
          -- placed: the moves, and the copies made again as a car came near or went far
          return {warmed, cars, live, wrongShape, P.moves <= placed and placed <= P.moves + P.adds - cars,
            placed < cars * frames, seen, P.live, P.adds - P.drops,
            P.ticks == frames, P.level}
        ''')
        warmed, cars, live, wrong, moves_match, fewer, seen, live_after, net, ticked, level = list(out.values())
        self.assertEqual(warmed, 4)
        self.assertEqual((cars, live, wrong), (120, 120, 0))
        self.assertTrue(moves_match)
        self.assertTrue(fewer)                 # standing and far cars skip frames
        self.assertEqual(seen, 0)              # copies cannot be read back
        self.assertEqual((live_after, net), (0, 0))
        self.assertTrue(ticked)                # each frame finalizes due batches
        self.assertTrue(level)                 # a unit +y axis, upright

    def test_a_busy_junction_queues_and_lets_cars_through_one_by_one(self):
        lua = self.lua()
        out = lua.execute('''
          -- four arms into one crossing, all one way in (and one way out to the east)
          local segs = {}
          local function road(id, a, b, x0, y0, x1, y1)
            local s = {id, a, b, '+', 13.9, 3.5, 1, x0, y0, 0, (x0 + x1) / 2, (y0 + y1) / 2, 0, x1, y1, 0}
            segs[id] = {s = s, x = (x0 + x1) / 2, y = (y0 + y1) / 2}
          end
          road('w', 'W', 'C', -300, 0, 0, 0)
          road('s', 'S', 'C', 0, -300, 0, 0)
          road('n', 'N', 'C', 0, 300, 0, 0)
          road('e', 'C', 'E', 0, 0, 600, 0)
          road('back', 'E', 'W2', 600, 0, 600, 300)
          local F = flow.new{seed = 3}
          flow.sync(F, segs)
          local through, seen = 0, {}
          for t = 1, 3600 do
            -- demand far over the capacity: every arm gets a car whenever its start has room
            for _, id in ipairs({'w+', 's+', 'n+'}) do flow.spawn(F, F.links[id], 3, 1, 8) end
            flow.step(F, 1 / 30)
            for _, car in ipairs(F.links['e+'].cars[1]) do
              if not seen[car.id] then seen[car.id] = true; through = through + 1 end
            end
          end
          local queued = #F.links['w+'].cars[1] + #F.links['s+'].cars[1] + #F.links['n+'].cars[1]
          return {through, queued, overlaps(F)}
        ''')
        through, queued, bad = out[1], out[2], out[3]
        # 120 s at one car per 1.9 s is 63 at most; from a stop each takes ~3 s (an all-way stop)
        self.assertLessEqual(through, 64)
        self.assertGreater(through, 25)
        self.assertGreater(queued, 60)
        self.assertEqual(bad, 0)

    def test_the_main_road_goes_on_and_the_side_road_waits_for_a_gap(self):
        lua = self.lua()
        out = lua.execute('''
          local segs = {}
          local function road(id, a, b, x0, y0, x1, y1, lanes, speed)
            local s = {id, a, b, lanes, speed, 3.5, 1, x0, y0, 0, (x0 + x1) / 2, (y0 + y1) / 2, 0, x1, y1, 0}
            segs[id] = {s = s, x = (x0 + x1) / 2, y = (y0 + y1) / 2}
          end
          road('w', 'W', 'C', -400, 0, 0, 0, '++', 16.7)
          road('e', 'C', 'E', 0, 0, 400, 0, '++', 16.7)
          road('s', 'S', 'C', 0, -120, 0, 0, '+', 11.1)
          local F = flow.new{seed = 9}
          flow.sync(F, segs)
          local stops, sideThrough, mainThrough, seen = 0, 0, 0, {}
          local function count(every)
            for t = 1, 1800 do
              if t % every == 0 then flow.spawn(F, F.links['w+'], 3, nil, 15) end
              if t % 180 == 0 then flow.spawn(F, F.links['s+'], 3, 1, 10) end
              flow.step(F, 1 / 30)
              for _, car in ipairs(F.links['w+'].cars[1]) do if car.v < 1 and car.s > 300 then stops = stops + 1 end end
              for _, list in ipairs(F.links['e+'].cars) do
                for _, car in ipairs(list) do
                  if not seen[car.id] then
                    seen[car.id] = true
                    if car.fromSide then sideThrough = sideThrough + 1 else mainThrough = mainThrough + 1 end
                  end
                end
              end
              for _, car in ipairs(F.links['s+'].cars[1]) do car.fromSide = true end
            end
          end
          count(300)   -- light main road: a car every 10 s
          local light = {stops, sideThrough, mainThrough}
          stops, sideThrough, mainThrough = 0, 0, 0
          count(25)    -- dense: two lanes, a car every 0.8 s
          return {light[1], light[2], light[3], stops, sideThrough, #F.links['s+'].cars[1], overlaps(F)}
        ''')
        light_stops, light_side, light_main, dense_stops, dense_side, side_queue, bad = list(out.values())
        self.assertEqual(light_stops, 0)       # main road cars never stop
        self.assertGreaterEqual(light_side, 6)  # side cars (one every 6 s) find gaps
        self.assertGreaterEqual(light_main, 3)
        self.assertGreater(side_queue, 2)      # a dense main road leaves the side road waiting
        self.assertGreater(dense_side, 0)      # but it still gets in, now and then
        self.assertEqual(bad, 0)

    def test_a_stopped_car_on_the_lane_holds_the_flow_behind_it(self):
        lua = self.lua()
        out = lua.execute('''
          local s = {'r', 'A', 'B', '+', 20, 3.5, 1, 0, 0, 0, 500, 0, 0, 1000, 0, 0}
          local F = flow.new{seed = 1}
          flow.sync(F, {r = {s = s, x = 500, y = 0}})
          local car = flow.spawn(F, F.links['r+'], 50, 1, 15)
          local lane = flow.laneOffset(F, F.links['r+'], 1)
          for t = 1, 900 do flow.step(F, 1 / 30, nil, nil, {{x = 400, y = -lane, vx = 0, vy = 0}}) end
          return {car.s, car.v}
        ''')
        s, v = out[1], out[2]
        self.assertLess(v, 0.5)
        self.assertGreater(s, 400 - 4.6 - 8)
        self.assertLess(s, 400 - 4.6)

    def test_lanes_sit_on_the_right_or_the_left_by_the_country(self):
        lua = self.lua()
        out = lua.execute('''
          local s = {'r', 'A', 'B', '-+', 20, 3.5, 1, 0, 0, 0, 100, 0, 0}
          local R, L = flow.new{}, flow.new{leftHand = true}
          flow.sync(R, {r = {s = s}}); flow.sync(L, {r = {s = s}})
          local _, yr = flow.pose(R, R.links['r+'], 50, 1)
          local _, yl = flow.pose(L, L.links['r+'], 50, 1)
          local _, yb = flow.pose(R, R.links['r-'], 50, 1)
          return {yr, yl, yb}
        ''')
        self.assertLess(out[1], -1)   # eastbound, right-hand: south of the axis
        self.assertGreater(out[2], 1)
        self.assertGreater(out[3], 1)  # westbound: north

    def test_cars_go_with_their_roads_and_come_back_elsewhere(self):
        lua = self.lua()
        out = lua.execute('''
          local F = flow.new{seed = 5}
          local all = grid(6, 120)
          flow.sync(F, all)
          F.target = 60
          for t = 1, 60 do flow.step(F, 1 / 30) end
          -- the western half of the town unloads
          local half = {}
          for id, seg in pairs(all) do if seg.x > 290 then half[id] = seg end end
          flow.sync(F, half)
          local stale = 0
          for _, car in pairs(F.cars) do
            if not F.links[car.link.id] then stale = stale + 1 end
            if car.next and F.links[car.next.id] ~= car.next then stale = stale + 1 end
          end
          for t = 1, 300 do flow.step(F, 1 / 30) end
          local west = 0
          for _, car in pairs(F.cars) do if not half[car.link.sid] then west = west + 1 end end
          return {stale, west, F.count}
        ''')
        self.assertEqual(out[1], 0)
        self.assertEqual(out[2], 0)
        self.assertEqual(out[3], 60)

    def test_thousand_car_target_can_be_reduced_without_overlaps(self):
        lua = self.lua()
        out = lua.execute('''
          local F = flow.new{seed = 11, paints = {1, 1}}
          flow.sync(F, grid(16, 100, '--++'))
          flow.setTarget(F, 1000)
          for t = 1, 600 do flow.step(F, 1 / 60, 750, 750) end
          local full, fullOverlaps = F.count, overlaps(F)
          flow.setTarget(F, 200)
          for t = 1, 120 do flow.step(F, 1 / 60, 750, 750) end
          return {full, fullOverlaps, F.count, overlaps(F)}
        ''')
        self.assertEqual((out[1], out[2]), (1000, 0))
        self.assertEqual((out[3], out[4]), (200, 0))

    def test_four_hundred_cars_step_in_a_fraction_of_a_frame(self):
        lua = self.lua()
        lua.execute('''
          F = flow.new{seed = 11, paints = {1, 1}}
          flow.sync(F, grid(16, 100, '--++'))
          F.target = 400
          for t = 1, 300 do flow.step(F, 1 / 60, 750, 750, {{x = 750, y = 748, vx = 10, vy = 0}}) end
        ''')
        start = time.perf_counter()
        lua.execute('for t = 1, 600 do flow.step(F, 1 / 60, 750, 750, {{x = 750, y = 748, vx = 10, vy = 0}}) end')
        ms = (time.perf_counter() - start) * 1000 / 600
        print(f'\nflow: 400 cars, {ms:.3f} ms a step')
        self.assertEqual(lua.eval('F.count'), 400)
        self.assertEqual(lua.eval('overlaps(F)'), 0)
        self.assertLess(ms, 2.0)


    def test_a_shape_points_along_its_lane_as_the_game_turns_it(self):
        lua = self.lua()
        out = lua.execute('''
          -- the game's rotation of a vector by a quaternion (lua/common/mathlib.lua LuaVec3:setRotate)
          local function rotate(qx, qy, qz, qw, x, y, z)
            local tx, ty, tz = 2 * (qy * z - qz * y), 2 * (qz * x - qx * z), 2 * (qx * y - qy * x)
            return x - tx * qw + (qy * tz - qz * ty), y - ty * qw + (qz * tx - qx * tz), z - tz * qw + (qx * ty - qy * tx)
          end
          local worst = 0
          for _, yaw in ipairs({0, .5, 1.2, 2.4, -.8, -2.9}) do
            for _, pitch in ipairs({0, .08, -.12}) do
              local qx, qy, qz, qw = flow.quat(yaw, pitch)
              local x, y, z = rotate(qx, qy, qz, qw, 1, 0, 0)
              local ex, ey, ez = math.cos(yaw) * math.cos(pitch), math.sin(yaw) * math.cos(pitch), math.sin(pitch)
              worst = math.max(worst, math.abs(x - ex), math.abs(y - ey), math.abs(z - ez))
              -- the roof stays up
              local _, _, uz = rotate(qx, qy, qz, qw, 0, 0, 1)
              if uz < .9 then worst = 9 end
            end
          end
          return worst
        ''')
        self.assertLess(out, 1e-9)

    def test_paints_match_the_shapes_and_left_hand_countries(self):
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import flow_art
        lua = self.lua()
        self.assertEqual(list(lua.eval('flow.PAINTS').values()), [name for name, _ in flow_art.PAINTS])
        self.assertEqual(list(lua.eval('flow.SHARE').values()), flow_art.PAINT_SHARE)
        self.assertEqual(list(lua.eval('flow.BODIES').values()), [name for name, _ in flow_art.BODIES])
        self.assertEqual(list(lua.eval('flow.BODY_SHARE').values()), flow_art.BODY_SHARE)
        # which side the cars keep to is the generator's word alone (test_road_signs)
        self.assertIsNone(lua.eval('flow.leftHand'))

    HANDOFF_API = '''
      -- a fake game: real cars keep the pose they were given and drive straight on
      real = {}
      api = {nextId = 100}
      function api.spawn(body) api.nextId = api.nextId + 1; real[api.nextId] = {body = body, active = false}; return api.nextId end
      function api.alive(id) return real[id] ~= nil end
      function api.activate(id, x, y, z, yaw, v, paint)
        local r = real[id]
        r.active, r.x, r.y, r.hx, r.hy, r.v, r.paint = true, x, y, math.cos(yaw), math.sin(yaw), v, paint
      end
      function api.deactivate(id) real[id].active = false end
      function api.delete(id) real[id] = nil end
      holds = 0
      function api.hold(id, on) real[id].held = on; if on then holds = holds + 1 end end
      function api.pose(id)
        local r = real[id]
        return r.x, r.y, r.hx * r.v, r.hy * r.v, r.hx, r.hy
      end
      function drive(dt)
        for _, r in pairs(real) do if r.active then r.x, r.y = r.x + r.hx * r.v * dt, r.y + r.hy * r.v * dt end end
      end
    '''

    def test_flow_cars_near_the_player_become_real_and_come_back(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local s = {'r', 'A', 'B', '--++', 13.9, 7, 1, 0, 0, 0, 1000, 0, 0, 2000, 0, 0}
          local F = flow.new{seed = 4, paints = {1, 1, 1, 1, 1, 1, 1, 1}}
          flow.sync(F, {r = {s = s, x = 1000, y = 0}})
          F.target = 60
          local H = handoff.new{size = 8, spare = 0}
          local now, maxReal, minCount = 0, 0, 1e9
          for t = 1, 600 do
            now = now + 1 / 30
            local obs = handoff.obstacles(H, api, {})
            flow.step(F, 1 / 30, 1000, 0, obs)
            handoff.step(H, flow, F, 1000, 0, now, api)
            drive(1 / 30)
            maxReal = math.max(maxReal, handoff.activeCount(H))
            if t > 60 then minCount = math.min(minCount, F.count) end
          end
          local pool, near = #H.pool, 0
          -- a flow car left in the zone away from the player: only by a real car, or with the pool all out
          local full = handoff.activeCount(H) == #H.pool
          for _, c in ipairs(flow.near(F, 1000, 0, handoff.ENTER_R - 5)) do
            local byReal = false
            for _, e in ipairs(H.pool) do
              if e.active then
                local x, y = api.pose(e.id)
                if (x - c.x) ^ 2 + (y - c.y) ^ 2 < 144 then byReal = true end
              end
            end
            if c.d > 12 and not byReal and not full then near = near + 1 end
          end
          local promoted = H.stats.promoted
          -- the player leaves: every real car goes back into the flow
          for t = 1, 60 do
            now = now + 1 / 30
            flow.step(F, 1 / 30, 1000, 3000, {})
            handoff.step(H, flow, F, 1000, 3000, now, api)
          end
          return {pool, maxReal, promoted, near, minCount, handoff.activeCount(H), F.promoted, H.stats.demoted + H.stats.dropped}
        ''')
        pool, max_real, promoted, near, min_count, real_after, promoted_after, back = list(out.values())
        self.assertEqual(pool, 8)
        self.assertEqual(max_real, 8)          # never more than the pool
        self.assertGreaterEqual(promoted, 8)
        self.assertEqual(near, 0)              # only flow cars by a real car (CLEAR_R) stay in the zone
        self.assertEqual(min_count, 60)        # real cars count towards the target
        self.assertEqual(real_after, 0)
        self.assertEqual(promoted_after, 0)
        self.assertEqual(back, promoted)

    def test_the_pool_shrinks_and_grows_with_the_setting(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local s = {'r', 'A', 'B', '--++', 13.9, 7, 1, 0, 0, 0, 1000, 0, 0, 2000, 0, 0}
          local F = flow.new{seed = 4, paints = {1, 1, 1, 1, 1, 1, 1, 1}}
          flow.sync(F, {r = {s = s, x = 1000, y = 0}})
          F.target = 60
          local H = handoff.new{size = 8, spare = 0}
          handoff.prewarm(H, api, 1000, 0)
          local now = 0
          local function run(steps)
            local most = 0
            for t = 1, steps do
              now = now + 1 / 30
              flow.step(F, 1 / 30, 1000, 0, handoff.obstacles(H, api, {}))
              handoff.step(H, flow, F, 1000, 0, now, api)
              drive(1 / 30)
              most = math.max(most, handoff.activeCount(H))
            end
            return most
          end
          local out = {run(300)}
          H.size = 2
          out[#out + 1] = run(30)
          out[#out + 1] = #H.pool
          local alive = 0
          for _ in pairs(real) do alive = alive + 1 end
          out[#out + 1] = alive
          out[#out + 1] = F.count
          H.size = 0
          run(30)
          out[#out + 1] = #H.pool
          out[#out + 1] = F.promoted
          H.size = 4
          handoff.prewarm(H, api, 1000, 0)
          out[#out + 1] = run(300)
          return out
        ''')
        full, after_shrink, pool, alive, count, pool_zero, promoted_zero, regrown = list(out.values())
        self.assertEqual(full, 8)
        self.assertLessEqual(after_shrink, 8)
        self.assertEqual((pool, alive, count), (2, 2, 60))   # the extra real cars went back into the flow
        self.assertEqual((pool_zero, promoted_zero), (0, 0))
        self.assertEqual(regrown, 4)

    def test_a_real_car_comes_back_on_its_lane_with_its_paint_and_speed(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local s = {'r', 'A', 'B', '-+', 13.9, 3.5, 1, 0, 0, 0, 1000, 0, 0}
          local F = flow.new{seed = 2}
          flow.sync(F, {r = {s = s, x = 500, y = 0}})
          local lane = flow.laneOffset(F, F.links['r-'], 1)
          F.promoted = 1
          -- westbound at 400 m, on the north half of the road
          local car = flow.put(F, 400, lane, -1, 0, 11, 6)
          local wrongWay = flow.put(F, 300, lane, 1, 0, 11, 6)
          return {car.link.id, car.lane, car.s, car.v, car.paint, F.promoted, wrongWay == nil}
        ''')
        link, lane, s, v, paint, promoted, wrong_way_dropped = list(out.values())
        self.assertEqual(link, 'r-')
        self.assertAlmostEqual(s, 600, delta=1)
        self.assertEqual((v, paint, promoted), (11, 6, 0))
        self.assertTrue(wrong_way_dropped)

    # a straight two-way road along x through the player at (0, 0); car(F, x, dir, v, body, paint)
    # puts a flow car at x heading +x (dir 1) or -x (dir -1)
    ROAD = '''
      function road()
        local s = {'r', 'A', 'B', '-+', 13.9, 3.5, 1, -1000, 0, 0, 0, 0, 0, 1000, 0, 0}
        local F = flow.new{seed = 5}
        flow.sync(F, {r = {s = s, x = 0, y = 0}})
        return F
      end
      function car(F, x, dir, v, body, paint)
        local link = F.links[dir > 0 and 'r+' or 'r-']
        return flow.spawn(F, link, dir > 0 and x + 1000 or 1000 - x, 1, v, paint or 1, nil, body or 1)
      end
    '''

    def test_stock_configs_have_the_flow_bodies(self):
        lua = self.lua()
        configs = (
            'ardente_ev bastion_base bx_base_coupe bx_sport_hatch covet_base etk800_base_sedan etk800_eu_high_wagon '
            'etk800_xc etkc_kc4 etki_eu_pre fullsize_taxi lansdale_eu_pre_van lansdale_facelift_mid '
            'legran_wagon_pre_s midsize_v6 pessima_tuner pickup_d15 roamer_ext_high sunburst2_eu_sedan_base '
            'tograc_ev van_cargobox van_passenger_facelift vivace_wide wendover_pre_high').split()
        body = lua.eval('handoff.bodyOf')
        got = {c: body(c) for c in configs}
        self.assertTrue(all(got.values()), got)
        expected = {'bastion_base': 1, 'covet_base': 2, 'vivace_wide': 2, 'bx_base_coupe': 2, 'etk800_xc': 3,
                    'roamer_ext_high': 3, 'lansdale_eu_pre_van': 3, 'pickup_d15': 3, 'van_cargobox': 4,
                    'etk800_eu_high_wagon': 1}
        for name, b in expected.items():
            self.assertEqual(got[name], b, name)
        self.assertEqual(body('vehicles/simple_traffic/van_delivery.pc'), 4)
        self.assertIsNone(body('robotvan_stock'))
        self.assertIsNone(body(None))
        # the stand-ins for a body the game's group lacks are of that body
        stock = lua.eval('handoff.STOCK')
        for b in range(1, 5):
            for name in stock[b].values():
                self.assertEqual(body(name), b, name)

    def test_the_pool_holds_the_flow_bodies_and_a_flow_car_takes_its_own_in_its_paint(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        lua.execute(self.ROAD)
        out = lua.execute('''
          local H = handoff.new{size = 8, spare = 0, bodies = {40, 30, 22, 8}}
          handoff.prewarm(H, api, 0, 0)
          local counts = {0, 0, 0, 0}
          for _, e in ipairs(H.pool) do counts[e.body] = counts[e.body] + 1 end
          local F = road()
          -- a white van and a red hatch coming at the player
          car(F, -70, 1, 12, 4, 1)
          car(F, 60, -1, 12, 2, 6)
          handoff.step(H, flow, F, 0, 0, 1, api)
          local got = {}
          for _, e in ipairs(H.pool) do
            if e.active then got[#got + 1] = {real[e.id].body, real[e.id].paint, e.flowBody} end
          end
          table.sort(got, function(a, b) return a[1] < b[1] end)
          return {counts, got, H.stats.mismatched}
        ''')
        counts, got, mismatched = list(out.values())
        self.assertEqual(list(counts.values()), [3, 2, 2, 1])
        self.assertEqual([list(g.values()) for g in got.values()], [[2, 6, 2], [4, 1, 4]])
        self.assertEqual(mismatched, 0)

    def test_a_flow_car_waits_for_its_own_body_until_it_comes_near(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        lua.execute(self.ROAD)
        out = lua.execute('''
          local H = handoff.new{size = 2, bodies = {1}}
          handoff.prewarm(H, api, 0, 0)
          local F = road()
          local van = car(F, -80, 1, 3, 4, 2)
          handoff.step(H, flow, F, 0, 0, 1, api)
          local before = handoff.activeCount(H)
          van.s = 1000 - 30
          handoff.step(H, flow, F, 0, 0, 2, api)
          return {before, handoff.activeCount(H), H.stats.mismatched}
        ''')
        self.assertEqual(list(out.values()), [0, 1, 1])

    def test_the_car_that_will_come_nearest_goes_first_and_one_driving_away_stays(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        lua.execute(self.ROAD)
        out = lua.execute('''
          local H = handoff.new{size = 1}
          handoff.prewarm(H, api, 0, 0)
          local F = road()
          car(F, 40, 1, 10)      -- past the player, driving away
          car(F, 70, 1, 0)       -- standing ahead
          car(F, -85, 1, 14)     -- coming up fast from behind
          handoff.step(H, flow, F, 0, 0, 1, api)
          local x = real[H.pool[1].id].x
          -- with free cars in the pool the one driving away is still left alone
          local H2 = handoff.new{size = 3}
          handoff.prewarm(H2, api, 0, 0)
          local F2 = road()
          car(F2, 40, 1, 10)
          handoff.step(H2, flow, F2, 0, 0, 1, api)
          return {x, handoff.activeCount(H2)}
        ''')
        x, away = list(out.values())
        self.assertAlmostEqual(x, -85, delta=1)
        self.assertEqual(away, 0)

    def test_a_car_about_to_reach_the_player_takes_a_far_real_car_going_away(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        lua.execute(self.ROAD)
        out = lua.execute('''
          local H = handoff.new{size = 1}
          handoff.prewarm(H, api, 0, 0)
          local F = road()
          car(F, -60, 1, 10, 1, 3)
          handoff.step(H, flow, F, 0, 0, 1, api)
          -- the real car drives on to 100 m ahead, away from the player; another comes up behind
          local r = real[H.pool[1].id]
          r.x = 100
          car(F, -40, 1, 12, 1, 5)
          handoff.step(H, flow, F, 0, 0, 2, api)
          local back = 0
          for _, c in ipairs(flow.near(F, 100, 0, 10)) do if c.car.paint == 3 then back = back + 1 end end
          return {H.stats.preempted, real[H.pool[1].id].x, real[H.pool[1].id].paint, back, F.promoted}
        ''')
        preempted, x, paint, back, promoted = list(out.values())
        self.assertEqual(preempted, 1)
        self.assertAlmostEqual(x, -40, delta=1)
        self.assertEqual(paint, 5)
        self.assertEqual(back, 1)          # the one that gave its place drives on in the flow
        self.assertEqual(promoted, 1)

    def test_an_urgent_car_takes_a_far_real_car_of_its_body_before_a_free_one_of_another(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        lua.execute(self.ROAD)
        out = lua.execute('''
          -- a sedan and a van in the pool
          local H = handoff.new{size = 2, bodies = {1, 0, 0, 1}}
          handoff.prewarm(H, api, 0, 0)
          local F = road()
          car(F, -60, 1, 10, 4, 3)
          handoff.step(H, flow, F, 0, 0, 1, api)
          -- the van drives on away; another van comes right up behind the player
          for _, e in ipairs(H.pool) do if e.active then real[e.id].x = 100 end end
          car(F, -30, 1, 12, 4, 5)
          handoff.step(H, flow, F, 0, 0, 2, api)
          local bodies = {}
          for _, e in ipairs(H.pool) do if e.active then bodies[#bodies + 1] = real[e.id].body end end
          return {H.stats.preempted, H.stats.mismatched, #bodies, bodies[1]}
        ''')
        self.assertEqual(list(out.values()), [1, 0, 1, 4])

    def test_a_real_car_with_no_lane_under_it_stays_real_rather_than_vanish(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        lua.execute(self.ROAD)
        out = lua.execute('''
          local H = handoff.new{size = 1}
          handoff.prewarm(H, api, 0, 0)
          local F = road()
          car(F, -60, 1, 10)
          handoff.step(H, flow, F, 0, 0, 1, api)
          -- it left the road (a field 140 m away, driving away)
          local r = real[H.pool[1].id]
          r.x, r.y = 0, 140
          r.hx, r.hy = 0, 1
          handoff.step(H, flow, F, 0, 0, 2, api)
          local still = handoff.activeCount(H)
          r.y = 200
          handoff.step(H, flow, F, 0, 0, 3, api)
          return {still, handoff.activeCount(H), H.stats.dropped, F.promoted}
        ''')
        self.assertEqual(list(out.values()), [1, 0, 1, 0])

    def test_spares_wait_in_the_pool_and_never_drive_over_the_setting(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local s = {'r', 'A', 'B', '--++', 13.9, 7, 1, 0, 0, 0, 1000, 0, 0, 2000, 0, 0}
          local F = flow.new{seed = 4, bodies = {40, 30, 22, 8}}
          flow.sync(F, {r = {s = s, x = 1000, y = 0}})
          F.target = 60
          local H = handoff.new{size = 8, bodies = {40, 30, 22, 8}}
          handoff.prewarm(H, api, 1000, 0)
          local pool, now, most, total = #H.pool, 0, 0, 0
          local function run(steps)
            local m = 0
            for t = 1, steps do
              now = now + 1 / 30
              flow.step(F, 1 / 30, 1000, 0, handoff.obstacles(H, api, {}))
              handoff.step(H, flow, F, 1000, 0, now, api)
              drive(1 / 30)
              m = math.max(m, handoff.activeCount(H))
            end
            return m
          end
          most = run(600)
          H.size = 2
          local after = run(30)
          return {pool, most, H.stats.promoted, H.stats.mismatched, #H.pool, after, F.count}
        ''')
        pool, most, promoted, mismatched, pool_after, after, count = list(out.values())
        self.assertEqual(pool, 12)
        self.assertEqual(most, 8)
        self.assertGreater(promoted, 8)
        self.assertLessEqual(mismatched, promoted // 4)
        self.assertEqual((pool_after, after, count), (3, 2, 60))

    def test_at_speed_an_oncoming_car_is_made_real_early_and_kept_while_it_comes(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        lua.execute(self.ROAD)
        out = lua.execute('''
          local H = handoff.new{size = 2}
          handoff.prewarm(H, api, 0, 0)
          local F = road()
          car(F, 150, -1, 14)
          -- the player drives at 30 m/s towards it
          handoff.step(H, flow, F, 0, 0, 1, api, 30, 0)
          local first = handoff.activeCount(H)
          handoff.step(H, flow, F, 0, 0, 2, api, 30, 0)
          local kept = handoff.activeCount(H)
          -- standing still the same car is too far to matter
          local H2 = handoff.new{size = 2}
          handoff.prewarm(H2, api, 0, 0)
          local F2 = road()
          car(F2, 150, -1, 14)
          handoff.step(H2, flow, F2, 0, 0, 1, api)
          return {first, kept, handoff.activeCount(H2)}
        ''')
        self.assertEqual(list(out.values()), [1, 1, 0])


    # a crossing of two two-way streets at C (0, 0), arms 300 m; `extra` adds segments
    CROSS = '''
      function crossing(extra)
        local segs = {}
        local function road(id, a, b, x0, y0, x1, y1, lanes, speed)
          local s = {id, a, b, lanes or '-+', speed or 13.9, 3.5, 1, x0, y0, 0, (x0 + x1) / 2, (y0 + y1) / 2, 0, x1, y1, 0}
          segs[id] = {s = s, x = (x0 + x1) / 2, y = (y0 + y1) / 2}
        end
        road('w', 'W', 'C', -300, 0, 0, 0, '--++', 16.7)
        road('e', 'C', 'E', 0, 0, 300, 0, '--++', 16.7)
        road('s', 'S', 'C', 0, -300, 0, 0)
        road('n', 'C', 'N', 0, 0, 0, 300)
        if extra then extra(road) end
        return segs
      end
    '''

    def test_a_lit_crossing_lets_its_two_roads_take_turns(self):
        lua = self.lua()
        lua.execute(self.CROSS)
        out = lua.execute('''
          local F = flow.new{seed = 6}
          flow.sync(F, crossing(), nil, nil, {{2, 3}})
          local inbound = {['w+'] = 'main', ['e-'] = 'main', ['s+'] = 'side', ['n-'] = 'side'}
          local was, through, wrong, axes, line = {}, {main = 0, side = 0}, 0, {}, {}
          for id in pairs(inbound) do axes[id] = F.links[id].light.axis end
          for t = 1, 30 * 240 do
            for id in pairs(inbound) do flow.spawn(F, F.links[id], 3, nil, 10) end
            flow.step(F, 1 / 30)
            for id, car in pairs(F.cars) do
              local from = was[id]
              -- the other road's colour when the car passed its stop line (flow.lua STOP_GAP, 1 m
              -- before the link's end): a car past the line whose way out was taken waits at the
              -- link's end (cross) and clears the crossing later, as a car in a real junction does
              local here = inbound[car.link.id] and car.link
              if here and not line[id] and car.s >= here.len - 1 then
                line[id] = flow.colour(here.light.c.offset, 1 - here.light.axis, F.now)
              end
              if from and inbound[from.id] and car.link ~= from then
                through[inbound[from.id]] = through[inbound[from.id]] + 1
                -- never over the line while the other road has green
                local other = line[id] or flow.colour(from.light.c.offset, 1 - from.light.axis, F.now)
                if other == 'green' then wrong = wrong + 1 end
              end
              was[id] = car.link
            end
          end
          local waiting = 0
          for id in pairs(inbound) do waiting = waiting + #F.links[id].cars[1] end
          return {F.crossings, axes['w+'], axes['e-'], axes['s+'], axes['n-'], through.main, through.side, wrong, overlaps(F)}
        ''')
        crossings, w, e, s, n, main, side, wrong, bad = list(out.values())
        self.assertEqual(crossings, 1)
        self.assertEqual(w, e)                 # the street's two ways share a phase
        self.assertEqual(s, n)
        self.assertNotEqual(w, s)
        # 240 s is four cycles of 24 s green a road: both roads get through, in turns
        self.assertGreater(main, 40)
        self.assertGreater(side, 20)
        self.assertEqual(wrong, 0)
        self.assertEqual(bad, 0)

    def test_flow_and_real_cars_follow_the_displayed_signal_phase(self):
        lua = self.lua()
        lua.globals().signals = lua.execute(FLOW.with_name('signals.lua').read_text(encoding='utf8'))
        lua.execute(self.CROSS)
        out = lua.execute('''
          local F = flow.new{}
          local scene = {
            {road = 'w', x = -10, y = 0, dx = 1, dy = 0, group = 4},
            {road = 'e', x = 10, y = 0, dx = -1, dy = 0, group = 4},
            {road = 's', x = 0, y = -10, dx = 0, dy = 1, group = 5},
            {road = 'n', x = 0, y = 10, dx = 0, dy = -1, group = 5},
          }
          flow.sync(F, crossing(), nil, nil, {{2, 3}}, scene)
          local mismatch, heldWrong, seen = 0, 0, {}
          local lane = flow.laneOffset(F, F.links['w+'], 1)
          -- The flow may be started long after the scene and can run in slow motion. Its local
          -- simulation clock is deliberately very different from the light's world clock.
          for now = 1000, 1060, .5 do
            signals.step(now, false)
            flow.step(F, .01, nil, nil, nil, now, signals.current)
            for _, entry in ipairs({{'w+', 4}, {'e-', 4}, {'s+', 5}, {'n-', 5}}) do
              if flow.lightOf(F, F.links[entry[1]]) ~= signals.colour(entry[2], now) then
                mismatch = mismatch + 1
              end
            end
            local colour = signals.colour(4, now)
            seen[colour] = true
            local held = flow.holdAt(F, -20, -lane, 1, 0, 8)
            if held ~= (colour ~= 'green') then heldWrong = heldWrong + 1 end
          end
          return {mismatch, heldWrong, seen.green, seen.yellow, seen.red}
        ''')
        self.assertEqual(list(out.values()), [0, 0, True, True, True])

    def test_signal_updates_match_the_display_and_missing_scene_has_a_fallback(self):
        lua = self.lua()
        lua.globals().signals = lua.execute(FLOW.with_name('signals.lua').read_text(encoding='utf8'))
        lua.execute(self.CROSS)
        out = lua.execute('''
          local F = flow.new{}
          local scene = {{road = 'w', x = -10, y = 0, dx = 1, dy = 0, group = 0}}
          flow.sync(F, crossing(), nil, nil, {{2, 3}}, scene)
          signals.step(23.9, false)
          flow.step(F, .01, nil, nil, nil, 23.9, signals.current)
          local green = flow.lightOf(F, F.links['w+'])
          -- The clock crosses the boundary, but the displayed lens has not updated yet.
          signals.step(24.01, false)
          flow.step(F, .01, nil, nil, nil, 24.01, signals.current)
          local stillGreen = flow.lightOf(F, F.links['w+'])
          signals.step(24.11, false)
          flow.step(F, .01, nil, nil, nil, 24.11, signals.current)
          local yellow = flow.lightOf(F, F.links['w+'])
          -- An unloaded scene restores the inferred junction behaviour, without a nil phase.
          flow.sync(F, crossing(), nil, nil, {{2, 3}}, {})
          local fallback = flow.lightOf(F, F.links['w+'])
          return {green, stillGreen, yellow, fallback ~= nil}
        ''')
        self.assertEqual(list(out.values()), ['green', 'green', 'yellow', True])

    def test_lights_light_the_junction_they_stand_at(self):
        lua = self.lua()
        lua.execute(self.CROSS)
        out = lua.execute('''
          local function lit(lights, extra)
            local F = flow.new{}
            flow.sync(F, crossing(extra), nil, nil, lights)
            return F.crossings
          end
          -- a dual carriageway: a second junction D 20 m east, joined to C by a short road
          local function dual(road)
            road('cd', 'C', 'D', 0, 0, 20, 0)
            road('d', 'D', 'X', 20, 0, 20, -300)
            road('d2', 'D', 'Y', 20, 0, 20, 300)
          end
          local F = flow.new{}
          flow.sync(F, crossing(dual), nil, nil, {{0, 4}, {22, -3}})
          return {
            lit({{-30, -4}}),          -- on the approach, 30 m before the junction
            lit({{-120, -4}}),         -- too far up the road
            lit({{-150, 0}}),          -- in the middle of a road: no junction there
            F.crossings, F.links['cd+'].light == true, F.links['w+'].light ~= true and F.links['w+'].light ~= nil,
          }
        ''')
        approach, far, middle, dual_crossings, inner_free, outer_lit = list(out.values())
        self.assertEqual((approach, far, middle), (1, 0, 0))
        self.assertEqual(dual_crossings, 1)
        self.assertTrue(inner_free)
        self.assertTrue(outer_lit)

    def test_a_real_car_is_held_at_a_red_light(self):
        lua = self.lua()
        lua.execute(self.CROSS)
        out = lua.execute('''
          local F = flow.new{}
          flow.sync(F, crossing(), nil, nil, {{2, 3}})
          local link = F.links['w+']
          local light = link.light
          local function at(colour)
            -- a moment of the cycle with this colour for the western approach
            for t = 0, flow.CYCLE, .5 do
              if flow.colour(light.c.offset, light.axis, t) == colour then return t end
            end
          end
          local lane = flow.laneOffset(F, link, 1)
          local out = {}
          for _, c in ipairs({'red', 'green'}) do
            F.now = at(c)
            out[#out + 1] = flow.holdAt(F, -20, -lane, 1, 0, 8)      -- 20 m before the line at 8 m/s
            out[#out + 1] = flow.holdAt(F, -200, -lane, 1, 0, 8)     -- still far
          end
          F.now = at('red')
          out[#out + 1] = flow.holdAt(F, -20, lane, -1, 0, 8)        -- the other way, away from C
          return out
        ''')
        self.assertEqual(list(out.values()), [True, False, False, False, False])

    def test_real_cars_at_a_red_light_stand_and_go_on_green(self):
        lua = self.lua()
        lua.execute(self.CROSS)
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local F = flow.new{seed = 8}
          flow.sync(F, crossing(), nil, nil, {{2, 3}})
          F.target = 40
          local H = handoff.new{size = 8, paints = 1}
          -- the player stands by the crossing; a held real car does not move
          local now, heldMoved, released = 0, 0, 0
          for t = 1, 30 * 120 do
            now = now + 1 / 30
            flow.step(F, 1 / 30, -40, 10, handoff.obstacles(H, api, {}))
            handoff.step(H, flow, F, -40, 10, now, api)
            for _, r in pairs(real) do
              if r.active and not r.held then r.x, r.y = r.x + r.hx * r.v / 30, r.y + r.hy * r.v / 30 end
              if r.wasHeld and not r.held then released = released + 1 end
              r.wasHeld = r.held
            end
          end
          return {holds, released, H.stats.promoted}
        ''')
        holds, released, promoted = list(out.values())
        self.assertGreater(promoted, 0)
        self.assertGreater(holds, 0)       # real cars on a red approach were held
        self.assertGreater(released, 0)    # and let go when it turned green

    def test_a_step_walks_only_the_links_that_hold_a_car(self):
        lua = self.lua()
        out = lua.execute('''
          local F = flow.new{seed = 3}
          flow.sync(F, grid(6, 120))
          F.target = 40
          for t = 1, 900 do flow.step(F, 1 / 30, 300, 300, {{x = 300, y = 300, vx = 0, vy = 0}}) end
          -- every link's count is its cars, and the busy list is the links with a car, each once
          local wrong, withCars, listed = 0, 0, 0
          local seen = {}
          for _, link in pairs(F.links) do
            local n = 0
            for _, list in ipairs(link.cars) do n = n + #list end
            if n ~= (link.count or 0) then wrong = wrong + 1 end
            if n > 0 then withCars = withCars + 1 end
          end
          for k, link in ipairs(F.busy) do
            listed = listed + 1
            if seen[link] or link.busyAt ~= k or (link.count or 0) == 0 or F.links[link.id] ~= link then wrong = wrong + 1 end
            seen[link] = true
          end
          local links = 0
          for _ in pairs(F.links) do links = links + 1 end
          -- the roads go: no link of the busy list is left behind
          flow.sync(F, {})
          return {wrong, withCars, listed, links, #F.busy, #F.asking > 0 and 1 or 0, F.count}
        ''')
        wrong, with_cars, listed, links, busy_after, _, count = list(out.values())
        self.assertEqual(wrong, 0)
        self.assertEqual(listed, with_cars)
        self.assertLess(with_cars, links)
        self.assertEqual(count, 40)
        self.assertEqual(busy_after, 0)

    def test_obstacles_make_no_table_a_frame(self):
        lua = self.lua()
        out = lua.execute('''
          local F = flow.new{seed = 5}
          flow.sync(F, grid(4, 100))
          F.target = 12
          local obs = {}
          for k = 1, 30 do obs[k] = {x = (k % 4) * 100, y = k * 9, vx = 0, vy = k % 2 == 0 and 6 or 0} end
          for t = 1, 60 do flow.step(F, 1 / 30, 150, 150, obs) end
          -- the lane lists of one step are the next step's (emptied in place), and a cell is a number
          local lists = {}
          for k = 1, F.obsUsedN do lists[F.obsUsed[k]] = true end
          flow.step(F, 1 / 30, 150, 150, obs)
          local same, n = 0, 0
          for k = 1, F.obsUsedN do
            n = n + 1
            if lists[F.obsUsed[k]] then same = same + 1 end
          end
          local numeric = true
          for key in pairs(F.grid) do if type(key) ~= 'number' then numeric = false end end
          flow.step(F, 1 / 30, 150, 150, {})
          return {n, same, numeric, F.obsUsedN}
        ''')
        n, same, numeric, after = list(out.values())
        self.assertGreater(n, 0)
        self.assertEqual(same, n)
        self.assertTrue(numeric)
        self.assertEqual(after, 0)

    def test_a_real_car_sees_the_flow_car_ahead_of_it(self):
        lua = self.lua()
        out = lua.execute('''
          local s = {'r', 'A', 'B', '-+', 13.9, 3.5, 1, 0, 0, 0, 500, 0, 0, 1000, 0, 0}
          local t = {'t', 'B', 'C', '-+', 13.9, 3.5, 1, 1000, 0, 0, 1200, 0, 0, 1400, 0, 0}
          local F = flow.new{seed = 2}
          flow.sync(F, {r = {s = s, x = 500, y = 0}, t = {s = t, x = 1200, y = 0}})
          local link = F.links['r+']
          local lane = flow.laneOffset(F, link, 1)
          local car = flow.spawn(F, link, 300, 1, 0)
          local out = {}
          local gap, v = flow.leadAt(F, 270, -lane, 1, 0)          -- 30 m behind it, on its lane
          out[1], out[2] = gap, v
          out[3] = flow.leadAt(F, 270, lane, -1, 0) or -1           -- the other way: nothing ahead
          out[4] = flow.leadAt(F, 330, -lane, 1, 0) or -1           -- past it
          out[5] = flow.leadAt(F, 100, -lane, 1, 0) or -1           -- further than a look ahead
          -- the first car of the road that goes on, seen from the end of this one
          flow.take(F, car)
          local far = flow.spawn(F, F.links['t+'], 20, 1, 3)
          out[6], out[7] = flow.leadAt(F, 980, -lane, 1, 0)
          return out
        ''')
        gap, v, other, past, far, next_gap, next_v = list(out.values())
        self.assertAlmostEqual(gap, 30 - 4.6, places=3)
        self.assertEqual(v, 0)
        self.assertEqual((other, past, far), (-1, -1, -1))
        self.assertAlmostEqual(next_gap, 20 + 20 - 4.6, places=3)
        self.assertEqual(next_v, 3)

    def test_a_real_car_behind_a_flow_queue_slows_and_stops(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          limits = {}
          function api.limit(id, speed) real[id].limit = speed; limits[#limits + 1] = speed or -1 end
          local s = {'r', 'A', 'B', '-+', 13.9, 3.5, 1, 0, 0, 0, 500, 0, 0, 1000, 0, 0}
          local F = flow.new{seed = 2}
          flow.sync(F, {r = {s = s, x = 500, y = 0}})
          local link = F.links['r+']
          local lane = flow.laneOffset(F, link, 1)
          local H = handoff.new{size = 1, spare = 0}
          handoff.prewarm(H, api, 0, 0)
          -- a real car on the lane at 10 m/s, a flow car standing 60 m ahead of it (kept there: the
          -- flow is not stepped)
          local e = H.pool[1]
          e.active = true
          F.promoted = 1
          api.activate(e.id, 200, -lane, 0, 0, 10, 1)
          local car = flow.spawn(F, link, 260, 1, 0)
          local now, closest = 0, 1e9
          for t = 1, 30 * 30 do
            now = now + 1 / 30
            handoff.step(H, flow, F, 230, 40, now, api)
            local r = real[e.id]
            -- the stand-in AI: its speed follows the limit it was given
            if r.limit then r.v = math.min(r.v, r.limit) end
            drive(1 / 30)
            closest = math.min(closest, car.s - r.x - flow.LEN)
          end
          local stopped = real[e.id].v
          -- the flow car drives off: the limit goes
          flow.take(F, car)
          handoff.step(H, flow, F, 230, 40, now + 1, api)
          return {closest, stopped, #limits, limits[#limits], H.stats.followed or 0}
        ''')
        closest, stopped, told, last, followed = list(out.values())
        self.assertGreater(closest, 0)          # it never reached the flow car
        self.assertLess(closest, 4)             # and stood close behind it
        self.assertEqual(stopped, 0)
        self.assertLess(told, 30)               # told when the limit changed, not every check
        self.assertEqual(last, -1)              # free again
        self.assertEqual(followed, 1)

    def test_cars_of_a_queue_have_room_to_become_real(self):
        lua = self.lua()
        out = lua.execute('''
          local c = handoff.crowded
          return {
            c(0, 0, 1, 0, -6.8, 0, 1, 0, 6.5, 5.6, 2.3),     -- the next car of a queue: room
            c(0, 0, 1, 0, -4, 0, 1, 0, 6.5, 5.6, 2.3),       -- half a length behind: none
            c(0, 0, 1, 0, 1, 3, 1, 0, 6.5, 5.6, 2.3),        -- beside it on the next lane: room
            c(0, 0, 1, 0, 1, 3, -1, 0, 6.5, 5.6, 2.3),       -- the oncoming lane: room
            c(0, 0, 1, 0, 2, 3, 0, 1, 6.5, 5.6, 2.3),        -- a car across it: none
            c(0, 0, 1, 0, 2, 3, nil, nil, 8, 6.4, 2.5),      -- a heading not known: none
            c(0, 0, 1, 0, 9, 0, nil, nil, 8, 6.4, 2.5),      -- far enough either way
          }
        ''')
        self.assertEqual(list(out.values()), [False, True, False, False, True, True, False])

    def test_a_queue_at_the_player_becomes_real_car_by_car(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local s = {'r', 'A', 'B', '-+', 13.9, 3.5, 1, 0, 0, 0, 500, 0, 0, 1000, 0, 0}
          local F = flow.new{seed = 2, paints = {1}}
          flow.sync(F, {r = {s = s, x = 500, y = 0}})
          local link = F.links['r+']
          -- six cars standing bumper to bumper (6.8 m apart) behind the player's stopped car
          for k = 1, 6 do flow.spawn(F, link, 500 - k * 6.8 - 8, 1, 0, nil, flow.LEN) end
          local H = handoff.new{size = 6, spare = 0}
          handoff.prewarm(H, api, 0, 0)
          local lane = flow.laneOffset(F, link, 1)
          local now = 0
          for t = 1, 300 do
            now = now + 1 / 30
            handoff.step(H, flow, F, 500, -lane, now, api, 0, 0, 1, 0)
          end
          local left = 0
          for _ in pairs(F.cars) do left = left + 1 end
          return {handoff.activeCount(H), left}
        ''')
        real, left = list(out.values())
        self.assertEqual(real, 6)     # every car of the queue, not every second one
        self.assertEqual(left, 0)

    def test_a_real_car_that_stands_for_no_reason_goes_back_into_the_flow(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local s = {'r', 'A', 'B', '-+', 13.9, 3.5, 1, 0, 0, 0, 500, 0, 0, 1000, 0, 0}
          local F = flow.new{seed = 2}
          flow.sync(F, {r = {s = s, x = 500, y = 0}})
          local lane = flow.laneOffset(F, F.links['r+'], 1)
          local H = handoff.new{size = 1, spare = 0}
          handoff.prewarm(H, api, 0, 0)
          local e = H.pool[1]
          e.active, e.paint, e.flowVariant = true, 3, 2
          F.promoted = 1
          api.activate(e.id, 300, -lane, 0, 0, 0, 3)      -- it stands, 60 m from the player
          local back
          F.onSpawn = function(car) back = back or car end
          -- in front of the player it stays as it is: a wreck must not mend itself in plain sight
          local now = 0
          for t = 1, 30 * 30 do
            now = now + 1 / 30
            handoff.step(H, flow, F, 240, -lane, now, api, 0, 0, 1, 0)
          end
          local ahead = H.stats.unstuck or 0
          -- behind the player it goes back into the flow, as the car it was
          local at
          for t = 1, 30 * 30 do
            now = now + 1 / 30
            handoff.step(H, flow, F, 360, -lane, now, api, 0, 0, 1, 0)
            if not at and (H.stats.unstuck or 0) > 0 then at = now end
          end
          return {ahead, at or -1, back and back.paint or -1, back and back.variant or -1, back and back.v or -1}
        ''')
        ahead, at, paint, variant, v = list(out.values())
        self.assertEqual(ahead, 0)
        self.assertGreater(at, 30)      # at the first check with the player past it
        self.assertLess(at, 31)
        self.assertEqual((paint, variant, v), (3, 2, 0))

    def test_a_body_has_several_models_and_a_car_keeps_its_own(self):
        lua = self.lua()
        out = lua.execute('''
          ColorF = function(r, g, b, a) return {r, g, b, a} end
          local made = {}
          local batches = {tick = function() end, warm = function() end, drop = function() end, move = function() end,
            kind = function(_, path) return path end,
            add = function(_, K) made[K] = (made[K] or 0) + 1; return K, made[K] end}
          local F = flow.new{seed = 6, bodies = {1, 1}}
          flow.sync(F, grid(5, 150))
          flow.view(F, {paintable = {{'sedan_a', 'sedan_b', 'sedan_c'}, 'hatch'}}, nil, batches)
          F.target = 60
          for t = 1, 60 do flow.step(F, 1 / 30, 300, 300, {}) end
          -- a car taken by the hand-off comes back as the model it was
          local car
          for _, c in pairs(F.cars) do if c.body == 1 and c.variant == 3 then car = c; break end end
          local x, y, _, yaw = flow.pose(F, car.link, car.s, car.lane)
          flow.take(F, car)
          local back = flow.put(F, x, y, math.cos(yaw), math.sin(yaw), 5, car.paint, 1, false, 3)
          return {made.sedan_a or 0, made.sedan_b or 0, made.sedan_c or 0, made.hatch or 0, back and back.variant or -1,
                  back and back.batch or ''}
        ''')
        a, b, c, hatch, variant, kind = list(out.values())
        self.assertGreater(min(a, b, c), 3)     # every model of the body is on the road
        self.assertGreater(hatch, 3)
        self.assertEqual(a + b + c + hatch, 61)   # 60 cars and the one that came back
        self.assertEqual((variant, kind), (3, 'sedan_c'))

    def test_a_landing_parks_the_pool_and_the_next_drive_takes_it_as_it_is(self):
        lua = self.lua()
        lua.execute(self.HANDOFF_API)
        out = lua.execute('''
          local s = {'r', 'A', 'B', '--++', 13.9, 7, 1, 0, 0, 0, 1000, 0, 0, 2000, 0, 0}
          local F = flow.new{seed = 4}
          flow.sync(F, {r = {s = s, x = 1000, y = 0}})
          F.target = 60
          local H = handoff.new{size = 4, spare = .5}
          -- a car at a time, as a landing fills it; no more than the pool holds
          local filled = 0
          for k = 1, 10 do if handoff.prewarmOne(H, api, 0, 0) then filled = filled + 1 end end
          local now = 0
          for t = 1, 300 do
            now = now + 1 / 30
            flow.step(F, 1 / 30, 1000, 0, handoff.obstacles(H, api, {}))
            handoff.step(H, flow, F, 1000, 0, now, api)
            drive(1 / 30)
          end
          local driving = handoff.activeCount(H)
          local ids = {}
          for _, e in ipairs(H.pool) do ids[e.id] = true end
          -- one of the cars was deleted by something else meanwhile
          local gone = H.pool[1].id
          api.delete(gone)
          handoff.park(H, api)
          local parked, stillOn, same = #H.pool, 0, true
          for _, e in ipairs(H.pool) do
            if e.active or real[e.id].active then stillOn = stillOn + 1 end
            if not ids[e.id] or e.id == gone then same = false end
          end
          -- the next drive: another flow, the same pool; it is short of the deleted car only
          local G = flow.new{seed = 5}
          flow.sync(G, {r = {s = s, x = 1000, y = 0}})
          G.target = 60
          local spawned = api.nextId
          handoff.prewarm(H, api, 1000, 0)
          for t = 1, 300 do
            now = now + 1 / 30
            flow.step(G, 1 / 30, 1000, 0, handoff.obstacles(H, api, {}))
            handoff.step(H, flow, G, 1000, 0, now, api)
            drive(1 / 30)
          end
          return {filled, driving, parked, stillOn, same, api.nextId - spawned, handoff.activeCount(H), G.count}
        ''')
        filled, driving, parked, still_on, same, new, again, count = list(out.values())
        self.assertEqual(filled, 6)          # 4 that drive and their spares
        self.assertEqual(driving, 4)
        self.assertEqual(parked, 5)          # the deleted one is forgotten
        self.assertEqual(still_on, 0)
        self.assertTrue(same)
        self.assertEqual(new, 1)             # one spawn at the next drive, not six
        self.assertEqual(again, 4)
        self.assertEqual(count, 60)

    def test_a_car_whose_models_batch_is_not_made_yet_gets_its_copy_when_it_is(self):
        lua = self.lua()
        out = lua.execute('''
          ColorF = function(r, g, b, a) return {r, g, b, a} end
          -- a pool that makes no batch for the first twenty frames (a primer's wait)
          local frame, copies = 0, 0
          local batches = {tick = function() frame = frame + 1 end, warm = function() end, drop = function() end,
            move = function() end, kind = function(_, path) return path end,
            add = function(_, K) if frame < 20 then return nil end copies = copies + 1; return K, copies end}
          batches.drop = function() copies = copies - 1 end
          batches.addSolid = batches.add
          local F = flow.new{seed = 6}
          flow.sync(F, grid(4, 150))
          local V = flow.view(F, {paintable = {'sedan'}}, nil, batches)
          F.target = 30
          local early
          for t = 1, 40 do
            flow.step(F, 1 / 30, 200, 200, {})
            flow.draw(F, V, 200, 200)
            if t == 19 then early = copies end
          end
          local without = 0
          for _, car in pairs(F.cars) do if not car.batch then without = without + 1 end end
          return {early, copies, without, F.count}
        ''')
        early, copies, without, count = list(out.values())
        self.assertEqual(early, 0)
        self.assertEqual(count, 30)
        self.assertEqual(copies, 30)     # each car one copy, once the batch was there
        self.assertEqual(without, 0)

    def test_near_cars_stand_on_the_ground_under_them(self):
        lua = self.lua()
        out = lua.execute('''
          ColorF = function(r, g, b, a) return {r, g, b, a} end
          local placed = {}
          local batches = {tick = function() end, warm = function() end, drop = function() end,
            kind = function(_, path) return path end,
            add = function(_, K, x, y, z) placed[#placed + 1] = {x, y, z}; return placed, #placed end,
            move = function(_, B, i, x, y, z) B[i] = {x, y, z} end}
          batches.addSolid = batches.add
          local F = flow.new{seed = 6}
          flow.sync(F, grid(8, 150))
          local V = flow.view(F, {paintable = {'sedan'}}, nil, batches)
          F.target = 80
          -- the road lies 0.35 m under the graph near x = 500 and a bridge passes 6 m over it elsewhere
          local reads = 0
          local function ground(x, y, z)
            reads = reads + 1
            if x > 700 then return z + 6 end
            return z - .35
          end
          for t = 1, 300 do
            flow.step(F, 1 / 30, 500, 500, {})
            flow.draw(F, V, 500, 500, ground)
          end
          local near, onGround, far, lifted, bridge = 0, 0, 0, 0, 0
          for _, car in pairs(F.cars) do
            local x, y, z = flow.pose(F, car.link, car.s, car.lane)
            local p = placed[car.slot]
            local d = math.sqrt((p[1] - 500) ^ 2 + (p[2] - 500) ^ 2)
            if d < 140 and p[1] <= 690 then
              near = near + 1
              if math.abs(p[3] - (z - .35)) < 1e-6 then onGround = onGround + 1 end
            elseif d > 180 then
              far = far + 1
              if math.abs(p[3] - z) > 1e-6 then lifted = lifted + 1 end
            end
            if p[1] > 710 and math.abs(p[3] - z) > 1e-6 then bridge = bridge + 1 end
          end
          return {near, onGround, far, lifted, bridge, reads, F.count}
        ''')
        near, on_ground, far, lifted, bridge, reads, count = list(out.values())
        # how many stand near varies between Lua states (pairs order over the cars): 3 to 7 in
        # 40 runs, and 3 failed a CI run when this asked for more than 3
        self.assertGreater(near, 1)
        self.assertEqual(on_ground, near)     # on the road as built
        self.assertGreater(far, 10)
        self.assertEqual(lifted, 0)           # the far ones keep the graph's height: no read for them
        self.assertEqual(bridge, 0)           # a surface far off the graph's height is not the road
        self.assertLess(reads, 300 * 20)      # a read every few metres of a car's way, not every frame

    def test_a_car_wears_its_model_near_the_focus_and_its_far_shape_beyond(self):
        lua = self.lua()
        out = lua.execute('''
          ColorF = function(r, g, b, a) return {r, g, b, a} end
          local live, adds, drops = {}, 0, 0
          local batches = {tick = function() end, warm = function() end, kind = function(_, path) return path end,
            add = function(_, K) adds = adds + 1; live[adds] = K; return K, adds end,
            move = function() end, warmSolid = function() end,
            drop = function(_, B, i) drops = drops + 1; live[i] = nil end}
          -- a model is a solid copy (a TSStatic: its shadow), never a batch's
          local solid, batched = 0, 0
          batches.addSolid = function(self, K, ...) solid = solid + 1; return self.add(self, K, ...) end
          local add = batches.add
          batches.add = function(self, K, ...)
            if K ~= 'far_shape' then batched = batched + 1 end
            return add(self, K, ...)
          end
          local F = flow.new{seed = 6}
          flow.sync(F, grid(8, 150))
          local V = flow.view(F, {paintable = {{'model_a', 'model_b'}}, far = {'far_shape'}}, nil, batches)
          F.target = 120
          for t = 1, 400 do
            flow.step(F, 1 / 30, 500, 500, {})
            flow.draw(F, V, 500, 500)
          end
          local nearModel, nearFar, farModel, farFar, copies = 0, 0, 0, 0, 0
          for _, car in pairs(F.cars) do
            local kind = live[car.slot]
            if kind ~= car.batch then copies = copies - 1000 end
            local d = math.sqrt((car.drawnX - 500) ^ 2 + (car.drawnY - 500) ^ 2)
            local model = kind == 'model_a' or kind == 'model_b'
            if d < 90 then if model then nearModel = nearModel + 1 else nearFar = nearFar + 1 end end
            if d > 120 then if model then farModel = farModel + 1 else farFar = farFar + 1 end end
          end
          for _ in pairs(live) do copies = copies + 1 end
          return {nearModel, nearFar, farModel, farFar, copies, F.count, adds - drops, solid, batched - solid}
        ''')
        near_model, near_far, far_model, far_far, copies, count, held, solid, batched = list(out.values())
        self.assertGreater(solid, 1)
        self.assertEqual(batched, 0)         # the batches hold far shapes only
        self.assertGreater(near_model, 1)
        self.assertEqual(near_far, 0)        # its model within FAR_IN
        self.assertEqual(far_model, 0)       # its far shape beyond FAR_OUT
        self.assertGreater(far_far, 50)
        self.assertEqual(copies, count)      # one copy a car: the other shape's copy went
        self.assertEqual(held, count)

if __name__ == '__main__':
    unittest.main()
