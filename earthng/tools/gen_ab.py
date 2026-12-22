"""Does a generator change keep its output? generator.build of the same tiles by two generator.lua
sources, every layer compared by a hash of its tables (keys sorted, numbers to 12 digits).

  gen_ab.py --pack <zip> --lat .. --lon .. [--tiles 3] [--first 0] [--old git:HEAD] [--new <file>]

--old: git:<rev> (generator.lua at that revision) or a file; --new: a file, the working tree's by
default. Tiles: the 3 x 3 round the landing's tile, row by row from its south-west, --first on.
Each tile and each source is built in a process of its own, JIT off: lupa's LuaJIT crashes now
and then on a second build in one VM, at its exit, and at random with the options of the engine's
ground (groundReady, woodFloor), which are left out: each try is repeated up to four times, and the
collector is stopped in the child (a full collection after the build was what crashed). require
finds the game's modules (biome, flora, shore, kit, houses, terrain ..., bench_native game_modules). So the
land grid of the engine's block is not compared; check such a change on its own. Both sources are loaded fresh (the module native.land used keeps state from the
landing, and its tile then differs from a fresh one's)."""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads

ROOT = Path(__file__).resolve().parents[2]
GENERATOR = ROOT / 'mod/lua/ge/extensions/e2r/generator.lua'

RUN = r'''
local native, gen, i, j, feed = ...
local function upvalue(f, name)
  for k = 1, 200 do local n, v = debug.getupvalue(f, k); if not n then return end; if n == name then return v end end
end
local active = upvalue(native.update, 'active')
local d = active.region.data
local loadCell = upvalue(upvalue(native.update, 'buildTile'), 'loadCell')
local function run(fn)
  local co = coroutine.create(fn)
  while true do
    local ok, a1, a2, a3, a4, a5 = coroutine.resume(co)
    if not ok then error(a1) end
    if coroutine.status(co) == 'dead' then return a1, a2, a3, a4, a5 end
  end
end
-- (4.12) no collector in the child: lupa's LuaJIT crashed in a full collection after the build
-- (research: a full collect there crashed every time on Manhattan with the game's modules, a
-- stopped one dumped the tile); one tile's garbage fits in memory
collectgarbage('stop')
local s = d.cellSize
local cells = {}
for ci = math.floor((i * 500 - 40) / s), math.ceil(((i + 1) * 500 + 40) / s) - 1 do
  for cj = math.floor((j * 500 - 40) / s), math.ceil(((j + 1) * 500 + 40) / s) - 1 do
    local c = run(function() return loadCell(ci .. '_' .. cj, ci, cj, {i * 500, j * 500, (i + 1) * 500, (j + 1) * 500}) end)
    if c then cells[#cells + 1] = c end
  end
end
local road, scene, far, nav, grass = run(function() return gen.build(cells, i, j, {tileSize = 500, pause = function() end,
  seaLevel = d.seaLevel, look = d.look, groundBlock = true, houseArt = true, ownArt = true}) end)
-- the text goes to Python's hash in chunks; bytes past 127 written as #n; (lupa decodes strings)
local HIGH = '[' .. string.char(128) .. '-' .. string.char(255) .. ']'
local function esc(ch) return '#' .. ch:byte() .. ';' end
local buf, nbuf, total, ids = {}, 0, 0, 0
local function flush()
  if nbuf > 0 then
    local c = table.concat(buf, '', 1, nbuf)
    total, nbuf = total + #c, 0
    feed((c:gsub(HIGH, esc)))
  end
end
local function put(piece)
  nbuf = nbuf + 1; buf[nbuf] = piece
  if nbuf >= 8192 then flush() end
end
local function less(x, y)
  local tx, ty = type(x), type(y)
  if tx ~= ty then return tx < ty end
  if tx == 'number' or tx == 'string' then return x < y end
  return tostring(x) < tostring(y)
end
-- {k=v,...} with the keys sorted, a table seen before as @n; by a stack of its own, not recursion
-- (a long chain of tables in the output crashed lupa's LuaJIT)
local function dump(root, seen)
  local frames, depth = {}, 0
  local function visit(v)
    local t = type(v)
    if t == 'number' then put(string.format('%.12g', v)); return false end
    if t ~= 'table' then
      if t == 'function' or t == 'userdata' or t == 'thread' or t == 'cdata' then put(t) else put(tostring(v)) end
      return false
    end
    if seen[v] then put('@' .. seen[v]); return false end
    ids = ids + 1
    seen[v] = ids
    local keys = {}
    for k in pairs(v) do keys[#keys + 1] = k end
    table.sort(keys, less)
    put('{')
    depth = depth + 1
    frames[depth] = {v, keys, 0}
    return true
  end
  visit(root)
  while depth > 0 do
    local f = frames[depth]
    local i, keys = f[3] + 1, f[2]
    if i > #keys then
      put('}')
      frames[depth], depth = nil, depth - 1
      if depth > 0 then put(',') end
    else
      f[3] = i
      put(tostring(keys[i])); put('=')
      if not visit(f[1][keys[i]]) then put(',') end
    end
  end
end
local sizes = {}
for _, pair in ipairs({{'road', road}, {'scene', scene}, {'far', far}, {'nav', nav}, {'grass', grass}}) do
  total, ids = 0, 0
  feed(nil, pair[1])
  dump(pair[2], {})
  flush()
  sizes[#sizes + 1] = pair[1] .. '=' .. total
end
return table.concat(sizes, ' ')
'''


