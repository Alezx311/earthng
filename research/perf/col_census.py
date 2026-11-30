"""How far a near tile's road collision can shrink if the car meets merged planes, not the drawn triangles.

  python research/perf/col_census.py --pack <country.zip> --lat 50.4504 --lon 30.5245 [--radius 0] [--tol 0.02]

Builds the tiles round the landing as shape_census.py does and takes the meshes of the road layer
that a collision rebuild keeps (collision.lua: not quiet, or forceCollision: the verges). For each
material it merges the triangles that touch and lie in one plane (normals within --angle degrees,
every corner within --tol m of the region's plane), drops the boundary corners that lie on a straight
line (within --tol), and counts what a fan of each region's outline would be (V + 2H - 2). The drawn
geometry is not touched: this is what a Collision-1 detail of the road's shape could hold instead.
out/perf p20: a rebuild keeps 100-180k road triangles (curb 40 %, verge 37 %, carriageway ~15 %).
"""
import argparse
import math
from collections import defaultdict
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime, LUA  # noqa: E402

RUN = '''
local native, generator, collision, radius = ...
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
local out = {}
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
    local road = generator.build(cells, i, j, {tileSize = 500, pause = function() end,
      seaLevel = d.seaLevel, geo = d.geo, nature = d.nature, look = d.look, latitude = d.geo and d.geo[4],
      farStep = 100, horizonStep = 100, propSpacing = 6, parkedCars = 8,
      materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'})
    for _, it in ipairs(road.items or {}) do
      local meshes = it.kind == 'proc' and it.meshes
      if meshes and not it.proxy and (it.forceCollision or not collision.quiet(meshes, 'road')) then
        for _, mesh in ipairs(meshes) do
          local v, f = {}, {}
          local px, py, pz = it.pos[1], it.pos[2], it.pos[3] or 0
          for k = 1, #mesh.verts do
            local p = mesh.verts[k]
            v[#v + 1] = p.x + px; v[#v + 1] = p.y + py; v[#v + 1] = p.z + pz
          end
          for k = 1, #mesh.faces do f[k] = mesh.faces[k].v end
          out[#out + 1] = {tile = i .. '_' .. j, material = mesh.material, force = it.forceCollision and 1 or 0,
            verts = v, faces = f}
        end
      end
    end
  end
end
return out
'''


