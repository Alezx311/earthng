-- Vertex colours in the mod's own shapes, and what a far file costs as a shape, as a
-- ProceduralMesh and as one vertex-coloured material (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_vcol.lua
-- A far tile is ~7 files of ~7 materials (research/perf/shape_census.py --far): the boxes of its
-- buildings in the near walls' own materials, 20-100 triangles each. One white material with
-- vertColor tinted per vertex would be one or two files.
-- Part 1, the look: a wall of 2 m quads 12 m in front of a free camera, a row a colour:
--   A  an untextured material with baseColorFactor = the colour (sRGB, as the planet's take it)
--   B  one white vertColor material, the colour's bytes on the vertices as they are
--   C  the same, the colour turned linear first
-- then a screenshot (e2r_probe/vcol.png) and each quad's pixels read back through the
-- screenshot's file are left to the caller: the answer says where each quad is on screen.
-- Part 2, the cost: each kind ROUNDS times, a fresh file or object each time, the call's ms and
-- the next four frames (ms, Render, Shadows, Lua); * = a frame the mod spawned a shape in.
--   shape7  a file of 7 planet materials, ~1100 triangles (a far file)
--   proc7   the same meshes as one ProceduralMesh
--   vc1     the same meshes in one file, one vertColor material, each mesh its colour
--   proc1   one ProceduralMesh of the same triangles in the vertColor material
local cdae = require('ge/extensions/e2r/cdae')
local W = extensions.e2r_world
local ROUNDS = 4
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local function modFrame()
  local ok, d = pcall(function() return W and W.dbg() end)
  local S = ok and d and d.S
  return S and S.bundle and S.bundle.frame or -1
end
local DIR = '/temp/e2r_probe_vcol'
pcall(function() FS:directoryCreate(DIR) end)
local stamp = os.time() % 100000

-- the materials: white vertColor, and a plain one a colour
local COLOURS = {{.5, .5, .5}, {.8, .2, .15}, {.2, .35, .8}, {.95, .9, .75}}
local function lin(c) return c <= .04045 and c / 12.92 or ((c + .055) / 1.055) ^ 2.4 end
local mats = {}
mats['e2r_vc_white'] = {name = 'e2r_vc_white', mapTo = 'e2r_vc_white', class = 'Material', version = 1.5,
  Stages = {{baseColorFactor = {1, 1, 1, 1}, roughnessFactor = .9, metallicFactor = 0, vertColor = true}, {}, {}, {}}}
for k, c in ipairs(COLOURS) do
  local name = 'e2r_vc_ref' .. k
  mats[name] = {name = name, mapTo = name, class = 'Material', version = 1.5,
    Stages = {{baseColorFactor = {c[1], c[2], c[3], 1}, roughnessFactor = .9, metallicFactor = 0}, {}, {}, {}}}
end
local matFile = DIR .. '/materials_' .. stamp .. '.json'
jsonWriteFile(matFile, mats, true)
loadJsonMaterialsFile(matFile)

-- a quad standing up (normal -y: it faces a camera south of it), w x h, at x, z
local function wallQuad(material, x, z, w, h, colour)
  return {verts = {vec3(x, 0, z), vec3(x + w, 0, z), vec3(x + w, 0, z + h), vec3(x, 0, z + h)},
    normals = {vec3(0, -1, 0)}, uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 1, v = -1}, {u = 0, v = -1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
      {v = 0, n = 0, u = 0}, {v = 3, n = 0, u = 3}, {v = 2, n = 0, u = 2}},
    material = material, color = colour}
end
-- a flat patch of n x n quads, size s, at x0, y0 (a far file's piece)
local function patch(material, x0, y0, n, s, colour)
  local verts, uvs, faces = {}, {}, {}
  for j = 0, n do
    for i = 0, n do
      verts[#verts + 1] = vec3(x0 + i * s / n, y0 + j * s / n, 0)
      uvs[#uvs + 1] = {u = i / n, v = -j / n}
    end
  end
  local function at(i, j) return j * (n + 1) + i end
  for j = 0, n - 1 do
    for i = 0, n - 1 do
      for _, v in ipairs({at(i, j), at(i + 1, j + 1), at(i + 1, j), at(i, j), at(i, j + 1), at(i + 1, j + 1)}) do
        faces[#faces + 1] = {v = v, n = 0, u = v}
      end
    end
  end
  return {verts = verts, normals = {vec3(0, 0, 1)}, uvs = uvs, faces = faces, material = material, color = colour}
end

local serial = 0
local function writeShape(meshes, name)
  local b = cdae.builder()
  for _, m in ipairs(meshes) do b:add('quiet', m, 0, 0, 0) end
  local parts = b:encodeParts(2)
  b:release()
  serial = serial + 1
  local path = string.format('%s/%s_%d_%d.cdae', DIR, name, stamp, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local objects = {}
local function tsstatic(path, pos)
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  obj:setPosRot(pos.x, pos.y, pos.z, 0, 0, 0, 1)
  obj:registerObject('')
  objects[#objects + 1] = obj
  return obj
end
local function procMesh(meshes, pos)
  local obj = createObject('ProceduralMesh')
  obj:registerObject('')
  obj.canSave = false
  obj:createMesh({meshes})
  obj:setPosition(pos)
  objects[#objects + 1] = obj
  return obj
end

local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
local ground = base.z
do
  local d = castRayStatic(vec3(base.x, base.y, base.z + 50), vec3(0, 0, -1), 200)
  if d and d < 200 then ground = base.z + 50 - d end
end
-- part 1: the wall 30 m north-east of the car, high enough to stand clear of what is round it
local wallAt = vec3(base.x + 20, base.y + 30, ground + 25)
local look = {}
do
  local meshes = {}
  for k, c in ipairs(COLOURS) do
    local z = (#COLOURS - k) * 2.2
    meshes[#meshes + 1] = wallQuad('e2r_vc_ref' .. k, 0, z, 2, 2)
    meshes[#meshes + 1] = wallQuad('e2r_vc_white', 2.2, z, 2, 2, {c[1], c[2], c[3]})
    meshes[#meshes + 1] = wallQuad('e2r_vc_white', 4.4, z, 2, 2, {lin(c[1]), lin(c[2]), lin(c[3])})
  end
  look.file = writeShape(meshes, 'look')
end

local function farMeshes(material, coloured)
  local out = {}
  for k = 1, 7 do
    local c = COLOURS[(k - 1) % #COLOURS + 1]
    -- 9 x 9 quads: 162 triangles a piece, 1134 in all
    out[#out + 1] = patch(material or ({'e2rf_road', 'e2rf_road_major', 'e2rf_sidewalk', 'e2rf_ground', 'e2rf_meadow',
      'e2rf_park', 'e2rf_paved'})[k], (k - 1) * 12, 0, 9, 10, coloured and {c[1], c[2], c[3]} or nil)
  end
  return out
end
local order = {'shape7', 'proc7', 'vc1', 'proc1'}
local steps = {}
for _ = 1, ROUNDS do for _, v in ipairs(order) do steps[#steps + 1] = v end end

local out = {look = look, rows = {}}
local phase, wait, watch, ready, lastMod, s = 'look', 20, nil, nil, modFrame(), 1
return P.task(function(dt, frameMs)
  local mf = modFrame()
  local mark = mf ~= lastMod and '*' or ''
  lastMod = mf
  if watch then
    watch.next[#watch.next + 1] = string.format('%s%.1f(R%.1f S%.1f L%.1f)', mark, frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'))
    if #watch.next >= 4 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'look' then
    tsstatic(look.file, wallAt)
    -- the camera 12 m south of the wall's middle, level with it
    local mid = wallAt + vec3(3.3, 0, 4.3)
    local cam = mid + vec3(0, -12, 0)
    pcall(function() commands.setFreeCamera() end)
    core_camera.setPosition(0, cam)
    core_camera.setRotation(0, quatFromDir((mid - cam):normalized(), vec3(0, 0, 1)))
    phase, wait = 'shot', 90
    return nil
  elseif phase == 'shot' then
    pcall(createScreenshot2, {filename = 'e2r_probe/vcol', writeJPG = false, superSampling = 1})
    out.camera = {core_camera.getPosition().x, core_camera.getPosition().y, core_camera.getPosition().z}
    phase, wait = 'cost', 60
    return nil
  end
  if s > #steps then
    for _, o in ipairs(objects) do pcall(function() o:delete() end) end
    return out
  end
  local kind = steps[s]
  if (kind == 'shape7' or kind == 'vc1') and not ready then
    ready = kind == 'shape7' and writeShape(farMeshes(nil, false), 'f7') or writeShape(farMeshes('e2r_vc_white', true), 'vc')
    wait = 6
    return nil
  end
  local pos = vec3(base.x - 60 - (s % 4) * 30, base.y - 60, ground + 40 + s)
  local meshes = (kind == 'proc7' and farMeshes(nil, false)) or (kind == 'proc1' and farMeshes('e2r_vc_white', false)) or nil
  local rec = {kind = kind, next = {}}
  local t = hptimer()
  local ok, err = pcall(function()
    if kind == 'shape7' or kind == 'vc1' then tsstatic(ready, pos) else procMesh(meshes, pos) end
  end)
  rec.call = math.floor(t:stop() * 10) / 10
  rec.err = not ok and tostring(err) or nil
  out.rows[#out.rows + 1] = rec
  watch, ready, s, wait = rec, nil, s + 1, 24
  return nil
end)
