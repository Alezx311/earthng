-- Does a solid TSStatic with 'dynamic' set (world.lua LIMIT.dynamicShapes) still collide? Two flat
-- 20 x 20 m quads in the air over the car, 'Visible Mesh Final' both, one static and one dynamic;
-- the static collision rebuilt (be:reloadCollision); then rays down onto each: castRayStatic and
-- be:getSurfaceHeightBelow (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_tsdyncoll.lua
-- Each answer: the quad's top, the ray's hit height (nil: missed) and the surface height read.
local cdae = require('ge/extensions/e2r/cdae')
local DIR = '/temp/e2r_probe_tsdyncoll'
pcall(function() FS:directoryCreate(DIR) end)
local stamp = os.time() % 100000
local SIZE = 20
local function quad(material)
  return {verts = {vec3(0, 0, 0), vec3(SIZE, 0, 0), vec3(0, SIZE, 0), vec3(SIZE, SIZE, 0)}, normals = {vec3(0, 0, 1)},
    uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
      {v = 1, n = 0, u = 1}, {v = 2, n = 0, u = 2}, {v = 3, n = 0, u = 3}}, material = material}
end
local function makeFile(tag)
  local b = cdae.builder()
  b:add('solid', quad('e2rf_road'), 0, 0, 0)
  local parts = b:encodeParts(2)
  b:release()
  local path = string.format('%s/q%d_%s.cdae', DIR, stamp, tag)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
local Z = base.z + 150
local made, out = {}, {}
local function tsstatic(path, x, y, dynamic)
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'Visible Mesh Final')
  obj:setField('decalType', 0, 'Visible Mesh Final')
  if dynamic then obj:setField('dynamic', 0, '1') end
  obj.canSave = false
  obj:setPosRot(x, y, Z, 0, 0, 0, 1)
  obj:registerObject('')
  made[#made + 1] = obj
  return obj
end
local cases = {
  {name = 'static', x = base.x + 40, y = base.y + 40, dynamic = false},
  {name = 'dynamic', x = base.x + 80, y = base.y + 40, dynamic = true},
}
local function ray(c)
  local from = vec3(c.x + SIZE / 2, c.y + SIZE / 2, Z + 10)
  local okR, d = pcall(castRayStatic, from, vec3(0, 0, -1), 30)
  local hit = okR and type(d) == 'number' and d < 29.9 and (Z + 10 - d) or nil
  local okS, h = pcall(function() return be:getSurfaceHeightBelow(from) end)
  return {top = Z, rayHit = hit, rayRaw = okR and d or tostring(d), surface = okS and h or tostring(h)}
end
local phase, wait = 'make', 30
return P.task(function()
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'make' then
    for _, c in ipairs(cases) do
      c.obj = tsstatic(makeFile(c.name), c.x, c.y, c.dynamic)
      local okG, v = pcall(function() return c.obj:getField('dynamic', 0) end)
      out[c.name .. 'Field'] = okG and v or nil
    end
    phase, wait = 'before', 20
    return nil
  end
  if phase == 'before' then
    for _, c in ipairs(cases) do out[c.name .. 'BeforeRebuild'] = ray(c) end
    local t = hptimer()
    pcall(function() be:reloadCollision() end)
    out.rebuildMs = t:stop()
    phase, wait = 'after', 30
    return nil
  end
  if phase == 'after' then
    for _, c in ipairs(cases) do out[c.name .. 'AfterRebuild'] = ray(c) end
    for _, o in ipairs(made) do pcall(function() o:delete() end) end
    pcall(function() be:reloadCollision() end)
    return out
  end
end)
