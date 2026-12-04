"""A tile worker's stages offline (4.12): generator.build of tiles in lupa with the game vehicle VM's
JIT limits, the time and the allocation of each stage (options.mark, the stages tileworker.lua
counts), the trace aborts by stage, the traces compiled each pass, and optionally jit.profile's
samples.

  stage_bench.py --pack <zip> --lat .. --lon .. [--tiles 3] [--first 0] [--passes 2] [--gen <file>]
      [--jit opt,opt,..] [--profile F|Fv|Fsv|l] [--live-heap] [--flush-every N] [--top 12]

Tiles: a row east of the landing's tile, --first on. The numbers are the last pass's (the earlier
ones warm the traces); '(cells loaded)' is native.lua's loadCell of the tile's cells, outside the build. The collector is stopped through each build (a full collection between
them): lupa's LuaJIT crashed with it running. --profile: F by function, l by line, s by stage, v by
the VM's state (N compiled, I interpreted, J the JIT compiler, G the collector, C C code); lupa has
jit.profile in package.preload. The generator is built as in a tile worker: require finds the
game's modules (biome, flora, shore, kit, houses, terrain ...) and the mesh output is the FFI
structs (bench_native game_modules, game_structs); until 4.12 it ran without them, and its
stage times were another generator's. --live-heap:
the heap after a full collection after each tile, and before and after jit.flush() at the end (the
live traces hold what the tiles they were made in left). --flush-every N: jit.flush() after every
Nth tile. lupa's LuaJIT segfaults now and then: a run that prints nothing has crashed; repeat it.
Runs vary by 2-4 %: compare several."""
import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import bench_native  # noqa: E402

GAME_JIT = 'minstitch=10000000,maxtrace=2000,maxmcode=4000,maxside=10,hotexit=200'

