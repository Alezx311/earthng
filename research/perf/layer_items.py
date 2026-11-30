"""A layer's items before packing: how many, their triangles and materials (outside the game).

  python research/perf/layer_items.py --pack <country.zip> --lat 50.4504 --lon 30.5245 [--radius 0] [--far]

out/perf probe-procview (29.11, p_procview.lua): a ProceduralMesh decoded from the worker's bytes
costs the game ~1 ms + ~2.6 us a triangle and no RenderShadows, whatever its materials; a new shape
file 2.8 ms + 1.25 ms a material + 0.13 ms a thousand triangles and ~15 ms of RenderShadows in its
frame. So a material with few triangles in a layer is cheaper drawn as meshes. This prints, per
layer, the material groups by their triangles (what tileshapes.lua would put in files) and the
items' sizes (what would go one ProceduralMesh each).
"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime  # noqa: E402

RUN = '''
local native, generator, radius, farOnly = ...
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
local rows = {}
local i0, j0 = math.floor(active.landing.x / 500), math.floor(active.landing.y / 500)
local s = d.cellSize
for di = -radius, radius do
  for dj = -radius, radius do
    local i, j = i0 + di, j0 + dj
    local rect = {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}
    local cells = {}
    for ci = math.floor(rect[1] / s), math.ceil(rect[3] / s) - 1 do
      for cj = math.floor(rect[2] / s), math.ceil(rect[4] / s) - 1 do cells[#cells + 1] = cellOf(ci, cj, rect) end
    end
    local road, scene, far, nav, grass = generator.build(cells, i, j, {tileSize = 500, pause = function() end,
      seaLevel = d.seaLevel, geo = d.geo, nature = d.nature, look = d.look, latitude = d.geo and d.geo[4],
      farStep = 100, horizonStep = 100, propSpacing = 6, parkedCars = 8,
      far = farOnly or nil, farDecor = farOnly or nil, adaptiveFar = farOnly or nil,
      materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'})
    local layers = farOnly and {{'far', far}} or {{'road', road}, {'scene', scene}, {'grass', grass}}
    for _, pair in ipairs(layers) do
      local layer, manifest = pair[1], pair[2]
      for _, it in ipairs(type(manifest) == 'table' and manifest.items or {}) do
        if it.kind == 'proc' and it.meshes then
          local tris, mats = 0, {}
          for _, mesh in ipairs(it.meshes) do
            local n = #mesh.faces / 3
            tris = tris + n
            mats[#mats + 1] = (mesh.material or '') .. '=' .. n
          end
          rows[#rows + 1] = {i .. '_' .. j, layer, it.name or '', tris, table.concat(mats, ','), it.proxy and 1 or 0,
            (it.cards and 'cards') or (it.decor and 'decor') or ''}
        end
      end
    end
  end
end
return rows
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=int, default=0)
    p.add_argument('--far', action='store_true', help="the tiles as far tiles (native.lua: far, decor)")
    p.add_argument('--cut', type=int, default=1000, help='a material with fewer triangles in a layer counts as meshes')
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    rows = [list(r.values()) for r in lua.execute(RUN, native, mods['generator'], a.radius, a.far).values()]
    by = {}
    for tile, layer, name, tris, mats, proxy, variant in rows:
        if int(proxy):
            continue
        b = by.setdefault((tile, layer), {'items': 0, 'tris': 0, 'mats': {}, 'sizes': []})
        b['items'] += 1
        b['tris'] += int(tris)
        b['sizes'].append(int(tris))
        for m in (mats or '').split(','):
            if m:
                name_, n = m.rsplit('=', 1)
                b['mats'][name_] = b['mats'].get(name_, 0) + int(float(n))
    for (tile, layer), b in sorted(by.items()):
        mats = sorted(b['mats'].items(), key=lambda x: -x[1])
        small = [(m, n) for m, n in mats if n < a.cut]
        big = [(m, n) for m, n in mats if n >= a.cut]
        sizes = sorted(b['sizes'])
        q = lambda f: sizes[min(len(sizes) - 1, int(len(sizes) * f))] if sizes else 0  # noqa: E731
        print(f'{tile:10s} {layer:6s} items {b["items"]:4d} tris {b["tris"]:7d}  item tris p50 {q(.5)} p90 {q(.9)} max {sizes[-1] if sizes else 0}'
              f'  materials {len(mats)}: under {a.cut} {len(small)} ({sum(n for _, n in small)} tris), over {len(big)} ({sum(n for _, n in big)} tris)')
        print('     over: ' + ', '.join(f'{m}={n}' for m, n in big[:10]))


if __name__ == '__main__':
    main()
