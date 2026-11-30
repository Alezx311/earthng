-- Does the RenderShadows hit of a new shape file grow with the live files' materials, or with the files
-- (meshes) alone? (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 1500 -f research/perf/p_shscale4.lua
-- out/perf probe-shscale2: ~6.3 ms + ~0.007 ms for each distinct live file (files of one mesh, one
-- material); probe-shscale3: files of 8 meshes (one material) ~2x that. A tile's files are one mesh of
-- ~8 materials. Steps, each against the cleared step next to it (the world keeps streaming in round
-- the landing, so the base drifts):
--   base      as landed
--   mats8     +ADD files of one mesh of 8 materials, 30 km off
--   cleared1  those deleted
--   mats1     +ADD files of one mesh of one material
--   cleared2  those deleted
-- Each step: SAMPLES new 4-material files, one every 24 frames; the medians of RenderShadows and the
-- frame over the unmarked ones (a frame marked * had a shape of the mod's own).
local cdae = require('ge/extensions/e2r/cdae')
local W = extensions.e2r_world
local SAMPLES, ADD = 12, 300
local MATS8 = {'e2rf_road', 'e2rf_water', 'e2rf_curb', 'e2rf_footway', 'e2rf_rail', 'e2rf_sand', 'e2rf_verge', 'e2rf_road'}
MATS8[8] = nil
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
local DIR = '/temp/e2r_probe_shscale4'
pcall(function() FS:directoryCreate(DIR) end)
local stamp, serial = os.time() % 100000, 0
local MATS4 = {'e2rf_road', 'e2rf_footway', 'e2rf_curb', 'e2rf_verge'}
-- one object ('quiet'): one mesh, a primitive a material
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
local extras, samples = {}, {}
local function tsstatic(path, x, y, z, list)
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  obj:setPosRot(x, y, z, 0, 0, 0, 1)
  obj:registerObject('')
  list[#list + 1] = obj
  return obj
end
local function modFrame()
  local ok, d = pcall(function() return W and W.dbg() end)
  local S = ok and d and d.S
  return S and S.bundle and S.bundle.frame or -1
end
local function liveStatics()
  local ok, n, files = pcall(function()
    local names = scenetree.findClassObjects('TSStatic')
    local seen, k = {}, 0
    for _, name in ipairs(names or {}) do
      local o = scenetree.findObject(name)
      local f = o and o:getField('shapeName', 0)
      if f and not seen[f] then seen[f] = true; k = k + 1 end
    end
    return names and #names or -1, k
  end)
  return ok and n or -1, ok and files or -1
end

local out = {steps = {}}
local plan = {'base', 'mats8', 'cleared1', 'mats1', 'cleared2'}
local MATS = {mats8 = MATS8, mats1 = {'e2rf_road'}}
local p, phase, wait, k, watch, ready, lastMod = 1, 'prep', 120, 0, nil, nil, modFrame()
local made = 0
local cur
local function median(list)
  local t = {}
  for _, v in ipairs(list) do t[#t + 1] = v end
  table.sort(t)
  return t[math.ceil(#t / 2)] or -1
end
return P.task(function(dt, frameMs)
  local mf = modFrame()
  local mark = mf ~= lastMod and '*' or ''
  lastMod = mf
  if watch then
    watch.frame = string.format('%s%.1f(R%.1f S%.1f L%.1f)', mark, frameMs, metric('Render'), metric('RenderShadows'), metric('Lua'))
    if mark == '' then table.insert(cur.S, metric('RenderShadows')); table.insert(cur.ms, frameMs) end
    watch = nil
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if phase == 'prep' then
    local step = plan[p]
    if not step then
      for _, o in ipairs(samples) do pcall(function() o:delete() end) end
      for _, st in ipairs(out.steps) do st.medS, st.medMs, st.S, st.ms = median(st.S), median(st.ms), nil, nil end
      return out
    end
    if MATS[step] then
      -- 10 a frame, 30 km off
      for _ = 1, 10 do
        if made >= ADD then break end
        made = made + 1
        tsstatic(makeFile(MATS[step]), base.x + 30000 + (made % 50) * 10, base.y + math.floor(made / 50) * 10, base.z, extras)
      end
      if made < ADD then return nil end
      made = 0
    elseif step:match('^cleared') then
      for _, o in ipairs(extras) do pcall(function() o:delete() end) end
      extras = {}
    end
    local statics, files = liveStatics()
    cur = {step = step, statics = statics, files = files, rows = {}, S = {}, ms = {}}
    out.steps[#out.steps + 1] = cur
    phase, wait, k = 'sample', 120, 0
    return nil
  end
  if phase == 'sample' then
    if not ready then
      ready = makeFile(MATS4)
      wait = 6
      return nil
    end
    k = k + 1
    local t = hptimer()
    tsstatic(ready, base.x + 20 + (k % 8) * 3, base.y + 20, base.z + 1, samples)
    local row = {call = math.floor(t:stop() * 100) / 100}
    cur.rows[#cur.rows + 1] = row
    watch, ready, wait = row, nil, 24
    if k >= SAMPLES then
      phase, p, wait = 'prep', p + 1, 60
    end
    return nil
  end
end)
