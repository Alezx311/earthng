-- What the RenderShadows hit of a new shape file counts: files, meshes in them, or ProceduralMesh too
-- (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 1200 -f research/perf/p_shscale3.lua
-- out/perf probe-shscale2 (29.11): ~6.3 ms + ~0.007 ms for each distinct file loaded (710 files 11.3 ms,
-- 2346 22.8), files of one mesh each. Steps here, each +400 of a kind, 30 km off:
--   pmHidden  ProceduralMesh of a quad, hidden (as a near tile's proxies)
--   pmShown   ProceduralMesh of a quad, shown
--   files8    files of 8 meshes each (8 classes of a quad), 200 of them
--   cleared   all deleted
-- out/perf probe-shscale (p_shadowscale.lua, 29.11): 2000 more TSStatic of one file +1.1 ms, 400 more
-- files of their own +3.8 ms (~0.01 ms a file), 2.2 of it left after they were deleted. Steps here:
-- base, then +200, +400 (600), +800 (1400) files of their own, then all deleted, and a minute later;
-- each with the live TSStatic and their distinct files counted.
-- If the hit is a scene-wide rebuild on a new shape resource (static batches, shadow caches), it
-- grows with the objects or with the distinct shapes registered, and fewer live files cut it; if it
-- is the load itself, it stays. Steps (each: SAMPLES new 4-material files, one every 24 frames; the
-- call's ms and its frame's ms, Render, Shadows, Lua; a frame marked * had a shape of the mod's own):
--   base     as landed
--   copies   after COPIES more TSStatic of one loaded file (no new resource)
--   distinct after DISTINCT more files of their own (new resources), 8 a frame
--   cleared  after all of the probe's extra objects are deleted
local cdae = require('ge/extensions/e2r/cdae')
local W = extensions.e2r_world
local SAMPLES, COPIES, DISTINCT = 8, 0, 0
local ADD = {files8 = 200}
local PM = {pmHidden = true, pmShown = false}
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
local DIR = '/temp/e2r_probe_shadowscale'
pcall(function() FS:directoryCreate(DIR) end)
local stamp, serial = os.time() % 100000, 0
local MATS4 = {'e2rf_road', 'e2rf_footway', 'e2rf_curb', 'e2rf_verge'}
local function makeFile(mats, classes)
  local b = cdae.builder()
  for k, m in ipairs(mats) do b:add('quiet', quad(m, k * 2), 0, 0, 0) end
  for k = 2, classes or 1 do b:add('quiet' .. k, quad('e2rf_road', k * 2), 0, 0, 0) end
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
local plan = {'base', 'pmHidden', 'pmShown', 'files8', 'cleared'}
local p, phase, wait, k, watch, ready, lastMod = 1, 'prep', 120, 0, nil, nil, modFrame()
local copyFile, made = nil, 0
local S_later, S_pm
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
    -- the step's scene
    local step = plan[p]
    if not step then
      for _, o in ipairs(samples) do pcall(function() o:delete() end) end
      -- (each step's medians, from its unmarked frames)
      for _, st in ipairs(out.steps) do st.medS, st.medMs, st.S, st.ms = median(st.S), median(st.ms), nil, nil end
      return out
    end
    if ADD[step] then
      -- 10 a frame, 30 km off, one material each
      for _ = 1, 10 do
        if made >= (cur and cur.target or 0) + ADD[step] then break end
        made = made + 1
        tsstatic(makeFile({'e2rf_road'}, 8), base.x + 30000 + (made % 50) * 10, base.y + math.floor(made / 50) * 10, base.z, extras)
      end
      if made < (cur and cur.target or 0) + ADD[step] then return nil end
    elseif PM[step] ~= nil then
      -- 20 a frame, a quad each (createMesh as world.lua spawns a mesh)
      S_pm = S_pm or 0
      for _ = 1, 20 do
        if S_pm >= 400 * (PM[step] and 1 or 2) then break end
        S_pm = S_pm + 1
        local obj = createObject('ProceduralMesh')
        obj:registerObject('')
        local q = quad('e2rf_road', 0)
        local ok = pcall(function() obj:createMesh({{q}}) end)
        obj:setPosition(vec3(base.x + 32000 + (S_pm % 50) * 10, base.y + math.floor(S_pm / 50) * 10, base.z))
        if PM[step] then obj:setHidden(true) end
        extras[#extras + 1] = obj
        out.pmOk = ok
      end
      if S_pm < 400 * (PM[step] and 1 or 2) then return nil end
    elseif step == 'later' then
      if not S_later then S_later = 0 end
      S_later = S_later + 1
      if S_later < 3600 then return nil end
    elseif step == 'copies' then
      copyFile = copyFile or makeFile({'e2rf_road'})
      -- 100 a frame, 30 km off (the load paid once, by the first)
      for _ = 1, 100 do
        if made >= COPIES then break end
        made = made + 1
        tsstatic(copyFile, base.x + 30000 + (made % 50) * 10, base.y + math.floor(made / 50) * 10, base.z, extras)
      end
      if made < COPIES then return nil end
    elseif step == 'distinct' then
      for _ = 1, 8 do
        if made >= COPIES + DISTINCT then break end
        made = made + 1
        tsstatic(makeFile({'e2rf_road'}), base.x + 31000 + (made % 50) * 10, base.y + math.floor(made / 50) * 10, base.z, extras)
      end
      if made < COPIES + DISTINCT then return nil end
    elseif step == 'cleared' then
      for _, o in ipairs(extras) do pcall(function() o:delete() end) end
      extras = {}
    end
    local statics, files = liveStatics()
    cur = {step = step, statics = statics, files = files, target = made, rows = {}, S = {}, ms = {}}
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
