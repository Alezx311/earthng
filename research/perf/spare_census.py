"""What a worker VM keeps live after a tile, and what a full collection of it costs (outside the game).

  python research/perf/spare_census.py --pack <country.zip> --lat 50.4504 --lon 30.5245 [--tiles 3]

Builds and packs tiles one after another as tileworker.lua does (generator.build, tileshapes.pack with
the real cdae.lua), then: the heap after a full collection, the time of that collection, and the same
once cdae.lua's spare tables (M.SPARE cleared tables kept for the next file) are let go. In the game a
full collection of a worker VM held frames for 100-300 ms (out/perf p21: heaps 300-500 MB, the held
array 160 MB of it, little freed): the time is the marking of what stays live.
"""
import argparse
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime, LUA  # noqa: E402

RUN = '''
local native, generator, shapes, cdae, i0d, j0d = ...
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
  for cj = math.floor(rect[2] / s), math.ceil(rect[4] / s) - 1 do
    cells[#cells + 1] = cellOf(ci, cj, rect)
  end
end
local road, scene, far, nav, grass = generator.build(cells, i0, j0, {tileSize = 500, pause = function() end,
  seaLevel = d.seaLevel, geo = d.geo, nature = d.nature, look = d.look, latitude = d.geo and d.geo[4],
  farStep = 100, horizonStep = 100, propSpacing = 6, parkedCars = 8,
  materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'})
local bytes = 0
for _, pair in ipairs({{'road', road}, {'scene', scene}, {'grass', grass}}) do
  if type(pair[2]) == 'table' then
    local st = shapes.pack(pair[2], pair[1], function(class) return pair[1] .. '_' .. class end,
      function(_, b, size) bytes = bytes + (size or 0) end, function() end)
  end
end
return bytes, cdae.spareCount()
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=3)
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    lua.execute("mods.ffi = package.loaded.ffi or mods.ffi; mods.bit = package.loaded.bit")
    for name in ('cdae', 'collision', 'tileshapes'):
        lua.globals().mods[name] = load((LUA / f'{name}.lua').read_text(encoding='utf8'), f'{name}.lua')
    shapes, cdae = lua.globals().mods['tileshapes'], lua.globals().mods['cdae']
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    collect = lua.eval('function() local t = os.clock(); collectgarbage("collect"); return (os.clock() - t) * 1000, collectgarbage("count") / 1024 end')
    ms, mb = collect()
    print(f'after landing: heap {mb:.0f} MB, full collection {ms:.0f} ms')
    offsets = [(0, 0), (1, 0), (0, 1), (1, 1), (-1, 0), (0, -1)]
    for k in range(a.tiles):
        di, dj = offsets[k % len(offsets)]
        t = time.perf_counter()
        bytes_, spare = lua.execute(RUN, native, mods['generator'], shapes, cdae, di, dj)
        built = (time.perf_counter() - t) * 1000
        ms, mb = collect()
        ms2, mb2 = collect()
        print(f'tile {k} ({di},{dj}): built+packed {built:.0f} ms, {bytes_ / 1e6:.1f} MB of files, spare tables {spare};'
              f' heap after a full collection {mb:.0f} MB, the collection {ms:.0f} ms, again (marking only) {ms2:.0f} ms')
    # let the spare tables go
    lua.execute('''local cdae = ...
      for k = 1, 200 do local n, v = debug.getupvalue(cdae.take, k); if not n then break end
        if n == 'spare' or n == 'pop' then end end
      local function list(f, name) for k = 1, 50 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end end
      local spare = list(cdae.take, 'spare') or list(debug.getinfo(cdae.take).func, 'spare')
      if not spare then
        -- take() closes over pop and spare
        for k = 1, 10 do local n, v = debug.getupvalue(cdae.take, k); if n == 'spare' then spare = v end end
      end
      if spare then for k = #spare, 1, -1 do spare[k] = nil end end
      local spareHash = list(cdae.spareCount, 'spareHash')
      if spareHash then for k = #spareHash, 1, -1 do spareHash[k] = nil end end
    ''', cdae)
    ms, mb = collect()
    ms2, mb2 = collect()
    print(f'spare tables let go: spare {cdae.spareCount()}; heap after a full collection {mb2:.0f} MB, the collection {ms2:.0f} ms (first {ms:.0f})')


if __name__ == '__main__':
    main()
