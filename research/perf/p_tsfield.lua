-- TSStatic's field 'Disable render optimizations for static objects' (its name is not in the
-- binary's string pool next to the doc; found here by the docs getFields() gives) and whether it
-- takes away the ~10 ms RenderShadows hit of a frame that loads a new shape file (memory: a fixed
-- ~6.3 ms + 0.007 ms a live distinct file, the load not the first draw, castShadows does not
-- matter) (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 900 -f research/perf/p_tsfield.lua
-- Steps: the fields of a TSStatic (name, type, the doc's first words), the candidate (a doc that
-- speaks of render optimizations, else the bool fields not known), then ROUNDS pairs of new
-- 4-material files: A as the mod makes them, B with the candidate set to 1 before registerObject.
-- Each sample: the call's ms, then its frame's ms, Render, RenderShadows, Lua (a frame marked * had
-- a shape of the mod's own too and is left out of the medians).
local cdae = require('ge/extensions/e2r/cdae')
local W = extensions.e2r_world
local ROUNDS = 10
-- the field to try (nil: found from the docs). The docs getFields() gives are the types' only
-- ("Boolean true/false."); the order of the fields (id 5, between skin and playAmbient) is the exe's
-- order of the docs, so 'Disable render optimizations for static objects' is 'dynamic' (probe-p51)
local FIELD = 'dynamic'
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local function quad(material, x)
  return {verts = {vec3(x, 0, 0), vec3(x + 1, 0, 0), vec3(x, 1, 0), vec3(x + 1, 1, 0)}, normals = {vec3(0, 0, 1)},
    uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
      {v = 1, n = 0, u = 1}, {v = 2, n = 0, u = 2}, {v = 3, n = 0, u = 3}}, material = material}
end
local DIR = '/temp/e2r_probe_tsfield'
pcall(function() FS:directoryCreate(DIR) end)
local stamp, serial = os.time() % 100000, 0
local MATS4 = {'e2rf_road', 'e2rf_footway', 'e2rf_curb', 'e2rf_verge'}
local function makeFile(mats)
  local b = cdae.builder()
  for k, m in ipairs(mats) do b:add('quiet', quad(m, k * 2), 0, 0, 0) end
  local parts = b:encodeParts(2)
  b:release()
  serial = serial + 1
  local path = string.format('%s/f%d_%d.cdae', DIR, stamp, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local veh = getPlayerVehicle(0)
local base = veh and veh:getPosition() or core_camera.getPosition()
local made = {}
local function tsstatic(path, x, y, z, field)
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  if field then obj:setField(field, 0, '1') end
  obj.canSave = false
  obj:setPosRot(x, y, z, 0, 0, 0, 1)
  obj:registerObject('')
  made[#made + 1] = obj
  return obj
end
local function modFrame()
  local ok, d = pcall(function() return W and W.dbg() end)
  local S = ok and d and d.S
  return S and S.bundle and S.bundle.frame or -1
end
local KNOWN = {shapeName = true, skin = true, playAmbient = true, meshCulling = true, originSort = true,
  useInstanceRenderData = true, collisionType = true, decalType = true, prebuildCollisionData = true,
  renderNormals = true, forceDetail = true, usePolysoup = true, castShadows = true, hidden = true, locked = true,
  canSave = true, canSaveDynamicFields = true, rotationMatrix = true, position = true, scale = true}
local out = {fields = {}, A = {}, B = {}}
local function fieldsOf(obj)
  local ok, fields = pcall(function() return obj:getFields() end)
  if not ok or type(fields) ~= 'table' then out.fieldsError = tostring(fields); return nil end
  local cand, bools = nil, {}
  for name, info in pairs(fields) do
    local row = {name = name}
    if type(info) == 'table' then
      for k, v in pairs(info) do
        if type(v) == 'string' or type(v) == 'number' or type(v) == 'boolean' then
          local s = tostring(v)
          row[k] = #s > 60 and s:sub(1, 60) or s
          if type(v) == 'string' and v:lower():find('optimi') then cand = name end
        end
      end
    end
    out.fields[#out.fields + 1] = row
    local ty = type(info) == 'table' and tostring(info.type or ''):lower() or ''
    if ty:find('bool') and not KNOWN[name] then bools[#bools + 1] = name end
  end
  table.sort(out.fields, function(a, b) return a.name < b.name end)
  table.sort(bools)
  out.unknownBools = bools
  return cand or bools[1]
end
local function median(list)
  local t = {}
  for _, v in ipairs(list) do t[#t + 1] = v end
  table.sort(t)
  return t[math.ceil(#t / 2)] or -1
end
local phase, wait, k, watch, ready, lastMod, cand = 'fields', 120, 0, nil, nil, modFrame(), nil
return P.task(function(dt, frameMs)
  local mf = modFrame()
  local mark = mf ~= lastMod and '*' or ''
  lastMod = mf
  if watch then
    watch.row.frame = string.format('%s%.1f(R%.1f S%.1f L%.1f)', mark, frameMs, metric('Render'), metric('RenderShadows'), metric('Lua'))
    if mark == '' then
      local list = watch.list
      list.S = list.S or {}
      list.ms = list.ms or {}
      table.insert(list.S, metric('RenderShadows'))
      table.insert(list.ms, frameMs)
    end
    watch = nil
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'fields' then
    local probe = tsstatic(makeFile({'e2rf_road'}), base.x + 30000, base.y, base.z)
    cand = fieldsOf(probe)
    cand = FIELD or cand
    out.candidate = cand
    if not cand then
      for _, o in ipairs(made) do pcall(function() o:delete() end) end
      return out
    end
    local okG, v = pcall(function() return probe:getField(cand, 0) end)
    out.candidateDefault = okG and v or ('error ' .. tostring(v))
    phase, wait = 'sample', 120
    return nil
  end
  if phase == 'sample' then
    if not ready then
      ready = makeFile(MATS4)
      wait = 6
      return nil
    end
    k = k + 1
    local isB = k % 2 == 0
    local list = isB and out.B or out.A
    list.rows = list.rows or {}
    local t = hptimer()
    local obj = tsstatic(ready, base.x + 20 + (k % 8) * 3, base.y + 20, base.z + 1, isB and cand or nil)
    local row = {call = math.floor(t:stop() * 100) / 100}
    if isB then
      local okG, v = pcall(function() return obj:getField(cand, 0) end)
      row.set = okG and v or nil
    end
    list.rows[#list.rows + 1] = row
    watch, ready, wait = {row = row, list = list}, nil, 24
    if k >= 2 * ROUNDS then
      phase, wait = 'done', 60
    end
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
