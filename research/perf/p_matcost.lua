-- What a material costs a new shape file, by the maps it has (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_matcost.lua
-- A new file costs ~2.8 ms + ~1.25 ms a material (probe-shape2), but a file of one untextured
-- vertColor material took 2.5-3.1 ms against 10-10.5 ms for seven textured ones (probe-vcol, 29.11).
-- If a material's part is its textures (Vulkan descriptor sets, samplers), the maps decide it.
-- All materials are the planet's, warmed first in one file (their textures loaded), as a drive
-- has them; then each round a fresh file of 1134 triangles over the kind's materials:
--   plain7  seven materials without a map (colour only)
--   col7    seven with baseColorMap only
--   cn7     seven with baseColorMap + normalMap (348 of the planet's 579)
--   full7   seven with baseColorMap, normalMap, roughnessMap, ambientOcclusionMap
--   det7    seven with the detail maps (ground kinds)
--   cn1     one baseColorMap + normalMap material (the file's own cost)
--   plain1  one material without a map
-- Each: the call's ms and the next frame (ms, Shadows, Lua).
local cdae = require('ge/extensions/e2r/cdae')
local ffi = require('ffi')
local ROUNDS = 6
local KINDS = {
  plain7 = {'e2rf_pipe', 'e2rf_plate', 'e2rf_paint_red', 'e2rf_fascia', 'e2rf_sign_white', 'e2rf_sign_yellow', 'e2rf_sign_green'},
  col7 = {'e2rf_wall_pnl_grey', 'e2rf_wall_pnl_beige', 'e2rf_wall_pnl_pink', 'e2rf_wall_pnl_blue', 'e2rf_wall_pnl_white',
    'e2rf_wall_lgg_cream', 'e2rf_wall_lgg_grey'},
  cn7 = {'e2rf_wall_panel', 'e2rf_wall_precast', 'e2rf_wall_brick', 'e2rf_wall_brick_red', 'e2rf_wall_brick_white',
    'e2rf_wall_plaster', 'e2rf_wall_stucco'},
  full7 = {'e2rf_paved', 'e2rf_roof', 'e2rf_curb', 'e2rf_parapet', 'e2rf_roof_sheet', 'e2rf_roof_mtile_red', 'e2rf_roof_mtile_brown'},
  det7 = {'e2rf_ground', 'e2rf_meadow', 'e2rf_farmland', 'e2rf_grass_dry', 'e2rf_grass_lush', 'e2rf_earth', 'e2rf_farmland_y'},
  cn1 = {'e2rf_wall_panel'},
  plain1 = {'e2rf_pipe'},
}
local ORDER = {'plain7', 'col7', 'cn7', 'full7', 'det7', 'cn1', 'plain1'}
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local DIR = '/temp/e2r_probe_matcost'
pcall(function() FS:directoryCreate(DIR) end)
local stamp = os.time() % 100000
pcall(ffi.cdef, 'typedef struct { int32_t v, n, u; } e2r_face_t; typedef struct { double u, v; } e2r_uv_t;')
local FACE, UV = ffi.typeof('e2r_face_t'), ffi.typeof('e2r_uv_t')
local function patch(material, x0, n, s)
  local verts, uvs, faces = {}, {}, {}
  for j = 0, n do
    for i = 0, n do
      verts[#verts + 1] = vec3(x0 + i * s / n, j * s / n, 0)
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
local serial = 0
local function writeShape(mats, name)
  local b = cdae.builder()
  -- 1134 triangles over the materials (7 x 162, or one of 1134)
  local n = #mats >= 7 and 9 or 24
  for k, m in ipairs(mats) do b:add('quiet', patch(m, (k - 1) * 12, n, 10), 0, 0, 0) end
  local parts = b:encodeParts(2)
  b:release()
  serial = serial + 1
  local path = string.format('%s/%s_%d_%d.cdae', DIR, name, stamp, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local objects = {}
local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
local function tsstatic(path, k)
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  obj:setPosRot(base.x - 40 + (k % 5) * 20, base.y + 50 + (k % 3) * 20, base.z + 10, 0, 0, 0, 1)
  obj:registerObject('')
  objects[#objects + 1] = obj
end
-- the warm file: every material of every kind
local all, seen = {}, {}
for _, kind in ipairs(ORDER) do
  for _, m in ipairs(KINDS[kind]) do if not seen[m] then seen[m] = true; all[#all + 1] = m end end
end
local warm = writeShape(all, 'warm')
local steps = {}
for _ = 1, ROUNDS do for _, v in ipairs(ORDER) do steps[#steps + 1] = v end end
local out = {rows = {}}
local phase, wait, watch, ready, s = 'settle', 600, nil, nil, 1
return P.task(function(dt, frameMs)
  if watch then
    watch.next = string.format('%.1f(S%.1f L%.1f)', frameMs, metric('RenderShadows'), metric('Lua'))
    watch = nil
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'settle' then
    local t = hptimer()
    tsstatic(warm, 0)
    out.warm = math.floor(t:stop())
    phase, wait = 'cost', 240
    return nil
  end
  if s > #steps then
    for _, o in ipairs(objects) do pcall(function() o:delete() end) end
    -- the kinds' median calls
    local by = {}
    for _, r in ipairs(out.rows) do by[r.kind] = by[r.kind] or {}; table.insert(by[r.kind], r.call) end
    out.median = {}
    for kind, list in pairs(by) do table.sort(list); out.median[kind] = list[math.ceil(#list / 2)] end
    return out
  end
  local kind = steps[s]
  if not ready then
    ready = writeShape(KINDS[kind], kind)
    wait = 8
    return nil
  end
  local rec = {kind = kind}
  local t = hptimer()
  local ok, err = pcall(tsstatic, ready, s)
  rec.call = math.floor(t:stop() * 100) / 100
  rec.err = not ok and tostring(err) or nil
  out.rows[#out.rows + 1] = rec
  watch, ready, s, wait = rec, nil, s + 1, 20
  return nil
end)
