-- What 'dynamic' TSStatics cost while they stand, and what turning one static later costs
-- (world.lua LIMIT.dynamicShapes; probe-p51b: a new file's frame 28.2 -> 10.3 ms with it set)
-- (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 900 -f research/perf/p_tsdyn2.lua
-- Phases: CALM frames as they are (base); COUNT new 4-material files put in as dynamic TSStatics,
-- PER a frame; CALM frames with them standing (dyn); then each turned static (setField 'dynamic' 0,
-- postApply), PER a frame, each such frame timed (flip); CALM frames (static); all deleted.
-- Medians of the frame's ms, Render and RenderShadows per phase (frames with a shape of the mod's
-- own left out).
local cdae = require('ge/extensions/e2r/cdae')
local W = extensions.e2r_world
local COUNT, PER, CALM = 120, 4, 150
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return tonumber(metrics[name]) or -1
end
local function quad(material, x, y)
  return {verts = {vec3(x, y, 0), vec3(x + 2, y, 0), vec3(x, y + 2, 0), vec3(x + 2, y + 2, 0)}, normals = {vec3(0, 0, 1)},
    uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
      {v = 1, n = 0, u = 1}, {v = 2, n = 0, u = 2}, {v = 3, n = 0, u = 3}}, material = material}
end
local DIR = '/temp/e2r_probe_tsdyn2'
pcall(function() FS:directoryCreate(DIR) end)
local stamp, serial = os.time() % 100000, 0
local MATS4 = {'e2rf_road', 'e2rf_footway', 'e2rf_curb', 'e2rf_verge'}
local function makeFile()
  local b = cdae.builder()
  for k, m in ipairs(MATS4) do b:add('quiet', quad(m, k * 3, 0), 0, 0, 0) end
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
local function modFrame()
  local ok, d = pcall(function() return W and W.dbg() end)
  local S = ok and d and d.S
  return S and S.bundle and S.bundle.frame or -1
end
local function median(list)
  local t = {}
  for _, v in ipairs(list) do t[#t + 1] = v end
  table.sort(t)
  return t[math.ceil(#t / 2)] and math.floor(t[math.ceil(#t / 2)] * 10) / 10 or -1
end
local out = {}
local phase, left, k, lastMod = 'base', CALM, 0, modFrame()
local sample = {ms = {}, R = {}, S = {}}
local function closeSample(name)
  out[name] = {ms = median(sample.ms), R = median(sample.R), S = median(sample.S), n = #sample.ms}
  sample = {ms = {}, R = {}, S = {}}
end
local flipField
return P.task(function(dt, frameMs)
  local mf = modFrame()
  local clean = mf == lastMod
  lastMod = mf
  if clean and (phase == 'base' or phase == 'dyn' or phase == 'static' or phase == 'flip') then
    sample.ms[#sample.ms + 1] = frameMs
    sample.R[#sample.R + 1] = metric('Render')
    sample.S[#sample.S + 1] = metric('RenderShadows')
  end
  if phase == 'base' then
    left = left - 1
    if left <= 0 then closeSample('base'); phase = 'make' end
    return nil
  end
  if phase == 'make' then
    for _ = 1, PER do
      if #made >= COUNT then break end
      local x = base.x + 15 + (#made % 12) * 14
      local y = base.y + 15 + math.floor(#made / 12) * 4
      local obj = createObject('TSStatic')
      obj:setField('shapeName', 0, makeFile())
      obj:setField('collisionType', 0, 'None')
      obj:setField('decalType', 0, 'None')
      obj:setField('dynamic', 0, '1')
      obj.canSave = false
      obj:setPosRot(x, y, base.z + 0.5, 0, 0, 0, 1)
      obj:registerObject('')
      made[#made + 1] = obj
    end
    if #made >= COUNT then phase, left = 'settle', 60 end
    return nil
  end
  if phase == 'settle' then
    left = left - 1
    if left <= 0 then phase, left, sample = 'dyn', CALM, {ms = {}, R = {}, S = {}} end
    return nil
  end
  if phase == 'dyn' then
    left = left - 1
    if left <= 0 then closeSample('dyn'); phase, k = 'flip', 0 end
    return nil
  end
  if phase == 'flip' then
    for _ = 1, PER do
      k = k + 1
      local obj = made[k]
      if obj then
        obj:setField('dynamic', 0, '0')
        pcall(function() obj:postApply() end)
        if not flipField then
          local okG, v = pcall(function() return obj:getField('dynamic', 0) end)
          flipField = okG and v or 'error'
          out.flipField = flipField
        end
      end
    end
    if k >= COUNT then closeSample('flip'); phase, left = 'settle2', 60 end
    return nil
  end
  if phase == 'settle2' then
    left = left - 1
    if left <= 0 then phase, left, sample = 'static', CALM, {ms = {}, R = {}, S = {}} end
    return nil
  end
  if phase == 'static' then
    left = left - 1
    if left <= 0 then
      closeSample('static')
      for _, o in ipairs(made) do pcall(function() o:delete() end) end
      out.count = #made
      return out
    end
    return nil
  end
end)
