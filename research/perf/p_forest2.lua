-- Forest Ticking after adds, round two (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_forest2.lua
-- p_forest: 20 crowns of a kind cost 7-160 ms of the engine's Ticking a frame or two later, the
-- second 20 of the same kind as much as the first: not the kind's first use. Is it where they
-- stand (what else is in the Forest's cells there: the city's props) or the wind? The mod's own
-- Forest commits are held for the whole probe (S.forestCommitAt), so the Ticking is ours.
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

local function newData(shape, name, wind)
  local ok, d = pcall(worldEditorCppApi.createObject, 'ForestItemData')
  if not ok or not d then d = createObject('ForestItemData') end
  d:setField('shapeFile', 0, shape)
  d:setField('collidable', 0, '0')
  d:setField('windScale', 0, wind and '0.35' or '0')
  d:registerObject(name)
  return d
end

local A = newData(JRI .. 'palm_tall.dae', 'e2rProbe2A', true)
local B = newData(JRI .. 'palm_medium.dae', 'e2rProbe2B', false)
local groups = {}
local function plant(kind, n, ox, oy, key)
  local mat, at = MatrixF(true), vec3(0, 0, 0)
  local list = {}
  for k = 1, n do
    at.x, at.y, at.z = car.x + ox + (k % 5) * 6, car.y + oy + math.floor(k / 5) * 6, car.z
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
  {'nothing (noise)', function() end, 30},
  {'A 20 near (40 m)', function() return plant(A, 20, -20, 40, 'near') end, 12},
  {'A 20 near again', function() return plant(A, 20, -20, 80, 'near2') end, 12},
  {'A 20 at 600 m', function() return plant(A, 20, 600, 0, 'mid') end, 12},
  {'A 20 at 6 km', function() return plant(A, 20, 6000, 6000, 'far') end, 12},
  {'A 20 at 6 km again', function() return plant(A, 20, 6000, 6100, 'far2') end, 12},
  {'A 1 near', function() return plant(A, 1, 30, 40, 'one') end, 12},
  {'B (no wind) 20 near', function() return plant(B, 20, 20, 60, 'nowind') end, 12},
  {'remove near', function() return unplant('near') end, 12},
  {'remove the rest', function()
    local n = 0
    for _, key in ipairs({'near2', 'mid', 'far', 'far2', 'one', 'nowind'}) do n = n + unplant(key) end
    return n
  end, 12},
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
    watch.sumT = (watch.sumT or 0) + t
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
