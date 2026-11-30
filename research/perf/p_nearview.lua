-- The near view at eye level beside the car, four ways (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_nearview.lua
-- As p_farview.lua, for research/perf/near_palette.py (a near tile's colour variants as one material
-- with vertex colours): camera 1.8 m over the car, 3 degrees down; shots e2r_probe/near_<n>.png.
-- Waits until no far tile is pending (or 240 s), so the landing's near tiles are in too.
local wait, phase, k = 600, 'fill', 0
local out = {shots = {}}
local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
local HEADINGS = {0, 90, 180, 270}
local function pending()
  local w = extensions.e2r_world
  local d = w and w.dbg and w.dbg() or nil
  local S = d and d.S
  if not S then return -1 end
  local n = 0
  for _, tile in pairs(S.far or {}) do if not tile.dropped and (tile.shapesLeft or 0) > 0 then n = n + 1 end end
  return n
end
local waited = 0
return P.task(function(dt, frameMs)
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'fill' then
    waited = waited + 1
    local n = pending()
    -- (one look a second: settled when none is pending, or after 240 s)
    if (n == 0 and waited > 30) or waited > 240 then
      out.pending, out.waited = n, waited
      pcall(function() commands.setFreeCamera() end)
      phase, wait = 'aim', 1
    else
      wait = 60
    end
    return nil
  end
  if phase == 'aim' then
    k = k + 1
    if k > #HEADINGS then return out end
    local h = math.rad(HEADINGS[k])
    local cam = vec3(base.x, base.y, base.z + 1.8)
    local dir = vec3(math.sin(h), math.cos(h), -math.tan(math.rad(3))):normalized()
    core_camera.setPosition(0, cam)
    core_camera.setRotation(0, quatFromDir(dir, vec3(0, 0, 1)))
    phase, wait = 'shot', 150
    return nil
  end
  if phase == 'shot' then
    pcall(createScreenshot2, {filename = 'e2r_probe/near_' .. k, writeJPG = false, superSampling = 1})
    out.shots[#out.shots + 1] = {k, HEADINGS[k]}
    phase, wait = 'aim', 30
    return nil
  end
end)
