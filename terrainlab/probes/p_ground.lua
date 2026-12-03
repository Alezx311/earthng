-- The ground block as the wheels' ground (turf.lua GROUND_SET.physics) and the fine relief on
-- it, in a running session (test_world.py --ground-physics --terrain-detail --near-m 250):
--   LAB = {tag = 'field', shots = true, time = .9}
-- Reports the block, what a ray from above meets on a grid of points round the car against the
-- block's own surface (met: the block; over: something else higher, the net or a mesh), where the
-- car stands, the turf's numbers and the frames; stills round the car:
-- <user>/current/screenshots/ground-<tag>-<view>.png.
local LAB = rawget(_G, 'LAB') or LAB or {}
local tag = LAB.tag or 'ground'
local T = package.loaded['ge/extensions/e2r/turf']
local W = extensions.e2r_world
local okS, S = pcall(function() return W.dbg().S end)
if not okS then S = nil end
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
if not T then return {error = 'no turf module'} end
-- {name, camera back / side / up of the car, target back / side / up}
local VIEWS = {
  {'car', 9, 2.5, 2.8, -20, 0, .5},
  {'eye', -3, 3, 1.6, -60, -6, .8},
  {'low', -6, 7, 1.3, -40, -12, .6},
  {'side', 0, 25, 6, 0, -30, 0},
  {'high', 70, 0, 45, -60, 0, 0},
  {'far', 260, 40, 130, -300, 0, 0},
}
local p0, d0 = veh:getPosition(), veh:getDirectionVector()
local f = vec3(d0.x, d0.y, 0):normalized()
local r = vec3(f.y, -f.x, 0)
local function at(back, side, up) return vec3(p0.x - f.x * back + r.x * side, p0.y - f.y * back + r.y * side, p0.z + up) end
local out = {tag = tag, shots = {}}
local function frames(n)
  for _ = 1, n do coroutine.yield() end
end

local co = coroutine.create(function()
  frames(5)
  local block = T.dbgBlock and T.dbgBlock()
  local tb = scenetree.findObject(T.NAME)
  out.ground, out.set = T.GROUND, T.GROUND_SET and {physics = T.GROUND_SET.physics, detail = T.GROUND_SET.detail} or nil
  out.physicsFree, out.rockLayers = T.PHYSICS_FREE, T.rockLayers
  out.object = tb and true or false
  if block then out.block = {x0 = block.x0, y0 = block.y0, base = block.base, range = block.range, n = T.N} end
  out.stats = {}
  for k, v in pairs(T.stats or {}) do if type(v) ~= 'table' then out.stats[k] = v end end
  -- what a ray from above meets against the block's own surface
  if tb and block then
    local met, over, under, none, worst, n = 0, 0, 0, 0, 0, 0
    for dy = -120, 120, 12 do
      for dx = -120, 120, 12 do
        local x, y = p0.x + dx + .37, p0.y + dy + .61
        local own = core_terrain and core_terrain.getTerrainHeight and core_terrain.getTerrainHeight(vec3(x, y, 0))
        local top = p0.z + 80
        local d = castRayStatic(vec3(x, y, top), vec3(0, 0, -1), 300)
        n = n + 1
        if not own or not d or d >= 300 then none = none + 1
        else
          local e = (top - d) - own
          if math.abs(e) < .05 then met = met + 1 elseif e > 0 then over = over + 1 else under = under + 1 end
          if e > worst then worst = e end
        end
      end
    end
    out.rays = {n = n, met = met, over = over, under = under, none = none, highestOver = worst}
  end
  local own = core_terrain and core_terrain.getTerrainHeight and core_terrain.getTerrainHeight(vec3(p0.x, p0.y, 0))
  out.car = {x = p0.x, y = p0.y, z = p0.z, overBlock = own and (p0.z - own) or 'none'}
  out.frames = P.frames(600)
  if LAB.shots ~= false then
    if LAB.time then
      pcall(function()
        local tod = core_environment.getTimeOfDay()
        tod.time, tod.play = LAB.time, false
        core_environment.setTimeOfDay(tod)
      end)
      frames(30)
    end
    pcall(function() commands.setFreeCamera() end)
    pcall(function() extensions.ui_visibility.setCef(false) end)
    for _, v in ipairs(VIEWS) do
      local cam, look = at(v[2], v[3], v[4]), at(v[5], v[6], v[7])
      local q = quatFromDir(look - cam, vec3(0, 0, 1))
      core_camera.setPosRot(0, cam.x, cam.y, cam.z, q.x, q.y, q.z, q.w)
      frames(150)
      local name = string.format('ground-%s-%s', tag, v[1])
      createScreenshot2({filename = 'screenshots/' .. name, writeJPG = false, superSampling = 1})
      out.shots[#out.shots + 1] = name
      frames(45)
    end
    pcall(function() extensions.ui_visibility.setCef(true) end)
    pcall(function() commands.setGameCamera() end)
  end
  return out
end)

return P.task(function(dt, ms)
  local ok, value = coroutine.resume(co, dt, ms)
  if not ok then return {error = tostring(value), partial = out} end
  if coroutine.status(co) == 'dead' then return value or out end
  return nil
end)
