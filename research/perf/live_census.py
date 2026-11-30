"""What stays live in a worker VM between tiles, module by module (outside the game).

  python research/perf/live_census.py --pack <country.zip> --lat 50.4504 --lon 30.5245 [--tiles 3]

The engine's full collection of a vehicle VM (the frame waits for it, tileworker.lua GC) marks
every live object of the VM: its cost follows the live tables, not the garbage. Lands, builds
tiles to their end as a worker does (layers packed and let go), then walks what each loaded module
reaches (each object counted once, for the first module that reaches it, biggest first) and the
biggest fields of the biggest modules, with the full collection's time.
"""
import argparse
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime, LUA  # noqa: E402

BUILD = '''
local native, generator, shapes, i0d, j0d = ...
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
local i0, j0 = math.floor(active.landing.x / 500) + i0d, math.floor(active.landing.y / 500) + j0d
local s = d.cellSize
local rect = {i0 * 500, j0 * 500, (i0 + 1) * 500, (j0 + 1) * 500}
local cells = {}
for ci = math.floor(rect[1] / s), math.ceil(rect[3] / s) - 1 do
  for cj = math.floor(rect[2] / s), math.ceil(rect[4] / s) - 1 do cells[#cells + 1] = cellOf(ci, cj, rect) end
end
local function pack(layer, m)
  if type(m) == 'table' then
    shapes.pack(m, layer, function(class) return layer .. '_' .. class end, function() end, function() end)
    for k = #(m.items or {}), 1, -1 do m.items[k] = nil end
  end
end
local options = {tileSize = 500, pause = function() end,
  seaLevel = d.seaLevel, geo = d.geo, nature = d.nature, look = d.look, latitude = d.geo and d.geo[4],
  farStep = 100, horizonStep = 100, propSpacing = 6, parkedCars = 8,
  materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'}
options.roadReady = function(road) pack('road', road) end
options.sceneReady = function(scene) pack('scene', scene) end
local road, scene, far, nav, grass = generator.build(cells, i0, j0, options)
pack('far', far); pack('grass', grass)
local cdae = package.loaded['ge/extensions/e2r/cdae'] or mods.cdae
if cdae and cdae.dropSpare and DROP_SPARE then cdae.dropSpare() end
return 'ok'
'''

CENSUS = '''
local seen = {}
local function walk(v, budget)
  local tables, slots, cdata, fns, bytes = 0, 0, 0, 0, 0
  local stack = {v}
  while #stack > 0 do
    local x = stack[#stack]; stack[#stack] = nil
    local t = type(x)
    if (t == 'table' or t == 'function' or t == 'cdata' or t == 'string' or t == 'thread' or t == 'userdata') and not seen[x] then
      seen[x] = true
      if t == 'table' then
        tables = tables + 1
        for k, y in pairs(x) do
          slots = slots + 1
          stack[#stack + 1] = k; stack[#stack + 1] = y
        end
        local mt = getmetatable(x)
        if mt then stack[#stack + 1] = mt end
      elseif t == 'function' then
        fns = fns + 1
        for k = 1, 255 do local n, y = debug.getupvalue(x, k); if not n then break end; stack[#stack + 1] = y end
      elseif t == 'cdata' then cdata = cdata + 1
      elseif t == 'string' then bytes = bytes + #x end
    end
  end
  return tables, slots, cdata, fns, bytes
end
seen[package.loaded] = true; seen[_G] = true; seen[package] = true
local roots = {}
for name, m in pairs(package.loaded) do roots[#roots + 1] = {name, m} end
for name, m in pairs(mods or {}) do roots[#roots + 1] = {'mods.' .. name, m} end
-- the modules' own fields one by one first (a field of a big module is a row of its own)
local rows = {}
for _, r in ipairs(roots) do
  local name, m = r[1], r[2]
  if type(m) == 'table' and not seen[m] then
    seen[m] = true
    local own = {}
    for key, x in pairs(m) do
      local tables, slots, cdata, fns, bytes = walk(x)
      if tables + cdata > 20 then own[#own + 1] = {tables + slots, string.format('    %s.%s  %d tables %d slots %d cdata %.1f MB str', name, tostring(key), tables, slots, cdata, bytes / 1048576)} end
      rows[#rows + 1] = {tables + slots, nil, name}
    end
    table.sort(own, function(a, b) return a[1] > b[1] end)
    for k = 1, math.min(5, #own) do rows[#rows + 1] = {own[k][1], own[k][2], name} end
  end
end
local byModule = {}
for _, r in ipairs(rows) do
  if not r[2] then byModule[r[3]] = (byModule[r[3]] or 0) + r[1] end
end
local list = {}
for name, n in pairs(byModule) do list[#list + 1] = {n, name} end
table.sort(list, function(a, b) return a[1] > b[1] end)
local out = {}
local total = 0
for _, x in ipairs(list) do total = total + x[1] end
out[#out + 1] = string.format('all modules: %d tables+slots', total)
for k = 1, math.min(12, #list) do
  out[#out + 1] = string.format('  %-48s %9d tables+slots', list[k][2], list[k][1])
  for _, r in ipairs(rows) do if r[2] and r[3] == list[k][2] then out[#out + 1] = r[2] end end
end
return out
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=3)
    p.add_argument('--keep-spare', action='store_true', help="leave cdae.lua's spare tables (tileworker GC.dropSpare off)")
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    lua.execute("mods.ffi = package.loaded.ffi or mods.ffi; mods.bit = package.loaded.bit")
    for name in ('cdae', 'collision', 'tileshapes'):
        lua.globals().mods[name] = load((LUA / f'{name}.lua').read_text(encoding='utf8'), f'{name}.lua')
    lua.globals().DROP_SPARE = not a.keep_spare
    shapes = lua.globals().mods['tileshapes']
    native, generator = mods['native'], mods['generator']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    collect = lua.eval('''function()
      collectgarbage("collect")
      local t = os.clock(); collectgarbage("collect"); return (os.clock() - t) * 1000, collectgarbage("count") / 1024 end''')
    ms, mb = collect()
    print(f'after landing: heap {mb:.0f} MB, full collection {ms:.0f} ms')
    offsets = [(0, 0), (1, 0), (0, 1), (1, 1), (-1, 0), (0, -1)]
    for k in range(a.tiles):
        di, dj = offsets[k % len(offsets)]
        t = time.perf_counter()
        lua.execute(BUILD, native, generator, shapes, di, dj)
        built = (time.perf_counter() - t) * 1000
        ms, mb = collect()
        print(f'tile {di},{dj} built in {built:.0f} ms: heap after a full collection {mb:.0f} MB, the collection {ms:.0f} ms')
    for row in lua.execute(CENSUS).values():
        print(row)


if __name__ == '__main__':
    main()
