"""What the shops of a place become with the picture library's fronts (shop_art.py), outside the game.

  python earthng/tools/shop_census.py --pack <mods>/earthng_ukraine.zip --lat 50.4627 --lon 30.5215 --walls out/shop/walls

Builds the near tiles round a point with the real generator twice, with the library and without
it, and prints: the shop points and how many the library knows the trade of, the fronts drawn both
ways, the cost of a tile both ways, and test_world.py --geo-view arguments for the walls with the
most fronts. --walls draws those walls as the generator made them (every triangle within half a
metre of the wall's plane, in the planet's own textures, face on): the look of a row of shops
without starting the game. The light, the glass's shine and the pack's tone are the game's.
"""
import argparse
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import bench_native
import fast_art
import fast_style
from props_map import py

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r'
ART = ROOT / 'data' / 'art' / fast_art.VERSION

BUILD = '''
local native, generator, i0, j0, radius, art, most = ...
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
local function geo(x, y)
  if not region.projection then return 0, 0 end
  local lon, lat = region.projection.geographic(x, y)
  return lat, lon
end
local function roofed(buildings, x, y)
  for _, b in ipairs(buildings or {}) do
    local ring, inside = b.rings[1], false
    local q = ring[#ring]
    for k = 1, #ring do
      local p = ring[k]
      if (p[2] > y) ~= (q[2] > y) and x < (q[1] - p[1]) * (y - p[2]) / (q[2] - p[2]) + p[1] then inside = not inside end
      q = p
    end
    if inside then return true end
  end
  return false
end
local out = {seconds = 0, tiles = 0, points = 0, trades = {}, quads = {}, walls = {}}
local country = region.country and region.country.id
for di = -radius, radius do
  for dj = -radius, radius do
    local i, j = i0 + di, j0 + dj
    local rect = {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}
    local cell = cellOf(math.floor(i * 500 / d.cellSize), math.floor(j * 500 / d.cellSize), rect)
    if cell then
      local t = os.clock()
      local _, scene = generator.build({cell}, i, j, {tileSize = 500, seaLevel = d.seaLevel, country = country,
        pinArt = true, pinModels = true, shopArt = art})
      out.seconds, out.tiles = out.seconds + os.clock() - t, out.tiles + 1
      for _, point in ipairs(cell.points or {}) do
        local p, tags = point.pos, point.tags or {}
        if (tags.shop or tags.amenity) and p[1] >= rect[1] and p[1] < rect[3] and p[2] >= rect[2] and p[2] < rect[4] then
          out.points = out.points + 1
          local trade = generator.libTrade(tags) or '-'
          out.trades[trade] = (out.trades[trade] or 0) + 1
        end
      end
      -- the fronts: quads of the library's atlases; the old ones and the letters are counted
      local fronts = {}
      for _, it in ipairs(scene and scene.items or {}) do
        for _, m in ipairs(it.meshes or {}) do
          local name = tostring(m.material or ''):sub(6)
          local lib = name:sub(1, 11) == 'shop_front_'
          if lib or name == 'pin_front' or name == 'storefront' or name == 'glyphs' or name:sub(1, 5) == 'type_' or name == 'brand_sign' then
            out.quads[name] = (out.quads[name] or 0) + #m.faces / 6
          end
          if lib then
            for f = 1, #m.faces - 5, 6 do
              local c, cx, cy, lo, hi = {}, 0, 0, math.huge, -math.huge
              for n = 0, 5 do
                local v = m.verts[m.faces[f + n].v + 1]
                c[n + 1] = v
                cx, cy = cx + v.x / 6, cy + v.y / 6
                lo, hi = math.min(lo, v.z), math.max(hi, v.z)
              end
              local ux, uy, uz = c[2].x - c[1].x, c[2].y - c[1].y, c[2].z - c[1].z
              local wx, wy, wz = c[3].x - c[1].x, c[3].y - c[1].y, c[3].z - c[1].z
              local nx, ny = -(uy * wz - uz * wy), -(uz * wx - ux * wz)
              local l = math.sqrt(nx * nx + ny * ny)
              if l > 1e-6 then
                nx, ny = nx / l, ny / l
                local x, y = cx + it.pos[1], cy + it.pos[2]
                if roofed(cell.buildings, x + nx * 1.5, y + ny * 1.5) then nx, ny = -nx, -ny end
                fronts[#fronts + 1] = {x = x, y = y, nx = nx, ny = ny, lo = lo + it.pos[3], hi = hi + it.pos[3]}
              end
            end
          end
        end
      end
      -- the walls: fronts of one plane within 40 m of one another
      local walls = {}
      for _, f in ipairs(fronts) do
        local dist, s = f.x * f.nx + f.y * f.ny, -f.x * f.ny + f.y * f.nx
        local wall
        for _, w in ipairs(walls) do
          if math.abs(w.nx - f.nx) + math.abs(w.ny - f.ny) < .02 and math.abs(w.dist - dist) < .05 and s > w.s0 - 40 and s < w.s1 + 40 then wall = w end
        end
        if not wall then
          wall = {nx = f.nx, ny = f.ny, dist = dist, s0 = s, s1 = s, lo = f.lo, hi = f.hi, n = 0}
          walls[#walls + 1] = wall
        end
        wall.n, wall.s0, wall.s1, wall.lo, wall.hi = wall.n + 1, math.min(wall.s0, s), math.max(wall.s1, s), math.min(wall.lo, f.lo), math.max(wall.hi, f.hi)
      end
      table.sort(walls, function(p, q) return p.n > q.n end)
      for k = 1, math.min(most, #walls) do
        local w = walls[k]
        local s0, s1, z0, z1 = w.s0 - 7, w.s1 + 7, w.lo - .6, w.lo + 8.5
        local tris = {}
        for _, it in ipairs(scene.items) do
          for _, m in ipairs(it.meshes or {}) do
            local found
            for f = 1, #m.faces - 2, 3 do
              -- in the wall's plane and reaching into the picture (a house's wall is larger than it)
              local tri, ok = {}, true
              local sa, sb, za, zb = math.huge, -math.huge, math.huge, -math.huge
              for n = 0, 2 do
                local face = m.faces[f + n]
                local v, uv = m.verts[face.v + 1], m.uvs[face.u + 1]
                local x, y, z = v.x + it.pos[1], v.y + it.pos[2], v.z + it.pos[3]
                local off, s = x * w.nx + y * w.ny - w.dist, -x * w.ny + y * w.nx
                if off < -.2 or off > .5 then ok = false break end
                sa, sb, za, zb = math.min(sa, s), math.max(sb, s), math.min(za, z), math.max(zb, z)
                tri[#tri + 1], tri[#tri + 2], tri[#tri + 3], tri[#tri + 4], tri[#tri + 5] = s, z, off, uv and uv.u or 0, uv and uv.v or 0
              end
              if ok and sb > s0 and sa < s1 and zb > z0 and za < z1 then
                found = found or {material = tostring(m.material), tris = {}}
                found.tris[#found.tris + 1] = tri
              end
            end
            if found then tris[#tris + 1] = found end
          end
        end
        local mx, my = w.nx * w.dist - w.ny * (w.s0 + w.s1) / 2, w.ny * w.dist + w.nx * (w.s0 + w.s1) / 2
        local off = math.max(9, (w.s1 - w.s0) * .5 + 7)
        local lat, lon = geo(mx, my)
        local elat, elon = geo(mx + w.nx * off, my + w.ny * off)
        local tlat, tlon = geo(mx + w.nx * 2.6, my + w.ny * 2.6)
        out.walls[#out.walls + 1] = {n = w.n, lat = lat, lon = lon, eye = {elat, elon}, target = {tlat, tlon},
          open = not roofed(cell.buildings, mx + w.nx * off, my + w.ny * off) and 1 or 0,
          box = {s0, z0, s1, z1}, meshes = tris}
      end
    end
  end
end
return out
'''


