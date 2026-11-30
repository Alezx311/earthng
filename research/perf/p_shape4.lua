-- What the ~15 ms of RenderShadows in a new shape file's frame is tied to (test_world.py --manual
-- --probe, landed):  python earthng/probe.py --user <out>/user --timeout 400 -f research/perf/p_shape4.lua
-- out/perf probe-shape3 (29.11): it comes once a frame however many new files go in (one, two or
-- four: 14-18 ms), 20 km away as well; a ProceduralMesh and another TSStatic of a loaded file
-- do not bring it. Here:
--   one       a new file written six frames before (the drive's case)
--   write     a new file written, nothing spawned (the file system's notice of a new file?)
--   noshadow  a new file of a material that casts no shadow (e2rf_mark)
--   same      another TSStatic of a file loaded already
--   old       a new file written at the probe's start, ~20 s before
-- Each ROUNDS times: the call's ms, the next three frames; for 'one' every metric of its frame.
local cdae = require('ge/extensions/e2r/cdae')
local ROUNDS = 3
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return math.floor((tonumber(metrics[name]) or -1) * 10) / 10
end
local function allMetrics()
  local t = {}
  local dbg = Engine and Engine.Debug
  if dbg and dbg.getLastPerformanceMetrics then
    local m = {}
    pcall(dbg.getLastPerformanceMetrics, m)
    for k, v in pairs(m) do if tonumber(v) and tonumber(v) >= 0.5 then t[#t + 1] = string.format('%s=%.1f', k, v) end end
    table.sort(t)
  end
  return table.concat(t, ' ')
end
local function quad(material)
  return {verts = {vec3(0, 0, 0), vec3(1, 0, 0), vec3(0, 1, 0), vec3(1, 1, 0)}, normals = {vec3(0, 0, 1)},
    uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
      {v = 1, n = 0, u = 1}, {v = 2, n = 0, u = 2}, {v = 3, n = 0, u = 3}}, material = material}
end
local serial = 0
local function makeFile(material)
  local b = cdae.builder()
  b:add('quiet', quad(material or 'e2rf_road'), 0, 0, 0)
  local parts = b:encodeParts(2)
  serial = serial + 1
  local path = string.format('/temp/e2r_probe_shape4/f%d_%d.cdae', os.time() % 100000, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local spawned = {}
local function tsstatic(path)
  local p = getPlayerVehicle(0):getPosition()
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  obj:setPosRot(p.x + 30 + #spawned * 3, p.y + 30, p.z - 50, 0, 0, 0, 1)
  obj:registerObject('')
  spawned[#spawned + 1] = obj
  return obj
end
pcall(function() FS:directoryCreate('/temp/e2r_probe_shape4') end)
local pool, loaded = {}, nil
for k = 1, ROUNDS do pool[k] = makeFile() end
local order = {'one', 'write', 'noshadow', 'same'}
local steps = {}
for r = 1, ROUNDS do for _, v in ipairs(order) do steps[#steps + 1] = v end end
steps[#steps + 1] = 'sleep'
for r = 1, ROUNDS do steps[#steps + 1] = 'old' end
local out, s, wait, watch, ready, oldK = {rows = {}}, 1, 30, nil, nil, 0
return P.task(function(dt, frameMs)
  if watch then
    watch.next[#watch.next + 1] = string.format('%.1f(R%.1f S%.1f L%.1f)', frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'))
    if watch.kind == 'one' and #watch.next == 1 then watch.all = allMetrics() end
    if #watch.next >= 3 then watch = nil end
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if s > #steps then
    for _, o in ipairs(spawned) do pcall(function() o:delete() end) end
    return out
  end
  local kind = steps[s]
  if kind == 'sleep' then s, wait = s + 1, 900; return nil end
  if (kind == 'one' or kind == 'noshadow') and not ready then
    ready, wait = makeFile(kind == 'noshadow' and 'e2rf_mark' or nil), 6
    return nil
  end
  local rec = {kind = kind, next = {}}
  local t = hptimer()
  local ok, err = pcall(function()
    if kind == 'one' or kind == 'noshadow' then
      tsstatic(ready)
      loaded = ready
    elseif kind == 'write' then
      makeFile()
    elseif kind == 'same' then
      tsstatic(loaded)
    elseif kind == 'old' then
      oldK = oldK + 1
      tsstatic(pool[oldK])
    end
  end)
  rec.call = math.floor(t:stop() * 10) / 10
  rec.err = not ok and tostring(err) or nil
  out.rows[#out.rows + 1] = rec
  watch, ready, s, wait = rec, nil, s + 1, 20
  return nil
end)
