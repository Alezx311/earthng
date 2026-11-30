-- Turf block moves without the flush, round two (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 400 -f research/perf/p_turf4.lua
-- p_turf3: after updateGridMaterials + updateGrid the lawn regrew with part of the covers only (no
-- flowers, no tall tufts; the flush brought them back). Is updateGridMaterials the cause? The same
-- lawn, moves refreshed by updateGrid alone (whole block, near chunks), then updateGridMaterials,
-- then updateGrid again; screenshots e2r_probe/m4_*.png.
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
  pcall(createScreenshot2, {filename = 'e2r_probe/m4_' .. name, writeJPG = false, superSampling = 1})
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

local seq = 9800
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
  elseif refresh == 'materials' then
    tb:updateGridMaterials(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
  elseif refresh == 'both' then
    tb:updateGridMaterials(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
    tb:updateGrid(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
  elseif refresh == 'near' then
    -- only the chunks round the car (the grass reaches ~100 m)
    local gx, gy = math.floor((car.x - x0) / SQ), math.floor((car.y - y0) / SQ)
    local a = vec3(math.max(0, gx - 64), math.max(0, gy - 64), 0)
    local b = vec3(math.min(N - 1, gx + 64), math.min(N - 1, gy + 64), 0)
    tb:updateGrid(a, b)
  end
  return {reload = math.floor(reload * 10) / 10, refresh = math.floor((t:stop() - reload) * 10) / 10}
end

local pos0 = tb:getPosition()
local x0, y0 = pos0.x, pos0.y
local function refreshOnly(what)
  return function()
    local t = hptimer()
    if what == 'updateGrid' then tb:updateGrid(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
    elseif what == 'materials' then tb:updateGridMaterials(vec3(0, 0, 0), vec3(N - 1, N - 1, 0)) end
    return {refresh = math.floor(t:stop() * 10) / 10}
  end
end
local steps = {
  {'lawn into the data, block gathered again in place + flush', function() addLawn(); return moveTo(x0, y0, 'flush') end, 4},
  {'shot 1 in place', function() shot('1_inplace') end, 1},
  {'move +64 m east, updateGrid alone whole', function() return moveTo(x0 + 64, y0, 'updateGrid') end, 4},
  {'shot 2 east, updateGrid alone', function() shot('2_east_updategrid') end, 1},
  {'move back, updateGrid alone near', function() return moveTo(x0, y0, 'near') end, 4},
  {'shot 3 back, near alone', function() shot('3_back_near') end, 1},
  {'updateGridMaterials whole, no move', refreshOnly('materials'), 4},
  {'shot 4 after materials', function() shot('4_materials') end, 1},
  {'updateGrid whole, no move', refreshOnly('updateGrid'), 4},
  {'shot 5 updateGrid after materials', function() shot('5_updategrid_after') end, 1},
  {'move -64 m west, flush', function() return moveTo(x0 - 64, y0, 'flush') end, 4},
  {'shot 6 west, flush', function() shot('6_west_flush') end, 1},
  {'flush again in place', function() flushGroundCoverGrids() end, 4},
  {'shot 7 flush again', function() shot('7_flush_again') end, 1},
}

local out, i, wait, watch = {order = {}, ground = ground}, 1, 30, nil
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
  wait = 20
  if i > #steps then
    T.remove(fake)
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
