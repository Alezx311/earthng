-- One look at the car on the ground, for watching a drive someone else makes (16.12): where it is,
-- how fast, the block's layer under it (what is drawn), the four wheels' contact materials (what
-- the physics feels) and its height over the block. Returns at once; run it again and again:
--   python earthng/probe.py --user <out>/user --timeout 10 -f earthng/probe/ground_watch.lua
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
local native = package.loaded['ge/extensions/e2r/native']
local turf = package.loaded['ge/extensions/e2r/turf']
local p, v = veh:getPosition(), veh:getVelocity()
local out = {x = p.x, y = p.y, z = p.z, v = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)}
local here = core_terrain.getTerrainHeight(vec3(p.x, p.y, 0))
out.over = here and (p.z - here) or nil
local b = turf and turf.dbgBlock and turf.dbgBlock()
if b and b.layers and turf.N and turf.SQUARE then
  local cx, cy = math.floor((p.x - b.x0) / turf.SQUARE + .5), math.floor((p.y - b.y0) / turf.SQUARE + .5)
  if cx >= 0 and cy >= 0 and cx < turf.N and cy < turf.N then out.layer = turf.LAYERS[turf.lAt(b.layers, cy * turf.N + cx) + 1] end
end
-- the wheels of the last look (the car answers a frame later): ask for the next
out.wheels = rawget(_G, 'e2rContact')
veh:queueLuaCommand([[
  local m, t = particles.getMaterialsParticlesTable(), {}
  for _, wd in pairs(wheels.wheels) do
    local a = m[wd.contactMaterialID1]
    t[#t + 1] = a and a.name or tostring(wd.contactMaterialID1)
  end
  obj:queueGameEngineLua('rawset(_G, "e2rContact", ' .. serialize(t) .. ')')]])
return out
