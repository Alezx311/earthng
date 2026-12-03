-- Does the car stand on the block's own surface off the road? (a session with --ground-physics)
-- The car is put at a few places beside the road, 1.5 m over the block, left to settle, and
-- where it rests is read against the block's surface there and against a ray from above.
--   LAB = {side = {25, 60, -30}, back = 0}
local LAB = rawget(_G, 'LAB') or LAB or {}
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
local p0, d0 = veh:getPosition(), veh:getDirectionVector()
local f = vec3(d0.x, d0.y, 0):normalized()
local r = vec3(f.y, -f.x, 0)
local out = {places = {}}
local function frames(n) for _ = 1, n do coroutine.yield() end end
local function blockAt(x, y) return core_terrain.getTerrainHeight(vec3(x, y, 0)) end

local co = coroutine.create(function()
  -- where it stands now (on the road): how high the car's own position rides over what it stands on
  local d = castRayStatic(vec3(p0.x, p0.y, p0.z + 30), vec3(0, 0, -1), 200)
  out.onRoad = {overRay = d and (p0.z - (p0.z + 30 - d)) or 'none', overBlock = p0.z - (blockAt(p0.x, p0.y) or 0)}
  for _, side in ipairs(LAB.side or {25, 60, -30}) do
    local x, y = p0.x + r.x * side - f.x * (LAB.back or 0), p0.y + r.y * side - f.y * (LAB.back or 0)
    local own = blockAt(x, y)
    veh:setPositionRotation(x, y, own + 1.5, 0, 0, 0, 1)
    frames(300)
    local p = veh:getPosition()
    local here = blockAt(p.x, p.y)
    local ray = castRayStatic(vec3(p.x + 3, p.y + 3, p.z + 30), vec3(0, 0, -1), 200)
    out.places[#out.places + 1] = {side = side, overBlock = p.z - here, moved = math.sqrt((p.x - x) ^ 2 + (p.y - y) ^ 2),
      rayOverBlock = ray and ((p.z + 30 - ray) - blockAt(p.x + 3, p.y + 3)) or 'none'}
  end
  veh:setPositionRotation(p0.x, p0.y, p0.z + .3, 0, 0, 0, 1)
  frames(120)
  return out
end)

return P.task(function()
  local ok, value = coroutine.resume(co)
  if not ok then return {error = tostring(value), partial = out} end
  if coroutine.status(co) == 'dead' then return value or out end
  return nil
end)
