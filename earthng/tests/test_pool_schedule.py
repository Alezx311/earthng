"""native.lua's scheduler with a pool of workers: a near tile's job stops after its scene, and
its grass is asked for when its turn comes. The pool here is a model of workers.lua and
tileworker.lua (test_tileworker.py runs the real two): each worker runs one job at a time, a
step a frame, and a job with `park` stops in its worker once its scene is out."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_native  # noqa: E402  (by its module: its own tests are not run again from here)

POOL = '''
-- every: a worker takes a step of its job once in this many frames (a tile is 15 steps)
pool = {size = 3, jobs = {}, workers = {}, serial = 0, parks = 0, goes = 0, goBusy = {}, cancelled = 0,
  cancelledParked = 0, cancelledInGrass = 0, parkedMost = 0, built = {}, payloads = {}, every = 1, frame = 0}
for k = 1, pool.size do pool.workers[k] = {current = nil, parked = 0} end
local function emit(job, kind, value)
  pool.serial = pool.serial + 1
  local path = '/temp/part' .. pool.serial
  files[path], pool.payloads[path] = path, value
  job.parts[#job.parts + 1] = {kind = kind, a = path}
end
local function start(job)
  local args = job.args
  job.co = coroutine.create(function()
    local options = {}
    for name, value in pairs(args.options) do options[name] = value end
    options.pause = function() coroutine.yield() end
    if args.roadEarly then
      -- (a stop: passed once the job was told to go on as often as it has stops behind it;
      -- tileworker.lua stopHere)
      local function stopHere()
        job.stops = (job.stops or 0) + 1
        if (job.goes or 0) < job.stops then coroutine.yield('park') end
      end
      options.roadReady = function(road, nav)
        emit(job, 'road', {road = road, nav = nav})
        if args.parkRoad and not args.options.groundBlock then stopHere() end
      end
      -- (tileworker.lua: with the engine's block the land goes out after the road, then the park)
      if args.options.groundBlock then
        options.groundReady = function(grid)
          -- (the grid is made after the road is out: a few slices, generator.lua VEG.groundGrid)
          for _ = 1, 3 do options.pause() end
          if grid then emit(job, 'ground', {ground = grid}) end
          if args.parkRoad then stopHere() end
        end
      end
      if args.sceneEarly then
        options.sceneReady = function(scene)
          emit(job, 'scene', {scene = scene})
          job.sceneOut = true
          if args.park then stopHere() end
          job.inGrass = true
        end
      end
    end
    local road, scene, far, nav, grass = stubGenerator.build({}, args.i, args.j, options)
    local final = {far = far, grass = grass, lows = {}}
    if not args.roadEarly then final.road, final.nav = road, nav end
    if not (args.roadEarly and args.sceneEarly) or not grass then final.scene = scene end
    emit(job, 'final', final)
    pool.built[args.i .. '_' .. args.j] = (pool.built[args.i .. '_' .. args.j] or 0) + 1
  end)
end
-- a frame of the pool: every worker with a job in hand takes a step of it
function pool.tick()
  pool.frame = pool.frame + 1
  if pool.frame % pool.every ~= 0 then return end
  for k, w in ipairs(pool.workers) do
    if not w.current then
      for id, job in pairs(pool.jobs) do
        if job.worker == k and job.parked and (job.goes or 0) >= (job.stops or 0) then
          job.parked, w.current, w.parked = false, id, w.parked - 1
          break
        end
      end
    end
    local job = w.current and pool.jobs[w.current]
    if job then
      local ok, what = coroutine.resume(job.co)
      assert(ok, what)
      if coroutine.status(job.co) == 'dead' then
        job.state, w.current = 'done', nil
        job.parts[#job.parts + 1] = {kind = 'done'}
      elseif what == 'park' then
        job.parked, w.current, w.parked = true, nil, w.parked + 1
        pool.parks = pool.parks + 1
      end
    end
  end
  local parked = 0
  for _, w in ipairs(pool.workers) do parked = parked + w.parked end
  pool.parkedMost = math.max(pool.parkedMost, parked)
end
fakeWorkers = {
  count = function()
    local free = 0
    for _, w in ipairs(pool.workers) do if not w.current then free = free + 1 end end
    return pool.size, free
  end,
  free = function()
    local best
    for k, w in ipairs(pool.workers) do
      if not w.current and (not best or w.parked < pool.workers[best].parked) then best = k end
    end
    return best
  end,
  news = function(id)
    local job = pool.jobs[id]
    return job == nil or #job.parts > 0 or job.state ~= 'running'
  end,
  parts = function(id)
    local job = pool.jobs[id]
    if not job then return nil end
    local parts = job.parts
    job.parts = {}
    if job.state ~= 'running' then pool.jobs[id] = nil end
    return parts
  end,
  forget = function() end,
  stats = function() return {} end,
  parked = function(id) local job = pool.jobs[id]; return job ~= nil and job.parked == true end,
  ready = function(id)
    local job = pool.jobs[id]
    return job ~= nil and job.state == 'running' and (job.parked or (job.goes or 0) == 0)
      and pool.workers[job.worker].current == nil
  end,
}
function fakeWorkers.submit(args)
  local k = fakeWorkers.free()
  if not k then return nil end
  local id = #pool.jobs + 1
  while pool.jobs[id] do id = id + 1 end
  pool.next = (pool.next or 0) + 1
  id = pool.next
  local job = {id = id, worker = k, args = args, parts = {}, state = 'running', key = args.i .. '_' .. args.j}
  pool.jobs[id] = job
  pool.workers[k].current = id
  start(job)
  return id
end
function fakeWorkers.go(id, stop)
  local job = pool.jobs[id]
  if not job or job.state ~= 'running' then return false end
  stop = stop or 1
  if (job.goes or 0) >= stop then return true end
  job.goes = stop
  pool.goes = pool.goes + 1
  -- told while its worker has another job in hand: how far away the car was (s)
  if pool.workers[job.worker].current ~= nil and pool.workers[job.worker].current ~= id then
    local wanted = nativeModule.status().stream.wanted or {}
    pool.goBusy[#pool.goBusy + 1] = wanted[job.key] or -1
  end
  return true
end
function fakeWorkers.cancel(id)
  local job = pool.jobs[id]
  if not job then return end
  pool.cancelled = pool.cancelled + 1
  if job.parked then
    pool.cancelledParked = pool.cancelledParked + 1
    pool.workers[job.worker].parked = pool.workers[job.worker].parked - 1
  elseif job.inGrass then
    pool.cancelledInGrass = pool.cancelledInGrass + 1
  end
  if pool.workers[job.worker].current == id then pool.workers[job.worker].current = nil end
  pool.jobs[id] = nil
end
fakeCodec = {decode = function(bytes) return pool.payloads[bytes] end, viewSets = function() end}
local old = require
require = function(name)
  if name == 'ge/extensions/e2r/workers' then return fakeWorkers end
  if name == 'ge/extensions/e2r/bridge_codec' then return fakeCodec end
  return old(name)
end
'''


# the land on the engine's block (turf.lua GROUND v2): what native.lua asks of turf.lua
GROUND = '''
package.loaded['ge/extensions/e2r/turf'] = {active = function() return true end, GROUND = true,
  GROUND_SET = {physics = false, detail = false}}
'''


class PoolScheduleTests(unittest.TestCase):
    def make(self, park=True, every=1, ground=False):
        lua, mod, cv = test_native.NativeTests().make(test_native.fixture_v2(10), prelude=POOL + (GROUND if ground else ''))
        lua.globals().nativeModule = mod
        lat, lon = test_native.geographic(1250, 4750)
        mod.land(cv(dict(seq=21, lat=lat, lon=lon)))
        mod.pool(True)
        if not park:
            lua.execute('''
              local function upvalue(f, name)
                for k = 1, 200 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end
              end
              upvalue(upvalue(nativeModule.update, 'buildTile'), 'REMOTE').park = false
            ''')
        for _ in range(600):
            lua.globals().pool.tick()
            mod.update(.016, 2)
            if mod.status().job.state != 'working':
                break
        self.assertEqual(mod.status().job.state, 'ready')
        # the tiles of the landing were built whole (their grass is in their scene)
        self.landed = set(mod.status().stream.ready.keys())
        lua.globals().pool.every = every
        return lua, mod, cv

    # (36 m/s: under native.lua PATH.sceneOff, 40, from which no scene is built with the pool, and
    # over REMOTE.roadStopFrom, 20, so a job stops after its road and after its scene)
    def drive(self, lua, mod, cv, frames=1500, speed=36.0, x=1250.0):
        pool = lua.globals().pool
        most = 0
        for _ in range(frames):
            x += speed / 60
            mod.pose(cv(dict(x=x, y=4750, vx=speed, vy=0, state='driving')))
            pool.tick()
            mod.update(.016, 4)
            most = max(most, mod.status().stream.parkedGrass or 0)
        return x, most

    def stand(self, lua, mod, cv, x, frames=4000):
        pool = lua.globals().pool
        mod.pose(cv(dict(x=x, y=4750, vx=0, vy=0, state='driving')))
        for _ in range(frames):
            pool.tick()
            mod.update(.016, 4)

    def test_the_landing_goes_through_the_pool_without_a_stop(self):
        lua, mod, _ = self.make()
        pool = lua.globals().pool
        self.assertGreater(mod.pool().sent, 0)
        # a landing's tiles are built whole: nothing parks
        self.assertEqual(pool.parks, 0)
        self.assertEqual(mod.pool().fell, 0)

    def test_a_tile_stops_after_its_scene_and_its_grass_comes_in_its_turn(self):
        # workers slow enough to be busy most of the drive: a tile takes one of them 180 frames
        lua, mod, cv = self.make(every=12)
        pool = lua.globals().pool
        x, most = self.drive(lua, mod, cv)
        stream = mod.status().stream
        self.assertGreater(pool.parks, 0)
        self.assertGreater(pool.goes, 0)
        # the scheduler keeps more grass builds waiting than it would of its own (4), up to the pool's 12
        self.assertLessEqual(most, 12)
        self.assertLessEqual(pool.parkedMost, 12)
        # a parked job is told to go on while its worker is busy only when the car is nearly there
        for eta in pool.goBusy.values():
            self.assertLessEqual(eta, 8, 'grass asked of a busy worker for a tile still far away')
        # no job was thrown away in the middle of its grass by the scheduler's own limit
        self.assertEqual(stream.lost.grass, 0)
        # stopped: every near tile gets its grass, nothing stays parked, nothing failed
        self.stand(lua, mod, cv, x)
        stream = mod.status().stream
        self.assertEqual(stream.parkedGrass, 0)
        self.assertEqual(stream.grassLost, 0)
        self.assertEqual(len(list(stream.failed.keys())), 0)
        self.assertEqual(mod.pool().fell, 0)
        near = [key for key, due in stream.wanted.items() if due < 1e6 and key not in self.landed]
        self.assertTrue(near)
        for key in near:
            self.assertTrue(stream.scenes[key], key)
            self.assertTrue(stream.grass[key], key)
        parked = sum(w.parked for w in pool.workers.values())
        self.assertEqual(parked, 0)

    def test_the_land_comes_with_every_road_at_speed(self):
        # (2.12, the user: with the engine's block the ground was often transparent or not there:
        # the land rode the grass layer, which no fast car waits for. At 60 m/s, over PATH.sceneOff,
        # a job parks after its road and no scene is built: the land comes all the same, as soon as
        # its worker has made it, not at a scene's turn that never comes.)
        lua, mod, cv = self.make(every=12, ground=True)
        pool = lua.globals().pool
        frame, road_at, ground_at = [0], {}, {}
        mod.onGround = lambda key, grid: ground_at.setdefault(key, (frame[0], grid.key))
        x, speed = 1250.0, 60.0
        for f in range(1500):
            frame[0] = f
            x += speed / 60
            mod.pose(cv(dict(x=x, y=4750, vx=speed, vy=0, state='driving')))
            pool.tick()
            mod.update(.016, 4)
            for key in mod.status().stream.ready.keys():
                road_at.setdefault(key, f)
        roads = [key for key in road_at if key not in self.landed]
        self.assertGreaterEqual(len(roads), 4)
        self.assertGreater(pool.parks, 0)
        for key in roads:
            self.assertIn(key, ground_at)
            at, of = ground_at[key]
            self.assertEqual(of, key)
            # (the grid is three of the worker's steps after the road here: 36 frames)
            self.assertLessEqual(at - road_at[key], 48, key)
        stream = mod.status().stream
        self.assertEqual(stream.scenes and len([k for k in roads if stream.scenes[k]]), 0)
        self.assertEqual(len(list(stream.failed.keys())), 0)
        self.assertEqual(mod.pool().fell, 0)

    def test_roads_come_sooner_when_the_grass_waits(self):
        # the same drive with jobs built to their end (as until 24.11) and with the stop: the
        # frames a near road was missing under the car's nose
        def missing(park):
            lua, mod, cv = self.make(park, every=12)
            pool = lua.globals().pool
            x, late = 1250.0, 0
            for _ in range(1500):
                x += 1.0
                mod.pose(cv(dict(x=x, y=4750, vx=60, vy=0, state='driving')))
                pool.tick()
                mod.update(.016, 4)
                stream = mod.status().stream
                # the tile 4 s ahead
                ahead = f'{int((x + 240) // 500)}_{int(4750 // 500)}'
                if stream.ready[ahead] is None:
                    late += 1
            return late, pool.parks, pool.cancelledInGrass
        late_whole, parks_whole, _ = missing(False)
        late_parked, parks_parked, _ = missing(True)
        self.assertEqual(parks_whole, 0)
        self.assertGreater(parks_parked, 0)
        self.assertLessEqual(late_parked, late_whole)

    def in_flight(self, lua, mod, cv):
        """Drive until a worker has a tile of the drive in hand; its key and the car's x."""
        pool = lua.globals().pool
        x = 1250.0
        for _ in range(1500):
            x, _ = self.drive(lua, mod, cv, frames=1, x=x)
            keys = [job.key for job in pool.jobs.values() if job.state == 'running' and job.key not in self.landed]
            if keys:
                return keys[0], x
        self.fail('no job of the drive was ever in a worker')

    def test_a_tile_built_again_gives_its_workers_job_up(self):
        # (until 30.11 rebuild dropped a build of the game thread only: a worker went on with the
        # tile as it was asked for before, and its parts came in as the new tile's)
        lua, mod, cv = self.make(every=12)
        pool = lua.globals().pool
        key, x = self.in_flight(lua, mod, cv)
        old = [job.id for job in pool.jobs.values() if job.key == key]
        before = pool.cancelled
        mod.rebuild(key)
        self.assertGreater(pool.cancelled, before)
        self.assertFalse([job.id for job in pool.jobs.values() if job.id in old])
        self.assertEqual(mod.pool().waiting, len([1 for job in pool.jobs.values() if job.state == 'running']))
        # the tile is built again, from a job of its own
        self.stand(lua, mod, cv, x)
        stream = mod.status().stream
        self.assertTrue(stream.ready[key], key)
        self.assertEqual(len(list(stream.failed.keys())), 0)
        self.assertEqual(mod.pool().fell, 0)

    def test_builds_in_flight_are_given_up_and_wanted_tiles_start_again(self):
        lua, mod, cv = self.make(every=12)
        pool = lua.globals().pool
        _, x = self.in_flight(lua, mod, cv)
        x, _ = self.drive(lua, mod, cv, frames=200, x=x)
        self.assertGreater(mod.cancelBuilds(), 0)
        # nothing is left in the workers or waiting for them, and what was built stays
        self.assertEqual(len(list(pool.jobs.keys())), 0)
        self.assertEqual(mod.pool().waiting, 0)
        stream = mod.status().stream
        self.assertEqual(stream.parkedGrass or 0, 0)
        for key in self.landed:
            self.assertTrue(stream.ready[key], key)
        # stopped: every near tile is built to its grass all the same
        self.stand(lua, mod, cv, x)
        stream = mod.status().stream
        self.assertEqual(len(list(stream.failed.keys())), 0)
        self.assertEqual(mod.pool().fell, 0)
        near = [key for key, due in stream.wanted.items() if due < 1e6 and key not in self.landed]
        self.assertTrue(near)
        for key in near:
            self.assertTrue(stream.scenes[key], key)
            self.assertTrue(stream.grass[key], key)
        self.assertEqual(sum(w.parked for w in pool.workers.values()), 0)


if __name__ == '__main__':
    unittest.main()
