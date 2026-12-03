-- Which forms of FFI access the game's LuaJIT compiles (3.12: an index into a `float[?]` array was
-- 42 ns in GE, a Lua table's 0.9 ns; jit_probe.lua).
--   python earthng/probe.py --user <out>/user --timeout 120 -f earthng/probe/jit_ffi_forms.lua
-- ns per element of a 1M loop for each form, and the trace aborts (reason @ place) while they run.
local ffi = require('ffi')
local out = {}
local aborts = {}
-- (the game's jit.vmdef does not match its core: the reasons are their numbers, lj_traceerr.h)
local util = require('jit.util')
local function onTrace(what, tr, func, pc, otr, oex)
  if what == 'abort' then
    local reason = 'err ' .. tostring(otr) .. '/' .. tostring(oex)
    local info = util.funcinfo(func, pc)
    local key = tostring(reason) .. ' @' .. tostring(info.currentline or info.loc)
    aborts[key] = (aborts[key] or 0) + 1
  end
end
pcall(jit.attach, onTrace, 'trace')
local N = 1000000
local function ns(fn) local c = os.clock(); fn(); return math.floor((os.clock() - c) * 1e9 / N * 100 + .5) / 100 end
-- 1. a VLA, indexed
local vla = ffi.new('float[?]', N)
out.vla = ns(function() for i = 0, N - 1 do vla[i] = i end end)
-- 2. the same memory through a pointer
local ptr = ffi.cast('float*', vla)
out.ptr = ns(function() for i = 0, N - 1 do ptr[i] = i end end)
-- 3. a typeof constructor
local FA = ffi.typeof('float[?]')
local tvla = FA(N)
out.typeofVla = ns(function() for i = 0, N - 1 do tvla[i] = i end end)
-- 4. uint16 VLA read
local u16 = ffi.new('uint16_t[?]', N)
out.u16read = ns(function() local s = 0; for i = 0, N - 1 do s = s + u16[i] end; out.s16 = s end)
-- 5. uint8 pointer read
local u8p = ffi.cast('uint8_t*', u16)
out.u8ptrRead = ns(function() local s = 0; for i = 0, N - 1 do s = s + u8p[i] end; out.s8 = s end)
-- 6. a struct's field
ffi.cdef('typedef struct { float x, y, z; } e2r_probe_v3;')
local v = ffi.new('e2r_probe_v3')
out.struct = ns(function() for i = 0, N - 1 do v.x = v.x + 1 end end)
-- 7. an array of structs
local vs = ffi.new('e2r_probe_v3[?]', 1000)
out.structArray = ns(function() for i = 0, N - 1 do local e = vs[i % 1000]; e.x = i end end)
-- 8. a Lua table, for the scale
local t = {}
out.table = ns(function() for i = 1, N do t[i] = i end end)
-- 9. string.byte over a string
local s = string.rep('a', N)
local byte = string.byte
out.stringByte = ns(function() local z = 0; for i = 1, N do z = z + byte(s, i) end; out.sb = z end)
pcall(jit.attach, onTrace)
out.aborts = {}
for k, n in pairs(aborts) do out.aborts[#out.aborts + 1] = n .. 'x ' .. k end
table.sort(out.aborts)
-- what the ffi library is
out.ffiType = type(ffi)
local mt = getmetatable(ffi)
out.ffiMeta = mt and 'has metatable' or 'plain'
out.jitArch = jit.arch
out.os = jit.os
return out
