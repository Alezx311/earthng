"""Site census: what the place's description (site.lua) changes on a pack's real tiles, outside the game.

  python earthng/tools/site_census.py --pack PACK.zip --planet earthng_planet.zip --at LAT LON [--tiles 3]
      [--demfix PATCH.json ...] [--quality 100]

Builds the near tiles round a point twice, with the site rules and with options.site = false, through
LuaJIT with the game's jit.opt limits and the planet's climate grid, and reports per run the ground's
triangles by material, the plants by size class, and the build time. A patch (demfix.lua) is applied
to both runs when given. The numbers count the generator's output; they do not say how it looks.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import tempfile
import time
import zipfile
import sys

from lupa.luajit21 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import road_quality as rq

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua'
QUALITY = LUA / 'ge/extensions/e2r/quality.lua'

BUILD = '''
local generator, cellformat, data, slots, i, j, size, cellSize, options = ...
local x0, y0 = i * size, j * size
local cells, seen = {}, {}
local function add(ci, cj)
  local key = ci .. '_' .. cj
  local range = not seen[key] and slots(ci, cj)
  if range then
    seen[key] = true
    cells[#cells + 1] = cellformat.cell(data(ci, cj), range[1], range[2], ci * cellSize, cj * cellSize,
      {ci * cellSize, cj * cellSize, (ci + 1) * cellSize, (cj + 1) * cellSize}, nil, {x0, y0, x0 + size, y0 + size})
  end
end
-- the tile's own cells first (native.lua buildTile): an area is clipped to each cell it lies in,
-- 100 m past it, under the one id, and the generator keeps the first copy it reads (collect); a
-- neighbour's copy first cut a tile's heath at the neighbour's edge (16.12)
for ci = math.floor(x0 / cellSize), math.ceil((x0 + size) / cellSize) - 1 do
  for cj = math.floor(y0 / cellSize), math.ceil((y0 + size) / cellSize) - 1 do add(ci, cj) end
end
for ci = math.floor((x0 - 40) / cellSize), math.ceil((x0 + size + 40) / cellSize) - 1 do
  for cj = math.floor((y0 - 40) / cellSize), math.ceil((y0 + size + 40) / cellSize) - 1 do add(ci, cj) end
end
if #cells == 0 then return nil end
collectgarbage('collect'); collectgarbage('stop')
local t0 = os.clock()
local road, scene = generator.build(cells, i, j, options)
local ms = (os.clock() - t0) * 1000
collectgarbage('restart')
local ground, plants, heights = {}, {}, {}
for _, manifest in ipairs({road, scene}) do
  for _, item in ipairs(manifest.items or {}) do
    if item.kind == 'proc' then
      for _, mesh in ipairs(item.meshes or {}) do
        local m = mesh.material or (item.mats and item.mats[1]) or '?'
        ground[m] = (ground[m] or 0) + math.floor(#(mesh.faces or {}) / 3)
      end
    elseif item.kind == 'static' and item.name:find('_tree_', 1, true) then
      local s = item.scale or 1
      local class = item.small and 'shrub' or (s < .6 and 'low' or 'tree')
      plants[class] = (plants[class] or 0) + 1
      if class == 'tree' then heights[#heights + 1] = item.pos[3] end
    end
  end
end
return ground, plants, ms, heights
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--region', help='the region id (default: the one round --at)')
    p.add_argument('--planet', type=Path, required=True, help='a planet zip (its climate grid)')
    p.add_argument('--at', type=float, nargs=2, required=True, metavar=('LAT', 'LON'))
    p.add_argument('--tiles', type=int, default=3, help='a square of n x n tiles round the point')
    p.add_argument('--quality', type=int, default=100)
    p.add_argument('--demfix', type=Path, nargs='*', default=[])
    p.add_argument('--out', type=Path)
    a = p.parse_args()

    import pack_read
    reader = pack_read.PackReader(a.pack)
    region = reader.region_at(*a.at)
    pack = rq.Pack(a.pack, a.region or region.id)
    x, y = region.to_frame(*a.at)

    tmp = tempfile.TemporaryDirectory()
    climate = Path(tmp.name) / 'climate'
    climate.mkdir()
    with zipfile.ZipFile(a.planet) as z:
        for n in z.namelist():
            if n.startswith('earthng/planet/climate/') and n.endswith('.bin'):
                (climate / Path(n).name).write_bytes(z.read(n))

    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute("jit.opt.start('minstitch=10000000', 'maxtrace=10000', 'maxmcode=8192', 'maxside=25', 'hotexit=100')")
    lua.execute(f"package.path = '{LUA.as_posix()}/?.lua;' .. package.path")
    lua.globals().jsonReadFile = lambda path: None
    if a.demfix:
        def read_json(path):
            q = Path(path)
            return table(json.loads(q.read_text(encoding='utf8'))) if q.is_file() else None
        lua.globals().jsonReadFile = read_json
    biome = lua.eval('require')('ge/extensions/e2r/biome')
    biome.ROOT = climate.as_posix() + '/'
    biome.present = None
    # the generator of this checkout with package.path (site, flora, biome, demfix found as in the game)
    gen = lua.execute((LUA / 'ge/extensions/e2r/generator.lua').read_text(encoding='utf8'))
    cellformat = lua.eval('require')('ge/extensions/e2r/cellformat')
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    preset = load(QUALITY.read_text(encoding='utf8'), 'quality.lua').preset(a.quality)
    build = lua.eval('function(src) return assert(load(src, "@site_census")) end')(BUILD)

    def table(v):
        if isinstance(v, dict):
            return lua.table_from({k: table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return lua.table_from([table(x) for x in v])
        return v

    # data/slots of rq.lua_runtime belong to another runtime: rebuild them here
    def data_(ci, cj):
        hit = pack.range(ci, cj)
        return hit and bytes(hit[0])

    def slots_(ci, cj):
        hit = pack.range(ci, cj)
        return hit and lua.table_from([hit[1][0] + 1, hit[1][1]])

    size, cell = int(pack.size), int(pack.cell)
    i0, j0 = math.floor(x / size) - a.tiles // 2, math.floor(y / size) - a.tiles // 2
    geo = pack.region.get('geo')
    results = {}
    # a first pass warms the JIT (its tiles' times are dropped); then off, site, off, site
    order = [('warm', None), ('off', False), ('site', None), ('off', False), ('site', None)]
    for label, site in order:
        ground, plants, times, zs = Counter(), Counter(), [], []
        for i in range(i0, i0 + a.tiles):
            for j in range(j0, j0 + a.tiles):
                opts = {'tileSize': size, 'seaLevel': pack.region.get('seaLevel', 20), 'latitude': a.at[0],
                        'geo': geo, 'pause': lua.eval('function() end')}
                for key in ('maxTrees', 'maxFarTrees', 'maxGrass', 'maxRocks', 'forestSpacing', 'groundSpacing', 'groundTrees'):
                    opts[key] = preset[key]
                if site is False:
                    opts['site'] = False
                if a.demfix:
                    opts['demFix'] = [p.resolve().as_posix() for p in a.demfix]
                out = build(gen, cellformat, data_, slots_, i, j, size, cell, table(opts))
                if out is None:
                    continue
                g, pl, ms, hz = out
                zs.extend(hz.values())
                for k, v in g.items():
                    ground[k] += v
                for k, v in pl.items():
                    plants[k] += v
                times.append(ms)
        total = sum(ground.values()) or 1
        if label in results:
            results[label]['ms_median_2'] = round(statistics.median(times)) if times else None
            print(label, 'again', results[label]['ms_median_2'])
            continue
        results[label] = {'tiles': len(times), 'ms_median': round(statistics.median(times)) if times else None,
                          'ms_sum': round(sum(times)), 'plants': dict(plants),
                          # the trees' heights (m in the frame): where the description moved them
                          'tree_z': [round(statistics.quantiles(zs, n=10)[k]) for k in (0, 4, 8)] + [round(max(zs))] if len(zs) > 10 else None,
                          'ground_share': {k: round(v / total, 4) for k, v in ground.most_common(14)}}
        print(label, json.dumps(results[label], ensure_ascii=False))
    if a.out:
        a.out.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding='utf8')


if __name__ == '__main__':
    main()
