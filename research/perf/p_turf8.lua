-- Turf block moves, round eight: the old placement (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_turf8.lua
-- p_turf7: the old placement (useNewPlacement 0) looks as the new one does and its flush after a move
-- is ~120 ms of Render against ~350, but updateGrid still regrows only the moving definitions. Here:
--   (1) new lawn put in in place by turf.lua's own patch (setHeightGrid + updateGrid): do the still
--       definitions (flowers) grow on it?
--   (2) a move + flush with the still definitions gone (turf.lua stillOn = false): what is the flush
--       of the moving ones alone?
--   (3) the still definitions made again by turf.lua after that flush (2 a frame): do they grow,
--       and what does each cost?
--   (4) hidden still definitions over a move + flush, shown again after
--   (5) a seed change (postApply) on the still ones after a move with updateGrid
-- and the methods a GroundCover and a TerrainBlock offer. Screenshots e2r_probe/m8_*.png.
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
local dir = veh:getDirectionVector()
local d = castRayStatic(vec3(car.x, car.y, car.z + 2), vec3(0, 0, -1), 10)
local ground = d and d < 10 and car.z + 2 - d or car.z - .5
local N = T.N

local function shot(name)
  pcall(createScreenshot2, {filename = 'e2r_probe/m8_' .. name, writeJPG = false, superSampling = 1})
end

-- the probe's lawn: 8 m patches of 16 squares (generator.lua lawnCarpet: slot + flags, z, gx, gy)
local fake = {}
local function addLawn(ox, oy, half)
  local cx, cy = math.floor((car.x + ox) / 8) * 8, math.floor((car.y + oy) / 8) * 8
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

local seq = 9990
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
local function coverObjects(still)
  local want = {}
  for _, def in ipairs(T.DEFS) do
    if still == nil or (def.still and true or false) == still then want[T.PREFIX .. (def.name or def.src)] = true end
  end
  local out = {}
  for _, name in ipairs(scenetree.findClassObjects('GroundCover') or {}) do
    if want[name] then out[#out + 1] = scenetree.findObject(name) end
  end
  return out
end
local function placement(new)
  return function()
    local t, n = hptimer(), 0
    for _, o in ipairs(coverObjects()) do
      o:setField('useNewPlacement', 0, new and '1' or '0')
      o:postApply()
      n = n + 1
    end
    return {n = n, ms = math.floor(t:stop() * 10) / 10}
  end
end
local function methods(o)
  local names, seen = {}, {}
  local mt = getmetatable(o)
  local depth = 0
  while mt and not seen[mt] and depth < 8 do
    seen[mt], depth = true, depth + 1
    for k in pairs(mt) do names[#names + 1] = tostring(k) end
    local idx = rawget(mt, '__index')
    if type(idx) == 'table' then
      for k in pairs(idx) do names[#names + 1] = tostring(k) end
      mt = getmetatable(idx)
    else
      mt = nil
    end
  end
  table.sort(names)
  local out, last = {}, nil
  for _, n in ipairs(names) do
    if n ~= last and (n:lower():find('grid') or n:lower():find('cell') or n:lower():find('flush') or n:lower():find('update')
        or n:lower():find('regen') or n:lower():find('invalid') or n:lower():find('clear') or n:lower():find('place')
        or n:lower():find('elem') or n:lower():find('init')) then out[#out + 1] = n end
    last = n
  end
  return {count = #names, picked = table.concat(out, ' ')}
end

local hold = true
local steps = {
  {'old placement on', placement(false), 6},
  {'flush (old, nothing moved)', function() flushGroundCoverGrids() end, 4},
  {'shot 1 reference old', function() shot('1_reference') end, 1},
  {'methods', function()
    local gc = coverObjects(false)[1]
    return {gc = gc and methods(gc), tb = methods(tb), flushFns = tostring(flushGroundCoverGrids)}
  end, 1},
  -- (1) turf.lua's own in-place patch of a new lawn 24-56 m ahead of the car
  {'in place: lawn ahead (turf.lua patch, 150 frames)', function()
    hold = false
    local n = addLawn(dir.x * 40, dir.y * 40, 16)
    return {patches = n, inPlace0 = T.dbg and T.dbg().stats and T.dbg().stats.inPlace}
  end, 150},
  {'shot 2 in place', function() hold = true; shot('2_in_place') end, 1},
  -- (2) the still definitions gone, then a move with a flush
  {'still off (stillOn = false)', function() T.stillOn = false end, 30},
  {'move +64 east, flush, no still', function() return moveTo(x0 + 64, y0, 'flush') end, 4},
  {'shot 3 moved no still', function() shot('3_moved_no_still') end, 1},
  -- (3) made again by turf.lua after that flush
  {'still on again (made by turf.lua, 150 frames)', function() T.stillOn = nil end, 150},
  {'shot 4 still remade after flush', function() shot('4_still_remade') end, 1},
  -- (4) hidden over a move + flush
  {'hide still', function()
    local n = 0
    for _, o in ipairs(coverObjects(true)) do o:setHidden(true); n = n + 1 end
    return n
  end, 4},
  {'move back, flush, still hidden', function() return moveTo(x0, y0, 'flush') end, 4},
  {'show still', function()
    local n = 0
    for _, o in ipairs(coverObjects(true)) do o:setHidden(false); n = n + 1 end
    return n
  end, 8},
  {'shot 5 shown after hidden flush', function() shot('5_shown') end, 1},
  -- (5) a move with updateGrid, then a seed change on the still ones
  {'move +64 east, updateGrid', function() return moveTo(x0 + 64, y0, 'updateGrid') end, 4},
  {'shot 6 updateGrid', function() shot('6_updategrid') end, 1},
  {'still seed + 1, postApply', function()
    local t, n = hptimer(), 0
    for _, o in ipairs(coverObjects(true)) do
      o:setField('seed', 0, tostring((tonumber(o:getField('seed', 0)) or 1) + 1))
      o:postApply()
      n = n + 1
    end
    return {n = n, ms = math.floor(t:stop() * 10) / 10}
  end, 8},
  {'shot 7 seed', function() shot('7_seed') end, 1},
  {'move back, flush', function() return moveTo(x0, y0, 'flush') end, 4},
  {'shot 8 end', function() shot('8_end') end, 1},
}

local out, i, wait, watch = {order = {}, ground = ground}, 1, 30, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30
  if hold then T.at = (S.now or 0) + 30 end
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
    T.stillOn = nil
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
