-- Does the game's LuaJIT compile making a struct (4.12)? The generator makes its mesh output as
-- the game's vec3 and two structs of its own (generator.lua POINT, CORNER, MESHUV): millions a
-- town tile. jit_ffi_forms.lua showed an index into an FFI array is never compiled (~42 ns) while a
-- struct's field is (2 ns); this asks the same of the constructors, against a table of the same
-- fields.
--   python earthng/probe.py --user <out>/user --timeout 180 -f earthng/probe/jit_ffi_ctor.lua
-- ns per element of a loop of N for each form, MB of heap a stored element, and the trace aborts.
local ffi = require('ffi')
local util = require('jit.util')
local out, aborts = {}, {}
local function onTrace(what, tr, func, pc, otr, oex)
  if what == 'abort' then
    local info = util.funcinfo(func, pc)
    local key = 'err ' .. tostring(otr) .. '/' .. tostring(oex) .. ' @' .. tostring(info.currentline or info.loc)
    aborts[key] = (aborts[key] or 0) + 1
  end
end
pcall(jit.attach, onTrace, 'trace')
local N = 1000000
local function ns(fn)
  collectgarbage('collect')
  local kb = collectgarbage('count')
  local c = os.clock()
  local keep = fn()
  local t = os.clock() - c
  local grown = collectgarbage('count') - kb
  keep = nil
  return {ns = math.floor(t * 1e9 / N * 100 + .5) / 100, bytes = math.floor(grown * 1024 / N + .5)}
end
local okV, VEC = pcall(ffi.typeof, 'struct __luaVec3_t')
out.hasVec3Type = okV
pcall(ffi.cdef, 'typedef struct { int32_t v, n, u; } e2r_probe_face_t; typedef struct { double u, v; } e2r_probe_uv_t;')
local FACE, UV = ffi.typeof('e2r_probe_face_t'), ffi.typeof('e2r_probe_uv_t')
-- 1. the vec3 type's constructor, the value used and dropped (the compiler may sink it)
if okV then
  out.vecTemp = ns(function() local s = 0; for i = 1, N do local p = VEC(i, i, i); s = s + p.x end; out.s1 = s end)
  -- 2. the same, each kept in a table (as the generator's vertex lists)
  out.vecKept = ns(function() local t = {}; for i = 1, N do t[i] = VEC(i, i + 1, i + 2) end; return t end)
end
-- 3. the global vec3()
if rawget(_G, 'vec3') then
  out.vec3Kept = ns(function() local t = {}; for i = 1, N do t[i] = vec3(i, i + 1, i + 2) end; return t end)
end
-- 4. the face struct and the uv struct, kept
out.faceKept = ns(function() local t = {}; for i = 1, N do t[i] = FACE(i, i, i) end; return t end)
out.uvKept = ns(function() local t = {}; for i = 1, N do t[i] = UV(i * .5, i * .25) end; return t end)
-- 5. a table of the same fields, kept (the tests' and lupa's form)
out.tableKept = ns(function() local t = {}; for i = 1, N do t[i] = {x = i, y = i + 1, z = i + 2} end; return t end)
-- 6. reading the fields back
local structs, tables = {}, {}
if okV then for i = 1, N do structs[i] = VEC(i, i, i) end end
for i = 1, N do tables[i] = {x = i, y = i, z = i} end
if okV then out.vecRead = ns(function() local s = 0; for i = 1, N do local p = structs[i]; s = s + p.x + p.y + p.z end; out.s6 = s end) end
out.tableRead = ns(function() local s = 0; for i = 1, N do local p = tables[i]; s = s + p.x + p.y + p.z end; out.s7 = s end)
-- 7. what the generator does most: a point offset from another (a struct from a struct's fields)
if okV then
  out.vecFromVec = ns(function() local t = {}; for i = 1, N do local p = structs[i]; t[i] = VEC(p.x + 1, p.y - 1, p.z) end; return t end)
end
out.tableFromTable = ns(function() local t = {}; for i = 1, N do local p = tables[i]; t[i] = {x = p.x + 1, y = p.y - 1, z = p.z} end; return t end)
structs, tables = nil, nil
pcall(jit.attach, onTrace)
out.aborts = {}
for k, n in pairs(aborts) do out.aborts[#out.aborts + 1] = n .. 'x ' .. k end
table.sort(out.aborts)
return out
