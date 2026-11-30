-- The one TerrainBlock the physics has: does a car stand on it, and how it follows a change.
-- (test_world.py --manual --probe, landed; research/terrain/session.sh):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/terrain/p_terrain3.lua
--
-- p_terrain2 (out/terrain/t2): the physics has ONE terrain. be:reloadCollision gives it the first
-- TerrainBlock of the scene; a new file on a block (terrainFile + postApply) gives it that block at
-- once, with no rebuild. Samples changed in place are not seen by a ray (not tried: after a rebuild).
-- Here turf.lua's block is deleted first, so the probe's own are the only ones.
--   OWN   block X made, the rebuild: met (the first block)
--   CAR   the car put on X: does it stand
--   EDIT  samples of X raised in place: seen after updateGrid / after the rebuild
--   TWO   block Y made, the rebuild: which is met; Y given a new file: which; the rebuild again: which
--   MOVE  X (met after the rebuild) moved 40 m: met at the old place or the new; after the rebuild
--   DEL   X deleted while the physics has it: is its ground still met; after the rebuild: is Y
local ffi = require('ffi')
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local okS, S = pcall(function() return W.dbg().S end)
if not okS then S = nil end

local SKY, MAXH, DIR = 300, 64, 'e2r_stream/terrprobe'
local floor, sin, cos, abs = math.floor, math.sin, math.cos, math.abs
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
if not (T and T.ready and T.ready()) then return {error = 'turf layers not in this planet'} end
local car0 = veh:getPosition()
local AX, AY, BASE = car0.x, car0.y, car0.z + SKY
local stamp, serial = os.time() % 100000, 0
local made = {}

local function H(x, y) return 20 + 8 * sin((x - AX) / 40) + 6 * cos((y - AY) / 55) end
local function r1(v) return floor(v * 10 + .5) / 10 end
local function r3(v) return floor(v * 1000 + .5) / 1000 end

local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return tonumber(metrics[name]) or -1
end
local function hold()
  if S then S.collisionAt = (S.now or 0) + 30 end
  T.at = (S and S.now or 0) + 30
end
local function frames(n)
  local list = {}
  for i = 1, n do
    local ms = coroutine.yield()
    list[i] = string.format('%.1f/%.1f/%.1f', ms, metric('Render'), metric('RenderShadows'))
  end
  return list
end

