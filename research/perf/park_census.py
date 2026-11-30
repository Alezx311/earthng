"""What a worker VM holds while tiles stand parked after their scene (outside the game).

  python research/perf/park_census.py --pack <country.zip> --lat 50.4504 --lon 30.5245 [--tiles 3]

tileworker.lua parks a job once its scene is out (args.park): the build is suspended inside
generator.build until the grass layer is asked for, and the worker takes other jobs meanwhile.
Builds tiles one after another as the worker does (roadReady/sceneReady pack and drop their layer,
sceneReady stops the build), keeps each stopped, and prints the heap after a full collection and
that collection's time with 0, 1, 2 ... parked builds, then once each has been let go to its end.
In the game (out/perf p24-vk-b) a worker VM's heap stood at 250-480 MB after its own collector's
cycle, 160 of it the held array, and the engine's full collection of one held a frame 375 ms.
"""
import argparse
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
from bench_native import runtime, LUA  # noqa: E402

START = '''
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
  for cj = math.floor(rect[2] / s), math.ceil(rect[4] / s) - 1 do
    cells[#cells + 1] = cellOf(ci, cj, rect)
  end
end
local function pack(layer, manifest)
  if type(manifest) == 'table' then
    shapes.pack(manifest, layer, function(class) return layer .. '_' .. class end, function() end, function() end)
  end
end
local options = {tileSize = 500, pause = function() end,
  seaLevel = d.seaLevel, geo = d.geo, nature = d.nature, look = d.look, latitude = d.geo and d.geo[4],
  farStep = 100, horizonStep = 100, propSpacing = 6, parkedCars = 8,
  materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json'}
-- (the layers go out as they are ready, as tileworker.lua sends them, and nothing here keeps them)
local said = {}
local function count(m)
  local n, t = 0, 0
  local kinds = {}
  for _, it in ipairs(type(m) == 'table' and m.items or {}) do
    n = n + 1
    local tris = it.triangles or 0
    if tris == 0 and it.meshes then for _, mesh in ipairs(it.meshes) do tris = tris + #(mesh.faces or {}) / 3 end end
    t = t + tris
    kinds[it.kind or '?'] = (kinds[it.kind or '?'] or 0) + 1
  end
  local k = {}
  for name, c in pairs(kinds) do k[#k + 1] = name .. '=' .. c end
  return n .. '/' .. math.floor(t) .. '(' .. table.concat(k, ',') .. ')'
end
-- (tileworker.lua letGo: a layer that went out is emptied in place)
local function letGo(m) for k = #m.items, 1, -1 do m.items[k] = nil end end
options.roadReady = function(road) said[#said + 1] = 'road ' .. count(road); pack('road', road); letGo(road) end
options.sceneReady = function(scene) said[#said + 1] = 'scene ' .. count(scene); pack('scene', scene); letGo(scene); coroutine.yield(table.concat(said, ' ')) end
local co = coroutine.create(function(input)
  local road, scene, far, nav, grass = generator.build(input, i0, j0, options)
  pack('far', far); pack('grass', grass)
end)
-- (the first resume hands the cells over: the coroutine keeps no other way to them)
local ok, said = coroutine.resume(co, cells)
cells = nil
if not ok then error(said) end
return co, said
'''

