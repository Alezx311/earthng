"""What the map points of a place become with the planet's fal-made art (pin_art.py), outside the game.

  python earthng/tools/pin_census.py --pack <mods>/earthng_ukraine.zip --lat 50.4501 --lon 30.5234 --radius 2

Builds the near tiles round a point with the real generator twice, with the art and without it,
and prints: the points by category, the monuments by model (and how many points asked for one and
got none: no room, indoors, on the asphalt), the cost of a tile both ways, and where the first of
each kind stands (coordinates for a still in the game).
"""
import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import bench_native
from props_map import py

ROOT = Path(__file__).resolve().parents[2]

BUILD = '''
local native, generator, i0, j0, radius, art = ...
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
local out = {props = {}, points = {}, seconds = 0, tiles = 0, corners = {}, quads = {}}
-- under a roof of the tile: a camera set there by its height over the surface would stand on it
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
local function open(buildings, x, y)
  for k = 0, 8 do
    local a = k * math.pi / 4
    if roofed(buildings, x + (k > 0 and math.sin(a) * 2 or 0), y + (k > 0 and math.cos(a) * 2 or 0)) then return false end
  end
  return true
end
for di = -radius, radius do
  for dj = -radius, radius do
    local i, j = i0 + di, j0 + dj
    local rect = {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}
    local cell = cellOf(math.floor(i * 500 / d.cellSize), math.floor(j * 500 / d.cellSize), rect)
    if cell then
      local t = os.clock()
      local _, scene = generator.build({cell}, i, j, {tileSize = 500, seaLevel = d.seaLevel, pinArt = art, pinModels = art})
      out.seconds, out.tiles = out.seconds + os.clock() - t, out.tiles + 1
      for _, it in ipairs(scene and scene.items or {}) do
        if it.prop and tostring(it.shape):find('/art/pins/', 1, true) then
          local lat, lon = geo(it.pos[1], it.pos[2])
          -- its front (the shape's -y; an item's yaw turns clockwise): a point 10 m before it
          local a = -2 * math.atan2(it.rot[3], it.rot[4])
          local flat, flon = geo(it.pos[1] + math.sin(a) * 10, it.pos[2] - math.cos(a) * 10)
          out.props[#out.props + 1] = {it.shape:match('([%w_]+)%.dae$'), lat, lon, flat, flon,
            open(cell.buildings, it.pos[1], it.pos[2]) and open(cell.buildings, it.pos[1] + math.sin(a) * 8, it.pos[2] - math.cos(a) * 8) and 1 or 0}
        end
      end
      for _, it in ipairs(scene and scene.items or {}) do
        for _, m in ipairs(it.meshes or {}) do
          local name = tostring(m.material or '')
          if name:find('e2rf_pin_', 1, true) then out.corners[name] = (out.corners[name] or 0) + #m.faces end
          -- every drawn front and poster (a quad: two triangles): its middle, its height over its
          -- own foot, a point `off` m before it under the open sky for a camera, one 1.5 m before it
          if name == 'e2rf_pin_skin' or name == 'e2rf_pin_poster' or name == 'e2rf_pin_front' or name == 'e2rf_pin_picture' then
            for f = 1, #m.faces - 5, 6 do
              local cx, cy, cz, lo, hi = 0, 0, 0, math.huge, -math.huge
              local c = {}
              for n = 0, 5 do
                local v = m.verts[m.faces[f + n].v + 1]
                c[n + 1] = v
                cx, cy, cz = cx + v.x / 6, cy + v.y / 6, cz + v.z / 6
                lo, hi = math.min(lo, v.z), math.max(hi, v.z)
              end
              local ux, uy, uz = c[2].x - c[1].x, c[2].y - c[1].y, c[2].z - c[1].z
              local wx, wy, wz = c[3].x - c[1].x, c[3].y - c[1].y, c[3].z - c[1].z
              -- the generator winds a face clockwise seen from its front (the engine's way)
              local nx, ny = -(uy * wz - uz * wy), -(uz * wx - ux * wz)
              local l = math.sqrt(nx * nx + ny * ny)
              if l > 1e-6 then
                nx, ny = nx / l, ny / l
                local x, y = cx + it.pos[1], cy + it.pos[2]
                -- a shop front lies on its wall: its face is the side that is not under the roof
                if name == 'e2rf_pin_front' and roofed(cell.buildings, x + nx * 1.5, y + ny * 1.5) then nx, ny = -nx, -ny end
                local off = name == 'e2rf_pin_poster' and 13 or name == 'e2rf_pin_front' and 9 or name == 'e2rf_pin_picture' and 3.2 or 5
                -- the target in the air before the face: a wall's own roof is within open()'s 2 m of it
                local wall = name == 'e2rf_pin_front'
                local at = wall and 2.6 or 1.5
                if open(cell.buildings, x + nx * off, y + ny * off)
                    and (wall and not roofed(cell.buildings, x + nx * at, y + ny * at) or open(cell.buildings, x + nx * at, y + ny * at)) then
                  local lat, lon = geo(x, y)
                  local elat, elon = geo(x + nx * off, y + ny * off)
                  local tlat, tlon = geo(x + nx * at, y + ny * at)
                  out.quads[#out.quads + 1] = {name:sub(10), lat, lon, elat, elon, tlat, tlon, hi - lo, l}
                end
              end
            end
          end
        end
      end
      for _, point in ipairs(cell.points or {}) do
        local p, tags = point.pos, point.tags or {}
        if point.kind == 'pin' and p[1] >= rect[1] and p[1] < rect[3] and p[2] >= rect[2] and p[2] < rect[4] then
          local lat, lon = geo(p[1], p[2])
          -- two places for a camera 7 m off it under the open sky, if it stands under it itself
          local eyes = {}
          if not tags.e2r_in and open(cell.buildings, p[1], p[2]) then
            for k = 0, 7 do
              local a = (k * 3 % 8) * math.pi / 4
              local ex, ey = p[1] + math.sin(a) * 7, p[2] + math.cos(a) * 7
              if #eyes < 4 and open(cell.buildings, ex, ey) then eyes[#eyes + 1], eyes[#eyes + 2] = geo(ex, ey) end
            end
          end
          out.points[#out.points + 1] = {tags.e2r_cat or '', tags.memorial or tags.artwork_type or '',
            generator.pinModel(tags.e2r_cat, tags, 0) and 1 or 0, lat, lon, tags.e2r_in and 1 or 0, eyes}
        end
      end
    end
  end
end
return out
'''
# the categories whose look the art changes (generator.lua BLD.pin)
SHOWN = ('billboard', 'ad_column', 'kiosk', 'atm', 'payment_terminal', 'water_vending', 'vending', 'toilets',
         'parcel_locker', 'phone', 'street_cabinet', 'water_tower', 'chimney', 'silo', 'storage_tank', 'lighthouse',
         'gazebo', 'well', 'spring', 'cross', 'shrine', 'picnic')


