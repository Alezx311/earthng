-- Does the engine's alpha test take a vertex colour's alpha in? (test_world.py --manual --probe, landed,
-- on a planet with research/perf/near_palette.py's land bases e2rf_lv_*):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_valpha.lua
-- The land's levels (generator.lua cut_<land><level>, fade_<land><level>) are one blend mask under six
-- alphaRef. If alpha = mask x vertex alpha before the test, one material at the lowest alphaRef with
-- each level's vertex alpha = lowest / its alphaRef cuts the same pixels. Four rows of six upright
-- quads against the sky, 20 m ahead of a free camera 80 m over the car: row 1 cut_grass1..6, row 2
-- e2rf_lv_cut_grass with the levels' alphas, row 3 fade_lush1..6, row 4 e2rf_lv_fade_lush. Row 1 =
-- row 2 and row 3 = row 4 pixel for pixel if it does. Shot: e2r_probe/valpha_1.png (and _2 with the
-- rows swapped left to right, to tell a place's light from the material).
local cdae = require('ge/extensions/e2r/cdae')
local CUT = {30, 67, 103, 140, 176, 213}
local FADE = {219, 182, 146, 109, 73, 36}
local SIZE, GAP = 2, .4
local function quad(material, x0, z0, colour)
  local x1, z1 = x0 + SIZE, z0 + SIZE
  -- front (toward -y) and back, clockwise from their own side (cdae.lua)
  return {verts = {vec3(x0, 0, z1), vec3(x1, 0, z1), vec3(x0, 0, z0), vec3(x1, 0, z0)},
    normals = {vec3(0, -1, 0), vec3(0, 1, 0)},
    uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 1, n = 0, u = 1}, {v = 2, n = 0, u = 2},
      {v = 1, n = 0, u = 1}, {v = 3, n = 0, u = 3}, {v = 2, n = 0, u = 2},
      {v = 0, n = 1, u = 0}, {v = 2, n = 1, u = 2}, {v = 1, n = 1, u = 1},
      {v = 1, n = 1, u = 1}, {v = 2, n = 1, u = 2}, {v = 3, n = 1, u = 3}},
    material = material, color = colour}
end
local DIR = '/temp/e2r_probe_valpha'
pcall(function() FS:directoryCreate(DIR) end)
local stamp = os.time() % 100000
local function writeRows(flip)
  local b = cdae.builder()
  for k = 1, 6 do
    local col = flip and (7 - k) or k
    local x = (col - 3.5) * (SIZE + GAP) - SIZE / 2
    b:add('quiet', quad('e2rf_cut_grass' .. k, x, 3 * (SIZE + GAP)), 0, 0, 0)
    b:add('quiet', quad('e2rf_lv_cut_grass', x, 2 * (SIZE + GAP), {1, 1, 1, CUT[1] / CUT[k]}), 0, 0, 0)
    b:add('quiet', quad('e2rf_fade_lush' .. k, x, 1 * (SIZE + GAP)), 0, 0, 0)
    b:add('quiet', quad('e2rf_lv_fade_lush', x, 0, {1, 1, 1, FADE[6] / FADE[k]}), 0, 0, 0)
  end
  local parts = b:encodeParts(2)
  b:release()
  local path = string.format('%s/rows_%d_%s.cdae', DIR, stamp, flip and 'b' or 'a')
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
local H, D = 80, 20
local objects = {}
local function place(path)
  for _, o in ipairs(objects) do pcall(function() o:delete() end) end
  objects = {}
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  -- the rows' bottom at the camera's height less 3 m, 20 m north of it
  obj:setPosRot(base.x, base.y + D, base.z + H - 3.5, 0, 0, 0, 1)
  obj:registerObject('')
  objects[#objects + 1] = obj
end
local out = {}
local phase, wait, shot = 'aim', 60, 0
local files = {writeRows(false), writeRows(true)}
return P.task(function(dt, frameMs)
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'aim' then
    pcall(function() commands.setFreeCamera() end)
    local cam = vec3(base.x, base.y, base.z + H)
    local dir = vec3(0, 1, math.tan(math.rad(4))):normalized()
    core_camera.setPosition(0, cam)
    core_camera.setRotation(0, quatFromDir(dir, vec3(0, 0, 1)))
    phase, wait = 'place', 30
    return nil
  end
  if phase == 'place' then
    shot = shot + 1
    if shot > #files then
      for _, o in ipairs(objects) do pcall(function() o:delete() end) end
      out.done = true
      return out
    end
    place(files[shot])
    phase, wait = 'shot', 120
    return nil
  end
  if phase == 'shot' then
    pcall(createScreenshot2, {filename = 'e2r_probe/valpha_' .. shot, writeJPG = false, superSampling = 1})
    out['shot' .. shot] = true
    phase, wait = 'place', 60
    return nil
  end
end)
