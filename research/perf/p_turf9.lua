-- Turf block moves, round nine: what a move without the flush leaves (test_world.py --manual --probe):
--   python earthng/probe.py --user <out>/user --timeout 700 -f research/perf/p_turf9.lua
-- p_turf8: the flush costs ~80 ms of Render even with the still definitions gone or hidden (13
-- definitions, old placement), 98-210 with all 34: a move with a flush can never be a smooth frame.
-- Without it (M.MOVE 'diff'), what does the grass do? A lawn 256 m square round the car, then:
--   (a) a move with no refresh at all: do the cells standing near the car stay (grass and flowers)?
--   (b) the camera 100 m on, over cells never grown: do they grow there (grass, flowers)?
--   (c) updateGrid on the car's chunk with no move at all (turf.lua's in-place patch): do the
--       flowers come back there?
-- with the new placement, then the old. Screenshots e2r_probe/m9_*.png.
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
  pcall(createScreenshot2, {filename = 'e2r_probe/m9_' .. name, writeJPG = false, superSampling = 1})
end

local fake = {}
local function addLawn(half)
  local cx, cy = math.floor(car.x / 8) * 8, math.floor(car.y / 8) * 8
  local n = 0
  for px = cx - half, cx + half - 8, 8 do
    for py = cy - half, cy + half - 8, 8 do
      local samples = {}
      for slot = 0, 15 do
        local k = #samples
        samples[k + 1], samples[k + 2], samples[k + 3], samples[k + 4] = slot, ground, 0, 0
      end
      T.take(fake, {x = px, y = py, samples = samples})
      n = n + 1
    end
  end
  return n
end

local seq = 9995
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
  if refresh == 'flush' then flushGroundCoverGrids() end
  return {reload = math.floor(reload * 10) / 10, refresh = math.floor((t:stop() - reload) * 10) / 10}
end

local pos0 = tb:getPosition()
local x0, y0 = pos0.x, pos0.y
local function placement(new)
  return function()
    local n = 0
    for _, name in ipairs(scenetree.findClassObjects('GroundCover') or {}) do
      if name:find(T.PREFIX, 1, true) == 1 then
        local o = scenetree.findObject(name)
        o:setField('useNewPlacement', 0, new and '1' or '0')
        o:postApply()
        n = n + 1
      end
    end
    flushGroundCoverGrids()
    return n
  end
end
-- the free camera dy m north of the car, 2.5 m over the lawn, looking along it and down
local function cameraAt(dy)
  return function()
    local cam = vec3(car.x, car.y + dy, ground + 2.5)
    local look = vec3(car.x, car.y + dy + (dy >= 0 and 14 or -14), ground)
    local q = quatFromDir(look - cam, vec3(0, 0, 1))
    commands.setFreeCamera()
    core_camera.setPosRot(0, cam.x, cam.y, cam.z, q.x, q.y, q.z, q.w)
  end
end
local function gameCamera() commands.setGameCamera() end
-- updateGrid on the 64 m square under the car, nothing changed and no move
local function carChunk()
  local p = tb:getPosition()
  local gx, gy = math.floor((car.x - p.x) / SQ), math.floor((car.y - p.y) / SQ)
  tb:updateGrid(vec3(gx - 16, gy - 16, 0), vec3(gx + 16, gy + 16, 0))
  return {gx = gx, gy = gy}
end

local steps = {
  {'lawn 256 m + flush (new placement)', function() return {patches = addLawn(128), move = moveTo(x0, y0, 'flush')} end, 4},
  {'shot 1 reference', function() shot('1_ref_new') end, 1},
  {'new: move +64 east, no refresh', function() return moveTo(x0 + 64, y0, nil) end, 4},
  {'shot 2 at the car after the move', function() shot('2_new_moved_at_car') end, 1},
  {'camera 100 m north (new cells)', cameraAt(100), 60},
  {'shot 3 new cells after the move', function() shot('3_new_new_cells') end, 1},
  {'flush there', function() flushGroundCoverGrids() end, 30},
  {'shot 4 flushed there', function() shot('4_new_flushed_there') end, 1},
  {'game camera, old placement + flush', function() gameCamera(); return placement(false)() end, 30},
  {'shot 5 old reference', function() shot('5_ref_old') end, 1},
  {'old: move back west, no refresh', function() return moveTo(x0, y0, nil) end, 4},
  {'shot 6 at the car after the move', function() shot('6_old_moved_at_car') end, 1},
  {'camera 100 m south (new cells)', cameraAt(-100), 60},
  {'shot 7 new cells after the move', function() shot('7_old_new_cells') end, 1},
  {'flush there (old)', function() flushGroundCoverGrids() end, 30},
  {'shot 8 flushed there', function() shot('8_old_flushed_there') end, 1},
  {'game camera, updateGrid on the car chunk', function() gameCamera(); return carChunk() end, 30},
  {'shot 9 car chunk updateGrid', function() shot('9_old_car_chunk_updategrid') end, 1},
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
    pcall(gameCamera)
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
