-- The turf block's move freeze, second round (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 400 -f research/perf/p_turf2.lua
-- 1. Does new lawn put in place (setHeightGrid, setMaterialIdxWs, updateGridMaterials, updateGrid)
--    grow grass? Screenshots before and after, lawn on the road round the car (e2r_probe/turf_*.png).
-- 2. Which part of reload + flush is the 340 ms render frame: the flush a few frames after the
--    reload; updateGrid over the whole block instead of a flush; a shift by setPosition alone with a
--    flush; the flush with half the covers gone.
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
local tbPos = tb:getPosition()
local SQ, N = T.SQUARE, T.N
local gx, gy = math.floor((car.x - tbPos.x) / SQ), math.floor((car.y - tbPos.y) / SQ)
local d = castRayStatic(vec3(car.x, car.y, car.z + 2), vec3(0, 0, -1), 10)
local ground = d and d < 10 and car.z + 2 - d or car.z - .5

local function shot(name)
  pcall(createScreenshot2, {filename = 'e2r_probe/turf_' .. name, writeJPG = false, superSampling = 1})
end

local function makeLawn(half)
  local x0, y0 = math.max(0, gx - half), math.max(0, gy - half)
  local x1, y1 = math.min(N - 1, gx + half), math.min(N - 1, gy + half)
  local h = ground - .07 - tbPos.z
  for x = x0, x1 do
    for y = y0, y1 do
      tb:setHeightGrid(x, y, h)
      tb:setMaterialIdxWs(vec3(tbPos.x + x * SQ + .5, tbPos.y + y * SQ + .5, 0), 1)
    end
  end
  tb:updateGridMaterials(vec3(x0, y0, 0), vec3(x1, y1, 0))
  tb:updateGrid(vec3(x0, y0, 0), vec3(x1, y1, 0))
end

local copySeq = 9500
local function reloadSame()
  local file = T.dbgBlock().file
  local f = assert(io.open(file, 'rb'))
  local bytes = f:read('*a')
  f:close()
  copySeq = copySeq + 1
  local path = T.DIR .. '/probe_' .. copySeq .. '.ter'
  local o = assert(io.open(path, 'wb'))
  o:write(bytes)
  o:close()
  tb:setField('terrainFile', 0, '/' .. path)
  tb:postApply()
  if tb.setRenderEnabled then tb:setRenderEnabled(false) end
end

local function covers()
  local n = 0
  for _, name in ipairs(scenetree.findClassObjects('GroundCover') or {}) do
    if name:find(T.PREFIX, 1, true) then n = n + 1 end
  end
  return n
end

-- each step: {name, fn, frames to watch}; a step may return a follow-up run `after` frames later
local steps = {
  {'shot before', function() shot('1_before') end, 2},
  {'make lawn 21x21', function() makeLawn(10) end, 4},
  {'shot after lawn (12 frames)', function() shot('2_lawn') end, 2},
  {'flush (lawn already in)', function() flushGroundCoverGrids() end, 4},
  {'shot after flush', function() shot('3_flush') end, 2},
  {'reload', reloadSame, 3},
  {'flush 30 frames after reload', function() flushGroundCoverGrids() end, 4},
  {'reload then updateGrid whole', function()
    reloadSame()
    tb:updateGridMaterials(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
    tb:updateGrid(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
  end, 4},
  {'shot after updateGrid whole', function() shot('4_updategrid') end, 2},
  {'updateGrid whole (no reload)', function()
    tb:updateGridMaterials(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
    tb:updateGrid(vec3(0, 0, 0), vec3(N - 1, N - 1, 0))
  end, 4},
  {'setPosition +8 m', function() tb:setPosition(vec3(tbPos.x + 8, tbPos.y, tbPos.z)) end, 4},
  {'flush after setPosition', function() flushGroundCoverGrids() end, 4},
  {'setPosition back + flush', function() tb:setPosition(tbPos); flushGroundCoverGrids() end, 4},
  {'reload + flush (all covers)', function() reloadSame(); flushGroundCoverGrids() end, 4},
  {'half the covers deleted', function()
    local names = {}
    for _, name in ipairs(scenetree.findClassObjects('GroundCover') or {}) do
      if name:find(T.PREFIX, 1, true) then names[#names + 1] = name end
    end
    for k = 1, math.floor(#names / 2) do
      local o = scenetree.findObject(names[k])
      if o then o:delete() end
    end
    return covers()
  end, 2},
  {'reload + flush (half the covers)', function() reloadSame(); flushGroundCoverGrids() end, 4},
}

local out, i, wait, watch = {order = {}, covers = covers(), ground = ground, car = string.format('%d,%d', gx, gy)}, 1, 30, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30
  T.at = (S.now or 0) + 30
  if watch then
    watch.frames[#watch.frames + 1] = string.format('%.1f(R%.1f S%.1f L%.1f)', frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'))
    if #watch.frames >= watch.n then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 30
  if i > #steps then return out end
  local name, fn, n = steps[i][1], steps[i][2], steps[i][3]
  local t = hptimer()
  local ok, r = pcall(fn)
  local rec = {ms = math.floor(t:stop() * 100) / 100, err = not ok and tostring(r) or nil, r = ok and r or nil, frames = {}, n = n}
  out[name] = rec
  out.order[#out.order + 1] = name
  watch = rec
  i = i + 1
  -- the screenshot after the lawn waits 12 frames
  if name == 'make lawn 21x21' then wait = 12 end
  return nil
end)