RUN = r'''
local native, generator, i0, j0, tiles, passes, first, pmode, liveHeap, flushEvery, chunk = ...
local function upvalue(f, name)
  for k = 1, 200 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end
end
local active = upvalue(native.update, 'active')
local d = active.region.data
local loadCell = upvalue(upvalue(native.update, 'buildTile'), 'loadCell')
local function run(fn)
  local co = coroutine.create(fn)
  while true do
    local ok, a1, a2, a3, a4, a5 = coroutine.resume(co)
    if not ok then error(a1) end
    if coroutine.status(co) == 'dead' then return a1, a2, a3, a4, a5 end
  end
end
local clock = os.clock
local util = package.loaded['jit.util'] or package.preload['jit.util']()
local stage, counting, pass = 'setup', false, 0
local aborts, compiled, total = {}, {}, 0
-- (no trace hook with the profiler: its samples stopped coming with one)
local attach = pmode == '' and jit.attach or function() end
attach(function(what, tr, func, pc, code)
  if what == 'abort' and counting then
    local info = type(func) == 'function' and util.funcinfo(func, pc) or {}
    local key = stage .. ' ' .. tostring(info.loc or '?') .. '#' .. tostring(code)
    aborts[key] = (aborts[key] or 0) + 1
    total = total + 1
  elseif what == 'stop' then
    compiled[pass] = (compiled[pass] or 0) + 1
  end
end, 'trace')
local prof, samples, vm = nil, {}, {}
if pmode ~= '' then prof = package.loaded['jit.profile'] or package.preload['jit.profile']() end
local function onSample(thread, n, vmstate)
  local key = (pmode:find('s') and (stage .. ' ') or '') .. (pmode:find('v') and (vmstate .. ' ') or '')
    .. prof.dumpstack(thread, pmode:find('l') and 'pl' or 'pF', 1)
  samples[key] = (samples[key] or 0) + n
  vm[vmstate] = (vm[vmstate] or 0) + n
end
local out = {heaps = {}}
local s = d.cellSize
local stageMs, stageKb, buildMs, kb, built = {}, {}, 0, 0, 0
collectgarbage('stop')
for p = 1, passes do
  pass = p
  counting = p == passes
  if counting and prof then prof.start(pmode:find('l') and 'li1' or 'fi1', onSample) end
  for t = first, first + tiles - 1 do
    local i, j = i0 + t, j0
    local cells = {}
    local l0, lk0 = clock(), collectgarbage('count')
    for ci = math.floor((i * 500 - 40) / s), math.ceil(((i + 1) * 500 + 40) / s) - 1 do
      for cj = math.floor((j * 500 - 40) / s), math.ceil(((j + 1) * 500 + 40) / s) - 1 do
        local c = run(function() return loadCell(ci .. '_' .. cj, ci, cj, {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}) end)
        if c then cells[#cells + 1] = c end
      end
    end
    if counting then
      stageMs['(cells loaded)'] = (stageMs['(cells loaded)'] or 0) + (clock() - l0) * 1000
      stageKb['(cells loaded)'] = (stageKb['(cells loaded)'] or 0) + collectgarbage('count') - lk0
    end
    collectgarbage('collect'); collectgarbage('stop')
    if chunk then jit.on(chunk, true) end
    local k0 = collectgarbage('count')
    local c0 = clock()
    local last, lastKb = c0, k0
    stage = 'setup'
    local function mark(name)
      local now, nowKb = clock(), collectgarbage('count')
      if counting then
        stageMs[stage] = (stageMs[stage] or 0) + (now - last) * 1000
        stageKb[stage] = (stageKb[stage] or 0) + nowKb - lastKb
      end
      last, stage, lastKb = clock(), name, collectgarbage('count')
    end
    run(function() return generator.build(cells, i, j, {tileSize = 500, pause = function() end, mark = mark,
      seaLevel = d.seaLevel, look = d.look, groundBlock = true, houseArt = true, ownArt = true}) end)
    mark('end')
    if counting then
      buildMs = buildMs + (clock() - c0) * 1000
      kb = kb + collectgarbage('count') - k0
    end
    built = built + 1
    if flushEvery > 0 and built % flushEvery == 0 then jit.flush() end
    if liveHeap then
      collectgarbage('collect'); collectgarbage('collect')
      out.heaps[#out.heaps + 1] = string.format('%.1f', collectgarbage('count') / 1024)
      collectgarbage('stop')
    end
  end
end
if prof then prof.stop() end
attach(function() end)
collectgarbage('restart')
if liveHeap then
  local live = 0
  for n = 1, 65535 do if util.traceinfo(n) then live = live + 1 elseif n > 16384 then break end end
  collectgarbage('collect'); collectgarbage('collect')
  local before = collectgarbage('count')
  jit.flush()
  collectgarbage('collect'); collectgarbage('collect')
  out.flush = string.format('%d live traces; heap %.1f MB, after jit.flush() %.1f MB', live, before / 1024, collectgarbage('count') / 1024)
end
local function sorted(t, fmt, limit)
  local list = {}
  for k, v in pairs(t) do list[#list + 1] = {k, v} end
  table.sort(list, function(x, y) return x[2] > y[2] end)
  local lines = {}
  for k = 1, math.min(limit or #list, #list) do lines[k] = fmt(list[k][1], list[k][2]) end
  return lines
end
out.stages = sorted(stageMs, function(k, v) return string.format('%8.1f ms %7.1f MB %s', v, (stageKb[k] or 0) / 1024, k) end)
out.aborts = sorted(aborts, function(k, v) return string.format('%6d %s', v, k) end)
out.samples = sorted(samples, function(k, v) return string.format('%6d %s', v, k) end, 80)
local states, passes_ = {}, {}
for k, v in pairs(vm) do states[#states + 1] = k .. '=' .. v end
for p = 1, passes do passes_[p] = tostring(compiled[p] or 0) end
out.vm, out.compiled = table.concat(states, ' '), table.concat(passes_, ' ')
out.ms, out.kb, out.total = buildMs, kb, total
return out
'''


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=3)
    p.add_argument('--first', type=int, default=0)
    p.add_argument('--passes', type=int, default=2)
    p.add_argument('--gen', type=Path, default=ROOT / 'mod/lua/ge/extensions/e2r/generator.lua')
    p.add_argument('--jit', default=GAME_JIT, help='jit.opt.start options, comma separated (default: the game VM\'s)')
    p.add_argument('--profile', default='')
    p.add_argument('--live-heap', action='store_true')
    p.add_argument('--flush-every', type=int, default=0)
    p.add_argument('--top', type=int, default=12)
    p.add_argument('--reenable', action='store_true')
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack, game_structs=True, houses=True, terrain=True, game_modules=True)
    lua.execute('jit.flush()')
    lua.execute('jit.opt.start(' + ', '.join(repr(v) for v in a.jit.split(',')) + ')')
    native = mods['native']
    gen, chunk = lua.eval('function(source) local f = assert(load(source, "@generator.lua")); return f(), f end')(
        a.gen.read_text(encoding='utf8'))
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                    'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    i0, j0 = int(land[0] // 500), int(land[1] // 500)
    t = time.time()
    out = lua.execute(RUN, native, gen, i0, j0, a.tiles, a.passes, a.first, a.profile, a.live_heap, a.flush_every,
                      chunk if a.reenable else None)
    print(f'{a.tiles} tiles: build {out.ms:.0f} ms, allocated {out.kb / 1024:.0f} MB, aborts {out.total}, '
          f'traces compiled by pass {out.compiled}; wall {time.time() - t:.0f} s')
    for line in out.stages.values():
        print(line)
    for line in list(out.aborts.values())[:a.top]:
        print(line)
    if a.live_heap:
        print('live heap after each tile, MB:', ' '.join(out.heaps.values()))
        print(out.flush)
    if a.profile:
        print('vm states', out.vm)
        for line in out.samples.values():
            print(line)


if __name__ == '__main__':
    main()
