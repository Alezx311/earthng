"""How many of a place's houses the kit has a house for (housekit.lua), outside the game.

  python earthng/tools/kit_census.py --pack <mods>/earthng_ukraine.zip --lat 50.4310 --lon 30.3370

Builds the near tiles round a point with the real generator, with the kit's houses and without
them, and prints the houses of the kit by shape, the generator's own homes left, and what the
tiles weigh both ways in triangles and in seconds.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import bench_native
from props_map import py

BUILD = '''
local native, generator, i0, j0, radius, on = ...
local function upvalue(f, name)
  for k = 1, 200 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end
end
local region = upvalue(native.update, 'active').region
local d = region.data
local loadCell = upvalue(upvalue(native.update, 'buildTile'), 'loadCell')
local function cellOf(i, j, keep)
  local co = coroutine.create(function() return loadCell(string.format('%d_%d', i, j), i, j, keep) end)
  while true do
    local ok, cell = coroutine.resume(co)
    if not ok then return nil end
    if coroutine.status(co) == 'dead' then return cell end
  end
end
local out = {seconds = 0, tiles = 0, triangles = 0, buildings = 0, report = {}, items = 0, look = d.look and d.look.block, country = region.country and region.country.id,
  why = {}}
for di = -radius, radius do
  for dj = -radius, radius do
    local i, j = i0 + di, j0 + dj
    local cell = cellOf(math.floor(i * 500 / d.cellSize), math.floor(j * 500 / d.cellSize), {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500})
    if cell then
      collectgarbage('collect')
      local t = os.clock()
      local roads, scene = generator.build({cell}, i, j, {tileSize = 500, seaLevel = d.seaLevel, country = out.country, geo = d.geo, look = d.look,
        houseArt = true, ownArt = true, homes = true, homeDeco = true, detail = 75, houseKit = on, homeReport = out.report})
      out.seconds, out.tiles = out.seconds + os.clock() - t, out.tiles + 1
      for _, b in ipairs(cell.buildings or {}) do out.buildings = out.buildings + 1 end
      for _, it in ipairs(scene and scene.items or {}) do
        if tostring(it.name):find('_hk_', 1, true) then out.items = out.items + 1 end
        for _, m in ipairs(it.meshes or {}) do out.triangles = out.triangles + #m.faces / 3 end
      end
    end
  end
end
return out
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=int, default=0, help='tiles round the point (0: its own 500 m tile, 1: nine)')
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack, game_modules=True)
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        raise SystemExit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                    'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    i0, j0 = int(land[0] // 500), int(land[1] // 500)
    # (loaded again: the runtime's own was made before require knew the other modules)
    generator = lua.execute((bench_native.LUA / 'generator.lua').read_text(encoding='utf8'))
    runs = [py(lua.execute(BUILD, native, generator, i0, j0, a.radius, on)) for on in (False, True)]
    off, on = runs
    report = on['report'] if isinstance(on['report'], dict) else {}
    kit = Counter({k.rsplit('/', 1)[1][:-5]: v for k, v in (report.get('kit') or {}).items()})
    homes = [r['report'].get('houses', 0) if isinstance(r['report'], dict) else 0 for r in runs]
    print(f"{a.pack.name} {a.lat:.4f}, {a.lon:.4f}: {on['country']} ({on['look']}), {on['tiles']} tiles, {on['buildings']} buildings")
    print(f"  small houses {homes[0]}: the kit takes {sum(kit.values())}, the generator keeps {homes[1]}; copies {on['items']}")
    print(f"  drawn triangles {off['triangles']:.0f} -> {on['triangles']:.0f}, seconds a tile {off['seconds'] / off['tiles']:.2f} -> {on['seconds'] / on['tiles']:.2f}")
    print('  not by the kit: ' + ', '.join(f'{k} {v}' for k, v in Counter(report.get('kitNo') or {}).most_common()))
    if report.get('kitSizes'):
        print('  no house of ' + ' '.join(sorted(report['kitSizes'])))
    print('  ' + ', '.join(f'{k} {v}' for k, v in kit.most_common(12)))


if __name__ == '__main__':
    main()
