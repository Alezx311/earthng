-- Turf block moves without the flush, round three (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 500 -f research/perf/p_turf5.lua
-- p_turf3/4: after a move, updateGrid regrew the moving layers (short and long grass) but not the
-- still ones (flowers, daisies, buttercups, seeded heads, medium grass: made later, when the car
-- stopped); the flush brings all back for ~350 ms of Render. Ways out, each with a screenshot
-- (e2r_probe/m5_*.png) and its frames:
--   E1 a flush 30 frames after the move's updateGrid: does the grass already know the terrain?
--   E3 every still cover's postApply after the move's updateGrid
--   E2 the still covers taken away and made again by turf.lua itself (2 a frame, standing)
--   E4 a flush 30 frames after a move with no refresh at all
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local S = W.dbg().S
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return tonumber(metrics[name]) or -1
end
local tb = scenetree.findObject(T.NAME)
local veh = getPlayerVehicle(0)
local car = veh:getPosition()
local d = castRayStatic(vec3(car.x, car.y, car.z + 2), vec3(0, 0, -1), 10)
local ground = d and d < 10 and car.z + 2 - d or car.z - .5
local N, SQ = T.N, T.SQUARE

local function shot(name)
  pcall(createScreenshot2, {filename = 'e2r_probe/m5_' .. name, writeJPG = false, superSampling = 1})
end

-- the probe's lawn: 8 m patches of 16 squares (generator.lua lawnCarpet: slot + flags, z, gx, gy)
local fake = {}
local function addLawn()
  local cx, cy = math.floor(car.x / 8) * 8, math.floor(car.y / 8) * 8
  for px = cx - 24, cx + 16, 8 do
    for py = cy - 24, cy + 16, 8 do
      local samples = {}
      for slot = 0, 15 do
        local n = #samples
        samples[n + 1], samples[n + 2], samples[n + 3], samples[n + 4] = slot, ground, 0, 0
      end
      T.take(fake, {x = px, y = py, samples = samples})
    end
  end
end

local seq = 9900
-- the block gathered at (x0, y0) and put in as a move: a new file, the block there
local function moveTo(x0, y0, refresh)
  local heights, layers, base, range = T.gather(x0, y0)
  seq = seq + 1
  local path = T.DIR .. '/probe_move_' .. seq .. '.ter'
  local f = assert(io.open(path, 'wb'))
  f:write(T.terBytes(heights, layers))
  f:close()
  local t = hptimer()
  tb:setField('maxHeight', 0, tostring(range))
  tb:setField('terrainFile', 0, '/' .. path)
  tb:postApply()
  tb:setPosition(vec3(x0, y0, base))
  if tb.setRenderEnabled then tb:setRenderEnabled(false) end
  local reload = t:stop()
  if refresh == 'flush' then
    flushGroundCoverGrids()
  elseif refresh == 'updateGrid' then
    tb:updateGrid(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
  end
  return {reload = math.floor(reload * 10) / 10, refresh = math.floor((t:stop() - reload) * 10) / 10}
end

local pos0 = tb:getPosition()
local x0, y0 = pos0.x, pos0.y
local function stillNames()
  local out = {}
  for _, d in ipairs(T.DEFS) do
    if d.still then out[#out + 1] = T.PREFIX .. (d.name or d.src) end
  end
  return out
end
local function postApplyStill()
  local t, n = hptimer(), 0
  for _, name in ipairs(stillNames()) do
    local o = scenetree.findObject(name)
    if o then o:postApply(); n = n + 1 end
  end
  return {n = n, ms = math.floor(t:stop() * 10) / 10}
end
local function covers()
  local n = 0
  for _, name in ipairs(scenetree.findClassObjects('GroundCover') or {}) do
    if name:find(T.PREFIX, 1, true) then n = n + 1 end
  end
  return n
end
local steps = {
  {'lawn in, in place + flush', function() addLawn(); return moveTo(x0, y0, 'flush') end, 4},
  {'shot 1 reference', function() shot('1_reference') end, 1},
  {'E1 move +64 east, updateGrid', function() return moveTo(x0 + 64, y0, 'updateGrid') end, 4},
  {'shot 2 east updateGrid', function() shot('2_east_updategrid') end, 1},
  {'E1 flush 30 frames later', function() flushGroundCoverGrids() end, 4},
  {'shot 3 flush after updateGrid', function() shot('3_flush_after') end, 1},
  {'E3 move back, updateGrid + still postApply', function()
    local r = moveTo(x0, y0, 'updateGrid')
    r.post = postApplyStill()
    return r
  end, 6},
  {'shot 4 still postApply', function() shot('4_postapply') end, 1},
  {'E2 move west, updateGrid, still covers off', function()
    local r = moveTo(x0 - 64, y0, 'updateGrid')
    T.stillOn = false
    r.covers = covers()
    return r
  end, 4},
  {'E2 still covers back (watch 150 frames)', function() T.stillOn = nil; return covers() end, 150},
  {'shot 5 still covers made again', function() shot('5_remade') end, 1},
  {'E4 move back, no refresh', function() return moveTo(x0, y0, nil) end, 4},
  {'E4 flush 30 frames later', function() flushGroundCoverGrids() end, 4},
  {'shot 6 flush after nothing', function() shot('6_flush_after_nothing') end, 1},
}

local out, i, wait, watch = {order = {}, ground = ground, still = #stillNames(), covers = covers()}, 1, 30, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30
  T.at = (S.now or 0) + 30
  if watch then
    watch.frames[#watch.frames + 1] = string.format('%.1f(R%.1f L%.1f)', frameMs, metric('Render'), metric('Lua'))
    if #watch.frames >= watch.n then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 30
  if i > #steps then
    T.remove(fake)
    out.coversEnd = covers()
    return out
  end
  local name, fn, n = steps[i][1], steps[i][2], steps[i][3]
  local t = hptimer()
  local ok, r = pcall(fn)
  local rec = {ms = math.floor(t:stop() * 100) / 100, err = not ok and tostring(r) or nil, r = ok and r or nil, frames = {}, n = n}
  out[name] = rec
  out.order[#out.order + 1] = name
  watch = rec
  i = i + 1
  return nil
end)