local function bytes(N, sq, x0, y0, dz)
  local heights = ffi.new('uint16_t[?]', N * N)
  local layers = ffi.new('uint8_t[?]', N * N)
  local k, scale = 0, 65535 / MAXH
  for j = 0, N - 1 do
    local y = y0 + j * sq
    for i = 0, N - 1 do
      heights[k] = floor((H(x0 + i * sq, y) + (dz or 0)) * scale + .5)
      k = k + 1
    end
  end
  local head = ffi.new('uint8_t[5]', 9, N % 256, floor(N / 256) % 256, 0, 0)
  local parts = {ffi.string(head, 5), ffi.string(heights, N * N * 2), ffi.string(layers, N * N),
    string.char(#T.LAYERS, 0, 0, 0)}
  for _, name in ipairs(T.LAYERS) do parts[#parts + 1] = string.char(#name) .. name end
  return table.concat(parts)
end
local function writeTer(data)
  if FS.directoryCreate and not FS:directoryExists('/' .. DIR) then FS:directoryCreate('/' .. DIR, true) end
  serial = serial + 1
  local path = string.format('%s/d%d_%d.ter', DIR, stamp, serial)
  local f = assert(io.open(path, 'wb'))
  f:write(data)
  f:close()
  return path
end

local function make(name, N, sq, x0, y0)
  local data = bytes(N, sq, x0, y0)
  frames(3)
  local path = writeTer(data)
  frames(3)
  local tb = TerrainBlock and TerrainBlock() or createObject('TerrainBlock')
  tb:setName(name)
  tb:setField('baseTexSize', 0, '256')
  tb:setField('castShadows', 0, '0')
  tb:setField('squareSize', 0, tostring(sq))
  tb:setField('maxHeight', 0, tostring(MAXH))
  tb:setField('materialTextureSet', 0, T.TEXTURE_SET)
  tb:setField('terrainFile', 0, '/' .. path)
  tb.canSave = false
  tb:registerObject(name)
  scenetree.MissionGroup:addObject(tb)
  tb:setPosition(vec3(x0, y0, BASE))
  frames(4)
  local b = {name = name, N = N, sq = sq, x0 = x0, y0 = y0, files = {path}}
  made[#made + 1] = b
  return b
end
-- a new file on a block (the same ground, dz m higher)
local function swap(b, dz)
  local data = bytes(b.N, b.sq, b.x0, b.y0, dz)
  frames(3)
  local path = writeTer(data)
  b.files[#b.files + 1] = path
  frames(3)
  local tb = scenetree.findObject(b.name)
  local t = hptimer()
  tb:setField('terrainFile', 0, '/' .. path)
  tb:postApply()
  local ms = r1(t:stop())
  frames(4)
  return ms
end
local function reload()
  local t = hptimer()
  be:reloadCollision()
  local ms = r1(t:stop())
  frames(5)
  return ms
end

local function rayH(x, y)
  local top = BASE + MAXH + 10
  local d = castRayStatic(vec3(x, y, top), vec3(0, 0, -1), MAXH + 40)
  if not d or d >= MAXH + 40 then return nil end
  return top - d - BASE
end
-- five rays on a block against its own surface (the block moved by sx m, dz m added)
local function met(b, sx, dz)
  local hit, worst = 0, 0
  for k = 0, 4 do
    local x, y = b.x0 + (sx or 0) + 150.3 + k * 37.1, b.y0 + 180.7 + k * 29.3
    local h = rayH(x, y)
    if h then
      hit = hit + 1
      local e = h - (H(x - (sx or 0), y) + (dz or 0))
      if abs(e) > abs(worst) then worst = e end
    end
  end
  if hit == 0 then return 'none' end
  return string.format('%s %.3f', hit == 5 and 'met' or ('part ' .. hit .. '/5'), worst)
end

local out = {order = {}}
local function step(name, fn)
  hold()
  local ok, rec = pcall(fn)
  out[name] = ok and rec or {error = tostring(rec)}
  out.order[#out.order + 1] = name
  frames(20)
end

local co = coroutine.create(function()
  frames(30)
  local N, sq, span = 256, 2, 510
  local X, Y
  T.enabled = false
  local turf = scenetree.findObject(T.NAME)
  out.turfWas = turf ~= nil
  if turf then turf:delete() end
  frames(10)

  step('OWN', function()
    local rec = {}
    X = make('e2rTR_X', N, sq, AX - 255, AY - 255)
    rec.made = met(X)
    rec.reloadMs = reload()
    rec.reloaded = met(X)
    return rec
  end)

  step('CAR', function()
    local rec = {start = met(X), z = {}}
    local cx, cy = X.x0 + 250, X.y0 + 250
    local top = BASE + H(cx, cy)
    veh:setPositionRotation(cx, cy, top + 1.5, 0, 0, 0, 1)
    local low = 1e9
    for k = 1, 480 do
      coroutine.yield()
      hold()
      local p = veh:getPosition()
      local z = p.z - (BASE + H(p.x, p.y))
      if z < low then low = z end
      if k == 30 or k == 90 or k == 180 or k == 300 or k == 480 then
        rec.z[#rec.z + 1] = string.format('%d: %.2f over the ground, %.1f m from the start', k, z,
          math.sqrt((p.x - cx) ^ 2 + (p.y - cy) ^ 2))
      end
      if z < -15 then rec.fell = k; break end
    end
    rec.low = r3(low)
    veh:setPositionRotation(car0.x, car0.y, car0.z + .6, 0, 0, 0, 1)
    frames(60)
    return rec
  end)

  step('EDIT', function()
    local rec = {start = met(X)}
    local tb = scenetree.findObject(X.name)
    local i0, j0, n = 67, 82, 16   -- the samples under met()'s first ray (150.3, 180.7 m)
    for j = j0, j0 + n - 1 do
      for i = i0, i0 + n - 1 do tb:setHeightGrid(i, j, H(X.x0 + i * sq, X.y0 + j * sq) + 4) end
    end
    tb:updateGrid(vec3(i0, j0, 0), vec3(i0 + n, j0 + n, 0))
    frames(4)
    local x, y = X.x0 + 150.3, X.y0 + 180.7
    local function over() local h = rayH(x, y); return h and r3(h - H(x, y)) or 'none' end
    rec.afterGrid = over()            -- 0 = the old ground, 4 = the raised one
    rec.reloadMs = reload()
    rec.afterReload = over()
    return rec
  end)

  step('TWO', function()
    local rec = {}
    Y = make('e2rTR_Y', N, sq, AX - 255 + span, AY - 255)
    rec.made = {X = met(X), Y = met(Y)}
    rec.reloadMs = reload()
    rec.reloaded = {X = met(X), Y = met(Y)}
    rec.swapYMs = swap(Y, 2)
    rec.swappedY = {X = met(X), Y = met(Y, 0, 2)}
    rec.reload2Ms = reload()
    rec.reloaded2 = {X = met(X), Y = met(Y, 0, 2)}
    return rec
  end)

  step('MOVE', function()
    -- (X's raised square is under the first ray only: the rays of met() report it as an error of 4)
    local rec = {start = met(X)}
    local tb = scenetree.findObject(X.name)
    tb:setPosition(vec3(X.x0 + 40, X.y0, BASE))
    frames(4)
    rec.moved = {old = met(X), new = met(X, 40)}
    rec.reloadMs = reload()
    rec.reloaded = {old = met(X), new = met(X, 40)}
    tb:setPosition(vec3(X.x0, X.y0, BASE))
    frames(4)
    rec.reload2Ms = reload()
    rec.back = met(X)
    return rec
  end)

  step('DEL', function()
    local rec = {start = {X = met(X), Y = met(Y, 0, 2)}}
    local tb = scenetree.findObject(X.name)
    tb:delete()
    frames(5)
    rec.deleted = {X = met(X), Y = met(Y, 0, 2)}
    rec.reloadMs = reload()
    rec.reloaded = {X = met(X), Y = met(Y, 0, 2)}
    return rec
  end)

  for k = #made, 1, -1 do
    local b = made[k]
    local tb = scenetree.findObject(b.name)
    if tb then tb:delete() end
    for _, path in ipairs(b.files) do pcall(function() FS:removeFile('/' .. path) end) end
    frames(2)
  end
  T.enabled = true
  return out
end)

return P.task(function(dt, frameMs)
  hold()
  local ok, v = coroutine.resume(co, frameMs)
  if not ok then out.error = tostring(v); return out end
  if coroutine.status(co) == 'dead' then return v or out end
  return nil
end)