HELD = '''
local co = ...
-- objects reachable from each local of the stopped build, the modules' own state left out
local seen = {}
local function seed(v, depth)
  if type(v) ~= 'table' or seen[v] or depth > 3 then return end
  seen[v] = true
  for _, x in pairs(v) do seed(x, depth + 1) end
end
for name, m in pairs(package.loaded) do seed(m, 0) end
local function walk(v)
  local tables, slots, cdata, bytes = 0, 0, 0, 0
  local stack = {v}
  while #stack > 0 do
    local x = stack[#stack]; stack[#stack] = nil
    local t = type(x)
    if (t == 'table' or t == 'function' or t == 'cdata' or t == 'string' or t == 'thread') and not seen[x] then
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
        for k = 1, 255 do local n, y = debug.getupvalue(x, k); if not n then break end; stack[#stack + 1] = y end
      elseif t == 'cdata' then cdata = cdata + 1
      elseif t == 'string' then bytes = bytes + #x end
    end
  end
  return tables, slots, cdata, bytes
end
local rows = {}
for level = 0, 60 do
  local info = debug.getinfo(co, level, 'Sln')
  if not info then break end
  for k = 1, 250 do
    local name, v = debug.getlocal(co, level, k)
    if not name then break end
    local tables, slots, cdata, bytes = walk(v)
    if tables + cdata > 200 then
      rows[#rows + 1] = {tables + slots + cdata, string.format('%-24s %s:%d %d tables %d slots %d cdata %.1f MB strings',
        name, (info.short_src or ''):match('[^/]*$'), info.currentline or 0, tables, slots, cdata, bytes / 1048576)}
    end
  end
  local f = info.func
  if f then
    for k = 1, 255 do
      local name, v = debug.getupvalue(f, k)
      if not name then break end
      local tables, slots, cdata, bytes = walk(v)
      if tables + cdata > 200 then
        rows[#rows + 1] = {tables + slots + cdata, string.format('^%-23s %s:%d %d tables %d slots %d cdata %.1f MB strings',
          name, (info.short_src or ''):match('[^/]*$'), info.currentline or 0, tables, slots, cdata, bytes / 1048576)}
      end
    end
  end
end
table.sort(rows, function(a, b) return a[1] > b[1] end)
-- the biggest of the build's own locals, field by field (walked afresh: what each field reaches)
local level1, names = {}, {}
for level = 0, 60 do
  local info = debug.getinfo(co, level, 'Sl')
  if not info then break end
  if (info.short_src or ''):match('generator') then
    for k = 1, 250 do
      local name, v = debug.getlocal(co, level, k)
      if not name then break end
      local key = name
      while level1[key] ~= nil do key = key .. "'" end
      level1[key] = v; names[#names + 1] = key
    end
    break
  end
end
for _, name in ipairs(names) do
  local v = name:match('^scene') or name:match('^roads') or name == 'roadManifest' or name == 'lists' or name == 'cells' or name == 'normalCache'
  v = v and level1[name]
  if type(v) == 'table' then
    seen = {}
    for m in pairs(package.loaded) do seed(package.loaded[m], 0) end
    local fields = {}
    for key, x in pairs(v) do
      local tables, slots, cdata = walk(x)
      if tables + cdata > 50 then fields[#fields + 1] = {tables + slots + cdata, string.format('%s.%s %d/%d/%d', name, tostring(key), tables, slots, cdata)} end
    end
    table.sort(fields, function(a, b) return a[1] > b[1] end)
    for k = 1, math.min(6, #fields) do rows[#rows + 1] = {-1, '      ' .. fields[k][2]} end
  end
end
local out = {}
for k = 1, math.min(14, #rows) do out[#out + 1] = rows[k][2] end
for k = 1, #rows do if rows[k][1] == -1 then out[#out + 1] = rows[k][2] end end
return out
'''

FINISH = '''
local generator, co = ...
local ok, said = generator.resumeBuild(co)
if not ok then error(said) end
return coroutine.status(co)
'''


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=3)
    p.add_argument('--held', action='store_true', help="list what the parked build's stack holds, by local")
    a = p.parse_args()
    lua, mods, _ = runtime(a.pack, True)
    load = lua.eval('function(source, name) return assert(load(source, "@" .. name))() end')
    lua.execute("mods.ffi = package.loaded.ffi or mods.ffi; mods.bit = package.loaded.bit")
    for name in ('cdae', 'collision', 'tileshapes'):
        lua.globals().mods[name] = load((LUA / f'{name}.lua').read_text(encoding='utf8'), f'{name}.lua')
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
    parked = []
    for k in range(a.tiles):
        di, dj = offsets[k % len(offsets)]
        t = time.perf_counter()
        co, said = lua.execute(START, native, generator, shapes, di, dj)
        built = (time.perf_counter() - t) * 1000
        parked.append(co)
        if a.held and len(parked) == 1:
            for row in lua.execute(HELD, co).values():
                print('   ', row)
        ms, mb = collect()
        print(f'{len(parked)} parked (tile {di},{dj}: {said}, {built:.0f} ms): heap after a full collection {mb:.0f} MB, the collection {ms:.0f} ms')
    while parked:
        co = parked.pop(0)
        t = time.perf_counter()
        status = lua.execute(FINISH, generator, co)
        built = (time.perf_counter() - t) * 1000
        co = None
        ms, mb = collect()
        print(f'one let go to its end ({status}, grass {built:.0f} ms), {len(parked)} parked: heap {mb:.0f} MB, the collection {ms:.0f} ms')


if __name__ == '__main__':
    main()
