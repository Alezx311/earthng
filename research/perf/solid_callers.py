"""Which generator functions draw a material's triangles in a near tile (outside the game).

  python research/perf/solid_callers.py --pack <country.zip> --lat 50.4504 --lon 30.5245 --kind yard [--radius 0]

Builds the tiles round the landing as earthng/alloc_profile.py does, with options.swap counting
every triangle of the kind by the functions under it (debug.getinfo, levels 4..8: the drawing
helper, the object, the feature). For the collision budget: out/perf p13-c's solid scene was 31 %
e2rf_yard, and the playground kit is only one of the features drawn in that atlas.
"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime  # noqa: E402

RUN = '''
local native, generator, radius, kinds = ...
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
local by, total = {}, 0
local getinfo = debug.getinfo
local function swap(kind)
  if kinds[kind] then
    local key = {}
    for level = 4, 9 do
      local info = getinfo(level, 'S')
      if not info then break end
      key[#key + 1] = info.linedefined
    end
    key = kind .. ' ' .. table.concat(key, '<')
    by[key] = (by[key] or 0) + 1
    total = total + 1
  end
  return kind
end
local i0, j0 = math.floor(active.landing.x / 500), math.floor(active.landing.y / 500)
local s = d.cellSize
local tiles = 0
for di = -radius, radius do
  for dj = -radius, radius do
    local i, j = i0 + di, j0 + dj
    local rect = {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}
    local cells = {}
    for ci = math.floor(rect[1] / s), math.ceil(rect[3] / s) - 1 do
      for cj = math.floor(rect[2] / s), math.ceil(rect[4] / s) - 1 do
        cells[#cells + 1] = cellOf(ci, cj, rect)
      end
    end
    generator.build(cells, i, j, {tileSize = 500, pause = function() end, seaLevel = d.seaLevel, geo = d.geo,
      nature = d.nature, look = d.look, latitude = d.geo and d.geo[4], farStep = 100, horizonStep = 100, swap = swap,
      propSpacing = PROP_SPACING, parkedCars = 8,
      materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'})
    tiles = tiles + 1
  end
end
local list = {}
for k, v in pairs(by) do list[#list + 1] = {k, v} end
table.sort(list, function(a, b) return a[2] > b[2] end)
local out = {}
for k = 1, math.min(40, #list) do out[k] = list[k] end
return out, total, tiles
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=int, default=0)
    p.add_argument('--kind', action='append', required=True, help='material kind without e2rf_ (repeatable)')
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    lua.execute('''io.open = function(p) local data = py_bytes(p); if not data then return nil end
      return {read = function() local d = data; data = nil; return d end, close = function() end} end''')
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    lua.globals().PROP_SPACING = 6
    kinds = lua.table_from({k: True for k in a.kind})
    rows, total, tiles = lua.execute(RUN, native, mods['generator'], a.radius, kinds)
    print(f'{int(tiles)} tiles: {int(total)} triangles of {", ".join(a.kind)} (stack: linedefined, innermost first)')
    for r in rows.values():
        print(f'{int(r[2]):8d}  {100 * r[2] / max(1, total):5.1f} %  {r[1]}')


if __name__ == '__main__':
    main()