# how tall the drawn thing of a category is, for a camera's target (over its top)
TOPS = {'ad_column': 3.4, 'kiosk': 2.75, 'atm': 1.75, 'payment_terminal': 1.75, 'water_vending': 2.4,
        'vending': 1.9, 'toilets': 2.4, 'parcel_locker': 2.5, 'phone': 2.2, 'street_cabinet': 1.4, 'gazebo': 3.2,
        'well': 2.2, 'picnic': .8}


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--radius', type=int, default=1, help='tiles round the point (1: nine 500 m tiles)')
    p.add_argument('--views', action='store_true',
                   help="print test_world.py --geo-view arguments: the nearest of each model from its front, "
                        "the nearest of each dressed category from two sides")
    a = p.parse_args()
    lua, mods, _ = bench_native.runtime(a.pack, pins=True)
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        raise SystemExit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); '
                    'if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    i0, j0 = int(land[0] // 500), int(land[1] // 500)
    plain = py(lua.execute(BUILD, native, mods['generator'], i0, j0, a.radius, False))
    art = py(lua.execute(BUILD, native, mods['generator'], i0, j0, a.radius, True))
    points = art.get('points') or []
    cats = Counter(q[0] for q in points)
    print(f"{art['tiles']} tiles, {len(points)} points; a tile {plain['seconds'] / max(1, plain['tiles']) * 1000:.0f} ms "
          f"without the art, {art['seconds'] / max(1, art['tiles']) * 1000:.0f} ms with it")
    asked = [q for q in points if q[2]]
    stood = art.get('props') or []
    print(f"monuments: {len(asked)} points ask for a model ({sum(q[5] for q in asked)} of them indoors), {len(stood)} stand")
    for name, n in Counter(q[0] for q in stood).most_common():
        first = next(q for q in stood if q[0] == name)
        print(f'  {name:16} {n:4}   {first[1]:.6f},{first[2]:.6f}')
    subs = Counter(q[1] or '-' for q in points if q[0] in ('monument', 'sight') and not q[2])
    print('  without a model:', ', '.join(f'{k} {n}' for k, n in subs.most_common(12)))
    where = defaultdict(list)
    for q in points:
        where[q[0]].append(q)
    print('points the art dresses:')
    for cat in SHOWN:
        if cats[cat]:
            first = next((q for q in where[cat] if not q[5]), where[cat][0])
            print(f'  {cat:16} {cats[cat]:4}   {first[3]:.6f},{first[4]:.6f}')
    if a.views:
        import math
        import pin_art
        height = {m['name']: m['size'][2] + pin_art.PLINTH.get(m['name'], (0, 0))[1] for m in pin_art.manifest()['models']}
        k = math.cos(math.radians(a.lat))

        def far(q):
            return math.hypot((q[0] - a.lat) * 111320, (q[1] - a.lon) * 111320 * k)
        views = []
        # a view's heights are over what a ray from the sky finds (world.lua): the camera's over the
        # ground of an open place, the target's over the top of the thing itself
        for name in sorted({q[0] for q in stood}):
            clear = [q for q in stood if q[0] == name and q[5]]
            if not clear:
                continue
            q = min(clear, key=lambda q: far(q[1:3]))
            h = height[name]
            d = max(7, h * 2.4) / 10
            eye = (q[1] + (q[3] - q[1]) * d, q[2] + (q[4] - q[2]) * d)
            views.append(f'--geo-view {name}:{eye[0]:.6f},{eye[1]:.6f},1.7:{q[1]:.6f},{q[2]:.6f},{-h * .45:.2f}:50   # {far(q[1:3]):.0f} m')
        for cat in SHOWN:
            clear = [q for q in where[cat] if q[6] and len(q[6]) >= 4]
            if clear:
                q = min(clear, key=lambda q: far(q[3:5]))
                top = TOPS.get(cat, 2.4)
                for tag, e in (('a', q[6][0:2]), ('b', q[6][2:4])):
                    if cat == 'billboard':      # the board is 6 m wide with its middle 4.7 m up: from twice as far
                        e = (q[3] + (e[0] - q[3]) * 2, q[4] + (e[1] - q[4]) * 2)
                        views.append(f'--geo-view {cat}_{tag}:{e[0]:.6f},{e[1]:.6f},1.7:{q[3]:.6f},{q[4]:.6f},-1.5:75   # {far(q[3:5]):.0f} m')
                        continue
                    views.append(f'--geo-view {cat}_{tag}:{e[0]:.6f},{e[1]:.6f},1.7:{q[3]:.6f},{q[4]:.6f},{1.3 - top:.2f}:55   # {far(q[3:5]):.0f} m')
        # the drawn fronts and posters themselves, face on: the largest ones nearest the landing
        for kind, count, fov in (('poster', 4, 60), ('skin', 6, 50), ('front', 6, 55), ('picture', 5, 40)):
            quads = sorted((q for q in art.get('quads') or [] if q[0] == kind), key=lambda q: far(q[1:3]))
            taken = []
            for q in quads:
                if len(taken) < count and all(math.hypot((q[1] - t[1]) * 111320, (q[2] - t[2]) * 111320 * k) > 12 for t in taken):
                    taken.append(q)
                    # the target stands in the air 1.5 m before the face: its height is over the ground there
                    up = 4.7 if kind == 'poster' else 1.5 if kind == 'picture' else 1.6 if kind == 'front' else q[7] / 2 + .1
                    views.append(f'--geo-view {kind}{len(taken)}:{q[3]:.6f},{q[4]:.6f},1.7:{q[5]:.6f},{q[6]:.6f},{up:.2f}:{fov}   # {far(q[1:3]):.0f} m')
        for view in views:
            print(view)
    corners = art.get('corners') or {}
    if corners:
        print('drawn in the art:', ', '.join(f'{k[5:]} {n // 3}' for k, n in sorted(corners.items())), 'triangles')


if __name__ == '__main__':
    main()
