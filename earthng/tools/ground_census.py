"""Ground census: what the engine's block holds on a pack's real tiles, square by square, outside the game.

  python earthng/tools/ground_census.py --pack PACK.zip --planet earthng_planet.zip --at LAT LON [--tiles 4]
      [--lua DIR] [--set key=value ...] [--label A] [--out census.json]

Builds the near tiles round a point the way a worker does for the real pack with the engine's ground
(options.groundBlock, terrainDetail, turf, woodFloor, aridLawn; relief 200 % as the player's default),
unpacks each tile's grid (road.ground: heights, layers -> codes -> turf.lua layerOf, holes, relief8)
and, through options.gridProbe, asks at every sample what three parts of the generator decide there:

  height   VEG.fine.groupAt: the kind of ground whose relief the square takes (and the other one
           where two meet, with its share)
  surface  surfaceKind: the drawn surface (the far tile's land, the bare layer's choice)
  layer    the block's layer: what is drawn (turf_art LAND's stock detail) and what the wheel feels
           (its groundmodelName)

Squares are counted once (a tile's last row and column belong to its neighbour). Reported: the
layers' shares, the sources (the cover's kind and its source tag), the conflicts between the three
decisions (the same point given a meadow's tussocks and a scree's gravel, a white surface on DIRT),
the relief (rms, the most, the bands at 4/8/16 m, the samples clipped at relief8's +-2.54 m), time
and memory. A count of what the generator built; it does not say how it looks.

--lua: the mod/lua folder to build with (a fixed copy of a commit for an A/B, `git archive`).
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import sys
import tempfile
import time
import zipfile

import numpy as np
from lupa.luajit21 import LuaRuntime

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import road_quality as rq
import turf_art

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua'

# the block's layers (turf.lua M.LAYERS order): name, ground model, the stock detail it draws
LAYERS = [(name, ground, turf_art.LAND[name[len('e2rTurf'):]][0]) for name, ground in turf_art.LAYERS]
GRASSY = {'grass', 'upland', 'alp', 'prairie', 'scrub', 'savanna', 'medit'}
# what a layer is, for the conflicts: a lawn's, a wood floor's, a bare ground's
LAWN_LAYERS = {'e2rTurfGrass', 'e2rTurfLush', 'e2rTurfDry', 'e2rTurfCrop', 'e2rTurfVerge'}
ROCK_LAYERS = {'e2rTurfRock', 'e2rTurfRocky', 'e2rTurfScree'}
# the surfaces a layer should be (surfaceKind -> the layers that draw it)
SURFACE_LAYER = {'scree': {'e2rTurfScree', 'e2rTurfRocky', 'e2rTurfRock'}, 'bare_rock': {'e2rTurfRock', 'e2rTurfRocky', 'e2rTurfScree'},
                 'beach': {'e2rTurfSand'}, 'dune': {'e2rTurfSand'}, 'sand': {'e2rTurfSand'}, 'desert': {'e2rTurfSand'},
                 'mud': {'e2rTurfMud'}, 'wetland': {'e2rTurfMud'}, 'marsh': {'e2rTurfMud'}}
WHITE = {'snow', 'snow_edge', 'glacier'}

BUILD = '''
local generator, cellformat, data, slots, i, j, size, cellSize, options = ...
local x0, y0 = i * size, j * size
local cells, seen = {}, {}
local function add(ci, cj)
  local key = ci .. '_' .. cj
  local range = not seen[key] and slots(ci, cj)
  if range then
    seen[key] = true
    cells[#cells + 1] = cellformat.cell(data(ci, cj), range[1], range[2], ci * cellSize, cj * cellSize,
      {ci * cellSize, cj * cellSize, (ci + 1) * cellSize, (cj + 1) * cellSize}, nil, {x0, y0, x0 + size, y0 + size})
  end
end
-- the tile's own cells first (native.lua buildTile): an area is clipped to each cell it lies in,
-- 100 m past it, under the one id, and the generator keeps the first copy it reads (collect); a
-- neighbour's copy first cut a tile's heath at the neighbour's edge (16.12)
for ci = math.floor(x0 / cellSize), math.ceil((x0 + size) / cellSize) - 1 do
  for cj = math.floor(y0 / cellSize), math.ceil((y0 + size) / cellSize) - 1 do add(ci, cj) end
end
for ci = math.floor((x0 - 40) / cellSize), math.ceil((x0 + size + 40) / cellSize) - 1 do
  for cj = math.floor((y0 - 40) / cellSize), math.ceil((y0 + size + 40) / cellSize) - 1 do add(ci, cj) end
end
if #cells == 0 then return nil end
collectgarbage('collect'); collectgarbage('stop')
local kb0 = collectgarbage('count')
local t0 = os.clock()
local road, scene = generator.build(cells, i, j, options)
local ms = (os.clock() - t0) * 1000
local kb = collectgarbage('count') - kb0
collectgarbage('restart')
local plants = {}
for _, manifest in ipairs({road, scene}) do
  for _, item in ipairs(manifest and manifest.items or {}) do
    if item.kind == 'static' and item.pos then
      local shape = item.shape or item.name
      local name = type(shape) == 'string' and shape:match('([^/]+)$') or '?'
      plants[name] = (plants[name] or 0) + 1
    end
  end
end
return road and road.ground, ms, kb, plants
'''

# the probe: one record per sample (every `every`-th each way), into a flat table of strings
PROBE = '''
local generator, every, out = ...
local F = generator.FINE
local n = 0
return function(o, x, y, z, code, rel, at, R)
  n = n + 1
  local gx, gy = math.floor(x / 2 + .5), math.floor(y / 2 + .5)
  if gx % every ~= 0 or gy % every ~= 0 then return end
  local kind, where = o.cover(x, y)
  local source = where and where.tags and (where.tags.source or where.tags['source:landcover']) or ''
  if source ~= '' then source = source:find('worldcover', 1, true) and 'worldcover' or 'osm:' .. source:sub(1, 12) end
  if where and source == '' then source = 'osm' end
  local surface = o.surfaceKind(x, y)
  local group, other, share = '', '', 0
  local slope = -1
  if o.fine then
    local g, ot, sh = F.groupAt(o.fine, x, y, z - rel, kind)
    group, other, share = g or '', ot or '', sh or 0
    slope = F.slope(o.fine, x, y)
    -- (options.groundForm) the stone's share this sample's relief took (groundrule.lua): from half
    -- on the relief is the rock's
    local st = o.fine.stone
    if st and st >= .5 and group ~= 'rock' then group, other, share = 'rock', group, 1 - st end
  end
  local asphalt = R.asphalt[at]
  local calm = o.fine and o.fine.calmForms and '1' or '0'
  -- the place's description (site.lua) where the real pack reads one: its rock and debris
  -- (a field an older generator's lattice lacks reads -1)
  local site = o.bio and o.bio.site
  local function sv(name)
    if not site then return -1 end
    local ok, v = pcall(site, x, y, name)
    return ok and v or -1
  end
  local rock, debris, sslope, near, wall = sv('rock'), sv('debris'), sv('slope'), sv('near'), sv('scarp')
  -- metres over the climate's tree line (nil line: -9999)
  local over = -9999
  if o.bio and o.bio.lineAt then
    local ok, line = pcall(o.bio.lineAt, x, y)
    if ok and line then over = z - (o.bio.sea or 0) - line end
  end
  out[#out + 1] = table.concat({x, y, code, rel, kind or '', source, surface or '', group, other,
    string.format('%.2f', share), string.format('%.1f', slope), string.format('%.1f', asphalt), calm,
    string.format('%.2f', rock), string.format('%.2f', debris), string.format('%.1f', sslope),
    string.format('%.1f', near), string.format('%.1f', wall), string.format('%.0f', over)}, '|')
end
'''


def unpack(grid):
    n = int(grid.n)
    h = np.frombuffer(bytes(grid.heights, 'latin-1') if isinstance(grid.heights, str) else grid.heights, '<u2').reshape(n, n)
    lay = np.frombuffer(bytes(grid.layers, 'latin-1') if isinstance(grid.layers, str) else grid.layers, 'u1').reshape(n, n)
    rel = np.frombuffer(bytes(grid.relief8, 'latin-1') if isinstance(grid.relief8, str) else grid.relief8, 'i1').reshape(n, n)
    codes = [int(grid.codes[k + 1]) for k in range(len(grid.codes))]
    z = float(grid.base) + h.astype(float) * float(grid.range) / 65535
    return n, z, lay, rel.astype(float) * float(grid.relief), codes, int(grid.hole)


def bands(rel, hole):
    """Mean |relief - its mean over w squares| for w = 2, 4, 8 squares (4, 8, 16 m), on the holes' 0."""
    out = {}
    r = np.where(hole, 0.0, rel)
    for metres, w in ((4, 2), (8, 4), (16, 8)):
        k = np.ones(w) / w
        blur = np.apply_along_axis(lambda v: np.convolve(v, k, mode='same'), 0, r)
        blur = np.apply_along_axis(lambda v: np.convolve(v, k, mode='same'), 1, blur)
        out[metres] = float(np.abs(r - blur)[~hole].mean()) if (~hole).any() else 0.0
    return out


