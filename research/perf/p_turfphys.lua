-- Can the physics be rebuilt without the turf block (turf.lua) by sinking it for the call?
-- (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 120 -f research/perf/p_turfphys.lua
-- Floor points: where the block lies flat at its floor (no lawn within 3 m), DEEP m under the
-- ground. A static ray cast down from 3 m over the floor meets the block as the physics has it
-- (3 m), or nothing. After a plain rebuild the floor is met; after a rebuild with the block sunk
-- PHYS m for the call (and put back at once) it should not be. Also: what the sink costs.
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local S = W.dbg().S
local PHYS = 20000

local function sample()
  local veh = getPlayerVehicle(0)
  local tb = scenetree.findObject(T.NAME)
  if not veh or not tb then return {error = 'no car or block'} end
  local at, base = veh:getPosition(), tb:getPosition().z
  local function th(x, y)
    local ok, h = pcall(function() return core_terrain.getTerrainHeight(vec3(x, y, at.z)) end)
    return ok and h or nil
  end
  local n, met, none, other = 0, 0, 0, 0
  for dx = -80, 80, 8 do
    for dy = -80, 80, 8 do
      local x, y = at.x + dx + .3, at.y + dy + .7
      local flat = true
      for _, o in ipairs({{0, 0}, {3, 0}, {-3, 0}, {0, 3}, {0, -3}}) do
        local h = th(x + o[1], y + o[2])
        if not h or math.abs(h - base) > .05 then flat = false; break end
      end
      if flat then
        n = n + 1
        local d = castRayStatic(vec3(x, y, base + 3), vec3(0, 0, -1), 30)
        if not d or d >= 30 then none = none + 1
        elseif math.abs(d - 3) < .1 then met = met + 1
        else other = other + 1 end
      end
    end
  end
  return {points = n, met = met, none = none, other = other}
end

local function sinkReload()
  local tb = scenetree.findObject(T.NAME)
  local pos = tb:getPosition()
  local t = hptimer()
  tb:setPosition(vec3(pos.x, pos.y, pos.z - PHYS))
  local down = t:stop()
  be:reloadCollision()
  local reload = t:stop() - down
  tb:setPosition(pos)
  local up = t:stop() - down - reload
  return {down = down, reload = reload, up = up}
end

local steps = {
  {'plain rebuild', function() local t = hptimer(); be:reloadCollision(); return {reload = t:stop()} end},
  {'sunk rebuild', sinkReload},
  {'plain rebuild again', function() local t = hptimer(); be:reloadCollision(); return {reload = t:stop()} end},
  {'sunk rebuild again', sinkReload},
}
local out, i, wait, pending = {before = nil, order = {}}, 1, 30, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30
  T.at = (S.now or 0) + 30
  if not out.before then out.before = sample() end
  if pending then
    pending.wait = pending.wait - 1
    if pending.wait == 3 then pending.rec.nextFrame = math.floor(frameMs * 10) / 10 end
    if pending.wait <= 0 then
      pending.rec.after = sample()
      pending = nil
    end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 20
  if i > #steps then return out end
  local name, fn = steps[i][1], steps[i][2]
  local ok, rec = pcall(fn)
  rec = ok and rec or {error = tostring(rec)}
  out[name] = rec
  out.order[#out.order + 1] = name
  -- sampled a few frames later: the physics may take the scene on its own thread
  pending = {rec = rec, wait = 4}
  i = i + 1
  return nil
end)
