-- The developer's loop inside the game (earthng/dev/dev.py, docs: Knowledge/docs/DEV_MODE.md).
-- Only a development profile has this extension (test_world.py --dev puts it into
-- mods/unpacked/earthng_dev beside a mirror of the repository's mod/lua and mod/ui, which the
-- game serves over the planet ZIP's copies and reads from the disk every time).
--
-- Commands come through the probe (earthng/probe/lua/ge/extensions/e2rprobe.lua): dev.py sends
-- `return e2rdev.push({...})` and reads the answer. Every function here answers with JSON text,
-- at once or as a probe task that ends when the work has.
--
-- Parts: a module takes its file anew (push), tiles are built again (again), the watchdog
-- (events: what went wrong, the moment it did), the bench (one structure in front of the car).
local M = {}
local PREFIX = 'ge/extensions/e2r/'

local function world() return rawget(_G, 'e2r_world') end
local function mod(name) return package.loaded[PREFIX .. name] end
local function P() local p = rawget(_G, 'e2rprobe'); return p and p.P end
local function answer(value) return jsonEncode(value) end
-- a task of the probe: fn runs every frame until it returns a table, which is the answer
local function task(fn)
  return P().task(function(...)
    local value = fn(...)
    if value ~= nil then return answer(value) end
  end)
end

local function carPos()
  local veh = getPlayerVehicle(0)
  return veh and veh:getPosition() or nil
end

-- --- the watchdog ------------------------------------------------------------------------------
-- An event is said once when it happens: a line in e2r_dev/events.jsonl, a message on the
-- screen, the game's log. dev.py reads the file after every command. The same kind of event is
-- not said again within WATCH.every[id] s (10 by default); how many were held back is counted.
local WATCH = {on = true, serial = 0, clock = 0, last = {}, muted = {}, counts = {}, recent = {},
  every = {frame100 = 5, tile_stuck = 60}, quietUntil = 0,
  -- ms a frame, m under where the car stood a second ago, s a near tile may stand unfinished
  FRAME = 100, FALL = 4, STUCK = 90, NEAR = 200}
M.WATCH = WATCH

local function event(id, severity, text, data)
  WATCH.counts[id] = (WATCH.counts[id] or 0) + 1
  local every = WATCH.every[id] or 10
  if WATCH.last[id] and WATCH.clock - WATCH.last[id] < every then
    WATCH.muted[id] = (WATCH.muted[id] or 0) + 1
    return
  end
  WATCH.last[id] = WATCH.clock
  WATCH.serial = WATCH.serial + 1
  local p = carPos()
  local W = world()
  local e = {n = WATCH.serial, t = math.floor(WATCH.clock * 10) / 10, id = id, severity = severity, text = text, data = data,
    tile = W and W.labTile and W.labTile() or nil, car = p and {math.floor(p.x), math.floor(p.y), math.floor(p.z * 10) / 10} or nil}
  WATCH.recent[#WATCH.recent + 1] = e
  if #WATCH.recent > 200 then table.remove(WATCH.recent, 1) end
  local f = io.open('e2r_dev/events.jsonl', 'a')
  if f then f:write(jsonEncode(e), '\n'); f:close() end
  log(severity == 'error' and 'E' or 'W', 'e2rdev', id .. ': ' .. text)
  pcall(function() ui_message('EarthNG dev: ' .. text, 8, 'e2rdev_' .. id) end)
end
M.event = event

-- the car against the ground: every frame its fall, four times a second a ray down
local function watchPhysics(dt, state)
  local p = carPos()
  if not p or state ~= 'driving' then WATCH.z = nil; return end
  WATCH.zAt = (WATCH.zAt or 0) + dt
  if not WATCH.z then WATCH.z, WATCH.zAt = p.z, 0 end
  -- (a second's window: a jump off a kerb is not a fall, 4 m in a second with no ground is)
  if p.z < WATCH.z - WATCH.FALL then
    event('fell', 'error', string.format('the car fell %.1f m in %.1f s', WATCH.z - p.z, WATCH.zAt), {from = WATCH.z, to = p.z})
    WATCH.z, WATCH.zAt = p.z, 0
  elseif WATCH.zAt > 1 then
    WATCH.z, WATCH.zAt = p.z, 0
  end
  WATCH.rayAt = (WATCH.rayAt or 0) + dt
  if WATCH.rayAt < .25 or not castRayStatic then return end
  WATCH.rayAt = 0
  local ok, d = pcall(castRayStatic, vec3(p.x, p.y, p.z + 2), vec3(0, 0, -1), 60)
  if ok and type(d) == 'number' then
    if d >= 60 then
      WATCH.holes = (WATCH.holes or 0) + 1
      -- (two looks in a row: one may fall between two collision rebuilds)
      if WATCH.holes >= 2 then event('no_ground', 'error', 'nothing to stand on within 58 m under the car', {z = p.z}) end
    else
      WATCH.holes = 0
    end
  end
end

-- once a second: what the world says of itself
local function watchWorld()
  local W, native = world(), mod('native')
  if not (W and W.devState) then return end
  local ok, st = pcall(W.devState, WATCH.NEAR)
  if not ok or type(st) ~= 'table' then
    event('dev_state', 'error', 'world.devState failed: ' .. tostring(st))
    return
  end
  WATCH.state = st.state
  if st.error and st.error ~= WATCH.worldError then
    event('world_error', 'error', 'the mod reports: ' .. tostring(st.error):sub(1, 300))
  end
  WATCH.worldError = st.error
  if (st.errors or 0) > (WATCH.spawnErrors or 0) then
    event('spawn_errors', 'error', string.format('%d object(s) failed to spawn', st.errors - (WATCH.spawnErrors or 0)))
  end
  WATCH.spawnErrors = st.errors or 0
  if st.state ~= 'driving' then return end
  local p = carPos()
  local veh = getPlayerVehicle(0)
  local speed = veh and veh:getVelocity():length() or 0
  for key, tile in pairs(st.tiles) do
    if tile.failed then
      event('tile_failed', 'error', 'tile ' .. key .. ' failed to load', {key = key})
    elseif speed < 5 and (not tile.road or not tile.scene) and (tile.age or 0) > WATCH.STUCK then
      event('tile_stuck', 'warning', string.format('tile %s, %.0f m away, stands %s for %.0f s', key, tile.d or 0,
        tile.road and 'without its scene' or 'without its road', tile.age), {key = key})
    end
  end
  -- a tile taken again that nobody asked to build again: the redraw of what stood
  local again = type(st.takes) == 'table' and type(st.takes.near) == 'table' and st.takes.near[2] or 0
  if WATCH.again and again > WATCH.again and WATCH.clock > WATCH.quietUntil then
    event('retaken', 'warning', string.format('%d near tile(s) were built and drawn again unasked', again - WATCH.again))
  end
  WATCH.again = again
  if native and native.pool then
    local pool = native.pool()
    if pool.broken and pool.broken ~= WATCH.broken then
      event('worker_broken', 'error', 'a tile worker did not load: ' .. tostring(pool.broken):sub(1, 300))
    end
    WATCH.broken = pool.broken
    if (pool.failed or 0) > (WATCH.failedJobs or 0) then
      -- (the text: the error's own line; the whole of it, with the worker's stack, in the data)
      local whole = tostring(pool.error or pool.lastError or '?')
      event('worker_failed', 'error', string.format('%d tile job(s) failed in a worker: %s', pool.failed - (WATCH.failedJobs or 0),
        (whole:match('^[^\n]*') or whole):sub(1, 240)), {error = whole:sub(1, 3000)})
    end
    WATCH.failedJobs = pool.failed or 0
  end
end

-- The tiles' materials whose maps are not files: what draws as "No Texture". Looked at on
-- demand (dev.py look) and after tiles are built again: it walks every material of the mod.
function M.materials()
  local missing, checked = {}, 0
  local names = scenetree.findClassObjects('Material') or {}
  for _, name in ipairs(names) do
    if type(name) == 'string' and name:sub(1, 3) == 'e2r' then
      local mat = scenetree.findObject(name)
      if mat then
        checked = checked + 1
        for _, field in ipairs({'baseColorMap', 'colorMap', 'normalMap', 'roughnessMap', 'opacityMap'}) do
          local ok, path = pcall(function() return mat:getField(field, 0) end)
          if ok and type(path) == 'string' and path ~= '' and not FS:fileExists(path) then
            -- (the game itself reads a .png name as its .dds, a stock asset's usual form)
            local base = path:gsub('%.%w+$', '')
            if not (FS:fileExists(base .. '.dds') or FS:fileExists(base .. '.png') or FS:fileExists(base .. '.jpg')) then
              missing[#missing + 1] = name .. ' ' .. field .. ' ' .. path
            end
          end
        end
      end
    end
  end
  table.sort(missing)
  return {checked = checked, missing = missing}
end

-- art(paths): texture files that changed on the disk (in the unpacked mod, over the planet's):
-- every material of the mod that uses one reads its maps again. A texture swapped under a
-- material and Material:reload() shows at once (probe of 30.11: 1.4 ms a material).
local MAPS = {'baseColorMap', 'colorMap', 'normalMap', 'roughnessMap', 'opacityMap', 'metallicMap', 'ambientOcclusionMap',
  'emissiveMap', 'detailMap', 'detailNormalMap'}
function M.art(paths)
  local want = {}
  for _, path in ipairs(paths or {}) do want[path:lower()] = true end
  local timer, reloaded = hptimer(), {}
  for _, name in ipairs(scenetree.findClassObjects('Material') or {}) do
    if type(name) == 'string' and name:sub(1, 3) == 'e2r' then
      local mat = scenetree.findObject(name)
      local uses = false
      if mat then
        for stage = 0, 1 do
          for _, field in ipairs(MAPS) do
            local ok, path = pcall(function() return mat:getField(field, stage) end)
            if ok and type(path) == 'string' and want[path:lower()] then uses = true end
          end
        end
      end
      if uses then
        pcall(function() mat:reload() end)
        reloaded[#reloaded + 1] = name
      end
    end
  end
  table.sort(reloaded)
  return answer({files = #(paths or {}), reloaded = #reloaded, materials = reloaded, ms = timer:stop()})
end

function M.look()
  local out = M.materials()
  if #out.missing > 0 then
    event('texture_missing', 'error', string.format('%d map(s) of the tiles\' materials are not files, the first: %s', #out.missing, out.missing[1]),
      {missing = out.missing})
  end
  return answer(out)
end

local frameTimer = hptimer()
function M.onUpdate(dtReal)
  local ms = frameTimer:stopAndReset()
  local dt = dtReal or 0
  WATCH.clock = WATCH.clock + dt
  if not WATCH.on then return end
  if WATCH.state == 'driving' and not simTimeAuthority.getPause() then
    if ms > 33 then WATCH.over33 = (WATCH.over33 or 0) + 1 end
    if ms > WATCH.FRAME then
      WATCH.over100 = (WATCH.over100 or 0) + 1
      local W = world()
      local okS, st = pcall(function() return W and W.devState and W.devState(0) end)
      event('frame100', 'warning', string.format('a frame of %.0f ms', ms), {ms = ms, did = okS and type(st) == 'table' and st.did or nil,
        queue = okS and type(st) == 'table' and st.queue or nil})
    end
  end
  local okP, errP = pcall(watchPhysics, dt, WATCH.state)
  if not okP then event('watchdog', 'error', 'the watchdog itself failed: ' .. tostring(errP)) end
  WATCH.worldAt = (WATCH.worldAt or 0) + dt
  if WATCH.worldAt >= 1 then
    WATCH.worldAt = 0
    local okW, errW = pcall(watchWorld)
    if not okW then event('watchdog', 'error', 'the watchdog itself failed: ' .. tostring(errW)) end
  end
end

-- events(after): the events with a number over `after`, and the counts
function M.events(after)
  local list = {}
  for _, e in ipairs(WATCH.recent) do
    if e.n > (after or 0) then list[#list + 1] = e end
  end
  return answer({serial = WATCH.serial, events = list, counts = WATCH.counts, muted = WATCH.muted,
    over33 = WATCH.over33 or 0, over100 = WATCH.over100 or 0})
end

function M.watch(on) WATCH.on = on ~= false; return answer({on = WATCH.on}) end

-- --- a module takes its file anew ------------------------------------------------------------

-- Lua of a module's recipe (earthng/dev/modules.py before/after): `mod` is the module, `W` the world
local function recipe(code, module)
  local fn, err = loadstring(code, '=recipe')
  if not fn then return 'COMPILE ' .. tostring(err) end
  setfenv(fn, setmetatable({mod = module, W = world()}, {__index = _G}))
  local ok, why = pcall(fn)
  return ok and 'ok' or ('ERROR ' .. tostring(why))
end

-- push(entries): entries from modules.plan, in order: {name, worker, data, carry, before, after}.
-- The builds in flight are given up first (a build is a coroutine of the code it began with),
-- then each module is swapped in GE Lua (hotswap.lua), then in every worker's VM.
function M.push(entries)
  local hotswap = require(PREFIX .. 'hotswap')
  local native, workers = mod('native'), mod('workers')
  local out = {swaps = {}, recipes = {}, failed = 0}
  local timer = hptimer()
  out.cancelled = native and native.cancelBuilds and native.cancelBuilds() or 0
  local forWorkers = {}
  for _, e in ipairs(entries) do
    local before = mod(e.name)
    if e.before and before then out.recipes[e.name .. ':before'] = recipe(e.before, before) end
    local res, why = hotswap.reload(e)
    if not res then
      out.failed = out.failed + 1
      event('swap_failed', 'error', e.name .. '.lua was not taken: ' .. tostring(why):sub(1, 300))
    end
    out.swaps[e.name] = res or ('ERROR ' .. tostring(why))
    if res and res ~= 'absent' and e.after then out.recipes[e.name .. ':after'] = recipe(e.after, mod(e.name)) end
    if e.worker then forWorkers[#forWorkers + 1] = {name = e.name, data = e.data, carry = e.carry} end
  end
  for _, said in pairs(out.recipes) do
    if said ~= 'ok' then out.failed = out.failed + 1 end
  end
  out.geMs = timer:stopAndReset()
  if out.failed > 0 or #forWorkers == 0 or not (workers and workers.reload) then return answer(out) end
  local r = workers.reload(forWorkers)
  if r.sent == 0 then
    out.workers = {sent = 0}
    return answer(out)
  end
  return task(function()
    local ms = timer:stop()
    if r.answered < r.sent and ms < 6000 then return end
    -- (what the VMs said, each different answer once)
    local said = {}
    for _, text in pairs(r.said) do said[text] = (said[text] or 0) + 1 end
    out.workers = {sent = r.sent, answered = r.answered, failed = r.failed, ms = ms, said = said}
    if r.answered < r.sent or r.failed > 0 then
      out.failed = out.failed + 1
      event('swap_failed', 'error', string.format('the workers did not all take the modules: %d of %d answered, %d failed',
        r.answered, r.sent, r.failed), {said = said})
    end
    return out
  end)
end

-- --- a tile is built again -------------------------------------------------------------------

local function size(name)
  local g = scenetree.findObject(name)
  if not g then return -1 end
  local ok, n = pcall(function() return g:size() end)
  if not ok then ok, n = pcall(function() return g:getCount() end) end
  return ok and n or 0
end

-- the near tiles that stand within `radius` m of the car (their road group exists), the car's first
local function keysAround(radius)
  local native = mod('native')
  local p = carPos()
  if not (native and native.tileAt and p) then return {} end
  local keys, seen = {}, {}
  local function take(x, y)
    local key = native.tileAt(x, y)
    if key and not seen[key] then
      seen[key] = true
      if size('E2RT_' .. key) >= 0 then keys[#keys + 1] = key end
    end
  end
  take(p.x, p.y)
  local step = 100
  for dx = -radius, radius, step do
    for dy = -radius, radius, step do
      if dx * dx + dy * dy <= radius * radius then take(p.x + dx, p.y + dy) end
    end
  end
  return keys
end

-- The highest point of what stands in a tile's groups over the car, and how much stands there:
-- numbers for "did it change", whatever the camera looks at (d2: the car stood 11 m from its
-- tile's edge and the buildings in the still were the neighbours').
function M.tileNumbers(key)
  local best, n = -math.huge, 0
  local counts = {}
  for _, prefix in ipairs({'E2RT_', 'E2RS_', 'E2RD_'}) do
    local name = prefix .. key
    local g = scenetree.findObject(name)
    local count = g and size(name) or -1
    counts[prefix] = count
    for i = 0, count - 1 do
      local ok, z = pcall(function()
        local o = g:getObject(i)
        o = Sim.upcast(o) or o
        return o:getWorldBox().maxExtents.z
      end)
      if ok and type(z) == 'number' then best, n = math.max(best, z), n + 1 end
    end
  end
  local p = carPos()
  return {key = key, road = counts.E2RT_, scene = counts.E2RS_, decor = counts.E2RD_, boxes = n,
    topOverCar = p and n > 0 and (best - p.z) or nil}
end

function M.measure(key)
  local W = world()
  key = key or (W and W.labTile and W.labTile())
  if not key then return answer({error = 'no tile under the car'}) end
  local p = carPos()
  local out = M.tileNumbers(key)
  out.car = p and {x = p.x, y = p.y, z = p.z, inTile = {x = p.x % 500, y = p.y % 500}} or nil
  return answer(out)
end

-- again{radius = m | all = true, hold = 'none' | 'pause'}: build the tiles round the car again
-- and wait until each has its road and its scene, they stop growing and the tile that stood
-- for it meanwhile is gone.
-- hold: 'none' (the default: world.lua keeps the old tile standing until the new one does,
-- LIMIT.stage) or 'pause' (the game paused meanwhile, as before the swap in place).
-- carFellM: how far the car is under where it stood at the end; carDipM: at its lowest meanwhile.
function M.again(opts)
  opts = opts or {}
  local W = world()
  if not (W and W.tileAgain and W.labTile) then return answer({error = 'no world'}) end
  local own = W.labTile()
  if not own then return answer({error = 'no tile under the car'}) end
  local keys = opts.all and {own} or keysAround(opts.radius or 0)
  if #keys == 0 then keys = {own} end
  local veh = getPlayerVehicle(0)
  local z0 = veh and veh:getPosition().z
  local before = {}
  for _, key in ipairs(keys) do before[key] = M.tileNumbers(key) end
  local hold = opts.hold or 'none'
  local paused = hold == 'pause' and not simTimeAuthority.getPause()
  if paused then simTimeAuthority.pause(true) end
  local timer = hptimer()
  local limit = (opts.timeout or 180) * 1000
  -- (what is asked for here is no redraw of its own)
  WATCH.quietUntil = WATCH.clock + limit / 1000 + 5
  local eventsFrom = WATCH.serial
  local dropped = 0
  if opts.all then
    dropped = W.tileAgain(nil)
  else
    for _, key in ipairs(keys) do dropped = dropped + (W.tileAgain(key) or 0) end
  end
  local state = {}
  for _, key in ipairs(keys) do state[key] = {} end
  local lowest = z0
  return task(function()
    local ms = timer:stop()
    local waiting = 0
    if veh and lowest then lowest = math.min(lowest, veh:getPosition().z) end
    local okS, st = pcall(function() return W.devState and W.devState() end)
    st = okS and type(st) == 'table' and st or nil
    for _, key in ipairs(keys) do
      local s = state[key]
      local road, scene = size('E2RT_' .. key), size('E2RS_' .. key)
      if road > 0 and not s.roadS then s.roadS = ms / 1000 end
      if scene > 0 and not s.sceneS then s.sceneS = ms / 1000 end
      local now = road .. '/' .. scene
      if now ~= s.last then s.last, s.since = now, ms end
      local done = road > 0 and scene > 0 and ms - s.since > 1500
      if done and st then
        local tile = st.tiles[key]
        done = tile ~= nil and tile.scene == true and st.staging[key] == nil
        if done and not s.sceneDoneS then s.sceneDoneS = ms / 1000 end
      end
      if not done then waiting = waiting + 1 end
    end
    -- (a build that failed will not finish: no reason to wait the limit out)
    local broke
    for _, e in ipairs(WATCH.recent) do
      if e.n > eventsFrom and (e.id == 'worker_failed' or e.id == 'tile_failed' or e.id == 'world_error') then broke = e.text end
    end
    if waiting > 0 and ms < limit and not (broke and ms > 4000) then return end
    if paused then simTimeAuthority.pause(false) end
    WATCH.quietUntil = WATCH.clock + 5
    local z1 = veh and veh:getPosition().z
    local tiles = {}
    for _, key in ipairs(keys) do
      local s = state[key]
      tiles[#tiles + 1] = {key = key, roadS = s.roadS, sceneS = s.sceneS, settledS = s.sceneDoneS or (s.since and s.since / 1000),
        before = before[key], after = M.tileNumbers(key)}
    end
    local seen = {}
    for _, e in ipairs(WATCH.recent) do
      if e.n > eventsFrom then seen[#seen + 1] = e.id .. ': ' .. e.text end
    end
    return {dropped = dropped, hold = hold, seconds = ms / 1000, timeout = waiting > 0 and not broke or nil, failed = broke,
      carFellM = z0 and z1 and (z0 - z1) or nil, carDipM = z0 and lowest and (z0 - lowest) or nil, own = own, tiles = tiles,
      events = seen}
  end)
end

-- --- the bench: one structure in front of the car ----------------------------------------------
-- A target is a Lua file that returns function(scene, api, params): it draws into `scene`, a
-- collector of the generator (scene.polygon(kind, points, up), scene.quad(kind, a, b, c, d),
-- scene.triangle(kind, a, b, c): points {x, y, z, [u, v]} in metres, the material e2rf_<kind>),
-- round the origin api.at {x, y, z}: 20 m in front of the car, on the ground there. api.prims:
-- kit.lua's primitives; api.require(name): a module of the mod. The file is run anew at every
-- call; what it drew the time before leaves the scene.
local BENCH = {serial = 0}

local function groundAt(x, y, z)
  -- (from just over the car's height: from high up the ray stops on the bench's own last structure)
  local ok, d = pcall(castRayStatic, vec3(x, y, z + 3), vec3(0, 0, -1), 400)
  if ok and type(d) == 'number' and d > 0 and d < 400 then return z + 3 - d end
  return z
end

-- bench{file = a path under the game's file system, params, distance, keep}
function M.bench(opts)
  opts = opts or {}
  local W, generator = world(), mod('generator')
  if not (W and W.devSpawn and generator and generator.collect) then
    return answer({error = 'no bench: world.devSpawn and generator.collect are not there (a planet older than the loop?)'})
  end
  local timer = hptimer()
  local src = readFile(opts.file)
  if not src then return answer({error = 'no file ' .. tostring(opts.file)}) end
  local chunk, err = loadstring(src, '@' .. tostring(opts.file))
  if not chunk then
    event('bench_failed', 'error', 'the bench target does not compile: ' .. tostring(err))
    return answer({error = tostring(err)})
  end
  -- where: in front of the car the first time, the same place after (keep = false: in front again)
  local veh = getPlayerVehicle(0)
  local p = carPos()
  if not p then return answer({error = 'no car'}) end
  if not BENCH.at or opts.keep == false then
    local dir = veh:getDirectionVector()
    local flat = vec3(dir.x, dir.y, 0)
    if flat:length() < .01 then flat = vec3(0, 1, 0) end
    flat = flat:normalized()
    local d = opts.distance or 20
    local x, y = p.x + flat.x * d, p.y + flat.y * d
    BENCH.at = {x = x, y = y, z = groundAt(x, y, p.z), yaw = math.atan2(flat.y, flat.x)}
  end
  local at = BENCH.at
  BENCH.serial = BENCH.serial + 1
  local reach = opts.reach or 120
  local scene = generator.collect({at.x - reach, at.y - reach, at.x + reach, at.y + reach}, 'bench' .. BENCH.serial, 'scene')
  local kit = mod('kit')
  local api = {at = at, params = opts.params or {}, prims = kit and kit.prims or nil, generator = generator,
    require = function(name) return require(PREFIX .. name) end}
  local buildMs
  local ok, why = pcall(function()
    local target = chunk()
    assert(type(target) == 'function', 'the target must return function(scene, api, params)')
    target(scene, api, api.params)
    scene.finish()
    buildMs = timer:stopAndReset()
  end)
  if not ok then
    event('bench_failed', 'error', 'the bench target failed: ' .. tostring(why):sub(1, 400))
    return answer({error = tostring(why)})
  end
  local triangles, mats = 0, {}
  for _, it in ipairs(scene.items) do
    triangles = triangles + (it.triangles or 0)
    for _, name in ipairs(it.mats or {}) do mats[name] = true end
  end
  local n, spawnMs, failed = W.devSpawn(scene.items, 'bench')
  if failed then event('bench_failed', 'error', 'a bench object did not spawn: ' .. tostring(failed):sub(1, 300)) end
  local names = {}
  for name in pairs(mats) do names[#names + 1] = name end
  table.sort(names)
  return answer({objects = n, triangles = triangles, materials = names, buildMs = buildMs, spawnMs = spawnMs,
    at = at, error = failed})
end

function M.benchClear()
  local W = world()
  if W and W.devSpawn then W.devSpawn({}, 'bench') end
  BENCH.at = nil
  return answer({cleared = true})
end

-- --- what the agent looks at -----------------------------------------------------------------

-- view{eye = {x, y, z}, target = {x, y, z}, fov}: metres from the car (x east, y north, z up),
-- or one of the names: 'over' (behind and above), 'top' (straight down), 'bench' (at the bench).
-- view(false): the car's own camera again.
local VIEWS = {over = {eye = {-60, -60, 45}, target = {0, 0, 5}}, top = {eye = {0, -1, 260}, target = {0, 0, 0}},
  street = {eye = {-14, -14, 4}, target = {0, 0, 2}}}
function M.view(spec)
  if spec == false or spec == nil then
    pcall(function()
      if WATCH.fov0 then core_camera.setFOV(0, WATCH.fov0) end
      commands.setGameCamera()
    end)
    return answer({view = 'car'})
  end
  local p = carPos()
  if not p then return answer({error = 'no car'}) end
  local base = p
  if spec == 'bench' and BENCH.at then
    base = vec3(BENCH.at.x, BENCH.at.y, BENCH.at.z)
    spec = {eye = {-48, -40, 26}, target = {0, 0, 14}}
  elseif type(spec) == 'string' then
    spec = VIEWS[spec]
  end
  if type(spec) ~= 'table' or not spec.eye then return answer({error = 'no such view'}) end
  local target = spec.target or {0, 0, 0}
  local eye, at = base + vec3(spec.eye[1], spec.eye[2], spec.eye[3]), base + vec3(target[1], target[2], target[3])
  local ok, err = pcall(function()
    local q = quatFromDir(at - eye, vec3(0, 0, 1))
    commands.setFreeCamera()
    core_camera.setPosRot(0, eye.x, eye.y, eye.z, q.x, q.y, q.z, q.w)
    WATCH.fov0 = WATCH.fov0 or core_camera.getFovDeg()
    core_camera.setFOV(0, spec.fov or WATCH.fov0)
  end)
  return answer({view = ok and 'free' or nil, error = not ok and tostring(err) or nil})
end

function M.shot(name)
  local path = 'screenshots/e2r-dev-' .. name
  createScreenshot2({filename = path, writeJPG = false, superSampling = 1})
  local timer = hptimer()
  return task(function() if timer:stop() > 1500 then return {file = path .. '.png'} end end)
end

-- land at a place, as the picker does (world.lua M.devLand); the answer when the car stands there
function M.land(lat, lon)
  local W = world()
  if not (W and W.devLand) then return answer({error = 'no world.devLand'}) end
  local timer = hptimer()
  local asked = W.devLand(lat, lon)
  if not asked then return answer({error = 'no pack covers this point'}) end
  local left
  return task(function()
    local st = W.devState(0)
    if st.state ~= 'driving' then left = true end
    local ms = timer:stop()
    if (left and st.state == 'driving') or ms > 600000 then
      return {landed = st.state == 'driving', seconds = ms / 1000, tile = W.labTile()}
    end
  end)
end

-- The world again inside the running game, for a change in what holds it (world.lua, native.lua,
-- workers.lua and the like: modules.py tier C). The extension is unloaded, every module of the
-- mod forgotten, the extension loaded from its files, the level started again (the engine takes
-- every object of the level away itself) and the place landed on as test_world.py asked for it
-- (dev.py stamps /e2r-world-test.json anew before this). The game's own start, its shaders and
-- the mounted packs stay. The answer when the car stands there again.
function M.restart()
  local timer = hptimer()
  local out = {}
  -- (after the level has gone: its objects first, then the files and the code they were made
  -- with. Unloading the world first took the workers' shape files from under shapes still in
  -- the scene, and the engine said so a thousand times, probe of 30.11.)
  local function again()
    local okU, errU = pcall(extensions.unload, 'e2r_world')
    local names = {}
    for name in pairs(package.loaded) do
      if type(name) == 'string' and name:find('extensions/e2r/', 1, true) then names[#names + 1] = name end
    end
    for _, name in ipairs(names) do package.loaded[name] = nil end
    rawset(_G, 'e2r_world', nil)
    local okL, errL = pcall(extensions.load, 'e2r_world')
    out.modules, out.levelGoneS = #names, timer:stop() / 1000
    if not okU then out.unloadError = tostring(errU) end
    if not okL or not world() then
      out.error = 'the world did not load again: ' .. tostring(errL)
      event('restart_failed', 'error', out.error)
      return
    end
    local okS, errS = pcall(function() freeroam_freeroam.startFreeroam('levels/e2r_world/') end)
    if not okS then out.error = 'the level did not start again: ' .. tostring(errS) end
    out.swapped = true
  end
  WATCH.state, WATCH.z, WATCH.again, WATCH.worldError = nil, nil, nil, nil
  WATCH.quietUntil = WATCH.clock + 120
  local ok, err = pcall(function()
    if scenetree.MissionGroup then endActiveGameMode(again) else again() end
  end)
  if not ok then return answer({error = 'the level did not end: ' .. tostring(err)}) end
  return task(function()
    local ms = timer:stop()
    if out.error then return out end
    local W = out.swapped and world()
    local okS, st = pcall(function() return W and W.devState and W.devState(0) end)
    st = okS and type(st) == 'table' and st or nil
    if st and st.state == 'driving' then
      out.restarted, out.seconds, out.tile = true, ms / 1000, W.labTile and W.labTile()
      return out
    end
    if ms > 600000 then
      out.error, out.state, out.seconds = 'no landing after the restart', st and st.state, ms / 1000
      return out
    end
  end)
end

function M.status()
  local W, native, workers = world(), mod('native'), mod('workers')
  local out = {world = W ~= nil, frames = P().frames(300)}
  if W and W.labTile then out.tile = W.labTile() end
  local p = carPos()
  if p then out.car = {x = p.x, y = p.y, z = p.z} end
  local st = native and native.status and native.status()
  local stream = st and st.stream
  if stream then out.stream = {building = stream.building, built = stream.built, queued = stream.queued} end
  if native and native.pool then
    local pool = native.pool()
    out.pool = {on = pool.on, workers = pool.workers, free = pool.free, waiting = pool.waiting, broken = pool.broken,
      failed = pool.failed, lastError = pool.lastError}
  end
  local r = workers and workers.reloaded and workers.reloaded()
  if r then out.lastReload = {sent = r.sent, answered = r.answered, failed = r.failed} end
  if W and W.devState then
    local ok, ds = pcall(W.devState, WATCH.NEAR)
    if ok and type(ds) == 'table' then
      local near, unfinished, staging = 0, 0, 0
      for _, tile in pairs(ds.tiles) do
        near = near + 1
        if not (tile.road and tile.scene) then unfinished = unfinished + 1 end
      end
      for _ in pairs(ds.staging) do staging = staging + 1 end
      out.world = {state = ds.state, queue = ds.queue, graves = ds.graves, near = near, unfinished = unfinished,
        staging = staging, error = ds.error}
    end
  end
  out.watch = {on = WATCH.on, events = WATCH.serial, counts = WATCH.counts, over33 = WATCH.over33 or 0, over100 = WATCH.over100 or 0}
  return answer(out)
end

function M.onExtensionLoaded()
  setExtensionUnloadMode(M, 'manual')
  pcall(function() FS:directoryCreate('/e2r_dev') end)
  log('I', 'e2rdev', 'the developer loop is on (earthng/dev)')
end

return M
