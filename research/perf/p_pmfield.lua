-- ProceduralMesh (far.lua bands, collision proxies, world.lua 'proc' items): its fields, and
-- whether 'dynamic' (TSStatic's "Disable render optimizations for static objects", which took a new
-- shape file's frame 28 -> 10 ms, probe-p51b) is there and makes a mesh's frame cheaper
-- (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 900 -f research/perf/p_pmfield.lua
-- ROUNDS pairs: A a grid mesh of ~TRIS triangles as far.lua makes it (hidden first, shown after
-- createMesh like spawnHidden), B the same with 'dynamic' 1 before registerObject. Each sample: the
-- call's ms, then its frame's ms, Render, RenderShadows (frames with a shape of the mod's own left
-- out of the medians).
local W = extensions.e2r_world
local ROUNDS, GRID = 8, 45   -- 45 x 45 quads: 4050 triangles
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local function grid(material)
  local verts, uvs, faces = {}, {}, {}
  for j = 0, GRID do
    for i = 0, GRID do
      verts[#verts + 1] = vec3(i * 4, j * 4, math.sin(i * .3) * 2)
      uvs[#uvs + 1] = {u = i / GRID, v = j / GRID}
    end
  end
  local row = GRID + 1
  for j = 0, GRID - 1 do
    for i = 0, GRID - 1 do
      local a, b, c, d = j * row + i, j * row + i + 1, (j + 1) * row + i, (j + 1) * row + i + 1
      faces[#faces + 1] = {v = a, n = 0, u = a}; faces[#faces + 1] = {v = c, n = 0, u = c}; faces[#faces + 1] = {v = b, n = 0, u = b}
      faces[#faces + 1] = {v = b, n = 0, u = b}; faces[#faces + 1] = {v = c, n = 0, u = c}; faces[#faces + 1] = {v = d, n = 0, u = d}
    end
  end
  return {verts = verts, uvs = uvs, normals = {vec3(0, 0, 1)}, faces = faces, material = material}
end
local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
local made = {}
local function modFrame()
  local ok, d = pcall(function() return W and W.dbg() end)
  local S = ok and d and d.S
  return S and S.bundle and S.bundle.frame or -1
end
local out = {fields = {}, A = {}, B = {}}
local function median(list)
  local t = {}
  for _, v in ipairs(list) do t[#t + 1] = v end
  table.sort(t)
  return t[math.ceil(#t / 2)] or -1
end
local function spawn(name, mesh, x, y, dynamic)
  local obj = createObject('ProceduralMesh')
  if dynamic then pcall(function() obj:setField('dynamic', 0, '1') end) end
  obj:registerObject(name)
  obj.canSave = false
  obj:setHidden(true)
  obj:createMesh({{mesh}})
  obj:setPosition(vec3(x, y, base.z + 2))
  made[#made + 1] = obj
  return obj
end
local phase, wait, k, watch, lastMod = 'fields', 60, 0, nil, modFrame()
local MATS = {'e2rf_road', 'e2rf_footway', 'e2rf_curb', 'e2rf_verge'}
return P.task(function(dt, frameMs)
  local mf = modFrame()
  local mark = mf ~= lastMod and '*' or ''
  lastMod = mf
  if watch then
    watch.row.frame = string.format('%s%.1f(R%.1f S%.1f)', mark, frameMs, metric('Render'), metric('RenderShadows'))
    if mark == '' then
      local list = watch.list
      list.S = list.S or {}
      list.ms = list.ms or {}
      table.insert(list.S, metric('RenderShadows'))
      table.insert(list.ms, frameMs)
    end
    -- shown the frame after (as far.lua reveals a batch)
    pcall(function() watch.obj:setHidden(false) end)
    watch = nil
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'fields' then
    local probe = createObject('ProceduralMesh')
    probe:registerObject('')
    made[#made + 1] = probe
    local ok, fields = pcall(function() return probe:getFields() end)
    if ok and type(fields) == 'table' then
      for name, info in pairs(fields) do
        out.fields[#out.fields + 1] = name .. ':' .. (type(info) == 'table' and tostring(info.type) or '?')
      end
      table.sort(out.fields)
      out.hasDynamic = fields.dynamic ~= nil
    else
      out.fieldsError = tostring(fields)
    end
    phase, wait = 'sample', 30
    return nil
  end
  if phase == 'sample' then
    k = k + 1
    local isB = k % 2 == 0
    local list = isB and out.B or out.A
    list.rows = list.rows or {}
    local mesh = grid(MATS[(k % #MATS) + 1])
    local t = hptimer()
    local obj = spawn('e2r_pmprobe_' .. k, mesh, base.x + 30 + (k % 4) * 200, base.y + 30 + math.floor(k / 4) * 200, isB)
    local row = {call = math.floor(t:stop() * 100) / 100}
    if isB then
      local okG, v = pcall(function() return obj:getField('dynamic', 0) end)
      row.set = okG and v or nil
    end
    list.rows[#list.rows + 1] = row
    watch, wait = {row = row, list = list, obj = obj}, 24
    if k >= 2 * ROUNDS then phase, wait = 'done', 60 end
    return nil
  end
  if phase == 'done' then
    for _, o in ipairs(made) do pcall(function() o:delete() end) end
    for _, list in ipairs({out.A, out.B}) do
      list.medS, list.medMs = median(list.S or {}), median(list.ms or {})
      list.S, list.ms = nil, nil
    end
    return out
  end
end)
