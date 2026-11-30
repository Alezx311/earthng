-- Streamed ground on the engine's own TerrainBlock: what the engine accepts and what it charges.
-- (test_world.py --manual --probe, landed; research/terrain/session.sh):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/terrain/p_terrain1.lua
--
-- The blocks stand SKY m over the car, so a static ray cast down from above meets them first and
-- nothing of EarthNG's own world is in the way. Their heights come from one function of the world's
-- x, y (H), so two blocks that share an edge have the same heights there.
--
-- Steps (each timed: the call, and the frames after it as "ms/Render/RenderShadows"):
--   A  one block 256 x 256, 2 m squares, with a hole (layer 255) in it: is it met by the physics
--      before be:reloadCollision, after it, how far it reaches (N - 1 or N squares), is the hole open
--   B  3 x 3 blocks side by side: does the engine keep nine, the cost of each, of the rebuild, the
--      heights across a seam and at a corner where four meet
--   CAR  the player's car put on the middle block: does it stand
--   SWAP  a block given a new file (terrainFile + postApply): met before / after the rebuild
--   EDIT  a block's samples changed in place (setHeightGrid + updateGrid): met before / after
--   SIZE  blocks of 512 and 1024 samples, 1 m and 2 m squares: the cost by size
--   DEL  every block deleted: the cost, the rebuild after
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

-- the world's own rebuilds and the turf block's moves wait while the probe runs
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
local function calm(n)
  local list = {}
  for i = 1, n do list[i] = coroutine.yield() end
  table.sort(list)
  return {p50 = r1(list[math.ceil(n / 2)]), worst = r1(list[n])}
end

-- the bytes of a terrain file (version 9), heights from H at the block's place, dz m added
local function bytes(N, sq, x0, y0, hole, dz)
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
  if hole then
    for j = hole[2], hole[4] do for i = hole[1], hole[3] do layers[j * N + i] = 255 end end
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
  local path = string.format('%s/b%d_%d.ter', DIR, stamp, serial)
  local f = assert(io.open(path, 'wb'))
  f:write(data)
  f:close()
  return path
end

