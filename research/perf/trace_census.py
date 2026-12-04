"""Which functions spend a tile worker's traces (4.12): over real tiles with the game vehicle VM's JIT
limits and the game's modules, the traces compiled and aborted, by the function each starts in
(root or side), and with --reasons the aborts by function and reason code. The worker has room for
2000 traces and flushes them all past that; a city pass compiles 11-13 thousand.

  trace_census.py --pack <zip> --lat .. --lon .. [--tiles 9] [--gen <file>] [--top 60] [--reasons]

Tiles: a row east of the landing's, built twice (coal_probe.TILES; the second pass counted).
Reason codes are LuaJIT 2.1's lj_traceerr.h: 1 trace too short, 5 blacklisted, 7 NYI bytecode,
8 leaving loop in root trace, 9 inner loop in root trace, 30 too many spill slots, 34 register
coalescing too complex (more than 16 live numbers at an exit: research/perf/coal_probe.py finds
the parent). A function that starts hundreds of side traces is usually one inlined into many
traces with a branch on data or a nil-or-number read (ground()'s lower[k] or 0 until 4.12).
lupa's LuaJIT segfaults at exit; a run that prints nothing has crashed: repeat it."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
sys.path.insert(0, str(ROOT / 'research/perf'))
import bench_native  # noqa: E402
import coal_probe  # noqa: E402

PROBE = r'''
local reasons = ...
local util = package.loaded['jit.util'] or package.preload['jit.util']()
local P = {on = false, stops = {}, aborts = {}, flushes = 0}
local cur = {}
jit.attach(function(what, tr, func, pc, a)
  if what == 'start' then
    local f0 = type(func) == 'function' and util.funcinfo(func) or {}
    cur[tr] = tostring(f0.source or '?'):match('[^/\\]+$') .. ':' .. tostring(f0.linedefined)
      .. (a and a > 0 and ' side' or ' root')
  elseif what == 'stop' and P.on then
    local k = cur[tr] or '?'
    P.stops[k] = (P.stops[k] or 0) + 1
  elseif what == 'abort' and P.on then
    local k = cur[tr] or '?'
    if reasons then k = k .. ' #' .. tostring(a) end
    P.aborts[k] = (P.aborts[k] or 0) + 1
  elseif what == 'flush' and P.on then
    P.flushes = P.flushes + 1
  end
end, 'trace')
return P
'''
REPORT = r'''
local P, top, reasons = ...
jit.attach(function() end)
local seen, list, total, totalA = {}, {}, 0, 0
for k, n in pairs(P.stops) do seen[k] = true; total = total + n end
for k, n in pairs(P.aborts) do seen[k] = true; totalA = totalA + n end
for k in pairs(seen) do list[#list + 1] = k end
local by = reasons and P.aborts or P.stops
table.sort(list, function(x, y) return (by[x] or 0) > (by[y] or 0) end)
local out = {string.format('compiled %d aborted %d flushes %d   (compiled aborted start)', total, totalA, P.flushes)}
for k = 1, math.min(top, #list) do
  out[#out + 1] = string.format('%6d %6d %s', P.stops[list[k]] or 0, P.aborts[list[k]] or 0, list[k])
end
return table.concat(out, string.char(10))
'''


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=9)
    p.add_argument('--gen', type=Path, default=ROOT / 'mod/lua/ge/extensions/e2r/generator.lua')
    p.add_argument('--top', type=int, default=60)
    p.add_argument('--reasons', action='store_true', help='aborts by function and reason, sorted by aborts')
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack, game_structs=True, houses=True, terrain=True, game_modules=True)
    lua.execute('jit.flush()')
    lua.execute("jit.opt.start('minstitch=10000000', 'maxtrace=2000', 'maxmcode=4000', 'maxside=10', 'hotexit=200')")
    gen = lua.eval('function(source) return assert(load(source, "@generator.lua"))() end')(a.gen.read_text(encoding='utf8'))
    probe = lua.execute(PROBE, a.reasons)
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                    'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    lua.execute(coal_probe.TILES, native, gen, probe, int(land[0] // 500), int(land[1] // 500), a.tiles)
    print(lua.execute(REPORT, probe, a.top, a.reasons), flush=True)


if __name__ == '__main__':
    main()
