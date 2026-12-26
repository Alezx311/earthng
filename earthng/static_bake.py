"""A small place of a pack as an ordinary BeamNG level: the generator's own tiles, frozen.

    python earthng/static_bake.py --pack earthng_ukraine.zip --planet out/mod/earthng_planet.zip
        --lat 50.4504 --lon 30.5245 --tiles 2 --name kyiv_centre --out out/static/kyiv_centre

PROTOTYPE (9.12.2026). The tiles are built by the game's code outside the game (bench_native.py's
LuaJIT): native.lua plans them, generator.lua builds them, tileshapes.lua packs each layer's
meshes into compiled shapes, exactly as a tile worker does. What the game would spawn frame by
frame is written here once, as the files of a level:

- a layer's shapes: TSStatic objects (a solid one collides, a quiet one is only drawn);
- the collision proxies (the ground's cells, the buildings' shells): shapes in materials that draw
  nothing, so the wheels meet what they meet in the game;
- trees, grass, street furniture: the level's Forest;
- water: WaterBlock objects;
- materials: the planet's definitions of the names the shapes use, with the planet's textures
  copied into the level; the materials of the stock levels whose models stand in it, by
  definition only (their textures stay in the player's game).

The level needs no Lua and no planet. `earthng.json` in it says where on Earth it is and what it
was made from, for a planet that wants to add its living layers.

Not here yet: traffic light lenses and night glow (they need Lua), rivers' own look, the engine's
grass, the far view, anything past the edge.
"""
import argparse
import json
import math
import re
import shutil
import sys
import time
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'earthng'))

TILE = 500
TRAILING = re.compile(r',(\s*[}\]])')
MATERIAL = re.compile(r'<material\b[^>]*\bname="([^"]+)"')
SCHEMA = 'earthng-static-v0'
# the game's own trace limits for GE Lua (lua/ge/main.lua): LuaJIT's defaults build a tile 3-4x slower
JIT = ('minstitch=10000000', 'maxtrace=10000', 'maxmcode=8192', 'maxside=25', 'hotexit=100')