def main():
    # a pack's names (Provence's accents) on a Windows console: the result is UTF-8, not cp1251
    sys.stdout.reconfigure(encoding='utf-8')
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, required=True)
    p.add_argument('--planet', type=Path, required=True, help='a planet zip (its climate grid)')
    p.add_argument('--at', type=float, nargs=2, required=True, metavar=('LAT', 'LON'))
    p.add_argument('--tiles', type=int, default=4, help='a square of n x n tiles round the point')
    p.add_argument('--quality', type=int, default=100)
    p.add_argument('--lua', type=Path, default=LUA, help='the mod/lua folder (a fixed copy for an A/B)')
    p.add_argument('--set', action='append', default=[], metavar='KEY=VALUE', help='an option (JSON value)')
    p.add_argument('--every', type=int, default=2, help='probe every n-th sample each way')
    p.add_argument('--demfix', type=Path, nargs='*', default=[],
                   help='local DEM patches (demfix.lua: earthng/demfix/<name>.json beside its .bin), as the game mounts them')
    p.add_argument('--groundcolour', type=Path, help='a measured ground colour mod (earthng/tools/bare_colour.py zip)')
    p.add_argument('--label', default='')
    p.add_argument('--out', type=Path)
    p.add_argument('--map', type=Path, help='a PNG of the layers (1 px a square, the point marked)')
    p.add_argument('--dump', type=float, nargs=4, metavar=('X0', 'Y0', 'X1', 'Y1'),
                   help='write the probe records in this window (m east/north of the point) to --out + .dump')
    p.add_argument('--heights', type=Path, help='an .npz of each tile\'s block heights (z, x0, y0, step) and the point')
    p.add_argument('--spots', action='store_true',
                   help="the nearest square of each layer and of each lawn/stone edge, as lat/lon (camera, probe)")
    a = p.parse_args()

    import pack_read
    reader = pack_read.PackReader(a.pack)
    region = reader.region_at(*a.at)
    pack = rq.Pack(a.pack, region.id)
    x, y = region.to_frame(*a.at)

    tmp = tempfile.TemporaryDirectory()
    climate = Path(tmp.name) / 'climate'
    climate.mkdir()
    with zipfile.ZipFile(a.planet) as z:
        for n in z.namelist():
            if n.startswith('earthng/planet/climate/') and n.endswith('.bin'):
                (climate / Path(n).name).write_bytes(z.read(n))

    lua_root = a.lua.resolve()
    lua = LuaRuntime(unpack_returned_tuples=True, encoding='latin-1')
    lua.execute("jit.opt.start('minstitch=10000000', 'maxtrace=2000', 'maxmcode=4000')")
    lua.execute(f"package.path = '{lua_root.as_posix()}/?.lua;' .. package.path")
    lua.globals().jsonReadFile = lambda path: None
    if a.demfix or a.groundcolour:
        # the patch's header as the game's jsonReadFile gives it (its .bin is read by demfix.lua),
        # the measured ground colour's degrees (groundcolour.lua)
        def read_json(path):
            q = Path(path)
            return table(json.loads(q.read_text(encoding='utf8'))) if q.is_file() else None
        lua.globals().jsonReadFile = read_json
    gdir = None
    if a.groundcolour:
        gdir = Path(tmp.name) / 'groundcolour'
        gdir.mkdir()
        with zipfile.ZipFile(a.groundcolour) as z:
            for n in z.namelist():
                if n.startswith('earthng/groundcolour/') and n.endswith('.json'):
                    (gdir / Path(n).name).write_bytes(z.read(n))
    biome = lua.eval('require')('ge/extensions/e2r/biome')
    biome.ROOT = climate.as_posix() + '/'
    biome.present = None
    gen = lua.eval('dofile')((lua_root / 'ge/extensions/e2r/generator.lua').as_posix())
    if gdir:
        lua.eval('require')('ge/extensions/e2r/groundcolour').DIR = gdir.as_posix() + '/'
    cellformat = lua.eval('require')('ge/extensions/e2r/cellformat')
    preset = lua.eval('dofile')((lua_root / 'ge/extensions/e2r/quality.lua').as_posix()).preset(a.quality)
    build = lua.eval('function(src) return assert(load(src, "@ground_census")) end')(BUILD)
    make_probe = lua.eval('function(src) return assert(load(src, "@ground_probe")) end')(PROBE)

    def table(v):
        if isinstance(v, dict):
            return lua.table_from({k: table(x) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return lua.table_from([table(x) for x in v])
        return v

    def data_(ci, cj):
        hit = pack.range(ci, cj)
        return hit and bytes(hit[0])

    def slots_(ci, cj):
        hit = pack.range(ci, cj)
        return hit and lua.table_from([hit[1][0] + 1, hit[1][1]])

    extra = {}
    for kv in a.set:
        k, _, v = kv.partition('=')
        extra[k] = json.loads(v)

    size, cell = int(pack.size), int(pack.cell)
    i0, j0 = math.floor(x / size) - a.tiles // 2, math.floor(y / size) - a.tiles // 2
    geo = pack.region.get('geo')
    layers = Counter()
    sources, triples, conflicts, physics = Counter(), Counter(), Counter(), Counter()
    rels, clipped, holes, squares, times, kbs = [], 0, 0, 0, [], []
    band_sum, plants_all, tall = Counter(), Counter(), Counter()
    dumped = []
    tiles = 0
    mosaic, origins = {}, {}
    heights = {'point': np.array([x, y])}
    for i in range(i0, i0 + a.tiles):
        for j in range(j0, j0 + a.tiles):
            out = lua.table()
            probe = make_probe(gen, a.every, out)
            opts = {'tileSize': size, 'seaLevel': pack.region.get('seaLevel', 20), 'latitude': a.at[0], 'geo': geo,
                    'pause': lua.eval('function() end'), 'realStyle': True, 'groundBlock': True, 'terrainDetail': True,
                    'groundPhysics': True, 'turf': True, 'woodFloor': True, 'aridLawn': True,
                    'reliefStrength': 2, 'reliefForms': 2, 'gridProbe': probe}
            for key in ('maxTrees', 'maxFarTrees', 'maxGrass', 'maxRocks', 'forestSpacing', 'groundSpacing', 'groundTrees'):
                opts[key] = preset[key]
            if a.demfix:
                opts['demFix'] = [p.resolve().as_posix() for p in a.demfix]
            opts.update(extra)
            res = build(gen, cellformat, data_, slots_, i, j, size, cell, table(opts))
            if res is None:
                continue
            grid, ms, kb, plants = res
            if grid is None:
                continue
            tiles += 1
            times.append(ms)
            kbs.append(kb)
            for k, v in plants.items():
                plants_all[k] += v
            n, z, lay, rel, codes, hole = unpack(grid)
            sq = lay[:-1, :-1]
            hole_mask = sq == hole
            names = np.full(sq.shape, -1, int)
            for idx in np.unique(sq):
                names[sq == idx] = -1 if int(idx) == hole else code_layer(lua, gen, codes[int(idx)])
            mosaic[(i, j)] = names
            if a.heights:
                heights[f'z_{i}_{j}'], heights[f'r_{i}_{j}'] = z, rel
                heights[f'o_{i}_{j}'] = np.array([float(grid.x0), float(grid.y0), float(grid.step)])
            origins[(i, j)] = (float(grid.x0), float(grid.y0))
            holes += int(hole_mask.sum())
            for idx, cnt in zip(*np.unique(sq[~hole_mask], return_counts=True)):
                layers[code_layer(lua, gen, codes[int(idx)])] += int(cnt)
            squares += int((~hole_mask).sum())
            r = rel[:-1, :-1]
            rels.append(r[~hole_mask])
            clipped += int((np.abs(np.rint(r / float(grid.relief))) > 127).sum())
            for m, v in bands(r, hole_mask).items():
                band_sum[m] += v
            x0, y0 = float(grid.x0), float(grid.y0)
            x1, y1 = x0 + float(grid.size), y0 + float(grid.size)
            for rec in out.values():
                sx, sy, code, rv, kind, source, surface, group, other, share, slope, asph, calm, srock, sdebris, sslope, snear, sscarp, sover = rec.split('|')
                sx, sy = float(sx), float(sy)
                if sx >= x1 or sy >= y1:
                    continue
                if a.dump and a.dump[0] <= sx - x <= a.dump[2] and a.dump[1] <= sy - y <= a.dump[3]:
                    name_ = 'hole' if int(code) == hole else LAYERS[code_layer(lua, gen, codes[int(code)])][0][7:]
                    dumped.append(f'{sx - x:.0f}|{sy - y:.0f}|' + rec + '|' + name_)
                code = int(code)
                if code == hole:
                    continue
                name, ground, detail = LAYERS[code_layer(lua, gen, codes[code])]
                sources[(kind, source)] += 1
                hgt = group + (f'+{other}' if other else '')
                triples[(hgt, surface, name)] += 1
                physics[(surface, ground)] += 1
                if abs(float(rv)) >= 2.0:
                    tall[(hgt, surface, name, kind)] += 1
                for c in conflicts_of(group, other, float(share), surface, name, ground, float(asph), calm == '1'):
                    conflicts[c] += 1
    total = sum(layers.values()) or 1
    probed = sum(sources.values()) or 1
    allrel = np.concatenate(rels) if rels else np.zeros(1)
    result = {
        'label': a.label, 'pack': a.pack.name, 'at': a.at, 'region': region.id, 'tiles': tiles, 'squares': squares,
        'holes': holes, 'lua': str(a.lua), 'options': extra,
        'demfix': ({k: int(v) for k, v in lua.eval('require')('ge/extensions/e2r/demfix').stats.items()}
                   if a.demfix else None),
        'layers': {LAYERS[k][0]: round(v / total, 4) for k, v in layers.most_common()},
        'physics': physics_shares(layers, total),
        'sources': {f'{k}|{s}': round(v / probed, 4) for (k, s), v in sources.most_common(14)},
        'decisions': [{'height': h, 'surface': s, 'layer': l, 'share': round(v / probed, 4)}
                      for (h, s, l), v in triples.most_common(24)],
        'conflicts': {k: round(v / probed, 4) for k, v in conflicts.most_common()},
        'surface_physics': {f'{s}|{g}': round(v / probed, 4) for (s, g), v in physics.most_common(16)},
        'relief': {'rms': round(float(np.sqrt((allrel ** 2).mean())), 3), 'most': round(float(np.abs(allrel).max()), 3),
                   'p99': round(float(np.percentile(np.abs(allrel), 99)), 3), 'clipped': clipped,
                   'bands': {m: round(v / max(1, tiles), 4) for m, v in band_sum.items()}},
        'tall': [{'height': h, 'surface': s, 'layer': l, 'cover': c, 'share': round(v / probed, 5)}
                 for (h, s, l, c), v in tall.most_common(8)],
        'ms_median': round(statistics.median(times)) if times else None, 'ms_sum': round(sum(times)),
        'kb_median': round(statistics.median(kbs)) if kbs else None,
        'plants': dict(plants_all.most_common(30)),
    }
    if a.spots and mosaic:
        result['spots'] = spots_of(mosaic, origins, x, y, region)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if a.heights:
        np.savez_compressed(a.heights, **heights)
    if a.map and mosaic:
        draw_map(a.map, mosaic, i0, j0, a.tiles, (x - i0 * size) / 2, (y - j0 * size) / 2)
    if a.dump and a.out:
        Path(str(a.out) + '.dump').write_text('\n'.join(dumped), encoding='utf8')
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding='utf8')


# a colour per layer of the map (turf.lua M.LAYERS order), the holes white
COLOURS = [(110, 92, 70), (96, 140, 60), (60, 120, 50), (170, 160, 90), (200, 180, 100), (50, 70, 40), (40, 60, 50),
           (140, 170, 90), (130, 130, 130), (150, 120, 95), (230, 210, 150), (80, 60, 45), (95, 95, 105), (180, 140, 100)]


def draw_map(path, mosaic, i0, j0, tiles, px, py):
    from PIL import Image, ImageDraw
    side = next(iter(mosaic.values())).shape[0]
    img = np.full((side * tiles, side * tiles, 3), 255, np.uint8)
    for (i, j), names in mosaic.items():
        rgb = np.full(names.shape + (3,), 255, np.uint8)
        for k, c in enumerate(COLOURS):
            rgb[names == k] = c
        # rows are north-up: the grid's row 0 is south
        r0 = (tiles - 1 - (j - j0)) * side
        c0 = (i - i0) * side
        img[r0:r0 + side, c0:c0 + side] = rgb[::-1]
    im = Image.fromarray(img)
    d = ImageDraw.Draw(im)
    cy = side * tiles - py
    d.ellipse([px - 5, cy - 5, px + 5, cy + 5], outline=(255, 0, 0), width=2)
    legend = Image.new('RGB', (im.width, 18 * 7), (255, 255, 255))
    dl = ImageDraw.Draw(legend)
    for k, (name, ground, detail) in enumerate(LAYERS):
        x, y = (k % 2) * im.width // 2 + 4, (k // 2) * 18 + 2
        dl.rectangle([x, y, x + 14, y + 14], fill=COLOURS[k])
        dl.text((x + 20, y + 2), f'{name[7:]} {ground}', fill=(0, 0, 0))
    out = Image.new('RGB', (im.width, im.height + legend.height), (255, 255, 255))
    out.paste(im, (0, 0))
    out.paste(legend, (0, im.height))
    path.parent.mkdir(parents=True, exist_ok=True)
    out.save(path)


def spots_of(mosaic, origins, x, y, region, near=8.0):
    """The nearest square (centre, lat/lon) of each layer at least `near` m from the point, and of each
    edge between a lawn layer and a stone one (two squares apart), for a camera or the contact probe."""
    best, edges = {}, {}
    lawn = {k for k, l in enumerate(LAYERS) if l[0] in LAWN_LAYERS}
    stone = {k for k, l in enumerate(LAYERS) if l[0] in ROCK_LAYERS}
    for key, names in mosaic.items():
        x0, y0 = origins[key]
        ny, nx = names.shape
        yy, xx = np.mgrid[0:ny, 0:nx]
        cx, cy = x0 + xx * 2 + 1, y0 + yy * 2 + 1
        d = np.hypot(cx - x, cy - y)
        far = d >= near
        for k in np.unique(names):
            if k < 0:
                continue
            m = (names == k) & far
            if m.any():
                at = np.argmin(np.where(m, d, np.inf))
                dist = float(d.flat[at])
                if k not in best or dist < best[k][0]:
                    best[k] = (dist, float(cx.flat[at]), float(cy.flat[at]))
        # an edge: a lawn square with a stone one two squares east or north
        for dy, dx in ((0, 2), (2, 0)):
            a = names[:ny - dy, :nx - dx]
            b = names[dy:, dx:]
            for la in lawn:
                for st in stone:
                    m = (((a == la) & (b == st)) | ((a == st) & (b == la))) & far[:ny - dy, :nx - dx]
                    if not m.any():
                        continue
                    dd = np.where(m, d[:ny - dy, :nx - dx], np.inf)
                    at = np.argmin(dd)
                    dist = float(dd.flat[at])
                    tag = f'{LAYERS[la][0][7:]}|{LAYERS[st][0][7:]}'
                    if tag not in edges or dist < edges[tag][0]:
                        edges[tag] = (dist, float(cx[:ny - dy, :nx - dx].flat[at]) + dx, float(cy[:ny - dy, :nx - dx].flat[at]) + dy)
    out = {}
    for k, (dist, px, py) in sorted(best.items()):
        lat, lon = region.to_geo(px, py)
        out[LAYERS[k][0][7:]] = {'m': round(dist), 'lat': round(lat, 6), 'lon': round(lon, 6)}
    for tag, (dist, px, py) in sorted(edges.items(), key=lambda kv: kv[1][0]):
        lat, lon = region.to_geo(px, py)
        out['edge ' + tag] = {'m': round(dist), 'lat': round(lat, 6), 'lon': round(lon, 6)}
    return out


_LAYER_OF = {}


def code_layer(lua, gen, flag):
    """turf.lua layerOf for a flag (the planet's full set of layers)."""
    if flag not in _LAYER_OF:
        turf = _turf(lua)
        _LAYER_OF[flag] = int(turf.layerOf(flag))
    return _LAYER_OF[flag]


_TURF = []


def _turf(lua):
    if not _TURF:
        lua.execute("e2r_turf_census = nil")
        _TURF.append(lua.eval("(function() local ok, t = pcall(require, 'ge/extensions/e2r/turf') return ok and t or nil end)()"))
        if _TURF[0] is None:
            raise SystemExit('turf.lua does not load outside the game')
    return _TURF[0]


def conflicts_of(group, other, share, surface, layer, ground, asphalt, calm=False):
    """The disagreements of a sample's three decisions (names for the report)."""
    out = []
    grassy = group in GRASSY or (other in GRASSY and share > .5)
    if grassy and layer in ROCK_LAYERS:
        out.append('grass relief under a rock/scree layer')
    if group == 'rock' and layer in LAWN_LAYERS:
        out.append('rock relief under a lawn layer')
    if group == 'sand' and layer not in {'e2rTurfSand'}:
        out.append('sand relief off a sand layer')
    if group != 'sand' and layer == 'e2rTurfSand':
        out.append('sand layer under another relief')
    want = SURFACE_LAYER.get(surface)
    if want and layer not in want and asphalt > 3:
        out.append(f'surface {surface} drawn as {layer}')
    if surface in WHITE:
        out.append(f'white surface {surface} on {ground}')
    if surface in ('dune',) and group == 'sand' and not calm:
        out.append('dune waves (sand relief) on a dune surface')
    if surface in ('beach',) and group == 'sand' and not calm:
        out.append('dune waves (sand relief) on a beach')
    return out


def physics_shares(layers, total):
    out = Counter()
    for k, v in layers.items():
        out[LAYERS[k][1]] += v
    return {g: round(v / total, 4) for g, v in out.most_common()}


if __name__ == '__main__':
    main()
