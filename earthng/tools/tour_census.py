"""What each city of the world tour (proving_tour.py) is built as, outside the game: its climate and
plant zone, the house styles and walls its buildings got, and the plants that stand in it.

    python earthng/tools/tour_census.py WT-01 WT-14             # the stops of two tiles of the road
    python earthng/tools/tour_census.py --all --json out/polygon/checks/tour.json
    python earthng/tools/tour_census.py --flora data/flora/all --stops kyiv,cairo,tokyo

The chain is the game's (universe_census.runtime): the pack's manifest carries the tour, native.lua
gives a tile its slice of the road, the generator builds every building and 100 m of land as its
stop. The planet's climate grid is mounted from out/climate/<version> (earthng/build_climate.py),
so a stop's climate is its city's. Two stops that read the same in every column are what the
tour is not there for. Needs lupa.luajit21.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # earthng/: the modules it reads
import universe_census  # noqa: E402

CLIMATE = ROOT / 'out/climate'

HOOK = '''
local native, generator, lab, U = ...
lab.bind{tune = generator.TUNE, universes = U.choices(), climates = U.climates, rules = U.get,
  floraZones = mods.flora and mods.flora.zoneChoices() or nil, universeOf = function() return nil end}
tourSeen, tourBuilt = {}, {}
-- a build's buildings, by the coroutine that builds it (jobs interleave); a tile counts once, at its
-- first build (the next landing builds it again as a neighbour)
local building = setmetatable({}, {__mode = 'k'})
local main = {}
generator.tourLog(function(stop, kind, style, tags, height)
  local log = building[coroutine.running() or main]
  if not log then return end
  local s = log[stop.id]
  if not s then s = {walls = {}, styles = {}, n = 0}; log[stop.id] = s end
  s.n = s.n + 1
  s.walls[kind] = (s.walls[kind] or 0) + 1
  if style and style.name then s.styles[style.name] = (s.styles[style.name] or 0) + 1 end
end)
local build = generator.build
generator.build = function(cells, i, j, options)
  local co = coroutine.running() or main
  local log = {}
  building[co] = log
  local road, scene, far, nav, grass = build(cells, i, j, options)
  building[co] = nil
  if not options.far and not options.horizon and not options.vista and options.tour and not tourBuilt[i .. '_' .. j] then
    for id, s in pairs(log) do tourSeen[id] = s end
    local stands = {}
    for _, item in ipairs(scene and scene.items or {}) do
      if item.kind == 'static' and type(item.shape) == 'string' and item.pos then
        stands[#stands + 1] = {item.pos[1], item.pos[2], item.shape}
      end
    end
    tourBuilt[i .. '_' .. j] = {stands = stands, block = options.look and options.look.block, country = options.country}
  end
  return road, scene, far, nav, grass
end
'''


def census(pack, codes=None, stops=None, flora=None, climate=None, emit=print):
    lua, manifest = universe_census.runtime(pack, flora, climate)
    universe_census._KEEP.append(lua)
    plan = manifest.get('polygon') or {}
    tour = plan.get('tour')
    if not tour:
        raise SystemExit(f'{pack}: no world tour in the manifest')
    tiles = {t['code']: t for t in plan.get('tiles', []) if t.get('block') == 'tour'}
    every = tour['stops']
    if stops:
        wanted = set(stops)
        codes = sorted({code for code, t in tiles.items()
                        for k, st in enumerate(every) if st['id'] in wanted and t['i'] == int((tour['x0'] + k * tour['step']) // 500)})
    codes = codes or sorted(tiles)
    g = lua.globals()
    lua.execute('function tourHook(...) ' + HOOK + ' end')
    g.tourHook(g.mods.native, g.mods.generator, g.mods.lab, g.mods.universe)
    biome, flora_mod = g.mods.biome, g.mods.flora
    out = {}
    for code in codes:
        tile = tiles[code]
        g.mods.native.land(lua.table_from({'seq': 1, 'lat': tile['at'][0], 'lon': tile['at'][1]}))
        key = f"{tile['i']}_{tile['j']}"
        for _ in range(6000):
            g.mods.native.update(1 / 60, 50)
            job = g.mods.native.status().job
            if job.state == 'error':
                raise RuntimeError(f'{code}: {job.message}')
            if g.tourBuilt[key] is not None and job.state != 'working':
                break
        built = g.tourBuilt[key]
        if built is None:
            raise RuntimeError(f'{code}: tile {key} was not built')
        plants = defaultdict(Counter)
        for n in range(1, len(built.stands) + 1):
            x, y, shape = built.stands[n][1], built.stands[n][2], built.stands[n][3]
            k = int((x - tour['x0']) // tour['step'])
            if 0 <= k < len(every) and abs(y - tour['y']) <= tour['half']:
                plants[every[k]['id']][universe_census.plant_name(shape)] += 1
        first = int((tile['i'] * 500 - tour['x0']) // tour['step'])
        emit(f"{code}  tile look {built.block}, country {built.country}")
        for k in range(first, first + 5):
            st = every[k]
            if stops and st['id'] not in stops:
                continue
            cx = tour['x0'] + (k + .5) * tour['step']
            lon, lat = st['lon'], st['lat']
            p = biome.place(lon, lat) if biome.available() else None
            group = p.group if p else 'no grid'
            zone = None
            if flora_mod is not None and p is not None and flora_mod.worldZone:
                zone = flora_mod.zone(lon, lat, 50, cx, tour['y']) or flora_mod.worldZone(p)
            seen = g.tourSeen[st['id']]
            walls = Counter({k2: v for k2, v in seen.walls.items()}) if seen else Counter()
            styles = Counter({k2: v for k2, v in seen.styles.items()}) if seen else Counter()
            out[st['id']] = {'tile': code, 'name': st['nameEn'], 'form': st['form'], 'block': st['block'],
                             'country': st['country'], 'climate': group, 'zone': zone, 'buildings': seen.n if seen else 0,
                             'walls': dict(walls.most_common()), 'styles': dict(styles.most_common()),
                             'plants': dict(plants[st['id']].most_common())}
            emit(f"  {k + 1:3d} {st['nameEn'][:20]:20s} {st['form']:9s} {st['block']:14s} {group:13s} zone {str(zone):16s} "
                 f"{(seen.n if seen else 0):3d} bld")
            if styles:
                emit('        houses: ' + ', '.join(f'{k2} {v}' for k2, v in styles.most_common(6)))
            emit('        walls:  ' + ', '.join(f'{k2} {v}' for k2, v in walls.most_common(6)))
            if plants[st['id']]:
                emit('        plants: ' + ', '.join(f'{k2} {v}' for k2, v in plants[st['id']].most_common(8)))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--pack', type=Path, default=ROOT / 'out/polygon/earthng_polygon.zip')
    p.add_argument('--flora', type=Path, help="the flora pack's folder (data/flora/all): its plants grow")
    p.add_argument('--climate', type=Path, help='the climate grid folder (default: the newest of out/climate)')
    p.add_argument('--all', action='store_true', help='every tile of the road')
    p.add_argument('--stops', help='stop ids, comma-separated: the tiles that hold them, these stops alone')
    p.add_argument('--json', type=Path)
    p.add_argument('codes', nargs='*', help='tile codes of the road (WT-01 .. WT-40)')
    a = p.parse_args()
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')     # Kraków into a cp1251 console or file
    climate = a.climate
    if climate is None and CLIMATE.is_dir():
        versions = sorted((d for d in CLIMATE.iterdir() if d.is_dir()), key=lambda d: d.name)
        climate = versions[-1] if versions else None
    stops = a.stops.split(',') if a.stops else None
    result = census(a.pack, None if a.all else (a.codes or None), stops, a.flora, climate)
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding='utf8')
    sys.stdout.flush()
    import os
    os._exit(0)


if __name__ == '__main__':
    main()
