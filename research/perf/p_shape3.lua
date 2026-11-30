-- Is a new shape's RenderShadows hit per file, per frame, or per first draw? (test_world.py --manual
-- --probe, landed):  python earthng/probe.py --user <out>/user --timeout 300 -f research/perf/p_shape3.lua
-- out/perf probe-shape2 (29.11): a new shape file costs 2.8 ms + 1.2 ms a material + 0.13 ms per
-- 1000 triangles in the call, and ~15 ms of RenderShadows in its frame whatever its size, materials
-- or place (under the ground or in view); another TSStatic of a loaded file costs neither.
--   one     one new file (2 triangles, one material)       two/four  that many new files, one frame
--   far     one new file 20 km away (outside every shadow cascade)
--   move    the far file of the step before moved next to the car (its first draw near)
--   proc    a new ProceduralMesh of 2 triangles             hide      a new file registered hidden
--   unhide  the hidden one shown                            del       one of the probe's objects deleted
-- Each step ROUNDS times: the call's ms, then the next three frames (ms, Render, Shadows, Lua).
local cdae = require('ge/extensions/e2r/cdae')
local ROUNDS = 3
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
local function makeFile()
  local b = cdae.builder()
  b:add('quiet', quad('e2rf_road'), 0, 0, 0)
  local parts = b:encodeParts(2)
  serial = serial + 1
  local path = string.format('/temp/e2r_probe_shape3/f%d_%d.cdae', os.time() % 100000, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local spawned = {}
local function near()
  local p = getPlayerVehicle(0):getPosition()
  return p.x + 30, p.y + 30, p.z - 50
end
local function tsstatic(path, x, y, z, hidden)
  local obj = createObject('TSStatic')
  obj:setField('shapeName', 0, path)
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.canSave = false
  obj:setPosRot(x, y, z, 0, 0, 0, 1)
  if hidden then obj:setHidden(true) end
  obj:registerObject('')
  spawned[#spawned + 1] = obj
  return obj
end
local last = {}
local act = {}
function act.one(files) tsstatic(files[1], near()) end
function act.two(files) for k = 1, 2 do local x, y, z = near(); tsstatic(files[k], x + k * 3, y, z) end end
function act.four(files) for k = 1, 4 do local x, y, z = near(); tsstatic(files[k], x + k * 3, y, z) end end
function act.far(files) local x, y, z = near(); last.far = tsstatic(files[1], x + 20000, y + 20000, z) end
function act.move() if last.far then local x, y, z = near(); last.far:setPosRot(x - 6, y, z, 0, 0, 0, 1) end end
function act.proc()
  local obj = createObject('ProceduralMesh')
  obj:registerObject('')
  obj.canSave = false
  local x, y, z = near()
  obj:createMesh({{{verts = {{x = 0, y = 0, z = 0}, {x = 3, y = 0, z = 0}, {x = 0, y = 3, z = 0}},
    normals = {{x = 0, y = 0, z = 1}}, uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}},
    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1}}, material = 'e2rf_road'}}})
  obj:setPosition(vec3(x, y - 6, z))
  spawned[#spawned + 1] = obj
end
function act.hide(files) last.hidden = tsstatic(files[1], near(), true) end
function act.unhide() if last.hidden then last.hidden:setHidden(false) end end
function act.del() local o = table.remove(spawned, 1); if o then o:delete() end end
local NEED = {one = 1, two = 2, four = 4, far = 1, hide = 1}
local order = {'one', 'two', 'four', 'far', 'move', 'proc', 'hide', 'unhide', 'del'}
local steps = {}
for r = 1, ROUNDS do for _, v in ipairs(order) do steps[#steps + 1] = v end end
pcall(function() FS:directoryCreate('/temp/e2r_probe_shape3') end)
local out, s, wait, watch, ready = {rows = {}}, 1, 30, nil, nil
return P.task(function(dt, frameMs)
  if watch then
    watch.next[#watch.next + 1] = string.format('%.1f(R%.1f S%.1f L%.1f)', frameMs, metric('Render'),
      metric('RenderShadows'), metric('Lua'))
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
  if NEED[kind] and not ready then
    -- the files are written a frame ahead: their making is not the spawn's cost
    local files = {}
    for k = 1, NEED[kind] do files[k] = makeFile() end
    ready, wait = files, 6
    return nil
  end
  local rec = {kind = kind, next = {}}
  local t = hptimer()
  local ok, err = pcall(act[kind], ready or {})
  rec.call = math.floor(t:stop() * 10) / 10
  rec.err = not ok and tostring(err) or nil
  out.rows[#out.rows + 1] = rec
  watch, ready, s, wait = rec, nil, s + 1, 20
  return nil
end)
