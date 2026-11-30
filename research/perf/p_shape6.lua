-- Can a new shape file be loaded in one frame and shown in another, so that its call (2.8 ms +
-- 1.25 ms a material) and the frame's RenderShadows hit (~10-15 ms, once a frame however many
-- new files) fall in different frames, and several shown in one frame pay the hit once?
-- (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_shape6.lua
-- out/perf probe-shape3 (29.11): a file 20 km away paid the hit in its spawn frame, a far file
-- moved next to the car (its first draw near) did not: the hit came with the load, not the draw.
-- Steps:
--   one     a new file, shown (the drive's case)
--   hidden  a new file registered and hidden in the same Lua call (never drawn shown)
--   show    the last hidden one shown
--   show2   the last two hidden ones shown in one frame
-- Each: the call's ms, then the next four frames (ms, Render, Shadows, Lua); a frame marked * had a
-- shape of the mod's own spawned in it (world.lua S.bundle), so its numbers are not the probe's.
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
local function quad(material)
  return {verts = {vec3(0, 0, 0), vec3(1, 0, 0), vec3(0, 1, 0), vec3(1, 1, 0)}, normals = {vec3(0, 0, 1)},
    uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
      {v = 1, n = 0, u = 1}, {v = 2, n = 0, u = 2}, {v = 3, n = 0, u = 3}}, material = material}
end
local serial = 0
local MATS = {'e2rf_road', 'e2rf_footway', 'e2rf_curb', 'e2rf_verge'}
local function makeFile()
  local b = cdae.builder()
  -- four materials, as a small file of a drive
  for k, m in ipairs(MATS) do b:add('quiet', quad(m), k * 2, 0, 0) end
  local parts = b:encodeParts(2)
  b:release()
  serial = serial + 1
  local path = string.format('/temp/e2r_probe_shape6/f%d_%d.cdae', os.time() % 100000, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local spawned, hidden = {}, {}
local function tsstatic(path, hide)
  local p = getPlayerVehicle(0):getPosition()
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  obj:setPosRot(p.x + 20 + (#spawned % 8) * 3, p.y + 20, p.z + 1, 0, 0, 0, 1)
  obj:registerObject('')
  if hide then obj:setHidden(true) end
  spawned[#spawned + 1] = obj
  return obj
end
local function modFrame()
  local ok, d = pcall(function() return W and W.dbg() end)
  local S = ok and d and d.S
  return S and S.bundle and S.bundle.frame or -1
end
pcall(function() FS:directoryCreate('/temp/e2r_probe_shape6') end)
local order = {'one', 'hidden', 'show', 'hidden', 'hidden', 'show2'}
local steps = {}
for _ = 1, ROUNDS do for _, v in ipairs(order) do steps[#steps + 1] = v end end

local out, s, wait, watch, ready, lastMod = {rows = {}}, 1, 30, nil, nil, modFrame()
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
  if s > #steps then
    for _, o in ipairs(spawned) do pcall(function() o:delete() end) end
    return out
  end
  local kind = steps[s]
  if (kind == 'one' or kind == 'hidden') and not ready then
    ready, wait = makeFile(), 6
    return nil
  end
  local rec = {kind = kind, next = {}}
  local t = hptimer()
  local ok, err = pcall(function()
    if kind == 'one' then
      tsstatic(ready)
    elseif kind == 'hidden' then
      hidden[#hidden + 1] = tsstatic(ready, true)
    elseif kind == 'show' then
      table.remove(hidden):setHidden(false)
    elseif kind == 'show2' then
      table.remove(hidden):setHidden(false)
      table.remove(hidden):setHidden(false)
    end
  end)
  rec.call = math.floor(t:stop() * 10) / 10
  rec.err = not ok and tostring(err) or nil
  out.rows[#out.rows + 1] = rec
  watch, ready, s, wait = rec, nil, s + 1, 24
  return nil
end)
