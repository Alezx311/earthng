"""Which walls the generator gives a pack's blocks outside the game (bench_native's runtime).

    python research/pryluzhna/walls_offline.py out/pryluzhna/packs/earthng_spot-pryl-ai.zip [--no-palette]

Builds the tiles round the landing with the region's look (as native.lua hands it) and counts
the wall materials of the scene: a check that the pack's palette reaches the wall choice.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import bench_native  # noqa: E402

LUA = '''
local native, generator, i0, j0, drop = ...
local function upvalue(f, name)
  for k = 1, 200 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end
end
local active = upvalue(native.update, 'active')
local d = active.region.data
local loadCell = upvalue(upvalue(native.update, 'buildTile'), 'loadCell')
-- the planet's drawn art is there in the game (BLD.drawnArt finds its file); not in this runtime
local BLD
for _, f in ipairs({generator.build}) do
  for k = 1, 255 do local n, v = debug.getupvalue(f, k); if not n then break end; if n == 'BLD' then BLD = v end end
end
if BLD then BLD.artFound, BLD.regions = true, nil end
local look = {}
for k, v in pairs(d.look or {}) do look[k] = v end
if drop then look.palette = nil end
local out = {palette = type(look.palette) == 'table' and look.palette.share or 'none', walls = {}, bld = BLD ~= nil}
for di = -1, 1 do for dj = -1, 1 do
  local i, j = i0 + di, j0 + dj
  local ci, cj = math.floor(i * 500 / d.cellSize), math.floor(j * 500 / d.cellSize)
  local co = coroutine.create(function() return loadCell(string.format('%d_%d', i, j), ci, cj, {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}) end)
  local cell
  while true do
    local ok, c = coroutine.resume(co)
    if not ok then break end
    if coroutine.status(co) == 'dead' then cell = c; break end
  end
  if cell then
    local _, scene = generator.build({cell}, i, j, {tileSize = 500, seaLevel = d.seaLevel, look = look, pause = function() end})
    for _, it in ipairs(scene and scene.items or {}) do
      for _, mesh in ipairs(it.meshes or {}) do
        local m = tostring(mesh.material)
        if m:find('wall_', 1, true) then out.walls[m] = (out.walls[m] or 0) + 1 end
      end
    end
  end
end end
return out
'''


def main():
    pack = Path(sys.argv[1])
    lua, mods, _ = bench_native.runtime(pack)
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': 50.46036, 'lon': 30.34419}))
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    i0, j0 = int(land[0] // 500), int(land[1] // 500)
    out = lua.execute(LUA, native, mods['generator'], i0, j0, '--no-palette' in sys.argv)
    print('palette share:', out.palette, 'BLD found:', out.bld)
    walls = Counter({k.replace('e2rf_wall_', ''): v for k, v in dict(out.walls).items()})
    print(walls.most_common(30))


if __name__ == '__main__':
    main()
