-- Is a new shape file's ~15 ms of RenderShadows a wait on the Windows timer (15.6 ms ticks by
-- default)? (test_world.py --manual --probe, landed):
--   python earthng/probe.py --user <out>/user --timeout 400 -f research/perf/p_timer.lua
-- out/perf probe-shadow2 (29.11): 14.6-17.9 ms with the whole world hidden, the same at Lowest
-- 800x600 and Ultra 1920x1080 (probe-gfx-*); in drives 6-14 ms. Here: the process's timer
-- resolution (ntdll NtQueryTimerResolution) and what Sleep(1) takes, ROUNDS new files, then
-- timeBeginPeriod(1) (winmm, through kernel32 GetProcAddress), the same again, timeEndPeriod.
local cdae = require('ge/extensions/e2r/cdae')
local ffi = require('ffi')
local ROUNDS = 5
local out = {rows = {}, notes = {}}
local function note(s) out.notes[#out.notes + 1] = s end
-- (each alone: one already declared by the game would fail the whole block)
for _, decl in ipairs({'void* GetModuleHandleA(const char* name);', 'void* LoadLibraryA(const char* name);',
    'void* GetProcAddress(void* module, const char* name);', 'void Sleep(unsigned long ms);'}) do
  local ok, err = pcall(ffi.cdef, decl)
  if not ok then note('cdef ' .. decl .. ': ' .. tostring(err)) end
end
local function proc(dll, name, ctype)
  local ok, f = pcall(function()
    local h = ffi.C.GetModuleHandleA(dll)
    if h == nil then h = ffi.C.LoadLibraryA(dll) end
    if h == nil then error('no module ' .. dll) end
    local p = ffi.C.GetProcAddress(h, name)
    if p == nil then error('no proc ' .. name) end
    return ffi.cast(ctype, p)
  end)
  if not ok then note(dll .. '!' .. name .. ': ' .. tostring(f)); return nil end
  return f
end
local query = proc('ntdll.dll', 'NtQueryTimerResolution', 'long (__stdcall *)(unsigned long*, unsigned long*, unsigned long*)')
local beginP = proc('winmm.dll', 'timeBeginPeriod', 'unsigned int (__stdcall *)(unsigned int)')
local endP = proc('winmm.dll', 'timeEndPeriod', 'unsigned int (__stdcall *)(unsigned int)')
local function resolution()
  if not query then return 'n/a' end
  local a, b, c = ffi.new('unsigned long[1]'), ffi.new('unsigned long[1]'), ffi.new('unsigned long[1]')
  local ok, err = pcall(query, a, b, c)
  if not ok then return tostring(err) end
  return string.format('coarsest %.2f finest %.2f current %.2f ms', tonumber(a[0]) / 1e4, tonumber(b[0]) / 1e4, tonumber(c[0]) / 1e4)
end
local function sleeps()
  local t, list = hptimer(), {}
  for k = 1, 5 do
    t:reset()
    local ok = pcall(function() ffi.C.Sleep(1) end)
    list[k] = ok and string.format('%.2f', t:stop()) or 'x'
  end
  return table.concat(list, ' ')
end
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
  local path = string.format('/temp/e2r_probe_timer/f%d_%d.cdae', os.time() % 100000, serial)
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
pcall(function() FS:directoryCreate('/temp/e2r_probe_timer') end)
local phases = {
  {'default', function() end},
  {'period1', function() if beginP then return beginP(1) end end},
}
local P_, step, wait, rec, ready, watchS, raised = 1, 'setup', 30, nil, nil, nil, false
return P.task(function(dt, frameMs)
  if watchS then
    rec.hits[#rec.hits + 1] = string.format('%.1f/S%.1f/L%.1f', frameMs, metric('RenderShadows'), metric('Lua'))
    watchS, wait = nil, 25
    return nil
  end
  wait = wait - 1
  if wait > 0 then return nil end
  if P_ > #phases then
    if raised and endP then pcall(endP, 1) end
    out.after = resolution()
    for _, o in ipairs(spawned) do pcall(function() o:delete() end) end
    return out
  end
  if step == 'setup' then
    local ok, r = pcall(phases[P_][2])
    if phases[P_][1] == 'period1' then raised = ok end
    rec = {phase = phases[P_][1], ret = tostring(r), timer = resolution(), sleep1 = sleeps(), hits = {}}
    out.rows[#out.rows + 1] = rec
    step, wait = 'spawn', 30
    return nil
  end
  if not ready then ready, wait = makeFile(), 6; return nil end
  tsstatic(ready)
  ready, watchS = nil, true
  if #rec.hits + 1 >= ROUNDS then step, P_ = 'setup', P_ + 1 end
  return nil
end)
