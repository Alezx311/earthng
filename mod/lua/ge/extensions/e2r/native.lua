-- Engine-native EarthNG provider. Country ZIPs contain source cells; the Lua
-- generator creates the same road/scene manifests as the streaming renderer.
-- A place with no pack can still be played: live.lua downloads OSM and
-- elevation in this process and keeps the cells in memory. No companion.
local M = {}
local catalog = require('ge/extensions/e2r/countries')
local generator = require('ge/extensions/e2r/generator')
local coordinates = require('ge/extensions/e2r/coordinates')
local cellformat = require('ge/extensions/e2r/cellformat')
local manual = require('ge/extensions/e2r/manual')
local manualEditor = require('ge/extensions/e2r/manual_editor')
local edits = require('ge/extensions/e2r/edits')
local editstore = require('ge/extensions/e2r/editstore')
-- the generator's knobs for the world and for single tiles (lab.lua); a host without the module
-- (the benches' own require) builds as before
do
  local ok, lab = pcall(require, 'ge/extensions/e2r/lab')
  M.lab = ok and type(lab) == 'table' and type(lab.resolve) == 'function' and lab or nil
  -- the worlds a tile can be rebuilt as (universe.lua)
  local okU, universes = pcall(require, 'ge/extensions/e2r/universe')
  M.universes = okU and type(universes) == 'table' and type(universes.get) == 'function' and universes or nil
  -- the proving ground's world tour: a city of the world every 100 m of one road (tour.lua)
  local okT, tour = pcall(require, 'ge/extensions/e2r/tour')
  M.TOUR = okT and type(tour) == 'table' and type(tour.slice) == 'function' and tour or nil
end
-- The world tour as the region's pack has it (country.polygon.tour, earthng/proving_tour.py), nil
-- elsewhere.
function M.tourOf(r)
  local c = r and r.country
  local plan = c and type(c.polygon) == 'table' and c.polygon or nil
  return M.TOUR and plan and M.TOUR.valid(plan.tour) and plan.tour or nil
end
-- A tile of the usual size on the tour's road: {slice = the stops it reaches (60 m round it), stop =
-- the one at its middle}; nil off the road.
function M.tourTile(r, i, j, size)
  local spec = M.tourOf(r)
  if not spec then return nil end
  local x0, y0 = i * size, j * size
  local slice = M.TOUR.slice(spec, x0, y0, x0 + size, y0 + size, 60)
  local stop = slice and M.TOUR.middle(slice, x0, y0, x0 + size, y0 + size)
  return stop and {slice = slice, stop = stop} or nil
end
-- The exhibition of the asset library on the proving ground (country.polygon.expo, earthng/
-- proving_expo.py): the hall a tile of the usual size holds, or nil (expo.lua).
do
  local okE, expo = pcall(require, 'ge/extensions/e2r/expo')
  M.EXPO = okE and type(expo) == 'table' and type(expo.slice) == 'function' and expo or nil
end
function M.expoTile(r, i, j)
  local c = r and r.country
  local plan = c and type(c.polygon) == 'table' and c.polygon or nil
  return M.EXPO and plan and M.EXPO.slice(plan.expo, i, j) or nil
end
-- the far view's colour maps, draped over the horizon tiles once far.lua has loaded them
local okFarModule, farModule = pcall(require, 'ge/extensions/e2r/far')
local FARMAP = okFarModule and type(farModule) == 'table' and farModule.mapAt
  and {at = farModule.mapAt, uv = farModule.mapUV, lift = farModule.liftAt} or nil
-- the near land's real colour: the pack's Sentinel-2 sheets (s2.lua)
local okS2, S2 = pcall(require, 'ge/extensions/e2r/s2')
if not okS2 or type(S2) ~= 'table' or type(S2.options) ~= 'function' then S2 = nil end
-- a pack's sheets for a near tile of the real pack, or nil; a file that cannot be read must
-- not stop the tile
local function sheetsOf(r, wanted, real)
  if not S2 or not real or wanted.horizon or wanted.far then return nil end
  local ok, options = pcall(S2.options, r)
  return ok and type(options) == 'table' and options or nil
