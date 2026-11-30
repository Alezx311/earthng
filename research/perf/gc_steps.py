"""The worker's collector steps through a tile build, as tileworker.lua runs them (outside the game).

  python research/perf/gc_steps.py --pack <country.zip> --lat 50.4504 --lon 30.5245 [--tiles 3]
      [--slice 4] [--rise 48] [--no-pack-steps] [--spare 64]

tileworker.lua keeps the VM's own collector stopped and steps it (collectgarbage('step', 0)) after
each slice of the build once the heap has grown `rise` MB over the floor, for as long as the slice
took, and to the end of a cycle after every tile. In the game single steps of 20-46 ms freeing
nothing came in pack-scene (out/perf p24-p26 gcWorstList), a frame waiting for them. LuaJIT's
mark is incremental but some of its work is not: one object's traversal (a table of any size) is
one step, and the atomic phase at the end of the mark retraverses the coroutines' stacks and the
tables written since they were marked, and marks in one go all that was made during the cycle and
is still live. This prints every step over --long ms with the stage it came in, the heap and what
the next steps freed (a long step followed by freeing ones ended the mark: the atomic phase).
"""
import argparse
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime, LUA  # noqa: E402

SETUP = '''
local native, generator, shapes, cdae, i0d, j0d, sliceMs, riseMB, packSteps, longMs, quietOn, panicMB = ...
local clock = clock or os.clock   -- (bench_native: time.perf_counter; os.clock counts whole ms on Windows)
local function upvalue(f, name)
  for k = 1, 200 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end
end
local active = upvalue(native.update, 'active')
local d = active.region.data
local loadCell = upvalue(upvalue(native.update, 'buildTile'), 'loadCell')
local function cellOf(i, j, keep)
  local co = coroutine.create(function() return loadCell(string.format('%d_%d', i, j), i, j, keep, {}) end)
  while true do
    local ok, cell = coroutine.resume(co)
    if not ok then error(cell) end
    if coroutine.status(co) == 'dead' then return cell end
  end
end
local i0, j0 = math.floor(active.landing.x / 500) + i0d, math.floor(active.landing.y / 500) + j0d
local s = d.cellSize
local rect = {i0 * 500, j0 * 500, (i0 + 1) * 500, (j0 + 1) * 500}
local cells = {}
for ci = math.floor(rect[1] / s), math.ceil(rect[3] / s) - 1 do
  for cj = math.floor(rect[2] / s), math.ceil(rect[4] / s) - 1 do cells[#cells + 1] = cellOf(ci, cj, rect) end
end
-- the worker's state (tileworker.lua GC, gcPace, gcStep)
G = G or {floor = nil, running = false, steps = {}, cycles = 0, held = nil}
local GC = G
if not GC.held then
  GC.held = require('ffi').new('uint8_t[?]', 160 * 1024 * 1024)
  collectgarbage('collect')
  GC.floor = collectgarbage('count')
end
collectgarbage('stop')
local where = 'cells'
local function stepRun(ms)
  local t = clock()
  repeat
    local kb = collectgarbage('count')
    local s0 = clock()
    local ended = collectgarbage('step', 0)
    local s1 = clock()
    local list = GC.steps
    list[#list + 1] = {(s1 - s0) * 1000, where, kb / 1024, (kb - collectgarbage('count')) / 1024, ended}
    if ended then
      GC.running, GC.cycles = false, GC.cycles + 1
      GC.floor = collectgarbage('count')
      collectgarbage('stop')
      return true
    end
  until (clock() - t) * 1000 >= ms
  collectgarbage('stop')
  return false
end
local quiet = false
local function pace(ms)
  if not packSteps and where:sub(1, 5) == 'pack-' then return end
  if quietOn and quiet and collectgarbage('count') < GC.floor + panicMB * 1024 then return end
  if GC.running or collectgarbage('count') > GC.floor + riseMB * 1024 then
    GC.running = true
    stepRun(ms)
  end
end
local deadline = 0
local function pause() if clock() >= deadline then coroutine.yield() end end
-- the heap at each stage the build marks (MB), and the stage's own growth
G.stages = {}
local function markStage(stage)
  where = stage
  G.stages[#G.stages + 1] = {stage, collectgarbage('count') / 1024}
  -- (tileworker.lua GC.quiet: a window opens at strips and areas, the cycle in hand ended first)
  if quietOn and (stage == 'strips' or stage == 'areas') then
    if GC.running then
      where = 'gc-wait'
      while GC.running do coroutine.yield() end
      where = stage
    end
    quiet = true
  end
  if stage == 'trees' then quiet = false end
end
local function letGo(m) if type(m) == 'table' and m.items then for k = #m.items, 1, -1 do m.items[k] = nil end end end
local function pack(layer, m)
  if type(m) ~= 'table' then return end
  local was = where
  markStage('pack-' .. layer)
  shapes.pack(m, layer, function(class) return layer .. '_' .. class end, function() end, pause)
  markStage(was .. "'")
end
local options = {tileSize = 500, pause = pause, mark = markStage,
  seaLevel = d.seaLevel, geo = d.geo, nature = d.nature, look = d.look, latitude = d.geo and d.geo[4],
  farStep = 100, horizonStep = 100, propSpacing = 6, parkedCars = 8,
  materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'}
options.roadReady = function(road) pack('road', road); letGo(road); quiet = false end
options.sceneReady = function(scene) pack('scene', scene); letGo(scene); quiet = false end
local co = coroutine.create(function(input)
  local road, scene, far, nav, grass = generator.build(input, i0, j0, options)
  pack('far', far); pack('grass', grass)
  road, scene, far, nav, grass = nil, nil, nil, nil, nil
  if cdae.dropSpare and DROP_SPARE then cdae.dropSpare() end
  where = 'collect'
  GC.running = true
  while not stepRun(1) do coroutine.yield() end
end)
local first = cells
cells = nil
local slices, busy = 0, 0
while coroutine.status(co) ~= 'dead' do
  local t = clock()
  deadline = t + sliceMs / 1000
  local ok, err = coroutine.resume(co, first)
  first = nil
  if not ok then error(err) end
  busy = busy + (clock() - t) * 1000
  slices = slices + 1
  if coroutine.status(co) ~= 'dead' and where ~= 'collect' then pace(sliceMs) end
end
return slices, busy
'''

