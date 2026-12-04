"""What a tile's build allocates, by source line (4.12): generator.build of real tiles in lupa with
the JIT off and the collector stopped, a line hook adding the heap's growth since the line before
to that line (the hook's own allocations left out). The interpreter allocates what the JIT would
sink (a short-lived table in a compiled loop), so a line here can count more than it costs in the
game; the order of the big ones holds.

  alloc_lines.py --pack <zip> --lat .. --lon .. [--tiles 1] [--first 0] [--gen <file>]
      [--stage areas] [--top 40]

Tiles: a row east of the landing's, --first on. --stage: only lines run in that stage
(options.mark's names, as research/perf/stage_bench.py prints them). Slow: a city tile takes a
minute or two."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import bench_native  # noqa: E402

RUN = r'''
local native, gen, i0, j0, tiles, first, only = ...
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
local count, getinfo = collectgarbage, debug.getinfo
local lines, stages, stage = {}, {}, 'setup'
local last, lastKey = 0, nil
local function hook(_, line)
  local now = count('count')
  if lastKey then
    lines[lastKey] = (lines[lastKey] or 0) + (now - last)
  end
  if only == '' or stage == only then
    local info = getinfo(2, 'S')
    local src = info.short_src or '?'
    lastKey = (src:match('[^/\\]+$') or src) .. ':' .. line
  else
    lastKey = nil
  end
  last = count('count')
end
local s = d.cellSize
jit.off()
collectgarbage('collect')
collectgarbage('stop')
for t = first, first + tiles - 1 do
  local i, j = i0 + t, j0
  local cells = {}
  for ci = math.floor((i * 500 - 40) / s), math.ceil(((i + 1) * 500 + 40) / s) - 1 do
    for cj = math.floor((j * 500 - 40) / s), math.ceil(((j + 1) * 500 + 40) / s) - 1 do
      local c = run(function() return loadCell(ci .. '_' .. cj, ci, cj, {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}) end)
      if c then cells[#cells + 1] = c end
    end
  end
  collectgarbage('collect'); collectgarbage('stop')
  local k0 = count('count')
  local function mark(name)
    local now = count('count')
    stages[stage] = (stages[stage] or 0) + now - k0
    stage, k0 = name, count('count')
  end
  stage = 'setup'
  run(function()
    debug.sethook(hook, 'l')
    local r = gen.build(cells, i, j, {tileSize = 500, pause = function() end, mark = mark,
      seaLevel = d.seaLevel, look = d.look, groundBlock = true, houseArt = true, ownArt = true})
    debug.sethook()
    return r
  end)
  mark('end')
  lastKey = nil
end
collectgarbage('restart')
jit.on()
local function sorted(t, limit)
  local list = {}
  for k, v in pairs(t) do list[#list + 1] = {k, v} end
  table.sort(list, function(x, y) return x[2] > y[2] end)
  local out = {}
  for k = 1, math.min(limit, #list) do out[k] = string.format('%9.1f MB %s', list[k][2] / 1024, list[k][1]) end
  return out
end
return {lines = sorted(lines, 400), stages = sorted(stages, 40)}
'''


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=1)
    p.add_argument('--first', type=int, default=0)
    p.add_argument('--gen', type=Path, default=ROOT / 'mod/lua/ge/extensions/e2r/generator.lua')
    p.add_argument('--stage', default='')
    p.add_argument('--top', type=int, default=40)
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack, game_structs=True, houses=True, terrain=True, game_modules=True)
    native = mods['native']
    gen = lua.eval('function(source) return assert(load(source, "@generator.lua"))() end')(a.gen.read_text(encoding='utf8'))
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                    'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    out = lua.execute(RUN, native, gen, int(land[0] // 500), int(land[1] // 500), a.tiles, a.first, a.stage)
    print('by stage (the hook\'s own allocations included):')
    for line in out.stages.values():
        print(line)
    print('by line' + (f' (stage {a.stage})' if a.stage else '') + ':')
    for line in list(out.lines.values())[:a.top]:
        print(line, flush=True)


if __name__ == '__main__':
    main()
