-- What a new shape file costs by its materials and triangles (test_world.py --manual --probe,
-- landed):  python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_shape2.lua
-- out/perf probe-fade (29.11): another TSStatic of a loaded file costs nothing; the same bytes under
-- a new name cost 10-20 ms of Lua in the call and 16-21 ms of RenderShadows in that frame, hidden
-- or not. Synthetic files written here with cdae.lua tell which part grows with what:
--   m1t2    one material, 2 triangles            m8t16   eight materials, 2 triangles each
--   m1t20k  one material, 20 000 triangles       m8t20k  eight materials, 20 000 triangles
--   fade    one alpha-tested land fade, 2 tris   view    m1t2 placed in front of the camera
-- Each variant ROUNDS times (a new file every time): the call's ms, the next two frames.
local cdae = require('ge/extensions/e2r/cdae')
local ROUNDS = 3
local MATS = {'e2rf_road', 'e2rf_curb', 'e2rf_sidewalk_tile', 'e2rf_paved', 'e2rf_road_worn', 'e2rf_yard',
  'e2rf_fence_mesh', 'e2rf_roof'}
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
-- a grid of tris triangles (even) at x0, one material
local function grid(material, tris, x0)
  local verts, normals, uvs, faces = {}, {vec3(0, 0, 1)}, {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}}, {}
  local quads = math.max(1, math.floor(tris / 2))
  local side = math.ceil(math.sqrt(quads))
  local q = 0
  for i = 0, side - 1 do
    for j = 0, side - 1 do
      if q >= quads then break end
      local b = #verts
      verts[b + 1] = vec3(x0 + i, j, 0)
      verts[b + 2] = vec3(x0 + i + 1, j, 0)
      verts[b + 3] = vec3(x0 + i, j + 1, 0)
      verts[b + 4] = vec3(x0 + i + 1, j + 1, 0)
      local f = #faces
      faces[f + 1], faces[f + 2], faces[f + 3] = {v = b, n = 0, u = 0}, {v = b + 2, n = 0, u = 2}, {v = b + 1, n = 0, u = 1}
      faces[f + 4], faces[f + 5], faces[f + 6] = {v = b + 1, n = 0, u = 1}, {v = b + 2, n = 0, u = 2}, {v = b + 3, n = 0, u = 3}
      q = q + 1
    end
  end
  return {verts = verts, normals = normals, uvs = uvs, faces = faces, material = material}
end
local serial = 0
local function makeFile(mats, trisEach)
  local b = cdae.builder()
  for k, m in ipairs(mats) do b:add('quiet', grid(m, trisEach, (k - 1) * 200), 0, 0, 0) end
  local parts = b:encodeParts(2)
  serial = serial + 1
  local path = string.format('/temp/e2r_probe_shape2/f%d_%d.cdae', os.time() % 100000, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local spawned = {}
local function spawn(path, view)
  local veh = getPlayerVehicle(0)
  local p = veh:getPosition()
  local x, y, z = p.x + 30, p.y + 30, p.z - 50
  if view then
    local cam = core_camera and core_camera.getPosition and core_camera.getPosition() or p
    local dir = core_camera and core_camera.getForward and core_camera.getForward() or vec3(1, 0, 0)
    x, y, z = cam.x + dir.x * 20, cam.y + dir.y * 20, cam.z + dir.z * 20 - 1
  end
  local t = hptimer()
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  obj:setPosRot(x, y, z, 0, 0, 0, 1)
  obj:registerObject('')
  spawned[#spawned + 1] = obj
  return math.floor(t:stop() * 10) / 10
end
local variants = {
  {'m1t2', {MATS[1]}, 2}, {'m8t16', MATS, 2}, {'m1t20k', {MATS[1]}, 20000}, {'m8t20k', MATS, 2500},
  {'fade', {'e2rf_fade_dry4'}, 2}, {'view', {MATS[1]}, 2, true},
}
local steps = {}
for r = 1, ROUNDS do for _, v in ipairs(variants) do steps[#steps + 1] = v end end
pcall(function() FS:directoryCreate('/temp/e2r_probe_shape2') end)
local out, s, wait, watch, ready = {rows = {}}, 1, 30, nil, nil
return P.task(function(dt, frameMs)
  if watch then
    watch.next[#watch.next + 1] = string.format('%.1f(R%.1f S%.1f L%.1f)', frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'))
    if #watch.next >= 2 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if s > #steps then
    for _, o in ipairs(spawned) do pcall(function() o:delete() end) end
    return out
  end
  local v = steps[s]
  if not ready then
    -- the file is written a frame ahead: its making is not the spawn's cost
    local ok, path = pcall(makeFile, v[2], v[3])
    ready = ok and path or false
    if not ok then out.rows[#out.rows + 1] = {kind = v[1], err = tostring(path)}; s = s + 1; ready = nil end
    wait = 6
    return nil
  end
  local rec = {kind = v[1], next = {}}
  local ok, ms = pcall(spawn, ready, v[4])
  rec.call = ok and ms or nil
  rec.err = not ok and tostring(ms) or nil
  out.rows[#out.rows + 1] = rec
  watch, ready, s, wait = rec, nil, s + 1, 20
  return nil
end)
