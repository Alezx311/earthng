-- What the wheel feels and what the block draws at a few places off the road (16.12, the ground's
-- plan: "the material under the wheel, its groundmodelName and the contact material, apart").
-- A session of test_world.py --manual --probe; before the file, set the places:
--   python earthng/probe.py --user <out>/user --timeout 300 "LAB = {points = {{'heath', 56.66, -4.98}, ...}}"
--   python earthng/probe.py --user <out>/user --timeout 300 -f earthng/probe/ground_contact.lua
-- At each place the car is set 1.2 m over the block's surface, left `settle` frames, and then read:
-- the block's layer there (turf.lua's rows: what is drawn; its engine material and ground model),
-- the four wheels' contact materials (the vehicle's own particles table: what the physics feels),
-- the car's height over the block and over a ray of the static collision. Then the car goes back.
local LAB = rawget(_G, 'LAB') or {}
local veh = getPlayerVehicle(0)
if not veh then return {error = 'no car'} end
local native = package.loaded['ge/extensions/e2r/native']
local turf = package.loaded['ge/extensions/e2r/turf']
if not (native and native.localPoint and turf) then return {error = 'no native/turf'} end
local GM = {e2rTurfNone = 'DIRT', e2rTurfGrass = 'GRASS', e2rTurfLush = 'GRASS', e2rTurfDry = 'GRASS', e2rTurfCrop = 'GRASS',
  e2rTurfForest = 'DIRT', e2rTurfPine = 'DIRT', e2rTurfVerge = 'GRASS', e2rTurfRock = 'ROCK', e2rTurfRocky = 'ROCKYDIRT',
  e2rTurfSand = 'SAND', e2rTurfMud = 'MUD', e2rTurfScree = 'GRAVEL', e2rTurfWorn = 'DIRT'}
local p0 = veh:getPosition()
local out = {ground = turf.GROUND and true or false, layers = turf.LAYERS and #turf.LAYERS or 0, places = {}}
local function frames(n) for _ = 1, n do coroutine.yield() end end
local function blockAt(x, y) return core_terrain.getTerrainHeight(vec3(x, y, 0)) end
local function layerAt(x, y)
  local b = turf.dbgBlock and turf.dbgBlock()
  if not (b and b.layers and turf.N and turf.SQUARE) then return nil end
  local cx, cy = math.floor((x - b.x0) / turf.SQUARE + .5), math.floor((y - b.y0) / turf.SQUARE + .5)
  if cx < 0 or cy < 0 or cx >= turf.N or cy >= turf.N then return nil end
  local idx = turf.lAt(b.layers, cy * turf.N + cx)
  local name = turf.LAYERS[idx + 1]
  return name, idx
end

local co = coroutine.create(function()
  for _, p in ipairs(LAB.points or {}) do
    local name, lat, lon = p[1], p[2], p[3]
    local x, y = native.localPoint(lat, lon)
    local rec = {name = name, lat = lat, lon = lon}
    if not x then
      rec.error = 'off the region'
    else
      local own = blockAt(x, y)
      rec.x, rec.y, rec.block = x, y, own
      local layer, idx = layerAt(x, y)
      rec.layer, rec.layerIdx, rec.drawn = layer, idx, layer and turf.layerName and turf.layerName(layer) or nil
      rec.layerModel = layer and GM[layer] or nil
      veh:setPositionRotation(x, y, (own or p0.z) + 1.2, 0, 0, 0, 1)
      frames(LAB.settle or 240)
      rawset(_G, 'e2rContact', nil)
      veh:queueLuaCommand([[
        local m, t = particles.getMaterialsParticlesTable(), {}
        for _, wd in pairs(wheels.wheels) do
          local a, b = m[wd.contactMaterialID1], m[wd.contactMaterialID2]
          t[#t + 1] = (a and a.name or tostring(wd.contactMaterialID1)) .. '/' .. (b and b.name or tostring(wd.contactMaterialID2))
        end
        obj:queueGameEngineLua('rawset(_G, "e2rContact", ' .. serialize(t) .. ')')]])
      frames(20)
      rec.wheels = rawget(_G, 'e2rContact')
      local q = veh:getPosition()
      local here = blockAt(q.x, q.y)
      local ray = castRayStatic(vec3(q.x, q.y, q.z + 30), vec3(0, 0, -1), 200)
      rec.moved = math.sqrt((q.x - x) ^ 2 + (q.y - y) ^ 2)
      rec.overBlock = here and (q.z - here) or nil
      rec.rayTop = ray and (q.z + 30 - ray) or nil
      rec.rayOverBlock = (ray and here) and ((q.z + 30 - ray) - here) or nil
      local l2 = layerAt(q.x, q.y)
      rec.layerAtRest = l2
    end
    out.places[#out.places + 1] = rec
  end
  veh:setPositionRotation(p0.x, p0.y, p0.z + .3, 0, 0, 0, 1)
  frames(60)
  return out
end)

return P.task(function()
  local ok, value = coroutine.resume(co)
  if not ok then return {error = tostring(value), partial = out} end
  if coroutine.status(co) == 'dead' then return value or out end
  return nil
end)