BAKE = r'''
local native, shapes, wanted, outDir, frames, budget, grassWait = ...
local ffi = require('ffi')
pcall(ffi.cdef, [[void *fopen(const char *, const char *); size_t fwrite(const void *, size_t, size_t, void *); int fclose(void *);]])
local function writeFile(path, bytes)
  local f = ffi.C.fopen(path, 'wb')
  if f == nil then error('cannot write ' .. path) end
  if type(bytes) == 'table' then
    for k = 1, #bytes do ffi.C.fwrite(bytes[k], 1, #bytes[k], f) end
  else
    ffi.C.fwrite(bytes, 1, #bytes, f)
  end
  ffi.C.fclose(f)
end
-- the car meets the drawn files themselves and the proxies below: no cells to rebuild round a car
shapes.CELLS = nil
shapes.NEAR_PALETTE, shapes.PALETTE = false, false

local function num(v) return string.format('%.4f', tonumber(v) or 0) end
local function quote(s) return '"' .. tostring(s):gsub('[\\"]', '\\%0') .. '"' end
local function json(v)
  local t = type(v)
  if t == 'table' then
    local parts = {}
    if #v > 0 then
      for k = 1, #v do parts[k] = json(v[k]) end
      return '[' .. table.concat(parts, ',') .. ']'
    end
    for k, x in pairs(v) do
      if type(x) ~= 'function' and type(x) ~= 'cdata' and type(x) ~= 'userdata' then
        parts[#parts + 1] = quote(k) .. ':' .. json(x)
      end
    end
    return '{' .. table.concat(parts, ',') .. '}'
  elseif t == 'number' then return (v ~= v or v == math.huge or v == -math.huge) and '0' or string.format('%.6g', v)
  elseif t == 'boolean' then return tostring(v)
  elseif t == 'string' then return quote(v) end
  return 'null'
end

local out = {layers = {}, lines = {}, skipped = {}, files = 0, bytes = 0, triangles = 0, proxyTriangles = 0}
local function skip(what, n) out.skipped[what] = (out.skipped[what] or 0) + (n or 1) end
local function line(text) out.lines[#out.lines + 1] = text end

local function shapeLines(key, layer, m, kind)
  for _, it in ipairs(m.items) do
    if it.kind == 'shape' then
      line(table.concat({kind, key, layer, it.file, num(it.pos[1]), num(it.pos[2]), num(it.pos[3] or 0),
        it.solid and 1 or 0, it.triangles or 0, table.concat(it.mats or {}, ',')}, '\t'))
      out.files = out.files + 1
      if kind == 'proxy' then out.proxyTriangles = out.proxyTriangles + (it.triangles or 0)
      else out.triangles = out.triangles + (it.triangles or 0) end
    end
  end
end

local function take(key, layer)
  local m = native.manifest(key, layer)
  if type(m) ~= 'table' or type(m.items) ~= 'table' then return end
  local proxies, rest = {items = {}, key = key}, {}
  for _, it in ipairs(m.items) do
    if it.kind == 'proc' and it.proxy and it.meshes then
      -- what the car meets and nobody sees: the same meshes in materials that draw nothing
      it.proxy, it.cell, it.forceCollision = nil, nil, true
      for k = 1, #it.meshes do it.meshes[k].material = 'e2rx_' .. tostring(it.meshes[k].material or '') end
      proxies.items[#proxies.items + 1] = it
    elseif it.kind == 'proc' and (it.lens or it.night) then
      skip(it.lens and 'lens' or 'night')
    else
      rest[#rest + 1] = it
    end
  end
  for k = #m.items, 1, -1 do m.items[k] = nil end
  for k = 1, #rest do m.items[k] = rest[k] end
  m.key = key
  if layer ~= 'grass' then
    local stats = shapes.pack(m, layer,
      function(class) return string.format('%s/%s_%s_%s.cdae', outDir, key, layer, class) end, writeFile)
    if stats then out.bytes = out.bytes + stats.bytes end
    if #proxies.items > 0 then
      local ps = shapes.pack(proxies, layer,
        function(class) return string.format('%s/%s_%s_col_%s.cdae', outDir, key, layer, class) end, writeFile)
      if ps then out.bytes = out.bytes + ps.bytes end
      shapeLines(key, layer, proxies, 'proxy')
    end
  end
  shapeLines(key, layer, m, 'shape')
  for _, it in ipairs(m.items) do
    if it.kind == 'shape' then
      -- above
    elseif it.kind == 'proc' then
      skip('mesh left by the packer')
    elseif it.kind == 'water' or it.kind == 'river' or it.kind == 'ocean' then
      line('water\t' .. key .. '\t' .. json(it))
    elseif it.shape and type(it.pos) == 'table' then
      if it.fill or it.editorObject then skip(it.fill and 'fill' or 'editor')
      else
        local r, s = it.rot or {0, 0, 0, 1}, it.scale
        local sx, sy, sz = 1, 1, 1
        if type(s) == 'table' then sx, sy, sz = s[1] or 1, s[2] or 1, s[3] or 1 elseif s then sx, sy, sz = s, s, s end
        line(table.concat({'static', key, layer, it.shape, num(it.pos[1]), num(it.pos[2]), num(it.pos[3] or 0),
          string.format('%.6f', r[1] or 0), string.format('%.6f', r[2] or 0), string.format('%.6f', r[3] or 0),
          string.format('%.6f', r[4] or 1), num(sx), num(sy), num(sz), tostring(it.collision or ''),
          it.prop and 1 or 0}, '\t'))
      end
    else
      skip('kind ' .. tostring(it.kind))
    end
  end
  out.layers[#out.layers + 1] = key .. ':' .. layer
  native.release(key, layer)
end

local need = {}
for _, w in ipairs(wanted) do need[w.key] = {road = false, scene = false, grass = false} end
local ready, spawn
local function sweep(st)
  for _, pair in ipairs({{'road', st.stream.ready}, {'scene', st.stream.scenes}, {'grass', st.stream.grass or {}}}) do
    local layer = pair[1]
    for key in pairs(pair[2]) do
      local n = need[key]
      if n and not n[layer] then n[layer] = true; take(key, layer)
      elseif not n then native.manifest(key, layer); native.release(key, layer) end
    end
  end
  for _, pair in ipairs({{'far', st.stream.far or {}}, {'horizon', st.stream.horizon or {}}}) do
    for key in pairs(pair[2]) do native.manifest(key, pair[1]); native.release(key, pair[1]) end
  end
end
local f = 0
local function step()
  f = f + 1
  native.update(1 / 60, budget)
  local st = native.status()
  if st.job.state == 'error' then error(st.job.message) end
  if st.job.state == 'ready' and not ready then
    ready = f
    local p = st.job.manifest.spawn and st.job.manifest.spawn.pos
    if p then spawn = {p[1], p[2], p[3] or 0} end
  end
  if ready then sweep(st) end
  return st
end
while not ready and f < frames do step() end
for _, w in ipairs(wanted) do
  local n = need[w.key]
  native.pose({x = w.x, y = w.y, vx = 0, vy = 0, state = 'driving'})
  local sceneAt
  while f < frames do
    if n.road and n.scene then
      sceneAt = sceneAt or f
      if n.grass or f - sceneAt > grassWait then break end
    end
    step()
  end
end
out.frames, out.spawn = f, spawn
out.missing = {}
for _, w in ipairs(wanted) do
  local n = need[w.key]
  for _, layer in ipairs({'road', 'scene', 'grass'}) do
    if not n[layer] then out.missing[#out.missing + 1] = w.key .. ':' .. layer end
  end
end
out.text = table.concat(out.lines, '\n')
out.lines = nil
return out
'''