end
local liveOk, liveMod = pcall(require, 'ge/extensions/e2r/live')
local live = liveOk and type(liveMod) == 'table' and type(liveMod.sync) == 'function' and liveMod or nil
-- TILE_LIMIT holds the whole wanted set (1 km near plus the 3 km far ring, ~130 tiles): a
-- delivered tile keeps only flags, while undelivered geometry is bounded by triangles/vertices.
-- At 32 the far ring evicted itself and was rebuilt after every 250 m.
local CELL_LIMIT, TILE_LIMIT, TRIANGLE_LIMIT, VERTEX_LIMIT, LAND_RADIUS = 32, 160, 80000, 240000, 500
-- 8: at a seam a tile reads its own region's blocks and a neighbour's (foreignCell)
local BLOCK_LIMIT = 8
-- Prepared horizon meshes, separate from the near/far triangle budget above. The 5 km ring
-- is the one that is scheduled; 15 km and 30 km stay off until an in-game check.
local HORIZON_RADIUS, HORIZON_TILE_LIMIT, HORIZON_TRIANGLE_LIMIT = 5000, 96, 250000
local HORIZON_STEP, HORIZON_BLOCK = 100, 1000
-- The vista: from a summit or a pass the land past 5 km is in view. When the camera stands
-- VISTA_RELIEF over the lowest ground known round it and moves slower than VISTA_SPEED, the
-- horizon runs on to VISTA_RADIUS in 4 km blocks of 400 m steps, read from the cells' elevation
-- grids alone (cellformat.terrain). Driving never schedules it.
local VISTA_RADIUS, VISTA_BLOCK, VISTA_STEP, VISTA_RELIEF, VISTA_SPEED = 24000, 4000, 400, 250, 15
-- The road ahead at speed (night 26.10: a central Kyiv near tile took ~1 s of Lua, ~4 s at the
-- frame's budget, and at 300 km/h the car ran off the built roads). A near tile's priority is the
-- time the car takes to reach it: along its heading, a step sideways counting `across` times
-- (a step back `back` times), blended in from `slow` to `fast` m/s; below that the old distance.
-- Past the near radius the tiles a `corridor` s drive ahead (within `half` m of the heading line,
-- `reach` m at most) are near too. At speed the near set is that corridor plus a keep bubble
-- (`around` m, `backM`/`backS` behind) instead of a full disk: side and rear tiles used to stay
-- wanted and, once the renderer dropped them, came back as far layers (rebuild churn at 200 km/h).
-- A tile's road goes out before its scene (generator.lua roadReady): its scene waits `lag` s plus
-- `lagPerMs` s for every m/s over `slow`, in at most `parked` suspended builds. Under `urgent` s
-- from a missing road the frame gives the generator `urgentMs`. A scene goes out before its grass,
-- flowers and loose stones (generator sceneReady): nearby grass waits a smaller fixed offset,
-- otherwise `grassLag` s more, in at most `grassParked` builds; a tile that lost its grass is built again only when the
-- car is under `slow` m/s.
-- behindFrom: m/s from which a tile behind the car past keepBack is not wanted (with world.lua
-- LIMIT.nearBehindFrom). A town drive at 5-16 m/s crossed 15 m/s 30 times in 600 s, each time up
-- the tiles 450-850 m behind went and each time down the bubble asked for them again (out/perf
-- p43: 75 of 139 near tiles built twice). From 30 (p45) they were kept, but the live files grew
-- 598 -> 714 and every new file's frame paid ~2 ms more (S 9.3 -> 11.6). So a tile left behind
-- at speed stays unwanted (a.leftBehind) until the car is back within keepBack of it or it lies
-- ahead again (a U-turn, a turn).
local AHEAD = {across = 3, back = 3, slow = 10, fast = 30, corridor = 18, half = 150, reach = 2500,
  around = 450, backM = 200, backS = 3.5, behindFrom = 15,
  lag = 3, lagPerMs = .1, parked = 3, urgent = 6, urgentMs = 6, grassLag = 10, grassParked = 4}
-- The tiles the car will reach (22.11; the user at 200-300 km/h: the tiles behind and beside the
-- car are ready and the ones ahead are not, and the generator goes on with tiles nobody will see).
-- The near set is the tile under the car, a bubble round it and the tiles of the predicted path:
-- pose.path from world.lua (predict.lua: the planned route and the roads ahead of the car in the
-- navgraph, every point with its cost, metres along the road times the weight of the turns taken)
-- and the heading's own line, which stands in past the last road known. The path is read for
-- `look` m: `seconds` of driving, at least `minShare` of nearM, at most max(nearM, `reach`). The
-- bubble (from the car to the tile's nearest edge) is `stopShare` of nearM up to AHEAD.slow and
-- `bubbleFast` m from AHEAD.fast on; in it a tile behind the car counts AHEAD.back times its
-- distance. (A bubble of 0.3 nearM at a town's pace asked for a tile 35 s before the car reached
-- it, and a central Kyiv tile takes 10 s of the frame's budget: at 58 km/h the scene 4 s ahead
-- was missing in 18 % of frames, none with the old disk. The narrow set is for speed.)
-- A tile near already keeps its place `keep` m past either rim.
-- The far ring is a disk while the car is slow; from `sleeveFrom` to `sleeveFull` m/s it narrows
-- to a sleeve `farSleeve` m either side of the path (the DEM horizon to `horizonSleeve`), and a
-- tile the car has left is not built again as far ground.
-- A scene is built for the tile it can be ready for: the generator's own pace (the cost of a
-- road, a scene and a grass layer in ms, its ms a second: SPEND) says how long one takes, and a
-- scene the car would be past `late` of its tile before it stood is left for the tiles further
-- on. Before, the nearest scene always went first: at 300 km/h that was the tile under the
-- car, finished behind it, and the parked build given up for a new road was the farthest one,
-- the only one that could still have been on time.
-- (1.12, the user after a drive at ordinary speeds: beside the road low-detail buildings and bare
-- ground, good tiles a few tiles away. At 100 km/h through Kyiv the tiles within 200 m of the
-- camera had their near scene in 55 % of the tile-frames and their grass in 29 %, with the workers
-- idle 71 % of the time, out/goal/b0-city-28: the near set at speed was the path's own tiles and a
-- bubble of 100 m, so the tile beside the street was asked for when the car was already at it.
-- Now the bubble at speed is `bubbleFast` 260 m and the path is a corridor: the tiles within
-- `side` m of a point of the path are near too, `sideCost` m of road later than the path's own.)
local PATH = {seconds = 24, reach = 2500, minShare = .4, stopShare = .85, bubbleFast = 260, keep = 60,
  side = 230, sideCost = 120, lateFrom = 40,
  half = 70, sleeveFrom = 15, sleeveFull = 45, sleeveHoldS = 20, farSleeve = 700, horizonSleeve = 1800,
  late = .5, grassLate = .15, sceneAfter = 2, grassAfter = 3, parked = 4,
  -- a far tile's trees are cards (generator.lua VEG.CARD), cheap enough to stand until this speed
  -- (its buildings wait for stream.farFast, as before)
  treesFast = 45,
  -- the far tiles as the land's skin at speed (30.11): whole (buildings, tree cards) at any speed
  -- while the tile workers run, and wanted `skinS` s of driving ahead inside the sleeve
  skin = true, skinS = 40, fastSeconds = 14, skinMaxSpeed = 110,
  -- m/s from which a late scene is not built (55 is 198 km/h; 40 until 1.12: a drive at 150 km/h
  -- got no near scene at all, the user's "low-detail buildings where I am")
  sceneOff = 55,
  -- ms a frame the generator gets at least while a near road is owed and due within `owedS` s,
  -- the car under `owedUnder` m/s (23.11, the user: the car reaches a tile and the far one still
  -- lies there). Between 2 and 15 m/s the frame gave 4 ms, and a town's roads alone asked for
  -- more than that; from 15 m/s the game gives 8 already (world.lua driveNativeMs).
  owedMs = 6, owedS = 20, owedUnder = 15}
-- The generator's mode (quality.lua M.MODES; world.lua's option `mode`). auto: everything below
-- as it reads. extreme: nothing is held back for speed (a far tile keeps its buildings and its
-- trees, the far ring stays a disk, the horizon a ring). screenshot: extreme, and the land along
-- the camera's look (pose.look) is wanted on: near tiles to SHOT.near m and far ones, with their
-- buildings and trees, to SHOT.reach m, inside SHOT.nearHalf / SHOT.half degrees of the look.
-- cache: the generator's cache of far geometry not yet taken, in TRIANGLE_LIMITs: a still's
-- generator runs well ahead of the renderer.
local MODE = {name = 'auto', cache = 1, shotCache = 3}
-- what a layer costs (ms of the generator, a running mean) and the generator's ms a second
local SPEND = {road = 350, scene = 900, grass = 300, far = 120, horizon = 40, rate = 150, mix = .3}
local GRASS = {}   -- buildTile's yield once the scene is out (AHEAD marks the road)
-- Tiles built off the game thread (Knowledge/docs/FAST_TILES.md): a pool of worker VMs
-- (workers.lua; tileworker.lua runs in each) builds a near tile with this same generator and
-- hands it back as files: its meshes as compiled shapes, the rest of each layer through
-- bridge_codec. buildTile then only waits for the parts (WAIT) and delivers them as its own
-- generator's roadReady / sceneReady would, so the scheduler below parks and ranks the tile as
-- before. Off until the world turns it on (M.pool); a host without the modules builds here.
local REMOTE = {on = false, jobs = {}, bad = {}, sent = 0, done = 0, fell = 0,
  -- The far ring's share of the pool. While near tiles are owed, far and horizon tiles take at
  -- most farShare workers: the first drive with the ring in the pool gave it five of eight, and a
  -- near tile's scene was missing 4 s ahead in 45 % of the frames against 3.5 % (ab-pool-6
  -- against ab-pool-5). With no near tile owed they leave `spare` workers free, so a road that
  -- comes due does not wait for a far tile to end.
  farShare = 3, spare = 2, farShareFast = 5,
  -- a near tile's job stops after its road from this speed on, m/s (REMOTE.send): 20 is 72 km/h
  roadStops = {}, roadStopFrom = 45,
  -- parts of a build parked after its road, taken early for its land (REMOTE.groundPoll): [job] = {parts}
  stash = {},
  -- A near tile's job stops in its worker once the scene is out (tileworker.lua, args.park) and
  -- goes on to the grass when the scheduler below gives the grass its turn (parkedGrass), the
  -- worker building other tiles meanwhile. Its turn comes when its worker has nothing else to
  -- run, or, the car within `goSoon` s of the tile, right after the job that worker has in hand.
  -- The scheduler keeps up to `grassParked` of them (AHEAD.grassParked, 4, is for builds parked
  -- in this VM: over it a worker's whole job was thrown away mid-grass and the tile built again
  -- from its road later). park = false: a worker builds a tile to its end, as until 24.11.
  -- (goSoon 8 until 1.12: a worker that held a parked grass build nearly always had a far tile in
  -- hand, so the grass went on only once the car was 8 s from its tile: at 50 km/h through Kyiv no
  -- tile within 200 m of the camera had its grass, out/goal/b0-city-14. A go is queued behind the
  -- worker's job in hand and new tiles go to the free workers, so it holds nothing up.)
  park = true, grassParked = 12, goSoon = 60, parking = {}}
do
  local okW, workers = pcall(require, 'ge/extensions/e2r/workers')
  local okC, codec = pcall(require, 'ge/extensions/e2r/bridge_codec')
  if okW and okC and type(workers) == 'table' and type(workers.submit) == 'function'
      and type(codec) == 'table' and type(codec.decode) == 'function' then
    REMOTE.workers, REMOTE.codec = workers, codec
    -- parts of several tiles may be decoded at once (each pauses at the frame's budget)
    codec.viewSets(4)
  end
end
local WAIT = {}    -- buildTile's yield while its worker builds
-- the generator stage each build last finished (status().stream.stageMs: where streaming time goes)
local STAGE = setmetatable({}, {__mode = 'k'})
-- the generator's ms a build has taken since its last layer went out (SPEND)
local BUILD_MS = setmetatable({}, {__mode = 'k'})
local FORMATS = {['earthng-features-v1'] = 1, ['earthng-features-v2'] = 2}
-- the climate under the vista's far plane (generator.lua loads the same module)
local okBiome, biomeModule = pcall(require, 'ge/extensions/e2r/biome')
local BIOME = okBiome and type(biomeModule) == 'table' and type(biomeModule.at) == 'function' and biomeModule or nil
-- a region's own survey of its woods, beside its manifest (build_woods.py region_file), read once
function M.woodsOf(r)
  if not r.data.woods or not BIOME or not BIOME.regionWoods then return nil end
  if r.woods == nil then r.woods = BIOME.regionWoods((r.descriptor.manifest:gsub('manifest%.json$', 'woods.bin'))) or false end
  return r.woods or nil
end
local PLANE_GROUND = {desert = 'desert', steppe = 'steppe', mediterranean = 'dry_grass', savanna = 'dry_grass',
  tundra = 'tundra', ice = 'snow'}
local NONE_LIST = {}
local state, regions, active

local function finite(v)
  return type(v) == 'number' and v == v and v ~= math.huge and v ~= -math.huge
end

local function array(v)
  if type(v) ~= 'table' then return false end
  local n = 0
  for k in pairs(v) do
    if type(k) ~= 'number' or k < 1 or k % 1 ~= 0 then return false end
    n = n + 1
  end
  return n == #v
end

local function vector(v, n)
  if not array(v) or #v ~= n then return false end
  for _, x in ipairs(v) do if not finite(x) then return false end end
  return true
end

local function rect(v)
  return vector(v, 4) and v[1] < v[3] and v[2] < v[4]
end

local function geoBox(v)
  return rect(v) and v[1] >= -180 and v[3] <= 180 and v[2] >= -90 and v[4] <= 90
end

local function inside(b, x, y)
  return x >= b[1] and x <= b[3] and y >= b[2] and y <= b[4]
end

local function insideAny(boxes, x, y)
  for _, b in ipairs(boxes or {}) do if inside(b, x, y) then return true end end
  return false
end

local function pathIn(path, prefix, extension)
  extension = extension or '.json'
  if type(path) ~= 'string' or path:sub(1, #prefix) ~= prefix
    or path:find('[%z\1-\31\\:%?%#%%]') or path:find('//', 1, true) then return false end
  for p in path:gmatch('[^/]+') do if p == '.' or p == '..' then return false end end
  return path:sub(-#extension) == extension
end

local function exists(path)
  local ok, found = pcall(function() return FS:fileExists(path) end)
  return ok and found == true
end

local function read(path)
  if not exists(path) then error('missing mounted source: ' .. path) end
  local ok, value = pcall(jsonReadFile, path)
  if not ok or type(value) ~= 'table' then error('invalid source JSON: ' .. path) end
  return value
end

local function keyOf(i, j) return string.format('%d_%d', i, j) end

-- Raw bytes through the game's VFS (country ZIPs are mounted, never unpacked).
local function readBytes(path)
  if not exists(path) then error('missing mounted source: ' .. path) end
  local f = io.open(path, 'rb')
  if not f then error('cannot open mounted source: ' .. path) end
  local data = f:read('*a')
  f:close()
  if type(data) ~= 'string' then error('cannot read mounted source: ' .. path) end
  return data
end

-- A country pack stores 8 x 8 km blocks. A live window stores one cell per block
-- (blockCells 1, held in memory) so a cell can appear later without rewriting its neighbour.
local function blocksOf(d)
  local b = type(d) == 'table' and d.blockCells
  if type(b) ~= 'number' or b ~= b or b < 1 or b > cellformat.BLOCK or b % 1 ~= 0 then return cellformat.BLOCK end
  return b
end

-- v1 lists every cell in its manifest; v2 keeps a 64-bit presence mask per block,
-- so a whole country's manifest stays small and nothing is enumerated at startup.
local function ownCell(r, i, j)
  local d = r.data
  if d.schemaVersion ~= 2 then return d.cells[keyOf(i, j)] ~= nil end
  local b = blocksOf(d)
  local block = d.blocks[keyOf(math.floor(i / b), math.floor(j / b))]
  return block ~= nil and cellformat.present(block.mask, i % b + (j % b) * b)
end

-- The landing region also has the cells a neighbour region can give it (foreignOf, below):
-- the drive goes on past its edge.
local foreignOf
local function hasCell(r, i, j)
  if ownCell(r, i, j) then return true end
  return active ~= nil and r == active.region and foreignOf(i, j) ~= nil
end

local function geographic(r, x, y)
  if r.projection then return r.projection.geographic(x, y) end
  local g = r.data.geo
  local dx, dy = x - g[1], y - g[2]
  return g[3] + g[5] * dx + g[6] * dy, g[4] + g[7] * dx + g[8] * dy
end

local function localPoint(r, lat, lon)
  if r.projection then return r.projection.localPoint(lat, lon) end
  local g = r.data.geo
  local dx, dy = lon - g[3], lat - g[4]
  local determinant = g[5] * g[8] - g[6] * g[7]
  return g[1] + (dx * g[8] - dy * g[6]) / determinant,
    g[2] + (dy * g[5] - dx * g[7]) / determinant
end

-- A saved editor object's point in this landing, or nil when the region's frame does
-- not reach it: a transverse Mercator far from its meridian returns finite numbers
-- that are not the place, so the point must come back to itself.
local function editorPoint(r, lat, lon)
  local x, y = localPoint(r, lat, lon)
  if not (finite(x) and finite(y)) or math.abs(x) > 2e6 or math.abs(y) > 2e6 then return nil end
  local lon2, lat2 = geographic(r, x, y)
  if not (finite(lat2) and finite(lon2)) or math.abs(lat2 - lat) > 1e-5 or math.abs(lon2 - lon) > 1e-5 then return nil end
  return x, y
end

local function affineAt(r, x, y)
  return r.projection and r.projection.affineAt(x, y) or r.data.geo
end

-- --- neighbour regions ----------------------------------------------------------------------------
-- The world is the landing region's frame, and the drive may leave the region (a route of 100 km
-- crosses two or three of them). A cell the landing region lacks comes from a neighbour region
-- that has all of the cell (docs/NAVIGATION.md «Сусідні регіони»): its features move into this
-- frame by an affine fitted on the cell's corners (a translation within one UTM zone, a turn of
-- ~2 degrees across a zone border), its elevation is resampled onto this cell's own grid (one grid
-- a cell, so the tiles at a seam agree), and its roads, numbered per region, get the region's id
-- as a prefix. New lookups are capped a frame: each projects a few points.
local FOREIGN_NEW = 48

foreignOf = function(i, j)
  local a = active
  if not a or not a.foreign then return nil end
  local k = (i + 1048576) * 2097152 + (j + 1048576)
  local hit = a.foreign[k]
  if hit ~= nil then return hit or nil end
  if a.foreignNew >= FOREIGN_NEW then a.foreignShort = true; return nil end
  a.foreignNew = a.foreignNew + 1
  local r0 = a.region
  local s = r0.data.cellSize
  local x0, y0, x1, y1 = i * s, j * s, (i + 1) * s, (j + 1) * s
  local lon, lat = geographic(r0, (x0 + x1) / 2, (y0 + y1) / 2)
  local found = false
  for _, r in ipairs(regions) do
    if r ~= r0 and r.data.schemaVersion == 2 and r.country.id ~= 'live' and insideAny(r.descriptor.coverage, lon, lat) then
      local fx0, fy0, fx1, fy1 = math.huge, math.huge, -math.huge, -math.huge
      for _, c in ipairs({{x0, y0}, {x1, y0}, {x0, y1}, {x1, y1}}) do
        local clon, clat = geographic(r0, c[1], c[2])
        local fx, fy = localPoint(r, clat, clon)
        fx0, fy0, fx1, fy1 = math.min(fx0, fx), math.min(fy0, fy), math.max(fx1, fx), math.max(fy1, fy)
      end
      local fs, cells, whole = r.data.cellSize, {}, true
      for fi = math.floor(fx0 / fs), math.ceil(fx1 / fs) - 1 do
        for fj = math.floor(fy0 / fs), math.ceil(fy1 / fs) - 1 do
          if not ownCell(r, fi, fj) then whole = false end
          cells[#cells + 1] = {fi, fj}
        end
      end
      if whole then
        -- r's frame -> this one on three corners of the box: X = m1 + m3 dx + m5 dy, Y = m2 + m4 dx + m6 dy
        local function here(x, y) local lo, la = geographic(r, x, y); return localPoint(r0, la, lo) end
        local ax, ay = here(fx0, fy0)
        local bx, by = here(fx1, fy0)
        local cx, cy = here(fx0, fy1)
        local w, h = fx1 - fx0, fy1 - fy0
        local m = {ax, ay, (bx - ax) / w, (by - ay) / w, (cx - ax) / h, (cy - ay) / h, fx0, fy0}
        local det = m[3] * m[6] - m[5] * m[4]
        found = {region = r, cells = cells, m = m, inv = {m[6] / det, -m[4] / det, -m[5] / det, m[3] / det},
          prefix = 'f' .. tostring(r.descriptor.id) .. ':'}
        break
      end
    end
  end
  a.foreign[k] = found
  return found or nil
end

-- this frame -> the neighbour's (the inverse of foreignOf's affine)
local function toForeign(f, x, y)
  local m, inv = f.m, f.inv
  local dx, dy = x - m[1], y - m[2]
  return m[7] + inv[1] * dx + inv[3] * dy, m[8] + inv[2] * dx + inv[4] * dy
end

local function moveFeatures(cell, f, pause)
  local m, moved = f.m, 0
  local function move(p)
    local dx, dy = p[1] - m[7], p[2] - m[8]
    p[1], p[2] = m[1] + m[3] * dx + m[5] * dy, m[2] + m[4] * dx + m[6] * dy
    moved = moved + 1
    if moved % 512 == 0 then pause() end
  end
  for _, road in ipairs(cell.roads or NONE_LIST) do
    road.id = f.prefix .. tostring(road.id)
    for _, p in ipairs(road.points or NONE_LIST) do move(p) end
  end
  for _, kind in ipairs({'junctions', 'buildings', 'areas'}) do
    for _, feature in ipairs(cell[kind] or NONE_LIST) do
      for _, ring in ipairs(feature.rings or NONE_LIST) do
        for _, p in ipairs(ring) do move(p) end
      end
    end
  end
  for _, line in ipairs(cell.lines or NONE_LIST) do
    for _, p in ipairs(line.points or NONE_LIST) do move(p) end
  end
  for _, point in ipairs(cell.points or NONE_LIST) do
    if point.pos then move(point.pos) end
  end
end

local function gridHeight(grid, x, y)
  local box = grid.rect
  local gx = math.max(0, math.min(grid.nx - 1, (x - box[1]) / (box[3] - box[1]) * (grid.nx - 1)))
  local gy = math.max(0, math.min(grid.ny - 1, (y - box[2]) / (box[4] - box[2]) * (grid.ny - 1)))
  local ix, iy = math.min(grid.nx - 2, math.floor(gx)), math.min(grid.ny - 2, math.floor(gy))
  local tx, ty = gx - ix, gy - iy
  local h, row = grid.heights, iy * grid.nx + ix + 1
  return (h[row] * (1 - tx) + h[row + 1] * tx) * (1 - ty) + (h[row + grid.nx] * (1 - tx) + h[row + grid.nx + 1] * tx) * ty
end

-- The neighbour's elevation on this cell's grid (as fine as the neighbour's own)
local function resampled(f, parts, i, j)
  local s = active.region.data.cellSize
  local nx, ny = parts[1].terrain.nx, parts[1].terrain.ny
  local x0, y0 = i * s, j * s
  local heights, low = {}, math.huge
  for gj = 0, ny - 1 do
    for gi = 0, nx - 1 do
      local fx, fy = toForeign(f, x0 + gi * s / (nx - 1), y0 + gj * s / (ny - 1))
      local best, bestD
      for _, part in ipairs(parts) do
        local b = part.terrain.rect
        local d = math.max(b[1] - fx, fx - b[3], 0) + math.max(b[2] - fy, fy - b[4], 0)
        if not bestD or d < bestD then best, bestD = part.terrain, d end
      end
      local z = gridHeight(best, fx, fy)
      heights[#heights + 1] = z
      if z < low then low = z end
    end
    if gj % 16 == 15 then active.pause() end
  end
  return {rect = {x0, y0, x0 + s, y0 + s}, nx = nx, ny = ny, heights = heights}, low
end

-- Source metadata is an exact metric grid. Geographic bounding boxes alone are
-- insufficient: projected neighbouring cells have overlapping geographic boxes.
local function covered(r, x0, y0, x1, y1)
  local s = r.data.cellSize
  local i0, j0 = math.floor((x0 + 0.000001) / s), math.floor((y0 + 0.000001) / s)
  local i1, j1 = math.ceil((x1 - 0.000001) / s) - 1, math.ceil((y1 - 0.000001) / s) - 1
  for i = i0, i1 do
    for j = j0, j1 do if not hasCell(r, i, j) then return false end end
  end
  return true
end

local function geoRect(r, b)
  local w, s, e, n = math.huge, math.huge, -math.huge, -math.huge
  for _, p in ipairs({{b[1], b[2]}, {b[3], b[2]}, {b[1], b[4]}, {b[3], b[4]}}) do
    local lon, lat = geographic(r, p[1], p[2])
    w, s, e, n = math.min(w, lon), math.min(s, lat), math.max(e, lon), math.max(n, lat)
  end
  return {w, s, e, n}
end

local function addIssue(country, region, message)
  state.errors[#state.errors + 1] = {id = country.id, region = region and region.id,
    path = region and region.manifest or country.manifest, code = 'native-source', message = tostring(message)}
end

-- A landing point is safe when its 500 m tile and LAND_RADIUS round it have source cells.
local function safeAt(r, x, y)
  local t = r.data.tileSize
  local i, j = math.floor(x / t), math.floor(y / t)
  return covered(r, i * t - LAND_RADIUS, j * t - LAND_RADIUS, (i + 1) * t + LAND_RADIUS, (j + 1) * t + LAND_RADIUS)
end

local function validateBlocks(country, d)
  if d.blockCells ~= cellformat.BLOCK or type(d.blocks) ~= 'table' then error('invalid source block grid') end
  if not array(d.coverage) or #d.coverage == 0 then error('region coverage must be a nonempty array') end
  for _, box in ipairs(d.coverage) do if not geoBox(box) then error('invalid region coverage box') end end
  local count = 0
  for key, block in pairs(d.blocks) do
    local i, j
    if type(key) == 'string' then i, j = key:match('^(-?%d+)_(-?%d+)$') end
    i, j = tonumber(i), tonumber(j)
    if not i or not j or math.abs(i) > 1000000 or math.abs(j) > 1000000 or key ~= keyOf(i, j) or type(block) ~= 'table'
      or type(block.mask) ~= 'string' or #block.mask ~= 16 or block.mask:find('[^0-9a-f]')
      or not pathIn(block.path, country.namespace, '.bin') then error('invalid source block: ' .. tostring(key)) end
    count = count + 1
  end
  if count == 0 then error('region has no source blocks') end
end

local function validateRegion(country, descriptor)
  local d = read(descriptor.manifest)
  if (d.schemaVersion ~= 1 and d.schemaVersion ~= 2) or d.id ~= descriptor.id or d.runtime ~= 'lua' then
    error('region must use schemaVersion 1 or 2, its declared id and runtime lua')
  end
  if d.schemaVersion == 2 and d.sourceFormat ~= 'earthng-features-v2' then error('schemaVersion 2 needs earthng-features-v2') end
  if d.tileSize ~= 500 or not finite(d.cellSize) or d.cellSize < d.tileSize
    or d.cellSize > 10000 or d.cellSize % d.tileSize ~= 0 then error('invalid tileSize/cellSize grid') end
  if not geoBox(d.bounds) or not vector(d.geo, 8) then error('invalid region bounds/geo affine') end
  if math.abs(d.geo[5] * d.geo[8] - d.geo[6] * d.geo[7]) < 1e-18 then error('singular geo affine') end
  local r = {country = country, descriptor = descriptor, data = d, coverage = {},
    projection = type(coordinates.frame) == 'function' and coordinates.frame(d.frame) or nil}
  if d.schemaVersion == 2 then
    validateBlocks(country, d)
    -- The author picked a road cell with a full neighbourhood; checked here against the masks.
    if not vector(d.landing, 2) or not safeAt(r, d.landing[1], d.landing[2]) then
      error('no complete landing neighbourhood in exported source cells')
    end
    local b = cellformat.BLOCK
    local first = d.blocks[keyOf(math.floor(math.floor(d.landing[1] / d.cellSize) / b),
      math.floor(math.floor(d.landing[2] / d.cellSize) / b))]
    if not exists(first.path) then error('missing mounted source block: ' .. first.path) end
    r.landing, r.coverage = {d.landing[1], d.landing[2]}, d.coverage
    return r
  end
  if type(d.cells) ~= 'table' then error('region cells must be an object') end
  local prefix, count = country.namespace, 0
  for key, cell in pairs(d.cells) do
    local i, j
    if type(key) == 'string' then i, j = key:match('^(-?%d+)_(-?%d+)$') end
    i, j = tonumber(i), tonumber(j)
    if not i or not j or math.abs(i) > 1000000 or math.abs(j) > 1000000 or key ~= keyOf(i, j) or type(cell) ~= 'table' or not rect(cell.bounds)
      or not pathIn(cell.path, prefix) or not exists(cell.path) then error('invalid or missing source cell: ' .. tostring(key)) end
    local expected = {i * d.cellSize, j * d.cellSize, (i + 1) * d.cellSize, (j + 1) * d.cellSize}
    for k = 1, 4 do if math.abs(cell.bounds[k] - expected[k]) > 0.001 then error('source cell bounds do not match grid: ' .. key) end end
    count = count + 1
  end
  if count == 0 then error('region has no mounted source cells') end
  r.safe = {}
  -- Erode the exported cell union by the startup radius. Each advertised rectangle
  -- can land with the full 1 km neighbourhood, including at holes and outer edges.
  for _, cell in pairs(d.cells) do
    local b, t = cell.bounds, d.tileSize
    for x = b[1], b[3] - t, t do
      for y = b[2], b[4] - t, t do
        if covered(r, x - LAND_RADIUS, y - LAND_RADIUS, x + t + LAND_RADIUS, y + t + LAND_RADIUS) then
          local safe = {x, y, x + t, y + t}
          r.safe[#r.safe + 1] = safe
          r.coverage[#r.coverage + 1] = geoRect(r, safe)
        end
      end
    end
  end
  table.sort(r.safe, function(a, b) return a[1] == b[1] and a[2] < b[2] or a[1] < b[1] end)
  if #r.safe == 0 then error('no complete landing neighbourhood in exported source cells') end
  r.landing = {(r.safe[1][1] + r.safe[1][3]) / 2, (r.safe[1][2] + r.safe[1][4]) / 2}
  return r
end

local function refresh()
  local countries, errors = catalog.refresh()
  regions, active = {}, nil
  state = {provider = 'native', native = true, countries = countries, errors = {}, coverage = {}, regions = {},
    countryCount = 0, job = nil, stream = nil}
  for _, issue in ipairs(errors or {}) do state.errors[#state.errors + 1] = issue end
  for _, country in ipairs(countries) do
    local accepted = 0
    if country.runtime == 'native' and FORMATS[country.sourceFormat] then
      local requested = country.landing
      country.landing = nil
      for _, descriptor in ipairs(country.regions) do
        local ok, r = pcall(validateRegion, country, descriptor)
        if ok then
          regions[#regions + 1] = r
          accepted = accepted + 1
          local lon, lat = geographic(r, r.landing[1], r.landing[2])
          if not country.landing then country.landing = {lat = lat, lon = lon} end
          -- A grid region has no title of its own. The country name there made one button per
          -- cell, all labelled the same. A section zip names its county and is the only jump.
          local section = descriptor.section == true
          local entry = {id = descriptor.id, country = country.id,
            title = section and (descriptor.title or descriptor.id) or (descriptor.title or country.title),
            bounds = r.data.bounds, coverage = r.coverage, landing = {lat = lat, lon = lon}}
          if section then entry.section = true end
          state.regions[#state.regions + 1] = entry
          for _, box in ipairs(r.coverage) do
            state.coverage[#state.coverage + 1] = box
            local b = state.packageBox
            state.packageBox = b and {math.min(b[1], box[1]), math.min(b[2], box[2]), math.max(b[3], box[3]), math.max(b[4], box[4])}
              or {box[1], box[2], box[3], box[4]}
          end
        else
          addIssue(country, descriptor, r)
        end
      end
      -- The author's button point (e.g. the capital) wins when it is landable here.
      if type(requested) == 'table' and finite(requested.lat) and finite(requested.lon) then
        for _, r in ipairs(regions) do
          if r.country == country and insideAny(r.descriptor.coverage, requested.lon, requested.lat) then
            local x, y = localPoint(r, requested.lat, requested.lon)
            if safeAt(r, x, y) then country.landing = {lat = requested.lat, lon = requested.lon}; break end
          end
        end
      end
    elseif country.runtime ~= 'source' then
      addIssue(country, nil, 'country requires runtime native and sourceFormat earthng-features-v1 or v2')
    end
    country.available = accepted > 0
    country.reason = country.available and nil or (country.runtime == 'source' and 'source-only' or 'no-playable-source')
    if country.available then state.countryCount = state.countryCount + 1 end
  end
  state.catalog = {countries = state.countries, errors = state.errors}
  return state
end

local function ensure() if not state then refresh() end end

local function at(lat, lon)
  ensure()
  if not finite(lat) or not finite(lon) or lat < -90 or lat > 90 or lon < -180 or lon > 180 then return nil end
  for _, r in ipairs(regions) do
    if insideAny(r.country.coverage, lon, lat) and insideAny(r.descriptor.coverage, lon, lat) then
      local x, y = localPoint(r, lat, lon)
      if safeAt(r, x, y) and covered(r, x - LAND_RADIUS, y - LAND_RADIUS, x + LAND_RADIUS, y + LAND_RADIUS) then
        return r.country, r.descriptor, x, y, r
      end
    end
  end
  if live then
    local r = live.sync()
    if r and insideAny(r.coverage, lon, lat) then
      local x, y = localPoint(r, lat, lon)
      if safeAt(r, x, y) and covered(r, x - LAND_RADIUS, y - LAND_RADIUS, x + LAND_RADIUS, y + LAND_RADIUS) then
        return r.country, r.descriptor, x, y, r
      end
    end
  end
end

local function touch() active.clock = active.clock + 1; return active.clock end

local function evict(cache, limit, protected, onRemove)
  local count = 0
  for _ in pairs(cache) do count = count + 1 end
  while count > limit do
    local oldest, oldestAt
    for key, entry in pairs(cache) do
      if not (protected and protected[key]) and (not oldestAt or entry.used < oldestAt) then oldest, oldestAt = key, entry.used end
    end
    if not oldest then break end
    cache[oldest] = nil
    if onRemove then onRemove(oldest) end
    count = count - 1
  end
end

-- A block file (2-3 MB in central Kyiv) in 256 KB reads with a pause between them: one read
-- was a 44 ms stretch of the generator (a zip entry inflates as it is read). Only in the
-- generation coroutine.
local function readPaused(path)
  if not exists(path) then error('missing mounted source: ' .. path) end
  local f = io.open(path, 'rb')
  if not f then error('cannot open mounted source: ' .. path) end
  local parts = {}
  local ioStats = state.stream.ioStats
  while true do
    local readTimer = hptimer()
    local s = f:read(262144)
    local ms = readTimer:stop()
    ioStats.readCount, ioStats.readMs = ioStats.readCount + 1, ioStats.readMs + ms
    ioStats.readMaxMs = math.max(ioStats.readMaxMs, ms)
    active.resumeReadMs = (active.resumeReadMs or 0) + ms
    if not s then break end
    parts[#parts + 1] = s
    if #s < 262144 then break end
    active.pause()
  end
  f:close()
  local concatTimer = hptimer()
  local data = table.concat(parts)
  local ms = concatTimer:stop()
  ioStats.concatCount, ioStats.concatMs = ioStats.concatCount + 1, ioStats.concatMs + ms
  ioStats.concatMaxMs = math.max(ioStats.concatMaxMs, ms)
  active.resumeConcatMs = (active.resumeConcatMs or 0) + ms
  return data
end

local function loadBlock(key, block)
  local hit = active.blocks[key]
  if hit then hit.used = touch(); return hit end
  local data = readPaused(block.path)
  active.pause()
  hit = {data = data, slots = cellformat.block(data), used = touch()}
  active.blocks[key] = hit
  -- One live cell is one block file. The country-pack limit of 6 would reread every tile.
  evict(active.blocks, blocksOf(active.region.data) == 1 and 64 or BLOCK_LIMIT)
  return hit
end

-- A cell of the landing region's grid made of a neighbour's (foreignOf). memo holds the
-- neighbour's cells decoded for this tile, moved already: the 2-4 of them under a cell are
-- shared by the tile's cells, and the generator drops the copies by id.
local function foreignCell(f, key, i, j, keep, memo, terrainOnly)
  local r = f.region
  local fs, fb = r.data.cellSize, blocksOf(r.data)
  local keepF
  if keep then
    local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
    for _, c in ipairs({{keep[1], keep[2]}, {keep[3], keep[2]}, {keep[1], keep[4]}, {keep[3], keep[4]}}) do
      local fx, fy = toForeign(f, c[1], c[2])
      x0, y0, x1, y1 = math.min(x0, fx), math.min(y0, fy), math.max(x1, fx), math.max(y1, fy)
    end
    keepF = {x0, y0, x1, y1}
  end
  memo = memo or {}
  local parts = {}
  local margin = cellformat.ROAD_MARGIN
  for _, c in ipairs(f.cells) do
    local rect = {c[1] * fs, c[2] * fs, (c[1] + 1) * fs, (c[2] + 1) * fs}
    -- A feature is stored in every cell it touches: one reaching the tile is in a cell that
    -- meets the tile's box, ROAD_MARGIN out. The other parts under this cell give elevation only
    -- (the grid, not the features: a tile parsed up to nine neighbour cells instead of 1-4).
    local whole = not terrainOnly and (not keepF or rect[1] <= keepF[3] + margin and rect[3] >= keepF[1] - margin
      and rect[2] <= keepF[4] + margin and rect[4] >= keepF[2] - margin)
    local base = f.prefix .. c[1] .. '_' .. c[2]
    local cell = memo[base] or (not whole and memo[base .. ':t'])
    if not cell then
      local blockKey = keyOf(math.floor(c[1] / fb), math.floor(c[2] / fb))
      local loaded = loadBlock(f.prefix .. blockKey, r.data.blocks[blockKey])
      local range = loaded.slots[c[1] % fb + (c[2] % fb) * fb]
      if not range then error('neighbour block lacks cell: ' .. base) end
      if whole then
        cell = cellformat.cell(loaded.data, range[1], range[2], rect[1], rect[2], rect, active.pause, keepF)
        moveFeatures(cell, f, active.pause)
        memo[base] = cell
      else
        cell = cellformat.terrain(loaded.data, range[1], range[2], rect, active.pause)
        memo[base .. ':t'] = cell
      end
    end
    parts[#parts + 1] = cell
  end
  local terrain, low = resampled(f, parts, i, j)
  active.lows[key] = active.lows[key] or low
  local out = {terrain = terrain, low = low, foreign = r.descriptor.id}
  for _, kind in ipairs({'roads', 'junctions', 'buildings', 'areas', 'lines', 'points'}) do
    local list = {}
    if not terrainOnly then
      for _, part in ipairs(parts) do
        for _, feature in ipairs(part[kind] or NONE_LIST) do list[#list + 1] = feature end
      end
    end
    out[kind] = list
  end
  return out
end

-- A source grid can contain 257 x 257 heights. It is read in buildTile's coroutine, so
-- check the same frame budget used by the decoder while finding the minimum as well.
local function minimumHeight(heights)
  local low = math.huge
  for i, h in ipairs(heights) do
    if h < low then low = h end
    if i % 8192 == 0 then active.pause() end
  end
  return low
end

-- keep: the tile's rectangle. A v2 cell is decoded for one tile and never cached: only the
-- features reaching the tile become tables, and decoded points are the bulk of the Lua heap the
-- game's collector walks every cycle (a dense 1 km cell is 6-10 MB of them). The block bytes
-- stay cached; a string costs the collector nothing.
local function loadCell(key, i, j, keep, memo)
  local hit = active.cells[key]
  if hit then hit.used = touch(); return hit.data end
  local d = active.region.data
  if d.schemaVersion == 2 then
    local b, s = blocksOf(d), d.cellSize
    local blockKey = keyOf(math.floor(i / b), math.floor(j / b))
    local block = d.blocks[blockKey]
    if not ownCell(active.region, i, j) then
      local f = foreignOf(i, j)
      if not f then error('missing source cell: ' .. key) end
      return foreignCell(f, key, i, j, keep, memo)
    end
    if block.memory and live and type(live.cell) == 'function' then
      local cell = live.cell(i, j)
      if type(cell) ~= 'table' or type(cell.terrain) ~= 'table' then error('missing live cell: ' .. key) end
      if not active.lows[key] then
        active.lows[key] = minimumHeight(cell.terrain.heights)
      end
      return cell
    end
    local loaded = loadBlock(blockKey, block)
    local range = loaded.slots[i % b + (j % b) * b]
    if not range then error('source block lacks cell: ' .. key) end
    -- the cell's elevation grid, decoded once for the tiles that share it; 16 grids of up to
    -- 66k numbers, which the collector walks too
    local grid = active.grids[key]
    if grid then grid.used = touch() else
      grid = {data = {}, used = touch()}
      active.grids[key] = grid
      evict(active.grids, 16)
    end
    local cell = cellformat.cell(loaded.data, range[1], range[2], i * s, j * s,
      {i * s, j * s, (i + 1) * s, (j + 1) * s}, active.pause, keep, grid.data)
    if not active.lows[key] then
      active.lows[key] = minimumHeight(cell.terrain.heights)
    end
    return cell
  end
  local descriptor = d.cells[key]
  if not descriptor then error('missing source cell: ' .. key) end
  local cell = read(descriptor.path)
  for _, field in ipairs({'roads', 'junctions', 'buildings', 'areas', 'lines', 'points'}) do
    if cell[field] ~= nil and not array(cell[field]) then error('source cell ' .. field .. ' must be an array') end
  end
  local terrain = cell.terrain
  if type(terrain) ~= 'table' or not rect(terrain.rect) or not finite(terrain.nx) or not finite(terrain.ny)
    or terrain.nx % 1 ~= 0 or terrain.ny % 1 ~= 0 or terrain.nx < 2 or terrain.ny < 2
    or terrain.nx > 257 or terrain.ny > 257 or not array(terrain.heights)
    or #terrain.heights ~= terrain.nx * terrain.ny then error('invalid source elevation grid') end
  for _, height in ipairs(terrain.heights) do if not finite(height) then error('invalid source elevation sample') end end
  local checked = 0
  local function coordinates(points, minimum)
    if not array(points) or #points < minimum then error('invalid source geometry coordinates') end
    for _, p in ipairs(points) do
      if not array(p) or (#p ~= 2 and #p ~= 3) then error('invalid source geometry point') end
      for _, v in ipairs(p) do if not finite(v) or math.abs(v) > 1e12 then error('non-finite source geometry point') end end
      checked = checked + 1
      if checked % 128 == 0 then coroutine.yield() end
    end
  end
  for _, field in ipairs({'roads', 'junctions', 'buildings', 'areas', 'lines', 'points'}) do
    for _, feature in ipairs(cell[field] or {}) do
      if type(feature) ~= 'table' or (feature.tags ~= nil and type(feature.tags) ~= 'table') then error('invalid source feature') end
      for _, n in ipairs({'width', 'height', 'minHeight'}) do
        if feature[n] ~= nil and not finite(feature[n]) then error('non-finite source feature ' .. n) end
      end
      if field == 'roads' or field == 'lines' then
        coordinates(feature.points, 2)
      elseif field == 'points' then
        coordinates({feature.pos}, 1)
      else
        if not array(feature.rings) or #feature.rings == 0 then error('invalid source polygon rings') end
        for _, ring in ipairs(feature.rings) do coordinates(ring, 3) end
      end
    end
  end
  if not active.lows[key] then
    active.lows[key] = minimumHeight(terrain.heights)
  end
  -- Publish the cell only after the yielding minimum pass has finished; otherwise a second
  -- tile could take a cached cell whose low is still missing if the first job is parked.
  active.cells[key] = {data = cell, used = touch()}
  evict(active.cells, CELL_LIMIT)
  return cell
end

local function tileCovered(r, i, j)
  local t = r.data.tileSize
  return covered(r, i * t, j * t, (i + 1) * t, (j + 1) * t)
end

-- A horizon tile may end past the package. Any overlapping source cell is enough: the mesh
-- omits samples the DEM does not cover and skirts that edge.
local function touchesCell(r, x0, y0, x1, y1)
  local s = r.data.cellSize
  for i = math.floor(x0 / s), math.ceil(x1 / s) - 1 do
    for j = math.floor(y0 / s), math.ceil(y1 / s) - 1 do
      if hasCell(r, i, j) then return true end
    end
  end
  return false
end

local function needSquare(r, x, y)
  local out, t = {}, r.data.tileSize
  for i = math.floor((x - LAND_RADIUS) / t), math.ceil((x + LAND_RADIUS) / t) - 1 do
    for j = math.floor((y - LAND_RADIUS) / t), math.ceil((y + LAND_RADIUS) / t) - 1 do
      if not tileCovered(r, i, j) then return nil end
      out[keyOf(i, j)] = {i, j}
    end
  end
  return out
end

local function fail(message)
  if state.job then state.job.state, state.job.stage, state.job.message = 'error', 'source', tostring(message) end
end

local function spawnValid(manifest)
  local sp = manifest and manifest.spawn
  return manifest and manifest.drivable == true and type(sp) == 'table' and vector(sp.pos, 3) and finite(sp.yaw)
end

local function completeLanding()
  local land = active and active.landing
  if not land or state.job.state ~= 'working' then return end
  local done, total = 0, 0
  for key in pairs(land.required) do total = total + 1; if active.tiles[key] then done = done + 1 end end
  state.job.progress = total > 0 and done / total or 0
  -- The tile under the requested point, as soon as it is built (job.early): the world leaves the
  -- old place, loads materials, warms the textures and spawns tiles while the rest of the square
  -- is built, instead of holding nine tiles of geometry (~900 MB of Lua heap, the engine's
  -- collector walking it) until the last one (docs/PERFORMANCE.md, "Висадка").
  if not state.job.early then
    local t = active.region.data.tileSize
    local entry = active.tiles[keyOf(math.floor(land.x / t), math.floor(land.y / t))]
    local sp = entry and entry.road and entry.road.spawn
    if sp and vector(sp.pos, 3) and finite(sp.yaw) then state.job.early = entry.road end
  end
  if done < total then return end
  if not land.selected then
    local best, distance
    for key in pairs(land.required) do
      local entry = active.tiles[key]
      if entry and spawnValid(entry.road) then
        local p = entry.road.spawn.pos
        local sq = needSquare(active.region, p[1], p[2])
        if sq then
          local d = (p[1] - land.x) ^ 2 + (p[2] - land.y) ^ 2
          if not distance or d < distance then best, distance = {key = key, square = sq}, d end
        end
      end
    end
    -- No road within reach (a summit, a desert, the tundra): the car stands on the ground at the
    -- point itself. Every tile's spawn there is that point on the DEM (its build centre is the
    -- landing); a road nearby still wins.
    if not best then
      local t = active.region.data.tileSize
      local key = keyOf(math.floor(land.x / t), math.floor(land.y / t))
      local entry = active.tiles[key]
      local sp = entry and entry.road and entry.road.spawn
      if sp and vector(sp.pos, 3) and finite(sp.yaw) and land.required[key] then
        best = {key = key, square = needSquare(active.region, sp.pos[1], sp.pos[2]) or {}}
        entry.road.offRoad = true
      end
    end
    if not best then fail('no_drivable_spawn: no road with a complete source neighbourhood'); return end
    land.selected = best.key
    for key, ij in pairs(best.square) do land.required[key] = ij end
    active.prioritiesDirty = true
    completeLanding()
    return
  end
  local entry = active.tiles[land.selected]
  local job, p = state.job, entry.road.spawn.pos
  job.state, job.stage, job.progress, job.manifest = 'ready', 'ready', 1, entry.road
  job.tile = entry.road.tile
  -- The DEM horizon replaces the spawn-minus-40 plane. A companion job that still
  -- passes a numeric horizonZ keeps that plane (world.lua skips it only when this is nil).
  job.horizonDem = true
  job.horizonZ = nil
  job.timings = {native = true}
  active.pose = {x = p[1], y = p[2], vx = 0, vy = 0}
  active.prioritiesDirty = true
end

-- Shared quality policy; fresh profiles start at Balanced, saved settings win.
local quality = require('ge/extensions/e2r/quality')
local pendingTune = quality.preset(50)
local realStyle = true
-- The parked cars' shapes (traffic_art.py parked_files): the fal models in a street's paints, as
-- Forest copies along the kerbs (generator.lua ROADS.parkedStatic); nil without the cooked models
local parkedShapes
local function parkedShapesOf()
  if parkedShapes == nil then
    local path = '/levels/e2r_world/art/traffic_models.json'
    local ok, data = pcall(function() return FS:fileExists(path) and jsonReadFile(path) or nil end)
    parkedShapes = ok and type(data) == 'table' and type(data.parked) == 'table' and #data.parked > 0 and data.parked or false
  end
  return parkedShapes or nil
end
-- The houses of the kit (housekit.lua, earthng/housekit), where this planet has them; M.houseKit =
-- false or E2R_HOUSE_KIT = false in the console keeps the generator's own houses (then land again)
local houseKitFound
function M.houseKitWanted()
  if M.houseKit == false or rawget(_G, 'E2R_HOUSE_KIT') == false then return false end
  if houseKitFound == nil then
    houseKitFound = FS:fileExists('/levels/e2r_world/art/houses/houses.materials.json') and true or false
  end
  return houseKitFound
end
-- The doors, shops and balconies of the blocks of flats (blockkit.lua, earthng/housekit/fronts.py),
-- where this planet has them; M.frontKit = false or E2R_FRONT_KIT = false in the console: kit.lua's own
local frontKitFound
function M.frontKitWanted()
  if M.frontKit == false or rawget(_G, 'E2R_FRONT_KIT') == false then return false end
  if frontKitFound == nil then
    frontKitFound = FS:fileExists('/levels/e2r_world/art/fronts/fronts.materials.json') and true or false
  end
  return frontKitFound
end
local unload

-- whether the land is drawn in the real pack's style (the other packs keep their own colours)
function M.isRealStyle() return realStyle end

function M.setRealStyle(value)
  local nextValue = value ~= false
  if realStyle == nextValue then return false end
  realStyle = nextValue
  if active and active.work and not active.workHorizon then
    active.work, active.workKey, state.stream.building = nil, nil, 0
  end
  if active then
    local keys = {}
    for key in pairs(active.tiles) do keys[#keys + 1] = key end
    for _, key in ipairs(keys) do unload(key); unload(key, 'far') end
  end
  return true
end

local function clampTune(tune)
  return quality.clamp(tune)
end

-- The worker pool on or off (the world's switch), and what it has done: {on, live, sent, done,
-- fell, waiting, ...workers.stats()}.
M.pool = function(on)
  if on ~= nil then REMOTE.on = on and REMOTE.workers ~= nil or false end
  local out = REMOTE.workers and REMOTE.workers.stats() or {}
  out.on, out.live, out.sent, out.finished, out.fell, out.lastError = REMOTE.on, REMOTE.live(), REMOTE.sent, REMOTE.done,
    REMOTE.fell, REMOTE.lastError
  local waiting = 0
  for _ in pairs(active and active.waiting or NONE_LIST) do waiting = waiting + 1 end
  out.waiting = waiting
  return out
end

-- A worker's job stops after its scene and builds its grass when asked (REMOTE.park); off: it
-- builds a tile to its end (test_world.py --no-park, E2R_PARK = false in the console).
M.park = function(on)
  if on ~= nil then REMOTE.park = on and true or false end
  return REMOTE.park ~= false
end

-- How pressing the pool's work is, for the workers' slice of a frame (workers.lua): 3 a near road
-- the car reaches within AHEAD.urgent s is missing, 2 one is due within PATH.owedS s, 1 near tiles
-- are owed, 0 only the far ring is left.
M.poolNeed = function()
  if not active then return 1 end
  -- (30.11: a fast car with the far tiles as its skin is carried by the far tile's own ground and
  -- roads until the near road is in, so a near road still owed is not an emergency there. With the
  -- near road asked for late, PATH.fastSeconds, it was "urgent" in 1416 of 10 224 frames of
  -- r7-nyc-nearlate, each a 10 ms slice of every worker: the mean frame 15.5 ms, 276 over 33 ms.)
  local pose = active.pose
  if PATH.skin and REMOTE.live() and MODE.name == 'auto' and pose
      and (pose.vx or 0) ^ 2 + (pose.vy or 0) ^ 2 >= PATH.sleeveFull ^ 2 then
    return (active.nearUrgent or active.nearOwed or active.nearWaiting) and 1 or 0
  end
  if active.nearUrgent then return 3 end
  if active.nearOwed then return 2 end
  return active.nearWaiting and 1 or 0
end

local function land(req)
  -- the jobs of the landing before this one
  for key in pairs(REMOTE.jobs) do REMOTE.drop(key) end
  REMOTE.jobs, REMOTE.bad = {}, {}
  ensure()
  req = type(req) == 'table' and req or {}
  state.job = {seq = req.seq, lat = req.lat, lon = req.lon, state = 'working', stage = 'source', progress = 0}
  local country, descriptor, x, y, r = at(req.lat, req.lon)
  if not r then fail('no_data: this point has no complete mounted source neighbourhood'); return state.job end
  active = {region = r, cells = {}, grids = {}, blocks = {}, tiles = {}, horizon = {}, failed = {}, clock = 0, everBuilt = {}, desired = {}, evicted = {}, epoch = 1,
    parked = {},   -- tile key -> {co}: a near tile whose road is out and whose scene waits (update)
    parkedGrass = {},   -- tile key -> {co}: the scene is out too, its grass waits
    lows = {},   -- cell key -> its lowest ground (world z), for the vista's relief
    foreign = {}, foreignNew = 0,   -- cells from neighbour regions (foreignOf)
    epochPoint = {x, y}, prioritiesDirty = true, startupPinned = true,
    manifests = setmetatable({}, {__mode = 'v'}),
    landing = {x = x, y = y, required = needSquare(r, x, y)}, pose = {x = x, y = y, vx = 0, vy = 0}}
  -- Generation hands the frame back only when update()'s budget is spent. A yield at every
  -- pause point (thousands per tile) capped the work per frame by the number of resumes and
  -- broke LuaJIT's traces in every hot loop. The clock is read at every point: read at every
  -- 8th, a city tile's triangle loop ran 512 triangles past the budget, and the frame took
  -- 12-20 ms of a 4 ms budget (Kyiv stream bench at 20 m/s: p99 18.6 -> 8.7 ms, the same
  -- work a millisecond).
  local a = active
  active.pause = function()
    if a.timer and a.timer:stop() >= a.budget then coroutine.yield() end
  end
  state.stream = {region = descriptor.id, country = country.id, live = country.id == 'live' or nil,
    tile = r.data.tileSize, generator = 'earthng-lua-v1',
    geo = affineAt(r, x, y), bounds = r.data.bounds, ready = {}, scenes = {}, grass = {}, far = {}, horizon = {}, wanted = {}, readyCount = 0,
    building = 0, queued = 0, failed = active.failed, built = 0, rebuilds = 0, horizonBuilt = 0, horizonRebuilds = 0,
    meanBuildSeconds = 0, loadRadius = 1000, farRadius = 3000, farFast = 25,
    -- where the generator's time went (ms) and the parked builds given up, for the reports
    spentMs = {road = 0, scene = 0, grass = 0, far = 0, horizon = 0}, stageMs = {}, lost = {scene = 0, grass = 0},
    ioStats = {readCount = 0, readMs = 0, readMaxMs = 0, concatCount = 0, concatMs = 0, concatMaxMs = 0},
    horizonRadius = HORIZON_RADIUS, horizonDem = true}
  -- Read once per landing. Missing is a no-op; malformed files never break a world.
  active.manual, state.stream.manualError = manual.load(function(lat, lon) return localPoint(r, lat, lon) end)
  active.editorRev = 0
  active.editorObjects, state.stream.editorObjectsError = manualEditor.load(function(lat, lon) return editorPoint(r, lat, lon) end)
  active.editorObjects, active.editorRev = manualEditor.reconcile(nil, active.editorObjects, active.editorRev)
  M.loadEdits()
  if state.stream.editorObjectsError and type(log) == 'function' then
    log('E', 'e2r_manual_editor', 'Cannot load ' .. manualEditor.path .. ': ' .. state.stream.editorObjectsError)
  end
  if state.stream.manualError and type(log) == 'function' then
    log('E', 'e2r_manual', 'Cannot load ' .. manual.path .. ': ' .. state.stream.manualError)
  elseif #active.manual > 0 and type(log) == 'function' then
    log('I', 'e2r_manual', 'loaded ' .. #active.manual .. ' objects from ' .. manual.path)
  end
  if pendingTune then
    active.tune = pendingTune
    state.stream.loadRadius = pendingTune.nearM
    state.stream.farRadius = pendingTune.farM
  end
  state.stream.mode = MODE.name
  state.job.region, state.job.country, state.job.tileSize = descriptor.id, country.id, r.data.tileSize
  state.job.generator = state.stream.generator
  return state.job
end

local function priorities()
  local a, out = active, {}
  if not a then return out end
  local p, t, st = a.pose, a.region.data.tileSize, state.stream
  local speed = math.sqrt((p.vx or 0) ^ 2 + (p.vy or 0) ^ 2)
  local tune = a.tune or {}
  local radius, farRadius = tune.nearM or 1000, tune.farM or 3000
  st.loadRadius, st.farRadius = radius, farRadius
  local ux, uy = speed > 0 and (p.vx or 0) / speed or 0, speed > 0 and (p.vy or 0) / speed or 0
  local ext = t / 2 * (math.abs(ux) + math.abs(uy))
  local keepBack = math.max(AHEAD.backM, speed * AHEAD.backS) + ext
  -- the path read ahead and the bubble round the car (PATH)
  -- (PATH.fastSeconds, 30.11: with the far tiles as the land's skin a fast car asks for the near
  -- road late. A tile was wanted far 40 s ahead and near 24 s ahead: 16 s for its far job to be
  -- built and its files let in, and where that was not enough the far job was given up and the near
  -- road stood on bare land, r6-nyc-sceneoff: no buildings at the camera in 18 % of the frames,
  -- every one of them a near road with no far tile before it. The far tile carries the car until
  -- the near road is in: it collides as ground and roads.)
  -- (only where the scenes stop, PATH.lateFrom..sceneOff: under it the near tiles are what the
  -- driver looks at and are asked for PATH.seconds ahead, 1.12)
  local skinSpeed = PATH.skin and REMOTE.live() and MODE.name == 'auto'
    and math.max(0, math.min(1, (speed - PATH.lateFrom) / math.max(1, PATH.sceneOff - PATH.lateFrom))) or 0
  local nearSeconds = PATH.seconds + (PATH.fastSeconds - PATH.seconds) * skinSpeed
  local look = math.min(math.max(radius, PATH.reach), math.max(radius * PATH.minShare, speed * nearSeconds))
  local wb = math.max(0, math.min(1, (speed - AHEAD.slow) / (AHEAD.fast - AHEAD.slow)))
  local bubble = radius * PATH.stopShare * (1 - wb) + PATH.bubbleFast * wb
  -- A tile that stands near stays near inside the bubble of a slow car, whatever the speed: the
  -- narrow bubble is there to ask for fewer new tiles, and it also gave up the built ones, so a
  -- car pulling away saw the streets beside it turn into far tiles from 40 km/h on (the user,
  -- 23.11: the models are replaced too early). Tiles behind the car still go (keepBack).
  local bubbleBuilt = radius * PATH.stopShare
  local pace = math.max(speed, 5)
  local extreme = MODE.name ~= 'auto'
  -- the cheapest cost of the path in each tile (pose.path). Without a path from the renderer (a
  -- test without world.lua, an older world) the heading's line stands in: a tile within
  -- PATH.half m of it costs its distance along it plus AHEAD.across times its distance across.
  -- Standing still there is no line, only the bubble.
  local path = a.pathCost
  local line = not path and speed > 1
  st.look, st.bubble = look, bubble
  -- The far ring: a disk while slow, a sleeve along the path at speed (PATH.sleeveFrom..Full)
  local ws = math.max(0, math.min(1, (speed - PATH.sleeveFrom) / (PATH.sleeveFull - PATH.sleeveFrom)))
  -- held at its highest for PATH.sleeveHoldS: a car braking and speeding up round 15 m/s (the test's
  -- autopilot: 30 crossings in 600 s) changed the ring's edge every time, and a 1000 m horizon block
  -- one of whose quadrants left the ring became four 500 m ones (out/perf p44-user-s: 53 horizon
  -- blocks taken again after native stopped wanting them, dropped at 15.6 m/s)
  local now, hold = a.elapsed or 0, a.sleeveHold
  if not hold or ws >= hold[1] or now - hold[2] >= PATH.sleeveHoldS then hold = {ws, now}; a.sleeveHold = hold end
  ws = hold[1]
  if extreme then ws = 0 end
  local farHalf = farRadius * (1 - ws) + PATH.farSleeve * ws
  local farBack = farRadius * (1 - ws) + t * .25 * ws
  local horizonHalf = HORIZON_RADIUS * (1 - ws) + PATH.horizonSleeve * ws
  local horizonBack = HORIZON_RADIUS * (1 - ws) + t * ws
  st.farHalf = farHalf
  -- the path's own tiles and the ones beside each of them are far ground at any speed
  local beside
  if ws > 0 and path then
    beside = {}
    for key in pairs(path) do
      local si, sj = key:match('^(-?%d+)_(-?%d+)$')
      si, sj = tonumber(si), tonumber(sj)
      if si then
        for di = -1, 1 do
          for dj = -1, 1 do beside[keyOf(si + di, sj + dj)] = true end
        end
      end
    end
  end
  local function nearTile(i, j, key, cx, cy, along)
    local nx, ny = math.max(i * t, math.min(p.x, (i + 1) * t)), math.max(j * t, math.min(p.y, (j + 1) * t))
    local edge = math.sqrt((nx - p.x) ^ 2 + (ny - p.y) ^ 2)
    local cached = a.tiles[key]
    local margin = cached and cached.road and PATH.keep or 0
    -- (whole: its scene is out too. A road alone would ask for its scene at speed.)
    local whole = cached and cached.road and cached.scene and not cached.sceneLost
    local cost = path and path[key]
    if line and along > 0 then
      local acrossE = math.max(0, math.abs((cx - p.x) * uy - (cy - p.y) * ux) - ext)
      if acrossE <= PATH.half then cost = math.max(0, along - ext) + AHEAD.across * acrossE end
    end
    local onPath = cost and cost <= look + margin
    local inBubble = edge <= (whole and math.max(bubble, bubbleBuilt) or bubble) + margin
    if inBubble or onPath then
      local round = edge * (along < 0 and speed > 1 and AHEAD.back or 1)
      -- beside the way (the bubble's and the corridor's tiles, PATH.side): near, and never a road
      -- the frame or the workers are hurried for (nearPending). With the corridor every tile beside
      -- a fast car was "due within seconds": at 100 km/h through Kyiv the workers had their 10 ms
      -- slice in 1369 frames against 283, and the frame went 12.0 -> 17.7 ms (out/goal/g3-city-28).
      local own = onPath and (not path or (a.pathOwn and a.pathOwn[key]) or (line and along > 0))
      return math.min(inBubble and round / pace or math.huge, onPath and cost / pace or math.huge), not own
    end
  end
  -- The camera's look in screenshot mode (MODE.look, a unit vector): cosines of the two sectors
  local shot = MODE.name == 'screenshot' and MODE.look and quality.SHOT or nil
  local shotCos, shotNearCos = shot and math.cos(math.rad(shot.half)), shot and math.cos(math.rad(shot.nearHalf))
  -- the share of the look a tile's centre lies along (1 dead ahead); a tile round the camera counts
  local function lookCos(cx, cy, d)
    if d <= t then return 1 end
    return ((cx - p.x) * MODE.look[1] + (cy - p.y) * MODE.look[2]) / d
  end
  local farReach = shot and math.max(farRadius, shot.reach) or farRadius
  -- The far ground along the path by time, not by the ring's metres (30.11, PATH.skinS): at 250 km/h
  -- a ring of 2400 m is 35 s of road, and the tile 2 km ahead entered it 6 s before the car was
  -- there (r1-nyc-base: no ground 2 km ahead in 58 % of the frames). Only inside the sleeve.
  -- (the speed capped at PATH.skinMaxSpeed: a camera that jumps, a teleport, has the speed of its
  -- jump for a few frames, and the reach, hundreds of km then, made the loop below walk millions of
  -- tiles: seven frames of 3 s each at the start of r10-nyc-final)
  local skinAhead = PATH.skin and not extreme and ws > 0 and math.min(speed, PATH.skinMaxSpeed) * PATH.skinS or 0
  if skinAhead > farReach then farReach = skinAhead end
  st.farReach = farReach
  -- the tiles left behind at speed (AHEAD.behindFrom), by (i, j); a long drive's marks go at 4000
  if not a.leftBehind or (a.leftBehindN or 0) > 4000 then a.leftBehind, a.leftBehindN = {}, 0 end
  local left = a.leftBehind
  local ex, ey = p.x + ux * (line and look or 0), p.y + uy * (line and look or 0)
  local span = PATH.half + t
  for i = math.floor(math.min(p.x - farReach, ex - span) / t), math.floor(math.max(p.x + farReach, ex + span) / t) do
    for j = math.floor(math.min(p.y - farReach, ey - span) / t), math.floor(math.max(p.y + farReach, ey + span) / t) do
      local cx, cy = (i + 0.5) * t, (j + 0.5) * t
      local farD = math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2)
      local along = (cx - p.x) * ux + (cy - p.y) * uy
      local across = math.abs((cx - p.x) * uy - (cy - p.y) * ux)
      -- the renderer drops tiles well behind the car at speed (world.lua updateTiles, behind());
      -- wanting them back here — even as far ground — rebuilt each one after it was dropped.
      -- The tile under the car is never "behind": past mid-tile its centre is rearwards, and
      -- dropping it made the road under the wheels vanish and reload every few hundred metres.
      local underfoot = i == math.floor(p.x / t) and j == math.floor(p.y / t)
      local behind = speed >= AHEAD.behindFrom and not underfoot and along < 0 and farD > keepBack
      local lid = (i + 32768) * 65536 + j + 32768
      if behind then
        if not left[lid] then left[lid] = true; a.leftBehindN = (a.leftBehindN or 0) + 1 end
      elseif left[lid] then
        if underfoot or along >= 0 or farD <= keepBack then left[lid] = nil else behind = true end
      end
      if tileCovered(a.region, i, j) then
        local key = keyOf(i, j)
        local eta, beside1 = nil, nil
        if underfoot then eta = 0 elseif not behind then eta, beside1 = nearTile(i, j, key, cx, cy, along) end
        local seen = shot and farD <= shot.reach and lookCos(cx, cy, farD) or nil
        if not eta and seen and seen >= shotNearCos and farD <= shot.near then
          -- along the look: after the tiles round the car, the nearest first
          eta = 30 + farD / pace
        end
        if eta then
          out[key] = {i = i, j = j, priority = eta, size = t, side = beside1 or nil}
        elseif seen and seen >= shotCos and farD > farRadius then
          -- the land the camera looks at, past the far ring: whole far tiles, the nearest first
          out[key] = {i = i, j = j, far = true, decor = true, trees = true, priority = 1e6 + farD, size = t}
        elseif (farD <= farRadius or (along > 0 and along <= skinAhead and across <= farHalf)) and not behind
            and along >= -farBack and (across <= farHalf or (beside and beside[key])) then
          -- Ground ahead and beside the path. Buildings and trees are the part that used to churn
          -- the far ring above 90 km/h; they wait until the car slows down. Behind the keep
          -- bubble stays out so unload is not undone by a far rebuild. At speed the ground the
          -- car is driving towards goes first, not the nearest: what it passes within three
          -- seconds would stand behind it by the time it was built.
          local order = math.max(0, along) + 2 * across + (along < speed * 3 and 4000 or 0)
          -- (PATH.skin, 30.11: with the tile workers a far tile keeps its buildings and its trees'
          -- cards at any speed. Above 90 km/h it had neither, and at 250 km/h, where no near scene
          -- is ever on time, a city was bare ground with roads. The far palette made such a tile
          -- two shape files; the churn this guarded against was a tile built again each time the
          -- speed crossed the line.)
          local skin = PATH.skin and REMOTE.live()
          -- (the player's layer farDecor off: a far tile is its ground and roads alone)
          local dressed = not (M.layers and M.layers.farDecor == false)
          out[key] = {i = i, j = j, far = true, decor = dressed and (extreme or skin or speed <= st.farFast),
            trees = dressed and (extreme or skin or speed <= PATH.treesFast),
            priority = 1e6 + farD * (1 - ws) + order * ws, size = t}
        end
      end
    end
  end
  -- the path past the far ring (a fast drive reads it up to PATH.reach)
  for key, cost in pairs(path or NONE_LIST) do
    if not out[key] and cost <= look then
      local i, j = key:match('^(-?%d+)_(-?%d+)$')
      i, j = tonumber(i), tonumber(j)
      if i and tileCovered(a.region, i, j) then
        out[key] = {i = i, j = j, priority = cost / pace, size = t, side = not (a.pathOwn and a.pathOwn[key]) or nil}
      end
    end
  end
  -- DEM-only horizon past the far ring. A 1000 m block is one mesh when all four of its
  -- 500 m quadrants sit in the annulus, so it shares edges with the far tiles and does not
  -- cover them. A ragged quadrant is its own 500 m mesh. Past 5 km only the vista (above).
  local function centreDistance(cx, cy)
    return math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2)
  end
  -- The vista's relief: the camera over the lowest ground of the cells decoded within 5 km.
  local outer = HORIZON_RADIUS
  -- the far view (far.lua) draws past the horizon from the pack's own rasters: no vista then
  if p.z and speed < VISTA_SPEED and not M.farActive then
    local low, cs = math.huge, a.region.data.cellSize
    for key, h in pairs(a.lows) do
      local ci, cj = key:match('^(-?%d+)_(-?%d+)$')
      ci, cj = tonumber(ci), tonumber(cj)
      if ci and h < low and centreDistance((ci + .5) * cs, (cj + .5) * cs) <= HORIZON_RADIUS then low = h end
    end
    if p.z - low >= VISTA_RELIEF then outer = VISTA_RADIUS end
  end
  st.horizonRadius, st.vista = outer, outer > HORIZON_RADIUS and outer or nil
  -- Past the vista the land is a plane at the lowest ground it has found, in that place's ground
  -- (the sea where it is the sea), for world.lua to lay out under the haze
  st.vistaLow, st.vistaGround = nil, nil
  if st.vista then
    local low, lowKey, cs = math.huge, nil, a.region.data.cellSize
    for key, h in pairs(a.lows) do
      local ci, cj = key:match('^(-?%d+)_(-?%d+)$')
      ci, cj = tonumber(ci), tonumber(cj)
      if ci and h < low and centreDistance((ci + .5) * cs, (cj + .5) * cs) <= outer then low, lowKey = h, {ci, cj} end
    end
    if lowKey then
      local sea = finite(a.region.data.seaLevel) and a.region.data.seaLevel or 20
      local cx, cy, geo = (lowKey[1] + .5) * cs, (lowKey[2] + .5) * cs, a.region.data.geo
      local wet = low <= sea + .5 and not (BIOME and BIOME.inland(geo, cx, cy))
      local place = BIOME and BIOME.available() and BIOME.at(geo, cx, cy)
      st.vistaLow = wet and sea + .3 or low - 15
      st.vistaGround = wet and 'water' or (place and PLANE_GROUND[place.group]) or 'forest'
    end
  end
  -- 4 km vista blocks whose 500 m quadrants all lie past 5 km and within the vista
  -- 4 km vista blocks: every 500 m quadrant past 5 km, the block reaching into the vista (the
  -- outer edge goes out a little past VISTA_RADIUS in whole blocks: 1 km tiles there were ~600)
  local vistaBlocks = {}
  if outer > HORIZON_RADIUS then
    local half = t / 2
    for vi = math.floor((p.x - outer) / VISTA_BLOCK), math.floor((p.x + outer) / VISTA_BLOCK) do
      for vj = math.floor((p.y - outer) / VISTA_BLOCK), math.floor((p.y + outer) / VISTA_BLOCK) do
        local x0, y0 = vi * VISTA_BLOCK, vj * VISTA_BLOCK
        -- the quadrant centre nearest the camera
        local nx = math.max(x0 + half, math.min(x0 + VISTA_BLOCK - half, p.x))
        local ny = math.max(y0 + half, math.min(y0 + VISTA_BLOCK - half, p.y))
        local near = centreDistance(nx, ny)
        if near > HORIZON_RADIUS and near <= outer and touchesCell(a.region, x0, y0, x0 + VISTA_BLOCK, y0 + VISTA_BLOCK) then
          vistaBlocks[vi * 100000 + vj] = true
          local cx, cy = x0 + VISTA_BLOCK / 2, y0 + VISTA_BLOCK / 2
          out[string.format('v4000:%d_%d', vi, vj)] = {i = vi, j = vj, horizon = true, vista = true, far = true,
            decor = false, size = VISTA_BLOCK, step = VISTA_STEP, priority = 3e6 + centreDistance(cx, cy), x = cx, y = cy}
        end
      end
    end
  end
  -- Each 500 m quadrant outside the far ring is horizon to 5 km (full cells, as before) and vista
  -- past it (elevation only): a 1 km block whose four quadrants are alike is one mesh, else one
  -- mesh a quadrant. Quadrants inside a vista block are left to it.
  local minX, maxX = p.x - outer, p.x + outer
  local minY, maxY = p.y - outer, p.y + outer
  for bi = math.floor(minX / HORIZON_BLOCK), math.floor(maxX / HORIZON_BLOCK) do
    for bj = math.floor(minY / HORIZON_BLOCK), math.floor(maxY / HORIZON_BLOCK) do
      local inVista = vistaBlocks[math.floor(bi * HORIZON_BLOCK / VISTA_BLOCK) * 100000 + math.floor(bj * HORIZON_BLOCK / VISTA_BLOCK)]
      local quads = {{2 * bi, 2 * bj}, {2 * bi + 1, 2 * bj}, {2 * bi, 2 * bj + 1}, {2 * bi + 1, 2 * bj + 1}}
      local horizon, vista = {}, {}
      for _, q in ipairs(inVista and NONE_LIST or quads) do
        local cx, cy = (q[1] + 0.5) * t, (q[2] + 0.5) * t
        local dist = centreDistance(cx, cy)
        -- the DEM horizon is a full ring while slow (cheap meshes) and the path's sleeve at speed
        local alongH = (cx - p.x) * ux + (cy - p.y) * uy
        local acrossH = math.abs((cx - p.x) * uy - (cy - p.y) * ux)
        if ws > 0 and (alongH < -horizonBack or acrossH > horizonHalf) then
        elseif shot and out[keyOf(q[1], q[2])] then
          -- (the camera's sector has this land as a tile of its own)
        elseif dist > farRadius and dist <= HORIZON_RADIUS then
          horizon[#horizon + 1] = {i = q[1], j = q[2], d = dist, x = cx, y = cy}
        elseif dist > HORIZON_RADIUS and dist <= outer then
          vista[#vista + 1] = {i = q[1], j = q[2], d = dist, x = cx, y = cy}
        end
      end
      for _, set in ipairs({{horizon, 'h', 2e6, false, HORIZON_STEP}, {vista, 'v', 3e6, true, 200}}) do
        local list, prefix, base, isVista, coarse = set[1], set[2], set[3], set[4], set[5]
        if #list == 4 then
          local cx, cy = (bi + 0.5) * HORIZON_BLOCK, (bj + 0.5) * HORIZON_BLOCK
          local x0, y0 = bi * HORIZON_BLOCK, bj * HORIZON_BLOCK
          if touchesCell(a.region, x0, y0, x0 + HORIZON_BLOCK, y0 + HORIZON_BLOCK) then
            out[string.format('%s1000:%d_%d', prefix, bi, bj)] = {i = bi, j = bj, horizon = true, vista = isVista or nil,
              far = true, decor = false, size = HORIZON_BLOCK, step = coarse, priority = base + centreDistance(cx, cy), x = cx, y = cy}
          end
        else
          for _, q in ipairs(list) do
            local x0, y0 = q.i * t, q.j * t
            if touchesCell(a.region, x0, y0, x0 + t, y0 + t) then
              out[string.format('%s500:%d_%d', prefix, q.i, q.j)] = {i = q.i, j = q.j, horizon = true, vista = isVista or nil,
                far = true, decor = false, size = t, step = isVista and 100 or HORIZON_STEP, priority = base + q.d, x = q.x, y = q.y}
            end
          end
        end
      end
    end
  end
  if a.landing and state.job.state == 'working' then
    for key, ij in pairs(a.landing.required) do
      local dx, dy = (ij[1] + 0.5) * t - a.landing.x, (ij[2] + 0.5) * t - a.landing.y
      out[key] = {i = ij[1], j = ij[2], priority = -1e12 + dx * dx + dy * dy}
    end
  end
  st.wanted = {}
  local tiles, horizons = 0, 0
  for key, wanted in pairs(out) do
    st.wanted[key] = wanted.priority
    if not wanted.horizon then tiles = tiles + 1 else horizons = horizons + 1 end
  end
  a.horizonWanted = horizons
  -- The cache holds the whole wanted set. At OASIS (1.4 km near, 4 km far) that is ~230 tiles,
  -- over TILE_LIMIT: the far ring evicted itself, and a parked camera kept the holes for good
  -- (Innsbruck's Nordkette floated over the town as a ribbon of horizon).
  a.tileLimit = math.max(TILE_LIMIT, tiles + 16)
  a.desired = out
  a.prioritiesDirty = false
  return out
end

local function geometrySize(manifest)
  local triangles, vertices = 0, 0
  if not manifest then return triangles, vertices end
  for _, item in ipairs(manifest.items or {}) do
    if type(item.meshes) == 'table' then
      triangles = triangles + (finite(item.triangles) and item.triangles or 0)
      for _, mesh in ipairs(item.meshes) do vertices = vertices + #(mesh.verts or {}) end
    end
  end
  return triangles, vertices
end

-- Geometry still held only here. A layer the renderer has taken (manifest()) is queued for
-- spawning there: evicting it frees nothing and made the next update build the tile again.
local function entrySize(entry)
  local triangles, vertices = 0, 0
  for _, layer in ipairs({'road', 'scene', 'far', 'horizon'}) do
    if not entry[layer .. 'Taken'] then
      local t, v = geometrySize(entry[layer])
      triangles, vertices = triangles + t, vertices + v
    end
  end
  return triangles, vertices
end

local function inRenderer(entry)
  return (entry.roadTaken and not entry.roadDelivered) or (entry.sceneTaken and not entry.sceneDelivered)
    or (entry.farTaken and not entry.farDelivered)
end

local function trimTiles()
  local a, st = active, state.stream
  local count, triangles, vertices, cellCount = 0, 0, 0, 0
  for _ in pairs(a.cells) do cellCount = cellCount + 1 end
  -- nearT, nearV: the geometry of the tiles wanted near. It cannot be thrown out (below), so it
  -- does not count against the budget either: while a town's near tiles waited for the renderer,
  -- each of them over the whole budget, every far tile was thrown out the moment it was built
  -- and built again once it "fitted" (shot-04, a camera at rest: 361 far layers built for
  -- nothing in 200 s; a drive through a town paid the same). The far tiles' own share is held
  -- by update()'s `full`.
  local nearT, nearV = 0, 0
  local function nearWanted(key)
    local want = a.desired[key]
    return want and not want.far and not want.horizon
  end
  for key, entry in pairs(a.tiles) do
    count, triangles, vertices = count + 1, triangles + (entry.triangles or 0), vertices + (entry.vertices or 0)
    if nearWanted(key) then nearT, nearV = nearT + (entry.triangles or 0), nearV + (entry.vertices or 0) end
  end
  local limit = a.tileLimit or TILE_LIMIT
  local triangleLimit, vertexLimit = TRIANGLE_LIMIT * MODE.cache, VERTEX_LIMIT * MODE.cache
  while count > limit or triangles - nearT > triangleLimit or vertices - nearV > vertexLimit do
    -- Over the geometry budget only an entry that holds geometry helps. Delivered layers weigh
    -- nothing: evicting them freed no triangles, dropped the whole far ring's bookkeeping and
    -- rebuilt it at the next epoch while its meshes were still on screen.
    local anyEntry = count > limit
    local worst, worstPriority, oldest
    for key, entry in pairs(a.tiles) do
      local required = a.landing and a.startupPinned and a.landing.required[key]
      local selected = a.startupPinned and a.landing and a.landing.selected == key
      local want = a.desired[key]
      local priority = want and want.priority or 1e20
      local helps = anyEntry or entry.triangles > 0 or entry.vertices > 0
      -- A near tile the renderer has yet to take stays: a tile of central Kyiv alone is over
      -- TRIANGLE_LIMIT (140k), so each one was evicted unseen and built again at the next epoch,
      -- and at 9 m/s the car drove through a city of bare roads (rebuilds 17 of 37 builds).
      if want and not want.far and not want.horizon and not anyEntry then helps = false end
      -- a tile whose road is out and whose scene is being built or parked (update) stays
      local building = (a.parked and a.parked[key]) or (a.parkedGrass and a.parkedGrass[key])
        or (a.work and a.workKey == key and not a.workFar and not a.workHorizon)
      if helps and not required and not selected and not building and not inRenderer(entry) and (not worst or priority > worstPriority or (priority == worstPriority and entry.used < oldest)) then
        worst, worstPriority, oldest = key, priority, entry.used
      end
    end
    if not worst then break end -- The startup neighbourhood is the minimum working set.
    local removed = a.tiles[worst]
    count, triangles, vertices = count - 1, triangles - removed.triangles, vertices - removed.vertices
    if nearWanted(worst) then nearT, nearV = nearT - removed.triangles, nearV - removed.vertices end
    a.tiles[worst] = nil
    if removed.road then a.evicted[worst .. ':road'] = a.epoch end
    if removed.far then
      st.farEvicted = (st.farEvicted or 0) + 1   -- for the reports: far layers thrown out of the cache
      a.evicted[worst .. ':far'] = a.epoch
      -- its size: built again in this epoch once it fits (update)
      a.evictedSize = a.evictedSize or {}
      a.evictedSize[worst] = {removed.triangles, removed.vertices}
    end
    st.ready[worst], st.scenes[worst], st.grass[worst], st.far[worst] = nil, nil, nil, nil
  end
  local readyCount = 0
  for _, entry in pairs(a.tiles) do if entry.road then readyCount = readyCount + 1 end end
  st.readyCount, st.cachedTiles, st.cachedCells = readyCount, count, cellCount
  st.cachedTriangles, st.cachedVertices = triangles, vertices
  -- (what counts against the budget: update() builds an evicted far tile again when it fits)
  st.cachedSpareTriangles, st.cachedSpareVertices = triangles - nearT, vertices - nearV
  st.cacheLimits = {tiles = limit, cells = CELL_LIMIT, triangles = triangleLimit, vertices = vertexLimit}
  st.cacheOverBudget = count > limit or triangles - nearT > triangleLimit or vertices - nearV > vertexLimit
end

local function trimHorizon()
  local a, st = active, state.stream
  if not a then return end
  local count, triangles = 0, 0
  for _, entry in pairs(a.horizon) do
    count, triangles = count + 1, triangles + (entry.triangles or 0)
  end
  local limit = math.max(HORIZON_TILE_LIMIT, (a.horizonWanted or 0) + 16)
  while count > limit or triangles > HORIZON_TRIANGLE_LIMIT * (limit > HORIZON_TILE_LIMIT and 2 or 1) do
    local worst, worstPriority, oldest
    for key, entry in pairs(a.horizon) do
      local priority = a.desired[key] and a.desired[key].priority or 1e20
      local held = entry.horizonTaken and not entry.horizonDelivered
      if not held and (not worst or priority > worstPriority or (priority == worstPriority and entry.used < oldest)) then
        worst, worstPriority, oldest = key, priority, entry.used
      end
    end
    if not worst then break end
    local removed = a.horizon[worst]
    count, triangles = count - 1, triangles - (removed.triangles or 0)
    a.horizon[worst], st.horizon[worst] = nil, nil
    a.evicted[worst .. ':horizon'] = a.epoch
  end
  st.horizonTiles, st.horizonTriangles = count, triangles
  st.horizonResident = count
end

-- A cell's elevation grid alone, for a vista block (16 cells of 1 km): nothing else decoded.
local function loadTerrain(key, i, j, memo)
  local d = active.region.data
  if d.schemaVersion ~= 2 then return loadCell(key, i, j) end
  if not ownCell(active.region, i, j) then
    local f = foreignOf(i, j)
    if not f then error('missing source cell: ' .. key) end
    return foreignCell(f, key, i, j, nil, memo, true)
  end
  local b, s = blocksOf(d), d.cellSize
  local blockKey = keyOf(math.floor(i / b), math.floor(j / b))
  local block = d.blocks[blockKey]
  if block and block.memory and live and type(live.cell) == 'function' then
    local cell = live.cell(i, j)
    if type(cell) ~= 'table' or type(cell.terrain) ~= 'table' then error('missing live cell: ' .. key) end
    if not cell.low then
      cell.low = minimumHeight(cell.terrain.heights)
    end
    active.lows[key] = active.lows[key] or cell.low
    return {terrain = cell.terrain, low = cell.low, roads = {}, junctions = {}, buildings = {},
      areas = {}, lines = {}, points = {}}
  end
  local loaded = loadBlock(blockKey, block)
  local range = loaded.slots[i % b + (j % b) * b]
  if not range then error('source block lacks cell: ' .. key) end
  local cell = cellformat.terrain(loaded.data, range[1], range[2], {i * s, j * s, (i + 1) * s, (j + 1) * s}, active.pause)
  active.lows[key] = active.lows[key] or cell.low
  return cell
end

-- are there workers to build with
function REMOTE.live()
  return REMOTE.on and REMOTE.workers ~= nil and REMOTE.workers.count() > 0
end

-- Can the pool build this tile (near, far, a horizon or vista block): its cells are all the
-- region's own packed cells. A worker reads the pack by itself, so a tile with a neighbour
-- region's cells, a live window's or a manual plan stays here (the player's editor objects and edits
-- travel with the job as data: options.editorItems, options.edits); so
-- does a near one drawn in the pack's Sentinel-2 sheets (s2.lua makes their materials in this VM)
-- and one a worker failed at.
function REMOTE.fits(key, wanted)
  if not REMOTE.live() or REMOTE.bad[key] then return false end
  local r = active.region
  local d = r.data
  if d.schemaVersion ~= 2 or blocksOf(d) ~= cellformat.BLOCK then return false end
  if #active.manual > 0 then return false end
  if sheetsOf(r, wanted, realStyle) then return false end
  local size = wanted.size or d.tileSize
  local x0, y0, s, pad, b = wanted.i * size, wanted.j * size, d.cellSize, 40, cellformat.BLOCK
  for i = math.floor((x0 - pad) / s), math.ceil((x0 + size + pad) / s) - 1 do
    for j = math.floor((y0 - pad) / s), math.ceil((y0 + size + pad) / s) - 1 do
      if not ownCell(r, i, j) then
        if hasCell(r, i, j) then return false end
      elseif d.blocks[keyOf(math.floor(i / b), math.floor(j / b))].memory then
        return false
      end
    end
  end
  return true
end

-- Whether tiles get the roadside's ready-made pieces (roadside.lua: 0.41's kit). M.roadsideKit:
-- the player's switch; the module is missing in a planet older than it and in a bench.
function M.roadsideWanted()
  local ok, kit = pcall(require, 'ge/extensions/e2r/roadside')
  return ok and type(kit) == 'table' and type(kit.wanted) == 'function' and kit.wanted(M.roadsideKit) or false
end

-- The ground's ready-made pieces (groundkit.lua): the families of shapes this game has, or false.
-- M.groundKit: the player's switch (nil: the console's E2R_GROUNDKIT, then the module's default).
function M.groundKitWanted()
  local ok, kit = pcall(require, 'ge/extensions/e2r/groundkit')
  return ok and type(kit) == 'table' and type(kit.wanted) == 'function' and kit.wanted(M.groundKit) or false
end

-- The place's description in the real pack's generator (site.lua): false only when switched off.
function M.siteWanted()
  local on = M.site
  if on == nil then on = rawget(_G, 'E2R_SITE') end
  if on == false or on == 0 then return false end
  return nil
end

-- The cliff's stone on walls of bare rock (generator.lua VEG.CLIFF): on only when asked. M.cliff:
-- the player's switch (nil: the console's E2R_CLIFF).
function M.cliffWanted()
  local on = M.cliff
  if on == nil then on = rawget(_G, 'E2R_CLIFF') end
  return (on == true or on == 1) or nil
end

-- A mountain wood's glades as grass (generator.lua VEG.GLADE): on only when asked. M.glade: the
-- player's switch (nil: the console's E2R_GLADE).
function M.gladeWanted()
  local on = M.glade
  if on == nil then on = rawget(_G, 'E2R_GLADE') end
  return (on == true or on == 1) or nil
end

-- The shared decision of open ground (groundrule.lua; generator.lua bio.rule): one answer for the
-- fine relief, the block's layer and the far surface, the real pack's. On by default since the
-- ground's plan passed its held-out places, contact and cost (16.12, four freezes); false or 0
-- turns it off for an A/B.
-- M.groundForm: the player's switch (nil: the console's E2R_GROUND_FORM, nil there: on).
function M.groundFormWanted()
  local on = M.groundForm
  if on == nil then on = rawget(_G, 'E2R_GROUND_FORM') end
  if on == nil then return true end
  return (on == true or on == 1) or nil
end

-- The plants of open ground by the same decision (groundrule.lua plantsOf: fewer, never more), on
-- by default with the form.
-- M.groundPlants: the player's switch (nil: the console's E2R_GROUND_PLANTS, nil there: on).
function M.groundPlantsWanted()
  local on = M.groundPlants
  if on == nil then on = rawget(_G, 'E2R_GROUND_PLANTS') end
  if on == nil then return true end
  return (on == true or on == 1) or nil
end

-- The local DEM patches mounted for a region (demfix.lua), or nil. M.demFix: the player's switch
-- (nil: the console's E2R_DEMFIX, else on where a patch is mounted).
function M.demFixFor(regionId)
  local ok, fix = pcall(require, 'ge/extensions/e2r/demfix')
  return ok and type(fix) == 'table' and type(fix.forRegion) == 'function' and fix.forRegion(regionId, M.demFix) or nil
end

-- Hand the tile to a free worker with the options buildTile made for it (its functions stay
-- here: the worker has its own pause and sends the layers back itself). The job's id, or nil.
function REMOTE.send(key, wanted, options, size)
  local data = {}
  for name, value in pairs(options) do
    if name == 'farMap' then
      -- far.lua's answers are functions of this VM: the worker gets what they rest on (farmap.lua)
      data.farMapData = farModule and farModule.mapExport and farModule.mapExport() or nil
    elseif type(value) ~= 'function' then
      data[name] = value
    end
  end
  local park = REMOTE.park ~= false and options.roadReady ~= nil and options.sceneReady ~= nil
    and type(REMOTE.workers.go) == 'function'
  local pose = active.pose
  local speed = pose and math.sqrt((pose.vx or 0) ^ 2 + (pose.vy or 0) ^ 2) or 0
  local parkRoad = park and REMOTE.roadStop ~= false and speed >= REMOTE.roadStopFrom
  -- the source cells the tile reads (its own and those its 40 m pad reaches, tileworker.lua): the
  -- pool gives it to a worker that read them lately (workers.lua M.free, the cells' feature index)
  local cells
  local d = active.region.data
  local s = d and d.cellSize
  if s and s > 0 and size then
    local x0, y0, pad = wanted.i * size, wanted.j * size, 40
    local tag = tostring(active.region.id or active.region.descriptor.manifest or '') .. ':'
    cells = {}
    for ci = math.floor((x0 - pad) / s), math.ceil((x0 + size + pad) / s) - 1 do
      for cj = math.floor((y0 - pad) / s), math.ceil((y0 + size + pad) / s) - 1 do cells[#cells + 1] = tag .. ci .. '_' .. cj end
    end
  end
  local id = REMOTE.workers.submit({manifest = active.region.descriptor.manifest, i = wanted.i, j = wanted.j,
    cells = cells,
    size = size, options = data, roadEarly = options.roadReady ~= nil, sceneEarly = options.sceneReady ~= nil,
    -- the job stops after its scene until it is told to go on (REMOTE.receive)
    park = park or nil,
    -- and after its road too when the car is fast (REMOTE.roadStopFrom m/s): the scene is built
    -- when the scheduler gives it its turn, not for every road sent
    parkRoad = parkRoad or nil,
    -- a vista block is built from the cells' elevation grids alone (loadTerrain)
    vista = wanted.vista and true or nil})
  if id then
    REMOTE.jobs[key] = id
    REMOTE.sent = REMOTE.sent + 1
    REMOTE.parking[id] = park or nil
    REMOTE.roadStops[id] = parkRoad or nil
  end
  return id
end

-- The worker's job for the tile is given up (the car left, the scene was lost for a road).
function REMOTE.drop(key)
  local id = REMOTE.jobs[key]
  if id then
    REMOTE.workers.cancel(id)
    REMOTE.jobs[key], REMOTE.parking[id], REMOTE.roadStops[id], REMOTE.stash[id] = nil, nil, nil, nil
  end
  if active and active.waiting then active.waiting[key] = nil end
end

-- A parked grass build of a worker's whose turn cannot come yet: its job's worker has another
-- job in hand and the car is not about to reach the tile (eta s away).
function REMOTE.held(key, eta)
  local id = REMOTE.jobs[key]
  if not id or not REMOTE.parking[id] or REMOTE.workers.ready(id) then return false end
  -- (a job that has ended, by an error, has something to say: its build goes on to hear it)
  if REMOTE.workers.news(id) then return false end
  return eta > REMOTE.goSoon
end

-- The land of a near tile for the engine's terrain block (generator.lua VEG.groundGrid, turf.lua
-- GROUND v2): in its road's manifest, for the world's next look at the road, and to the world now
-- (M.onGround) if it has the road already.
function REMOTE.ground(key, grid)
  if type(grid) ~= 'table' or not active then return end
  local entry = active.tiles[key]
  if entry and type(entry.road) == 'table' then entry.road.ground = grid end
  if M.onGround then M.onGround(key, grid) end
end

-- Every frame: a build parked after its road (AHEAD) reads no parts until its scene's turn, and
-- the land that came right after the road would wait for it (at speed it never comes). Its parts
-- are taken here: the land goes out, the rest waits in REMOTE.stash for REMOTE.receive, in order.
function REMOTE.groundPoll()
  if not (active and active.parked and REMOTE.workers) then return end
  for key in pairs(active.parked) do
    local id = REMOTE.jobs[key]
    if id and REMOTE.workers.news(id) then
      local parts = REMOTE.workers.parts(id)
      for _, part in ipairs(parts or NONE_LIST) do
        if part.kind == 'ground' then
          local bytes = readBytes(part.a)
          REMOTE.workers.forget(part.a)
          local value = REMOTE.codec.decode(bytes, nil, nil)
          REMOTE.ground(key, value and value.ground)
        else
          local list = REMOTE.stash[id] or {}
          REMOTE.stash[id] = list
          list[#list + 1] = part
        end
      end
    end
  end
end

-- Wait for the worker's parts and deliver them as the generator would here: the road through
-- roadReady, the scene through sceneReady (each parks this build as it does a local one), then
-- what is left. Returns generator.build's five manifests; nil when the worker failed before
-- anything went out (the caller builds the tile here).
function REMOTE.receive(key, job, roadReady, sceneReady)
  local road, scene, nav, final
  local function open(path)
    local bytes = readBytes(path)
    REMOTE.workers.forget(path)
    return REMOTE.codec.decode(bytes, nil, active.pause)
  end
  while not final do
    -- (what REMOTE.groundPoll took while the build was parked comes first)
    local parts = REMOTE.stash[job]
    if parts then REMOTE.stash[job] = nil else parts = REMOTE.workers.parts(job) end
    if parts == nil then error('e2r worker: the job is gone: ' .. key, 0) end
    for index, part in ipairs(parts) do
      if part.kind == 'error' then
        REMOTE.bad[key], REMOTE.jobs[key], REMOTE.parking[job], REMOTE.stash[job] = true, nil, nil, nil
        REMOTE.fell, REMOTE.lastError = REMOTE.fell + 1, tostring(part.a)
        if type(log) == 'function' then log('E', 'e2r_pool', 'tile ' .. key .. ': ' .. tostring(part.a)) end
        if road or scene then error('e2r worker: ' .. tostring(part.a), 0) end
        return nil
      elseif part.kind == 'road' then
        local value = open(part.a)
        road, nav = value.road, value.nav
        -- the land right behind it goes with it: roadReady parks this build until the scene's turn
        for later = index + 1, #parts do
          local after = parts[later]
          if after.kind == 'ground' then
            road.ground = open(after.a).ground
            after.kind = 'taken'
            break
          end
        end
        if roadReady then roadReady(road, nav) end
        -- (roadReady parked this build until its scene's turn: a job stopped after its road goes on)
        if REMOTE.roadStops[job] then REMOTE.workers.go(job, 1) end
      elseif part.kind == 'ground' then
        REMOTE.ground(key, open(part.a).ground)
      elseif part.kind == 'scene' then
        scene = open(part.a).scene
        if sceneReady then sceneReady(scene) end
        -- (sceneReady parked this build until the grass's turn: the worker's job goes on now)
        if REMOTE.parking[job] then REMOTE.workers.go(job, REMOTE.roadStops[job] and 2 or 1) end
      elseif part.kind == 'final' then
        final = open(part.a)
      end
    end
    if not final then coroutine.yield(WAIT) end
  end
  REMOTE.jobs[key], REMOTE.parking[job], REMOTE.roadStops[job], REMOTE.stash[job] = nil, nil, nil, nil
  REMOTE.done = REMOTE.done + 1
  for cellKey, low in pairs(final.lows or NONE_LIST) do
    if active.lows[cellKey] == nil then active.lows[cellKey] = low end
  end
  return final.road or road, final.scene or scene, final.far, final.nav or nav, final.grass
end

-- Forward an explicit opt-out to the worker. Nil lets it check the planet's files itself.
local function artSwitch(name, enabled)
  if enabled == false or rawget(_G, name) == false then return false end
end

local function buildTile(key, wanted)
  local r = active.region
  local size = wanted.size or r.data.tileSize
  local x0, y0 = wanted.i * size, wanted.j * size
  local tileRect = {x0, y0, x0 + size, y0 + size}
  local s, cells, seen, memo = r.data.cellSize, {}, {}, {}
  -- a worker reads the tile's cells itself
  local remote = REMOTE.fits(key, wanted) and REMOTE.workers.free() ~= nil
  local function addCell(i, j, yield)
    if not hasCell(r, i, j) then return end
    local cellKey = keyOf(i, j)
    if seen[cellKey] then return end
    seen[cellKey] = true
    cells[#cells + 1] = wanted.vista and loadTerrain(cellKey, i, j, memo) or loadCell(cellKey, i, j, tileRect, memo)
    if yield then active.pause() end
  end
  local function loadCells()
  for i = math.floor(x0 / s), math.ceil((x0 + size) / s) - 1 do
    for j = math.floor(y0 / s), math.ceil((y0 + size) / s) - 1 do addCell(i, j, true) end
  end
  -- One terrain step past the tile, so an edge normal can sample the neighbour grid
  -- instead of becoming one-sided. These few cells do not take their own pause: the
  -- tile's own cells already yield, and an extra yield rebuilt a neighbour after landing.
  local pad = 40
  for i = math.floor((x0 - pad) / s), math.ceil((x0 + size + pad) / s) - 1 do
    for j = math.floor((y0 - pad) / s), math.ceil((y0 + size + pad) / s) - 1 do addCell(i, j, false) end
  end
  STAGE[coroutine.running()] = 'cells'
  -- At a seam both regions have the roads crossing it, under different ids: the landing
  -- region's copy stays, a neighbour's road with the same two OSM end nodes goes.
  local anyForeign, anyOwn = false, false
  for _, cell in ipairs(cells) do
    if cell.foreign then anyForeign = true else anyOwn = true end
  end
  if anyForeign and anyOwn then
    local own = {}
    for _, cell in ipairs(cells) do
      if not cell.foreign then
        for _, road in ipairs(cell.roads or NONE_LIST) do
          local n = road.nodes
          if n and n[1] then own[tostring(n[1]) .. '|' .. tostring(n[#n])] = true end
        end
      end
    end
    for _, cell in ipairs(cells) do
      if cell.foreign then
        local kept = {}
        for _, road in ipairs(cell.roads) do
          local n = road.nodes
          local a, b = n and tostring(n[1]), n and tostring(n[#n])
          if not (a and (own[a .. '|' .. b] or own[b .. '|' .. a])) then kept[#kept + 1] = road end
        end
        cell.roads = kept
      end
    end
  end
  end
  if not remote then loadCells() end
  local center = active.landing and {active.landing.x, active.landing.y} or nil
  local tune = active.tune or {}
  local st = state.stream
  -- The lab's word on this tile (lab.lua): a tile of the usual size answers to its own knobs,
  -- near and far alike (they shape one ground); the horizon and the vista only to the world's.
  local lab, labScope = M.lab, nil
  if lab and size == r.data.tileSize and not wanted.horizon and not wanted.vista then
    labScope = r.descriptor.id .. ':' .. key
  end
  local knobs = lab and lab.resolve(labScope) or NONE_LIST
  local knob = knobs.option or NONE_LIST
  local function switch(value, first)
    if value == 'on' then return true end
    if value == 'off' then return false end
    return first
  end
  -- The universe of the tile (universe.lua): the real pack's alone, as its rules name the real
  -- pack's materials. Its climate, look, tune and options lie under the lab's own knobs.
  local universes = M.universes
  local universe = universes and realStyle and knob.universe and universes.get(knob.universe) or nil
  local was = universe and universe.option or NONE_LIST
  if remote and universe then
    remote = false
    loadCells()
  end
  local labTune = knobs.tune
  if universe and universe.tune then
    local merged = {}
    for name, value in pairs(universe.tune) do merged[name] = value end
    for name, value in pairs(labTune or NONE_LIST) do merged[name] = value end
    labTune = merged
  end
  local baseLook = universe and universes.look(universe, r.data.look) or r.data.look
  -- On the world tour: the tile's own look, country and latitude are its middle stop's; each
  -- building, fence and 100 m of land are their own stop's (generator.lua BLD.tour, biome.lua).
  local tourAt = size == r.data.tileSize and not wanted.horizon and not wanted.vista
    and M.tourTile(r, wanted.i, wanted.j, size) or nil
  if tourAt and type(tourAt.stop.look) == 'table' and not universe then baseLook = tourAt.stop.look end
  -- A hall of the exhibition: its stands are what one came to see, so no tree and no bin before them.
  local expoHall = size == r.data.tileSize and not (wanted.far or wanted.horizon or wanted.vista) and M.expoTile(r, wanted.i, wanted.j) or nil
  local climate = universes and knob.climate and universes.climate(knob.climate) or (universe and universe.climate) or nil
  local function density(name)
    if knob[name] ~= nil then return knob[name] end
    if expoHall and M.EXPO.BARE[name] then return 0 end
    if was[name] ~= nil then return was[name] end
    return tune[name]
  end
  -- the player's layers (M.setLayers): under the lab's knobs, over the pack's and the mode's word
  local layers = M.layers or NONE_LIST
  local facades, roadDetail = layers.facades ~= false, layers.roadDetail ~= false
  local kitFirst, yardFirst, houseDetail = nil, nil, density('detail')
  if not facades then
    kitFirst = false
    if knob.detail == nil then houseDetail = 0 end
  end
  if layers.props == false then yardFirst = false end
  local function stamp(road, nav)
    if road.spawn and not finite(road.spawn.yaw) and vector(road.spawn.dir, 3) then
      road.spawn.yaw = math.atan2(-road.spawn.dir[1], road.spawn.dir[2])
    end
    road.tile, road.source = {wanted.i, wanted.j}, r.descriptor.id
    road.materials = '/earthng/planet/materials.json'
    road.packs = '/e2r_stream/fast-art/v10/packs.json'
    road.navSegments = type(nav) == 'table' and nav.segments or {}
    road.navSignals = type(nav) == 'table' and nav.signals or nil
    road.navNames = type(nav) == 'table' and nav.names or nil
    road.navWalks = type(nav) == 'table' and nav.walks or nil
    road.navDead = type(nav) == 'table' and nav.dead or nil
  end
  -- While driving a near tile's road goes out as soon as it is built (AHEAD), and the build
  -- yields AHEAD to update(), which parks it until the scene's turn. The landing builds whole.
  local early
  local roadReady = not wanted.far and not wanted.horizon and not active.startupPinned and function(road, nav)
    local entry = active.tiles[key] or {}
    if entry.road and (entry.sceneLost or entry.grassLost) then
      -- a rebuild for the scene or the grass alone: the renderer has this road already
      entry.sceneLost = nil
      if entry.grassLost then entry.grassLost, entry.grassAgain = nil, true end
    else
      stamp(road, nav)
      entry.road, entry.nav, entry.scene = road, nav, nil
      entry.roadTaken, entry.roadDelivered, entry.sceneTaken, entry.sceneDelivered = nil, nil, nil, nil
      active.manifests[key .. ':road'] = road
      entry.used = touch()
      entry.triangles, entry.vertices = entrySize(entry)
      active.tiles[key] = entry
      st.ready[key], st.scenes[key], st.far[key] = true, nil, nil
      active.nearKnownAt = nil
      trimTiles()
    end
    early = true
    coroutine.yield(AHEAD)
  end
  -- Deliver the scene before its grass at every driving speed. The lawn can then publish
  -- patches near the focus as bounded chunks while the rest of the tile is still building.
  local split
  local sceneReady = roadReady and function(scene)
    local entry = active.tiles[key] or {}
    if entry.scene and entry.grassAgain then
      -- a rebuild for the grass alone: the renderer has this scene already
      entry.grassAgain = nil
    else
      scene.source, scene.materials = r.descriptor.id, '/earthng/planet/materials.json'
      entry.scene, entry.sceneTaken, entry.sceneDelivered = scene, nil, nil
      entry.grass, entry.grassTaken, entry.grassDelivered, entry.grassLost, entry.grassAgain = nil, nil, nil, nil, nil
      active.manifests[key .. ':scene'] = scene
      entry.used = touch()
      entry.triangles, entry.vertices = entrySize(entry)
      active.tiles[key] = entry
      st.scenes[key], st.grass[key] = entry.road and true or nil, nil
      trimTiles()
    end
    entry.grassVersion = (entry.grassVersion or 0) + 1
    entry.grassChunks = {}
    split = true
    coroutine.yield(GRASS)
  end
  local options = {tileSize = size, regionId = r.descriptor.id, center = center, pause = active.pause,
      materials = '/earthng/planet/materials.json', packs = '/e2r_stream/fast-art/v10/packs.json',
      far = wanted.far, horizon = wanted.horizon, vista = wanted.vista, farDecor = wanted.decor and true or false,
      -- a far tile's trees as cards, where the planet's art has their sheet (M.farCards)
      farCards = wanted.far and not wanted.horizon and (wanted.trees or wanted.decor) and realStyle ~= false
        and M.farCards ~= false or nil,
      -- the horizon is draped in the far colour map; a far tile takes its water from it (generator.lua)
      farMap = (wanted.horizon or wanted.far) and FARMAP or nil,
      s2 = sheetsOf(r, wanted, realStyle),
      mark = function(stage) STAGE[coroutine.running()] = stage end,
      -- a vista block's edge at 100 m (4x faster, its skirts hide the seam with the 25 m horizon)
      terrainStep = wanted.vista and 100 or nil,
      farStep = 100, adaptiveFar = not wanted.horizon, horizonStep = wanted.step or 100,
      latitude = tourAt and tourAt.stop.lat or (r.data.geo and r.data.geo[4]),
      geo = tourAt and M.TOUR.geo(r.data.geo, tourAt.slice) or r.data.geo, nature = r.data.nature,
      woods = not tourAt and M.woodsOf(r) or nil,
      look = lab and lab.lookOf(baseLook, labScope) or baseLook,
      country = tourAt and tourAt.stop.country or (r.country and r.country.id), realStyle = realStyle,
      tour = tourAt and tourAt.slice or nil,
      expo = expoHall,
      tune = labTune, kit = switch(knob.kit, kitFirst), yard = yardFirst,
      climate = climate, swap = universe and universes.swapper(universe) or nil,
      floraZone = knob.floraZone ~= 'auto' and knob.floraZone or (universe and universe.flora) or nil,
      feel = switch(knob.feel, universe and universe.feel or nil) or nil,
      land = was.land,
      kitStyle = knob.kitStyle ~= 'auto' and knob.kitStyle or nil,
      kitWall = knob.kitWall ~= 'auto' and knob.kitWall or nil,
      houseStyle = knob.houseStyle ~= 'auto' and knob.houseStyle or nil,
      houseCountry = knob.houseCountry ~= 'auto' and knob.houseCountry or nil,
      -- (the tour's road keeps one side all its length: its lanes go on from tile to tile)
      leftHand = not tourAt and generator.keepsLeft and generator.keepsLeft(r.country and r.country.id, r.data.look) or nil,
      seaLevel = finite(r.data.seaLevel) and r.data.seaLevel or nil,
      -- a local finer DEM mounted for this region (demfix.lua: the patch files' paths, plain data)
      demFix = realStyle ~= false and M.demFixFor(r.descriptor.id) or nil,
      -- the place's ground (site.lua) for the land and the woods; M.site: the player's switch
      -- (nil: the console's E2R_SITE, else on)
      site = M.siteWanted(),
      cliff = M.cliffWanted(), glade = M.gladeWanted(),
      -- the shared decision of open ground (groundrule.lua), M.groundForm the player's switch
      groundForm = realStyle ~= false and M.groundFormWanted() or nil,
      groundPlants = realStyle ~= false and M.groundPlantsWanted() or nil,
      -- site.lua's brink over a wall: only where asked (M.groundBrink true; test_world.py
      -- --ground-brink). Its look passed round 6, its cost did not: Glen Coe's tiles +4-7 % p50
      -- with it, +2 % without (out/ground-world-20261216/cost, 17.12)
      groundBrink = realStyle ~= false and M.groundBrink == true or nil,
      maxTrees = density('maxTrees'), maxFarTrees = tune.maxFarTrees, maxGrass = density('maxGrass'),
      maxRocks = density('maxRocks'), forestSpacing = density('forestSpacing'),
      groundSpacing = density('groundSpacing'),
      groundTrees = tune.groundTrees, parkedCars = tune.parkedCars, propSpacing = density('propSpacing'),
      houseKit = realStyle ~= false and M.houseKitWanted() or nil,
      frontKit = realStyle ~= false and M.frontKitWanted() or nil,
      parkedShapes = realStyle ~= false and knob.parkedStatic ~= false and parkedShapesOf() or nil,
      detail = houseDetail, roadReady = roadReady or nil, sceneReady = sceneReady or nil,
      -- the land for the engine's block after the road (generator.lua VEG.groundGrid; a worker has its own)
      groundReady = roadReady and function(grid) REMOTE.ground(key, grid) end or nil,
      -- a wood's floor is the engine's grass alone (turf.lua): no squares for it where that is off
      woodFloor = realStyle ~= false and package.loaded['ge/extensions/e2r/turf'] ~= nil
        and package.loaded['ge/extensions/e2r/turf'].active() or false,
      -- the lawn up to the road on the verge's own surface (generator.lua VEG.verge), and the
      -- verge's own sheet where the planet's art has it (M.vergeSheet, fast_style 'verge')
      turf = realStyle ~= false and package.loaded['ge/extensions/e2r/turf'] ~= nil
        and package.loaded['ge/extensions/e2r/turf'].active() or false,
      vergeSheet = realStyle ~= false and M.vergeSheet ~= false or nil,
      -- the small things on asphalt, pavements, paths and at the foot of walls, the library's covers
      -- (generator.lua ROADS.BITS) and a region's own paving (ROADS.YARD.region), where the planet's
      -- art has them: M.streetBits = false and M.streetPaving = false switch them off
      streetBits = M.streetBits ~= false and roadDetail, streetPaving = M.streetPaving ~= false,
      -- the picture library's fences, gates and garage doors (generator.lua BLD.FENCE), where the
      -- planet's art has them: M.fenceArt = false or E2R_FENCES = false keeps the strips
      fenceArt = artSwitch('E2R_FENCES', M.fenceArt),
      facade = artSwitch('E2R_FACADE'),
      wallLib = artSwitch('E2R_WALL_LIB'),
      plants = artSwitch('E2R_PLANTS'),
      signArt = artSwitch('E2R_SIGN_ART'),
      -- how much of it by the player's quality: the street props' spacing is its measure (12 m at
      -- Balanced: all of it; 30 m at Potato: four tenths; 6 m at OASIS: half as much again)
      -- (no street props at all is the player's layer switch, no word on quality)
      streetBitsShare = M.streetBitsShare or ((tonumber(density('propSpacing')) or 0) > 0
        and 12 / math.max(8, math.min(30, tonumber(density('propSpacing')))) or 1),
      -- the roadside from the game's own ready-made pieces (roadside.lua: 0.41's kit; M.roadsideKit
      -- the player's switch, E2R_ROADSIDE the console's)
      roadsideKit = realStyle ~= false and M.roadsideWanted() or nil,
      -- the land's stones, boulders and rock sheets from the game's own pieces (groundkit.lua)
      groundKit = realStyle ~= false and M.groundKitWanted() or nil,
      -- and the dry lands' own cover (a steppe, a savanna, a desert: turf.lua M.SETS)
      aridLawn = realStyle ~= false and package.loaded['ge/extensions/e2r/turf'] ~= nil
        and package.loaded['ge/extensions/e2r/turf'].active() or false,
      -- the land on the engine's terrain block (turf.lua M.GROUND, the prototype of 29.11)
      groundBlock = realStyle ~= false and package.loaded['ge/extensions/e2r/turf'] ~= nil
        and package.loaded['ge/extensions/e2r/turf'].active() and package.loaded['ge/extensions/e2r/turf'].GROUND or nil,
      -- the block as the wheels' ground and the ground's fine relief (turf.lua GROUND_SET, terrain.lua)
      groundPhysics = package.loaded['ge/extensions/e2r/turf'] ~= nil and package.loaded['ge/extensions/e2r/turf'].GROUND
        and package.loaded['ge/extensions/e2r/turf'].GROUND_SET.physics or nil,
      terrainDetail = package.loaded['ge/extensions/e2r/turf'] ~= nil and package.loaded['ge/extensions/e2r/turf'].GROUND
        and package.loaded['ge/extensions/e2r/turf'].GROUND_SET.detail or nil,
      -- the player's relief settings (M.setRelief)
      reliefStrength = M.relief.strength, reliefForms = M.relief.forms,
      grassFocus = function() return active and active.pose end, grassChunk = sceneReady and function(items, stock)
        local entry = active.tiles[key]
        if entry and entry.grassChunks then
          entry.grassChunks[#entry.grassChunks + 1] = {items = items, stockMaterials = stock}
        end
      end or nil,
      -- the player's World Editor objects that reach the tile (plain data: a worker gets them too)
      editorItems = #active.editorObjects > 0 and manualEditor.plan(active.editorObjects, tileRect) or nil,
      -- the player's edits that reach the tile (edits.lua; generator.lua M.build applies them)
      edits = edits.forRect(active.edits, tileRect),
      -- the style packs' styles of houses (plain data: a worker installs them too)
      styles = active.styles,
      manualPlan = #active.manual > 0 and function(rect, lists, segments, scene, signs)
        local accepted, rejected = manual.plan(active.manual, rect, lists, segments, scene, signs, active.pause)
        -- Only the owning half-open tile reports a result; halo objects may be
        -- processed on neighbours too, without appearing there a second time.
        if type(log) == 'function' then
          for _, p in ipairs(accepted) do
            if p.x >= rect[1] and p.x < rect[3] and p.y >= rect[2] and p.y < rect[4] then
              log('I', 'e2r_manual', 'accepted ' .. p.id .. ' tile ' .. key)
            end
          end
          for _, p in ipairs(rejected) do
            if p.x >= rect[1] and p.x < rect[3] and p.y >= rect[2] and p.y < rect[4] then
              log('W', 'e2r_manual', 'rejected ' .. p.id .. ' tile ' .. key .. ': ' .. p.reason)
            end
          end
        end
        return accepted
      end or nil,
      -- the storefront experiment: only a pack whose data asks for it (docs/BILYCHI_EXPERIMENT.md)
      experimentalShopfront = switch(knob.experimentalShopfront,
        facades and type(r.data.experiments) == 'table' and r.data.experiments.shopfront == true or nil) or nil,
      experimentalDetail = switch(knob.experimentalDetail,
        facades and type(r.data.experiments) == 'table' and r.data.experiments.detail == true or nil) or nil,
      -- The real pack at full detail (generator.lua options.hyper): road signs, traffic lights and
      -- lane arrows in every pack, not only where a pack's experiment asks. The one mode there is
      -- yet: detail by the car's speed (full under 60 km/h, the road alone over 250) comes later.
      hyper = switch(knob.hyper, roadDetail and realStyle or nil) or nil,
      -- info stands, plaques and blade signs at the points of interest (BLD.poiInfo); M.poiInfo
      -- false: the player's switch
      poiInfo = M.poiInfo,
      -- M.shell false: a building's own meshes collide, as until 24.11 (generator.lua, the
      -- building loop; test_world.py --no-shell)
      shell = M.shell,
      cellSize = s}
  -- what the tile is built with, for M.reloadEdits (a tile built while changes were collected)
  active.editStamps = active.editStamps or {}
  active.editStamps[key .. (wanted.far and not wanted.horizon and '|far' or '')] = edits.stamp(options.edits)
  -- the player's zones (edits.lua): the knobs of those that hold the tile's middle
  if options.edits and not wanted.horizon and not wanted.vista then
    M.zoneInto(options, edits.zoneOptions(options.edits, x0 + size / 2, y0 + size / 2))
  end
  local road, scene, far, nav, grass
  local job = remote and REMOTE.send(key, wanted, options, size) or nil
  if job then
    road, scene, far, nav, grass = REMOTE.receive(key, job, roadReady or nil, sceneReady or nil)
    if road == nil then job = nil end
  end
  if not job then
    if remote then loadCells() end
    road, scene, far, nav, grass = generator.build(cells, wanted.i, wanted.j, options)
  end
  if type(road) ~= 'table' or type(road.items) ~= 'table' or type(road.mats) ~= 'table'
    or type(scene) ~= 'table' or type(scene.items) ~= 'table' then error('generator returned an invalid tile manifest') end
  if wanted.far and (type(far) ~= 'table' or type(far.items) ~= 'table') then error('generator returned an invalid far manifest') end
  if split and (type(grass) ~= 'table' or type(grass.items) ~= 'table') then error('generator returned an invalid grass manifest') end
  if not early then stamp(road, nav) end
  if split then
    -- road and scene are out already: only the grass is new
    local entry = active.tiles[key] or {}
    grass.source, grass.materials = r.descriptor.id, '/earthng/planet/materials.json'
    entry.grass, entry.grassTaken, entry.grassDelivered = grass, nil, nil
    active.manifests[key .. ':grass'] = grass
    entry.used = touch()
    -- (the cache may have let the tile go while its grass was built: with a worker that is many
    -- frames. The entry made anew had no size, trimTiles failed on it every frame, and after a
    -- few such errors the game's own vector stack (mathlib push3) was left full: every vector
    -- product in the game failed from then on, drive-pool-6.)
    entry.triangles, entry.vertices = entrySize(entry)
    active.tiles[key] = entry
    st.grass[key] = entry.scene and true or nil
    st.built = st.built + 1
    local layerKey = key .. ':road'
    if active.everBuilt[layerKey] then st.rebuilds = st.rebuilds + 1 end
    active.everBuilt[layerKey] = true
    trimTiles()
    return
  end
  scene.source, scene.materials = r.descriptor.id, '/earthng/planet/materials.json'
  if wanted.horizon then
    far.source, far.materials = r.descriptor.id, '/earthng/planet/materials.json'
    far.tileSize = size
    local entry = active.horizon[key] or {}
    entry.horizon, entry.decor = far, false
    entry.horizonTaken, entry.horizonDelivered = nil, nil
    entry.serial = (entry.serial or 0) + 1
    entry.used = touch()
    entry.triangles, entry.vertices = geometrySize(far)
    active.horizon[key] = entry
    active.manifests[key .. ':horizon'] = far
    st.horizon[key] = {serial = entry.serial, i = wanted.i, j = wanted.j, size = size,
      x = (wanted.i + 0.5) * size, y = (wanted.j + 0.5) * size}
    st.horizonBuilt = (st.horizonBuilt or 0) + 1
    local layerKey = key .. ':horizon'
    if active.everBuilt[layerKey] then st.horizonRebuilds = (st.horizonRebuilds or 0) + 1 end
    active.everBuilt[layerKey] = true
    trimHorizon()
    return
  end
  local entry = active.tiles[key] or {}
  if wanted.far then
    far.source, far.materials = r.descriptor.id, '/earthng/planet/materials.json'
    entry.far, entry.decor = far, wanted.decor and true or false
    entry.trees = (wanted.trees or wanted.decor) and true or false
    entry.farTaken, entry.farDelivered = nil, nil
    entry.serial = (entry.serial or 0) + 1
    active.manifests[key .. ':far'] = far
    st.far[key] = entry.serial
  elseif early then
    -- the road went out already (roadReady): only the scene is new
    entry.scene, entry.sceneTaken, entry.sceneDelivered = scene, nil, nil
    active.manifests[key .. ':scene'] = scene
  else
    entry.road, entry.scene, entry.nav = road, scene, nav
    active.manifests[key .. ':road'], active.manifests[key .. ':scene'] = road, scene
    entry.roadTaken, entry.sceneTaken, entry.roadDelivered, entry.sceneDelivered = nil, nil, nil, nil
  end
  entry.used = touch()
  entry.triangles, entry.vertices = entrySize(entry)
  active.tiles[key] = entry
  st.ready[key], st.scenes[key] = entry.road and true or nil, entry.scene and true or nil
  -- (a near tile built whole, a landing's: its grass is in its scene, no layer of its own follows;
  -- for the replay's measure of the grass round the camera, world.lua M.replayAhead)
  if not wanted.far and entry.scene then
    st.whole = st.whole or {}
    st.whole[key] = true
  end
  if not wanted.far then st.far[key] = nil end
  st.built = st.built + 1
  local layerKey = key .. (wanted.far and ':far' or ':road')
  if active.everBuilt[layerKey] then st.rebuilds = st.rebuilds + 1 end
  active.everBuilt[layerKey] = true
  trimTiles()
end

-- After the landing, a frame with no near tile waiting builds the far ring and the horizon
-- on a smaller budget: they can wait, the frame cannot (central Kyiv spent 5.3 ms a frame
-- here while driving). A near tile coming due gets the whole budget back at once.
local FAR_BUDGET_MS = 2
-- pending: a near tile without its road, or one whose scene the car left before it was built
-- and is near again; urgent: such a road due within AHEAD.urgent s
local function nearPending(wanted)
  local pending, urgent = false, false
  local p = active.pose
  local slow = (p.vx or 0) ^ 2 + (p.vy or 0) ^ 2 < AHEAD.slow ^ 2
  local grassLost = 0
  active.nearOwed = false   -- a near road due within PATH.owedS s (update's floor of PATH.owedMs)
  for key, entry in pairs(wanted) do
    if not entry.far and not entry.horizon and not active.failed[key] then
      local cached = active.tiles[key]
      if cached and (cached.grassLost or cached.grassAgain) then grassLost = grassLost + 1 end
      if not (cached and cached.road) then
        pending, urgent = true, urgent or (not entry.side and entry.priority < AHEAD.urgent)
        if not entry.side and entry.priority < PATH.owedS then active.nearOwed = true end
      elseif cached.sceneLost or (cached.grassLost and slow) then
        pending = true
      end
    end
  end
  state.stream.grassLost = grassLost
  return pending, urgent
end

-- A parked scene build given up (the car has left its tile, or a road ahead needs the room): the
-- road stays, and the tile is built again for its scene if it is wanted near once more.
local function loseScene(key)
  if active.parked[key] then state.stream.lost.scene = state.stream.lost.scene + 1 end
  active.parked[key] = nil
  REMOTE.drop(key)
  local entry = active.tiles[key]
  if entry and not entry.scene then entry.sceneLost = true end
  if entry and entry.grassAgain then entry.grassAgain, entry.grassLost = nil, true end
end

-- The same for a parked grass build: the tile keeps its road and scene, and is built again for
-- its grass when the car is slow and near it once more.
local function loseGrass(key)
  if active.parkedGrass[key] then state.stream.lost.grass = state.stream.lost.grass + 1 end
  active.parkedGrass[key] = nil
  REMOTE.drop(key)
  local entry = active.tiles[key]
  if entry and not entry.grass then entry.grassLost = true end
end

local function update(dt, budgetMs, farBudgetMs, now)
  ensure()
  if not active then return end
  -- The caller's world clock is shared with the game report. Standalone users have only
  -- accumulated update time since land, which is explicitly labelled in slowResumes.
  active.elapsed = (active.elapsed or 0) + (finite(dt) and math.max(dt, 0) or 0)
  if live and active.region.country.id == 'live' and live.absorb(active.region) then
    active.prioritiesDirty = true
  end
  active.parked, active.parkedFar = active.parked or {}, active.parkedFar or {}
  active.parkedGrass = active.parkedGrass or {}
  -- builds waiting for their workers: [key] = {co, scene, grass} (the layer the build was at)
  active.waiting = active.waiting or {}
  -- the land of the builds parked after their road (turf.lua GROUND v2)
  REMOTE.groundPoll()
  -- neighbour cells left unlooked-at last frame (FOREIGN_NEW): the wanted set again
  active.foreignNew = 0
  if active.foreignShort then active.foreignShort, active.prioritiesDirty = false, true end
  local dirty = active.prioritiesDirty
  local wanted, best, bestKey, bestPriority = dirty and priorities() or active.desired, nil, nil, nil
  local timer = hptimer()
  local pose = active.pose
  local speed = pose and math.sqrt((pose.vx or 0) ^ 2 + (pose.vy or 0) ^ 2) or 0
  -- farBudgetMs: the far ring's own budget instead of FAR_BUDGET_MS (showcase stills; the
  -- game passes none), and then the frame may take up to 50 ms
  -- the landing (startupPinned: the player waits for the tiles) may take as much.
  -- Stopped, the ring may take 12 ms: at 2 ms a minute of waiting barely filled it.
  local driveCap = farBudgetMs and 50 or (speed < 2 and 12 or 8)
  budgetMs = finite(budgetMs) and math.max(0.1, math.min(active.startupPinned and 100 or driveCap, budgetMs)) or 2
  if dirty or active.nearKnownAt ~= state.stream.built then
    active.nearWaiting, active.nearUrgent = nearPending(wanted)
    active.nearKnownAt = state.stream.built
  end
  local nearWork = active.nearWaiting or next(active.parked) ~= nil or next(active.parkedGrass) ~= nil
    or (active.work and not active.workFar and not active.workHorizon)
  if not active.startupPinned and not nearWork then
    budgetMs = math.min(budgetMs, farBudgetMs or (speed < 2 and 12 or FAR_BUDGET_MS))
  end
  -- the road the car reaches within seconds is missing: the frame pays for it rather than the car
  if not active.startupPinned and not farBudgetMs and active.nearUrgent then budgetMs = math.max(budgetMs, AHEAD.urgentMs) end
  -- and a road due within PATH.owedS s is not left to the 4 ms of a town's pace
  if not active.startupPinned and not farBudgetMs and active.nearOwed and speed < PATH.owedUnder then
    budgetMs = math.max(budgetMs, PATH.owedMs)
  end
  state.stream.budgetMs = budgetMs
  active.timer, active.budget = timer, budgetMs
  local slow = speed < AHEAD.slow
  -- A scene and a grass layer by the time they can stand (PATH, SPEND). `left` ms of the
  -- generator at its pace, and 1.5 s for the renderer to put it into the game: one the car
  -- would be `share` of its tile past by then is late. A scene on time goes by its tile's own
  -- arrival, `sceneAfter` s behind a road due at the same moment (the road under the wheels
  -- first, but not every road of the next half minute: in a town that parked scene after scene
  -- until the set was full and one was given up for each new road); a late one after the far
  -- ground ahead, the farthest first (it has the most time left). A slow car is never late.
  local tileS = active.region.data.tileSize / math.max(speed, 5)
  local rate = math.max(20, SPEND.rate)
  local sceneLag = PATH.sceneAfter
  local function onTime(eta, left, share)
    return slow or eta + tileS * share >= left / rate + 1.5
  end
  local function sceneRank(eta, left)
    if onTime(eta, left, PATH.late) then return eta + sceneLag, false end
    return 1.5e6 - eta, true
  end
  local function grassRank(eta, left)
    if onTime(eta, left, PATH.grassLate) then return eta + sceneLag + PATH.grassAfter, false end
    return 1.6e6 - eta, true
  end
  local function leftOf(slot, kind)
    return math.max(SPEND[kind] * .2, SPEND[kind] - (BUILD_MS[slot.co] or 0))
  end
  state.stream.spend = SPEND
  local steps = 0
  local poolNow = REMOTE.live()
  -- no scenes at speed (PATH.sceneOff): only while the far tiles are whole there, the land's skin
  local sceneOff = PATH.skin and poolNow and MODE.name == 'auto'
  repeat
    -- At the frame's first step a scene build (its road is out) goes back among the parked, and a
    -- far one too when a road is urgent: a road that came due since then goes first, and the
    -- build's own turn resumes it where it stopped.
    if active.work and steps == 0 and not active.startupPinned then
      if active.workScene then
        active.parked[active.workKey] = {co = active.work}
        active.work = nil
      elseif active.workGrass then
        active.parkedGrass[active.workKey] = {co = active.work}
        active.work = nil
      elseif (active.workFar or active.workHorizon) and active.nearUrgent then
        active.parkedFar[active.workKey] = {co = active.work, far = active.workFar, horizon = active.workHorizon}
        active.work = nil
      end
    end
    -- A build whose worker has sent something goes on first: taking a part is little work, and
    -- the road in it is already late by the time it took to build. One the car has left is
    -- given up with its job.
    if not active.work and next(active.waiting) ~= nil then
      local pick, pickPriority
      for key, slot in pairs(active.waiting) do
        local want = wanted[key]
        local gone
        if slot.far or slot.horizon then
          gone = not want or not want.far or (want.horizon and true or false) ~= (slot.horizon and true or false)
        else
          gone = not want or want.far or want.horizon
        end
        if gone then
          active.waiting[key] = nil
          if slot.far or slot.horizon then REMOTE.drop(key)
          elseif slot.grass then loseGrass(key) elseif slot.scene then loseScene(key) else REMOTE.drop(key) end
        elseif REMOTE.workers.news(REMOTE.jobs[key]) and (not pickPriority or want.priority < pickPriority) then
          pick, pickPriority = key, want.priority
        end
      end
      if pick then
        local slot = active.waiting[pick]
        active.waiting[pick] = nil
        active.work, active.workKey, active.workFar, active.workHorizon = slot.co, pick, slot.far or false, slot.horizon or false
        active.workScene, active.workGrass = slot.scene or false, slot.grass or false
        state.stream.building = 1
      end
    end
    if not active.work then
      best, bestKey, bestPriority = nil, nil, nil
      local queued = 0
      -- with a pool, a tile it can build waits for a free worker rather than be built here
      local poolLive = REMOTE.live()
      local poolFree, farReserve = 0, 0
      if poolLive then
        local ready, free = REMOTE.workers.count()
        poolFree = free
        -- (at speed the far tiles are what the driver sees: their share grows to farShareFast)
        local share = REMOTE.farShare
        if PATH.skin and speed >= PATH.sleeveFull then share = REMOTE.farShareFast end
        farReserve = active.nearWaiting and math.max(REMOTE.spare, ready - share) or REMOTE.spare
      end
      -- Far tiles wait while far geometry the renderer has not taken fills half the budget:
      -- a generator ahead of the renderer (a stills budget, a fast drive) built them only to
      -- evict them, and an evicted tile stays a hole until the next epoch. Near tiles and the
      -- startup set always build.
      -- Only tiles wanted as far now count: a far layer left behind by a camera jump, or one under
      -- a near tile, is never taken and would hold the ring still (eviction removes it later).
      local farTriangles, farVertices = 0, 0
      if not active.startupPinned then
        for key, e in pairs(active.tiles) do
          local want = wanted[key]
          if e.far and not e.farTaken and want and want.far and not want.horizon then
            farTriangles, farVertices = farTriangles + e.triangles, farVertices + e.vertices
          end
        end
      end
      local full = farTriangles > TRIANGLE_LIMIT * MODE.cache * .5 or farVertices > VERTEX_LIMIT * MODE.cache * .5
      -- A far tile evicted in this epoch is built again once it fits in the cache. Until the next
      -- epoch (250 m of travel) it used to stay a hole, and a parked car never got there: after a
      -- fast drive the near refill kept the cache over budget, each far tile was evicted as soon
      -- as it was built, and the far ring stayed ~20 of ~160 tiles for good (out/all-10).
      local roomT = TRIANGLE_LIMIT * MODE.cache - (state.stream.cachedSpareTriangles or state.stream.cachedTriangles or 0)
      local roomV = VERTEX_LIMIT * MODE.cache - (state.stream.cachedSpareVertices or state.stream.cachedVertices or 0)
      local sizes = active.evictedSize or {}
      for key, entry in pairs(wanted) do
        local cached = entry.horizon and active.horizon[key] or active.tiles[key]
        local ready, priority = nil, entry.priority
        if entry.horizon then ready = cached and cached.horizon
        elseif entry.far then
          ready = cached and cached.far and (not entry.decor or cached.decor) and (not entry.trees or cached.trees)
        else
          -- A tile that lost its grass is built again for it, one at a time. At any speed (23.11,
          -- the user: some parks never get their grass): it used to wait for a car under
          -- AHEAD.slow, 36 km/h, so a town driven at 50 kept its lost lawns bare for good. Its
          -- rank (grassRank) puts one that cannot be on time after the far ground ahead.
          ready = cached and cached.road and not cached.sceneLost
            and not (cached.grassLost and next(active.parkedGrass) == nil)
          -- a scene owed is built from the start (its road's part again), and a grass layer after
          -- it: each when it can be on time, as a parked one
          if cached and cached.road then
            if cached.sceneLost then
              local late
              priority, late = sceneRank(entry.priority, SPEND.road + SPEND.scene)
              -- (PATH.sceneOff: a late scene is not built at this speed, so its tile is not built
              -- again for it either: the road would be built once more for nothing)
              if sceneOff and speed >= PATH.sceneOff then ready = true end
            else priority = grassRank(entry.priority, SPEND.road + SPEND.scene + SPEND.grass) end
          end
        end
        local layerKey = key .. (entry.horizon and ':horizon' or (entry.far and ':far' or ':road'))
        local again = active.evicted[layerKey] ~= active.epoch
        if not again and entry.far and not entry.horizon then
          local size = sizes[key]
          again = size and size[1] < roomT * .8 and size[2] < roomV * .8 or false
        end
        if not ready and not active.failed[key] and again and not active.waiting[key] then
          queued = queued + 1
          -- one far build at a time: a parked one is finished before another starts
          local farWaits = (entry.far or entry.horizon) and next(active.parkedFar) ~= nil
          local poolWaits = poolLive and REMOTE.fits(key, entry)
            and poolFree <= ((entry.far or entry.horizon) and farReserve or 0)
          if not poolWaits and not (full and entry.far and not entry.horizon) and not farWaits and (not best or priority < bestPriority or (priority == bestPriority and key < bestKey)) then
            best, bestKey, bestPriority = entry, key, priority
          end
        end
      end
      -- Parked scene builds (their roads are out): the nearest goes on when it is due before the
      -- best road; one the car has left is given up.
      -- The one to give up for a new road when the set is full: a late one, the nearest first (the
      -- tile the car is leaving), then the one due last.
      local parkedKey, parkedPriority, worstKey, worstPriority, parkedCount = nil, nil, nil, nil, 0
      local lateKey, lateEta
      for key, slot in pairs(active.parked) do
        local want = wanted[key]
        if not want or want.far or want.horizon then
          loseScene(key)
        else
          local priority, late = sceneRank(want.priority, leftOf(slot, 'scene'))
          parkedCount = parkedCount + 1
          -- (PATH.sceneOff, 30.11: from this speed a scene that cannot be on time is not built at
          -- all. It was built after the far ground ahead, for a tile the car had passed, and its
          -- files went in behind the car: every long shape frame of a 250 km/h replay was a scene's
          -- file, 107-172 ms each at a material's first use, r4 and r5. The far tile's buildings
          -- stand there meanwhile, world.lua LIMIT.skin.)
          -- (late or not: at 250 km/h the ones judged on time were 10-14 scenes a replay, their
          -- files 15-28 of the long frames after its first half minute, r5-r7)
          -- (only where the far tiles stand in for the scene: with the tile workers, PATH.skin)
          if not (sceneOff and speed >= PATH.sceneOff)
              and (not parkedPriority or priority < parkedPriority) then parkedKey, parkedPriority = key, priority end
          if late then
            if not lateEta or want.priority < lateEta then lateKey, lateEta = key, want.priority end
          elseif not worstPriority or priority > worstPriority then worstKey, worstPriority = key, priority end
        end
      end
      worstKey = lateKey or worstKey
      -- Parked grass builds (road and scene are out): after the roads and scenes due before them
      local grassKey, grassPriority, grassCount = nil, nil, 0
      for key, slot in pairs(active.parkedGrass) do
        local want = wanted[key]
        if not want or want.far or want.horizon then
          loseGrass(key)
        else
          local priority = grassRank(want.priority, leftOf(slot, 'grass'))
          grassCount = grassCount + 1
          -- (a worker's parked job waits for its worker to have nothing else to run: REMOTE.held)
          if not REMOTE.held(key, want.priority) and (not grassPriority or priority < grassPriority) then
            grassKey, grassPriority = key, priority
          end
        end
      end
      local farKey, farPriority
      for key, slot in pairs(active.parkedFar) do
        local want = wanted[key]
        if not want or not want.far or (want.horizon and true or false) ~= slot.horizon then
          active.parkedFar[key] = nil
        elseif not farPriority or want.priority < farPriority then
          farKey, farPriority = key, want.priority
        end
      end
      state.stream.queued, state.stream.parked, state.stream.parkedGrass = queued, parkedCount, grassCount
      if farKey and (not best or farPriority < bestPriority) and (not parkedKey or farPriority < parkedPriority)
          and (not grassKey or farPriority < grassPriority) then
        local slot = active.parkedFar[farKey]
        active.parkedFar[farKey] = nil
        active.work, active.workKey, active.workScene, active.workGrass = slot.co, farKey, false, false
        active.workFar, active.workHorizon = slot.far, slot.horizon
      elseif parkedKey and (not best or parkedPriority <= bestPriority) and (not grassKey or parkedPriority <= grassPriority) then
        active.work = active.parked[parkedKey].co
        active.parked[parkedKey] = nil
        active.workKey, active.workFar, active.workHorizon, active.workScene = parkedKey, false, false, true
        active.workGrass = false
      elseif best and not best.far and not best.horizon and parkedKey and not lateKey and parkedCount >= PATH.parked
          and parkedPriority < 1e6 and bestPriority >= AHEAD.urgent then
        -- a full set of scenes that can all be on time, and the next road is not due yet: one
        -- of them is finished before the road starts, not given up for it
        active.work = active.parked[parkedKey].co
        active.parked[parkedKey] = nil
        active.workKey, active.workFar, active.workHorizon, active.workScene = parkedKey, false, false, true
        active.workGrass = false
      elseif grassKey and (not best or grassPriority <= bestPriority) then
        active.work = active.parkedGrass[grassKey].co
        active.parkedGrass[grassKey] = nil
        active.workKey, active.workFar, active.workHorizon, active.workScene = grassKey, false, false, false
        active.workGrass = true
      elseif best then
        -- a road due before every parked scene, and no room for one more: the latest scene goes
        if parkedCount >= PATH.parked and worstKey and not best.far and not best.horizon then loseScene(worstKey) end
        local key, entry = bestKey, best
        active.workKey = key
        active.workFar = entry.far and not entry.horizon or false
        active.workHorizon = entry.horizon and true or false
        active.workScene, active.workGrass = false, false
        active.work = coroutine.create(function() buildTile(key, entry) end)
      else
        break
      end
      state.stream.building = 1
      if state.job and state.job.state == 'working' then state.job.stage = 'Generating roads and scenery in Lua' end
    end
    local resumeTimer = hptimer()
    local kind = active.workHorizon and 'horizon' or (active.workFar and 'far')
      or (active.workGrass and 'grass') or (active.workScene and 'scene') or 'road'
    local before = STAGE[active.work] or 'start'
    local stage = kind .. ' after ' .. before
    active.resumeReadMs, active.resumeConcatMs = 0, 0
    -- With a pool the near tiles are built elsewhere: the far ring's builds here keep to their
    -- own small budget even while near tiles are owed (they used to share the near budget).
    local limit = budgetMs
    if poolNow and (active.workFar or active.workHorizon) and not active.startupPinned and not farBudgetMs then
      limit = math.min(budgetMs, speed < 2 and 12 or FAR_BUDGET_MS)
    end
    active.budget = limit
    local ok, message = (generator.resumeBuild or coroutine.resume)(active.work)
    local resumeMs = resumeTimer:stop()
    state.stream.spentMs[kind] = state.stream.spentMs[kind] + resumeMs
    state.stream.stageMs[stage] = (state.stream.stageMs[stage] or 0) + resumeMs
    -- a resume far over the budget (a block read, a big sort) for the automation report
    if resumeMs > 30 then
      local slow = state.stream.slowResumes or {}
      state.stream.slowResumes = slow
      if #slow < 40 then
        -- First three fields retain the old report format. Marks bound the work in this
        -- resume; it may cross multiple marks, so neither is necessarily the culprit.
        slow[#slow + 1] = {active.workKey, active.workHorizon and 'horizon' or (active.workFar and 'far' or 'near'),
          math.floor(resumeMs), kind, before, STAGE[active.work] or 'start', finite(now) and now or active.elapsed,
          active.resumeReadMs, active.resumeConcatMs, finite(now) and 'world' or 'land-update'}
      end
    end
    steps = steps + 1
    -- what a layer costs (SPEND): the build's ms since its last layer went out
    BUILD_MS[active.work] = (BUILD_MS[active.work] or 0) + resumeMs
    local function spent(layer)
      local ms = BUILD_MS[active.work] or 0
      BUILD_MS[active.work] = 0
      if not active.startupPinned and ms > 0 then SPEND[layer] = SPEND[layer] + (ms - SPEND[layer]) * SPEND.mix end
    end
    if not ok then
      active.failed[active.workKey] = tostring(message)
      if active.landing and active.landing.required[active.workKey] and state.job.state == 'working' then fail(message) end
      active.work = nil
    elseif message == WAIT and coroutine.status(active.work) == 'suspended' then
      -- its worker is still building: the build waits for the next part (above)
      active.waiting[active.workKey] = {co = active.work, scene = active.workScene, grass = active.workGrass,
        far = active.workFar or nil, horizon = active.workHorizon or nil}
      active.work = nil
    elseif message == AHEAD and coroutine.status(active.work) == 'suspended' then
      -- the road is out (buildTile's roadReady): the scene waits for its turn
      spent('road')
      active.parked[active.workKey] = {co = active.work}
      active.work = nil
    elseif message == GRASS and coroutine.status(active.work) == 'suspended' then
      -- the scene is out (sceneReady): the grass waits for its turn; of a full set and this one,
      -- a late one goes, else the one due latest
      spent('scene')
      local key = active.workKey
      active.parkedGrass[key] = {co = active.work}
      active.work = nil
      local count, worstKey, worstPriority = 0, nil, nil
      for parkedKey, slot in pairs(active.parkedGrass) do
        count = count + 1
        local priority = wanted[parkedKey] and grassRank(wanted[parkedKey].priority, leftOf(slot, 'grass')) or 1e20
        if not worstPriority or priority > worstPriority or (priority == worstPriority and parkedKey == key) then
          worstKey, worstPriority = parkedKey, priority
        end
      end
      if count > (poolNow and REMOTE.park ~= false and REMOTE.grassParked or AHEAD.grassParked) then loseGrass(worstKey) end
    elseif coroutine.status(active.work) == 'dead' then
      -- (a tile built whole, at a landing or without the early road, says nothing of a layer)
      if kind ~= 'road' then spent(kind) end
      active.work = nil
      completeLanding()
      trimTiles()
    end
    state.stream.building = active.work and 1 or 0
  until steps >= 10000 or timer:stop() >= limit
  -- the generator's pace (SPEND.rate, ms a second): from the frames it had work for the whole budget
  local used = timer:stop()
  if not active.startupPinned and used >= budgetMs * .9 and finite(dt) and dt > 0 then
    active.rateMs, active.rateT = (active.rateMs or 0) + used, (active.rateT or 0) + dt
    if active.rateT >= 1 then
      SPEND.rate = SPEND.rate + (active.rateMs / active.rateT - SPEND.rate) * SPEND.mix
      active.rateMs, active.rateT = 0, 0
    end
  end
end

local function pose(p)
  if not active or type(p) ~= 'table' or not finite(p.x) or not finite(p.y) then return end
  if math.abs(p.x) > 1e12 or math.abs(p.y) > 1e12 then return end
  if p.region and p.region ~= active.region.descriptor.id then return end
  if p.country and p.country ~= active.region.country.id then return end
  local old = active.pose
  active.pose = {x = p.x, y = p.y, z = finite(p.z) and p.z or nil,
    vx = finite(p.vx) and math.max(-10000, math.min(10000, p.vx)) or 0,
    vy = finite(p.vy) and math.max(-10000, math.min(10000, p.vy)) or 0}
  -- The wanted set and arrival times depend on the car's position, heading and speed.
  -- Recomputing it (~170 tiles) on every pose made garbage in every frame, but waiting for
  -- a whole 500 m tile leaves arrival times up to 7 s stale at 250 km/h. The renderer and
  -- the urgent-generation budget use those same times. Refresh at most every 100 m of travel
  -- along either axis as well as at the existing heading/speed/radius changes.
  local t = active.region.data.tileSize
  local speed = math.sqrt(active.pose.vx ^ 2 + active.pose.vy ^ 2)
  local ahead = math.min(speed * 3, 2000)
  local ax = speed > 0 and p.x + active.pose.vx / speed * ahead or p.x
  local ay = speed > 0 and p.y + active.pose.vy / speed * ahead or p.y
  -- and the corridor's end and the speed in 10 m/s steps: a near tile's priority is a time
  local reach = speed >= 15 and math.min(speed * AHEAD.corridor, AHEAD.reach) or 0
  local ex = speed > 0 and p.x + active.pose.vx / speed * reach or p.x
  local ey = speed > 0 and p.y + active.pose.vy / speed * reach or p.y
  local refresh = t / 5
  -- the camera's look (screenshot mode), in steps of 8 degrees: the sector follows it
  local look = MODE.name == 'screenshot' and type(p.look) == 'table' and finite(p.look[1]) and finite(p.look[2]) and p.look or nil
  local length = look and math.sqrt(look[1] ^ 2 + look[2] ^ 2) or 0
  MODE.look = length > 1e-6 and {look[1] / length, look[2] / length} or nil
  local turn = MODE.look and math.floor(math.deg(math.atan2(MODE.look[2], MODE.look[1])) / 8) or -99
  local signature = string.format('%d_%d_%d_%d_%d_%d_%d_%s_%s_%d_%s%d', math.floor(p.x / refresh), math.floor(p.y / refresh),
    math.floor(ax / t), math.floor(ay / t), math.floor(ex / t), math.floor(ey / t), math.floor(speed / 10),
    tostring(speed <= state.stream.farFast) .. tostring(speed <= PATH.treesFast), tostring(speed < VISTA_SPEED),
    finite(p.z) and math.floor(p.z / 100) or 0, MODE.name, turn)
  if signature ~= active.poseSignature then active.poseSignature, active.prioritiesDirty = signature, true end
  -- The predicted path (world.lua, predict.lua: x, y, cost triples): the cheapest cost in each
  -- tile, for priorities() (PATH). The wanted set is computed again when a tile joins or leaves
  -- the path or its cost moves by 100 m.
  if type(p.path) == 'table' then
    local cost, pts, own = {}, p.path, {}
    for k = 1, #pts - 2, 3 do
      local x, y, c = pts[k], pts[k + 1], pts[k + 2]
      if finite(x) and finite(y) and finite(c) then
        local key = keyOf(math.floor(x / t), math.floor(y / t))
        if not cost[key] or c < cost[key] then cost[key] = c end
        -- (the tiles the path itself crosses: a road missing there is urgent, one beside it is not)
        own[key] = true
        -- the corridor: the tiles within PATH.side m of the point (a street's other side, the
        -- block beside it), each PATH.sideCost m of road later
        local side = PATH.side
        if side and side > 0 then
          local i0, i1 = math.floor((x - side) / t), math.floor((x + side) / t)
          local j0, j1 = math.floor((y - side) / t), math.floor((y + side) / t)
          if i0 ~= i1 or j0 ~= j1 then
            local cs = c + PATH.sideCost
            for i = i0, i1 do
              for j = j0, j1 do
                local k2 = keyOf(i, j)
                if k2 ~= key and (not cost[k2] or cs < cost[k2]) then cost[k2] = cs end
              end
            end
          end
        end
      end
    end
    local keys = {}
    for key, c in pairs(cost) do keys[#keys + 1] = key .. '@' .. math.floor(c / 100) end
    table.sort(keys)
    local pathSignature = table.concat(keys, ',')
    if pathSignature ~= active.pathSignature then active.pathSignature, active.prioritiesDirty = pathSignature, true end
    active.pathCost, active.pathOwn = cost, own
  elseif active.pathCost then
    active.pathCost, active.pathOwn, active.pathSignature, active.prioritiesDirty = nil, nil, nil, true
  end
  local ep = active.epochPoint
  if (p.x - ep[1]) ^ 2 + (p.y - ep[2]) ^ 2 >= 250 * 250 then
    active.epoch, active.epochPoint = active.epoch + 1, {p.x, p.y}
  end
  -- A ready job starts the renderer's warm-up and descent. Keep every startup
  -- road/scene until the renderer confirms that the car has reached the ground.
  if p.state == 'driving' and active.startupPinned then
    active.startupPinned, active.prioritiesDirty = false, true
    active.epoch = active.epoch + 1
    trimTiles()
  end
  local lon, lat = geographic(active.region, p.x, p.y)
  if live and active.region.country.id == 'live' then live.note(lat, lon) end
  state.stream.car = {lon, lat}
  state.stream.geo = affineAt(active.region, p.x, p.y)
  -- the edge of the land the packs have, the neighbours' too: the first point within 3 km in one
  -- of eight directions that no region of a mounted pack covers
  local function covers(plon, plat)
    if inside(active.region.data.bounds, plon, plat) then return true end
    for _, r in ipairs(regions) do
      if r.data.schemaVersion == 2 and inside(r.data.bounds, plon, plat) then return true end
    end
    return false
  end
  local edge, k = 99, math.cos(math.rad(lat)) * 111.2
  for _, km in ipairs({.5, 1, 2, 3}) do
    for d = 0, 7 do
      local angle = d * math.pi / 4
      if km < edge and not covers(lon + km * math.cos(angle) / k, lat + km * math.sin(angle) / 111.2) then edge = km end
    end
  end
  state.stream.edgeKm = covers(lon, lat) and edge or 0
end

local function recount(entry)
  entry.triangles, entry.vertices = entrySize(entry)
end

local function layerEntry(key)
  if not active then return nil end
  return active.tiles[key] or active.horizon[key]
end

local function manifest(key, layer)
  local entry = layerEntry(key)
  if entry then
    layer = layer or 'road'
    entry.used = touch()
    if entry[layer] then entry[layer .. 'Taken'] = true; recount(entry) end
    return entry[layer]
  end
end


-- createMesh has copied these arrays to the engine. The renderer calls this only
-- after the entire layer has spawned, so its queue can no longer need the tables.
local function release(key, layer)
  layer = layer or 'road'
  if layer ~= 'road' and layer ~= 'scene' and layer ~= 'grass' and layer ~= 'far' and layer ~= 'horizon' then return false end
  local entry = layerEntry(key)
  local data = entry and entry[layer] or active and active.manifests[key .. ':' .. layer]
  if not data then return false end
  -- Delivered: the engine holds the meshes, the Forest commit and the grass cells keep
  -- what they still need. These item tables were most of the Lua heap that the game's
  -- collector walks (the far ring's crowns alone were ~78k tables), so only the count stays.
  local items = data.items or {}
  data.itemCount = #items
  -- The suspended generator's collector may still hold this same array. Replacing only
  -- the manifest field leaves the delivered meshes alive until that coroutine resumes.
  for i = #items, 1, -1 do items[i] = nil end
  data.items = {}
  if entry then
    entry[layer .. 'Delivered'] = true
    entry.used = touch()
    if layer == 'horizon' then entry.triangles, entry.vertices = 0, 0 else recount(entry) end
  end
  if layer == 'horizon' then trimHorizon() else trimTiles() end
  return true
end

-- Resident GPU meshes have gone. Removing the corresponding ready bit makes the
-- next visit rebuild from the compact source cells instead of reusing empty data.
unload = function(key, layer)
  if not active or (layer ~= nil and layer ~= 'road' and layer ~= 'scene' and layer ~= 'far' and layer ~= 'horizon') then return false end
  local entry, st = layerEntry(key), state.stream
  local farOnly = layer == 'far'
  local horizonOnly = layer == 'horizon'
  if active.workKey == key and ((horizonOnly and active.workHorizon) or (farOnly and active.workFar) or (not farOnly and not horizonOnly and not active.workFar and not active.workHorizon)) then
    active.work, active.workKey, st.building = nil, nil, 0
  end
  if (farOnly or horizonOnly) and active.parkedFar then active.parkedFar[key] = nil end
  if horizonOnly then
    if entry then entry.horizon, entry.horizonDelivered, entry.horizonTaken = nil, nil, nil end
    st.horizon[key], active.evicted[key .. ':horizon'] = nil, nil
    active.manifests[key .. ':horizon'] = nil
    active.horizon[key] = nil
    active.failed[key] = nil
    active.prioritiesDirty = true
    trimHorizon()
    return entry ~= nil
  elseif farOnly then
    if entry and entry.far then st.farUnloaded = (st.farUnloaded or 0) + 1 end   -- and those the renderer gave back
    if entry then entry.far, entry.farDelivered, entry.farTaken = nil, nil, nil end
    st.far[key], active.evicted[key .. ':far'] = nil, nil
    active.manifests[key .. ':far'] = nil
  else
    if active.parked then active.parked[key] = nil end
    if active.parkedGrass then active.parkedGrass[key] = nil end
    if entry then
      entry.road, entry.scene, entry.nav, entry.sceneLost = nil, nil, nil, nil
      entry.roadDelivered, entry.sceneDelivered, entry.roadTaken, entry.sceneTaken = nil, nil, nil, nil
      entry.grass, entry.grassTaken, entry.grassDelivered, entry.grassLost, entry.grassAgain = nil, nil, nil, nil, nil
      entry.grassChunks, entry.grassVersion = nil, nil
    end
    st.ready[key], st.scenes[key], st.grass[key], active.evicted[key .. ':road'] = nil, nil, nil, nil
    if st.whole then st.whole[key] = nil end
    active.manifests[key .. ':road'], active.manifests[key .. ':scene'], active.manifests[key .. ':grass'] = nil, nil, nil
  end
  active.failed[key] = nil
  if entry then
    if not entry.road and not entry.scene and not entry.far then active.tiles[key] = nil else recount(entry) end
  end
  active.prioritiesDirty = true
  trimTiles()
  return entry ~= nil
end

-- Streets on the picker map before any landing: road centre lines straight from the
-- mounted v2 blocks under the view, decoded a little per frame and cached per block.
-- Rank 1: motorway..secondary, 2: tertiary/residential/unclassified, 3: the rest.
local MAP_BLOCKS, MAP_CACHE = 48, 96
local RANK = {motorway = 1, trunk = 1, primary = 1, secondary = 1, tertiary = 2, residential = 2,
  unclassified = 2, living_street = 2}
local mapCache, mapClock, mapWork = {}, 0, nil

local function mapBlock(r, key, block)
  if block and block.memory then
    if coroutine.running() then coroutine.yield() end
    local lines = {}
    if not (live and type(live.cell) == 'function') then return lines end
    local i, j = key:match('^(-?%d+)_(-?%d+)$')
    i, j = tonumber(i), tonumber(j)
    if not i or not j then return lines end
    local cell = live.cell(i, j)
    if type(cell) ~= 'table' then return lines end
    local s = r.data.cellSize
    local g = affineAt(r, (i + .5) * s, (j + .5) * s)
    local seen = {}
    for _, road in ipairs(cell.roads or {}) do
      if road.id and not seen[road.id] then
        seen[road.id] = true
        local highway = tostring((road.tags and road.tags.highway) or ''):gsub('_link$', '')
        local geo, lastX, lastY = {}, nil, nil
        local box = {math.huge, math.huge, -math.huge, -math.huge}
        local pts = road.points or {}
        for n, p in ipairs(pts) do
          local x, y = p[1], p[2]
          if n == 1 or n == #pts or (lastX and (x - lastX) ^ 2 + (y - lastY) ^ 2 >= 225) then
            local dx, dy = x - g[1], y - g[2]
            local lat = g[4] + g[7] * dx + g[8] * dy
            local lon = g[3] + g[5] * dx + g[6] * dy
            geo[#geo + 1], geo[#geo + 2] = lat, lon
            box[1], box[2] = math.min(box[1], lat), math.min(box[2], lon)
            box[3], box[4] = math.max(box[3], lat), math.max(box[4], lon)
            lastX, lastY = x, y
          end
        end
        if #geo >= 4 then lines[#lines + 1] = {rank = RANK[highway] or 3, geo = geo, box = box} end
      end
    end
    return lines
  end
  local data = readBytes(block.path)
  coroutine.yield()
  local b, s = blocksOf(r.data), r.data.cellSize
  local bi, bj = key:match('^(-?%d+)_(-?%d+)$')
  bi, bj = tonumber(bi), tonumber(bj)
  local cx, cy = (bi + .5) * b * s, (bj + .5) * b * s
  local g = affineAt(r, cx, cy)
  local lines, seen = {}, {}
  for slot, range in pairs(cellformat.block(data)) do
    local i, j = bi * b + slot % b, bj * b + math.floor(slot / b)
    for _, road in ipairs(cellformat.roads(data, range[1], range[2], i * s, j * s)) do
      if not seen[road.id] then
        seen[road.id] = true
        local highway = (road.highway or ''):gsub('_link$', '')
        local geo, xy, lastX, lastY = {}, road.xy, nil, nil
        local box = {math.huge, math.huge, -math.huge, -math.huge}  -- lat/lon: south, west, north, east
        for n = 1, #xy, 2 do
          local x, y = xy[n], xy[n + 1]
          -- every bend of 15 m or more; the map never needs the 20 m profile knots
          if n == 1 or n == #xy - 1 or (x - lastX) ^ 2 + (y - lastY) ^ 2 >= 225 then
            local dx, dy = x - g[1], y - g[2]
            local lat, lon = g[4] + g[7] * dx + g[8] * dy, g[3] + g[5] * dx + g[6] * dy
            geo[#geo + 1], geo[#geo + 2] = lat, lon
            box[1], box[2] = math.min(box[1], lat), math.min(box[2], lon)
            box[3], box[4] = math.max(box[3], lat), math.max(box[4], lon)
            lastX, lastY = x, y
          end
        end
        lines[#lines + 1] = {rank = RANK[highway] or 3, geo = geo, box = box}
      end
    end
    coroutine.yield()
  end
  return lines
end

local function mapRoads(view, budgetMs, zoom)
  ensure()
  if type(view) ~= 'table' or not finite(view.w) or not finite(view.s) or not finite(view.e) or not finite(view.n) then return {} end
  local wanted, out, listed = {}, {}, regions
  if live then
    local extra = live.sync()
    if extra then
      listed = {extra}
      for i = 1, #regions do listed[#listed + 1] = regions[i] end
    end
  end
  for _, r in ipairs(listed) do
    local b = r.data.bounds
    if r.data.schemaVersion == 2 and b[1] <= view.e and b[3] >= view.w and b[2] <= view.n and b[4] >= view.s then
      local x0, y0, x1, y1 = math.huge, math.huge, -math.huge, -math.huge
      for _, p in ipairs({{view.s, view.w}, {view.s, view.e}, {view.n, view.w}, {view.n, view.e}}) do
        local x, y = localPoint(r, p[1], p[2])
        x0, y0, x1, y1 = math.min(x0, x), math.min(y0, y), math.max(x1, x), math.max(y1, y)
      end
      local size = blocksOf(r.data) * r.data.cellSize
      local bi0, bj0, bi1, bj1 = math.floor(x0 / size), math.floor(y0 / size), math.floor(x1 / size), math.floor(y1 / size)
      local cx, cy = (x0 + x1) / (2 * size), (y0 + y1) / (2 * size)
      -- At street zoom a wider window exposes more blocks. Keep the streets in its centre
      -- even when the newly visible outskirts would exceed the decode budget.
      if zoom and zoom >= 11 then
        bi0, bi1 = math.max(bi0, math.floor(cx) - 6), math.min(bi1, math.floor(cx) + 6)
        bj0, bj1 = math.max(bj0, math.floor(cy) - 6), math.min(bj1, math.floor(cy) + 6)
      end
      if (bi1 - bi0 + 1) * (bj1 - bj0 + 1) <= MAP_BLOCKS * 4 then
        for bj = bj0, bj1 do
          for bi = bi0, bi1 do
            local key = keyOf(bi, bj)
            if r.data.blocks[key] then
              wanted[#wanted + 1] = {r = r, key = key, id = r.descriptor.id .. ':' .. key, d = (bi + .5 - cx)^2 + (bj + .5 - cy)^2}
            end
          end
        end
      end
    end
  end
  if #wanted > MAP_BLOCKS then
    if not zoom or zoom < 11 then return out end
    table.sort(wanted, function(a,b) return a.d < b.d or (a.d == b.d and a.id < b.id) end)
    for i = #wanted, MAP_BLOCKS + 1, -1 do wanted[i] = nil end
  end
  mapClock = mapClock + 1
  local missing
  for _, w in ipairs(wanted) do
    local hit = mapCache[w.id]
    if hit then hit.used = mapClock; out[#out + 1] = hit.lines elseif not missing then missing = w end
  end
  if mapWork and mapWork.id ~= (missing and missing.id) and mapCache[mapWork.id] == nil then
    -- keep finishing a block still in view; drop one the player panned away from
    local still = false
    for _, w in ipairs(wanted) do if w.id == mapWork.id then still = true end end
    if not still then mapWork = nil end
  end
  if not mapWork and missing then
    local w = missing
    mapWork = {id = w.id, co = coroutine.create(function() return mapBlock(w.r, w.key, w.r.data.blocks[w.key]) end)}
  end
  local timer = hptimer()
  budgetMs = finite(budgetMs) and budgetMs or 3
  while mapWork and timer:stop() < budgetMs do
    local ok, lines = coroutine.resume(mapWork.co)
    if not ok then
      mapCache[mapWork.id], mapWork = {lines = {}, used = mapClock, error = tostring(lines)}, nil
    elseif coroutine.status(mapWork.co) == 'dead' then
      mapCache[mapWork.id] = {lines = lines, used = mapClock}
      out[#out + 1] = lines
      mapWork = nil
      local count, oldest, oldestAt = 0, nil, nil
      for id, entry in pairs(mapCache) do
        count = count + 1
        if not oldestAt or entry.used < oldestAt then oldest, oldestAt = id, entry.used end
      end
      if count > MAP_CACHE then mapCache[oldest] = nil end
    end
  end
  return out
end

-- Which horizon meshes to show. A coarser tile stays until every finer tile that overlaps
-- it is ready, then the swap is the whole set: no hole and no second surface on the same
-- ground. rank 0 is the finest. Aligned rings give each fine tile one parent.
function M.horizonShow(candidates, ready)
  candidates, ready = candidates or {}, ready or {}
  local hidden = {}
  local function overlaps(a, b)
    return a[1] < b[3] and b[1] < a[3] and a[2] < b[4] and b[2] < a[4]
  end
  for _, coarse in ipairs(candidates) do
    local children = {}
    for _, fine in ipairs(candidates) do
      if fine.rank < coarse.rank and fine.rect and coarse.rect and overlaps(fine.rect, coarse.rect) then
        children[#children + 1] = fine
      end
    end
    if #children > 0 then
      local allReady = true
      for _, fine in ipairs(children) do
        if not ready[fine.key] then allReady = false; break end
      end
      if allReady then hidden[coarse.key] = true
      else for _, fine in ipairs(children) do hidden[fine.key] = true end end
    end
  end
  local show = {}
  for _, candidate in ipairs(candidates) do
    if ready[candidate.key] and not hidden[candidate.key] then show[#show + 1] = candidate.key end
  end
  return show
end

-- Jump buttons for a country: county zips only. Grid regions stay in the catalog (coverage,
-- landing) and are not places. A section with no landing is skipped; one with no title uses its id.
function M.sectionPlaces(regions)
  local places = {}
  if type(regions) ~= 'table' then return places end
  for _, region in ipairs(regions) do
    local at = type(region) == 'table' and region.section == true and region.landing
    if type(at) == 'table' and type(at.lat) == 'number' and type(at.lon) == 'number' then
      local title = region.title or region.id
      places[#places + 1] = {title, at.lat, at.lon, region.country, title}
    end
  end
  return places
end

M.refresh = refresh
M.mapRoads = mapRoads
M.at = at
M.keepsLeft = function()
  return active ~= nil and generator.keepsLeft ~= nil and generator.keepsLeft(active.region.country and active.region.country.id, active.region.data.look)
end
-- The road sign family (signstyle.lua) of the region the car is in: the exit board colour for
-- the junction strip (location.lua). Cached per region; the place is the pack's geo origin.
do
  local okStyles, styles = pcall(require, 'ge/extensions/e2r/signstyle')
  local cachedFor, cached
  M.signFamily = function()
    if not okStyles or type(styles) ~= 'table' or not active then return styles and styles.DEFAULT or {} end
    local r = active.region
    if cachedFor ~= r then
      local geo = r.data and r.data.geo
      cached = styles.family(r.country and r.country.id, r.data and r.data.look,
        type(geo) == 'table' and geo[4] or nil, type(geo) == 'table' and geo[3] or nil)
      cachedFor = r
    end
    return cached
  end
end
-- the block of countries landed in and its country's id (warmset.lua); nil on the proving ground,
-- whose tour goes through every block
M.block = function()
  local r = active and active.region
  if not r or r.data and type(r.data.geo) == 'table' and r.data.geo.tour then return nil end
  local look, id = r.data and r.data.look, r.country and r.country.id
  local okOrigin, origin = pcall(require, 'ge/extensions/e2r/origin')
  if okOrigin and type(origin) == 'table' then look, id = origin.look(id, look), origin.of(id) end
  return type(look) == 'table' and look.block or generator.blockOf and generator.blockOf(id) or nil, id
end
-- the kit houses and fronts (housekit.lua, blockkit.lua) of the place landed in, as the Forest's kinds (world.lua warms them)
M.houseShapes = function()
  local block, id = M.block()
  if not block and not id or not realStyle then return {} end
  local out = M.houseKitWanted() and require('ge/extensions/e2r/housekit').shapes(block, id) or {}
  if M.frontKitWanted() then
    for _, shape in ipairs(require('ge/extensions/e2r/blockkit').shapes(block)) do out[#out + 1] = shape end
  end
  for k, shape in ipairs(out) do out[k] = shape .. '#still' end
  return out
end
M.land = land
M.update = update
M.pose = pose
M.manifest = manifest
M.release = release
-- Is the far tile the generator holds whole: its buildings in, not the ground alone? (the replay's
-- measure of the land ahead, world.lua replayAhead)
M.farWhole = function(key)
  local entry = active and active.tiles[key]
  return entry ~= nil and entry.far ~= nil and entry.decor == true
end
-- Pending lawn chunks have their own owner in world.lua, so a restarted build can replace
-- them without removing other scene detail. At most one chunk is taken per frame.
M.grassChunkState = function(key)
  local entry = active and active.tiles[key]
  if not entry then return nil, false end
  return entry.grassVersion, entry.grassChunks and #entry.grassChunks > 0 or false
end
M.takeGrassChunk = function(key)
  local entry = active and active.tiles[key]
  if not entry or not entry.grassChunks or #entry.grassChunks == 0 then return nil end
  return table.remove(entry.grassChunks, 1)
end
local function setTune(tune)
  ensure()
  local out = clampTune(tune)
  local changed = false
  for _, key in ipairs({'maxTrees','maxFarTrees','maxGrass','maxRocks','forestSpacing','groundSpacing','groundTrees','propSpacing'}) do
    if out[key] ~= pendingTune[key] then changed = true end
  end
  -- the parked-car setting also controls the generated yard cars
  if (out.parkedCars > 0) ~= ((pendingTune.parkedCars or 0) > 0) then changed = true end
  pendingTune = out
  if active then
    active.tune = out
    active.prioritiesDirty = true
    if changed then
      -- Also invalidate prepared tiles which have not reached the renderer yet.
      -- Otherwise a preset change leaves a ring built with the previous density.
      if active.work and not active.workHorizon then active.work, active.workKey, state.stream.building = nil, nil, 0 end
      local keys = {}
      for key in pairs(active.tiles) do keys[#keys+1] = key end
      for _, key in ipairs(keys) do unload(key); unload(key, 'far') end
    end
  end
  if state.stream then
    state.stream.loadRadius = out.nearM
    state.stream.farRadius = out.farM
    state.stream.tune = out
  end
  return out
end

-- The layers the player keeps drawn (quality.lua M.LAYERS; world.lua's switches). Trees, grass
-- and street furniture reach the generator as counts of the tune; the others are options of a
-- build: facades (the facade kit, city details, a house's parts), roadDetail (signs, signals,
-- lane arrows), props (the yards too), farDecor (a far tile's buildings and trees). Returns
-- true when a layer changed: what is prepared and built is given up, as for a density.
-- The player's relief settings (world.lua options reliefStrength, reliefForms): factors of the
-- ground's unevenness (generator.lua RELIEF and RELIEF.long on the lattice's nodes, VEG.fine on the
-- block that is the land itself). 1: as measured. A change gives up what is prepared and built, as
-- a layer's does. Returns true when something changed. 2 by default since 3.12: the user's choice,
-- twice what was measured (world.lua RELIEF_REV moves the old defaults of a saved file once).
M.relief = {strength = 2, forms = 2}
M.setRelief = function(strength, forms)
  strength, forms = tonumber(strength) or M.relief.strength, tonumber(forms) or M.relief.forms
  strength, forms = math.max(0, math.min(3, strength)), math.max(0, math.min(3, forms))
  if strength == M.relief.strength and forms == M.relief.forms then return false end
  M.relief = {strength = strength, forms = forms}
  if active then
    active.prioritiesDirty = true
    if active.work and not active.workHorizon then active.work, active.workKey, state.stream.building = nil, nil, 0 end
    local keys = {}
    for tile in pairs(active.tiles) do keys[#keys + 1] = tile end
    for _, tile in ipairs(keys) do unload(tile); unload(tile, 'far') end
  end
  return true
end
local layerState = ''
M.layers = nil
M.setLayers = function(layers)
  layers = type(layers) == 'table' and layers or {}
  local key = ''
  for _, name in ipairs(quality.LAYERS) do key = key .. (layers[name] == false and '0' or '1') end
  M.layers = layers
  if key == layerState then return false end
  local first = layerState == ''
  layerState = key
  if first and not key:find('0', 1, true) then return false end   -- everything drawn: as before the switches
  if active then
    active.prioritiesDirty = true
    if active.work and not active.workHorizon then active.work, active.workKey, state.stream.building = nil, nil, 0 end
    local keys = {}
    for tile in pairs(active.tiles) do keys[#keys + 1] = tile end
    for _, tile in ipairs(keys) do unload(tile); unload(tile, 'far') end
  end
  return true
end

M.unload = unload
M.setTune = setTune
-- The generator's mode (MODE above): 'auto', 'extreme' or 'screenshot'; the wanted set is read
-- again. Returns the mode in force.
M.setMode = function(name)
  name = quality.mode(name)
  if name ~= MODE.name then
    MODE.name, MODE.look = name, nil
    MODE.cache = name == 'screenshot' and MODE.shotCache or 1
    if active then active.prioritiesDirty, active.poseSignature = true, nil end
  end
  if state and state.stream then state.stream.mode = name end
  return name
end
M.mode = function() return MODE.name end
-- The climate of a point of the landing's frame (biome.lua's place: group, class, west), a
-- universe's or the lab's own where the tile has one; nil without the climate grid.
M.placeAt = function(x, y)
  if not active or not BIOME or not BIOME.available() then return nil end
  local r = active.region
  local geo = M.geoOf(r)
  if not geo or not finite(x) or not finite(y) then return nil end
  local lab, universes = M.lab, M.universes
  if lab then
    local size = r.data.tileSize
    local knobs = lab.resolve(r.descriptor.id .. ':' .. keyOf(math.floor(x / size), math.floor(y / size))) or NONE_LIST
    local knob = knobs.option or NONE_LIST
    local universe = universes and realStyle and knob.universe and universes.get(knob.universe) or nil
    local climate = universes and knob.climate and universes.climate(knob.climate) or (universe and universe.climate) or nil
    if type(climate) == 'table' and BIOME.forcedAt then return BIOME.forcedAt(climate, geo, x, y) end
  end
  return BIOME.at(geo, x, y)
end
-- The longitude and latitude of a point of the landing's frame (the region's affine, ~200 m);
-- nil before a landing or where the region has no geo.
M.lonlatAt = function(x, y)
  if not active or not BIOME then return nil end
  local geo = M.geoOf(active.region)
  if not geo or not finite(x) or not finite(y) then return nil end
  return BIOME.lonlat(geo, x, y)
end
-- the region's geographic affine, the world tour's answering for its road (one copy a region)
M.geoOf = function(r)
  local geo = r and r.data and r.data.geo
  if not geo then return nil end
  local spec = M.tourOf(r)
  if not spec then return geo end
  if r.tourGeo == nil or r.tourGeo.tour ~= spec then r.tourGeo = M.TOUR.geo(geo, spec) end
  return r.tourGeo
end
-- the world tour's stop at a point (the lab's card, the location line), nil off its road
M.tourStopAt = function(x, y)
  local spec = active and M.tourOf(active.region)
  return spec and M.TOUR.at(spec, x, y) or nil
end
-- The tile under a point of the landing's frame (the car when no point is given): its key, the
-- lab's name for it and its indices; nil before a landing.
M.tileAt = function(x, y)
  if not active then return nil end
  local p = active.pose or active.landing
  x, y = x or (p and p.x), y or (p and p.y)
  if not finite(x) or not finite(y) then return nil end
  local size = active.region.data.tileSize
  local i, j = math.floor(x / size), math.floor(y / size)
  local key = keyOf(i, j)
  return key, active.region.descriptor.id .. ':' .. key, i, j
end
-- Build tiles again with the lab's values of now: one tile (its near and far layers), or every
-- tile there is when no key is given. The scheduler builds what is wanted again, the nearest
-- first; world.lua drops a tile's objects when its layers leave the status. Returns how many.
M.rebuild = function(key)
  if not active then return 0 end
  if active.work and not active.workHorizon and (key == nil or active.workKey == key) then
    active.work, active.workKey, state.stream.building = nil, nil, 0
  end
  local keys = {}
  if key then
    keys[1] = key
  else
    for k in pairs(active.tiles) do keys[#keys + 1] = k end
  end
  local n = 0
  for _, k in ipairs(keys) do
    -- (a worker's job for the tile goes too: it was built with the values of before, and its
    -- parts would come in as the new tile's; until 30.11 only a build of this thread was dropped)
    REMOTE.drop(k)
    local a, b = unload(k), unload(k, 'far')
    if a or b then n = n + 1 end
  end
  if not key then
    -- (and the jobs of tiles not built yet)
    local sent = {}
    for k in pairs(REMOTE.jobs) do sent[#sent + 1] = k end
    for _, k in ipairs(sent) do REMOTE.drop(k) end
  end
  active.prioritiesDirty = true
  return n
end
-- The developer's loop (earthng/dev): every build in flight is given up, here and in the workers,
-- and what is built stays. A build is a coroutine of the code it began with: after a module took
-- its file anew (hotswap.lua) it would go on half old, half new. The scheduler starts what is
-- still wanted again, a tile that had its road for its scene or its grass alone. Returns how many.
M.cancelBuilds = function()
  if not active then return 0 end
  local n = 0
  local function lost(key, slot)
    n = n + 1
    if slot.far or slot.horizon then REMOTE.drop(key)
    elseif slot.grass then loseGrass(key)
    elseif slot.scene then loseScene(key)
    else REMOTE.drop(key) end
  end
  if active.work then
    lost(active.workKey, {far = active.workFar, horizon = active.workHorizon, scene = active.workScene, grass = active.workGrass})
    active.work, active.workKey, state.stream.building = nil, nil, 0
  end
  local function each(set, slotOf)
    local keys = {}
    for key in pairs(set or NONE_LIST) do keys[#keys + 1] = key end
    for _, key in ipairs(keys) do
      local slot = slotOf(set[key])
      set[key] = nil
      lost(key, slot)
    end
  end
  each(active.waiting, function(slot) return slot end)
  each(active.parkedFar, function(slot) return {far = slot.far or not slot.horizon, horizon = slot.horizon} end)
  -- (loseScene and loseGrass count a parked build they find: these are given up, not lost)
  each(active.parked, function() return {scene = true} end)
  each(active.parkedGrass, function() return {grass = true} end)
  local sent = {}
  for key in pairs(REMOTE.jobs) do sent[#sent + 1] = key end
  for _, key in ipairs(sent) do REMOTE.drop(key); n = n + 1 end
  active.prioritiesDirty = true
  return n
end
M.localPoint = function(lat, lon) if active then return localPoint(active.region, lat, lon) end end
-- the landing region's look (looks.py): the lab's defaults for its slots
M.regionLook = function() return active and active.region.data.look or nil end
-- what far.lua reads: the landing region, every mounted region and the frame conversions
M.farSource = function()
  if not active then return nil end
  local src = active.farSource
  if not src then
    src = {region = active.region, regions = regions, geographic = geographic, localPoint = localPoint}
    active.farSource = src
  end
  return src
end
-- The World Editor layer (editor/earthngSave.lua) saves, then calls this: tiles built
-- from now on carry the new records without a restart. Unchanged records keep their
-- tables, so scenes already built keep spawning them.
M.reloadEditorObjects = function()
  if not active then return nil, 'no landing' end
  local r = active.region
  local records, err = manualEditor.load(function(lat, lon) return editorPoint(r, lat, lon) end)
  active.editorObjects, active.editorRev = manualEditor.reconcile(active.editorObjects, records, active.editorRev or 0)
  state.stream.editorObjectsError = err
  if err and type(log) == 'function' then
    log('E', 'e2r_manual_editor', 'Cannot load ' .. manualEditor.path .. ': ' .. err)
  end
  return #active.editorObjects, err
end
M.editorObjects = function() return active and active.editorObjects or {} end
-- the object sets the style packs brought (editstore.loadStyles), for the editor's Draw panel
M.packSets = function() return active and active.packSets or {} end
-- BeamMP (docs/BEAMMP.md): whether this game is a BeamMP client. Only looked at, never relied on:
-- every client builds the same world from the same mods and layers, nothing of EarthNG is synced.
M.MP_EXTENSIONS = {'MPCoreNetwork', 'MPGameNetwork', 'MPVehicleGE'}
function M.multiplayer()
  local ext = rawget(_G, 'extensions')
  for _, name in ipairs(M.MP_EXTENSIONS) do
    if rawget(_G, name) ~= nil then return name end
    local ok, loaded = pcall(function() return ext and ext.isExtensionLoaded and ext.isExtensionLoaded(name) end)
    if ok and loaded then return name end
  end
  return nil
end
-- The player's edits (edits.lua, editstore.lua): read at the landing and again when the editor
-- saves. active.edits is the prepared list and its grid; state.stream.editErrors the layers that
-- could not be read (they change nothing).
function M.loadEdits()
  if not active then return nil end
  local r = active.region
  -- (a host without the store, the benches' own require, has no layers: the pack as it is)
  local layers, errors
  if editstore then layers, errors = editstore.load() end
  errors = errors or {}
  active.edits = edits.prepare(layers, function(lat, lon) return editorPoint(r, lat, lon) end)
  local mp = M.multiplayer()
  if mp and not active.mpLogged and rawget(_G, 'log') then
    active.mpLogged = true
    local names = {}
    for _, l in ipairs(layers or {}) do names[#names + 1] = tostring(l.name) end
    log('I', 'e2r_mp', 'BeamMP (' .. mp .. '): edit layers ' .. table.concat(names, ', ')
      .. '; every client needs the same ones (docs/BEAMMP.md)')
  end
  -- the style packs (stylepack.lua): into this VM's houses.lua now, to the workers with each job
  local okH, houses = pcall(require, 'ge/extensions/e2r/houses')
  local okS, packs = false, nil
  if editstore then okS, packs = pcall(editstore.loadStyles, okH and houses or nil) end
  if okS and packs then
    active.styles = packs.styles
    active.packSets = packs.sets
    if packs.styles and okH then require('ge/extensions/e2r/stylepack').install(packs.styles, houses) end
    -- their own textures: the materials the game has not got yet, through one small file
    if packs.materials and type(loadJsonMaterialsFile) == 'function' and type(jsonWriteFile) == 'function' then
      local fresh, n = {}, 0
      for name, def in pairs(packs.materials) do
        if not (scenetree and scenetree.findObject and scenetree.findObject(name)) then fresh[name] = def; n = n + 1 end
      end
      if n > 0 then
        M.styleMatSeq = (M.styleMatSeq or 0) + 1
        local tmp = string.format('e2r_world/style_materials_%d.json', M.styleMatSeq)
        pcall(function() jsonWriteFile(tmp, fresh, false); loadJsonMaterialsFile('/' .. tmp) end)
      end
    end
    local okT, tool = pcall(require, 'ge/extensions/e2r/edittool')
    if okT and type(tool) == 'table' then tool.packPresets = packs.presets end
    for _, err in ipairs(packs.errors) do errors[#errors + 1] = err end
  end
  state.stream.editErrors = #errors > 0 and errors or nil
  state.stream.edits = #active.edits.list
  for _, err in ipairs(errors) do
    if type(log) == 'function' then log('E', 'e2r_edits', err) end
  end
  return active.edits
end
-- Pure: a prepared list's edits by id, {sig, box}: what M.reloadEdits tells a changed edit by.
function M.editSigs(prepared)
  local out = {}
  for _, e in ipairs(prepared and prepared.list or {}) do out[e.id] = {e.sig, e.box} end
  return out
end
-- (9.12) The layers read again and nothing built: the edit tool collects changes and the player
-- builds them together (editui.lua S.hold), and what it picks meanwhile must be the map as the
-- changes leave it (a second change of a feature was made from the map before the first one).
-- active.editsBuilt keeps the edits the tiles in the game were built with, for M.reloadEdits. A
-- tile built meanwhile for any other reason has the collected changes already.
function M.stageEdits()
  if not active then return false end
  local r = active.region
  active.editsBuilt = active.editsBuilt or M.editSigs(active.edits)
  local layers = editstore and editstore.load() or nil
  active.edits = edits.prepare(layers, function(lat, lon) return editorPoint(r, lat, lon) end)
  state.stream.edits = #active.edits.list
  return true
end
-- Read the layers again; returns the keys of the built tiles an added, changed or removed edit
-- reaches (world.lua builds them again in place: M.editsChanged there).
function M.reloadEdits()
  if not active then return {} end
  -- (the edits the standing tiles were built with: M.stageEdits may have read newer ones since)
  local sig = active.editsBuilt or M.editSigs(active.edits)
  active.editsBuilt = nil
  local after = M.loadEdits()
  local boxes = {}
  local now = {}
  for _, e in ipairs(after.list) do
    now[e.id] = true
    local was = sig[e.id]
    if not was or was[1] ~= e.sig then
      boxes[#boxes + 1] = e.box
      if was then boxes[#boxes + 1] = was[2] end
    end
  end
  for id, was in pairs(sig) do if not now[id] then boxes[#boxes + 1] = was[2] end end
  local keys = M.editKeys(boxes, active.tiles, active.horizon, active.region.data.tileSize, edits.PAD)
  return M.staleKeys(keys, after, active.editStamps, active.tiles, active.horizon, active.region.data.tileSize)
end
-- The standing tiles built with other edits than those that reach them now, added to keys (the
-- tiles the changed edits' boxes name). A tile built while changes were collected (M.stageEdits)
-- has them; when the player then undoes one, the edits are again those of before the collecting
-- and no box names the tile. (Until 13.12 it kept the undone change until it was built for another
-- reason.) stamps: key (.. '|far' for a far tile) -> edits.stamp of what it was built with; a key
-- named here is built again, so its stamp is the edits of now.
M.STAMPS_MOST = 4000
function M.staleKeys(keys, prepared, stamps, tiles, horizon, tileSize)
  if not stamps then return keys end
  local listed = {}
  for _, k in ipairs(keys) do listed[k] = true end
  local standing = {}
  local function check(k, sk, x0, y0, size)
    standing[sk] = true
    local have = stamps[sk]
    if have == nil then return end
    local now = edits.stamp(edits.forRect(prepared, {x0, y0, x0 + size, y0 + size}))
    if have ~= now then
      stamps[sk] = now
      if not listed[k] then listed[k] = true; keys[#keys + 1] = k end
    end
  end
  for k, entry in pairs(tiles or {}) do
    local i, j = k:match('^(-?%d+)_(-?%d+)$')
    i, j = tonumber(i), tonumber(j)
    if i then
      if type(entry) ~= 'table' or entry.road or entry.scene then check(k, k, i * tileSize, j * tileSize, tileSize) end
      if type(entry) == 'table' and entry.far then check(k, k .. '|far', i * tileSize, j * tileSize, tileSize) end
    end
  end
  for k in pairs(horizon or {}) do
    local size, i, j = k:match('^[hv](%d+):(-?%d+)_(-?%d+)$')
    size, i, j = tonumber(size), tonumber(i), tonumber(j)
    if size then check(k, k, i * size, j * size, size) end
  end
  -- (the stamps of tiles long gone, once there are many; a tile being built now is not standing
  -- yet and keeps its own)
  local n = 0
  for _ in pairs(stamps) do n = n + 1 end
  if n > M.STAMPS_MOST then
    for sk in pairs(stamps) do if not standing[sk] then stamps[sk] = nil end end
  end
  table.sort(keys)
  return keys
end
-- The keys of the tiles a box of an edit reaches: near and far tiles 'i_j' of tileSize, horizon
-- and vista blocks '<h|v><size>:i_j' of their own size (they carry the stamps' ground too; until
-- 9.12 only 'i_j' keys were built again and the horizon kept the ground of before).
function M.editKeys(boxes, tiles, horizon, tileSize, pad)
  local keys = {}
  local function reach(k, x0, y0, size)
    for _, b in ipairs(boxes) do
      if b[1] - pad <= x0 + size and b[3] + pad >= x0 and b[2] - pad <= y0 + size and b[4] + pad >= y0 then
        keys[#keys + 1] = k
        return
      end
    end
  end
  for k in pairs(tiles or {}) do
    local i, j = k:match('^(-?%d+)_(-?%d+)$')
    i, j = tonumber(i), tonumber(j)
    if i then reach(k, i * tileSize, j * tileSize, tileSize) end
  end
  for k in pairs(horizon or {}) do
    local size, i, j = k:match('^[hv](%d+):(-?%d+)_(-?%d+)$')
    size, i, j = tonumber(size), tonumber(i), tonumber(j)
    if size then reach(k, i * size, j * size, size) end
  end
  table.sort(keys)
  return keys
end
M.edits = function() return active and active.edits or nil end
-- A zone's options over a tile's (edits.ZONE_OPTIONS): the lab's knobs by name; a climate by its
-- name (universe.lua); the look's block, buildings and trees slots.
function M.zoneInto(options, zoned)
  if not zoned then return options end
  for k, v in pairs(zoned) do
    if k == 'climate' then
      local u = M.universes
      local c = u and u.climate and u.climate(v)
      if c then options.climate = c end
    elseif k == 'block' or k == 'buildingsLook' or k == 'treesLook' then
      local look = {}
      for name, value in pairs(options.look or {}) do look[name] = value end
      look[k == 'block' and 'block' or (k == 'buildingsLook' and 'buildings' or 'trees')] = v
      options.look = look
    else
      options[k] = v
    end
  end
  return options
end
-- The pack's features at (x, y) of the frame with the player's edits applied, nearest first
-- (edits.pick): what the editor's inspector shows. Reads the cells there now, outside the
-- builder's coroutine (its pause does nothing meanwhile).
-- the features (edits applied) whose middle lies in rect {x0, y0, x1, y1}: the edit tool's box
-- selection; at most 1 km across
function M.featuresIn(rect)
  if not active then return nil, 'no landing' end
  if not (finite(rect[1]) and finite(rect[2]) and finite(rect[3]) and finite(rect[4])) then return nil, 'bad box' end
  if rect[3] - rect[1] > 1000 or rect[4] - rect[2] > 1000 then return nil, 'the box is too large' end
  local r = active.region
  local s = r.data.cellSize
  local pad = {rect[1] - 60, rect[2] - 60, rect[3] + 60, rect[4] + 60}
  local pause = active.pause
  active.pause = function() end
  local ok, out = pcall(function()
    local cells, memo = {}, {}
    for i = math.floor(pad[1] / s), math.floor(pad[3] / s) do
      for j = math.floor(pad[2] / s), math.floor(pad[4] / s) do
        if hasCell(r, i, j) then cells[#cells + 1] = loadCell(keyOf(i, j), i, j, pad, memo) end
      end
    end
    local list = edits.forRect(active.edits, pad)
    if list then cells = edits.apply(cells, list, pad) end
    return edits.within(cells, rect)
  end)
  active.pause = pause
  if not ok then return nil, tostring(out) end
  return out
end
function M.featuresAt(x, y, radius)
  if not active then return nil, 'no landing' end
  if not (finite(x) and finite(y)) then return nil, 'bad point' end
  radius = radius or 6
  local r = active.region
  local s = r.data.cellSize
  local rect = {x - radius - 60, y - radius - 60, x + radius + 60, y + radius + 60}
  local pause = active.pause
  active.pause = function() end
  local ok, out = pcall(function()
    local cells, memo = {}, {}
    for i = math.floor(rect[1] / s), math.floor(rect[3] / s) do
      for j = math.floor(rect[2] / s), math.floor(rect[4] / s) do
        if hasCell(r, i, j) then cells[#cells + 1] = loadCell(keyOf(i, j), i, j, rect, memo) end
      end
    end
    local list = edits.forRect(active.edits, rect)
    if list then cells = edits.apply(cells, list, rect) end
    return edits.pick(cells, x, y, radius)
  end)
  active.pause = pause
  if not ok then return nil, tostring(out) end
  return out
end
-- false for an item built from a record that has since been moved or removed
M.editorObjectCurrent = function(id, rev)
  if not active then return false end
  for _, p in ipairs(active.editorObjects or {}) do
    if p.id == id then return p.rev == rev end
  end
  return false
end
M.nav = function(key) local entry = active and active.tiles[key]; return entry and entry.nav end
-- The routing graph of the region driven now (routing/<region>.bin beside regions/, from
-- earthng/build_routing.py; a companion zip may bring it): path, a key that changes with the region.
-- The world frame is that region's own, so its graph needs no transform.
M.routing = function()
  if not active then return nil end
  local d = active.region.descriptor
  local root = type(d.manifest) == 'string' and d.manifest:match('^(.*)/regions/')
  local path = root and (root .. '/routing/' .. tostring(d.id) .. '.bin')
  if path and exists(path) then return path, active.region.country.id .. '/' .. tostring(d.id) end
end
M.readBytes = readBytes
-- The player's roads for the routes (routing.overlay): new roads, the roads they cut (tees) and the
-- roads hidden, in the driven region's frame, and a signature that changes with any of them.
M.routingEdits = function()
  local list = active and active.edits and active.edits.list
  if not list or #list == 0 then return nil end
  local spec, sigs = {roads = {}, tees = {}, hidden = {}}, {}
  for _, e in ipairs(list) do
    if e.add and e.add.kind == 'roads' and e.add.feature.points then
      local f = e.add.feature
      spec.roads[#spec.roads + 1] = {nodes = f.nodes, points = f.points, tags = f.tags}
      for _, t in ipairs(e.tees or {}) do spec.tees[#spec.tees + 1] = t end
      sigs[#sigs + 1] = e.sig
    elseif e.op == 'hide' and e.kind == 'roads' and e.nodes then
      spec.hidden[#spec.hidden + 1] = e.nodes
      sigs[#sigs + 1] = e.sig
    end
  end
  if #sigs == 0 then return nil end
  spec.sig = edits.sig(sigs)
  return spec
end
-- The routing graphs of the pack regions round a box (lat/lon), each with the move into the
-- driven region's frame (nil for that region itself): the route goes as far as the land that
-- foreignOf streams in.
M.routingRegions = function(south, west, north, east)
  if not active then return {} end
  local out, r0 = {}, active.region
  for _, r in ipairs(regions) do
    local b, d = r.data.bounds, r.descriptor
    if r.data.schemaVersion == 2 and b[1] <= east and b[3] >= west and b[2] <= north and b[4] >= south then
      local root = type(d.manifest) == 'string' and d.manifest:match('^(.*)/regions/')
      local path = root and (root .. '/routing/' .. tostring(d.id) .. '.bin')
      if path and exists(path) then
        local toWorld
        local f, f0 = r.data.frame, r0.data.frame
        if r == r0 then
          toWorld = nil
        elseif type(f) == 'table' and type(f0) == 'table' and f.crs == f0.crs and vector(f.origin, 2) and vector(f0.origin, 2) then
          -- one UTM zone: the frames differ by their origins alone
          local dx, dy = f.origin[1] - f0.origin[1], f.origin[2] - f0.origin[2]
          toWorld = function(x, y) return x + dx, y + dy end
        else
          toWorld = function(x, y)
            local lon, lat = geographic(r, x, y)
            return localPoint(r0, lat, lon)
          end
        end
        out[#out + 1] = {path = path, key = r.country.id .. '/' .. tostring(d.id), toWorld = toWorld}
      end
    end
  end
  table.sort(out, function(p, q) return p.key < q.key end)
  return out
end
-- world x, y -> lat, lon by the region's own projection (the stream's geo is an affine at the car)
M.toGeo = function(x, y)
  if not active then return nil end
  local lon, lat = geographic(active.region, x, y)
  return lat, lon
end
M.status = function() ensure(); state.heartbeat = os.time(); return state end
return M