-- A block made in three frames (bytes, file, object), each timed apart; the frames after the object
local function make(name, N, sq, x0, y0, hole)
  local rec = {N = N, sq = sq}
  local t = hptimer()
  local data = bytes(N, sq, x0, y0, hole)
  rec.bytesMs, rec.kb = r1(t:stop()), floor(#data / 1024)
  frames(3)
  t = hptimer()
  local path = writeTer(data)
  rec.writeMs = r1(t:stop())
  frames(3)
  t = hptimer()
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
  rec.after = frames(6)
  rec.found = scenetree.findObject(name) ~= nil
  made[#made + 1] = {name = name, path = path, N = N, sq = sq, x0 = x0, y0 = y0}
  return rec
end

local function reload()
  local t = hptimer()
  be:reloadCollision()
  local rec = {callMs = r1(t:stop())}
  rec.after = frames(5)
  return rec
end

-- A static ray down onto a block at x, y: what it meets against H (+ dz); nil = nothing within reach
local function ray(x, y, dz)
  local top = BASE + MAXH + 10
  local d = castRayStatic(vec3(x, y, top), vec3(0, 0, -1), MAXH + 40)
  if not d or d >= MAXH + 40 then return nil end
  return (top - d) - (BASE + H(x, y) + (dz or 0))
end
-- Rays along a line: how many meet nothing, the largest error of those that meet
local function line(x0, y0, x1, y1, n, dz)
  local miss, worst, sum, hit = 0, 0, 0, 0
  for k = 0, n do
    local e = ray(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n, dz)
    if e == nil then miss = miss + 1 else
      hit, sum = hit + 1, sum + e
      if abs(e) > abs(worst) then worst = e end
    end
  end
  return {rays = n + 1, miss = miss, worst = r3(worst), mean = hit > 0 and r3(sum / hit) or nil}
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
  out.blocksBefore = scenetree.findClassObjects and scenetree.findClassObjects('TerrainBlock') or 'no findClassObjects'
  out.calm0 = calm(120)
  step('reload0', function() return {reload(), reload()} end)

  -- A: one block, off to the side of where the 3 x 3 will stand
  local N, sq = 256, 2
  local ax, ay = AX + 2000, AY - 255
  local reach = (N - 1) * sq
  step('A', function()
    local rec = make('e2rTP_A', N, sq, ax, ay, {100, 100, 119, 119})
    local mid = ay + 301
    rec.before = line(ax + 20, mid, ax + 180, mid, 16)
    rec.terrainHeight = (function()
      local ok, h = pcall(function() return core_terrain.getTerrainHeight(vec3(ax + 60, mid, BASE)) end)
      return ok and h and r3(h - (BASE + H(ax + 60, mid))) or tostring(h)
    end)()
    rec.reload = reload()
    rec.after_ = line(ax + 20, mid, ax + 180, mid, 16)
    -- the far edge: sample N - 1 is at reach m; a ray past it meets something only if the block
    -- draws N squares
    rec.edge = {}
    for _, d in ipairs({-1.5, -.5, .5, reach - 1.5, reach - .5, reach + .5, reach + 1.5, reach + 2.5}) do
      local e = ray(ax + d, mid)
      rec.edge[#rec.edge + 1] = string.format('%.1f:%s', d, e and string.format('%.3f', e) or 'none')
    end
    -- the hole: samples 100..119 are x 200..238 m
    rec.hole = line(ax + 204, ay + 204, ax + 234, ay + 234, 10)
    rec.holeRim = line(ax + 190, ay + 190, ax + 198, ay + 198, 4)
    return rec
  end)
  local span = reach
  do
    local e = out.A and out.A.edge and out.A.edge[6]
    if e and not e:find('none') then span = N * sq end
  end
  out.span = span

  -- B: 3 x 3 round the car
  local bx, by = AX - 1.5 * span, AY - 1.5 * span
  step('B', function()
    local rec = {blocks = {}}
    for j = 0, 2 do
      for i = 0, 2 do
        hold()
        rec.blocks[#rec.blocks + 1] = make(string.format('e2rTP_B%d%d', i, j), N, sq, bx + i * span, by + j * span)
        frames(8)
      end
    end
    rec.calm = calm(120)
    rec.reload = reload()
    rec.reloadAgain = reload()
    rec.centres = {}
    for j = 0, 2 do
      for i = 0, 2 do
        local e = ray(bx + (i + .5) * span, by + (j + .5) * span)
        rec.centres[#rec.centres + 1] = e and r3(e) or 'none'
      end
    end
    -- across the seam between blocks (0,1) and (1,1), and along it; then the corner of four
    rec.seamAcross = line(bx + span - 3, by + 1.5 * span, bx + span + 3, by + 1.5 * span, 60)
    rec.seamAlong = line(bx + span, by + span + 5, bx + span, by + 2 * span - 5, 100)
    rec.corner = line(bx + span - 2, by + span - 2, bx + span + 2, by + span + 2, 40)
    rec.inside = line(bx + span + 30, by + span + 30, bx + 2 * span - 30, by + 2 * span - 30, 100)
    return rec
  end)

  step('CAR', function()
    local cx, cy = AX + 6, AY + 6
    local top = BASE + H(cx, cy)
    veh:setPositionRotation(cx, cy, top + 1.5, 0, 0, 0, 1)
    local rec, low = {z = {}}, 1e9
    for k = 1, 300 do
      coroutine.yield()
      hold()
      local z = veh:getPosition().z - top
      if z < low then low = z end
      if k == 30 or k == 90 or k == 180 or k == 300 then rec.z[#rec.z + 1] = r3(z) end
      if z < -15 then rec.fell = k; break end
    end
    rec.low = r3(low)
    veh:setPositionRotation(car0.x, car0.y, car0.z + .6, 0, 0, 0, 1)
    frames(60)
    return rec
  end)

  step('SWAP', function()
    local b = made[2]   -- block B00
    local tb = scenetree.findObject(b.name)
    local data = bytes(b.N, b.sq, b.x0, b.y0, nil, 5)
    frames(3)
    local path = writeTer(data)
    frames(3)
    local t = hptimer()
    tb:setField('terrainFile', 0, '/' .. path)
    tb:postApply()
    tb:setPosition(vec3(b.x0, b.y0, BASE))
    local rec = {callMs = r1(t:stop())}
    rec.after = frames(6)
    b.old, b.path = b.path, path
    local cx, cy = b.x0 + 200, b.y0 + 200
    rec.beforeReload = {old = (function() local e = ray(cx, cy, 0); return e and r3(e) or 'none' end)()}
    rec.reload = reload()
    rec.afterReload = line(cx - 40, cy, cx + 40, cy, 16, 5)
    return rec
  end)

  step('EDIT', function()
    local b = made[#made]   -- block B22
    local tb = scenetree.findObject(b.name)
    local rec = {}
    local i0, j0, n = 60, 60, 16
    local t = hptimer()
    for j = j0, j0 + n - 1 do
      for i = i0, i0 + n - 1 do tb:setHeightGrid(i, j, H(b.x0 + i * b.sq, b.y0 + j * b.sq) + 4) end
    end
    rec.setMs, rec.calls = r1(t:stop()), n * n
    t = hptimer()
    tb:updateGrid(vec3(i0, j0, 0), vec3(i0 + n, j0 + n, 0))
    rec.updateGridMs = r1(t:stop())
    rec.after = frames(6)
    local cx, cy = b.x0 + (i0 + 8) * b.sq, b.y0 + (j0 + 8) * b.sq
    local e = ray(cx, cy, 0)
    rec.beforeReload = e and r3(e) or 'none'   -- 0 = the physics still has the old ground, 4 = the new
    rec.reload = reload()
    e = ray(cx, cy, 0)
    rec.afterReload = e and r3(e) or 'none'
    return rec
  end)

  step('SIZE', function()
    local rec = {}
    local list = {{512, 1}, {512, 2}, {1024, 1}, {1024, 2}}
    for k, c in ipairs(list) do
      hold()
      local name = string.format('e2rTP_S%d_%d', c[1], c[2])
      local one = make(name, c[1], c[2], AX - 6000, AY + (k - 1) * 2500)
      frames(10)
      one.reload = reload()
      local m = made[#made]
      local e = ray(m.x0 + 100.3, m.y0 + 100.7)
      one.centre = e and r3(e) or 'none'
      one.calm = calm(60)
      rec[name] = one
    end
    return rec
  end)

  step('DEL', function()
    local rec = {each = {}}
    for k = #made, 1, -1 do
      hold()
      local b = made[k]
      local tb = scenetree.findObject(b.name)
      local t = hptimer()
      if tb then tb:delete() end
      local ms = r1(t:stop())
      local after = frames(3)
      rec.each[#rec.each + 1] = string.format('%s %s | %s', b.name, ms, table.concat(after, ' '))
      pcall(function() FS:removeFile('/' .. b.path) end)
      if b.old then pcall(function() FS:removeFile('/' .. b.old) end) end
    end
    rec.reload = reload()
    rec.calm = calm(120)
    rec.blocksAfter = scenetree.findClassObjects and scenetree.findClassObjects('TerrainBlock') or nil
    return rec
  end)
  return out
end)

return P.task(function(dt, frameMs)
  hold()
  local ok, v = coroutine.resume(co, frameMs)
  if not ok then out.error = tostring(v); return out end
  if coroutine.status(co) == 'dead' then return v or out end
  return nil
end)
