-- Forest Ticking spikes on kinds with few crowns (test_world.py --manual --probe, landed, car still):
--   python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_forest.lua
-- The drives had 85-160 ms frames of the engine's Ticking after commits that added a dozen crowns of
-- a kind (out/perf p3-d1). Is it the first crowns of a kind (its shape loaded, its datablock
-- made) or the crowns themselves? Kinds the Kyiv tiles never use (palms), 20 crowns 40 m off the
-- car each time:
--   A: datablock and crowns in one frame; then 20 more of A
--   B: datablock alone, crowns 60 frames later
--   C: the shape loaded first by a TSStatic under the ground, then datablock and crowns
--   D: datablock with crowns 30 frames after the TSStatic warm
local W = extensions.e2r_world
local S = W.dbg().S
local metrics = {}
local function m(name)
  return tonumber(metrics[name]) or -1
end
local veh = getPlayerVehicle(0)
local car = veh:getPosition()
local JRI = '/levels/jungle_rock_island/art/shapes/trees/trees_palm/'
local ITA = '/levels/italy/art/shapes/trees/trees_italy/'
local shapes = {A = JRI .. 'palm_tall.dae', B = JRI .. 'palm_medium.dae', C = JRI .. 'palm_short.dae',
  D = ITA .. 'olive.dae'}

local forest = scenetree.findObject('e2rForest')
local data = forest and forest:getData()

local function newData(shape, name)
  local ok, d = pcall(worldEditorCppApi.createObject, 'ForestItemData')
  if not ok or not d then d = createObject('ForestItemData') end
  d:setField('shapeFile', 0, shape)
  d:setField('collidable', 0, '0')
  d:registerObject(name)
  return d
end

local items, kinds, statics = {}, {}, {}
local function plant(key, n, dx)
  local kind = kinds[key]
  local mat, at = MatrixF(true), vec3(0, 0, 0)
  for k = 1, n do
    at.x, at.y = car.x + dx + (k % 5) * 6, car.y + 40 + math.floor(k / 5) * 6
    local d = castRayStatic(vec3(at.x, at.y, car.z + 60), vec3(0, 0, -1), 120)
    at.z = d and d < 120 and car.z + 60 - d or car.z
    mat:setPosition(at)
    local ok, item = pcall(data.createNewItem, data, kind, mat, 1)
    if ok and item then items[#items + 1] = item end
  end
end

local function warmStatic(key)
  local o = createObject('TSStatic')
  o:setField('shapeName', 0, shapes[key])
  o:setPosition(vec3(car.x, car.y, car.z - 400))
  o.canSave = false
  o:registerObject('e2rProbeWarm_' .. key)
  statics[#statics + 1] = o
end

local steps = {
  {'A data + 20 crowns', function() kinds.A = newData(shapes.A, 'e2rProbeA'); plant('A', 20, -60) end, 10},
  {'A 20 more crowns', function() plant('A', 20, -30) end, 10},
  {'B data alone', function() kinds.B = newData(shapes.B, 'e2rProbeB') end, 10},
  {'B 20 crowns (data made 60 frames before)', function() plant('B', 20, 0) end, 10},
  {'C TSStatic warm', function() warmStatic('C') end, 10},
  {'C data + 20 crowns', function() kinds.C = newData(shapes.C, 'e2rProbeC'); plant('C', 20, 30) end, 10},
  {'D TSStatic warm + data', function() warmStatic('D'); kinds.D = newData(shapes.D, 'e2rProbeD') end, 10},
  {'D 20 crowns', function() plant('D', 20, 60) end, 10},
  {'remove all', function()
    for _, item in ipairs(items) do pcall(data.removeItem, data, item) end
    for _, o in ipairs(statics) do o:delete() end
    return #items
  end, 10},
}

local out, i, wait, watch = {order = {}, forest = data ~= nil}, 1, 30, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30
  if not data then return {err = 'no forest'} end
  if watch then
    pcall(Engine.Debug.getLastPerformanceMetrics, metrics)
    watch.frames[#watch.frames + 1] = string.format('%.1f(T%.1f R%.1f S%.1f L%.1f)', frameMs, m('Ticking'), m('Render'),
      m('RenderShadows'), m('Lua'))
    if #watch.frames >= watch.n then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 60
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