def child(a):
    sys.path.insert(0, str(ROOT / 'earthng'))
    import bench_native
    if a.source.startswith('git:'):
        src = subprocess.run(['git', '-C', str(ROOT), 'show', a.source[4:] + ':mod/lua/ge/extensions/e2r/generator.lua'],
                             capture_output=True, check=True).stdout.decode('utf8')
    else:
        src = Path(a.source).read_text(encoding='utf8')
    lua, mods, _ = bench_native.runtime(a.pack, houses=True, terrain=True, game_modules=True)
    lua.execute('jit.off()')
    gen = lua.eval('function(source) return assert(load(source, "@generator.lua"))() end')(src)
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': a.lat, 'lon': a.lon}))
    if job.state == 'error':
        sys.exit(job.message)
    land = lua.eval('function(native) local n,v; for k=1,200 do n,v=debug.getupvalue(native.update,k); if n=="active" then return v.landing.x, v.landing.y end end end')(native)
    i0, j0 = int(land[0] // 500), int(land[1] // 500)
    i, j = i0 + (a.tile % 3) - 1, j0 + a.tile // 3 - 1
    hashes, order = {}, []

    def feed(chunk, layer=None):
        if layer is not None:
            hashes[layer] = hashlib.md5()
            order.append(layer)
        else:
            hashes[order[-1]].update(chunk.encode('utf8'))
    sizes = lua.execute(RUN, native, gen, i, j, feed)
    print(json.dumps({'tile': f'{i}_{j}', 'hash': {k: hashes[k].hexdigest()[:12] for k in order}, 'sizes': sizes}), flush=True)


def build(a, source, tile):
    for _ in range(4):
        r = subprocess.run([sys.executable, __file__, '--child', '--source', source, '--tile', str(tile),
                            '--pack', str(a.pack), '--lat', str(a.lat), '--lon', str(a.lon)],
                           capture_output=True, text=True, timeout=900)
        for line in r.stdout.splitlines():
            if line.startswith('{'):
                return json.loads(line)
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--lat', type=float, required=True)
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--tiles', type=int, default=3)
    p.add_argument('--first', type=int, default=0)
    p.add_argument('--old', default='git:HEAD')
    p.add_argument('--new', default=str(GENERATOR))
    p.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    p.add_argument('--source', help=argparse.SUPPRESS)
    p.add_argument('--tile', type=int, default=0, help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.child:
        return child(a)
    same = 0
    for tile in range(a.first, a.first + a.tiles):
        old, new = build(a, a.old, tile), build(a, a.new, tile)
        if old is None or new is None:
            print(f'tile {tile}: failed (old {old is not None}, new {new is not None})')
        elif old['hash'] == new['hash']:
            same += 1
            print(f'tile {old["tile"]}: same ({old["sizes"]})')
        else:
            print(f'tile {old["tile"]}: DIFFERENT')
            for k in old['hash']:
                mark = '' if old['hash'][k] == new['hash'].get(k) else '  <--'
                print(f'  {k}: {old["hash"][k]} -> {new["hash"].get(k)}{mark}')
            print(f'  sizes {old["sizes"]} -> {new["sizes"]}')
    print(f'same {same}/{a.tiles}')
    return 0 if same == a.tiles else 1


if __name__ == '__main__':
    sys.exit(main())