def stable_id(*parts):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'earthng-static/' + '/'.join(str(p) for p in parts)))


def rotation_matrix(q):
    """A quaternion (x, y, z, w) as the nine numbers a level file and a forest file hold: a yaw of
    t reads [cos, sin, 0, -sin, cos, 0, 0, 0, 1]."""
    x, y, z, w = q
    n = math.sqrt(x * x + y * y + z * z + w * w) or 1.0
    x, y, z, w = x / n, y / n, z / n, w / n
    r = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
         [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
         [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    return [round(r[row][col], 6) for col in range(3) for row in range(3)]


def tiles_round(x, y, count):
    """count x count tiles whose middle is nearest to the point."""
    def first(v):
        return (int(round(v / TILE)) if count % 2 == 0 else int(math.floor(v / TILE))) - count // 2
    i0, j0 = first(x), first(y)
    return [(i, j) for i in range(i0, i0 + count) for j in range(j0, j0 + count)]


def generate(pack, lat, lon, count, work, frames=60000, budget=50, grass_wait=300, emit=print):
    """Build the tiles and write their shapes into work. Returns the parsed result."""
    import bench_native
    lua, mods, _ = bench_native.runtime(str(pack), game_structs=True, kit=True, houses=True, terrain=True,
                                        game_modules=True, pins=True)
    lua.execute('jit.opt.start(' + ', '.join(repr(v) for v in JIT) + ')')
    native = mods['native']
    native.refresh()
    job = native.land(lua.table_from({'seq': 1, 'lat': lat, 'lon': lon}))
    if job.state == 'error':
        raise RuntimeError(job.message)
    x, y = native.localPoint(lat, lon)
    tiles = tiles_round(x, y, count)
    wanted = lua.table_from([lua.table_from({'key': f'{i}_{j}', 'x': (i + .5) * TILE, 'y': (j + .5) * TILE})
                             for i, j in tiles])
    work.mkdir(parents=True, exist_ok=True)
    shapes = lua.eval("require('ge/extensions/e2r/tileshapes')")
    run = lua.eval('function(src) return assert(load(src, "@static_bake")) end')(BAKE)
    started = time.perf_counter()
    res = run(native, shapes, wanted, str(work).replace('\\', '/'), frames, budget, grass_wait)
    out = {'tiles': tiles, 'point': (x, y), 'seconds': time.perf_counter() - started, 'frames': res.frames,
           'spawn': list(res.spawn.values()) if res.spawn else None, 'missing': list(res.missing.values()),
           'skipped': dict(res.skipped.items()), 'bytes': res.bytes, 'triangles': res.triangles,
           'proxyTriangles': res.proxyTriangles, 'shapes': [], 'proxies': [], 'statics': [], 'water': []}
    for row in (res.text or '').split('\n'):
        f = row.split('\t')
        if f[0] in ('shape', 'proxy'):
            out['shapes' if f[0] == 'shape' else 'proxies'].append({
                'tile': f[1], 'layer': f[2], 'file': Path(f[3]), 'pos': [float(v) for v in f[4:7]],
                'solid': f[7] == '1', 'triangles': int(float(f[8])), 'mats': [m for m in f[9].split(',') if m]})
        elif f[0] == 'static':
            out['statics'].append({'tile': f[1], 'layer': f[2], 'shape': f[3], 'pos': [float(v) for v in f[4:7]],
                                   'rot': [float(v) for v in f[7:11]], 'scale': [float(v) for v in f[11:14]],
                                   'collision': f[14], 'prop': f[15] == '1'})
        elif f[0] == 'water':
            out['water'].append(dict(json.loads(f[2]), tile=f[1]))
    emit(f"generated {len(tiles)} tiles in {out['seconds']:.0f} s ({out['frames']} frames): {len(out['shapes'])} shapes, "
         f"{len(out['proxies'])} proxy shapes, {len(out['statics'])} statics, {len(out['water'])} waters")
    return out


class Assets:
    """The planet's files and the stock game's material definitions a level needs."""

    def __init__(self, planet, game=None, level='static'):
        self.planet = zipfile.ZipFile(planet)
        self.names = set(self.planet.namelist())
        self.defs = json.loads(self.planet.read('earthng/planet/materials.json'))
        self.game = Path(game) if game else None
        self.level = level
        self.copied = {}          # path in the planet -> path in the level
        self.stock_zips = {}
        self.stock_folders = {}   # a stock folder -> the materials its files define
        self.stock_lower = {}     # a stock level -> its files by lowercase name
        self.warnings = []
        self.unresolved = set()   # names a stock model uses that the game itself does not define

    def texture(self, value):
        """A map's path as the level holds it: the planet's own files are copied, the game's stay."""
        if not isinstance(value, str) or not value.startswith('/'):
            return value
        inner = value[1:]
        source = inner if inner in self.names else None
        if source is None and inner.lower().endswith('.png') and inner[:-4] + '.dds' in self.names:
            source = inner[:-4] + '.dds'      # the game resolves a .png map to the .dds beside it
        if source is None:
            return value
        target = f'levels/{self.level}/art/planet/{inner}'
        self.copied[source] = target[:len(target) - len(inner)] + source
        return '/' + target

    def localised(self, definition):
        def walk(v):
            if isinstance(v, dict):
                return {k: walk(x) for k, x in v.items()}
            if isinstance(v, list):
                return [walk(x) for x in v]
            return self.texture(v)
        return walk(definition)

    def invisible(self, name):
        """A material that draws nothing and keeps the ground the wheels feel."""
        ground = (self.defs.get(name) or {}).get('groundType', 'ASPHALT')
        proxy = 'e2rx_' + name
        return {'name': proxy, 'mapTo': proxy, 'class': 'Material', 'version': 1.5, 'groundType': ground,
                'translucent': True, 'translucentBlendOp': 'LerpAlpha', 'translucentZWrite': False,
                'castShadows': False, 'Stages': [{'baseColorFactor': [0, 0, 0, 0], 'opacityFactor': 0}, {}, {}, {}]}

    def stock_level(self, level):
        """Every material a stock level defines, by the name a model maps to: {name: definition}."""
        if level not in self.stock_zips:
            path = self.game / 'content' / 'levels' / f'{level}.zip'
            index, shapes = {}, None
            if path.is_file():
                shapes = zipfile.ZipFile(path)
                for name in shapes.namelist():
                    if name.endswith('materials.json'):
                        try:
                            # (the game's reader takes a comma before a closing brace; json does not)
                            defs = json.loads(TRAILING.sub(r'\1', shapes.read(name).decode('utf8', 'replace')))
                        except ValueError:
                            self.warnings.append(f'unreadable {name}')
                            continue
                        folder = name.rsplit('/', 1)[0]
                        for key, definition in defs.items():
                            if isinstance(definition, dict):
                                index.setdefault(definition.get('mapTo') or key, definition)
                                index.setdefault(key, definition)
                                self.stock_folders.setdefault(folder, {})[definition.get('name') or key] = definition
            else:
                self.warnings.append(f'no stock level {level}')
            self.stock_zips[level] = (shapes, index)
        return self.stock_zips[level]

    def stock_materials(self, shape):
        """The definitions of the materials a stock level's model names: {name: definition}. A
        level's materials load only with that level, so a model borrowed from it draws orange
        without them; they are often defined a folder away from the model (a bench's wood among
        the buildings' materials), so they are found by name in the whole level."""
        parts = shape.strip('/').split('/')
        if len(parts) < 3 or parts[0] != 'levels' or self.game is None:
            return {}
        archive, index = self.stock_level(parts[1])
        if archive is None:
            return {}
        inner = shape.strip('/')
        # the files beside the model and above it, whole (the game's own levels load them so; a
        # tree's far card and its other detail levels name materials its Collada source does not)
        found = {}
        folder = inner.rsplit('/', 1)[0]
        while folder.count('/') >= 2:
            for key, definition in self.stock_folders.get(folder, {}).items():
                found.setdefault(key, definition)
            folder = folder.rsplit('/', 1)[0]
        lower = {n.lower(): n for n in archive.NameToInfo} if parts[1] not in self.stock_lower else self.stock_lower[parts[1]]
        self.stock_lower[parts[1]] = lower
        source = lower.get(inner.rsplit('.', 1)[0].lower() + '.dae')
        if source is None:
            self.warnings.append(f'no Collada source to read the materials of {shape}')
            return found
        text = archive.read(source).decode('utf8', 'replace')
        for name in set(MATERIAL.findall(text)):
            for candidate in (name, name.rsplit('-material', 1)[0]):
                if candidate in index:
                    found[index[candidate].get('name') or candidate] = index[candidate]
                    break
            else:
                self.unresolved.add(name)
        return found

    def shared_names(self, shape):
        """The materials a model of the game's shared folders names (/assets/meshes/..., from
        content/assets/meshes.zip), read from its Collada source."""
        parts = shape.strip('/').split('/')
        if len(parts) < 3 or parts[0] != 'assets' or self.game is None:
            return []
        key = 'assets/' + parts[1]
        if key not in self.stock_zips:
            path = self.game / 'content' / 'assets' / f'{parts[1]}.zip'
            archive = zipfile.ZipFile(path) if path.is_file() else None
            self.stock_zips[key] = (archive, {n.lower(): n for n in archive.NameToInfo} if archive else {})
        archive, lower = self.stock_zips[key]
        source = lower.get(shape.strip('/').rsplit('.', 1)[0].lower() + '.dae')
        if archive is None or source is None:
            return []
        return sorted(set(MATERIAL.findall(archive.read(source).decode('utf8', 'replace'))))

    def planet_materials(self, shape):
        """The material files beside one of the planet's own models, with their maps copied."""
        folder = shape.strip('/').rsplit('/', 1)[0] + '/'
        found = {}
        for name in self.names:
            if name.startswith(folder) and '/' not in name[len(folder):] and name.endswith('materials.json'):
                for key, definition in json.loads(self.planet.read(name)).items():
                    found[key] = self.localised(definition)
        return found


def write_level(result, assets, name, title, place, out, emit=print):
    """The level's files into out/levels/<name>. Returns a report."""
    import build_mod
    root = out / 'levels' / name
    if root.exists():
        shutil.rmtree(root)
    (root / 'art' / 'tiles').mkdir(parents=True)
    tiles = result['tiles']
    ox = (min(i for i, _ in tiles) + max(i for i, _ in tiles) + 1) / 2 * TILE
    oy = (min(j for _, j in tiles) + max(j for _, j in tiles) + 1) / 2 * TILE

    def local(pos):
        return [round(pos[0] - ox, 3), round(pos[1] - oy, 3), round(pos[2], 3)]

    materials, missing, objects = {}, set(), []
    for kind in ('shapes', 'proxies'):
        for shape in result[kind]:
            target = root / 'art' / 'tiles' / shape['file'].name
            shutil.move(str(shape['file']), target)
            for material in shape['mats']:
                if material in materials:
                    continue
                if material.startswith('e2rx_'):
                    materials[material] = assets.invisible(material[5:])
                elif material in assets.defs:
                    materials[material] = assets.localised(assets.defs[material])
                else:
                    missing.add(material)
            proxy = kind == 'proxies'
            solid = shape['solid'] or proxy
            objects.append({'class': 'TSStatic', '__parent': 'tiles', 'persistentId': stable_id(name, target.name),
                            'name': f"e2r_{target.stem}", 'shapeName': f'/levels/{name}/art/tiles/{target.name}',
                            'position': local(shape['pos']), 'collisionType': 'Visible Mesh Final' if solid else 'None',
                            'decalType': 'Visible Mesh Final' if solid and not proxy else 'None',
                            'useInstanceRenderData': True})
    # trees, grass and furniture: the Forest; a model stretched unevenly stays an object
    kinds, forest, loose, seen = {}, {}, 0, set()
    for item in result['statics']:
        shape = item['shape']
        if shape.strip('/') in assets.names or shape.startswith('/levels/e2r_world/'):
            inner = shape.strip('/')
            compiled = inner.rsplit('.', 1)[0] + '.cdae'
            # (a model may be there as its compiled shape alone, kyiv3d_cook.py: the game takes it for the .dae)
            if inner not in assets.names and compiled not in assets.names:
                assets.warnings.append(f'the planet has no {shape}')
                continue
            for key, definition in assets.planet_materials(shape).items():
                materials.setdefault(key, definition)
            for side in (inner, compiled):
                if side in assets.names:
                    assets.copied[side] = f'levels/{name}/art/planet/{side}'
            shape = f'/levels/{name}/art/planet/{inner}'
        elif shape not in seen:
            seen.add(shape)
            for key, definition in assets.stock_materials(shape).items():
                materials.setdefault(key, definition)
            # the game's shared models name materials the game defines nowhere (the tree library's
            # leaves): the planet's own definitions of them
            for key in assets.shared_names(shape):
                if key not in materials and key in assets.defs:
                    materials[key] = assets.localised(assets.defs[key])
        sx, sy, sz = item['scale']
        if abs(sx - sy) < 1e-3 and abs(sx - sz) < 1e-3:
            kind = kinds.get(shape)
            if kind is None:
                stem = Path(shape).stem.lower()
                kind = f'e2r_{stem}' if f'e2r_{stem}' not in forest else f'e2r_{stem}_{len(kinds)}'
                kinds[shape] = kind
                forest[kind] = {'shape': shape, 'lines': []}
            forest[kind]['lines'].append(json.dumps({'ctxid': 0, 'pos': local(item['pos']),
                                                     'rotationMatrix': rotation_matrix(item['rot']),
                                                     'scale': round(sx, 4), 'type': kind}))
        else:
            loose += 1
            objects.append({'class': 'TSStatic', '__parent': 'tiles', 'persistentId': stable_id(name, 'loose', loose),
                            'shapeName': shape, 'position': local(item['pos']),
                            'rotationMatrix': rotation_matrix(item['rot']), 'scale': [sx, sy, sz],
                            'collisionType': item['collision'] or 'Collision Mesh', 'decalType': 'None',
                            'useInstanceRenderData': True})
    waters = 0
    for water in result['water']:
        if water.get('kind') != 'water' or not isinstance(water.get('pos'), list):
            result['skipped'][f"water {water.get('kind')}"] = result['skipped'].get(f"water {water.get('kind')}", 0) + 1
            continue
        waters += 1
        scale = water.get('scale') or [10, 10, 8]
        objects.append({'class': 'WaterBlock', '__parent': 'tiles', 'persistentId': stable_id(name, 'water', waters),
                        'position': local(water['pos']), 'scale': scale,
                        'gridElementSize': water.get('grid') or max(2, min(16, min(scale[0], scale[1]) * .06)),
                        'fullReflect': False, 'rippleTex': '/core/art/water/ripple_nm.normal.dds',
                        'foamTex': '/core/art/water/foam_b.color.dds',
                        'depthGradientTex': '/core/art/water/depthcolor_ramp_b.png', 'cubemap': 'DefaultSkyCubemap'})
    for source, target in sorted(assets.copied.items()):
        path = out / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(assets.planet.read(source))
    (root / 'art' / 'main.materials.json').write_text(json.dumps(materials, indent=1, sort_keys=True), encoding='utf8')
    item_data = {kind: {'name': kind, 'internalName': kind, 'class': 'TSForestItemData',
                        'persistentId': stable_id(name, 'forest-type', kind), 'shapeFile': entry['shape'], 'radius': 1}
                 for kind, entry in forest.items()}
    (root / 'art' / 'forest').mkdir(parents=True)
    (root / 'art' / 'forest' / 'managedItemData.json').write_text(json.dumps(item_data, indent=1), encoding='utf8')
    (root / 'forest').mkdir()
    for kind, entry in forest.items():
        (root / 'forest' / f'{kind}.forest4.json').write_text('\n'.join(entry['lines']) + '\n', encoding='utf8')

    spawn = result['spawn'] or [ox, oy, 0]
    sky = []
    for obj in build_mod.SKY:
        obj = dict(obj, __parent='Sky', persistentId=stable_id(name, 'sky', obj['name']))
        if obj['class'] == 'TimeOfDay':
            # a mid-morning sun; the planet's own level starts at dawn
            obj.update(latitude=place[0], longitude=place[1], startTime=0.9, time=0.9)
        if obj['class'] == 'LevelInfo':
            obj.update(visibleDistance=4000)
        sky.append(obj)
    top = [{'class': 'SimGroup', '__parent': 'MissionGroup', 'name': 'Sky', 'persistentId': stable_id(name, 'Sky')},
           {'class': 'SimGroup', '__parent': 'MissionGroup', 'name': 'tiles', 'persistentId': stable_id(name, 'tiles')},
           {'class': 'SpawnSphere', '__parent': 'MissionGroup', 'name': 'spawn_default', 'dataBlock': 'SpawnSphereMarker',
            'persistentId': stable_id(name, 'spawn'), 'position': [round(spawn[0] - ox, 2), round(spawn[1] - oy, 2),
                                                                    round(spawn[2] + 0.8, 2)], 'radius': 2},
           {'class': 'Forest', '__parent': 'MissionGroup', 'name': 'theForest', 'persistentId': stable_id(name, 'forest'),
            'lodReflectScalar': 2}]
    main = root / 'main'
    (main / 'MissionGroup' / 'Sky').mkdir(parents=True)
    (main / 'MissionGroup' / 'tiles').mkdir()
    (main / 'items.level.json').write_text(json.dumps({'class': 'SimGroup', 'name': 'MissionGroup',
                                                       'persistentId': stable_id(name, 'MissionGroup')}) + '\n', encoding='utf8')
    (main / 'MissionGroup' / 'items.level.json').write_text(''.join(json.dumps(o) + '\n' for o in top), encoding='utf8')
    (main / 'MissionGroup' / 'Sky' / 'items.level.json').write_text(''.join(json.dumps(o) + '\n' for o in sky), encoding='utf8')
    (main / 'MissionGroup' / 'tiles' / 'items.level.json').write_text(''.join(json.dumps(o) + '\n' for o in objects),
                                                                      encoding='utf8')
    side = max(i for i, _ in tiles) - min(i for i, _ in tiles) + 1
    (root / 'info.json').write_text(json.dumps({
        'title': title, 'authors': 'EarthNG', 'description': f'{title}: a part of the EarthNG world as a level. '
        'Map data © OpenStreetMap contributors.', 'defaultSpawnPointName': 'spawn_default',
        'size': [side * TILE, side * TILE], 'previews': ['preview.jpg'],
        'spawnPoints': [{'name': title, 'objectname': 'spawn_default', 'preview': 'preview.jpg'}]},
        ensure_ascii=False, indent=2), encoding='utf8')
    (root / 'preview.jpg').write_bytes(build_mod.preview())
    (root / 'earthng.json').write_text(json.dumps({
        'schema': SCHEMA, 'lat': place[0], 'lon': place[1], 'origin': [ox, oy], 'tile': TILE,
        'tiles': [list(t) for t in tiles]}, indent=1), encoding='utf8')
    instances = sum(len(e['lines']) for e in forest.values())
    emit(f'level {name}: {len(objects)} objects, {instances} forest items of {len(forest)} kinds, '
         f'{len(materials)} materials, {len(assets.copied)} planet files copied')
    return {'objects': len(objects), 'forest': instances, 'forestKinds': len(forest), 'materials': len(materials),
            'missingMaterials': sorted(missing), 'planetFiles': len(assets.copied), 'waters': waters, 'loose': loose,
            'warnings': sorted(set(assets.warnings)), 'stockUndefined': sorted(assets.unresolved)}


def pack_zip(out, name):
    """The level folder as a mod zip. Returns its path."""
    target = out / f'earthng_static_{name}.zip'
    stored = {'.png', '.dds', '.jpg', '.cdae'}
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted((out / 'levels').rglob('*')):
            if path.is_file():
                arc = path.relative_to(out).as_posix()
                how = zipfile.ZIP_STORED if path.suffix.lower() in stored - {'.cdae'} else zipfile.ZIP_DEFLATED
                archive.write(path, arc, compress_type=how)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--pack', type=Path, required=True)
    parser.add_argument('--planet', type=Path, default=ROOT / 'out' / 'mod' / 'earthng_planet.zip')
    parser.add_argument('--lat', type=float, required=True)
    parser.add_argument('--lon', type=float, required=True)
    parser.add_argument('--tiles', type=int, default=2, help='the side of the square in 500 m tiles')
    parser.add_argument('--name', required=True, help='the level folder: letters, digits, _')
    parser.add_argument('--title')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--game', type=Path, help="the game's install folder (stock levels' materials)")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding='utf8')
    if not args.name.replace('_', '').isalnum() or args.name != args.name.lower():
        parser.error('--name: lowercase letters, digits and _')
    game = args.game
    if game is None:
        from fast_art import game_dir
        game = game_dir()
    started = time.perf_counter()
    result = generate(args.pack, args.lat, args.lon, args.tiles, args.out / 'work')
    assets = Assets(args.planet, game, args.name)
    report = write_level(result, assets, args.name, args.title or args.name, (args.lat, args.lon), args.out)
    archive = pack_zip(args.out, args.name)
    shutil.rmtree(args.out / 'work', ignore_errors=True)
    folder = sum(p.stat().st_size for p in (args.out / 'levels').rglob('*') if p.is_file())
    level = args.out / 'levels' / args.name

    def megabytes(path):
        return round(sum(p.stat().st_size for p in path.rglob('*') if p.is_file()) / 1e6, 1)
    report['sizeMB'] = {'tiles': megabytes(level / 'art' / 'tiles'), 'planetArt': megabytes(level / 'art' / 'planet'),
                        'forest': megabytes(level / 'forest')}
    report.update(tiles=len(result['tiles']), km2=len(result['tiles']) * TILE * TILE / 1e6,
                  triangles=result['triangles'], proxyTriangles=result['proxyTriangles'],
                  shapeFiles=len(result['shapes']) + len(result['proxies']), skipped=result['skipped'],
                  notBuilt=result['missing'], generateSeconds=round(result['seconds'], 1),
                  seconds=round(time.perf_counter() - started, 1), folderMB=round(folder / 1e6, 1),
                  zipMB=round(archive.stat().st_size / 1e6, 1), zip=str(archive))
    (args.out / 'report.json').write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf8')
    print(json.dumps(report, indent=1, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