def plane_regions(verts, faces, angle, tol):
    """Regions of touching triangles in one plane: lists of triangle indices."""
    tris = [(faces[k], faces[k + 1], faces[k + 2]) for k in range(0, len(faces) - 2, 3)]
    P = [(verts[3 * i], verts[3 * i + 1], verts[3 * i + 2]) for i in range(len(verts) // 3)]
    normals = []
    for a, b, c in tris:
        ax, ay, az = P[a]; bx, by, bz = P[b]; cx, cy, cz = P[c]
        ux, uy, uz = bx - ax, by - ay, bz - az
        vx, vy, vz = cx - ax, cy - ay, cz - az
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        l = math.sqrt(nx * nx + ny * ny + nz * nz)
        normals.append((nx / l, ny / l, nz / l) if l > 1e-12 else None)
    edge_tris = defaultdict(list)
    for t, (a, b, c) in enumerate(tris):
        for e in ((a, b), (b, c), (c, a)):
            edge_tris[(min(e), max(e))].append(t)
    cos_max = math.cos(math.radians(angle))
    seen = [False] * len(tris)
    regions = []
    for t0 in range(len(tris)):
        if seen[t0]:
            continue
        seen[t0] = True
        n0 = normals[t0]
        if n0 is None:
            regions.append([t0])
            continue
        a0 = P[tris[t0][0]]
        d0 = n0[0] * a0[0] + n0[1] * a0[1] + n0[2] * a0[2]
        region, stack = [t0], [t0]
        while stack:
            t = stack.pop()
            a, b, c = tris[t]
            for e in ((a, b), (b, c), (c, a)):
                for u in edge_tris[(min(e), max(e))]:
                    if seen[u] or normals[u] is None:
                        continue
                    nu = normals[u]
                    if nu[0] * n0[0] + nu[1] * n0[1] + nu[2] * n0[2] < cos_max:
                        continue
                    if any(abs(n0[0] * P[i][0] + n0[1] * P[i][1] + n0[2] * P[i][2] - d0) > tol for i in tris[u]):
                        continue
                    seen[u] = True
                    region.append(u)
                    stack.append(u)
        regions.append(region)
    return tris, P, regions


def region_cost(tris, P, region, tol):
    """Triangles of the region's outline as a fan: corners off straight lines, plus 2 per hole."""
    if len(region) == 1:
        return 1
    count = defaultdict(int)
    directed = {}
    for t in region:
        a, b, c = tris[t]
        for e in ((a, b), (b, c), (c, a)):
            count[(min(e), max(e))] += 1
            directed[e] = True
    boundary = [e for e in directed if count[(min(e), max(e))] == 1]
    if not boundary:
        return len(region)
    nxt = defaultdict(list)
    for a, b in boundary:
        nxt[a].append(b)
    used = set()
    loops = []
    for a, b in boundary:
        if (a, b) in used:
            continue
        loop = [a]
        used.add((a, b))
        cur = b
        guard = 0
        while cur != a and guard < 100000:
            loop.append(cur)
            options = [n for n in nxt[cur] if (cur, n) not in used]
            if not options:
                break
            n = options[0]
            used.add((cur, n))
            cur = n
            guard += 1
        loops.append(loop)
    corners = 0
    for loop in loops:
        n = len(loop)
        keep = 0
        for k in range(n):
            p, q, r = P[loop[k - 1]], P[loop[k]], P[loop[(k + 1) % n]]
            # q off the line p-r by more than tol: a corner
            ux, uy, uz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
            wx, wy, wz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            l = math.sqrt(ux * ux + uy * uy + uz * uz)
            if l < 1e-9:
                keep += 1
                continue
            cx, cy, cz = wy * uz - wz * uy, wz * ux - wx * uz, wx * uy - wy * ux
            if math.sqrt(cx * cx + cy * cy + cz * cz) / l > tol:
                keep += 1
        corners += max(keep, 3)
    holes = len(loops) - 1
    return max(1, min(len(region), corners + 2 * holes - 2))


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=int, default=0)
    p.add_argument('--tol', type=float, default=0.02)
    p.add_argument('--angle', type=float, default=2.0)
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    lua.execute("mods.ffi = package.loaded.ffi or mods.ffi; mods.bit = package.loaded.bit")
    coll = load((LUA / 'collision.lua').read_text(encoding='utf8'), 'collision.lua')
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    rows = lua.execute(RUN, native, mods['generator'], coll, a.radius)
    by = defaultdict(lambda: [0, 0, 0, 0])   # tris, merged, regions, meshes
    for row in rows.values():
        verts = list(row['verts'].values())
        faces = list(row['faces'].values())
        tris, P, regions = plane_regions(verts, faces, a.angle, a.tol)
        merged = sum(region_cost(tris, P, r, a.tol) for r in regions)
        b = by[row['material'] + (' (force)' if row['force'] else '')]
        b[0] += len(tris); b[1] += merged; b[2] += len(regions); b[3] += 1
    total, after = 0, 0
    for name, b in sorted(by.items(), key=lambda kv: -kv[1][0]):
        print(f'{name:34s} tris {b[0]:7d} -> {b[1]:7d}  ({b[1] / max(b[0], 1):5.1%})  regions {b[2]:6d}  meshes {b[3]}')
        total += b[0]; after += b[1]
    print(f'all: {total} -> {after} ({after / max(total, 1):.1%}), tol {a.tol} m, angle {a.angle} deg')


if __name__ == '__main__':
    main()
