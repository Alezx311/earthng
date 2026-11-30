-- Forest Ticking, round three (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_forest3.lua
-- p_forest2: the first crowns of a kind cost 33-96 ms of Ticking, more of the same kind 0.3 ms;
-- the drive p4-d1 paid 35-45 ms again and again for kinds whose crowns had all gone (live 0) and
-- came back. Does a kind cost again once its last crown goes, and does one crown kept 3 km under
-- the ground keep it warm? The mod's own commits are held.
local W = extensions.e2r_world
local S = W.dbg().S
local metrics = {}
local function m(name)
  return tonumber(metrics[name]) or -1
end
local veh = getPlayerVehicle(0)
local car = veh:getPosition()
local JRI = '/levels/jungle_rock_island/art/shapes/trees/trees_palm/'
local forest = scenetree.findObject('e2rForest')
local data = forest and forest:getData()

local function newData(shape, name)
  local ok, d = pcall(worldEditorCppApi.createObject, 'ForestItemData')
  if not ok or not d then d = createObject('ForestItemData') end
  d:setField('shapeFile', 0, shape)
  d:setField('collidable', 0, '0')
  d:setField('windScale', 0, '0.35')
  d:registerObject(name)
  return d
end
local A = newData(JRI .. 'palm_short.dae', 'e2rProbe3A')
local B = newData(JRI .. 'palm_small.dae', 'e2rProbe3B')
local C = newData(JRI .. 'palm_bend_sml.dae', 'e2rProbe3C')
local groups = {}
local function plant(kind, n, ox, oy, key, dz)
  local mat, at = MatrixF(true), vec3(0, 0, 0)
  local list = {}
  for k = 1, n do
    at.x, at.y, at.z = car.x + ox + (k % 5) * 6, car.y + oy + math.floor(k / 5) * 6, car.z + (dz or 0)
    mat:setPosition(at)
    local ok, item = pcall(data.createNewItem, data, kind, mat, 1)
    if ok and item then list[#list + 1] = item end
  end
  groups[key] = list
  return #list
end
local function unplant(key)
  local n = 0
  for _, item in ipairs(groups[key] or {}) do
    if pcall(data.removeItem, data, item) then n = n + 1 end
  end
  groups[key] = nil
  return n
end

local steps = {
  {'nothing (noise)', function() end, 20},
  {'A 20 near (first)', function() return plant(A, 20, -20, 40, 'a1') end, 10},
  {'A all removed (live 0)', function() return unplant('a1') end, 10},
  {'A 20 near again from 0', function() return plant(A, 20, -20, 40, 'a2') end, 10},
  {'B one kept 3 km down (first)', function() return plant(B, 1, 0, 0, 'bkeep', -3000) end, 10},
  {'B 20 near', function() return plant(B, 20, 10, 40, 'b1') end, 10},
  {'B near removed (keeper stays)', function() return unplant('b1') end, 10},
  {'B 20 near again', function() return plant(B, 20, 10, 40, 'b2') end, 10},
  {'C one kept 6 km off (first)', function() return plant(C, 1, 6000, 6000, 'ckeep') end, 10},
  {'C 20 near', function() return plant(C, 20, 40, 40, 'c1') end, 10},
  {'remove all', function()
    local n = 0
    for _, key in ipairs({'a2', 'bkeep', 'b2', 'ckeep', 'c1'}) do n = n + unplant(key) end
    return n
  end, 10},
}

local out, i, wait, watch = {order = {}, forest = data ~= nil}, 1, 30, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30
  S.forestCommitAt = S.now or 0
  if not data then return {err = 'no forest'} end
  if watch then
    pcall(Engine.Debug.getLastPerformanceMetrics, metrics)
    local t = m('Ticking')
    watch.frames[#watch.frames + 1] = string.format('%.0f/%.1f', frameMs, t)
    watch.maxT = math.max(watch.maxT or 0, t)
    if #watch.frames >= watch.n then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 45
  if i > #steps then return out end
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
