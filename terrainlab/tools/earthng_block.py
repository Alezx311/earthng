"""The ground block's squares as the generator gives them, outside the game: with and without the
fine relief (options.terrainDetail), as terrain samples at 2 m.

    .venv/Scripts/python.exe terrainlab/tools/earthng_block.py hoverla --pack earthng_ukraine.zip --lat 48.1603 --lon 24.5003

Lands twice under lupa with the block that is the land itself (turf.lua M.GROUND, faked here as
native.lua reads it): once plain, once with the detail and the block as the wheels' ground. Writes
data/terrainlab/earthng/<name>_plain and <name>_fine (heights of the squares, layers by their
flags) and prints what changed: the squares' heights, the bare slopes' flags, how far the
collision proxy lies under the squares.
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
from tools.earthng_ground import MODS, raster  # noqa: E402

# every square of the landing tile: x, y of its centre, z, flags; and the ground proxy's triangles
READ = '''
local native = ...
local key = native.tileAt()
local scene, road = native.manifest(key, 'scene'), native.manifest(key, 'road')
local squares, n = {}, 0
for _, item in ipairs(scene.items or {}) do
  local p = item.grassPatch
  if p then
    for k = 1, #p.samples, 4 do
      local value = p.samples[k]
      local slot = value % 16
      squares[n + 1], squares[n + 2] = p.x + (slot % 4) * 2 + 1, p.y + math.floor(slot / 4) * 2 + 1
      squares[n + 3], squares[n + 4] = p.samples[k + 1], value - slot
      n = n + 4
    end
  end
end
local tris, m = {}, 0
for _, item in ipairs(road.items or {}) do
  if item.proxy then
    for _, mesh in ipairs(item.meshes or {}) do
      if tostring(mesh.material):find('col_', 1, true) and not tostring(mesh.material):find('col_bldg', 1, true) then
        local verts, faces = mesh.verts, mesh.faces
        for f = 1, #faces do
          local v = verts[faces[f].v + 1]
          tris[m + 1], tris[m + 2], tris[m + 3] = v.x + item.pos[1], v.y + item.pos[2], v.z + item.pos[3]
          m = m + 3
        end
      end
    end
  end
end
local trees = 0
for _, item in ipairs(scene.items or {}) do if item.kind == 'static' and not item.grassPatch then trees = trees + 1 end end
return squares, n, tris, m, scene.rect or road.rect, trees
'''


def build(pack: Path, lat: float, lon: float, fine: bool, quality: int):
    lua, mods, _ = bench_native.runtime(pack, terrain=True)
    lua.execute("package.loaded['ge/extensions/e2r/turf'] = {active = function() return true end, GROUND = true, "
                f"GROUND_SET = {{physics = {'true' if fine else 'false'}, detail = {'true' if fine else 'false'}}}}}")
    native = mods['native']
    native.refresh()
    native.setTune(mods['quality'].preset(quality))
    job = native.land(lua.table_from({'seq': 1, 'lat': lat, 'lon': lon}))
    if job.state == 'error':
        sys.exit(job.message)
    collect = lua.eval("function() collectgarbage('collect') end")
    import time
    began = time.perf_counter()
    for k in range(60000):
        native.update(.026, 150)
        if k % 4 == 0:
            collect()
        if native.status().job.state in ('ready', 'error'):
            break
    if native.status().job.state != 'ready':
        sys.exit('landing never became ready: ' + str(native.status().job.message))
    seconds = time.perf_counter() - began
    squares, n, tris, m, rect, statics = lua.eval('function(...) ' + READ + ' end')(native)
    sq = np.array([squares[k] for k in range(1, n + 1)], np.float64).reshape(-1, 4)
    tr = np.array([tris[k] for k in range(1, m + 1)], np.float64).reshape(-1, 9)
    return sq, tr, [rect[k] for k in range(1, 5)], statics, seconds


def sample(name: str, sq: np.ndarray, rect, meta: dict):
    """A 2 m sample of the squares: heights (the lowest square where none), layers 0 lawn, 1 bare, 2 rocky, 3 rock."""
    n = int(round((rect[2] - rect[0]) / 2))
    heights = np.full((n, n), np.nan, np.float32)
    layers = np.full((n, n), 255, np.uint8)
    ix = np.clip(((sq[:, 0] - rect[0]) / 2).astype(int), 0, n - 1)
    iy = np.clip(((sq[:, 1] - rect[1]) / 2).astype(int), 0, n - 1)
    heights[iy, ix] = sq[:, 2]
    flags = sq[:, 3].astype(int)
    # 0 lawn, 1 bare soil, 2 rocky ground, 3 rock, 4 sand, 5 mud, 6 scree, 7 worn
    layers[iy, ix] = np.select([flags >= 262144, flags >= 131072, flags >= 65536, flags >= 32768, flags >= 16384, flags >= 8192, flags >= 4096],
                               [7, 6, 5, 4, 2, 3, 1], 0)
    hole = ~np.isfinite(heights)
    heights[hole] = np.nanmin(heights)
    out = core.DATA / 'earthng'
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / f'{name}.npz', heights=heights, layers=layers)
    (out / f'{name}.json').write_text(json.dumps({
        'level': name, 'size': n, 'square': 2.0, 'origin': [rect[0], rect[1], 0], **meta,
        'materials': [{'name': 'Grass'}, {'name': 'Dirt'}, {'name': 'RockyDirt'}, {'name': 'Rock'}, {'name': 'sand'}, {'name': 'Mud'},
                      {'name': 'rocks_large'}, {'name': 'dirt_grass'}], 'roads': [], 'waters': []}), encoding='utf-8')
    return heights, layers, hole


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('name')
    p.add_argument('--pack', required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--quality', type=int, default=50)
    p.add_argument('--one', choices=('plain', 'fine'), help='one build into --to (each build has a process of its own)')
    p.add_argument('--to', type=Path)
    a = p.parse_args(argv)
    pack = Path(a.pack) if Path(a.pack).exists() else MODS / a.pack
    meta = {'pack': pack.name, 'lat': a.lat, 'lon': a.lon}
    if a.one:
        sq, tris, rect, statics, seconds = build(pack, a.lat, a.lon, a.one == 'fine', a.quality)
        np.savez(a.to, sq=sq, tris=tris, rect=np.array(rect), statics=statics, seconds=seconds)
        sys.stdout.flush()
        os._exit(0)
    # two Lua states in one process do not end well: a process a build
    import subprocess
    import tempfile
    got = {}
    with tempfile.TemporaryDirectory() as folder:
        for which in ('plain', 'fine'):
            to = Path(folder) / f'{which}.npz'
            subprocess.run([sys.executable, __file__, a.name, '--pack', str(pack), '--lat', str(a.lat), '--lon', str(a.lon),
                            '--quality', str(a.quality), '--one', which, '--to', str(to)], check=True)
            with np.load(to) as data:
                got[which] = {k: data[k] for k in data.files}
    plain, plain_tris, rect = got['plain']['sq'], got['plain']['tris'], got['plain']['rect'].tolist()
    plain_statics, plain_s = int(got['plain']['statics']), float(got['plain']['seconds'])
    fine, fine_tris = got['fine']['sq'], got['fine']['tris']
    fine_statics, fine_s = int(got['fine']['statics']), float(got['fine']['seconds'])
    hp, lp, hole_p = sample(a.name + '_plain', plain, rect, meta)
    hf, lf, hole_f = sample(a.name + '_fine', fine, rect, meta)
    both = ~hole_p & ~hole_f
    d = (hf - hp)[both]
    print(f"{a.name}: {len(plain)} squares plain, {len(fine)} with the detail; landing {plain_s:.1f} s -> {fine_s:.1f} s; "
          f"static items {plain_statics} -> {fine_statics}")
    print(f"  squares moved by the detail: rms {np.sqrt((d ** 2).mean()) * 100:.1f} cm, 95 % within {np.percentile(np.abs(d), 95) * 100:.1f} cm, "
          f"most {np.abs(d).max() * 100:.1f} cm; unmoved {np.mean(np.abs(d) < 1e-6):.0%}")
    for label, layer in (('plain', lp), ('fine', lf)):
        share = np.bincount(layer[layer != 255], minlength=8) / max(1, (layer != 255).sum())
        print(f"  {label}: lawn {share[0]:.1%}, soil {share[1]:.1%}, rocky {share[2]:.1%}, rock {share[3]:.1%}, sand {share[4]:.1%}, "
              f"mud {share[5]:.1%}, scree {share[6]:.1%}, worn {share[7]:.1%}")
    n = hp.shape[0] * 2
    for label, tris, h, hole in (('plain', plain_tris, hp, hole_p), ('fine', fine_tris, hf, hole_f)):
        proxy = np.full((n, n), -np.inf, np.float32)
        raster(tris, rect[0], rect[1], n, proxy)
        at = proxy[1::2, 1::2]
        ok = np.isfinite(at) & ~hole
        gap = (h - at)[ok]
        print(f"  {label}: the squares over the collision proxy: median {np.median(gap):.2f} m, lowest {gap.min():.2f} m, "
              f"under it {np.mean(gap < 0):.2%}")
    sys.stdout.flush()
    os._exit(0)


if __name__ == '__main__':
    main()
