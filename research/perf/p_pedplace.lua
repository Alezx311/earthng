-- Which call of a struck walker's body holds the frame (out/perf p47/p48: pedhit api.place on a
-- parked body, 150 ms to 1.9 s), and is it only the first time a body wakes?
-- (test_world.py --manual --probe --walkers N, landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_pedplace.lua
-- The walkers' pool bodies (S.walk.P), else bodies of the probe's own (the mannequin). Each body
-- ROUNDS times, a step a frame with quiet frames between:
--   active    obj:setActive(1) where it is parked (z -2000)
--   move      setPositionRotation 12 m beside the car, standing
--   push      applyClusterVelocityScaleAdd (the walker's speed)
--   park      back to z -2000, setActive(0) (pedhit api.park)
-- Each: the call's ms, then the next three frames (ms, Physics+VLUA, Lua).
local W = extensions.e2r_world
local ROUNDS, BODIES = 3, 4
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local d = W and W.dbg and W.dbg()
local S = d and d.S
local wk = S and S.walk
local api, ids, own = nil, {}, false
if wk and wk.api and wk.P then
  api = wk.api
  for _, e in ipairs(wk.P.pool) do
    if e.state == 'idle' and #ids < BODIES then ids[#ids + 1] = e.id end
  end
end
local out = {rows = {}, spawn = {}, source = 'pool'}
if #ids == 0 then
  out.source = 'own'
  api = W.pedHit.gameApi(W.walkSim)
  own = true
end
local steps = {}
for r = 1, ROUNDS do
  for b = 1, BODIES do
    for _, kind in ipairs({'active', 'move', 'push', 'park'}) do steps[#steps + 1] = {b = b, r = r, kind = kind} end
  end
end
local s, wait, watch = 1, 30, nil
return P.task(function(dt, frameMs)
  if watch then
    watch.next[#watch.next + 1] = string.format('%.1f(PV%.1f L%.1f)', frameMs, metric('PhysicsAndVLUA'), metric('Lua'))
    if #watch.next >= 3 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  local veh = getPlayerVehicle(0)
  local p = veh:getPosition()
  -- the probe's own bodies, one a frame
  if own and #ids < BODIES then
    local t = hptimer()
    local id = api.spawn(p.x + 30, p.y + 30, nil)
    out.spawn[#out.spawn + 1] = math.floor(t:stop() * 10) / 10
    if id then ids[#ids + 1] = id end
    wait = 10
    return nil
  end
  if s > #steps then
    if own then for _, id in ipairs(ids) do pcall(api.delete, id) end end
    return out
  end
  local step = steps[s]
  local id = ids[step.b]
  local obj = id and getObjectByID(id)
  local rec = {b = step.b, r = step.r, kind = step.kind, next = {}}
  local t = hptimer()
  local ok, err = pcall(function()
    if step.kind == 'active' then
      obj:setActive(1)
    elseif step.kind == 'move' then
      local q = quatFromDir(vec3(1, 0, 0), vec3(0, 0, 1))
      obj:setPositionRotation(p.x + 12 + step.b * 2, p.y + 12, p.z + 1, q.x, q.y, q.z, q.w)
    elseif step.kind == 'push' then
      obj:applyClusterVelocityScaleAdd(obj:getRefNodeId(), 0, 1.2, 0, 0)
    elseif step.kind == 'park' then
      api.park(id)
    end
  end)
  rec.call = math.floor(t:stop() * 10) / 10
  rec.err = not ok and tostring(err) or nil
  out.rows[#out.rows + 1] = rec
  watch, s, wait = rec, s + 1, step.kind == 'park' and 40 or 12
  return nil
end)
