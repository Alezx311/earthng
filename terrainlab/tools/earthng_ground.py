"""EarthNG's own ground as a terrain sample, to measure beside the stock levels.

Lands outside the game (LuaJIT under lupa, a real country ZIP, the generator as it is in mod/),
builds the tiles round the landing and rasters what the car would see and stand on to 1 m:

    data/terrainlab/earthng/<name>.npz   heights (drawn ground and roads, the highest at each
                                         sample), collision (the ground proxy), layers
    data/terrainlab/earthng/<name>.json  the same meta as beamng_extractor.py writes

    .venv/Scripts/python.exe terrainlab/tools/earthng_ground.py field --pack <earthng_kyiv-oblast.zip> --lat 50.87 --lon 30.73 [--tiles 1]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bench_native  # noqa: E402
from lab import core  # noqa: E402

MODS = Path(os.environ.get('LOCALAPPDATA', '')) / 'BeamNG' / 'BeamNG.drive' / 'current' / 'mods'

# every triangle of a tile's road layer as flat numbers: x, y, z of three corners and a class
# (0 drawn ground, 1 drawn paving, 2 collision proxy of the ground)
READ = '''
local native, key = ...
local ok, m = pcall(native.manifest, key, 'road')
if not ok or not m or not m.items then return nil end
local out, n = {}, 0
for _, item in ipairs(m.items) do
  local px, py, pz = item.pos[1], item.pos[2], item.pos[3]
  if not item.decor then
    for _, mesh in ipairs(item.meshes or {}) do
      local name = tostring(mesh.material)
      local class
      if item.proxy then class = name:find('col_ground', 1, true) and 2 or nil
      elseif name:find('road', 1, true) or name:find('asphalt', 1, true) or name:find('paving', 1, true) then class = 1
      else class = 0 end
      if class then
        local verts, faces = mesh.verts, mesh.faces
        for f = 1, #faces, 3 do
          for c = 0, 2 do
            local v = verts[faces[f + c].v + 1]
            out[n + 1], out[n + 2], out[n + 3] = v.x + px, v.y + py, v.z + pz
            n = n + 3
          end
          n = n + 1
          out[n] = class
        end
      end
    end
  end
end
local roads = {}
for _, s in ipairs(m.navSegments or {}) do
  local nodes = {}
  for k = 8, #s - 2, 3 do nodes[#nodes + 1] = {s[k], s[k + 1], s[k + 2], (s[6] or 3) * 2} end
  roads[#roads + 1] = {nodes = nodes, drive = s[7]}
end
return out, n, roads, m.rect
'''


def to_py(v):
    if hasattr(v, 'items'):
        keys = list(v.keys())
        if keys and all(isinstance(k, int) for k in keys):
            return [to_py(v[k]) for k in sorted(keys)]
        return {k: to_py(x) for k, x in v.items()}
    return v


def raster(tris: np.ndarray, x0: float, y0: float, n: int, into: np.ndarray) -> None:
    """The highest triangle over each 1 m sample centre; tris [k, 9]."""
    for ax, ay, az, bx, by, bz, cx, cy, cz in tris:
        lo_x, hi_x = int(np.floor(min(ax, bx, cx) - x0)), int(np.ceil(max(ax, bx, cx) - x0))
        lo_y, hi_y = int(np.floor(min(ay, by, cy) - y0)), int(np.ceil(max(ay, by, cy) - y0))
        lo_x, lo_y, hi_x, hi_y = max(lo_x, 0), max(lo_y, 0), min(hi_x, n), min(hi_y, n)
        if lo_x >= hi_x or lo_y >= hi_y:
            continue
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-9:
            continue
        xs = np.arange(lo_x, hi_x) + x0 + .5
        ys = (np.arange(lo_y, hi_y) + y0 + .5)[:, None]
        u = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / det
        v = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / det
        w = 1 - u - v
        inside = (u >= -1e-6) & (v >= -1e-6) & (w >= -1e-6)
        z = u * az + v * bz + w * cz
        part = into[lo_y:hi_y, lo_x:hi_x]
        np.maximum(part, np.where(inside, z, -np.inf), out=part)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('name')
    p.add_argument('--pack', required=True, help='a pack ZIP, or its name in the live mods folder')
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=1, help='tiles each way round the landing tile')
    p.add_argument('--quality', type=int, default=50)
    p.add_argument('--lua-dir', type=Path, help='another copy of mod/lua/ge/extensions/e2r')
    p.add_argument('--option', action='append', default=[], help='name=value into the generator options (numbers, true, false)')
    a = p.parse_args(argv)
    pack = Path(a.pack) if Path(a.pack).exists() else MODS / a.pack
    if a.lua_dir:
        bench_native.LUA = a.lua_dir
    lua, mods, _ = bench_native.runtime(pack)
    native = mods['native']
    native.refresh()
    native.setTune(mods['quality'].preset(a.quality))
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    collect = lua.eval("function() collectgarbage('collect') end")
    read = lua.eval('function(...) ' + READ + ' end')
    size = None
    key0 = None
    frames = 0
    wanted, got = None, {}
    while frames < 60000:
        native.update(.026, 150)
        frames += 1
        if frames % 4 == 0:
            collect()
        state = native.status().job.state
        if state == 'error':
            sys.exit(str(native.status().job.message))
        if state != 'ready' or frames % 50:
            continue
        if wanted is None:
            size = native.status().stream.tile
            key0 = native.tileAt()
            key0 = key0[0] if isinstance(key0, tuple) else key0
            i0, j0 = (int(v) for v in key0.split('_'))
            wanted = [(i0 + di, j0 + dj) for dj in range(-a.tiles, a.tiles + 1) for di in range(-a.tiles, a.tiles + 1)]
        for i, j in wanted:
            if (i, j) not in got:
                result = read(native, f'{i}_{j}')
                if result and result[0] is not None:
                    flat, count, roads, _ = result
                    got[(i, j)] = (np.array([flat[k] for k in range(1, count + 1)], np.float64).reshape(-1, 10), to_py(roads))
        if len(got) == len(wanted):
            break
    if not got:
        sys.exit('no tile was built')
    i0, j0 = min(i for i, _ in wanted), min(j for _, j in wanted)
    n = int((2 * a.tiles + 1) * size)
    x0, y0 = i0 * size, j0 * size
    drawn = np.full((n, n), -np.inf, np.float32)
    proxy = np.full((n, n), -np.inf, np.float32)
    paved = np.full((n, n), -np.inf, np.float32)
    roads = []
    for tris, tile_roads in got.values():
        raster(tris[tris[:, 9] != 2][:, :9], x0, y0, n, drawn)
        raster(tris[tris[:, 9] == 1][:, :9], x0, y0, n, paved)
        raster(tris[tris[:, 9] == 2][:, :9], x0, y0, n, proxy)
        for road in tile_roads:
            if road['nodes']:
                roads.append({'class': 'DecalRoad', 'material': 'earthng', 'nodes': road['nodes'], 'drivability': 1 if road.get('drive') else 0})
    hole = ~np.isfinite(drawn)
    layers = np.where(hole, 255, np.where(np.isfinite(paved) & (paved >= drawn - .05), 1, 0)).astype(np.uint8)
    base = float(drawn[~hole].min()) if (~hole).any() else 0
    drawn[hole] = base
    proxy[~np.isfinite(proxy)] = base
    out = core.DATA / 'earthng'
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / f'{a.name}.npz', heights=drawn, collision=proxy, layers=layers)
    meta = {'level': a.name, 'size': n, 'square': 1.0, 'origin': [x0, y0, 0], 'pack': pack.name, 'lat': a.lat, 'lon': a.lon,
            'materials': [{'name': 'Grass', 'groundmodelName': 'GRASS'}, {'name': 'asphalt', 'groundmodelName': 'ASPHALT'}],
            'roads': roads, 'waters': [], 'tiles': len(got), 'wanted': len(wanted)}
    (out / f'{a.name}.json').write_text(json.dumps(meta), encoding='utf-8')
    print(f"{a.name}: {len(got)}/{len(wanted)} tiles, {n} m, {hole.mean():.1%} holes, relief {drawn[~hole].max() - base:.1f} m, {len(roads)} roads, {frames} frames")
    sys.stdout.flush()
    os._exit(0)


if __name__ == '__main__':
    main()
