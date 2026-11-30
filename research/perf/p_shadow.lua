-- How big the shadow redraw of a new shape file is, and what it is made of (test_world.py --manual
-- --probe, landed):  python earthng/probe.py --user <out>/user --timeout 600 -f research/perf/p_shadow.lua
-- out/perf probe-shape3/-4 (29.11): any new shape file (an old one, one of a shadowless material,
-- 20 km away, four at once) costs one frame ~15 ms of RenderShadows; another TSStatic of a loaded
-- file, a ProceduralMesh or writing a file do not. The sun's cached shadows drawn again whole?
-- Phases, each: the steady RenderShadows of 40 quiet frames, then ROUNDS new files (the frame's S):
--   base     as the world is
--   near     the sun's shadowDistance 1400 -> 600
--   ground   back to 1400; the flat ground's materials (roads, pavements, land) cast no shadow
--   ours     every e2rf_ material casts no shadow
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
  local path = string.format('/temp/e2r_probe_shadow/f%d_%d.cdae', os.time() % 100000, serial)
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
end
local GROUND = {'^e2rf_road', '^e2rf_sidewalk', '^e2rf_footway', '^e2rf_paved$', '^e2rf_ground$', '^e2rf_grass_',
  '^e2rf_dry_grass$', '^e2rf_meadow$', '^e2rf_park$', '^e2rf_earth$', '^e2rf_bare_', '^e2rf_farmland', '^e2rf_verge$',
  '^e2rf_trodden$', '^e2rf_heath$', '^e2rf_scrub$', '^e2rf_steppe$', '^e2rf_sand$', '^e2rf_beach$', '^e2rf_mud$',
  '^e2rf_wetland$', '^e2rf_water$', '^e2rf_snow', '^e2rf_forest$', '^e2rf_orchard$', '^e2rf_vineyard$', '^e2rf_ballast$',
  '^e2rf_alpine$', '^e2rf_tundra$', '^e2rf_desert$', '^e2rf_dune$', '^e2rf_scree$', '^e2rf_glacier$'}
local function setShadows(match)
  local n = 0
  for _, name in ipairs(scenetree.findClassObjects('Material') or {}) do
    if name:find('^e2rf_') and match(name) then
      local m = scenetree.findObject(name)
      if m then
        pcall(function()
          m:setField('castShadows', 0, '0')
          m:flush()
          m:reload()
        end)
        n = n + 1
      end
    end
  end
  return n
end
local function isGround(name)
  for _, p in ipairs(GROUND) do if name:find(p) then return true end end
  return false
end
local sky = scenetree.findObject('sunsky')
local phases = {
  {'base', function() end},
  {'near', function() if sky then sky:setField('shadowDistance', 0, '600'); if sky.postApply then sky:postApply() end end end},
  {'ground', function()
    if sky then sky:setField('shadowDistance', 0, '1400'); if sky.postApply then sky:postApply() end end
    return setShadows(isGround)
  end},
  {'ours', function() return setShadows(function() return true end) end},
}
pcall(function() FS:directoryCreate('/temp/e2r_probe_shadow') end)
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
    for _, o in ipairs(spawned) do pcall(function() o:delete() end) end
    return out
  end
  if step == 'setup' then
    local ok, n = pcall(phases[P_][2])
    rec = {phase = phases[P_][1], changed = ok and n or tostring(n), hits = {}, quiet = {}}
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
  -- spawn: file a few frames ahead, then the spawn and its frame
  if not ready then ready, wait = makeFile(), 6; return nil end
  tsstatic(ready)
  ready, watchS = nil, true
  if #rec.hits + 1 >= ROUNDS then step, P_ = 'setup', P_ + 1 end
  return nil
end)
