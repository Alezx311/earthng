-- The engine's own grass on EarthNG's ground: GroundCover on a hidden TerrainBlock.
--
-- The game's dense grass (GroundCover: hundreds of thousands of billboards placed and culled by
-- the engine, swaying in its wind) grows only on a TerrainBlock, on the squares of the terrain
-- materials its types name. EarthNG's ground is its own mesh, so the lawn was TSStatic tufts made
-- in Lua within a budget (detail.lua): 9,000 of them, a carpet that ended 20 m from the car.
-- Here one TerrainBlock lies under the land round the car and is never drawn
-- (setRenderEnabled(false); BeamNG.Earth's finding, MIT: a block that is not drawn still carries
-- GroundCover and its layer map). Its heights are the ground's own where the generator laid lawn
-- (the 2 m squares of a tile's grass patches, generator.lua lawnCarpet), a few centimetres under
-- it; its layer map names the lawn's kind there and 'none' everywhere else, far below, so no
-- road, yard, building or water grows grass. The stock GroundCover definitions of Hirochi
-- Raceway and West Coast USA are read from the game's own files and bound to those layers.
--
-- The block is N squares of SQUARE m a side and moves when the car nears its edge or the lawn
-- round the car has changed (tiles arrive after a landing). A move is a new .ter file (the
-- game's format: version 9, size, heights, layers, material names) swapped in: the heights are
-- gathered over several frames, the swap and the regrowth of the grass happen in one.
--
-- The block collides like any terrain. It lies under the drawn ground and its collision proxy
-- (SINK), and far under everything where there is no lawn.
--
-- A wood's floor is two more layers (generator.lua lawnCarpet flags 512 and 1024): under
-- broadleaves ferns, the wood's low herbs and its flowers, under conifers the sparser herbs of
-- a needle floor. They are stock definitions too: Hirochi's forest floor.
--
-- At speed the grass is a few definitions a layer: what reads from a fast car. Slow enough to
-- look round (M.STILL: under `slow` m/s for `after` s; 50 km/h, the user's bar of 21.11, was a
-- walking pace before) the layers fill up as a level's own are laid, one definition over
-- another: nettles and tall weeds, flowers, seeded grass heads, wet plants in the hollows, the
-- wood's second and third herbs. The definitions marked `still` are made then, at most `step` a
-- frame, and go once the car has been above `fast` m/s (60 km/h) for `leave` s: a car that holds
-- 50 does not make and drop them at every touch of the pedal. A definition regrows its cells in
-- the frame it is made: above `crawl` m/s they are made one every `pace` s, not `step` a frame.
local M = {}

M.NAME = 'e2rTurf'
M.TEXTURE_SET = 'e2rTurfTextureSet'
-- The drawn family of the layers (earthng/turf_art.py LAND): e2rLand<...> with real maps and a
-- texture set of its own, for the block that is the land itself (M.GROUND). The hidden block keeps
-- the flat family: the engine cooks a block's real maps at its first file, seconds every player
-- would pay for a block nobody sees.
M.LAND_SET = 'e2rLandTextureSet'
-- the planet has the drawn family (one built where the game was not installed does not)
function M.landReady()
  -- (only a yes is kept: asked before the level is loaded, the answer is not yet the level's)
  if not M.landState then
    M.landState = scenetree ~= nil and scenetree.findObject(M.LAND_SET) ~= nil
      and scenetree.findObject('e2rLandGrass') ~= nil or nil
  end
  return M.landState or false
end
-- the name the engine knows a layer by, and the texture set of the block, as the block is now
function M.layerName(name)
  if M.GROUND and M.landReady() then return (name:gsub('^e2rTurf', 'e2rLand')) end
  return name
end
function M.textureSet() return M.GROUND and M.landReady() and M.LAND_SET or M.TEXTURE_SET end
M.DIR = 'e2r_stream/turf'
M.N = 512            -- samples a side: with SQUARE 2 m, 1022 m of land
M.SQUARE = 2         -- m: the lawn's own squares (detail.lua, generator.lua lawnCarpet)
M.SINK = .07         -- m under the drawn ground
M.DEEP = 30          -- m under the lowest lawn: the block where there is none
M.EMPTY = 255        -- the layer of a square the engine does not draw or collide with (a terrain hole)
M.EDGE = 190         -- m: the block follows when the car is this near its edge
M.PERIOD = 1.5       -- s between two moves at the least
-- New lawn (a tile's grass arrives) is put into the block where it is within NEAR m of the car:
-- the grass reaches no farther, and lawn beyond it waits for the block's next move. Gathering
-- for every arrival moved the block every PERIOD all the way down a road.
M.NEAR, M.NEAR_CELL = 170, 32
M.BUDGET = 1.5       -- ms a frame for gathering the next block
-- New lawn at the block's own place goes into the block in place (28.11): only the samples that
-- changed, a few chunks a frame (setHeightGrid, setMaterialIdx, then updateGrid on the chunk's
-- rectangle, which regrows only the grass cells over it). A move was a new .ter file, the
-- engine's whole terrain rebuilt, every grass cell of every definition regrown at once
-- (flushGroundCoverGrids) and the collision rebuilt with it: a 430-470 ms frame (out/perf
-- adapt-d1, Render ~350 ms of it), six or seven a 150 s drive through Kyiv. The physics never
-- has the block (M.sinkForCollision): the lawn lies under the drawn ground and its collision proxy.
M.PATCH = true
-- samples a side of a chunk updateGrid is asked for: an updateGrid of 32 (64 m) was 25-30 ms of
-- the frame (out/perf p10-a: turfPatch=4, two chunks, 52-59 ms of Lua), the grass regrown on the CPU
M.PATCH_CHUNK = 16
M.PATCH_CALLS = 3000 -- engine calls (a sample's height and layer) a frame at most
-- and ms of them a frame: a call is ~45 us in the game (out/perf p7-w: 2146 calls, 97 ms of Lua in
-- one frame); a chunk's samples go on in the next frame, its updateGrid once they are all in
M.PATCH_MS = 2
M.PATCH_MAX = 60000  -- samples that differ: beyond, the block is written again
-- A move is a new file too, but without the flush (28.11, M.MOVE 'diff'): the flush itself was the
-- frame (~340 ms of Render at 34 definitions, the reload ~20 ms of Lua; out/perf probe-p3
-- p_turf2). The cells standing near the car were grown from the old block and stand where the
-- lawn is; only those over lawn that changed are grown again, by updateGrid on their chunks
-- (M.moveDiff), GROW_CHUNKS a frame, nearest the car first, within GROW_REACH m. 'flush': as before.
-- updateGridMaterials is not called (GRID_MATERIALS): the hidden block's grass reads the layers
-- from the samples, and after it the grass regrew with part of the definitions only (no flowers,
-- no tall tufts; probe-p4 p_turf3).
-- What a move without the flush leaves (probe-p4h p_turf9, both placements): the moving
-- definitions' cells stay where they stood, and the cells the camera comes to grow as before.
-- The still ones (M.STILL: flowers, seeded heads, nettles) grow only at a flush or in the frame
-- they are made, never in cells the camera comes to; the move takes the ones that stood away. A
-- flush costs 80-210 ms of Render whatever is in it (p_turf8: 80 with the still ones gone), so
-- they come back with one flush once the car stands (STILL.stand m/s for STILL.standFor s),
-- where the long frame is not a stutter of the picture (M.stale: a move since the last flush).
M.MOVE = 'diff'
M.GROW_CHUNKS = 2
M.GROW_REACH = 260
M.GRID_MATERIALS = false
-- the block's layers (earthng/turf_art.py LAYERS, the same order): its layer map holds index - 1
-- (the last is the roadside's: the squares within 3 m of a road, generator.lua VEG.verge)
-- (the two after it are bare slopes of the block that is the land itself: rock and rocky ground,
-- generator.lua VEG.fine)
-- (and four more kinds of bare ground: sand, mud, scree and the worn patches of a meadow)
M.LAYERS = {'e2rTurfNone', 'e2rTurfGrass', 'e2rTurfLush', 'e2rTurfDry', 'e2rTurfCrop', 'e2rTurfForest', 'e2rTurfPine',
  'e2rTurfVerge', 'e2rTurfRock', 'e2rTurfRocky', 'e2rTurfSand', 'e2rTurfMud', 'e2rTurfScree', 'e2rTurfWorn',
  -- (19.12) a town's mown lawn and its trodden earth (generator.lua VEG.townGround)
  'e2rTurfTown', 'e2rTurfTrod'}
-- the layers nothing grows on: no set has a plant for them (stones lie on four of them with the
-- land's ready-made pieces on, M.STONES)
M.BARE = {e2rTurfNone = true, e2rTurfRock = true, e2rTurfRocky = true, e2rTurfSand = true, e2rTurfMud = true,
  e2rTurfScree = true, e2rTurfWorn = true, e2rTurfTrod = true}
-- (1.12, the user: the grass and the plants are drawn again all the time, and it shows. The full
-- layers came under 50 km/h and went over 60, so a town's pace made and dropped half the plants at
-- every touch of the pedal; and a still definition never grows in the cells the car comes to, so
-- what was made stayed behind. Now the full layers are a standing car's: under `slow` m/s for
-- `after` s. They stay until the car is `leaveM` m from where they were made, out of their own
-- reach, so neither their coming nor their going is seen from a moving car; a car that stands
-- again `regrowM` m on gets them there with the stand's flush.)
M.STILL = {slow = .7, fast = 16.7, after = 1.2, leave = 2, step = 2, crawl = 2.5, pace = .25, stand = .5, standFor = 1.5,
  leaveM = 150, regrowM = 30}
M.enabled = true
-- The block as the drawn land itself (the prototype of 29.11, branch rewrite/terrain-ground;
-- M.setGround, world.lua test.groundBlock, test_world.py --ground-block). The generator then gives
-- every square of a near tile, not the lawn's alone (options.groundBlock: a bare square is flag
-- 4096, layer 0) and draws no land of its own there; the block is drawn, GROUND.sink m under the
-- ground the roads and the collision lie on, and GROUND.n samples a side, so it reaches past the
-- near tiles (the test's near reach is GROUND.near m: a tile's far corner is then within 750 m).
-- It moves when the car is GROUND.edge m from its edge, and gathers again for new squares anywhere
-- in it. The physics still never has it (M.sinkForCollision): the wheels are on the ground's proxy.
-- Second round (29.11 late): the first drive had 21 updates of the block, each an 80-110 ms frame
-- (the 2 x 2 km block's new file is 50 ms of the call and ~18 ms of the render). So:
--  * the block stands on the tiles' own lattice (GROUND.tile m), over a whole number of tiles round
--    a tile corner (M.originFor), and moves only when the car's near reach (GROUND.near m) would
--    leave it by GROUND.hyst m: every 750-1000 m of the road, not every 270;
--  * a new tile's squares go in place (GROUND.patchMax samples that differ, GROUND.grow chunks a
--    frame), not as a new file: without grass over them a sample is ~2 us of an engine call;
--  * the engine builds the layers' textures at the block's first file (8.1-8.5 s with the real
--    1024 px maps): M.warm makes the block, empty and far away, before the landing.
M.GROUND = false
-- Third round (1.12, terrainlab): GROUND_SET.physics: the block is what the wheels stand on. The
-- physics takes the first TerrainBlock of the scene at a rebuild of the collision, so the block is
-- no longer taken out of the rebuilds (M.PHYSICS_FREE off) and every change of it asks for one
-- (a move: world.lua's turfSync; squares put in place: M.physicsDirty). The lattice's proxy is a
-- net under it (generator.lua options.groundPhysics). GROUND_SET.detail: the generator adds the
-- ground's fine relief to every square (options.terrainDetail, terrain.lua).
M.GROUND_SET = {n = 1024, sink = .03, edge = 750, budget = 3, near = 250, tile = 500, hyst = 30,
  patchMax = 600000, grow = 6, physics = false, detail = false, room = 40}
-- element count factor (the settings: grass density) and draw distance factor
M.density, M.distance = 1, 1

local HIROCHI, WCUSA, TRAINING, ECA = '/levels/hirochi_raceway/', '/levels/west_coast_usa/', '/levels/driver_training/',
  '/levels/east_coast_usa/'
local HIROCHI_GC, TRAINING_GC = HIROCHI .. 'art/shapes/groundcover/main.materials.json',
  TRAINING .. 'art/shapes/groundcover/main.materials.json'
local ITALY = '/levels/italy/'
local ITALY_GC = ITALY .. 'art/shapes/groundcover/main.materials.json'
M.SOURCES = {
  hirochi = {materials = HIROCHI_GC, items = HIROCHI .. 'main/MissionGroup/vegetation/terrain_grass/items.level.json'},
  hirochi2 = {materials = HIROCHI_GC, items = HIROCHI .. 'main/MissionGroup/vegetation/terrain_grass2/items.level.json'},
  floor = {materials = HIROCHI_GC, items = HIROCHI .. 'main/MissionGroup/vegetation/terrain_forest_floor/items.level.json'},
  forest = {materials = HIROCHI_GC, items = HIROCHI .. 'main/MissionGroup/vegetation/terrain_forest/items.level.json'},
  wcusa = {materials = WCUSA .. 'art/groundcover/main.materials.json',
    items = WCUSA .. 'main/MissionGroup/vegetation/items.level.json'},
  nettles = {materials = TRAINING_GC, items = TRAINING .. 'main/MissionGroup/Level_object/vegetation/terrain_dirt_grass/items.level.json'},
  wet = {materials = TRAINING_GC, items = TRAINING .. 'main/MissionGroup/Level_object/vegetation/terrain_dirt_loose/items.level.json'},
  -- (the seeded grass heads' material is in the level's 3D grass folder)
  eca = {materials = {ECA .. 'art/shapes/groundcover/main.materials.json', ECA .. 'art/shapes/groundcover/3d_grass_test/main.materials.json'},
    items = ECA .. 'main/MissionGroup/Level_object/vegetation/terrain_grass/items.level.json'},
  eca2 = {materials = ECA .. 'art/shapes/groundcover/main.materials.json',
    items = ECA .. 'main/MissionGroup/Level_object/vegetation/terrain_grass2/items.level.json'},
  -- The other climates' own (M.SETS): Italy's dry hills, Utah's and Johnson Valley's deserts,
  -- the jungle island, the small island's dry coast, the cliff's meadow.
  italy = {materials = ITALY_GC, items = ITALY .. 'main/MissionGroup/Level_objects/vegetation/terrain_Grass/items.level.json'},
  italy2 = {materials = ITALY_GC, items = ITALY .. 'main/MissionGroup/Level_objects/vegetation/terrain_Grass2/items.level.json'},
  italy3 = {materials = ITALY_GC, items = ITALY .. 'main/MissionGroup/Level_objects/vegetation/terrain_Grass3/items.level.json'},
  italy4 = {materials = ITALY_GC, items = ITALY .. 'main/MissionGroup/Level_objects/vegetation/terrain_Grass4/items.level.json'},
  italyFloor = {materials = ITALY_GC, items = ITALY .. 'main/MissionGroup/Level_objects/vegetation/terrain_forest_floor/items.level.json'},
  italyDusty = {materials = ITALY_GC,
    items = ITALY .. 'main/MissionGroup/Level_objects/vegetation/terrain_dirt_loose_dusty/items.level.json'},
  utah = {materials = '/levels/Utah/art/shapes/groundcover/main.materials.json',
    items = '/levels/Utah/main/MissionGroup/Level_objects/vegetation/items.level.json'},
  valley = {materials = '/levels/johnson_valley/art/shapes/groundcover/main.materials.json',
    items = '/levels/johnson_valley/main/MissionGroup/level_object/vegetation/items.level.json'},
  jungle = {materials = {'/levels/jungle_rock_island/art/shapes/groundcover/main.materials.json',
      '/levels/jungle_rock_island/art/shapes/groundcover/grass/main.materials.json'},
    items = '/levels/jungle_rock_island/main/MissionGroup/Level_objects/vegetation/items.level.json'},
  island = {materials = '/levels/small_island/art/shapes/groundcover/main.materials.json',
    items = '/levels/small_island/main/MissionGroup/Level_objects/vegetation/items.level.json'},
  cliff = {materials = '/levels/Cliff/art/shapes/groundcover/main.materials.json',
    items = '/levels/Cliff/main/MissionGroup/Level_objects/vegetation/items.level.json'},
}
-- stock GroundCover (source, src) -> our layer, with the share of its elements; `name` names a
-- second use of one definition; `fields` override stock fields.
-- The shares are over the stock counts: Hirochi's own lawn stands on a green terrain texture and
-- reads as a carpet at 1; on our ground, whose colour is the place's, 0.6 of it was a tuft a
-- square metre on bare land. At these a slope is a meadow to 80 m and the frame is the same
-- (Vytachiv, Balanced, 1280 x 720: 6.5 ms with and without, a block move 20 ms; hyperreal probe-01).
M.LONG = {radius = 90, dissolveRadius = 60}
-- Every open layer (grass, lush, dry) of every set has a moving cover that reaches this far, m,
-- at distance factor 1 (test_turf.py reads the stock radii). The close covers end at 50-60 m: on
-- a moor with none past them the grass stopped in a ring the user saw from a summit (17.12).
M.FAR_REACH = 90
M.DEFS = {
  -- the common lawn: short grass, long grass over it
  {source = 'hirochi', src = 'small_grass_close', layer = 'e2rTurfGrass', share = 1.8},
  {source = 'hirochi', src = 'long_grass_distant', layer = 'e2rTurfGrass', share = 1.2, fields = M.LONG},
  -- lush hollows: mostly long grass
  {source = 'hirochi', src = 'small_grass_close', name = 'small_grass_close_lush', layer = 'e2rTurfLush', share = 1.2},
  {source = 'hirochi', src = 'long_grass_distant', name = 'long_grass_distant_lush', layer = 'e2rTurfLush', share = 1.8, fields = M.LONG},
  -- dry ground: dry grass with some green in it; ripe wheat: the dry grass, dense
  {source = 'hirochi', src = 'small_grass_close', name = 'small_grass_close_dry', layer = 'e2rTurfDry', share = .75},
  {source = 'wcusa', src = 'grass_dry_1', layer = 'e2rTurfDry', share = 1.8},
  -- and its long dry grass to 120 m: the close covers end at 50-60 m (M.FAR_REACH)
  {source = 'italy2', src = 'long_dry_grass_distant', layer = 'e2rTurfDry', share = .6},
  {source = 'wcusa', src = 'grass_dry_1', name = 'grass_dry_1_crop', layer = 'e2rTurfCrop', share = 3},
  -- a broadleaf wood's floor: ferns in clumps and the low herbs between them
  {source = 'floor', src = 'fern1', layer = 'e2rTurfForest', share = 1.3},
  {source = 'floor', src = 'Forest_weed', layer = 'e2rTurfForest', share = 1.1},
  -- a conifer wood's: sparse low herbs over the needles, a fern here and there
  {source = 'floor', src = 'Forest_weed', name = 'Forest_weed_pine', layer = 'e2rTurfPine', share = .8},
  {source = 'floor', src = 'fern1', name = 'fern1_pine', layer = 'e2rTurfPine', share = .4},
  -- Standing still: the layers a level's own vegetation is laid in, one over another.
  -- the lawn: flowers, daisies and buttercups, seeded grass heads, a clump of coarse weeds
  {source = 'hirochi2', src = 'flowers_01', layer = 'e2rTurfGrass', share = 1.6, still = true},
  {source = 'eca', src = 'Daisies', layer = 'e2rTurfGrass', share = 1.2, still = true},
  {source = 'eca2', src = 'buttercups_close', layer = 'e2rTurfGrass', share = 1, still = true},
  {source = 'eca', src = 'long_grass_clump_close_03', layer = 'e2rTurfGrass', share = .7, still = true},
  {source = 'hirochi', src = 'medium_grass_close', layer = 'e2rTurfGrass', share = 1.2, still = true},
  -- the lush hollows: tall wet plants, more long grass, buttercups
  {source = 'wet', src = 'wet_weed_01', layer = 'e2rTurfLush', share = .16, still = true},
  {source = 'eca2', src = 'buttercups_close', name = 'buttercups_lush', layer = 'e2rTurfLush', share = 1.4, still = true},
  {source = 'hirochi', src = 'medium_grass_close', name = 'medium_grass_lush', layer = 'e2rTurfLush', share = 2, still = true},
  -- dry ground: seeded heads and a flower
  {source = 'eca', src = 'long_grass_clump_close_03', name = 'seeded_dry', layer = 'e2rTurfDry', share = .5, still = true},
  {source = 'hirochi2', src = 'flowers_01', name = 'flowers_dry', layer = 'e2rTurfDry', share = .7, still = true},
  -- the broadleaf floor: its flowers, nettles in drifts, the forest's second herb, grass in the light
  {source = 'floor', src = 'Purple_flowers', layer = 'e2rTurfForest', share = .9, still = true},
  {source = 'nettles', src = 'Nettles_01', layer = 'e2rTurfForest', share = .3, still = true},
  {source = 'forest', src = 'Weed2', layer = 'e2rTurfForest', share = .5, still = true},
  {source = 'hirochi', src = 'long_grass_distant', name = 'long_grass_forest', layer = 'e2rTurfForest', share = .25, still = true,
    fields = M.LONG},
  -- the needle floor: the forest's herb, flowers at the paths, grass tufts
  {source = 'forest', src = 'Weed2', name = 'Weed2_pine', layer = 'e2rTurfPine', share = .6, still = true},
  {source = 'floor', src = 'Purple_flowers', name = 'Purple_flowers_pine', layer = 'e2rTurfPine', share = .35, still = true},
  {source = 'hirochi', src = 'small_grass_close', name = 'small_grass_pine', layer = 'e2rTurfPine', share = .3, still = true},
}
-- The same layers in the plants of other climates (22.11, the user: the layers that come at low
-- speed are fine, and the same in every country). A set is a list as M.DEFS is; the place of the
-- car names it (M.setOf: the climate group of biome.lua, the oceanic and the humid subtropical
-- kinds of the temperate one apart), and M.setPlace puts it in force: the covers are made again.
-- M.DEFS itself is the temperate continent's (Ukraine, the Midwest, Ontario), as before.
-- Stock counts differ by level, and the shares are over them.
local function D(source, src, layer, share, more)
  local d = {source = source, src = src, layer = layer, share = share}
  for k, v in pairs(more or {}) do d[k] = v end
  return d
end
local G, LU, DR, CR, FO, PI = 'e2rTurfGrass', 'e2rTurfLush', 'e2rTurfDry', 'e2rTurfCrop', 'e2rTurfForest', 'e2rTurfPine'
local STILL = {still = true}
local function S(name) return {still = true, name = name} end
local function N(name) return {name = name} end
local function LONG(name, still) return {name = name, still = still, fields = M.LONG} end
local CROP = D('wcusa', 'grass_dry_1', CR, 3, N('grass_dry_1_crop'))
M.SETS = {
  temperate = M.DEFS,
  -- The oceanic west (Britain, the Low Countries, New Zealand): a short green sward with daisies
  -- and buttercups in it at any speed, bluebells under the trees. Its dry ground is a moor's acid
  -- grass, green in summer (17.12, the recipe of photo 07): at grass_dry_1 .9 and seeded heads .6
  -- Glen Coe's slope stood in sheaves of straw and white heads the photo does not have.
  atlantic = {
    D('hirochi', 'small_grass_close', G, 2.1), D('hirochi', 'long_grass_distant', G, .7, LONG()),
    D('eca2', 'buttercups_distant', G, .3),
    D('hirochi', 'small_grass_close', LU, 1.3, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, 2, LONG('long_grass_distant_lush')),
    D('hirochi', 'small_grass_close', DR, 1.6, N('small_grass_close_dry')), D('wcusa', 'grass_dry_1', DR, .3),
    D('hirochi', 'long_grass_distant', DR, .6, LONG('long_grass_distant_dry')),
    CROP,
    D('floor', 'fern1', FO, 1.7), D('floor', 'Forest_weed', FO, 1.2),
    D('floor', 'Forest_weed', PI, .9, N('Forest_weed_pine')), D('floor', 'fern1', PI, .7, N('fern1_pine')),
    D('eca', 'Daisies', G, 1.8, STILL), D('cliff', 'Buttercup1', G, .7, STILL), D('cliff', 'Daisies', G, .9, S('Daisies_cliff')),
    D('eca', 'long_grass_clump_close_03', G, .5, STILL), D('hirochi', 'medium_grass_close', G, 1, STILL),
    D('wet', 'wet_weed_01', LU, .2, STILL), D('eca2', 'buttercups_close', LU, 1.8, S('buttercups_lush')),
    D('hirochi', 'medium_grass_close', LU, 2, S('medium_grass_lush')),
    D('eca', 'long_grass_clump_close_03', DR, .2, S('seeded_dry')),
    D('floor', 'Purple_flowers', FO, 1.4, STILL), D('nettles', 'Nettles_01', FO, .25, STILL), D('forest', 'Weed2', FO, .5, STILL),
    D('forest', 'Weed2', PI, .6, S('Weed2_pine')), D('floor', 'Purple_flowers', PI, .5, S('Purple_flowers_pine')),
  },
  -- The humid subtropics (the American South, southern Japan, eastern China): coarse tall
  -- grass and weeds, broad leaves under the trees.
  subtropic = {
    D('hirochi', 'small_grass_close', G, 1.4), D('hirochi', 'long_grass_distant', G, 1.5, LONG()),
    D('wcusa', 'weed3', G, .5),
    D('hirochi', 'small_grass_close', LU, 1, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, 2.2, LONG('long_grass_distant_lush')),
    D('hirochi', 'small_grass_close', DR, .75, N('small_grass_close_dry')), D('wcusa', 'grass_dry_1', DR, 1.8),
    D('italy2', 'long_dry_grass_distant', DR, .5),
    CROP,
    D('floor', 'fern1', FO, 1.6), D('floor', 'Forest_weed', FO, 1),
    D('floor', 'Forest_weed', PI, .8, N('Forest_weed_pine')), D('wcusa', 'forest_grass', PI, 6),
    D('jungle', 'Road_edges_grass', G, .2, STILL), D('eca', 'long_grass_clump_close_03', G, .9, STILL),
    D('hirochi', 'medium_grass_close', G, 1.5, STILL), D('island', 'white flowers', G, 2, STILL),
    D('jungle', 'Tall_grasses', LU, .12, STILL), D('wet', 'wet_weed_01', LU, .2, STILL),
    D('jungle', 'Road_edges_plants', LU, .2, STILL),
    D('eca', 'long_grass_clump_close_03', DR, .6, S('seeded_dry')),
    D('jungle', 'Forest_bushes', FO, .2, STILL), D('forest', 'Weed2', FO, .5, STILL), D('nettles', 'Nettles_01', FO, .3, STILL),
    D('forest', 'Weed2', PI, .6, S('Weed2_pine')), D('floor', 'fern1', PI, .5, S('fern1_pine')),
  },
  -- The taiga and the tundra's edge: a thin sward, sedge in the wet, herbs and ferns on moss.
  taiga = {
    D('hirochi', 'small_grass_close', G, 1.2), D('cliff', 'weed1', G, .5), D('cliff', 'grass_dry_7', G, .2),
    D('hirochi', 'small_grass_close', LU, 1.1, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, 1.5, LONG('long_grass_distant_lush')),
    D('hirochi', 'small_grass_close', DR, .6, N('small_grass_close_dry')), D('wcusa', 'grass_dry_1', DR, 1.2),
    D('cliff', 'grass_dry_7', DR, .3, N('grass_dry_7_dry')),
    CROP,
    D('floor', 'Forest_weed', FO, 1.5), D('floor', 'fern1', FO, 1),
    D('floor', 'Forest_weed', PI, 1.1, N('Forest_weed_pine')), D('floor', 'fern1', PI, .6, N('fern1_pine')),
    D('cliff', 'Buttercup1', G, .5, STILL), D('eca', 'Daisies', G, .5, STILL), D('utah', 'Grass_green', G, .04, STILL),
    D('hirochi', 'medium_grass_close', G, .7, STILL),
    D('wet', 'wet_weed_01', LU, .3, STILL), D('hirochi', 'medium_grass_close', LU, 1.4, S('medium_grass_lush')),
    D('eca', 'long_grass_clump_close_03', DR, .5, S('seeded_dry')),
    D('forest', 'Weed2', FO, .9, STILL), D('floor', 'Purple_flowers', FO, .4, STILL), D('cliff', 'weed2', FO, .15, STILL),
    D('forest', 'Weed2', PI, .9, S('Weed2_pine')), D('cliff', 'weed2', PI, .15, S('weed2_pine')),
    D('hirochi', 'small_grass_close', PI, .3, S('small_grass_pine')),
  },
  -- The steppe: feather grass and dry bunches with a few flowers; green only where it is watered.
  steppe = {
    D('hirochi', 'small_grass_close', G, 1.2), D('italy', 'small_grass_dry_close', G, 3),
    D('italy2', 'long_dry_grass_distant', G, .4, N('long_dry_grass_distant_grass')),
    D('hirochi', 'small_grass_close', LU, 1, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, 1.3, LONG('long_grass_distant_lush')),
    D('italy2', 'long_dry_grass_distant', DR, .9), D('italy3', 'small_grass_dry_close_02', DR, .6),
    D('wcusa', 'grass_dry_1', DR, .9),
    CROP,
    D('floor', 'Forest_weed', FO, 1), D('italyFloor', 'shrub_grass_02', FO, 1),
    D('floor', 'Forest_weed', PI, .6, N('Forest_weed_pine')), D('wcusa', 'forest_grass', PI, 6),
    D('italy', 'flowers', G, 1.2, STILL), D('italy2', 'medium_grass_dry_close', G, .8, STILL),
    D('hirochi', 'medium_grass_close', LU, 1, S('medium_grass_lush')), D('wet', 'wet_weed_01', LU, .1, STILL),
    D('italy4', 'long_dry_grass', DR, 1, STILL), D('italy4', 'shrub_grass', DR, .8, STILL), D('italy3', 'weed_03', DR, 1.2, STILL),
    D('italy2', 'flowers_03', DR, 1.5, STILL), D('utah', 'Grass_green', DR, .04, STILL),
    D('nettles', 'Nettles_01', FO, .2, STILL), D('italyFloor', 'weed_04', FO, .5, STILL), D('forest', 'Weed2', FO, .3, STILL),
    D('hirochi', 'small_grass_close', PI, .3, S('small_grass_pine')),
  },
  -- The American dry steppe (the Great Basin, the Colorado Plateau, the high plains): sagebrush
  -- and dry bunches over bare ground, no flowers in drifts (Reno's hills stood with the
  -- steppe's red poppies, 5.12); green only where it is watered.
  basin = {
    D('hirochi', 'small_grass_close', G, 1.2), D('italy', 'small_grass_dry_close', G, 3),
    D('italy2', 'long_dry_grass_distant', G, .4, N('long_dry_grass_distant_grass')),
    D('hirochi', 'small_grass_close', LU, 1, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, 1.3, LONG('long_grass_distant_lush')),
    D('wcusa', 'grass_dry_1', DR, .7), D('utah', 'Dry_grass_clump', DR, .3), D('utah', 'grey_bush', DR, .3),
    D('valley', 'dirt_bush_dry', DR, .4),
    CROP,
    D('floor', 'Forest_weed', FO, .6), D('italyFloor', 'shrub_grass_02', FO, .8),
    D('wcusa', 'forest_grass', PI, 6), D('utah', 'Weed', PI, .08, N('Weed_pine')),
    D('italy2', 'medium_grass_dry_close', G, .8, STILL),
    D('hirochi', 'medium_grass_close', LU, 1, S('medium_grass_lush')), D('wet', 'wet_weed_01', LU, .1, STILL),
    D('italy4', 'long_dry_grass', DR, .8, STILL), D('valley', 'dirt_plant_dry', DR, .3, STILL),
    D('utah', 'plants', DR, .2, STILL), D('utah', 'pebbles', DR, .15, STILL),
    D('italyFloor', 'weed_04', FO, .5, STILL),
  },
  -- The Mediterranean: dry and green grass together, flowers in drifts, low shrubs on the slopes.
  mediterranean = {
    D('italy', 'small_grass_green_close', G, 1.2), D('italy', 'small_grass_dry_close', G, 3),
    D('italy', 'long_grass_green_distant', G, .5, LONG()),
    D('italy', 'small_grass_green_close', LU, 1.6, N('small_grass_green_lush')),
    D('italy', 'long_grass_green_distant', LU, 1.2, LONG('long_grass_green_lush')),
    D('italy2', 'long_dry_grass_distant', DR, 1), D('italy3', 'small_grass_dry_close_02', DR, .7),
    CROP,
    D('italyFloor', 'small_grass_green_close_03', FO, .8), D('italyFloor', 'shrub_grass_02', FO, 1),
    D('italyFloor', 'weed_04', PI, .6), D('wcusa', 'forest_grass', PI, 6),
    D('italy', 'flowers', G, 1.6, STILL), D('italy4', 'flowers_02', G, 1.2, STILL),
    D('italy2', 'medium_grass_dry_close', G, .8, STILL), D('italy3', 'weed_03', G, 1, STILL),
    D('italy', 'flowers', LU, 1.5, S('flowers_lush')), D('hirochi', 'medium_grass_close', LU, 1.2, S('medium_grass_lush')),
    D('italy3', 'shrubs', DR, .08, STILL), D('italy4', 'shrub_grass', DR, 1, STILL), D('italy4', 'long_dry_grass', DR, 1, STILL),
    D('italyDusty', 'flowers_04', DR, .8, STILL),
    D('italyFloor', 'shrubs_02', FO, 1, STILL), D('floor', 'fern1', FO, .4, STILL),
    D('italyFloor', 'shrub_grass_02', PI, .8, S('shrub_grass_pine')), D('italyFloor', 'shrubs_02', PI, .5, S('shrubs_pine')),
  },
  -- The Pacific's dry summer (California, central Chile): mown gold, weeds, sage scrub.
  pacific = {
    D('wcusa', 'mown_grass_dry', G, .35), D('hirochi', 'small_grass_close', G, .8), D('wcusa', 'weed3', G, .8),
    D('hirochi', 'small_grass_close', LU, 1.2, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, 1.4, LONG('long_grass_distant_lush')),
    D('wcusa', 'grass_dry_1', DR, 1.8), D('wcusa', 'weed1', DR, .2),
    CROP,
    D('wcusa', 'forest_grass', FO, 8), D('wcusa', 'grass_dry_1', FO, .6, N('grass_dry_1_wood')),
    D('wcusa', 'forest_grass', PI, 6, N('forest_grass_pine')), D('floor', 'Forest_weed', PI, .5, N('Forest_weed_pine')),
    D('wcusa', 'weed1', G, .15, S('weed1_lawn')), D('hirochi2', 'flowers_01', G, .8, STILL), D('island', 'white flowers', G, 2, STILL),
    D('hirochi', 'medium_grass_close', LU, 1.4, S('medium_grass_lush')), D('wet', 'wet_weed_01', LU, .1, STILL),
    D('wcusa', 'grass_dry_2', DR, 1.5, STILL), D('wcusa', 'shrubs_near', DR, .12, STILL), D('wcusa', 'weed2', DR, .6, STILL),
    D('wcusa', 'shrubs_near', FO, .1, S('shrubs_wood')), D('wcusa', 'weed2', FO, .8, S('weed2_wood')), D('floor', 'fern1', FO, .3, STILL),
    D('wcusa', 'shrubs_near', PI, .06, S('shrubs_pine')),
  },
  -- A desert: a dry bunch every few metres, dead and grey brush, pebbles; a lawn only where it
  -- is watered.
  desert = {
    D('italy', 'small_grass_dry_close', G, 3), D('hirochi', 'small_grass_close', G, .6),
    D('italy2', 'long_dry_grass_distant', G, .3, N('long_dry_grass_distant_grass')),
    D('hirochi', 'small_grass_close', LU, 1, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, .8, LONG('long_grass_distant_lush')),
    D('valley', 'dirt_grass_dry', DR, .12), D('utah', 'Dry_grass_clump', DR, .12),
    CROP,
    D('floor', 'Forest_weed', FO, .5), D('utah', 'Weed', FO, .1),
    D('wcusa', 'forest_grass', PI, 4), D('utah', 'Weed', PI, .08, N('Weed_pine')),
    D('italy2', 'medium_grass_dry_close', G, .6, STILL),
    D('hirochi', 'medium_grass_close', LU, .8, S('medium_grass_lush')),
    D('valley', 'dirt_bush_dry', DR, .5, STILL), D('valley', 'dirt_bush_dead', DR, .6, STILL), D('utah', 'grey_bush', DR, .05, STILL),
    D('utah', 'plants', DR, .2, STILL), D('utah', 'pebbles', DR, .2, STILL), D('valley', 'dirt_plant_dry', DR, .3, STILL),
  },
  -- A savanna: dry short grass, tall dry bunches, low brush and a Spanish bayonet now and then.
  savanna = {
    D('island', 'small_grass_close', G, 1.5), D('island', 'small_grass_distant', G, .5), D('island', 'long_grass_01', G, .4),
    D('hirochi', 'small_grass_close', LU, 1.2, N('small_grass_close_lush')),
    D('hirochi', 'long_grass_distant', LU, 1.6, LONG('long_grass_distant_lush')),
    D('island', 'small_grass_distant', DR, .8, N('small_grass_distant_dry')), D('island', 'weed_02', DR, .25),
    CROP,
    D('island', 'weed_01', FO, .3), D('island', 'bush_close', FO, .15),
    D('wcusa', 'forest_grass', PI, 4), D('floor', 'Forest_weed', PI, .5, N('Forest_weed_pine')),
    D('island', 'weed_01', G, .3, S('weed_01_lawn')), D('island', 'white flowers', G, 2, STILL),
    D('island', 'medium_grass_close', G, 1, STILL), D('island', 'bush_close', G, .1, S('bush_lawn')),
    D('jungle', 'Tall_grasses', LU, .1, STILL), D('hirochi', 'medium_grass_close', LU, 1.2, S('medium_grass_lush')),
    D('island', 'bush_close', DR, .12, S('bush_dry')), D('island', 'spanish_bayonet', DR, .5, STILL),
    D('island', 'long_grass_01', DR, .5, S('long_grass_dry')), D('valley', 'dirt_bush_dead', DR, .3, STILL),
    D('jungle', 'Forest_bushes', FO, .1, STILL), D('jungle', 'Tall_grasses2', FO, .08, STILL),
  },
  -- The wet tropics: broad leaves, tall grasses and brush wherever nothing is paved.
  tropics = {
    D('jungle', 'small_grass_close', G, 3), D('jungle', 'small_grass_distant', G, .7),
    D('jungle', 'long_grass_distant', G, .8, LONG()),
    D('jungle', 'long_grass_distant', LU, 1.2, LONG('long_grass_distant_lush')), D('jungle', 'Tall_grasses', LU, .15),
    D('hirochi', 'small_grass_close', DR, .75, N('small_grass_close_dry')), D('wcusa', 'grass_dry_1', DR, 1.2),
    D('jungle', 'small_grass_distant', DR, .5, N('small_grass_distant_dry')),
    CROP,
    D('jungle', 'forest_plants', FO, .35), D('jungle', 'Forest_bushes', FO, .3),
    D('jungle', 'forest_plants', PI, .2, N('forest_plants_pine')), D('floor', 'Forest_weed', PI, .6, N('Forest_weed_pine')),
    D('jungle', 'Road_edges_grass', G, .25, STILL), D('jungle', 'Road_edges_plants', G, .25, STILL),
    D('jungle', 'medium_grass_close', G, 1, STILL), D('jungle', 'Beach_grass', G, .15, STILL),
    D('jungle', 'Tall_grasses2', LU, .2, STILL), D('jungle', 'Road_edges_plants', LU, .3, S('edges_lush')),
    D('wet', 'wet_weed_01', LU, .15, STILL),
    D('jungle', 'Beach_grass', DR, .2, S('Beach_grass_dry')),
    D('jungle', 'Forest_bushes2', FO, .8, STILL), D('jungle', 'Tall_grasses', FO, .25, S('Tall_grasses_wood')),
    D('jungle', 'Tall_grasses2', FO, .25, S('Tall_grasses2_wood')), D('floor', 'fern1', FO, 1, STILL),
    D('jungle', 'Forest_bushes', PI, .15, S('Forest_bushes_pine')),
  },
}
-- The roadside (e2rTurfVerge): short trodden grass at any speed; slow enough to look, its
-- weeds: daisies, dandelion yellow, seeded heads, a nettle. The dry lands' is dry.
M.VERGE = {
  -- (look-hatne2: the short grass alone left the first two metres a flat sheet with a tuft here
  -- and there, seen along the road; the medium grass stands over the square's lean)
  green = {D('hirochi', 'small_grass_close', 'e2rTurfVerge', 3, N('small_grass_verge')),
    D('hirochi', 'medium_grass_close', 'e2rTurfVerge', 1.1, N('medium_grass_verge')),
    D('eca', 'Daisies', 'e2rTurfVerge', .9, S('Daisies_verge')), D('hirochi2', 'flowers_01', 'e2rTurfVerge', 1.1, S('flowers_verge')),
    D('eca', 'long_grass_clump_close_03', 'e2rTurfVerge', .35, S('seeded_verge')),
    D('nettles', 'Nettles_01', 'e2rTurfVerge', .1, S('nettles_verge'))},
  dry = {D('italy', 'small_grass_dry_close', 'e2rTurfVerge', 4, N('small_dry_verge')),
    D('italy2', 'medium_grass_dry_close', 'e2rTurfVerge', .8, N('medium_dry_verge')),
    D('hirochi', 'small_grass_close', 'e2rTurfVerge', .8, N('small_grass_verge')),
    D('italy3', 'weed_03', 'e2rTurfVerge', 1, S('weed_verge')), D('italy2', 'flowers_03', 'e2rTurfVerge', 1.2, S('flowers_verge'))},
  drySets = {steppe = true, basin = true, mediterranean = true, pacific = true, desert = true, savanna = true},
}
for name, defs in pairs(M.SETS) do
  for _, d in ipairs(M.VERGE.drySets[name] and M.VERGE.dry or M.VERGE.green) do defs[#defs + 1] = d end
end
-- A town's mown lawn (e2rTurfTown, 19.12, Pryluzhna's courtyards): short dense grass at any speed,
-- a daisy here and there; no flowers in drifts, no long clumps. Its trodden earth (e2rTurfTrod): a
-- broken blade or two, to a standing car (it is a bare layer). The same in every climate: a lawn in
-- a town is watered or it is not one.
-- (the stock's 0.6-1.2 m type stood in rows of tall clumps over the mown lawn, eyeI 19.12)
M.TOWN = {D('hirochi', 'small_grass_close', 'e2rTurfTown', 5, {name = 'small_grass_town', short = .35}),
  D('hirochi', 'medium_grass_close', 'e2rTurfTown', .15, N('medium_grass_town')),
  D('eca', 'Daisies', 'e2rTurfTown', .2, S('Daisies_town')),
  D('hirochi', 'small_grass_close', 'e2rTurfTrod', .12, S('small_grass_trod'))}
for _, defs in pairs(M.SETS) do
  for _, d in ipairs(M.TOWN) do defs[#defs + 1] = d end
end
-- Stones on the bare layers (15.12, the small end of groundkit.lua's pieces). A level's rocky
-- ground is not a picture of stones: Johnson Valley, the Cliff and Snowy Mountain lay the same five
-- definitions of `Ground_cover_rocks` over theirs, pebbles to fist-sized stones of 0.1-0.5 m, up
-- to 122 000 within 70 m, placed and culled by the engine. Here they lie on our scree, rocky
-- ground, rock and worn ground in every climate; the shares are over the level's own counts. Only
-- with the land's ready-made pieces on (M.stonesOn), and never on a planet without the layers.
M.SOURCES.stones = {materials = '/levels/johnson_valley/art/shapes/rocks/main.materials.json',
  items = '/levels/johnson_valley/main/MissionGroup/level_object/vegetation/Ground_cover_rocks/items.level.json'}
M.STONES = {
  D('stones', 'dirt_rocky', 'e2rTurfScree', 1, {name = 'stones_scree', stones = true}),
  D('stones', 'dirt_rocky_large', 'e2rTurfScree', 1, {name = 'stones_scree_large', stones = true}),
  D('stones', 'rockydirt', 'e2rTurfRocky', 1, {name = 'stones_rocky', stones = true}),
  D('stones', 'dirt_loose_dusty', 'e2rTurfRock', 1, {name = 'stones_rock', stones = true}),
  D('stones', 'Dirt', 'e2rTurfWorn', 1, {name = 'stones_worn', stones = true}),
  D('stones', 'Dirt', 'e2rTurfTrod', .6, {name = 'stones_trod', stones = true}),
}
for _, defs in pairs(M.SETS) do
  for _, d in ipairs(M.STONES) do defs[#defs + 1] = d end
end
-- whether the stones are wanted: groundkit.lua's switch, asked once (nil: not asked yet)
function M.stonesOn()
  if M.stones == nil then
    local ok, kit = pcall(require, 'ge/extensions/e2r/groundkit')
    M.stones = ok and type(kit) == 'table' and type(kit.wanted) == 'function' and kit.wanted() and true or false
  end
  return M.stones
end

-- climate group (biome.lua) -> set; the temperate group by its class (14 Cfa humid subtropical,
-- 15 and 16 Cfb and Cfc oceanic), the Mediterranean by its ocean
M.GROUP_SET = {rainforest = 'tropics', savanna = 'savanna', desert = 'desert', steppe = 'steppe', boreal = 'taiga',
  tundra = 'taiga', ice = 'taiga'}
-- Pure: the set of a place (biome.lua's {group, class, west}); no place: the temperate continent's
function M.setOf(place)
  if type(place) ~= 'table' then return 'temperate' end
  local g = place.group
  if g == 'mediterranean' then return place.west and 'pacific' or 'mediterranean' end
  if g == 'steppe' and place.west then return 'basin' end
  if g == 'temperate' or g == nil then
    if place.class == 14 then return 'subtropic' end
    if place.class == 15 or place.class == 16 then return 'atlantic' end
    return 'temperate'
  end
  return M.GROUP_SET[g] or 'temperate'
end

-- The grass's colour. The stock lawn materials are a racing circuit's watered green; over land
-- whose sheet is the colour the place has from above (fast_tone.SATELLITE: 91 91 63 round Kyiv)
-- the blades stood as a second, louder green (own-01: the lawn read 70 125 35 in the sun). The
-- common and the lush grass are drawn in copies of their materials with the base colour factor
-- multiplied by M.TINT, about half of the way from the stock green to the picture's olive: less
-- green, more red and blue. Flowers, ferns and the dry grass keep their materials.
M.TINT = {1.08, .89, 1.26}
M.TINTED = {m_grass_green_short_01 = true, m_grass_green_long_01 = true}
-- (not a town's mown lawn: Pryluzhna's courtyard lawns are the watered green of the stock blades
-- in the photos, 19.12; tinted, they read as a straw meadow at noon, and by the tint of 21.12 as
-- teal blades round the camera)
M.TINT_LAYERS = {e2rTurfGrass = true, e2rTurfLush = true, e2rTurfVerge = true}

-- Pure: the copy of a stock material definition `m` under `name` with its colour factor tinted.
function M.tinted(m, name, tint)
  local c = {}
  for k, v in pairs(m) do c[k] = v end
  c.name, c.mapTo, c.persistentId = name, name, nil
  c.Stages = {}
  for i, stage in ipairs(m.Stages or {}) do
    local st = {}
    for k, v in pairs(stage) do st[k] = v end
    c.Stages[i] = st
  end
  local st = c.Stages[1]
  if st then
    local f = type(st.baseColorFactor) == 'table' and st.baseColorFactor or {1, 1, 1, 1}
    st.baseColorFactor = {(f[1] or 1) * tint[1], (f[2] or 1) * tint[2], (f[3] or 1) * tint[3], f[4] or 1}
  end
  return c
end

M.PREFIX = 'e2rTurfGC_'
-- CPU placement: GPU-placed cells draw a frame later and read a layer copy the hidden block never
-- refreshes (BeamNG.Earth). The old CPU placement (useNewPlacement 0, 28.11): the same look
-- (out/perf probe-p4f m7_1/m7_2), and a flush of the moved block ~100-200 ms of Render against
-- the new placement's 350-415 (p_turf7, p_turf9).
M.PLACEMENT = {{'useNewPlacement', '0'}, {'useNewPlacementGpu', '0'}}

local ffi
do
  local ok, lib = pcall(require, 'ffi')
  if ok and type(lib) == 'table' then ffi = lib end
end

local floor, min, max = math.floor, math.min, math.max
local tiles = {}        -- tile -> {patches}
local count = 0         -- patches held
local revision = 0      -- bumped when the patches change
local pending = {}      -- NEAR_CELL squares that got lawn since the block was last gathered
local block             -- the block in the game: {x0, y0, seq, revision, file}
local work              -- the next block being gathered (a coroutine)
local patch             -- an in-place patch being put in: {chunks, i, heights, layers, n}
local covers = {}       -- GroundCover object names made
local coverSet = {}     -- name -> true
local defsCache, loadedMaterials = {}, {}
local stats = {moves = 0, patches = 0, squares = 0, ms = 0, error = nil}
-- What took the grass away or grew it again, and when (the report's turf.events and turf.eventLog:
-- kind@clock/km/h): a flush regrows every cell, a set's covers made again too, a chunk's updateGrid
-- its own cells (turf.nearGrid: those within NEAR_GRID m of the car, where it shows).
M.NEAR_GRID = 150
-- (a move's chunk that changed within NEAR_GRID m of the car: why, turf.moveWhy)
function M.diag(x, y, px, py, why)
  if (x - px) ^ 2 + (y - py) ^ 2 > M.NEAR_GRID ^ 2 then return end
  local w = why:match('^%a+') or why
  stats.moveWhy = stats.moveWhy or {}
  stats.moveWhy[w] = (stats.moveWhy[w] or 0) + 1
  stats.moveWhyLog = stats.moveWhyLog or {}
  if #stats.moveWhyLog < 60 then
    stats.moveWhyLog[#stats.moveWhyLog + 1] = string.format('%s %.0f,%.0f d%.0f', why, x, y, math.sqrt((x - px) ^ 2 + (y - py) ^ 2))
  end
end
local function note(kind)
  stats.events = stats.events or {}
  stats.events[kind] = (stats.events[kind] or 0) + 1
  stats.eventLog = stats.eventLog or {}
  if #stats.eventLog < 80 then
    stats.eventLog[#stats.eventLog + 1] = string.format('%s@%.1f/%.0f', kind, M.now or 0, (M.speed or 0) * 3.6)
  end
end
M.stats = stats
function M.dbgBlock() return block end

-- the layer (0-based index into M.LAYERS) of a lawn sample's flags (generator.lua lawnCarpet:
-- 16 a lush hollow, 32 thin on dry ground, 64 ripe wheat, 128 a field's rows)
function M.layerOf(flags)
  -- a town's grounds (generator.lua VEG.townGround: 524288 its mown lawn, 1048576 its trodden
  -- earth; a planet without these layers: the roadside's short grass and the worn ground)
  if flags >= 524288 then
    if M.townLayers ~= false then return flags >= 1048576 and 15 or 14 end
    if flags >= 1048576 then return M.bareLayers == false and 0 or 13 end
    return M.vergeLayer == false and 1 or 7
  end
  -- bare ground by its kind (generator.lua VEG.fine.flags): worn, scree, mud, sand (a planet
  -- without these layers: scree is rocky ground, the rest the plain bare ground)
  if flags >= 32768 then
    if M.bareLayers == false then return (flags >= 131072 and flags < 262144 and M.rockLayers ~= false) and 9 or 0 end
    if flags >= 262144 then return 13 end
    if flags >= 131072 then return 12 end
    if flags >= 65536 then return 11 end
    return 10
  end
  -- a bare slope: rocky ground, rock (0: the planet has no such layers yet)
  if flags >= 16384 then return M.rockLayers == false and 0 or 9 end
  if flags >= 8192 then return M.rockLayers == false and 0 or 8 end
  -- the bare ground of a block that is the land itself (M.GROUND)
  if flags >= 4096 then return 0 end
  -- the roadside (0: the planet has no such layer yet, the common lawn then)
  if flags >= 2048 then return M.vergeLayer == false and 1 or 7 end
  -- a wood's floor: under conifers, under broadleaves (0: the planet has no such layers yet)
  if flags >= 512 then return M.woodLayers == false and 0 or (flags >= 1024 and 6 or 5) end
  -- a field's rows, closed over by late summer: the mown lawn's even green. In the lush hollow's
  -- layer a field of soya or potatoes was a meadow, with buttercups and reed-mace in it
  if flags >= 128 then return M.townLayers == false and 2 or 14 end
  if floor(flags / 64) % 2 == 1 then return 4 end
  if floor(flags / 32) % 2 == 1 then return 3 end
  if floor(flags / 16) % 2 == 1 then return 2 end
  return 1
end

-- A tile's lawn patch arrives (detail.lua add). True: the turf has it, no tufts are made.
function M.take(tile, patch)
  if not M.active() then return false end
  local list = tiles[tile]
  if not list then list = {}; tiles[tile] = list end
  list[#list + 1] = patch
  count, revision = count + 1, revision + 1
  pending[floor(patch.x / M.NEAR_CELL) * 65536 + floor(patch.y / M.NEAR_CELL)] = true
  return true
end

-- lawn that is not in the block yet lies within NEAR of (x, y)
function M.freshNear(x, y)
  -- (the land itself: anywhere in the block)
  if M.GROUND then return next(pending) ~= nil end
  local c, r = M.NEAR_CELL, M.NEAR
  for cx = floor((x - r) / c), floor((x + r) / c) do
    for cy = floor((y - r) / c), floor((y + r) / c) do
      if pending[cx * 65536 + cy] then return true end
    end
  end
  return false
end

function M.remove(tile)
  local list = tiles[tile]
  if not list then return end
  tiles[tile] = nil
  count, revision = count - #list, revision + 1
end

-- --- the land itself, second round (2.12) -----------------------------------------------------
-- The block that is the land (M.GROUND) rode the lawn's patches, which come with a tile's grass
-- layer, the last of its three: a fast car never waits for it (tileworker.lua park), so tiles had
-- their roads and no land, and the far ground over them was gone at the road ("the ground is
-- transparent or not there at all", the user, 2.12). Now a near tile's grid of the block's own
-- samples (generator.lua VEG.groundGrid: heights, layers, the fine relief in them) comes right
-- after its road and is taken whole (M.takeGround), and the tile's lattice land, which comes with
-- the road, stands until the block in the game has all of the tile's samples (M.holds: world.lua
-- hides the lattice land then, LIMIT.landStep). Where a tile the block holds meets ground it does
-- not hold (the lattice land is drawn there, with no fine relief), the relief fades out over FADE
-- m, and the row past the tile's edge lies SKIRT m under it: the block's wall down to its floor
-- stays under the lattice land beside it.
-- (red rocks 18.12) Past that row the block went down to its floor (DEEP m under its lowest land)
-- within one square. The engine draws a far part of its block with every 8th, 16th, 32nd sample,
-- by the error on the screen, and such a square across the edge leant from the land to the floor:
-- past a kilometre the edge sank metres under the ground beside it, and a dark seam with the sky
-- in it ran along every open edge on a slope (West Mitten's plinth, Zion's walls; gone at a 6
-- degree view of the same spot, where the engine draws every sample). APRON: `rows` squares past
-- an open edge go on from it, `drop` m a square lower each, and down with the land where it falls
-- away (never up: a rise beside stays over them), then the floor: under the land beside, and a
-- far square across the edge now leans a metre or so, not to the floor. (B15m, a morning sky: the
-- engine's squares that straddle the edge still sagged to the first row, SKIRT m under it, and a
-- dashed light line ran along the edge: SKIRT .5 -> .1.)
local land = {grids = {}, count = 0}
M.heldRevision = 0     -- bumped when the tiles the block holds change
M.FADE, M.SKIRT = 12, .1
M.APRON = {rows = 32, drop = .25}

-- (the report's turf.groundLog: a grid taken, taken again or dropped, how far from the car its
-- middle lies, kind@clock/m)
function M.groundNote(kind, g)
  stats.groundEvents = stats.groundEvents or {}
  stats.groundEvents[kind] = (stats.groundEvents[kind] or 0) + 1
  local q = M.carP
  if not q or not g.x0 then return end
  local half = (g.n - 1) * g.step / 2
  local d = math.sqrt((g.x0 + half - q.x) ^ 2 + (g.y0 + half - q.y) ^ 2)
  stats.groundLog = stats.groundLog or {}
  if #stats.groundLog < 200 then stats.groundLog[#stats.groundLog + 1] = string.format('%s@%.1f/%.0f', kind, M.now or 0, d) end
end
-- A near tile's grid arrives (world.lua, from its road or native.lua REMOTE.ground). True: taken.
function M.takeGround(key, grid)
  if not (M.GROUND and M.active()) or type(grid) ~= 'table' or type(grid.heights) ~= 'string' then return false end
  if grid.step ~= M.SQUARE or not grid.n or #grid.heights ~= grid.n * grid.n * 2 or #grid.layers ~= grid.n * grid.n then
    return false
  end
  if not land.grids[key] then land.count = land.count + 1 end
  M.groundNote(land.grids[key] and 'again' or 'take', grid)
  land.grids[key] = grid
  revision, pending.ground = revision + 1, true
  return true
end

-- The tile leaves the world: its samples leave the block at its next gathering.
function M.removeGround(key)
  local grid = land.grids[key]
  if not grid then return end
  M.groundNote('drop', grid)
  land.grids[key], land.count = nil, land.count - 1
  revision, pending.ground = revision + 1, true
  M.heldRevision = M.heldRevision + 1
end

-- the block in the game has every sample of the tile's grid as it is now
function M.holds(key)
  local grid = land.grids[key]
  return grid ~= nil and block ~= nil and block.held ~= nil and block.held[key] == grid
end
function M.groundCount() return land.count end
local function setHeld(held)
  if not block then return end
  block.held = held or {}
  M.heldRevision = M.heldRevision + 1
end

-- (3.12) The block's samples are rows of strings, not FFI arrays: heights a list of N strings of
-- 2N bytes (u16 little-endian, row 0 south), layers N strings of N bytes, as the .ter file holds
-- them. The game's LuaJIT does not compile an index into an FFI array (42 ns an element, a table's
-- 1-4 ns, string.byte 0.7 ns; earthng/probe/jit_ffi_forms.lua): the land block's gathering was
-- 350 ms of Lua and its diff 170 ms more (earthng/probe/jit_probe.lua), a few ms a frame for 5-20 s
-- after every new tile. A gathering works in plain tables and reads a tile's grid from its strings;
-- a row that did not change is the same string (Lua keeps one copy of equal strings), so a diff
-- skips it with one comparison.
local byte, char, concat = string.byte, string.char, table.concat
local unpackRow = unpack or table.unpack
local tableNew
do
  local ok, f = pcall(require, 'table.new')
  tableNew = ok and type(f) == 'function' and f or function() return {} end
end
M.tableNew = tableNew
-- sample k's height (0 .. 65535) and layer in rows
function M.hAt(rows, k)
  local N = M.N
  local y = floor(k / N)
  local x = k - y * N
  local lo, hi = byte(rows[y + 1], 2 * x + 1, 2 * x + 2)
  return lo + hi * 256
end
-- is the block's square at (x, y) a hole (a tunnel's mouth)?
function M.emptyAt(x, y)
  if not (block and block.layers and block.x0) then return false end
  local cx, cy = floor((x - block.x0) / M.SQUARE), floor((y - block.y0) / M.SQUARE)
  if cx < 0 or cy < 0 or cx >= M.N or cy >= M.N then return false end
  return M.lAt(block.layers, cy * M.N + cx) == M.EMPTY
end
function M.lAt(rows, k)
  local N = M.N
  local y = floor(k / N)
  return byte(rows[y + 1], k - y * N + 1)
end
-- Pure: zs (heights in m, 1-based, BIG where none) and layers (1-based) as rows over base, range
function M.rows(zs, layers, base, range, BIG, pause)
  local N = M.N
  local scale = 65535 / range
  local heights, lrows = {}, {}
  local hb, lb = tableNew(2 * N, 0), tableNew(N, 0)
  for y = 0, N - 1 do
    local row = y * N
    for x = 1, N do
      local z = zs[row + x]
      local q = z < BIG and floor((z - base) * scale + .5) or 0
      hb[2 * x - 1], hb[2 * x] = q % 256, floor(q / 256)
      lb[x] = layers[row + x]
    end
    heights[y + 1], lrows[y + 1] = char(unpackRow(hb, 1, 2 * N)), char(unpackRow(lb, 1, N))
    if pause and y % 32 == 31 then pause() end
  end
  return heights, lrows
end
-- N * N slots of `fill` (1-based) in the scratch table `slot`: one gathering is under way at a time
-- (a new one drops the old coroutine), and a fresh pair of tables was 16 MB of the collector's
-- debt a gathering (t8-turf-rows: frames with the engine's LuaGC 30 -> 74)
local scratch = {}
local function filled(count, fill, pause, slot)
  local t = scratch[slot]
  if not t or (scratch[slot .. 'n'] or 0) < count then
    t = tableNew(count, 0)
    scratch[slot], scratch[slot .. 'n'] = t, count
  end
  for k = 1, count do
    t[k] = fill
    if pause and k % 131072 == 0 then pause() end
  end
  return t
end
-- N * N marks that are not cleared between gatherings: a slot is marked in this one when it holds
-- the number nextMark() gave it
local function marks(count)
  local t = scratch.marks
  if not t or (scratch.marksn or 0) < count then
    t = tableNew(count, 0)
    for k = 1, count do t[k] = 0 end
    scratch.marks, scratch.marksn = t, count
  end
  return t
end
local function nextMark()
  scratch.mark = (scratch.mark or 0) + 1
  return scratch.mark
end

-- Pure: the block at (x0, y0) from the grids that lie wholly in it. Returns what M.gather does,
-- and the tiles held ({key = grid}); nil when no grid lies in it.
function M.gatherGround(x0, y0, pause, keep)
  local N, SQ = M.N, M.SQUARE
  local span = (N - 1) * SQ
  local held, at, any = {}, {}, false
  for key, g in pairs(land.grids) do
    local reach = (g.n - 1) * g.step
    if g.x0 >= x0 and g.y0 >= y0 and g.x0 + reach <= x0 + span and g.y0 + reach <= y0 + span then
      held[key], any = g, true
      at[(floor(g.x0 / g.size + .5) + 32768) * 65536 + floor(g.y0 / g.size + .5) + 32768] = true
    end
  end
  if not any then return nil end
  local BIG = 1e30
  local zs, layers = filled(N * N, BIG, pause, 'z'), filled(N * N, 0, pause, 'l')
  local low, high, squares = BIG, -BIG, 0
  local fadeN = max(1, floor(M.FADE / SQ + .5))
  -- the aprons' samples as pairs (slot, z) in a list kept from one gathering to the next (ns used)
  local skirts, ns = scratch.skirts or {}, 0
  scratch.skirts = skirts
  for _, g in pairs(held) do
    local H, L = g.heights, g.layers
    local R = type(g.relief8) == 'string' and #g.relief8 == g.n * g.n and g.relief8 or nil
    local n, last = g.n, g.n - 1
    local ti, tj = floor(g.x0 / g.size + .5), floor(g.y0 / g.size + .5)
    local function open(di, dj) return not at[(ti + di + 32768) * 65536 + tj + dj + 32768] end
    local W, E, S, NN = open(-1, 0), open(1, 0), open(0, -1), open(0, 1)
    local SW, SE, NW, NE = open(-1, -1), open(1, -1), open(-1, 1), open(1, 1)
    local ox, oy = floor((g.x0 - x0) / SQ + .5), floor((g.y0 - y0) / SQ + .5)
    local scale, unit, hole = g.range / 65535, g.relief or .02, g.hole or 255
    local lut = {}
    for c, flag in ipairs(g.codes) do lut[c - 1] = M.layerOf(flag) end
    for iy = 0, last do
      local fy, row = 1, (oy + iy) * N + ox
      if S and iy < fadeN then fy = iy / fadeN end
      if NN and last - iy < fadeN then fy = min(fy, (last - iy) / fadeN) end
      for ix = 0, last do
        local k = iy * n + ix
        local code = byte(L, k + 1)
        if code ~= hole then
          local f = fy
          if W and ix < fadeN then f = min(f, ix / fadeN) end
          if E and last - ix < fadeN then f = min(f, (last - ix) / fadeN) end
          -- (a corner whose diagonal neighbour is not held: its lattice land touches the corner)
          if f > 0 and (ix < fadeN or last - ix < fadeN) and (iy < fadeN or last - iy < fadeN) then
            if SW then f = min(f, max(ix, iy) / fadeN) end
            if SE then f = min(f, max(last - ix, iy) / fadeN) end
            if NW then f = min(f, max(ix, last - iy) / fadeN) end
            if NE then f = min(f, max(last - ix, last - iy) / fadeN) end
          end
          local z = g.base + (byte(H, 2 * k + 1) + byte(H, 2 * k + 2) * 256) * scale - M.SINK
          if f < 1 and R then
            local r = byte(R, k + 1)
            z = z - (r < 128 and r or r - 256) * unit * (1 - f)
          end
          local b = row + ix + 1
          if z < zs[b] then zs[b] = z end
          if z < low then low = z end
          if z > high then high = z end
          if layers[b] ~= M.EMPTY then layers[b] = lut[code] or 0 end
          squares = squares + 1
        else
          -- a tunnel's mouth: the square is the engine's empty one (M.EMPTY) and its corner stays at
          -- the ground's height. Sunk under the block it was a cliff across the tube to the squares
          -- beside it, the wall of earth a few metres into a tunnel.
          local z = g.base + (byte(H, 2 * k + 1) + byte(H, 2 * k + 2) * 256) * scale - M.SINK
          local b = row + ix + 1
          if z < zs[b] then zs[b] = z end
          if z < low then low = z end
          if z > high then high = z end
          layers[b] = M.EMPTY
        end
      end
      if pause then pause() end
    end
    -- the rows past the open edges (their corners too), under the edge's own heights (its relief
    -- out, as the edge is drawn), on down with the land's fall across the edge (APRON)
    local A = M.APRON
    local function plain(k)
      local z = g.base + (byte(H, 2 * k + 1) + byte(H, 2 * k + 2) * 256) * scale - M.SINK
      if R then
        local r = byte(R, k + 1)
        z = z - (r < 128 and r or r - 256) * unit
      end
      return z
    end
    local function skirt(ex, ey, dx, dy)
      local k = ey * n + ex
      if byte(L, k + 1) == hole then return end
      local z0, fall = plain(k), 0
      local ix, iy = ex - dx, ey - dy
      if ix >= 0 and iy >= 0 and ix <= last and iy <= last and byte(L, iy * n + ix + 1) ~= hole then
        fall = min(0, z0 - plain(iy * n + ix))
      end
      -- an edge: its rows straight out; a corner: the whole square beyond it, each sample as far
      -- out as its farther side
      for r = 1, A.rows do
        for t = (dx ~= 0 and dy ~= 0) and 1 or r, r do
          for side = 1, (t < r) and 2 or 1 do
            local sx, sy = r, r
            if dx ~= 0 and dy ~= 0 then
              if side == 1 then sy = t else sx = t end
            end
            local bx, by = ox + ex + dx * sx, oy + ey + dy * sy
            if bx >= 0 and by >= 0 and bx < N and by < N then
              ns = ns + 2
              skirts[ns - 1], skirts[ns] = by * N + bx + 1, z0 + fall * r - M.SKIRT - A.drop * (r - 1)
            end
          end
        end
      end
    end
    for v = 0, last do
      if W then skirt(0, v, -1, 0) end
      if E then skirt(last, v, 1, 0) end
      if S then skirt(v, 0, 0, -1) end
      if NN then skirt(v, last, 0, 1) end
    end
    if SW then skirt(0, 0, -1, -1) end
    if SE then skirt(last, 0, 1, -1) end
    if NW then skirt(0, last, -1, 1) end
    if NE then skirt(last, last, 1, 1) end
    if pause then pause() end
  end
  if squares == 0 then return nil end
  -- (a skirt only where no tile has a sample: one held tile's edge row is another's ground; where
  -- two aprons cross, the lower)
  local apron, gen = marks(N * N), nextMark()
  for k = 1, ns, 2 do
    local b, z = skirts[k], skirts[k + 1]
    if zs[b] >= BIG or (apron[b] == gen and z < zs[b]) then
      zs[b], apron[b] = z, gen
      if z < low then low = z end
    end
    if pause and k % 65536 == 1 then pause() end
  end
  -- (3.12) room below and above for the tiles still to come: lower land coming in made the block
  -- be written whole at its own place (a new file, a frame of 222 ms in t4-lead)
  local room = M.GROUND_SET.room
  local base = floor(low - M.DEEP - room)
  local range = 64
  while range < high - base + 2 + room do range = range * 2 end
  local kept = false
  if keep and low - keep.base >= 2 and high < keep.base + keep.range - 1 then
    base, range, kept = keep.base, keep.range, true
  end
  local heights, lrows = M.rows(zs, layers, base, range, BIG, pause)
  return heights, lrows, base, range, squares, kept, held
end

-- Pure: the block's south-west corner for a car at (x, y): on the lawn's 8 m lattice, the car
-- in the middle.
function M.originFor(x, y)
  if M.GROUND then
    -- the land itself: the tile corner nearest the car in the middle, a whole number of tiles
    -- inside (four of 500 m in 2046 m), the rest shared between the two sides on the even lattice
    local G = M.GROUND_SET
    local span = (M.N - 1) * M.SQUARE
    local side = floor(span / G.tile)
    local lead = side / 2 * G.tile + floor((span - side * G.tile) / 4) * 2
    return floor(x / G.tile + .5) * G.tile - lead, floor(y / G.tile + .5) * G.tile - lead
  end
  local half = (M.N - 1) * M.SQUARE / 2
  return floor((x - half) / 8 + .5) * 8, floor((y - half) / 8 + .5) * 8
end

-- Pure: gather the patches into a block at (x0, y0). Returns heights and layers (rows, M.rows; row
-- 0 south), base (the block's z), maxHeight, and the squares of lawn; or nil when no lawn lies in
-- it. pause() is called between patches.
function M.gather(x0, y0, pause, keep)
  local N, SQ = M.N, M.SQUARE
  local BIG = 1e30
  local zs, layers = filled(N * N, BIG, pause, 'z'), filled(N * N, 0, pause, 'l')
  local low, high, squares, n = BIG, -BIG, 0, 0
  local x1, y1 = x0 + (N - 1) * SQ, y0 + (N - 1) * SQ
  for _, list in pairs(tiles) do
    for _, patch in ipairs(list) do
      local px, py = patch.x, patch.y
      if px >= x0 and py >= y0 and px + 8 <= x1 and py + 8 <= y1 then
        local cx0, cy0 = floor((px - x0) / SQ + .5), floor((py - y0) / SQ + .5)
        local samples = patch.samples
        for k = 1, #samples, 4 do
          local value = samples[k]
          local slot = value % 16
          local z, gx, gy = samples[k + 1] - M.SINK, samples[k + 2], samples[k + 3]
          local cx, cy = cx0 + slot % 4, cy0 + floor(slot / 4)
          layers[cy * N + cx + 1] = M.layerOf((value - slot))
          -- the square's four corners on its own plane; a corner two squares share takes the lower
          for dy = 0, 1 do
            for dx = 0, 1 do
              local h = z + gx * (dx * 2 - 1) * SQ / 2 + gy * (dy * 2 - 1) * SQ / 2
              local at = (cy + dy) * N + cx + dx + 1
              if h < zs[at] then zs[at] = h end
              if h < low then low = h end
              if h > high then high = h end
            end
          end
          squares = squares + 1
        end
      end
      n = n + 1
      if pause and n % 24 == 0 then pause() end
    end
  end
  if squares == 0 then return nil end
  local base = floor(low - M.DEEP)
  -- the height range the 16 bits cover: a power of two over the lawn's own, so most moves keep it
  local range = 64
  while range < high - base + 2 do range = range * 2 end
  -- the block in place keeps its own scale while the lawn fits in it (M.PATCH): its floor at
  -- least SINK-safe under the lowest lawn, its top over the highest
  local kept = false
  if keep and low - keep.base >= 2 and high < keep.base + keep.range - 1 then
    base, range, kept = keep.base, keep.range, true
  end
  local heights, lrows = M.rows(zs, layers, base, range, BIG, pause)
  return heights, lrows, base, range, squares, kept
end

-- Pure: the samples where a block gathered again in place differs from the one in the game, by
-- chunks of PATCH_CHUNK samples a side: {{x0, y0, x1, y1, {k...}}...} and the count, or nil when
-- more than PATCH_MAX differ (a reload is then cheaper). A sample is one height and one layer.
function M.diff(old, oldLayers, heights, layers, pause)
  local N, C = M.N, M.PATCH_CHUNK
  local per = floor((N + C - 1) / C)
  local byChunk, chunks, n = {}, {}, 0
  for y = 0, N - 1 do
    -- (a row that did not change is the same string)
    local oh, nh, ol, nl = old[y + 1], heights[y + 1], oldLayers[y + 1], layers[y + 1]
    if oh ~= nh or ol ~= nl then
      for x = 0, N - 1 do
        if byte(oh, 2 * x + 1) ~= byte(nh, 2 * x + 1) or byte(oh, 2 * x + 2) ~= byte(nh, 2 * x + 2)
            or byte(ol, x + 1) ~= byte(nl, x + 1) then
          n = n + 1
          if n > M.PATCH_MAX then return nil, n end
          local id = floor(y / C) * per + floor(x / C)
          local c = byChunk[id]
          if not c then
            local cx, cy = floor(x / C) * C, floor(y / C) * C
            c = {cx, cy, min(N - 1, cx + C), min(N - 1, cy + C), {}}
            byChunk[id] = c
            chunks[#chunks + 1] = c
          end
          local list = c[5]
          list[#list + 1] = y * N + x
        end
      end
    end
    if pause and y % 64 == 63 then pause() end
  end
  return chunks, n
end

-- Pure: after a move, the chunks of the new block (x0, y0, heights, layers, base, range) whose lawn
-- is not what the old block `old` ({x0, y0, heights, layers, base, range}) had at the same place in
-- the world, among the chunks within `reach` m of (px, py): {{x0, y0, x1, y1, false}...} and the
-- count. The grass cells standing near the car were grown from the old block and stand where the
-- lawn is; only those over a change are grown again. Farther cells are not standing: the grass
-- grows them from the block as it is when the car nears them. A sample at the bottom of both
-- blocks (no lawn, no lawn's corner) is the same whatever the bases.
-- P (optional): the old block's in-place patch under way; the chunks it has done (P.done, their
-- grass grown again) are its rows there, the rest the block's.
function M.moveDiff(old, x0, y0, heights, layers, base, range, px, py, reach, pause, P)
  local N, SQ, C = M.N, M.SQUARE, M.PATCH_CHUNK
  local dx, dy = floor((x0 - old.x0) / SQ + .5), floor((y0 - old.y0) / SQ + .5)
  local oh, ol, ob = old.heights, old.layers, old.base
  local done, per = P and not P.refresh and P.done, floor((N + C - 1) / C)
  local oscale, scale = old.range / 65535, range / 65535
  local last = floor((N - 1) / C)
  local function index(v, o) return max(0, min(last, floor((v - o) / SQ / C))) end
  local cx0, cx1 = index(px - reach, x0), index(px + reach, x0)
  local cy0, cy1 = index(py - reach, y0), index(py + reach, y0)
  local chunks, scanned = {}, 0
  for cy = cy0, cy1 do
    for cx = cx0, cx1 do
      local ax, ay = cx * C, cy * C
      local bx, by = min(N - 1, ax + C), min(N - 1, ay + C)
      local changed = false
      for y = ay, by do
        local oy = y + dy
        local hr, lr = heights[y + 1], layers[y + 1]
        local ohr, olr = oh[oy + 1], ol[oy + 1]
        local phr, plr, prow = done and P.heights[oy + 1], done and P.layers[oy + 1], floor(oy / C) * per
        for x = ax, bx do
          local ox = x + dx
          local h, l = byte(hr, 2 * x + 1) + byte(hr, 2 * x + 2) * 256, byte(lr, x + 1)
          local why
          if ox < 0 or oy < 0 or ox >= N or oy >= N then
            changed = h ~= 0 or l ~= 0
            why = 'out'
          else
            local sh, sl = ohr, olr
            if done and done[prow + floor(ox / C)] then sh, sl = phr, plr end
            local o, oL = byte(sh, 2 * ox + 1) + byte(sh, 2 * ox + 2) * 256, byte(sl, ox + 1)
            if l ~= oL then
              changed = true
              why = 'layer' .. oL .. '>' .. l
            elseif h ~= 0 or o ~= 0 then
              local d = (base + h * scale) - (ob + o * oscale)
              changed = d > .02 or d < -.02
              why = (h == 0 and 'gone') or (o == 0 and 'new') or string.format('dz%.2f', d)
            end
          end
          if changed and M.diag then M.diag(x0 + x * SQ, y0 + y * SQ, px, py, why) end
          if changed then break end
        end
        if changed then break end
      end
      if changed then chunks[#chunks + 1] = {ax, ay, bx, by, false} end
      scanned = scanned + 1
      if pause and scanned % 8 == 0 then pause() end
    end
  end
  return chunks, #chunks
end

-- Pure: the bytes of the game's terrain file (version 9: size, heights, layers, material names);
-- heights and layers as rows (M.rows)
function M.terBytes(heights, layers)
  local N = M.N
  local parts = {string.char(9, N % 256, floor(N / 256) % 256, 0, 0), concat(heights), concat(layers),
    string.char(#M.LAYERS, 0, 0, 0)}
  for _, name in ipairs(M.LAYERS) do
    local known = M.layerName(name)
    parts[#parts + 1] = string.char(#known) .. known
  end
  return table.concat(parts)
end

-- --- the engine ------------------------------------------------------------------------------

-- the level has the layers' materials (earthng/turf_art.py): an older planet does not
function M.ready()
  if M.readyState == nil then
    M.readyState = scenetree ~= nil and scenetree.findObject(M.TEXTURE_SET) ~= nil
      and scenetree.findObject(M.LAYERS[2]) ~= nil or false
    -- an older planet has the lawn's layers only: the block is written without the wood's
    M.woodLayers = M.readyState and scenetree.findObject(M.LAYERS[6]) ~= nil
    M.vergeLayer = M.readyState and scenetree.findObject(M.LAYERS[8]) ~= nil
    M.rockLayers = M.readyState and scenetree.findObject(M.LAYERS[10]) ~= nil
    M.bareLayers = M.readyState and scenetree.findObject(M.LAYERS[14]) ~= nil
    M.townLayers = M.readyState and scenetree.findObject(M.LAYERS[16]) ~= nil
  end
  return M.readyState
end

local function fieldValue(v)
  if type(v) == 'table' then
    local parts = {}
    for i, x in ipairs(v) do parts[i] = tostring(x) end
    return table.concat(parts, ' ')
  end
  if type(v) == 'boolean' then return v and '1' or '0' end
  return tostring(v)
end

local SKIP = {name = true, class = true, persistentId = true, __parent = true, position = true, Types = true,
  internalName = true, canSave = true}
local RADIUS = {radius = true, dissolveRadius = true, shapeCullRadius = true}

-- A stock definition's billboards drawn smaller (by its name): the screen-space ambient
-- occlusion darkens the ground under a billboard's whole square, not only under its leaves, and
-- Hirochi's Forest_weed, whose herbs fill a seventh of their square at 0.3-0.5 m, stood every
-- herb of a wood on a dark square (Holosiiv, 5.12; on Hirochi's dark floor it hardly shows).
-- At Weed2's size (0.15-0.3) it is the shade at a herb's foot. Shadows are not it: it stays
-- with them off and goes with the SSAO.
-- A town's lawn is mown: its blades at 0.6 of the stock's, more of them (in rows of clumps at the
-- stock's size, eyeH 19.12)
M.SIZE = {Forest_weed = .55, small_grass_town = .6}

-- Pure: the setField calls {field, index, value} that make a stock definition on `layer`, its
-- element count times `share`, its radii times `dist`.
-- short: the tallest type (sizeMax, m) that grows; a taller one grows nowhere (a mown lawn's)
function M.fieldsFor(def, layer, share, dist, null, size, short)
  local calls = {}
  size = size or M.SIZE[def.name]
  for k, v in pairs(def) do
    if not SKIP[k] and v ~= null then
      if k == 'maxElements' then v = max(1, floor((tonumber(v) or 0) * share + .5)) end
      if RADIUS[k] and tonumber(v) then v = tonumber(v) * dist end
      calls[#calls + 1] = {k, 0, fieldValue(v)}
    end
  end
  for i, t in ipairs(type(def.Types) == 'table' and def.Types or {}) do
    for k, v in pairs(t) do
      if v ~= nil and v ~= null then
        -- every type the stock definition grows somewhere grows on our layer
        if k == 'layer' then v = (v ~= '' and not (short and (tonumber(t.sizeMax) or 0) > short) and layer or '') end
        if size and (k == 'sizeMin' or k == 'sizeMax') and tonumber(v) then v = tonumber(v) * size end
        calls[#calls + 1] = {k, i - 1, fieldValue(v)}
      end
    end
  end
  table.sort(calls, function(a, b) if a[1] ~= b[1] then return a[1] < b[1] end return a[2] < b[2] end)
  return calls
end

local function readDefs(source)
  local text = readFile and readFile(M.SOURCES[source].items)
  if type(text) ~= 'string' then return nil end
  local want, out = {}, {}
  for _, d in ipairs(M.DEFS) do if d.source == source then want[d.src] = true end end
  for line in text:gmatch('[^\r\n]+') do
    if line:find('"GroundCover"', 1, true) then
      local ok, d = pcall(jsonDecode, line)
      if ok and type(d) == 'table' and want[d.name] then out[d.name] = d end
    end
  end
  return out
end

local function removeCovers()
  if #covers > 0 then note('remove') end
  for _, name in ipairs(covers) do
    local o = scenetree.findObject(name)
    if o then pcall(function() o:delete() end) end
  end
  covers, coverSet = {}, {}
end

-- Pure: is a definition wanted now: always, or only standing still; a wood's when the planet
-- has the wood's layers.
function M.wanted(d)
  if d.still and not M.still then return false end
  if M.woodLayers == false and (d.layer == M.LAYERS[6] or d.layer == M.LAYERS[7]) then return false end
  if M.vergeLayer == false and d.layer == M.LAYERS[8] then return false end
  if d.stones then
    if M.rockLayers == false and (d.layer == M.LAYERS[9] or d.layer == M.LAYERS[10]) then return false end
    if M.bareLayers == false and (d.layer == M.LAYERS[13] or d.layer == M.LAYERS[14]) then return false end
    if M.townLayers == false and (d.layer == M.LAYERS[15] or d.layer == M.LAYERS[16]) then return false end
    return M.stonesOn()
  end
  return true
end

-- the tinted copy of a stock grass material, made once (nil: the stock one stays)
local tintMade = {}
local function tintedMaterial(files, material)
  if not M.TINTED[material] then return nil end
  local name = 'e2rTurf_' .. material
  if tintMade[name] ~= nil then return tintMade[name] or nil end
  tintMade[name] = false
  pcall(function()
    for _, file in ipairs(files) do
      local defs = jsonReadFile(file)
      local m = type(defs) == 'table' and defs[material]
      if m then
        local out = 'e2r_world/turf_' .. material .. '.json'
        jsonWriteFile(out, {[name] = M.tinted(m, name, M.TINT)}, false)
        loadJsonMaterialsFile('/' .. out)
        tintMade[name] = name
        return
      end
    end
  end)
  return tintMade[name] or nil
end

local function makeCover(d, name)
  if defsCache[d.source] == nil then
    local files = M.SOURCES[d.source].materials
    if type(files) ~= 'table' then files = {files} end
    for _, file in ipairs(files) do
      if not loadedMaterials[file] and FS:fileExists(file) then
        loadJsonMaterialsFile(file)
        loadedMaterials[file] = true
      end
    end
    defsCache[d.source] = readDefs(d.source) or false
  end
  local def = defsCache[d.source] and defsCache[d.source][d.src]
  if not def then return false end
  local old = scenetree.findObject(name)
  if old then old:delete() end
  local gc = createObject('GroundCover')
  local dist = M.distance
  for _, c in ipairs(M.fieldsFor(def, M.layerName(d.layer), d.share * M.density * dist * dist, dist, jsonNull,
      d.name and M.SIZE[d.name] or nil, d.short)) do
    gc:setField(c[1], c[2], c[3])
  end
  for k, v in pairs(d.fields or {}) do
    gc:setField(k, 0, tostring(RADIUS[k] and tonumber(v) and tonumber(v) * dist or v))
  end
  for _, f in ipairs(M.PLACEMENT) do gc:setField(f[1], 0, f[2]) end
  -- the common and the lush grass in the land's own tone (M.TINT)
  if M.TINT and M.TINT_LAYERS[d.layer] and type(def.material) == 'string' then
    local files = M.SOURCES[d.source].materials
    local tinted = tintedMaterial(type(files) == 'table' and files or {files}, def.material)
    if tinted then gc:setField('material', 0, tinted) end
  end
  gc.canSave = false
  gc:registerObject(name)
  scenetree.MissionGroup:addObject(gc)
  pcall(function() gc:postApply() end)
  return true
end

-- The GroundCover objects, once the block exists: those wanted now are made (at most `limit`
-- of them in this call), those no longer wanted go. Returns whether any stand, and how many
-- are still to be made.
local function ensureCovers(limit)
  local made, left = 0, 0
  local ok, err = pcall(function()
    for _, d in ipairs(M.DEFS) do
      local name = M.PREFIX .. (d.name or d.src)
      local want = M.wanted(d)
      if want and coverSet[name] == nil then
        if limit and made >= limit then
          left = left + 1
        else
          -- false: the game has no such definition; not asked again
          coverSet[name] = makeCover(d, name)
          if coverSet[name] then covers[#covers + 1] = name; made = made + 1 end
        end
      elseif not want and coverSet[name] then
        local o = scenetree.findObject(name)
        if o then pcall(function() o:delete() end) end
        coverSet[name] = nil
        for k = #covers, 1, -1 do
          if covers[k] == name then table.remove(covers, k) end
        end
      end
    end
  end)
  if not ok then
    stats.error = tostring(err)
    log('W', 'e2r.turf', 'ground cover: ' .. tostring(err))
    removeCovers()
  end
  stats.covers = #covers
  return #covers > 0, left
end

-- Pure: the car's (or the camera's) speed from its place this frame and the last, and whether
-- it is slow enough for the full layers by M.STILL: true once it has been under `slow` for
-- `after` s, false once it has been over `fast` for `leave` s; between the two it keeps what it has.
function M.motion(p, now)
  local T = M.STILL
  local last = M.lastP
  if last and now > last.t then
    local v = math.sqrt((p.x - last.x) ^ 2 + (p.y - last.y) ^ 2 + ((p.z or 0) - last.z) ^ 2) / (now - last.t)
    -- a landing or a hop is not a drive
    if v < 200 then M.speed = v end
  end
  if not last or now > last.t then M.lastP = {x = p.x, y = p.y, z = p.z or 0, t = now} end
  local v = M.speed
  if not v then return M.still end
  local at = M.still and M.stillAt
  if at then
    local d2 = (p.x - at.x) ^ 2 + (p.y - at.y) ^ 2
    if d2 > T.leaveM ^ 2 then M.still, M.stillAt = false, nil
    -- (the still definitions grow only at a flush: the car has moved on, the next stand flushes)
    elseif d2 > T.regrowM ^ 2 then M.stale = true end
  end
  if v < T.slow then
    M.slowSince = M.slowSince or now
    if now - M.slowSince >= T.after and not M.still then
      -- (a standing camera that jumped keeps its layers and gets them at the new place with the
      -- stand's flush: they were grown where it stood)
      M.still, M.stillAt, M.stale = true, {x = p.x, y = p.y}, true
    end
  else
    M.slowSince = nil
  end
  return M.still
end

local function write(path, bytes)
  local folder = path:match('^(.*)/[^/]+$')
  if folder and FS.directoryCreate and not FS:directoryExists('/' .. folder) then FS:directoryCreate('/' .. folder, true) end
  local f = assert(io.open(path, 'wb'))
  f:write(bytes)
  f:close()
end

-- Put a gathered block into the game: a new terrain file, the block made or moved, the grass
-- regrown this frame.
local function commit(x0, y0, heights, layers, base, range, refresh)
  local timer = hptimer and hptimer()
  local seq = (block and block.seq or 0) + 1
  -- a new name each time: the engine skips a file it already has
  local path = M.DIR .. '/block_' .. seq .. '.ter'
  write(path, M.terBytes(heights, layers))
  local tWrite = timer and timer:stop()
  local tb = scenetree.findObject(M.NAME)
  if not tb then
    tb = TerrainBlock and TerrainBlock() or createObject('TerrainBlock')
    tb:setName(M.NAME)
    tb:setField('baseTexSize', 0, '256')
    tb:setField('castShadows', 0, '0')
    tb:setField('squareSize', 0, tostring(M.SQUARE))
    tb:setField('maxHeight', 0, tostring(range))
    tb:setField('materialTextureSet', 0, M.textureSet())
    tb:setField('terrainFile', 0, '/' .. path)
    tb.canSave = false
    tb:registerObject(M.NAME)
    scenetree.MissionGroup:addObject(tb)
  else
    -- (the place first, then the file: postApply builds the new file where the block stands, and a
    -- block moved after it was a frame of the new heights at the old place, BeamNG.Earth's finding)
    tb:setPosition(vec3(x0, y0, base))
    tb:setField('maxHeight', 0, tostring(range))
    tb:setField('terrainFile', 0, '/' .. path)
    tb:postApply()
  end
  tb:setPosition(vec3(x0, y0, base))
  if tb.setRenderEnabled then tb:setRenderEnabled(M.GROUND and true or false) end
  if block and block.file and FS.removeFile then pcall(function() FS:removeFile('/' .. block.file) end) end
  local moved = block ~= nil
  note(moved and 'move' or 'first')
  if moved and M.carP then
    stats.moveAt = stats.moveAt or {}
    stats.moveAt[#stats.moveAt + 1] = string.format('car %.0f,%.0f old %.0f,%.0f new %.0f,%.0f base %d>%d range %d>%d',
      M.carP.x, M.carP.y, block.x0, block.y0, x0, y0, block.base, base, block.range, range)
  end
  -- (the samples in the game: what an in-place patch is a difference from)
  block = {x0 = x0, y0 = y0, seq = seq, file = path, base = base, range = range, heights = heights, layers = layers}
  patch = nil
  local tBlock = timer and timer:stop()
  if ensureCovers() then
    if moved and refresh then
      -- (M.MOVE, see the top) the cells over what changed near the car, a few a frame; the still
      -- definitions wait for the car to stand
      if #refresh > 0 then patch = {chunks = refresh, i = 1, heights = heights, layers = layers, refresh = true} end
      stats.refreshChunks = (stats.refreshChunks or 0) + #refresh
      M.stale, M.standSince = true, nil
    elseif flushGroundCoverGrids then
      flushGroundCoverGrids()
      note('flush:commit')
      M.stale = false
    end
  end
  M.coversLeft = 0
  stats.moves = stats.moves + 1
  if timer then
    stats.ms = timer:stop()
    -- each move: ms of the file, of the block, of the covers' flush (the frame's render is the ledger's)
    stats.log = stats.log or {}
    if #stats.log < 40 then
      stats.log[#stats.log + 1] = string.format('%.1f/%.1f/%.1f', tWrite, tBlock - tWrite, stats.ms - tBlock)
    end
  end
end

-- The block made before it is needed (world.lua at the landing's choice, test.turfWarm /
-- test.groundBlock): an empty file, far under everything and not drawn. The engine builds the
-- layers' textures for the block's first file (one frame of 8.1-8.5 s with 1024 px detail and macro
-- maps, out/terrain d1-*; none to speak of with the flat 256 px ones); the first lawn then goes into
-- the block that is already there (commit's other branch: a new file on it).
M.WARM_AT = -400000
function M.warm()
  if not M.active() or not scenetree or scenetree.findObject(M.NAME) then return false end
  local timer = hptimer and hptimer()
  local N = M.N
  local path = M.DIR .. '/warm.ter'
  local hz, lz = {}, {}
  for y = 1, N do hz[y], lz[y] = string.rep('\0', 2 * N), string.rep('\0', N) end
  write(path, M.terBytes(hz, lz))
  local tb = TerrainBlock and TerrainBlock() or createObject('TerrainBlock')
  tb:setName(M.NAME)
  tb:setField('baseTexSize', 0, '256')
  tb:setField('castShadows', 0, '0')
  tb:setField('squareSize', 0, tostring(M.SQUARE))
  tb:setField('maxHeight', 0, '64')
  tb:setField('materialTextureSet', 0, M.textureSet())
  tb:setField('terrainFile', 0, '/' .. path)
  tb.canSave = false
  tb:registerObject(M.NAME)
  scenetree.MissionGroup:addObject(tb)
  -- far off to the side as well: at the region's origin it lay under the tile workers' hidden
  -- cars (workers.lua spawns them at x 2..16, y 0, z -100), and landing tiles' jobs then never
  -- came back (out/terrain d2-base: 3 of 8, d2-ground: 1; which of the two did it was not isolated)
  tb:setPosition(vec3(M.WARM_AT, M.WARM_AT, -M.PHYSICS_SINK))
  if tb.setRenderEnabled then tb:setRenderEnabled(false) end
  stats.warmMs = timer and floor(timer:stop() + .5) or nil
  return true
end

-- A sample's layer on the block: by its grid square, or (an engine without the grid call) by its
-- place in the world
local function setLayer(tb, x, y, idx)
  if M.layerByGrid ~= false then
    local ok = pcall(tb.setMaterialIdx, tb, x, y, idx)
    if ok then M.layerByGrid = true; return end
    if M.layerByGrid then error('setMaterialIdx failed') end
    M.layerByGrid = false
  end
  tb:setMaterialIdxWs(vec3(block.x0 + x * M.SQUARE, block.y0 + y * M.SQUARE, 0), idx)
end

-- A few chunks of the patch into the block: their samples, then the engine told the rectangle
-- changed (its grass cells there regrow). Returns the engine calls made.
-- (3.12) A patch of new tiles is 20-30 s of frames, and its chunks were put nearest the car only
-- at its start: the car drove into tiles not in yet, ground without grass until the patch or the
-- next move came (t4-lead). The chunks left are put nearest the car again whenever it has gone
-- PATCH_RESORT m on.
M.PATCH_RESORT = 40
-- (3.12) While the world lands (world.lua sets M.landing), the block gathers and patches with a
-- larger budget a frame: the first gathering of the near tiles was 9-22 s of landing frames, so the
-- drive began on ground without grass and it grew in 12 s on (t5-resort). The frames of a landing
-- are not a drive's.
M.LANDING = {budget = 10, patchMs = 8, calls = 12000, grow = 24}
function M.resort(P, x0, y0, px, py)
  local from = P.j and P.i + 1 or P.i
  local chunks, S = P.chunks, M.SQUARE
  if from >= #chunks then return end
  local rest, keys = {}, {}
  for k = from, #chunks do
    local c = chunks[k]
    local dx, dy = x0 + (c[1] + c[3]) * S / 2 - px, y0 + (c[2] + c[4]) * S / 2 - py
    rest[#rest + 1], keys[c] = c, dx * dx + dy * dy
  end
  table.sort(rest, function(a, b) return keys[a] < keys[b] end)
  for k = 1, #rest do chunks[from + k - 1] = rest[k] end
  P.sx, P.sy = px, py
end

-- (22.12) A near tile's land that came while a patch went in waited for the patch's end: 825
-- chunks are 11-26 s of the first drive's frames, and a car that left the road into the next tile
-- in that time went through the grass it saw onto the collision net under it (the proving ground,
-- 6 m down). A tile the car is on, or will be in AHEAD.s s (AHEAD.least..most m), is gathered beside
-- the patch and joins it (M.extend), its chunks put nearest the car like the rest.
M.AHEAD = {s = 4, least = 100, most = 250, solid = 80, under = 24}
function M.landWanted(x, y, speed)
  if not (M.GROUND and block and block.x0) then return false end
  local A, span = M.AHEAD, (M.N - 1) * M.SQUARE
  local reach = max(A.least, min(A.most, (speed or 0) * A.s))
  for key, g in pairs(land.grids) do
    if not (block.held and block.held[key] == g) and not (patch and patch.held and patch.held[key] == g) then
      local x1, y1 = g.x0 + (g.n - 1) * g.step, g.y0 + (g.n - 1) * g.step
      -- (a tile not wholly in the block is left out of it: M.gatherGround)
      if g.x0 >= block.x0 and g.y0 >= block.y0 and x1 <= block.x0 + span and y1 <= block.y0 + span then
        local dx, dy = max(g.x0 - x, 0, x - x1), max(g.y0 - y, 0, y - y1)
        if dx * dx + dy * dy < reach * reach then return true end
      end
    end
  end
  return false
end
-- Pure: what a gathering found beside the patch P ({chunks, heights, layers, held}: chunks the
-- samples that differ from P's own rows) joins it. A chunk still to be done takes the samples of
-- both; one done already comes again. Their samples are all set (c.all): what the engine has there
-- may be the block's rows or P's.
function M.extend(P, r)
  local N, C = M.N, M.PATCH_CHUNK
  local per = floor((N + C - 1) / C)
  local left = {}
  for k = P.i, #P.chunks do
    local c = P.chunks[k]
    left[floor(c[2] / C) * per + floor(c[1] / C)] = c
  end
  for k = 1, #r.chunks do
    local c = r.chunks[k]
    local id = floor(c[2] / C) * per + floor(c[1] / C)
    local was = left[id]
    if was then
      local list = was[5] or {}
      for n = 1, #c[5] do list[#list + 1] = c[5][n] end
      was[5], was.all = list, true
    else
      c.all = true
      P.chunks[#P.chunks + 1] = c
    end
    if P.done then P.done[id] = nil end
  end
  P.heights, P.layers, P.held, P.refresh = r.heights, r.layers, r.held, nil
  P.sx, P.sy = nil, nil      -- nearest the car first again, at the next step (M.resort)
end

-- The physics has the block as it was at the last rebuild of the collision, and a patch asked for
-- one only at its end. unsolid: the chunks put in since then. The physics is due (M.physicsDirty)
-- once the car comes within AHEAD.under m of one and every chunk within AHEAD.solid m of it is in,
-- so one rebuild lasts the car the next AHEAD.solid - AHEAD.under m.
local unsolid = {}
function M.solidified() if next(unsolid) then unsolid = {} end end
function M.solidDue(x, y)
  if M.PHYSICS_FREE or not (block and block.x0) or not next(unsolid) then return false end
  local C, side = M.PATCH_CHUNK, M.PATCH_CHUNK * M.SQUARE
  local A, per = M.AHEAD, floor((M.N + C - 1) / C)
  local near = false
  for cy = floor((y - A.under - block.y0) / side), floor((y + A.under - block.y0) / side) do
    for cx = floor((x - A.under - block.x0) / side), floor((x + A.under - block.x0) / side) do
      if cx >= 0 and cy >= 0 and cx < per and unsolid[cy * per + cx] then near = true end
    end
  end
  if not near then return false end
  local c = patch and patch.chunks[patch.i]
  if not c then return true end
  local dx, dy = block.x0 + (c[1] + c[3]) * M.SQUARE / 2 - x, block.y0 + (c[2] + c[4]) * M.SQUARE / 2 - y
  return dx * dx + dy * dy > A.solid * A.solid
end

local function patchStep()
  local P = patch
  local tb = scenetree.findObject(M.NAME)
  if not tb or not block then patch = nil; return 0 end
  local q = M.carP
  if q and (not P.sx or (q.x - P.sx) ^ 2 + (q.y - P.sy) ^ 2 > M.PATCH_RESORT ^ 2) then
    M.resort(P, block.x0, block.y0, q.x, q.y)
  end
  local N, scale = M.N, block.range / 65535
  local old, oldLayers, hs, ls = block.heights, block.layers, P.heights, P.layers
  local calls, grown = 0, 0
  local clock = hptimer and hptimer()
  local spent = false
  local growMax = M.GROUND and M.GROUND_SET.grow or M.GROW_CHUNKS
  local callMax, msMax = M.PATCH_CALLS, M.PATCH_MS
  if M.landing then growMax, callMax, msMax = M.LANDING.grow, M.LANDING.calls, M.LANDING.patchMs end
  while P.i <= #P.chunks and calls < callMax and grown < growMax and not spent do
    local c = P.chunks[P.i]
    local list = c[5] or {}
    local j = P.j or 1
    if j == 1 then
      -- (a chunk near the car: what changed in it, for the report's turf.nearLog)
      local q = M.carP
      local cx, cy = block.x0 + (c[1] + c[3]) * M.SQUARE / 2, block.y0 + (c[2] + c[4]) * M.SQUARE / 2
      P.near = q and (cx - q.x) ^ 2 + (cy - q.y) ^ 2 < M.NEAR_GRID ^ 2
        and {new = 0, gone = 0, dz = 0, lay = 0, d = math.sqrt((cx - q.x) ^ 2 + (cy - q.y) ^ 2)} or nil
    end
    local NR = P.near
    while j <= #list do
      local k = list[j]
      local x, y = k % N, floor(k / N)
      local hr, ohr = hs[y + 1], old[y + 1]
      local hk, hOld = byte(hr, 2 * x + 1) + byte(hr, 2 * x + 2) * 256, byte(ohr, 2 * x + 1) + byte(ohr, 2 * x + 2) * 256
      local lk, olk = byte(ls[y + 1], x + 1), byte(oldLayers[y + 1], x + 1)
      if NR then
        if hOld == 0 and hk ~= 0 then NR.new = NR.new + 1
        elseif hk == 0 and hOld ~= 0 then NR.gone = NR.gone + 1
        elseif hOld ~= hk then NR.dz = max(NR.dz, math.abs(hk - hOld) * scale) end
        if olk ~= lk then NR.lay = NR.lay + 1 end
      end
      -- (the block's rows are the patch's once it is all in)
      if hOld ~= hk or c.all then
        tb:setHeightGrid(x, y, hk * scale)
        calls, P.raised = calls + 1, true
      end
      if olk ~= lk or c.all then
        setLayer(tb, x, y, lk)
        calls, P.layersDirty = calls + 1, true
      end
      j = j + 1
      if calls >= callMax or (clock and j % 16 == 0 and clock:stop() >= msMax) then spent = true; break end
    end
    if j <= #list then
      P.j = j   -- the rest of this chunk's samples next frame
    else
      local a, b = vec3(c[1], c[2], 0), vec3(c[3], c[4], 0)
      -- (a block that is drawn shows its layers: they are told too)
      if P.layersDirty and (M.GRID_MATERIALS or M.GROUND) then tb:updateGridMaterials(a, b) end
      local before = clock and clock:stop()
      tb:updateGrid(a, b)
      if NR then
        stats.nearGrid = (stats.nearGrid or 0) + 1
        stats.nearLog = stats.nearLog or {}
        if #stats.nearLog < 120 then
          stats.nearLog[#stats.nearLog + 1] = string.format('%s%.1f d%.0f n%d g%d z%.2f l%d', P.refresh and 'R' or 'P',
            M.now or 0, NR.d, NR.new, NR.gone, NR.dz, NR.lay)
        end
      end
      calls, grown = calls + 2, grown + 1
      if P.raised then
        unsolid[floor(c[2] / M.PATCH_CHUNK) * floor((N + M.PATCH_CHUNK - 1) / M.PATCH_CHUNK) + floor(c[1] / M.PATCH_CHUNK)] = true
        P.raised = nil
      end
      -- (the block's rows stay as they were until the patch is all in: a move gathered meanwhile
      -- takes the chunks done here from the patch's rows, M.moveDiff, as their grass grew on them)
      if not P.refresh then
        local C = M.PATCH_CHUNK
        P.done = P.done or {}
        P.done[floor(c[2] / C) * floor((N + C - 1) / C) + floor(c[1] / C)] = true
      end
      P.i, P.j, P.layersDirty = P.i + 1, nil, nil
      if clock then
        -- (each regrow timed: the report's turf.gridMs is the longest, gridSum all of them)
        local ms = clock:stop()
        local one = ms - before
        if one > (stats.gridMs or 0) then stats.gridMs = one end
        stats.gridSum, stats.gridN = (stats.gridSum or 0) + one, (stats.gridN or 0) + 1
        if ms >= msMax then spent = true end
      end
    end
  end
  if P.i > #P.chunks then
    patch = nil
    if not P.refresh then block.heights, block.layers = P.heights, P.layers end
    -- (the land itself: the tiles whose samples are all in now, world.lua hides their lattice land)
    if P.held then setHeld(P.held) end
    -- (the physics has the block as it was until the collision is rebuilt: world.lua)
    M.physicsDirty = true
    if P.refresh then stats.refreshed = (stats.refreshed or 0) + 1 else stats.inPlace = (stats.inPlace or 0) + 1 end
  end
  -- (what the in-place edits cost: the report's turf.patchMs over turf.patchCalls engine calls)
  if clock then stats.patchMs = (stats.patchMs or 0) + clock:stop() end
  stats.patchCalls, stats.patchFrames = (stats.patchCalls or 0) + calls, (stats.patchFrames or 0) + 1
  return calls
end

-- Before the drive starts (world.lua's touch-down, the camera still over the landing): the still
-- layers a move without the flush left out come back now, one flush, not in the drive's first seconds.
function M.settle()
  if not M.stale or not flushGroundCoverGrids then return false end
  flushGroundCoverGrids()
  note('flush:settle')
  M.stale, M.standSince, M.standFlush = false, nil, nil
  stats.settleFlushes = (stats.settleFlushes or 0) + 1
  return true
end

-- The quality's grass settings as the turf's own (quality.lua: Balanced is 100 m and 9000 tufts):
-- how far it is drawn and how thick it stands.
-- The player's amount of grass (16.12, the user: "off, little, medium, a lot", little for now: the
-- grass had grown thick to hide a poor ground) over the quality's: M.AMOUNT[M.amount] times it.
M.AMOUNT = {off = 0, low = .3, medium = .65, high = 1}
M.amount = 'low'
function M.factors(tune)
  local share = M.AMOUNT[M.amount] or 1
  local reach, budget = tonumber(tune and tune.grassM), tonumber(tune and tune.grassBudget)
  if share <= 0 then return 0, 0 end
  if not reach or not budget then return share, 1 end
  if reach <= 0 or budget <= 0 then return 0, 0 end
  return max(.3, min(1.5, budget / 9000)) * share, max(.6, min(1.4, reach / 100))
end
-- the amount in force from the next frame (M.step reads the quality's factors again)
function M.setAmount(name)
  if not M.AMOUNT[name] or name == M.amount then return false end
  M.amount, M.tune = name, nil
  return true
end

-- (3.12, the user: the grass is drawn again all the time while driving.) The block moved only once
-- the car was at the edge of what it holds, and a gathering is 5-13 s in the game (turf.gatherS),
-- an in-place patch of the tiles ahead as long again, and no move gathered while one went in: the
-- car drove out of the block onto ground without grass (out/night t3-move-why: 941 m from the
-- middle of the block when it moved, 81 m from its edge) and the grass grew round it again when
-- the move came in. Now a move is due once the car will be out in LEAD.s s at its speed (LEAD.most
-- m at the most), the new block stands that far ahead of it, and a move gathers beside a patch.
M.LEAD = {s = 14, most = 450, smooth = 1}
-- Pure: whether the block at (bx0, by0) is due to move for a car at (px, py) going (vx, vy) m/s;
-- if so, the new block's corner.
function M.moveFor(bx0, by0, px, py, vx, vy)
  local span = (M.N - 1) * M.SQUARE
  local v = math.sqrt(vx * vx + vy * vy)
  local abs, L = math.abs, M.LEAD
  local inside
  local ahead = min(L.most, v * L.s)
  if M.GROUND then
    -- the land itself: the near tiles round the car all inside (M.originFor)
    local G = M.GROUND_SET
    local side = floor(span / G.tile)
    local lead = side / 2 * G.tile + floor((span - side * G.tile) / 4) * 2
    local lim = side / 2 * G.tile - G.near + G.hyst
    inside = function(x0, y0, x, y) return abs(x - (x0 + lead)) <= lim and abs(y - (y0 + lead)) <= lim end
  else
    local edge = M.EDGE
    inside = function(x0, y0, x, y)
      return x - x0 >= edge and x0 + span - x >= edge and y - y0 >= edge and y0 + span - y >= edge
    end
    ahead = min(ahead, max(0, span / 2 - edge - 30))
  end
  local ax, ay = px, py
  if v > .5 then ax, ay = px + vx / v * ahead, py + vy / v * ahead end
  if inside(bx0, by0, px, py) and inside(bx0, by0, ax, ay) then return false end
  local x0, y0 = M.originFor(ax, ay)
  -- (whatever the heading, the car itself well inside the new block)
  if not inside(x0, y0, px, py) then x0, y0 = M.originFor(px, py) end
  if x0 == bx0 and y0 == by0 then return false end
  return true, x0, y0
end

-- the car's velocity, smoothed over LEAD.smooth s (M.moveFor); a jump of the camera is a stop
function M.track(p, now)
  if M.tt and now > M.tt then
    local dt = now - M.tt
    local vx, vy = (p.x - M.tx) / dt, (p.y - M.ty) / dt
    if vx * vx + vy * vy < 40000 then
      local a = min(1, dt / M.LEAD.smooth)
      M.vx, M.vy = (M.vx or vx) + (vx - (M.vx or vx)) * a, (M.vy or vy) + (vy - (M.vy or vy)) * a
    else
      M.vx, M.vy = 0, 0
    end
  end
  if not M.tt or now > M.tt then M.tx, M.ty, M.tt = p.x, p.y, now end
end

-- Every frame (world.lua): p the camera or the car {x, y, z}, now the clock in seconds, tune the
-- quality in force. Returns true in the frame the block moved.
function M.step(p, now, tune)
  -- (the land itself: its grids; a block left with none is emptied once)
  M.now = now
  local held = M.GROUND and land.count or count
  if not p or not M.active() or (held == 0 and not (M.GROUND and block and not block.empty)) then return false end
  M.carP = p
  M.track(p, now)
  if tune and tune ~= M.tune then
    -- a new quality: the grass thinner or thicker, nearer or farther (0: none)
    M.tune = tune
    local density, distance = M.factors(tune)
    if density <= 0 then
      if #covers > 0 then removeCovers() end
      M.off = true
    else
      M.off = false
      M.set(density, distance)
    end
  end
  if M.off then return false end
  -- standing still: the layers fill up; moving off: back to what a moving car reads
  local was = M.still
  -- (the still definitions after a move without the flush: see M.MOVE)
  if M.stale and block and M.still and not patch and not work then
    local T = M.STILL
    if (M.speed or 0) < T.stand then
      M.standSince = M.standSince or now
      if now - M.standSince >= T.standFor then
        if flushGroundCoverGrids then flushGroundCoverGrids(); note('flush:stand') end
        M.stale, M.standSince, M.standFlush = false, nil, true
        if M.stillAt then M.stillAt = {x = p.x, y = p.y} end
        stats.standFlushes = (stats.standFlushes or 0) + 1
      end
    else
      M.standSince = nil
    end
  end
  -- (M.full, world.lua's extreme and screenshot modes: the full layers at any speed)
  if M.stillOn ~= false then M.motion(p, now) else M.still = false end
  if M.full and M.stillOn ~= false then M.still = true end
  if block and (M.still ~= was or (M.coversLeft or 0) > 0) then
    local T = M.STILL
    local moving = (M.speed or 0) > T.crawl
    if M.still ~= was or not moving or now - (M.coverAt or -1) >= T.pace then
      local _, left = ensureCovers(moving and 1 or T.step)
      M.coversLeft, M.coverAt = left, now
      stats.still = M.still or false
    end
  end
  -- a move due (M.LEAD)
  local due, mx, my = false, nil, nil
  if block then due, mx, my = M.moveFor(block.x0, block.y0, p.x, p.y, M.vx or 0, M.vy or 0) end
  if patch then
    local ok, calls = pcall(patchStep)
    if not ok then
      -- an engine that will not patch: the block is written whole from here on
      stats.error, patch, M.PATCH = tostring(calls), nil, false
      log('W', 'e2r.turf', 'patch: ' .. tostring(calls))
      if block then block.revision = -1 end
      if M.workBeside then work, M.workBeside = nil, nil end
      return false
    end
    M.patchCalls = calls
    if not M.landing and M.solidDue(p.x, p.y) then M.physicsDirty = true end
    -- (a move gathers beside the patch; the patch goes on until the move comes in)
    -- (and so does the land the car is about to drive on, which joins the patch: M.landWanted)
    if not (due or (work and (M.workMove or M.workBeside))
        or (patch and block and block.revision ~= revision and M.landWanted(p.x, p.y, M.speed))) then
      return false
    end
  end
  if work and due and not M.workMove then
    -- (a gathering for the same place gives way to a move due: the move gathers it all)
    work = nil
    stats.yielded = (stats.yielded or 0) + 1
  end
  if work then
    -- (the coroutine keeps the pause it was started with: the clock is this frame's)
    M.timer = hptimer()
    M.budgetNow = M.landing and M.LANDING.budget or M.BUDGET
    local ok, r = coroutine.resume(work, function()
      if M.timer:stop() >= M.budgetNow then coroutine.yield() end
    end)
    -- (what a gathering costs: frames it ran in and ms of Lua in them, turf.gatherLog s/frames/ms)
    M.workFrames, M.workMs = (M.workFrames or 0) + 1, (M.workMs or 0) + M.timer:stop()
    if not ok then
      work, stats.error = nil, tostring(r)
      log('W', 'e2r.turf', 'gather: ' .. tostring(r))
      return false
    end
    if coroutine.status(work) ~= 'dead' then return false end
    work = nil
    M.at = now
    -- (how long a gathering took, start to end: the report's turf.gatherS)
    if M.workAt then
      stats.gatherS = stats.gatherS or {}
      if #stats.gatherS < 60 then stats.gatherS[#stats.gatherS + 1] = floor((now - M.workAt) * 10 + .5) / 10 end
      stats.gatherLog = stats.gatherLog or {}
      if #stats.gatherLog < 60 then
        stats.gatherLog[#stats.gatherLog + 1] = string.format('%.1f/%d/%.0f', now - M.workAt, M.workFrames or 0, M.workMs or 0)
      end
    end
    M.workFrames, M.workMs = 0, 0
    if not r or not r.heights then
      -- (the land itself with no tile in it: out of sight, and nothing held)
      if M.GROUND and block and not block.empty then
        local tb = scenetree.findObject(M.NAME)
        if tb and tb.setRenderEnabled then tb:setRenderEnabled(false) end
        block.empty, block.revision = true, M.gathered
        setHeld({})
      end
      return false
    end
    local x0, y0, heights, layers, base, range, squares = r.x0, r.y0, r.heights, r.layers, r.base, r.range, r.squares
    if r.chunks and block and x0 == block.x0 and y0 == block.y0 and base == block.base and range == block.range then
      -- in place: nothing changed, or the samples that did, nearest the car first
      if #r.chunks > 0 then
        local sx, sy = (p.x - x0) / M.SQUARE, (p.y - y0) / M.SQUARE
        local function d(c) return ((c[1] + c[3]) / 2 - sx) ^ 2 + ((c[2] + c[4]) / 2 - sy) ^ 2 end
        table.sort(r.chunks, function(a, b) return d(a) < d(b) end)
        if patch then
          M.extend(patch, r)
          note('patch+' .. #r.chunks)
        else
          patch = {chunks = r.chunks, i = 1, heights = heights, layers = layers, n = r.changed, held = r.held}
          note('patch' .. #r.chunks)
        end
        stats.patchSamples = (stats.patchSamples or 0) + r.changed
      elseif r.held then
        -- (beside a patch: held once the patch is in)
        if patch and not patch.refresh then patch.held = r.held else setHeld(r.held) end
      end
      block.revision, stats.squares, stats.patches = M.gathered, squares, M.GROUND and land.count or count
      return false
    end
    if r.changed then stats.patchTooBig = (stats.patchTooBig or 0) + 1 end
    local done, err = pcall(commit, x0, y0, heights, layers, base, range, r.refresh)
    if not done then
      -- an engine that will not take the block: the lawn goes back to its tufts from here on
      stats.error = tostring(err)
      log('W', 'e2r.turf', 'block: ' .. tostring(err))
      M.failed = true
      return false
    end
    block.revision, stats.squares, stats.patches = M.gathered, squares, M.GROUND and land.count or count
    if r.held then setHeld(r.held) end
    return true
  end
  if M.at and now - M.at < M.PERIOD then return false end
  local near = due
  if block and not near and (block.revision == revision or not M.freshNear(p.x, p.y)) then return false end
  -- the same place again for new lawn; a new place when the car nears the edge (M.moveFor)
  local x0, y0
  if near then x0, y0 = mx, my
  elseif block then x0, y0 = block.x0, block.y0
  else x0, y0 = M.originFor(p.x, p.y) end
  M.workMove, M.workBeside = near and true or false, patch ~= nil and not near or nil
  M.gathered, pending = revision, {}
  -- the same place: the block keeps its scale if the lawn fits, and only what changed goes in
  -- (an emptied block, out of sight, is written whole)
  local keep = M.PATCH and block and not near and block.heights and not block.empty and block or nil
  -- a move (or the block written again in place): the cells near the car over what changed
  local old = M.MOVE == 'diff' and block and block.heights and block or nil
  -- (beside a patch: what differs from the block as the patch will leave it, M.extend)
  local from = keep and patch and not patch.refresh and patch or keep
  M.workAt, M.workFrames, M.workMs = now, 0, 0
  work = coroutine.create(function(pause)
    local heights, layers, base, range, squares, kept, holds = (M.GROUND and M.gatherGround or M.gather)(x0, y0, pause, keep)
    local r = {x0 = x0, y0 = y0, heights = heights, layers = layers, base = base, range = range, squares = squares,
      held = holds}
    if heights and kept then
      r.chunks, r.changed = M.diff(from.heights, from.layers, heights, layers, pause)
    end
    if heights and old and not r.chunks then
      -- (the car where it is now: the gathering took a second or so)
      local q = M.carP or p
      r.refresh = M.moveDiff(old, x0, y0, heights, layers, base, range, q.x, q.y, M.GROW_REACH, pause,
        block == old and patch or nil)
      table.sort(r.refresh, function(a, b)
        local ax, ay = x0 + (a[1] + a[3]) * M.SQUARE / 2 - q.x, y0 + (a[2] + a[4]) * M.SQUARE / 2 - q.y
        local bx, by = x0 + (b[1] + b[3]) * M.SQUARE / 2 - q.x, y0 + (b[2] + b[4]) * M.SQUARE / 2 - q.y
        return ax * ax + ay * ay < bx * bx + by * by
      end)
    end
    return r
  end)
  return false
end

-- The physics without the block (28.11): world.lua's collision rebuilds call this round
-- be:reloadCollision. The block goes PHYSICS_SINK m down for the call and back at once, so the
-- physics never has it: it lies under the drawn ground and its collision proxy, and only ever
-- made a moved block's old lawn a row of invisible steps until the next rebuild (turf_sync,
-- 25.11), which is why every move rebuilt the collision in its own frame. Returns the function
-- that puts it back, or nil.
M.PHYSICS_FREE = true
M.PHYSICS_SINK = 20000
function M.sinkForCollision()
  -- (also the block made ahead of its first lawn, M.warm: `block` is nil until then)
  if not M.PHYSICS_FREE or not scenetree then return nil end
  local tb = scenetree.findObject(M.NAME)
  if not tb then return nil end
  local pos = tb:getPosition()
  tb:setPosition(vec3(pos.x, pos.y, pos.z - M.PHYSICS_SINK))
  return function() tb:setPosition(pos) end
end

-- density ('low', 'normal', 'high' or a factor) and distance: the objects are made again
-- (after none, M.amount 'off': the covers come back over the block that stands, not at its next move)
function M.set(density, distance)
  local d, r = tonumber(density) or M.density, tonumber(distance) or M.distance
  if d == M.density and r == M.distance and (#covers > 0 or not block) then return end
  M.density, M.distance = d, r
  if #covers > 0 or block then
    if #covers > 0 then removeCovers() end
    if ensureCovers() and flushGroundCoverGrids then flushGroundCoverGrids(); note('flush:quality'); M.stale = false end
  end
end

function M.active() return M.enabled and M.real ~= false and not M.failed and ffi ~= nil and M.ready() end

-- The set of the place the car is in (M.SETS; world.lua says it every few seconds). A new set:
-- the covers of the old one go and the new one's are made, as after a move of the block.
-- (3.12, the user: the grass is drawn again all the time while driving.) Once the block has grass,
-- a new set is put in force only when the place has said it PLACE_AGREE times running: along the
-- edge of two climates' cells (the Köppen grid is coarse, a road runs along it for kilometres) the
-- set went back and forth every 5 s, and each change took every cover away and grew it again.
M.PLACE_AGREE = 4
function M.setPlace(name)
  local defs = M.SETS[name] or M.SETS.temperate
  if defs == M.DEFS then M.placeWant, M.placeSeen = nil, 0; return false end
  if block and #covers > 0 then
    if M.placeWant ~= defs then M.placeWant, M.placeSeen = defs, 0 end
    M.placeSeen = M.placeSeen + 1
    if M.placeSeen < M.PLACE_AGREE then return false end
  end
  M.placeWant, M.placeSeen = nil, 0
  M.DEFS, M.placeSet = defs, M.SETS[name] and name or 'temperate'
  stats.set = M.placeSet
  defsCache = {}
  if scenetree then
    removeCovers()
    note('place:' .. M.placeSet)
    if block and ensureCovers() and flushGroundCoverGrids then flushGroundCoverGrids(); note('flush:place'); M.stale = false end
  else
    covers, coverSet = {}, {}
  end
  return true
end

local function clear()
  removeCovers()
  local tb = scenetree and scenetree.findObject(M.NAME)
  if tb then pcall(function() tb:delete() end) end
  block, work, patch = nil, nil, nil
end

-- The texture pack in force (world.lua): the engine's grass is the real pack's. Every other
-- pack keeps the tufts it draws in its own colours; its tiles are built again at the switch.
function M.setReal(on)
  on = on and true or false
  if (M.real ~= false) == on then return end
  M.real = on
  if not on then
    clear()
    tiles, count, revision = {}, 0, revision + 1
    land.grids, land.count, M.heldRevision = {}, 0, M.heldRevision + 1
  end
end

-- The block as the land itself, on or off (M.GROUND): before the first tile is built, since the
-- generator's options follow it. The block in the game, if any, goes; the next is the new size.
-- set: {physics = the block is the ground the wheels stand on, detail = the ground's fine relief}
function M.setGround(on, set)
  on = on and true or false
  local G = M.GROUND_SET
  if on then G.physics, G.detail = set and set.physics and true or false, set and set.detail and true or false end
  if on == M.GROUND then return end
  if on then
    G.was = {n = M.N, sink = M.SINK, edge = M.EDGE, budget = M.BUDGET, patchMax = M.PATCH_MAX, free = M.PHYSICS_FREE}
    M.N, M.SINK, M.EDGE, M.BUDGET, M.PATCH_MAX = G.n, G.sink, G.edge, G.budget, G.patchMax
    if G.physics then M.PHYSICS_FREE = false end
    -- (the drawn family has every layer: an older planet's missing ones do not matter to it)
    M.ready()
    if M.landReady() then
      G.was.layers = {M.woodLayers, M.vergeLayer, M.rockLayers, M.bareLayers, M.townLayers}
      M.woodLayers, M.vergeLayer, M.rockLayers, M.bareLayers, M.townLayers = true, true, true, true, true
    end
  elseif G.was then
    if G.was.layers then M.woodLayers, M.vergeLayer, M.rockLayers, M.bareLayers, M.townLayers = unpack(G.was.layers) end
    M.N, M.SINK, M.EDGE, M.BUDGET, M.PATCH_MAX = G.was.n, G.was.sink, G.was.edge, G.was.budget, G.was.patchMax
    M.PHYSICS_FREE = G.was.free
  end
  M.GROUND = on
  stats.ground = on or nil
  clear()
  tiles, count, revision, pending = {}, 0, revision + 1, {}
  land.grids, land.count, M.heldRevision = {}, 0, M.heldRevision + 1
end

-- The player's switch (world.lua option 'turf'). Off: the grass and its block go; the lawns of
-- tiles built from then on are tufts again (detail.lua), those already here stay bare until then.
function M.setEnabled(on)
  on = on and true or false
  if on == M.enabled then return end
  M.enabled = on
  if not on then clear() end
end

-- The level ended: its objects and the stock materials loaded for it went with it.
function M.reset()
  tiles, count, revision, block, work, pending, patch = {}, 0, 0, nil, nil, {}, nil
  land.grids, land.count, M.heldRevision = {}, 0, M.heldRevision + 1
  covers, coverSet, defsCache, loadedMaterials = {}, {}, {}, {}
  M.readyState, M.at, M.failed, M.tune, M.off, M.woodLayers = nil, nil, nil, nil, nil, nil
  M.landState = nil
  M.still, M.speed, M.lastP, M.slowSince, M.fastSince, M.coversLeft, M.coverAt = nil, nil, nil, nil, nil, nil, nil
  M.stale, M.standSince, M.standFlush = nil, nil, nil
  M.vx, M.vy, M.tx, M.ty, M.tt, M.workMove, M.placeWant, M.placeSeen = nil, nil, nil, nil, nil, nil, nil, 0
  M.DEFS, M.placeSet, stats.set = M.SETS.temperate, nil, nil
  stats.moves, stats.patches, stats.squares, stats.error = 0, 0, 0, nil
end

return M
