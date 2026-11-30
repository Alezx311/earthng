-- Is a new shape file's ~15 ms of RenderShadows the sun's cached shadows drawn again over what
-- casts them (then it shrinks as casters go), or a fixed cost? (test_world.py --manual --probe,
-- landed):  python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_shadow2.lua
-- out/perf probe-shadow (29.11): every e2rf_ material made shadowless left it at 16-18 ms, but
-- the Forest's trees and props and the stock shapes still cast. Phases, each: the steady
-- RenderShadows of 40 quiet frames, then ROUNDS new files (the frame's ms, S, Lua):
--   base      as the world is
--   noforest  every Forest hidden
--   nostatic  and every TSStatic but the probe's
--   nomesh    and every ProceduralMesh (nothing of the world is left but the car)
-- Everything hidden is shown again at the end.
local cdae = require('ge/extensions/e2r/cdae')
local ROUNDS = 4
local metrics = {}
local function metric(name)
  local dbg = Engine and Engine.Debug
  if not (dbg and dbg.getLastPerformanceMetrics) then return -1 end
  pcall(dbg.getLastPerformanceMetrics, metrics)
  return tonumber(metrics[name]) or -1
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
  local path = string.format('/temp/e2r_probe_shadow2/f%d_%d.cdae', os.time() % 100000, serial)
  writeFile(path, type(parts) == 'table' and table.concat(parts) or parts)
  return path
end
local spawned, mine = {}, {}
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
  mine[obj:getID()] = true
end
local hidden = {}
local function hideClass(class)
  local n = 0
  for _, name in ipairs(scenetree.findClassObjects(class) or {}) do
    local o = scenetree.findObject(name)
    if o and not mine[o:getID()] and not o:isHidden() then
      pcall(function() o:setHidden(true) end)
      hidden[#hidden + 1] = o
      n = n + 1
    end
  end
  return n
end
local phases = {
  {'base', function() return 0 end},
  {'noforest', function() return hideClass('Forest') end},
  {'nostatic', function() return hideClass('TSStatic') end},
  {'nomesh', function() return hideClass('ProceduralMesh') end},
}
pcall(function() FS:directoryCreate('/temp/e2r_probe_shadow2') end)
local out = {phases = {}}
local P_, step, wait, quiet, rec, ready, watchS = 1, 'setup', 30, {}, nil, nil, nil
return P.task(function(dt, frameMs)
  if watchS then
    rec.hits[#rec.hits + 1] = string.format('%.1f/S%.1f/L%.1f', frameMs, metric('RenderShadows'), metric('Lua'))
    watchS = nil
    wait = 25
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if P_ > #phases then
    for _, o in ipairs(hidden) do pcall(function() o:setHidden(false) end) end
    for _, o in ipairs(spawned) do pcall(function() o:delete() end) end
    return out
  end
  if step == 'setup' then
    local ok, n = pcall(phases[P_][2])
    rec = {phase = phases[P_][1], hid = ok and n or tostring(n), hits = {}}
    out.phases[#out.phases + 1] = rec
    step, wait, quiet = 'quiet', 90, {}
    return nil
  end
  if step == 'quiet' then
    quiet[#quiet + 1] = metric('RenderShadows')
    if #quiet >= 40 then
      table.sort(quiet)
      rec.quietS = string.format('p50 %.1f p90 %.1f', quiet[20], quiet[36])
      step = 'spawn'
    end
    wait = 1
    return nil
  end
  if not ready then ready, wait = makeFile(), 6; return nil end
  tsstatic(ready)
  ready, watchS = nil, true
  if #rec.hits + 1 >= ROUNDS then step, P_ = 'setup', P_ + 1 end
  return nil
end)
