-- Which TerrainBlock the physics has, and how it follows a block that changes.
-- (test_world.py --manual --probe, landed; research/terrain/session.sh):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/terrain/p_terrain2.lua
--
-- p_terrain1 (out/terrain/t1): the engine keeps many blocks, but a static ray met none of them, new
-- or after be:reloadCollision, and the car fell through; one ray met a block right after its
-- postApply (a new file) and no more after the rebuild. Read: the physics has ONE terrain, the
-- rebuild gives it the first block (turf.lua's hidden e2rTurf), postApply gives it the block applied.
-- Steps here (the blocks stand SKY m over the car, heights from H of the world's x, y):
--   X     a block: met when made / after postApply / after the rebuild / after postApply again
--   Y     a second one beside it: which of the two is met after Y's postApply, then after X's
--   TURF  turf.lua's block deleted, the rebuild: which is met now; a block made then (Z): met at once?
--   EDIT  samples of the met block raised in place (setHeightGrid + updateGrid): does the ray see it
--   MOVE  the met block moved 40 m (setPosition): where the ray meets it, then after postApply,
--         then after the rebuild
--   CAR   the car put on the met block: does it stand
--   SIZE  blocks of 512 / 1024 / 2048 samples: made, applied, given a new file (the cost of one
--         block that follows the car), met after each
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
  local path = string.format('%s/c%d_%d.ter', DIR, stamp, serial)
  local f = assert(io.open(path, 'wb'))
  f:write(data)
  f:close()
  return path
end

local function make(name, N, sq, x0, y0)
  local rec = {N = N, sq = sq}
  local data = bytes(N, sq, x0, y0)
  frames(3)
  local path = writeTer(data)
  frames(3)
  local t = hptimer()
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
  rec.callMs = r1(t:stop())
  rec.after = frames(4)
  local b = {name = name, path = path, N = N, sq = sq, x0 = x0, y0 = y0, files = {path}}
  made[#made + 1] = b
  return rec, b
end

local function apply(b)
  local tb = scenetree.findObject(b.name)
  local t = hptimer()
  tb:postApply()
  local ms = r1(t:stop())
  return {callMs = ms, after = frames(4)}
end
local function reload()
  local t = hptimer()
  be:reloadCollision()
  local ms = r1(t:stop())
  frames(5)
  return ms
end

-- where a static ray down at x, y meets something, as a height over BASE; nil = nothing
local function rayH(x, y)
  local top = BASE + MAXH + 10
  local d = castRayStatic(vec3(x, y, top), vec3(0, 0, -1), MAXH + 40)
  if not d or d >= MAXH + 40 then return nil end
  return top - d - BASE
end
-- five rays on a block against its own surface (shift: the block moved by sx m, dz m added):
-- 'met' with the largest error, or 'none', or 'part n/5'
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
  local X, Y, Z
  step('X', function()
    local rec
    rec, X = make('e2rTQ_X', N, sq, AX - 255, AY - 255)
    rec.made = met(X)
    rec.apply = apply(X)
    rec.applied = met(X)
    rec.reloadMs = reload()
    rec.reloaded = met(X)
    rec.apply2 = apply(X)
    rec.applied2 = met(X)
    return rec
  end)
  step('Y', function()
    local rec
    rec, Y = make('e2rTQ_Y', N, sq, AX - 255 + span, AY - 255)
    rec.made = {X = met(X), Y = met(Y)}
    rec.applyY = apply(Y)
    rec.afterY = {X = met(X), Y = met(Y)}
    rec.applyX = apply(X)
    rec.afterX = {X = met(X), Y = met(Y)}
    return rec
  end)
  step('TURF', function()
    local rec = {}
    T.enabled = false
    local turf = scenetree.findObject(T.NAME)
    rec.turfWas = turf ~= nil
    if turf then turf:delete() end
    frames(5)
    rec.deleted = {X = met(X), Y = met(Y)}
    rec.reloadMs = reload()
    rec.reloaded = {X = met(X), Y = met(Y)}
    local one
    one, Z = make('e2rTQ_Z', N, sq, AX - 255 - span, AY - 255)
    rec.makeZ = one
    rec.madeZ = {X = met(X), Y = met(Y), Z = met(Z)}
    rec.reload2Ms = reload()
    rec.reloaded2 = {X = met(X), Y = met(Y), Z = met(Z)}
    rec.blocks = scenetree.findClassObjects and scenetree.findClassObjects('TerrainBlock') or nil
    return rec
  end)
  step('EDIT', function()
    local rec = {apply = apply(X)}
    rec.start = met(X)
    local tb = scenetree.findObject(X.name)
    -- the square of samples under the first of met()'s rays (150.3, 180.7 m into the block)
    local i0, j0, n = 67, 82, 16
    local t = hptimer()
    for j = j0, j0 + n - 1 do
      for i = i0, i0 + n - 1 do tb:setHeightGrid(i, j, H(X.x0 + i * sq, X.y0 + j * sq) + 4) end
    end
    rec.setMs = r1(t:stop())
    local x, y = X.x0 + 150.3, X.y0 + 180.7
    local function over() local h = rayH(x, y); return h and r3(h - H(x, y)) or 'none' end
    rec.afterSet = over()             -- 0 = the old ground, 4 = the raised one
    t = hptimer()
    tb:updateGrid(vec3(i0, j0, 0), vec3(i0 + n, j0 + n, 0))
    rec.updateGridMs = r1(t:stop())
    rec.after = frames(4)
    rec.afterGrid = over()
    rec.apply2 = apply(X)
    rec.afterApply = over()
    return rec
  end)
  step('MOVE', function()
    local rec = {apply = apply(Y)}
    rec.start = met(Y)
    local tb = scenetree.findObject(Y.name)
    local t = hptimer()
    tb:setPosition(vec3(Y.x0 + 40, Y.y0, BASE))
    rec.setPosMs = r1(t:stop())
    frames(4)
    rec.moved = {old = met(Y), new = met(Y, 40)}
    rec.apply2 = apply(Y)
    rec.applied = {old = met(Y), new = met(Y, 40)}
    rec.reloadMs = reload()
    rec.reloaded = {old = met(Y), new = met(Y, 40)}
    return rec
  end)
  step('CAR', function()
    local rec = {apply = apply(Z)}
    rec.start = met(Z)
    local cx, cy = Z.x0 + 250, Z.y0 + 250
    local top = BASE + H(cx, cy)
    veh:setPositionRotation(cx, cy, top + 1.5, 0, 0, 0, 1)
    rec.z = {}
    local low = 1e9
    for k = 1, 360 do
      coroutine.yield()
      hold()
      local z = veh:getPosition().z - top
      if z < low then low = z end
      if k == 30 or k == 90 or k == 180 or k == 360 then rec.z[#rec.z + 1] = r3(z) end
      if z < -15 then rec.fell = k; break end
    end
    rec.low = r3(low)
    veh:setPositionRotation(car0.x, car0.y, car0.z + .6, 0, 0, 0, 1)
    frames(60)
    return rec
  end)
  step('SIZE', function()
    local rec = {}
    for k, c in ipairs({{512, 1}, {1024, 2}, {1024, 1}, {2048, 1}}) do
      hold()
      local name = string.format('e2rTQ_S%d_%d', c[1], c[2])
      local one, b = make(name, c[1], c[2], AX - 9000, AY + (k - 1) * 2600)
      one.made = met(b)
      one.apply = apply(b)
      one.applied = met(b)
      -- a new file for the block, as a move of one block that follows the car would be
      local data = bytes(b.N, b.sq, b.x0, b.y0, 5)
      frames(3)
      local path = writeTer(data)
      b.files[#b.files + 1] = path
      frames(3)
      local tb = scenetree.findObject(b.name)
      local t = hptimer()
      tb:setField('terrainFile', 0, '/' .. path)
      tb:postApply()
      one.swap = {callMs = r1(t:stop()), after = frames(5)}
      one.swapped = met(b, 0, 5)
      rec[name] = one
      frames(10)
    end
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
