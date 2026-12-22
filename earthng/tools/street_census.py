"""What lies on the streets of a place (scatter_art.py's sheets, covers and paving_art.py's pavings), outside the game.

  python earthng/tools/street_census.py --pack <mods>/earthng_ukraine.zip --lat 50.4625 --lon 30.5195 --map out/street/map.png

Builds the near tiles round a point with the real generator twice, with the street's small things
and without them, and prints: the cost of a tile both ways, the triangles of a tile both ways, and
per material of the layer its triangles and the ground it covers. --map draws the plan of a square
round the point: the paved ground in grey, the sheets' triangles over it, so a street that got
nothing is seen at once. The look itself (sizes, tones, heights) is the game's to show.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import bench_native
import fast_art
from props_map import py

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
# (the planet's own art is the distributable build; a checkout may have only the other)
ART = [ROOT / 'data' / name / fast_art.VERSION for name in ('art-distributable', 'art')]

BUILD = '''
local native, generator, i0, j0, radius, on, window = ...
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
local LAYER = {street_bits = true, street_covers = true}
local GROUND = {road = 1, road_major = 1, road_worn = 1, road_sett = 1, sidewalk = 2, sidewalk_tile = 2, sidewalk_asphalt = 2,
  footway = 2, footway_asphalt = 2, paved = 2, yard = 3, trodden = 3, yard_road = 1}
local out = {seconds = 0, tiles = 0, triangles = 0, kinds = {}, plan = {}, bits = {}}
local country = region.country and region.country.id
for di = -radius, radius do
  for dj = -radius, radius do
    local i, j = i0 + di, j0 + dj
    local rect = {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}
    local cell = cellOf(math.floor(i * 500 / d.cellSize), math.floor(j * 500 / d.cellSize), rect)
    if cell then
      local t = os.clock()
      local roads, scene = generator.build({cell}, i, j, {tileSize = 500, seaLevel = d.seaLevel, country = country,
        streetBits = on, streetPaving = on})
      out.seconds, out.tiles = out.seconds + os.clock() - t, out.tiles + 1
      -- (the roads and what lies on them are the first of the two, the houses and the land the second)
      local items = {}
      for _, part in ipairs({roads or {}, scene or {}}) do
        for _, it in ipairs(part.items or {}) do items[#items + 1] = it end
      end
      for _, it in ipairs(items) do
        for _, m in ipairs(it.meshes or {}) do
          local name = tostring(m.material or ''):sub(6)
          out.triangles = out.triangles + #m.faces / 3
          local layer, pave, ground = LAYER[name], name:sub(1, 5) == 'pave_', GROUND[name]
          if layer or pave or ground then
            local k = out.kinds[name] or {n = 0, area = 0}
            out.kinds[name] = k
            for f = 1, #m.faces - 2, 3 do
              local a, b, c = m.verts[m.faces[f].v + 1], m.verts[m.faces[f + 1].v + 1], m.verts[m.faces[f + 2].v + 1]
              k.n = k.n + 1
              k.area = k.area + math.abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) / 2
              if window then
                local ax, ay = a.x + it.pos[1], a.y + it.pos[2]
                if ax > window[1] - 4 and ax < window[3] + 4 and ay > window[2] - 4 and ay < window[4] + 4 then
                  local list = (layer and out.bits) or out.plan
                  list[#list + 1] = {ax, ay, b.x + it.pos[1], b.y + it.pos[2], c.x + it.pos[1], c.y + it.pos[2],
                    layer and (name == 'street_covers' and 9 or 8) or (pave and 4) or ground}
                end
              end
            end
          end
        end
      end
    end
  end
end
return out
'''

TONE = {1: (96, 98, 102), 2: (178, 176, 170), 3: (150, 130, 100), 4: (205, 190, 170), 8: (20, 110, 40), 9: (200, 30, 30)}


def draw(path, window, plan, bits, scale):
    """The plan of `window` (x0, y0, x1, y1 in m), `scale` px a metre, north up."""
    w, h = int((window[2] - window[0]) * scale), int((window[3] - window[1]) * scale)
    image = Image.new('RGB', (w, h), (232, 236, 226))
    pen = ImageDraw.Draw(image)
    for tri in list(plan) + list(bits):
        pen.polygon([((tri[k] - window[0]) * scale, h - (tri[k + 1] - window[1]) * scale) for k in (0, 2, 4)], fill=TONE[int(tri[6])])
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=int, default=0, help='tiles round the point (0: its own 500 m tile, 1: nine)')
    p.add_argument('--map', type=Path, help='draw the plan of a square round the point into this picture')
    p.add_argument('--parts', action='store_true', help='weigh each part of the layer alone')
    p.add_argument('--side', type=float, default=120, help="the plan's side, m")
    p.add_argument('--scale', type=float, default=12, help="the plan's pixels a metre")
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack)
    g = lua.globals()
    for name in ('bits_lib', 'paving_lib'):
        g.module_ = lua.eval('function(s, n) return assert(loadstring(s, n))() end')((LUA / f'{name}.lua').read_text(encoding='utf8'), name)
        lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = module_")
    lua.execute("local real = require; require = function(name) return package.loaded[name] or real(name) end")
    # the planet's art counts as there when this checkout has built it
    exists = g.py_exists
    g.py_exists = lambda path: (any((art / path.split('/fast-art/' + fast_art.VERSION + '/', 1)[1]).exists() for art in ART)
                                if '/fast-art/' in path else exists(path))
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        raise SystemExit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                    'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    i0, j0 = int(land[0] // 500), int(land[1] // 500)
    window = [land[0] - a.side / 2, land[1] - a.side / 2, land[0] + a.side / 2, land[1] + a.side / 2] if a.map else None
    runs = {}
    for title, on in (('without', False), ('with', True), ('without', False), ('with', True)):
        run = py(lua.execute(BUILD, native, mods['generator'], i0, j0, a.radius, on, lua.table_from(window) if window else None))
        if title not in runs or run['seconds'] < runs[title]['seconds']:
            runs[title] = run
    for title, run in runs.items():
        n = max(1, run['tiles'])
        print(f"{title:8} {run['tiles']} tiles, {run['seconds'] / n * 1000:.0f} ms a tile, {run['triangles'] / n:.0f} triangles a tile")
        for kind, k in sorted((run.get('kinds') or {}).items()):
            if kind in ('street_bits', 'street_covers') or kind.startswith('pave_'):
                print(f"   {kind:14} {int(k['n']):6} triangles over {k['area']:8.0f} m2")
    with_, without = runs['with'], runs['without']
    if a.parts:
        # each part alone: its share kept, the others' set to nothing
        shares = mods['generator'].streetBits
        keep = {name: shares[name] for name in ('kerb', 'walk', 'yard', 'path', 'wall', 'area', 'hatch')}
        roads = dict(shares.road.items())
        for part in list(keep) + ['road']:
            for name in keep:
                shares[name] = keep[name] if name == part else 0
            for name in roads:
                shares.road[name] = roads[name] if part == 'road' else 0
            best = None
            for _ in range(2):
                run = py(lua.execute(BUILD, native, mods['generator'], i0, j0, a.radius, True, None))
                best = run if best is None or run['seconds'] < best['seconds'] else best
            k = (best.get('kinds') or {}).get('street_bits', {'n': 0, 'area': 0})
            print(f"   {part:6} alone: {int(k['n']):6} triangles over {k['area']:7.0f} m2, "
                  f"+{(best['seconds'] - without['seconds']) / max(1, best['tiles']) * 1000:5.0f} ms a tile")
        for name in keep:
            shares[name] = keep[name]
        for name in roads:
            shares.road[name] = roads[name]
    paved = sum(k['area'] for kind, k in (with_.get('kinds') or {}).items() if kind not in ('street_bits', 'street_covers'))
    bits = (with_.get('kinds') or {}).get('street_bits', {}).get('area', 0)
    print(f"sheets over {bits:.0f} m2 of {paved:.0f} m2 of streets, pavements, paths and yards "
          f"({100 * bits / max(1, paved):.0f} %); +{with_['seconds'] / max(1e-9, without['seconds']) * 100 - 100:.0f} % of a tile's time, "
          f"+{with_['triangles'] / max(1, without['triangles']) * 100 - 100:.1f} % triangles")
    if a.map:
        draw(a.map, window, with_.get('plan') or [], with_.get('bits') or [], a.scale)
        print('plan:', a.map)


if __name__ == '__main__':
    main()
