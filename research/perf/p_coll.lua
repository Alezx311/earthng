-- What a collision rebuild costs and what its variants do (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 120 -f research/perf/p_coll.lua
-- Each variant runs ROUNDS times, 15 frames apart, with the world's own rebuilds held off
-- (S.collisionAt pushed ahead). For each: the ms of the call, the frame it made, and whether a
-- static ray still meets the ground under the car afterwards (did the variant keep the statics).
local W = extensions.e2r_world
local S = W.dbg().S
local ROUNDS = 4
local variants = {
  {'reloadCollision()', function() be:reloadCollision() end},
  {'reloadCollision(false,false)', function() be:reloadCollision(false, false) end},
  {'reloadCollision(false,true)', function() be:reloadCollision(false, true) end},
  {'reloadCollision(true,false)', function() be:reloadCollision(true, false) end},
  {'reloadCollision(true,true)', function() be:reloadCollision(true, true) end},
  {'reloadStaticCollision()', function() be:reloadStaticCollision() end},
  {'reloadStaticCollision(false)', function() be:reloadStaticCollision(false) end},
  {'reloadStaticCollision(true)', function() be:reloadStaticCollision(true) end},
}
local function groundHit()
  local veh = getPlayerVehicle(0)
  if not veh then return nil end
  local p = veh:getPosition()
  local d = castRayStatic(vec3(p.x, p.y, p.z + 3), vec3(0, 0, -1), 30)
  return d and d < 30 and math.floor(d * 100) / 100 or false
end
local out, v, round, wait, pendingFrame = {}, 1, 0, 30, nil
return P.task(function(dt, frameMs)
  S.collisionAt = (S.now or 0) + 30     -- hold the world's own rebuilds
  if pendingFrame then
    pendingFrame.nextFrame = math.floor(frameMs * 10) / 10
    pendingFrame.ground = groundHit()
    pendingFrame = nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  wait = 15
  if v > #variants then return out end
  local name, fn = variants[v][1], variants[v][2]
  local t = hptimer()
  local ok, err = pcall(fn)
  local ms = t:stop()
  local row = out[name] or {}
  out[name] = row
  local rec = {ms = math.floor(ms * 10) / 10, ok = ok, err = not ok and tostring(err) or nil}
  row[#row + 1] = rec
  pendingFrame = rec
  round = round + 1
  if round >= ROUNDS or not ok then v, round = v + 1, 0 end
  return nil
end)
