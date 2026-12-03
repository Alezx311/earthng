-- Is the game's GE Lua compiled? (3.12: the land block's gathering was 400-600 ms of Lua in the game
-- and 20 ms offline at the game's jit.opt limits, research note in AGENTS.md, grass reload.)
--   python earthng/probe.py --user <out>/user --timeout 120 -f earthng/probe/jit_probe.lua
-- Answers: jit.status, ms of plain loops over an FFI array and a Lua table, the gathering of the land
-- block as it stands (no pause), and the trace aborts and their reasons while it runs.
local ffi = require('ffi')
local out = {}
out.status = {jit.status()}
out.version = jit.version
local function ms(fn) local c = os.clock(); fn(); return math.floor((os.clock() - c) * 1e5 + .5) / 100 end
local N = 1000000
local a = ffi.new('float[?]', N)
out.ffiFill = ms(function() for i = 0, N - 1 do a[i] = i end end)
out.ffiRead = ms(function() local s = 0; for i = 0, N - 1 do s = s + a[i] end; out.sum = s end)
local t = {}
out.tableFill = ms(function() for i = 1, N do t[i] = i end end)
out.tableRead = ms(function() local s = 0; for i = 1, N do s = s + t[i] end end)
-- the same loop with a C call each 1000 (as a gathering's pause does)
local timer = hptimer()
out.ffiWithCalls = ms(function() for i = 0, N - 1 do a[i] = i; if i % 1000 == 0 then timer:stop() end end end)

local aborts, stops = {}, 0
local function onTrace(what, tr, func, pc, otr, oex)
  if what == 'abort' then
    -- (the game's jit.vmdef does not match its core and will not load: the reason's number,
    -- lj_traceerr.h, and its argument; 11 is a bad type, the index into an FFI array)
    local okDef, vmdef = pcall(require, 'jit.vmdef')
    local reason = okDef and type(otr) == 'number' and vmdef.traceerr[otr] or ('err ' .. tostring(otr) .. '/' .. tostring(oex))
    local info = require('jit.util').funcinfo(func, pc)
    local key = tostring(reason) .. ' @ ' .. tostring(info.loc)
    aborts[key] = (aborts[key] or 0) + 1
  elseif what == 'stop' then
    stops = stops + 1
  end
end
local okAttach = pcall(jit.attach, onTrace, 'trace')
out.attached = okAttach
local turf = package.loaded['ge/extensions/e2r/turf']
if turf and turf.GROUND and turf.gatherGround then
  local x0, y0 = turf.originFor(getPlayerVehicle(0):getPosition().x, getPlayerVehicle(0):getPosition().y)
  collectgarbage('stop')
  out.gather1 = ms(function() out.squares = select(5, turf.gatherGround(x0, y0)) end)
  out.gather2 = ms(function() turf.gatherGround(x0, y0) end)
  collectgarbage('restart')
else
  out.gather = 'no land block'
end
if okAttach then jit.attach(onTrace) end
out.traces = stops
local list = {}
for k, n in pairs(aborts) do list[#list + 1] = {k, n} end
table.sort(list, function(p, q) return p[2] > q[2] end)
out.aborts = {}
for i = 1, math.min(25, #list) do out.aborts[i] = list[i][2] .. 'x ' .. list[i][1] end
return out
