-- A far file as a ProceduralMesh in view, against the same as a shape (test_world.py --manual
-- --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_procview.lua
-- out/perf probe-vcol (p_vcol.lua, 29.11): a new shape of 7 materials and 1134 triangles took a
-- 10 ms call and its frame ~15 ms of RenderShadows; a ProceduralMesh of the same took 1.5 ms and no
-- RenderShadows, with one material as with seven. But those meshes stood behind the camera. Here
-- every object stands in front of it, and the meshes come as the game gets a worker's: the
-- bridge codec's bytes (bridge_codec.lua), decoded in the timed call with createMesh.
--   shape7   a fresh file of 7 planet materials, 1134 triangles
--   codec7   the same meshes decoded + one ProceduralMesh
--   shape7x8 a fresh file of the 7 materials, 9072 triangles (a far tile's worth)
--   codec7x8 the same decoded + one ProceduralMesh
-- Each the call's ms and the next five frames (ms, Render, Shadows, Lua, and what the mod did in
-- them: world.lua S.frameDid, the frame's or the one before).
local cdae = require('ge/extensions/e2r/cdae')
local codec = require('ge/extensions/e2r/bridge_codec')
local ffi = require('ffi')
local W = extensions.e2r_world
local ROUNDS = 5
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local function did()
  local ok, d = pcall(function() return W and W.dbg() end)
  local S = ok and d and d.S
  local f = S and S.frameDid
  if not f then return '' end
  local keys = {}
  for k in pairs(f) do if k ~= 'slice' and k ~= 'boost' then keys[#keys + 1] = k end end
  table.sort(keys)
  return #keys > 0 and ('[' .. table.concat(keys, ',') .. ']') or ''
end
local DIR = '/temp/e2r_probe_procview'
pcall(function() FS:directoryCreate(DIR) end)
local stamp = os.time() % 100000
pcall(ffi.cdef, 'typedef struct { int32_t v, n, u; } e2r_face_t; typedef struct { double u, v; } e2r_uv_t;')
local FACE, UV = ffi.typeof('e2r_face_t'), ffi.typeof('e2r_uv_t')
local MATS = {'e2rf_road', 'e2rf_road_major', 'e2rf_sidewalk', 'e2rf_ground', 'e2rf_meadow', 'e2rf_park', 'e2rf_paved'}

-- a patch of n x n quads, size s, at x0, y0, as the generator makes a mesh (cdata corners)
local function patch(material, x0, y0, n, s)
  local verts, uvs, faces = {}, {}, {}
  for j = 0, n do
    for i = 0, n do
      verts[#verts + 1] = vec3(x0 + i * s / n, y0 + j * s / n, (i + j) % 3 * .2)
      uvs[#uvs + 1] = UV(i / n, -j / n)
    end
  end
  local function at(i, j) return j * (n + 1) + i end
  for j = 0, n - 1 do
    for i = 0, n - 1 do
      for _, v in ipairs({at(i, j), at(i + 1, j + 1), at(i + 1, j), at(i, j), at(i, j + 1), at(i + 1, j + 1)}) do
        faces[#faces + 1] = FACE(v, 0, v)
      end
    end
  end
  return {verts = verts, normals = {vec3(0, 0, 1)}, uvs = uvs, faces = faces, material = material}
end
-- 7 patches of n x n quads (n = 9: 1134 triangles; n = 25: 8750)
local function farMeshes(n)
  local out = {}
  for k = 1, 7 do out[#out + 1] = patch(MATS[k], (k - 1) * 12, 0, n, 10) end
  return out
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
end
local function procMesh(bytes, pos)
  local item = codec.decode(bytes)
  local obj = createObject('ProceduralMesh')
  obj:registerObject('')
  obj.canSave = false
  obj:createMesh({item.meshes})
  obj:setPosition(pos)
  objects[#objects + 1] = obj
end

local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
-- the camera 40 m over the car looking north and down; the objects 60-140 m ahead of it
local cam = base + vec3(0, 0, 40)
local function placeAt(s)
  return vec3(base.x - 50 + (s % 3) * 35, base.y + 60 + (s % 4) * 25, base.z + 12 + (s % 5) * 2)
end
local order = {'shape7', 'codec7', 'shape7x8', 'codec7x8'}
local steps = {}
for _ = 1, ROUNDS do for _, v in ipairs(order) do steps[#steps + 1] = v end end

local out = {rows = {}}
local phase, wait, watch, ready, s = 'settle', 600, nil, nil, 1
return P.task(function(dt, frameMs)
  if watch then
    watch.next[#watch.next + 1] = string.format('%.1f(R%.1f S%.1f L%.1f)%s', frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'), did())
    if #watch.next >= 5 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'settle' then
    pcall(function() commands.setFreeCamera() end)
    core_camera.setPosition(0, cam)
    core_camera.setRotation(0, quatFromDir(vec3(0, 1, -.45):normalized(), vec3(0, 0, 1)))
    phase, wait = 'cost', 120
    return nil
  end
  if s > #steps then
    for _, o in ipairs(objects) do pcall(function() o:delete() end) end
    return out
  end
  local kind = steps[s]
  if not ready then
    local n = kind:find('x8') and 25 or 9
    ready = kind:find('shape') and writeShape(farMeshes(n), kind) or codec.encode({meshes = farMeshes(n)})
    wait = 8
    return nil
  end
  local rec = {kind = kind, next = {}, before = did()}
  local t = hptimer()
  local ok, err = pcall(function()
    if kind:find('shape') then tsstatic(ready, placeAt(s)) else procMesh(ready, placeAt(s)) end
  end)
  rec.call = math.floor(t:stop() * 10) / 10
  rec.err = not ok and tostring(err) or nil
  out.rows[#out.rows + 1] = rec
  watch, ready, s, wait = rec, nil, s + 1, 30
  return nil
end)