def bc1(file):
    """The top mip of a BC1 DDS (fast_dds.save) as an RGB array."""
    data = file.read_bytes()
    h, w = int.from_bytes(data[12:16], 'little'), int.from_bytes(data[16:20], 'little')
    at = 148 if data[84:88] == b'DX10' else 128
    blocks = np.frombuffer(data, np.uint8, (h // 4) * (w // 4) * 8, at).reshape(h // 4, w // 4, 8)
    c0 = blocks[..., 0].astype(np.uint16) | blocks[..., 1].astype(np.uint16) << 8
    c1 = blocks[..., 2].astype(np.uint16) | blocks[..., 3].astype(np.uint16) << 8

    def rgb(c):
        return np.stack([(c >> 11) * 255 // 31, (c >> 5 & 63) * 255 // 63, (c & 31) * 255 // 31], -1).astype(np.float32)
    a, b = rgb(c0), rgb(c1)
    four = (c0 > c1)[..., None]
    palette = np.stack([a, b, np.where(four, (2 * a + b) / 3, (a + b) / 2), np.where(four, (a + 2 * b) / 3, 0)], 2)
    bits = blocks[..., 4:].astype(np.uint32)
    code = bits[..., 0] | bits[..., 1] << 8 | bits[..., 2] << 16 | bits[..., 3] << 24
    index = np.stack([(code >> (2 * k)) & 3 for k in range(16)], -1)                     # h/4, w/4, 16
    texels = np.take_along_axis(palette, index[..., None].astype(np.intp), 2)            # h/4, w/4, 16, 3
    return texels.reshape(h // 4, w // 4, 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(h, w, 3)


def texture(path, cache={}):
    """A map of the planet's art as an array, row 0 at v = 0 as the game reads it; None where it is absent."""
    if path not in cache:
        file = ART / 'real' / (path.rsplit('/real/', 1)[-1].rsplit('.', 1)[0] + '.dds')
        cache[path] = bc1(file) if '/real/' in path and file.exists() else None
    return cache[path]


def draw(wall, scale=64):
    """A wall's triangles painted back to front in their materials' maps."""
    s0, z0, s1, z1 = wall['box']
    W, H = int((s1 - s0) * scale), int((z1 - z0) * scale)
    canvas = np.zeros((H, W, 3), np.float32) + (150, 175, 205)
    fields = fast_art.pack_fields('real', '/e2r_stream/fast-art/' + fast_art.VERSION)
    todo = []
    for mesh in wall['meshes']:
        f = fields.get(mesh['material']) or {}
        for tri in mesh['tris']:
            todo.append((max(tri[2], tri[7], tri[12]), f, tri))
    for _, f, tri in sorted(todo, key=lambda t: t[0]):
        base = texture(f['baseColorMap']) if f.get('baseColorMap') else None
        alpha = texture(f['opacityMap']) if f.get('opacityMap') else None
        factor = np.array([float(v) for v in str(f.get('baseColorFactor') or '1 1 1 1').split()][:3], np.float32)
        p = np.array([[(tri[k * 5] - s0) * scale, (z1 - tri[k * 5 + 1]) * scale] for k in range(3)])
        uv = np.array([[tri[k * 5 + 3], tri[k * 5 + 4]] for k in range(3)])
        x0, x1 = max(0, int(p[:, 0].min())), min(W, int(math.ceil(p[:, 0].max())))
        y0, y1 = max(0, int(p[:, 1].min())), min(H, int(math.ceil(p[:, 1].max())))
        if x1 <= x0 or y1 <= y0:
            continue
        ys, xs = np.mgrid[y0:y1, x0:x1]
        den = (p[1, 1] - p[2, 1]) * (p[0, 0] - p[2, 0]) + (p[2, 0] - p[1, 0]) * (p[0, 1] - p[2, 1])
        if abs(den) < 1e-9:
            continue
        a = ((p[1, 1] - p[2, 1]) * (xs + .5 - p[2, 0]) + (p[2, 0] - p[1, 0]) * (ys + .5 - p[2, 1])) / den
        b = ((p[2, 1] - p[0, 1]) * (xs + .5 - p[2, 0]) + (p[0, 0] - p[2, 0]) * (ys + .5 - p[2, 1])) / den
        c = 1 - a - b
        inside = (a >= -1e-4) & (b >= -1e-4) & (c >= -1e-4)
        if not inside.any():
            continue
        u = a * uv[0, 0] + b * uv[1, 0] + c * uv[2, 0]
        v = a * uv[0, 1] + b * uv[1, 1] + c * uv[2, 1]

        def sample(tex):
            h, w = tex.shape[:2]
            return tex[(v % 1 * h).astype(int) % h, (u % 1 * w).astype(int) % w]
        colour = sample(base) * factor if base is not None else np.zeros((y1 - y0, x1 - x0, 3), np.float32) + 255 * factor
        if alpha is not None:
            inside &= sample(alpha)[..., 0] > 127
        region = canvas[y0:y1, x0:x1]
        region[inside] = np.clip(colour, 0, 255)[inside]
    return Image.fromarray(canvas.astype(np.uint8))


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=int, default=1, help='tiles round the point (1: nine 500 m tiles)')
    p.add_argument('--walls', type=Path, help='draw the walls with the most fronts into this folder')
    p.add_argument('--most', type=int, default=6, help='how many walls to draw and to print views of')
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack, pins=True)
    g = lua.globals()
    for name in ('type_lib', 'shop_lib'):
        g.module_ = lua.eval('function(s, n) return assert(loadstring(s, n))() end')((LUA / f'{name}.lua').read_text(encoding='utf8'), name)
        lua.execute(f"package.loaded['ge/extensions/e2r/{name}'] = module_")
    lua.execute("local real = require; require = function(name) return package.loaded[name] or real(name) end")
    # the planet's art counts as there when this checkout has built it
    exists = g.py_exists
    g.py_exists = lambda path: (ART / path.split('/fast-art/' + fast_art.VERSION + '/', 1)[1]).exists() if '/fast-art/' in path else exists(path)
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        raise SystemExit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                    'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    i0, j0 = int(land[0] // 500), int(land[1] // 500)
    plain = py(lua.execute(BUILD, native, mods['generator'], i0, j0, a.radius, False, 0))
    art = py(lua.execute(BUILD, native, mods['generator'], i0, j0, a.radius, True, 3))
    trades = Counter(art.get('trades') or {})
    known = sum(n for t, n in trades.items() if t != '-')
    print(f"{art['tiles']} tiles, {art['points']} shop and amenity points, the library knows the trade of {known}; "
          f"a tile {plain['seconds'] / max(1, plain['tiles']) * 1000:.0f} ms without the library, "
          f"{art['seconds'] / max(1, art['tiles']) * 1000:.0f} ms with it")
    print('  trades:', ', '.join(f'{t} {n}' for t, n in trades.most_common() if t != '-'))
    for title, run in (('without', plain), ('with', art)):
        quads = run.get('quads') or {}
        print(f'  {title:8}', ', '.join(f'{k} {int(n)}' for k, n in sorted(quads.items())) or 'nothing')
    walls = sorted(art.get('walls') or [], key=lambda w: -w['n'])[:a.most]
    k = math.cos(math.radians(a.lat))
    for n, w in enumerate(walls, 1):
        far = math.hypot((w['lat'] - a.lat) * 111320, (w['lon'] - a.lon) * 111320 * k)
        print(f"--geo-view wall{n}:{w['eye'][0]:.6f},{w['eye'][1]:.6f},1.7:{w['target'][0]:.6f},{w['target'][1]:.6f},2.2:60"
              f"   # {w['n']} fronts, {far:.0f} m{'' if w['open'] else ', the camera under a roof'}")
        if a.walls:
            a.walls.mkdir(parents=True, exist_ok=True)
            draw(w).save(a.walls / f'wall{n}.jpg', quality=90)
    if a.walls:
        print(a.walls)


if __name__ == '__main__':
    main()
