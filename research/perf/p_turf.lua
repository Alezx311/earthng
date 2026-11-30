-- What each part of a turf block move costs (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_turf.lua
-- Each variant runs ROUNDS times, 40 frames apart, the world's own turf moves and collision
-- rebuilds held off. For each: ms of the call, then the next 4 frames' ms and their Render /
-- PhysicsAndVLUA metrics (the engine's work of the call lands a frame or two later).
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local S = W.dbg().S
local ROUNDS = 3
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return nil end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return tonumber(metrics[name])
end

local tb = scenetree.findObject(T.NAME)
local veh = getPlayerVehicle(0)
local car = veh and veh:getPosition()
local tbPos = tb and tb:getPosition()
local sq = T.SQUARE
-- the car's grid square on the block
local gx = car and tbPos and math.floor((car.x - tbPos.x) / sq) or 256
local gy = car and tbPos and math.floor((car.y - tbPos.y) / sq) or 256

local function region(half)
  return math.max(0, gx - half), math.max(0, gy - half), math.min(T.N - 1, gx + half), math.min(T.N - 1, gy + half)
end

local function rewriteHeights(half)
  local x0, y0, x1, y1 = region(half)
  local n = 0
  for x = x0, x1 do
    for y = y0, y1 do
      tb:setHeightGrid(x, y, tb:getHeightGrid(x, y))
      n = n + 1
    end
  end
  return x0, y0, x1, y1, n
end

local copySeq = 9000
local function reloadSame()
  -- the block's own file under a new name: the engine loads it as a new terrain
  local file = T.dbgBlock and T.dbgBlock().file
  if not file then error('no block file') end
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

-- what the grid calls take: local heights or the world's, the layer call's form
local info = {}
if tb and car then
  info.tbZ = tbPos.z
  info.maxHeight = tb:getField('maxHeight', 0)
  info.gridAtCar = tb:getHeightGrid(gx, gy)
  local ok, h = pcall(function() return core_terrain.getTerrainHeight(car) end)
  info.terrainAtCar = ok and h or tostring(h)
  info.carZ = car.z
  local okM, m = pcall(tb.getMaterialIdx, tb, gx, gy)
  info.matGrid = okM and m or ('err ' .. tostring(m))
  local okW, w = pcall(tb.getMaterialIdxWs, tb, car)
  info.matWs = okW and w or ('err ' .. tostring(w))
  info.setMatGrid = okM and tostring(pcall(tb.setMaterialIdx, tb, gx, gy, m)) or 'skip'
end

local function makeLawn(half)
  -- squares round the car made the common lawn just under the car's wheels (the block's local heights)
  local x0, y0, x1, y1 = region(half)
  local h = car.z - .45 - tbPos.z
  for x = x0, x1 do
    for y = y0, y1 do
      tb:setHeightGrid(x, y, h)
      tb:setMaterialIdx(x, y, 1)
    end
  end
  tb:updateGridMaterials(vec3(x0, y0), vec3(x1, y1))
  tb:updateGrid(vec3(x0, y0), vec3(x1, y1))
end

local variants = {
  {'idle', function() end},
  {'flushGroundCoverGrids', function() flushGroundCoverGrids() end},
  {'reloadCollision', function() be:reloadCollision() end},
  {'reload block (same file)', reloadSame},
  {'reload block + flush', function() reloadSame(); flushGroundCoverGrids() end},
  {'get+setHeightGrid 33x33 only', function() rewriteHeights(16) end},
  {'setHeightGrid 33x33 + updateGrid', function()
    local x0, y0, x1, y1 = rewriteHeights(16)
    tb:updateGrid(vec3(x0, y0), vec3(x1, y1))
  end},
  {'setHeightGrid 65x65 + updateGrid', function()
    local x0, y0, x1, y1 = rewriteHeights(32)
    tb:updateGrid(vec3(x0, y0), vec3(x1, y1))
  end},
  {'updateGridMaterials 65x65', function()
    local x0, y0, x1, y1 = region(32)
    tb:updateGridMaterials(vec3(x0, y0), vec3(x1, y1))
  end},
  {'make lawn 17x17 at the car', function() makeLawn(8) end},
  {'updateGrid far 65x65', function()
    -- a corner of the block away from the car: beyond the grass's reach
    tb:updateGrid(vec3(0, 0), vec3(64, 64))
  end},
}

local out, v, round, wait, watch = {order = {}}, 1, 0, 60, nil
return P.task(function(dt, frameMs)
  -- hold the world's turf moves and collision rebuilds while measuring
  S.collisionAt = (S.now or 0) + 30
  T.at = (S.now or 0) + 30
  if watch then
    watch.frames[#watch.frames + 1] = string.format('%.1f(R%.1f V%.1f)', frameMs, metric('Render') or -1,
      metric('PhysicsAndVLUA') or -1)
    if #watch.frames >= 4 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 40
  if v > #variants then
    out.cell = string.format('car grid %d,%d', gx, gy)
    out.info = info
    out.after = {gridAtCar = tb:getHeightGrid(gx, gy), terrainAtCar = core_terrain.getTerrainHeight(car)}
    out.stats = T.stats
    return out
  end
  local name, fn = variants[v][1], variants[v][2]
  local t = hptimer()
  local ok, err = pcall(fn)
  local ms = t:stop()
  if not out[name] then out[name] = {}; out.order[#out.order + 1] = name end
  local rec = {ms = math.floor(ms * 100) / 100, ok = ok, err = not ok and tostring(err) or nil, frames = {}}
  out[name][#out[name] + 1] = rec
  watch = rec
  round = round + 1
  if round >= ROUNDS or not ok then v, round = v + 1, 0 end
  return nil
end)
