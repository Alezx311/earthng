-- Shared, deterministic quality policy. No engine graphics settings are changed.
local M = {}
-- Crowns a tile: a third of what they were until 23.11 (700 / 1800 / 2400 near, 120 / 400 / 800
-- far). The user: driving through a wood nothing is seen but trunks, and a park reads as a wood.
-- The generator thins its lattice by the same third (generator.lua VEG.thin), so a small wood
-- that never reached the cap is thinner too. M.REV marks a tune that counts crowns this way;
-- M.migrate brings a saved one over once.
local anchors = {
  {nearM=800, farM=1400, maxTrees=233, maxFarTrees=40, maxGrass=2600, maxRocks=70,
    forestSpacing=8, groundSpacing=12, grassM=45, rockM=220, grassBudget=600, rockBudget=250, propSpacing=30},
  {nearM=1000, farM=2400, maxTrees=600, maxFarTrees=133, maxGrass=4000, maxRocks=120,
    forestSpacing=6, groundSpacing=8, grassM=100, rockM=500, grassBudget=9000, rockBudget=700, propSpacing=12},
  {nearM=1400, farM=4000, maxTrees=800, maxFarTrees=267, maxGrass=4800, maxRocks=200,
    forestSpacing=5, groundSpacing=6, grassM=220, rockM=900, grassBudget=14000, rockBudget=1600, propSpacing=6},
}
M.REV = 2
local function number(v, default, lo, hi)
  v = tonumber(v)
  if not v or v ~= v or v == math.huge or v == -math.huge then v = default end
  return math.floor(math.max(lo, math.min(hi, v)) + .5)
end
M.number = number
-- The level a 0-100 quality of before the switch (30.11) stands for: its old name's (M.name).
-- Level 1 is below anything that scale had, so nobody arrives at it without choosing it.
local function levelOfQuality(q)
  q = number(q, 50, 0, 100)
  if q < 40 then return 2 elseif q < 65 then return 3 elseif q < 90 then return 4 end
  return 5
end
function M.preset(detail, distance)
  detail, distance = number(detail, 50, 0, 100), number(distance, detail, 0, 100)
  -- parkedCars: the game's parked cars kept round the player (parking.lua); 0 disables parked cars
  local out = {quality=detail, detail=detail, distance=distance, groundTrees=true, parkedCars=8, rev=M.REV,
    level=levelOfQuality(detail)}
  for key in pairs(anchors[1]) do
    local q = (key == 'nearM' or key == 'farM' or key == 'grassM' or key == 'rockM') and distance or detail
    local a = q < 50 and 1 or 2
    local f = (q - (a - 1) * 50) / 50
    out[key] = math.floor(anchors[a][key] + (anchors[a+1][key] - anchors[a][key]) * f + .5)
  end
  return out
end
function M.clamp(tune)
  local t, out = type(tune) == 'table' and tune or {}, M.preset(50)
  local limits = {nearM={400,4000}, farM={800,8000}, maxTrees={0,2400}, maxFarTrees={0,1200},
    maxGrass={0,4800}, maxRocks={0,200}, forestSpacing={4,24}, groundSpacing={4,30},
    grassM={0,220}, rockM={0,900}, grassBudget={0,14000}, rockBudget={0,1600},
    quality={0,100}, detail={0,100}, distance={0,100}, parkedCars={0,24}, propSpacing={0,60}, level={1,5}}
  -- (a tune without its level, one saved before the switch: the level of its quality)
  if t.level == nil and t.quality ~= nil then out.level = levelOfQuality(t.quality) end
  for key, range in pairs(limits) do out[key] = number(t[key], out[key], range[1], range[2]) end
  out.groundTrees = t.groundTrees ~= false and t.groundTrees ~= 0
  out.farM = math.max(out.nearM, out.farM)
  out.maxFarTrees = math.min(out.maxTrees, out.maxFarTrees)
  return out
end
-- A tune saved before M.REV counted crowns as they were planted then: a third of each cap, once.
-- Returns a copy (the same table when there is nothing to do, nil for no table).
function M.migrate(tune)
  if type(tune) ~= 'table' then return nil end
  if (tonumber(tune.rev) or 1) >= M.REV then return tune end
  local out = {}
  for key, value in pairs(tune) do out[key] = value end
  for _, key in ipairs({'maxTrees', 'maxFarTrees'}) do
    local v = tonumber(out[key])
    if v and v == v then out[key] = math.floor(v / 3 + .5) end
  end
  out.rev = M.REV
  return out
end
-- The generator's modes (world.lua's option `mode`, native.lua M.setMode):
--   auto        detail by the car's speed, as the scheduler has always done;
--   extreme     every setting at its top (M.extreme) and nothing held back for speed;
--   screenshot  extreme, and the land drawn SHOT.reach m on along the camera's look.
M.MODES = {'auto', 'extreme', 'screenshot'}
M.SHOT = {reach = 10000, half = 35, near = 2500, nearHalf = 28}
function M.mode(name)
  for _, known in ipairs(M.MODES) do if known == name then return known end end
  return 'auto'
end
-- The tune a mode runs with: the player's own in auto, everything at its top otherwise. The
-- crowns keep the top preset's (reduced) numbers: the user asked for all but the trees.
function M.modeTune(tune, mode)
  if M.mode(mode) == 'auto' then return tune end
  local out = M.preset(100, 100)
  out.parkedCars = type(tune) == 'table' and tune.parkedCars or out.parkedCars
  if type(tune) == 'table' and (tune.groundTrees == false or tune.groundTrees == 0) then out.groundTrees = false end
  return out
