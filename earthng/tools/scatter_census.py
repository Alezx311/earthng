"""Scatter census: what the generator furnishes by rule (generator.lua YARD.scatter: pitches,
cemeteries, mown fields, hedges, piers) in the tiles of a pack, outside the game.

  python earthng/tools/scatter_census.py out/plan/polygon/earthng_polygon.zip
  python earthng/tools/scatter_census.py PACK --tile 5 0 --areas

Every tile of the pack (or --tile I J alone) is built near at --quality (50), its cells loaded
as native.lua loads them. The report is the count of things a rule placed in each tile and over
the pack; --areas also lists the tile's areas the rules look at (kind, the tags that matter, the
box), which is how a pitch missing from the pack shows before the game is started.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import road_quality as rq

ROOT = Path(__file__).resolve().parents[2]
QUALITY = rq.LUA / 'quality.lua'

BUILD = '''
local generator, cellformat, data, slots, i, j, size, cellSize, options, wantAreas = ...
local x0, y0 = i * size, j * size
local cells, seen = {}, {}
local function add(ci, cj)
  local range = slots(ci, cj)
  if range and not seen[ci .. '_' .. cj] then
    seen[ci .. '_' .. cj] = true
    cells[#cells + 1] = cellformat.cell(data(ci, cj), range[1], range[2], ci * cellSize, cj * cellSize,
      {ci * cellSize, cj * cellSize, (ci + 1) * cellSize, (cj + 1) * cellSize}, nil, {x0, y0, x0 + size, y0 + size})
  end
end
for ci = math.floor(x0 / cellSize), math.ceil((x0 + size) / cellSize) - 1 do
  for cj = math.floor(y0 / cellSize), math.ceil((y0 + size) / cellSize) - 1 do add(ci, cj) end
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
local out = {}
if wantAreas then
  for _, cell in ipairs(cells) do
    for _, area in ipairs(cell.areas or {}) do
      local t = area.tags or {}
      if t.leisure or t.landuse == 'cemetery' or t.amenity == 'grave_yard' or area.kind == 'farmland' then
        local bx0, by0, bx1, by1 = math.huge, math.huge, -math.huge, -math.huge
        for _, p in ipairs(area.rings[1]) do
          bx0, by0, bx1, by1 = math.min(bx0, p[1]), math.min(by0, p[2]), math.max(bx1, p[1]), math.max(by1, p[2])
        end
        out[#out + 1] = string.format('area %s kind=%s leisure=%s sport=%s landuse=%s box=%.0f,%.0f..%.0f,%.0f rings=%d',
          tostring(area.id), tostring(area.kind), tostring(t.leisure), tostring(t.sport), tostring(t.landuse),
          bx0 - x0, by0 - y0, bx1 - x0, by1 - y0, #area.rings)
      end
    end
    for _, line in ipairs(cell.lines or {}) do
      local t = line.tags or {}
      if line.kind == 'hedge' or line.kind == 'pier' or t.man_made == 'pier' then
        out[#out + 1] = string.format('line %s kind=%s man_made=%s points=%d', tostring(line.id), tostring(line.kind),
          tostring(t.man_made), #(line.points or {}))
      end
    end
  end
end
local _, scene = generator.build(cells, i, j, options)
for name, n in pairs(scene.scatter or {}) do out[#out + 1] = string.format('done %s %d', name, n) end
return table.concat(out, '\\n')
'''


def census(pack, generator, quality, only=None, areas=False):
    lua, mods, _, data, slots = rq.lua_runtime(pack, generator)
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    preset = load(QUALITY.read_text(encoding='utf8'), 'quality.lua').preset(quality)
    options = lua.table_from({'tileSize': pack.size, 'seaLevel': pack.region.get('seaLevel', 20),
                              'latitude': pack.region['geo'][3], 'pause': lua.eval('function() end')})
    for key in ('maxTrees', 'maxFarTrees', 'maxGrass', 'maxRocks', 'forestSpacing', 'groundSpacing', 'groundTrees',
                'propSpacing', 'detail'):
        options[key] = preset[key]
    build = lua.eval('function(src) return assert(load(src, "@scatter_census")) end')(BUILD)
    size, cell = int(pack.size), int(pack.cell)
    cells = pack.cells()
    tiles = {}
    spans = ([only] if only else
             [(i, j) for i in range(min(c[0] for c in cells) * cell // size, (max(c[0] for c in cells) + 1) * cell // size)
              for j in range(min(c[1] for c in cells) * cell // size, (max(c[1] for c in cells) + 1) * cell // size)])
    for i, j in spans:
        text = build(mods['generator'], mods['cellformat'], data, slots, i, j, size, cell, options, areas)
        if text:
            tiles[f'{i}_{j}'] = text.split('\n')
    return tiles


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('pack')
    parser.add_argument('--generator', default=str(rq.LUA / 'generator.lua'))
    parser.add_argument('--quality', type=int, default=50)
    parser.add_argument('--tile', type=int, nargs=2, metavar=('I', 'J'))
    parser.add_argument('--areas', action='store_true')
    args = parser.parse_args()
    pack = rq.Pack(Path(args.pack))
    tiles = census(pack, Path(args.generator), args.quality, tuple(args.tile) if args.tile else None, args.areas)
    total = Counter()
    for key in sorted(tiles):
        done = [line for line in tiles[key] if line.startswith('done ')]
        rest = [line for line in tiles[key] if not line.startswith('done ')]
        if done or rest:
            print(key, ', '.join(line[5:] for line in done) or '-')
            for line in rest:
                print('   ', line)
        for line in done:
            _, name, n = line.split(' ')
            total[name] += int(n)
    print('pack:', dict(total), 'in', len(tiles), 'tiles')


if __name__ == '__main__':
    main()
