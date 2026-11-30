-- Turf block moves with GPU placement (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 500 -f research/perf/p_turf6.lua
-- p_turf3-5: with CPU placement only a flush grows every definition on a moved block, and the
-- flush is the 270-500 ms frame. turf.lua keeps CPU placement because GPU-placed cells read a layer
-- copy the hidden block never refreshed (BeamNG.Earth). Does updateGridMaterials refresh it, and
-- what does a flush cost with GPU placement? Screenshots e2r_probe/m6_*.png.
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
  pcall(createScreenshot2, {filename = 'e2r_probe/m6_' .. name, writeJPG = false, superSampling = 1})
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

local seq = 9950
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
  end
  return {reload = math.floor(reload * 10) / 10, refresh = math.floor((t:stop() - reload) * 10) / 10}
end

local pos0 = tb:getPosition()
local x0, y0 = pos0.x, pos0.y
local function coverObjects()
  local out = {}
  for _, name in ipairs(scenetree.findClassObjects('GroundCover') or {}) do
    if name:find(T.PREFIX, 1, true) then out[#out + 1] = scenetree.findObject(name) end
  end
  return out
end
local function placement(gpu)
  return function()
    local t, n = hptimer(), 0
    for _, o in ipairs(coverObjects()) do
      o:setField('useNewPlacementGpu', 0, gpu and '1' or '0')
      o:postApply()
      n = n + 1
    end
    return {n = n, ms = math.floor(t:stop() * 10) / 10}
  end
end
local function materialsNow()
  local t = hptimer()
  tb:updateGridMaterials(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
  return {ms = math.floor(t:stop() * 10) / 10}
end
local steps = {
  {'lawn in, in place + flush (CPU)', function() addLawn(); return moveTo(x0, y0, 'flush') end, 4},
  {'shot 1 CPU reference', function() shot('1_cpu') end, 1},
  {'GPU placement on', placement(true), 8},
  {'shot 2 GPU on', function() shot('2_gpu_on') end, 1},
  {'updateGridMaterials whole', materialsNow, 8},
  {'shot 3 GPU after materials', function() shot('3_gpu_materials') end, 1},
  {'GPU move +64 east, flush', function() return moveTo(x0 + 64, y0, 'flush') end, 8},
  {'shot 4 GPU moved flush', function() shot('4_gpu_flush') end, 1},
  {'GPU move back, materials only', function() return moveTo(x0, y0, 'materials') end, 8},
  {'shot 5 GPU moved materials', function() shot('5_gpu_materials_move') end, 1},
  {'GPU move west, materials + updateGrid', function() return moveTo(x0 - 64, y0, 'both') end, 8},
  {'shot 6 GPU moved both', function() shot('6_gpu_both') end, 1},
  {'GPU flush again after both', function() flushGroundCoverGrids() end, 6},
  {'shot 7 GPU flush after both', function() shot('7_gpu_flush_after') end, 1},
  {'CPU placement back + flush', function() local r = placement(false)(); flushGroundCoverGrids(); return r end, 4},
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
  wait = 40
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