end
function M.name(q)
  if q <= 15 then return 'Potato' elseif q < 40 then return 'Low' elseif q < 65 then return 'Balanced'
  elseif q < 90 then return 'High' else return 'OASIS' end
end

-- The player's switch (30.11): five levels in place of the 0-100 scale. A level is everything
-- the world costs, set together: how far it is built, how dense, which layers are drawn at all,
-- how many workers build it, and the most traffic and people it is offered with.
--   1  a machine at the game's own minimum (an office PC): the road, the ground, plain houses
--      and a few trees, 400 m round the car;
--   2  the old scale's lowest; 3 its middle (the default); 4; 5 its top.
-- quality: the old scale's number the level's row is made from (M.preset); tune: what the row
-- says otherwise; layers: the layers it draws (M.LAYERS; the player may switch each);
-- turf: the engine's grass; cap: the most of each traffic setting the level starts with (a
-- setting above it comes down when the level is chosen, and comes back with a level that
-- allows it again; the player may raise it by hand at any level); parked cars are a setting
-- of their own, so a level's row leaves the tune's parkedCars alone;
-- pool: worker VMs at the next landing (world.lua M.poolSize is the most); lights: real lights
-- moved onto the lamps nearest the camera at night (world.lua LIMIT.night; 0: the lanterns glow
-- but light nothing).
M.LAYERS = {'trees', 'grass', 'props', 'facades', 'roadDetail', 'farDecor'}
M.LEVELS = {
  {name = {uk = 'Мінімальна', en = 'Minimum'}, quality = 0,
    tune = {nearM = 400, farM = 800, maxTrees = 90, maxFarTrees = 0, maxGrass = 0, maxRocks = 0, forestSpacing = 14,
      groundSpacing = 24, grassM = 0, rockM = 0, grassBudget = 0, rockBudget = 0, propSpacing = 0},
    layers = {trees = true, grass = false, props = false, facades = false, roadDetail = false, farDecor = false},
    turf = false, cap = {walkers = 0, flow = 0, flowReal = 0, trafficAmount = 0, parkedCars = 0}, pool = 3, lights = 0},
  {name = {uk = 'Низька', en = 'Low'}, quality = 15, tune = {},
    layers = {trees = true, grass = true, props = true, facades = false, roadDetail = true, farDecor = true},
    turf = false, cap = {walkers = 100, flow = 100, flowReal = 4, trafficAmount = 4, parkedCars = 0}, pool = 5, lights = 8},
  {name = {uk = 'Збалансована', en = 'Balanced'}, quality = 50, tune = {},
    layers = {trees = true, grass = true, props = true, facades = true, roadDetail = true, farDecor = true},
    turf = true, cap = {}, pool = 8, lights = 24},
  {name = {uk = 'Висока', en = 'High'}, quality = 75, tune = {},
    layers = {trees = true, grass = true, props = true, facades = true, roadDetail = true, farDecor = true},
    turf = true, cap = {}, pool = 8, lights = 32},
  {name = {uk = 'Максимальна', en = 'Maximum'}, quality = 100, tune = {},
    layers = {trees = true, grass = true, props = true, facades = true, roadDetail = true, farDecor = true},
    turf = true, cap = {}, pool = 8, lights = 40},
}
function M.levelIndex(n)
  n = tonumber(n)
  if not n or n ~= n then return 3 end
  return math.max(1, math.min(#M.LEVELS, math.floor(n + .5)))
end
-- the tune of a level: its row of the old scale with what the level says over it
function M.level(n)
  n = M.levelIndex(n)
  local L = M.LEVELS[n]
  local out = M.preset(L.quality)
  for key, value in pairs(L.tune) do out[key] = value end
  out.level = n
  return out
end
-- the level a tune belongs to: its own word, else its old quality's
function M.levelOf(tune)
  if type(tune) ~= 'table' then return 3 end
  if tune.level ~= nil then return M.levelIndex(tune.level) end
  return levelOfQuality(tune.quality)
end
-- true when a tune no longer is its level's row (the player moved a slider of the advanced group)
function M.custom(tune)
  if type(tune) ~= 'table' then return false end
  local row = M.level(M.levelOf(tune))
  for key, value in pairs(row) do
    if key ~= 'rev' and key ~= 'parkedCars' and tune[key] ~= nil and tune[key] ~= value then return true end
  end
  return false
end
-- the layers a level draws, as a new table
function M.layers(n)
  local out = {}
  for name, on in pairs(M.LEVELS[M.levelIndex(n)].layers) do out[name] = on end
  return out
end
-- A tune with the switched-off layers taken out of it (a copy; the player's own tune keeps its
-- numbers for when the layer comes back): no trees, no grass and rocks, no street furniture.
-- The other layers are the generator's options (native.lua M.layers).
function M.withLayers(tune, layers)
  if type(tune) ~= 'table' or type(layers) ~= 'table' then return tune end
  if layers.trees ~= false and layers.grass ~= false and layers.props ~= false then return tune end
  local out = {}
  for key, value in pairs(tune) do out[key] = value end
  if layers.trees == false then out.maxTrees, out.maxFarTrees, out.groundTrees = 0, 0, false end
  if layers.grass == false then
    out.maxGrass, out.grassBudget, out.grassM, out.maxRocks, out.rockBudget, out.rockM = 0, 0, 0, 0, 0, 0
  end
  if layers.props == false then out.propSpacing = 0 end
  return out
end
return M
