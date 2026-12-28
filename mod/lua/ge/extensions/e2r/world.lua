-- EarthNG planet level; active only in e2r_world. Native mode discovers mounted
-- country source packs, generates 500m tiles in Lua and streams them over several
-- frames. See docs/NATIVE_MODS.md. Native is the only supported release runtime.
local M = {}
local loadNewMaterials
local AP = nil   -- autopilot state (route test); read by writePose for the route ahead
local im = ui_imgui
local imguiUtils = require('ui/imguiUtils')
local ffi = require('ffi')
local logTag = 'e2r_world'
local LANG = 'uk'   -- build_mod.py --lang en rewrites this line (the English packages: UK, California, New York)
local NATIVE = true   -- fixed for releases; protocol stubs remain for isolated widget tests
local native = NATIVE and require('ge/extensions/e2r/native') or nil
-- On M, not a chunk local: this file is already at LuaJIT's 200-local limit.
M.live = (function()
  local ok, mod = pcall(require, 'ge/extensions/e2r/live')
  if ok and type(mod) == 'table' and type(mod.request) == 'function' then return mod end
end)()
local planetMap = NATIVE and require('ge/extensions/e2r/planetMap') or nil
local quality = require('ge/extensions/e2r/quality')
local detail = require('ge/extensions/e2r/detail')
local collision = require('ge/extensions/e2r/collision')
local parking = require('ge/extensions/e2r/parking')
M.fifo = require('ge/extensions/e2r/fifo') -- keep below LuaJIT's 200 chunk locals
M.brandStyles = NATIVE and require('ge/extensions/e2r/generator').BRANDS or {}
M.pins = NATIVE and require('ge/extensions/e2r/pins') or nil   -- points of interest on the map (pins.lua)
M.pinBox = {}
-- the route to a point picked on the map (docs/NAVIGATION.md); on M for the same reason
M.navigator = NATIVE and require('ge/extensions/e2r/navigator') or nil
-- where the car will be in the next seconds (predict.lua): sent to native.lua with the pose
M.predict = NATIVE and require('ge/extensions/e2r/predict') or nil
M.location = NATIVE and require('ge/extensions/e2r/location') or nil
-- the card of the point of interest by the car and the journal of found places (poicard.lua)
M.poicard = NATIVE and select(2, pcall(require, 'ge/extensions/e2r/poicard')) or nil
if type(M.poicard) ~= 'table' then M.poicard = nil end
-- what a driver does at a fuel station or a car repair (services.lua)
M.services = NATIVE and select(2, pcall(require, 'ge/extensions/e2r/services')) or nil
if type(M.services) ~= 'table' then M.services = nil end
M.compass = NATIVE and require('ge/extensions/e2r/compass') or nil
-- the world map on M: points of interest, filters, OSM facts on hover (worldmap.lua)
M.worldmap = NATIVE and select(2, pcall(require, 'ge/extensions/e2r/worldmap')) or nil
if type(M.worldmap) ~= 'table' then M.worldmap = nil end
-- jobs at the wheel on the packs' points (missions.lua): offers, the GPS's one owner while one runs
M.missions = NATIVE and select(2, pcall(require, 'ge/extensions/e2r/missions')) or nil
if type(M.missions) ~= 'table' then M.missions = nil end
-- how a map view moves (a real zoom, a thrown map, flights) and the roads on it at every zoom
M.mapmotion = require('ge/extensions/e2r/mapmotion')
M.maproads = NATIVE and select(2, pcall(require, 'ge/extensions/e2r/maproads')) or nil
if type(M.maproads) ~= 'table' then M.maproads = nil end
-- the game's own minimap on our level: a wider scale and the points of interest (minimap.lua)
M.maptheme = require('ge/extensions/e2r/maptheme')   -- the maps' colours (maptheme.lua)
M.navpanel = NATIVE and select(2, pcall(require, 'ge/extensions/e2r/navpanel')) or nil   -- the corner panel
if type(M.navpanel) ~= 'table' or not M.navpanel.draw then M.navpanel = nil end
M.minimap = NATIVE and select(2, pcall(require, 'ge/extensions/e2r/minimap')) or nil
if type(M.minimap) ~= 'table' or not M.minimap.install then M.minimap = nil end
M.signals = NATIVE and require('ge/extensions/e2r/signals') or nil
if M.signals and not M.signals.step then M.signals = nil end
if M.navigator then M.navigator.source = native end
M.gc = require('ge/extensions/e2r/gc')   -- the collector's step while in the level (gc.lua)
-- the settings registry shared by the widget and the game's UI app (options.lua, docs/INGAME_UI.md);
-- nil where a test stubs require
M.options = (function()
  local o = require('ge/extensions/e2r/options')
  if type(o) == 'table' and rawget(o, 'REGISTRY') == true then return o end
end)()
M.flowSim = require('ge/extensions/e2r/flow')   -- cars without physics, hundreds of them (flow.lua)
M.handoffSim = require('ge/extensions/e2r/handoff')   -- real cars in their place round the player
M.walkSim = require('ge/extensions/e2r/walkers')   -- pedestrians on the sidewalks, no physics (walkers.lua)
-- copies of a shape in one DynamicShapeBatch (shapebatch.lua) for the flow and the walkers;
-- M.useBatches = false (a probe, before the layer starts) keeps a TSStatic each, as older games do
M.shapeBatch = require('ge/extensions/e2r/shapebatch')
M.shapeBatch.PRIME_FRAMES = 45   -- a kind's batch comes 45 frames after its shape's first load (shapebatch.lua)
M.useBatches = true
M.pedHit = require('ge/extensions/e2r/pedhit')   -- a physical body in a walker's place before a hit
M.knock = require('ge/extensions/e2r/knock')   -- street furniture a vehicle knocks down (knock.lua)
M.breakaway = require('ge/extensions/e2r/breakaway')   -- the shapes of what breaks off a road (guard rails)
M.roadside = require('ge/extensions/e2r/roadside')   -- the roadside's ready-made pieces (0.41's kit)
M.groundkit = require('ge/extensions/e2r/groundkit') -- the land's: stones, boulders, rock sheets
M.driven = require('ge/extensions/e2r/driven')   -- the roads the player has driven (driven.lua)
M.winguard = require('ge/extensions/e2r/winguard')   -- widget windows stay on the game screen (winguard.lua)
M.waterfx = require('ge/extensions/e2r/waterfx')     -- the water's look by the weather (waterfx.lua)
M.palette = require('ge/extensions/e2r/palette')     -- the land's colours by place (palette.lua)
do   -- the measured colour of a place's bare land (groundcolour.lua), where a layer is mounted
  local ok, gc = pcall(require, 'ge/extensions/e2r/groundcolour')
  M.groundcolour = ok and type(gc) == 'table' and gc or nil
end
M.far = NATIVE and require('ge/extensions/e2r/far') or nil   -- the land to the horizon (far.lua)
-- The tile workers (workers.lua): near tiles are built in the Lua VMs of bodiless vehicles, off
-- this thread, and come back as compiled shapes (Knowledge/docs/FAST_TILES.md). M.poolSize: how
-- many (0: none, every tile is built here as before); a probe or test_world --pool sets it
-- before the landing.
M.workers = NATIVE and require('ge/extensions/e2r/workers') or nil
M.poolSize = 8
-- the gate: scene changes while driving only after calm frames, one a frame, in bursts (pace.lua)
M.pace = require('ge/extensions/e2r/pace')
local detailStream
-- the UI language: the package's LANG until the player switches it (settings/earthng.json)
local LANG_FILE = 'settings/earthng.json'
local lang = LANG
local function L(uk, en) return lang == 'en' and en or uk end
local function loadLang()
  local ok, cfg = pcall(jsonReadFile, LANG_FILE)
  if ok and type(cfg) == 'table' and (cfg.lang == 'uk' or cfg.lang == 'en') then lang = cfg.lang end
end
local function setLang(l)
  lang = l
  local ok, cfg = pcall(jsonReadFile, LANG_FILE)
  cfg = ok and type(cfg) == 'table' and cfg or {}
  cfg.lang = l
  pcall(jsonWriteFile, LANG_FILE, cfg, true)
end

local W, H = 720, 440          -- map picture size, px
local BUDGET_MS = 4            -- spawn work per frame
local CAM_HIGH, CAM_LOW = 350, 28
local LOAD_R, UNLOAD_R = 800, 1250   -- tile centre distance from the car, m
local COLLISION_EVERY = 2.0          -- s between batched reloadCollision calls
local LAMP_SHAPE = '/art/shapes/objects/lamp1.dae'   -- fast_style.LAMP
local PRESETS = {
  {'Оболонь', 50.5070, 30.4990, 'ukraine', 'Obolon'}, {'Поділ', 50.4655, 30.5170, 'ukraine', 'Podil'},
  {'Хрещатик', 50.4475, 30.5225, 'ukraine', 'Khreshchatyk'}, {'Печерськ', 50.4280, 30.5410, 'ukraine', 'Pechersk'},
  {'Голосіїв', 50.3920, 30.5080, 'ukraine', 'Holosiiv'}, {'Біличі', 50.4775, 30.3600, 'ukraine', 'Bilychi'},
  -- (the 5th field: the English name; the rest of the presets are English already)
  -- Kyiv oblast towns (data/osm_tiles/ukraine-260918)
  {'Ірпінь', 50.5210, 30.2500, 'ukraine', 'Irpin'}, {'Бровари', 50.5110, 30.7900, 'ukraine', 'Brovary'},
  {'Бориспіль', 50.3520, 30.9550, 'ukraine', 'Boryspil'}, {'Фастів', 50.0780, 29.9180, 'ukraine', 'Fastiv'},
  {'Біла Церква', 49.7960, 30.1150, 'ukraine', 'Bila Tserkva'},
  -- oblast centres (data/osm_tiles/ukraine-260918)
  {'Львів', 49.8400, 24.0280, 'ukraine', 'Lviv'}, {'Одеса', 46.4800, 30.7300, 'ukraine', 'Odesa'},
  {'Харків', 49.9900, 36.2300, 'ukraine', 'Kharkiv'}, {'Дніпро', 48.4650, 35.0460, 'ukraine', 'Dnipro'},
  {'Запоріжжя', 47.8390, 35.1400, 'ukraine', 'Zaporizhzhia'}, {'Вінниця', 49.2330, 28.4680, 'ukraine', 'Vinnytsia'},
  {'Житомир', 50.2550, 28.6590, 'ukraine', 'Zhytomyr'}, {'Чернігів', 51.4980, 31.2890, 'ukraine', 'Chernihiv'},
  {'Полтава', 49.5880, 34.5510, 'ukraine', 'Poltava'}, {'Черкаси', 49.4440, 32.0600, 'ukraine', 'Cherkasy'},
  {'Ужгород', 48.6210, 22.2880, 'ukraine', 'Uzhhorod'}, {'Чернівці', 48.2920, 25.9400, 'ukraine', 'Chernivtsi'},
  {'Івано-Франківськ', 48.9230, 24.7110, 'ukraine', 'Ivano-Frankivsk'}, {'Луцьк', 50.7470, 25.3250, 'ukraine', 'Lutsk'},
  -- California (data/osm_tiles/california-261013; an English package)
  {'Los Angeles', 34.0505, -118.2475, 'california'}, {'Hollywood', 34.1015, -118.3265, 'california'},
  {'Santa Monica', 34.0160, -118.4925, 'california'}, {'San Francisco', 37.7880, -122.4075, 'california'},
  {'San Diego', 32.7150, -117.1610, 'california'}, {'Sacramento', 38.5780, -121.4920, 'california'},
  {'San Jose', 37.3360, -121.8900, 'california'}, {'Fresno', 36.7390, -119.7860, 'california'},
  {'Palm Springs', 33.8250, -116.5420, 'california'}, {'Big Sur', 36.2700, -121.8070, 'california'},
  {'Lake Tahoe', 38.9350, -119.9800, 'california'}, {'Death Valley', 36.4600, -116.8700, 'california'},
  -- United Kingdom: the whole country (united-kingdom-*) or a regional package (uk-<region>-*, its
  -- status.area); the 4th field is the region, one row each
  {'London', 51.5080, -0.1281, 'uk-london-south-east'}, {'Brighton', 50.8225, -0.1372, 'uk-london-south-east'},
  {'Oxford', 51.7520, -1.2577, 'uk-london-south-east'}, {'Cambridge', 52.2053, 0.1218, 'uk-london-south-east'},
  {'Canterbury', 51.2802, 1.0789, 'uk-london-south-east'}, {'Dover', 51.1279, 1.3134, 'uk-london-south-east'},
  {'Windsor', 51.4839, -0.6044, 'uk-london-south-east'}, {'Portsmouth', 50.7989, -1.0912, 'uk-london-south-east'},
  {'Bristol', 51.4545, -2.5879, 'uk-south-west'}, {'Bath', 51.3811, -2.3590, 'uk-south-west'},
  {'Exeter', 50.7184, -3.5339, 'uk-south-west'}, {'Plymouth', 50.3714, -4.1422, 'uk-south-west'},
  {'St Ives', 50.2110, -5.4800, 'uk-south-west'}, {'Cheddar Gorge', 51.2830, -2.7600, 'uk-south-west'},
  {'Stonehenge', 51.1789, -1.8262, 'uk-south-west'}, {'Birmingham', 52.4796, -1.9026, 'uk-central-england'},
  {'Manchester', 53.4794, -2.2453, 'uk-central-england'}, {'Liverpool', 53.4058, -2.9800, 'uk-central-england'},
  {'Nottingham', 52.9536, -1.1505, 'uk-central-england'}, {'Sheffield', 53.3811, -1.4701, 'uk-central-england'},
  {'Peak District', 53.3440, -1.7770, 'uk-central-england'}, {'Chester', 53.1905, -2.8900, 'uk-central-england'},
  {'Leicester', 52.6369, -1.1398, 'uk-central-england'}, {'Leeds', 53.7965, -1.5478, 'uk-north-england'},
  {'Newcastle', 54.9738, -1.6132, 'uk-north-england'}, {'York', 53.9590, -1.0815, 'uk-north-england'},
  {'Durham', 54.7761, -1.5733, 'uk-north-england'}, {'Lake District', 54.6013, -3.1347, 'uk-north-england'},
  {'Whitby', 54.4858, -0.6206, 'uk-north-england'}, {'Cardiff', 51.4816, -3.1791, 'uk-wales'},
  {'Swansea', 51.6214, -3.9436, 'uk-wales'}, {'Snowdonia', 53.1190, -4.1290, 'uk-wales'},
  {'Aberystwyth', 52.4153, -4.0829, 'uk-wales'}, {'Conwy', 53.2800, -3.8300, 'uk-wales'},
  {'Brecon Beacons', 51.9460, -3.3920, 'uk-wales'}, {'Belfast', 54.5973, -5.9301, 'uk-northern-ireland'},
  {'Derry', 54.9966, -7.3086, 'uk-northern-ireland'}, {"Giant's Causeway", 55.2408, -6.5116, 'uk-northern-ireland'},
  {'Enniskillen', 54.3438, -7.6315, 'uk-northern-ireland'},
  {'Newcastle (NI)', 54.2180, -5.8880, 'uk-northern-ireland'}, {'Glasgow', 55.8609, -4.2514, 'uk-south-scotland'},
  {'Edinburgh', 55.9520, -3.1960, 'uk-south-scotland'}, {'Stirling', 56.1165, -3.9369, 'uk-south-scotland'},
  {'Ayr', 55.4586, -4.6292, 'uk-south-scotland'}, {'Dumfries', 55.0700, -3.6050, 'uk-south-scotland'},
  {'Loch Lomond', 56.1010, -4.6380, 'uk-south-scotland'}, {'Aberdeen', 57.1497, -2.0943, 'uk-scotland-east'},
  {'Dundee', 56.4620, -2.9707, 'uk-scotland-east'}, {'Inverness', 57.4778, -4.2247, 'uk-scotland-east'},
  {'Perth', 56.3950, -3.4310, 'uk-scotland-east'}, {'Cairngorms', 57.1950, -3.8250, 'uk-scotland-east'},
  {"John o' Groats", 58.6373, -3.0689, 'uk-scotland-east'}, {'Glencoe', 56.6826, -5.1023, 'uk-scotland-west'},
  {'Fort William', 56.8198, -5.1052, 'uk-scotland-west'}, {'Oban', 56.4150, -5.4720, 'uk-scotland-west'},
  {'Isle of Skye', 57.4125, -6.1946, 'uk-scotland-west'}, {'Ullapool', 57.8960, -5.1590, 'uk-scotland-west'},
  {'Stornoway', 58.2090, -6.3880, 'uk-scotland-west'},
  -- New York State (data/osm_tiles/new-york-*; an English package): the city, then the state
  {'Times Square', 40.7580, -73.9855, 'new-york'}, {'Wall Street', 40.7069, -74.0113, 'new-york'},
  {'Central Park', 40.7680, -73.9819, 'new-york'}, {'Brooklyn', 40.6928, -73.9903, 'new-york'},
  {'Queens', 40.7447, -73.9485, 'new-york'}, {'The Bronx', 40.8270, -73.9260, 'new-york'},
  {'Staten Island', 40.6437, -74.0736, 'new-york'}, {'Montauk', 41.0359, -71.9545, 'new-york'},
  {'Albany', 42.6526, -73.7562, 'new-york'}, {'Buffalo', 42.8864, -78.8784, 'new-york'},
  {'Niagara Falls', 43.0896, -79.0636, 'new-york'}, {'Rochester', 43.1566, -77.6088, 'new-york'},
  {'Syracuse', 43.0481, -76.1474, 'new-york'}, {'Lake Placid', 44.2795, -73.9799, 'new-york'},
  -- Zanzibar (data/osm_tiles/zanzibar-*; an English package): Unguja, then Pemba
  {'Stone Town', -6.1630, 39.1910, 'zanzibar'}, {'Nungwi', -5.7266, 39.2970, 'zanzibar'},
  {'Kendwa', -5.7530, 39.2930, 'zanzibar'}, {'Paje', -6.2650, 39.5350, 'zanzibar'},
  {'Jambiani', -6.3150, 39.5450, 'zanzibar'}, {'Jozani Forest', -6.2610, 39.4130, 'zanzibar'},
  {'Chake Chake', -5.2460, 39.7690, 'zanzibar'}, {'Wete', -5.0570, 39.7280, 'zanzibar'},
  {'Mkoani', -5.3700, 39.6440, 'zanzibar'},
  -- Romania (data/osm_tiles/romania-*; an English package)
  {'Bucharest', 44.4355, 26.1025, 'romania'}, {'Cluj-Napoca', 46.7695, 23.5899, 'romania'},
  {'Timisoara', 45.7537, 21.2257, 'romania'}, {'Iasi', 47.1620, 27.5890, 'romania'},
  {'Brasov', 45.6427, 25.5887, 'romania'}, {'Constanta', 44.1733, 28.6383, 'romania'},
  {'Sibiu', 45.7975, 24.1522, 'romania'}, {'Sighisoara', 46.2190, 24.7920, 'romania'},
  {'Oradea', 47.0570, 21.9290, 'romania'}, {'Craiova', 44.3190, 23.7967, 'romania'},
  {'Transfagarasan', 45.6030, 24.6170, 'romania'}, {'Bran Castle', 45.5150, 25.3672, 'romania'},
  {'Tulcea', 45.1790, 28.8050, 'romania'},
}
local S = {
  widgetHidden = false, pickerOpen = false,
  state = 'off', center = {lat = 50.4501, lon = 30.5234}, zoom = 11, marker = nil,
  seq = 0, viewDirty = true, lastViewAt = -1, tex = nil, texView = nil, status = nil,
  statusReadAt = -1, landSeq = nil, landAt = nil, now = 0, frames = {},
  tiles = {}, far = {}, horizon = {}, queue = {}, nav = {}, navPending = {}, poseAt = -1, collisionDirty = false, collisionAt = -1, knownMats = {},
}
local coordBuf = im.ArrayChar(64)
local test, result = nil, {status = 'waiting', shots = {}}
local frameTimer = hptimer()
-- Streaming limits; see the comments where each is used.
-- sceneLag: s, a scene item queues as the road of a tile reached this much later (its grass 3x)
local LIMIT = {pairsDriving = 3, pairsCatch = 6, pairsLanding = 24, plantBatch = 128, sceneLag = 3,
  forestStep = 0.12, forestKind = 1.5, forestMax = 2500, propMax = 600,
  -- A wood's fill (generator.lua VEG.layers.fill; M.fillStep): the trees a tile's cap left out
  -- wait in cells of fillCell m and are planted within fillRadius m of the place a car that has
  -- been under fillSlow m/s (50 km/h, as turf.lua STILL.slow; a walking pace before 21.11) for
  -- fillAfter s will be in fillLead s, the farthest from the car first, fillRate of them a pass
  -- every fillEvery s.
  -- (1.12, the user: the trees are drawn again all the time. A moving car's fill is planted from
  -- fillNear m out, where the trunks already standing hide it, to fillRadius; a standing car's
  -- (under fillStand m/s) right up to it.)
  fillCell = 32, fillRadius = 160, fillSlow = 13.9, fillAfter = 1.2, fillLead = 3, fillRate = 120, fillEvery = .2,
  fillNear = 75, fillStand = .7,
  -- Trees of one shape split into forestVariants^2 kinds by cells of forestCell m (0: off), and a
  -- commit takes kinds until forestLive crowns stand in them (see forestCommit)
  forestCell = 1000, forestVariants = 3, forestLive = 6000,
  -- m east and north of the origin: each kind's keeper crown (M.commitKind; nil: none)
  forestKeep = 2.5e6,
  -- crowns of one species met before it is split by cells (M.variantShape)
  forestSplitAt = 3000,
  -- kinds joining the first one: at most this many more, while the commit has taken under
  -- forestJoinCalls engine calls and forestJoinMs (79 kinds and 2500 calls in one commit were
  -- 51 ms of Lua at a landing, far-view-06)
  forestJoinKinds = 3, forestJoinCalls = 400, forestJoinMs = 4,
  collisionWant = 200, collisionLead = 4, collisionSceneLead = 2.5, collisionMargin = 200, vehicleCollision = {100, 300}, otherCars = {80, 160},
  collisionScene = {fast = 15, ahead = 1.5, want = 1, side = 100, margin = 100,
    -- (p20, 16 m/s in Kyiv: 120/200/120 and the lane out to want + collisionMargin kept 3-6 tiles,
    -- 100-180k road triangles a rebuild: 26-36 ms and ~20 ms of physics the next frame)
    roadSide = 90, roadKeep = 150, roadLane = 80, roadStep = 100, laneMargin = 100},
  roadAhead = 18, roadUrgent = 8, roadFloorMs = 2.5,
  -- the spawn budget of a frame the gate opens (it opens every QUIET + 1 frames at most): the
  -- trickle of BUDGET_MS a frame in one go, the engine's cost of it landing in a single frame
  burstMs = 10,
  -- Until the car stands on the road (the landing: the player waits and the camera hangs still)
  -- the generator and the spawn queue take most of the frame instead of BUDGET_MS: at 4 ms a
  -- frame the nine tiles of a landing in central Kyiv took 82 s, most of them idle. 60 ms: the
  -- tiles were ready in 18.6 s at 40 ms a frame and in 17.4 s at 90 (the picker at 6 frames a second)
  loadNativeMs = 60, loadQueueMs = 14, loadQueueLastMs = 30,
  -- while driving at speed the generator's 4 ms left the road behind the car; the native cap is 8
  driveNativeMs = 8,
  -- stopped, the far ring was capped at 2 ms and a minute of waiting barely moved it
  parkNativeMs = 12,
  -- The predicted path (predict.lua, native.lua PATH): m past native.lua's own look
  -- (stream.look) the path is read, its length before native has said, s of driving it runs
  -- straight on past the last road known, the weight of the roads off a planned route, and the
  -- s a near tile stays after native.lua stops wanting it (a turn back, a tile at the bubble's
  -- rim): nearHoldS at speed, nearHoldSlowS under 15 m/s
  pathPad = 200, pathM = 1000, pathStraightS = 12, pathOffRoute = 1.5, nearHoldS = 4, nearHoldSlowS = 20,
  -- near tiles unloaded a frame at most (updateTiles): the rest go in the next frames
  unloadsAFrame = 1,
  -- Far tiles behind the car (updateTiles LIMIT.farBack). They went from 15 m/s on, as the near
  -- tiles: a town drive at 5-16 m/s crossed it 30 times in 600 s, each time up the half ring behind
  -- went (~23 tiles) and each time down native.lua's disk asked for it again, 344 of the 441 far
  -- tiles built a drive (out/perf p40-user-a), ~1000 shape frames and the horizon blocks under them.
  -- Kept at any speed (p43) the 4 km ring of quality 100 held twice the live files (432 -> 857,
  -- RenderShadows of a new file 9.9 -> 12.4 ms, p43-long-a). Now whatever the speed: farKeepM all
  -- round, past it only ahead of the way the car last went (from farDirFrom m/s), and a tile behind
  -- goes after farBehindS s there (a roundabout, a turn and back)
  farKeepM = 2000, farBehindS = 8, farDirFrom = 3,
  -- m/s from which a near tile behind the car past keepBack goes (updateTiles behind; native.lua
  -- AHEAD.behindFrom, the same; native keeps such a tile unwanted until the car is back near it or
  -- it lies ahead: from 15 without that, 75 of a town drive's 139 near tiles were built twice, p43;
  -- from 30, the kept tiles cost every new file's frame ~2 ms, p45)
  nearBehindFrom = 15,
  -- s between two sorts of the spawn queue when no new job has come (updateTiles)
  queueSortS = 0.25,
  -- s a far tile's cards stay after the near tile's scene is in (the Forest plants its crowns
  -- a kind every forestKind s)
  cardsKeep = 3.5,
  -- Screenshot mode (M.setMode), a camera under shotSlow m/s: the generator's and the spawn
  -- queue's ms a frame (the frame's length does not matter to a still), and the s the count of
  -- far tiles in the camera's sector must stand unchanged before the far view is planned again
  -- round them (far.lua M.refresh)
  shotNativeMs = 40, shotQueueMs = 30, shotSlow = 15, shotSettle = 3, shotGrown = 60,
  -- and there the far ring's share of the spawn queue: `shotShare` of its pieces go first in
  -- every other burst (one in every fifth while driving: LIMIT.shareRing), and a far tile is
  -- taken from the generator while under `shotQueue` pieces wait. With the driving shares the
  -- near tiles of a town held the queue for the three minutes a view was given, the generator
  -- built far tiles nobody took, and its cache threw them out again (shot-01).
  shotShare = 12, shotQueue = 1500}
-- Read-only view for the development probe (earthng/probe.py); nothing in the mod calls it.
function M.dbg() return {S = S, result = result, native = native, detail = detailStream, test = test} end

-- the 4th field of a preset: the tile package area it belongs to (status.area, the tile folder's
-- name without the date); a UK region also belongs to the whole united-kingdom package
local function presetArea(tag)
  return tag:match('^uk%-') and 'united-kingdom' or tag
end
local KNOWN_AREAS = {}
for _, p in ipairs(PRESETS) do KNOWN_AREAS[p[4]] = true; KNOWN_AREAS[presetArea(p[4])] = true end

-- only the presets of the companion's OSM package: by its area when the buttons know it (the
-- Ukraine box holds Bucharest, the Wales box Bristol), else inside status.packageBox, so a
-- California package does not offer Kyiv
local function presetInPackage(p)
  if NATIVE then return native.at(p[2], p[3]) ~= nil end
  local area = S.status and S.status.area
  if p[4] and area and KNOWN_AREAS[area] then return p[4] == area or presetArea(p[4]) == area end
  local box = S.status and S.status.packageBox
  if NATIVE and not box and not S.centredOnPackage then
    S.center, S.zoom, S.centredOnPackage = {lat = 20, lon = 0}, 2, true
  end
  return not box or (p[3] >= box[1] and p[2] >= box[2] and p[3] <= box[3] and p[2] <= box[4])
end

-- --- helpers -------------------------------------------------------------------------------------
local function merc(lat, lon, z)
  local n = 256 * 2 ^ z
  local s = math.sin(math.rad(math.max(-85.05, math.min(85.05, lat))))
  return (lon + 180) / 360 * n, (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
end

local function unmerc(x, y, z)
  local n = 256 * 2 ^ z
  local m = math.pi * (1 - 2 * y / n)
  return math.deg(math.atan(0.5 * (math.exp(m) - math.exp(-m)))), x / n * 360 - 180
end

local function saveResult()
  if test then jsonWriteFile('e2r-world-result.json', result, true) end
end

local function shot(name)
  if not test then return end
  createScreenshot2({filename = 'screenshots/e2r-' .. name, writeJPG = false, superSampling = 1})
  table.insert(result.shots, name)
  -- what the picture was taken under (pack looks vary run to run: exposure, night sky)
  pcall(function()
    local lx, sky = scenetree.findObject('PostEffectLocalExposureObject'), scenetree.findObject('sunsky')
    result.shotState = result.shotState or {}
    result.shotState[name] = {lx and tostring(lx.autoExposure), lx and lx.manualEV,
                              sky and sky:getField('nightCubemap', 0), sky and sky:getField('useNightCubemap', 0),
                              sky and sky:getField('elevation', 0)}
  end)
  -- the streaming state at the picture: a view without its ground says what held the loads
  pcall(function()
    local st = S.status and S.status.stream or {}
    local function n(t) local c = 0; for _ in pairs(t or {}) do c = c + 1 end; return c end
    local near, far = 0, 0
    for _, due in pairs(st.wanted or {}) do if due < 1e6 then near = near + 1 else far = far + 1 end end
    local g = S.graves and S.graves[1]
    local head = g and g:getCount() > 0 and g:getObject(g:getCount() - 1)
    result.shotStream = result.shotStream or {}
    result.shotStream[name] = {graves = S.graves and #S.graves or 0, graveHead = g and g:getCount() or nil,
      graveClass = head and head:getClassName() or nil, queue = #(S.queue or {}), tiles = n(S.tiles),
      far = n(S.far), ready = n(st.ready), stFar = n(st.far), wantNear = near, wantFar = far,
      cached = st.cachedTiles, camDist = S.camDist}
  end)
end

local function request(tbl)
  S.seq = S.seq + 1
  tbl.seq = S.seq
  if NATIVE then
    if tbl.type == 'land' then
      -- Objects saved from the World Editor this session stand in the old landing's frame.
      -- The new landing's tiles bring them back from the saved records where they belong.
      local saved = scenetree and scenetree.findObject and scenetree.findObject('E2R_editor')
      if saved then saved:deleteAllObjects(); saved:delete() end
      -- (the player's switch of the land on the engine's block: before the landing's first tile)
      if LIMIT.groundApply then LIMIT.groundApply() end
      native.land(tbl)
    end
    return S.seq
  end
  jsonWriteFile(string.format('e2r_world/request_%d.json', S.seq), tbl, false)
  return S.seq
end

local function readStatus()
  if S.now - S.statusReadAt < 0.25 then return end
  S.statusReadAt = S.now
  if NATIVE then
    S.status = native.status()
    S.coverage = S.status.coverage
  else
    if not FS:fileExists('/e2r_world/status.json') then return end
    local ok, st = pcall(jsonReadFile, '/e2r_world/status.json')
    if ok and type(st) == 'table' then S.status = st end
  end
  -- the map opens over the package's own land (the default centre is Kyiv)
  local box = S.status and S.status.packageBox
  if box and not S.centredOnPackage and NATIVE then
    -- every installed pack in view; the picker fits the box once it knows its map size
    S.centredOnPackage, S.fitAll = true, true
  elseif box and not S.centredOnPackage then
    S.centredOnPackage = true
    if not presetInPackage({'', S.center.lat, S.center.lon}) then
      S.center, S.viewDirty = {lat = (box[2] + box[4]) / 2, lon = (box[1] + box[3]) / 2}, true
      for _, p in ipairs(PRESETS) do
        if presetInPackage(p) then S.center = {lat = p[2], lon = p[3]}; break end
      end
    end
  end
end

local function serverUp()
  if NATIVE then return true end
  return S.status and S.status.heartbeat and (os.time() - S.status.heartbeat) < 6
end

local function setMarker(lat, lon)
  S.marker = {lat = lat, lon = lon}
  S.viewDirty = true
end

local function goTo(lat, lon, zoom)
  S.center = {lat = lat, lon = lon}
  S.zoom = zoom or S.zoom
  setMarker(lat, lon)
end

-- The landing's phases for the report (result.loadReal): real seconds since the request (S.now
-- stands still in a long frame), frames, and the Lua the generator, the spawn queue and the window
-- took by then; the generator's own account of its layers.
-- An early arrival (beginArrival with native job.early) once the job is ready: the chosen spawn
-- replaces the provisional one; a failed job goes back to the landing window with its error.
function M.landFinal()
  local job = S.status and S.status.job
  if not job or job.seq ~= S.landSeq then return end
  if job.state == 'ready' then
    local manifest = type(job.manifest) == 'table' and job.manifest or jsonReadFile(job.manifest)
    if not manifest then return end
    loadNewMaterials(manifest.materials, manifest.stockMaterials)
    S.landing, S.landEarly, result.timings = manifest, nil, job.timings
    M.loadMark('final')
  elseif job.state == 'error' then
    S.landEarly, S.state = nil, 'generating'
  end
end

function M.loadMark(name)
  local P, st = S.prof or {sum = {}}, S.status and S.status.stream
  result.loadReal = result.loadReal or {}
  result.loadReal[name] = {s = S.landTimer and S.landTimer:stop() / 1000, frames = P.frames,
    nativeMs = P.sum.native, queueMs = P.sum.queue, windowMs = P.sum.window, tilesMs = P.sum.tiles,
    navMs = P.sum.nav, forestMs = P.sum.forest, testMs = P.sum.test,
    collisionMs = P.sum.collision, built = st and st.built,
    spent = st and st.spentMs and deepcopy(st.spentMs), heapKb = collectgarbage('count')}
end

-- Automation: the engine's own split of each frame of the landing (Lua, LuaGC, Render, Ticking,
-- physics...), summed per phase into result.loadEngine. The Lua parts above see half the frame.
function M.loadEngine(state)
  S.engineM = S.engineM or {}
  -- test.gcCycle = {10, 1, 400, -10, 100}: the collector's step changes every 2 s of the landing,
  -- and the frames are summed per step ('generating@10'): what the step is worth there
  if test and test.gcCycle and state == 'generating' then
    state = state .. '@' .. tostring(M.gc.try or '-')
    M.gc.try = test.gcCycle[math.floor(S.now / 2) % #test.gcCycle + 1]
  else
    M.gc.try = nil
  end
  if not pcall(Engine.Debug.getLastPerformanceMetrics, S.engineM) then return end
  result.loadEngine = result.loadEngine or {}
  local sum = result.loadEngine[state] or {frames = 0}
  result.loadEngine[state] = sum
  sum.frames = sum.frames + 1
  sum.stepmulSeen = (sum.stepmulSeen or 0) + (M.gc.seen or 0)
  sum.nativeMs = (sum.nativeMs or 0) + (S.nativeMs or 0)
  sum.heapMaxMB = math.max(sum.heapMaxMB or 0, collectgarbage('count') / 1024)
  for k, v in pairs(S.engineM) do
    if type(v) == 'number' then sum[k] = (sum[k] or 0) + v end
  end
end

-- why: who asked (the log names it). A landing drops every tile, the far ring, the traffic and
-- the parked cars and builds the place anew: from the driver's seat it reads as the whole world
-- reloading (18.11: seven such 'reloads' in three sessions were landings, none from streaming).
local function land(why)
  if not S.marker then return end
  if NATIVE and not native.at(S.marker.lat, S.marker.lon) then return end
  local away = ''
  if S.state == 'driving' and NATIVE and native.localPoint then
    local veh, x, y = getPlayerVehicle(0), native.localPoint(S.marker.lat, S.marker.lon)
    local car = veh and veh:getPosition()
    if car and x then away = string.format(', %.0f m from the car', math.sqrt((x - car.x) ^ 2 + (y - car.y) ^ 2)) end
  end
  if log then log('I', logTag, string.format('landing at %.5f, %.5f asked by %s (state %s%s)', S.marker.lat, S.marker.lon,
    tostring(why or '?'), tostring(S.state), away)) end
  if M.navigator then M.navigator.clear() end   -- the old route is in the old region's frame
  if M.compass and M.compass.clear then M.compass.clear() end
  if M.signals then M.signals.clear() end
  -- a new place takes its own colours at once, not by drifting from the last one's (palette.lua)
  if M.palette and M.palette.reset then M.palette.reset() end
  S.location = nil
  S.landSeq = request({type = 'land', lat = S.marker.lat, lon = S.marker.lon})
  S.landAt = S.now
  LIMIT.poolStart()
  S.landTimer = hptimer()
  result.loadReal = nil
  M.loadMark('request')
  S.pickerOpen = false
  S.state = 'generating'
  result.landRequestedAt = S.now
  saveResult()
end

-- --- pieces (as measured in EarthNG earthng/e2rstream.lua, S2) ---------------------------------
-- Pieces: u32 subCount; per submesh u32 nameLen (padded to 4), name, u32 verts, u32 indices,
-- f32 pos[3v], f32 normal[3v], f32 uv[2v], u32 index[i]. ffi.cast is a no-op in game Lua, so the
-- bytes are copied into a uint32 and a float buffer and indexed by 4-byte word.
local function binMeshes(path, pause)
  local t = hptimer()
  local f = io.open(path, 'rb')
  if not f then return nil end
  local data = f:read('*all')
  f:close()
  local ms = t:stop()
  if ms > (result.readMs or 0) then result.readMs, result.readItem = ms, path end
  local words = #data / 4
  local u = ffi.new('uint32_t[?]', words)
  ffi.copy(u, data, #data)
  local fl = ffi.new('float[?]', words)
  ffi.copy(fl, data, #data)
  pause()
  local meshes, w = {}, 1
  for s = 1, u[0] do
    local len = u[w]
    local mat = data:sub(4 * w + 5, 4 * w + 4 + len):gsub('%z+$', '')
    w = w + 1 + len / 4
    local nv, ni = u[w], u[w + 1]
    w = w + 2
    local pw, nw, tw, iw = w, w + 3 * nv, w + 6 * nv, w + 8 * nv
    local verts, normals, uvs, faces = {}, {}, {}, {}
    for k = 0, nv - 1 do
      verts[k + 1] = {x = fl[pw + 3 * k], y = fl[pw + 3 * k + 1], z = fl[pw + 3 * k + 2]}
      normals[k + 1] = {x = fl[nw + 3 * k], y = fl[nw + 3 * k + 1], z = fl[nw + 3 * k + 2]}
      uvs[k + 1] = {u = fl[tw + 2 * k], v = fl[tw + 2 * k + 1]}
      if k % 256 == 255 then pause() end
    end
    for k = 0, ni - 1 do
      local v = u[iw + k]
      faces[k + 1] = {v = v, n = v, u = v}
      if k % 768 == 767 then pause() end
    end
    w = iw + ni
    meshes[s] = {verts = verts, normals = normals, uvs = uvs, faces = faces, material = mat}
  end
  return meshes
end

-- One Forest for the whole level. BeamNG gives every Forest global bounds, so a
-- Forest per tile is never culled: each one runs its own cell walk and render
-- submission on the main thread every frame, and the GPU waits. That is a full
-- frame at ~20 FPS with the CPU near one core and the GPU near a third busy.
-- Collidable stays off: deleting a Forest whose items sit in static collision
-- hangs the game, and a colliding population makes every later add cost the
-- engine tick. The object is never deleted; the level unload drops it.
local plantData, plantShape, sharedForestId = {}, {}, nil
-- Plants of a scene go through the queue in batches; each one only joins the Forest commit.
-- createNewItem and removeItem show and hide a crown on their own in 0.39. The
-- editor's rebuildForestManagerInstanceData walked every crown of the level:
-- 47-60 ms at 40-50k crowns, up to 2.5 times a second while tiles streamed in.
-- Frames before and after it were pixel-identical (night-probe-01), so the
-- mod no longer calls it.

local function shapeKey(shape)
  local h = 17
  for i = 1, #shape do h = (h * 131 + shape:byte(i)) % 2147483647 end
  return h
end

-- Trees and bushes only. Grass and rocks stay TSStatic without collision (~12 us each,
-- night-probe-12): a Forest item with an alpha tuft is not drawn, and every Forest kind
-- adds ~3 ms to each Forest commit (forestCommit), which five rock kinds would pay.
local function vegetationShape(shape)
  -- (the flora pack's herbs, mushrooms and crops too: cut-outs like a tree's leaves, with levels)
  return type(shape) == 'string' and not shape:find('3d_grass', 1, true) and not shape:find('/rocks/', 1, true)
    and (shape:find('/trees/', 1, true) or shape:find('trees_library', 1, true) or shape:find('scots_pine', 1, true)
      or shape:find('/earthng/flora/', 1, true))
end

-- BeamNG 0.39 registers the datablock as ForestItemData. TSForestItemData does
-- not exist: createObject logged "unknown class" once per tree and every crown
-- fell back to a TSStatic, which is why the canopy popped while the camera sat still.
local function newForestItemData()
  if worldEditorCppApi and worldEditorCppApi.createObject then
    local ok, created = pcall(worldEditorCppApi.createObject, 'ForestItemData')
    if ok and created then return created end
  end
  local ok, created = pcall(createObject, 'ForestItemData')
  if ok and created then return created end
end

local function setPlantField(obj, field, value)
  if pcall(function() obj:setField(field, '', value) end) then return end
  obj:setField(field, 0, value)
end

-- shape .. '#solid': a street prop, the same shape as a collidable kind (a rebuild takes 6000 of
-- them for ~1 ms, out/overnight/props)
local function plantDataFor(shape)
  if S.forestOff then return nil end
  local known = plantData[shape]
  if known ~= nil then return known or nil end
  local name = 'e2rPlant_' .. tostring(shapeKey(shape))
  local d = scenetree.findObject(name)
  if not d then
    local created = newForestItemData()
    if not created then
      if not S.forestOff then log('W', logTag, 'ForestItemData unavailable, vegetation stays TSStatic') end
      S.forestOff = true
      result.forest = 'static'
      return nil
    end
    local file = shape:match('^(.-)#solid$')
    -- shape .. '#knock': a prop knock.lua can knock down; no static collision, since an item that
    -- leaves the Forest keeps its collision until the next reloadCollision (p24_knock_forest)
    local knockFile = shape:match('^(.-)#knock$')
    -- shape .. '#still': a piece that neither collides nor sways (roadside.lua's kit)
    local stillFile = shape:match('^(.-)#still$')
    setPlantField(created, 'shapeFile', file or knockFile or stillFile or shape)
    setPlantField(created, 'collidable', file and '1' or '0')
    -- props do not sway (a small tree that can be knocked down does)
    file = file or knockFile or stillFile
    if file and vegetationShape(file) then file = nil end
    setPlantField(created, 'windScale', file and '0' or '0.35')
    setPlantField(created, 'branchAmp', file and '0' or '0.08')
    setPlantField(created, 'detailAmp', file and '0' or '0.15')
    local registered = pcall(function() created:registerObject('') end)
      or pcall(function() created:registerObject(name) end)
    if not registered then
      plantData[shape] = false
      return nil
    end
    pcall(function() created:setName(name) end)
    pcall(function() created:setInternalName(name) end)
    pcall(function()
      local group = scenetree.findObject('dataBlockGroup')
      if group then group:addObject(created) end
    end)
    pcall(function()
      if Sim and Sim.getDataBlockSet then Sim.getDataBlockSet():addObject(created) end
    end)
    d = created
  end
  plantData[shape] = d
  plantShape[d:getName()] = shape
  return d
end

local function forestFor(tile)
  if S.forestOff then return nil end
  local f = sharedForestId and scenetree.findObjectById(sharedForestId)
  if not f then
    sharedForestId = nil
    f = scenetree.findObject('e2rForest')
    if f then sharedForestId = f:getID() end
  end
  if not f then
    local ok, created = pcall(createObject, 'Forest')
    if not ok or not created then
      if not S.forestOff then log('W', logTag, 'Forest unavailable, vegetation stays TSStatic') end
      S.forestOff = true
      result.forest = 'off'
      return nil
    end
    created.canSave = false
    -- Reflections redraw the forest. A high scalar drops that pass to billboards.
    pcall(function() created.lodReflectScalar = 8 end)
    if not pcall(function() created:registerObject('e2rForest') end) then
      S.forestOff = true
      result.forest = 'off'
      return nil
    end
    if scenetree.MissionGroup then scenetree.MissionGroup:addObject(created) end
    f = created
    sharedForestId = f:getID()
  end
  if tile then tile.forestId = sharedForestId end
  -- 'on' means a crown was accepted. The container alone used to report 'on'
  -- while every item fell back to a TSStatic.
  if result.forest ~= 'on' and result.forest ~= 'static' then result.forest = 'object' end
  return f
end

local function yawOf(rot)
  return 2 * math.atan2(rot and rot[3] or 0, rot and rot[4] or 1)
end

-- Each change to the Forest costs the engine work a few frames later (its Ticking):
-- ~3 ms for every crown kind (ForestItemData) the change touched, whatever the number
-- of crowns or Forests (night-probe-06, -08). Crowns used to go in as tiles streamed and
-- out as they unloaded, so the Forest changed in nearly every frame and Ticking sat at
-- 20-25 ms; one commit a second of all 18 kinds was a 55 ms frame. Now adds and removals
-- wait in a queue per kind, and a commit takes one kind: at most one every
-- LIMIT.forestStep s, each kind at most once per LIMIT.forestKind s.

local function forestQueue(name)
  S.forestQ = S.forestQ or {}
  local q = S.forestQ[name]
  if not q then q = {adds = M.fifo.new(), removes = M.fifo.new(), removing = {}, since = nil, at = -10}; S.forestQ[name] = q end
  if not q.since then q.since = S.now or 0 end
  return q
end

-- The engine's deferred work for a Forest change (its Ticking, a few frames later) grows with
-- every crown of each kind the change touched, ~0.5 us a crown (switzerlandNG measured it,
-- BeamNG.Earth splits populations by path): a commit to a birch kind holding 20k crowns of the
-- whole loaded area costs ~10 ms. A tree goes in a kind of its cell instead, cells of forestCell
-- m in forestVariants^2 residues, each spelt with as many './' before the file name, so the
-- tiles streaming in at the edge touch a few small kinds. The same file loads once a spelling.
function M.variantShape(shape, x, y)
  local cell, k = LIMIT.forestCell, LIMIT.forestVariants
  if not cell or cell <= 0 or not k or k <= 1 then return shape end
  -- The flora pack's shapes are one kind each: a spelling is a load, and a pack model is tens
  -- of thousands of triangles of Collada text, 0.4-0.7 s a spelling the first time it is met
  -- (a drive through a wood was a hitch a commit, out/flora/game-01). Its species are many, so
  -- a kind holds a fraction of the crowns a stock tree's does.
  if shape:find('/earthng/flora/', 1, true) then return shape end
  -- A spelling's first crowns cost the engine 60-90 ms of Ticking (its load; out/perf p5-d1: four
  -- spellings of the dead and chopped firs in a row, 65-72 ms each), so a species is split only
  -- once it is common: forestSplitAt of its crowns met this session (S.forestSeen, spawnForestItem).
  -- Before that it is one kind, as small as a split one.
  if (S.forestSeen and S.forestSeen[shape] or 0) < (LIMIT.forestSplitAt or 0) then return shape end
  local v = math.floor(x / cell) % k + k * (math.floor(y / cell) % k)
  if v == 0 then return shape end
  local dir, file = shape:match('^(.*/)([^/]+)$')
  if not dir then return shape end
  return dir .. string.rep('./', v) .. file
end

local function spawnForestItem(it, tile)
  if S.forestOff or not tile or not MatrixF then return false end
  -- a section of breakaway.lua whose shape file was not written is left out (a failed item
  -- would count against the Forest itself, S.forestFails)
  local kitDir = M.breakaway and M.breakaway.DIR
  if kitDir and it.shape:sub(1, #kitDir) == kitDir and not M.breakaway.ready then return true end
  -- a wood's fill waits for a car that stands near it (M.fillStep)
  if it.fill and not it.filled then return M.fillTake(it, tile) end
  -- a knockable prop (knock.lua's table) has no static collision while knocking is on
  -- (and a small tree or a shrub, a prop or a wood's own: knock.lua specOf; one kind a shape,
  -- no spelling by cells, so knock.lua's hide finds the item by its shape)
  local spec = not it.still and not S.knockOff and (M.knock.specOf and M.knock.specOf(it) or (it.prop and M.knock.kindOf(it.shape)))
  -- (21.12: a plant too low to meet, knock.lua low, is no solid prop: a shrub of a front garden
  -- scaled under 1.2 m stood as hard as a bollard)
  local key = it.prop and it.shape .. (it.still and '#still' or spec and '#knock'
      or (M.knock.low and M.knock.low(it)) and '#still' or '#solid')
    or (spec and it.shape .. '#knock')
    or M.variantShape(it.shape, it.pos[1], it.pos[2])
  if it.prop then
    result.propsQueued = (result.propsQueued or 0) + 1
  else
    S.forestSeen = S.forestSeen or {}
    S.forestSeen[it.shape] = (S.forestSeen[it.shape] or 0) + 1
  end
  local kind = forestFor(tile) and plantDataFor(key)
  if not kind then return false end
  -- the far crowns of this kind that stood here go in the commit this one comes in (M.farSwap)
  if tile.farItems then M.farSwap(tile, key) end
  local adds = forestQueue(key).adds
  M.fifo.push(adds, {it, tile, tile.forestGen or 0})
  return true
end

-- A far tile's crowns under the near tile that replaces it. They used to go the moment the
-- near ground was in, and the near tile's own crowns came with its scene, seconds later (at
-- speed tens of seconds, or never): every tree on the way vanished and stood up again. Now the
-- far crowns stay with the near tile (retireForest's heir) and a kind's go in the Forest commit
-- that brings the near tile's first crown of that kind: a commit takes its removals and its
-- adds in one call, so the tree is replaced in one frame. The kinds the near tile has no crown
-- of go when its scene is whole. key: one kind, nil: all that is left.
function M.farSwap(tile, key)
  local stash = tile.farItems
  if not stash then return end
  for shape, list in pairs(stash) do
    if not key or shape == key then
      local q = forestQueue(shape)
      for _, item in ipairs(list) do
        local id = item:getKey()
        if not q.removing[id] then
          q.removing[id] = true
          M.fifo.push(q.removes, item)
        end
      end
      stash[shape] = nil
    end
  end
  if next(stash) == nil then tile.farItems = nil end
end

-- A tile does not keep its crowns: OASIS held ~160k ForestItem userdata in Lua for the
-- game's collector to walk, and a full collection took 294 ms (night-route-oasis). The
-- crowns a tile planted are found again in the Forest by its rectangle when it goes; a
-- crown of this tile still waiting for a commit is skipped there instead (forestGen).
-- Near and far crowns of one key stand at once only while a near tile holds its far tile's
-- crowns (heir: the near tile that takes them, M.farSwap); the rectangle is the tile's.
local function retireForest(tile, heir)
  if detailStream and tile then detailStream:remove(tile) end
  if not tile then return end
  if tile.grassEarlyOwner then
    tile.grassEarlyOwner.dropped = true
    if detailStream then detailStream:remove(tile.grassEarlyOwner) end
    tile.grassEarlyOwner, tile.grassEarlyVersion = nil, nil
  end
  tile.forestGen = (tile.forestGen or 0) + 1
  -- The far crowns it held go now. They lie in its rectangle and went with its own crowns, but a
  -- near tile that leaves before its scene planted any (no forestId: at speed, or a reload) went
  -- out below with the list dropped, and the far crowns stood on in the Forest with no owner: a
  -- second, coarse tree beside each real one once the street was built again (1.2.0.1 report).
  if tile.farItems then M.farSwap(tile) end
  tile.farItems = nil
  M.fillDrop(tile)
  -- its knockable props leave knock.lua's hash, its debris the scene (they stand again when it is rebuilt)
  if S.knock then M.knock.unregisterTile(S.knock.K, tile, S.knock.api) end
  if not tile.forestId or not tile.i then tile.forestId = nil; return end
  tile.forestId = nil
  local f = forestFor()
  local data = f and f:getData()
  if not data or not Box3F then return end
  local timer = hptimer()
  local t = S.stream and S.stream.tile or 500
  local box = Box3F()
  -- getItemsBox tests model bounds, not anchors: a neighbouring bench/tree can
  -- overlap this box. Query the full tile, then use the generator's half-open
  -- anchor ownership so unloading one tile cannot erase its neighbour's props.
  box.minExtents = vec3(tile.i * t, tile.j * t, -1e5)
  box.maxExtents = vec3((tile.i + 1) * t, (tile.j + 1) * t, 1e5)
  local ok, items = pcall(data.getItemsBox, data, box)
  if not ok or type(items) ~= 'table' then return end
  for _, item in ipairs(items) do
    local okData, itemData = pcall(item.getData, item)
    local shape = okData and itemData and plantShape[itemData:getName()]
    local okPos, pos = pcall(item.getPosition, item)
    if shape and okPos and pos and math.floor(pos.x / t) == tile.i and math.floor(pos.y / t) == tile.j
        and heir and not shape:find('#', 1, true) then
      heir.farItems = heir.farItems or {}
      local list = heir.farItems[shape]
      if not list then list = {}; heir.farItems[shape] = list end
      list[#list + 1] = item
    elseif shape and okPos and pos and math.floor(pos.x / t) == tile.i and math.floor(pos.y / t) == tile.j then
      local q, key = forestQueue(shape), item:getKey()
      -- Near/far retirement can query the same tile before a batch drains.
      -- Passing an already-removed ForestItem back to C++ is unsafe.
      if not q.removing[key] then
        q.removing[key] = true
        M.fifo.push(q.removes, item)
        if (shape == LAMP_SHAPE .. '#solid' or shape == LAMP_SHAPE .. '#knock') and S.lamps then
          S.lamps[string.format('%d_%d', math.floor(pos.x), math.floor(pos.y))] = nil
        end
      end
    end
  end
  result.forestRetireMaxMs = math.max(result.forestRetireMaxMs or 0, timer:stop())
  result.forestRetireMaxScanned = math.max(result.forestRetireMaxScanned or 0, #items)
end

-- One kind's queue into the Forest: removals first, then adds, `limit` engine calls in all
-- (a field: world.lua's chunk is at Lua's 200 locals)
function M.commitKind(name, q, data, limit)
  local removed, added = 0, 0
  local knockKind = name:find('#knock', 1, true) ~= nil
  local retireCount = math.min(M.fifo.size(q.removes), limit)
  for _ = 1, retireCount do
    local item = M.fifo.pop(q.removes)
    q.removing[item:getKey()] = nil
    if data and pcall(data.removeItem, data, item) then removed = removed + 1 end
  end
  local adds = q.adds
  local count = math.min(M.fifo.size(adds), limit - retireCount)
  local kind = data and plantDataFor(name)
  -- createNewItem copies the transform, so one matrix and two vectors serve every crown
  local m, euler, at = MatrixF(true), vec3(0, 0, 0), vec3(0, 0, 0)
  for _ = 1, count do
    local entry = M.fifo.pop(adds)
    local it, tile = entry[1], entry[2]
    if kind and not tile.dropped and not tile.vegetationDropped and (tile.forestGen or 0) == entry[3] then
      euler.z = yawOf(it.rot)
      m:setFromEuler(euler)
      if (it.pitch and it.pitch ~= 0 or it.roll and it.roll ~= 0) and m.setColumn then
        -- a section tipped along its own length (breakaway.lua: a rail on a slope). The engine turns
        -- a yaw the other way round (its x axis to (cos, -sin)), and its Euler pitch is about the
        -- world's axis after the yaw, not the model's own (research/goal/p_matrix.lua): the columns
        -- are set outright: x along the slope, y level, z their cross.
        -- (it.roll, roadside.lua's pieces: then turned about its own x, its y up by the roll)
        local hx, hy, cp, sp = math.cos(euler.z), -math.sin(euler.z), math.cos(it.pitch or 0), math.sin(it.pitch or 0)
        local cr, sr = math.cos(it.roll or 0), math.sin(it.roll or 0)
        at.x, at.y, at.z = hx * cp, hy * cp, sp
        m:setColumn(0, at)
        at.x, at.y, at.z = -hy * cr - sp * hx * sr, hx * cr - sp * hy * sr, cp * sr
        m:setColumn(1, at)
        at.x, at.y, at.z = hy * sr - sp * hx * cr, -hx * sr - sp * hy * cr, cp * cr
        m:setColumn(2, at)
      end
      at.x, at.y, at.z = it.pos[1], it.pos[2], it.pos[3]
      m:setPosition(at)
      local ok, item = pcall(data.createNewItem, data, kind, m, it.scale or 1)
      if ok and item then
        tile.forestId = sharedForestId
        added = added + 1
        -- knock.lua finds it again by its tile, place and kind (no ForestItem kept in Lua)
        if knockKind then M.knockRegister(tile, it.shape, at, m, it.scale, M.knock.specOf and M.knock.specOf(it) or nil) end
        -- a traffic light's pole (breakaway.lua): where it stands and its phase group, for its lenses
        if it.signalGroup then
          tile.signalPoles = tile.signalPoles or {}
          tile.signalPoles[#tile.signalPoles + 1] = {at.x, at.y, it.signalGroup}
        end
        if it.shape == LAMP_SHAPE then
          S.lamps = S.lamps or {}
          S.lamps[string.format('%d_%d', math.floor(at.x), math.floor(at.y))] = {at.x, at.y, at.z}
        end
      else
        S.forestFails = (S.forestFails or 0) + 1
        if S.forestFails >= 3 and not S.forestOff then
          S.forestOff = true
          result.forest = 'off'
          log('W', logTag, 'Forest item create failed, vegetation stays TSStatic')
        end
      end
    end
  end
  -- A kind whose crowns have all gone pays the engine's warm-up again when they come back: 27-45
  -- ms of Ticking (out/perf p_forest3: 20 palms from none again 27.5 ms; p4-d1: dozens of 35-45
  -- ms commits of kinds emptied by the tiles behind the car). One crown of each kind (its keeper)
  -- stands for the session LIMIT.forestKeep m east and north of the frame's origin, where no tile
  -- reaches, and the kind stays warm (a keeper 3 or 6 km off did it: 0.4 ms for the next 20).
  -- Solid props collide: they get none, their kinds seldom empty.
  if added > 0 and not q.keep and kind and LIMIT.forestKeep and not name:find('#solid', 1, true) then
    local n = S.forestKeepers or 0
    at.x, at.y, at.z = LIMIT.forestKeep + (n % 64) * 16, LIMIT.forestKeep + math.floor(n / 64) * 16, 0
    m:setPosition(at)
    local ok, item = pcall(data.createNewItem, data, kind, m, 1)
    if ok and item then q.keep, S.forestKeepers = true, n + 1 end
  end
  -- a kind's first crowns (its load: 60-235 ms of the engine's): while driving when and which, the
  -- count before (out/perf: is warming a region's kinds in the landing worth it)
  if added > 0 and not q.met then
    q.met = true
    S.forestKinds = (S.forestKinds or 0) + 1
    -- (the kinds this profile meets: warmed in the next landings, M.forestWarmStep)
    S.metKinds = S.metKinds or {}
    S.metKinds[name] = true
    if S.state == 'driving' then
      result.coldKinds = result.coldKinds or {}
      if #result.coldKinds < 120 then
        -- (v: the spelling, M.variantShape: a split species' cells)
        result.coldKinds[#result.coldKinds + 1] = string.format('%.1f %s v%d', S.now or 0, name:match('[^/]*$'),
          select(2, name:gsub('%./', '')))
      end
    else
      result.landingKinds = S.forestKinds
    end
  end
  q.live = math.max(0, (q.live or 0) + added - removed)
  q.since = (M.fifo.size(adds) > 0 or M.fifo.size(q.removes) > 0) and S.now or nil
  return added, removed, retireCount + count
end

-- Forest kinds warmed in the landing. A kind's first crowns load its shape: 40-90 ms of Ticking or
-- of the vehicles' wait, whoever pays it (out/perf p_forest3; p12: 48-50 kinds met for the first
-- time in the first 1.2 km of a drive through central Kyiv, 46-75 s, on top of the landing's 40).
-- The kinds this profile has met (LIMIT.forestWarm.file, the most often met first) get their keeper
-- crown (M.commitKind) in the hover, where a long frame is not a stutter: forestWarm.ms of them a
-- frame while the tiles come, and the touch-down waits up to forestWarm.wait s for the rest.
LIMIT.forestWarm = {file = '/e2r_world/forest_kinds.json', max = 240, ms = 30, waitMs = 120, wait = 8, saveEvery = 60}
function M.forestWarmLoad()
  local okHouses, houses = pcall(function() return native.houseShapes() end)
  houses = okHouses and type(houses) == 'table' and houses or {}
  local W = {list = {unpack(houses)}, k = 1, done = 0, counts = {}}
  S.warm = W
  local ok, t = pcall(function()
    return FS:fileExists(LIMIT.forestWarm.file) and jsonReadFile(LIMIT.forestWarm.file) or nil
  end)
  if not ok or type(t) ~= 'table' or type(t.kinds) ~= 'table' then return W end
  W.list = {}
  for name, n in pairs(t.kinds) do
    if type(name) == 'string' and tonumber(n) then W.list[#W.list + 1], W.counts[name] = name, tonumber(n) end
  end
  table.sort(W.list, function(a, b)
    if W.counts[a] ~= W.counts[b] then return W.counts[a] > W.counts[b] end
    return a < b
  end)
  for k = #W.list, LIMIT.forestWarm.max + 1, -1 do W.list[k] = nil end
  -- the place's own houses of the kit first (native.lua houseShapes): a drive meets most of them in
  -- its first minutes, and a house that comes late is a gap in the street
  for k, name in ipairs(houses) do
    if not W.counts[name] then table.insert(W.list, k, name) end
  end
  result.forestWarmList = #W.list
  return W
end
-- warm the list's next kinds for up to ms; true while some are left
function M.forestWarmStep(ms)
  local W = S.warm
  if not W or W.k > #W.list or S.forestOff then return false end
  local f = forestFor()
  local data = f and f:getData()
  if not data or not MatrixF then return false end
  local timer, m, at = hptimer(), MatrixF(true), vec3(0, 0, 0)
  while W.k <= #W.list do
    local name = W.list[W.k]
    W.k = W.k + 1
    local q = S.forestQ and S.forestQ[name]
    -- (the land's toned rocks are this profile's own copies, drawn with a material groundkit.lua
    -- makes only with the pieces on: a profile that once had them warmed 37 shapes without it,
    -- [NO-MATERIAL] e2rk_rock_toned, 15.12)
    local K = M.groundkit
    local toned = K and K.TONE and not K.toneReady and name:find(K.TONE.dir, 1, true)
    if not toned and not (q and (q.keep or q.met)) then
      -- The kind's material files first, as a tile's manifest names them (generator.lua
      -- VEG.stockFor): a shape loaded before its materials draws orange, "No Texture", for the
      -- session. The warm-up came before any manifest, so every flora model, the junipers and the
      -- chopped firs of the list did (the user, 1.12; beamng.log: [NO-MATERIAL] e2rfl_*, juniper_*).
      -- The name without its kind (#solid, #knock) and its spelling (M.variantShape's './').
      if M.stockFor == nil then
        local okG, gen = pcall(require, 'ge/extensions/e2r/generator')
        M.stockFor = okG and type(gen) == 'table' and gen.stockFor or false
      end
      if M.stockFor then
        local base, n = name:gsub('#%a+$', ''), 1
        while n > 0 do base, n = base:gsub('/%./', '/') end
        local okS, files = pcall(M.stockFor, {}, {base})
        if okS then loadNewMaterials(nil, files) end
      end
      local kind = plantDataFor(name)
      if kind then
        local n = S.forestKeepers or 0
        at.x, at.y, at.z = LIMIT.forestKeep + (n % 64) * 16, LIMIT.forestKeep + math.floor(n / 64) * 16, 0
        m:setPosition(at)
        local ok, item = pcall(data.createNewItem, data, kind, m, 1)
        if ok and item then
          q = forestQueue(name)
          q.since, q.keep, q.met, S.forestKeepers = nil, true, true, n + 1
          S.forestKinds, W.done = (S.forestKinds or 0) + 1, W.done + 1
          S.metKinds = S.metKinds or {}
          S.metKinds[name] = true
        end
      end
    end
    if timer:stop() >= ms then break end
  end
  result.forestWarmed, result.forestWarmMs = W.done, (result.forestWarmMs or 0) + timer:stop()
  return W.k <= #W.list
end
-- the kinds met this session into the profile's list: each one counted once a session
function M.forestWarmSave()
  local met = S.metKinds
  if not met then return end
  S.warmSaved = S.warmSaved or {}
  local fresh = false
  for name in pairs(met) do if not S.warmSaved[name] then fresh = true; break end end
  if not fresh then return end
  pcall(function()
    local file = LIMIT.forestWarm.file
    local t = FS:fileExists(file) and jsonReadFile(file) or nil
    if type(t) ~= 'table' or type(t.kinds) ~= 'table' then t = {kinds = {}} end
    for name in pairs(met) do
      if not S.warmSaved[name] then
        t.kinds[name] = (tonumber(t.kinds[name]) or 0) + 1
        S.warmSaved[name] = true
      end
    end
    jsonWriteFile(file:sub(2), t, false)
  end)
end

-- Tile shapes' materials: the first shape of a session to use one loads its textures and makes
-- its shaders in the frame it is spawned, 72-106 ms in place of ~25 (out/perf p15: the land fades,
-- manhole, patch and wear decals of a road decor file at the same tile in both drives; far walls).
-- The landing draws a quad of each material the profile has met (the forest list's file, t.mats,
-- counted once a session like the kinds) and of the land fades and road decals any drive meets,
-- in one shape of the warm-up (a TSStatic, the way the tiles draw them, not a ProceduralMesh).
LIMIT.matWarm = {max = 420, volumes = 5, dir = '/temp/e2r_warm/',
  fixed = {'^e2rf_fade_', '^e2rf_cut_', '^e2rf_ruts', '^e2rf_crack', '^e2rf_edge_', '^e2rf_manhole$', '^e2rf_patch$',
    '^e2rf_wear$', '^e2rf_drain$', '^e2rf_mark$', '^e2rf_mark_yellow$', '^e2rf_street_bits$', '^e2rf_street_covers$',
    -- the far tiles' wall families (tileshapes.lua PALETTE): every far tile's files draw with them
    '^e2rf_fv_'}}
-- a shape of one quad per material to warm (nil when none): the profile's met ones, most met
-- first, and the fixed ones, of the materials loaded (S.knownMats)
function M.matWarmShape()
  local known, list, seen = S.knownMats or {}, {}, {}
  local function take(name)
    if type(name) == 'string' and known[name] and not seen[name] and #list < LIMIT.matWarm.max then
      seen[name] = true
      list[#list + 1] = name
    end
  end
  for name in pairs(known) do
    for _, pattern in ipairs(LIMIT.matWarm.fixed) do
      if name:find(pattern) then take(name); break end
    end
  end
  local ok, t = pcall(function()
    return FS:fileExists(LIMIT.forestWarm.file) and jsonReadFile(LIMIT.forestWarm.file) or nil
  end)
  if ok and type(t) == 'table' and type(t.mats) == 'table' then
    local met = {}
    for name, n in pairs(t.mats) do if tonumber(n) then met[#met + 1] = {name, tonumber(n)} end end
    table.sort(met, function(a, b) if a[2] ~= b[2] then return a[2] > b[2] end return a[1] < b[1] end)
    for _, row in ipairs(met) do take(row[1]) end
    -- (then the other volumes of a met atlas, volumes.lua, and the other takes of a met wall: the
    -- next quarter of the town draws from them, a different one every 500 m)
    for _, row in ipairs(met) do
      local base = type(row[1]) == 'string' and row[1]:gsub('_%d+$', '') or nil
      if base then
        take(base)
        for n = 2, LIMIT.matWarm.volumes do take(base .. '_' .. n) end
      end
    end
  end
  result.matWarmList = #list
  if #list == 0 then return nil end
  local cdae = require('ge/extensions/e2r/cdae')
  local b = cdae.builder()
  local up = {x = 0, y = 0, z = 1}
  local uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}, {u = 1, v = 1}}
  for k, name in ipairs(list) do
    local x, y = (k % 24) * 2, math.floor(k / 24) * 2
    b:add('quiet', {verts = {{x = x, y = y, z = 0}, {x = x + 1.5, y = y, z = 0}, {x = x, y = y + 1.5, z = 0},
      {x = x + 1.5, y = y + 1.5, z = 0}}, normals = {up}, uvs = uvs,
      faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
        {v = 1, n = 0, u = 1}, {v = 2, n = 0, u = 2}, {v = 3, n = 0, u = 3}}, material = name}, 0, 0, 0)
  end
  local parts = b:encodeParts(1)
  b:release()
  if not parts then return nil end
  pcall(function() FS:directoryCreate(LIMIT.matWarm.dir) end)
  S.matSeq = (S.matSeq or 0) + 1
  local path = string.format('%smats_%d_%d.cdae', LIMIT.matWarm.dir, os.time() % 100000, S.matSeq)
  writeFile(path, table.concat(parts))
  return path
end
-- the shape materials met this session into the profile's list (with the kinds' save)
function M.matWarmSave()
  local met = S.metMats
  if not met then return end
  S.matSaved = S.matSaved or {}
  local fresh = false
  for name in pairs(met) do if not S.matSaved[name] then fresh = true; break end end
  if not fresh then return end
  pcall(function()
    local file = LIMIT.forestWarm.file
    local t = FS:fileExists(file) and jsonReadFile(file) or nil
    if type(t) ~= 'table' then t = {} end
    if type(t.kinds) ~= 'table' then t.kinds = {} end
    if type(t.mats) ~= 'table' then t.mats = {} end
    for name in pairs(met) do
      if not S.matSaved[name] then
        t.mats[name] = (tonumber(t.mats[name]) or 0) + 1
        S.matSaved[name] = true
      end
    end
    jsonWriteFile(file:sub(2), t, false)
  end)
end

local function forestCommit()
  local queues = S.forestQ
  if not queues or (S.now or 0) - (S.forestCommitAt or -10) < LIMIT.forestStep then return end
  -- the kinds that waited, longest first, if their last commit was long enough ago
  local ready = {}
  for shape, candidate in pairs(queues) do
    if candidate.since and (S.now or 0) - candidate.at >= LIMIT.forestKind then
      ready[#ready + 1] = shape
    end
  end
  if #ready == 0 then return end
  table.sort(ready, function(a, b)
    local qa, qb = queues[a], queues[b]
    -- (a house before any plant: until its copy is in, its place is a bare yard)
    -- (and the doors, shops and balconies of the blocks: a wall without them is a bare one)
    local ha = (a:find('/art/houses/', 1, true) or a:find('/art/fronts/', 1, true)) ~= nil
    local hb = (b:find('/art/houses/', 1, true) or b:find('/art/fronts/', 1, true)) ~= nil
    if ha ~= hb then return ha end
    if qa.since ~= qb.since then return qa.since < qb.since end
    return a < b
  end)
  S.forestCommitAt = S.now
  local timer = hptimer()
  local f = forestFor()
  local data = f and f:getData()
  -- The oldest kind always goes. More kinds join while the crowns standing in all of them stay
  -- under LIMIT.forestLive (the engine's cost) and the calls under the first kind's limit:
  -- 2500 solid props of one kind made a 19 ms commit (out/overnight/drive-p6). Retiring
  -- several dense tiles obeys the same budget as planting them.
  local first = ready[1]
  local limit = (first:find('#knock', 1, true) or first:find('#solid', 1, true)) and LIMIT.propMax or LIMIT.forestMax
  local live, calls, kinds = 0, 0, 0
  local added, removed = 0, 0
  -- A kind with no crown standing costs the engine 30-100 ms of Ticking for its first ones,
  -- whatever their number (out/perf p_forest2: 20 palms 96 ms, 20 more 0.3), and a commit took up
  -- to four such kinds: 150-180 ms frames (p4-d1). A cold kind joins no commit: it goes alone.
  -- (one with a keeper, M.commitKind, is warm with no crown of its own standing)
  local function coldKind(q) return not q.keep and (q.live or 0) == 0 and M.fifo.size(q.adds) > 0 end
  local cold = coldKind(queues[first])
  for index, name in ipairs(ready) do
    local q = queues[name]
    local standing = (q.live or 0) + M.fifo.size(q.adds)
    if index > 1 and (cold or live + standing > LIMIT.forestLive or kinds > LIMIT.forestJoinKinds
        or calls >= LIMIT.forestJoinCalls or timer:stop() > LIMIT.forestJoinMs
        or (name:find('#', 1, true) ~= nil) ~= (first:find('#', 1, true) ~= nil) or coldKind(q)) then
      break
    end
    q.at = S.now
    local a, r, c = M.commitKind(name, q, data, index > 1 and math.min(limit, LIMIT.forestJoinCalls) - calls or limit)
    added, removed, calls, kinds = added + a, removed + r, calls + c, kinds + 1
    live = live + (q.live or 0)
    if index == 1 then result.forestCommitKind = name end
  end
  result.forestPendingAdds, result.forestPendingRemoves = 0, 0
  for _, pending in pairs(queues) do
    result.forestPendingAdds = result.forestPendingAdds + M.fifo.size(pending.adds)
    result.forestPendingRemoves = result.forestPendingRemoves + M.fifo.size(pending.removes)
  end
  if added > 0 then result.forest = 'on' end
  result.forestItems = math.max(0, (result.forestItems or 0) + added - removed)
  if first:find('#solid', 1, true) then
    result.forestProps = math.max(0, (result.forestProps or 0) + added - removed)
  end
  result.forestCommits = (result.forestCommits or 0) + 1
  LIMIT.did('forest')
  -- (the ledger's long frames name the commit: its engine cost lands a few frames later)
  S.lastForest = {S.now or 0, string.format('%s live=%d +%d -%d kinds=%d', first:match('[^/]*$'), live, added, removed, kinds)}
  result.forestCommitKinds = math.max(result.forestCommitKinds or 0, kinds)
  result.forestCommitLive = math.max(result.forestCommitLive or 0, live)
  local ms = timer:stop()
  result.forestCommitMs = ms
  if ms > (result.forestCommitMaxMs or 0) then
    result.forestCommitMaxMs, result.forestCommitMaxKind = ms, first
    result.forestCommitMaxAdded, result.forestCommitMaxRemoved = added, removed
  end
end

-- A wood's fill (LIMIT.fill*): the trees of a tile that wait for a standing car, by cell.
function M.fillTake(it, tile)
  local F = S.fill
  if not F then F = {cells = {}, waiting = 0, planted = 0}; S.fill = F end
  local c = LIMIT.fillCell
  local key = (math.floor(it.pos[1] / c) + 32768) * 65536 + math.floor(it.pos[2] / c) + 32768
  local cell = F.cells[key]
  if not cell then cell = {}; F.cells[key] = cell end
  cell[#cell + 1] = {it, tile, tile.forestGen or 0}
  tile.fillCells = tile.fillCells or {}
  tile.fillCells[key] = true
  F.waiting = F.waiting + 1
  return true
end

-- a tile goes: what of it still waits goes with it
function M.fillDrop(tile)
  local F, keys = S.fill, tile and tile.fillCells
  if not F or not keys then return end
  for key in pairs(keys) do
    local cell = F.cells[key]
    if cell then
      local kept = {}
      for _, entry in ipairs(cell) do
        if entry[2] ~= tile then kept[#kept + 1] = entry else F.waiting = F.waiting - 1 end
      end
      F.cells[key] = #kept > 0 and kept or nil
    end
  end
  tile.fillCells = nil
end

-- the natural zones the lab may give a tile (flora.lua), nil without the module
function M.floraZones()
  local ok, flora = pcall(require, 'ge/extensions/e2r/flora')
  return ok and type(flora) == 'table' and flora.zoneChoices and flora.zoneChoices() or nil
end

-- Every frame: p the car or the camera. Slow enough to look round, the wood fills up round the
-- place the car is heading for: at 50 km/h the trees stand 130 m ahead of it and 50 m behind.
function M.fillStep(p, now)
  local F = S.fill
  if not F or not p then return end
  local last = F.at
  if last and now > last.t then
    local vx, vy = (p.x - last.x) / (now - last.t), (p.y - last.y) / (now - last.t)
    local v = math.sqrt(vx * vx + vy * vy)
    -- (a landing or a camera's jump is not a drive)
    if v < 200 then
      F.vx, F.vy = vx, vy
      -- (extreme and screenshot: the wood is whole at any speed)
      if v > LIMIT.fillSlow and (S.mode or 'auto') == 'auto' then F.slowSince = nil else F.slowSince = F.slowSince or now end
    end
  end
  if not last or now > last.t then F.at = {x = p.x, y = p.y, t = now} end
  if F.waiting <= 0 or not F.slowSince or now - F.slowSince < LIMIT.fillAfter then return end
  if F.passAt and now - F.passAt < LIMIT.fillEvery then return end
  F.passAt = now
  local c, r = LIMIT.fillCell, LIMIT.fillRadius
  local ax, ay = p.x + (F.vx or 0) * LIMIT.fillLead, p.y + (F.vy or 0) * LIMIT.fillLead
  local near = {}
  for cx = math.floor((ax - r) / c), math.floor((ax + r) / c) do
    for cy = math.floor((ay - r) / c), math.floor((ay + r) / c) do
      local key = (cx + 32768) * 65536 + cy + 32768
      local dCar = ((cx + .5) * c - p.x) ^ 2 + ((cy + .5) * c - p.y) ^ 2
      local speedNow = math.sqrt((F.vx or 0) ^ 2 + (F.vy or 0) ^ 2)
      if F.cells[key] and ((cx + .5) * c - ax) ^ 2 + ((cy + .5) * c - ay) ^ 2 <= (r + c * .71) ^ 2
          and (speedNow < LIMIT.fillStand or dCar >= LIMIT.fillNear ^ 2) then
        -- (the order is by the way from the car, not from where it is heading)
        near[#near + 1] = {key, ((cx + .5) * c - p.x) ^ 2 + ((cy + .5) * c - p.y) ^ 2}
      end
    end
  end
  if #near == 0 then return end
  -- the farthest first: a tree that appears between the trunks is seen less than one beside the car
  table.sort(near, function(a, b) if a[2] ~= b[2] then return a[2] > b[2] end return a[1] < b[1] end)
  local left = LIMIT.fillRate
  for _, one in ipairs(near) do
    local cell = F.cells[one[1]]
    while left > 0 and #cell > 0 do
      local entry = table.remove(cell)
      local it, tile = entry[1], entry[2]
      F.waiting = F.waiting - 1
      if not tile.dropped and not tile.vegetationDropped and (tile.forestGen or 0) == entry[3] then
        it.filled = true
        if spawnForestItem(it, tile) then F.planted = F.planted + 1; left = left - 1 end
      end
    end
    if #cell == 0 then F.cells[one[1]] = nil end
    if left <= 0 then break end
  end
  result.fill = {waiting = F.waiting, planted = F.planted}
end

local function resetForests()
  detailStream = nil
  S.fill = nil
  sharedForestId, plantData, plantShape = nil, {}, {}
  S.forestQ, S.forestOff, S.forestFails, S.forestCommitAt, S.forestKeepers, S.forestSeen = nil, nil, nil, nil, nil, nil
  S.forestKinds, S.warm = nil, nil
end

-- The engine pays ~2.3 ms the first frame it draws each new (object, material) pair
-- (night-probe-10). The queue used to create every small piece that fit its Lua budget,
-- and the next frame drew ten new pairs at once (RenderShadows 40-118 ms in Kyiv).
-- The queue and the grass cells have separate allowances, so streaming meshes cannot
-- starve the grass round the car.
local function pairsLeft()
  local cap = S.state == 'driving' and LIMIT.pairsDriving or LIMIT.pairsLanding
  -- a deep queue is a hole in the world: six new materials on the open gate, three once it is caught up
  if S.state == 'driving' and LIMIT.nearQueued() and #(S.queue or {}) > 24 then cap = LIMIT.pairsCatch end
  -- (The cap, the burst's milliseconds and the generator's budget are a frame's, so a frame made
  -- longer by the traffic's real cars spawns less a second. Letting all three grow with the frame
  -- was tried and made it worse: the frame went from 36 to 41 ms and the scene under the car was
  -- late for 429 frames against 271, traffic-ab-03/04. What helps is a cheaper frame.)
  return cap - (S.pairsFrame or 0)
end
-- A frame that is to put in a shape file (one announced, LIMIT.armedDue, or one at the head of the
-- queue with nothing to hold it): its call is ~10 ms and the engine's ~8 ms more, and the
-- generator's own slice on top of them (driveNativeMs, 8 ms at speed) made such frames 33-50 ms.
-- That frame leaves the generator shapeNativeMs (native.lua still raises it for a road due now).
LIMIT.shapeNativeMs = 1
-- frames in a row the walkers may wait out for a shape or a rebuild (world.lua walkersStep)
LIMIT.walkSkips = 3
-- m/s under which the car is taken to stand: the walkers' body pool grows only then (walkersStep)
LIMIT.bodySpawnV = .5
-- A frame that put in a shape file or rebuilt the collision is ~30 ms already: work of the queue's
-- step that can wait a frame (the graves, the detail stream, the grass's block) asks LIMIT.busy(key)
-- and waits, walkSkips frames in a row at most (out/perf p48-user-s: shape frames over 33 ms held
-- 2.7-4 ms of the queue's step besides the spawn call)
function LIMIT.busy(key)
  local did, skips = S.frameDid, S.busySkips
  if not skips then skips = {}; S.busySkips = skips end
  if did and ((did.shape and LIMIT.shapeHeavy()) or did.collision) and (skips[key] or 0) < LIMIT.walkSkips then
    skips[key] = (skips[key] or 0) + 1
    local by = result.busySkipped or {}
    result.busySkipped = by
    by[key] = (by[key] or 0) + 1
    return true
  end
  skips[key] = 0
  return false
end
function LIMIT.shapeDue()
  if S.state ~= 'driving' then return false end
  if LIMIT.armedDue and LIMIT.armedDue() then return true end
  if S.co or (S.shapeWait or 0) > 0 or pairsLeft() <= 0 then return false end
  if S.gate and not S.gate:wouldOpen() then return false end
  local job = S.queue and S.queue[1]
  return job ~= nil and job.item ~= nil and job.item.kind == 'shape' and not (job.tile and job.tile.dropped)
    and LIMIT.heavyJob(job)
end

-- layer: 'road' or 'scene' for a near tile's job (collision.quiet), nil otherwise
local function spawnItem(it, group, pause, tile, layer)
  if it.kind == 'plants' then
    if tile.vegetationDropped then return end
    for _, plant in ipairs(it.items) do
      spawnItem(plant, group, pause, tile, layer)
      pause()
    end
  elseif it.kind == 'ocean' then
    -- One WaterPlane for the open sea (infinite, no tile seams). Kept on S, outside tile groups,
    -- so unloading a coastal tile does not delete the ocean under the next one.
    if S.ocean then
      S.ocean:setPosition(vec3(0, 0, it.pos[3]))
      result.waterSpawned = (result.waterSpawned or 0) + 1
      return
    end
    local obj = createObject('WaterPlane')
    if not obj then return end
    obj.canSave = false
    obj:setField('fullReflect', 0, 'false')
    obj:setField('baseColor', 0, '18 48 52 255')
    obj:setField('rippleTex', 0, '/core/art/water/ripple_nm.normal.dds')
    obj:setField('foamTex', 0, '/core/art/water/foam_b.color.dds')
    obj:setField('depthGradientTex', 0, '/core/art/water/depthcolor_ramp_b.png')
    obj:setField('cubemap', 0, 'DefaultSkyCubemap')
    obj:setField('fresnelBias', 0, '0.1')
    obj:setField('fresnelPower', 0, '15')
    obj:setField('specularPower', 0, '200')
    obj:setField('overallRippleMagnitude', 0, '0.28')
    obj:setField('overallWaveMagnitude', 0, '0.05')
    obj:setField('overallFoamOpacity', 0, '0.55')
    obj:setField('foamMaxDepth', 0, '0.35')
    -- a high mirror of DefaultSkyCubemap read as lilac from above; the body colour should win
    obj:setField('reflectivity', 0, '0.28')
    obj:setField('viscosity', 0, '0.001')
    obj:setField('waterFogDensity', 0, '0.85')
    obj:setField('depthGradientMax', 0, '80')
    obj:setField('gridSize', 0, '120')
    obj:setField('gridElementSize', 0, '1.5')
    obj:setField('rippleDir', 0, '0 1'); obj:setField('rippleDir', 1, '0.707 0.707'); obj:setField('rippleDir', 2, '0.5 0.86')
    obj:setField('rippleSpeed', 0, '-0.01'); obj:setField('rippleSpeed', 1, '0.02'); obj:setField('rippleSpeed', 2, '0.012')
    obj:setField('rippleTexScale', 0, '120 120'); obj:setField('rippleTexScale', 1, '20 28'); obj:setField('rippleTexScale', 2, '60 60')
    obj:setField('waveDir', 0, '0 1'); obj:setField('waveDir', 1, '0.707 0.707'); obj:setField('waveDir', 2, '0.5 0.86')
    obj:setField('waveMagnitude', 0, '0.25'); obj:setField('waveMagnitude', 1, '0.2'); obj:setField('waveMagnitude', 2, '0.15')
    obj:setField('waveSpeed', 0, '1.2'); obj:setField('waveSpeed', 1, '1'); obj:setField('waveSpeed', 2, '0.8')
    if obj.reloadTextures then obj:reloadTextures() end
    obj:setPosition(vec3(0, 0, it.pos[3]))
    obj:registerObject('e2r_ocean')
    S.ocean = obj
    result.waterSpawned = (result.waterSpawned or 0) + 1
  elseif it.kind == 'water' or it.kind == 'river' then
    -- Real engine water: WaterBlock (lake) or River (channel). Look fields inline —
    -- this file is at LuaJIT's 200-local limit.
    local river = it.kind == 'river'
    local sea = it.realWater and it.look == 'sea'
    local obj = createObject(river and 'River' or 'WaterBlock')
    if not obj then return end
    obj.canSave = false
    obj:setField('fullReflect', 0, 'false')
    obj:setField('rippleTex', 0, '/core/art/water/ripple_nm.normal.dds')
    obj:setField('foamTex', 0, '/core/art/water/foam_b.color.dds')
    obj:setField('depthGradientTex', 0, river and '/core/art/water/river_depthcolor_ramp_b.png' or '/core/art/water/depthcolor_ramp_b.png')
    obj:setField('cubemap', 0, 'DefaultSkyCubemap')
    obj:setField('rippleDir', 0, '0 1'); obj:setField('rippleDir', 1, '0.707 0.707'); obj:setField('rippleDir', 2, '0.5 0.86')
    obj:setField('waveDir', 0, '0 1'); obj:setField('waveDir', 1, '0.707 0.707'); obj:setField('waveDir', 2, '0.5 0.86')
    -- Its colour, waves, ripples, foam and depth fog by the kind of water and the weather of the
    -- moment (waterfx.lua); the object then follows the weather as it changes (M.waterfx.step).
    -- A pond's fog: at Stow Lake and Ocean Beach 0.9 made shallow water a dark band, 0.3 keeps
    -- a depth tint while the submerged shore shows.
    if M.waterfx.dress then M.waterfx.dress(obj, river and 'river' or (sea and 'sea' or (it.lakeFog and 'pond' or 'lake'))) end
    if river then
      obj:setField('FlowMagnitudePhysics', 0, '2')
      obj:setField('SegmentLength', 0, '12')
      obj:setField('SubdivideLength', 0, '3')
      obj:setField('LowLODDistance', 0, '80')
    end
    if obj.reloadTextures then obj:reloadTextures() end
    obj:registerObject(it.name or '')
    if group then group:addObject(obj) end
    if M.waterfx.track then M.waterfx.track(obj, river and 'river' or (sea and 'sea' or (it.lakeFog and 'pond' or 'lake'))) end
    if river then
      local up = vec3(0, 0, 1)
      for i = 1, #(it.nodes or {}) do
        local node = it.nodes[i]
        obj:insertNodeNoRegen(vec3(node[1], node[2], node[3]), node[4], node[5], up, i - 1)
      end
      if obj.regenerate then obj:regenerate() end
    else
      local scale = it.scale or {10, 10, 8}
      local grid = it.grid or math.max(2, math.min(16, math.min(scale[1], scale[2]) * .06))
      obj:setField('gridElementSize', 0, tostring(grid))
      obj:setPosition(vec3(it.pos[1], it.pos[2], it.pos[3]))
      obj:setScale(vec3(scale[1], scale[2], scale[3]))
    end
    result.waterSpawned = (result.waterSpawned or 0) + 1
  elseif it.kind == 'shape' then
    -- A layer's meshes as one compiled shape a worker wrote (tileshapes.lua), in place of the
    -- ~70 ProceduralMesh it stands for. A solid one collides, and collision.lua keeps or hides it
    -- at a rebuild as it does a mesh; a quiet one is only drawn and never joins a rebuild.
    pause()
    local t = hptimer()
    local obj = createObject('TSStatic')
    obj:setField('shapeName', 0, it.file)
    obj:setField('collisionType', 0, it.solid and 'Visible Mesh Final' or 'None')
    obj:setField('decalType', 0, it.solid and 'Visible Mesh Final' or 'None')
    if LIMIT.dynamicShapes() then obj:setField('dynamic', 0, '1') end
    obj.canSave = false
    obj:setPosRot(it.pos[1], it.pos[2], it.pos[3] or 0, 0, 0, 0, 1)
    obj:registerObject(it.name or '')
    group:addObject(obj)
    -- a new shape file is ~12 ms and ~1.3 ms for each of its materials: nothing else new this
    -- frame of a drive. A landing, whose frames nobody sees, takes six a frame: one a frame made
    -- it 3-9 s longer once a tile was fifteen files (ab-pool-3 and -4 against -1 and -2).
    S.pairsFrame = (S.pairsFrame or 0) + (S.state == 'driving' and 1000 or 4)
    -- and the next shape of a scene two frames later: the engine moves the world by a smoothed
    -- frame time, which drops a lone slow frame but not a run of them (pace.lua; the first drive
    -- with the pool loaded a tile's fifteen files in fifteen frames in a row)
    -- (a dynamic file's frame is a calm one's with its call on top: the gate's own calm frame is gap enough)
    S.shapeWait = LIMIT.dynamicShapes() and 0 or LIMIT.shapeGap
    LIMIT.did('shape'); LIMIT.did('shapeMats', #(it.mats or {})); LIMIT.did('shapeTris', it.triangles or 0)
    if S.state == 'driving' then
      local B = S.bundle
      if not B or B.frame ~= S.frameNo then B = {frame = S.frameNo, n = 0, ms = 0}; S.bundle = B end
      B.n, B.ms = B.n + 1, B.ms + LIMIT.callMs(it)
      if B.n > 1 then LIMIT.did('shapeBundled'); result.shapesBundled = (result.shapesBundled or 0) + 1 end
    end
    -- (the files by what they are: count, (file, material) pairs, triangles; '@load' before the drive)
    local slot = (tile and (tile.horizon and 'horizon' or tile.far and 'far') or layer or 'other')
      .. (it.cards and '_cards' or '') .. (S.state == 'driving' and '' or '@load')
    -- (the layer of the frame's file, for the ledger's long frames and shape frames)
    if S.frameDid then S.frameDid.slot = slot end
    local by = result.shapesBy or {}
    result.shapesBy = by
    local row = by[slot] or {0, 0, 0}
    by[slot] = row
    row[1], row[2], row[3] = row[1] + 1, row[2] + #(it.mats or {}), row[3] + (it.triangles or 0)
    -- (its materials, for the next landing's warm shape: M.matWarmShape)
    S.metMats = S.metMats or {}
    for _, material in ipairs(it.mats or {}) do S.metMats[material] = true end
    if it.solid then LIMIT.did('shapeSolid') end
    if M.workers then M.workers.own(it.file, obj:getID()) end
    if NATIVE and tile and it.solid then
      S.coll = S.coll or collision.new()
      S.coll:track(tile, obj:getID(), false, it.triangles, layer)
      -- the solid files' triangles by layer and material, summed over the session (what the
      -- collision rebuilds carry: 120-200k of roads and 30-150k of scene in Kyiv, p9-w)
      if it.matTris then
        local by = result.solidTris or {}
        result.solidTris = by
        local row = by[layer or 'other'] or {}
        by[layer or 'other'] = row
        for material, n in pairs(it.matTris) do row[material] = (row[material] or 0) + n end
      end
    end
    LIMIT.ownMesh(tile, it.cards and 'cards' or (tile and tile.skin and not it.solid and 'skin') or layer, obj:getID())
    if it.land then LIMIT.ownLand(tile, obj) end
    result.shapes = (result.shapes or 0) + 1
    local ms = t:stop()
    LIMIT.did('callMs', ms)   -- (the spawn call alone, for the ledger: 'queue' also holds the detail stream)
    result.shapesMs = (result.shapesMs or 0) + ms
    if ms > (result.shapeMs or 0) then result.shapeMs, result.shapeItem = ms, it.name end
    -- (a shape that took long while driving: its file and materials, research/perf; a 143-triangle
    -- file of 8 materials held frames for 93-106 ms of Lua in every drive, p10-p13)
    if ms > 40 and S.state == 'driving' then
      result.slowShapes = result.slowShapes or {}
      if #result.slowShapes < 40 then
        result.slowShapes[#result.slowShapes + 1] = string.format('%.1f %.0fms %s %dtri %s', S.now or 0, ms,
          tostring(it.file):match('[^/]*$'), it.triangles or 0, table.concat(it.mats or {}, ','))
      end
    end
  elseif it.kind == 'proc' then
    local meshes = it.meshes or binMeshes(it.shape, pause)
    -- (a collision proxy is never drawn: it is no new pair for the renderer. At 150 km/h through
    -- Kyiv the 64 m cells' proxies were 3470 of the queue's jobs, 12 400 pairs against a cap of
    -- three to six a frame, and the scenes stood 400-850 jobs deep behind them: out/goal/g4-city-42,
    -- the near scene at the camera missing in 82 % of the frames.)
    if not it.proxy then S.pairsFrame = (S.pairsFrame or 0) + #(meshes or {}) end
    if not meshes then error('missing mesh: ' .. tostring(it.shape)) end
    pause()
    -- the one call that cannot yield: its worst case is the floor of a frame's streaming cost
    local t = hptimer()
    local obj = createObject('ProceduralMesh')
    obj:registerObject(it.name)
    obj.canSave = false
    group:addObject(obj.obj)
    -- A near tile's drawn-only mesh (collision.quiet: its proxies collide) cooks no hull and stays out
    -- of every rebuild: collisionType None before createMesh (the game's own meshPart.lua does so).
    -- p32 drew such meshes with hulls: physics after rebuilds was 55 frames over 100 ms a drive. Where
    -- the game has no batches (0.39) the field may not be there: those are hidden through rebuilds.
    local quietPM = NATIVE and tile and not tile.far and not tile.horizon and not it.proxy and not it.forceCollision
      and M.shapeBatch and M.shapeBatch.available and M.shapeBatch.available() and collision.quiet(meshes, layer)
    if quietPM then obj:setField('collisionType', 0, 'None') end
    obj:createMesh({meshes})
    obj:setPosition(vec3(it.pos[1], it.pos[2], it.pos[3]))
    -- a collision proxy is invisible until a rebuild unhides the cells round the car
    if it.proxy then obj:setHidden(true) end
    if NATIVE and tile then
      S.coll = S.coll or collision.new()
      -- (a far tile is met as its ground and roads: collision.drawn)
      local quiet
      if tile.far or tile.horizon then quiet = collision.drawn(it, meshes)
      else quiet = not it.proxy and not it.forceCollision and collision.quiet(meshes, layer) end
      -- (one without a hull has nothing to hide in a rebuild)
      if not quietPM then S.coll:track(tile, obj:getID(), quiet, it.triangles, layer, it.proxy and it.cell) end
      -- (a proxy asks for its rebuild itself, collision.lua missingProxies)
      it.joinsCollision = not quiet and not it.proxy
    end
    if it.night then LIMIT.night.add(obj) end
    if it.lens and M.signals then
      M.signals.addMesh(obj:getID(), it.lens, it.colour)
      -- (by tile and group: a light knocked down takes its group's lenses of the tile with it)
      if tile then
        tile.lensIds = tile.lensIds or {}
        tile.lensIds[#tile.lensIds + 1] = {obj:getID(), it.lens}
      end
    end
    LIMIT.ownMesh(tile, it.cards and 'cards' or layer, obj:getID())
    if it.land then LIMIT.ownLand(tile, obj) end
    local ms = t:stop()
    LIMIT.did('proc'); LIMIT.did('procPairs', #meshes); LIMIT.did('procTris', it.triangles or 0)
    -- (the meshes by what they are, as result.shapesBy: count, pairs, triangles, ms)
    local slot = (tile and (tile.horizon and 'horizon' or tile.far and 'far') or layer or 'other')
      .. (it.proxy and '_proxy' or '') .. (S.state == 'driving' and '' or '@load')
    local by = result.procsBy or {}
    result.procsBy = by
    local row = by[slot] or {0, 0, 0, 0}
    by[slot] = row
    row[1], row[2], row[3], row[4] = row[1] + 1, row[2] + #meshes, row[3] + (it.triangles or 0), math.floor(row[4] + ms)
    if ms > (result.createMeshMs or 0) then result.createMeshMs, result.createMeshItem = ms, it.name end
  else
    if it.editorObject then
      -- Built before a save that moved or removed it: the record has a newer version.
      if native and native.editorObjectCurrent and it.editorId
        and not native.editorObjectCurrent(it.editorId, it.editorRev) then return end
      -- One object, one name: the World Editor's own copy (E2R_editor) or another tile's
      -- copy is already standing. A buried tile's copy is leaving: take its name over.
      local existing = scenetree and scenetree.findObject and scenetree.findObject(it.name)
      if existing then
        local g = existing.getGroup and existing:getGroup()
        local gname = g and g:getName()
        if g and (gname == nil or gname == '') then existing:setName('') else return end
      end
    end
    -- An editor object has an exact user-authored quaternion and possibly non-uniform
    -- scale. Forest instances only carry yaw and uniform scale; keep these TSStatic.
    if tile and not it.editorObject and (it.prop or vegetationShape(it.shape)) and spawnForestItem(it, tile) then return end
    -- a wood's fill is thousands of trees a tile: the Forest's, never an object each
    if it.fill then return end
    -- Forest lamps register on successful commit; fallback statics register here.
    if it.shape == LAMP_SHAPE then
      S.lamps = S.lamps or {}
      S.lamps[string.format('%d_%d', math.floor(it.pos[1]), math.floor(it.pos[2]))] = {it.pos[1], it.pos[2], it.pos[3]}
    end
    local obj = createObject('TSStatic')
    local itemName = it.name or ''
    if vegetationShape(it.shape) then result.staticTrees = (result.staticTrees or 0) + 1
    elseif itemName:find('grass', 1, true) then result.grassSpawned = (result.grassSpawned or 0) + 1
    elseif itemName:find('rock', 1, true) then result.rockSpawned = (result.rockSpawned or 0) + 1 end
    obj:setField('shapeName', 0, it.shape)
    obj:setField('collisionType', 0, it.collision or 'Collision Mesh')
    obj:setField('decalType', 0, it.decal or 'None')
    obj.useInstanceRenderData = true
    obj:setPosRot(it.pos[1], it.pos[2], it.pos[3], it.rot[1], it.rot[2], it.rot[3], it.rot[4])
    if type(it.scale) == 'table' then
      obj:setScale(vec3(it.scale[1], it.scale[2], it.scale[3]))
    elseif it.scale then
      obj:setScale(vec3(it.scale, it.scale, it.scale))
    end
    obj:registerObject(it.name)
    group:addObject(obj)
    return obj:getID()
  end
end

-- A streamed cell of tufts or rocks as TSStatic without collision (~12 us each once the shape
-- is loaded, night-probe-12). Merged ProceduralMesh cells were tried and dropped: every
-- ProceduralMesh triangle is static collision, so the blades became bumps under the wheels.
local function grassCell(parts, pause)
  local handle = {}
  for _, source in ipairs(parts) do
    local part = detail.expand(source, pause)
    local group = part.tile.far and part.tile.group or part.tile.decor
    for k = 1, part.n do
      local half = part.yaw[k] / 2
      local obj = createObject('TSStatic')
      obj:setField('shapeName', 0, part.shape[k])
      obj:setField('collisionType', 0, 'None')
      obj:setField('decalType', 0, 'None')
      obj.useInstanceRenderData = true
      obj:setPosRot(part.x[k], part.y[k], part.z[k], 0, 0, math.sin(half), math.cos(half))
      -- a far ring's tuft is broader than tall (detail.lua TUFT)
      local scale, wide = part.scale[k], part.wide and part.wide[k] or part.scale[k]
      if scale ~= 1 or wide ~= 1 then obj:setScale(vec3(wide, wide, scale)) end
      obj:registerObject('')
      if group then group:addObject(obj) end
      handle[#handle + 1] = obj:getID()
      if k % 32 == 0 then pause() end
    end
  end
  result.grassSpawned = (result.grassSpawned or 0) + #handle
  return handle
end

local function getDetailStream()
  if not detailStream then
    detailStream = detail.new(grassCell, function(handle)
      for _, id in ipairs(handle or {}) do
        local obj = scenetree.findObjectById(id)
        if obj then obj:delete() end
      end
    end)
  end
  return detailStream
end

-- Batches avoid sorting/shifting tens of thousands of individual queue entries.
-- Grass/rocks are indexed once and do not block delivery of a scene's meshes.
local function queueItems(items, tile, key, layer)
  local count, batch = 0, nil
  for _, it in ipairs(items) do
    if it.editorObject or not getDetailStream():add(tile, it) then
      if not it.editorObject and it.kind ~= 'proc' and (it.prop or vegetationShape(it.shape)) then
        if not batch or #batch.items >= LIMIT.plantBatch then
          batch = {kind='plants', name='plants_' .. key, decor=true, items={}}
          S.queue[#S.queue+1] = {tile=tile, key=key, item=batch, scene=layer=='scene', far=layer=='far', grass=layer=='grass'}
          count = count + 1
        end
        batch.items[#batch.items+1] = it
      else
        S.queue[#S.queue+1] = {tile=tile, key=key, item=it, scene=layer=='scene', far=layer=='far', grass=layer=='grass'}
        count = count + 1
      end
    end
  end
  return count
end

local function tileGroup(name, outside)
  local g = scenetree.findObject(name)
  if g then
    g:deleteAllObjects()
    return g
  end
  g = createObject('SimGroup')
  g:registerObject(name)
  -- outside: decoration kept out of the MissionGroup (and so out of the static collision)
  if not outside then scenetree.MissionGroup:addObject(g) end
  return g
end

local function dropGroup(name)
  local g = scenetree.findObject(name)
  if g then
    g:deleteAllObjects()
    g:delete()
  end
end

-- A decoration group (trees, lamps, lines, the far city) goes a few dozen objects a frame: a
-- scene tile holds up to ~900 trees, and deleting them in one frame stalled it. At speed many
-- tiles leave at once; digGraves takes a higher budget so the backlog does not keep drawing.
-- Budget numbers stay literals: this file is at LuaJIT's 200 chunk-local limit.
local function buryGroup(name)
  local g = scenetree.findObject(name)
  if not g then return end
  -- out of the way at once (a renamed group cannot be found again by a new tile of that key)
  g:setName('')
  S.graves = S.graves or {}
  table.insert(S.graves, g)
end

local function digGraves(budget)
  local graves = S.graves
  if not graves or #graves == 0 then return end
  local left = budget or 60
  while left > 0 and #graves > 0 do
    local g = graves[1]
    local n = g:getCount()
    if n == 0 then
      g:delete()
      table.remove(graves, 1)
    else
      for _ = 1, math.min(left, n) do
        local o = g:getObject(g:getCount() - 1)
        if o then o:delete() end
        left = left - 1
      end
    end
  end
end

local function frameStats(list)
  local worst, total = 0, 0
  for _, dt in ipairs(list) do worst, total = math.max(worst, dt), total + dt end
  local sorted = {}
  for k, dt in ipairs(list) do sorted[k] = dt end
  table.sort(sorted)
  return {frames = #list, worstFrameMs = worst, meanFrameMs = #list > 0 and total / #list or 0,
          p99FrameMs = sorted[math.max(1, math.ceil(#sorted * 0.99))] or 0}
end

-- The whole driving phase, however long: 0.5 ms bins up to 1 s (p99 without keeping every frame),
-- and the first 20000 frames in order (slow pairs, accStats).
local function newAcc() return {n = 0, total = 0, worst = 0, over33 = 0, over100 = 0, bins = {}, worstAt = 0, ms = {}} end

local function accFrame(acc, ms, now)
  -- the frames that carried a one-time wait (the flow's pool spawn) are left out
  if (acc.skip or 0) > 0 then acc.skip = acc.skip - 1; return end
  acc.n, acc.total = acc.n + 1, acc.total + ms
  if acc.n <= 20000 then acc.ms[acc.n] = ms end
  if ms > acc.worst then acc.worst, acc.worstAt = ms, now end
  if ms > 33.3 then acc.over33 = acc.over33 + 1 end
  if ms > 100 then acc.over100 = acc.over100 + 1 end
  local b = math.min(2000, math.floor(ms * 2))
  acc.bins[b] = (acc.bins[b] or 0) + 1
end

local function accStats(acc)
  local need, seen, p99 = math.ceil(acc.n * 0.99), 0, 0
  for b = 0, 2000 do
    seen = seen + (acc.bins[b] or 0)
    if seen >= need then p99 = (b + 1) / 2; break end
  end
  -- The engine moves the world by a smoothed frame time: a lone slow frame is filtered out,
  -- two in a row (or slow, fast, slow) warp the game (pace.lua). slowPairs: frames that were
  -- slow, as was one of the two before, slow being over 1.5x (and 2x) the median frame.
  local half, p50 = math.ceil(acc.n * .5), 0
  seen = 0
  for b = 0, 2000 do
    seen = seen + (acc.bins[b] or 0)
    if seen >= half then p50 = (b + 1) / 2; break end
  end
  local pairs15, pairs2, list = 0, 0, acc.ms or {}
  for k = 3, #list do
    local a, b = list[k], math.max(list[k - 1], list[k - 2])
    if a > 1.5 * p50 and b > 1.5 * p50 then pairs15 = pairs15 + 1 end
    if a > 2 * p50 and b > 2 * p50 then pairs2 = pairs2 + 1 end
  end
  return {frames = acc.n, meanFrameMs = acc.n > 0 and acc.total / acc.n or 0, p99FrameMs = p99,
          worstFrameMs = acc.worst, worstAt = acc.worstAt, over33 = acc.over33, over100 = acc.over100,
          p50FrameMs = p50, slowPairs15 = pairs15, slowPairs2 = pairs2}
end

-- --- tile streaming ------------------------------------------------------------------------------
-- S.stream: the companion's stream status (region, tile size, ready tiles). S.tiles[key]:
-- {state = 'loading'|'loaded', i, j, manifest, group}. S.queue: items of loading tiles, in order.
-- Free flight used to keep the near bubble on the parked car, so the lens sat
-- in the far ring: fences and trees popped at the nose. Past this gap the
-- bubble follows the camera and look-ahead stays off.
local CAM_HANDOFF_M = 100
-- Cockpit and hood stay on the car. Every other camera past the gap owns the
-- bubble, so a free-flight name other than "free" or "orbit" still leaves the far ring.
local DRIVE_CAM = {driver = true, ['onboard.driver'] = true, cockpit = true, hood = true,
  driver_in = true, ['driver.driver'] = true, passenger = true}

local function focus()
  if S.replayPose then return S.replayPose.p, S.replayPose.v end
  if S.state == 'driving' then
    local veh = getPlayerVehicle(0)
    if veh then
      local p, v = veh:getPosition(), veh:getVelocity()
      local okName, name = pcall(function() return core_camera.getActiveCamName(0) end)
      local okPos, cam = pcall(function() return core_camera.getPosition() end)
      local dist
      if okPos and cam and p then
        local dx, dy, dz = cam.x - p.x, cam.y - p.y, cam.z - p.z
        dist = math.sqrt(dx * dx + dy * dy + dz * dz)
      end
      S.camName = okName and name or nil
      S.camDist = dist
      S.heldCar = nil
      if okPos and cam and dist and dist > CAM_HANDOFF_M and not (okName and DRIVE_CAM[name]) then
        -- the car stays where it was parked: updateTiles keeps the ground under it. The camera's
        -- own motion is the velocity, so a flight gets its tiles ahead like a driven car.
        S.heldCar = {p.x, p.y}
        if S.camFrame ~= S.now then      -- focus() runs several times a frame
          local prev, vx, vy = S.camPrev, 0, 0
          if prev and (S.dt or 0) > 0 then vx, vy = (cam.x - prev[1]) / S.dt, (cam.y - prev[2]) / S.dt end
          if vx * vx + vy * vy > 250 ^ 2 then vx, vy = 0, 0 end   -- a jump, not a flight
          S.camPrev, S.camFrame, S.camVel = {cam.x, cam.y}, S.now, {vx, vy}
        end
        return vec3(cam.x, cam.y, cam.z), vec3(S.camVel[1], S.camVel[2], 0)
      end
      S.camPrev = nil
      return p, v
    end
  end
  local sp = S.landing and S.landing.spawn.pos
  if sp then return vec3(sp[1], sp[2], sp[3]), vec3(0, 0, 0) end
end

local function tileCentre(i, j)
  local t = S.stream.tile
  return (i + 0.5) * t, (j + 0.5) * t
end

local function tileOf(x, y)
  local t = S.stream.tile
  return math.floor(x / t), math.floor(y / t)
end

-- The predicted path for native.lua (pose.path, x/y/cost triples): the planned route ahead (the
-- test's autopilot or replay, the navigator's) at its own distance, and the roads ahead of the car
-- in the navgraph's segments (S.nav), the roads off the route weighing pathOffRoute more.
function LIMIT.pathAhead(p, v)
  local P = M.predict
  if not P then return nil end
  local speed = v and math.sqrt(v.x * v.x + v.y * v.y) or 0
  local ux, uy = 0, 0
  if speed > 1 then ux, uy = v.x / speed, v.y / speed end
  local line
  local planned = (AP and AP.pts and {AP.pts, AP.idx}) or (S.replay and S.replay.points and {S.replay.points, S.replay.idx})
  if planned then
    line = {}
    for k = math.max(1, (planned[2] or 1) - 1), #planned[1] do
      line[#line + 1], line[#line + 2] = planned[1][k][1], planned[1][k][2]
      if #line > 4000 then break end
    end
  elseif M.navigator and M.navigator.routePoints then
    line = M.navigator.routePoints()
  end
  if S.predictRev ~= (S.navVersion or 0) or not S.predictIndex then
    S.predictIndex, S.predictRev = P.index(S.nav), S.navVersion or 0
  end
  local st = S.status and S.status.stream
  local length = (st and st.look or LIMIT.pathM) + LIMIT.pathPad
  local out = P.ahead(S.predictIndex, p.x, p.y, ux, uy, length, math.max(P.EXTEND, speed * LIMIT.pathStraightS))
  if line and #line >= 4 then
    for k = 3, #out, 3 do out[k] = out[k] * LIMIT.pathOffRoute end
    local route = P.along(line, p.x, p.y, length)
    for k = 1, #route do out[#out + 1] = route[k] end
  end
  return out
end

-- The models' levels of detail by the car's speed (22.11, the user: driving, every tree changes
-- its model three or four times). A tree of the flora pack is a billboard and four meshes, each
-- drawn from a size on screen, so a car that drives up to it sees every one of them in turn,
-- and at speed that is every tree of the roadside at once. The engine picks a level by the
-- model's size in pixels times its detail scale ($pref::TS::detailAdjust, the game's "mesh
-- quality"): the scale goes down with the speed, from the player's own under `slow` m/s to
-- `least` of it from `fast` m/s. At speed the trees of the middle distance stay billboards and
-- the meshes come in close to the car, where they pass in a blink; standing, the player's own
-- scale and every level are back. It moves `rate` of the player's scale a second, so a touch
-- of the pedal does not swap a wood's models. The value found changed by another hand (the
-- game's options) is the player's new one.
-- 23.11, the user: pulling away, the models are seen to lose their detail step by step. It
-- began at 50 km/h and was at its least by 150: every drive through a town crossed the whole
-- range. Now nothing changes under 110 km/h, the least (.6, was .45) comes at 230, and the
-- scale moves half as fast. Only in the generator's auto mode: extreme and screenshot keep the
-- player's own scale.
LIMIT.lod = {slow = 30.5, fast = 64, least = .6, rate = .1, every = .2, var = '$pref::TS::detailAdjust'}
function LIMIT.lodScale(base, current, speed, dt)
  local L = LIMIT.lod
  local w = math.max(0, math.min(1, (speed - L.slow) / (L.fast - L.slow)))
  local want = base * (1 - w * (1 - L.least))
  local step = L.rate * base * dt
  return current + math.max(-step, math.min(step, want - current))
end
-- The engine's variables: 0.40 has VariableRegistry and logs an error with a stack trace on every
-- TorqueScriptLua.getVar (five a second here: 2651 of them in ten minutes of a test game's log,
-- research/fast-tiles); 0.39 has only TorqueScriptLua.
function LIMIT.lodVars()
  local reg = rawget(_G, 'VariableRegistry')
  if reg and reg.get and reg.set then return reg.get, reg.set end
  local old = rawget(_G, 'TorqueScriptLua')
  if old and old.getVar and old.setVar then return old.getVar, old.setVar end
end
function LIMIT.lodStep(speed)
  local L = LIMIT.lod
  local getVar, setVar = LIMIT.lodVars()
  if S.lodOff or not getVar then return end
  if S.mode and S.mode ~= 'auto' then
    if S.lodSet then LIMIT.lodRestore() end
    return
  end
  if S.lodAt and S.now - S.lodAt < L.every then return end
  local dt = S.lodAt and math.min(1, S.now - S.lodAt) or 0
  S.lodAt = S.now
  local now = tonumber(getVar(L.var))
  if not now or now <= 0 then return end
  if not S.lodSet or math.abs(now - S.lodSet) > 1e-3 then S.lodBase, S.lodSet = now, nil end
  local next = LIMIT.lodScale(S.lodBase, S.lodSet or S.lodBase, speed or 0, dt)
  if math.abs(next - now) > 1e-3 then
    -- (0.40's registry takes a float: a string was an error line in the log five times a second,
    -- 1328 of them in the user's drive of 1.12; 0.39's TorqueScriptLua takes the string)
    setVar(L.var, rawget(_G, 'VariableRegistry') and next or tostring(next))
    S.lodSet = next
    result.lodScale = math.floor(next / S.lodBase * 100 + .5) / 100
  end
end
-- the player's own scale back (the level ends, the option goes off)
function LIMIT.lodRestore()
  local _, setVar = LIMIT.lodVars()
  if S.lodBase and S.lodSet and setVar then
    pcall(setVar, LIMIT.lod.var, rawget(_G, 'VariableRegistry') and S.lodBase or tostring(S.lodBase))
  end
  S.lodSet, S.lodBase, S.lodAt = nil, nil, nil
end

-- The hour a landing starts at: dawn, the sun DAWN.sun degrees over the horizon on its way up
-- (23.11, the user: the default time is the dawn, for its light). The game's `time` is the civil
-- clock of the place as a day's fraction with noon at 0 (0.40's core_celestial: the zone is the
-- nearest 15 degree meridian, summer time by the EU, US or Australian rule; the level's date).
-- So the dawn is worked out for the landing's latitude, longitude and date: 0.75 (6:00) is the
-- low sun in Kyiv in July, night in Reykjavik's winter and mid-morning light in Singapore.
-- DAWN.level: the level's own TimeOfDay (build_mod.py), Kyiv's dawn; a time found to be neither
-- that nor the one set at the last landing is the player's own, and stays.
LIMIT.DAWN = {sun = 9, level = .757, cum = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334}}
-- the day of the year; a day past its month's end counts on (the level's day 40 of June)
function LIMIT.DAWN.dayOf(y, mo, d)
  local leap = (y % 4 == 0 and y % 100 ~= 0) or y % 400 == 0
  return LIMIT.DAWN.cum[mo] + d + ((leap and mo > 2) and 1 or 0)
end
-- the day of the year of the n-th Sunday of a month (n = 0: its last)
function LIMIT.DAWN.sunday(y, mo, n)
  local function weekday(d)   -- 0 Sunday (Zeller)
    local m, yy = mo, y
    if m < 3 then m, yy = m + 12, yy - 1 end
    local k, j = yy % 100, math.floor(yy / 100)
    return ((d + math.floor(13 * (m + 1) / 5) + k + math.floor(k / 4) + math.floor(j / 4) + 5 * j) % 7 + 6) % 7
  end
  local d
  if n == 0 then
    local last = (mo == 4 or mo == 9 or mo == 11) and 30 or 31
    d = last - weekday(last)
  else
    d = 1 + (7 - weekday(1)) % 7 + 7 * (n - 1)
  end
  return LIMIT.DAWN.dayOf(y, mo, d)
end
-- hours the place's clock is ahead of UTC (offset: the level's own, summer time included)
function LIMIT.DAWN.zone(lat, lon, y, mo, d, offset, rule)
  if tonumber(offset) then return tonumber(offset) end
  local D = LIMIT.DAWN
  local n, std = D.dayOf(y, mo, d), math.floor(lon / 15 + .5)
  if rule == nil or rule == 'auto' then
    rule = lat <= -30 and 'au' or (lat >= 30 and ((lon > -170 and lon < -30) and 'us' or 'eu')) or 'none'
  end
  local summer = false
  if rule == 'eu' then summer = n >= D.sunday(y, 3, 0) and n < D.sunday(y, 10, 0)
  elseif rule == 'us' then summer = n >= D.sunday(y, 3, 2) and n < D.sunday(y, 11, 1)
  elseif rule == 'au' then summer = n >= D.sunday(y, 10, 1) or n < D.sunday(y, 4, 1) end
  return std + (summer and 1 or 0)
end
-- The game's `time` of the dawn at a place and a date, and the sun's height meant (degrees): the
-- day's highest where it never climbs to DAWN.sun (a polar winter), 6:00 where it never sets.
function LIMIT.DAWN.time(lat, lon, y, mo, d, offset, rule)
  local D = LIMIT.DAWN
  y, mo, d = tonumber(y) or 2026, tonumber(mo) or 6, tonumber(d) or 20
  mo = math.max(1, math.min(12, math.floor(mo)))
  lat = math.max(-89, math.min(89, lat))
  local g = 2 * math.pi * (D.dayOf(y, mo, d) - 81) / 365
  local dec = math.rad(23.44) * math.sin(g)
  local eot = 9.87 * math.sin(2 * g) - 7.53 * math.cos(g) - 1.5 * math.sin(g)   -- minutes
  local phi = math.rad(lat)
  local cosH = (math.sin(math.rad(D.sun)) - math.sin(phi) * math.sin(dec)) / (math.cos(phi) * math.cos(dec))
  local solar, sun = 6, D.sun
  if cosH >= 1 then
    solar, sun = 12, math.deg(math.asin(math.sin(phi) * math.sin(dec) + math.cos(phi) * math.cos(dec)))
  elseif cosH > -1 then
    solar = 12 - math.deg(math.acos(cosH)) / 15
  end
  local civil = solar - eot / 60 - lon / 15 + D.zone(lat, lon, y, mo, d, offset, rule)
  return (civil / 24 - .5) % 1, sun
end
-- At a landing: the level's sun is the place's, and its hour the place's dawn unless the player
-- (or a test) has set one.
function LIMIT.DAWN.apply(lat, lon)
  local set = {latitude = lat, longitude = lon}
  local D = LIMIT.DAWN
  local okNow, now = pcall(function() return core_environment.getTimeOfDay().time end)
  local untouched = okNow and type(now) == 'number'
    and (math.abs(now - D.level) < 2e-3 or (S.todSet and math.abs(now - S.todSet) < 2e-3))
  if untouched and not (test and test.tod) then
    local tod = scenetree.tod
    local function field(name)
      local ok, v = pcall(function() return tod and tod[name] end)
      return ok and v or nil
    end
    local ok, time = pcall(D.time, lat, lon, field('year'), field('month'), field('day'), field('utcOffset'), field('dstRule'))
    if ok and time then set.time, S.todSet = time, time end
  end
  core_environment.setTimeOfDay(set)
  result.dawn = set.time
end

-- The ground cover's set by the climate under the car (turf.lua M.SETS), asked every 5 s.
function LIMIT.turfPlace(p)
  local T = detail.turf
  if not (T and T.setPlace and NATIVE and native.placeAt and p) then return end
  if S.turfPlaceAt and S.now - S.turfPlaceAt < 5 then return end
  S.turfPlaceAt = S.now
  local ok, place = pcall(native.placeAt, p.x, p.y)
  if ok then
    T.setPlace(T.setOf(place))
    result.turfSet = T.placeSet or 'temperate'
  end
end

-- The land's colours by the place under the car (palette.lua): a look every few seconds, its work
-- a little a frame; the materials made since (a region's far map, the grass's copies) every 5 s.
-- The drawn ground's layers change only while calm: the landing, or a car slower than CALM_SPEED
-- for CALM_S (the block's texture array built again stalls the next frame 0.4-0.9 s).
LIMIT.paletteCalm = {speed = 2, s = 1.5}
function LIMIT.palettePlace(p, vel)
  local P = M.palette
  if not (P and NATIVE and native.lonlatAt and p) or M.paletteOff then return end
  local C = LIMIT.paletteCalm
  if S.state ~= 'driving' or not vel or vel:length() >= C.speed then S.paletteMovedAt = S.now end
  P.calm = S.state ~= 'driving' or S.now - (S.paletteMovedAt or S.now) >= C.s
  if not P.where then
    P.where = function(x, y)
      local ok, lon, lat = pcall(native.lonlatAt, x, y)
      if not ok or not lon then return nil end
      local okPlace, place = pcall(native.placeAt, x, y)
      -- the measured colour of the bare land there (groundcolour.lua, a mod of its own), the real pack's
      local bare
      local real = not native.isRealStyle or native.isRealStyle() and true or false
      if M.groundcolour and real then
        local okBare, b = pcall(M.groundcolour.at, lon, lat)
        bare = okBare and b or nil
      end
      -- (and the humid sky: palette.lua M.at, another style's palette as in 1.3.0)
      return lon, lat, okPlace and place or nil, bare, real
    end
  end
  local T = detail.turf
  if not S.paletteNames and T and T.LAYERS and T.layerName then
    S.paletteNames = {}
    for k, name in ipairs(T.LAYERS) do S.paletteNames[k] = T.layerName(name) end
    P.BLOCK = T.NAME
  end
  local label = P.S.label
  P.step(S.now, p.x, p.y, S.paletteNames)
  if P.S.label ~= label then result.palette = P.S.label end
  if not P.S.todo and S.now - (S.paletteRefreshAt or 0) >= 5 then
    S.paletteRefreshAt = S.now
    P.refresh(S.now)
  end
end

local function writePose()
  if S.now - S.poseAt < 0.5 then return end
  S.poseAt = S.now
  local p, v = focus()
  if not p then return end
  -- the planned route ahead (autopilot), so the companion builds along the road the car will take
  -- rather than straight along its heading: points every 250 m for the next 4 km
  local ahead
  if AP and AP.pts then
    ahead = {}
    local k, acc, nextAt = AP.idx, 0, 250
    while k < #AP.pts and acc < 4000 do
      acc = acc + math.sqrt((AP.pts[k + 1][1] - AP.pts[k][1]) ^ 2 + (AP.pts[k + 1][2] - AP.pts[k][2]) ^ 2)
      k = k + 1
      if acc >= nextAt then
        table.insert(ahead, {AP.pts[k][1], AP.pts[k][2], math.floor(acc)})
        nextAt = nextAt + 250
      end
    end
  end
  local active = {}
  for key, tile in pairs(S.tiles) do
    active[key] = tile.failed and 'error' or (tile.collided and 'collision_active' or
      (tile.roadComplete and 'loaded' or 'loading'))
  end
  S.poseSeq = (S.poseSeq or 0) + 1
  local pose = {x = p.x, y = p.y, z = p.z, vx = v.x, vy = v.y, t = os.time(), seq = S.poseSeq,
    region = S.stream and S.stream.region, state = S.state, ahead = ahead,
    active = active, deliveryP99 = S.deliveryP99 or 2}
  if NATIVE then
    local ok, path = pcall(LIMIT.pathAhead, p, v)
    pose.path = ok and path or nil
    if not ok then result.pathError = tostring(path) end
    -- screenshot mode: where the camera looks (native.lua MODE draws the land on along it)
    if S.mode == 'screenshot' then
      local okLook, look = pcall(function() return core_camera.getForward() end)
      if okLook and look then pose.look = {look.x, look.y} end
    end
    native.pose(pose)
    return
  end
  -- a UDP datagram to the companion never blocks; writing pose.json once held a frame 5.2 s
  -- (fast-replay-game-05). The file stays as the fallback for an older companion.
  local port = S.status and S.status.posePort
  if port then
    if not S.udp or S.udpPort ~= port then
      local ok, sock = pcall(function() local s = (socket or require('socket')).udp(); s:settimeout(0); s:setpeername('127.0.0.1', port); return s end)
      S.udp, S.udpPort = ok and sock or nil, port
    end
    if S.udp and S.udp:send(jsonEncode(pose)) then return end
  end
  jsonWriteFile('e2r_world/pose.json', pose, false)
end

-- A game file a material names, by its own path or (a '.png' map) the '.dds' beside it, as the
-- game resolves its maps. Only the game's /assets are checked; our own art ships with the mod.
local assetSeen = {}
local function assetMissing(path)
  if type(path) ~= 'string' or path:sub(1, 8) ~= '/assets/' then return false end
  if assetSeen[path] == nil then
    local found = FS:fileExists(path) or (path:sub(-4) == '.png' and FS:fileExists(path:sub(1, -5) .. '.dds'))
    assetSeen[path] = found and true or false
  end
  return not assetSeen[path]
end

-- The road decals and the curb (fast_style.DECAL_FALLBACK) use maps an older game may not have:
-- such a material is loaded as its e2rFallback, the look it had before them.
local function materialFor(def)
  if type(def) ~= 'table' or not def.e2rFallback then return def end
  local fallback = def.e2rFallback
  def.e2rFallback = nil
  for _, stage in ipairs(def.Stages or {}) do
    for _, value in pairs(stage) do
      if assetMissing(value) then return fallback end
    end
  end
  return def
end

-- A texture pack's fields (and its warm-up materials) leave out a map the game does not have.
local function dropMissingMaps(fields)
  for _, f in pairs(fields or {}) do
    if type(f) == 'table' then
      for field, value in pairs(f) do
        if assetMissing(value) then f[field] = '' end
      end
      for _, stage in ipairs(f.Stages or {}) do
        for field, value in pairs(stage) do
          if assetMissing(value) then stage[field] = nil end
        end
      end
    end
  end
  return fields
end

-- Every tile's materials file defines all of the region's shared names. Loading a file re-creates
-- the materials that already exist ("duplicate material. Overwriting"), ~80 per tile, and the
-- frames after it stall for 1-3 s (route-05). So only the definitions not loaded yet go through
-- a small temporary file.
loadNewMaterials = function(path, stock)
  -- another climate's plants and stones: their level's material files, each once, before the
  -- first shape that needs them (generator VEG.stockFor), or it draws without material
  S.stockMats = S.stockMats or {}
  for _, file in ipairs(type(stock) == 'table' and stock or {}) do
    if type(file) == 'string' and not S.stockMats[file] then
      S.stockMats[file] = true
      local t = hptimer()
      if FS:fileExists(file) then loadJsonMaterialsFile(file) end
      -- (a level's material file loaded while driving: when, which, ms; research/perf)
      local ms = t:stop()
      if ms > 10 and S.state == 'driving' then
        result.slowMats = result.slowMats or {}
        if #result.slowMats < 40 then result.slowMats[#result.slowMats + 1] = string.format('%.1f %.0fms %s', S.now or 0, ms, file) end
      end
    end
  end
  if not path then return end
  local ok, defs = pcall(jsonReadFile, path)
  if not ok or type(defs) ~= 'table' then return end
  local fresh, n = {}, 0
  for name, def in pairs(defs) do
    if not S.knownMats[name] then
      fresh[name] = materialFor(def)
      S.knownMats[name] = true
      n = n + 1
    end
  end
  if n == 0 then return end
  S.matSeq = (S.matSeq or 0) + 1
  local tmp = string.format('e2r_world/materials_%d.json', S.matSeq)
  local t = hptimer()
  jsonWriteFile(tmp, fresh, false)
  loadJsonMaterialsFile('/' .. tmp)
  local ms = t:stop()
  if ms > 10 and S.state == 'driving' then
    result.slowMats = result.slowMats or {}
    if #result.slowMats < 40 then result.slowMats[#result.slowMats + 1] = string.format('%.1f %.0fms %d new', S.now or 0, ms, n) end
  end
  result.materialLoads = (result.materialLoads or 0) + 1
  result.materialsLoaded = (result.materialsLoaded or 0) + n
end

-- Past the vista: one plane VISTA.PLANE m out at the lowest ground the vista found (native.lua
-- vistaLow, vistaGround), without collision worth a thought (it lies under all the land). From
-- Mount Whitney the sky under the horizon read as a sea past the last block.
-- (one table: the main chunk is at LuaJIT's 200 locals)
-- 200 km: at 60 km the plane's edge sat 3 degrees under the horizon of a 4 km summit, a blue band
local VISTA = {PLANE = 200000}
function VISTA.plane(z, kind, cx, cy)
  local old = scenetree.findObject('e2r_vista_plane')
  if old then old:delete() end
  S.vistaPlaneAt = z and {z, kind, cx, cy} or nil
  if not z then return end
  local R, k = VISTA.PLANE, kind == 'ground' and 1 / 96 or 1 / 24   -- generator.lua COVER_SCALE
  local verts = {{x = -R, y = -R, z = 0}, {x = R, y = -R, z = 0}, {x = R, y = R, z = 0}, {x = -R, y = R, z = 0}}
  local up = {x = 0, y = 0, z = 1}
  local uvs = {}
  for n, v in ipairs(verts) do uvs[n] = {u = v.x * k, v = v.y * k} end
  local faces = {}
  for _, v in ipairs({0, 2, 1, 0, 3, 2}) do table.insert(faces, {v = v, n = v, u = v}) end
  local obj = createObject('ProceduralMesh')
  obj:registerObject('e2r_vista_plane')
  obj.canSave = false
  obj:createMesh({{{verts = verts, normals = {up, up, up, up}, uvs = uvs, faces = faces, material = 'e2rf_' .. kind}}})
  obj:setPosition(vec3(cx, cy, z))
end

-- The vista ring (native.lua VISTA_RADIUS, from a summit or a pass): the level's far clip and fog
-- follow it, so the land 24 km off draws and fades as the 5 km ring did; the pack's own values
-- come back when it ends. radius nil: no vista.
function VISTA.apply(radius)
  if S.vistaApplied == (radius or false) then return end
  S.vistaApplied = radius or false
  local info = scenetree.findObject('theLevelInfo')
  if not info then return end
  if radius then
    S.vistaBase = S.vistaBase or {visible = info:getField('visibleDistance', 0), fog = info:getField('fogDensity', 0)}
    local fog = tonumber(S.vistaBase.fog) or .00015
    info:setField('visibleDistance', 0, tostring(math.max(tonumber(S.vistaBase.visible) or 8000, VISTA.PLANE)))
    -- twice the 5 km ring's haze at its edge: the land 24 km off fades out, not cut against the sky
    info:setField('fogDensity', 0, tostring(fog * 2 * 5000 / radius))
  elseif S.vistaBase then
    info:setField('visibleDistance', 0, S.vistaBase.visible)
    info:setField('fogDensity', 0, S.vistaBase.fog)
    S.vistaBase = nil
  end
  pcall(function() info:postApply() end)
  result.vista = radius
end

-- A delivered manifest keeps only its item count (native.release).
local function itemCount(manifest) return manifest.itemCount or #(manifest.items or {}) end

local function tilePath(key, layer)
  local st = S.status and S.status.stream
  if NATIVE and st then
    local paths = layer == 'scene' and st.scenes or (layer == 'far' and st.far or st.tileManifests)
    return paths and paths[key]
  end
  return string.format('/e2r_stream/%s/tiles/%s%s.json', S.stream.region, key, layer and '.' .. layer or '')
end

local function startTile(key, i, j)
  local ok, manifest
  if NATIVE then ok, manifest = true, native.manifest(key, 'road')
  else ok, manifest = pcall(jsonReadFile, tilePath(key)) end
  if not ok or type(manifest) ~= 'table' then return end
  loadNewMaterials(manifest.materials, manifest.stockMaterials)
  local tile = {state = 'loading', i = i, j = j, manifest = manifest, group = tileGroup('E2RT_' .. key), decor = tileGroup('E2RD_' .. key, true),
                left = #manifest.items, roadLeft = #manifest.items, startedAt = S.now}
  S.tiles[key] = tile
  -- the land for the engine's block, where the road brought it (turf.lua GROUND v2; a landing's tile)
  if manifest.ground and detail.turf and detail.turf.takeGround then detail.turf.takeGround(key, manifest.ground) end
  LIMIT.countTake('near', key)
  if manifest.nav then table.insert(S.navPending, {key = key, path = manifest.nav}) end
  if manifest.navSegments then
    table.insert(S.navPending, {key = key, data = {segments = manifest.navSegments,
      signals = manifest.navSignals, names = manifest.navNames, walks = manifest.navWalks, dead = manifest.navDead}})
  end
  for _, it in ipairs(manifest.items) do table.insert(S.queue, {tile = tile, key = key, item = it}) end
  if #manifest.items == 0 then tile.state = 'loaded'; tile.roadComplete = true end
end

local function startScene(key, tile)
  local ok, manifest
  if NATIVE then ok, manifest = true, native.manifest(key, 'scene')
  else ok, manifest = pcall(jsonReadFile, tilePath(key, 'scene')) end
  if not ok or type(manifest) ~= 'table' or manifest.source ~= S.stream.region then return end
  loadNewMaterials(manifest.materials, manifest.stockMaterials)
  tile.sceneStarted = true
  tile.parking = manifest.parking
  -- Small POI records survive release of the scene's mesh tables and leave with the tile.
  tile.brandPOIs = manifest.brandPOIs
  tile.sceneGroup = tileGroup('E2RS_' .. key)
  tile.sceneLeft = queueItems(manifest.items, tile, key, 'scene')
  if M.signals then M.signals.addTile(key, manifest.lights) end
  if (tile.flowLights and #tile.flowLights > 0) or (manifest.lights and #manifest.lights > 0) then
    S.flowLightVersion = (S.flowLightVersion or 0) + 1
    -- Roads may already be in the graph. Refresh just its signal edges in a batch; a scene
    -- arriving does not require another expensive map.reset of the road graph.
    S.signalDirty = true
  end
  tile.flowLights = manifest.lights
  -- places to stop for the walkers (generator WALK.spots): read by walkersStep from the tiles
  if tile.walkSpots ~= manifest.walkSpots then tile.walkSpots, S.spotsAt = manifest.walkSpots, S.now end
  tile.sceneComplete = tile.sceneLeft == 0
  tile.left = tile.left + tile.sceneLeft
  if NATIVE and tile.refreshScene then native.release(key, 'road'); tile.refreshScene = nil end
  if NATIVE and tile.sceneComplete then native.release(key, 'scene') end
end

-- A tile's grass, flowers and loose stones, built after its scene while driving (native.lua
-- sceneReady). Nearly all of it goes to the detail stream round the car; the odd bush is a job.
local function startGrass(key, tile)
  tile.grassStarted = true
  local manifest = native.manifest(key, 'grass')
  if type(manifest) ~= 'table' or manifest.source ~= S.stream.region then return end
  loadNewMaterials(nil, manifest.stockMaterials)
  tile.grassLeft = queueItems(manifest.items, tile, key, 'grass')
  tile.left = tile.left + tile.grassLeft
  if tile.grassLeft == 0 then native.release(key, 'grass') end
end

-- --- traffic -----------------------------------------------------------------------------------
-- The game's AI drives on a navgraph built from DecalRoads; ours are ProceduralMesh, so the graph
-- comes from the tiles (<key>.nav.json, fast.nav_segments) and goes to map.reset(nodes). Built
-- also for the stock minimap, from the segments within NAV_R of the car, again once the car has gone
-- NAV_MOVE m from the last build (a rebuild is one frame of ~30 us a node).
local NAV_R, NAV_MOVE = 1000, 250
-- Which cars drive: the game's light 'simple_traffic' (Type PropTraffic; the parked ones are
-- PropParked), its full soft-body vehicles, or the Agent Traffic mod's EU cars (full too). The
-- game's own group follows its setting trafficSimpleVehicles (true by default in 0.40), so both
-- of ours are built here. The road AI and the navgraph are the same for all three. group(amount)
-- is the vehicle group, nil when the kind is not installed (the game's own group then). Kinds and
-- amounts share one table: world.lua is at LuaJIT's 200 chunk locals.
local function stockGroup(amount, filters)
  if not core_multiSpawn then extensions.load('core_multiSpawn') end
  local utils = gameplay_traffic_trafficUtils
  if not (core_multiSpawn and utils and utils.getBaseGroupParams) then return end
  local ok, group = pcall(function()
    local params = utils.getBaseGroupParams()
    params.allConfigs = true
    if filters.Type.proptraffic then params.minPop, params.maxYear = 0, nil end
    for k, v in pairs(filters) do params.filters[k] = v end
    return core_multiSpawn.createGroup(amount, params)
  end)
  if ok and type(group) == 'table' and #group > 0 then return group end
end
local TRAFFIC_KINDS = {
  {'simple', 'Прості', 'Simple', source = 'simple', group = function(amount)
    return stockGroup(amount, {Type = {proptraffic = 1}})
  end},
  {'full', 'Повні', 'Full', source = 'full', group = function(amount)
    return stockGroup(amount, {Type = {car = 1, truck = 0.6}, ['Config Type'] = {Police = 0, other = 1}})
  end},
  {'agent', 'Agent Traffic', 'Agent Traffic', source = 'Agent Traffic EU', group = function(amount)
    local file = '/vehicleGroups/agentTraffic/agent_traffic_eu.vehGroup.json'
    if not FS:fileExists(file) then return end
    local ok, g = pcall(jsonReadFile, file)
    if not (ok and g and g.data and #g.data > 0) then return end
    local group = {}
    for k = 1, amount do group[k] = deepcopy(g.data[math.random(#g.data)]) end
    return group
  end},
  -- parked in Kyiv each simple car is ~1.5 ms of the frame (16: 34 ms, 32: 62, 48: 95; traffic-07):
  -- real cars stay the near layer, a crowd needs cars without physics (docs/NATIVE_MODS.md)
  amounts = {{0, 'Вимк', 'Off'}, {4, '4', '4'}, {8, '8', '8'}, {16, '16', '16'}, {24, '24', '24'}},
  -- the flow's cars (flow.lua): no physics, no collision
  flow = {{0, 'Вимк', 'Off'}, {100, '100', '100'}, {200, '200', '200'}, {400, '400', '400'}},
  -- how many of them round the player are real cars one can hit (handoff.lua), ~1.5 ms each
  real = {{0, 'Вимк', 'Off'}, {4, '4', '4'}, {8, '8', '8'}, {12, '12', '12'}, {16, '16', '16'}}}
-- (pedestrians: a 0..1000 count and a switch, options 'walkers' and 'walkersOn')

local function navRead()
  local job = table.remove(S.navPending, 1)
  if not job then return end
  local ok, data = true, job.data
  if not data then ok, data = pcall(jsonReadFile, job.path) end
  if not ok or type(data) ~= 'table' or not data.segments then return end
  -- the tile's traffic lights {x, y} for the flow (flow.lua), while the tile is loaded
  S.navLights = S.navLights or {}
  local oldLights = S.navLights[job.key]
  local newLights = data.signals and #data.signals > 0 and data.signals or nil
  S.navLights[job.key] = newLights
  if oldLights or newLights then S.flowLightVersion = (S.flowLightVersion or 0) + 1 end
  -- the tile's dead ends (generator nav.dead), where the flow's cars may turn round
  S.navDead = S.navDead or {}
  S.navDead[job.key] = data.dead
  for _, s in ipairs(data.segments) do
    local seg = S.nav[s[1]]
    if not seg then
      local n = (#s - 7) / 3
      local mid = 8 + 3 * math.floor((n - 1) / 2)
      seg = {s = require('ge/extensions/e2r/navigation').simplify(s), tiles = {}, x = s[mid], y = s[mid + 1]}
      local box = {math.huge, math.huge, -math.huge, -math.huge}
      for k = 8, #seg.s - 2, 3 do
        local px, py = seg.s[k], seg.s[k + 1]
        box[1], box[2], box[3], box[4] = math.min(box[1], px), math.min(box[2], py), math.max(box[3], px), math.max(box[4], py)
      end
      seg.box, seg.names = box, data.names and data.names[s[1]]
      S.nav[s[1]] = seg
      S.navDirty = true
      S.navVersion = (S.navVersion or 0) + 1   -- location.lua re-indexes the junctions
    elseif s.walk and require('ge/extensions/e2r/navigation').mergeWalk(seg.s, s.walk) then
      -- the sidewalks of a road the first tile cut short: this tile knows more of it
      S.walkAt = S.now
    end
    seg.tiles[job.key] = true
  end
  -- the tile's paths, footways and driveways (generator WALK.lines) for the walkers, kept while a
  -- tile that has them is loaded, as the segments
  if data.walks then
    S.walks = S.walks or {}
    for _, s in ipairs(data.walks) do
      local wl = S.walks[s[1]]
      if not wl then
        wl = {s = s, tiles = {}, x = s[8], y = s[9]}
        S.walks[s[1]] = wl
        S.walkAt = S.now
      end
      wl.tiles[job.key] = true
    end
  end
end

-- The line of where the car is (location.lua): looked up four times a second, drawn every frame
-- from the strings it left. Off in the widget (settings/earthng.json).
function M.locationStep()
  if not M.location or S.locationOff or S.now < (S.locationAt or 0) then return end
  S.locationAt = S.now + .25
  local p, v = focus()
  if not p then return end
  local lat, lon = native.toGeo(p.x, p.y)
  S.location = S.location or M.location.new()
  S.locationEnv = S.locationEnv or {places = planetMap.settlements,
    near = function(name) return string.format(L('поблизу %s', 'near %s'), name) end,
    region = function()
      local country, descriptor = native.at(S.locationEnv.lat, S.locationEnv.lon)
      if country then
        S.locationRegion = descriptor and descriptor.section == true and (descriptor.title or descriptor.id) or nil
        S.locationCountry = planetMap.countryName(country.title, lang)
      end
      return S.locationRegion, S.locationCountry
    end}
  local env = S.locationEnv
  env.segments, env.lat, env.lon, env.lang, env.version = S.nav, lat, lon, lang, S.navVersion
  env.leftHand = native.keepsLeft and native.keepsLeft() or nil
  env.exitBlue = native.signFamily and native.signFamily().exitBlue or nil
  M.location.step(S.location, S.now, p.x, p.y, v and v.x or 0, v and v.y or 0, env)
end

-- The game's own minimap while driving (minimap.lua): its scale and road width are kept ours,
-- the index of the packs' points is built a short slice a frame (the open atlas takes a longer
-- one) and the points round the car are taken from it twice a second. Off the road, on the
-- picker or on another level the game's functions are back in their places.
function M.minimapStep()
  local mm = M.minimap
  if not mm then return end
  if S.state ~= 'driving' or not S.stream then
    if mm.active() then mm.restore(); mm.clear() end
    if M.navpanel and S.navpanelOn then M.navpanel.restore(); S.navpanelOn = nil end
    return
  end
  S.navpanelOn = true
  if S.now >= (S.minimapAt or 0) then
    S.minimapAt = S.now + 1   -- the game may have reloaded its modules
    mm.install()
    if M.navpanel then M.navpanel.install() end
  end
  local index = M.worldmap and M.worldmap.index
  local colour = rawget(_G, 'color')
  if not index or not M.pins or type(colour) ~= 'function' then return end
  local stats = index.stats()
  if stats.total == 0 or stats.done < stats.total then
    local slice = index.SLICE
    index.SLICE = .0012
    index.step()
    index.SLICE = slice
  end
  local p = focus()
  if not p then return end
  local env = S.minimapEnv
  if not env then
    env = {index = index, pins = M.pins, toGeo = native.toGeo, toLocal = native.localPoint,
      colour = function(r, g, b) return colour(r, g, b, 255) end}
    S.minimapEnv = env
  end
  local atlas = M.worldmap.state
  env.off, env.filterRev, env.tiles = atlas.off, atlas.filterRev, S.tiles
  mm.refresh(S.now, p.x, p.y, env)
end

-- the minimap's hook (ui/apps/minimap/minimap.lua): its texture is being drawn
function M.onDrawOnMinimap(td)
  local mm = M.minimap
  if not (mm and mm.active()) then return end
  local colour = rawget(_G, 'color')
  S.minimapDest = S.minimapDest or (type(colour) == 'function' and colour(51, 115, 242, 255)) or nil
  local dest = M.navigator and M.navigator.destination and M.navigator.destination() or nil
  mm.draw(td, rawget(_G, 'ui_apps_minimap_utils'), dest, S.minimapDest)
end

-- The roads driven (driven.lua): the piece under the car is looked at twice a second, the record
-- is settings/earthng_roads.tsv, written when it has something new, at most once a minute of a
-- drive and when the drive ends (M.drivenFlush).
LIMIT.ROADS_FILE = 'settings/earthng_roads.tsv'
function M.drivenRecord()
  local D = M.driven
  if not (D and D.new) then return nil end
  if not S.driven then
    S.driven = D.new()
    local ok, text = pcall(readFile, LIMIT.ROADS_FILE)
    if ok and type(text) == 'string' then D.load(S.driven, text) end
    S.drivenSaved = S.now
  end
  return S.driven
end
function M.drivenFlush()
  local t = S.driven
  if not (t and t.dirty) then return false end
  S.drivenSaved = S.now
  pcall(writeFile, LIMIT.ROADS_FILE, M.driven.save(t))
  return true
end
function M.drivenStep()
  if S.drivenOff or S.now < (S.drivenAt or 0) then return end
  S.drivenAt = S.now + .5
  local t = M.drivenRecord()
  local p, v = focus()
  if not (t and p and S.location and NATIVE and native.toGeo) then return end
  local speed = v and math.sqrt(v.x * v.x + v.y * v.y) or 0
  M.driven.step(t, S.location.under, p.x, p.y, speed, native.toGeo)
  if t.dirty and S.now - (S.drivenSaved or 0) > 60 then M.drivenFlush() end
end

-- The card of the point of interest by the car (poicard.lua): looked up four times a second over
-- the streamed tiles' records. The journal of found places is settings/earthng_journal.json; the
-- map sidecar's OSM facts join the card where the world map has indexed them already.
function M.poiStep()
  if not M.poicard or S.poiCardOff or S.now < (S.poiAt or 0) then return end
  S.poiAt = S.now + .25
  local p, v = focus()
  if not p then return end
  if not S.poi then
    S.poi = M.poicard.new()
    if FS:fileExists('/settings/earthng_journal.json') then
      local ok, data = pcall(jsonReadFile, '/settings/earthng_journal.json')
      M.poicard.load(S.poi, ok and data or nil)
    end
    S.poiEnv = {
      found = function(t) pcall(jsonWriteFile, 'settings/earthng_journal.json', M.poicard.save(t), true) end,
      details = function(rec)
        local index = M.worldmap and M.worldmap.index
        if not index then return nil end
        local ok, found = pcall(function()
          local lat, lon = native.toGeo(rec.x, rec.y)
          local e, i = index.find(lat, lon, rec.cat)
          return e and index.details(e, i) or nil
        end)
        return ok and found or nil
      end}
  end
  S.poiEnv.lang = lang
  M.poicard.step(S.poi, p.x, p.y, v and math.sqrt(v.x * v.x + v.y * v.y) or 0, S.tiles, S.poiEnv)
end

-- The actions at the place the car stands by (services.lua): fill the tank at a fuel station,
-- repair and change parts at a car repair. Looked up four times a second over the tiles' records.
function M.serviceStep()
  if not M.services or S.replayPose then return end
  -- (the car itself, not focus(): a free camera over another street is not a car at its pump)
  local veh = getPlayerVehicle(0)
  if not veh then return end
  -- its fastest since the step before: the game closes its prompts the moment a car passes
  -- 3 km/h, between two steps too
  local v = veh:getVelocity()
  local speed = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
  S.svcPeak = math.max(S.svcPeak or 0, speed)
  if S.now < (S.svcAt or 0) then return end
  S.svcAt = S.now + .25
  local p = veh:getPosition()
  if not S.svc then
    S.svc = M.services.new()
    S.svcEnv = {
      L = function(uk, en) return lang == 'en' and en or uk end,
      name = function(rec)
        local brand = rec.brand and M.brandStyles[rec.brand]
        local name = rec.label or (brand and brand[2]) or nil
        if name and lang == 'en' then
          local ok, translit = pcall(require, 'ge/extensions/e2r/translit')
          if ok and type(translit) == 'table' and translit.latin then name = translit.latin(name) end
        end
        return name
      end,
      -- for other mods: onEarthNGServiceEntered / Left / Used({kind, action, name, lat, lon})
      told = function(event, rec, kind, action)
        local lat, lon
        if native and native.toGeo then lat, lon = native.toGeo(rec.x, rec.y) end
        local info = {kind = kind, action = action, name = S.svcEnv.name(rec), lat = lat, lon = lon}
        extensions.hook(event == 'entered' and 'onEarthNGServiceEntered' or event == 'left' and 'onEarthNGServiceLeft'
          or 'onEarthNGServiceUsed', info)
      end}
  end
  S.svcEnv.now, S.svcEnv.off, S.svcEnv.play = S.now, S.servicesOff or S.bigMap or S.pickerOpen, S.uiPlay
  S.svcEnv.peak, S.svcPeak = S.svcPeak, 0
  M.services.step(S.svc, p.x, p.y, speed, S.tiles, S.svcEnv)
end
-- (the game's prompt card is drawn only on its play screen)
function M.onUIPlayStateChanged(enabled)
  S.uiPlay = enabled and true or false
end

local function trafficRunning()
  return gameplay_traffic and gameplay_traffic.getState and gameplay_traffic.getState() ~= 'off'
end

local function navBuild(now)
  local p = focus()
  if not p then return end
  local t = hptimer()
  local nodes, segs, count = {}, 0, 0
  local function node(id, x, y, z, r)
    local n = nodes[id]
    if not n then
      n = {pos = vec3(x, y, z), radius = r, links = {}}
      nodes[id] = n
      count = count + 1
    elseif r > n.radius then
      n.radius = r
    end
    return id
  end
  for id, wl in pairs(S.walks or {}) do
    local alive = false
    for key in pairs(wl.tiles) do
      if S.tiles[key] then alive = true else wl.tiles[key] = nil end
    end
    if not alive then S.walks[id] = nil end
  end
  for sid, seg in pairs(S.nav) do
    -- a segment whose every tile has gone goes too
    local alive = false
    for key in pairs(seg.tiles) do
      if S.tiles[key] then alive = true else seg.tiles[key] = nil end
    end
    if not alive then
      S.nav[sid] = nil
      S.navVersion = (S.navVersion or 0) + 1
    elseif (seg.x - p.x) ^ 2 + (seg.y - p.y) ^ 2 < NAV_R * NAV_R then
      local s = seg.s
      local a, b, lanes, speed, radius, drive = s[2], s[3], s[4], s[5], s[6], s[7]
      local n = (#s - 7) / 3
      local oneWay = not lanes:find('-', 1, true)
      local prev
      for k = 1, n do
        local o = 8 + 3 * (k - 1)
        local id = k == 1 and ('e2r_n' .. tostring(a)) or k == n and ('e2r_n' .. tostring(b)) or ('e2r_s' .. sid .. '_' .. k)
        -- never a self-link or a zero-length edge: the game's random route walk (graphpath
        -- getRandomPathG, traffic respawns) adds edge lengths and froze on a piece of graph without
        -- any. An inner knot on top of the last one is skipped; an end node always stays.
        local pp = prev and nodes[prev].pos
        local same = pp and (prev == id or (pp.x - s[o]) ^ 2 + (pp.y - s[o + 1]) ^ 2 < 1e-4)
        if same and k < n then goto knot end
        node(id, s[o], s[o + 1], s[o + 2], radius)
        if prev and not same then
          local data = {drivability = drive, oneWay = oneWay, lanes = lanes, speedLimit = speed,
                        inNode = prev, outNode = id, inPos = nodes[prev].pos, outPos = nodes[id].pos,
                        inRadius = nodes[prev].radius, outRadius = nodes[id].radius}
          nodes[prev].links[id] = data
          nodes[id].links[prev] = data
        end
        prev = id
        ::knot::
      end
      segs = segs + 1
    end
  end
  -- junction radii grew after their first links were made
  for _, n in pairs(nodes) do
    for lid, data in pairs(n.links) do
      data.inRadius, data.outRadius = nodes[data.inNode].radius, nodes[data.outNode].radius
    end
  end
  local tLua = t:stop()
  S.navDirty, S.navAt, S.navPos = false, S.now, {p.x, p.y}
  S.navStats = {nodes = count, segments = segs, ms = tLua, luaMs = tLua}
  -- The graph goes to the game in the next frame, then the traffic lights onto it and the stock
  -- minimap's tree, each in a frame of its own (navStep): the four in one were frames of 22-49 ms
  -- of Lua every 250 m of a drive (out/perf p16-vk, p17-vk; p19: Lua 2-7, map.reset 7-17 ms).
  -- now: the caller needs the graph in this frame (the traffic's setup).
  S.navFollow = {reset = nodes, signals = M.signals and {true, p.x, p.y} or nil, minimap = true}
  if now then LIMIT.navReset() end
end

-- map.reset with the graph navBuild made (S.navFollow.reset)
function LIMIT.navReset()
  local F = S.navFollow
  local nodes = F and F.reset
  if not nodes then return end
  F.reset = nil
  local t = hptimer()
  -- map.reset(custom) puts our table in map.nodes; the traffic extension keeps the old one
  -- (mapNodes, refreshed only on respawns) and indexed it every frame with our node names
  -- (traffic.lua:1252 "attempt to index a nil value", traffic-03). The old table keeps its place.
  local m = map.getMap()
  local keep = m.nodes
  local rules = map.getRoadRules and map.getRoadRules()
  if rules and native.keepsLeft then rules.rightHandDrive = native.keepsLeft() end
  map.reset(nodes)
  m = map.getMap()
  if keep and m.nodes ~= keep then
    table.clear(keep)
    for k, v in pairs(m.nodes) do keep[k] = v end
    m.nodes = keep
  end
  S.navSerial = m.buildSerial
  local n = S.navStats or {}
  n.resetMs = t:stop()
  n.ms = (n.luaMs or 0) + n.resetMs
  -- (the graph goes to every vehicle with an AI the next frames: map.lua mapData, mapmgr.setMap)
  LIMIT.did('nav')
  result.nav = n
end

local function navStep()
  -- a frame that put in a shape file or rebuilt the collision: the graph's work waits for the next
  -- (LIMIT.walkSkips frames in a row at most; a navBuild or its map.reset is 2-13 ms more)
  local did = S.frameDid
  if did and ((did.shape and LIMIT.shapeHeavy()) or did.collision) and (S.navWaits or 0) < LIMIT.walkSkips then
    S.navWaits = (S.navWaits or 0) + 1
    return
  end
  S.navWaits = 0
  -- what follows a rebuild (navBuild), a part a frame
  local F = S.navFollow
  if F then
    if F.reset then LIMIT.navReset(); return end
    local t = hptimer()
    if F.signals then
      local g = F.signals
      F.signals = nil
      -- onto the game's graph as it is now (map.reset left our nodes in the table it keeps), unless
      -- someone else has rebuilt it since: then navStep's own pass puts them on ours later
      local current = map.getMap()
      if M.signals and current.buildSerial == S.navSerial then
        M.signals.navgraph(current.nodes, S.nav, g[2], g[3], trafficRunning(), vec3)
        S.signalDirty, S.signalAt = false, S.now
      end
      if S.navStats then S.navStats.signalsMs = t:stop() end
      return
    end
    S.navFollow = nil
    -- BeamNG 0.38+ caches a separate spatial tree for its stock minimap. map.reset does not
    -- invalidate that tree. Do not load the app if it is disabled/absent on an older game.
    if ui_apps_minimap_roads and ui_apps_minimap_roads.reset then ui_apps_minimap_roads.reset() end
    if S.navStats then S.navStats.minimapMs = t:stop() end
    -- (each rebuild of a drive: s, its ms, Lua, map.reset, signals, minimap)
    if S.state == 'driving' and S.navStats then
      local n = S.navStats
      result.navLog = result.navLog or {}
      if #result.navLog < 40 then
        table.insert(result.navLog, {math.floor(S.now * 10) / 10, math.floor(n.ms * 10) / 10, math.floor(n.luaMs * 10) / 10,
          math.floor((n.resetMs or 0) * 10) / 10, math.floor((n.signalsMs or 0) * 10) / 10, math.floor(n.minimapMs * 10) / 10})
      end
    end
    return
  end
  if #S.navPending > 0 then navRead() end
  if not S.stream or not map or not map.getMap then return end
  -- someone else (an editor tool, a mission) rebuilt the graph from the empty level: ours again
  local current = map.getMap()
  local foreign = S.navSerial and current.buildSerial ~= S.navSerial
  local p = focus()
  local moved = p and (not S.navPos or (p.x - S.navPos[1]) ^ 2 + (p.y - S.navPos[2]) ^ 2 > NAV_MOVE * NAV_MOVE)
  -- New tiles must appear even while parked. Batch updates instead of resetting per tile.
  if foreign or moved or S.navDirty then
    if S.now - (S.navAt or -10) >= 2 then navBuild() end
    return
  end
  -- A late scene changes lights, not roads. Use only our current graph and let a pending
  -- road rebuild take precedence, so signals never attach to a stale or foreign graph.
  if S.signalDirty and p and M.signals and S.navSerial and current.buildSerial == S.navSerial
    and current.nodes and next(current.nodes) and S.now - (S.signalAt or -10) >= 2 then
    M.signals.navgraph(current.nodes, S.nav, p.x, p.y, trafficRunning(), vec3)
    S.signalDirty, S.signalAt = false, S.now
  end
end

local function setTraffic(amount, kind)
  if not gameplay_traffic then extensions.load('gameplay_traffic') end
  if not gameplay_traffic then S.lastError = L('gameplay_traffic недоступний', 'gameplay_traffic is not available'); return end
  S.trafficAmount = amount
  S.trafficKind = kind or S.trafficKind or 'simple'
  if amount == 0 then
    S.trafficWanted = nil
    gameplay_traffic.deleteVehicles()
    return
  end
  S.trafficWanted = true
  navBuild(true)
  if not next(map.getMap().nodes or {}) then
    S.lastError = L('Трафік: доріг поруч ще немає', 'Traffic: no roads nearby yet')
    return
  end
  local options = {}
  for _, k in ipairs(TRAFFIC_KINDS) do
    if k[1] == S.trafficKind then options.vehGroup = k.group(amount); S.trafficSource = k.source end
  end
  -- full, or the chosen kind is not installed: the game's own group
  if not options.vehGroup then S.trafficSource = 'game cars' end
  result.trafficSource = S.trafficSource
  result.trafficKind = S.trafficKind
  gameplay_traffic.setupTraffic(amount, options)
end

-- The flow (flow.lua): hundreds of cars without physics on the graph of the tiles (S.nav), one
-- copy each in a DynamicShapeBatch of its body (shapebatch.lua; a TSStatic each where the game has
-- no batches), in a group outside the MissionGroup (no collision). Round the player's car the
-- nearest of them are real simple_traffic cars (handoff.lua), so the cars one can hit are real.
-- The player's car, those real cars and the game's AI traffic are the flow's obstacles.
-- the game side of the hand-off (handoff.gameApi) with the game's simple cars by the flow's bodies
function M.flowApi()
  local fs, hs = M.flowSim, M.handoffSim
  -- the game's simple cars, picked once (a group scans every config) and sorted by the flow's
  -- bodies, so a flow sedan becomes a real sedan; a body the group lacks takes stock configs
  local t = hptimer()
  local byBody, k = hs.byBody(TRAFFIC_KINDS[1].group(48)), {}
  local api = hs.gameApi(fs.PAINT_RGB, function(body)
    body = body or 1
    k[body] = (k[body] or 0) + 1
    local list = byBody[body]
    if list and #list > 0 then return list[(k[body] - 1) % #list + 1] end
    local stock = hs.STOCK[body] or hs.STOCK[1]
    return {model = 'simple_traffic', config = stock[(k[body] - 1) % #stock + 1]}
  end)
  api.ms.group = t:stop()
  return api
end

-- The pool of real cars a car at a time while a landing loads (the states before the drive), when
-- the flow will come with the drive: twelve spawns at the touch-down were ~5 s of one frame, the
-- first thing the player saw of the place.
function M.flowPoolWarm()
  local hs = M.handoffSim
  if (S.flowSaved or 0) <= 0 or (S.flowReal or hs.SIZE) <= 0 or S.flow then return end
  local P = S.flowPool
  if not P then
    P = {H = hs.new{bodies = M.flowSim.BODY_SHARE, size = S.flowReal or hs.SIZE}, api = M.flowApi()}
    S.flowPool = P
  end
  P.H.size = S.flowReal or hs.SIZE
  if #P.H.pool < hs.target(P.H) and S.now - (P.at or -1e9) > .3 then
    local veh = getPlayerVehicle(0)
    local q = veh and veh:getPosition() or focus()
    if q then hs.prewarmOne(P.H, P.api, q.x, q.y) end
    P.at = S.now
    -- (a spawn takes the player into the new car unless told not to; be sure of it)
    if veh and getPlayerVehicle(0) ~= veh then pcall(function() be:enterVehicle(0, veh) end) end
  end
end

-- M.flowSet(n [, park]): n flow cars (0: none). park: the pool of real cars is kept, parked, for
-- the next drive (a landing) instead of deleted (the setting's Off).
function M.flowSet(n, park)
  local fs, hs = M.flowSim, M.handoffSim
  if n > 0 and not S.flow then
    -- the side of the road is the generator's (ROADS.keepsLeft), as for the navgraph and the signs
    local F = fs.new{leftHand = native.keepsLeft and native.keepsLeft() or false, seed = math.floor(S.now * 1000) % 100000 + 1,
      paints = fs.SHARE, bodies = fs.BODY_SHARE}
    local shapes = {}
    for b, body in ipairs(fs.BODIES) do
      shapes[b] = {}
      for k, paint in ipairs(fs.PAINTS) do shapes[b][k] = '/levels/e2r_world/art/flow/car_' .. body .. '_' .. paint .. '.dae' end
    end
    -- the batches' shapes: one a body, painted per copy (flow.lua batchView)
    shapes.paintable = {}
    for b, body in ipairs(fs.BODIES) do shapes.paintable[b] = '/levels/e2r_world/art/flow/car_' .. body .. '_paint.dae' end
    -- the fal models of each body in place of the drawn one (a body without a model keeps it)
    local models = M.trafficModels()
    shapes.far = {}
    for _, car in ipairs(models and models.cars or {}) do
      local b = car.body
      if shapes.paintable[b] and FS:fileExists(car.shape) then
        if type(shapes.paintable[b]) ~= 'table' then
          -- the drawn car of the body stays as its far shape (flow.lua FAR_IN)
          shapes.far[b] = shapes.paintable[b]
          shapes.paintable[b] = {}
        end
        table.insert(shapes.paintable[b], car.shape)
      end
    end
    -- the pool a landing kept or filled ahead of the drive (flowPoolWarm), else a new one
    local kept = S.flowPool
    S.flowPool = nil
    local api = kept and kept.api or M.flowApi()
    local H = kept and kept.H or hs.new{bodies = fs.BODY_SHARE, size = S.flowReal or hs.SIZE}
    H.size = S.flowReal or hs.SIZE
    local group = tileGroup('E2R_flow', true)
    local sb = M.shapeBatch
    local batches = M.useBatches and sb.available() and sb.new(group) or nil
    S.flow = {F = F, V = fs.view(F, shapes, group, batches), H = H, api = api, batches = batches}
    local veh = getPlayerVehicle(0)
    local q = veh and veh:getPosition() or focus()
    if q then hs.prewarm(S.flow.H, api, q.x, q.y) end
  end
  if S.flow then fs.setTarget(S.flow.F, n) end
  if n == 0 and S.flow then
    if park then
      hs.park(S.flow.H, S.flow.api)
      S.flowPool = {H = S.flow.H, api = S.flow.api}
    else
      hs.clear(S.flow.H, S.flow.api)
    end
    dropGroup('E2R_flow')
    S.flow = nil
  elseif n == 0 and S.flowPool and not park then
    -- switched off while its pool waited parked: the cars go
    hs.clear(S.flowPool.H, S.flowPool.api)
    S.flowPool = nil
  end
  result.flowTarget = n
end

-- the real cars round the player: a bigger pool is spawned now (one wait, ~0.5 s a car), a
-- smaller one hands its extra cars back to the flow (handoff.lua)
function M.flowReal(n)
  S.flowReal = n
  local fl = S.flow
  if fl then
    fl.H.size = n
    local veh = getPlayerVehicle(0)
    local q = veh and veh:getPosition() or focus()
    if q and #fl.H.pool < M.handoffSim.target(fl.H) then M.handoffSim.prewarm(fl.H, fl.api, q.x, q.y) end
  end
  result.flowReal = n
end

-- The cars the player asked for (S.flowSaved, S.trafficSaved: the widget and the registry set
-- them, settings/earthng.json keeps them) come back with every drive, as the walkers do: a
-- landing clears the traffic of the place left, and before the first one there is no road to
-- put a car on. Each start is on its own: one that fails leaves the other and the landing alone.
function M.trafficResume()
  if (S.flowSaved or 0) > 0 and not S.flow then
    local ok, err = pcall(M.flowSet, S.flowSaved)
    if not ok then log('E', logTag, 'the saved flow did not start: ' .. tostring(err)) end
  end
  if (S.trafficSaved or 0) > 0 and not trafficRunning() then
    local ok, err = pcall(setTraffic, S.trafficSaved, S.trafficKind)
    if not ok then log('E', logTag, 'the saved traffic did not start: ' .. tostring(err)) end
  end
end

-- a choice made outside the registry (the widget's buttons) is written to the settings file too
function M.wishKeep()
  local o = M.options
  if o and o.flush then o.dirty = true; o.flush() end
end

-- Is an automation file a request of this moment? test_world.py stamps what it writes with the
-- clock; a file without a stamp, or one older than TEST_FILE_AGE, was left by an earlier run.
M.TEST_FILE_AGE = 3600
function M.testFresh(found, now)
  if type(found) ~= 'table' then return false end
  local stamp = tonumber(found.stamp)
  if not stamp then return false end
  local age = now - stamp
  return age > -120 and age < M.TEST_FILE_AGE
end

function M.batchStats(r, B)
  if not B then r.batches = nil; return end
  local rb = r.batches or {}
  r.batches, rb.objects, rb.live, rb.resizes, rb.finalMs, rb.finalMax, rb.waits =
    rb, B.objects, B.live, B.resizes, B.finalMs, B.finalMax, B.waits
  -- the copies that are a TSStatic each (they cast shadows): made and shown
  rb.solidObjects, rb.solidLive = B.solidObjects, B.solidLive
end

-- the next obstacle of the flow's list (fl.obs), in a record of fl.obsPool; returns the new count
function LIMIT.obstacle(fl, n, x, y, vx, vy)
  n = n + 1
  local o = fl.obsPool[n]
  if not o then o = {}; fl.obsPool[n] = o end
  o.x, o.y, o.vx, o.vy = x, y, vx, vy
  fl.obs[n] = o
  return n
end

-- The models made with fal (earthng/traffic_art.py), when the planet has them:
-- {cars = {{name, body, shape}}, peds = {{name, look, shapes = {walk0.., stand, sit, far}}}}; nil
-- in a planet built without them (the drawn shapes of flow_art.py and people_art.py then).
function M.trafficModels()
  if S.trafficModels == nil then
    local path = '/levels/e2r_world/art/traffic_models.json'
    local ok, data = pcall(function() return FS:fileExists(path) and jsonReadFile(path) or nil end)
    S.trafficModels = ok and type(data) == 'table' and data or false
  end
  return S.trafficModels or nil
end

function M.flowStep()
  local fs, fl = M.flowSim, S.flow
  local p = focus()
  if not p then return end
  local t = hptimer()
  local kb0 = collectgarbage('count')
  -- the graph follows navBuild (new tiles, 250 m of driving)
  local sceneChanged = fl.lightVersion ~= (S.flowLightVersion or 0)
  if fl.syncAt ~= S.navAt or (sceneChanged and S.now - (fl.lightAt or -10) >= 1) then
    fl.syncAt = S.navAt
    fl.lightVersion, fl.lightAt = S.flowLightVersion or 0, S.now
    local lights, sceneLights = {}, {}
    for key, list in pairs(S.navLights or {}) do
      if S.tiles[key] then
        for _, q in ipairs(list) do lights[#lights + 1] = q end
      else
        S.navLights[key] = nil
      end
    end
    for _, tile in pairs(S.tiles) do
      for _, light in ipairs(tile.flowLights or {}) do sceneLights[#sceneLights + 1] = light end
    end
    -- the loaded tiles' dead ends: a lone end elsewhere is the edge of the graph (flow.lua F.dead)
    local dead = {}
    for key, list in pairs(S.navDead or {}) do
      if S.tiles[key] then
        for _, id in ipairs(list) do dead[tostring(id)] = true end
      else
        S.navDead[key] = nil
      end
    end
    fl.F.dead = dead
    fs.sync(fl.F, S.nav, p.x, p.y, lights, sceneLights)
    fl.syncMs = t:stopAndReset()
  end
  -- the obstacles, in records kept from frame to frame (LIMIT.obstacle): a table an obstacle a
  -- frame, and the list of the pool's ids made again every frame, were the collector's work
  local obs, n = fl.obs, 0
  if not obs then obs = {}; fl.obs, fl.obsPool = obs, {} end
  local veh = getPlayerVehicle(0)
  local car = veh and veh:getPosition()
  local pv, phx, phy
  if veh then
    pv = veh:getVelocity()
    n = LIMIT.obstacle(fl, n, car.x, car.y, pv.x, pv.y)
    local d = veh:getDirectionVector()
    local h = math.sqrt(d.x * d.x + d.y * d.y)
    if h > 1e-6 then phx, phy = d.x / h, d.y / h end
  end
  local api = fl.api
  for _, e in ipairs(fl.H.pool) do
    if e.active and api.alive(e.id) then
      local x, y, vx, vy = api.pose(e.id)
      n = LIMIT.obstacle(fl, n, x, y, vx, vy)
    end
  end
  -- pedestrians crossing a road (walkers.lua): the flow's cars stop for them
  if S.walk then
    local onRoad = S.walk.W.onRoad
    for k = 1, S.walk.W.onRoadN or 0 do
      local w = onRoad[k]
      if w then n = LIMIT.obstacle(fl, n, w.x, w.y, 0, 0) end
    end
  end
  -- every other physical car in the level: the game's traffic, a second car the player spawned,
  -- police in a pursuit. Only the game's traffic used to count, so the flow drove through the rest.
  if fl.mineN ~= #fl.H.pool then
    fl.mine, fl.mineN = {}, #fl.H.pool
    for _, e in ipairs(fl.H.pool) do fl.mine[e.id] = true end
  end
  local mine, mainId = fl.mine, veh and veh:getID()
  for i = 0, be:getObjectCount() - 1 do
    local o = be:getObject(i)
    local id = o and o:getID()
    if id and not mine[id] and id ~= mainId and be:getObjectActive(id) and not (M.workers and M.workers.is(id)) then
      local q, v = o:getPosition(), o:getVelocity()
      n = LIMIT.obstacle(fl, n, q.x, q.y, v.x, v.y)
    end
  end
  for k = #obs, n + 1, -1 do obs[k] = nil end
  -- the simulation's time, as the physics cars round them: paused or in slow motion the flow
  -- used to drive on at full speed through the real cars standing still
  fs.step(fl.F, S.dtSim or S.dt or 1 / 60, p.x, p.y, obs, S.now, M.signals and M.signals.current)
  -- the swap follows the player's car, not a free camera: the cars one can hit are round it.
  -- A replay (test_world --replay) has no car that drives: the swap follows its pose, so a replay
  -- carries the real cars' physics along a route that is the same in every run.
  if S.replayPose then car, pv, phx, phy = S.replayPose.p, S.replayPose.v, nil, nil end
  if car then M.handoffSim.step(fl.H, fs, fl.F, car.x, car.y, S.now, fl.api, pv.x, pv.y, phx, phy) end
  fl.simMs = t:stopAndReset()
  if not fl.ground then
    -- the ground under a car: one vec3 filled again (no garbage per read)
    local at = vec3(0, 0, 0)
    fl.ground = function(x, y, z)
      at.x, at.y, at.z = x, y, z + 2
      local h = be:getSurfaceHeightBelow(at)
      if h and h > -1e6 then return h end
    end
  end
  fl.moved = fs.draw(fl.F, fl.V, p.x, p.y, fl.ground)
  fl.drawMs = t:stop()
  local r = result.flow or {}
  result.flow = r
  r.cars, r.links, r.simMs, r.drawMs, r.syncMs = fl.F.count, fl.F.linkList and #fl.F.linkList or 0, fl.simMs, fl.drawMs, fl.syncMs
  -- drawn as copies in batches (shapebatch.lua): batches, copies shown, doublings, finalizeShape
  -- ms (all, the longest), copies that waited a frame for their batch; nil: TSStatics
  M.batchStats(r, fl.batches)
  r.simMax, r.drawMax = math.max(r.simMax or 0, fl.simMs), math.max(r.drawMax or 0, fl.drawMs)
  r.syncMax = math.max(r.syncMax or 0, fl.syncMs or 0)
  -- the means of a drive: ms of the simulation and of the drawing a frame, Lua garbage a frame
  -- (a collection inside the step reads as less: a floor, not a ceiling)
  r.steps, r.simSum, r.drawSum = (r.steps or 0) + 1, (r.simSum or 0) + fl.simMs, (r.drawSum or 0) + fl.drawMs
  r.kbSum = (r.kbSum or 0) + math.max(0, collectgarbage('count') - kb0)
  r.stats = fl.F.stats
  r.real, r.pool, r.handoff, r.handoffMs = M.handoffSim.activeCount(fl.H), #fl.H.pool, fl.H.stats, fl.api.ms
  r.handoffSpawns = fl.api.spawns
  r.crossings, r.lights, r.atRed = fl.F.crossings or 0, fl.F.lights and #fl.F.lights or 0, fl.F.atRed or 0
  -- once a second the shapes as drawn against their lanes (flow.poseCheck)
  if test and S.now - (fl.poseAt or -1) >= 1 then
    fl.poseAt = S.now
    local ok, yawErr, noseErr, n = pcall(fs.poseCheck, fl.F, fl.V, 40)
    if ok and n > 0 then
      r.poseErr = r.poseErr or {yaw = 0, nose = 0, cars = 0}
      r.poseErr.yaw, r.poseErr.nose = math.max(r.poseErr.yaw, yawErr), math.max(r.poseErr.nose, noseErr)
      r.poseErr.cars = r.poseErr.cars + n
    elseif not ok then
      r.poseErr = {error = tostring(yawErr)}
    end
  end
end

-- Pedestrians (walkers.lua) on the sidewalks of the same graph, drawn as static pose shapes in a
-- group outside the MissionGroup. A vehicle with physics about to touch one (the player's car, the
-- real cars of the hand-off, the game's traffic) meets a physical body in its place (pedhit.lua).
-- The walkers' shapes: the walk poses, then the one waiting at the kerb or a place to stop, then
-- the seated one (walkers.SHAPES, walkers.view); with blood, the blood stains' too. The landing
-- warms them when walkers will come with the drive: a shape's first TSStatic costs ~12 ms, and a
-- walker's first posed set (then nine at once) was a 110 ms frame in every drive with walkers
-- (polish-01..03).
function M.peopleShapes(blood)
  local ws, dir = M.walkSim, '/levels/e2r_world/art/people/'
  local shapes = {}
  for k = 0, ws.POSES - 1 do shapes[k + 1] = dir .. 'ped_walk' .. k .. '.dae' end
  shapes[ws.POSES + 1] = dir .. 'ped_stand.dae'
  shapes[ws.POSES + 2] = dir .. 'ped_sit.dae'
  if blood then shapes[#shapes + 1] = dir .. 'blood_splat.dae'; shapes[#shapes + 1] = dir .. 'blood_spray.dae' end
  return shapes
end

-- M.walkersSet(n [, now]): n walkers asked, clamped to 0..walkers.MAX (1000). Cheap to call every
-- frame of a slider drag: the count changes in place and the shapes follow a few a frame. 0 hides
-- every walker at once and releases the objects, the group and the body pool 2 s later unless a
-- count comes back (now: at once). Asked before the drive (the menu, a landing), the count is kept
-- and the walkers come with the drive. M.walkersGet() -> asked, walking, room (see walkers.counts).
function M.walkersSet(n, now)
  local ws, ph, wk = M.walkSim, M.pedHit, S.walk
  n = math.max(0, math.min(ws.MAX, math.floor(tonumber(n) or 0)))
  result.walkTarget = n
  if n == 0 then
    if not wk then return end
    if now or wk.parked or S.state ~= 'driving' then
      if wk.V then ws.clear(wk.W, wk.V) end
      -- the body pool stays, parked (inactive: no cost): spawning it again is ~0.25 s a body in
      -- one frame, a 1.5 s stall each time pedestrians come back on (verify-01)
      if wk.P then ph.parkAll(wk.P, wk.api); S.walkPool = {P = wk.P, api = wk.api} end
      M.walkBloodClear(wk)
      dropGroup('E2R_walkers')
      S.walk = nil
    else
      ws.setTarget(wk.W, 0)
      wk.zeroAt = wk.zeroAt or S.now
    end
    return
  end
  if not wk then
    wk = {W = ws.new{seed = math.floor(S.now * 1000) % 100000 + 7}, parked = true, boxes = {}, H = {}}
    S.walk = wk
  end
  wk.zeroAt = nil
  ws.setTarget(wk.W, n)
  if not (wk.parked and S.state == 'driving') then return end
  -- one copy a walker in DynamicShapeBatch objects where the game has them (shapebatch.lua), else
  -- a TSStatic each (BeamNG 0.39)
  local group, sb = tileGroup('E2R_walkers', true), M.shapeBatch
  wk.batches = M.useBatches and sb.available() and sb.new(group) or nil
  wk.V, wk.parked, wk.syncAt = ws.view(wk.W, M.peopleShapes(), group, wk.batches), nil, nil
  -- the fal people (batches only: a copy has one colour, and theirs is in their own map); the
  -- body that takes a struck walker's place is painted in its figure's colours (ws.CHARS)
  local models = wk.batches and M.trafficModels()
  ws.CHARS = models and models.peds and #models.peds > 0 and models.peds or nil
  wk.V.chars = ws.CHARS
  if not wk.ground then
    -- the ground under a walker: one vec3 filled again (no garbage per read)
    local at = vec3(0, 0, 0)
    wk.timer = hptimer()
    wk.ground = function(x, y, z)
      at.x, at.y, at.z = x, y, z + 2
      local h = be:getSurfaceHeightBelow(at)
      if h and h > -1e6 then return h end
    end
  end
  if not wk.P and S.walkPool then   -- the pool parked when the count went to 0
    wk.api, wk.P, S.walkPool = S.walkPool.api, S.walkPool.P, nil
  end
  if not wk.P then
    wk.api, wk.P = ph.gameApi(ws), ph.new{size = S.walkBodies or ph.SIZE}
    M.walkBloodBind(wk)
    local veh = getPlayerVehicle(0)
    local q = veh and veh:getPosition() or focus()
    -- a few bodies now so the first hit works; more on demand near a stop (SIZE=24 at once would hitch ~5 s)
    local t = hptimer()
    if q then
      for _ = 1, math.min(wk.P.size, math.max(4, wk.api.figures())) do
        if not ph.prewarmOne(wk.P, wk.api, q.x, q.y) then break end
      end
    end
    wk.spawnMs = t:stop()
    if veh and getPlayerVehicle(0) ~= veh then pcall(function() be:enterVehicle(0, veh) end) end
  elseif wk.api and not wk.api.splat then
    M.walkBloodBind(wk)
  end
end

-- The pool of bodies a body at a time while a landing loads, when walkers will come with the
-- drive: a body of every figure (pedhit.prewarmOne takes them in turn), so the first walker struck
-- is itself a moment later and not another figure's body. Eight spawns at the touch-down would
-- be ~2 s of one frame (0.23 s each with the figure's mesh).
function M.walkPoolWarm()
  local ws, ph, wk = M.walkSim, M.pedHit, S.walk
  if not wk or not wk.parked or wk.P or (wk.W.target or 0) <= 0 then return end
  local pool = S.walkPool
  if not pool then
    -- (the figures are known to the walkers from their view on; the pool comes before it)
    local models = M.useBatches and M.shapeBatch.available() and M.trafficModels()
    ws.CHARS = models and models.peds and #models.peds > 0 and models.peds or nil
    pool = {api = ph.gameApi(ws), P = ph.new{size = S.walkBodies or ph.SIZE}}
    S.walkPool = pool
  end
  -- (new bodies run once switched on, then park: pedhit WARM_T)
  ph.settleWarm(pool.P, pool.api, S.now)
  if #pool.P.pool < math.min(pool.P.size, math.max(4, pool.api.figures())) and S.now - (pool.at or -1e9) > .3 then
    local veh = getPlayerVehicle(0)
    local q = veh and veh:getPosition() or focus()
    if q then ph.prewarmOne(pool.P, pool.api, q.x, q.y) end
    pool.at = S.now
    if veh and getPlayerVehicle(0) ~= veh then pcall(function() be:enterVehicle(0, veh) end) end
  end
end

function M.walkersGet()
  if not S.walk then return 0, 0, 0 end
  return M.walkSim.counts(S.walk.W)
end

-- Blood stains of pedhit hits (api.splat): flat alpha-tested TSStatic quads of people_art, blood_splat
-- (a round stain) and blood_spray (thrown along its +x). A hit leaves a stain where it struck, a spray
-- or two further along the car's way, one on a wall, pole or fence ahead within 4 m, and one on the
-- car; a body come to rest bleeds a pool that spreads for a few seconds (pedhit, kind 'pool'). Ground
-- and wall stains lie on the surface a ray finds, tilted to its normal, and stay BLOOD.ttl s, until
-- the player is BLOOD.farR m away, or until the oldest go past BLOOD.max. A car stain hangs on three
-- of the car's nodes, the top of its body where it struck (bumper, hood, windscreen), so it moves,
-- tilts and dents with the car; it goes when the car is reset (M.onVehicleResetted) or gone.
-- With the stains of earthng/blood_art.py (blood.json in the people art: impact, spray, pool,
-- smear, drops, run) the ground's stains are the engine's dynamic decals, as its ground markers
-- are: blended into the road with a soft edge, lit and shaded as the road is, lying on kerbs and
-- slopes, and not drawn over a car that stands on one (BLOOD.stain; they are handed to the engine
-- again every frame, those within BLOOD.decR m). A hit throws more and longer sprays the faster
-- the car was, a struck body that slides on leaves smears along its way (kind 'trail'), its pool
-- spreads, and all of it darkens as it dries (BLOOD.dry s). A dynamic decal does not lie on a
-- vehicle or a wall (blood-07): there the stains stay cut-out quads, and a car gets several small
-- ones round where it struck instead of one large one that stood off its curves.
-- one table, not locals: the main chunk is at LuaJIT's 200 locals
local BLOOD = {dir = '/levels/e2r_world/art/people/', max = 96, ttl = 1200, carTtl = 900, farR = 1500,
  carMax = 10, lift = .025, carLift = .06, maxDec = 200, decR = 170, decDepth = 3, dry = 200, tint = .4}

-- the stains by kind, read once; false without them (the two drawn quads of people_art then)
function BLOOD.load()
  if BLOOD.art ~= nil then return BLOOD.art end
  local art = false
  local data = jsonReadFile and jsonReadFile(BLOOD.dir .. 'blood.json')
  if data and data.stains and #data.stains > 0 and Engine and Engine.Render and Engine.Render.DynamicDecalMgr then
    art = {}
    for _, s in ipairs(data.stains) do
      local list = art[s.kind]
      if not list then list = {}; art[s.kind] = list end
      list[#list + 1] = {kind = s.kind, texture = s.texture, shape = s.shape, box = s.box or {1, 1}}
    end
    if not art.impact then art = false end
  end
  BLOOD.art = art
  return art
end

function BLOOD.pick(kind, other)
  local art = BLOOD.art
  local list = art[kind] or art[other or 'impact'] or art.impact
  return list[math.random(#list)]
end

-- A stain on the ground: the picture st, its middle at (x, y, z), its +x along (dx, dy), len m
-- long as seen (the picture's square is larger by what the stain leaves empty of it). grow: it
-- spreads from a third of its size (a pool).
function BLOOD.stain(B, st, x, y, z, dx, dy, len, grow)
  if B.nd >= BLOOD.maxDec then
    table.remove(B.dec, 1)
    B.nd = B.nd - 1
  end
  local l = math.sqrt(dx * dx + dy * dy)
  if l < 1e-6 then dx, dy, l = 1, 0, 1 end
  dx, dy = dx / l, dy / l
  local side = len / math.max(st.box[1], .3)
  local k = grow and .3 or 1
  -- the decal's forward is the picture's up: its +x is that turned a quarter to the right
  local s = {x = x, y = y, at = S.now, grow = grow and S.now or nil, side = side, kind = st.kind,
    -- (the picture's own colours in full sun read as red paint: blood-08. BLOOD.tint takes them down)
    d = {texture = st.texture, position = vec3(x, y, z), forwardVec = vec3(-dy, dx, 0),
      color = ColorF(BLOOD.tint, BLOOD.tint, BLOOD.tint, 1),
      scale = vec3(side * k, side * k, BLOOD.decDepth), fadeStart = BLOOD.decR, fadeEnd = BLOOD.decR + 30}}
  B.nd = B.nd + 1
  B.dec[B.nd] = s
  B.actAt = nil
  return s
end

-- every frame: the stains near the player handed to the engine; twice a second the list of them
-- is made again, the old and far ones go and the rest dry a shade
function BLOOD.decals(B, px, py)
  if B.nd == 0 then return end
  if not B.actAt or S.now - B.actAt > .5 then
    B.actAt = S.now
    local act, n, r2, far2 = B.act, 0, (BLOOD.decR + 30) ^ 2, BLOOD.farR * BLOOD.farR
    -- A dynamic decal is drawn in its own colour whatever lights it (a pool glowed red in a black
    -- street, blood-09): its colour follows the day, in ten steps, down to a tenth by night.
    local light = 10
    pcall(function()
      local tod = core_environment.getTimeOfDay().time      -- 0 noon, .5 midnight
      local night = math.min(tod, 1 - tod)                   -- 0 noon .. .5 midnight
      light = math.floor(math.max(0, math.min(1, (.285 - night) / .07)) * 10 + .5)
    end)
    local keep, kn = B.dec, 0
    for i = 1, B.nd do
      local s = keep[i]
      local d2 = px and (s.x - px) ^ 2 + (s.y - py) ^ 2 or 0
      if S.now - s.at < BLOOD.ttl and d2 < far2 then
        kn = kn + 1
        keep[kn] = s
        if d2 < r2 then n = n + 1; act[n] = s.d end
        -- drying: darker and browner, in eight steps; and the daylight (a new colour only at a step)
        local step = math.min(8, math.floor((S.now - s.at) / BLOOD.dry * 8)) + light * 16
        if step ~= s.step then
          s.step = step
          local t = step % 16 / 8
          local k = BLOOD.tint * (.1 + .9 * light / 10)
          s.d.color = ColorF(k * (1 - .42 * t), k * (1 - .5 * t), k * (1 - .45 * t), 1)
        end
      end
    end
    for i = kn + 1, B.nd do keep[i] = nil end
    for i = n + 1, B.na do act[i] = nil end
    B.nd, B.na = kn, n
  end
  for i = 1, B.nd do
    local s = B.dec[i]
    if s.grow then
      -- a pool spreads over 10 s, fast at first
      local t = math.min(1, (S.now - s.grow) / 10)
      local k = .3 + .7 * (1 - (1 - t) * (1 - t))
      s.d.scale = vec3(s.side * k, s.side * k, BLOOD.decDepth)
      if t >= 1 then s.grow = nil end
    end
  end
  if B.na > 0 then Engine.Render.DynamicDecalMgr.addDecals(B.act, B.na) end
end

function BLOOD.take(B, shape)
  local pool = B.pool[shape]
  if not pool then pool = {}; B.pool[shape] = pool end
  local obj = pool[#pool]
  if obj then
    pool[#pool] = nil
    obj:setHidden(false)
    return obj
  end
  obj = createObject('TSStatic')
  obj:setField('shapeName', 0, BLOOD.dir .. shape .. '.dae')
  obj:setField('collisionType', 0, 'None')
  obj:setField('decalType', 0, 'None')
  obj.useInstanceRenderData = true
  obj.canSave = false
  obj:registerObject('')
  local g = scenetree.findObject('E2R_blood') or tileGroup('E2R_blood', true)
  g:addObject(obj)
  return obj
end

function BLOOD.drop(B, s)
  local obj = s and s.obj
  if not obj then return end
  s.obj = nil
  local pool = B.pool[s.shape]
  if not pool then pool = {}; B.pool[s.shape] = pool end
  if #pool < 16 then
    pcall(function() obj:setHidden(true) end)
    pool[#pool + 1] = obj
  else
    pcall(function() obj:delete() end)
  end
end

-- the stain's frame: its z along the normal n, its x along the hint t laid into the surface
function BLOOD.pose(s, px, py, pz, nx, ny, nz, tx, ty, tz)
  local d = tx * nx + ty * ny + tz * nz
  tx, ty, tz = tx - nx * d, ty - ny * d, tz - nz * d
  local l = math.sqrt(tx * tx + ty * ty + tz * tz)
  if l < 1e-3 then
    -- the hint along the normal: any tangent
    if math.abs(nz) < .9 then tx, ty, tz = -ny, nx, 0 else tx, ty, tz = 1, 0, 0 end
    d = tx * nx + ty * ny + tz * nz
    tx, ty, tz = tx - nx * d, ty - ny * d, tz - nz * d
    l = math.sqrt(tx * tx + ty * ty + tz * tz)
  end
  tx, ty, tz = tx / l, ty / l, tz / l
  -- quatFromDir puts y along its first vector and z towards the second: y = n x t
  local q = quatFromDir(vec3(ny * tz - nz * ty, nz * tx - nx * tz, nx * ty - ny * tx), vec3(nx, ny, nz))
  local lift = s.lift or BLOOD.lift
  pcall(s.obj.setPosRot, s.obj, px + nx * lift, py + ny * lift, pz + nz * lift, q.x, q.y, q.z, q.w)
end

-- the first static surface on a ray (roads, buildings, poles, terrain): point and normal, or nil;
-- a vehicle in the way (a lying body, a car) is no surface for a stain
function BLOOD.surface(x, y, z, dx, dy, dz, len)
  if not (Engine and Engine.castRay) then return end
  local ok, hit = pcall(Engine.castRay, vec3(x, y, z), vec3(x + dx * len, y + dy * len, z + dz * len), true, false)
  if not ok or type(hit) ~= 'table' or not hit.pt then return end
  local o = hit.obj
  if o then
    local okC, cls = pcall(function() return o:getClassName() end)
    if okC and cls == 'BeamNGVehicle' then return end
  end
  local p, n = hit.pt, hit.norm
  if not n then return p.x, p.y, p.z, 0, 0, 1 end
  return p.x, p.y, p.z, n.x, n.y, n.z
end

-- a wall, pole or fence on a level ray: static collision (castRayStatic, as knock's fliers; the
-- generated buildings answer it, Engine.castRay found only trees, blood-03). Taken upright: its
-- normal level, from two more rays 0.4 m to either side (window sills and recesses tipped a normal
-- from a ray above, blood-05); point and normal, or nil
function BLOOD.wall(x, y, z, dx, dy, len)
  if not castRayStatic then return end
  local dir = vec3(dx, dy, 0)
  local function dist(ox, oy)
    local ok, d = pcall(castRayStatic, vec3(ox, oy, z), dir, len + .6)
    if ok and type(d) == 'number' and d < len + .6 then return d end
  end
  local d0 = dist(x, y)
  if not d0 or d0 > len then return end
  local sx, sy = -dy * .4, dx * .4
  local dl, dr = dist(x - sx, y - sy), dist(x + sx, y + sy)
  local nx, ny = -dx, -dy
  if dl and dr and math.abs(dl - dr) < .8 then
    -- the wall's run from the left hit to the right one; its normal faces back along the ray
    local ax, ay = 2 * sx + dx * (dr - dl), 2 * sy + dy * (dr - dl)
    local l = math.sqrt(ax * ax + ay * ay)
    nx, ny = -ay / l, ax / l
    if nx * dx + ny * dy > 0 then nx, ny = -nx, -ny end
  end
  return x + dx * d0, y + dy * d0, z, nx, ny, 0, d0
end

-- how far the car's skin stands over a node along n: a ray down onto the car's own mesh, or
-- BLOOD.carLift where it finds none (a stain on the node itself sank under the hood, blood-03)
function BLOOD.skin(vid, px, py, pz, nx, ny, nz)
  if Engine and Engine.castRay then
    local ok, hit = pcall(Engine.castRay, vec3(px + nx, py + ny, pz + nz), vec3(px - nx * .3, py - ny * .3, pz - nz * .3),
      false, true)
    if ok and type(hit) == 'table' and hit.pt then
      local okI, hid = pcall(function() return hit.obj and hit.obj:getID() end)
      if okI and hid == vid then
        local d = (hit.pt.x - px) * nx + (hit.pt.y - py) * ny + (hit.pt.z - pz) * nz
        if d > -.1 and d < .3 then return math.max(.015, d + .015), true end
      end
    end
  end
  return BLOOD.carLift, false
end

function BLOOD.ground(x, y, z)
  local px, py, pz, nx, ny, nz = BLOOD.surface(x, y, z + 1.5, 0, 0, -1, 4)
  if px and nz > .5 then return px, py, pz, nx, ny, nz end
  local h = be:getSurfaceHeightBelow(vec3(x, y, z + 1.5))
  if h and h > -1e6 then return x, y, h, 0, 0, 1 end
end

function BLOOD.lay(B, s, px, py, pz, nx, ny, nz, tx, ty, tz)
  if B.n >= BLOOD.max then
    BLOOD.drop(B, B.list[1])
    table.remove(B.list, 1)
    B.n = B.n - 1
  end
  s.obj, s.at, s.x, s.y = BLOOD.take(B, s.shape), S.now, px, py
  B.n = B.n + 1
  B.list[B.n] = s
  local k = s.grow and .3 or 1
  s.obj:setScale(vec3(s.len * k, s.wid * k, 1))
  BLOOD.pose(s, px, py, pz, nx, ny, nz, tx, ty, tz)
  return s
end

-- a car stain: the highest node of the car within .25 m (seen from above) of a point on its hood
-- (0.3 to 1.2 m behind the front), across where it struck, and two nodes near it on the same
-- surface (one across, one along) to tilt the stain with; nil where the car has no node there
function BLOOD.carAnchor(veh, h, x, y, spread, reach)
  local okN, count = pcall(function() return veh:getNodeCount() end)
  if not okN or not count or count < 4 then return end
  local o = veh:getPosition()
  local fx, fy, lx, ly = h.fx, h.fy, -h.fy, h.fx
  local dx, dy = x - h.x, y - h.y
  -- spread: m to either side of where it struck; reach: m back from the front (the bonnet, then the glass)
  local across = dx * lx + dy * ly + (math.random() - .5) * 2 * (spread or 0)
  across = math.max(-h.hw + .2, math.min(h.hw - .2, across))
  local along = h.hl - .25 - math.random() * (reach or .9)
  local cx, cy = h.x + fx * along + lx * across - o.x, h.y + fy * along + ly * across - o.y
  local pos, a, az = {}, nil, -1e9
  for id = 0, count - 1 do
    local p = veh:getNodePosition(id)
    pos[id] = p
    if (p.x - cx) ^ 2 + (p.y - cy) ^ 2 < .0625 and p.z > az then a, az = id, p.z end
  end
  if not a then return end
  local pa, b, c, db, dc = pos[a], nil, nil, 1e9, 1e9
  for id = 0, count - 1 do
    local p = pos[id]
    local ex, ey, ez = p.x - pa.x, p.y - pa.y, p.z - pa.z
    local dh = math.sqrt(ex * ex + ey * ey)
    if dh > .12 and dh < .6 and math.abs(ez) < .3 then
      if math.abs(ex * lx + ey * ly) > .8 * dh and dh < db then b, db = id, dh end
      if math.abs(ex * fx + ey * fy) > .8 * dh and dh < dc then c, dc = id, dh end
    end
  end
  return a, b and c and b or nil, b and c and c or nil
end

-- where a car stain is now: point, outward normal, tangent hint (towards the car's back)
function BLOOD.onCar(s, veh)
  local o, pa, up, f = veh:getPosition(), veh:getNodePosition(s.a), veh:getDirectionVectorUp(), veh:getDirectionVector()
  local nx, ny, nz = up.x, up.y, up.z
  if s.b then
    local pb, pc = veh:getNodePosition(s.b), veh:getNodePosition(s.c)
    local ux, uy, uz = pb.x - pa.x, pb.y - pa.y, pb.z - pa.z
    local vx, vy, vz = pc.x - pa.x, pc.y - pa.y, pc.z - pa.z
    local cx, cy, cz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    local l = math.sqrt(cx * cx + cy * cy + cz * cz)
    if l > 1e-4 then
      nx, ny, nz = cx / l, cy / l, cz / l
      if nx * up.x + ny * up.y + nz * up.z < 0 then nx, ny, nz = -nx, -ny, -nz end
    end
  end
  return o.x + pa.x, o.y + pa.y, o.z + pa.z, nx, ny, nz, -f.x, -f.y, -f.z
end

-- the stains of a hit with the pictures of blood_art.py (BLOOD.load): see the note above BLOOD
function BLOOD.hitArt(B, x, y, z, h, kind, dx, dy)
  local rnd = math.random
  z = z or 0
  local px, py, pz = BLOOD.ground(x, y, z)
  if kind == 'trail' then
    -- where a struck body slides on: a smear along its way (they overlap into one drag), drops now and then
    if px then
      local smear = rnd() < .7
      BLOOD.stain(B, BLOOD.pick(smear and 'smear' or 'drops', 'spray'), px, py, pz, dx or 1, dy or 0,
        smear and .8 + rnd() * .5 or .7 + rnd() * .4)
    end
    return
  end
  if kind == 'pool' then
    if px then
      local a = rnd() * 6.283
      BLOOD.stain(B, BLOOD.pick('pool'), px, py, pz, math.cos(a), math.sin(a), 1.0 + rnd() * .6, true)
    end
    return
  end
  local fx, fy
  if h and h.fx then fx, fy = h.fx, h.fy else local a = rnd() * 6.283; fx, fy = math.cos(a), math.sin(a) end
  -- how hard: the car's speed, 0 at a walking pace, 1 from 70 km/h
  local hard = h and h.vx and math.min(1, math.sqrt(h.vx * h.vx + h.vy * h.vy) / 19.5) or .4
  -- a wall, pole or fence ahead within 4 m: a stain about chest height (its runs go down), and the
  -- sprays stop short of it
  local wx, wy, wz, wnx, wny, wnz, wd = BLOOD.wall(x, y, z + .8 + rnd() * .6, fx, fy, 4)
  B.walls = B.walls or {rays = 0, hits = 0}
  B.walls.rays, B.walls.hits = B.walls.rays + 1, B.walls.hits + (wx and 1 or 0)
  if wx then
    local st = BLOOD.pick(rnd() < .5 and 'run' or 'impact')
    local r = (.6 + rnd() * .4) / math.max(st.box[1], .4)
    if st.kind == 'run' then
      BLOOD.lay(B, {kind = 'wall', shape = st.shape, len = r, wid = r}, wx, wy, wz, wnx, wny, wnz, 0, 0, -1)
    else
      BLOOD.lay(B, {kind = 'wall', shape = st.shape, len = r, wid = r}, wx, wy, wz, wnx, wny, wnz, fx, fy, -.3)
    end
  end
  -- where it struck
  if px then
    local a = rnd() * 6.283
    BLOOD.stain(B, BLOOD.pick('impact'), px, py, pz, math.cos(a), math.sin(a), .7 + rnd() * .3 + hard * .5)
  end
  -- thrown along the car's way: sprays further on, more and longer the harder the hit
  for k = 1, 1 + math.floor(rnd() * 2 + hard * 1.5) do
    local d, side = .7 + k * 1.2 + rnd() * 1.2 + hard * 1.5, (rnd() - .5) * 1.5
    if wd then d = math.min(d, wd - .9) end
    if d > .6 then
      local l, a = 1.0 + rnd() * .7 + hard * 1.0, (rnd() - .5) * .5
      local ax, ay = fx * math.cos(a) - fy * math.sin(a), fy * math.cos(a) + fx * math.sin(a)
      -- (its middle half its length on from where it starts)
      local gx, gy, gz = BLOOD.ground(x + fx * d - fy * side + ax * l * .5, y + fy * d + fx * side + ay * l * .5, z)
      if gx then BLOOD.stain(B, BLOOD.pick('spray'), gx, gy, gz, ax, ay, l) end
    end
  end
  -- and drops beyond them
  if rnd() < .6 + hard * .4 then
    local d, side = 3 + rnd() * 3 + hard * 4, (rnd() - .5) * 2.4
    if not wd or d < wd - 1 then
      local gx, gy, gz = BLOOD.ground(x + fx * d - fy * side, y + fy * d + fx * side, z)
      if gx then BLOOD.stain(B, BLOOD.pick('drops'), gx, gy, gz, fx, fy, 1.0 + rnd() * .7) end
    end
  end
  -- on the car: a stain where it struck and smaller ones round it, each on its own nodes with
  -- its own lift over the skin, so they follow the bonnet's curve
  local veh = h and h.id and getObjectByID(h.id)
  if not veh then return end
  local n = 0
  for i = 1, B.n do if B.list[i].vid == h.id then n = n + 1 end end
  for k = 1, 2 + math.floor(rnd() * 2 + hard * 2.5) do
    if n >= BLOOD.carMax then break end
    local a, b, c = BLOOD.carAnchor(veh, h, x, y, k == 1 and 0 or .55, k == 1 and .6 or 1.5)
    if a then
      local st = BLOOD.pick(k == 1 and 'impact' or (rnd() < .45 and 'run' or (rnd() < .5 and 'drops' or 'spray')))
      local l = ((k == 1 and .3 or .17) + rnd() * .14) / math.max(st.box[1], .45)
      local s = {kind = 'car', shape = st.shape, len = l, wid = l, vid = h.id, a = a, b = b, c = c}
      local qx, qy, qz, qnx, qny, qnz = BLOOD.onCar(s, veh)
      s.lift, s.skin = BLOOD.skin(h.id, qx, qy, qz, qnx, qny, qnz)
      BLOOD.lay(B, s, BLOOD.onCar(s, veh))
      n = n + 1
    end
  end
end

function BLOOD.hit(B, x, y, z, h, kind, dx, dy)
  if BLOOD.load() then return BLOOD.hitArt(B, x, y, z, h, kind, dx, dy) end
  local rnd = math.random
  z = z or 0
  local px, py, pz, nx, ny, nz = BLOOD.ground(x, y, z)
  if kind == 'trail' then
    -- where a struck body slides on: a smear along its way
    if px then
      local l = .5 + rnd() * .5
      BLOOD.lay(B, {kind = 'ground', shape = 'blood_spray', len = l, wid = l * .45}, px, py, pz, nx, ny, nz, dx or 1, dy or 0, 0)
    end
    return
  end
  if kind == 'pool' then
    if px then
      local r, a = 1.1 + rnd() * .6, rnd() * 6.283
      BLOOD.lay(B, {kind = 'ground', shape = 'blood_splat', len = r, wid = r * (.75 + rnd() * .25), grow = S.now},
        px, py, pz, nx, ny, nz, math.cos(a), math.sin(a), 0)
    end
    return
  end
  local fx, fy
  if h and h.fx then fx, fy = h.fx, h.fy else local a = rnd() * 6.283; fx, fy = math.cos(a), math.sin(a) end
  -- a wall, pole or fence ahead within 4 m: a stain about chest height, and the sprays stop short of it
  local wx, wy, wz, wnx, wny, wnz, wd = BLOOD.wall(x, y, z + .8 + rnd() * .6, fx, fy, 4)
  B.walls = B.walls or {rays = 0, hits = 0}
  B.walls.rays, B.walls.hits = B.walls.rays + 1, B.walls.hits + (wx and 1 or 0)
  if wx then
    local r = .7 + rnd() * .4
    BLOOD.lay(B, {kind = 'wall', shape = rnd() < .5 and 'blood_splat' or 'blood_spray', len = r, wid = r * .8},
      wx, wy, wz, wnx, wny, wnz, fx, fy, -.3)
  end
  -- where it struck
  if px then
    local r, a = .7 + rnd() * .4, rnd() * 6.283
    BLOOD.lay(B, {kind = 'ground', shape = 'blood_splat', len = r, wid = r * (.8 + rnd() * .3)},
      px, py, pz, nx, ny, nz, math.cos(a), math.sin(a), 0)
  end
  -- thrown along the car's way: a spray or two further on
  for k = 1, 1 + math.floor(rnd() * 2) do
    local d, side = 1.2 + k * 1.4 + rnd() * 1.2, (rnd() - .5) * 1.2
    if wd then d = math.min(d, wd - .9) end
    px, py, pz, nx, ny, nz = nil, nil, nil, nil, nil, nil
    if d > .6 then px, py, pz, nx, ny, nz = BLOOD.ground(x + fx * d - fy * side, y + fy * d + fx * side, z) end
    if px then
      local l, a = 1.3 + rnd() * .9, (rnd() - .5) * .5
      BLOOD.lay(B, {kind = 'ground', shape = 'blood_spray', len = l, wid = l * .5}, px, py, pz, nx, ny, nz,
        fx * math.cos(a) - fy * math.sin(a), fy * math.cos(a) + fx * math.sin(a), 0)
    end
  end
  -- on the car
  local veh = h and h.id and getObjectByID(h.id)
  if not veh then return end
  local n = 0
  for i = 1, B.n do if B.list[i].vid == h.id then n = n + 1 end end
  if n >= BLOOD.carMax then return end
  local a, b, c = BLOOD.carAnchor(veh, h, x, y)
  if not a then return end
  local spray = rnd() < .5
  local l = spray and .7 + rnd() * .25 or .45 + rnd() * .2
  local s = {kind = 'car', shape = spray and 'blood_spray' or 'blood_splat', len = l, wid = spray and l * .5 or l * .85,
    vid = h.id, a = a, b = b, c = c}
  local qx, qy, qz, qnx, qny, qnz = BLOOD.onCar(s, veh)
  s.lift, s.skin = BLOOD.skin(h.id, qx, qy, qz, qnx, qny, qnz)
  BLOOD.lay(B, s, BLOOD.onCar(s, veh))
end

function M.walkBloodClear(wk)
  local B = wk and wk.blood
  if not B then return end
  for i = 1, B.n do
    local s = B.list[i]
    if s then BLOOD.drop(B, s); B.list[i] = nil end
  end
  B.n = 0
  dropGroup('E2R_blood')
  B.pool = {}
  B.dec, B.nd, B.act, B.na, B.actAt = {}, 0, {}, 0, nil
end

function M.walkBloodBind(wk)
  if not wk or not wk.api then return end
  local B = wk.blood
  if not B then
    B = {list = {}, pool = {}, n = 0, dec = {}, nd = 0, act = {}, na = 0}
    wk.blood = B
  end
  -- (x, y, z) where it struck, h the vehicle (pedhit's hitter) or nil; kind 'pool' under a body at rest
  function wk.api.splat(x, y, z, h, kind, dx, dy)
    local ok, err = pcall(BLOOD.hit, B, x, y, z, h, kind, dx, dy)
    if not ok then B.err = tostring(err) end
  end
end

-- a car put back by the game (its reset) is clean again
function M.onVehicleResetted(vid)
  local B = S.walk and S.walk.blood
  if not B or B.n == 0 then return end
  local keep, kn = {}, 0
  for i = 1, B.n do
    local s = B.list[i]
    if s.vid == vid then BLOOD.drop(B, s); B.resets = (B.resets or 0) + 1 else kn = kn + 1; keep[kn] = s end
  end
  B.list, B.n = keep, kn
end

function M.walkBloodStep(wk, px, py)
  local B = wk.blood
  if not B then return end
  if B.nd > 0 then
    local ok, err = pcall(BLOOD.decals, B, px, py)
    if not ok then B.err = tostring(err) end
  end
  if B.n == 0 then return end
  local keep, kn = {}, 0
  for i = 1, B.n do
    local s = B.list[i]
    local live
    if s.kind == 'car' then
      local veh = S.now - s.at < BLOOD.carTtl and getObjectByID(s.vid)
      if veh then
        local ok, err = pcall(function() BLOOD.pose(s, BLOOD.onCar(s, veh)) end)
        if not ok then B.err = tostring(err) end
        live = ok
      end
    else
      live = S.now - s.at < BLOOD.ttl and (not px or (s.x - px) ^ 2 + (s.y - py) ^ 2 < BLOOD.farR * BLOOD.farR)
      if live and s.grow then
        -- a pool spreads over 8 s
        local k = math.min(1, .3 + (S.now - s.grow) / 8 * .7)
        pcall(function() s.obj:setScale(vec3(s.len * k, s.wid * k, 1)) end)
        if k >= 1 then s.grow = nil end
      end
    end
    if live then
      kn = kn + 1
      keep[kn] = s
    else
      BLOOD.drop(B, s)
    end
  end
  B.list, B.n = keep, kn
end

-- development (earthng/probe/blood_hit.lua): a splat as pedhit makes one, and the stains as they lie
function M.bloodSplat(x, y, z, h, kind)
  local wk = S.walk
  if not (wk and wk.api and wk.api.splat) then return false end
  wk.api.splat(x, y, z, h, kind)
  return true
end
function M.bloodState()
  local B = S.walk and S.walk.blood
  local r = {n = B and B.n or 0, err = B and B.err, resets = B and B.resets, walls = B and B.walls, kinds = {}, list = {}}
  -- the ground's stains that are decals: counted as 'ground', by their picture's kind in decals
  if B and B.nd > 0 then
    r.kinds.ground, r.decals, r.shown = B.nd, {}, B.na
    for i = 1, B.nd do
      local k = B.dec[i].kind
      r.decals[k] = (r.decals[k] or 0) + 1
    end
  end
  for i = 1, r.n do
    local s = B.list[i]
    r.kinds[s.kind] = (r.kinds[s.kind] or 0) + 1
    local p = s.obj and s.obj:getPosition()
    r.list[i] = {kind = s.kind, shape = s.shape, len = s.len, x = p and p.x, y = p and p.y, z = p and p.z,
      vid = s.vid, a = s.a, b = s.b, c = s.c, lift = s.lift, skin = s.skin}
  end
  return r
end

-- A new landing or a pack gone: the walkers and their shapes go at once; the count asked and the
-- body pool stay, and the walkers come back with the next drive (walkersStep).
function M.walkersPark()
  local ws, wk = M.walkSim, S.walk
  if not wk or wk.parked then return end
  if wk.zeroAt then return M.walkersSet(0, true) end
  local n = wk.W.target
  if wk.V then ws.clear(wk.W, wk.V) end
  if wk.P then M.pedHit.parkAll(wk.P, wk.api) end
  M.walkBloodClear(wk)
  dropGroup('E2R_walkers')
  wk.W, wk.V, wk.parked, wk.syncAt, wk.syncCo = ws.new{seed = math.floor(S.now * 1000) % 100000 + 7}, nil, true, nil, nil
  ws.setTarget(wk.W, n)
end

-- The level ended: its objects and the pool's vehicles are gone already (nothing to delete); only
-- the count asked stays, for the next drive.
function M.walkersLost()
  local wk = S.walk
  S.walkPool = nil   -- its vehicles went with the level
  if not wk then return end
  local n = not wk.zeroAt and wk.W.target or 0
  S.walk = nil
  if n > 0 then M.walkersSet(n) end
end

function M.walkersStep()
  local ws, ph, wk = M.walkSim, M.pedHit, S.walk
  if wk.parked then M.walkersSet(wk.W.target) end
  if wk.zeroAt and S.now - wk.zeroAt > 2 then M.walkersSet(0, true) end
  wk = S.walk
  if not wk or wk.parked then return end
  local p = focus()
  if not p then return end
  local t = wk.timer
  t:stopAndReset()
  -- A frame that put in a shape file or rebuilt the collision is ~30 ms already: the walkers' sync,
  -- step and draw wait for the next frame (their time carried, three frames at most), the bodies'
  -- hits are still looked at. (out/perf p47-user-s: shape frames of 33-36 ms with 1-6 ms of walk)
  local did, dt = S.frameDid, S.dtSim or S.dt or 1 / 60
  local busy = did and ((did.shape and LIMIT.shapeHeavy()) or did.collision) and (wk.skips or 0) < LIMIT.walkSkips
  if busy then
    wk.skips, wk.owed = (wk.skips or 0) + 1, (wk.owed or 0) + dt
    result.walkSkipped = (result.walkSkipped or 0) + 1
    local hitters = ph.gameHitters(wk.H, wk.P, wk.boxes, p.x, p.y)
    ph.step(wk.P, ws, wk.W, hitters, S.now, wk.api, p.x, p.y)
    return
  end
  dt, wk.skips, wk.owed = dt + (wk.owed or 0), 0, 0
  -- the sidewalks follow the graph (a tile came or went) in a coroutine, ~1.5 ms a frame: a whole
  -- landing's sync is ~20-30 ms of Lua, a tile's 4-5 (earthng/tools/walkers_bench.py)
  -- Paths and walk flags (navRead) and places to stop (startScene) come between graph builds: at
  -- most every 2 s, as the graph.
  if not wk.syncCo and (wk.syncAt ~= S.navAt
      or ((wk.walkAt ~= S.walkAt or wk.spotsAt ~= S.spotsAt) and S.now - (wk.syncedAt or -10) >= 2)) then
    wk.syncAt, wk.walkAt, wk.spotsAt, wk.syncedAt = S.navAt, S.walkAt, S.spotsAt, S.now
    local spots = {}
    for key, tile in pairs(S.tiles) do
      if tile.walkSpots and #tile.walkSpots > 0 then spots[key] = tile.walkSpots end
    end
    local W, nav, walks, x, y = wk.W, S.nav, S.walks or {}, p.x, p.y
    wk.pause = wk.pause or function() if wk.timer:stop() > 1.5 then coroutine.yield() end end
    wk.syncCo = coroutine.create(function() ws.sync(W, nav, x, y, wk.pause, walks, spots) end)
  end
  if wk.syncCo then
    local ok, err = coroutine.resume(wk.syncCo)
    if not ok then log('E', logTag, 'walkers sync: ' .. tostring(err)) end
    if not ok or coroutine.status(wk.syncCo) == 'dead' then wk.syncCo = nil end
  end
  local syncMs = t:stopAndReset()
  -- grow the body pool on demand (fewer than 2 idle, or a hit found no body), one at a time, 2 s
  -- apart and only near a stop: a spawn is ~0.2 s of the frame, and two a frame at speed were ~4 s
  -- of 3 fps right after landing (all-08, 340 ms frames). Short of bodies, a struck walker is a
  -- ghost hit (pedhit.lua), never one walked through. 'Near a stop' was under 8 m/s: a town's
  -- driving speed, a 173 ms frame at 257 s of out/perf p49-user-s; now the car stands (bodySpawnV).
  local P = wk.P
  if #P.pool < P.size and S.now - (wk.fillAt or -1e9) > 2 then
    local idle = 0
    for _, e in ipairs(P.pool) do if e.state == 'idle' then idle = idle + 1 end end
    local veh = getPlayerVehicle(0)
    -- (or a hit took another figure's body for want of its own: P.wantFig)
    if (idle < 2 or P.wantFig or P.stats.noBody > (wk.noBodySeen or 0))
        and (not veh or veh:getVelocity():length() < LIMIT.bodySpawnV) then
      ph.prewarmOne(P, wk.api, p.x, p.y)
      wk.fillAt, wk.noBodySeen = S.now, P.stats.noBody
    end
  end
  -- the vehicles that can hit (every active one with physics but the pool's own bodies); walkers
  -- wait at the kerb for them and for the flow's cars (as drawn)
  local hitters = ph.gameHitters(wk.H, wk.P, wk.boxes, p.x, p.y)
  ws.step(wk.W, dt, p.x, p.y, hitters, S.flow and S.flow.F.cars)
  ph.step(wk.P, ws, wk.W, hitters, S.now, wk.api, p.x, p.y)
  if wk.blood then M.walkBloodStep(wk, p.x, p.y) end
  wk.simMs = t:stopAndReset()
  wk.moved = ws.draw(wk.W, wk.V, p.x, p.y, wk.ground)
  wk.drawMs = t:stopAndReset()
  local r = result.walk or {}
  result.walk = r
  r.asked, r.walkers, r.room = ws.counts(wk.W)
  r.segs, r.simMs, r.drawMs, r.syncMs = #wk.W.list, wk.simMs, wk.drawMs, syncMs
  -- at places to stop now (seated, standing, gone in at a door)
  r.staying, r.inside = wk.W.staying, wk.W.inside
  r.simMax, r.drawMax = math.max(r.simMax or 0, wk.simMs), math.max(r.drawMax or 0, wk.drawMs)
  r.syncMax = math.max(r.syncMax or 0, syncMs)
  -- shapes in the scene, walkers posed (within 60 m) and with one shape (to 200 m)
  r.objects, r.posed, r.drawn, r.placed = wk.V.objects, wk.V.nearUsed, wk.V.farUsed, wk.moved
  M.batchStats(r, wk.batches)
  r.stats, r.hit, r.bodies, r.pool, r.spawnMs = wk.W.stats, wk.P.stats, ph.activeCount(wk.P), #wk.P.pool, wk.spawnMs
  r.hitLog = wk.P.log
  r.blood = wk.blood and wk.blood.n + wk.blood.nd or 0
end

local function updateTiles()
  local st = S.status and S.status.stream
  if not (S.stream and st and st.region == S.stream.region) then return end
  local p, v = focus()
  if not p then return end
  S.tilesLap = S.tilesLap or hptimer()
  S.tilesLap:stopAndReset()
  local fast = st.generator ~= nil
  local loadR = fast and (st.loadRadius or 1000) or LOAD_R
  -- the descent needs every tile within 500 m of the spawn (tick): a corner tile's centre is up to
  -- ~1060 m away, beyond the 1 km radius, and was never loaded (native-hops-02, landing hung)
  if S.state ~= 'driving' then loadR = math.max(loadR, 500 * math.sqrt(2) + S.stream.tile * 0.71) end
  local unloadR = fast and loadR + 350 or UNLOAD_R
  -- fast, at speed: tiles well behind the car are neither kept nor loaded (the static collision
  -- costs ~7.5 ms per MB of loaded world at every rebuild); a U-turn loads them back from disk.
  -- keepBack matches native.lua AHEAD (backM / backS + half tile): without the half-tile pad,
  -- past the mid-tile the centre sat "behind" and the tile under the car unloaded every few
  -- hundred metres (reload flicker after the streaming-zone change).
  local speed = v:length()
  local tileSize = S.stream.tile or 500
  local keepBack = math.max(200, speed * 3.5) + tileSize * 0.5
  local underI, underJ = math.floor(p.x / tileSize), math.floor(p.y / tileSize)
  local function behind(cx, cy, d, i, j)
    if not fast or speed < LIMIT.nearBehindFrom then return false end
    -- the tile the car stands on (and anything whose centre is still inside a half-tile) stays
    if (i and i == underI and j == underJ) or d <= tileSize * 0.71 then return false end
    return ((cx - p.x) * v.x + (cy - p.y) * v.y) < 0 and d > keepBack
  end
  -- native: a near tile's wanted value is the seconds until the car reaches it (native.lua AHEAD;
  -- far tiles and the horizon are 1e6 and up). At speed the near set runs on along the heading
  -- past loadR: such a road is kept and started like one inside it.
  local wantedNow = NATIVE and st.wanted or {}
  local function dueNear(key)
    local due = wantedNow[key]
    return due and due < 1e6 and due or nil
  end
  local graveBacklog = S.graves and #S.graves or 0
  -- unload far tiles (their queued items are skipped), LIMIT.unloadsAFrame a frame: the rest wait
  -- a frame (out/perf p51 user-s and long-a: 'unload' laps of 26-51 ms; its parts are laps too)
  S.unloadsLeft = LIMIT.unloadsAFrame
  for key, tile in pairs(S.tiles) do
    local cx, cy = tileCentre(tile.i, tile.j)
    local d = math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2)
    local isBehind = behind(cx, cy, d, tile.i, tile.j)
    -- A free camera far from the car owns the bubble; the tiles under the parked car used to
    -- unload with the rest and it fell through the world (night-fence-02, z 179 -> 0.2).
    -- dueNear must not hold a behind tile: native drops it from wanted, but a stale wanted bit
    -- or a keep-bubble edge used to block unload while the far ring rebuilt the same key.
    local held = (tile.i == underI and tile.j == underJ)
      or (S.heldCar and (cx - S.heldCar[1]) ^ 2 + (cy - S.heldCar[2]) ^ 2 <= 600 * 600)
      or (dueNear(key) and not isBehind)
    -- natively a near tile lives while native.lua wants it near (the car's tile, the bubble round
    -- it, the predicted path) and nearHoldS s after (longer at a town's pace: a turn back is a
    -- rebuild); no disk of loadR
    if NATIVE and dueNear(key) then tile.unwantedAt = nil
    elseif NATIVE then tile.unwantedAt = tile.unwantedAt or S.now end
    local unwanted = NATIVE and S.state == 'driving' and tile.unwantedAt
      and S.now - tile.unwantedAt >= (speed >= 15 and LIMIT.nearHoldS or LIMIT.nearHoldSlowS)
    if not held and (d > unloadR or isBehind or unwanted) and S.unloadsLeft > 0 then
      S.unloadsLeft = S.unloadsLeft - 1
      LIMIT.did('unloads')
      LIMIT.lap('unscan')
      retireForest(tile)
      LIMIT.lap('unretire')
      -- bury roads too: dropGroup on a dense tile hitching the frame; digGraves drains them.
      -- The ground waits while the far view in sight still has its hole over it.
      LIMIT.bury('E2RT_' .. key, tile.i * tileSize, tile.j * tileSize, tileSize, LIMIT.meshesOf(tile, 'road'))
      buryGroup('E2RD_' .. key); buryGroup('E2RS_' .. key)
      if tile.cardsName then buryGroup(tile.cardsName); tile.cardsName = nil end
      if tile.skinName then buryGroup(tile.skinName); tile.skinName = nil end
      if M.signals then M.signals.dropTile(key) end
      if tile.flowLights and #tile.flowLights > 0 then S.flowLightVersion = (S.flowLightVersion or 0) + 1 end
      LIMIT.lap('unbury')
      LIMIT.noteDrop('near', key, (d > unloadR and 'beyond') or (isBehind and 'behind') or 'unwanted', d, speed)
      LIMIT.landGone(key, tile)
      S.tiles[key] = nil
      S.navDirty = true
      if NATIVE then native.unload(key) end
      LIMIT.lap('unnative')
      tile.dropped = true
      S.collisionDirty = true
      -- fast: a far tile's stale collision is harmless until the next rebuild; forcing one per
      -- unload (and per scene piece) made rebuilds back to back at 300 km/h
      if not (S.stream and S.stream.generator) then S.removedCollision = true end
      result.unloaded = (result.unloaded or 0) + 1
    end
  end
  -- a near tile's scene is in: the far tile's cards it held go, once the Forest has had the
  -- time to plant the scene's crowns (LIMIT.cardsKeep s, two commits of a kind)
  for key, tile in pairs(S.tiles) do
    if tile.cardsDue and S.now >= tile.cardsDue then
      if tile.cardsName then buryGroup(tile.cardsName) end
      tile.cardsName, tile.cardsDue = nil, nil
    end
  end
  -- far buildings and tree cards no tile holds any more go (LIMIT.sweepDeco)
  LIMIT.sweepDeco()
  LIMIT.lap('unload')
  -- start the nearest ready tile in range (one per call keeps the material loads apart);
  -- the look-ahead point counts the speed, so the tile ahead comes before the one behind.
  -- Natively the first is the one the car reaches first (its wanted seconds), and a road due
  -- within LIMIT.roadAhead s starts however long the queue of scenes is.
  local ax, ay = p.x + v.x * 3, p.y + v.y * 3
  local best, bestD, bestRank
  for key, n in pairs(st.ready or {}) do
    if not S.tiles[key] then
      local i, j = key:match('^(-?%d+)_(-?%d+)$')
      i, j = tonumber(i), tonumber(j)
      local cx, cy = tileCentre(i, j)
      local dp = math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2)
      local d = math.min(dp, math.sqrt((cx - ax) ^ 2 + (cy - ay) ^ 2))
      local due = dueNear(key)
      local rank = due or d
      -- natively only what native.lua wants near starts (the car's tile, the bubble, the
      -- predicted path); a ready tile outside that set is side clutter
      local inRange = due or (not NATIVE and d <= loadR)
      if inRange and not behind(cx, cy, dp, i, j) and (not bestRank or rank < bestRank) then
        best, bestD, bestRank = {key, i, j}, d, rank
      end
    end
  end
  local soon = best and dueNear(best[1])
  -- a deep unload backlog digs first; only an urgent road ahead still starts
  local allowLoad = graveBacklog < 16 or (soon and soon < LIMIT.roadUrgent)
  if allowLoad and best and (#S.queue < 400 or (soon and soon < LIMIT.roadAhead)) then
    startTile(best[1], best[2], best[3])
  end
  LIMIT.lap('road')
  -- the nearest scene (look-ahead point too) whose road is in: it used to wait for every road tile
  -- in loadR and then took any one, so buildings next to the car came after roads 1 km away
  if fast and #S.queue < 300 and st.scenes then
    local bestS, bestSD
    for key, tile in pairs(S.tiles) do
      if tile.roadComplete and not tile.sceneStarted and st.scenes[key] then
        local cx, cy = tileCentre(tile.i, tile.j)
        local d = math.min(math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2), math.sqrt((cx - ax) ^ 2 + (cy - ay) ^ 2))
        if not bestSD or d < bestSD then bestS, bestSD = {key, tile}, d end
      end
    end
    -- graves block a distant scene, not the street the car reaches within roadUrgent:
    -- at 250 km/h tiles leave constantly, the grave list stays over 16, and the city never started
    local sceneDue = bestS and dueNear(bestS[1])
    local sceneOk = allowLoad or (sceneDue and sceneDue < LIMIT.roadUrgent)
    if bestS and sceneOk and (not best or bestSD < bestD) then startScene(bestS[1], bestS[2]) end
  end
  LIMIT.lap('scene')
  if NATIVE and st.grass then
    local key = LIMIT.nextGrass(S.tiles, st.grass, st.wanted)
    if key then startGrass(key, S.tiles[key]) end
  end
  if NATIVE then LIMIT.ingestGrassChunks(S.tiles, p) end
  LIMIT.lap('grass')
  if fast then
    -- the far city (earthng/fast_far.py): a tile without its own scene, within farRadius, gets
    -- its far layer; the far layer goes when the scene is in or the car is far away
    local farR = st.farRadius or 3000
    -- Companion far tiles are decoration and stay gated above 90 km/h (their churn at
    -- 300 km/h doubled be:reloadCollision). Native far ground is the mountain ring, so it
    -- keeps loading; only its buildings and trees wait for a slower speed.
    local farLoadR = (not NATIVE and speed > (st.farFast or 25)) and 0 or farR
    -- screenshot mode: far tiles along the camera's look stand past the ring (native.lua MODE)
    -- (and the far ground along the path at speed, native.lua PATH.skinS: past the ring too)
    local farReach = NATIVE and (st.farReach or 0) > farR and st.farReach or nil
    if speed >= LIMIT.farDirFrom then S.farDir = {v.x / speed, v.y / speed} end
    for key, far in pairs(S.far) do
      local cx, cy = tileCentre(far.i, far.j)
      local d = math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2)
      local near = S.tiles[key]
      -- The far tile goes when the near ground has replaced it. Its crowns do not: drawn until
      -- the near scene finished they stood twice and z-fought for the whole spawn, dropped with
      -- the ground they left the land bare until the scene came. Each kind goes in the commit
      -- that plants the near tile's crowns of that kind (M.farSwap).
      local groundReady = near and near.roadComplete and not near.failed and not near.dropped
      -- (screenshot mode: a far tile of the camera's sector lives while native.lua wants it)
      local sector = farReach and d <= farReach + 500 and wantedNow[key] ~= nil
      local back = LIMIT.farBack(cx, cy, d, p)
      if back then far.backSince = far.backSince or S.now else far.backSince = nil end
      if (d > farR + 500 and not sector) or groundReady or (back and S.now - far.backSince >= LIMIT.farBehindS) then
        -- under a near tile its crowns stay until the near tile's own are in (M.farSwap)
        if groundReady and not near.sceneComplete then retireForest(far, near) else retireForest(far) end
        -- and its cards (LIMIT.cardsKeep); with no near tile to take them they go with the ground
        if far.cardsName then
          if groundReady and not near.sceneComplete and not near.cardsName then near.cardsName = far.cardsName
          else buryGroup(far.cardsName) end
          far.cardsName = nil
        end
        -- and its buildings, until the near scene's own stand (LIMIT.skin)
        if far.skinName then
          if groundReady and not near.sceneComplete and not near.skinName then
            near.skinName = far.skinName
            -- (taken over before all its files were in: the rest are dropped with the far tile)
            near.skinPartial = (far.shapesLeft or 0) > 0 or nil
            result.skinsKept = (result.skinsKept or 0) + 1
            if near.skinPartial then result.skinsPartial = (result.skinsPartial or 0) + 1 end
          else buryGroup(far.skinName) end
          far.skinName = nil
        elseif far.skinNone and groundReady and (far.shapesLeft or 0) == 0 then
          near.skinNone = true
        end
        if groundReady then
          LIMIT.hideFarGround(far)
          buryGroup('E2RF_' .. key)
        else LIMIT.bury('E2RF_' .. key, far.i * tileSize, far.j * tileSize, tileSize, LIMIT.meshesOf(far, 'ground')) end
        far.dropped = true
        S.far[key] = nil
        if NATIVE then native.unload(key, 'far') end
        -- why far tiles go, for the reports: the near ground is in, past the ring, behind the car
        result.farDrops = result.farDrops or {ground = 0, beyond = 0, behind = 0}
        local why = groundReady and 'ground' or ((d > farR + 500 and not sector) and 'beyond' or 'behind')
        result.farDrops[why] = result.farDrops[why] + 1
        LIMIT.noteDrop('far', key, why, d, speed)
      end
    end
    for key, token in pairs(st.far or {}) do
      local spawned = S.far[key]
      if spawned and type(token) == 'number' and spawned.serial ~= token then
        retireForest(spawned)
        buryGroup('E2RF_' .. key)
        if spawned.cardsName then buryGroup(spawned.cardsName); spawned.cardsName = nil end
        if spawned.skinName then buryGroup(spawned.skinName); spawned.skinName = nil end
        spawned.dropped = true
        S.far[key] = nil
      end
    end
    -- a deep city queue used to block the ring for the whole drive (far-view-10: horizonResident 0)
    local canRing = (allowLoad and graveBacklog < 8 and #S.queue < 60) or (LIMIT.ringTurn() and #S.queue < 200)
      or (farReach ~= nil and S.shotBudget and #S.queue < LIMIT.shotQueue)
    -- With the tile workers a far tile's ground is a few shapes, which the far ring's own turn
    -- (LIMIT.farTurn) puts in past the queue: the next tile is taken while few of them wait,
    -- however long the queue of the near tiles' trees is. The length kept every far tile out for
    -- a whole drive through a town, built and ready in the generator (ab-pool-11: three turns).
    local poolRing = S.poolStarted and S.state == 'driving' and graveBacklog < 8 and not LIMIT.farTurnOff()
      and LIMIT.ringPending('far') < LIMIT.farPendingNow()
    canRing = canRing or poolRing
    if canRing then
      local bestF, bestFD
      for key in pairs(st.far or {}) do
        local near = S.tiles[key]
        if not S.far[key] and not (near and near.roadComplete and not near.failed and not near.dropped)
            and not (near and near.sceneStarted) then
          local i, j = key:match('^(-?%d+)_(-?%d+)$')
          i, j = tonumber(i), tonumber(j)
          local cx, cy = tileCentre(i, j)
          local d = math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2)
          -- natively by native.lua's own order: at speed the ground ahead of the car first
          local order = NATIVE and wantedNow[key] or d
          -- With the tile workers, at speed, the farthest first. The nearest far tile is the next
          -- to become a near one: taken first, it was thrown away seconds later, and the ring
          -- never reached 2 km ahead (missing there in 85-95 % of a drive's frames with 85-91 far
          -- tiles taken, ab-pool-13 and -14). A tile taken as it enters the ring stays the ring's
          -- for most of a minute.
          if S.poolStarted and speed >= 15 and not LIMIT.farTurnOff() then order = -d end
          local inReach = d <= farLoadR or (farReach and d <= farReach + 250 and wantedNow[key] ~= nil)
          if inReach and not LIMIT.farBack(cx, cy, d, p) and (not bestFD or order < bestFD) then
            bestF, bestFD = {key, i, j}, order
          end
        end
      end
      if bestF then
        local key, i, j = bestF[1], bestF[2], bestF[3]
        local ok, manifest
        if NATIVE then ok, manifest = true, native.manifest(key, 'far')
        else ok, manifest = pcall(jsonReadFile, tilePath(key, 'far')) end
        if ok and type(manifest) == 'table' and manifest.source == S.stream.region then
          loadNewMaterials(manifest.materials, manifest.stockMaterials)
          local far = {i = i, j = j, left = #manifest.items, group = tileGroup('E2RF_' .. key, true), far = true,
            serial = type(st.far[key]) == 'number' and st.far[key] or 1}
          -- its trees' cards (generator.lua VEG.CARD) in a group of their own: they outlive the
          -- far ground under a near tile (LIMIT.cardsKeep)
          for _, it in ipairs(manifest.items) do
            if it.cards then
              S.cardSeq = (S.cardSeq or 0) + 1
              far.cardsName = 'E2RC_' .. key .. '_' .. S.cardSeq
              far.cards = tileGroup(far.cardsName, true)
              LIMIT.noteDeco(far.cardsName)
              break
            end
          end
          -- Its buildings (the shapes it only draws: tileshapes' quiet far file) in a group of their
          -- own as well (30.11, LIMIT.skin): they stay when the near road takes the far ground's
          -- place and go when the near scene is in. They went with the ground, and at 250 km/h, where
          -- no near scene is on time, the city round the car was roads on bare land (r3-nyc-skin: no
          -- buildings at the camera in 33 % of the frames, the land itself missing in 0.6 %).
          if LIMIT.skin ~= false then
            for _, it in ipairs(manifest.items) do
              if it.kind == 'shape' and not it.solid and not it.cards then
                S.cardSeq = (S.cardSeq or 0) + 1
                far.skinName = 'E2RB_' .. key .. '_' .. S.cardSeq
                far.skin = tileGroup(far.skinName, true)
                LIMIT.noteDeco(far.skinName)
                break
              end
            end
            -- (a tile with nothing to draw but its ground: water, a park, a field)
            if not far.skinName then far.skinNone = true end
          end
          far.shapesLeft = LIMIT.shapeCount(manifest.items)
          -- (whole: built with its buildings, for the replay's measure)
          far.whole = NATIVE and native.farWhole and native.farWhole(key) or false
          far.shapesAll = far.shapesLeft
          result.farTaken = (result.farTaken or 0) + 1
          LIMIT.countTake('far', key)
          S.far[key] = far
          far.left = queueItems(manifest.items, far, key, 'far')
          if NATIVE and far.left == 0 then native.release(key, 'far') end
        end
      end
    end
    -- DEM horizon past the far ring. Its own group stays out of MissionGroup, so it never
    -- joins the static collision. A coarser ring is not scheduled until the 5 km one is checked.
    local horizonR = (NATIVE and st.horizonDem) and (st.horizonRadius or 0) or 0
    VISTA.apply(NATIVE and st.vista or nil)
    -- the plane follows the lowest ground found (down only), its climate, and a camera gone far
    local want, at = NATIVE and st.vista and st.vistaLow, S.vistaPlaneAt
    if want then
      if not at or want < at[1] - 30 or st.vistaGround ~= at[2] or (p.x - at[3]) ^ 2 + (p.y - at[4]) ^ 2 > 15000 ^ 2 then
        pcall(VISTA.plane, math.min(want, at and at[1] or want), st.vistaGround or 'forest', p.x, p.y)
      end
    elseif at then
      pcall(VISTA.plane, nil)
    end
    S.horizon = S.horizon or {}
    if horizonR > 0 then
      for key, spawned in pairs(S.horizon) do
        local info = st.horizon and st.horizon[key]
        local cx = info and info.x or spawned.x or p.x
        local cy = info and info.y or spawned.y or p.y
        -- DEM horizon stays a full ring (native wants it all round); behind culling is near/far.
        -- A block stays in native's cache (and so in st.horizon) after the car has driven into it:
        -- it goes once ground of the car's own stands in its square (LIMIT.groundUnder), hidden
        -- at once, and is not taken again while that ground is there.
        local size = spawned.size or (info and info.size) or 1000
        local covered = LIMIT.groundUnder(cx - size / 2, cy - size / 2, size, p, farR)
        if not info or covered or math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2) > horizonR + 800 then
          local name = spawned.groupName or ('E2RH_' .. key:gsub('[^%w_]', '_'))
          if covered then
            LIMIT.hideIds(LIMIT.meshesOf(spawned, 'ground'))
            buryGroup(name)
            result.horizonCovered = (result.horizonCovered or 0) + 1
          else LIMIT.bury(name, cx - size / 2, cy - size / 2, size, LIMIT.meshesOf(spawned, 'ground')) end
          spawned.dropped = true
          S.horizon[key] = nil
          LIMIT.noteDrop('horizon', key, covered and 'covered' or (not info and 'unwanted') or 'beyond', 0, speed)
          if NATIVE then native.unload(key, 'horizon') end
        end
      end
      -- (horizon blocks wait to go in a few a frame, LIMIT.horizonBatch: they have their own count of
      -- those not in yet, or they would hold the far tiles' places while they wait)
      local poolH = S.poolStarted and S.state == 'driving' and graveBacklog < 8 and not LIMIT.farTurnOff()
      if ((canRing and #S.queue < 200) or poolH) and LIMIT.ringPending('horizon') < LIMIT.horizonPending then
        local bestH, bestHD
        for key, info in pairs(st.horizon or {}) do
          if not S.horizon[key] and type(info) == 'table' and info.x and info.y then
            local d = math.sqrt((info.x - p.x) ^ 2 + (info.y - p.y) ^ 2)
            local size = info.size or 1000
            if d <= horizonR + 250 and (not bestHD or d < bestHD)
                and not LIMIT.groundUnder(info.x - size / 2, info.y - size / 2, size, p, farR) then
              bestH, bestHD = key, d
            end
          end
        end
        if bestH then
          local info = st.horizon[bestH]
          local manifest = native.manifest(bestH, 'horizon')
          if type(manifest) == 'table' and manifest.source == S.stream.region then
            loadNewMaterials(manifest.materials, manifest.stockMaterials)
            local groupName = 'E2RH_' .. bestH:gsub('[^%w_]', '_')
            local horizon = {left = #manifest.items, group = tileGroup(groupName, true), horizon = true,
              serial = info.serial, x = info.x, y = info.y, size = info.size, groupName = groupName}
            horizon.shapesLeft = LIMIT.shapeCount(manifest.items)
            horizon.shapesAll = horizon.shapesLeft
            S.horizon[bestH] = horizon
            LIMIT.countTake('horizon', bestH)
            if horizon.left == 0 then native.release(bestH, 'horizon')
            else
              for _, it in ipairs(manifest.items) do
                table.insert(S.queue, {tile = horizon, key = bestH, item = it, horizon = true, at = S.now})
              end
            end
          end
        end
      end
    end
    LIMIT.lap('ring')
    local horizonCount = 0
    for _ in pairs(S.horizon) do horizonCount = horizonCount + 1 end
    result.horizonResident = horizonCount
    -- the far view past the DEM horizon: level 0 sinks under the planned horizon (500 m tiles
    -- by their centres: 354 m short) and starts where ground round the focus is really built
    if M.far then
      local holeR = (horizonR > 0 and horizonR or (st.farRadius or 3000)) - 354
      local on = M.farEnabled ~= false
      native.farActive = on
      -- Screenshot mode: level 0 leaves out the far tiles standing along the camera's look, as
      -- far as they reach, and is planned again once their number has stood still for
      -- shotSettle s and grown by shotGrown, or stood four times as long (it is planned from the
      -- ground standing then, and they come over minutes; a plan every pause took 28 of them
      -- and 54 s of Lua in shot-02).
      M.far.builtReach = farReach
      -- (a frame that is to put in a shape file: the far view's build slice waits, far.lua M.hold)
      M.far.hold = LIMIT.shapeDue()
      if farReach then
        local count = 0
        for _, far in pairs(S.far) do if far.left == 0 then count = count + 1 end end
        local grown = math.abs(count - (S.shotFarPlanned or 0))
        if count ~= S.shotFar then S.shotFar, S.shotFarAt = count, S.now
        elseif grown > 0 and S.shotFarAt
            and S.now - S.shotFarAt >= LIMIT.shotSettle * (grown >= LIMIT.shotGrown and 1 or 4) then
          S.shotFarPlanned, M.far.refresh = count, true
        end
      else
        S.shotFar, S.shotFarAt, S.shotFarPlanned = nil, nil, nil
      end
      local okFar, errFar = pcall(M.far.update, p, native.farSource(), on and LIMIT.groundHole(p, holeR) or holeR, function(id, triangles)
        S.coll = S.coll or collision.new()
        M.farOwner = M.farOwner or {horizon = true}
        S.coll:track(M.farOwner, id, true, triangles)
      end, on, holeR, LIMIT.groundBuilt, S.stream and S.stream.tile or 500)
      if not okFar then result.farError = tostring(errFar) end
      LIMIT.releaseHeld()
      result.far = M.far.status()
      LIMIT.lap('farview')
    end
    -- Reprioritize pending work when direction changes. Ground meshes of every
    -- tile come before any plant: a nearer tile's crowns used to sit ahead of
    -- the next tile's road and the bubble painted at the forest cap.
    -- Among meshes, roads and scenes go by the car's arrival (wanted, s), a
    -- scene LIMIT.sceneLag s after its road: the buildings by the car come before
    -- the roads of a tile a kilometre ahead.
    local wanted = st.wanted or {}
    local function rank(job) return job.horizon and 2 or (job.far and 1 or 0) end
    local function due(job) return (wanted[job.key] or 1e6) + (job.scene and LIMIT.sceneLag or 0) + (job.grass and 3 * LIMIT.sceneLag or 0) end
    -- Ground, then grass and rocks, then trees. A tile of 1800 crowns used to
    -- fill the frame budget before a single tuft or stone was spawned.
    local function decorRank(job)
      local it = job.item
      if it and (it.kind == 'proc' or it.kind == 'shape') then return 0 end
      local name = it and it.name or ''
      if name:find('grass', 1, true) or name:find('rock', 1, true) then return 1 end
      return 2
    end
    -- (each job's ranks once; the whole queue again when new jobs came or every queueSortS s: sorted
    -- every frame it was 0.24 ms of each, out/perf p43-user-s --sample-drive)
    local q, fresh = S.queue, false
    for k = 1, #q do
      local job = q[k]
      if not job.dr then job.dr, job.rk, fresh = decorRank(job), rank(job), true end
    end
    if #q > 1 and (fresh or S.now - (S.queueSortedAt or -1) >= LIMIT.queueSortS) then
      S.queueSortedAt = S.now
      table.sort(q, function(a, b)
        local dra, drb = a.dr, b.dr
        -- (a near tile's meshes first. A far tile's used to share that place: built here they came
        -- one by one. Built by the pool they come by the hundred, and a near scene's trees and
        -- props waited behind every far shape: no scene 4 s ahead in 45 % of a drive's frames
        -- against 3.5 %, ab-pool-6 against ab-pool-5.)
        local ra, rb = a.rk, b.rk
        local pa, pb = dra == 0 and ra == 0, drb == 0 and rb == 0
        if pa ~= pb then return pa end
        if ra ~= rb then return ra < rb end
        local da, db = due(a), due(b)
        if da ~= db then return da < db end
        if dra ~= drb then return dra < drb end
        return (a.scene and 1 or 0) < (b.scene and 1 or 0)
      end)
    end
    LIMIT.lap('sort')
  end
end

local function stepQueue(burst)
  local frame = hptimer()
  local worked = false
  -- Retires queued by updateTiles this frame start before new crowns are added.
  -- test.genBudget (showcase stills): frame time does not matter, the place must finish loading
  -- A road due within LIMIT.roadUrgent s at the head of the queue (updateTiles sorts it) gets
  -- LIMIT.roadFloorMs however much the generator took: at 0.5 ms it spawned a piece a frame.
  local head, wanted = S.queue[1], S.status and S.status.stream and S.status.stream.wanted
  local urgent = NATIVE and head and not (head.scene or head.grass or head.far or head.horizon) and wanted
    and (wanted[head.key] or 1e6) < LIMIT.roadUrgent
  local budget = test and test.genBudget or (S.state == 'spawning' and (S.landOwed == false and LIMIT.loadQueueLastMs or LIMIT.loadQueueMs))
    or burst or math.max(urgent and LIMIT.roadFloorMs or .5, BUDGET_MS - (S.nativeMs or 0))
  -- screenshot mode, the camera at rest: the place must finish loading, the frame may be long
  if S.shotBudget and S.state == 'driving' then budget = math.max(budget, LIMIT.shotQueueMs) end
  local function over() return frame:stop() >= budget end
  local function pause() if over() then coroutine.yield() end end
  if S.co and S.job and S.job.tile.dropped then S.co, S.job = nil, nil end
  -- the far ring's own turn (LIMIT.farTurn), before the queue's shapes
  -- (not in a frame an announced shape is due in: the frame takes one shape)
  local farTook = not LIMIT.armedDue() and LIMIT.farTurn()
  if not S.co and LIMIT.shareRing() then
    -- (screenshot mode at rest: shotShare of them, in their order; a still is its distance too)
    local q, front = S.queue, 0
    for i = 1, #q do
      local job = q[i]
      if job and not (job.tile and job.tile.dropped) and (job.far or job.horizon) then
        front = front + 1
        if i > front then table.remove(q, i); table.insert(q, front, job) end
        if front >= (S.shotBudget and LIMIT.shotShare or 1) then break end
      end
    end
  end
  repeat
    if not S.co then
      local job = table.remove(S.queue, 1)
      while job and job.tile.dropped do job = table.remove(S.queue, 1) end
      if not job then break end
      -- (a shape file into the bundle of a frame that has taken one: LIMIT.bundles)
      local bundled = LIMIT.bundles(job)
      -- (or a cheap file further on rides with it, the head staying first: LIMIT.rider)
      if not bundled then
        local k = LIMIT.riderAt()
        if k then
          local rider = table.remove(S.queue, k)
          table.insert(S.queue, 1, job)
          job, bundled = rider, true
          result.riders = (result.riders or 0) + 1
        end
      end
      if not bundled and ((job.item.kind == 'proc' and not job.item.proxy) or job.item.kind == 'shape') and pairsLeft() <= 0 then
        table.insert(S.queue, 1, job)
        break
      end
      -- (a horizon block waits for its batch: LIMIT.horizonBatch)
      if not bundled and job.horizon and job.item.kind == 'shape' and S.state == 'driving' and not LIMIT.horizonRipe() then
        table.insert(S.queue, 1, job)
        break
      end
      -- (a road's shapes do not wait: the car is coming)
      if not bundled and job.item.kind == 'shape' and (S.shapeWait or 0) > 0 and S.state == 'driving'
          and (job.scene or job.grass or job.far or job.horizon) then
        table.insert(S.queue, 1, job)
        break
      end
      -- a shape file is a long step: the workers hear of it a frame ahead (LIMIT.arm)
      if not bundled and job.item.kind == 'shape' and LIMIT.heavyJob(job) and not LIMIT.arm(job, LIMIT.bundleBoost(job)) then
        table.insert(S.queue, 1, job)
        break
      end
      LIMIT.disarm(job)
      S.job = job
      local group = ((job.far or job.horizon) and ((job.item.cards and job.tile.cards) or LIMIT.skinGroup(job) or job.tile.group))
        or (job.item.decor and job.tile.decor) or (job.scene and job.tile.sceneGroup) or job.tile.group
      local layer = not (job.far or job.horizon) and ((job.scene or job.grass) and 'scene' or 'road') or nil
      S.co = coroutine.create(function(p) spawnItem(job.item, group, p, job.tile, layer) end)
      S.coBundled = bundled
    end
    -- a resume far over the budget: is it the collector (Lua heap shrinks inside it)?
    local kb0, t0 = collectgarbage('count'), hptimer()
    -- (a bundled file runs whole: the frame's budget is over by then, and it waits for nothing)
    local ok, err = coroutine.resume(S.co, S.coBundled and LIMIT.noPause or pause)
    S.coBundled = nil
    worked = true
    local resumeMs = t0:stop()
    if resumeMs > 30 then
      result.slowResumes = result.slowResumes or {}
      if #result.slowResumes < 40 then
        table.insert(result.slowResumes, {math.floor(S.now * 10) / 10, math.floor(resumeMs), math.floor(kb0),
                                          math.floor(collectgarbage('count')), S.job.item.name})
      end
    end
    if not ok then
      log('E', logTag, tostring(err))
      result.errors = (result.errors or 0) + 1
      if not S.job.far and not S.job.horizon then S.job.tile.failed = true end
    end
    -- createMesh has copied the source arrays into the engine. Retaining every
    -- vertex table in Lua made later garbage collections pause driving frames.
    if NATIVE and ok and coroutine.status(S.co) == 'dead' then S.job.item.meshes = nil end
    if coroutine.status(S.co) == 'dead' and (S.job.far or S.job.horizon) then
      S.co = nil
      S.job.tile.left = S.job.tile.left - 1
      if S.job.item.kind == 'shape' and S.job.tile.shapesLeft then S.job.tile.shapesLeft = S.job.tile.shapesLeft - 1 end
      if NATIVE and S.job.tile.left == 0 then native.release(S.job.key, S.job.horizon and 'horizon' or 'far') end
    elseif coroutine.status(S.co) == 'dead' then
      S.co = nil
      local tile = S.job.tile
      tile.left = tile.left - 1
      if S.job.grass then
        tile.grassLeft = tile.grassLeft - 1
        if NATIVE and tile.grassLeft == 0 and not tile.dropped then native.release(S.job.key, 'grass') end
      elseif not S.job.scene then tile.roadLeft = tile.roadLeft - 1 end
      if S.job.scene then
        tile.sceneLeft = tile.sceneLeft - 1
        tile.sceneComplete = tile.sceneLeft == 0 and not tile.failed
        if tile.sceneComplete and tile.i then
          -- on time: the pose (the car) has not passed the middle of the tile yet
          local fp, fv = focus()
          local size = S.stream and S.stream.tile or 500
          local past = fp and fv and ((tile.i + .5) * size - fp.x) * fv.x + ((tile.j + .5) * size - fp.y) * fv.y < 0
          local here = fp and math.floor(fp.x / size) == tile.i and math.floor(fp.y / size) == tile.j
          local name = (past and not here) and 'scenesBehind' or (past and 'scenesLate' or 'scenesOnTime')
          result[name] = (result[name] or 0) + 1
        end
        -- the far crowns no crown of the scene replaced
        if tile.sceneLeft == 0 and tile.farItems then M.farSwap(tile) end
        -- the far tile's cards go once the scene's own crowns are planted (LIMIT.cardsKeep)
        if tile.sceneLeft == 0 and tile.cardsName then tile.cardsDue = S.now + LIMIT.cardsKeep end
        -- and its buildings at once: the scene's own are in their place
        if tile.sceneLeft == 0 and tile.skinName then buryGroup(tile.skinName); tile.skinName = nil end
        if NATIVE and tile.sceneComplete then native.release(S.job.key, 'scene') end
      end
      if tile.roadLeft <= 0 and not tile.dropped and not tile.failed and not tile.roadComplete then
        tile.roadComplete = true
        if NATIVE then native.release(S.job.key, 'road') end
        tile.state = 'loaded'
        tile.loadSeconds = S.now - tile.startedAt
        S.collisionDirty = true
        result.tilesLoaded = (result.tilesLoaded or 0) + 1
        S.deliveryTimes = S.deliveryTimes or {}
        table.insert(S.deliveryTimes, tile.loadSeconds)
        if #S.deliveryTimes > 128 then table.remove(S.deliveryTimes, 1) end
        local sorted = {}
        for k, value in ipairs(S.deliveryTimes) do sorted[k] = value end
        table.sort(sorted)
        S.deliveryP99 = sorted[math.ceil(#sorted * .99)]
      end
      -- A scene's piece that is only drawn (a quiet shape file, collisionType None; a quiet mesh or a
      -- proxy) changes no collision. Each one asked for a rebuild all the same: the scene files of
      -- the tiles round the car came in one after another and the rebuilds every 2 s (COLLISION_EVERY)
      -- kept the same triangles (out/perf p17-a, p19, p21: 21-23 a drive instead of 10-11).
      local it = S.job.item
      local drawnOnly = it and ((it.kind == 'shape' and not it.solid) or (it.kind == 'proc' and it.joinsCollision == false))
      if S.job.scene and not tile.dropped and not it.decor and not drawnOnly then S.collisionDirty = true; tile.sceneDirty = true end
    end
  until over() and not (not S.co and LIMIT.bundles(S.queue[1]))
  return worked or farTook
end

-- The far ring's own turn. A far tile's ground sits in the queue behind every item of the near
-- tiles (their meshes, then their trees and props: thousands a tile, taken as the queue's Lua
-- budget allows), and at speed in a town the queue never got to it: the workers had the far tiles
-- built, and the ground 2 km ahead was still missing in 97 % of a drive's frames (ab-pool-8).
-- But a shape costs the engine's time, not that budget. So every farShapeEvery s of a drive the
-- frame's one new shape is the first far or horizon shape waiting, whatever stands before it,
-- taken before the queue's own (a near tile's shapes wait in a row of fifteen to twenty-five:
-- a turn left to "a frame the queue put no shape in" came three times in a drive, ab-pool-11).
-- Not more often while the car moves: a shape file is a frame 12-30 ms longer.
LIMIT.farShapeEvery = .3
-- With 'dynamic' shapes (LIMIT.dynamicShapes) a far file is a frame ~3-8 ms longer, not 12-30: the
-- turn comes three times as often, and twice as many far tiles may be on their way (farPendingDyn).
-- At 250 km/h through Manhattan the turn was the limit of the far ground's lead: 626 far and
-- horizon files went in in 150 s, 4.2 a second against the 3.3 one turn every 0.3 s gives alone,
-- and a far tile the near road overtook before its files were in left the city bare there
-- (r4-nyc-all: no buildings at the camera in 20 % of the frames).
LIMIT.farShapeEveryDyn = .1
LIMIT.farPendingDyn = 6
function LIMIT.farPendingNow() return LIMIT.dynamicShapes() and LIMIT.farPendingDyn or LIMIT.farPending end
function LIMIT.farTurn()
  if not S.poolStarted or S.state ~= 'driving' or LIMIT.farTurnOff() then return false end
  if pairsLeft() <= 0 or (S.shapeWait or 0) > 0 then return false end
  if S.farShapeAt and S.now - S.farShapeAt < (LIMIT.dynamicShapes() and LIMIT.farShapeEveryDyn or LIMIT.farShapeEvery) then
    local at, v = focus()
    if at and v and v:length() >= 2 then return false end
  end
  local q = S.queue
  local took, k, ripe, byHorizon, skipped = 0, 1, nil, false, false
  while k <= #q do
    local job = q[k]
    local ring = (job.far or job.horizon) and job.item.kind == 'shape' and not job.tile.dropped
    -- (a horizon block opens a frame only once a batch of them waits: LIMIT.horizonBatch)
    if ring and job.horizon and took == 0 then
      if ripe == nil then ripe = LIMIT.horizonRipe() end
      ring = ripe
      skipped = skipped or not ripe
    end
    if ring and byHorizon and took >= LIMIT.horizonBatch.n then ring = false end
    if ring and (took == 0 or LIMIT.bundles(job)) then
      if took == 0 then byHorizon = job.horizon and true or false end
      table.remove(q, k)
      local group = (job.item.cards and job.tile.cards) or LIMIT.skinGroup(job) or job.tile.group
      local ok, err = pcall(spawnItem, job.item, group, LIMIT.noPause, job.tile, nil)
      if not ok then
        log('E', logTag, tostring(err))
        result.errors = (result.errors or 0) + 1
      end
      job.tile.left = job.tile.left - 1
      if job.tile.shapesLeft then job.tile.shapesLeft = job.tile.shapesLeft - 1 end
      if NATIVE and job.tile.left == 0 then native.release(job.key, job.horizon and 'horizon' or 'far') end
      S.farShapeAt = S.now
      took = took + 1
      -- (the blocks passed over before a far file opened the frame may ride in it now)
      if took == 1 and skipped then k = 1 end
      if took == 1 then result.farTurns = (result.farTurns or 0) + 1
      else result.farTurnMore = (result.farTurnMore or 0) + 1 end
      -- more far and horizon files go into this frame while the bundle's calls fit (LIMIT.bundles):
      -- the turn took one a frame, 734 frames of p44-user-s's 1720, its ground's cards and the
      -- horizon blocks (one material, ~26 ms frames) each in a frame of their own
      if LIMIT.farTurnMoreOff() then return true end
    else
      k = k + 1
    end
    if took > 0 and k > LIMIT.rider.scan * 4 then break end
  end
  return took > 0
end
function LIMIT.farTurnMoreOff() return rawget(_G, 'E2R_FARMORE') == false or (test and test.farMore == false) or false end
function LIMIT.noPause() end
-- (test_world.py --no-far-turn, or E2R_FARTURN = false in the console: the far tiles through the
-- queue alone, for an A/B)
function LIMIT.farTurnOff()
  return rawget(_G, 'E2R_FARTURN') == false or (test and test.farTurn == false) or false
end
-- far tiles and horizon blocks whose shapes are not all in yet; the next is taken under farPending
LIMIT.farPending = 3
-- kind: 'far' or 'horizon' (nil: both)
function LIMIT.ringPending(kind)
  local n = 0
  if kind ~= 'horizon' then
    for _, tile in pairs(S.far or {}) do
      if not tile.dropped and (tile.shapesLeft or 0) > 0 then n = n + 1 end
    end
  end
  if kind ~= 'far' then
    for _, tile in pairs(S.horizon or {}) do
      if not tile.dropped and (tile.shapesLeft or 0) > 0 then n = n + 1 end
    end
  end
  return n
end
-- Horizon blocks a few a frame. A block is one material (a ~2.6 ms call) and its frame pays the
-- engine's ~10 ms for a new file all the same: 428 of p49-user-s's 1500 shape frames were a block
-- each (676 blocks). A block opens no frame of its own until `n` wait or the oldest has waited
-- `waitS` s; the frame then takes `n` (and a frame some other file opened takes them as the bundle
-- allows). horizonPending: blocks taken and not in yet (far tiles keep their own farPending).
LIMIT.horizonBatch = {n = 3, waitS = 5}
LIMIT.horizonPending = 6
function LIMIT.horizonRipe()
  local hb = LIMIT.horizonBatch
  if not hb or (hb.n or 1) <= 1 or S.state ~= 'driving' then return true end
  local n, oldest = 0, nil
  for _, job in ipairs(S.queue) do
    if job.horizon and job.item and job.item.kind == 'shape' and not (job.tile and job.tile.dropped) then
      n = n + 1
      if n >= hb.n then return true end
      if not oldest or (job.at or -1e9) < oldest then oldest = job.at or -1e9 end
    end
  end
  return n > 0 and S.now - oldest >= hb.waitS
end
function LIMIT.shapeCount(items)
  local n = 0
  for _, it in ipairs(items or {}) do
    if it.kind == 'shape' then n = n + 1 end
  end
  return n
end

-- be:reloadCollision rebuilds the static collision of the whole loaded world; the call returns in
-- ~0.2 s but the frames after it stall for seconds (route-04), more with more tiles loaded. So it
-- runs only when a loaded tile without collision is near the car (COLLISION_R); far tiles get
-- theirs with the next rebuild. tileReady() (autopilot, touchdown) needs the collision.
local COLLISION_R = 450
-- be:reloadCollision rebuilds the static collision of every ProceduralMesh in the scene,
-- in the MissionGroup or not (night-probe-11): 66 ms in Yaremche, 100-130 ms in central
-- Kyiv, +20-30 ms of physics the next frame. A rebuild is asked for only when a tile the
-- car can reach soon lacks collision; the radius grows with speed.
-- The grave queue deletes a few objects per frame; hide the old terrain immediately when the
-- replacement ground is ready so it cannot remain visible above a mountain slope meanwhile.
-- A far tile from the workers is shapes (TSStatic), not ProceduralMesh: hidden by the ids it
-- spawned (LIMIT.ownMesh). Hidden only by class, they stood over the near tile until the graves
-- reached them, and the graves delete a group from its last object, the ground first spawned
-- last (25.11).
-- the group of a far tile's item that is only drawn (its buildings), where the tile has one
function LIMIT.skinGroup(job)
  local tile, it = job.tile, job.item
  return tile and tile.skin and it.kind == 'shape' and not it.solid and not it.cards and tile.skin or nil
end
-- A far tile's buildings (E2RB_) and tree cards (E2RC_) are groups of their own that pass to the
-- near tile and outlive the far one (LIMIT.skin, LIMIT.cardsKeep). A path that dropped a tile and
-- forgot them left them standing for the session: coarse copies of the houses and trees beside
-- the near tile's own, off their places and over the road, which no reload took away (1.2.0.1
-- report, after ~5 minutes of driving). Every such group is noted when made; LIMIT.sweepDeco
-- buries the noted ones that no near or far tile names any more.
function LIMIT.noteDeco(name)
  S.decoNames = S.decoNames or {}
  S.decoNames[name] = true
end
function LIMIT.buryDeco(tile)
  if not tile then return end
  if tile.cardsName then buryGroup(tile.cardsName); tile.cardsName, tile.cardsDue = nil, nil end
  if tile.skinName then buryGroup(tile.skinName); tile.skinName = nil end
end
-- force: now (a reload); otherwise once every LIMIT.decoSweepS s
LIMIT.decoSweepS = 5
function LIMIT.sweepDeco(force)
  local names = S.decoNames
  if not names or next(names) == nil then return 0 end
  if not force and S.now - (S.decoSweepAt or -1e9) < LIMIT.decoSweepS then return 0 end
  S.decoSweepAt = S.now
  local held = {}
  for _, set in ipairs({S.tiles or {}, S.far or {}}) do
    for _, tile in pairs(set) do
      if tile.cardsName then held[tile.cardsName] = true end
      if tile.skinName then held[tile.skinName] = true end
    end
  end
  local n = 0
  for name in pairs(names) do
    if not held[name] then
      names[name] = nil
      if scenetree.findObject(name) then buryGroup(name); n = n + 1 end
    end
  end
  if n > 0 then
    result.decoOrphans = (result.decoOrphans or 0) + n
    if log then log('W', logTag, string.format('buried %d far building/card groups no tile held', n)) end
  end
  return n
end
function LIMIT.hideFarGround(far)
  if not far then return end
  local ids = LIMIT.meshesOf(far, 'ground')
  if ids then return LIMIT.hideIds(ids) end
  local group = far.group
  if not group then return end
  for i = 0, group:getCount() - 1 do
    local obj = group:getObject(i)
    if obj then pcall(function() if obj:getClassName() == 'ProceduralMesh' then obj:setHidden(true) end end) end
  end
end

-- Tiles taken again (result.takes {near|far|horizon = {taken, again}}): a tile built, dropped and built
-- once more is its files loaded twice (the far ring behind the car at 15 m/s: LIMIT.farBack)
function LIMIT.countTake(kind, key)
  local seen = S.takenKeys or {}
  S.takenKeys = seen
  local id = kind .. ':' .. key
  local n = (seen[id] or 0) + 1
  seen[id] = n
  local t = result.takes or {}
  result.takes = t
  local row = t[kind] or {0, 0}
  t[kind] = row
  row[1] = row[1] + 1
  if n > 1 then
    row[2] = row[2] + 1
    -- (result.takesLog: kind, key, s since it went, why it went, m from the car and m/s then)
    local drop = S.dropNotes and S.dropNotes[id]
    local log = result.takesLog or {}
    result.takesLog = log
    if #log < 400 then
      log[#log + 1] = {kind, key, drop and math.floor(S.now - drop[1]) or -1, drop and drop[2] or '?',
        drop and math.floor(drop[3] or 0) or -1, drop and math.floor((drop[4] or 0) * 10) / 10 or -1, math.floor(S.now)}
    end
  end
end
-- a far tile past farKeepM behind the way the car last went (S.farDir)
function LIMIT.farBack(cx, cy, d, p)
  local fd = S.farDir
  return fd ~= nil and d > LIMIT.farKeepM and ((cx - p.x) * fd[1] + (cy - p.y) * fd[2]) < 0
end
function LIMIT.noteDrop(kind, key, why, d, speed)
  local notes = S.dropNotes or {}
  S.dropNotes = notes
  notes[kind .. ':' .. key] = {S.now, why, d, speed}
end

-- A tile's meshes and shapes by what they are (spawnItem): a near tile's 'road' and 'scene', a far
-- tile's or a horizon block's 'ground' (all that is not its trees' 'cards').
function LIMIT.ownMesh(tile, key, id)
  if not tile then return end
  local own = tile.meshIds
  if not own then own = {}; tile.meshIds = own end
  key = key or 'ground'
  local list = own[key]
  if not list then list = {}; own[key] = list end
  list[#list + 1] = id
end
function LIMIT.meshesOf(tile, key) return tile and tile.meshIds and tile.meshIds[key] or nil end
function LIMIT.hideIds(ids)
  if not ids then return end
  for k = 1, #ids do
    local obj = scenetree.findObjectById(ids[k])
    if obj then obj:setHidden(true) end
  end
end

-- Ground of the car's own stands in the square: a near tile's road layer, or a far tile of the
-- ring (its centre within farR of p) whose ground is in. A horizon block (a 100 m lattice of the
-- DEM, no collision) over such ground lay up to a metre over a hollow's own ground: the car sank
-- in a flat grey-green plane among the near tile's houses (25.11).
function LIMIT.groundUnder(x0, y0, size, p, farR)
  local t = S.stream and S.stream.tile or 500
  for i = math.floor(x0 / t + 1e-6), math.floor((x0 + size) / t - 1e-6) do
    for j = math.floor(y0 / t + 1e-6), math.floor((y0 + size) / t - 1e-6) do
      local key = i .. '_' .. j
      local near = S.tiles[key]
      if near and near.roadComplete and not near.dropped and not near.failed then return true end
      local far = S.far and S.far[key]
      if far and p and farR and not far.dropped and LIMIT.groundIn(far)
          and ((i + .5) * t - p.x) ^ 2 + ((j + .5) * t - p.y) ^ 2 <= farR * farR then return true end
    end
  end
  return false
end

function LIMIT.ingestGrassChunks(tiles, p)
  if not native.grassChunkState or not native.takeGrassChunk then return end
  local bestKey, bestDistance
  for key, tile in pairs(tiles) do
    local version, pending = native.grassChunkState(key)
    if version and tile.grassEarlyVersion ~= version then
      if tile.grassEarlyOwner then
        tile.grassEarlyOwner.dropped = true
        getDetailStream():remove(tile.grassEarlyOwner)
      end
      tile.grassEarlyVersion = version
      tile.grassEarlyOwner = {decor = tile.decor}
    end
    if version and pending then
      local cx, cy = tileCentre(tile.i, tile.j)
      local d = (cx - p.x) ^ 2 + (cy - p.y) ^ 2
      if not bestDistance or d < bestDistance then bestKey, bestDistance = key, d end
    end
  end
  if bestKey then
    local chunk, tile = native.takeGrassChunk(bestKey), tiles[bestKey]
    if chunk and tile and tile.grassEarlyOwner then
      loadNewMaterials(nil, chunk.stockMaterials)
      for _, it in ipairs(chunk.items or {}) do getDetailStream():add(tile.grassEarlyOwner, it) end
    end
  end
end

function LIMIT.collisionRadius(v)
  local speed = v and v:length() or 0
  return math.max(650, math.min(1600, speed * ((S.deliveryP99 or 2) + 10) + 400))
end

-- a near road or its buildings, still in the queue (not grass, the far ring or the horizon)
function LIMIT.nearQueued()
  local q = S.queue
  if not q then return false end
  for i = 1, #q do
    local job = q[i]
    if job and not (job.tile and job.tile.dropped) and not job.grass and not job.far and not job.horizon then
      return true
    end
  end
  return false
end

-- Deliver the nearest finished grass first; pairs() order can otherwise put a remote
-- tile ahead of the one under the car when several finish together.
function LIMIT.nextGrass(tiles, grass, wanted)
  local best, due
  for key, tile in pairs(tiles or {}) do
    if grass[key] and tile.sceneStarted and not tile.grassStarted and not tile.dropped then
      local priority = (wanted and wanted[key]) or 1e6
      if not best or priority < due or (priority == due and key < best) then best, due = key, priority end
    end
  end
  return best
end

-- true when this open gate may insert into the scene. Near roads and buildings go on every
-- open gate: a packet once a second left tiles unpainted however long the car waited, because
-- the far view's bands took the only slot and three meshes a second never caught a city.
-- Nearby grass waits a quarter second; the far ring and horizon wait a second. A road due
-- inside roadUrgent is marked so its own floor applies. An early decor slot is yielded.
function LIMIT.allowSpawn(gate, deferYield)
  if not gate then return true end
  local head
  local q = S.queue
  if q then
    for i = 1, #q do
      local job = q[i]
      if job and not (job.tile and job.tile.dropped) then head = job; break end
    end
  end
  local wanted = S.status and S.status.stream and S.status.stream.wanted
  local urgent = head and not (head.scene or head.grass or head.far or head.horizon)
    and wanted and (wanted[head.key] or 1e6) < LIMIT.roadUrgent
  S.urgentRoad = urgent and true or false
  local interval = head and head.grass and not (head.far or head.horizon) and .25 or 1
  if LIMIT.nearQueued() or S.urgentRoad or S.now - (S.burstAt or -1e9) >= interval then return true end
  if not deferYield then gate:yield() end
  return false
end

-- While the city is still queued, the far view still gets one open gate in four: taking
-- none left the horizon frozen for the whole drive, and taking every one left the streets blank.
-- The far ring's own tiles sit behind every near job in the spawn queue, so a city drive
-- never reached them. Every fifth near burst pulls one ring tile to the front.
function LIMIT.shareRing()
  if not LIMIT.nearQueued() then return false end
  S.ringShare = (S.ringShare or 0) + 1
  -- (screenshot mode at rest: every other burst is the distance's. With the tile workers the
  -- far tiles are built long before this queue reaches them, and at 90 km/h in a town the ground
  -- 2 km ahead is still missing in 97 % of the frames; every other burst for them made it 93 %
  -- and the scenes 8 s ahead late in 7.6 % of the frames against 1.1 %, ab-pool-9 against -8.
  -- What they need is a turn of their own, not a larger share of this one.)
  return S.ringShare % (S.shotBudget and 2 or 5) == 0
end

-- Where the far view's level 0 may start round p: the planned DEM horizon (maxR), or nearer
-- while ground there is still missing. Ground counts as in when the near tile's road layer is
-- complete, or its far-ring tile or DEM-horizon block is fully spawned. The planned radius alone
-- left a disc of nothing round the city while the ring was queued (13.11, farM 8000).
-- Rechecked twice a second or after 50 m: ~500 cells and their keys.
function LIMIT.groundHole(p, maxR)
  local g = S.groundHole
  if g and g.max == maxR and S.now - g.at < .5 and (g.x - p.x) ^ 2 + (g.y - p.y) ^ 2 < 2500 then return g.r end
  local r = M.far.groundReach(p, maxR, LIMIT.groundBuilt, S.stream and S.stream.tile or 500)
  S.groundHole = {at = S.now, x = p.x, y = p.y, max = maxR, r = r}
  result.farHole = math.floor(r)
  return r
end

-- the ground of cell (i, j), centre (x, y), is in (see groundHole)
function LIMIT.groundBuilt(i, j, x, y)
  local key = i .. '_' .. j
  local near = S.tiles[key]
  if near and near.roadComplete and not near.dropped and not near.failed then return true end
  local ring = S.far and S.far[key]
  if ring and not ring.dropped and LIMIT.groundIn(ring) then return true end
  local h = S.horizon
  local block = h and (h[string.format('h1000:%d_%d', math.floor(x / 1000), math.floor(y / 1000))] or h['h500:' .. key])
  return block and not block.dropped and LIMIT.groundIn(block) or false
end
-- A far tile's or a horizon block's ground is in: every item of it, or, built by a worker, every
-- shape of it. The shapes are its ground, roads and houses, and come in by the far ring's own
-- turn; its trees stay in the queue behind the near tiles' and may follow much later.
function LIMIT.groundIn(tile)
  return tile.left == 0 or ((tile.shapesAll or 0) > 0 and tile.shapesLeft == 0)
end

-- A ground group leaving while the far view in sight still has its hole over it stays until a far
-- batch without that hole is in. far-hole-01: the camera jumped 5 km, the city tiles unloaded, and
-- the old batch, built round them, showed the sky for the seconds its rebuild takes (2.2 ms a
-- frame). x0, y0, size: the group's square. Held groups do not count as built ground.
function LIMIT.bury(name, x0, y0, size, ids)
  S.groundHole = nil   -- the reach changed: a build starting now must not take the old one
  local g = LIMIT.underFar(x0, y0, size) and scenetree.findObject(name)
  if not g then return buryGroup(name) end
  g:setName('')
  S.held = S.held or {}
  table.insert(S.held, {g = g, x0 = x0, y0 = y0, size = size, at = S.now, ids = ids})
  result.heldGround = (result.heldGround or 0) + 1
end

function LIMIT.underHole(hole, x0, y0, size)
  if not hole then return false end
  local dx = math.max(x0, math.min(hole[1], x0 + size)) - hole[1]
  local dy = math.max(y0, math.min(hole[2], y0 + size)) - hole[2]
  if dx * dx + dy * dy < hole[3] * hole[3] then return true end
  -- past the disc level 0 also leaves out the cells built when it was planned (far.lua cellsBuilt)
  local cells = hole[5]
  if not cells then return false end
  local t = cells.t
  for i = math.floor(x0 / t), math.floor((x0 + size - .01) / t) do
    local col = cells.set[i]
    if col then
      for j = math.floor(y0 / t), math.floor((y0 + size - .01) / t) do
        if col[j] then return true end
      end
    end
  end
  return false
end

-- the square lies under the hole in sight or under the one of the batch going in
function LIMIT.underFar(x0, y0, size)
  local far = M.far
  if not (far and far.shownHole) then return false end
  return LIMIT.underHole(far.shownHole(), x0, y0, size) or LIMIT.underHole(far.pendingHole(), x0, y0, size)
end

-- Held ground goes to the graves once neither far hole covers its square, once a new tile has put
-- its ground there again, after 30 s, or with force (the world is left). Ground still held under
-- the hole in sight makes that hole stale: the far view rebuilds without waiting for 200 m.
function LIMIT.releaseHeld(force)
  local held = S.held
  if not held or #held == 0 then
    if M.far then M.far.stale = false end
    return
  end
  local stale, shown = false, M.far and M.far.shownHole and M.far.shownHole()
  local t = S.stream and S.stream.tile or 500
  for k = #held, 1, -1 do
    local h = held[k]
    local x, y = h.x0 + h.size / 2 - 1, h.y0 + h.size / 2 - 1
    if force or S.now - h.at > 30 or not LIMIT.underFar(h.x0, h.y0, h.size)
        or LIMIT.groundBuilt(math.floor(x / t), math.floor(y / t), x, y)
        or LIMIT.groundUnder(h.x0, h.y0, h.size) then
      -- a near tile in any part of the square: a held horizon block stood over its houses
      LIMIT.hideIds(h.ids)
      S.graves = S.graves or {}
      table.insert(S.graves, h.g)
      table.remove(held, k)
    elseif LIMIT.underHole(shown, h.x0, h.y0, h.size) then
      stale = true
    end
  end
  if M.far then M.far.stale = stale end
  result.heldNow = #held
end

-- A near tile built again in place (M.tileAgain) stands until the new one does. Its groups lose
-- their names (tileGroup empties a group it finds by name) and its table leaves S.tiles, not
-- dropped: collision.lua keeps an owner that is not dropped, so the car goes on standing on it.
-- stageWait: s a tile stands with no new tile of its key begun, once the car is stageFar m from
-- it (the car has left meanwhile; near the car it stands on: a build that fails must not take
-- the road from under the car); stageScene: s its buildings stand after its road went, when the
-- new scene does not come.
LIMIT.stageWait, LIMIT.stageScene, LIMIT.stageFar = 30, 60, 400
function LIMIT.stageAway(tile)
  local veh = getPlayerVehicle(0)
  local p = veh and veh:getPosition()
  if not (p and tile.i) then return true end
  local size = S.stream and S.stream.tile or 500
  local dx = math.max(tile.i * size - p.x, 0, p.x - (tile.i + 1) * size)
  local dy = math.max(tile.j * size - p.y, 0, p.y - (tile.j + 1) * size)
  return dx * dx + dy * dy > LIMIT.stageFar * LIMIT.stageFar
end
function LIMIT.stage(key, tile)
  if M.swapInPlace == false or not tile.roadComplete or tile.failed then return false end
  S.staging = S.staging or {}
  if S.staging[key] then
    -- (built again while the tile before it still stands: the one that stands is the older one,
    -- unless this one has its road in already)
    if not tile.collided then return false end
    LIMIT.unstage(key, 'all')
    S.staging = S.staging or {}
  end
  local stage = {tile = tile, at = S.now, groups = {}}
  for _, prefix in ipairs({'E2RT_', 'E2RD_', 'E2RS_'}) do
    local g = scenetree.findObject(prefix .. key)
    if g then g:setName(''); stage.groups[prefix] = g end
  end
  S.staging[key] = stage
  result.staged = (result.staged or 0) + 1
  return true
end

-- what: 'road' (its ground, its roads and their decor go: the new tile's collide) or 'all'
function LIMIT.unstage(key, what)
  local stage = S.staging and S.staging[key]
  if not stage then return end
  S.graves = S.graves or {}
  local function bury(prefix, layer)
    local g = stage.groups[prefix]
    if not g then return end
    stage.groups[prefix] = nil
    -- (out of sight at once: the graves are dug a few dozen objects a frame)
    if layer then LIMIT.hideIds(LIMIT.meshesOf(stage.tile, layer)) end
    table.insert(S.graves, g)
  end
  bury('E2RT_', 'road'); bury('E2RD_')
  stage.roadGone = stage.roadGone or S.now
  if what == 'all' then
    bury('E2RS_', 'scene')
    stage.tile.dropped = true
    S.staging[key] = nil
    S.removedCollision = true
    if next(S.staging) == nil then S.staging = nil end
  end
  S.collisionDirty = true
end

function LIMIT.stagingStep(force)
  local staging = S.staging
  if not staging then return end
  local keys = {}
  for key in pairs(staging) do keys[#keys + 1] = key end
  for _, key in ipairs(keys) do
    local stage, new = staging[key], S.tiles[key]
    if force or (not new and S.now - stage.at > LIMIT.stageWait and LIMIT.stageAway(stage.tile)) then
      LIMIT.unstage(key, 'all')
    elseif new and new.failed then
      -- (the new tile did not load: the old one stands while the car is near it)
      if LIMIT.stageAway(stage.tile) then LIMIT.unstage(key, 'all') end
    elseif new then
      if new.roadComplete and not stage.roadGone then
        stage.roadAt = stage.roadAt or S.now
        -- (collided: the last collision rebuild took the new road; a tile no point is near
        -- never collides, so its old road goes a few seconds after the new one is in)
        if new.collided or S.now - stage.roadAt > 6 then LIMIT.unstage(key, 'road') end
      end
      if stage.roadGone then
        if new.sceneComplete then
          stage.sceneAt = stage.sceneAt or S.now
          if new.sceneCollided or S.now - stage.sceneAt > 4 then LIMIT.unstage(key, 'all') end
        elseif S.now - stage.roadGone > LIMIT.stageScene then
          LIMIT.unstage(key, 'all')
        end
      end
    end
  end
end

-- true on the frame after a ring burst, so updateTiles can start one far or horizon
-- tile while the city queue is still deep. shareRing itself runs later, in the spawn.
function LIMIT.ringTurn()
  local n = S.ringShare or 0
  if not LIMIT.nearQueued() or n == 0 or n % (S.shotBudget and 2 or 5) ~= 0 then return false end
  S.ringShare = n + 1
  return true
end

function LIMIT.shareFar()
  if not LIMIT.nearQueued() then return true end
  S.farShare = (S.farShare or 0) + 1
  return S.farShare % 4 == 0
end

-- Forest commits while the near queue is short, and at least once a second when it is not,
-- so crowns are not postponed until the car stops.
function LIMIT.shareForest()
  if not LIMIT.nearQueued() or #(S.queue or {}) < 12 then return true end
  return S.now - (S.forestCommitAt or -10) >= 1
end

-- Natively a rebuild keeps only the tiles round the car, a parked car and the traffic
-- (collision.lua: central Kyiv 133 + 34 ms -> ~40 + 12 ms). Collision has to stay ahead of
-- the next rebuild, not of the generator: the car's reach grows with speed, and the tiles it
-- leaves out are rebuilt with collision once one of them comes within `want`.
-- The proxy cells (a building's shell, the ground under the drawn one, a parked car's box) each point
-- asks for and keeps, in cells round it, below 0 none (collision.lua slots 7 and 8; the car and the
-- player's car left elsewhere: collision.WANT_RING and KEEP_RING). Of p23's rebuilds asked by a
-- proxy, most came round a parked car (gameplay_parking moves them ahead of the player) or the road
-- point 300 m ahead, not round the car: a car parked or in traffic is on its own cell, a point ahead
-- keeps its cell (if a rebuild comes) but never asks for one.
-- the road's collision cells (tileshapes.lua CELLS.road, built in the workers): where a parked car
-- has ground, collision.lua cellActive
LIMIT.roadCell = 64
LIMIT.proxyRings = {ahead = {1, 2}, lane = {-1, 0}, other = {0, 1}}
local function collisionPoints(p, v)
  local points = {}
  if not p then return points end
  local speed = v and v:length() or 0
  local want = math.min(1600, math.max(LIMIT.collisionWant, speed * LIMIT.collisionLead + 100))
  -- a scene spawned since the last rebuild asks for one only nearer: at 250 km/h a road, then its
  -- scene, then the rows beside it each asked within 6 s and the rebuilds came every 2 s
  local sceneWant = math.min(want, math.max(LIMIT.collisionWant, speed * LIMIT.collisionSceneLead + 100))
  -- the descent waits for collision on every tile within 500 m of the spawn (tick)
  if S.state ~= 'driving' then want, sceneWant = math.max(want, 750), math.max(want, 750) end
  local C = LIMIT.collisionScene
  if S.state == 'driving' and speed >= C.fast then
    -- At speed the buildings and fences of a tile join only round a point `ahead` s in front of
    -- the car (`want` s of the car's travel round it, kept `margin` m further), and the car's own
    -- tile and those within `side` m: Kyiv at 69 m/s kept 8-10 tiles' walls (150-270k triangles)
    -- in every rebuild, 2/3 of its 50-130 ms.
    -- The ground and roads the same way: within `roadSide` m of the car (kept to `roadKeep`) and
    -- `roadLane` m either side of its heading out to `want` (kept a margin further): the tiles
    -- behind and beside the car were half of the 55-100k road triangles a rebuild kept.
    local dx, dy = v.x / speed, v.y / speed
    local lead, around = speed * C.ahead, speed * C.want + 50
    points[1] = {p.x, p.y, C.roadSide, C.roadKeep, 0, C.side}
    -- (slots 7 and 8: the point's own rings of proxy cells to ask for and to keep, collision.lua)
    local R = LIMIT.proxyRings
    points[2] = {p.x + dx * lead, p.y + dy * lead, -1, -1, around, around + C.margin, R.ahead[1], R.ahead[2]}
    local reach = want + (C.laneMargin or LIMIT.collisionMargin)
    for k = 1, math.ceil(reach / C.roadStep) do
      local d = math.min(k * C.roadStep, reach)
      points[#points + 1] = {p.x + dx * d, p.y + dy * d, d <= want and C.roadLane or -1, C.roadLane + C.roadStep / 2, -1, -1,
        R.lane[1], R.lane[2]}
    end
  else
    points[1] = {p.x, p.y, want, want + LIMIT.collisionMargin, sceneWant, want + LIMIT.collisionMargin}
  end
  local vw, vk = LIMIT.vehicleCollision[1], LIMIT.vehicleCollision[2]
  -- the player's car while the camera is elsewhere keeps its buildings; other cars only the ground
  if S.heldCar then points[#points + 1] = {S.heldCar[1], S.heldCar[2], vw, vk, vw, vk} end
  pcall(function()
    for k = 0, be:getObjectCount() - 1 do
      -- a car the parking pool has hidden needs no ground where it was left
      local obj = be:getObject(k)
      if obj:getActive() and not (M.workers and M.workers.is(obj:getID())) then
        -- parked cars and traffic: ground under them and a couple of seconds round them (a 300 m
        -- disc each kept 3x3 city tiles in every rebuild); the player's car is points[1]
        local q = obj:getPosition()
        points[#points + 1] = {q.x, q.y, LIMIT.otherCars[1], LIMIT.otherCars[2], -1, -1,
          LIMIT.proxyRings.other[1], LIMIT.proxyRings.other[2]}
      end
    end
  end)
  return points
end

-- The engine's rebuild of the static collision, without the grass's hidden block (turf.lua
-- sinkForCollision: it goes far down for the call and back)
function LIMIT.reloadCollision()
  local restore = detail.turf and detail.turf.sinkForCollision and detail.turf.sinkForCollision()
  local ok, err = pcall(be.reloadCollision, be)
  if restore then restore() end
  if not ok then error(err) end
  -- (the physics has every square of the block as it is now: turf.lua solidDue)
  if detail.turf and detail.turf.solidified then detail.turf.solidified() end
end

-- The block became the wheels' ground over a car that stood on the net under it (turf.lua
-- GROUND_SET.physics): on Hoverla the car landed on a path a minute before the block had its
-- squares, and was left 2.3 m underground. Once the physics has the block, a car more than
-- LIMIT.buried m under its surface is put on it. (A tunnel's tube has no squares: the block is far
-- below there, and the car is left alone.)
-- The land on the engine's block (turf.lua GROUND v2, 2.12): a near tile brings its lattice land
-- with its road (generator.lua roads.land, item.land: shapes of their own, tileshapes.lua) and its
-- grid of the block's samples right after it (VEG.groundGrid, native.lua REMOTE.ground). The
-- lattice land is drawn until the block holds the tile, and again when it lets the tile go: a
-- tile is never without ground, and the near world reaches as far as the player set it (the
-- block's reach capped it at 700 m before: a near tile outside the block had no ground at all).
function LIMIT.groundTune(tune) return tune end
-- a near tile's land object: hidden at once if the block holds the tile already
function LIMIT.ownLand(tile, obj)
  if not tile then return end
  LIMIT.ownMesh(tile, 'land', obj:getID())
  if tile.landHidden then obj:setHidden(true) end
end
-- the tile's lattice land shown or hidden
function LIMIT.showLand(tile, show)
  local ids = LIMIT.meshesOf(tile, 'land')
  tile.landHidden = not show or nil
  for k = 1, ids and #ids or 0 do
    local obj = scenetree.findObjectById(ids[k])
    if obj then obj:setHidden(not show) end
  end
end
-- Every frame: the land of the tiles the block took or let go since the last look
function LIMIT.landStep()
  local turf = detail.turf
  if not (turf and turf.holds) then return end
  local rev = turf.heldRevision or 0
  if rev == LIMIT.landRev then return end
  LIMIT.landRev = rev
  for key, tile in pairs(S.tiles) do
    local hide = turf.GROUND and turf.holds(key) and not tile.dropped or false
    if (tile.landHidden or false) ~= hide then LIMIT.showLand(tile, not hide) end
  end
end
-- A near tile leaves the world (show: it is staged, its objects stay in sight a while longer)
function LIMIT.landGone(key, tile, show)
  local turf = detail.turf
  if turf and turf.removeGround then turf.removeGround(key) end
  if show and tile.landHidden then LIMIT.showLand(tile, true) end
end
-- The land of a tile whose road the world has (native.lua REMOTE.ground)
function LIMIT.onGround(key, grid)
  local tile, turf = S.tiles[key], detail.turf
  if tile and not tile.dropped and turf and turf.takeGround then turf.takeGround(key, grid) end
end
if native then native.onGround = LIMIT.onGround end
LIMIT.buried, LIMIT.netMost = .5, 3
function LIMIT.unbury()
  local turf = detail.turf
  if not (turf and turf.GROUND and not turf.PHYSICS_FREE and core_terrain and core_terrain.getTerrainHeight) then return end
  local veh = getPlayerVehicle(0)
  if not veh then return end
  local p = veh:getPosition()
  local h = core_terrain.getTerrainHeight(vec3(p.x, p.y, 0))
  if not h or p.z >= h - LIMIT.buried or h - p.z > 30 then return end
  -- A car in a tunnel is under the land too, and was put on the hill over it (Mexico City, Supervía
  -- Poniente). By the mouth the block's square is a hole; farther in the car is deeper than the
  -- collision net mostly lies (LIMIT.netMost m), has the tunnel's floor under its wheels and its
  -- roof overhead, below the land. (22.12: without the roof a car on a net deeper than that, 6 m on
  -- the proving ground, was taken for one in a tunnel and stayed under the land.)
  if turf.emptyAt and turf.emptyAt(p.x, p.y) then return end
  if h - p.z > LIMIT.netMost and castRayStatic then
    local function solid(way, far)
      local ok, d = pcall(castRayStatic, vec3(p.x, p.y, p.z + 1), vec3(0, 0, way), far)
      return ok and type(d) == 'number' and d < far
    end
    if solid(-1, 3) and solid(1, h - p.z - 1.1) then return end
  end
  local q = quat(veh:getRotation())
  veh:setPositionRotation(p.x, p.y, h + .35, q.x, q.y, q.z, q.w)
  S.unburied = (S.unburied or 0) + 1
end

local function updateCollision()
  local p, v = focus()
  local size = S.stream and S.stream.tile or 500
  local points = NATIVE and collisionPoints(p, v) or {}
  local missing, missWho = false, nil
  if NATIVE and S.coll then missing, missWho = S.coll:missingProxies(points) end
  if not S.collisionDirty and not missing and not S.turfSync then return end
  -- the proxy stays hidden until a rebuild. Waiting the full gap left the car on a tile
  -- whose texture was already there and whose collision was not (a fall at 250 km/h).
  -- The grass's hidden block (turf.lua) moved or went: the physics keeps the block it had at the
  -- last rebuild, its heights and its place, until the next (turf_sync probe 25.11: the floor of
  -- the physics' block 3 m under the block's own, 278 points of 278, and right after a rebuild).
  -- Moved onto the road beside it, the old lawn was a row of invisible steps along the kerb,
  -- 0.3-1.5 m high on the lawn's 2 m squares, that stayed while nothing else asked for a rebuild
  -- (collide-01: 48 s with the car stuck against one). It is rebuilt in the frame it moved.
  local wait = S.turfSync and 0 or COLLISION_EVERY
  if S.state == 'driving' and p then
    local i, j = tileOf(p.x, p.y)
    local under = S.tiles[i .. '_' .. j]
    if under and under.state == 'loaded' and not under.collided and not under.failed and under.manifest
        and not under.manifest.empty and itemCount(under.manifest) > 0 then
      wait = 0
    end
  end
  if S.now - S.collisionAt < wait then return end
  local fast = S.stream and S.stream.generator
  local radius = fast and LIMIT.collisionRadius(v) or COLLISION_R
  -- the descent waits for collision on every tile within 500 m of the spawn (tick): a corner
  -- tile's centre is up to ~1060 m away, and when such a tile came in last nothing else asked for
  -- a rebuild and the landing waited forever (native-perf-10)
  if S.state ~= 'driving' then radius = math.max(radius, 500 * math.sqrt(2) + S.stream.tile * 0.71) end
  local near = missing or S.removedCollision or S.turfSync or false
  -- (why: m a proxy round a point not in, x what went, t the grass's block, r a road, s a scene)
  local why = (missing and ('m' .. tostring(missWho or '')) or '') .. (S.removedCollision and 'x' or '') .. (S.turfSync and 't' or '')
  for _, tile in pairs(S.tiles) do
    local empty = tile.manifest.empty or itemCount(tile.manifest) == 0
    if NATIVE then
      -- (a road met only through its cells' proxies, tileshapes.lua CELLS, asks through them)
      if tile.state == 'loaded' and not tile.collided and not empty and (tile.solidIds and #tile.solidIds > 0) then
        if #points == 0 or collision.within(tile, points, size, 3) then near = true; why = why .. 'r'; break end
      elseif fast and tile.sceneIds and #tile.sceneIds > 0 and (tile.sceneDirty or not tile.sceneCollided) then
        if #points == 0 or collision.within(tile, points, size, 5) then
          near = true; why = why .. (tile.sceneDirty and 's' or 'S'); break
        end
      end
      -- a tile whose collision is all in cell proxies (tileshapes.lua CELLS road and scene) has
      -- nothing of its own for a rebuild to take: the proxies near the points are in when none is
      -- missing (missingProxies above), and it is met as a rebuild would have marked it. Without
      -- this nothing asked for a rebuild once its cells were in, and the descent waited for the
      -- corner tiles' flag for good (out/perf p26-vk-a: 300 s, 'Descent exceeded')
      if not missing and tile.state == 'loaded' and tile.roadComplete and not tile.failed and not empty
          and not (tile.solidIds and #tile.solidIds > 0) then
        if not tile.collided then tile.collided = collision.solid(tile, points, size) end
        if not (tile.sceneIds and #tile.sceneIds > 0) and not tile.sceneCollided then
          tile.sceneCollided = collision.sceneSolid(tile, points, size)
        end
      end
    else
      if tile.state == 'loaded' and not tile.collided and not empty then
        local cx, cy = tileCentre(tile.i, tile.j)
        if not p or math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2) <= radius then near = true; break end
      end
      -- buildings/ground next to the car get theirs soon; far scenery waits for a road rebuild
      if fast and tile.sceneDirty and p then
        local cx, cy = tileCentre(tile.i, tile.j)
        if math.sqrt((cx - p.x) ^ 2 + (cy - p.y) ^ 2) <= 400 then near = true; break end
      end
    end
  end
  if not near then return end
  -- a rebuild is a long step: the workers hear of it a frame ahead (LIMIT.arm), unless the car
  -- stands on ground that has none yet
  if wait > 0 and not LIMIT.arm('collision', S.collisionLastMs or 40) then return end
  LIMIT.disarm('collision')
  local timer = hptimer()
  if NATIVE then
    S.coll = S.coll or collision.new()
    S.coll:rebuild(points, size, function(id) return scenetree.findObjectById(id) end, LIMIT.reloadCollision)
    result.collisionHidden = S.coll.lastHidden
  else
    LIMIT.reloadCollision()
  end
  local ms = timer:stop()
  if NATIVE and S.state == 'driving' then
    -- each rebuild while driving: s, ms, tiles kept, objects hidden, kilo-triangles kept by layer
    result.collisionLog = result.collisionLog or {}
    if #result.collisionLog < 80 then
      local k = {}
      for slot, n in pairs(S.coll.lastKept or {}) do k[slot] = math.floor(n / 1000) end
      table.insert(result.collisionLog, {math.floor(S.now * 10) / 10, math.floor(ms), S.coll.lastSolid, S.coll.lastHidden, k,
        why, math.floor(v and v:length() or 0), #points})
    end
  end
  LIMIT.did('collision')
  S.collisionLastMs = ms
  result.reloadCollisionMs = math.max(result.reloadCollisionMs or 0, ms)
  result.collisionReloads = (result.collisionReloads or 0) + 1
  result.collisionMsSum = (result.collisionMsSum or 0) + ms
  local left = false
  for _, tile in pairs(S.tiles) do
    if tile.roadComplete and not tile.failed then
      tile.collided = not NATIVE or collision.solid(tile, points, size)
      left = left or not tile.collided
    end
    tile.sceneDirty = false
    tile.sceneCollided = not NATIVE or collision.sceneSolid(tile, points, size)
    left = left or (fast and tile.sceneIds and #tile.sceneIds > 0 and not tile.sceneCollided)
  end
  -- natively the tiles left out keep the check running as the car moves
  S.collisionDirty, S.collisionAt = NATIVE and left, S.now
  S.removedCollision, S.turfSync = false, false
  return true
end

local function tileLoadedAt(x, y, offRoad)
  local i, j = tileOf(x, y)
  local t = S.tiles[i .. '_' .. j]
  -- an off-road landing (native.lua: no road within reach) stands on a tile of ground alone
  return t and not t.failed and t.roadComplete and t.collided and (offRoad or t.manifest.drivable ~= false)
end

-- --- texture packs (fast generator) -----------------------------------------------------------------
-- packs.json (earthng/fast_art.py): pack -> material -> stage-0 fields. A switch rewrites the
-- fields of the loaded materials in place; no tile is rebuilt or reloaded.
-- Button names come from here first (the labels in packs.json are escaped JSON strings); a pack
-- the table does not know shows its packs.json label or its id.
local PACK_LABELS_EN =
  {real = 'Realistic', toon = 'Cartoon', model = 'Mock-up', synth = 'Synthwave', pixel = 'Retro City',
   night = 'Night', rain = 'Rain', cyber = 'Cyberpunk', winter = 'Winter', autumn = 'Autumn'}
local PACK_LABELS_UK =
  {real = 'Реальний', toon = 'Мультяшний', model = 'Макет', synth = 'Синтвейв', pixel = 'Ретро-місто',
   night = 'Ніч', rain = 'Дощ', cyber = 'Кіберпанк', winter = 'Зима', autumn = 'Осінь'}
-- {id, packs.json label or nil}
local PACK_NAMES = {}
for _, name in ipairs({'real', 'toon', 'model', 'synth', 'pixel', 'night', 'rain', 'cyber', 'winter', 'autumn'}) do
  table.insert(PACK_NAMES, {name})
end
-- Street lights of a night pack: a pool of lights moved onto the lamps nearest the camera
-- (env.lights: colors, radius, brightness, height, count). Lamps are noted as tiles spawn them.
-- A lamp is a SpotLight aimed down, as the game's own Italy level lights its road lamps
-- (range 30, cone 100/140 degrees, brightness = lumens / 5000; 6000 lm is the pool's lamp).
-- A PointLight lit a pool under each lamp and left the road between two lamps dark.
-- env.lights.spot = false keeps the PointLights.
-- (LIMIT.lamp: world.lua's chunk is at Lua's 200 locals)
LIMIT.lamp = {range = 30, inner = 100, outer = 140, brightness = 6000 / 5000,
  -- the cone's axis is the light's local +Y: a quarter turn about x points it at the ground
  -- (used where quatFromDir is missing, see lightsStep)
  down = {-0.70710678, 0, 0, 0.70710678}}
local function dropLights()
  for _, l in ipairs(S.lightPool or {}) do l:delete() end
  S.lightPool, S.lightCfg, S.lightsAt, S.lightSpot = nil, nil, nil, nil
end

local function showLights(cfg)
  dropLights()
  if not cfg then return end
  S.lightCfg, S.lightPool = cfg, {}
  -- test.lights (stills): a bigger pool over a wider reach; a frame seen from above lit 1-2 lamps
  for k = 1, (test and test.lights) or cfg.count or 24 do
    local c = cfg.colors[(k - 1) % #cfg.colors + 1]
    local spot = cfg.spot ~= false
    local l = createObject(spot and 'SpotLight' or 'PointLight')
    if spot then
      l:setField('range', 0, tostring(cfg.range or LIMIT.lamp.range))
      l:setField('innerAngle', 0, tostring(LIMIT.lamp.inner))
      l:setField('outerAngle', 0, tostring(LIMIT.lamp.outer))
      l:setField('brightness', 0, tostring(cfg.spotBrightness or LIMIT.lamp.brightness))
    else
      l:setField('radius', 0, tostring(cfg.radius or 20))
      l:setField('brightness', 0, tostring(cfg.brightness or 2))
    end
    l:setField('color', 0, string.format('%f %f %f 1', c[1], c[2], c[3]))
    l:setField('castShadows', 0, '0')
    l:setField('flareType', 0, 'BNG_LightFlare_1')
    l:setField('flareScale', 0, tostring(cfg.flare or 0.6))
    l:registerObject('e2r_light_' .. k)
    l.canSave = false
    l:setPosition(vec3(0, 0, -10000))
    S.lightPool[k], S.lightSpot = l, spot
  end
  S.lightsAt = -1
end

local function lightsStep()
  local pool, cfg = S.lightPool, S.lightCfg
  if not pool or not S.lamps or S.now - (S.lightsAt or -1) < 0.4 then return end
  S.lightsAt = S.now
  local ok, cam = pcall(function() return core_camera.getPosition() end)
  if not ok or not cam then return end
  local near = {}
  for key, p in pairs(S.lamps) do
    local d = (p[1] - cam.x) ^ 2 + (p[2] - cam.y) ^ 2
    if d < (test and test.lights and 900 or 400) ^ 2 then near[#near + 1] = {d, p} elseif d > 2000 * 2000 then S.lamps[key] = nil end
  end
  table.sort(near, function(a, b) return a[1] < b[1] end)
  result.lampsNear, result.lightsPlaced = #near, math.min(#near, #pool)
  for k, l in ipairs(pool) do
    local n = near[k]
    local z = n and n[2][3] + (cfg.height or 7.3) or -10000
    local x, y = n and n[2][1] or 0, n and n[2][2] or 0
    if S.lightSpot then
      -- the cone's axis straight down, as the game's own lighting setup aims a SpotLight
      -- (quatFromDir of the direction it shines; up must not be parallel to it)
      if not S.lampRot then
        local ok, r = pcall(function() return quatFromDir(vec3(0, 0, -1), vec3(0, 1, 0)) end)
        local d = LIMIT.lamp.down
        S.lampRot = ok and r and {r.x, r.y, r.z, r.w} or d
      end
      local q = S.lampRot
      l:setPosRot(x, y, z, q[1], q[2], q[3], q[4])
    else
      l:setPosition(vec3(x, y, z))
    end
  end
end

-- What is shown from dusk to dawn only (generator.lua YARD.glow, YARD.farLights: the lanterns of
-- the lamps and a far town's points of light): the meshes flagged `night`, hidden by day. The
-- time is the game's own (0 noon, .5 midnight), looked at once a second. In the same step the real
-- pack lights the road under the nearest lamps at night with the pool of real lights the night
-- packs have (showLights), as many as the player's level names (quality.lua M.LEVELS lights).
LIMIT.night = {from = .253, to = .747, every = 1, ids = {}, count = 0,
  lights = {colors = {{1, .74, .42}, {1, .8, .52}}, height = 7.3, flare = .5}}
function LIMIT.night.now()
  local ok, t = pcall(function() return core_environment.getTimeOfDay().time end)
  if not ok or type(t) ~= 'number' then return false end
  return t > LIMIT.night.from and t < LIMIT.night.to
end
function LIMIT.night.add(obj)
  local N = LIMIT.night
  if N.on == nil then N.on = N.now() end
  obj:setHidden(not N.on)
  N.ids[obj:getID()] = true
  N.count = N.count + 1
end
function LIMIT.night.step()
  local N = LIMIT.night
  if S.now - (N.at or -math.huge) < N.every then return end
  N.at = S.now
  local on = N.now()
  -- the real pack's own lamps: lit with the night, dark with the day (a night pack has its own)
  local env = S.packEnv and S.packEnv[S.pack or 'real']
  local packLights = env and env.lights
  if not packLights then
    local level = quality.LEVELS[quality.levelOf(S.tune)]
    local want = on and (level.lights or 0) > 0 and S.state == 'driving'
    if want and not S.nightLights then
      local cfg = {colors = N.lights.colors, height = N.lights.height, flare = N.lights.flare, count = level.lights}
      showLights(cfg)
      S.nightLights = true
    elseif not want and S.nightLights then
      dropLights()
      S.nightLights = nil
    end
  end
  if on == N.on then return end
  N.on = on
  local left = 0
  for id in pairs(N.ids) do
    local obj = scenetree.findObjectById(id)
    if obj then obj:setHidden(not on); left = left + 1 else N.ids[id] = nil end
  end
  N.count = left
end

-- Rain or snow round the camera (env.precip: the game's PrecipitationData rain_medium or Snow_menu)
local function showPrecip(cfg)
  local old = scenetree.findObject('e2r_precip')
  if old then old:delete() end
  S.precipPending = nil
  if not cfg then return end
  -- not before the car is on the road: the drops regenerate round a camera that jumps from 350 m
  -- down to the car, and that touch-down frame took 114 ms (vis-packs-drive-cyber)
  if S.state ~= 'driving' or S.now - (S.phaseAt or 0) < 1.5 then
    S.precipPending = cfg
    return
  end
  local obj = createObject('Precipitation')
  obj:setField('dataBlock', 0, cfg.dataBlock)
  for k, v in pairs({numDrops = cfg.numDrops or 3000, boxWidth = cfg.boxWidth or 60, boxHeight = cfg.boxHeight or 40,
                     dropSize = cfg.dropSize or 0.6, minSpeed = cfg.minSpeed or 1.5, maxSpeed = cfg.maxSpeed or 2,
                     splashSize = cfg.splashSize or 0.25, splashMS = 250, fadeDist = 4, fadeDistEnd = 60,
                     useTurbulence = cfg.turbulence and 1 or 0, useWind = 1, followCam = 1}) do
    obj:setField(k, 0, tostring(v))
  end
  obj:registerObject('e2r_precip')
  obj.canSave = false
end

-- What waterfx.lua reads the weather from: the game's environment (the player's own wind, cloud,
-- rain and hour) and the pack's rain or snow round the camera.
function M.waterWeather()
  local ok, state = pcall(function() return core_environment.getState() end)
  local env = S.packEnv and S.pack and S.packEnv[S.pack]
  local precip = env and env.precip ~= false and env.precip or nil
  local snow = precip and tostring(precip.dataBlock or ''):lower():find('snow', 1, true) ~= nil or false
  return ok and state or nil, {rain = precip ~= nil and not snow, snow = snow}
end
-- a tile's water object by its id, nil once the tile has gone
function M.waterFind(id) return scenetree.findObjectById(id) end

-- The synthwave sun: one big textured quad that keeps its place on the horizon, as far from the
-- camera as the view distance allows (env.sun: azimuth, distance, size, height, material).
local function placeSun()
  local cfg, obj = S.sunCfg, S.sunObj
  if not (cfg and obj) then return end
  local ok, cam = pcall(function() return core_camera.getPosition() end)
  if not ok or not cam then return end
  local a = math.rad(cfg.azimuth)
  obj:setPosition(vec3(cam.x + math.sin(a) * cfg.distance, cam.y + math.cos(a) * cfg.distance, cam.z + cfg.height))
end

local function showSun(cfg)
  if S.sunObj then S.sunObj:delete(); S.sunObj = nil end
  S.sunCfg = cfg or nil
  if not cfg then return end
  local a, h = math.rad(cfg.azimuth), cfg.size / 2
  local rx, ry = math.cos(a), -math.sin(a)          -- right of the view toward the sun
  local nx, ny = -math.sin(a), -math.cos(a)         -- faces the camera
  local verts = {{x = -rx * h, y = -ry * h, z = -h}, {x = rx * h, y = ry * h, z = -h},
                 {x = rx * h, y = ry * h, z = h}, {x = -rx * h, y = -ry * h, z = h}}
  local obj = createObject('ProceduralMesh')
  obj:registerObject('e2r_synth_sun')
  obj.canSave = false
  obj:createMesh({{{verts = verts, normals = {{x = nx, y = ny, z = 0}},
                    uvs = {{u = 0, v = 1}, {u = 1, v = 1}, {u = 1, v = 0}, {u = 0, v = 0}},
                    faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1},
                             {v = 0, n = 0, u = 0}, {v = 3, n = 0, u = 3}, {v = 2, n = 0, u = 2}},
                    material = cfg.material}}})
  S.sunObj = obj
  placeSun()
end

local function restoreSkyDriver()
  local c = core_celestial
  if S.skyDriverOwned and c and c.getDriver and c.setDriver then
    -- Do not remove a driver installed by somebody else after ours.
    if c.getDriver() == S.skyDriver then c.setDriver(S.skyDriverOrig) end
  end
  S.skyDriverOwned, S.skyDriver, S.skyDriverOrig = nil, nil, nil
end

local function applySkyDriver(env)
  local c = core_celestial
  if not (c and c.getDriver and c.setDriver) then return end -- older BeamNG
  if not env.authoredSun then restoreSkyDriver(); return end
  if not S.skyDriverOwned then
    S.skyDriverOrig, S.skyDriverOwned = c.getDriver(), true
  end
  local sun = env.objects.sunsky
  local az, el = tonumber(sun.azimuth), tonumber(sun.elevation)
  local previous = S.skyDriverOrig
  S.skyDriver = function(ctx)
    if previous then previous(ctx) end
    ctx.sunAz, ctx.sunEl = az, el
  end
  c.setDriver(S.skyDriver)
end

local function applyExposure(env)
  local lx = scenetree.findObject('PostEffectLocalExposureObject')
  if not lx then
    S.exposurePending = env
    S.exposureRetryAt = S.now + 0.5
    return
  end
  S.exposurePending = nil
  if S.exposureOrig == nil then S.exposureOrig = {lx.autoExposure, lx.manualEV} end
  if env.exposure ~= nil and env.exposure ~= false then
    lx.autoExposure, lx.manualEV = false, env.exposure
  else
    lx.autoExposure, lx.manualEV = S.exposureOrig[1], S.exposureOrig[2]
  end
  result.exposure = {tostring(S.exposureOrig[1]), S.exposureOrig[2], tostring(lx.autoExposure), lx.manualEV}
end

local function applyEnvObjects(env)
  -- Capture the original exposure before sky postApply can change its state.
  applyExposure(env)
  S.envOrig = S.envOrig or {}
  for name, fields in pairs(S.envOrig) do
    if not (env.objects and env.objects[name]) then
      local obj = scenetree.findObject(name)
      if obj then
        for field, value in pairs(fields) do obj:setField(field, 0, value) end
        pcall(function() obj:postApply() end)
      end
    end
  end
  for objName, fields in pairs(env.objects or {}) do
    local obj = scenetree.findObject(objName)
    if obj then
      local orig = S.envOrig[objName] or {}
      S.envOrig[objName] = orig
      for field in pairs(fields) do
        if orig[field] == nil then orig[field] = obj:getField(field, 0) end
      end
      -- A partial preset (e.g. synth) must not inherit clouds or night fields.
      for field, value in pairs(orig) do
        if fields[field] == nil then obj:setField(field, 0, value) end
      end
      -- in a fixed order and twice: the night cubemap took (or not) depending on the order
      -- pairs() gave nightCubemap and useNightCubemap (vis-packs-10 dark, -11 dusk, same values)
      local keys = {}
      for field in pairs(fields) do table.insert(keys, field) end
      table.sort(keys)
      for _ = 1, 2 do
        for _, field in ipairs(keys) do obj:setField(field, 0, fields[field]) end
        pcall(function() obj:postApply() end)
      end
      result.envCheck = result.envCheck or {}
      for field in pairs(fields) do result.envCheck[objName .. '.' .. field] = tostring(obj:getField(field, 0)) end
    else
      result.envMissing = objName
    end
  end
  applyExposure(env)
  if test then
    result.environmentSamples = result.environmentSamples or {}
    local road = scenetree.findObject('e2rf_road')
    local sky = scenetree.findObject('sunsky')
    table.insert(result.environmentSamples, {at = S.now, pack = S.pack,
      exposure = result.exposure, elevation = sky and sky:getField('elevation', 0),
      roadEmission = road and road:getField('emissiveFactor', 0)})
  end
end

local function envAgainStep()
  if S.exposurePending and S.now >= S.exposureRetryAt then applyExposure(S.exposurePending) end
  local e = S.envAgain
  if not e or S.now < e.at[1] then return end
  table.remove(e.at, 1)
  -- the sun nudged first: a changed elevation makes the sky redo its lighting
  local sky = scenetree.findObject('sunsky')
  local el = e.env.objects and e.env.objects.sunsky and tonumber(e.env.objects.sunsky.elevation)
  if sky and el then
    sky:setField('elevation', 0, tostring(el - 0.3))
    pcall(function() sky:postApply() end)
  end
  applyEnvObjects(e.env)
  if #e.at == 0 then S.envAgain = nil end
end

local RELOADS_PER_FRAME = 2
local function reloadStep()
  local q = S.reloadQueue
  if not q or #q == 0 then return end
  local t = hptimer()
  for _ = 1, RELOADS_PER_FRAME do
    local mat = table.remove(q)
    if not mat then break end
    mat:reload()
  end
  local ms = t:stop()
  if ms > (result.reloadStepMs or 0) then result.reloadStepMs = ms end
end

local applyTune
local function applyPack(name)
  local pack = S.packs and S.packs[name]
  if not pack then return end
  -- the pack sets its own fog: the vista scales the new one (VISTA.apply)
  S.vistaApplied, S.vistaBase = nil, nil
  S.pack = name
  -- (the engine's grass is the real pack's: turf.lua)
  if detail.turf then detail.turf.setReal(name == 'real'); S.turfSync = true end
  local realSwitched = native and native.setRealStyle and native.setRealStyle(name == 'real')
  if realSwitched and applyTune then applyTune(true) end
  -- (release 1.3.4) the palette's humid sky and measured bare land are the real pack's: a switch in
  -- or out of it takes the place's colours anew and whole (M.toward kept a key, the crag's, that the
  -- new target lacks, and drifted from real's dark wet rock)
  if S.paletteReal ~= nil and S.paletteReal ~= (name == 'real') and M.palette and M.palette.reset then M.palette.reset() end
  S.paletteReal = name == 'real'
  S.envAgain, S.exposurePending = nil, nil
  local timer = hptimer()
  -- a field the previous pack set and this one does not goes back to the material's own value
  -- (noted the first time a pack changed it): roughness of wet roads, hidden leaves, tints
  S.packOrig = S.packOrig or {}
  -- only what differs is set, and only a changed material reloads (a reload of every one of
  -- ~90 materials took 0.6-0.9 s, vis-packs-10)
  local dirty = {}
  local function set(mat, matName, field, value)
    value = tostring(value)
    if mat:getField(field, 0) ~= value then
      mat:setField(field, 0, value)
      dirty[matName] = mat
    end
  end
  for matName, fields in pairs(S.packSet or {}) do
    local mat, orig = scenetree.findObject(matName), S.packOrig[matName]
    if mat and orig then
      for field in pairs(fields) do
        if not (pack[matName] and pack[matName][field] ~= nil) and orig[field] ~= nil then set(mat, matName, field, orig[field]) end
      end
    end
  end
  for matName, fields in pairs(pack) do
    local mat = scenetree.findObject(matName)
    if mat then
      local orig = S.packOrig[matName] or {}
      S.packOrig[matName] = orig
      for field, value in pairs(fields) do
        if orig[field] == nil then orig[field] = mat:getField(field, 0) end
        set(mat, matName, field, value)
      end
    end
  end
  -- reloaded a few a frame (reloadStep): ~80 in one frame stalled it for 0.5-1 s
  -- A second click can arrive before the first queue drains. Even a material
  -- whose final fields already match still needs its pending GPU reload.
  local pending, queued = S.reloadQueue or {}, {}
  S.reloadQueue = {}
  for _, mat in ipairs(pending) do
    if not queued[mat] then table.insert(S.reloadQueue, mat); queued[mat] = true end
  end
  for _, mat in pairs(dirty) do
    if not queued[mat] then table.insert(S.reloadQueue, mat); queued[mat] = true end
  end
  result.packReloads = #S.reloadQueue
  S.packSet = pack
  local tMats = timer:stop()
  -- sky, fog and the sun of the pack
  local env = S.packEnv and S.packEnv[name]
  if env then
    applySkyDriver(env)
    applyEnvObjects(env)
    -- again a little later: the sky's lighting is captured some frame after a change, and a
    -- capture during the switch left the same night lit like dusk in some runs (vis-packs-11, -13)
    S.envAgain = {env = env, at = {S.now + 0.7, S.now + 2.0, S.now + 4.0}}
    showSun(env.sun ~= false and env.sun or nil)
    showLights(env.lights ~= false and env.lights or nil)
    showPrecip(env.precip ~= false and env.precip or nil)
  end
  S.pack = name
  result.pack, result.packSwitchMs = name, timer:stop()
  result.packSwitches = result.packSwitches or {}
  table.insert(result.packSwitches, {name, math.floor(tMats), math.floor(result.packSwitchMs)})
  -- (release 1.3.8) into or out of the real pack the tiles are built again whole, the road too
  -- (applyTune keeps the road meshes): the lattice land and the paved squares of a road built in
  -- the pack before stayed, as the block's bare earth in real and as lawn at night. Each tile
  -- stands until its new one does (LIMIT.stage). Here, after the switch is done: a rebuild before
  -- the end of applyPack left some tiles of the pack before (style-switch runs, 21.12).
  if realSwitched and M.tileAgain then M.tileAgain(nil) end
end

-- --- arrival ------------------------------------------------------------------------------------
local function cameraOver(height)
  local sp = S.landing.spawn.pos
  local p = vec3(sp[1] - height * 0.35, sp[2] - height * 0.55, sp[3] + height)
  local q = quatFromDir(vec3(sp[1], sp[2], sp[3]) - p, vec3(0, 0, 1))
  core_camera.setPosRot(0, p.x, p.y, p.z, q.x, q.y, q.z, q.w)
end

-- The land beyond the far city: one plane 40 km wide under the whole world at the lowest ground
-- round the landing (horizonZ from the companion), in the ground material, without collision.
local function makeHorizon(z, cx, cy)
  local old = scenetree.findObject('e2r_horizon')
  if old then old:delete() end
  if not z then return end
  local R, k = 20000, 1 / 96   -- the open land's sheet (generator.lua COVER_SCALE.ground)
  local verts = {{x = -R, y = -R, z = 0}, {x = R, y = -R, z = 0}, {x = R, y = R, z = 0}, {x = -R, y = R, z = 0}}
  local up = {x = 0, y = 0, z = 1}
  local uvs = {}
  for n, v in ipairs(verts) do uvs[n] = {u = v.x * k, v = v.y * k} end
  local faces = {}
  for _, v in ipairs({0, 2, 1, 0, 3, 2}) do table.insert(faces, {v = v, n = v, u = v}) end
  local obj = createObject('ProceduralMesh')
  obj:registerObject('e2r_horizon')
  obj.canSave = false
  obj:createMesh({{{verts = verts, normals = {up, up, up, up}, uvs = uvs, faces = faces, material = 'e2rf_ground'}}})
  obj:setPosition(vec3(cx, cy, z))
end

local function beginArrival(job, early)
  local manifest = early or (type(job.manifest) == 'table' and job.manifest or jsonReadFile(job.manifest))
  if not manifest then return end
  -- where the arrival's own frame goes (result.arrivalMs): it is seconds long
  local arrival, arrivalTimer = {}, hptimer()
  result.arrivalMs = arrival
  -- leave the previous region
  LIMIT.releaseHeld(true); LIMIT.stagingStep(true)
  for key, tile in pairs(S.tiles) do
    retireForest(tile)
    LIMIT.landGone(key, tile)
    dropGroup('E2RT_' .. key); dropGroup('E2RD_' .. key); dropGroup('E2RS_' .. key); tile.dropped = true
  end
  for key, far in pairs(S.far) do
    retireForest(far)
    dropGroup('E2RF_' .. key); far.dropped = true
  end
  for key, horizon in pairs(S.horizon or {}) do
    dropGroup(horizon.groupName or ('E2RH_' .. key:gsub('[^%w_]', '_')))
    horizon.dropped = true
  end
  S.tiles, S.far, S.horizon, S.queue, S.co = {}, {}, {}, {}, nil
  -- traffic and parked cars of the old place have no roads here
  if trafficRunning() then gameplay_traffic.deleteVehicles() end
  if S.flow then M.flowSet(0, true) end   -- (its pool of real cars waits parked for the next drive)
  if S.walk then M.walkersPark() end   -- the count asked comes back with the drive
  M.knockPark()
  if S.park then parking.clear(S.park) end
  S.nav, S.navPending, S.navLights, S.navDirty, S.trafficWanted = {}, {}, {}, false, nil
  S.walks, S.walkAt, S.spotsAt = {}, nil, nil
  S.navAt, S.navPos, S.navSerial, S.signalDirty, S.signalAt = nil, nil, nil, nil, nil
  map.reset({})
  if ui_apps_minimap_roads and ui_apps_minimap_roads.reset then ui_apps_minimap_roads.reset() end
  S.stream = {region = job.region, country = job.country, tile = job.tileSize, generator = job.generator}
  -- names in Latin letters for the English UI by the rule of the country landed in (translit.lua)
  -- (the country by the pack's id, else by the landing's lat/lon: an area pack round Niš is Serbian)
  do
    local translit = require('ge/extensions/e2r/translit')
    local okStyles, styles = pcall(require, 'ge/extensions/e2r/signstyle')
    local iso = okStyles and type(styles) == 'table' and styles.country and styles.country(job.country, job.lat, job.lon) or nil
    translit.rule = translit.ruleFor and translit.ruleFor(job.country, iso) or nil
  end
  -- the level's TimeOfDay at the landing: the sun of the place (Kyiv's at Los Angeles was hours off)
  if job.lat and job.lon then
    local lat, lon = job.lat, job.lon
    -- a pack may name the sun it is lit by (its manifest's sun: the proving ground at Point Nemo
    -- takes Kyiv's, proving_ground.py SUN)
    for _, c in ipairs(S.status and S.status.countries or {}) do
      if c.id == job.country and type(c.sun) == 'table' and tonumber(c.sun.lat) and tonumber(c.sun.lon) then
        lat, lon = tonumber(c.sun.lat), tonumber(c.sun.lon)
      end
    end
    -- and the hour is the place's dawn, unless the player has set one (LIMIT.DAWN)
    local okDawn, errDawn = pcall(LIMIT.DAWN.apply, lat, lon)
    if not okDawn then
      result.dawnError = tostring(errDawn)
      pcall(function() core_environment.setTimeOfDay({latitude = lat, longitude = lon}) end)
    end
  end
  S.landing = manifest
  S.knownMats = {}
  S.lamps = {}
  arrival.leave = arrivalTimer:stopAndReset()
  -- Stock conifers are level assets. Load their definitions from the user's
  -- installation; no game geometry or material file is distributed with EarthNG.
  -- Stock shapes stay in the player's install. Load their materials or the mesh is orange.
  local stockMaterials = {'/levels/italy/art/shapes/trees/trees_italy/main.materials.json',
    '/levels/east_coast_usa/art/shapes/trees/trees_oak/main.materials.json',
    '/levels/east_coast_usa/art/shapes/trees/trees_beech/main.materials.json',
    '/levels/east_coast_usa/art/shapes/trees/trees_aspen/main.materials.json',
    '/levels/east_coast_usa/art/shapes/groundcover/3d_grass_test/main.materials.json',
    '/levels/east_coast_usa/art/shapes/rocks/main.materials.json',
    -- firs, poplars, garden shrubs, clover, daisies and ferns (generator.lua VEG)
    '/levels/east_coast_usa/art/shapes/trees/trees_douglasfir/main.materials.json',
    '/levels/east_coast_usa/art/shapes/trees/ECA_coast_bush/main.materials.json',
    '/levels/east_coast_usa/art/shapes/groundcover/main.materials.json',
    '/levels/automation_test_track/art/shapes/trees/trees_poplar/main.materials.json'}
  -- the roadside kit of 0.41's Snowy Mountain (roadside.lua)
  for _, path in ipairs(M.roadside and M.roadside.MATERIALS or {}) do stockMaterials[#stockMaterials + 1] = path end
  for _, path in ipairs(stockMaterials) do
    if FS:fileExists(path) then loadJsonMaterialsFile(path) end
  end
  -- the moss and snow families of the land's ready-made pieces (groundkit.lua): their two
  -- definitions alone, out of a level's file that defines Johnson Valley's own rock anew as well
  pcall(function()
    local K = M.groundkit and M.groundkit.MATERIALS
    if not K or M.groundkitMaterials or not FS:fileExists(K.file) then return end
    local defs, out = jsonReadFile(K.file), {}
    for _, name in ipairs(K.names) do
      if type(defs) == 'table' and type(defs[name]) == 'table' then
        out[name] = defs[name]
        out[name].persistentId = nil
      end
    end
    if next(out) then
      jsonWriteFile('e2r_world/groundkit_materials.json', out, false)
      loadJsonMaterialsFile('/e2r_world/groundkit_materials.json')
      M.groundkitMaterials = true
    end
  end)
  -- (the plain family in the colour of the place's rock is made by groundkit.lua itself when the
  -- pieces are first asked for: M.wanted, M.TONE)
  if M.groundkit and M.groundkit.toneWhy then log('W', logTag, 'ground kit tone: ' .. M.groundkit.toneWhy) end
  -- the shapes of what breaks off a road (breakaway.lua), before the first tile names them
  -- (once a session: a file written again under a shape the Forest holds is a resource reload)
  if not M.breakaway.ready then
    local okB, errB = pcall(function()
      local gen = NATIVE and require('ge/extensions/e2r/generator')
      return M.breakaway.ensure(require('ge/extensions/e2r/cdae'), writeFile, function(dir) FS:directoryCreate(dir) end,
        gen and gen.signalMeshes or nil)
    end)
    if not okB then
      M.breakaway.ready = false
      log('W', logTag, 'breakaway shapes: ' .. tostring(errB))
    end
  end
  result.breakaway = M.breakaway.ready or false
  arrival.stock = arrivalTimer:stopAndReset()
  loadNewMaterials(manifest.materials, manifest.stockMaterials)
  arrival.materials = arrivalTimer:stopAndReset()
  if manifest.spawn and job.horizonZ then pcall(makeHorizon, job.horizonZ, manifest.spawn.pos[1], manifest.spawn.pos[2]) end
  if manifest.packs and FS:fileExists(manifest.packs) then
    local okP, packs = pcall(jsonReadFile, manifest.packs)
    if okP and packs then
      for _, fields in pairs(packs.fields or {}) do dropMissingMaps(fields) end
      for _, defs in pairs(packs.warm or {}) do dropMissingMaps(defs) end
    end
    S.packs = okP and packs and packs.fields or nil
    S.packEnv = okP and packs and packs.environment or nil
    arrival.packMaps = arrivalTimer:stopAndReset()
    if okP and packs and packs.order then
      PACK_NAMES = {}
      for _, name in ipairs(packs.order) do
        table.insert(PACK_NAMES, {name, packs.labels and packs.labels[name]})
      end
    end
    if okP and packs and packs.extra and not S.packsExtra then      -- the sun's material
      S.matSeq = (S.matSeq or 0) + 1
      local tmpE = string.format('e2r_world/materials_%d.json', S.matSeq)
      jsonWriteFile(tmpE, packs.extra, false)
      loadJsonMaterialsFile('/' .. tmpE)
      S.packsExtra = true
    end
    -- every pack's textures load now, the normal way, on warm-up triangles (removed with the
    -- warm-up; the materials keep them): a texture first met through a runtime swap streams in broken
    -- (of the picture library its own region's: warmset.lua; a landing in another region adds its own)
    local block, country
    if NATIVE and native.block then block, country = native.block() end
    local region = tostring(block) .. ' ' .. tostring(country)
    S.packsWarm = S.packsWarm or {}
    if okP and packs and packs.warm and not S.packsWarm[region] then
      local group = tileGroup('E2RWorldPacks')
      local n = 0
      local okF, foreign = pcall(function() return require('ge/extensions/e2r/warmset').foreign(packs.fields and packs.fields.real, block, country) end)
      if not okF then log('W', logTag, 'warm set: ' .. tostring(foreign)); foreign = function() return false end end
      local left = 0
      local all = {}
      for pack, defs in pairs(packs.warm) do all[pack] = defs end
      if packs.extra then all.extra = packs.extra end
      for pack, defs in pairs(all) do
        local own = {}
        for name, def in pairs(defs) do
          if S.packsWarm[name] then
          elseif foreign('e2rf_' .. name:gsub('^e2rf_pk_' .. pack .. '_', '')) then left = left + 1
          else own[name], S.packsWarm[name] = def, true end
        end
        defs = own
        S.matSeq = (S.matSeq or 0) + 1
        local tmp = string.format('e2r_world/materials_%d.json', S.matSeq)
        jsonWriteFile(tmp, defs, false)
        loadJsonMaterialsFile('/' .. tmp)
        for name in pairs(defs) do
          n = n + 1
          local obj = createObject('ProceduralMesh')
          obj:registerObject('e2r_pk_' .. n)
          obj.canSave = false
          group:addObject(obj.obj)
          obj:createMesh({{{verts = {{x = 0, y = 0, z = 0}, {x = 3, y = 0, z = 0}, {x = 0, y = 3, z = 0}},
                            normals = {{x = 0, y = 0, z = 1}}, uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}},
                            faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1}},
                            material = name}}})
          local sp0 = manifest.spawn.pos
          obj:setPosition(vec3(sp0[1] + (n % 20) * 4 - 40, sp0[2] + math.floor(n / 20) * 4 + 30, sp0[3] + 3))
        end
      end
      S.packsWarm[region] = true
      result.packMaterialsWarmed, result.packMaterialsLeft = n, left
    end
    arrival.packWarm = arrivalTimer:stopAndReset()
    -- (a style saved by another build may be gone from this one: the world is then the real one)
    if S.pack and S.packs and not S.packs[S.pack] then S.pack = nil end
    if S.pack and S.pack ~= 'real' then applyPack(S.pack) end   -- keep the player's choice
  end
  arrival.packs = arrivalTimer:stopAndReset()
  commands.setFreeCamera()
  cameraOver(CAM_HIGH)
  -- one visible triangle per material: texture upload and pipeline creation happen now, high up,
  -- instead of while driving (Obolon runs 24/25)
  local warm = tileGroup('E2RWorldWarmup')
  local sp = manifest.spawn.pos
  for k, mat in ipairs(manifest.mats) do
    local obj = createObject('ProceduralMesh')
    obj:registerObject('e2r_warm_' .. k)
    obj.canSave = false
    warm:addObject(obj.obj)
    obj:createMesh({{{verts = {{x = 0, y = 0, z = 0}, {x = 3, y = 0, z = 0}, {x = 0, y = 3, z = 0}},
                      normals = {{x = 0, y = 0, z = 1}}, uvs = {{u = 0, v = 0}, {u = 1, v = 0}, {u = 0, v = 1}},
                      faces = {{v = 0, n = 0, u = 0}, {v = 2, n = 0, u = 2}, {v = 1, n = 0, u = 1}},
                      material = mat}}})
    obj:setPosition(vec3(sp[1] + (k % 12) * 4 - 24, sp[2] + math.floor(k / 12) * 4 - 24, sp[3] + 3))
  end
  -- Render each shape during loading so its materials/shaders are uploaded as well as
  -- its mesh. Keep the instances underground afterwards to retain the loaded resources.
  arrival.warm = arrivalTimer:stopAndReset()
  local shapes = tileGroup('E2RWorldShapes')
  -- walkers coming with this drive (asked before it, or the automation's): their shapes too
  if (M.walkersGet() > 0 or (test and test.walkers)) and manifest.warmShapes and not manifest.peopleWarm then
    manifest.peopleWarm = true
    local list = M.peopleShapes(true)
    -- the fal people's shapes too, where they are drawn (batches)
    local models = M.useBatches and M.shapeBatch.available() and M.trafficModels()
    for _, ped in ipairs(models and models.peds or {}) do
      for _, shape in pairs(ped.shapes) do list[#list + 1] = shape end
    end
    for _, shape in ipairs(list) do
      if FS:fileExists(shape) then table.insert(manifest.warmShapes, shape) end
    end
  end
  -- (The flow's fal cars are not warmed here: their batches are made at the touch-down, as the
  -- warm-up's objects go, and every one of them then drew nothing: finalizeShape took 0.1 ms a
  -- batch instead of 70 and no car was on the road, look-02. The trap of shapebatch.lua's notes;
  -- the walkers' batches are made seconds later and are not caught by it.)
  -- test.floraAll (earthng/flora_cook.py's cook run): every shape of the flora pack, so the game
  -- compiles each and bakes its imposter here, where the tool finds them
  if test and test.floraAll and manifest.warmShapes and not manifest.floraWarm then
    manifest.floraWarm = true
    local okF, flora = pcall(require, 'ge/extensions/e2r/flora')
    for _, shape in ipairs(okF and type(flora) == 'table' and flora.packShapes and flora.packShapes() or {}) do
      -- a shipped pack has the compiled .cdae alone (flora.have)
      if flora.have and flora.have(shape) or FS:fileExists(shape) then
        -- its materials first: a shape met before them keeps no material for the session, and
        -- its imposter is baked as the orange placeholder (out/flora/game-06)
        loadNewMaterials(nil, {shape:match('^(.*/)[^/]*$') .. 'main.materials.json'})
        table.insert(manifest.warmShapes, shape)
      end
    end
  end
  -- the shape materials a drive will meet (M.matWarmShape)
  local okW, warmMats = pcall(M.matWarmShape)
  if okW and warmMats then
    manifest.warmShapes = manifest.warmShapes or {}
    table.insert(manifest.warmShapes, warmMats)
  elseif not okW then
    log('W', logTag, 'material warm shape: ' .. tostring(warmMats))
  end
  for k, shape in ipairs(manifest.warmShapes or {}) do
    local obj = createObject('TSStatic')
    obj:setField('shapeName', 0, shape)
    obj:setField('collisionType', 0, 'None')
    obj:setPosRot(sp[1] - CAM_HIGH * 0.35 + 20 + (k - 4) * 8,
                  sp[2] - CAM_HIGH * 0.55 + 35, sp[3] + CAM_HIGH - 65, 0, 0, 0, 1)
    obj:registerObject('e2r_shape_' .. k)
    shapes:addObject(obj)
  end
  arrival.shapes = arrivalTimer:stopAndReset()
  -- (no collection here: the heap is the tiles waiting to be spawned, 817 MB before a 1.1 s
  -- collection and 915 MB at the end of the warm-up, load-05)
  S.state, S.phaseAt, S.frames, S.landOwed = 'warmup', S.now, {}, nil
  -- early: the tile under the requested point is in, the rest of the landing square is still
  -- being built (native job.early); M.landFinal swaps in the chosen spawn when the job is ready
  S.landEarly = early and true or nil
  result.readyAt, result.timings, result.earlyArrival = S.now, job.timings, early and true or nil
  -- the landing in real seconds since the request (S.now stands still in a long frame)
  M.loadMark('ready')
  if not early then M.loadMark('final') end
  saveResult()
end

-- Called after the landing tile is loaded and its collision rebuilt (teleporting in the same frame
-- as reloadCollision dropped the car through the new roads, world-test-04).
local function touchDown()
  -- (the landing's garbage went before it, while the camera still hung over the landing: the
  -- spawning step, gc.lua M.nudge)
  local timer = hptimer()
  local veh = getPlayerVehicle(0)
  local s = S.landing.spawn
  if veh then
    spawn.safeTeleport(veh, vec3(s.pos[1], s.pos[2], s.pos[3] + 0.5), quat(0, 0, math.sin(s.yaw / 2), math.cos(s.yaw / 2)))
  end
  result.teleportMs = timer:stopAndReset()
  commands.setGameCamera()
  result.cameraSwitchMs = timer:stop()
  S.state, S.phaseAt = 'driving', S.now
  S.driveAcc = newAcc()
  if not test then M.trafficResume() end   -- (the automation asks for its own cars)
  result.landedAt = S.now
  result.startupSeconds = S.landTimer and S.landTimer:stop() / 1000 or S.now - S.landAt
  M.loadMark('landed')
  if S.samples then
    result.samples = {n = S.samples.n}
    for _, kind in ipairs({'top', 'pair'}) do
      local list = {}
      for where, n in pairs(S.samples[kind]) do list[#list + 1] = {where, n} end
      table.sort(list, function(a, b) return a[2] > b[2] end)
      for k = 71, #list do list[k] = nil end
      result.samples[kind] = list
    end
  end
  saveResult()
end

-- --- autopilot (route test): pure pursuit along the companion's route ----------------------------

local function autopilotStart(route, speed)
  AP = {pts = route.points, idx = 1, speed = speed or 13, travelled = 0, last = nil, stuckAt = S.now}
  -- join the route at its point nearest to the car (the landing spawn is not the route start)
  local veh = getPlayerVehicle(0)
  if veh then
    local p, best = veh:getPosition(), math.huge
    for k, q in ipairs(AP.pts) do
      local d = (q[1] - p.x) ^ 2 + (q[2] - p.y) ^ 2
      if d < best then AP.idx, best = k, d end
    end
    AP.startIdx = AP.idx
  end
end

local function autopilotStep(dt)
  local veh = getPlayerVehicle(0)
  if not (AP and veh) then return end
  local p, v = veh:getPosition(), veh:getVelocity()
  local speed = v:length()
  if AP.last then AP.travelled = AP.travelled + math.sqrt((p.x - AP.last.x) ^ 2 + (p.y - AP.last.y) ^ 2) end
  AP.last = vec3(p.x, p.y, p.z)
  local pts = AP.pts
  -- advance along the route to the nearest point ahead (bounded search window)
  local bestK, bestD = AP.idx, math.huge
  for k = AP.idx, math.min(#pts, AP.idx + 60) do
    local d = (pts[k][1] - p.x) ^ 2 + (pts[k][2] - p.y) ^ 2
    if d < bestD then bestK, bestD = k, d end
  end
  AP.idx = bestK
  AP.offRoute = math.sqrt(bestD)
  if AP.idx >= #pts - 1 then
    AP.done = true
    veh:queueLuaCommand("input.event('throttle', 0, 2) input.event('brake', 1, 2) input.event('steering', 0, 2)")
    return
  end
  local look = math.max(7, speed * 1.1)
  local k, acc = AP.idx, 0
  while k < #pts and acc < look do
    acc = acc + math.sqrt((pts[k + 1][1] - pts[k][1]) ^ 2 + (pts[k + 1][2] - pts[k][2]) ^ 2)
    k = k + 1
  end
  local tx, ty = pts[k][1] - p.x, pts[k][2] - p.y
  local fwd = veh:getDirectionVector()
  local fl = math.sqrt(fwd.x ^ 2 + fwd.y ^ 2) + 1e-6
  local fx, fy = fwd.x / fl, fwd.y / fl
  local cross, dot = fx * ty - fy * tx, fx * tx + fy * ty
  local ang = math.atan2(cross, dot)                     -- >0: target to the left
  local steer = math.max(-1, math.min(1, -ang * 2.2))    -- BeamNG: steering -1 = left
  -- slow down for bends ahead and for tiles that are not there yet
  local k2, acc2 = AP.idx, 0
  local turn = 0
  while k2 < #pts - 1 and acc2 < 45 do
    local ax, ay = pts[k2 + 1][1] - pts[k2][1], pts[k2 + 1][2] - pts[k2][2]
    local bx, by = pts[k2 + 2][1] - pts[k2 + 1][1], pts[k2 + 2][2] - pts[k2 + 1][2]
    turn = turn + math.abs(math.atan2(ax * by - ay * bx, ax * bx + ay * by))
    acc2 = acc2 + math.sqrt(ax * ax + ay * ay)
    k2 = k2 + 1
  end
  local target = AP.speed
  if turn > 0.35 then target = math.min(target, 8) end
  if turn > 0.9 then target = math.min(target, 5.5) end
  local ahead = math.max(25, speed * 4)
  AP.waiting = not tileLoadedAt(p.x + fx * ahead, p.y + fy * ahead)
  AP.aheadKey = string.format('%d_%d', tileOf(p.x + fx * ahead, p.y + fy * ahead))
  if AP.waiting then target = 0 end
  -- stuck without a reason (not waiting for a tile): screenshot, then an assist that puts the car
  -- 20 m further along the route. Assists are counted and reported, never hidden.
  if not AP.waiting and speed < 0.5 then
    AP.stillFor = (AP.stillFor or 0) + dt
  else
    AP.stillFor = 0
  end
  if AP.stillFor > 8 then
    AP.stillFor = 0
    AP.assists = (AP.assists or 0) + 1
    result.assists = result.assists or {}
    table.insert(result.assists, {math.floor(S.now), math.floor(p.x), math.floor(p.y), math.floor(p.z * 10) / 10, AP.idx})
    shot(string.format('7-stuck-%02d', AP.assists))
    local k, acc = AP.idx, 0
    while k < #pts - 1 and acc < 20 do
      acc = acc + math.sqrt((pts[k + 1][1] - pts[k][1]) ^ 2 + (pts[k + 1][2] - pts[k][2]) ^ 2)
      k = k + 1
    end
    -- safeTeleport turns the given rotation by 180 degrees itself (spawn.lua), so the plain
    -- direction quaternion faces the car along the route (route-03 assists faced backwards)
    local dir = vec3(pts[k + 1][1] - pts[k][1], pts[k + 1][2] - pts[k][2], 0):normalized()
    spawn.safeTeleport(veh, vec3(pts[k][1], pts[k][2], p.z + 1.5), quatFromDir(dir, vec3(0, 0, 1)))
    AP.idx = k
    return
  end
  local throttle = math.max(0, math.min(0.6, (target - speed) * 0.25))
  local brake = speed > target + 1.5 and math.min(1, (speed - target) * 0.3) or 0
  -- the arcade gearbox engages reverse when the brake is held at a standstill (and then the
  -- throttle brakes): below 2 m/s stop with the parking brake instead (route-02 stall at 1.8 km)
  local park = 0
  if speed < 2 then
    brake = 0
    if target <= 0.5 then park, throttle = 1, 0 end
  end
  veh:queueLuaCommand(string.format("input.event('steering', %.3f, 2) input.event('throttle', %.3f, 2) input.event('brake', %.3f, 2) input.event('parkingbrake', %d, 2)",
    steer, throttle, brake, park))
end

-- --- UI ------------------------------------------------------------------------------------------
-- --- the map ---------------------------------------------------------------------------------
-- Drawn here from 256 px OSM tiles (one cached texture each; the companion copies missing ones to
-- e2r_world/maptiles/z/x/y.png). A tile not in yet shows a part of an ancestor tile, scaled up.
-- (A composed 720x440 picture per pan was slow, and the old one, shifted by UV while the next was
-- made, wrapped round over itself.)
local MAP_TEX_MAX, MAP_LOADS_PER_FRAME, MAP_RETRY = 320, 4, 8
local mapTex, mapTexN, mapAsked, mapWant, mapLoads, mapFrame = {}, 0, {}, {}, 0, 0
local function col(r, g, b, a) return im.GetColorU322(im.ImVec4(r, g, b, a or 1)) end

local function mapTile(z, x, y, load)
  local key = z .. '/' .. x .. '/' .. y
  local t = mapTex[key]
  if t then t.used = mapFrame; return t end
  if not load then return nil end
  if NATIVE then return nil end
  local asked = mapAsked[key]
  -- the file is looked for a little after asking, not with an FS call per tile and frame
  if asked and S.now - asked.at < 0.2 then return nil end
  local path = '/e2r_world/maptiles/' .. key .. '.png'
  if mapLoads < MAP_LOADS_PER_FRAME and FS:fileExists(path) then
    local ok, tex = pcall(imguiUtils.texObj, path)
    if ok and tex then
      mapLoads = mapLoads + 1
      tex.used = mapFrame
      mapTex[key], mapTexN, mapAsked[key] = tex, mapTexN + 1, nil
      if mapTexN > MAP_TEX_MAX then
        -- forget the least recently drawn half
        local list = {}
        for k, v in pairs(mapTex) do list[#list + 1] = {k, v.used} end
        table.sort(list, function(p, q) return p[2] < q[2] end)
        local drop = math.floor(#list / 2)
        for k = 1, drop do mapTex[list[k][1]] = nil end
        mapTexN = #list - drop
      end
      return tex
    end
  end
  if not asked then
    mapWant[#mapWant + 1] = {z, x, y}
    mapAsked[key] = {at = S.now, sent = S.now, first = S.now}
  elseif S.now - asked.sent > MAP_RETRY then
    mapWant[#mapWant + 1] = {z, x, y}
    asked.at, asked.sent = S.now, S.now
  else
    asked.at = S.now
  end
  return nil
end

-- world x, y (the frame of the landing) -> lat, lon by the companion's local affine (stream.geo)
local function worldToGeo(x, y)
  local g = S.status and S.status.stream and S.status.stream.geo
  if not g then return nil end
  local dx, dy = x - g[1], y - g[2]
  return g[4] + g[7] * dx + g[8] * dy, g[3] + g[5] * dx + g[6] * dy
end

-- A tile's navigation lanes in lat/lon with their bounds ({south, west, north, east}), once per
-- manifest: the minimap culls them by the view instead of projecting every point every frame.
-- Projected a few segments a frame: the minimap's first frame in central Kyiv projected every
-- loaded tile's lanes at once (155 ms, the drive-start hitch). A tile's lanes fill in over a
-- few frames instead; the points a frame are shared by all tiles.
local navLineCache = setmetatable({}, {__mode = 'k'})
local NAV_POINTS_PER_FRAME, navBudget = 1500, {at = -1, left = 0}
local function navLines(manifest)
  local hit = navLineCache[manifest]
  if hit and hit.done then return hit.lines end
  if not (S.status and S.status.stream and S.status.stream.geo) then return hit and hit.lines or {} end
  if navBudget.at ~= mapFrame then navBudget.at, navBudget.left = mapFrame, NAV_POINTS_PER_FRAME end
  if not hit then hit = {lines = {}, next = 1}; navLineCache[manifest] = hit end
  local segments, lines = manifest.navSegments or {}, hit.lines
  while hit.next <= #segments and navBudget.left > 0 do
    local segment = segments[hit.next]
    hit.next = hit.next + 1
    local geo, s, w, n, e = {}, math.huge, math.huge, -math.huge, -math.huge
    for k = 8, #segment, 3 do
      local lat, lon = worldToGeo(segment[k], segment[k + 1])
      geo[#geo + 1], geo[#geo + 2] = lat, lon
      s, w, n, e = math.min(s, lat), math.min(w, lon), math.max(n, lat), math.max(e, lon)
    end
    navBudget.left = navBudget.left - #geo / 2
    if #geo >= 4 then lines[#lines + 1] = {id = segment[1], geo = geo, box = {s, w, n, e}} end
  end
  hit.done = hit.next > #segments
  return lines
end

-- the car on the map: lat, lon of it and of a point 30 m ahead
local function carOnMap()
  if S.state ~= 'driving' or not S.stream then return nil end
  local p, v = focus()
  if not p then return nil end
  local dir
  if v and v:length() > 2 then
    dir = v:normalized()
  else
    local veh = getPlayerVehicle(0)
    dir = veh and veh:getDirectionVector() or vec3(0, 1, 0)
  end
  local lat, lon = worldToGeo(p.x, p.y)
  if not lat then return nil end
  local lat2, lon2 = worldToGeo(p.x + dir.x * 30, p.y + dir.y * 30)
  return {lat = lat, lon = lon, lat2 = lat2, lon2 = lon2}
end

local function loadCoverage()
  if S.coverage or S.now - (S.coverageAt or -10) < 2 then return end
  S.coverageAt = S.now
  if FS:fileExists('/e2r_world/coverage.json') then
    local ok, c = pcall(jsonReadFile, '/e2r_world/coverage.json')
    if ok and c and c.boxes then S.coverage = c.boxes end
  end
end

-- The landing zones as non-overlapping rectangles. Pack coverage boxes are the geographic bounds
-- of projected cells, so neighbours overlap and a translucent fill drew darker stripes where they
-- did. Edges snap to a 0.005 degree grid, each band between edges gets the union of its boxes,
-- and equal neighbouring bands join. Done once per status (the boxes table changes on refresh).
local SNAP = 0.005
local mergedFrom, merged = nil, {}
local function mergedCoverage(boxes)
  if boxes == mergedFrom then return merged end
  mergedFrom, merged = boxes, {}
  if not boxes or #boxes == 0 then return merged end
  -- outwards: neighbouring cells of a tilted grid leave hairline gaps between their boxes
  local bands, keys = {}, {}
  for _, c in ipairs(boxes) do
    local w, s = math.floor(c[1] / SNAP), math.floor(c[2] / SNAP)
    local e, n = math.ceil(c[3] / SNAP), math.ceil(c[4] / SNAP)
    if e > w and n > s then
      for y = s, n - 1 do
        local band = bands[y]
        if not band then band = {}; bands[y] = band; keys[#keys + 1] = y end
        band[#band + 1] = {w, e}
      end
    end
  end
  table.sort(keys)
  local open = {}   -- intervals of the band above, 'w:e' -> its rectangle
  for _, y in ipairs(keys) do
    local band = bands[y]
    table.sort(band, function(a, b) return a[1] < b[1] end)
    local runs, cur = {}, nil
    for _, iv in ipairs(band) do
      if cur and iv[1] <= cur[2] then cur[2] = math.max(cur[2], iv[2])
      else cur = {iv[1], iv[2]}; runs[#runs + 1] = cur end
    end
    local now = {}
    for _, r in ipairs(runs) do
      local key = r[1] .. ':' .. r[2]
      local rect = open[key]
      if rect and rect[4] == y * SNAP then rect[4] = (y + 1) * SNAP
      else
        rect = {r[1] * SNAP, y * SNAP, r[2] * SNAP, (y + 1) * SNAP}
        merged[#merged + 1] = rect
      end
      now[key] = rect
    end
    open = now
  end
  return merged
end

-- Per country: its zone's bounds and the PRESETS inside it, once per status (native.at per
-- preset and frame cost ~120 lookups a frame).
local packsFrom, packs = nil, {}
local function packInfo()
  local status = S.status
  if status == packsFrom and packs.items and (not status or status.countries == packs.countries and status.regions == packs.regions) then return packs end
  packsFrom, packs = status, {countries = status and status.countries, regions = status and status.regions, byId = {}, items = {}}
  for _, region in ipairs(status and status.regions or {}) do
    local p = packs.byId[region.country] or {regions = 0, presets = {}, sections = {}}
    packs.byId[region.country] = p
    p.regions = p.regions + 1
    for _, c in ipairs(region.coverage or {}) do
      p.box = p.box and {math.min(p.box[1], c[1]), math.min(p.box[2], c[2]), math.max(p.box[3], c[3]), math.max(p.box[4], c[4])}
        or {c[1], c[2], c[3], c[4]}
    end
  end
  if NATIVE then
    for _, place in ipairs(native.sectionPlaces(status and status.regions)) do
      local pack = packs.byId[place[4]]
      if pack then pack.sections[#pack.sections + 1] = place end
    end
    for _, preset in ipairs(PRESETS) do
      local country = native.at(preset[2], preset[3])
      local p = country and packs.byId[country.id]
      if p then p.presets[#p.presets + 1] = preset end
    end
    for _, c in ipairs(packs.countries or {}) do
      if c.available then
        local entry = {id = c.id, title = c.title, landing = c.landing, starts = {}, country = c}
        local function add(place)
          for _, other in ipairs(entry.starts) do
            if math.abs(place[2] - other[2]) < .00018 and math.abs(place[3] - other[3]) < .00018 then return end
          end
          entry.starts[#entry.starts + 1] = place
        end
        local p = packs.byId[c.id]
        for _, place in ipairs(p and p.sections or {}) do add(place) end
        for _, place in ipairs(p and p.presets or {}) do add(place) end
        if c.landing then add({c.title, c.landing.lat, c.landing.lon}) end
        packs.items[#packs.items + 1] = entry
      end
    end
    table.sort(packs.items, function(a,b) return a.title < b.title or a.title == b.title and a.id < b.id end)
  end
  return packs
end

-- the zoom that shows a {w, s, e, n} box in a width x height map
local function fitZoom(box, width, height)
  local x0, y0 = merc(box[4], box[1], 0)
  local x1, y1 = merc(box[2], box[3], 0)
  local zx = math.log(width * 0.85 / math.max(1e-9, x1 - x0)) / math.log(2)
  local zy = math.log(height * 0.85 / math.max(1e-9, y1 - y0)) / math.log(2)
  return math.max(3, math.min(13, math.floor(math.min(zx, zy))))
end

local function flyToPack(country, width, height)
  local p = packInfo().byId[country.id]
  S.selectedPack = country.id
  if S.pickerBrowser then S.pickerBrowser.pack = country.id end
  if p and p.box then
    S.center = {lat = (p.box[2] + p.box[4]) / 2, lon = (p.box[1] + p.box[3]) / 2}
    S.zoom = fitZoom(p.box, width or S.mapW or W, height or S.mapH or H)
  elseif country.landing then
    S.center, S.zoom = {lat = country.landing.lat, lon = country.landing.lon}, 9
  end
  if country.landing then setMarker(country.landing.lat, country.landing.lon) end
end

-- a round button drawn on the map (imgui items over the map's InvisibleButton never get the
-- hover); returns hovered, clicked
-- look: the maps' theme colours (maptheme.colours), nil for the old white buttons; a label
-- 'fit' or 'world' is drawn as a mark (the fonts have no such glyphs)
local function mapButton(dl, x, y, size, label, mouse, clicked, look)
  local hover = mouse.x >= x and mouse.x <= x + size and mouse.y >= y and mouse.y <= y + size
  local face = look and (hover and look.buttonHover or look.panel) or (hover and col(0.93, 0.95, 0.97) or col(1, 1, 1))
  local ink = look and look.text or col(0.2, 0.2, 0.22)
  local radius = look and math.min(8, look.radius * .6) or 5
  im.ImDrawList_AddRectFilled(dl, im.ImVec2(x, y), im.ImVec2(x + size, y + size), face, radius)
  im.ImDrawList_AddRect(dl, im.ImVec2(x, y), im.ImVec2(x + size, y + size), look and look.rule or col(0, 0, 0, 0.25), radius, 0, 1)
  local cx, cy = x + size / 2, y + size / 2
  if look and (label == '+' or label == '-') then
    local a = size * .22
    im.ImDrawList_AddLine(dl, im.ImVec2(cx - a, cy), im.ImVec2(cx + a, cy), ink, 2)
    if label == '+' then im.ImDrawList_AddLine(dl, im.ImVec2(cx, cy - a), im.ImVec2(cx, cy + a), ink, 2) end
  elseif label == 'fit' then
    local a, b = size * .24, size * .12
    for _, c in ipairs({{-1, -1}, {1, -1}, {-1, 1}, {1, 1}}) do
      local px, py = cx + c[1] * a, cy + c[2] * a
      im.ImDrawList_AddLine(dl, im.ImVec2(px, py), im.ImVec2(px - c[1] * b, py), ink, 1.8)
      im.ImDrawList_AddLine(dl, im.ImVec2(px, py), im.ImVec2(px, py - c[2] * b), ink, 1.8)
    end
  elseif label == 'world' then
    im.ImDrawList_AddCircle(dl, im.ImVec2(cx, cy), size * .28, ink, 20, 1.5)
    im.ImDrawList_AddLine(dl, im.ImVec2(cx - size * .28, cy), im.ImVec2(cx + size * .28, cy), ink, 1.2)
    im.ImDrawList_AddLine(dl, im.ImVec2(cx, cy - size * .28), im.ImVec2(cx, cy + size * .28), ink, 1.2)
  elseif label == 'car' and look then
    local s = size * .26
    im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(cx, cy - s * 1.2), im.ImVec2(cx - s, cy + s), im.ImVec2(cx + s, cy + s), look.car)
  else
    local t = im.CalcTextSize(label)
    im.ImDrawList_AddText1(dl, im.ImVec2(x + (size - t.x) / 2, y + (size - t.y) / 2), ink, label)
  end
  return hover, hover and clicked
end

-- metres per pixel at a latitude -> a 1/2/5 x 10^k bar up to ~110 px
local function drawScale(dl, x, y, lat, z, look)
  local mpp = 156543.03392 * math.cos(math.rad(lat)) / 2 ^ z
  local metres = mpp * 110
  local p = 10 ^ math.floor(math.log10(metres))
  local nice = metres / p >= 5 and 5 * p or metres / p >= 2 and 2 * p or p
  local px = nice / mpp
  local label = nice >= 1000 and string.format('%g %s', nice / 1000, L('км', 'km')) or string.format('%g %s', nice, L('м', 'm'))
  local ink = look and look.text or col(0.2, 0.2, 0.22)
  im.ImDrawList_AddRectFilled(dl, im.ImVec2(x - 4, y - 18), im.ImVec2(x + px + 4, y + 4), look and look.panelSoft or col(1, 1, 1, 0.75), 3)
  im.ImDrawList_AddLine(dl, im.ImVec2(x, y), im.ImVec2(x + px, y), ink, 2)
  im.ImDrawList_AddLine(dl, im.ImVec2(x, y), im.ImVec2(x, y - 5), ink, 2)
  im.ImDrawList_AddLine(dl, im.ImVec2(x + px, y), im.ImVec2(x + px, y - 5), ink, 2)
  im.ImDrawList_AddText1(dl, im.ImVec2(x + 2, y - 17), ink, label)
end

-- view: {center = {lat, lon}, zoom, follow}; pick: a click sets the landing marker
local function drawMap(width, height, view, pick)
  width, height = width or W, height or H
  view = view or S
  mapFrame, mapLoads = mapFrame + 1, 0
  local car = carOnMap()
  if view.follow and car then view.center = {lat = car.lat, lon = car.lon} end
  -- the zoom is a real number on its way to its target, a thrown map still glides (mapmotion.lua)
  local motion = M.mapmotion
  view.minZoom = NATIVE and 2 or 3
  do
    local io = im.GetIO()
    motion.step(view, io and io.DeltaTime or 0, width, height)
  end
  if not NATIVE and view.zoom ~= math.floor(view.zoom) then
    -- the companion's map tiles are whole levels: no easing between them
    view.zoom = motion.level(view.zoomTo or view.zoom)
    view.zoomTo, view.zoomSeen = view.zoom, view.zoom
  end
  im.InvisibleButton('##map', im.ImVec2(width, height))
  local hovered = im.IsItemHovered()
  local r0 = im.GetItemRectMin()
  local r1 = im.ImVec2(r0.x + width, r0.y + height)
  local dl = im.GetWindowDrawList()
  local mouse = im.GetMousePos()
  local clicked = hovered and im.IsMouseClicked(0)
  local onControl = false   -- the mouse is over something of the map's own (no pan, no marker)
  -- the maps' theme (maptheme.lua): worldmap.lua sets the atlas's view.look, the landing chooser
  -- its own (drawPicker); the companion's old map has none
  local look = (view.world or pick) and view.look or nil
  im.ImDrawList_PushClipRect(dl, r0, r1, true)
  im.ImDrawList_AddRectFilled(dl, r0, r1, look and look.water or col(0.67, 0.75, 0.8))
  -- z: the zoom; zl: the whole level nearest to it, where the caches by zoom are kept, and zf
  -- the stretch of that level's pixels to the zoom's
  local z = view.zoom
  local zl = motion.level(z)
  local zf = 2 ^ (z - zl)
  local n = 2 ^ z
  local cx, cy = merc(view.center.lat, view.center.lon, z)
  local x0, y0 = cx - width / 2, cy - height / 2
  local function screen(lat, lon)
    local x, y = merc(lat, lon, z)
    return r0.x + x - x0, r0.y + y - y0
  end
  local north, west = unmerc(x0, y0, z)
  local south, east = unmerc(x0 + width, y0 + height, z)
  local missing = 0
  local credit = '© OpenStreetMap contributors'
  local photoSource
  if NATIVE then
    view.photo = LIMIT.photoOn()
    -- the overview's light chart tinted to the theme, the sea in its water (planetMap.draw)
    if look then
      local rgba = M.maptheme.rgba('map')
      view.tint, view.sea = look.tint, rgba.water
    else
      view.tint, view.sea = nil, nil
    end
    photoSource = planetMap.draw(im, dl, r0, width, height, view, merc, unmerc, col)
    credit = (photoSource or 'Natural Earth') .. ' · ' .. credit
  else
    -- the wrapper's default tint (IM_COL32_WHITE) is not defined in the game: nil broke AddImage
    local white = col(1, 1, 1)
    for tx = math.floor(x0 / 256), math.floor((x0 + width) / 256) do
      for ty = math.max(0, math.floor(y0 / 256)), math.min(n - 1, math.floor((y0 + height) / 256)) do
        local sx, sy = r0.x + tx * 256 - x0, r0.y + ty * 256 - y0
        local x = tx % n
        local t = mapTile(z, x, ty, true)
        if t then
          im.ImDrawList_AddImage(dl, t.texId, im.ImVec2(sx, sy), im.ImVec2(sx + 256, sy + 256), im.ImVec2(0, 0), im.ImVec2(1, 1), white)
        else
          missing = missing + 1
          for k = 1, math.min(6, z) do
            local f = 2 ^ k
            local a = mapTile(z - k, math.floor(x / f), math.floor(ty / f), false)
            if a then
              local u, v = (x % f) / f, (ty % f) / f
              im.ImDrawList_AddImage(dl, a.texId, im.ImVec2(sx, sy), im.ImVec2(sx + 256, sy + 256),
                im.ImVec2(u, v), im.ImVec2(u + 1 / f, v + 1 / f), white)
              break
            end
          end
        end
      end
    end
    if #mapWant > 0 then
      request({type = 'maptiles', tiles = mapWant})
      mapWant = {}
    end
  end
  -- where a landing works: one even tint (pick only; the minimap stays clean)
  loadCoverage()
  if pick or not NATIVE or (view.world and view.coverage) then
    -- under a look: its accent, and fainter from a town's zoom (the whole view is in a pack there)
    local green = look and (z < 10.5 and look.cover or look.coverNear) or col(0.12, 0.62, 0.28, 0.12)
    for _, c in ipairs(mergedCoverage(S.coverage)) do
      if c[3] >= west and c[1] <= east and c[4] >= south and c[2] <= north then
        -- whole pixels: neighbours share an edge exactly, no lighter seam between them
        local ax, ay = screen(c[4], c[1])
        local bx, by = screen(c[2], c[3])
        ax, ay, bx, by = math.floor(ax + 0.5), math.floor(ay + 0.5), math.floor(bx + 0.5), math.floor(by + 0.5)
        if bx > ax and by > ay then
          im.ImDrawList_AddRectFilled(dl, im.ImVec2(ax, ay), im.ImVec2(bx, by), green)
        end
      end
    end
  end
  -- the roads of the installed packs at every zoom: overview tiles when far, strokes by class
  -- closer, the blocks' streets closest (maproads.lua, LIMIT.mapRoads)
  if NATIVE then
    if M.maproads then M.maproads.theme = look end
    LIMIT.mapRoads(dl, z, zl, r0, x0, y0, width, height, north, west, south, east, photoSource)
    if M.maproads then M.maproads.theme = nil end
  end
  if NATIVE and S.stream and z >= 11.5 and not pick and not view.world then
    -- the loaded tiles' lanes on a map without the packs' streets: projected once per manifest,
    -- drawn only where the view is (all of them every frame, unculled, took 11 ms and 1 MB of
    -- garbage a frame in Stone Town)
    local seen, lane = {}, photoSource and col(.99, .94, .77, .72) or col(0.4, 0.43, 0.45)
    for _, tile in pairs(S.tiles) do
      for _, line in ipairs(navLines(tile.manifest)) do
        local b = line.box
        if not seen[line.id] and b[1] <= north and b[3] >= south and b[2] <= east and b[4] >= west then
          seen[line.id] = true
          -- Mercator pixels at this zoom, once per line and zoom; points under 4 px from the last
          -- drawn one are skipped (every ImVec2 is an engine object, i.e. garbage)
          local m = line.merc
          if line.zoom ~= zl then
            m = {}
            local g = line.geo
            for k = 1, #g - 1, 2 do m[k], m[k + 1] = merc(g[k], g[k + 1], zl) end
            line.merc, line.zoom = m, zl
          end
          local ox, oy = r0.x - x0, r0.y - y0
          local px, py = m[1] * zf + ox, m[2] * zf + oy
          local last = #m - 1
          -- a segment's end is the next one's start: one ImVec2 per drawn point, not two
          -- (the minimap was ~1000 ImVec2 a frame in central Kyiv, most of the widget's 1.2 ms)
          local from = im.ImVec2(px, py)
          for k = 3, last, 2 do
            local x, y = m[k] * zf + ox, m[k + 1] * zf + oy
            if k == last or (x - px) ^ 2 + (y - py) ^ 2 >= 36 then
              local to = im.ImVec2(x, y)
              im.ImDrawList_AddLine(dl, from, to, lane, 2)
              from, px, py = to, x, y
            end
          end
        end
      end
    end
  end
  -- the roads driven so far, under the route (driven.lua): green
  if not S.drivenOff and not (view.world and S.drivenHidden) and M.driven and M.driven.draw then
    local t = M.drivenRecord()
    if t and t.count > 0 then
      M.driven.draw(t, im, dl, zl, r0.x - x0, r0.y - y0, merc, col(.1, .72, .36, .85), north, west, south, east, zf)
    end
  end
  -- a job's plan (missions.lua through worldmap.lua): the legs after the active one, dashed
  if view.planDraw then view.planDraw(im, dl, zl, r0.x - x0, r0.y - y0, merc, north, west, south, east, zf) end
  -- the route and its flag, over the streets and under the labels
  if M.navigator and S.state == 'driving' then
    M.navigator.draw(im, dl, zl, r0.x - x0, r0.y - y0, merc, col, north, west, south, east, zf, look)
  end
  -- the controls' corners and the pins keep the labels off
  local creditWidth = im.CalcTextSize(credit).x + 10
  local creditLabel = creditWidth + 140 > width and L('© Джерела', '© Sources') or credit
  creditWidth = im.CalcTextSize(creditLabel).x + 10
  local creditBottom = r1.y
  if NATIVE then
    planetMap.beginLabels(r0, r1)
    if hovered or not view.follow or view.world then
      planetMap.reserve(r1.x - (look and 56 or 44), r0.y, r1.x, r0.y + (view.world and (look and 248 or 178)
        or look and (car and 150 or 100) or car and 106 or 72))
    end
    if view.reserve then view.reserve(planetMap) end
    planetMap.reserve(r0.x, r1.y - 26, r0.x + 140, r1.y)
    planetMap.reserve(r1.x - creditWidth, creditBottom - 18, r1.x, creditBottom)
    if car then
      local x, y = screen(car.lat, car.lon)
      planetMap.reserve(x - 13, y - 13, x + 13, y + 13)
    end
    if S.marker then
      local x, y = screen(S.marker.lat, S.marker.lon)
      planetMap.reserve(x - 9, y - 24, x + 9, y + 1)
    end
  end
  -- the installed packs as pins until their streets show: a click flies to the pack
  local pinHit
  if NATIVE and pick and z < 10 then
    -- under a look: dark discs with the accent in them, the chosen pack filled with it
    local blue, rim = look and look.panel or col(0.13, 0.4, 0.85), look and look.accent or col(1, 1, 1)
    for _, country in ipairs(S.status and S.status.countries or {}) do
      local at = country.available and country.landing
      if at and at.lat <= north + 1 and at.lat >= south - 1 and at.lon >= west - 1 and at.lon <= east + 1 then
        local x, y = screen(at.lat, at.lon)
        local selected = S.selectedPack == country.id
        local c = selected and (look and look.action or col(0.1, 0.6, 0.3)) or blue
        im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y - 12), 8, rim)
        im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x - 6, y - 9), im.ImVec2(x + 6, y - 9), im.ImVec2(x, y), rim)
        im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y - 12), 6.5, c)
        im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(x - 4.8, y - 9.5), im.ImVec2(x + 4.8, y - 9.5), im.ImVec2(x, y - 1.5), c)
        im.ImDrawList_AddCircleFilled(dl, im.ImVec2(x, y - 12), 2.5, selected and look and look.actionText or rim)
        -- the name where it fits (packs of one country crowd together; a hover names any pin)
        local t = im.CalcTextSize(country.title)
        local lx, ly = x + 11, y - 12 - t.y / 2 - 2
        local named = planetMap.place(x - 9, y - 22, lx + t.x + 8, y + 2)
        local hover = mouse.x >= x - 9 and mouse.y >= y - 22 and mouse.y <= y + 2 and mouse.x <= (named and lx + t.x + 8 or x + 9)
        if named then
          im.ImDrawList_AddRectFilled(dl, im.ImVec2(lx, ly), im.ImVec2(lx + t.x + 8, ly + t.y + 4),
            look and (hover and look.buttonHover or look.panelSoft) or hover and col(1, 1, 0.85) or col(1, 1, 1, 0.92), 4)
          im.ImDrawList_AddText1(dl, im.ImVec2(lx + 4, ly + 2),
            look and (selected and look.accent or look.text) or selected and col(0.05, 0.4, 0.2) or col(0.1, 0.2, 0.45), country.title)
        else
          planetMap.reserve(x - 9, y - 22, x + 9, y + 2)
        end
        if hover and hovered then pinHit = country end
      end
    end
  end
  -- cities and countries
  local placeHit
  if NATIVE then
    view.labelInk, view.labelHalo = look and look.label or nil, look and look.labelHalo or nil
    placeHit = planetMap.drawLabels(im, dl, r0, width, height, view, merc, unmerc, col, lang, hovered and mouse or nil)
  end
  -- World points and streamed pins share the space left by geographic names.
  if M.pins and M.pins.texture == nil then M.pins.texture = LIMIT.mapTexture() end
  if view.overlay then view.overlay(dl, screen, z, north, west, south, east, mouse, hovered, r0, r1) end
  -- Mark only loaded scenes, so the map and the generated world use the same OSM facts.
  -- Bound both the draw count and crowding in dense streets; no per-frame world scan (pins.lua).
  if NATIVE and S.stream and z >= 12 and not view.noPins then
    local box = M.pinBox
    box.n, box.s, box.e, box.w = north, south, east, west
    M.pins.draw(im, dl, S.tiles, z, box, worldToGeo, screen, col, M.brandStyles, planetMap, view.acceptPin, look)
  end
  if view.planTop then view.planTop(im, dl, zl, r0.x - x0, r0.y - y0, merc, north, west, south, east, zf) end
  if S.marker then
    local mx, my = screen(S.marker.lat, S.marker.lon)
    -- a pin on the landing point: red, or the look's destination colour with a light rim
    local rim, face, dot = col(1, 1, 1), col(0.86, 0.15, 0.12), col(0.5, 0.05, 0.05)
    if look then
      rim, face, dot = look.text, look.dest, look.destInk
      im.ImDrawList_AddCircleFilled(dl, im.ImVec2(mx, my - 14), 20, look.routeGlow, 24)
    end
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(mx, my - 14), 9, rim)
    im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(mx - 7, my - 11), im.ImVec2(mx + 7, my - 11), im.ImVec2(mx, my), rim)
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(mx, my - 14), 7.5, face)
    im.ImDrawList_AddTriangleFilled(dl, im.ImVec2(mx - 5.6, my - 11.5), im.ImVec2(mx + 5.6, my - 11.5), im.ImVec2(mx, my - 1.5), face)
    im.ImDrawList_AddCircleFilled(dl, im.ImVec2(mx, my - 14), 3, dot)
  end
  if car then
    -- an arrow along the heading, with a white rim for any background
    local px, py = screen(car.lat, car.lon)
    local qx, qy = screen(car.lat2, car.lon2)
    local dx, dy = qx - px, qy - py
    local len = math.sqrt(dx * dx + dy * dy)
    if len < 1e-6 then dx, dy, len = 0, -1, 1 end
    dx, dy = dx / len, dy / len
    local function arrow(s, c)
      im.ImDrawList_AddTriangleFilled(dl,
        im.ImVec2(px + dx * 12 * s, py + dy * 12 * s),
        im.ImVec2(px - dx * 8 * s - dy * 8 * s, py - dy * 8 * s + dx * 8 * s),
        im.ImVec2(px - dx * 8 * s + dy * 8 * s, py - dy * 8 * s - dx * 8 * s), c)
    end
    if look then im.ImDrawList_AddCircleFilled(dl, im.ImVec2(px, py), 22, look.carGlow, 24) end
    arrow(1.35, look and look.carRim or col(1, 1, 1))
    arrow(1, look and look.car or col(0.1, 0.45, 0.95))
  end
  -- zoom buttons and the scale; the atlas has two more: the selection or the route in view, the world
  local zoomStep
  if hovered or not view.follow or view.world then
    local bx, size = r1.x - (look and 52 or 38), look and 40 or 28
    local by = r0.y + 10
    local hIn, cIn = mapButton(dl, bx, by, size, '+', mouse, clicked, look)
    local hOut, cOut = mapButton(dl, bx, by + size + 2, size, '-', mouse, clicked, look)
    local hCar, cCar = false, false
    local row = by + (size + 2) * 2 + 8
    if car then
      hCar, cCar = mapButton(dl, bx, row, size, look and 'car' or '@', mouse, clicked, look)
      if cCar then
        view.center = {lat = car.lat, lon = car.lon}
        if not pick then view.follow = true end
      end
      if hCar and hovered then im.SetTooltip(L('До авто', 'Center on car')) end
      row = row + size + 8
    end
    local hFit, hWorld = false, false
    if view.world and view.onFit then
      local c
      hFit, c = mapButton(dl, bx, row, size, 'fit', mouse, clicked, look)
      if c then view.onFit(width, height) end
      if hFit and hovered then im.SetTooltip(view.fitTip or L('Показати вибране', 'Show the selection')) end
      row = row + size + 2
      hWorld, c = mapButton(dl, bx, row, size, 'world', mouse, clicked, look)
      if c then view.center, view.zoom, view.zoomTo, view.follow = {lat = 30, lon = 15}, 2, 2, false end
      if hWorld and hovered then im.SetTooltip(L('Весь світ', 'Whole world')) end
    end
    onControl = hIn or hOut or hCar or hFit or hWorld
    if cIn then zoomStep = 1 elseif cOut then zoomStep = -1 end
  end
  drawScale(dl, r0.x + (view.scaleLeft or 10), r1.y - 8, view.center.lat, z, look)
  im.ImDrawList_AddRectFilled(dl, im.ImVec2(r1.x - creditWidth, creditBottom - 18), im.ImVec2(r1.x, creditBottom),
    look and look.panelSoft or col(.06, .12, .15, .84), 3)
  im.ImDrawList_AddText1(dl, im.ImVec2(r1.x - creditWidth + 5, creditBottom - 17), look and look.muted or col(.98, .99, 1), creditLabel)
  if creditLabel ~= credit and hovered and mouse.x >= r1.x - creditWidth and mouse.y >= creditBottom - 18 then
    im.SetTooltip(credit)
    onControl = true
  end
  -- what a click here would do
  if pick and hovered and not onControl and (pinHit or placeHit) then
    local tip = pinHit and (pinHit.title .. L(' - показати пакет', ' - show the pack')) or (placeHit.name .. L(' - поставити точку', ' - set the point'))
    local t = im.CalcTextSize(tip)
    im.ImDrawList_AddRectFilled(dl, im.ImVec2(mouse.x + 14, mouse.y + 16), im.ImVec2(mouse.x + 22 + t.x, mouse.y + 20 + t.y),
      look and look.panelSoft or col(0.12, 0.13, 0.15, 0.92), 4)
    im.ImDrawList_AddText1(dl, im.ImVec2(mouse.x + 18, mouse.y + 18), look and look.text or col(1, 1, 1), tip)
  end
  im.ImDrawList_PopClipRect(dl)
  -- a tile asked long ago and still not here: the companion could not download it
  if missing > 0 then
    for _, a in pairs(mapAsked) do
      if S.now - a.first > MAP_RETRY then
        im.TextColored(im.ImVec4(1, 0.6, 0.2, 1), L('Частина мапи не завантажилась (інтернет?) - пробую ще.',
          'Part of the map did not load (internet?) - retrying.'))
        break
      end
    end
  end
  -- wheel: zoom round the cursor (round the car while following), a level a notch, eased;
  -- drag: pan, stops following, and the map glides on when it is let go;
  -- click: the landing point (a pin: its pack; a city: the city)
  local io = im.GetIO()
  local px, py = mouse.x - r0.x, mouse.y - r0.y
  if zoomStep then
    -- the buttons zoom round the centre
    motion.zoomBy(view, zoomStep, nil, nil, width, height)
  elseif hovered and io.MouseWheel ~= 0 then
    motion.zoomBy(view, io.MouseWheel > 0 and 1 or -1, px, py, width, height)
  end
  if clicked and not onControl then
    view.dragging, view.dragMoved = true, 0
    motion.stop(view)
  end
  if view.dragging then
    if im.IsMouseDown(0) then
      local d = im.GetMouseDragDelta(0, 0)
      motion.drag(view, d.x, d.y, io.DeltaTime or 0)
      if d.x ~= 0 or d.y ~= 0 then
        view.dragMoved = view.dragMoved + math.abs(d.x) + math.abs(d.y)
        if view.dragMoved > 4 then view.follow = false end
        im.ResetMouseDragDelta(0)
      end
    else
      if pick and view.dragMoved < 4 and hovered then
        if pinHit then flyToPack(pinHit, width, height)
        elseif placeHit then setMarker(placeHit.lat, placeHit.lon)
        else setMarker(unmerc(x0 + px, y0 + py, z)) end
      elseif view.onClick and view.dragMoved < 4 and hovered then
        if view.world and placeHit then view.onClick(placeHit.lat, placeHit.lon, placeHit)
        else view.onClick(unmerc(x0 + px, y0 + py, z)) end
      end
      if view.dragMoved < 4 then motion.stop(view) end
      motion.release(view)
      view.dragging = false
    end
  end
end

local function countTiles()
  local loaded, loading = 0, 0
  for _, t in pairs(S.tiles) do
    if t.state == 'loaded' then loaded = loaded + 1 else loading = loading + 1 end
  end
  return loaded, loading
end

-- --- the look: our windows only (pushed round Begin/End, the game's own UI keeps its style) ------
local theme
local function pushTheme()
  if not theme then
    local function c(r, g, b, a) return im.ImVec4(r, g, b, a or 1) end
    theme = {colors = {
      {im.Col_WindowBg, c(0.10, 0.11, 0.13, 0.97)}, {im.Col_ChildBg, c(0.13, 0.14, 0.17, 1)},
      {im.Col_TitleBg, c(0.10, 0.18, 0.30, 1)}, {im.Col_TitleBgActive, c(0.12, 0.28, 0.50, 1)},
      {im.Col_FrameBg, c(0.19, 0.21, 0.25, 1)}, {im.Col_FrameBgHovered, c(0.24, 0.27, 0.32, 1)},
      {im.Col_Button, c(0.21, 0.24, 0.29, 1)}, {im.Col_ButtonHovered, c(0.27, 0.33, 0.41, 1)},
      {im.Col_ButtonActive, c(0.18, 0.42, 0.78, 1)}, {im.Col_Header, c(0.16, 0.38, 0.70, 0.65)},
      {im.Col_HeaderHovered, c(0.22, 0.44, 0.76, 0.55)}, {im.Col_HeaderActive, c(0.18, 0.42, 0.78, 0.9)},
      {im.Col_Separator, c(0.28, 0.30, 0.35, 1)}, {im.Col_Text, c(0.92, 0.93, 0.95, 1)},
      {im.Col_TextDisabled, c(0.50, 0.53, 0.58, 1)}},
      vars = {{im.StyleVar_WindowRounding, 8}, {im.StyleVar_ChildRounding, 6}, {im.StyleVar_FrameRounding, 5}},
      vars2 = {{im.StyleVar_WindowPadding, im.ImVec2(12, 10)}, {im.StyleVar_FramePadding, im.ImVec2(8, 5)},
        {im.StyleVar_ItemSpacing, im.ImVec2(8, 6)}},
      muted = c(0.62, 0.65, 0.70, 1), accent = c(0.45, 0.70, 1, 1), warn = c(1, 0.65, 0.3, 1),
      selected = c(0.16, 0.36, 0.65, 1),
      green = c(0.13, 0.55, 0.30, 1), greenHover = c(0.16, 0.65, 0.36, 1), greenActive = c(0.10, 0.45, 0.25, 1)}
  end
  for _, p in ipairs(theme.colors) do im.PushStyleColor2(p[1], p[2]) end
  for _, p in ipairs(theme.vars) do im.PushStyleVar1(p[1], p[2]) end
  for _, p in ipairs(theme.vars2) do im.PushStyleVar2(p[1], p[2]) end
end
local function popTheme()
  im.PopStyleColor(#theme.colors)
  im.PopStyleVar(#theme.vars + #theme.vars2)
end

-- Packs by part of the world for the picker's initial camera.
local function presetName(p) return lang == 'en' and p[5] or p[1] end
local function packGroup(country)
  local l = country.landing
  if not l then return 'other' end
  if l.lon >= -30 and l.lon <= 60 and l.lat >= 35 then return 'europe' end
  if l.lon < -30 then return l.lat >= 12 and 'america' or 'south' end
  if l.lon <= 55 and l.lat < 37 then return 'africa' end
  if l.lon > 110 and l.lat < -10 then return 'oceania' end
  return 'asia'
end

-- buttons that wrap to the next line when the row is full
local function flowButtons(items, onClick)
  local spacing = im.GetStyle().ItemSpacing.x
  local avail = im.GetContentRegionAvailWidth()
  local used = 0
  for k, item in ipairs(items) do
    local name = presetName(item)
    local w = im.CalcTextSize(name).x + 16
    if k > 1 and used + spacing + w <= avail then im.SameLine(); used = used + spacing + w else used = w end
    if im.Button(name .. '##preset' .. k) then onClick(item) end
  end
end

local function drawSidebar(mapW, mapH)
  if NATIVE and M.worldmap and M.worldmap.drawBrowser then
    S.pickerBrowser = S.pickerBrowser or {pack = S.selectedPack}
    local api = LIMIT.worldApi()
    M.worldmap.index.step()
    S.pickerApi = S.pickerApi or setmetatable({
      selectPack = function(c)
        if c then flyToPack(c.country, S.mapW, S.mapH) else S.selectedPack = nil end
      end,
      -- the chooser's own look (drawPicker), the old window's colours without one
      theme = function() return S.pickStyle or api.theme() end,
    }, {__index = api})
    M.worldmap.drawBrowser(S.pickerApi, S, S.pickerBrowser, function(p)
      if p.kind == 'country' then
        S.center, S.zoom = {lat = p.lat, lon = p.lon}, p.zoom
        S.marker, S.selectedPack = nil, nil
      else goTo(p.lat, p.lon, p.zoom) end
    end)
    return
  end
  if NATIVE then
    for _, c in ipairs(packInfo().items) do
      if im.Selectable1(c.title .. '##pack_' .. c.id, S.selectedPack == c.id) then flyToPack(c.country, mapW, mapH) end
      if S.selectedPack == c.id then flowButtons(c.starts, function(p) goTo(p[2], p[3], 15) end) end
    end
  else
    local shown = {}
    for _, p in ipairs(PRESETS) do if presetInPackage(p) then shown[#shown + 1] = p end end
    flowButtons(shown, function(p) goTo(p[2], p[3], 15) end)
  end
end

-- under the map: the point, the landing button, coordinates
local function drawLandingBar()
  -- (the look's colours where the chooser has one: the one filled button is its action)
  local style = S.pickStyle
  local theme = style or theme
  if S.marker then
    local country = NATIVE and native.at(S.marker.lat, S.marker.lon)
    if not NATIVE or country then
      im.PushStyleColor2(im.Col_Button, style and style.action or theme.green)
      im.PushStyleColor2(im.Col_ButtonHovered, style and style.action or theme.greenHover)
      im.PushStyleColor2(im.Col_ButtonActive, style and style.action or theme.greenActive)
      if style then im.PushStyleColor2(im.Col_Text, style.actionText) end
      if im.Button(L('Висадитися тут', 'Land here'), im.ImVec2(200, 30)) then land('Land here in the picker') end
      im.PopStyleColor(style and 4 or 3)
      im.SameLine()
      -- while driving: the route to the point instead of a new landing (the driven region only)
      if M.navigator and S.state == 'driving' then
        local car, x, y = focus(), native.localPoint(S.marker.lat, S.marker.lon)
        if car and x and im.Button(L('Вести сюди', 'Navigate here'), im.ImVec2(140, 30)) then
          M.navigator.setDestination(x, y, S.marker.lat, S.marker.lon, car, lang)
          S.pickerOpen = false
        end
        im.SameLine()
      end
      im.Text(string.format('%s%.5f, %.5f', country and (country.title .. '  ') or '', S.marker.lat, S.marker.lon))
    elseif M.live then
      if im.Button(L('Завантажити й висадитися', 'Download and land'), im.ImVec2(240, 30)) then
        M.live.request(S.marker.lat, S.marker.lon)
        S.liveArmed = true
      end
      local st = M.live.status()
      if S.liveArmed and st and (st.message_uk or st.message_en) then
        im.TextColored(theme.muted, lang == 'en' and (st.message_en or st.message_uk) or (st.message_uk or st.message_en))
      elseif S.liveArmed then
        im.TextColored(theme.warn, L('Завантаження ще не почалось.',
          'The download has not started.'))
      else
        im.TextColored(theme.muted, L('Пакета тут немає. Кнопка качає OSM і висоти в самій грі.',
          'No pack here. The button downloads OSM and elevation in the game.'))
      end
      if S.liveArmed and native.at(S.marker.lat, S.marker.lon) then
        S.liveArmed = false
        land('a finished in-game download')
      end
    else
      im.TextColored(theme.warn, string.format(L('%.5f, %.5f - тут немає даних. Оберіть підсвічену зону або встановіть пакет.',
        '%.5f, %.5f - no data here. Pick a highlighted area or install a pack.'), S.marker.lat, S.marker.lon))
    end
  else
    im.TextColored(theme.muted, L('Клікніть на мапі в підсвіченій зоні, щоб обрати точку висадки.',
      'Click inside a highlighted area to pick the landing point.'))
  end
  im.SetNextItemWidth(220)
  im.InputTextWithHint('##coords', L('широта, довгота', 'latitude, longitude'), coordBuf, 64)
  im.SameLine()
  if im.Button(L('Перейти', 'Go')) then
    local lat, lon = ffi.string(coordBuf):match('(-?%d+%.?%d*)%s*[,; ]%s*(-?%d+%.?%d*)')
    if lat then goTo(tonumber(lat), tonumber(lon), 15) end
  end
  im.SameLine()
  im.TextColored(theme.muted, L('Колесо - масштаб, перетягування - рух, клік - точка', 'Wheel - zoom, drag - pan, click - point'))
end

local function drawProblems()
  if S.lastError then
    im.TextColored(im.ImVec4(1, 0.3, 0.3, 1), L('Помилка мода: ', 'Mod error: ') .. S.lastError:sub(1, 160))
  end
  if not serverUp() then
    im.TextColored(im.ImVec4(1, 0.45, 0.3, 1), L('Компаньйон Earth2Road не відповідає. Запустіть EarthNG.bat і натисніть «Запустити».',
      'The Earth2Road companion is not responding. Run EarthNG.bat and press Start.'))
  end
  if NATIVE and S.status and #(S.status.errors or {}) > 0 then
    if im.CollapsingHeader1(L('Проблеми з пакетами', 'Pack errors')) then
      for _, err in ipairs(S.status.errors) do im.TextWrapped(tostring(err.message or err)) end
    end
  end
end

-- UA/EN beside "Hide": the whole widget and the map labels switch at once, remembered on disk
local function drawLangButton()
  im.SameLine()
  if im.Button((lang == 'en' and 'UA' or 'EN') .. '##lang') then
    setLang(lang == 'en' and 'uk' or 'en')
    S.viewDirty = true
  end
  if im.IsItemHovered() then im.SetTooltip(L('Switch to English', 'Перемкнути на українську')) end
end

-- The landing chooser in the atlas's design (worldmap.lua M.draw): the chart over the whole
-- screen in the maps' theme, a bar at the top, the packs and places in a card at the left, the
-- landing in a card at the bottom. (Until 1.4.0 it was a window of the old blue style with a
-- light chart.) LIMIT.PICK: the bar's height, the card's width, the gap from the edges.
LIMIT.PICK = {top = 46, card = 344, edge = 12}
local function drawPicker()
  local G = LIMIT.PICK
  local mt = M.maptheme
  local style = mt and mt.style and mt.style(im, 'map') or nil
  S.look = mt and mt.colours and mt.colours('map', col) or nil
  S.pickStyle = style
  local pushed = 0
  if style then
    for _, c in ipairs(style.colors) do im.PushStyleColor2(c[1], c[2]) end
    pushed = #style.colors
  end
  local io = im.GetIO()
  local w, h = io.DisplaySize.x, io.DisplaySize.y
  local viewport = im.GetMainViewport and im.GetMainViewport()
  if viewport and viewport.Size.x > 0 and viewport.Size.y > 0 then w, h = viewport.Size.x, viewport.Size.y end
  local ox, oy = viewport and viewport.Pos.x or 0, viewport and viewport.Pos.y or 0
  local fixed = im.WindowFlags_NoTitleBar + im.WindowFlags_NoResize + im.WindowFlags_NoMove + im.WindowFlags_NoCollapse
  im.PushStyleVar2(im.StyleVar_WindowPadding, im.ImVec2(0, 0))
  im.SetNextWindowPos(im.ImVec2(ox, oy), im.Cond_Always)
  im.SetNextWindowSize(im.ImVec2(w, h), im.Cond_Always)
  -- the chart's window stays behind the cards (it never comes to the front when clicked)
  M.winguard.begin(im, 'EarthNG##planet', fixed + im.WindowFlags_NoBringToFrontOnFocus + im.WindowFlags_NoScrollbar
    + im.WindowFlags_NoScrollWithMouse)
  im.PopStyleVar()
  -- the bar: the name, what to do, then the language, hide and (while driving) back at the right
  im.BeginChild1('##planettop', im.ImVec2(w, G.top), false, im.WindowFlags_NoScrollbar + im.WindowFlags_NoScrollWithMouse)
  im.SetCursorPos(im.ImVec2(16, 9))
  im.SetWindowFontScale(1.25)
  im.TextColored(style and style.accent or theme.accent, 'EarthNG')
  im.SetWindowFontScale(1)
  im.SameLine(0, 22)
  im.SetCursorPosY(im.GetCursorPosY() + 3)
  im.TextColored(style and style.muted or theme.muted, L('Оберіть, де висадитися: пакет зліва або місце на мапі',
    'Choose where to land: a pack on the left or a place on the map'))
  local hide, back, tongue = L('Приховати', 'Hide'), L('Повернутися до їзди', 'Back to driving'), lang == 'en' and 'UA' or 'EN'
  local pad = im.GetStyle().FramePadding.x * 2
  local right = im.CalcTextSize(hide).x + im.CalcTextSize(tongue).x + 2 * pad + 8 + 16
  if S.pickerOpen then right = right + im.CalcTextSize(back).x + pad + 8 end
  im.SameLine(math.max(im.GetCursorPosX() + 12, w - right))
  im.SetCursorPosY(7)
  if S.pickerOpen then
    if im.Button(back) then S.pickerOpen = false end
    im.SameLine(0, 8)
  end
  if im.Button(tongue .. '##lang') then
    setLang(lang == 'en' and 'uk' or 'en')
    S.viewDirty = true
  end
  if im.IsItemHovered() then im.SetTooltip(L('Switch to English', 'Перемкнути на українську')) end
  im.SameLine(0, 8)
  if im.Button(hide) then S.widgetHidden = true end
  im.EndChild()
  local mapW, mapH = math.max(200, w), math.max(200, h - G.top - 4)
  S.mapW, S.mapH = mapW, mapH
  -- the part of the world with the most packs in view on the first opening (all of them
  -- together can span the planet)
  if S.fitAll then
    local count, best, box = {}, nil, nil
    for _, country in ipairs(S.status and S.status.countries or {}) do
      if country.available then
        local g = packGroup(country)
        count[g] = (count[g] or 0) + 1
        if not best or count[g] > count[best] then best = g end
      end
    end
    for _, country in ipairs(S.status and S.status.countries or {}) do
      local p = packInfo().byId[country.id]
      if country.available and packGroup(country) == best and p and p.box then
        box = box and {math.min(box[1], p.box[1]), math.min(box[2], p.box[2]), math.max(box[3], p.box[3]), math.max(box[4], p.box[4])}
          or {p.box[1], p.box[2], p.box[3], p.box[4]}
      end
    end
    box = box or (S.status and S.status.packageBox)
    if box then
      S.center = {lat = (box[2] + box[4]) / 2, lon = (box[1] + box[3]) / 2}
      S.zoom = fitZoom(box, mapW, mapH)
    end
    S.fitAll = nil
  end
  local x0, y0 = ox + G.edge, oy + G.top + G.edge
  local cardH = mapH - 2 * G.edge - 34
  -- the cards keep the names and the markers off the chart's covered parts
  S.pickBoxes = S.pickBoxes or {}
  S.pickBoxes[1] = {x0, y0, x0 + G.card, y0 + cardH}
  S.reserve = S.reserve or function(place)
    for _, b in ipairs(S.pickBoxes) do place.reserve(b[1], b[2], b[3], b[4]) end
  end
  S.scaleLeft = 10
  im.SetCursorScreenPos(im.ImVec2(ox, oy + G.top))
  drawMap(mapW, mapH, S, true)
  im.End()
  -- the card: the packs and their places (worldmap.drawBrowser), what is wrong above them
  local float = fixed + im.WindowFlags_NoSavedSettings + (im.WindowFlags_NoDocking or 0)
  im.SetNextWindowPos(im.ImVec2(x0, y0), im.Cond_Always)
  im.SetNextWindowSize(im.ImVec2(G.card, cardH), im.Cond_Always)
  if viewport and im.SetNextWindowViewport then im.SetNextWindowViewport(viewport.ID) end
  im.Begin('EarthNG##planetcard', nil, float)
  im.TextColored(style and style.accent or theme.accent, L('Куди висадитися', 'Where to land'))
  im.Separator()
  im.PushTextWrapPos(0)
  drawProblems()
  im.PopTextWrapPos()
  drawSidebar(mapW, mapH)
  im.End()
  -- the landing: the point, the one filled button, the coordinates; in the middle of the chart's
  -- free part, over its lower edge
  local free = w - G.card - 2 * G.edge
  im.SetNextWindowPos(im.ImVec2(x0 + G.card + G.edge + free / 2, oy + h - G.edge - 26), im.Cond_Always, im.ImVec2(.5, 1))
  if viewport and im.SetNextWindowViewport then im.SetNextWindowViewport(viewport.ID) end
  im.Begin('EarthNG##planetbar', nil, float + im.WindowFlags_AlwaysAutoResize)
  drawLandingBar()
  local at, size = im.GetWindowPos(), im.GetWindowSize()
  S.pickBoxes[2] = {at.x, at.y, at.x + size.x, at.y + size.y}
  im.End()
  if pushed > 0 then im.PopStyleColor(pushed) end
end

-- Live density and draw distance. Density rebuilds scenes while roads stay in
-- place; changing only distances or global small-decor caps needs no rebuild.
local TUNE_DEFAULT = quality.preset(50)

local function ensureTune()
  if S.tune then return end
  S.tune = {}
  for k, v in pairs(TUNE_DEFAULT) do S.tune[k] = v end
end

applyTune = function(force)
  ensureTune()
  if not NATIVE or not native.setTune then return end
  -- The player's own tune (S.tune: the sliders, the file) and the one in force: the same in the
  -- generator's auto mode, everything at its top in extreme and screenshot (quality.modeTune).
  local own = (S.mode or 'auto') == 'auto'
  if own then S.tune = quality.clamp(S.tune) end
  -- The layers the player switched off (quality.lua M.LAYERS) leave the tune in force, not the
  -- player's own: trees, grass and street furniture are counts, the rest are the generator's
  -- options (native.lua M.layers). A layer changed rebuilds the scenery as a density does.
  S.layers = S.layers or quality.layers(quality.levelOf(S.tune))
  local layersChanged = native.setLayers and native.setLayers(S.layers)
  local now = native.setTune(LIMIT.groundTune(quality.withLayers(quality.modeTune(S.tune, S.mode), S.layers)))
  if type(now) ~= 'table' then now = S.tune end
  local base = S.appliedTune or TUNE_DEFAULT
  local rebuild = (force or layersChanged) and true or false
  for _, key in ipairs({'maxTrees','maxFarTrees','maxGrass','maxRocks','forestSpacing','groundSpacing','groundTrees','propSpacing'}) do
    if now[key] ~= base[key] then rebuild = true end
  end
  if ((now.parkedCars or 0) > 0) ~= ((base.parkedCars or 0) > 0) then rebuild = true end
  if rebuild then
    local keep = {}
    for _, job in ipairs(S.queue or {}) do
      if job.horizon or not job.scene and not job.far then keep[#keep+1] = job end
    end
    S.queue = keep
    if S.job and (S.job.scene or S.job.far) then S.co, S.job = nil, nil end
    -- Keep driveable road meshes and collision under the car throughout the rebuild.
    for key, tile in pairs(S.tiles) do
      retireForest(tile)
      buryGroup('E2RD_' .. key); buryGroup('E2RS_' .. key)
      tile.decor = tileGroup('E2RD_' .. key, true)
      tile.left = tile.roadLeft
      tile.sceneStarted, tile.sceneComplete, tile.sceneLeft = nil, nil, nil
      tile.refreshScene = true
      native.unload(key)
    end
    for key, far in pairs(S.far) do
      retireForest(far); buryGroup('E2RF_' .. key)
      -- (its buildings and tree cards are groups of their own: left here, nothing owned them)
      LIMIT.buryDeco(far)
      far.dropped = true; native.unload(key, 'far')
    end
    S.far = {}
    -- the scenes that went keep their collision until a rebuild: the new ones stand elsewhere
    S.collisionDirty, S.removedCollision = true, true
  end
  local ok, cfg = pcall(jsonReadFile, LANG_FILE)
  cfg = ok and type(cfg) == 'table' and cfg or {}
  cfg.lang, cfg.tune, cfg.layers = lang, S.tune, S.layers
  pcall(jsonWriteFile, LANG_FILE, cfg, true)
  result.tuneApplied = S.now
  S.tuneCustom = quality.custom(S.tune)
  S.appliedTune, S.ownApplied = {}, {}
  for k, v in pairs(now) do S.appliedTune[k] = v end
  for k, v in pairs(S.tune) do S.ownApplied[k] = v end
end

-- The generator's mode (quality.lua M.MODES), from the option `mode`:
--   auto        detail by the car's speed;
--   extreme     every quality setting at its top and nothing held back for speed: the models
--               keep the player's detail scale, the grass its full layers, a wood its fill, a far
--               tile its buildings and trees, the far ring its whole disk;
--   screenshot  extreme, and the land along the camera's look drawn on to quality.SHOT.reach m,
--               the generator and the spawn queue taking a long frame while the camera rests.
-- The player's own sliders are kept (S.tune) and come back with auto.
function M.setMode(name)
  name = quality.mode(name)
  local was = S.mode or 'auto'
  S.mode = name
  if NATIVE and native.setMode then native.setMode(name) end
  if name ~= 'auto' then LIMIT.lodRestore() end
  local T = detail.turf
  if T then T.full = name ~= 'auto' end
  result.mode = name
  if name ~= was or not S.appliedTune then applyTune() end   -- rebuilds the scenery when the density changed
  return name
end

function M.modeGet() return S.mode or 'auto' end

-- Parked cars (parking.lua): the spots of the loaded tiles go to the game every parking.EVERY s,
-- the pool follows the setting. The cars load (~0.5 s a car) while the camera comes down, round
-- the spawn point, not in the drive. A pool car left on a tile that has gone or lost its
-- collision would fall through the world: it is moved to a usable spot first.
local function updateParking()
  if S.parkedPick then
    ensureTune()
    S.tune.parkedCars, S.parkedPick = S.parkedPick, nil
    applyTune()
  end
  if not NATIVE or not S.stream or (S.state ~= 'driving' and S.state ~= 'spawning') then return end
  if S.now - (S.parkAt or -1e9) < parking.EVERY then return end
  S.parkAt = S.now
  S.park = S.park or parking.new()
  local timer = hptimer()
  parking.sync(S.park, S.tiles, S.coll and S.coll.keptPoints and function(x, y) return S.coll:cellActive(x, y, LIMIT.roadCell) end or nil)
  local syncMs = timer:stopAndReset()
  local p = focus()
  if S.state == 'spawning' then local sp = S.landing.spawn.pos; p = vec3(sp[1], sp[2], sp[3]) end
  if p then
    local want = (S.appliedTune or TUNE_DEFAULT).parkedCars or 0
    if parking.step(S.park, want, vec3(p.x, p.y, p.z)) then result.parkedSpawns = (result.parkedSpawns or 0) + 1 end
    result.parkingStepMs = math.max(result.parkingStepMs or 0, timer:stopAndReset())
    if S.state == 'driving' and S.park.spawned > 0 and gameplay_parking then
      for _, id in ipairs(gameplay_parking.getParkedCarsList() or {}) do
        if be:getObjectActive(id) then
          local x, y = be:getObjectPositionXYZ(id)
          local tile = S.tiles[string.format('%d_%d', tileOf(x, y))]
          -- (a road met through its cells' proxies has ground only in the cells a rebuild took:
          -- tileshapes.lua CELLS, collision.lua KEEP_RING round the car, 448 m across)
          if not (tile and tile.collided) or (S.coll and S.coll:cellActive(x, y, LIMIT.roadCell) == false) then
            gameplay_parking.forceTeleport(id, vec3(p.x, p.y, p.z), 0, 200)
            result.parkedRescued = (result.parkedRescued or 0) + 1
          end
        end
      end
    end
  end
  if syncMs > (result.parkingSyncMs or 0) then result.parkingSyncMs = syncMs end
  result.parkingSpots, result.parkingSpotsAll, result.parkedCars = S.park.count, S.park.total, S.park.spawned
end

-- the generator's modes, for the widget and the option (quality.lua M.MODES)
LIMIT.MODES = {{'auto', 'Авто', 'Auto'}, {'extreme', 'Екстрим', 'Extreme'}, {'screenshot', 'Скриншот', 'Screenshot'}}

-- The stock big map (M) shows only tiles the level has loaded. Ours is the planet page:
-- click lands there (the stream follows), it does not teleport the car into an empty world.
-- The roads of the installed packs on a map (maproads.lua): the sidecars' overview tiles up to
-- zoom 10, strokes by class from there, the blocks' streets from STREETS, and from EXACT the
-- blocks' own lines for every class once any of them is decoded (they are the true ones; the
-- sidecar's are simplified by 11 m). z: the zoom, zl: its whole level.
LIMIT.road = {view = {}, sets = {}, classes = {}, box = {}}
-- path -> a texture for the map's images (the overview tiles, the markers' atlas); false where
-- the engine's loader is not there (a test)
function LIMIT.mapTexture()
  local ok, utils = pcall(require, 'ui/imguiUtils')
  if not ok or type(utils) ~= 'table' or not utils.texObj then return false end
  return function(path) return utils.texObj(path) end
end
function LIMIT.mapRoads(dl, z, zl, r0, x0, y0, width, height, north, west, south, east, photo)
  local roads, R = M.maproads, LIMIT.road
  if not roads or z < roads.RASTER_FROM - .5 then return end
  R.catalog = R.catalog or require('ge/extensions/e2r/mapCatalog')
  if roads.texture == nil then roads.texture = LIMIT.mapTexture() end
  local v = R.view
  v.rx, v.ry, v.x0, v.y0, v.scale, v.width, v.height = r0.x, r0.y, x0, y0, 256 * 2 ^ z, width, height
  if z < roads.VECTOR then
    roads.raster(im, dl, col, R.catalog, v, z, photo)
    return
  end
  local sets, classes, box = R.sets, R.classes, R.box
  for k = #sets, 1, -1 do sets[k] = nil end
  local blocks
  if z >= roads.STREETS then
    box.w, box.s, box.e, box.n = west, south, east, north
    blocks = native.mapRoads(box, 3, z)
  end
  local exact = blocks ~= nil and z >= roads.EXACT and #blocks > 0
  if not exact then roads.sidecar(R.catalog, 11, west, south, east, north, sets, readFile, jsonDecode) end
  classes[1], classes[2], classes[3] = true, true, z >= roads.TERTIARY
  classes[4], classes[5] = blocks ~= nil, blocks ~= nil and z >= roads.LANES
  if blocks then
    -- a block's lines become Mercator arrays a few thousand points a frame, not a block at once
    local left = 12000
    for _, lines in ipairs(blocks) do
      local made = lines.made
      if not made then made = {done = 0}; lines.made = made end
      local i = made.done
      while i < #lines and left > 0 do
        i = i + 1
        made[i] = roads.ofBlock(lines[i])
        left = left - made[i].n
      end
      made.done = i
      -- under EXACT the blocks give the streets only: the main roads are the sidecar's
      made.from = exact and 1 or 4
      sets[#sets + 1] = made
    end
  end
  roads.draw(im, dl, col, sets, v, zl, photo, classes)
end

function LIMIT.bigMapHook()
  S.bigHook = true
  local ext = rawget(_G, 'freeroam_bigMapMode') or rawget(_G, 'freeroam_bigMap')
  if type(ext) ~= 'table' then S.bigKey = true; return end
  local function open()
    local io = im and im.GetIO()
    if S.bigMap and io and io.WantTextInput then return end
    S.bigMap = not S.bigMap
  end
  if ext.toggleBigMap then ext.toggleBigMap = open end
  if ext.enterBigMap then ext.enterBigMap = open end
end

function LIMIT.bigMapKey()
  if not im or not im.IsKeyPressed(im.GetKeyIndex(im.Key_M)) then return end
  local io = im.GetIO()
  if io and io.WantTextInput then return end
  S.bigMap = not S.bigMap
end

-- a job of missions.lua holds the GPS (the player's own routes wait until it ends)
function LIMIT.missionActive()
  local m = M.missions
  return type(m) == 'table' and type(m.active) == 'function' and m.active() or false
end

-- what the world map (worldmap.lua) may use of this file, made once
function LIMIT.worldApi()
  if LIMIT.api then return LIMIT.api end
  LIMIT.api = {
    im = im, col = col, L = L, lang = function() return lang end, theme = function() return S.atlasTheme or theme end,
    atlasTheme = function(t) S.atlasTheme = t end,
    pushTheme = pushTheme, popTheme = popTheme, winguard = M.winguard, planetMap = planetMap,
    drawMap = function(w, h, view) drawMap(w, h, view) end,
    packs = function() return packInfo().items end,
    packAt = function(lat, lon)
      local country = native.at(lat, lon)
      return country and country.id
    end,
    photo = function() return LIMIT.photoOn() end,
    setPhoto = function(on) M.options.set('mapPhoto', on, 'map') end,
    car = carOnMap,
    start = function() return S.center, S.state == 'driving' and 14 or S.zoom end,
    -- the route followed: its lines for the panel, and dropping it
    route = function() return M.navigator and S.state == 'driving' and M.navigator.lines(L) or nil end,
    -- (a job's route goes with the job: its Cancel in the Missions tab)
    clearRoute = function()
      if M.navigator and not LIMIT.missionActive() then M.navigator.clear() end
    end,
    missionActive = function() return LIMIT.missionActive() end,
    canLand = function(lat, lon) return NATIVE and native.at(lat, lon) or nil end,
    land = function(lat, lon)
      setMarker(lat, lon)
      land('Land here on the world map')
      S.bigMap = false
    end,
    canNavigate = function() return M.navigator ~= nil and S.state == 'driving' end,
    -- one more point on the route in hand: true, 'full' (the route has its most stops), or false
    addStop = function(lat, lon)
      if not (M.navigator and M.navigator.addStop and S.state == 'driving') then return false end
      if LIMIT.missionActive() then return false end
      local car, x, y = focus(), native.localPoint(lat, lon)
      if not (car and x) then return false end
      return M.navigator.addStop(x, y, lat, lon, car, lang) and true or 'full'
    end,
    avoidMotorways = function() return M.options and M.options.get('avoidMotorways') or false end,
    setAvoidMotorways = function(on) if M.options then M.options.set('avoidMotorways', on, 'map') end end,
    driven = function()
      if S.drivenOff then return nil end
      local t = M.drivenRecord()
      return t and M.driven.stats(t) or nil
    end,
    navigate = function(lat, lon)
      if not (M.navigator and S.state == 'driving') then return false end
      if LIMIT.missionActive() then return false end
      local car, x, y = focus(), native.localPoint(lat, lon)
      if not (car and x) then return false end
      M.navigator.setDestination(x, y, lat, lon, car, lang)
      return true
    end,
    close = function() S.bigMap = false end,
    -- the look (maptheme.lua): the atlas's colours and window style, a theme's colours for its
    -- sample, the options it is kept in
    mapLook = function() return M.maptheme.colours('map', col) end,
    mapStyle = function() return M.maptheme.style(im, 'map') end,
    themeColours = function(name) return M.maptheme.colours(name, col) end,
    option = function(key) return M.options and M.options.get(key) end,
    setOption = function(key, value) if M.options then M.options.set(key, value, 'map') end end,
    resetLook = function() if M.options then M.options.run('lookReset') end end,
    showDriven = function() return not S.drivenHidden end,
    setShowDriven = function(on) S.drivenHidden = not on end,
    -- the route as numbers (navigator.state), its stops, its box (south, west, north, east)
    routeState = function() return M.navigator and S.state == 'driving' and M.navigator.state() or nil end,
    routeStops = function() return M.navigator and M.navigator.stops() or {} end,
    routeBox = function()
      local _, route = M.navigator and M.navigator.info()
      if not (route and route.chunks) then return nil end
      local s, w, n, e = math.huge, math.huge, -math.huge, -math.huge
      for _, c in ipairs(route.chunks) do
        local b = c.box
        s, w, n, e = math.min(s, b[1]), math.min(w, b[2]), math.max(n, b[3]), math.max(e, b[4])
      end
      return s < n and {s, w, n, e} or nil
    end,
    -- a change of the manual route's stops: the new route is found first, the old one stays
    -- until it is (navigator.preview, then adopt)
    editStops = function(what, k) LIMIT.editStops(what, k) end,
    distance = function(m) return M.navigator.distance(m, L) end,
    -- the street and its district and town (short: the first two parts of the line under it)
    place = function(short)
      local t = S.location
      if not t or not t.main then return nil end
      local rest = t.rest
      if rest and short then
        local a, b = rest:match('^([^,]+),%s*([^,(]+)')
        rest = a and (a .. ', ' .. b:gsub('%s+$', '')) or rest:match('^[^,]+')
      end
      return rest and (t.main .. ' · ' .. rest) or t.main
    end,
    missions = M.missions,
  }
  return LIMIT.api
end

-- missions.lua's view of the world: the GPS, the packs' points, the car (the one driven, not the
-- camera's focus), what does not count (a free camera, a replay), its file of totals
function LIMIT.missionsStep()
  local missions = M.missions
  if not (type(missions) == 'table' and missions.step and M.navigator) then return end
  local env = S.missionsEnv
  if not env then
    local car, flags = {}, {}
    env = {
      index = function() return M.worldmap and M.worldmap.index or nil end,
      toLocal = function(lat, lon) return native.localPoint(lat, lon) end,
      toGeo = function(x, y) return native.toGeo(x, y) end,
      lang = function() return lang end,
      car = function()
        local veh = getPlayerVehicle(0)
        if not veh then return nil end
        local p, v = veh:getPosition(), veh:getVelocity()
        car.x, car.y, car.vx, car.vy = p.x, p.y, v.x, v.y
        car.speed = math.sqrt(v.x * v.x + v.y * v.y + v.z * v.z)
        car.id = veh:getID()
        car.lat, car.lon = native.toGeo(p.x, p.y)
        return car
      end,
      flags = function()
        local camera = rawget(_G, 'commands')
        flags.freeCam = type(camera) == 'table' and type(camera.isFreeCamera) == 'function' and camera.isFreeCamera() or false
        local replay = rawget(_G, 'core_replay')
        flags.replay = S.replayPose ~= nil
          or (type(replay) == 'table' and type(replay.getState) == 'function' and replay.getState() == 'playback') or false
        return flags
      end,
      read = function() return jsonReadFile(missions.FILE) end,
      write = function(t) jsonWriteFile(missions.FILE, t, true) end,
    }
    S.missionsEnv = env
  end
  -- (a module swapped in by the developer's loop gets the same view: the table stays, its locals not)
  if not missions.attached() then missions.attach(env) end
  env.navigator = M.navigator
  missions.step(S.now, S.dtSim or 0)
end

function LIMIT.editStops(what, k)
  local navigator = M.navigator
  if not (navigator and navigator.preview and S.state == 'driving') then return end
  local list = {}
  for i, p in ipairs(navigator.stops()) do list[i] = p end
  if what == 'remove' then table.remove(list, k)
  elseif what == 'up' and k > 1 then list[k - 1], list[k] = list[k], list[k - 1] end
  if #list == 0 then navigator.clear(); return end
  local car = focus()
  if not car then return end
  local wm = M.worldmap and M.worldmap.state
  if wm then wm.stopsBusy, wm.stopsFailed = true, false end
  if S.stopsPreview then navigator.cancelPreview(S.stopsPreview) end
  S.stopsPreview = navigator.preview(car.x, car.y, list, lang, function(state, route)
    if wm then wm.stopsBusy = false end
    if state == 'ok' and route then navigator.adopt(route, list, lang, nil)
    elseif wm then wm.stopsFailed = true end
  end)
end

function LIMIT.drawBigMap()
  if M.worldmap then
    if NATIVE then planetMap.update(S.status and S.status.countries) end
    M.worldmap.draw(LIMIT.worldApi())
    return
  end
  local io = im.GetIO()
  local w, h = io.DisplaySize.x, io.DisplaySize.y
  local viewport = im.GetMainViewport and im.GetMainViewport()
  local origin = viewport and viewport.Pos
  if viewport and viewport.Size.x > 0 and viewport.Size.y > 0 then w, h = viewport.Size.x, viewport.Size.y end
  im.SetNextWindowPos(im.ImVec2(origin and origin.x or 0, origin and origin.y or 0), im.Cond_Always)
  im.SetNextWindowSize(im.ImVec2(w, h), im.Cond_Always)
  local flags = im.WindowFlags_NoTitleBar + im.WindowFlags_NoResize + im.WindowFlags_NoMove + im.WindowFlags_NoCollapse
  M.winguard.begin(im, 'EarthNG##bigmap', flags)
  S.big = S.big or {center = {lat = S.center.lat, lon = S.center.lon}, zoom = S.zoom or 12, follow = false}
  if not S.big.onClick then
    S.big.onClick = function(lat, lon)
      goTo(lat, lon, S.big.zoom or 12)
      land('a click on the old big map')
      S.bigMap = false
    end
  end
  drawMap(w, math.max(1, h - 36), S.big)
  if im.Button(L('Закрити', 'Close')) or im.IsKeyPressed(im.GetKeyIndex(im.Key_Escape)) then S.bigMap = false end
  im.End()
end

function M.compassDraw()
  if not M.compass or S.state ~= 'driving' or not getCameraQuat then return 0 end
  local p = focus()
  if not p then return 0 end
  local lat, lon = native.toGeo(p.x, p.y)
  if not lat then return 0 end
  local direction = getCameraQuat() * vec3(0, 1, 0)
  if direction.x*direction.x+direction.y*direction.y >= 1e-8 then
    local a, b = native.toGeo(p.x+direction.x*100, p.y+direction.y*100)
    if a then M.compassHeading = M.compass.bearing(lat, lon, a, b) end
  end
  M.compass.step(S.now, lat, lon, lang, S.tiles, native.toGeo)
  return M.compass.draw(im, lat, lon, M.compassHeading or 0, S.marker, lang)
end

-- What a driver must know while no window of ours is open: the edge of a downloaded area, the
-- world still being built under the car, the test autopilot. A line or two low on the screen,
-- only while there is something to say.
function LIMIT.notices()
  local st = S.status and S.status.stream
  local p = focus()
  local edge, wait
  if st and st.edgeKm and st.edgeKm < 3 then
    edge = st.live and string.format(L('Край вікна: %.1f км. Околиця ще докачується.',
        'Edge of the window: %.1f km. The surroundings are still downloading.'), math.max(0, st.edgeKm))
      or string.format(L('Край завантаженої області: %.1f км. Далі доріг немає: висадіться ближче до нової точки (мапа на M).',
        'Edge of the loaded area: %.1f km. No roads beyond it: land again nearer the new place (the map on M).'), math.max(0, st.edgeKm))
  end
  if p and not tileLoadedAt(p.x, p.y) then wait = L('Генерую світ попереду, зачекайте...', 'Generating the world ahead, please wait...') end
  if AP then
    wait = (wait and wait .. '  ' or '') .. string.format(L('Автопілот: %.1f км%s', 'Autopilot: %.1f km%s'), AP.travelled / 1000,
      AP.waiting and L(' (чекаю тайл)', ' (waiting for a tile)') or '')
  end
  if not edge and not wait then return end
  local function flag(name) return type(im[name]) == 'number' and im[name] or 0 end
  local viewport = im.GetMainViewport and im.GetMainViewport()
  local io = im.GetIO()
  local x, y, w, h = 0, 0, io and io.DisplaySize and io.DisplaySize.x or 1280, io and io.DisplaySize and io.DisplaySize.y or 720
  if viewport and viewport.Size and viewport.Size.x > 0 then x, y, w, h = viewport.Pos.x, viewport.Pos.y, viewport.Size.x, viewport.Size.y end
  im.SetNextWindowPos(im.ImVec2(x + w / 2, y + h * .82), flag('Cond_Always'), im.ImVec2(.5, 1))
  pushTheme()
  M.winguard.begin(im, 'EarthNG##notice', flag('WindowFlags_NoTitleBar') + flag('WindowFlags_AlwaysAutoResize')
    + flag('WindowFlags_NoMove') + flag('WindowFlags_NoInputs') + flag('WindowFlags_NoSavedSettings'))
  if edge then im.TextColored(im.ImVec4(1, 0.5, 0.2, 1), edge) end
  if wait then im.TextColored(im.ImVec4(1, 0.7, 0.2, 1), wait) end
  im.End()
  popTheme()
end

local function drawWindow()
  if test and test.clean then return end   -- a clean screen for recorded video
  -- The atlas covers the screen and names the street in its own top bar. The strip and the line
  -- are windows of their own: once they took focus (a restart at 2520x1080, 20.12) they stood
  -- over the atlas, so they are not drawn while it is open.
  M.compassOffset = not S.bigMap and M.compassDraw() or 0
  -- the corner panel (navpanel.lua) says the next turn itself: the line at the top keeps the street
  local panel = LIMIT.navpanelDraw()
  if M.location and S.location and S.state == 'driving' and not S.locationOff and not S.bigMap then
    M.location.draw(im, S.location, not panel and M.navigator and M.navigator.lines(L) or nil, M.compassOffset)
  end
  if M.poicard and S.poi and S.state == 'driving' and not S.poiCardOff and not S.bigMap and not S.pickerOpen then
    M.poicard.draw(im, S.poi, M.pins)
  end
  if NATIVE then planetMap.update(S.status and S.status.countries) end
  -- While driving nothing of ours stands on the screen but the lines above: the map is the
  -- game's own minimap (minimap.lua adds to it) and the atlas on M, the settings are the EarthNG
  -- tab of the pause menu. What the driver must know is a line at the bottom (LIMIT.notices).
  if S.state == 'driving' and not S.pickerOpen then
    LIMIT.notices()
    return
  end
  pushTheme()
  if S.widgetHidden then
    M.winguard.begin(im, 'EarthNG##restore', im.WindowFlags_AlwaysAutoResize)
    if im.Button(L('Показати мапу', 'Show map')) then S.widgetHidden = false; S.viewDirty = true end
    im.End()
    popTheme()
    return
  end
  if S.state == 'pick' or S.pickerOpen then
    drawPicker()
    popTheme()
    return
  end
  -- the landing under way: a small window of its own
  im.SetNextWindowSize(im.ImVec2(W, 0), im.Cond_Always)
  M.winguard.begin(im, L('EarthNG - висадка', 'EarthNG - Landing') .. '###progress', im.WindowFlags_NoCollapse + im.WindowFlags_AlwaysAutoResize)
  if im.Button(L('Приховати', 'Hide')) then S.widgetHidden = true end
  drawLangButton()
  local job = S.status and S.status.job
  if job and job.seq == S.landSeq then
    im.Text(string.format(L('Генерація %.5f, %.5f', 'Generating %.5f, %.5f'), job.lat or 0, job.lon or 0))
    im.ProgressBar(job.progress or 0, im.ImVec2(W - 24, 0), tostring(job.stage or ''))
    if job.state == 'error' then
      im.TextWrapped(L('Помилка: ', 'Error: ') .. tostring(job.message))
      if im.Button(L('Назад до мапи', 'Back to the map')) then S.state = 'pick' end
    end
  elseif S.state == 'generating' then
    im.Text(NATIVE and L('Завантажую дані пакета...', 'Loading pack data...') or
      L('Запит надіслано, чекаю на компаньйон...', 'Request sent, waiting for the companion...'))
  end
  if S.state == 'warmup' or S.state == 'spawning' then
    local loaded = countTiles()
    im.ProgressBar(math.min(1, loaded / 4), im.ImVec2(W - 24, 0), L('Спуск: будую світ', 'Descent: building the world'))
  end
  drawProblems()
  im.End()
  popTheme()
end

-- --- lifecycle -----------------------------------------------------------------------------------
local function inOurLevel()
  local f = getMissionFilename and getMissionFilename() or ''
  return f:find('/e2r_world/', 1, true) ~= nil
end

local function refreshCountries(why)
  if not NATIVE then return end
  native.refresh()
  S.status, S.coverage, S.centredOnPackage = native.status(), nil, nil
  -- A removed/disabled pack must stop contributing geometry as well as map coverage.
  if S.stream then
    if log then log('I', logTag, 'the world is dropped: ' .. tostring(why or 'mods changed')) end
    LIMIT.releaseHeld(true); LIMIT.stagingStep(true)
    for key, tile in pairs(S.tiles) do
      retireForest(tile)
      LIMIT.landGone(key, tile)
      dropGroup('E2RT_' .. key); dropGroup('E2RD_' .. key); dropGroup('E2RS_' .. key); tile.dropped = true
    end
    for key, far in pairs(S.far) do
      retireForest(far)
      dropGroup('E2RF_' .. key); far.dropped = true
    end
    for key, band in pairs(S.horizon or {}) do
      dropGroup(band.groupName or ('E2RH_' .. key:gsub('[^%w_]', '_')))
      band.dropped = true
    end
    dropGroup('E2RWorldWarmup'); dropGroup('E2RWorldPacks'); dropGroup('E2RWorldShapes')
    local horizon = scenetree.findObject('e2r_horizon')
    if horizon then horizon:delete() end
    pcall(VISTA.plane, nil)
    dropLights()
    if trafficRunning() then gameplay_traffic.deleteVehicles() end
    if S.flow then M.flowSet(0, true) end
    if S.walk then M.walkersPark() end
    M.knockPark()
    map.reset({})
    if ui_apps_minimap_roads and ui_apps_minimap_roads.reset then ui_apps_minimap_roads.reset() end
    S.navAt, S.navPos, S.navSerial, S.signalDirty, S.signalAt = nil, nil, nil, nil, nil
    S.stream, S.co, S.job, S.landing = nil, nil, nil, nil
    S.tiles, S.far, S.horizon, S.queue, S.nav, S.navPending, S.navLights = {}, {}, {}, {}, {}, {}, {}
    S.walks, S.walkAt, S.spotsAt = {}, nil, nil
    S.collisionDirty, S.state, S.coll = true, 'off', nil
  end
  if S.state == 'generating' or S.state == 'warmup' then
    S.state, S.landSeq, S.landAt, S.landTimer = 'off', nil, nil, nil
  end
end

function M.onModManagerModsMounted() refreshCountries('mods mounted') end
function M.onModActivated(mod) refreshCountries('mod activated ' .. tostring(type(mod) == 'table' and mod.modname or mod)) end
function M.onModDeactivated(mod) refreshCountries('mod deactivated ' .. tostring(type(mod) == 'table' and mod.modname or mod)) end
local function restorePackState()
  restoreSkyDriver()
  S.envAgain, S.exposurePending, S.exposureRetryAt = nil, nil, nil
  local lx = scenetree.findObject('PostEffectLocalExposureObject')
  for name, fields in pairs(S.envOrig or {}) do
    local obj = scenetree.findObject(name)
    if obj then
      for field, value in pairs(fields) do obj:setField(field, 0, value) end
      pcall(function() obj:postApply() end)
    end
  end
  for name, fields in pairs(S.packOrig or {}) do
    local mat = scenetree.findObject(name)
    if mat then
      for field, value in pairs(fields) do mat:setField(field, 0, value) end
      mat:reload()
    end
  end
  if lx and S.exposureOrig then lx.autoExposure, lx.manualEV = S.exposureOrig[1], S.exposureOrig[2] end
  S.exposureOrig, S.envOrig, S.packOrig, S.packSet, S.reloadQueue = nil, nil, nil, nil, nil
  S.packsWarm, S.packsExtra, S.packs, S.packEnv = nil, nil, nil, nil
  showPrecip(nil)
  showSun(nil)
  dropLights()
end

-- The workers of the level: spawned once, at its first landing (a vehicle's spawn is a long
-- frame, and a landing hides it), where the camera is; they do not move with the player.
function LIMIT.poolStart()
  if not (M.workers and NATIVE and native.pool) then return end
  local n = tonumber(M.poolSize) or 0
  -- the player's level says how many of them (quality.lua M.LEVELS pool): a weak machine's cores
  -- are the game's first
  -- (not in an automated run: its quality is a number of the old scale, and its pool is its own)
  if not test then n = math.min(n, quality.LEVELS[quality.levelOf(S.tune)].pool or n) end
  if rawget(_G, 'E2R_POOL') ~= nil then n = tonumber(rawget(_G, 'E2R_POOL')) or 0 end
  -- test_world.py --pool N / --no-pool (read here: the landing is asked for before the test's
  -- other switches are, and the first A/B ran both ways with the pool on)
  if test and test.pool ~= nil then n = tonumber(test.pool) or 0 end
  -- test_world.py --no-park / --no-shell, or E2R_PARK = false / E2R_SHELL = false in the console
  -- before a landing: the pool and the collision as they were until 24.11, for an A/B on one planet
  if native.park and ((test and test.park == false) or rawget(_G, 'E2R_PARK') == false) then native.park(false) end
  -- test_world.py --no-site / --no-demfix: the place's description (site.lua) and the local DEM
  -- patches (demfix.lua) off, for an A/B on one planet
  if test and test.site == false then native.site = false end
  if test and test.demFix == false then native.demFix = false end
  if test and test.cliff == true then native.cliff = true end
  if test and test.glade == true then native.glade = true end
  -- test_world.py --ground-kit: the game's own stones over the land (groundkit.lua, off by default)
  if test and test.groundKit == true then native.groundKit = true end
  -- test_world.py --ground-brink / --no-ground-brink: site.lua's brink over a wall (on by default)
  if test and test.groundBrink ~= nil then native.groundBrink = test.groundBrink == true end
  -- (the shared decision of open ground is on by default: --no-ground-form / --no-ground-plants)
  if test and test.groundForm ~= nil then native.groundForm = test.groundForm == true end
  if test and test.groundPlants ~= nil then native.groundPlants = test.groundPlants == true end
  if (test and test.shell == false) or rawget(_G, 'E2R_SHELL') == false then
    native.shell = false
    collision.KEEP_RING = collision.WANT_RING
  end
  -- test_world.py --slices a,b,c and --boost share,cap: the workers' slices for an A/B
  if test and type(test.slices) == 'table' and M.workers then
    M.workers.SLICES = {[0] = test.slices[1], [1] = test.slices[2] or test.slices[1], [2] = test.slices[3] or test.slices[2] or test.slices[1]}
  end
  if test and type(test.boostBy) == 'table' and M.workers then
    M.workers.BOOST, M.workers.BOOST_MAX = test.boostBy[1], test.boostBy[2] or M.workers.BOOST_MAX
  end
  -- test_world.py --collision '{"KEEP_RING": 2}': fields of collision.lua for an A/B
  if test and type(test.collision) == 'table' then
    for k, v in pairs(test.collision) do collision[k] = v end
  end
  -- the parked cars the drive keeps (parking.lua AMOUNTS; the quality's own when not given): the
  -- game moves them ahead of the player, a real car each (A/B, test_world.py --parked)
  if test and test.parked ~= nil then S.parkedPick = test.parked end
  -- test_world.py --workers '{"ADAPT": {"on": false}, "SLICE": 3}': fields of workers.lua
  -- for an A/B on one planet (a table merges into the field's table)
  if test and type(test.workers) == 'table' and M.workers then
    for k, v in pairs(test.workers) do
      if type(v) == 'table' and type(M.workers[k]) == 'table' then
        for kk, vv in pairs(v) do M.workers[k][kk] = vv end
      else
        M.workers[k] = v
      end
    end
  end
  if n <= 0 then
    native.pool(false)
    return
  end
  if not S.poolStarted then
    local p = focus()
    -- (the level's clock for the pool's report: when a worker's heap fell)
    M.workers.now = function() return S.now or 0 end
    S.poolStarted = M.workers.start(n, p and p.x or 0, p and p.y or 0, p and p.z or 0)
  end
  native.pool(S.poolStarted and true or false)
end
-- What a driving frame over 100 ms was made of, for the report (result.slow100: {cause = {frames,
-- ms}}): the part of our Lua that took most of it, or, when our Lua was under 40 % of the frame,
-- the engine's own largest share of it (its collector, the wait for vehicles' Lua, shadows...).
function LIMIT.slowFrame(frameMs)
  local tally = result.slow100 or {}
  result.slow100 = tally
  local top, topMs, sum = 'other', 0, 0
  for part, ms in pairs(S.frameParts or {}) do
    sum = sum + ms
    if ms > topMs then top, topMs = 'lua:' .. part, ms end
  end
  if sum < frameMs * .4 and Engine and Engine.Debug and Engine.Debug.getLastPerformanceMetrics then
    local m = S.slowMetrics or {}
    S.slowMetrics = m
    Engine.Debug.getLastPerformanceMetrics(m)
    top, topMs = 'engine', 0
    for name, ms in pairs(m) do
      if type(ms) == 'number' and ms < 1e5 and name ~= 'Lua' and ms > topMs then top, topMs = 'engine:' .. name, ms end
    end
  end
  local row = tally[top] or {0, 0}
  tally[top] = row
  row[1], row[2] = row[1] + 1, math.floor(row[2] + frameMs)
end
LIMIT.shapeGap = 2   -- frames between two shape files of a scene while driving
-- Shape files bundled into one frame. A new shape file's frame has ~10-15 ms of RenderShadows,
-- and once a frame however many files go in (out/perf probe-shape3: one, two or four new files in
-- a frame 14-18 ms; another TSStatic of a loaded file and a ProceduralMesh none). So a frame
-- that has taken a file while driving takes the next ones waiting at the head of the queue while
-- their calls together stay under shapeBundle.ms, shapeBundle.n files at most (whatever the gap
-- and the pairs: the frame is one shape frame either way). A call: shapeCall.fixed ms, .material
-- for each material and .ktri for each thousand triangles (probe-shape2: 2.8, 1.25, 0.13).
-- The hit comes with the load, not the first draw: a file registered and hidden in the same call
-- has it in that frame, shown later it has none (probe-shape6, 29.11), so a frame that loads a file
-- pays it whatever is shown when.
-- (refit 29.11 on the drive's own calls, out/perf p43-user-s: 1 material 2.7 ms, 5 7.0, 8 10.9; the
-- old 2.8 + 1.25 a material read a far tile's ground and its cards as 13.4 ms, and they never shared
-- a frame: 89 of 1870 shape frames had two files)
LIMIT.shapeCall = {fixed = 1.4, material = 1.15, ktri = .10}
-- A tile's shape files go in as TSStatics with 'dynamic' set ("Disable render optimizations for
-- static objects", BeamNG 0.40; the field's doc and id order in the exe, research/perf/p_tsfield.lua):
-- a static one with a new file made the frame's RenderShadows 16 ms and its call 6.2 ms, a dynamic one
-- 2.3 and 1.7 (probe-p51b, ten pairs of new 4-material files: frames 28.2 -> 10.3 ms). The static
-- path's cost grew with the distinct files live (~0.007 ms each). Each file is drawn once, so the
-- static path's sharing gives them nothing. Off: E2R_DYNAMIC = false, test_world.py --no-dynamic.
-- (BeamNG 0.39 has no such field: setField makes a dynamic field of that name, nothing else.)
function LIMIT.dynamicShapes()
  if rawget(_G, 'E2R_DYNAMIC') == false or (test and test.dynamic == false) then return false end
  return true
end
-- The dynamic files' own costs (probe-p51b: a 4-material file's call 1.6-1.8 ms, its frame as a calm
-- one): the call model, the bundle (a dynamic file's frame has no fixed hit for more files to share,
-- so a frame takes fewer ms of calls), the workers' boost for the frame of a heavy one.
LIMIT.shapeCallDyn = {fixed = 1.2, material = .12, ktri = .10}
-- (ms 6, n 4 until 1.12: with a frame in two for the queue, a town at speed needs its files in fewer frames)
LIMIT.shapeBundleDyn = {ms = 8, n = 6}
LIMIT.boostShapeDyn = {fixed = .3, material = .1}
-- A frame with shape files is a heavy one (the work that can wait a frame waits: LIMIT.busy, the
-- walkers, the graph, the far build, the generator's slice; the workers hear of it a frame ahead,
-- LIMIT.arm): with static files always, with dynamic ones past shapeHeavyMs of calls
LIMIT.shapeHeavyMs = 5
function LIMIT.bundleCap() return LIMIT.dynamicShapes() and LIMIT.shapeBundleDyn or LIMIT.shapeBundle end
function LIMIT.heavyJob(job)
  return not LIMIT.dynamicShapes() or LIMIT.callMs(job.item) > LIMIT.shapeHeavyMs
end
function LIMIT.shapeHeavy()
  if not LIMIT.dynamicShapes() then return true end
  local B = S.bundle
  return B ~= nil and B.frame == S.frameNo and B.ms > LIMIT.shapeHeavyMs
end
LIMIT.shapeBundle = {ms = 11, n = 4}
-- Riders: a file of at most `mats` materials (a horizon block, a far tile's cards: one each, 712 of
-- p43-user-s's 1870 shape frames) further on in the queue goes into a frame that has taken a file,
-- while the bundle's calls stay under shapeBundle.ms; looked for among the first `scan` jobs
LIMIT.rider = {mats = 2, scan = 80}
function LIMIT.riderAt()
  local B = S.bundle
  if not (B and B.frame == S.frameNo and S.state == 'driving' and B.n < LIMIT.bundleCap().n) then return nil end
  if rawget(_G, 'E2R_BUNDLE') == false or (test and test.bundle == false) then return nil end
  local q = S.queue
  for k = 1, math.min(#q, LIMIT.rider.scan) do
    local job = q[k]
    local it = job and job.item
    if it and it.kind == 'shape' and not (job.tile and job.tile.dropped) and #(it.mats or {}) <= LIMIT.rider.mats
        and B.ms + LIMIT.callMs(it) <= LIMIT.bundleCap().ms then
      return k
    end
  end
end
function LIMIT.callMs(item)
  local C = LIMIT.dynamicShapes() and LIMIT.shapeCallDyn or LIMIT.shapeCall
  return C.fixed + C.material * #(item.mats or {}) + C.ktri * (item.triangles or 0) / 1000
end
-- true when the job's shape file goes into this frame's bundle
function LIMIT.bundles(job)
  local B = S.bundle
  if not (B and B.frame == S.frameNo and S.state == 'driving' and job and job.item and job.item.kind == 'shape') then return false end
  if job.tile and job.tile.dropped then return false end
  if rawget(_G, 'E2R_BUNDLE') == false or (test and test.bundle == false) then return false end
  return B.n < LIMIT.bundleCap().n and B.ms + LIMIT.callMs(job.item) <= LIMIT.bundleCap().ms
end
-- the workers' boost for a shape's frame (LIMIT.arm): its file and those that will bundle with it
function LIMIT.bundleBoost(job)
  local BS = LIMIT.dynamicShapes() and LIMIT.boostShapeDyn or LIMIT.boostShape
  local function boost(item) return BS.fixed + BS.material * #(item.mats or {}) end
  local total, ms, n = boost(job.item), LIMIT.callMs(job.item), 1
  for k = 1, #S.queue do
    local other = S.queue[k]
    if other ~= job then
      if n >= LIMIT.bundleCap().n or not (other.item and other.item.kind == 'shape') then break end
      if not (other.tile and other.tile.dropped) then
        local c = LIMIT.callMs(other.item)
        if ms + c > LIMIT.bundleCap().ms then break end
        ms, n, total = ms + c, n + 1, total + boost(other.item)
      end
    end
  end
  return total
end
-- A long step of the game thread, told a frame ahead (LIMIT.arm), and the workers' slices
-- (LIMIT.poolTick). A vehicle's VM runs its slice from the end of this frame's GE Lua to the end
-- of the next frame's (workers.lua M.tick), so the frame before a long step the workers get a
-- slice longer by most of that step, which neither frame waits for while the slice ends in
-- time: a drive put in ~490 shape files of ~17 ms of GE Lua each and rebuilt the collision ~35
-- times at ~36 ms (drive-b2).
-- arm(what, ms): true when `what` (a queue job, 'collision') was announced in an earlier frame
-- and may run now; the first time it only announces it, and the step waits a frame.
-- boostShape: GE Lua's ms for a new shape file by its materials (the ledger's shape frames:
-- Lua 9.3 ms with one material, 24.9 with twelve, 7.4 without a shape).
LIMIT.boostShape = {fixed = .5, material = 1.4}
-- What it buys and costs (24.11, Kyiv centre, one planet): the workers do 20-45 % more a second.
-- Flown through at 90 km/h the ground 2 km ahead stood in 76 % of the frames against 6 %
-- (replay-c1 against replay-b1), and the frame was 21.1 ms against 16.9: the game thread now had
-- that ground to put in, and one tick in ten runs 1.5-3 times its slice, a long one further
-- (the wait for vehicles in a shape's frame: median 0.1 ms either way, the worst tenth 19 ms
-- against 1). Driven at 58 km/h, where nothing ahead was missing, it only cost: 25-27 ms a frame
-- against 22 (drive-c1, -c2 against drive-b2). So it follows the speed: nothing up to
-- boostFrom m/s, whole from boostFull (M.boost 'auto'; 'on' and 'off', test_world.py --boost
-- and --no-boost, E2R_BOOST = true / false in the console).
-- (under boostLeast of the whole nothing is announced: a step put off a frame for a slice a
-- millisecond longer only moves the gate)
LIMIT.boostFrom, LIMIT.boostFull, LIMIT.boostLeast = 15, 30, .2
function LIMIT.boostShare()
  local mode = M.boost
  if rawget(_G, 'E2R_BOOST') ~= nil then mode = rawget(_G, 'E2R_BOOST') and 'on' or 'off' end
  if test and test.boost == false then mode = 'off' elseif test and type(test.boostBy) == 'table' then mode = 'on' end
  if mode == 'off' or mode == false then return 0 end
  if mode == 'on' or mode == true then return 1 end
  local _, v = focus()
  local speed = v and v:length() or 0
  return math.max(0, math.min(1, (speed - LIMIT.boostFrom) / (LIMIT.boostFull - LIMIT.boostFrom)))
end
-- (several steps may be announced in one frame, a rebuild and a shape: each runs in a later
-- frame of its own, and the slice grows by the longest; LIMIT.disarm once a step has run)
function LIMIT.arm(what, ms)
  if not (S.poolStarted and M.workers and M.workers.tick) or S.state ~= 'driving' or (S.boostShare or 0) < LIMIT.boostLeast then return true end
  local armed = S.armed
  if not armed then armed = {}; S.armed = armed end
  local at = armed[what]
  if at and at ~= S.frameNo then return true end
  if not at then
    armed[what] = S.frameNo or 0
    S.boostNext = math.max(S.boostNext or 0, ms * S.boostShare)
  end
  return false
end
function LIMIT.disarm(what)
  if S.armed then S.armed[what] = nil end
end
-- A step announced in the frame before: the workers' longer slice is running now, so the step
-- runs in this frame whatever the gate says (drive-c1: the gate found the frame of the longer
-- slice not calm and put the shape off, the slice ran with nothing to hide under, and the wait
-- for the vehicles went from 5.9 to 8.5 ms a frame).
function LIMIT.armedDue()
  local last = (S.frameNo or 0) - 1
  for _, at in pairs(S.armed or {}) do
    if at == last then return true end
  end
  return false
end
-- The gate's last quiet frame: the shape at the head of the queue is announced now, so that it
-- still goes in on the frame the gate opens (announced on that frame it went in a frame later,
-- and a drive's scenes came in at half their pace).
function LIMIT.prearm(gate)
  if gate.frame - gate.last ~= M.pace.QUIET or (S.shapeWait or 0) > 0 or S.co then return end
  local job = S.queue[1]
  if job and job.item and job.item.kind == 'shape' and job.tile and not job.tile.dropped and LIMIT.heavyJob(job) then
    LIMIT.arm(job, LIMIT.bundleBoost(job))
  end
end
function LIMIT.poolTick()
  S.frameNo = (S.frameNo or 0) + 1
  if not (NATIVE and M.workers and M.workers.tick and S.poolStarted) then return end
  -- (the share for the frames to come, once a frame)
  S.boostShare = S.state == 'driving' and LIMIT.boostShare() or 0
  local boost = S.boostNext
  S.boostNext = nil
  -- (an announcement nobody came back for within a few frames, a job dropped meanwhile, is
  -- forgotten: the step is announced again, since the slice it was announced with is long over)
  for what, at in pairs(S.armed or {}) do
    if S.frameNo - at > 3 then S.armed[what] = nil end
  end
  M.workers.tick(S.state ~= 'driving', native.poolNeed and native.poolNeed(), boost)
  if (M.workers.sliced or 0) > 0 then LIMIT.did('slice', M.workers.sliced) end
  if (M.workers.boosted or 0) > 0 then LIMIT.did('boost', M.workers.boosted) end
end
-- What a frame did that the engine pays for (the ledger below reads it at the next frame's start).
-- this frame's Lua parts of a millisecond and more, longest first ('queue=11 native=4'), for the ledger
-- The shape files the scene holds now (automation report, at the drive's start and end): a new file's
-- frame pays ~6 ms + ~0.007 ms for each distinct file loaded (out/perf probe-shscale2: 710 files 11.3 ms
-- of RenderShadows, 1461 16.0, 2346 22.8, back down when they go). {statics, files, by layer {objects, files}}
function LIMIT.liveShapes()
  local ok, out = pcall(function()
    local names = scenetree.findClassObjects('TSStatic') or {}
    local seen, files, by = {}, 0, {}
    for _, name in ipairs(names) do
      local o = scenetree.findObject(name)
      local f = o and o:getField('shapeName', 0) or ''
      local layer = 'other'
      for _, l in ipairs({'road', 'scene', 'far', 'horizon', 'grass'}) do
        if f:find('_' .. l .. '_', 1, true) and f:sub(-5) == '.cdae' then layer = l end
      end
      if f:find('cards', 1, true) then layer = layer .. '_cards' end
      local row = by[layer] or {0, 0}
      by[layer] = row
      row[1] = row[1] + 1
      if not seen[f] then seen[f] = true; files = files + 1; row[2] = row[2] + 1 end
    end
    return {statics = #names, files = files, by = by}
  end)
  return ok and out or nil
end
function LIMIT.partsText()
  local list = {}
  for part, ms in pairs(S.frameParts or {}) do
    if ms >= 1 then list[#list + 1] = {part, ms} end
  end
  table.sort(list, function(x, y) return x[2] > y[2] end)
  for k, row in ipairs(list) do list[k] = row[1] .. '=' .. math.floor(row[2] + .5) end
  return table.concat(list, ' ')
end
function LIMIT.did(what, n)
  local d = S.frameDid
  if not d then d = {}; S.frameDid = d end
  d[what] = (d[what] or 0) + (n or 1)
end
-- updateTiles in parts for the ledger's long frames: 'T<part>=ms' of 3 ms and up (out/perf
-- p49-user-s: three frames in a row of 160-230 ms of lua:tiles at 92.8 s, nothing to tell them by)
function LIMIT.lap(part)
  local t = S.tilesLap
  if not t then return end
  local ms = t:stopAndReset()
  if ms >= 3 then LIMIT.did('T' .. part, math.floor(ms)) end
end
-- The ledger of a drive's frames, for the report (result.ledger; automation only: it reads the
-- engine's split of every frame). Even frames need each frame's cost known before it is spent,
-- and until now only the frames over 100 ms said what they were made of (slow100).
--   engine: the engine's own parts summed over the drive (ms), with `frames` their count
--   bands: frames by length ('17-33', '33-50', '50-100', '100+') and by what they did: a
--     collision rebuild, a new shape file, new meshes, a Forest commit, else the engine's largest
--     part or our Lua's ({cause = {frames, ms}})
--   calm: frames that did nothing and had no worker building ({frames, ms}); worked: the same
--     with workers building ({frames, ms, the workers' slices summed}): the pool's price a frame
--   shapes: frames that put in one shape file and nothing else, up to 400: {materials,
--     triangles, frame ms, PhysicsAndVLUA, RenderShadows, Render, Lua, LuaGC} (a file's cost by
--     its materials, without a probe)
LIMIT.ledgerBands = {{17, '0-17'}, {33.4, '17-33'}, {50, '33-50'}, {100, '50-100'}, {math.huge, '100+'}}
function LIMIT.ledger(frameMs)
  local L = result.ledger
  if not L then
    L = {frames = 0, ms = 0, engine = {}, bands = {}, calm = {0, 0}, worked = {0, 0, 0}, shapes = {}, procs = {},
      -- the frames that changed nothing, by their wait for the vehicles' Lua (PhysicsAndVLUA):
      -- under 1 ms, to 3, to 6, to 10, to 20, over
      waits = {0, 0, 0, 0, 0, 0}}
    result.ledger = L
  end
  local did = S.frameDid or {}
  -- signal states sent to every vehicle's Lua since the last frame (signals.lua send), its KB
  if M.signals and (M.signals.sends or 0) ~= (S.ledgerSends or 0) then
    S.ledgerSends = M.signals.sends
    did.signalsKb = math.floor((M.signals.sentBytes or 0) / 1024)
  end
  -- a car of the game (parked, traffic; not a worker) moved over 30 m since the last frame: put
  -- somewhere new, its physics reset (the game's parking moves its pool ahead of the player)
  local seen = S.ledgerCars or {}
  S.ledgerCars = seen
  pcall(function()
    local player = be:getPlayerVehicleID(0)
    for k = 0, be:getObjectCount() - 1 do
      local obj = be:getObject(k)
      local id = obj:getID()
      if id ~= player and not (M.workers and M.workers.is(id)) then
        local x, y = be:getObjectPositionXYZ(id)
        local last = seen[id]
        if last and ((x - last[1]) ^ 2 + (y - last[2]) ^ 2) > 900 then did.teleport = (did.teleport or 0) + 1 end
        -- (a car the ledger has not met before, after its first frame: spawned while driving)
        if not last and S.ledgerMet then did.spawn = (did.spawn or 0) + 1 end
        seen[id] = last or {}
        seen[id][1], seen[id][2] = x, y
      end
    end
    S.ledgerMet = true
  end)
  local m = S.ledgerMetrics or {}
  S.ledgerMetrics = m
  local have = Engine and Engine.Debug and Engine.Debug.getLastPerformanceMetrics
    and pcall(Engine.Debug.getLastPerformanceMetrics, m)
  L.frames, L.ms = L.frames + 1, L.ms + frameMs
  -- (our Lua by part over the drive: where the ~6 ms a frame of GE Lua goes)
  local pm = L.partsMs or {}
  L.partsMs = pm
  for part, ms in pairs(S.frameParts or {}) do pm[part] = (pm[part] or 0) + ms end
  if have then
    for name, ms in pairs(m) do
      if type(ms) == 'number' and ms < 1e5 then L.engine[name] = (L.engine[name] or 0) + ms end
    end
  end
  local cause = did.collision and 'collision' or (did.shape and 'shape') or (did.proc and 'mesh') or (did.forest and 'forest') or nil
  if not cause then
    local top, topMs, sum = 'other', 0, 0
    for part, ms in pairs(S.frameParts or {}) do
      sum = sum + ms
      if ms > topMs then top, topMs = 'lua:' .. part, ms end
    end
    if have and sum < frameMs * .4 then
      top, topMs = 'engine', 0
      for name, ms in pairs(m) do
        if type(ms) == 'number' and ms < 1e5 and name ~= 'Lua' and ms > topMs then top, topMs = 'engine:' .. name, ms end
      end
    end
    cause = top
    -- (a frame of 17-50 ms that changed nothing and was mostly shadows: what the frame before did,
    -- p48-user-s had 528 of them; L.rsAfter {keys of the frame before = count})
    if top == 'engine:RenderShadows' and frameMs >= 16.7 and frameMs < 50 then
      local keys = {}
      for k in pairs(S.ledgerPrev or {}) do if k ~= 'slice' then keys[#keys + 1] = k end end
      table.sort(keys)
      local key = #keys > 0 and table.concat(keys, ',') or '-'
      L.rsAfter = L.rsAfter or {}
      if L.rsAfter[key] or #keys < 6 then L.rsAfter[key] = (L.rsAfter[key] or 0) + 1 end
    end
    local slices = did.slice or 0
    local row = slices > 0 and L.worked or L.calm
    row[1], row[2] = row[1] + 1, row[2] + frameMs
    if slices > 0 then row[3] = row[3] + slices end
    if have then
      local w = m.PhysicsAndVLUA or 0
      local bin = w < 1 and 1 or (w < 3 and 2 or (w < 6 and 3 or (w < 10 and 4 or (w < 20 and 5 or 6))))
      L.waits[bin] = L.waits[bin] + 1
    end
  end
  for _, band in ipairs(LIMIT.ledgerBands) do
    if frameMs < band[1] then
      if band[2] ~= '0-17' then
        local tally = L.bands[band[2]] or {}
        L.bands[band[2]] = tally
        local row = tally[cause] or {0, 0}
        tally[cause] = row
        row[1], row[2] = row[1] + 1, math.floor(row[2] + frameMs)
      end
      break
    end
  end
  -- (the files of a bundle together: [10] how many)
  if (did.shape or 0) >= 1 and not did.collision and not did.proc and not did.forest and #L.shapes < 5000 then
    L.shapes[#L.shapes + 1] = {did.shapeMats or 0, did.shapeTris or 0, math.floor(frameMs * 10) / 10,
      math.floor((m.PhysicsAndVLUA or 0) * 10) / 10, math.floor((m.RenderShadows or 0) * 10) / 10,
      math.floor((m.Render or 0) * 10) / 10, math.floor((m.Lua or 0) * 10) / 10, math.floor((m.LuaGC or 0) * 10) / 10,
      did.shapeSolid and 1 or 0, did.shape, did.slot, LIMIT.partsText(), math.floor((did.callMs or 0) * 10) / 10,
      math.floor(S.now or 0), result.shapes or 0}
  end
  -- frames that put in meshes and nothing else, up to 400: {meshes, (mesh, material) pairs,
  -- triangles, frame ms, PhysicsAndVLUA, RenderShadows, Render, Lua, LuaGC} (tileshapes.lua M.CUT)
  if (did.proc or 0) >= 1 and not did.collision and not did.shape and not did.forest and #L.procs < 400 then
    L.procs[#L.procs + 1] = {did.proc, did.procPairs or 0, did.procTris or 0, math.floor(frameMs * 10) / 10,
      math.floor((m.PhysicsAndVLUA or 0) * 10) / 10, math.floor((m.RenderShadows or 0) * 10) / 10,
      math.floor((m.Render or 0) * 10) / 10, math.floor((m.Lua or 0) * 10) / 10, math.floor((m.LuaGC or 0) * 10) / 10}
  end
  -- every frame's length (0.1 ms), and the frames over 40 ms with the engine's parts and what the
  -- frame did: the stutter's pattern, not only its sum (research/perf/frames.py)
  local series = L.series
  if not series then series = {}; L.series = series end
  if #series < 30000 then series[#series + 1] = math.floor(frameMs * 10 + .5) / 10 end
  if frameMs >= 40 then
    local long = L.long
    if not long then long = {}; L.long = long end
    if #long < 800 then
      local what = {}
      for k, n in pairs(did) do what[#what + 1] = k .. '=' .. (type(n) == 'number' and math.floor(n) or tostring(n)) end
      table.sort(what)
      local function r(x) return math.floor((x or 0) * 10 + .5) / 10 end
      if S.lastForest and (S.now or 0) - S.lastForest[1] < .6 then what[#what + 1] = 'F:' .. S.lastForest[2] end
      -- and our Lua's longest part of the frame (a 'shape' frame with 94-103 ms of Lua, p9-w)
      local topPart, topMs = nil, 0
      for part, ms in pairs(S.frameParts or {}) do if ms > topMs then topPart, topMs = part, ms end end
      if topPart and topMs >= 5 then what[#what + 1] = 'L:' .. topPart .. '=' .. math.floor(topMs) end
      -- and the physics' own parts inside PhysicsAndVLUA (what is left of it is the vehicles' Lua:
      -- the 100-200 ms waits of p24-p25 came with no car moved and often no worker's tell)
      local phys = (m.PhysicsNodes or 0) + (m.PhysicsBeams or 0) + (m.PhysicsOther or 0) + (m.PhysicsState or 0)
      if phys >= 3 then what[#what + 1] = 'Ph:' .. math.floor(phys) end
      -- and what the frame before did (a command queued to the vehicles runs in their next update)
      local before = {}
      for k in pairs(S.ledgerPrev or {}) do before[#before + 1] = k end
      if #before > 0 then table.sort(before); what[#what + 1] = 'P:' .. table.concat(before, ',') end
      long[#long + 1] = {r(S.now), r(frameMs), cause, r(m.PhysicsAndVLUA), r(m.Render), r(m.RenderShadows), r(m.Lua),
        r(m.LuaGC), r(m.Ticking), table.concat(what, ' ')}
    end
  end
  local prev = S.ledgerPrev
  if not prev then prev = {}; S.ledgerPrev = prev end
  for k in pairs(prev) do prev[k] = nil end
  for k, n in pairs(did) do prev[k] = n end
end
function LIMIT.poolStop()
  if M.workers then pcall(M.workers.stop) end
  if NATIVE and native.pool then pcall(native.pool, false) end
  S.poolStarted = nil
end

function M.onExtensionUnloaded()
  if M.missions then pcall(M.missions.stop) end
  pcall(M.forestWarmSave); pcall(M.matWarmSave)
  if M.minimap then M.minimap.restore() end
  if M.navpanel then pcall(M.navpanel.restore) end
  if type(M.worldmap) == 'table' and M.worldmap.closed then M.worldmap.closed() end   -- the world is rendered again
  LIMIT.poolStop()
  M.gc.step(false)
  restorePackState()
  pcall(LIMIT.lodRestore)
  if S.park then pcall(parking.clear, S.park) end
  if S.navSerial and map.getMap().buildSerial == S.navSerial then
    map.reset({})
    if ui_apps_minimap_roads and ui_apps_minimap_roads.reset then ui_apps_minimap_roads.reset() end
  end
end

function M.onClientEndMission()
  if M.missions then pcall(M.missions.stop) end
  if M.minimap then M.minimap.restore(); M.minimap.clear() end
  if M.navpanel then pcall(M.navpanel.restore); S.navpanelOn = nil end
  if M.services and S.svc then pcall(M.services.stop, S.svc) end
  if type(M.worldmap) == 'table' and M.worldmap.closed then M.worldmap.closed() end
  S.bigMap = false
  LIMIT.poolStop()
  restorePackState()
  resetForests()
  -- the real-colour sheets' materials went with the level (s2.lua), and the grass's block (turf.lua)
  pcall(function() require('ge/extensions/e2r/s2').reset() end)
  if detail.turf then detail.turf.reset() end
  -- the land's colours are chosen again at the next landing (its materials are new ones)
  if M.palette and M.palette.reset then M.palette.reset() end
  S.paletteNames = nil
  LIMIT.lodRestore()
  if NATIVE then native.refresh() end
  if S.ocean then pcall(function() S.ocean:delete() end); S.ocean = nil end
  if M.waterfx.reset then M.waterfx.reset() end
  S.stream, S.co, S.job, S.landing, S.state = nil, nil, nil, nil, 'off'
  S.tiles, S.far, S.horizon, S.queue, S.nav, S.navPending, S.navLights = {}, {}, {}, {}, {}, {}, {}
  S.staging = nil   -- (tiles standing for the ones built again: their objects went with the level)
  S.walks, S.walkAt, S.spotsAt = {}, nil, nil
  S.signalDirty, S.signalAt = nil, nil
  M.walkersLost()   -- the walkers' shapes and bodies went with the level; the count asked stays
  S.flowPool, S.trafficModels = nil, nil   -- so did the parked pool of the flow's real cars
  S.knock = nil     -- the debris and its pool went with the level; knockOff (the setting) stays
  S.knownMats, S.coverage, S.centredOnPackage = {}, nil, nil
  dropLights()
end

local function runTest()
  -- automation: pick, land, drive (straight, or the route with the autopilot), screenshots
  local t = S.now - (S.phaseAt or 0)
  -- showcase waits (gallery views, flight start): what still loads round the focus. Near and
  -- far tiles not built, horizon blocks not built, items not spawned; returns busy and a
  -- signature that changes while anything still arrives (the horizon may trail).
  S.settleProbe = S.settleProbe or function()
    local loaded, loading = countTiles()
    local st = S.status and S.status.stream or {}
    local near, far, horizon = 0, 0, 0
    for key, priority in pairs(st.wanted or {}) do
      if key:sub(1, 1) == 'h' then
        if not (st.horizon and st.horizon[key]) then horizon = horizon + 1 end
      elseif priority < 1e6 then
        if not (st.ready and st.ready[key]) then near = near + 1 end
      elseif not ((st.far and st.far[key]) or (st.ready and st.ready[key])) then
        far = far + 1
      end
    end
    -- busy by the generator's own queue: it leaves out failed tiles and those evicted this epoch
    -- (the far ring at OASIS outgrows the tile cache), which never become ready
    local queued, building = st.queued or 0, st.building or 0
    local busy = queued > 0 or building > 0 or loading > 0 or #S.queue > 0 or (S.reloadQueue and #S.reloadQueue > 0) or false
    return busy, string.format('%d/%d/%d/%d/%d/q%d', loaded, near, far, horizon, #S.queue, queued)
  end
  -- test.mode: the generator's mode for the run (test_world.py --mode)
  if test.mode and not S.testMode and S.state == 'pick' then
    S.testMode = true
    result.mode = M.setMode(test.mode)
  end
  -- test.groundBlock: the land on the engine's terrain block (turf.lua M.GROUND; test_world.py --ground-block)
  if test.groundBlock and not S.testGround and S.state == 'pick' then
    S.testGround = true
    if detail.turf and detail.turf.setGround then
      -- (test.groundPhysics: the block is the wheels' ground; test.terrainDetail: the fine relief)
      detail.turf.setGround(true, {physics = test.groundPhysics, detail = test.terrainDetail})
      result.groundBlock = true
      result.groundPhysics, result.terrainDetail = test.groundPhysics or nil, test.terrainDetail or nil
    end
  end
  -- test.turfWarm (and with the land on the block): the block made now, its textures built before
  -- the landing and not in the drive's first seconds (turf.lua M.warm; test_world.py --turf-warm)
  -- (not on by itself with the land on the block: in three of four runs with it a landing tile's
  -- job never came back from its worker, out/terrain d2-*, d3-base; cause not found)
  if test.turfWarm and not S.testTurfWarm and S.state == 'pick' then
    S.testTurfWarm = true
    if detail.turf and detail.turf.warm then
      local ok, made = pcall(detail.turf.warm)
      result.turfWarm = ok and made or tostring(made)
    end
  end
  if (test.quality or test.propSpacing or test.nearM or test.farM) and not S.testQuality and S.state == 'pick' then
    S.testQuality = true
    S.tune = quality.preset(test.quality or 50)
    if test.propSpacing then S.tune.propSpacing = test.propSpacing end
    -- (a player's own reach over the preset: the user's 4000 / 8000 m keep ~5x the live files)
    if test.nearM then S.tune.nearM = test.nearM end
    if test.farM then S.tune.farM = test.farM end
    S.tune.farM = math.max(S.tune.nearM or 0, S.tune.farM or 0)
    applyTune()
    result.quality = test.quality or 50
    result.reach = {S.tune.nearM, S.tune.farM}
  end
  if S.parkAfter then
    local veh = getPlayerVehicle(0)
    if veh and veh:getVelocity():length() < 2 then
      veh:queueLuaCommand("input.event('brake', 0, 2) input.event('parkingbrake', 1, 2)")
      S.parkAfter = nil
    end
  end
  if test.qualityCycle and S.testDone and not S.qualityCycleDone then
    local veh = getPlayerVehicle(0)
    local p = veh:getPosition()
    veh:queueLuaCommand("input.event('throttle',0,2) input.event('brake',0,2) input.event('parkingbrake',1,2)")
    local records = result.qualityCycle or {}
    result.qualityCycle = records
    local last = records[#records]
    if last then last.minZ = math.min(last.minZ, p.z) end
    if not S.qualityCycleAt or S.now - S.qualityCycleAt > 10 then
      if last and (not last.roadPreserved or last.z - last.minZ > 5) then
        result.failures[#result.failures+1] = 'quality_road_lost'
      end
      local q = test.qualityCycle[#records+1]
      if q then
        local i,j = tileOf(p.x,p.y)
        local tile = S.tiles[i .. '_' .. j]
        local road = tile and tile.group
        S.tune = quality.preset(q); applyTune()
        records[#records+1] = {quality=q,z=p.z,minZ=p.z,
          roadPreserved=tile and tile.group == road and tile.roadComplete and not tile.dropped or false}
        S.qualityCycleAt = S.now
      else S.qualityCycleDone = true end
      saveResult()
    end
    return
  end
  if NATIVE and S.now - (S.nativeReportAt or -10) > 2 then
    S.nativeReportAt = S.now
    local status = native.status()
    local job, stream = status.job or {}, status.stream or {}
    result.native = {countryCount = status.countryCount, provider = status.provider,
      job = {state = job.state, progress = job.progress, message = job.message, stage = job.stage},
      built = stream.built, ready = stream.readyCount, error = S.lastError,
      cachedTiles = stream.cachedTiles, cachedCells = stream.cachedCells, rebuilds = stream.rebuilds,
      farEvicted = stream.farEvicted, farUnloaded = stream.farUnloaded, mode = stream.mode, farReach = stream.farReach,
      pool = native.pool and native.pool() or nil,
      slowResumes = stream.slowResumes, spentMs = stream.spentMs, stageMs = stream.stageMs,
      ioStats = stream.ioStats, lost = stream.lost}
    if M.live and M.live.status then
      local liveState = M.live.status()
      if liveState then result.live = {message_en = liveState.message_en, message_uk = liveState.message_uk} end
    end
    local P = S.prof
    if P and P.frames > 0 then
      local mean = {}
      for part, sum in pairs(P.sum) do mean[part] = sum / P.frames end
      local kbMean = {}
      for part, sum in pairs(P.kb) do kbMean[part] = sum / P.frames end
      result.luaProfile = {frames = P.frames, meanMs = mean, maxMs = P.max, heapKb = collectgarbage('count'), kbPerFrame = kbMean,
        garbageKbPerFrame = P.kbUp / P.frames, collections = P.collections,
        -- gc.lua: cycles the pace ended, the engine's full collections seen, the touch-down's nudge
        gc = M.gc.report()}
    end
    -- (not while driving: the whole result with its ledger, pretty, every 2 s was a frame of 24-45 ms
    -- growing with the drive, 74 of p40-long-a's frames over 33 ms; the drive saves every 10 s without it)
    if not (S.testDriving and not S.testDone) then saveResult() end
  end
  -- picker check: optionally centre the map on a point and hold it there (a desktop capture
  -- sees the imgui map; the game's own screenshots do not contain it)
  if test.pickerOnly and S.state == 'pick' and test.pickerZoom and not S.testPicked and t > 2 then
    goTo(test.lat, test.lon, test.pickerZoom)
    S.testPicked = S.now
  end
  if test.pickerOnly and S.state == 'pick' and t > (test.pickerHold or 4) then
    shot('1-picker')
    local actual = NATIVE and native.status().countryCount or 0
    result.status = actual == (test.expectedCountries or 0) and not S.lastError and 'passed' or 'failed'
    saveResult()
    shutdown(result.status == 'passed' and 0 or 1)
    return
  end
  if test.pickerOnly then return end
  -- the landing bar may leave the picker on its own once the live window exists
  if S.liveTest and not S.testLanded and S.state ~= 'pick' then
    S.testLanded = true
  end
  -- manual play: the automation only picks the point and lands; the player drives from there
  if test.manual and S.testLanded and S.state ~= 'pick' then
    -- the flow and the pedestrians asked for (--flow, --walkers), once driving: the automatic drive
    -- below switches them on, manual play never gets there
    if S.state == 'driving' and not S.manualTraffic then
      S.manualTraffic = true
      if test.batches == false then M.useBatches = false end
      if test.flowReal then S.flowReal = test.flowReal end
      if test.flow then M.flowSet(test.flow) end
      if test.walkBodies then S.walkBodies = test.walkBodies end
      if test.walkers then M.walkersSet(test.walkers) end
    end
    -- keep the report current for the drive (it was frozen at the landing, play-bilychi-01)
    if S.state == 'driving' and S.now - (S.manualSaveAt or 0) > 5 then
      S.manualSaveAt = S.now
      result.status = 'manual'
      result.driveFrames = S.driveAcc and accStats(S.driveAcc) or nil
      local veh = getPlayerVehicle(0)
      if veh then
        local p = veh:getPosition()
        S.trace = S.trace or {}
        table.insert(S.trace, {math.floor(S.now), math.floor(p.x), math.floor(p.y), math.floor(p.z * 10) / 10,
                               math.floor(veh:getVelocity():length() * 10) / 10, countTiles()})
        if #S.trace > 4000 then table.remove(S.trace, 1) end
        result.trace = S.trace
      end
      saveResult()
    end
    return
  end
  -- teleports (test.hops: {lat, lon, stage}): land again from 'driving', or mid-descent from
  -- 'spawning'/'warmup', as a player does from the picker; each hop's descent time is reported
  if test.hops and S.testLanded then
    local done = S.hop or 0
    local last = result.hops and result.hops[done]
    if last and not last.landedAfter and S.state == 'driving' then
      last.landedAfter = S.now - last.at
      saveResult()
    end
    if done < #test.hops then
      local h = test.hops[done + 1]
      local stage = h[3] or 'driving'
      if S.state == stage and S.now - S.phaseAt > (stage == 'driving' and 3 or 1) then
        S.hop = done + 1
        result.hops = result.hops or {}
        table.insert(result.hops, {n = S.hop, lat = h[1], lon = h[2], from = S.state, at = S.now})
        S.pickerOpen = true
        goTo(h[1], h[2], 15)
        land('a test hop')
        saveResult()
      end
      return
    end
    if last and not last.landedAfter then return end
  end
  if S.state == 'pick' and not S.testPicked and (mapTexN > 0 or test.skipMap) and t > 3 then
    shot('1-picker')
    goTo(test.lat, test.lon, 15)
    S.testPicked, S.phaseAt = S.now, S.now
  elseif S.state == 'pick' and S.testPicked and not S.testLanded and (test.skipMap or mapTexN > 0) and t > 2 then
    if NATIVE and M.live and not native.at(test.lat, test.lon) then
      if not S.liveArmed then
        shot('2-marker')
        M.live.request(test.lat, test.lon)
        S.liveArmed = true
        S.liveTest = true
      end
    else
      shot('2-marker')
      S.liveArmed = false
      S.testLanded = true
      land('the test')
    end
  elseif S.state == 'driving' and not S.testDriving and S.now - S.phaseAt > 4 then
    local veh = getPlayerVehicle(0)
    local p = veh:getPosition()
    result.vehicleSettled = {p.x, p.y, p.z}
    local dir = veh:getDirectionVector()
    local yaw = S.landing.spawn.yaw
    -- the car's heading against the spawn's road direction (forward: sin, cos of yaw)
    result.spawnHeading = {dir.x, dir.y, math.sin(yaw), math.cos(yaw)}
    local hl = math.sqrt(dir.x ^ 2 + dir.y ^ 2) + 1e-9
    result.spawnHeadingErrorDeg = math.deg(math.acos(math.max(-1, math.min(1, (dir.x * math.sin(yaw) + dir.y * math.cos(yaw)) / hl))))
    -- a first-run dialog over the game pauses the simulation (fast-game-02 stood still under one)
    local okR, cur = pcall(function() return extensions.ui_router.getCurrent() end)
    result.uiRoute = okR and cur and cur.request and cur.request.name or nil
    local okP, paused = pcall(function() return simTimeAuthority.getPause() end)
    result.simPaused = okP and paused or nil
    shot('4-landed')
    -- the game's own weather and time controls need the level's TimeOfDay/Precipitation/CloudLayer
    local okE, env = pcall(function() return core_environment.getState() end)
    if okE and env then
      result.env = {time = env.time, cloudCover = env.cloudCover, numOfDrops = env.numOfDrops, fogDensity = env.fogDensity}
    end
    if test.rain then
      pcall(function() core_environment.setState({numOfDrops = test.rain, cloudCover = 0.9}) end)
      local okR2, env2 = pcall(function() return core_environment.getState() end)
      if okR2 and env2 then result.envRain = {numOfDrops = env2.numOfDrops, cloudCover = env2.cloudCover} end
    end
    -- showcase shots: the hour of the light (the game's 0..1, 0 noon), after the pack's own
    if test.tod then pcall(function() core_environment.setTimeOfDay({time = test.tod}) end) end
    if test.fog then
      pcall(function()
        local info = scenetree.findObject('theLevelInfo')
        info:setField('fogDensity', 0, tostring(test.fog))
        info:postApply()
      end)
    end
    if test.traffic then setTraffic(test.traffic, test.trafficKind) end
    -- --no-batches: the flow and the walkers as TSStatics (A/B against DynamicShapeBatch)
    if test.batches == false then M.useBatches = false end
    if test.flowReal then S.flowReal = test.flowReal end
    if test.flow then
      M.flowSet(test.flow)
      -- the pool spawn is a one-time wait at switch-on (result.flow.handoffSpawns), not a drive frame
      if S.driveAcc then S.driveAcc = newAcc(); S.driveAcc.skip = 2 end
    end
    if test.walkBodies then S.walkBodies = test.walkBodies end
    if test.walkers then
      M.walkersSet(test.walkers)
      if S.driveAcc then S.driveAcc = newAcc(); S.driveAcc.skip = 2 end
    end
    if test.recordDrive then
      -- the drive itself is the clip: no game HUD, the driver records until 'stop'
      pcall(function() extensions.ui_visibility.setCef(false) end)
      jsonWriteFile('e2r-rec.json', {rec = 'start', clip = 'drive'}, false)
    end
    S.testDriving, S.frames = S.now, {}
    result.liveShapesStart = LIMIT.liveShapes()
    if test.route then
      local ok, route = pcall(jsonReadFile, test.route)
      -- a native route is lat/lon (geo); the region's own projection puts it in the game's frame
      if ok and route and NATIVE and route.geo then
        route.points = {}
        for _, g in ipairs(route.geo) do
          local x, y = native.localPoint(g[1], g[2])
          if x then route.points[#route.points + 1] = {x, y, 0} end
        end
        local length = 0
        for k = 2, #route.points do
          local a, b = route.points[k - 1], route.points[k]
          length = length + math.sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
        end
        route.length = length
      end
      if ok and route then
        if test.replay then
          S.replay = {points = route.points, idx = 1, along = 0, distance = 0, speed = test.speed or 83.333}
          result.replay = true
          result.deadlineMisses = {}
          commands.setFreeCamera()
        else
          autopilotStart(route, test.speed)
        end
        result.route = {points = #route.points, length = route.length}
      end
    else
      veh:queueLuaCommand("input.event('throttle', 0.4, 2)")
    end
    S.trace, S.nextShotKm, S.lowestZ = {}, 2, math.huge
  elseif S.testDriving and not S.testDone then
    local veh = getPlayerVehicle(0)
    local p = veh:getPosition()
    -- test.heapCensus = s into the drive: what the GE heap holds then, by path (heapcensus.lua; one
    -- frame of seconds, so a run of its own)
    if test.heapCensus and not result.heapCensus and S.now - S.testDriving >= test.heapCensus then
      local ok, hc = pcall(require, 'ge/extensions/e2r/heapcensus')
      if ok then
        -- (breadth first: the big parts of S as roots of their own, so what they share is theirs)
        local roots = {}
        for _, k in ipairs({'tiles', 'queue', 'far', 'horizon', 'nav', 'flow', 'walk', 'parking', 'knock'}) do
          if type(S[k]) == 'table' then roots[#roots + 1] = {S[k], 'S.' .. k} end
        end
        for _, r in ipairs({{S, 'S'}, {M, 'M'}, {LIMIT, 'LIMIT'}}) do roots[#roots + 1] = r end
        for name, mod in pairs(package.loaded) do
          if type(name) == 'string' and name:find('e2r', 1, true) and type(mod) == 'table' and mod ~= M then
            roots[#roots + 1] = {mod, 'mod:' .. name:gsub('^.*/', '')}
          end
        end
        -- (then the game's own: what is left of the heap, by its globals)
        roots[#roots + 1] = {_G, 'G'}
        local t = hptimer()
        local ok2, out = pcall(hc.run, roots)
        result.heapCensus = ok2 and out or {error = tostring(out)}
        result.heapCensus.at, result.heapCensus.ms = math.floor(S.now - S.testDriving), t:stop()
      end
    end
    -- test.udataCensus = s into the drive: the userdata that die in the next udataWindow s, by kind
    if test.udataCensus and not result.udataCensus then
      local hc = require('ge/extensions/e2r/heapcensus')
      local into = S.now - S.testDriving
      if not hc.udata and into >= test.udataCensus and not S.udataCensusOn then
        S.udataCensusOn = true
        local ok, n = pcall(hc.udataStart)
        if not ok then result.udataCensus = {error = tostring(n)} end
      elseif hc.udata and into >= test.udataCensus + (test.udataWindow or 60) then
        local ok, out = pcall(hc.udataStop)
        result.udataCensus = ok and out or {error = tostring(out)}
        if ok and out then out.at = math.floor(into) end
      end
    end
    -- straight drive: horizontal distance actually covered by the car
    if not S.replay then
      if S.lastP then S.travelled = (S.travelled or 0) + math.sqrt((p.x - S.lastP.x) ^ 2 + (p.y - S.lastP.y) ^ 2) end
      S.lastP = vec3(p.x, p.y, p.z)
    end
    if AP and AP.waiting then result.waitSeconds = (result.waitSeconds or 0) + (S.dt or 0) end
    if S.now - (S.traceAt or 0) > 1 then
      S.traceAt = S.now
      local loaded, loading = countTiles()
      -- the replay's trace is the synthetic pose, not the parked car
      local tp, speed = p, veh:getVelocity():length()
      if S.replayPose then tp, speed = S.replayPose.p, S.replayPose.v:length() end
      table.insert(S.trace, {math.floor(S.now), math.floor(tp.x), math.floor(tp.y), math.floor(tp.z * 10) / 10,
                             math.floor(speed * 10) / 10, loaded, loading, AP and math.floor(AP.travelled) or math.floor(S.travelled or 0),
                             AP and AP.offRoute and math.floor(AP.offRoute) or -1, AP and AP.waiting and AP.aheadKey or '',
                             AP and AP.idx or 0, math.floor(collectgarbage('count') / 1024), #S.queue})
      if #S.trace > 4000 then table.remove(S.trace, 1) end
      result.trace = S.trace
      if test.traffic and gameplay_traffic then
        -- how many AI cars there are, how many move, the nearest one
        local n, moving, nearest, cars = 0, 0, math.huge, {}
        for _, id in ipairs(gameplay_traffic.getTrafficList() or {}) do
          local o = be:getObjectByID(id)
          if o then
            n = n + 1
            local v, at = o:getVelocity(), o:getPosition()
            if v:length() > 2 then moving = moving + 1 end
            nearest = math.min(nearest, (at - p):length())
            cars[n] = {x = at.x, y = at.y, vx = v.x, vy = v.y}
          end
        end
        if M.signals then
          result.signalWatch = result.signalWatch or {}
          M.signals.watch(cars, result.signalWatch)
        end
        result.trafficTrace = result.trafficTrace or {}
        table.insert(result.trafficTrace, {math.floor(S.now), n, moving, nearest < math.huge and math.floor(nearest) or -1})
        result.trafficMovingMax = math.max(result.trafficMovingMax or 0, moving)
      end
      result.driveFrames = accStats(S.driveAcc)
      if not S.replay and p.z < (S.lowestZ or math.huge) then S.lowestZ = p.z; result.lowestZ = p.z end
      -- a fall is a drop faster than any road: Kyiv's descent to Podil loses 50 m over a
      -- minute and used to fail the old "lowest point 30 m under the landing" check
      if not S.replay and S.traceZ and S.traceZ - p.z > 10 then
        result.fellAt = result.fellAt or {math.floor(S.now), math.floor(S.traceZ), math.floor(p.z)}
      end
      S.traceZ = p.z
      -- (the whole result, pretty, every 10 s: written every second it held a frame 20-40 ms each time,
      -- most of the drives' lua:test frames over 33 ms, out/perf p29-p33; test_world.py reads only
      -- its status while it runs)
      -- (and without the ledger, not pretty: a 10-minute drive's ledger made each save a 25-100 ms frame,
      -- out/perf p37-long; the last save has it all)
      if S.now - (S.savedAt or 0) >= 10 then
        S.savedAt = S.now
        local ledger = result.ledger
        result.ledger = nil
        jsonWriteFile('e2r-world-result.json', result, false)
        result.ledger = ledger
      end
    end
    if AP and not test.recordDrive and AP.travelled / 1000 >= S.nextShotKm then   -- a shot stalls a recorded frame
      shot(string.format('6-route-%02dkm', S.nextShotKm))
      S.nextShotKm = S.nextShotKm + 2
    end
    local limit = test.driveSeconds or 8
    if (AP and (AP.done or S.now - S.testDriving > limit)) or (not AP and S.now - S.testDriving > limit) then
      veh:queueLuaCommand("input.event('throttle', 0, 2) input.event('brake', 1, 2)")
      -- below 2 m/s the brake is let go and the parking brake holds (S.parkAfter): the arcade
      -- gearbox engages reverse when the brake is held at a standstill, and the car backed away
      -- into a field (out/all-11) while the gallery framed where it had stopped
      S.parkAfter = true
      result.vehicleAfterDrive = {p.x, p.y, p.z, veh:getVelocity():length()}
      result.liveShapesEnd = LIMIT.liveShapes()
      result.driveFrames = accStats(S.driveAcc)
      if S.driveSamples then
        local ds = S.driveSamples
        result.driveSamples = {n = ds.n, calls = ds.calls, state = ds.state, frames = S.driveAcc and S.driveAcc.n or nil}
        for _, kind in ipairs({'top', 'chain'}) do
          local list = {}
          for where, n in pairs(ds[kind]) do list[#list + 1] = {where, n} end
          table.sort(list, function(a, b) return a[2] > b[2] end)
          for k = 151, #list do list[k] = nil end
          result.driveSamples[kind] = list
        end
      end
      result.travelledM = AP and AP.travelled or S.travelled or 0
      if AP then result.routeDone = AP.done or false end
      if test.recordDrive then jsonWriteFile('e2r-rec.json', {rec = 'stop', clip = 'drive'}, false) end
      shot('5-driving')
      -- 'passed' only when every gate holds; finishing the timer alone is not a result
      local f = {}
      if result.uiRoute and result.uiRoute ~= 'play' then table.insert(f, 'ui_route_' .. tostring(result.uiRoute)) end
      if result.simPaused then table.insert(f, 'sim_paused') end
      if S.replay then
        if #(result.deadlineMisses or {}) > 0 then table.insert(f, 'deadline_misses') end
        local want = (S.replay.speed or 0) * limit * 0.95
        if (result.replayDistanceM or 0) < want then table.insert(f, 'replay_short') end
      else
        if result.travelledM < (test.minDistance or 20) then table.insert(f, 'not_moved') end
        if (result.spawnHeadingErrorDeg or 0) > 20 then table.insert(f, 'spawn_heading') end
        if result.fellAt then table.insert(f, 'fell') end
        if AP and (AP.assists or 0) > 0 then table.insert(f, 'assists') end
        if (result.waitSeconds or 0) > 0 then table.insert(f, 'waited_for_tiles') end
      end
      if result.driveFrames.over100 > 0 then table.insert(f, 'frame_over_100ms') end
      if (result.errors or 0) > 0 then table.insert(f, 'spawn_errors') end
      result.failures = f
      AP = nil
      S.testDone = S.now
      pcall(M.forestWarmSave); pcall(M.matWarmSave)
      -- (the kinds met, for a later run's list: test_world.py --forest-kinds)
      local names = {}
      for name in pairs(S.metKinds or {}) do names[#names + 1] = name end
      table.sort(names)
      result.metKinds = names
      names = {}
      for name in pairs(S.metMats or {}) do names[#names + 1] = name end
      table.sort(names)
      result.metMats = names
    end
  elseif S.testDone and not S.overviewShot and S.now - S.testDone > 0.5 then
    -- a view over the street from 60 m: the look of the city, not just the road under the car
    local veh = getPlayerVehicle(0)
    local p, d = veh:getPosition(), veh:getDirectionVector()
    local f = vec3(d.x, d.y, 0):normalized()
    local cam = vec3(p.x - f.x * 70, p.y - f.y * 70, p.z + 60)
    local q = quatFromDir(vec3(p.x + f.x * 80, p.y + f.y * 80, p.z) - cam, vec3(0, 0, 1))
    commands.setFreeCamera()
    core_camera.setPosRot(0, cam.x, cam.y, cam.z, q.x, q.y, q.z, q.w)
    S.overviewShot = S.now
  elseif S.overviewShot and not S.overviewTaken and S.now - S.overviewShot > 1.5 then
    shot('6-overview')
    S.overviewTaken = S.now
    S.packQueue = test.packs and S.packs and {'toon', 'model', 'synth', 'real'} or nil
  elseif S.packQueue and #S.packQueue > 0 and S.now - S.overviewTaken > 1.5 then
    -- the same view in every pack (test.packs), then back to the default
    local name = table.remove(S.packQueue, 1)
    applyPack(name)
    S.overviewTaken = S.now
    if name ~= 'real' then S.packShot = name end
    if name == 'synth' and S.sunCfg then
      -- look toward the sun from where the overview camera is
      local okC, cam = pcall(function() return core_camera.getPosition() end)
      if okC and cam then
        local a = math.rad(S.sunCfg.azimuth)
        local q = quatFromDir(vec3(math.sin(a), math.cos(a), -0.12), vec3(0, 0, 1))
        core_camera.setPosRot(0, cam.x, cam.y, cam.z, q.x, q.y, q.z, q.w)
      end
    end
  elseif S.packShot and S.now - S.overviewTaken > 1 then
    shot('7-pack-' .. S.packShot)
    S.packShot = nil
  elseif test.gallery and S.overviewTaken and not S.galleryDone and not (S.packQueue and #S.packQueue > 0) and not S.packShot
      and S.now - S.overviewTaken > (S.gallery and 1 or (test.galleryWait or 1)) then
    -- fixed views round the car for before/after comparisons of the look (test.gallery)
    if not S.gallery then
      local veh = getPlayerVehicle(0)
      local p, d = veh:getPosition(), veh:getDirectionVector()
      local f = vec3(d.x, d.y, 0):normalized()
      local r = vec3(f.y, -f.x, 0)
      local function at(back, side, up) return vec3(p.x - f.x * back + r.x * side, p.y - f.y * back + r.y * side, p.z + up) end
      S.gallery = test.onlyViews and {} or {
        {'g1-street', at(7, 0, 1.9), at(-45, 0, 1.2)},
        {'g2-left', at(0, -1.5, 1.7), at(-18, -30, 7)},
        {'g3-right', at(0, 1.5, 1.7), at(-18, 30, 7)},
        {'g4-low', at(45, 8, 22), at(-60, 0, 0)},
        {'g5-high', at(220, 30, 140), at(-180, 0, 0)},
      }
      for _, v in ipairs(test.views or {}) do
        local cam, look = v.cam, v.at
        -- a view by lat/lon (camGeo/atGeo: lat, lon, z in the game's frame) goes through the region's projection
        if v.camGeo and v.atGeo and NATIVE then
          local cx, cy = native.localPoint(v.camGeo[1], v.camGeo[2])
          local tx, ty = native.localPoint(v.atGeo[1], v.atGeo[2])
          cam, look = cx and {cx, cy, v.camGeo[3]}, tx and {tx, ty, v.atGeo[3]}
        end
        if cam and look then
          table.insert(S.gallery, {'v-' .. v.name, vec3(cam[1], cam[2], cam[3]), vec3(look[1], look[2], look[3]), v.camAgl, v.atAgl,
            fov = v.fov})
        end
      end
      S.galleryIdx, S.galleryAt, S.galleryPrefix = 0, S.now - 10, ''
      -- test.packGallery: each view in every pack before the camera moves on. A far view
      -- reloads the place round the camera (minutes at OASIS); a pack switch reloads only
      -- materials, so the packs are the inner loop.
      S.galleryPacks = {}
      if test.packGallery and #test.packGallery > 0 then
        local views = S.gallery
        S.gallery = {}
        for _, v in ipairs(views) do
          for _, name in ipairs(test.packGallery) do table.insert(S.gallery, {v[1], pack = name, view = v}) end
        end
      end
      -- the game's HUD (dashboard, camera help) off for the pictures
      pcall(function() extensions.ui_visibility.setCef(false) end)
    end
    -- test.viewSettle: a far view moves the streaming focus to the camera, so the shot waits
    -- until nothing has loaded for 3 s (at most viewSettle s)
    local ready = S.galleryPending and S.now - S.galleryAt > 1.6
    if ready and test.viewSettle then
      local busy, sig = S.settleProbe()
      if busy or sig ~= S.settleSig or S.settleFor ~= S.galleryPending then
        S.settleSig, S.settleAt, S.settleFor = sig, S.now, S.galleryPending
      end
      local waited = S.now - S.galleryAt
      ready = (waited > 4 and S.now - S.settleAt > 3) or waited > test.viewSettle
      -- heights over the game's own surface (camAgl/atAgl): known only once the ground is built
      local v = S.galleryView
      if ready and v and (v[4] or v[5]) and not v.fixed then
        local function surface(p)
          -- what a car would stand on: the ground's collision, not the grass's hidden terrain under
          -- it (turf.lua), which is all a ray finds off the lawn
          local okBelow, below = pcall(function() return be:getSurfaceHeightBelow(vec3(p.x, p.y, p.z + 3000)) end)
          if okBelow and type(below) == 'number' and below > -1e4 and below < 1e4 then return below end
          local okHit, hit = pcall(Engine.castRay, vec3(p.x, p.y, p.z + 3000), vec3(p.x, p.y, p.z - 3000), true, true)
          return okHit and hit and hit.pt and hit.pt.z
        end
        local zc, zt = v[4] and surface(v[2]), v[5] and surface(v[3])
        if zc then v[2] = vec3(v[2].x, v[2].y, zc + v[4]) end
        if zt then v[3] = vec3(v[3].x, v[3].y, zt + v[5]) end
        v.fixed = true
        local q = quatFromDir(v[3] - v[2], vec3(0, 0, 1))
        core_camera.setPosRot(0, v[2].x, v[2].y, v[2].z, q.x, q.y, q.z, q.w)
        S.galleryAt, S.settleAt, ready = S.now - 2.5, S.now - 2, false
      end
      if ready then
        result.settle = result.settle or {}
        -- seconds waited, still loading, its signature, the frame's ms there, the fill planted
        result.settle[S.galleryPending] = {math.floor(waited * 10) / 10, busy, sig, math.floor((S.frameAvg or 0) * 10) / 10,
          S.fill and S.fill.planted or 0}
      end
    end
    if ready then
      shot(S.galleryPending)
      S.galleryPending = nil
      S.galleryAt = S.now
    elseif not S.galleryPending and S.now - S.galleryAt > 0.3 then
      S.galleryIdx = S.galleryIdx + 1
      local v = S.gallery[S.galleryIdx]
      if not v and #S.galleryPacks > 0 then
        local name = table.remove(S.galleryPacks, 1)
        applyPack(name)
        S.galleryPrefix, S.galleryIdx, S.galleryAt = name .. '-', 0, S.now + 3
      elseif not v then
        S.galleryDone = true
        pcall(function() extensions.ui_visibility.setCef(true) end)
        S.overviewTaken = S.now - 2
      else
        -- the view itself (its heights corrected once, kept for the next packs)
        local view, switched = v.view or v, false
        if v.pack and S.pack ~= v.pack then applyPack(v.pack); switched = true end
        local q = quatFromDir(view[3] - view[2], vec3(0, 0, 1))
        commands.setFreeCamera()
        core_camera.setPosRot(0, view[2].x, view[2].y, view[2].z, q.x, q.y, q.z, q.w)
        -- a view's own lens (a photo to match); the others keep the camera's own
        S.galleryFov0 = S.galleryFov0 or core_camera.getFovDeg()
        pcall(core_camera.setFOV, 0, view.fov or S.galleryFov0)
        S.galleryPending = (v.pack and v.pack .. '-' or S.galleryPrefix) .. v[1]
        S.galleryAt, S.galleryView = S.now + (switched and 2.5 or 0), view
      end
    end
  elseif test.flight and S.overviewTaken and not S.flightDone and (not test.gallery or S.galleryDone)
      and not (S.packQueue and #S.packQueue > 0) and not S.packShot then
    -- test.flight: a camera flight through keys (lat, lon, z in the game's frame) on a Catmull-Rom
    -- curve at test.flight.speed m/s, eased at both ends. It waits at the first key until the
    -- place has loaded; e2r-rec.json tells the driver when to record.
    local F = S.flight
    if not F then
      local pts, looks = {}, {}
      for _, k in ipairs(test.flight.keys or {}) do
        local cx, cy = native.localPoint(k.cam[1], k.cam[2])
        local tx, ty = native.localPoint(k.at[1], k.at[2])
        if cx and tx then pts[#pts + 1], looks[#looks + 1] = vec3(cx, cy, k.cam[3]), vec3(tx, ty, k.at[3]) end
      end
      local n, samples, length = #pts, {}, 0
      local function cr(t, i, u)
        local p0, p1, p2, p3 = t[math.max(1, i - 1)], t[i], t[math.min(n, i + 1)], t[math.min(n, i + 2)]
        return (p1 * 2 + (p2 - p0) * u + (p0 * 2 - p1 * 5 + p2 * 4 - p3) * (u * u) + (p3 - p0 + (p1 - p2) * 3) * (u * u * u)) * 0.5
      end
      for i = 1, n - 1 do
        for k = 0, (i == n - 1) and 40 or 39 do
          local pos = cr(pts, i, k / 40)
          if #samples > 0 then length = length + (pos - samples[#samples][1]):length() end
          samples[#samples + 1] = {pos, cr(looks, i, k / 40), length}
        end
      end
      F = {samples = samples, length = length, s = 0, idx = 1, at = S.now, phase = n >= 2 and 'settle' or 'done'}
      S.flight = F
      result.flight = {keys = n, length = math.floor(length)}
      commands.setFreeCamera()
      pcall(function() extensions.ui_visibility.setCef(false) end)
    end
    local function place(sample)
      local q = quatFromDir(sample[2] - sample[1], vec3(0, 0, 1))
      core_camera.setPosRot(0, sample[1].x, sample[1].y, sample[1].z, q.x, q.y, q.z, q.w)
    end
    if F.phase == 'settle' then
      place(F.samples[1])
      local busy, sig = S.settleProbe()
      if busy or sig ~= F.sig then F.sig, F.quietAt = sig, S.now end
      if (S.now - F.at > 5 and S.now - F.quietAt > 3) or S.now - F.at > (test.flight.settle or 90) then
        result.flight.settleSeconds, result.flight.settled = math.floor(S.now - F.at), sig
        -- test.flight.warmup: one pass at triple speed, unrecorded, so the take flies through cached tiles
        F.rate = (test.flight.warmup and not F.warmed) and 3 or 1
        F.phase, F.at = 'fly', S.now
        if F.rate == 1 then jsonWriteFile('e2r-rec.json', {rec = 'start', clip = test.flight.clip or 'flight'}, false) end
      end
    elseif F.phase == 'fly' then
      -- 2 s of record lead-in and lead-out, then speed eased over the first and last 15 % of the length
      local t, ease = S.now - F.at, math.max(1, F.length * 0.15)
      if t > 2 or F.rate ~= 1 then
        local f = math.max(0.12, math.min(1, F.s / ease, (F.length - F.s) / ease))
        F.s = math.min(F.length, F.s + (test.flight.speed or 30) * F.rate * f * (S.dt or 0))
      end
      local smp = F.samples
      while F.idx < #smp - 1 and smp[F.idx + 1][3] <= F.s do F.idx = F.idx + 1 end
      local a, b = smp[F.idx], smp[F.idx + 1] or smp[F.idx]
      local u = b[3] > a[3] and (F.s - a[3]) / (b[3] - a[3]) or 0
      place({a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u})
      if F.s >= F.length then F.endAt = F.endAt or S.now end
      if F.endAt and F.rate ~= 1 then
        result.flight.warmSeconds = math.floor(S.now - F.at)
        F.warmed, F.s, F.idx, F.endAt, F.phase, F.at = true, 0, 1, nil, 'settle', S.now
      elseif F.endAt and S.now - F.endAt > 2 then
        jsonWriteFile('e2r-rec.json', {rec = 'stop', clip = test.flight.clip or 'flight'}, false)
        result.flight.seconds = math.floor(S.now - F.at)
        F.phase = 'done'
      end
    else
      S.flightDone = true
      pcall(function() extensions.ui_visibility.setCef(true) end)
      S.overviewTaken = S.now - 2
    end
  elseif S.overviewTaken and not (S.packQueue and #S.packQueue > 0) and not S.packShot and S.now - S.overviewTaken > 1
      and (not test.gallery or S.galleryDone) and (not test.flight or S.flightDone) then
    result.status = #result.failures == 0 and 'passed' or 'failed'
    saveResult()
    shutdown(0)
  end
end

-- A replay's measure of the land ahead (22.11): the tiles the pose reaches in `seconds` s along
-- the route (its own points, not the heading): frames in which that tile has no road, no scene,
-- and, at 2 km, no ground at all (neither its near road nor its far layer). The scene of a tile
-- that came in when the pose had passed its tile's middle is counted late (stepQueue).
function M.replayAhead(r, p, d)
  local A = result.ahead
  if not A then
    A = {frames = 0, road4 = 0, scene4 = 0, road8 = 0, scene8 = 0, road12 = 0, scene12 = 0, ground2km = 0,
      -- (30.11) what a driver sees as not drawn: `land`: neither the near road nor a far tile's
      -- ground stands there; `city`: no buildings of either kind (the near scene, or a far tile
      -- built whole and all in); at the camera (0) and 4, 8, 12 s ahead
      land0 = 0, land4 = 0, land8 = 0, land12 = 0, city0 = 0, city4 = 0, city8 = 0, city12 = 0}
    result.ahead = A
  end
  A.frames = A.frames + 1
  local pts, size = r.points, S.stream and S.stream.tile or 500
  local function at(dist)
    local k, left = r.idx, dist + (r.distance - r.along)
    while k < #pts do
      local a, b = pts[k], pts[k + 1]
      local len = math.sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
      if left <= len then return a[1] + (b[1] - a[1]) * left / math.max(len, 1e-6), a[2] + (b[2] - a[2]) * left / math.max(len, 1e-6) end
      left, k = left - len, k + 1
    end
    return pts[#pts][1], pts[#pts][2]
  end
  for _, s in ipairs({4, 8, 12}) do
    local x, y = at(r.speed * s)
    local t = S.tiles[math.floor(x / size) .. '_' .. math.floor(y / size)]
    if not (t and t.roadComplete) then A['road' .. s] = A['road' .. s] + 1 end
    if not (t and t.sceneComplete) then A['scene' .. s] = A['scene' .. s] + 1 end
  end
  for _, s in ipairs({0, 4, 8, 12}) do
    local x, y = at(r.speed * s)
    local key = math.floor(x / size) .. '_' .. math.floor(y / size)
    local t, f = S.tiles[key], S.far[key]
    local ground = (t and t.roadComplete) or (f and LIMIT.groundIn(f))
    if not ground then A['land' .. s] = (A['land' .. s] or 0) + 1 end
    if not ((t and (t.sceneComplete or (t.skinName and not t.skinPartial) or t.skinNone)) or (f and f.whole and f.left == 0)) then
      A['city' .. s] = (A['city' .. s] or 0) + 1
      -- (at the camera, why: a near road with no far tile before it, one taken over half in, no near
      -- road and the far tile not whole or not in yet)
      if s == 0 then
        local why = t and (t.skinPartial and 'partial' or 'noFar') or (f and (f.whole and 'farComing' or 'farBare') or 'nothing')
        A.cityWhy = A.cityWhy or {}
        A.cityWhy[why] = (A.cityWhy[why] or 0) + 1
      end
    end
  end
  -- (1.12) the near detail a driver looks for at any speed: the camera's own tile without its near
  -- road, its scene, its grass (near0, scene0, grass0), and the same for every tile within `ringM`
  -- of the camera (ringTiles, ringRoad, ringScene, ringGrass: tile-frames)
  do
    local whole = S.status and S.status.stream and S.status.stream.whole or {}
    local function grassIn(t, k)
      return t and t.sceneComplete and ((t.grassStarted and (t.grassLeft or 0) == 0) or whole[k])
    end
    local k0 = math.floor(p.x / size) .. '_' .. math.floor(p.y / size)
    local t = S.tiles[k0]
    if not (t and t.roadComplete) then A.near0 = (A.near0 or 0) + 1 end
    if not (t and t.sceneComplete) then A.scene0 = (A.scene0 or 0) + 1 end
    if not grassIn(t, k0) then A.grass0 = (A.grass0 or 0) + 1 end
    local ringM = 200
    for ti = math.floor((p.x - ringM) / size), math.floor((p.x + ringM) / size) do
      for tj = math.floor((p.y - ringM) / size), math.floor((p.y + ringM) / size) do
        local kq = ti .. '_' .. tj
        local q = S.tiles[kq]
        A.ringTiles = (A.ringTiles or 0) + 1
        if q and q.roadComplete then A.ringRoad = (A.ringRoad or 0) + 1 end
        if q and q.sceneComplete then A.ringScene = (A.ringScene or 0) + 1 end
        if grassIn(q, kq) then A.ringGrass = (A.ringGrass or 0) + 1 end
      end
    end
  end
  local x, y = at(2000)
  local key = math.floor(x / size) .. '_' .. math.floor(y / size)
  local t, f = S.tiles[key], S.far[key]
  if not ((t and t.roadComplete) or (f and f.left == 0)) then A.ground2km = A.ground2km + 1 end
  -- (and by its ground alone: a far tile's shapes in, its trees still queued; LIMIT.groundIn)
  if not ((t and t.roadComplete) or (f and LIMIT.groundIn(f))) then A.ground2kmShapes = (A.ground2kmShapes or 0) + 1 end
end

local function replayStep(dt)
  local r = S.replay
  if not r then return end
  r.distance = r.distance + r.speed * dt
  local pts = r.points
  while r.idx < #pts do
    local a,b = pts[r.idx],pts[r.idx+1]
    local len = math.sqrt((b[1]-a[1])^2+(b[2]-a[2])^2)
    if r.along+len > r.distance then break end
    r.along = r.along+len
    r.idx = r.idx+1
  end
  if r.idx >= #pts then
    -- turn round and drive the route back (a long soak keeps moving; tiles behind get revisited)
    result.replayDone = true
    result.replayLaps = (result.replayLaps or 0) + 1
    local back = {}
    for k = #pts, 1, -1 do back[#back + 1] = pts[k] end
    r.points, r.idx, r.along, r.lapStart = back, 1, r.distance, r.distance
    pts = back
  end
  local a,b = pts[r.idx],pts[r.idx+1]
  local d = vec3(b[1]-a[1],b[2]-a[2],0):normalized()
  local p = vec3(a[1],a[2],200)+d*(r.distance-r.along)
  S.replayPose = {p=p,v=d*r.speed}
  local q = quatFromDir(vec3(d.x,d.y,-.45),vec3(0,0,1))
  if test.replayEye then
    -- a driver's eyes (test_world.py --replay-eye M): the camera M m over the ground under the
    -- pose, looking along the route, so a recorded replay shows what a driver sees come and go
    -- (from a little over the last ground known, else from higher and higher: a ray from 3000 m
    -- found nothing in Kyiv, b0-eye-rural flew at its fallback height)
    local gz
    for _, from in ipairs({r.eyeZ and r.eyeZ + 60 or 400, 900, 2600}) do
      local okZ, z = pcall(function() return be:getSurfaceHeightBelow(vec3(p.x, p.y, from)) end)
      if okZ and type(z) == 'number' and z > -1000 and z < from - .5 then gz = z; break end
    end
    if gz then
      r.eyeZ = r.eyeZ and r.eyeZ + (gz - r.eyeZ) * math.min(1, dt * 4) or gz
    end
    result.replayEyeZ = r.eyeZ and math.floor(r.eyeZ) or 'none'
    local ez = (r.eyeZ or 200) + test.replayEye
    q = quatFromDir(vec3(d.x, d.y, -.04), vec3(0, 0, 1))
    core_camera.setPosRot(0, p.x, p.y, ez, q.x, q.y, q.z, q.w)
  else
    core_camera.setPosRot(0,p.x-d.x*30,p.y-d.y*30,240,q.x,q.y,q.z,q.w)
  end
  local i,j = tileOf(p.x,p.y)
  local key = i .. '_' .. j
  -- delivered = loaded with collision; a replay crosses tiles without roads (not drivable)
  local here = S.tiles[key]
  if not (here and not here.failed and here.roadComplete and here.collided) and S.lastMiss ~= key then
    local t, st = here, S.status and S.status.stream or {}
    table.insert(result.deadlineMisses,{seconds=S.now-S.testDriving,tile=key,distance=r.distance,
      inGame=t~=nil, road=t and t.roadComplete, collided=t and t.collided, loadSeconds=t and t.startedAt and S.now-t.startedAt,
      left=t and t.left, ready=st.ready and st.ready[key]~=nil, wanted=st.wanted and st.wanted[key],
      failed=st.failed and st.failed[key], queue=#S.queue, collisionAgo=S.now-S.collisionAt, dirty=S.collisionDirty})
    S.lastMiss = key
  end
  -- the scene (buildings, trees, props) of the tile under the car: not spawned yet, or not even generated
  if here and not here.sceneComplete then
    result.sceneMissFrames = (result.sceneMissFrames or 0) + 1
    if S.lastSceneMiss ~= key then
      result.sceneMisses = result.sceneMisses or {}
      table.insert(result.sceneMisses, {seconds = S.now - S.testDriving, tile = key, started = here.sceneStarted or false,
        left = here.sceneLeft})
      S.lastSceneMiss = key
    end
  end
  -- the car's tile has walls the collision does not hold yet (collision.lua: the scene's window)
  if here and here.sceneIds and #here.sceneIds > 0 and not here.sceneCollided then
    result.wallMissFrames = (result.wallMissFrames or 0) + 1
  end
  -- the same for what the camera sees: tiles within 250 m of the car and the tile 400 m ahead
  local size = S.stream and S.stream.tile or 500
  local seen, bare = {}, nil
  for _, q in ipairs({{p.x, p.y, 250}, {p.x + d.x * 400, p.y + d.y * 400, 0}}) do
    for ti = math.floor((q[1] - q[3]) / size), math.floor((q[1] + q[3]) / size) do
      for tj = math.floor((q[2] - q[3]) / size), math.floor((q[2] + q[3]) / size) do
        local k = ti .. '_' .. tj
        local t = S.tiles[k]
        if not seen[k] and not (t and (t.sceneComplete or t.failed)) then bare = bare or k end
        seen[k] = true
      end
    end
  end
  if bare then
    result.sceneViewMissFrames = (result.sceneViewMissFrames or 0) + 1
    result.sceneViewMissTiles = result.sceneViewMissTiles or {}
    if not result.sceneViewMissTiles[bare] then result.sceneViewMissTiles[bare] = math.floor((S.now - S.testDriving) * 10) / 10 end
  end
  result.replayDistanceM = r.distance
  local okA, errA = pcall(M.replayAhead, r, p, d)
  if not okA then result.aheadError = tostring(errA) end
end

-- Where a frame's Lua time goes (automation report): sums and maxima per part, and the Lua heap
-- growth between frames (garbage the collector must walk later).
local function profAdd(part, ms, kb)
  local P = S.prof
  if not P then P = {sum = {}, max = {}, kb = {}, frames = 0, kbUp = 0, collections = 0}; S.prof = P end
  -- this frame's parts, for a hitch record (onUpdate reads them at the start of the next frame)
  local F = S.frameParts
  if not F then F = {}; S.frameParts = F end
  F[part] = (F[part] or 0) + ms
  P.sum[part] = (P.sum[part] or 0) + ms
  if ms > (P.max[part] or 0) then P.max[part] = ms end
  if kb and kb > 0 then P.kb[part] = (P.kb[part] or 0) + kb end
end

function M.onUpdate(dtReal, dtSim)
  local ours = inOurLevel()
  local heapKb = M.gc.count()   -- with the previous frame's: a hitch that swept the heap shows it
  M.gc.watch = test ~= nil   -- (the collector's long steps into the report: gc.lua spikeLog)
  M.gc.step(ours, dtReal, S.state == 'generating' or S.state == 'warmup' or S.state == 'spawning')
  if not ours then
    if S.state ~= 'off' and M.drivenFlush then M.drivenFlush() end
    S.state = 'off'
    if M.api and M.api.host then M.api.step(S.now) end   -- other mods hear that the drive ended
    return
  end
  S.now, S.dt = S.now + dtReal, dtReal
  -- the hooks other mods listen to (api.lua): looked at four times a second
  if M.api and M.api.host then M.api.step(S.now) end
  -- the lanterns, a far town's lights and the real pack's lamps with the night (LIMIT.night)
  LIMIT.night.step()
  if S.polygonSettle then M.polygonStep() end
  -- the simulation's own step: 0 while paused, a fraction of dtReal in slow motion
  S.dtSim = dtSim or dtReal
  S.forestTimer = S.forestTimer or hptimer()
  S.forestTimer:stopAndReset()
  -- behind the gate a commit is one of the frame's steps (below), not a change of its own
  if not S.gate then forestCommit() end
  profAdd('forest', S.forestTimer:stop())
  profAdd('gc', M.gc.paceMs or 0)   -- the collector's slice of the frame (gc.lua M.pace)
  local frameMs = frameTimer:stopAndReset()
  -- the frame of late (about a second of them), for a still view's report (result.settle)
  S.frameAvg = (S.frameAvg or frameMs) * .97 + frameMs * .03
  table.insert(S.frames, frameMs)
  if S.state == 'driving' and M.paceOn ~= false and not (test and test.pace == false) then
    -- (A/B of the gate's own numbers: test_world.py --pace-quiet N --burst-ms MS)
    if test and test.paceQuiet and not S.paceSet then
      S.paceSet = true
      M.pace.QUIET = test.paceQuiet
      if test.burstMs then LIMIT.burstMs = test.burstMs end
    end
    S.gate = S.gate or M.pace.newGate()
    S.gate:beginFrame(frameMs, (S.dtSim or 0) == 0)
  else
    S.gate = nil
  end
  S.recentAt = (S.recentAt or 0) % 240 + 1        -- the widget's FPS: the last 240 frames
  S.recent = S.recent or {}
  S.recent[S.recentAt] = frameMs
  if S.driveAcc and S.state == 'driving' then accFrame(S.driveAcc, frameMs, S.now) end
  if S.driveAcc and S.state == 'driving' and frameMs > 100 then LIMIT.slowFrame(frameMs) end
  -- (the drive only: after it the test brakes to a standstill and flies the camera up for the
  -- overview, 290-300 ms frames of the physics no player drives through; out/perf p7-w, p9-w)
  if test and S.driveAcc and S.state == 'driving' and not S.testDone then LIMIT.ledger(frameMs) end
  for k in pairs(S.frameDid or {}) do S.frameDid[k] = nil end
  if frameMs > 300 and S.stream then
    result.hitches = result.hitches or {}
    -- {s, ms, state, heap MB before the frame, after it, {part = ms} of the frame's Lua over 20 ms}
    if #result.hitches < 60 then
      local parts = {}
      for k, v in pairs(S.frameParts or {}) do if v > 20 then parts[k] = math.floor(v) end end
      table.insert(result.hitches, {math.floor(S.now), math.floor(frameMs), S.state,
        math.floor((S.heapKb or heapKb) / 1024), math.floor(heapKb / 1024), parts})
    end
  end
  -- (emptied, not made anew: no table of garbage a frame)
  for k in pairs(S.frameParts or {}) do S.frameParts[k] = nil end
  S.heapKb = heapKb
  if #S.frames > 20000 then S.frames = {} end
  if S.state == 'off' then
    if worldReadyState < 2 or not getPlayerVehicle(0) then return end
    S.state, S.phaseAt, S.viewDirty = 'pick', S.now, true
    -- request numbers start from the clock so a status.json left by an earlier session never matches
    S.seq = os.time() * 100
    commands.setFreeCamera()
    core_camera.setPosRot(0, -3000, -60, 40, 0, 0, 0, 1)
  end
  -- automation only: the driver may write the file after start-up (a new profile's first start
  -- removes unknown files from the user folder, world-test-06)
  if not test and S.state == 'pick' and S.now - (S.testCheckAt or -1) > 1 then
    S.testCheckAt = S.now
    if FS:fileExists('/e2r-world-test.json') then
      -- Only a file the driver has just written is a request (test_world.py stamps it). One left
      -- behind in a player's folder is not: it landed every start in the same place and replaced
      -- the saved quality with its own (the live profile, 19-21.11).
      local found = jsonReadFile('/e2r-world-test.json')
      if M.testFresh(found, os.time()) then
        test = found
        if test.pack then S.pack = test.pack end     -- drive in a pack (applied at the landing)
        pcall(function() local tod = scenetree.tod; if tod then tod.play = false end end)
        result.status = 'picker_open'
        S.phaseAt = S.now
        saveResult()
      elseif not S.testStale then
        S.testStale = true
        log('W', logTag, 'ignoring /e2r-world-test.json: no fresh stamp, so it is a leftover of an earlier automation run; the player picks the landing')
      end
    end
  end
  -- A frame stuck in Lua (ours or another mod's) for seconds writes its Lua stack to
  -- e2r-hang.txt in the user folder from inside the loop (the LuaJIT profiler samples compiled
  -- code too). Freezes in play were otherwise invisible: the log just stopped.
  S.frameStamp = os.clock()
  -- (started once the automation's test file has had its chance to be read: it sets the interval)
  if not S.watchdog and (test or S.now - (S.phaseAt or S.now) > 3) then
    S.watchdog = true
    local okProfile, profile = pcall(require, 'jit.profile')
    if okProfile and profile then
      local dumps, lastDump = 0, -1
      -- test.sample (automation): where the landing's Lua time goes, by the function on top of
      -- the stack and by its caller, every 5 ms (result.samples; the generator is one 13k-line file)
      profile.start(test and test.sampleDrive and 'i1' or test and test.sample and 'i5' or 'i200', function(thread, samples, vmstate)
        local now = os.clock()
        -- test.sampleDrive (automation): the drive's GE Lua by function, every 1 ms while driving
        -- (result.driveSamples: 'top' the function on top, 'chain' it and three callers by name, each
        -- with the VM's state: I interpreted, N compiled, C a C function, G the collector, J the JIT;
        -- the samples a callback stands for, which pile up while the VM is out of Lua)
        if test and test.sampleDrive and S.testDriving and not S.testDone then
          local hist = S.driveSamples or {top = {}, chain = {}, n = 0, calls = 0, state = {}}
          S.driveSamples = hist
          local k = samples or 1
          local top = vmstate .. ' ' .. profile.dumpstack(thread, 'pl', 1)
          local chain = vmstate .. ' ' .. profile.dumpstack(thread, 'pF < ', 4)
          hist.top[top], hist.chain[chain] = (hist.top[top] or 0) + k, (hist.chain[chain] or 0) + k
          hist.n, hist.calls, hist.state[vmstate] = hist.n + k, hist.calls + 1, (hist.state[vmstate] or 0) + k
        end
        if test and test.sample and S.state ~= 'driving' and S.state ~= 'pick' then
          local hist = S.samples or {top = {}, pair = {}, n = 0}
          S.samples = hist
          local top, pair = profile.dumpstack(thread, 'pl', 1), profile.dumpstack(thread, 'pl < ', 2)
          hist.top[top], hist.pair[pair], hist.n = (hist.top[top] or 0) + 1, (hist.pair[pair] or 0) + 1, hist.n + 1
        end
        if S.frameStamp and now - S.frameStamp > 3 and now - lastDump > 2 and dumps < 30 then
          lastDump, dumps = now, dumps + 1
          local f = io.open('e2r-hang.txt', 'a')
          if f then
            f:write(string.format('stuck %.1f s: %s\n', now - S.frameStamp, profile.dumpstack(thread, 'Fpl < ', 40)))
            f:close()
          end
        end
      end)
    end
  end
  -- an error in the logic must not stop the window from being drawn (it flickered when it did)
  local ok, err = xpcall(M.tick, debug.traceback, dtReal)
  if not ok then
    if S.lastError ~= err then log('E', logTag, err) end
    S.lastError = err
  end
  local wkb, wt = collectgarbage('count'), hptimer()
  drawWindow()
  if not S.bigHook then LIMIT.bigMapHook() end
  if S.bigKey then LIMIT.bigMapKey() end
  if S.bigMap then LIMIT.drawBigMap() elseif type(M.worldmap) == 'table' and M.worldmap.closed then M.worldmap.closed() end
  -- a setting the widget (or anything else) changed reaches the UI app within POLL_EVERY s
  if M.options then M.options.poll(S.now) end
  if S.prof then profAdd('window', wt:stop(), collectgarbage('count') - wkb) end
  if test then
    S.forestTimer:stopAndReset()
    local ok2, err2 = xpcall(runTest, debug.traceback)
    profAdd('test', S.forestTimer:stop())
    if not ok2 and S.lastError ~= err2 then log('E', logTag, err2); S.lastError = err2 end
  end
end

function M.tick(dt)
  S.pairsFrame = 0
  if (S.shapeWait or 0) > 0 then S.shapeWait = S.shapeWait - 1 end
  if NATIVE then
    local kb, t = collectgarbage('count'), hptimer()
    if S.profKb then
      local P = S.prof
      if P then
        P.frames = P.frames + 1
        if kb >= S.profKb then P.kbUp = P.kbUp + kb - S.profKb else P.collections = P.collections + 1 end
      end
    end
    local loading = S.state == 'generating' or S.state == 'warmup' or S.state == 'spawning'
    if test and loading then M.loadEngine(S.state) end
    -- the flow's real cars spawn while the landing loads, not at the touch-down
    if not test and (S.state == 'warmup' or S.state == 'spawning') then
      local ok, err = pcall(M.flowPoolWarm)
      if not ok and not S.flowPoolFailed then S.flowPoolFailed = true; log('E', logTag, 'the pool of real cars: ' .. tostring(err)) end
      ok, err = pcall(M.walkPoolWarm)
      if not ok and not S.walkPoolFailed then S.walkPoolFailed = true; log('E', logTag, 'the pool of bodies: ' .. tostring(err)) end
    end
    local owed = loading and (S.state ~= 'spawning' or S.landOwed ~= false)
    local genBudget = test and test.genBudget or (owed and LIMIT.loadNativeMs) or BUDGET_MS
    if not (test and test.genBudget) and S.state == 'driving' then
      local _, vel = focus()
      local speed = vel and vel:length() or 0
      if speed >= 15 then genBudget = LIMIT.driveNativeMs
      elseif speed < 2 then genBudget = LIMIT.parkNativeMs end
      -- screenshot mode: a still's camera is at rest or drifts, and the frame's length does not
      -- matter to it; a camera flying faster keeps the driving budgets
      S.shotBudget = S.mode == 'screenshot' and speed < LIMIT.shotSlow or nil
      if S.shotBudget then genBudget = LIMIT.shotNativeMs end
      -- (a frame that puts in a shape file: LIMIT.shapeDue)
      if not S.shotBudget and LIMIT.shapeNativeMs and LIMIT.shapeDue() then
        genBudget = math.min(genBudget, LIMIT.shapeNativeMs)
        result.shapeFramesCapped = (result.shapeFramesCapped or 0) + 1
      end
    end
    -- the workers' slices and what they have sent, before the generator looks for it
    local poolMs = 0
    if M.workers and S.poolStarted then
      -- (their slices at the end of the frame's own work: LIMIT.poolTick)
      M.workers.update(S.state ~= 'driving', native.poolNeed and native.poolNeed(), M.workers.tick ~= nil)
      poolMs = t:stop()
      profAdd('pool', poolMs)
    end
    native.update(dt, genBudget, test and test.genBudget or (S.shotBudget and LIMIT.shotNativeMs or nil), S.now)
    S.nativeMs = t:stop()
    profAdd('native', S.nativeMs - poolMs, collectgarbage('count') - kb)
    -- (a frame of the generator over 100 ms: where native.lua was, for the report)
    -- and the heap across it: a fall of many MB is the collector's atomic step paid in there
    if S.nativeMs - poolMs > 100 then
      result.nativeLong = result.nativeLong or {}
      if #result.nativeLong < 20 then
        result.nativeLong[#result.nativeLong + 1] = string.format('%.1f %.0f ms heap %+.0f MB of %.0f', S.now,
          S.nativeMs - poolMs, (collectgarbage('count') - kb) / 1024, kb / 1024)
      end
    end
    S.profKb = collectgarbage('count')
  end
  placeSun()
  lightsStep()
  reloadStep()
  if S.precipPending and S.state == 'driving' and S.now - (S.phaseAt or 0) >= 1.5 then showPrecip(S.precipPending) end
  -- the water follows the weather: the game's wind, cloud, rain and hour, and the pack's own rain or snow
  if S.state == 'driving' and M.waterfx.step then
    local ok, err = pcall(M.waterfx.step, S.now, M.waterWeather, M.waterFind)
    if not ok and not S.waterfxFailed then
      S.waterfxFailed = true
      log('E', logTag, 'the water did not take the weather: ' .. tostring(err))
    end
  end
  envAgainStep()
  readStatus()
  replayStep(dt)
  if S.state == 'generating' then
    local job = S.status and S.status.job
    if job and job.seq == S.landSeq and job.state == 'ready' then beginArrival(job)
    elseif job and job.seq == S.landSeq and job.state == 'working' and job.early and not (test and test.lateArrival) then
      beginArrival(job, job.early)
    end
  end
  if S.landEarly then M.landFinal() end
  if S.state == 'warmup' and S.now - S.phaseAt > 3 then
    if test then shot('3-descent') end
    result.warmupFrames = frameStats(S.frames)
    M.loadMark('warm')
    dropGroup('E2RWorldWarmup')
    dropGroup('E2RWorldPacks')
    local sp = S.landing.spawn.pos
    -- 3 km under the landing, not 40 m: on a summit 40 m down and 150 m east was the air over
    -- the east face, and a fir, a bus stop and a stone hung there in every view (Mount Whitney)
    for k in ipairs(S.landing.warmShapes or {}) do
      local obj = scenetree.findObject('e2r_shape_' .. k)
      if obj then obj:setPosRot(sp[1] + k % 8, sp[2] + math.floor(k / 8), sp[3] - 3000, 0, 0, 0, 1) end
    end
    S.state, S.frames, S.phaseAt, S.nudgeWait, S.nudgeCollected = 'spawning', {}, S.now, nil, nil
    S.warmReadyAt = nil
    pcall(M.forestWarmLoad)
  end
  if S.stream and (S.state == 'spawning' or S.state == 'driving') then
    -- which step made a slow frame (result.slow, automation and diagnosis)
    local timer = hptimer()
    -- Behind the gate (driving) one frame in QUIET + 1 at most changes the scene, and then with
    -- one step: the collision rebuild, a band of the far view, a Forest commit, or a burst of the
    -- spawn queue with the graves and the detail stream. Without it every frame does a little.
    local gate = S.gate
    local due = LIMIT.armedDue()
    local work = not gate or gate:open() or due
    if gate and not work then LIMIT.prearm(gate) end
    local changed = false
    -- a long grave list blocks new tiles (allowLoad waits for fewer than 16 groups).
    -- Dig on the open gate, before the tiles are chosen, so a stopped car still clears the
    -- holes. Digging every calm frame deleted dozens of objects a frame, the gate never saw
    -- a calm pair, and it opened only on the 24-frame timeout: tiles painted much more slowly.
    if S.staging then LIMIT.stagingStep() end
    if work and S.graves and #S.graves >= 8 then digGraves(48) end
    if M.far then
      -- one far band in four open gates while a near tile is queued; every gate once it is not
      M.far.gate = gate and function()
        return work and not changed and LIMIT.shareFar()
      end or nil
      M.far.changed = false
    end
    writePose()
    local tPose = timer:stopAndReset()
    local kb0 = collectgarbage('count')
    updateTiles()
    if M.far and M.far.changed then changed = true end
    local tTiles = timer:stopAndReset()
    local kb1 = collectgarbage('count')
    -- a frame that rebuilds the collision (up to ~65 ms) spawns no mesh: together with a
    -- createMesh and the render they reached 98 ms (fast-oblast-replay-01)
    local reloaded = work and not changed and updateCollision() or false
    if reloaded then changed = true end
    -- a forest commit every 0.12 s used to take the open gate and the city never finished;
    -- a deep queue still gets one a second so the crowns are not postponed until the car stops
    if gate and work and not changed and LIMIT.shareForest() then
      local before = S.forestCommitAt
      forestCommit()
      if S.forestCommitAt ~= before then changed = true end
    end
    local tColl = timer:stopAndReset()
    local kb2 = collectgarbage('count')
    -- near roads and buildings spawn on every open gate (20 ms, a few materials). Grass and
    -- the far ring still share one packet a second. An idle decor slot is yielded.
    if work and not changed then
      local allowed = due or LIMIT.allowSpawn(gate, true)
      local p, vel = focus()
      if allowed then
        if gate and not LIMIT.nearQueued() and not S.urgentRoad then S.burstAt = S.now end
        if stepQueue(gate and LIMIT.burstMs or nil) then changed = true end
        -- graves also drain above, before tiles are chosen; this finishes a group the frame
        -- something spawns, without a triple budget that hitch the same frame
        local graveBudget = (vel and vel:length() >= 15) and 80 or 40
        if S.graves and #S.graves > 8 then graveBudget = math.max(graveBudget, 120) end
        if not LIMIT.busy('graves') then digGraves(graveBudget) end
      end
      local detailTimer = hptimer()
      if not LIMIT.busy('detail')
          and getDetailStream():step(p, S.appliedTune or TUNE_DEFAULT, S.now, detailTimer, gate and 3 or 1) then
        changed = true
      end
      -- the engine's grass follows the car on its hidden block (turf.lua), in the plants of the
      -- climate the car is in
      LIMIT.turfPlace(p)
      LIMIT.palettePlace(p, vel)
      if S.state == 'driving' then LIMIT.lodStep(vel and vel:length() or 0) end
      -- (the landing: the block gathers and patches with a larger budget, turf.lua M.LANDING)
      if detail.turf then detail.turf.landing = S.state ~= 'driving' end
      if detail.turf and not LIMIT.busy('turf') and detail.turf.step(p, S.now, S.appliedTune or TUNE_DEFAULT) then
        changed = true
        LIMIT.did('turf')
        -- the physics has the block's old place until a rebuild: this frame (updateCollision),
        -- unless the physics never has the block (turf.lua PHYSICS_FREE)
        if not detail.turf.PHYSICS_FREE then
          S.turfSync = true
          updateCollision()
          LIMIT.unbury()
        end
      end
      -- the lattice's land of the tiles the block took or let go (turf.lua GROUND v2)
      LIMIT.landStep()
      -- (squares put into the block in place: the physics has them after a rebuild, when the block
      -- is the wheels' ground)
      if detail.turf and detail.turf.physicsDirty then
        detail.turf.physicsDirty = nil
        if not detail.turf.PHYSICS_FREE then
          S.turfSync = true
          updateCollision()
          LIMIT.unbury()
        end
      end
      -- (new lawn put into the block in place: no rebuild, the ledger counts its engine calls)
      if detail.turf and detail.turf.patchCalls then
        LIMIT.did('turfPatch', detail.turf.patchCalls)
        detail.turf.patchCalls = nil
      end
      -- (the still grass back with one flush once the car stands after a move: turf.lua M.MOVE)
      if detail.turf and detail.turf.standFlush then
        LIMIT.did('turfFlush')
        detail.turf.standFlush = nil
      end
      -- and a wood fills up round a car that stands in it
      M.fillStep(p, S.now)
      result.detailMs = detailTimer:stop()
      if detail.turf then result.turf = detail.turf.stats end
      if M.palette then result.paletteStats = M.palette.stats end
      result.liveGrass, result.liveRocks = detailStream.count.grass, detailStream.count.rock
      if gate and not allowed and not changed then gate:yield() end
    end
    if gate and changed then gate:done() end
    if gate then result.gate = gate:report() end
    local tQueue = timer:stopAndReset()
    local kb3 = collectgarbage('count')
    -- (each its own part of the frame: 'nav' was all of them, lua:nav 62-95 ms frames, out/perf p7)
    local tOwn = 0
    if S.state == 'driving' then
      navStep()
      if M.navigator then M.navigator.step(focus, S.now, lang) end
      local tn = timer:stop()
      M.locationStep()
      local tl = timer:stop()
      M.drivenStep()
      M.poiStep()
      M.serviceStep()
      LIMIT.missionsStep()
      local tp = timer:stop()
      M.minimapStep()
      local tm = timer:stop()
      if M.signals then M.signals.step(S.now, trafficRunning()) end
      local t0 = timer:stop()
      if S.flow then M.flowStep() end
      local t1 = timer:stop()
      if S.walk then M.walkersStep() end
      local t2 = timer:stop()
      if S.knock then M.knockStep() end
      local t3 = timer:stop()
      profAdd('location', tl - tn); profAdd('poi', tp - tl); profAdd('minimap', tm - tp); profAdd('signals', t0 - tm)
      profAdd('flow', t1 - t0); profAdd('walk', t2 - t1); profAdd('knock', t3 - t2)
      tOwn = t3 - tn
      -- the forest kinds met so far into the profile's list (M.forestWarmSave), now and then
      S.warmSaveAt = S.warmSaveAt or S.now
      if S.now - S.warmSaveAt > LIMIT.forestWarm.saveEvery then S.warmSaveAt = S.now; pcall(M.forestWarmSave); pcall(M.matWarmSave) end
    end
    local tParkAt = timer:stop()
    updateParking()
    local tNav = timer:stopAndReset()
    if tNav > (result.navStepMs or 0) then result.navStepMs = tNav end
    profAdd('pose', tPose); profAdd('tiles', tTiles, kb1 - kb0); profAdd('collision', tColl); profAdd('queue', tQueue, kb3 - kb2)
    profAdd('parking', tNav - tParkAt)
    profAdd('nav', tParkAt - tOwn)
    if tPose + tTiles + tQueue + tColl + (S.nativeMs or 0) > 50 then
      result.slow = result.slow or {}
      if #result.slow < 60 then
        table.insert(result.slow, {math.floor(S.now), math.floor(tPose), math.floor(tTiles), math.floor(tQueue), math.floor(tColl),
                                   S.job and S.job.item and S.job.item.name or '', math.floor(S.nativeMs or 0)})
      end
    end
  end
  LIMIT.poolTick()
  if S.state == 'spawning' then
    local sp = S.landing.spawn.pos
    local loaded = countTiles()
    -- the camera stays up until the spawn is chosen (an early arrival may land a tile away)
    cameraOver(CAM_HIGH + (CAM_LOW - CAM_HIGH) * (S.landEarly and 0 or math.min(1, loaded / 4)))
    -- touch down once the landing tile is in and its collision has been rebuilt a while ago
    local buffered = true
    if S.stream.generator then
      local li,lj = tileOf(sp[1],sp[2])
      local landingTile = S.tiles[li .. '_' .. lj]
      if not landingTile or not landingTile.sceneComplete then buffered = false end
      -- whether the generator still owes a tile of the touch-down set (S.landOwed): once it does
      -- not, the frame goes to the spawn queue, not to tiles further out (load-04: 33 tiles built
      -- before the touch-down instead of 11, and the wait grew by 7 s)
      local owed = false
      for x = sp[1]-500, sp[1]+500, 250 do
        for y = sp[2]-500, sp[2]+500, 250 do
          local i,j = tileOf(x,y)
          local t = S.tiles[i .. '_' .. j]
          if not t then owed = true end
          if not t or t.failed or not t.roadComplete or (itemCount(t.manifest) > 0 and not t.collided) then buffered = false end
        end
      end
      S.landOwed = owed or S.landEarly == true
      -- the descent only (the index of a big city's window, before it, takes minutes and is
      -- not the stream's fault); a warning in play, a failed run in automation
      -- why the descent waits (automation report): the tiles round the spawn that hold it back
      if S.now - S.phaseAt > 60 and not result.descentBlocked then
        local blocked, st = {}, S.status and S.status.stream or {}
        for x = sp[1]-500, sp[1]+500, 250 do
          for y = sp[2]-500, sp[2]+500, 250 do
            local i,j = tileOf(x,y)
            local key = i .. '_' .. j
            local t = S.tiles[key]
            if not t or t.failed or not t.roadComplete or (itemCount(t.manifest) > 0 and not t.collided) or not blocked[key] then
              blocked[key] = {inGame = t ~= nil, failed = t and t.failed, road = t and t.roadComplete, scene = t and t.sceneComplete,
                collided = t and t.collided, left = t and t.left, ready = st.ready and st.ready[key] ~= nil,
                wanted = st.wanted and st.wanted[key], nativeFailed = st.failed and st.failed[key]}
            end
          end
        end
        result.descentBlocked = {seconds = S.now - S.phaseAt, landing = li .. '_' .. lj, tiles = blocked, queue = #S.queue,
          collisionDirty = S.collisionDirty, collisionAt = S.collisionAt, now = S.now}
        saveResult()
      end
      if not result.startupFailed and S.now - S.phaseAt > 300 then
        result.startupFailed = true
        S.lastError = 'Descent exceeded 300 seconds'
        if test then result.status = 'failed'; saveResult(); shutdown(1) end
      end
    end
    -- the profile's forest kinds, a few a frame while the tiles come, more once the touch-down
    -- waits only for them (M.forestWarmStep)
    if S.warm and S.warm.k <= #S.warm.list then
      local ok, more = pcall(M.forestWarmStep, S.warmReadyAt and LIMIT.forestWarm.waitMs or LIMIT.forestWarm.ms)
      S.warming = ok and more
    else
      S.warming = false
    end
    if not S.landEarly and buffered and tileLoadedAt(sp[1], sp[2], S.landing.offRoad) and S.collisionAt > 0 and S.now - S.collisionAt > 0.2 then
      -- the landing's garbage goes before the drive starts, not in sweeps during its first seconds:
      -- the engine's own full collection, nudged (gc.lua M.nudge) while the camera still hangs over
      -- the landing; the touch-down once it has run, or NUDGE_FRAMES later. At the touch-down it was
      -- the drive's first frame: 581-598 ms, LuaGC 338-358 of it (out/perf p7-c, p7-w)
      -- Then one collection of our own, still in the hover: the held array and the engine's sweep
      -- after its collection were the drive's first second (out/perf p10-a: 148 MB freed in a 77 ms
      -- frame, four of the engine's steps of 21-55 ms). Ours does not move the engine's 4/3 point
      -- (gc.lua): the nudge has already moved it. And the grass's still layers come back here (one
      -- flush, turf.lua M.stale), not in the drive's first seconds (a 104 ms frame, p10-a).
      if S.warming and not S.nudgeWait and S.now - (S.warmReadyAt or S.now) < LIMIT.forestWarm.wait then
        S.warmReadyAt = S.warmReadyAt or S.now
      elseif not S.nudgeWait then
        result.warmWaitSeconds = S.warmReadyAt and S.now - S.warmReadyAt or 0
        result.touchDownCollectMs = M.gc.nudge()
        S.nudgeWait = 0
      elseif S.nudgeWait <= M.gc.NUDGE_FRAMES + 2 and M.gc.waiting() then
        S.nudgeWait = S.nudgeWait + 1
      elseif not S.nudgeCollected then
        S.nudgeCollected, S.nudgeWait = true, S.nudgeWait + 1
        if detail.turf and detail.turf.settle then pcall(detail.turf.settle) end
        -- (the location line's first look-up was 29-30 ms of the drive's first second, p10-a/b)
        pcall(M.locationStep)
        result.settleCollectMs = M.gc.collect()
      else
        result.nudgeWaitFrames, S.nudgeWait, S.nudgeCollected = S.nudgeWait, nil, nil
        result.spawnFrames = frameStats(S.frames)
        result.spawnSeconds = S.now - S.phaseAt
        S.frames = {}
        touchDown()
      end
    end
  end
  if S.state == 'driving' and AP then autopilotStep(dt) end
end

-- --- knockable street furniture (knock.lua, docs/KNOCKDOWN.md) -------------------------------------
-- The game side of knock.lua: the Forest item leaves, a pooled TSStatic of the shape takes its place,
-- the struck vehicle gets a velocity change. Created with the first knockable prop the Forest commits.
function M.knockState()
  if S.knock then return S.knock end
  local ks = {K = M.knock.new{enabled = true}, boxes = {}, pool = {}, noBodies = {pool = {}}, callMax = {}}
  local api, at = {}, vec3(0, 0, 0)
  local box = Box3F and Box3F()
  -- the slowest of each game call (result.knockCalls): a stalled step is found by these
  local function slowest(kind, t0)
    local ms = (os.clock() - t0) * 1000
    if ms > (ks.callMax[kind] or 0) then ks.callMax[kind] = ms end
  end
  -- the item at (x, y, z) of kind shape .. '#knock' leaves the Forest (not one a retiring tile queued)
  function api.hide(id, shape, x, y, z)
    -- a traffic light goes down: the lit lenses of its group in its tile go dark (signals.lua)
    if M.breakaway.isSignal(shape) and M.signals and M.signals.kill then
      local size = S.stream and S.stream.tile or 500
      local tile = S.tiles[math.floor(x / size) .. '_' .. math.floor(y / size)]
      local group
      for _, pole in ipairs(tile and tile.signalPoles or {}) do
        if (pole[1] - x) ^ 2 + (pole[2] - y) ^ 2 < 1 then group = pole[3] end
      end
      for _, lens in ipairs(group and tile.lensIds or {}) do
        if lens[2] == group then M.signals.kill(lens[1]) end
      end
    end
    local key = shape .. '#knock'
    local d = plantData[key]
    local f = d and forestFor()
    local data = f and f:getData()
    if not data or not box then return false end
    box.minExtents = vec3(x - .3, y - .3, z - 2)
    box.maxExtents = vec3(x + .3, y + .3, z + 6)
    local tb = os.clock()
    local ok, items = pcall(data.getItemsBox, data, box)
    tb = (os.clock() - tb) * 1000
    if tb > (ks.callMax.box or 0) then ks.callMax.box, ks.callMax.items = tb, type(items) == 'table' and #items or -1 end
    if not ok or type(items) ~= 'table' then return false end
    local name, q = d:getName(), S.forestQ and S.forestQ[key]
    for _, item in ipairs(items) do
      local okD, itemData = pcall(item.getData, item)
      local p = item:getPosition()
      if okD and itemData and itemData:getName() == name and (p.x - x) ^ 2 + (p.y - y) ^ 2 < .0025 then
        if q and q.removing[item:getKey()] then return false end
        local tr = os.clock()
        local removed = pcall(data.removeItem, data, item)
        tr = (os.clock() - tr) * 1000
        if tr > (ks.callMax.remove or 0) then ks.callMax.remove, ks.callMax.shape = tr, shape end
        if not removed then return false end
        if q then q.live = math.max(0, (q.live or 0) - 1) end
        result.forestItems = math.max(0, (result.forestItems or 0) - 1)
        -- a lamp's light goes with its pole: lightsStep places the pool again on the next frame
        if shape == LAMP_SHAPE and S.lamps then
          S.lamps[string.format('%d_%d', math.floor(x), math.floor(y))] = nil
          S.lightsAt = -1
        end
        return true
      end
    end
    return false
  end
  -- a TSStatic of the shape: from the pool, or a new one (~11 us once the shape was drawn, p24b)
  function api.take(shape, scale)
    local list = ks.pool[shape]
    local obj = list and list[#list]
    if obj then
      list[#list] = nil
      obj:setHidden(false)
    else
      obj = createObject('TSStatic')
      obj:setField('shapeName', 0, shape)
      obj:setField('collisionType', 0, 'None')
      obj:setField('decalType', 0, 'None')
      obj.useInstanceRenderData = true
      obj.canSave = false
      obj:registerObject('')
      -- (tileGroup empties a group it finds: only for the first one)
      local g = scenetree.findObject('E2R_knock') or tileGroup('E2R_knock', true)
      g:addObject(obj)
    end
    if scale and scale ~= 1 then obj:setScale(vec3(scale, scale, scale)) else obj:setScale(vec3(1, 1, 1)) end
    return obj
  end
  function api.drop(obj, shape)
    local t0 = os.clock()
    local list = ks.pool[shape]
    if not list then list = {}; ks.pool[shape] = list end
    if #list < 64 then
      pcall(function() obj:setHidden(true) end)
      list[#list + 1] = obj
    else
      pcall(function() obj:delete() end)
    end
    slowest('drop', t0)
  end
  -- pcall: a debris object deleted from outside (a group emptied) must not stop the step
  function api.place(obj, x, y, z, qx, qy, qz, qw)
    local t0 = os.clock()
    pcall(obj.setPosRot, obj, x, y, z, qx, qy, qz, qw)
    slowest('place', t0)
  end
  function api.ground(x, y, z)
    at.x, at.y, at.z = x, y, z + 1.5
    local h = be:getSurfaceHeightBelow(at)
    if h and h > -1e6 then return h end
  end
  function api.push(vid, dvx, dvy, dvz)
    local t0 = os.clock()
    local o = be:getObjectByID(vid)
    if o then o:applyClusterVelocityScaleAdd(o:getRefNodeId(), 1, dvx, dvy, dvz) end
    slowest('push', t0)
  end
  function api.clock() return os.clock() * 1000 end
  -- a flier's wall ray: static collision only (buildings, solid Forest items, terrain), two reused
  -- vectors, a number back; the distance, or nil for nothing within len
  local ro, rd = vec3(0, 0, 0), vec3(0, 0, 0)
  if castRayStatic then
    function api.ray(x, y, z, dx, dy, len)
      ro.x, ro.y, ro.z = x, y, z
      rd.x, rd.y, rd.z = dx, dy, 0
      local ok, d = pcall(castRayStatic, ro, rd, len)
      if ok and type(d) == 'number' and d < len then return d end
    end
  end
  -- a slow or still vehicle is listed for knocking only next to a prop
  function ks.slow(x, y) return M.knock.near(ks.K, x, y) end
  ks.api = api
  S.knock = ks
  return ks
end

-- one committed '#knock' item (forestCommit): its transform's own rotation, so the debris matches it
function M.knockRegister(tile, shape, pos, m, scale, spec)
  if S.knockOff and not S.knock then return end
  local ks = M.knockState()
  local q = m:toQuatF()
  M.knock.register(ks.K, tile, shape, pos.x, pos.y, pos.z, q.z, q.w, type(scale) == 'number' and scale or 1, spec)
end

-- automation (earthng/probe/knock_row.lua): one knockable prop planted now as the generator's would be,
-- owned by tile (any table; M.knock.unregisterTile takes it away). Returns its id or nil.
-- (scale, spec: a small tree's own, knock.lua treeSpec; a plain prop needs neither)
function M.knockPlant(tile, shape, x, y, z, yaw, scale, spec)
  local kind = forestFor() and plantDataFor(shape .. '#knock')
  local data = kind and forestFor():getData()
  if not data then return end
  local m = MatrixF(true)
  m:setFromEuler(vec3(0, 0, yaw or 0))
  m:setPosition(vec3(x, y, z))
  local ok, item = pcall(data.createNewItem, data, kind, m, scale or 1)
  if not ok or not item then return end
  local q = m:toQuatF()
  return M.knock.register(M.knockState().K, tile, shape, x, y, z, q.z, q.w, scale or 1, spec)
end

-- every moving vehicle with physics (player, hand-off cars, the game's traffic, not pedestrian bodies):
-- pedhit.gameHitters, the same garbage-free scan the walkers use, with knock.lua's own state
function M.knockStep()
  local ks = S.knock
  local p = focus()
  if not p then return end
  ks.H = ks.H or {}
  local tg = os.clock()
  local hs = M.pedHit.gameHitters(ks.H, S.walk and S.walk.P or ks.noBodies, ks.boxes, p.x, p.y, ks.slow)
  local slowest = (os.clock() - tg) * 1000
  if slowest > (ks.callMax.hitters or 0) then ks.callMax.hitters = slowest end
  local n = ks.H.n or 0
  for i = 1, n do
    local h = hs[i]
    -- no mass in GE: a car's plan area scaled from a 1500 kg sedan
    h.mass = math.max(600, math.min(30000, 1500 * h.hl * h.hw / 2.1))
  end
  local st = ks.K.stats
  if test and not st.armBy then st.armBy, st.touchBy = {}, {} end
  M.knock.step(ks.K, hs, n, S.now, S.dtSim or S.dt or 1 / 60, ks.api)
  result.knock = st
  result.knockCalls = ks.callMax
  -- automation: who armed and touched props, by vehicle name (player, e2r_flow_real, parked ...)
  if test and S.now - (ks.byAt or -10) > 2 then
    ks.byAt = S.now
    local by, player = {}, be:getPlayerVehicleID(0)
    for _, field in ipairs({'armBy', 'touchBy'}) do
      for id, count in pairs(st[field]) do
        local o = getObjectByID(id)
        local name = id == player and 'player' or (o and (o:getName() ~= '' and o:getName() or o:getJBeamFilename())) or 'gone'
        name = name:gsub('_%d+$', '')
        by[name] = by[name] or {arm = 0, touch = 0}
        by[name][field == 'armBy' and 'arm' or 'touch'] = by[name][field == 'armBy' and 'arm' or 'touch'] + count
      end
    end
    result.knockBy = by
  end
end

-- a new landing or a pack gone: every debris back to the pool (the tiles' retireForest has taken
-- their props already); knocking itself stays as set
function M.knockPark()
  if S.knock then M.knock.clear(S.knock.K, S.knock.api) end
end

-- on (default) or off: off stops knocking for props committed from now on (they are solid again);
-- the ones already planted without collision stay knockable until their tile is rebuilt
function M.knockSet(enabled)
  S.knockOff = not enabled or nil
  result.knockOn = enabled and true or false
end

function M.knockGet() return not S.knockOff end

-- {enabled, registered (props in the hash), active (debris live), flying, lying, knocked (total),
-- recycled, missed, ms (last step), msMax, cap}
function M.knockStatus()
  local K = S.knock and S.knock.K
  local st = K and K.stats or {}
  return {enabled = not S.knockOff, registered = K and M.knock.count(K) or 0, active = st.active or 0,
    flying = st.flying or 0, lying = st.lying or 0, knocked = st.knocked or 0, recycled = st.recycled or 0,
    missed = st.missed or 0, ms = st.ms or 0, msMax = st.msMax or 0, cap = K and K.cap or M.knock.CAP}
end

-- --- settings registry (options.lua) and the game's UI app (docs/INGAME_UI.md) --------------------
-- Every setting the widget shows, as options: read from and applied to the same state the widget
-- uses, so both views show the same value whichever changed it. Values keep their old places in
-- settings/earthng.json (lang and tune by setLang/applyTune, locationOff by the registry).
-- The uneven ground is on by default since 3.12 (the engine's ground, relief and landforms at 200 %).
-- A file saved before carries the old defaults (the registry writes every option with a path when
-- any one is set), which were never the player's choice: they move once, and a file written since
-- says relief.rev = RELIEF_REV, so a value set afterwards stays.
LIMIT.RELIEF_REV = 2
function LIMIT.reliefMigrate(cfg)
  local r = type(cfg) == 'table' and cfg.relief or nil
  if type(r) ~= 'table' or (tonumber(r.rev) or 0) >= LIMIT.RELIEF_REV then return false end
  if r.strength == 100 then r.strength = 200 end
  if r.forms == 100 then r.forms = 200 end
  if r.block == false then r.block = true end
  r.rev = LIMIT.RELIEF_REV
  return true
end

-- The maps' theme is the site's by default since 1.4.0 (maptheme.lua DEFAULT). A file saved
-- before carries 'night', the default of then, whether the player chose it or not: it moves once,
-- and a file written since says lookRev = LOOK_REV, so a night chosen afterwards stays.
LIMIT.LOOK_REV = 2
function LIMIT.lookMigrate(cfg)
  if type(cfg) ~= 'table' or cfg.mapTheme == nil or (tonumber(cfg.lookRev) or 0) >= LIMIT.LOOK_REV then return false end
  if cfg.mapTheme == 'night' and M.maptheme then cfg.mapTheme = M.maptheme.DEFAULT end
  cfg.lookRev = LIMIT.LOOK_REV
  return true
end

function M.optionsBind()
  local o = M.options
  if not o then return end
  o.storage = {
    read = function()
      local ok, cfg = pcall(jsonReadFile, LANG_FILE)
      cfg = ok and type(cfg) == 'table' and cfg or {}
      local relief, look = LIMIT.reliefMigrate(cfg), LIMIT.lookMigrate(cfg)
      if relief or look then pcall(jsonWriteFile, LANG_FILE, cfg, true) end
      return cfg
    end,
    write = function(cfg)
      if type(cfg.relief) == 'table' then cfg.relief.rev = LIMIT.RELIEF_REV end
      cfg.lookRev = LIMIT.LOOK_REV
      pcall(jsonWriteFile, LANG_FILE, cfg, true)
    end}
  local function driving() return S.state == 'driving' end
  local function tuneRead(key) return function() return (S.tune or TUNE_DEFAULT)[key] end end
  local function tuneApply(key)
    return function(v)
      ensureTune()
      local parked = S.tune.parkedCars
      if key == 'quality' then
        S.tune = quality.preset(v); S.tune.parkedCars = parked
      elseif key == 'detail' or key == 'distance' then
        local d, r = S.tune.detail, S.tune.distance
        if key == 'detail' then d = v else r = v end
        S.tune = quality.preset(d, r); S.tune.parkedCars = parked
      else
        S.tune[key] = v
      end
      applyTune()   -- rebuilds the scenery when density changed; saves tune
    end
  end
  o.group{key = 'quality', label = {uk = 'Якість світу', en = 'World quality'}}
  o.group{key = 'layers', label = {uk = 'Шари світу', en = 'World layers'}}
  o.group{key = 'relief', label = {uk = 'Рельєф землі', en = 'Ground relief'}}
  o.group{key = 'traffic', label = {uk = 'Трафік і люди', en = 'Traffic and people'}}
  o.group{key = 'look', label = {uk = 'Вигляд', en = 'Look'},
    actions = {{key = 'lookReset', label = {uk = 'Скинути оформлення', en = 'Reset the look'}}}}
  o.group{key = 'view', label = {uk = 'Інтерфейс і стиль', en = 'Interface and style'}}
  o.group{key = 'advanced', label = {uk = 'Точні налаштування', en = 'Advanced settings'}, collapsed = true}
  -- the generator's mode (M.setMode); the sliders below are the player's own and act in auto
  local modes = {}
  for k, m in ipairs(LIMIT.MODES) do modes[k] = {m[1], m[2], m[3]} end
  local function auto() return (S.mode or 'auto') == 'auto' end
  o.define{key = 'mode', kind = 'enum', values = modes, default = 'auto', group = 'quality', path = {'mode'},
    label = {uk = 'Режим генератора', en = 'Generator mode'},
    hint = {uk = 'Авто: деталізація за швидкістю авто. Екстрим: усе на максимум на будь-якій швидкості (кадр важчий). '
        .. 'Скриншот: екстрим, і в напрямку камери світ промальовується на 10 км; зупиніть камеру й дайте йому '
        .. 'кілька хвилин (у центрі великого міста 5-7), рядок нижче показує, скільки ще в черзі',
      en = "Auto: detail by the car's speed. Extreme: everything at its top at any speed (a heavier frame). "
        .. "Screenshot: extreme, and the world is drawn 10 km on along the camera's look; rest the camera and give it "
        .. "a few minutes (5-7 in a big city's centre), the line below shows what is still queued"},
    read = function() return S.mode or 'auto' end, apply = function(v) M.setMode(v) end,
    -- (a still's mode is for the session: the next one starts in extreme, not drawing 10 km on)
    encode = function(v) return v == 'screenshot' and 'extreme' or v end,
    watch = function() return S.mode == 'screenshot' and (S.shotFar or 0) or -1 end,
    note = function()
      if S.mode ~= 'screenshot' or S.state ~= 'driving' then return nil end
      local st = S.status and S.status.stream or {}
      local left = (st.queued or 0) + #S.queue
      return {uk = string.format('Далеких тайлів стоїть %d · у черзі %d', S.shotFar or 0, left),
        en = string.format('Far tiles standing %d · queued %d', S.shotFar or 0, left)}
    end}
  -- The level (quality.lua M.LEVELS): one switch of five in place of the 0-100 scale. It sets the
  -- reach, the densities, the layers, the engine's grass, and brings the traffic and the people
  -- down to what the level is offered with; the next landing takes its number of workers.
  local levels = {}
  for n, L in ipairs(quality.LEVELS) do
    levels[n] = {value = n, label = {uk = n .. ' · ' .. L.name.uk, en = n .. ' · ' .. L.name.en}}
  end
  o.define{key = 'level', kind = 'enum', values = levels, group = 'quality',
    label = {uk = 'Рівень якості', en = 'Quality level'},
    hint = {uk = '1: для слабкого ПК на мінімальних вимогах гри — дорога, земля, прості будинки й трохи дерев на 400 м довкола. '
        .. '3: типовий. 5: найкращий вигляд. Рівень задає дальність, густоту, шари нижче, траву рушія й стелю трафіку; '
        .. 'число працівників генератора зміниться з наступною висадкою. Діє в режимі «Авто»',
      en = "1: for a weak PC at the game's minimum requirements: the road, the ground, plain houses and a few trees "
        .. '400 m round the car. 3: the default. 5: the best look. The level sets the reach, the densities, the layers '
        .. "below, the engine's grass and the most traffic; the generator's workers change with the next landing. "
        .. 'Acts in Auto mode'},
    available = auto,
    read = function() return quality.levelOf(S.tune or TUNE_DEFAULT) end,
    watch = function() return S.tuneCustom and 1 or 0 end,
    note = function()
      if not S.tuneCustom then return nil end
      return {uk = 'Точні налаштування змінено вручну; вибір рівня поверне його значення',
        en = "The advanced settings were changed by hand; choosing a level brings its own back"}
    end,
    apply = function(v)
      ensureTune()
      local L = quality.LEVELS[quality.levelIndex(v)]
      local parked = S.tune.parkedCars
      S.tune = quality.level(v)
      S.tune.parkedCars = parked
      S.layers = quality.layers(v)
      if o.has('turf') and o.get('turf') ~= L.turf then o.set('turf', L.turf, 'level') end
      -- What runs above the level's most comes down, and so does what the file keeps for the
      -- next drive. What a level took down is remembered for the session (S.levelHeld) and
      -- comes back with a level that allows it: down to 1 and up again leaves the traffic,
      -- the people and the parked cars as the player had them.
      local cap, held = L.cap, S.levelHeld or {}
      S.levelHeld = held
      local function fits(key, value) return cap[key] == nil or value <= cap[key] end
      for _, key in ipairs({'walkers', 'flow', 'flowReal', 'trafficAmount', 'parkedCars'}) do
        local most, now = cap[key], o.get(key)
        if type(now) == 'number' then
          -- (no people at all is their switch: the count the player asked for is kept as it is)
          if most and now > most and not (key == 'walkers' and most == 0) then
            if held[key] == nil then held[key] = now end
            o.set(key, most, 'level')
          elseif held[key] ~= nil and fits(key, held[key]) then
            if now < held[key] then o.set(key, held[key], 'level') end
            held[key] = nil
          end
        end
      end
      if cap.walkers == 0 then
        if o.get('walkersOn') then held.walkersOn = true; o.set('walkersOn', false, 'level') end
      elseif held.walkersOn then
        held.walkersOn = nil
        o.set('walkersOn', true, 'level')
      end
      -- before a drive the running amounts are 0: the ones kept for it follow the same rule
      for key, saved in pairs({flow = 'flowSaved', trafficAmount = 'trafficSaved'}) do
        local most, now, was = cap[key], S[saved] or 0, held[saved]
        if most and now > most then
          if was == nil then held[saved] = now end
          S[saved] = most; o.dirty = true
        elseif was ~= nil and fits(key, was) then
          if now < was then S[saved] = was; o.dirty = true end
          held[saved] = nil
        end
      end
      o.flush()
      applyTune()
    end}
  -- the layers: each drawn or not, whatever the level (which sets them all when it is chosen)
  local function layer(name, uk, en, hintUk, hintEn)
    o.define{key = 'layer' .. name:sub(1, 1):upper() .. name:sub(2), kind = 'bool', group = 'layers',
      label = {uk = uk, en = en}, hint = hintUk and {uk = hintUk, en = hintEn} or nil,
      read = function() return not S.layers or S.layers[name] ~= false end,
      apply = function(v)
        S.layers = S.layers or quality.layers(quality.levelOf(S.tune or TUNE_DEFAULT))
        S.layers[name] = v and true or false
        applyTune()
      end}
  end
  layer('trees', 'Дерева й ліси', 'Trees and woods')
  layer('grass', 'Трава, купини й каміння', 'Grass, tufts and rocks')
  layer('props', 'Вуличні меблі й двори', 'Street furniture and yards',
    'Лавки, урни, стовпчики, зупинки, майданчики й палісадники у дворах',
    'Benches, bins, bollards, stops, the playgrounds and front gardens of the yards')
  layer('facades', 'Деталі будівель', 'Building detail',
    'Вікна в укосах, балкони, входи, карнизи, деталі дахів; без шару — прості стіни з вікнами',
    'Windows in reveals, balconies, entrances, cornices, roof details; without the layer, plain walls with windows')
  layer('roadDetail', 'Знаки, світлофори, стрілки смуг', 'Signs, signals, lane arrows',
    'Для щойно завантажених околиць', 'For newly loaded surroundings')
  layer('farDecor', 'Будівлі й дерева далеких тайлів', 'Buildings and trees of far tiles',
    'Без шару далекий тайл — лише земля й дороги', 'Without the layer a far tile is its ground and roads alone')
  for _, t in ipairs({
    {'grassM', 0, 220, 5, 'Дальність трави, м', 'Grass distance, m'},
    {'rockM', 0, 900, 10, 'Дальність каміння, м', 'Rock distance, m'},
    {'nearM', 400, 4000, 50, 'Ближній світ, м', 'Near world, m'},
    {'farM', 800, 8000, 100, 'Далекий світ, м', 'Far world, m'},
    {'maxTrees', 0, 2400, 50, 'Крони на ближній тайл', 'Crowns per near tile'},
    {'maxFarTrees', 0, 1200, 25, 'Крони на далекий тайл', 'Crowns per far tile'},
    {'maxGrass', 0, 4800, 100, 'Щільність трави на тайл', 'Grass density per tile'},
    {'maxRocks', 0, 200, 5, 'Каміння на тайл', 'Rocks per tile'},
    {'grassBudget', 0, 14000, 200, 'Загальний ліміт трави', 'Total grass limit'},
    {'rockBudget', 0, 1600, 50, 'Загальний ліміт каміння', 'Total rock limit'},
    {'forestSpacing', 4, 24, 1, 'Крок лісу, м', 'Forest spacing, m'},
    {'groundSpacing', 4, 30, 1, 'Крок на відкритому ґрунті, м', 'Open-ground spacing, m'}}) do
    o.define{key = t[1], kind = 'int', min = t[2], max = t[3], step = t[4], group = 'advanced',
      label = {uk = t[5], en = t[6]}, available = auto, read = tuneRead(t[1]), apply = tuneApply(t[1])}
  end
  o.define{key = 'groundTrees', kind = 'bool', group = 'advanced',
    label = {uk = 'Дерева на відкритому ґрунті', en = 'Trees on open ground'},
    read = tuneRead('groundTrees'), apply = tuneApply('groundTrees')}
  -- traffic and people. The page and the widget show what runs now; the file keeps what the
  -- player asked for (S.trafficSaved, S.flowSaved), which a landing clears from the road and
  -- M.trafficResume starts again with the drive. Before a landing apply only remembers.
  o.define{key = 'trafficKind', kind = 'enum', values = TRAFFIC_KINDS, group = 'traffic', path = {'trafficKind'},
    label = {uk = 'Трафік: машини', en = 'Traffic: cars'},
    read = function() return S.trafficKind or 'simple' end,
    apply = function(v)
      S.trafficKind = v
      local amount = trafficRunning() and S.trafficAmount or 0
      if amount and amount > 0 then setTraffic(amount, v) end   -- the running traffic respawns with it
    end}
  o.define{key = 'trafficAmount', kind = 'enum', values = TRAFFIC_KINDS.amounts, group = 'traffic', path = {'traffic'},
    label = {uk = 'Трафік (з фізикою)', en = 'Traffic (with physics)'},
    hint = {uk = 'Кожна машина ~1,5 мс кадру', en = 'Each car costs ~1.5 ms of the frame'}, available = driving,
    read = function() return trafficRunning() and (S.trafficAmount or -1) or 0 end,
    encode = function() return S.trafficSaved or 0 end,
    apply = function(v)
      S.trafficSaved = v
      if driving() then setTraffic(v, S.trafficKind) end
    end}
  o.define{key = 'flow', kind = 'enum', values = TRAFFIC_KINDS.flow, group = 'traffic', path = {'flow'},
    label = {uk = 'Потік (без фізики)', en = 'Flow (no physics)'}, available = driving,
    read = function() return S.flow and S.flow.F.target or 0 end,
    encode = function() return S.flowSaved or 0 end,
    apply = function(v)
      S.flowSaved = v
      if driving() then M.flowSet(v) end
    end}
  o.define{key = 'flowReal', kind = 'enum', values = TRAFFIC_KINDS.real, group = 'traffic', path = {'flowReal'},
    label = {uk = 'Справжні машини біля гравця', en = 'Real cars round the player'},
    read = function() return S.flowReal or M.handoffSim.SIZE end, apply = function(v) M.flowReal(v) end}
  -- pedestrians: a count (kept while they are off) and on/off; walkersSet(on and count or 0). Saved
  -- as walkers and walkersOn; none saved = off, as before the registry. restore() takes walkersOn
  -- first (it asks for the count kept so far or 200), then the count, which follows while on;
  -- before the drive walkersSet only remembers it. walkersSet is cheap: the slider applies live.
  local function asked() return (M.walkersGet()) end
  o.define{key = 'walkersOn', kind = 'bool', default = false, group = 'traffic', path = {'walkersOn'},
    label = {uk = 'Пішоходи на тротуарах', en = 'Pedestrians on the sidewalks'},
    read = function() return asked() > 0 end,
    apply = function(v)
      if not v then
        local n = asked()
        if n > 0 then S.walkCount = n end   -- a count asked elsewhere (test_world --walkers) is kept
        M.walkersSet(0)
      else
        M.walkersSet(S.walkCount or 200)
      end
    end}
  o.define{key = 'walkers', kind = 'int', min = 0, max = 1000, step = 10, default = 200, group = 'traffic',
    label = {uk = 'Скільки пішоходів', en = 'How many pedestrians'}, path = {'walkers'}, live = true,
    read = function() local n = asked(); if n > 0 then return n end return S.walkCount end,
    apply = function(v)
      S.walkCount = v
      if asked() > 0 then M.walkersSet(v) end
    end,
    -- the asked, walking, room counts as one number: the note changes only when one of them does
    watch = function() local a, w, r = M.walkersGet(); return a * 1e8 + w * 1e4 + r end,
    note = function()
      local a, w, r = M.walkersGet()
      if a == 0 then return nil end
      if not S.walk or S.walk.parked then return {uk = 'З\'являться після висадки', en = 'They come with the drive'} end
      return {uk = string.format('Ходять %d з %d · місця на %d', w, a, r),
        en = string.format('Walking %d of %d · room for %d', w, a, r)}
    end}
  o.define{key = 'knock', kind = 'bool', default = true, group = 'traffic', path = {'knock'},
    label = {uk = 'Збивані об\'єкти', en = 'Knockable props'},
    hint = {uk = 'Для щойно завантажених околиць: вже поставлені лишаються як були',
      en = 'For newly loaded surroundings: props already placed stay as they are'},
    read = function() return M.knockGet() end, apply = function(v) M.knockSet(v) end}
  o.define{key = 'parkedCars', kind = 'enum', values = parking.AMOUNTS, group = 'traffic',
    label = {uk = 'Припарковані машини', en = 'Parked cars'},
    read = function() return S.parkedPick or (S.tune or TUNE_DEFAULT).parkedCars or 0 end,
    apply = function(v) S.parkedPick = v end}   -- updateParking applies and saves it
  -- the land's real colour (s2.lua, far.lua) and the engine's grass (turf.lua)
  o.define{key = 'realColour', kind = 'bool', group = 'quality', default = true, path = {'realColour'},
    label = {uk = 'Справжній колір землі', en = 'Real ground colour'},
    hint = {uk = 'Знімки Sentinel-2 з пака, де вони є; для щойно завантажених околиць',
      en = 'Sentinel-2 imagery of the pack, where it has it; for newly loaded surroundings'},
    read = function() return S.realColour ~= false end,
    apply = function(v)
      S.realColour = v
      pcall(function() require('ge/extensions/e2r/s2').enabled = v end)
      if M.far then M.far.realColour = v end
    end}
  -- a town's lawn: the soil under its grass (the default), or painted green (palette.lua M.lawnPaint)
  o.define{key = 'lawnPaint', kind = 'bool', group = 'quality', default = false, path = {'lawnPaint'},
    label = {uk = 'Зафарбований газон', en = 'Painted lawns'},
    hint = {uk = 'Газон у місті зафарбовано зеленим. Без цього газон — трава на землі, як за містом; діє за кілька секунд, коли машина стоїть',
      en = "A town's lawn is painted green. Without it the lawn is grass on the earth, as in the country; "
        .. 'in force a few seconds after the car stops'},
    available = function() return M.palette ~= nil and M.palette.setLawnPaint ~= nil end,
    read = function() return M.palette ~= nil and M.palette.lawnPaint == true end,
    apply = function(v) if M.palette and M.palette.setLawnPaint then M.palette.setLawnPaint(v) end end}
  o.define{key = 'lodSpeed', kind = 'bool', group = 'quality', default = true, path = {'lodSpeed'},
    label = {uk = 'Деталізація моделей за швидкістю', en = 'Model detail by speed'},
    hint = {uk = 'Від 110 км/год дерева середньої відстані поступово лишаються білбордами й не міняють модель на ходу; повільніше діє повна деталізація. Лише в режимі «Авто»',
      en = 'From 110 km/h the trees of the middle distance stay billboards and do not change their model on the way; slower, full detail holds. In Auto mode only'},
    read = function() return not S.lodOff end,
    apply = function(v)
      S.lodOff = not v
      if not v then LIMIT.lodRestore() end
    end}
  -- The ground's relief (generator.lua RELIEF, RELIEF.long, VEG.fine; terrain.lua): how far the land
  -- between the roads departs from the pack's elevation model. 100: as measured on real ground;
  -- 200 by default since 3.12 (the user's choice, native.relief). A change rebuilds the
  -- surroundings, as a density does (native.setRelief).
  for _, row in ipairs({
    {'reliefStrength', 'strength', 'Сила рельєфу, %', 'Relief strength, %',
      'Наскільки земля між дорогами нерівна: 0 — гладка, як у карті висот; 100 — як виміряно на справжній землі; '
        .. 'більше — горбистіше. Дороги, двори й береги лишаються на місці. Околиці перебудуються',
      'How uneven the land between the roads is: 0 is as smooth as the elevation model, 100 as measured on real '
        .. 'ground, more is hillier. Roads, yards and shores stay where they are. The surroundings are rebuilt'},
    {'reliefForms', 'forms', 'Форми поверхні, %', 'Landforms, %',
      'Лави на схилах, дюни, борозни полів, купини, вітровальні горбки, промоїни й брили. '
        .. 'Діють лише із «Землею рушія»; 0 — без них',
      'Benches on slopes, dunes, field furrows, tussocks, pit and mound, rills and boulders. '
        .. "They act only with the engine's own ground; 0: none"},
  }) do
    o.define{key = row[1], kind = 'int', min = 0, max = 300, step = 10, default = 200, group = 'relief', path = {'relief', row[2]},
      label = {uk = row[3], en = row[4]}, hint = {uk = row[5], en = row[6]},
      read = function() return math.floor(((native and native.relief or {})[row[2]] or 2) * 100 + .5) end,
      apply = function(v)
        if not (native and native.setRelief) then return end
        local r = native.relief or {strength = 2, forms = 2}
        if native.setRelief(row[2] == 'strength' and v / 100 or r.strength, row[2] == 'forms' and v / 100 or r.forms) then
          applyTune(true)
        end
      end}
  end
  -- The land of the near world on the engine's own terrain block (turf.lua M.GROUND with its drawn
  -- layers, the block as the wheels' ground, the fine relief of terrain.lua). The switch is the
  -- player's wish (S.groundWanted); it comes into force at a landing's start (LIMIT.groundApply),
  -- since the block and every near tile are made for one way or the other. On by default since
  -- 3.12 (the user's choice): a file that has no word on it wants it.
  if S.groundWanted == nil then S.groundWanted = true end
  function LIMIT.groundApply()
    local turf = detail.turf
    if not (turf and turf.setGround) or S.groundWanted == nil or (test and test.groundBlock) then return end
    local on = S.groundWanted and turf.landReady and turf.landReady() and true or false
    if on == (turf.GROUND and true or false) then return end
    turf.setGround(on, {physics = true, detail = true})
    S.turfSync = true
    applyTune(true)
  end
  o.define{key = 'groundBlock', kind = 'bool', group = 'relief', default = true, path = {'relief', 'block'},
    label = {uk = 'Земля рушія', en = "The engine's own ground"},
    hint = {uk = 'Земля ближнього світу стає блоком рельєфу гри зі стоковими шарами: нерівності від 4 м, форми поверхні, '
        .. 'трава, скеля, пісок і багно під колесами, як на стокових картах. Перший блок кілька секунд готує текстури. '
        .. 'Діє з наступної висадки',
      en = "The near world's land becomes a terrain block of the game with its stock layers: unevenness from 4 m, "
        .. 'landforms, grass, rock, sand and mud under the wheels as on the stock maps. The first block takes a few '
        .. 'seconds to prepare its textures. In force from the next landing'},
    available = function() return detail.turf ~= nil and detail.turf.setGround ~= nil end,
    read = function() return S.groundWanted == true end,
    apply = function(v) S.groundWanted = v and true or false end,
    watch = function()
      local turf = detail.turf
      return (S.groundWanted and 2 or 0) + (turf and turf.GROUND and 1 or 0) + (turf and turf.landReady and turf.landReady() and 4 or 0)
    end,
    note = function()
      local turf = detail.turf
      if not turf then return nil end
      if S.groundWanted and S.state ~= 'pick' and not (turf.landReady and turf.landReady()) then
        return {uk = 'У цій планеті немає матеріалів землі: потрібна новіша', en = 'This planet has no land materials: a newer one is needed'}
      end
      if (S.groundWanted and true or false) ~= (turf.GROUND and true or false) then
        return {uk = 'Набуде чинності з наступної висадки', en = 'In force from the next landing'}
      end
      return nil
    end}
  o.define{key = 'turf', kind = 'bool', group = 'quality', default = true, path = {'turf'},
    label = {uk = 'Густа трава рушія', en = 'Dense engine grass'},
    hint = {uk = 'Трава гри на всю видимість замість купин; для щойно завантажених околиць',
      en = "The game's own grass as far as it draws, in place of tufts; for newly loaded surroundings"},
    read = function() return not detail.turf or detail.turf.enabled ~= false end,
    -- (a block taken away keeps its collision until a rebuild, as one moved: updateCollision)
    apply = function(v) if detail.turf then detail.turf.setEnabled(v); S.turfSync = true end end}
  -- how much of the engine's grass stands (turf.lua M.AMOUNT, over the quality's): little by default
  -- since 16.12 (the user: the grass had grown thick to hide a poor ground)
  o.define{key = 'grassAmount', kind = 'enum', group = 'quality', default = 'low', path = {'grassAmount'},
    label = {uk = 'Трава', en = 'Grass'},
    hint = {uk = 'Скільки трави рушія стоїть на землі: вимкнено, мало, середньо, багато; діє одразу',
      en = "How much of the engine's grass stands on the ground: off, little, medium, a lot; at once"},
    values = {{value = 'off', label = {uk = 'Вимк.', en = 'Off'}}, {value = 'low', label = {uk = 'Мало', en = 'Low'}},
      {value = 'medium', label = {uk = 'Середньо', en = 'Medium'}}, {value = 'high', label = {uk = 'Багато', en = 'High'}}},
    read = function() return detail.turf and detail.turf.amount or 'low' end,
    apply = function(v) if detail.turf and detail.turf.setAmount then detail.turf.setAmount(v) end end}
  -- interface and style
  -- the look of the two maps (maptheme.lua, docs/MAP.md «Вигляд»): one theme for the atlas and the
  -- panel, the panel's own if the player wants it, and the game's own minimap in its place
  if M.maptheme then
    local mt = M.maptheme
    local function themeValues(withInherit)
      local out = {}
      if withInherit then out[1] = {value = 'inherit', label = {uk = mt.NAMES.inherit[1], en = mt.NAMES.inherit[2]}} end
      for _, name in ipairs(mt.THEMES) do
        out[#out + 1] = {value = name, label = {uk = mt.NAMES[name][1], en = mt.NAMES[name][2]}, swatch = mt.swatch(name)}
      end
      return out
    end
    o.define{key = 'mapTheme', kind = 'enum', group = 'look', default = mt.DEFAULT, path = {'mapTheme'},
      label = {uk = 'Тема карт', en = 'Map theme'},
      hint = {uk = 'Велика карта на M, вибір місця висадки і панель у кутку за кермом; діє одразу',
        en = 'The big map on M, the landing chooser and the panel in the corner while driving; at once'},
      values = themeValues(false), read = function() return mt.map() end,
      apply = function(v) mt.setMap(v) end}
    o.define{key = 'minimapTheme', kind = 'enum', group = 'look', default = 'inherit', path = {'minimapTheme'},
      label = {uk = 'Тема мінікарти', en = 'Minimap theme'},
      hint = {uk = 'Своя тема для панелі за кермом або та сама, що на великій карті',
        en = 'Its own theme for the driving panel, or the one of the big map'},
      values = themeValues(true), read = function() return mt.minimapSetting() end,
      apply = function(v) mt.setMinimap(v) end}
    o.define{key = 'earthngMinimap', kind = 'enum', group = 'look', default = 'styled', path = {'earthngMinimap'},
      label = {uk = 'Мінікарта', en = 'Minimap'},
      hint = {uk = 'Панель EarthNG з підказкою повороту або стокова мінікарта гри (її власне налаштування форми не змінюється)',
        en = "EarthNG's panel with the next turn, or the game's own minimap (its own shape setting stays as it is)"},
      values = {{value = 'styled', label = {uk = 'Панель EarthNG', en = "EarthNG's panel"}},
        {value = 'stock', label = {uk = 'Стокова', en = "The game's own"}}},
      read = function() return S.minimapStyle or 'styled' end,
      apply = function(v)
        S.minimapStyle = v
        if M.navpanel then M.navpanel.setMode(v) end
      end}
  end
  -- a profile that has driven before keeps the photo it had (nil was «on» before 20.12); a new one
  -- starts on the drawn chart (S.mapPhotoOld: onExtensionLoaded)
  o.define{key = 'mapPhoto', kind = 'bool', group = 'look', default = false, path = {'mapPhoto'},
    label = {uk = 'Фотопідкладка мапи', en = 'Map imagery'},
    read = function() if S.mapPhoto == nil then return S.mapPhotoOld == true end return S.mapPhoto end,
    apply = function(v) S.mapPhoto = v end}
  if M.minimap then
    o.define{key = 'minimapZoom', kind = 'enum', group = 'look', default = '3', path = {'minimapZoom'},
      label = {uk = 'Огляд міні-карти', en = 'Minimap range'},
      hint = {uk = 'У скільки разів далі за стокову міні-карту видно довкола авто (стокова показує 200 м)',
        en = "How many times farther than the game's own minimap you see round the car (the game shows 200 m)"},
      values = {{value = '1', label = {uk = 'Як у грі', en = 'As the game'}}, {value = '2', label = {uk = '×2', en = '×2'}},
        {value = '3', label = {uk = '×3', en = '×3'}}, {value = '5', label = {uk = '×5', en = '×5'}}},
      read = function() return tostring(M.minimap.zoom) end, apply = function(v) M.minimap.setZoom(tonumber(v)) end}
  end
  o.define{key = 'lang', kind = 'enum', group = 'view', label = {uk = 'Мова', en = 'Language'},
    values = {{value = 'uk', label = {uk = 'Українська', en = 'Українська'}}, {value = 'en', label = {uk = 'English', en = 'English'}}},
    read = function() return lang end, apply = function(v) setLang(v); S.viewDirty = true end}
  o.define{key = 'streetLine', kind = 'bool', group = 'view', default = true, path = {'locationOff'},
    label = {uk = 'Рядок з назвою вулиці', en = 'Street name line'},
    encode = function(v) return not v end, decode = function(raw) return not raw end,
    read = function() return not S.locationOff end,
    apply = function(v)
      S.locationOff = not v
    end}
  -- navigation: what a route keeps away from, and the record of the roads driven (driven.lua)
  o.define{key = 'avoidMotorways', kind = 'bool', group = 'view', default = false, path = {'avoidMotorways'},
    label = {uk = 'Маршрут без автомагістралей', en = 'Routes avoid motorways'},
    hint = {uk = 'Маршрут тримається менших доріг і виїжджає на автомагістраль лише там, де іншої дороги немає; маршрут у дорозі будується заново',
      en = 'A route keeps to smaller roads and takes a motorway only where there is no other way; a route in hand is found again'},
    read = function() return S.avoidMotorways == true end,
    apply = function(v)
      S.avoidMotorways = v and true or false
      if M.navigator and M.navigator.setAvoid then M.navigator.setAvoid({motorway = S.avoidMotorways}) end
    end}
  o.define{key = 'trackRoads', kind = 'bool', group = 'view', default = true, path = {'trackRoads'},
    label = {uk = 'Запамʼятовувати проїхані дороги', en = 'Remember the roads driven'},
    hint = {uk = 'Проїхані дороги зелені на атласі (M), з лічильником кілометрів; запис лежить у settings/earthng_roads.tsv',
      en = 'The roads you have driven are green on the atlas (M), with their kilometres; the record is settings/earthng_roads.tsv'},
    read = function() return not S.drivenOff end,
    apply = function(v)
      if not v then M.drivenFlush() end
      S.drivenOff = not v
    end}
  -- the points of interest: what stands by them in the world, and the card by the car
  o.define{key = 'poiInfo', kind = 'bool', group = 'view', default = true, path = {'poiInfo'},
    label = {uk = 'Стенди й таблички точок інтересу', en = 'Info stands and plaques at points of interest'},
    hint = {uk = "Інформаційний стенд біля пам'ятки, табличка чи вивіска на будівлі; для щойно завантажених околиць",
      en = 'An info stand by a sight, a plaque or a sign on a building; for newly loaded surroundings'},
    read = function() return not native or native.poiInfo ~= false end,
    apply = function(v) if native then native.poiInfo = (not v) and false or nil end end}
  o.define{key = 'poiCard', kind = 'bool', group = 'view', default = true, path = {'poiCard'},
    label = {uk = 'Картка місця біля авто', en = 'Place card by the car'},
    hint = {uk = "Що це за місце і що про нього відомо, коли під'їжджаєте до точки інтересу; знайдені місця йдуть у журнал",
      en = 'What the place is and what is known of it as you drive up to a point of interest; found places go to the journal'},
    read = function() return not S.poiCardOff end,
    apply = function(v) S.poiCardOff = not v end}
  o.define{key = 'services', kind = 'bool', group = 'view', default = true, path = {'services'},
    label = {uk = 'Дії на АЗС і СТО', en = 'Actions at fuel stations and car repairs'},
    hint = {uk = 'Зупиніться біля АЗС, зарядної станції чи СТО: заправка, зарядка, ремонт, запчастини й тюнінг (Shift+E або кнопка на картці)',
      en = 'Stop at a fuel station, a charger or a car repair: fill up, charge, repair, parts and tuning (Shift+E or the button on the card)'},
    read = function() return not S.servicesOff end,
    apply = function(v) S.servicesOff = not v; if not v and M.services and S.svc then M.services.stop(S.svc) end end}
  -- (the styles are known after a landing: the saved one is read by onExtensionLoaded, not restore)
  o.define{key = 'style', kind = 'enum', group = 'view', label = {uk = 'Стиль світу', en = 'World style'}, path = {'style'},
    available = function() return S.packs ~= nil end,
    values = function()
      local out = {}
      for i, p in ipairs(PACK_NAMES) do
        out[i] = {value = p[1], label = {uk = PACK_LABELS_UK[p[1]] or p[2] or p[1], en = PACK_LABELS_EN[p[1]] or p[2] or p[1]}}
      end
      return out
    end,
    read = function() return S.pack or 'real' end, apply = function(v) applyPack(v) end}
  -- only the look: the themes, the panel, the photo and the range back to their defaults
  o.action('lookReset', function()
    for _, key in ipairs({'mapTheme', 'minimapTheme', 'earthngMinimap', 'mapPhoto', 'minimapZoom'}) do
      if o.has(key) then
        o.set(key, LIMIT.lookDefault(key), 'reset')
      end
    end
  end)
  o.onChange(function() M.optionsList() end, 'ui')
end

-- The corner panel while driving (navpanel.lua), over the place of the game's minimap: only where
-- the game's own would show (the UI on, no menu, not on the atlas, the picker or the editor).
-- Returns whether it drew.
function LIMIT.navpanelDraw()
  local panel = M.navpanel
  if not (panel and S.navpanelOn and S.state == 'driving') or S.bigMap or S.pickerOpen then return false end
  if S.uiPlay == false or (editor and editor.active) then return false end
  local vis = rawget(_G, 'ui_visibility')
  if vis and vis.getCef and vis.getCef() == false then return false end
  local veh = getPlayerVehicle(0)
  if not veh then return false end
  local env = S.navpanelEnv
  if not env then
    env = {im = im, L = L, car = {x = 0, y = 0, fx = 0, fy = 1, speed = 0}}
    S.navpanelEnv = env
  end
  local p, d, vel = veh:getPosition(), veh:getDirectionVector(), veh:getVelocity()
  local car = env.car
  car.x, car.y = p.x, p.y
  local l = math.sqrt(d.x * d.x + d.y * d.y)
  if l > .01 then car.fx, car.fy = d.x / l, d.y / l end
  car.speed = math.sqrt(vel.x * vel.x + vel.y * vel.y)
  env.L, env.lang, env.now, env.dt = L, lang, S.now, S.dtReal or S.dt or .016
  env.nav, env.navVersion = S.nav, S.navVersion
  env.zoom = M.minimap and M.minimap.zoom or 3
  local navigator = M.navigator
  env.route = navigator and navigator.routePoints() or nil
  env.state = navigator and navigator.state and navigator.state() or nil
  env.mission = M.missions and M.missions.hud and M.missions.hud() or nil
  local ok, drew = pcall(panel.draw, env, M.maptheme.colours('minimap', col))
  if not ok then
    if S.lastPanelError ~= drew then log('E', logTag, 'navpanel: ' .. tostring(drew)); S.lastPanelError = drew end
    return false
  end
  return drew
end

-- the default each look option returns to (the photo's is the profile's: off on a new one)
function LIMIT.lookDefault(key)
  if key == 'mapTheme' then return M.maptheme.DEFAULT end
  if key == 'minimapTheme' then return 'inherit' end
  if key == 'earthngMinimap' then return 'styled' end
  if key == 'mapPhoto' then return false end
  if key == 'minimapZoom' then return '3' end
end
function LIMIT.photoOn()
  if S.mapPhoto == nil then return S.mapPhotoOld == true end
  return S.mapPhoto
end

-- the UI app's two calls (bngApi.engineLua): the list now, and a change; both answer with the hook
-- EarthNGOptions carrying options.payload()
function M.optionsList()
  if M.options and guihooks then guihooks.trigger('EarthNGOptions', M.options.payload()) end
end

-- a group's button on the page (options.group actions): «Скинути оформлення» and the like
function M.optionsAction(key)
  if M.options and M.options.run(key) then M.optionsList() end
end

function M.optionsSet(key, value)
  if not M.options then return end
  local _, changed = M.options.set(key, value, 'ui')   -- (nil, reason) when refused
  if changed ~= true then M.optionsList() end   -- refused or the same: the page shows the value in force
end

-- --- the lab and the proving ground on the pause menu (ui/ui-vue/mods/earthng) -------------------
-- The page calls these through bngApi.engineLua and hears the answers as hooks: EarthNGLab carries
-- lab.payload() of the tile under the car, EarthNGPolygon the proving ground's tiles.
-- docs/PROVING_GROUND.md.
function M.labBind()
  local lab = NATIVE and native.lab
  if not lab then return end
  local okG, generator = pcall(require, 'ge/extensions/e2r/generator')
  local okK, kit = pcall(require, 'ge/extensions/e2r/kit')
  local okC, cells = pcall(require, 'ge/extensions/e2r/kit_cells')
  local styles, walls = {}, {}
  for name in pairs(okK and type(kit) == 'table' and kit.styles or {}) do styles[#styles + 1] = name end
  for name in pairs(okC and type(cells) == 'table' and cells.walls or {}) do walls[#walls + 1] = name end
  table.sort(styles); table.sort(walls)
  local okH, houses = pcall(require, 'ge/extensions/e2r/houses')
  local houseStyles, houseCountries = {}, {}
  for name in pairs(okH and type(houses) == 'table' and houses.styles or {}) do houseStyles[#houseStyles + 1] = name end
  for name in pairs(okH and type(houses) == 'table' and houses.countries or {}) do houseCountries[#houseCountries + 1] = name end
  table.sort(houseStyles); table.sort(houseCountries)
  lab.bind{tune = okG and type(generator) == 'table' and generator.TUNE or {}, kitStyles = styles, kitWalls = walls,
    houseStyles = houseStyles, houseCountries = houseCountries,
    universes = native.universes and native.universes.choices() or nil,
    climates = native.universes and native.universes.climates or nil,
    floraZones = M.floraZones(),
    rules = native.universes and native.universes.get or nil,
    -- the universe a pack names for a tile of its own (the proving ground's plan)
    universeOf = function(scope)
      local i, j = tostring(scope):match(':(-?%d+)_(-?%d+)$')
      return i and M.polygonUniverse(tonumber(i), tonumber(j)) or nil
    end,
    look = function() return native.regionLook and native.regionLook() or nil end,
    quality = function(key) return S.appliedTune and S.appliedTune[key] or (S.tune and S.tune[key]) end}
  lab.storage = {
    read = function() local ok, cfg = pcall(jsonReadFile, lab.path); return ok and type(cfg) == 'table' and cfg or nil end,
    write = function(cfg) pcall(jsonWriteFile, lab.path, cfg, true) end}
  local okF, there = pcall(function() return FS:fileExists(lab.path) end)
  if okF and there then lab.load() end
end

-- the tile the lab's 'tile' scope means: the one under the car, or the one the page pinned
function M.labTile()
  if not (NATIVE and native.tileAt) then return nil end
  if S.labPin then return S.labPin.key, S.labPin.scope, S.labPin.i, S.labPin.j end
  return native.tileAt()
end

function M.labList()
  local lab = NATIVE and native.lab
  if not (lab and guihooks) then return end
  local key, scope, i, j = M.labTile()
  local payload = lab.payload(scope)
  payload.lang = lang
  payload.landed = S.state == 'driving'
  payload.tile = key and {key = key, i = i, j = j, pinned = S.labPin ~= nil} or nil
  local ground = M.polygonHere and M.polygonHere(i, j)
  if ground then
    payload.tile.code, payload.tile.title, payload.tile.titleEn, payload.tile.tags = ground.code, ground.title, ground.titleEn, ground.tags
    payload.tile.universe = ground.universe
  end
  local stream = S.status and S.status.stream
  payload.stream = stream and {building = stream.building, queued = stream.queued, built = stream.built,
    ready = key and stream.ready and stream.ready[key] and true or false,
    scene = key and stream.scenes and stream.scenes[key] and true or false} or nil
  guihooks.trigger('EarthNGLab', payload)
end

-- Build a tile (or, with no key, every tile there is) again from the ground up: native.lua
-- forgets its road, its scene and its far layer, and the stream builds what is wanted again, the
-- nearest first. A near tile that stands keeps standing meanwhile (LIMIT.stage): its ground and
-- its collision until the new road is in and collides, its buildings until the new scene is in.
-- Until 30.11 it left at once, as when the car drives away: the road under a standing car was
-- away for 3-7 s and the car fell through the world (research/devloop d1). Its trees, lamps and
-- grass still leave at once (the Forest removes by the tile's rectangle, which the new tile's
-- own stand in). M.swapInPlace = false: as before, for a comparison.
-- The player's edits changed on disk (the editor saved, a layer was switched): read them again and
-- build the tiles they reach in place (M.tileAgain), the nearest first. Returns how many.
function M.editsChanged()
  if not (NATIVE and native.reloadEdits) then return 0 end
  local keys = native.reloadEdits()
  -- (what stood of each: M.editsBuilding says when it stands again)
  local build = {keys = {}, n = 0, at = S.now or 0}
  for _, k in ipairs(keys) do
    local what
    if k:find(':', 1, true) then what = S.horizon and S.horizon[k] and 'horizon' or nil
    else what = S.tiles and S.tiles[k] and 'near' or (S.far and S.far[k] and 'far' or nil) end
    if what then build.keys[k], build.n = what, build.n + 1 end
    if k:find(':', 1, true) then M.horizonAgain(k) else M.tileAgain(k) end
  end
  S.editBuild = build.n > 0 and build or nil
  return #keys
end

-- How many of the tiles and blocks the last change of the edits sent to be built again do not
-- stand yet, and of how many (the edit tool's staged layer keeps a change's outline until then:
-- editui.lua). A near tile stands with its scene; one nobody is near any more is given up after
-- LIMIT.editBuildMost s.
LIMIT.editBuildMost = 90
function M.editsBuilding()
  local B = S.editBuild
  if not B then return 0, 0 end
  local left = 0
  for k, what in pairs(B.keys) do
    local done
    if what == 'near' then
      local t = S.tiles and S.tiles[k]
      done = t and (t.sceneComplete or t.failed) and true or false
    elseif what == 'far' then done = S.far ~= nil and S.far[k] ~= nil
    else done = S.horizon ~= nil and S.horizon[k] ~= nil end
    if done then B.keys[k] = nil else left = left + 1 end
  end
  if left == 0 or (S.now or 0) - B.at > LIMIT.editBuildMost then
    S.editBuild = nil
    return 0, B.n
  end
  return left, B.n
end

-- A horizon or vista block built again (its edits changed): the band in sight is buried as when
-- the car leaves it (it stays until ground stands in its square) and native forgets the block, so
-- the ring takes the new build in its turn.
function M.horizonAgain(key)
  if not NATIVE then return 0 end
  local band = S.horizon and S.horizon[key]
  if band then
    local size = band.size or 1000
    local cx, cy = band.x or 0, band.y or 0
    LIMIT.bury(band.groupName or ('E2RH_' .. key:gsub('[^%w_]', '_')), cx - size / 2, cy - size / 2, size,
      LIMIT.meshesOf(band, 'ground'))
    band.dropped = true
    S.horizon[key] = nil
  end
  local keep = {}
  for _, job in ipairs(S.queue or {}) do
    if job.key ~= key then keep[#keep + 1] = job end
  end
  S.queue = keep
  native.unload(key, 'horizon')
  return band and 1 or 0
end

-- --- the layers of edits on the pause menu (ui/ui-vue/mods/earthng/Edits.vue) -----------------------
-- EarthNGEdits carries editstore.payload(); a change rebuilds the tiles the edits touch.
local okStore, editstore = pcall(require, 'ge/extensions/e2r/editstore')
function M.editsList(note)
  if not (okStore and guihooks) then return end
  local ok, layers = pcall(editstore.payload)
  local s = NATIVE and native.status and native.status().stream
  guihooks.trigger('EarthNGEdits', {lang = lang, layers = ok and layers or {}, note = note,
    error = not ok and tostring(layers) or nil, errors = s and s.editErrors or nil, landed = S.stream ~= nil})
end
function M.editsOff(layerName, off)
  if not okStore then return end
  local ok, err = editstore.setOff(layerName, off)
  if ok then M.editsChanged() end
  M.editsList(err)
end
function M.editsMove(layerName, delta)
  if not okStore then return end
  local ok, err = editstore.move(layerName, tonumber(delta) or 0)
  if ok then M.editsChanged() end
  M.editsList(err)
end
-- the UI language (the edit window follows it)
function M.lang() return lang end
-- a key of the edit tool (the EarthNGEdit action map: core/input/actions/earthng_edit.json)
function M.editKey(name)
  local ok, ui = pcall(require, 'ge/extensions/e2r/editui')
  if ok and ui and ui.key then return ui.key(name) end
end
-- "Edit this place" (the pause menu's Edits tab, Alt+E): the edit tool in the game itself
-- (editplay.lua), or its window in the World Editor when that is open; called again, it leaves
function M.editPlace()
  if not extensions.e2r_editplay then extensions.load('e2r_editplay') end
  local play = extensions.e2r_editplay
  if not play then return end
  if play.isOn() then return play.stop() end
  local router = extensions.ui_router or rawget(_G, 'ui_router')
  if router and router.navigate then pcall(router.navigate, 'play') end
  return play.start()
end
function M.editsRestore(layerName, n)
  if not okStore then return end
  local count, err = editstore.restore(layerName, n)
  if count then M.editsChanged() end
  M.editsList(count and ('restored: ' .. count) or err)
end
function M.editsExport(layerName, as)
  if not okStore then return end
  local folder, err = editstore.export(layerName, as)
  M.editsList(folder and ('saved to ' .. folder) or err)
end

function M.tileAgain(key)
  if not (NATIVE and native.rebuild) then return 0 end
  local size = S.stream and S.stream.tile or 500
  local n, removed = 0, false
  local function drop(k, tile)
    retireForest(tile)
    -- (the far tile's cards and buildings it had taken over: they were left behind here)
    if tile.cardsName then buryGroup(tile.cardsName); tile.cardsName = nil end
    if tile.skinName then buryGroup(tile.skinName); tile.skinName = nil end
    if M.signals then M.signals.dropTile(k) end
    if tile.flowLights and #tile.flowLights > 0 then S.flowLightVersion = (S.flowLightVersion or 0) + 1 end
    S.tiles[k] = nil
    n = n + 1
    -- (a tile staged while its new build comes keeps its lattice land in sight: the block lets it go)
    if LIMIT.stage(k, tile) then LIMIT.landGone(k, tile, true); return end
    LIMIT.landGone(k, tile)
    LIMIT.bury('E2RT_' .. k, tile.i * size, tile.j * size, size)
    buryGroup('E2RD_' .. k); buryGroup('E2RS_' .. k)
    tile.dropped = true
    removed = true
  end
  local function dropFar(k, far)
    retireForest(far)
    buryGroup('E2RF_' .. k)
    -- (its buildings and tree cards: left here, they stood over the rebuilt tile for the session)
    LIMIT.buryDeco(far)
    far.dropped = true
    S.far[k] = nil
    removed = true
  end
  -- what the spawn queue still holds of these tiles belongs to manifests that are gone
  local keep = {}
  for _, job in ipairs(S.queue or {}) do
    if job.horizon or (key and job.key ~= key) then keep[#keep + 1] = job end
  end
  S.queue = keep
  if S.job and not S.job.horizon and (not key or S.job.key == key) then S.co, S.job = nil, nil end
  if key then
    if S.tiles and S.tiles[key] then drop(key, S.tiles[key]) end
    if S.far and S.far[key] then dropFar(key, S.far[key]) end
  else
    local keys = {}
    for k in pairs(S.tiles or {}) do keys[#keys + 1] = k end
    for _, k in ipairs(keys) do drop(k, S.tiles[k]) end
    keys = {}
    for k in pairs(S.far or {}) do keys[#keys + 1] = k end
    for _, k in ipairs(keys) do dropFar(k, S.far[k]) end
  end
  -- (and whatever far buildings and cards an earlier path left behind)
  LIMIT.sweepDeco(true)
  native.rebuild(key)
  -- (what went keeps its collision until a rebuild: the tiles built again may differ; a tile
  -- that stands on asks for none)
  S.navDirty, S.collisionDirty = true, true
  if removed then S.removedCollision = true end
  result.labRebuilds = (result.labRebuilds or 0) + 1
  return n
end

-- where: 'tile' (the tile under the car) or 'world'. A change builds what it touches again.
function M.labSet(key, value, where)
  local lab = NATIVE and native.lab
  if not lab then return end
  local tileKey, scope = M.labTile()
  if where == 'tile' and not scope then M.labList(); return end
  local _, changed = lab.set(key, value, where == 'tile' and scope or nil)
  if changed then M.tileAgain(where == 'tile' and tileKey or nil) end
  M.labList()
end

function M.labReset(key, where)
  local lab = NATIVE and native.lab
  if not lab then return end
  local tileKey, scope = M.labTile()
  local changed
  if where == 'all' then
    changed = lab.resetAll()
    tileKey = nil
  elseif where == 'tile' then
    changed = scope and lab.reset(key, scope)
  else
    changed = lab.reset(key, nil)
    tileKey = nil
  end
  if changed then M.tileAgain(tileKey) end
  M.labList()
end

-- --- the developer's loop (earthng/dev, its extension e2rdev) ------------------------------------
-- What its watchdog and its commands read of the world: the state of the near tiles within
-- `radius` m of the car (all without it), the tiles standing for ones built again, the queues,
-- the last error and what the last frame did. A table made anew each call.
function M.devState(radius)
  local out = {state = S.state, now = S.now, error = S.lastError, queue = #(S.queue or {}),
    graves = S.graves and #S.graves or 0, held = S.held and #S.held or 0, tiles = {}, staging = {},
    takes = result.takes, errors = result.errors, staged = result.staged}
  local size = S.stream and S.stream.tile or 500
  local veh = getPlayerVehicle(0)
  local p = veh and veh:getPosition()
  for key, tile in pairs(S.tiles or {}) do
    local d
    if p and tile.i then
      local dx = math.max(tile.i * size - p.x, 0, p.x - (tile.i + 1) * size)
      local dy = math.max(tile.j * size - p.y, 0, p.y - (tile.j + 1) * size)
      d = math.sqrt(dx * dx + dy * dy)
    end
    if not radius or not d or d <= radius then
      out.tiles[key] = {state = tile.state, road = tile.roadComplete or false, sceneStarted = tile.sceneStarted or false,
        scene = tile.sceneComplete or false, collided = tile.collided or false, failed = tile.failed or false,
        left = tile.left, age = S.now - (tile.startedAt or S.now), d = d}
    end
  end
  for key, stage in pairs(S.staging or {}) do
    out.staging[key] = {age = S.now - stage.at, roadGone = stage.roadGone and true or false}
  end
  local did = {}
  for what, n in pairs(S.frameDid or {}) do did[what] = n end
  out.did = did
  return out
end

-- Land at a place, as the picker does. False where no mounted pack covers the point.
function M.devLand(lat, lon)
  if NATIVE and not native.at(lat, lon) then return false end
  M.polygonViewOff()
  S.pickerOpen = true
  goTo(lat, lon, 15)
  land('the developer loop')
  return true
end

-- Generator items (generator.collect) put into the scene outside any tile, in a group of their
-- own that the next call with the same name empties: one structure in front of the car, built
-- again at every save. Its materials are the tiles' (loaded with them). Returns how many stand,
-- the ms it took and the first error.
function M.devSpawn(items, name)
  local group = tileGroup('E2RBench_' .. tostring(name or 'bench'))
  local timer, n, failed = hptimer(), 0, nil
  for _, it in ipairs(items or {}) do
    if it.kind == 'proc' then
      local ok, err = pcall(spawnItem, it, group, function() end, nil, nil)
      if ok then n = n + 1 else failed = failed or tostring(err) end
    end
  end
  -- (a ProceduralMesh collides from the next rebuild on)
  if n > 0 then S.collisionDirty, S.removedCollision = true, true end
  return n, timer:stop(), failed
end

function M.labRebuild(what)
  if not (NATIVE and native.rebuild) then return end
  local tileKey = M.labTile()
  if what == 'tile' and tileKey then M.tileAgain(tileKey) else M.tileAgain(nil) end
  M.labList()
end

-- keep the lab on the tile under the car now (true), or let it follow the car again (false)
function M.labPin(on)
  if on and NATIVE and native.tileAt then
    local key, scope, i, j = native.tileAt()
    S.labPin = key and {key = key, scope = scope, i = i, j = j} or nil
  else
    S.labPin = nil
  end
  M.labList()
end

-- The proving ground (earthng/proving_ground.py): its plan in the pack's manifest, country.polygon.
function M.polygonPlan()
  local stream = S.status and S.status.stream
  local id = stream and stream.country
  for _, c in ipairs(S.status and S.status.countries or {}) do
    if type(c.polygon) == 'table' and (not id or c.id == id) then return c.polygon, c end
  end
  return nil
end

function M.polygonHere(i, j)
  local stream = S.status and S.status.stream
  if not (stream and i) then return nil end
  local plan, country = M.polygonPlan()
  if not plan or country.id ~= stream.country then return nil end
  S.polygonIndex = S.polygonIndex ~= nil and S.polygonFor == plan and S.polygonIndex or nil
  if not S.polygonIndex then
    S.polygonIndex, S.polygonFor = {}, plan
    for _, t in ipairs(plan.tiles or {}) do S.polygonIndex[t.i .. '_' .. t.j] = t end
  end
  return S.polygonIndex[i .. '_' .. j]
end

-- the plan's block a tile is in (its columns and rows, both ends its own), nil outside them
function M.polygonBlock(i, j)
  local plan = M.polygonHere(i, j) and S.polygonFor or M.polygonPlan()
  local stream = S.status and S.status.stream
  if not (plan and i and stream and S.polygonFor == plan) then return nil end
  for _, b in ipairs(plan.blocks or {}) do
    if type(b.cols) == 'table' and type(b.rows) == 'table' and i >= b.cols[1] and i <= b.cols[2]
      and j >= b.rows[1] and j <= b.rows[2] then return b end
  end
end

-- The universe the plan names for a tile: the tile's own, else its block's. (An open block, the
-- massif, lists only its named places as tiles; the rest of it is land under the same universe.)
function M.polygonUniverse(i, j)
  local tile = M.polygonHere(i, j)
  if tile then return tile.universe end
  local block = M.polygonBlock(i, j)
  return block and block.open and block.universe or nil
end

-- What the page tells about the tile under the car (or the pinned one): what the plan built
-- there (its subject, theme, block, tags) and by which rules the generator builds it now: the
-- universe in force with what it changes, the asset set, the climate and the lab's own changes.
function M.polygonDetail()
  local key, scope, i, j = M.labTile()
  if not key then return nil end
  local plan = M.polygonPlan()
  local tile = plan and M.polygonHere(i, j)
  local out = {key = key, scope = scope, i = i, j = j, pinned = S.labPin ~= nil, size = S.stream and S.stream.tile or 500}
  if tile then
    out.code, out.title, out.titleEn, out.tags, out.at, out.zone = tile.code, tile.title, tile.titleEn, tile.tags, tile.at, tile.zone
    for _, b in ipairs(plan.blocks or {}) do
      if b.id == tile.block then out.block = {id = b.id, title = b.title, titleEn = b.titleEn} end
    end
    out.theme = type(plan.themes) == 'table' and plan.themes[tile.zone] or nil
  elseif plan then
    local b = M.polygonBlock(i, j)
    if b then out.block = {id = b.id, title = b.title, titleEn = b.titleEn} end
  end
  local lab = NATIVE and native.lab
  if lab and lab.report then
    local report = lab.report(scope, {'universe', 'look'})
    out.rules, out.look, out.changed = report.groups.universe, report.groups.look, report.changed
    local id, from = lab.get('universe', scope)
    local u = id and id ~= 'none' and native.universes and native.universes.describe and native.universes.describe(id)
    if u then
      u.from = from == 'default' and 'pack' or from   -- the default of a pack's own tile is the pack's choice
      out.universe = u
    end
  end
  local stream = S.status and S.status.stream
  if stream then
    out.state = {ready = stream.ready and stream.ready[key] and true or false,
      scene = stream.scenes and stream.scenes[key] and true or false, building = stream.building, queued = stream.queued}
  end
  return out
end

function M.polygonList()
  if not guihooks then return end
  local plan, country = M.polygonPlan()
  local _, _, i, j = M.labTile()
  local here = plan and M.polygonHere(i, j)
  local okD, detail = pcall(M.polygonDetail)
  guihooks.trigger('EarthNGPolygon', {lang = lang, mounted = plan ~= nil, title = country and country.title or nil,
    landed = S.state == 'driving', here = here and here.code or nil, view = S.polygonView,
    detail = okD and plan and detail or nil,
    plan = plan and {blocks = plan.blocks, zones = plan.zones, tiles = plan.tiles, themes = plan.themes} or nil})
end

local function polygonTile(code)
  local plan = M.polygonPlan()
  for _, t in ipairs(plan and plan.tiles or {}) do
    if t.code == code then return t end
  end
end

-- land the car in a tile of the proving ground (a full landing: the tiles round it are built first)
function M.polygonGo(code)
  local t = polygonTile(code)
  if not (t and type(t.at) == 'table') then return end
  M.polygonViewOff()
  S.pickerOpen = true
  goTo(t.at[1], t.at[2], 15)
  land('the proving ground, tile ' .. tostring(code))
  M.polygonList()
end

-- a zone's own start (the plan's zones), by id
function M.polygonZone(id)
  local plan = M.polygonPlan()
  for _, z in ipairs(plan and plan.zones or {}) do
    if z.id == id and type(z.at) == 'table' then
      M.polygonViewOff()
      S.pickerOpen = true
      goTo(z.at[1], z.at[2], 15)
      land('the proving ground, zone ' .. tostring(id))
      break
    end
  end
  M.polygonList()
end

-- One of a tile's cameras: the free camera at the plan's eye, looking at its target. Heights are
-- above the ground the game has there (a ray down; the pack's sea level where nothing is loaded).
function M.polygonView(code, viewId)
  local t = polygonTile(code)
  if not (t and NATIVE and native.localPoint) then return end
  local view
  for _, v in ipairs(t.views or {}) do if v.id == viewId then view = v; break end end
  if not view then return end
  local function point(geo)
    local x, y = native.localPoint(geo[1], geo[2])
    if not x then return nil end
    local z
    pcall(function()
      local from = vec3(x, y, 4000)
      local d = castRayStatic(from, vec3(0, 0, -1), 8000)
      if d and d > 0 and d < 8000 then z = 4000 - d end
    end)
    if not z then pcall(function() z = be:getSurfaceHeightBelow(vec3(x, y, 4000)) end) end
    if not z or z < -1000 then
      z = 20                    -- (the car's own height is nearer than any constant)
      pcall(function() z = be:getPlayerVehicle(0):getPosition().z - .5 end)
    end
    return vec3(x, y, z + (geo[3] or 0))
  end
  local eye, target = point(view.eye), point(view.target)
  if not (eye and target) then return end
  local ok = pcall(function()
    local q = quatFromDir(target - eye, vec3(0, 0, 1))
    commands.setFreeCamera()
    core_camera.setPosRot(0, eye.x, eye.y, eye.z, q.x, q.y, q.z, q.w)
    S.polygonFov0 = S.polygonFov0 or core_camera.getFovDeg()
    core_camera.setFOV(0, view.fov or S.polygonFov0)
  end)
  if not ok then S.polygonSettle = nil; M.polygonList(); return end
  -- Collision is built round the camera: the first camera of a hall some way from the car meets
  -- nothing, or the sea's bed, and stood under the ground. Measured again for some seconds, and set
  -- again only where the ground turned out to be elsewhere (a camera moved by hand stays).
  local was = S.polygonSettle
  S.polygonView = {code = code, id = viewId}
  S.polygonSettle = {code = code, id = viewId, at = S.now + .3, till = was and was.code == code and was.id == viewId
    and S.now < was.till and was.till or S.now + 5, eye = eye.z, target = target.z,
    point = function() return point(view.eye), point(view.target) end}
  M.polygonList()
end
-- every frame (onUpdate): the camera set again once the ground under it has come
function M.polygonStep()
  local r = S.polygonSettle
  if not r or S.now < r.at then return end
  local v = S.polygonView
  if S.now > r.till or not v or v.code ~= r.code or v.id ~= r.id then S.polygonSettle = nil; return end
  r.at = S.now + .3
  local eye, target = r.point()
  if eye and target and math.max(math.abs(eye.z - r.eye), math.abs(target.z - r.target)) > .3 then M.polygonView(r.code, r.id) end
end

function M.polygonViewOff()
  if not S.polygonView then return end
  S.polygonView = nil
  pcall(function()
    if S.polygonFov0 then core_camera.setFOV(0, S.polygonFov0) end
    commands.setGameCamera()
  end)
  M.polygonList()
end

-- a still of what the camera sees now, into the user folder's screenshots/earthng
function M.polygonShot()
  local name = string.format('screenshots/earthng/%s-%s-%s', S.polygonView and S.polygonView.code or 'view',
    S.polygonView and S.polygonView.id or 'free', os.date('%Y%m%d-%H%M%S'))
  pcall(function() createScreenshot2({filename = name, writeJPG = false, superSampling = 1}) end)
  if guihooks then guihooks.trigger('EarthNGShot', {path = name .. '.png'}) end
end

-- The pause menu's tab. The page's own index.js registers it when the UI loads; this is the same
-- call for a Lua reload (Ctrl+L), which empties the game's list and leaves the page loaded.
function M.pauseTab()
  -- a game that has the pause menu's mod tabs (0.40.6) may not have loaded them yet; an older
  -- game has no such file and is not asked for it
  local okF, there = pcall(function() return FS:fileExists('/lua/ge/extensions/ui/pause/actions.lua') end)
  if not (okF and there) then return false end
  local actions = extensions.ui_pause_actions
  if not actions then
    pcall(extensions.load, 'ui_pause_actions')
    actions = extensions.ui_pause_actions
  end
  if not (actions and actions.registerModTab and actions.registerModButton) then return false end
  local dir = '/ui/ui-vue/mods/earthng/'
  actions.registerModTab({id = 'earthng', label = 'EarthNG', icon = 'globe'})
  actions.registerModButton({id = 'earthng-settings', tabId = 'earthng', label = lang == 'en' and 'Settings' or 'Налаштування',
    icon = 'adjust', componentName = dir .. 'Settings.vue'})
  actions.registerModButton({id = 'earthng-lab', tabId = 'earthng', label = lang == 'en' and 'Generator' or 'Генератор',
    icon = 'wrench', componentName = dir .. 'Lab.vue'})
  actions.registerModButton({id = 'earthng-polygon', tabId = 'earthng', label = lang == 'en' and 'Proving ground' or 'Полігон',
    icon = 'mapWithEmitter', componentName = dir .. 'Polygon.vue'})
  actions.registerModButton({id = 'earthng-edits', tabId = 'earthng', label = lang == 'en' and 'Edits' or 'Правки',
    icon = 'edit', componentName = dir .. 'Edits.vue'})
  return true
end

-- EarthNG for other mods (api.lua, docs/API.md; the extension `earthng` forwards to M.api): what
-- it reads of the running world.
function M.apiBind()
  local ok, api = pcall(require, 'ge/extensions/e2r/api')
  if not (ok and type(api) == 'table' and api.bind) then return end
  M.api = api
  api.bind({
    driving = function() return S.state == 'driving' and S.stream ~= nil end,
    focus = focus,
    location = function() return S.location end,
    navigator = M.navigator, native = native,
    poiindex = function() return M.worldmap and M.worldmap.index or nil end,
    lang = function() return lang end,
    pack = function() return S.stream and (S.stream.country or S.stream.region) or nil end,
    latin = function(text)
      local ok, translit = pcall(require, 'ge/extensions/e2r/translit')
      if ok and type(translit) == 'table' and translit.latin then return translit.latin(text) end
      return text
    end,
    -- the points of the loaded tiles (the minimap's and the card's): visit(rec) for each
    tilePoints = function(visit)
      for _, tile in pairs(S.tiles or {}) do
        local list = tile.brandPOIs
        if list then for i = 1, #list do visit(list[i]) end end
      end
    end,
    -- a job of missions.lua holds the GPS: other mods neither set nor clear it meanwhile
    missionActive = function() return LIMIT.missionActive() end,
    navigate = function(lat, lon)
      if not (M.navigator and S.state == 'driving' and native) then return false end
      if LIMIT.missionActive() then return false end
      local car, x, y = focus(), native.localPoint(lat, lon)
      if not (car and x) then return false end
      M.navigator.setDestination(x, y, lat, lon, car, lang)
      return true
    end,
    driven = function()
      if S.drivenOff then return nil end
      local t = M.drivenRecord()
      return t and M.driven.stats(t) or nil
    end,
    hook = function(name, ...) if extensions and extensions.hook then extensions.hook(name, ...) end end})
end

function M.onExtensionLoaded()
  setExtensionUnloadMode(M, 'manual')
  loadLang()
  pcall(M.apiBind)
  if NATIVE then
    native.refresh()
    local ok, cfg = pcall(jsonReadFile, LANG_FILE)
    -- (a tune saved before 23.11 counted three times the crowns: quality.migrate)
    S.tune = quality.clamp(quality.migrate(ok and type(cfg) == 'table' and cfg.tune or nil))
    -- the layers the player keeps drawn: the file's, over the level's own for one it has no word on
    S.layers = quality.layers(quality.levelOf(S.tune))
    local saved = ok and type(cfg) == 'table' and type(cfg.layers) == 'table' and cfg.layers or {}
    for _, name in ipairs(quality.LAYERS) do
      if type(saved[name]) == 'boolean' then S.layers[name] = saved[name] end
    end
    if native.setLayers then native.setLayers(S.layers) end
    S.appliedTune = native.setTune(quality.withLayers(S.tune, S.layers))
    -- the world's style: the landing applies S.pack once the planet's styles are read
    local style = ok and type(cfg) == 'table' and cfg.style or nil
    if type(style) == 'string' and style ~= 'real' and not S.pack then S.pack = style end
    -- a profile that has landed before (its tune is saved) and never chose the photo kept it on
    S.mapPhotoOld = ok and type(cfg) == 'table' and type(cfg.tune) == 'table' or false
  end
  if M.options then
    M.optionsBind()
    M.options.restore(nil, true)   -- every option with a path (the tune and the style are read above)
    M.optionsList()                -- an open UI app redraws after a Lua reload
  end
  pcall(M.labBind)
  pcall(M.pauseTab)
  log('I', logTag, 'Earth2Road planet extension loaded')
end

return M
