"""What a near tile's shape files cost the game to load, by layer (outside the game).

  python research/perf/shape_census.py --pack <country.zip> --lat 50.4504 --lon 30.5245 [--radius 0] [--materials 8]

Builds the tiles round the landing as research/perf/solid_callers.py does and packs each layer
with tileshapes.lua as a worker would (the files written nowhere). out/perf probe-shape2: a new
file costs the game 2.8 ms + 1.25 ms for each of its materials + 0.13 ms per 1000 triangles in
one call, and its frame ~10-15 ms more (once a frame, probe-shape3). So what counts is how many
files a tile makes and how many (file, material) pairs: a material in three files is paid
three times. --materials sets tileshapes.MATERIALS (the cap of materials in a file).
"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime, LUA  # noqa: E402

RUN = '''
local native, generator, shapes, radius, tint, farOnly = ...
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
      for cj = math.floor(rect[2] / s), math.ceil(rect[4] / s) - 1 do
        cells[#cells + 1] = cellOf(ci, cj, rect)
      end
    end
    local road, scene, far, nav, grass = generator.build(cells, i, j, {tileSize = 500, pause = function() end,
      seaLevel = d.seaLevel, geo = d.geo, nature = d.nature, look = d.look, latitude = d.geo and d.geo[4],
      farStep = 100, horizonStep = 100, propSpacing = 6, parkedCars = 8,
      far = farOnly or nil, farDecor = farOnly or nil, adaptiveFar = farOnly or nil,
      materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'})
    local layers = farOnly and {{'far', far}} or {{'road', road}, {'scene', scene}, {'grass', grass}}
    for _, pair in ipairs(layers) do
      local layer, manifest = pair[1], pair[2]
      if type(manifest) == 'table' then
        local before = {}
        for k, it in ipairs(manifest.items or {}) do before[k] = it end
        -- (--merge-tints: a colour variant drawn as its texture set's one material, tinted per vertex)
        if tint then
          for _, it in ipairs(manifest.items or {}) do
            for _, mesh in ipairs(it.meshes or {}) do
              local base = mesh.material and tint[mesh.material]
              if base then mesh.material = base end
            end
          end
        end
        shapes.pack(manifest, layer, function(class) return layer .. '_' .. class end, function() end, function() end)
        for _, it in ipairs(manifest.items or {}) do
          if it.kind == 'shape' then
            rows[#rows + 1] = {i .. '_' .. j, layer, it.name or it.file, #(it.mats or {}), it.triangles or 0,
              table.concat(it.mats or {}, ',')}
          end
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
    p.add_argument('--materials', type=int)
    p.add_argument('--list', action='store_true', help='every file')
    p.add_argument('--far', action='store_true', help="the tiles as far tiles (native.lua: far, decor), the far layer's files")
    p.add_argument('--palette', type=Path, metavar='FAR_PALETTE_JSON',
                   help="far_palette.py's far_palette.json for the far layer (tileshapes.PALETTE); without it none")
    p.add_argument('--near-palette', type=Path, metavar='NEAR_PALETTE_JSON',
                   help="near_palette.py's near_palette.json for the road and scene layers (tileshapes.NEAR_PALETTE)")
    p.add_argument('--merge-tints', type=Path, metavar='MATERIALS_JSON',
                   help="the planet's materials.json: materials that differ only in colour counted as one")
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    # (the bench's require knows only its mods: the libraries cdae.lua needs, as they are)
    lua.execute("mods.ffi = package.loaded.ffi or mods.ffi; mods.bit = package.loaded.bit")
    for name in ('cdae', 'collision', 'tileshapes'):
        lua.globals().mods[name] = load((LUA / f'{name}.lua').read_text(encoding='utf8'), f'{name}.lua')
    shapes = lua.globals().mods['tileshapes']
    if a.materials:
        shapes.MATERIALS = a.materials
    # (the far palette: given, or none, not the bench's jsonReadFile of a planet path)
    if a.palette:
        import json
        pal = json.loads(a.palette.read_text(encoding='utf-8'))
        shapes.PALETTE = lua.table_from({k: lua.table_from([v[0], lua.table_from(v[1])]) for k, v in pal.items()})
    else:
        shapes.PALETTE = False
    if a.near_palette:
        import json
        pal = json.loads(a.near_palette.read_text(encoding='utf-8'))
        shapes.NEAR_PALETTE = lua.table_from({k: lua.table_from([v[0], lua.table_from(v[1])]) for k, v in pal.items()})
    else:
        shapes.NEAR_PALETTE = False
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    tint = None
    if a.merge_tints:
        import json
        mats = json.loads(a.merge_tints.read_text(encoding='utf-8'))
        colour = {'diffuseColor', 'baseColorFactor', 'name', 'mapTo', 'persistentId'}

        def key(d):
            out = {k: v for k, v in d.items() if k not in colour}
            out['Stages'] = [{k: v for k, v in st.items() if k not in colour} for st in d.get('Stages') or []]
            return json.dumps(out, sort_keys=True)
        groups = {}
        for name, d in mats.items():
            groups.setdefault(key(d), []).append(name)
        mapping = {}
        for names in groups.values():
            if len(names) > 1:
                base = sorted(names)[0]
                for n in names:
                    mapping[n] = base
        print(f'merge-tints: {len(mapping)} materials in {sum(1 for v in groups.values() if len(v) > 1)} sets')
        tint = lua.table_from(mapping)
    rows = [list(r.values()) for r in lua.execute(RUN, native, mods['generator'], shapes, a.radius, tint, a.far).values()]
    by = {}
    for tile, layer, name, mats, tris, names in rows:
        b = by.setdefault((tile, layer), {'files': 0, 'pairs': 0, 'tris': 0, 'mats': {}, 'ms': 0.0})
        b['files'] += 1
        b['pairs'] += int(mats)
        b['tris'] += int(tris)
        b['ms'] += 2.8 + 1.25 * int(mats) + 0.13 * int(tris) / 1000
        for m in (names or '').split(','):
            if m:
                b['mats'][m] = b['mats'].get(m, 0) + 1
        if a.list:
            print(f'{tile:12s} {layer:6s} {name:34s} {int(mats):2d} mats {int(tris):7d} tris  {names}')
    print(f'MATERIALS = {shapes.MATERIALS}')
    total = {'files': 0, 'pairs': 0, 'distinct': 0, 'ms': 0.0}
    for (tile, layer), b in sorted(by.items()):
        repeats = sorted(((n, m) for m, n in b['mats'].items() if n > 1), reverse=True)[:6]
        print(f'{tile:12s} {layer:6s} files {b["files"]:3d}  (file, material) pairs {b["pairs"]:4d}  distinct {len(b["mats"]):3d}'
              f'  tris {b["tris"]:8d}  calls {b["ms"]:6.0f} ms  repeated: {", ".join(f"{m}x{n}" for n, m in repeats)}')
        total['files'] += b['files']
        total['pairs'] += b['pairs']
        total['distinct'] += len(b['mats'])
        total['ms'] += b['ms']
    print(f'all: files {total["files"]}, pairs {total["pairs"]}, distinct per layer {total["distinct"]}, calls {total["ms"]:.0f} ms')


if __name__ == '__main__':
    main()