REPORT = '''
local longMs = ...
local list = G.steps
local out = {}
local st = G.stages or {}
local line = {}
for k, x in ipairs(st) do
  local nxt = st[k + 1]
  line[#line + 1] = string.format('%s %.0f%s', x[1], x[2], nxt and string.format('(%+.0f)', nxt[2] - x[2]) or '')
end
out[#out + 1] = '  heap by stage, MB: ' .. table.concat(line, ' ')
local n, total, worst = #list, 0, 0
local over = {0, 0, 0}
for k, s in ipairs(list) do
  total = total + s[1]
  if s[1] > worst then worst = s[1] end
  if s[1] > 5 then over[1] = over[1] + 1 end
  if s[1] > 10 then over[2] = over[2] + 1 end
  if s[1] > 20 then over[3] = over[3] + 1 end
  if s[1] >= longMs then
    -- what the next 20 steps freed: a sweep frees, a mark does not
    local freed = 0
    for q = k + 1, math.min(n, k + 20) do freed = freed + list[q][4] end
    out[#out + 1] = string.format('  step %6d %6.1f ms  %-16s heap %4.0f MB  freed %5.1f  next 20 freed %6.1f%s', k, s[1], s[2], s[3], s[4], freed, s[5] and ' END' or '')
  end
end
table.insert(out, 1, string.format('steps %d, %.0f ms in all, worst %.1f ms, over 5/10/20 ms: %d/%d/%d, cycles %d',
  n, total, worst, over[1], over[2], over[3], G.cycles))
G.steps = {}
return out
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=3)
    p.add_argument('--slice', type=float, default=4, help="the worker's slice, ms")
    p.add_argument('--rise', type=float, default=48, help='MB over the floor before a cycle starts (tileworker GC.rise)')
    p.add_argument('--no-pack-steps', action='store_true', help='no collector steps while a layer is packed')
    p.add_argument('--spare', type=int, help="cdae.lua SPARE (64 in the mod)")
    p.add_argument('--keep-spare', action='store_true', help="no cdae.dropSpare after a tile")
    p.add_argument('--long', type=float, default=3, help='list steps over this many ms')
    p.add_argument('--quiet', action='store_true', help='tileworker.lua GC.quiet: no cycle from strips to the road let go, areas to the scene')
    p.add_argument('--panic', type=float, default=192, help='MB over the floor that steps inside a quiet window all the same')
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    lua.execute("mods.ffi = package.loaded.ffi or mods.ffi; mods.bit = package.loaded.bit")
    for name in ('cdae', 'collision', 'tileshapes'):
        lua.globals().mods[name] = load((LUA / f'{name}.lua').read_text(encoding='utf8'), f'{name}.lua')
    cdae = lua.globals().mods['cdae']
    if a.spare is not None:
        cdae.SPARE = a.spare
    lua.globals().DROP_SPARE = not a.keep_spare
    shapes = lua.globals().mods['tileshapes']
    native, generator = mods['native'], mods['generator']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    offsets = [(0, 0), (1, 0), (0, 1), (1, 1), (-1, 0), (0, -1)]
    for k in range(a.tiles):
        di, dj = offsets[k % len(offsets)]
        t = time.perf_counter()
        slices, busy = lua.execute(SETUP, native, generator, shapes, cdae, di, dj, a.slice, a.rise,
                                   not a.no_pack_steps, a.long, a.quiet, a.panic)
        wall = (time.perf_counter() - t) * 1000
        print(f'tile {di},{dj}: {slices} slices, build {busy:.0f} ms, wall {wall:.0f} ms')
        for row in lua.execute(REPORT, a.long).values():
            print(row)


if __name__ == '__main__':
    main()
