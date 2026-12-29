-- A house from parts.
--
-- houses.lua says what a house of a region is made of: its wall, its roof and its windows. That
-- still left every house a box under a lid with flat pictures of windows on it, and a street of
-- them a row of boxes. This module is what stands on, by and around the box: the roof's edge
-- (fascia, barge boards, a boxed soffit, a ridge cap, gutters), the way in (steps, a canopy on
-- brackets, a porch under its own gable, a glazed veranda, a porch along the whole front), what
-- was built on later (a lean-to shed, a garage, a conservatory, a carport), what breaks the roof
-- (dormers, roof windows, a brick stack, a steel flue, an outside stack up a gable wall, solar
-- panels, a water tank) and what hangs on the walls (corner boards and quoins, shutters, window
-- surrounds, a dish, an air conditioner, the yellow gas pipe of a Ukrainian street).
--
-- A recipe (M.recipe) deals a house its parts by its style's family, its own hash and the detail
-- of the build; M.build draws them once the walls and the roof are there. Every part is a few
-- quads in the tile's mesh: a house gains 60-250 triangles, a tile of a village 20-50 thousand.
-- Small things are painted from one atlas (home_trim: paints, a louvred shutter, a solar panel,
-- a roof window, a tank), the rest from what the house is built of.
--
-- The generator calls in: BLD.homeRecipe (before the walls), BLD.openings (M.window, a window's
-- shutters and surround), pitchedRoof (the roof's numbers in dress.roofInfo), BLD.home (after
-- the roof). Off: options.homes = false, or E2R_HOMES = false in the game's console.
local M = {}
local NONE = {}
local floor, min, max, sqrt, abs, tan, rad, cos, sin, pi = math.floor, math.min, math.max, math.sqrt, math.abs,
  math.tan, math.rad, math.cos, math.sin, math.pi

M.ART = '/e2r_stream/fast-art/v10/real/home_trim.color.dds'
M.KIND = 'home_trim'
-- the paint atlas (fast_art.home_art): 8 x 4 cells
M.CELL = {white = 0, cream = 1, grey = 2, anthracite = 3, darkbrown = 4, brown = 5, wood = 6, blue = 7,
  green = 8, teal = 9, oxide = 10, ochre = 11, black = 12, zinc = 13, concrete = 14, gas = 15,
  solar = 16, skylight = 17, tank_steel = 18, tank_black = 19, tank_blue = 20,
  louvre_white = 21, louvre_brown = 22, louvre_green = 23, louvre_blue = 24, vent = 25, glass = 26,
  terracotta = 27, rust = 28, poly = 29, rebar = 30, louvre_dark = 31}
M.COLS, M.ROWS, M.PAD = 8, 4, .008
-- Cut-outs (home_deco.py): a vine, pots, the washing, ironwork, an aerial, each a picture with
-- its own outline on one quad. name -> {u0, v0, u1, v1, metres wide, metres high}
local DECO = NONE
do
  local ok, t = pcall(require, 'ge/extensions/e2r/home_deco')
  if ok and type(t) == 'table' and type(t.cells) == 'table' then DECO = t.cells end
end
M.DECO = DECO
M.DECO_ART = '/e2r_stream/fast-art/v10/real/home_deco.color.dds'
M.DECO_KIND = 'home_deco'

local HMOD = 2147483647
local function ih(seed, a, b)
  local h = (seed * 1000003 + a) % HMOD
  h = (h * 1000003 + (b or 0)) % HMOD
  h = (h * 48271 + 11) % HMOD
  return (h * 48271 + 7) % HMOD
end
M.ih = ih
-- a share of houses: true for `share` of the hashes under this salt
local function chance(h, salt, share)
  return share and share > 0 and ih(h, salt) % 1000 < share * 1000 or false
end
-- a number between lo and hi by the hash
local function range(h, salt, lo, hi)
  return lo + (hi - lo) * (ih(h, salt) % 1000) / 999
end
local function words(spec)
  local out = {}
  for name, weight in spec:gmatch('(%S+) (%d+)') do
    for _ = 1, tonumber(weight) do out[#out + 1] = name end
  end
  return out
end
local function pick(h, salt, list)
  return list[ih(h, salt) % #list + 1]
end

-- ---------------------------------------------------------------------------------------------
-- Families of styles (houses.lua's names by their prefix) and what a house of each is dealt.
--   entry: the way in. stoop (steps and a landing), canopy (a small roof on brackets), gable (a
--     porch under its own gable on posts), veranda (a glazed room before the door), front (a
--     porch along the wall under a shed roof on posts), none
--   side: what is built on to another wall. shed, garage, glass (a conservatory), carport, none
--   trim: the paint of boards, posts and frames
--   the rest are shares of houses: dormer, skylight, flue (a steel flue for a brick stack),
--   stack (an outside stack up a gable wall), pots, shutters, surround, quoins, corner (corner
--   boards), dish, ac, gas, solar, tank, rebar (starter bars over a flat roof), gutter, ridge
M.FAMILY = {ua = 'east', ru = 'east', bal = 'east', cau = 'east', ca = 'steppe', mn = 'east',
  ce = 'central', bk = 'central', we = 'west', al = 'alpine', uk = 'british', nd = 'nordic', md = 'med',
  us = 'us', za = 'us', la = 'latin', jp = 'japan', kr = 'japan', cn = 'china', ['in'] = 'south', hm = 'south',
  se = 'tropic', me = 'arid', af = 'africa', zb = 'africa', au = 'oz'}
M.RECIPES = {
  east = {entry = 'veranda 5 gable 3 canopy 3 stoop 1', side = 'shed 3 garage 1 none 5', trim = 'white 3 brown 3 blue 3 green 2 darkbrown 1',
    dormer = .04, skylight = 0, flue = .35, shutters = .12, surround = .25, quoins = .3, dish = .4, gas = .45, gutter = .3, ridge = .8},
  steppe = {entry = 'veranda 3 front 3 canopy 2 stoop 2', side = 'shed 3 none 5', trim = 'blue 3 white 3 brown 2 green 1',
    flue = .2, shutters = .2, surround = .3, quoins = .2, dish = .4, gas = .3, ridge = .7},
  central = {entry = 'canopy 4 gable 3 stoop 2 veranda 1', side = 'garage 2 shed 2 none 5', trim = 'white 3 brown 3 darkbrown 2 anthracite 1',
    dormer = .22, skylight = .15, flue = .25, shutters = .1, quoins = .1, dish = .35, ac = .12, solar = .1, gutter = .7, ridge = .5,
    stacks = 'render 3 brick 2'},
  west = {entry = 'canopy 4 gable 3 stoop 3', side = 'garage 3 gwing 1 wing 1 glass 1 shed 1 none 5', trim = 'white 4 brown 2 anthracite 2 green 1 grey 1',
    dormer = .3, skylight = .2, shutters = .45, pots = .3, dish = .2, solar = .15, gutter = .9, ridge = .3},
  alpine = {entry = 'gable 4 canopy 3 front 2 stoop 1', side = 'garage 2 shed 2 none 5', trim = 'darkbrown 4 brown 3 wood 2',
    dormer = .15, shutters = .6, dish = .2, solar = .15, gutter = .8, balcony = .6, stacks = 'render 3 brick 1'},
  british = {entry = 'gable 4 canopy 3 stoop 3', side = 'glass 2 garage 2 shed 1 none 5', trim = 'white 6 anthracite 1 green 1',
    dormer = .15, skylight = .12, pots = .8, stack = .1, bay = .35, dish = .35, gutter = .9, ridge = .4},
  nordic = {entry = 'gable 5 veranda 2 front 2 stoop 1', side = 'garage 2 shed 2 none 5', trim = 'white 7 grey 1',
    dormer = .25, corner = .85, surround = .85, flue = .5, gutter = .8, ridge = .4, stacks = 'brick 2 metal 2'},
  med = {entry = 'canopy 3 front 3 stoop 3 gable 1', side = 'shed 1 garage 1 none 6', trim = 'brown 3 green 3 white 2 blue 1 darkbrown 1',
    shutters = .55, dish = .3, ac = .35, tank = .3, solar = .15, pots = .2, rebar = .5, porch = 'piers', stacks = 'render 4 brick 1', pergola = .35},
  us = {entry = 'front 5 gable 4 stoop 2 canopy 1', side = 'gwing 4 garage 3 wing 1 carport 1 shed 1 none 3', trim = 'white 7 cream 1 grey 1 anthracite 1',
    dormer = .2, stack = .3, shutters = .4, surround = .7, corner = .6, ac = .45, dish = .15, solar = .08, gutter = .8, ridge = .2,
    stacks = 'brick 3 metal 1'},
  latin = {entry = 'front 3 canopy 3 stoop 3 none 1', side = 'carport 2 shed 1 none 6', trim = 'white 3 brown 2 blue 2 green 2 oxide 1',
    tank = .6, rebar = .6, dish = .3, ac = .15, surround = .3, porch = 'piers', stacks = 'render 1', pergola = .15},
  japan = {entry = 'canopy 5 gable 3 stoop 2', side = 'carport 4 shed 1 none 4', trim = 'anthracite 3 darkbrown 3 white 2 grey 2',
    ac = .8, dish = .15, solar = .2, gutter = .9, balcony = .55, ridge = .5},
  china = {entry = 'canopy 3 front 3 stoop 3 gable 1', side = 'shed 2 none 6', trim = 'darkbrown 3 oxide 3 white 2 grey 2',
    ac = .6, tank = .35, solar = .3, dish = .2, surround = .3, ridge = .5, porch = 'piers'},
  south = {entry = 'front 4 canopy 3 stoop 3', side = 'shed 1 none 6', trim = 'white 3 blue 2 green 2 oxide 2 ochre 1',
    tank = .7, rebar = .5, ac = .25, dish = .4, surround = .4, porch = 'piers', stacks = 'render 1'},
  tropic = {entry = 'front 6 canopy 2 stoop 2', side = 'carport 2 shed 1 none 5', trim = 'white 3 brown 3 green 2 teal 2 blue 1',
    tank = .3, ac = .3, dish = .35, shutters = .2},
  arid = {entry = 'stoop 4 canopy 3 front 2 none 1', side = 'shed 1 none 7', trim = 'white 3 brown 2 green 2 blue 2 ochre 1',
    tank = .75, rebar = .6, ac = .5, dish = .6, solar = .1, porch = 'piers', stacks = 'render 1', pergola = .3},
  africa = {entry = 'front 4 stoop 4 canopy 2', side = 'shed 1 none 7', trim = 'white 3 blue 2 green 2 brown 2 oxide 1',
    tank = .25, rebar = .3, dish = .25, surround = .2, porch = 'piers'},
  oz = {entry = 'front 7 gable 2 stoop 1', side = 'carport 3 garage 2 gwing 2 shed 1 none 3', trim = 'white 6 cream 2 green 1 oxide 1',
    tank = .35, ac = .45, solar = .3, dish = .2, gutter = .9, corner = .5, surround = .5, ridge = .6, stacks = 'brick 2 metal 2'},
}
-- a style's own word over its family's
M.STYLE = {
  ua_khata = {entry = 'veranda 5 gable 2 canopy 3 stoop 2', trim = 'blue 4 green 3 white 2 brown 2', shutters = .3, surround = .45,
    quoins = .35, gas = .3, dish = .3, flue = .1, gutter = .05, dormer = 0, laced = .15, vine = .4, balcony = 0},
  ua_wood = {entry = 'veranda 6 gable 2 canopy 2', trim = 'blue 3 green 3 white 3 brown 2', shutters = .35, surround = .3, corner = .5,
    quoins = 0, gas = .3, flue = .1, gutter = .05, dormer = 0, laced = .4, balcony = 0},
  ua_brick = {entry = 'veranda 4 gable 3 canopy 3 stoop 1', quoins = .45, surround = .15, gas = .6},
  ua_cottage = {entry = 'gable 5 canopy 3 front 1 stoop 1', side = 'garage 3 gwing 2 shed 1 carport 1 none 4', balcony = .3, bay = .06, trim = 'white 3 brown 3 anthracite 2 darkbrown 2',
    dormer = .3, skylight = .3, flue = .7, shutters = 0, surround = .2, quoins = .15, ac = .35, solar = .12, gas = .5, gutter = .9, ridge = .3},
  ua_unfinished = {entry = 'stoop 5 none 3 canopy 2', side = 'none 1', quoins = 0, surround = 0, shutters = 0, dish = .1, gas = .15, gutter = 0, flue = .5,
    vine = 0, pot = 0, box = 0, thing = .5, things = 'tools 3 barrel 2 ladder 2 jerrycans 1', balcony = 0},
  ru_izba = {entry = 'veranda 6 gable 3 canopy 1', trim = 'blue 3 green 3 white 3 brown 1', shutters = .4, surround = .5, corner = .4, quoins = 0, gas = .25,
    laced = .45, balcony = 0, things = 'firewood 4 bench 3 barrel 2 tools 2 kennel 2 ladder 1'},
  ce_new = {entry = 'canopy 4 gable 3 stoop 2 front 1', side = 'garage 3 gwing 2 carport 1 none 4', aerial = .05, trim = 'anthracite 3 white 3 brown 2', dormer = .2, skylight = .35,
    flue = .7, solar = .25, shutters = 0},
  we_modern = {entry = 'canopy 5 stoop 4', side = 'garage 3 gwing 1 carport 2 none 3', aerial = 0, box = .05, bay = 0, trim = 'anthracite 5 white 2 grey 2', shutters = 0, pots = 0, solar = .35, skylight = .3, dormer = .1},
  we_timber = {shutters = .6, dormer = .4},
  uk_cottage = {entry = 'gable 5 canopy 3 stoop 2', dormer = .4, pots = .9, bay = .1},
  us_brick = {entry = 'gable 5 stoop 3 front 2', stack = .45, corner = 0, porch = 'columns', laced = 0},
  us_stucco = {entry = 'front 3 gable 3 stoop 3 canopy 1', trim = 'white 3 brown 3 cream 2 darkbrown 1', corner = 0, shutters = .15, stack = .1, tank = 0},
  us_adobe = {entry = 'front 5 stoop 3', side = 'carport 2 none 5', trim = 'brown 4 teal 2 white 1', corner = 0, shutters = 0, surround = 0, stack = 0, gutter = 0,
    porch = 'piers', pergola = .6, cooler = .5, planters = 'pots_cactus 5 pots_tins 1', pot = .6, vines = 'vine_bougain 2 vine_trumpet 1', vine = .2, bay = 0,
    things = 'hang_chili 4 chairs 2 bench 2 bins 2 firewood 1', thing = 1.2, laced = 0, wreath = 0, box = 0, head = .1, heater = .1, stacks = 'render 1'},
  us_cabin = {entry = 'front 6 gable 2', side = 'shed 2 none 5', trim = 'darkbrown 4 brown 3 green 1', corner = 0, surround = 0, shutters = .1, stack = .5, flue = .5,
    things = 'firewood 6 bench 2 tools 2 barrel 1', thing = 1.4, bay = 0, stacks = 'metal 3 brick 2'},
  jp_old = {entry = 'canopy 5 front 2 stoop 2', trim = 'darkbrown 5 brown 2', balcony = .2, solar = .05, pot = .85, blind = .3, heater = .05},
  md_white = {trim = 'blue 6 teal 2 green 1 brown 1', shutters = .6, tank = .5, solar = .4, vines = 'vine_bougain 8 vine_jasmine 1', vine = .55, outstair = .3, heater = .5},
  la_colonial = {entry = 'front 5 canopy 2 stoop 2', trim = 'brown 3 green 3 blue 2 white 2', rebar = 0, tank = .3, shutters = .4, porch = 'columns', balcony = .5, grille = .55,
    grilles = 'grille_reja 1', rails = 'rail_iron 2 rail_iron2 1 rail_wood 1'},
  af_shack = {entry = 'none 3 stoop 2', side = 'none 1', tank = 0, rebar = 0, dish = .1, grille = 0, aerial = .1, butt = .1, pot = .05, vine = 0},
  se_bamboo = {entry = 'front 6 stoop 2', side = 'none 1', ac = 0, tank = 0, grille = 0, aerial = .1, awning = 0, porch = 'posts'},
  au_weatherboard = {entry = 'front 8 gable 1 stoop 1', laced = .5},
  au_brick = {side = 'gwing 3 carport 3 garage 2 none 3', laced = .08, porch = 'piers'},
  us_siding = {laced = .15},
  uk_brick = {things = 'bins 6 bike 2 bench 1'},
  za_suburb = {grille = .5, grilles = 'grille_bars 1', butt = .25, wreath = 0, things = 'bins 4 chairs 2 bench 1 bike 1', porch = 'columns'},
  al_chalet = {things = 'firewood 7 bench 3 tools 1'},
  nd_iceland = {ladder = .2, vine = 0},
  mn_wood = {laced = .2, things = 'firewood 3 barrel 2 tools 2 bike 1', aerial = .5},
  cn_tile = {lantern = .45},
  kr_villa = {lantern = 0, things = 'scooter 3 bike 3 hang_chili 2 tools 1', heater = .15, planters = 'pots_mixed 3 pots_bonsai 1 pots_tins 2'},
  se_shophouse = {balcony = .5, awning = .35},
  in_kutcha = {head = 0, shade = 0, heater = 0, balcony = 0, outstair = 0, grille = .1},
  me_mud = {head = .2, heater = .15, balcony = 0, grille = .1, aerial = .15},
  af_mud = {grille = 0, aerial = .05, butt = .05},
  la_wood = {laced = .35, lace = 'lace_white 1', grille = .15},
  se_wood = {laced = .3},
  zb_coral = {vines = 'vine_bougain 3 vine_jasmine 1', vine = .3, grille = .3},
}
-- What stands about a family's houses and hangs on them: the cut-outs of home_deco.py and the
-- parts that go with a way of living. Lists are 'cell weight' words, the rest shares of houses
-- (a recipe's and a style's own word stand over these).
--   vines (up a wall), pots (by the door), wash (on a line), things (against a wall), rails (a
--   balcony's front), grilles (a window's), boxes (window boxes), lace (fretwork under eaves)
--   vine, pot, washing, box, awning, grille, laced, aerial, vane, wreath, lantern, blind: shares
--   thing: one thing against a wall, and over 1 a second for the rest of the share
--   heater (a solar water heater), cooler (an evaporative cooler on the roof), ladder (a roof
--   ladder), head (a stair's head room on a flat roof), shade (a shelter on it), roofwash,
--   outstair (a stair up the outside), butt (a rain tank by the wall), meshdish, bay, balcony
M.LIVING = {
  east = {vines = 'vine_grape 5 vine_ivy 1 vine_red 1 vine_rose 1', planters = 'pots_geranium 2 pots_mixed 2 pots_tub 1',
    wash = 'laundry_mix 3 laundry_white 2 laundry_work 2 laundry_kids 1',
    things = 'bench 3 firewood 2 barrel 2 bike 2 tools 2 kennel 2 beehives 1 ladder 1 hang_corn 1',
    rails = 'rail_iron 2 rail_baluster 2 rail_steel 1', grilles = 'grille_bars 1', lace = 'lace_blue 2 lace_blue2 1 lace_pale 1',
    boxes = 'box_geranium 1 box_petunia 1', vine = .3, pot = .25, washing = .3, thing = .9, aerial = .35, box = .04, laced = .05, balcony = .1},
  steppe = {vines = 'vine_grape 4 vine_rose 1', planters = 'pots_tins 2 pots_mixed 1', wash = 'laundry_mix 3 laundry_white 1 laundry_kids 1',
    things = 'barrel 3 tools 2 bike 2 cylinders 2 bench 2 jerrycans 1 kennel 1', grilles = 'grille_bars 2 grille_ornate 1', lace = 'lace_blue 1',
    vine = .3, pot = .15, washing = .4, thing = .8, aerial = .4, grille = .15},
  central = {vines = 'vine_ivy 2 vine_red 2 vine_grape 2 vine_rose 2 vine_wisteria 1', planters = 'pots_geranium 3 pots_mixed 2 pots_tub 2 pots_hanging 1',
    wash = 'laundry_mix 2 laundry_white 1 laundry_rack 1', things = 'bins 3 bike 3 bench 2 firewood 2 tools 2 kennel 1 hang_corn 1',
    rails = 'rail_baluster 3 rail_iron 3 rail_steel 2 rail_wood 1', boxes = 'box_geranium 3 box_petunia 2 box_mixed 2 box_herbs 1',
    vine = .22, pot = .35, box = .22, washing = .15, thing = .7, aerial = .25, balcony = .3, awning = .06, bay = .04},
  west = {vines = 'vine_ivy 3 vine_wisteria 3 vine_rose 3 vine_red 2 vine_jasmine 1', planters = 'pots_geranium 3 pots_tub 3 pots_mixed 2 pots_hanging 2',
    wash = 'laundry_rack 2 laundry_mix 1', things = 'bins 4 bike 4 bench 2 tools 1', rails = 'rail_iron 3 rail_steel 2',
    boxes = 'box_geranium 3 box_petunia 3 box_mixed 2 box_herbs 2',
    vine = .3, pot = .45, box = .3, washing = .06, thing = .7, aerial = .15, awning = .1, bay = .12, vane = .03},
  alpine = {vines = 'vine_red 2 vine_ivy 1 vine_rose 1 vine_grape 1', planters = 'pots_geranium 4 pots_tub 2 pots_mixed 1', wash = 'laundry_mix 1 laundry_white 1',
    things = 'firewood 6 bench 3 bike 1 bins 1 tools 1', rails = 'rail_wood 3 rail_wood2 2', boxes = 'box_geranium 6 box_petunia 2 box_mixed 1',
    vine = .15, pot = .4, box = .75, washing = .06, thing = 1.2, aerial = .1, ladder = .08},
  british = {vines = 'vine_ivy 3 vine_wisteria 3 vine_rose 3 vine_red 2', planters = 'pots_hanging 4 pots_tub 3 pots_geranium 2 pots_mixed 2',
    wash = 'hoist 3 laundry_mix 2 laundry_white 1', things = 'bins 6 bike 2 bench 1 tools 1', rails = 'rail_iron 1',
    boxes = 'box_petunia 2 box_geranium 2 box_mixed 1', vine = .25, pot = .5, box = .12, washing = .15, thing = 1.1, aerial = .5, vane = .03, wreath = .06},
  nordic = {vines = 'vine_red 1 vine_rose 1', planters = 'pots_tub 2 pots_geranium 2 pots_mixed 1', wash = 'laundry_rack 1 laundry_white 1',
    things = 'bike 4 firewood 4 bins 2 bench 2 tools 1', lace = 'lace_white 1', boxes = 'box_geranium 1 box_petunia 1',
    vine = .06, pot = .3, box = .12, washing = .05, thing = .9, aerial = .15, ladder = .5, laced = .08, bay = .06, wreath = .05},
  med = {vines = 'vine_bougain 5 vine_grape 3 vine_jasmine 2 vine_trumpet 1 vine_wisteria 1',
    planters = 'pots_geranium 3 pots_tins 3 pots_cactus 2 pots_mixed 2 pots_palm 1', wash = 'laundry_mix 3 laundry_white 3 laundry_kids 1 laundry_rack 1',
    things = 'chairs 3 scooter 2 cylinders 2 bike 1 bench 1 barrel 1', rails = 'rail_iron 4 rail_iron2 2 rail_baluster 3 rail_baluster2 1',
    grilles = 'grille_reja 3 grille_bars 1', boxes = 'box_geranium 3 box_mixed 1',
    vine = .4, pot = .6, washing = .45, awning = .25, grille = .2, box = .1, thing = .7, aerial = .5, heater = .35, balcony = .5,
    outstair = .15, head = .25, shade = .3, roofwash = .2},
  us = {vines = 'vine_ivy 2 vine_rose 2 vine_red 1 vine_wisteria 1', planters = 'pots_hanging 3 pots_tub 2 pots_mixed 2 pots_geranium 1',
    wash = 'laundry_mix 1', things = 'bins 6 bench 2 bike 1 tools 1 chairs 1 firewood 1', lace = 'lace_white 1',
    boxes = 'box_petunia 2 box_geranium 1 box_mixed 1',
    vine = .1, pot = .35, box = .1, washing = .03, thing = .9, aerial = .1, vane = .04, wreath = .12, awning = .08, laced = .06, bay = .15},
  latin = {vines = 'vine_bougain 6 vine_trumpet 2 vine_jasmine 1', planters = 'pots_tins 3 pots_mixed 3 pots_cactus 2 pots_palm 2',
    wash = 'laundry_mix 4 laundry_kids 2 laundry_white 2 laundry_work 1', things = 'chairs 3 cylinders 3 barrel 2 scooter 2 bike 2 jerrycans 1',
    rails = 'rail_iron 3 rail_iron2 2 rail_baluster 3 rail_steel 1', grilles = 'grille_reja 3 grille_bars 3',
    vine = .3, pot = .5, washing = .55, grille = .45, awning = .08, thing = 1.0, aerial = .5, heater = .12, balcony = .35,
    outstair = .2, head = .35, shade = .2, roofwash = .35},
  japan = {vines = 'vine_ivy 1 vine_wisteria 1', planters = 'pots_bonsai 5 pots_mixed 3 pots_tub 1', wash = 'laundry_pole 4 laundry_futon 3',
    things = 'bike 6 scooter 2 tools 1', rails = 'rail_steel 3 rail_steel2 2', blind = .15,
    vine = .05, pot = .7, washing = .5, thing = .9, aerial = .55, heater = .1, awning = .04},
  china = {vines = 'vine_grape 2 vine_trumpet 1', planters = 'pots_mixed 3 pots_bonsai 2 pots_tins 1', wash = 'laundry_mix 3 laundry_pole 2 laundry_white 1',
    things = 'scooter 4 bike 3 hang_corn 3 hang_chili 2 chairs 1 barrel 1 tools 1', rails = 'rail_steel 3 rail_baluster 1',
    grilles = 'grille_bars 2 grille_ornate 1',
    vine = .1, pot = .45, washing = .5, grille = .25, thing = 1.2, aerial = .25, heater = .5, balcony = .3, lantern = .35, head = .2, roofwash = .2},
  south = {vines = 'vine_bougain 3 vine_jasmine 2 vine_trumpet 1', planters = 'pots_tins 2 pots_mixed 3 pots_palm 2', wash = 'laundry_sari 4 laundry_mix 3 laundry_kids 1',
    things = 'scooter 4 bike 3 cylinders 2 barrel 2 chairs 2', rails = 'rail_baluster 3 rail_iron 2 rail_steel 2', grilles = 'grille_ornate 4 grille_bars 2',
    vine = .15, pot = .4, washing = .6, grille = .5, thing = 1.1, aerial = .3, heater = .2, balcony = .4, outstair = .3, head = .5, shade = .25, roofwash = .5},
  tropic = {vines = 'vine_bougain 3 vine_trumpet 2 vine_jasmine 2', planters = 'pots_palm 3 pots_mixed 3 pots_tins 1', wash = 'laundry_mix 4 laundry_kids 2 laundry_white 1',
    things = 'scooter 6 bike 2 chairs 2 barrel 2 cylinders 2', lace = 'lace_white 1', grilles = 'grille_bars 2 grille_ornate 1', rails = 'rail_steel 1 rail_baluster 1 rail_lattice 2',
    vine = .25, pot = .6, washing = .55, grille = .25, awning = .15, thing = 1.3, aerial = .4, butt = .2, balcony = .15},
  arid = {vines = 'vine_bougain 3 vine_jasmine 2 vine_grape 2', planters = 'pots_cactus 2 pots_palm 2 pots_tins 2', wash = 'laundry_mix 3 laundry_white 2 laundry_kids 1',
    things = 'chairs 3 cylinders 2 barrel 2 jerrycans 1 scooter 1', rails = 'rail_baluster 3 rail_iron 2', grilles = 'grille_bars 2 grille_ornate 2 grille_reja 1',
    vine = .15, pot = .3, washing = .35, grille = .35, awning = .12, thing = .7, aerial = .3, heater = .6, cooler = .12, balcony = .3,
    outstair = .25, head = .5, shade = .3, roofwash = .4, meshdish = .12},
  africa = {vines = 'vine_bougain 2 vine_trumpet 1', planters = 'pots_tins 2 pots_mixed 1', wash = 'laundry_mix 4 laundry_kids 2 laundry_work 1',
    things = 'jerrycans 4 barrel 3 chairs 3 bike 2 cylinders 1 tools 1', grilles = 'grille_bars 3', rails = 'rail_steel 1',
    vine = .12, pot = .2, washing = .5, grille = .4, thing = 1.2, aerial = .3, butt = .3, meshdish = .06},
  oz = {vines = 'vine_bougain 2 vine_jasmine 2 vine_wisteria 1 vine_rose 1', planters = 'pots_mixed 2 pots_tub 2 pots_palm 1 pots_hanging 1', wash = 'hoist 6 laundry_mix 2',
    things = 'bins 6 bike 2 chairs 2 bench 1 tools 1', lace = 'lace_iron 2 lace_iron2 1 lace_white 1', boxes = 'box_mixed 1 box_petunia 1',
    vine = .15, pot = .35, washing = .4, thing = 1.1, aerial = .55, heater = .25, cooler = .1, butt = .35, laced = .2, awning = .3, bay = .08},
}
M.AWNINGS = {'awning_green', 'awning_red', 'awning_blue', 'awning_ochre'}
M.ROOF_AERIALS = {'antenna_yagi', 'antenna_yagi', 'antenna_fish'}
-- Garage variants in families that previously only added sheds or a carport.
M.REGIONAL_GARAGES = {latin = .19, japan = .18, china = .15, south = .12, tropic = .12, arid = .17, africa = .1}
M.LISTS = {vines = 'vineList', planters = 'potList', wash = 'washList', things = 'thingList', rails = 'railList', grilles = 'grilleList',
  boxes = 'boxList', lace = 'laceList', stacks = 'stackList'}
-- a shutter's cell and a tank's by the trim
M.LOUVRE = {white = 'louvre_white', cream = 'louvre_white', grey = 'louvre_white', brown = 'louvre_brown', darkbrown = 'louvre_brown',
  wood = 'louvre_brown', green = 'louvre_green', teal = 'louvre_green', blue = 'louvre_blue', anthracite = 'louvre_dark',
  oxide = 'louvre_brown', ochre = 'louvre_brown'}
M.TANKS = {'tank_black', 'tank_black', 'tank_blue', 'tank_steel'}

-- Detail of the build (quality 0..100) a part needs.
M.TIER = {parts = 40, dress = 50}
-- the eaves' board, and the roof a porch has when the house's own is not pitched
M.FASCIA = .16

local recipes = {}
local function recipeOf(style)
  local name = style and style.name or ''
  local r = recipes[name]
  if r then return r end
  local familyName = M.FAMILY[name:match('^[a-z]+') or ''] or 'central'
  local family = M.RECIPES[familyName] or M.RECIPES.central
  r = {}
  for k, v in pairs(M.LIVING[familyName] or NONE) do r[k] = v end
  for k, v in pairs(family) do r[k] = v end
  for k, v in pairs(M.STYLE[name] or NONE) do r[k] = v end
  r.family = familyName
  r.entries, r.sides, r.trims = words(r.entry), words(r.side), words(r.trim)
  for key, list in pairs(M.LISTS) do r[list] = words(r[key] or '') end
  recipes[name] = r
  return r
end
M.recipeOf = recipeOf

local env = {}
-- env: P (the generator's wallPoint), collide(scene, a, b, z0, z1), cellKind, repeats, scale
-- (metres a repeat of a wall kind), floor (a storey), cells (houses.lua's library)
function M.bind(e) env = e end

function M.enabled(options)
  options = options or NONE
  if options.homes ~= nil then return options.homes and true or false end
  if rawget(_G, 'E2R_HOMES') == false then return false end
  if options.realStyle == false then return false end
  if M.found == nil then M.found = (FS and FS:fileExists(M.ART)) and true or false end
  return M.found
end

-- What house h of a style is dealt. detail: the build's quality. A table the generator keeps in
-- the house's dress (dress.home), or nil below the detail any part needs.
-- Whether the planet has the cut-outs (options.homeDeco says so for a build without the game).
function M.decoOn(options)
  options = options or NONE
  if options.realStyle == false or next(DECO) == nil then return false end
  if options.homeDeco ~= nil then return options.homeDeco and true or false end
  if rawget(_G, 'E2R_HOME_DECO') == false then return false end
  if M.decoFound == nil then
    M.decoFound = FS and FS:fileExists(M.DECO_ART)
      and FS:fileExists('/e2r_stream/fast-art/v10/real/home_deco_o.data.dds') or false
  end
  return M.decoFound
end

function M.doorsOn(options)
  if options.homeDeco ~= nil then return options.homeDeco and options.homeDoors ~= false end
  if M.doorsFound == nil then
    M.doorsFound = FS and FS:fileExists('/e2r_stream/fast-art/v10/real/home_doors.json') or false
  end
  return M.doorsFound
end

-- one of a list by the hash, nil for an empty list or a cut-out the atlas does not hold
local function cutPick(h, salt, list)
  if not list or #list == 0 then return nil end
  local name = list[ih(h, salt) % #list + 1]
  return DECO[name] and name or nil
end

function M.recipe(style, h, detail, deco)
  if (detail or 50) < M.TIER.parts then return nil end
  local r = recipeOf(style)
  local dressy = (detail or 50) >= M.TIER.dress
  local trim = pick(h, 101, r.trims)
  local side = pick(h, 105, r.sides)
  if not deco then
    if side == 'gwing' then side = 'garage' end
    if side == 'wing' then side = 'shed' end
  end
  if deco and side == 'none' and #r.sides > 1 and chance(h, 106, M.REGIONAL_GARAGES[r.family]) then side = 'garage' end
  local home = {r = r, h = h, trimName = trim, trim = M.CELL[trim], entry = pick(h, 103, r.entries), side = side,
    dressy = dressy, louvre = M.CELL[M.LOUVRE[trim] or 'louvre_white']}
  home.dormer = chance(h, 107, r.dormer)
  home.skylight = not home.dormer and chance(h, 109, r.skylight)
  home.flue = chance(h, 111, r.flue)
  home.stack = chance(h, 113, r.stack)
  home.pots = chance(h, 115, r.pots)
  home.ridge = chance(h, 117, r.ridge)
  home.gutter = chance(h, 119, r.gutter)
  home.bay = chance(h, 121, r.bay)
  home.balcony = chance(h, 123, r.balcony)
  if dressy then
    home.shutters = chance(h, 131, r.shutters)
    home.surround = not home.shutters and chance(h, 133, r.surround)
    home.quoins = chance(h, 135, r.quoins)
    home.corner = not home.quoins and chance(h, 137, r.corner)
    home.dish = chance(h, 139, r.dish)
    home.ac = chance(h, 141, r.ac)
    home.gas = chance(h, 143, r.gas)
    home.solar = chance(h, 145, r.solar)
    home.tank = chance(h, 147, r.tank)
    home.rebar = chance(h, 149, r.rebar)
    if deco then
      home.deco = true
      home.head = chance(h, 151, r.head)
      home.shade = chance(h, 153, r.shade)
      home.outstair = chance(h, 155, r.outstair)
      home.heater = chance(h, 157, r.heater)
      home.cooler = chance(h, 159, r.cooler)
      home.butt = chance(h, 161, r.butt)
      home.pergola = chance(h, 163, r.pergola)
      home.vine = chance(h, 171, r.vine) and cutPick(h, 172, r.vineList) or nil
      home.pot = chance(h, 173, r.pot) and cutPick(h, 174, r.potList) or nil
      home.wash = chance(h, 175, r.washing) and cutPick(h, 176, r.washList) or nil
      local t = r.thing or 0
      home.things = (chance(h, 177, min(1, t)) and 1 or 0) + (chance(h, 178, t - 1) and 1 or 0) + (chance(h, 179, t * .2) and 1 or 0)
      home.box = chance(h, 181, r.box) and cutPick(h, 182, r.boxList) or nil
      home.awning = not home.box and chance(h, 183, r.awning) and cutPick(h, 184, M.AWNINGS) or nil
      home.grille = not home.shutters and not home.box and chance(h, 185, r.grille) and cutPick(h, 186, r.grilleList) or nil
      home.blind = not home.grille and chance(h, 187, r.blind) and DECO.blind_bamboo and 'blind_bamboo' or nil
      home.lace = chance(h, 189, r.laced) and cutPick(h, 190, r.laceList) or nil
      home.aerial = chance(h, 191, r.aerial) and cutPick(h, 192, M.ROOF_AERIALS) or nil
      home.vane = not home.aerial and chance(h, 193, r.vane) and DECO.vane and 'vane' or nil
      home.ladder = chance(h, 194, r.ladder) and DECO.ladder and true or false
      home.wreath = chance(h, 195, r.wreath) and DECO.wreath and true or false
      home.lantern = chance(h, 196, r.lantern) and DECO.lantern and true or false
      home.roofwash = chance(h, 197, r.roofwash) and cutPick(h, 198, r.washList) or nil
      home.meshdish = chance(h, 199, r.meshdish) and DECO.dish_mesh and true or false
      home.rail = cutPick(h, 200, r.railList)
    end
  end
  home.stackKind = home.deco and #r.stackList > 0 and pick(h, 165, r.stackList) or 'brick'
  return home
end

-- ---------------------------------------------------------------------------------------------
-- Drawing. A wall's frame w: a point s metres along it, o metres out from it.
local function wallOf(a, b, length)
  length = length or sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
  local tx, ty = (b[1] - a[1]) / length, (b[2] - a[2]) / length
  return {x = a[1], y = a[2], tx = tx, ty = ty, nx = ty, ny = -tx, L = length, a = a, b = b}
end
M.wallOf = wallOf
local function wp(w, s, o, z, u, v)
  return {w.x + w.tx * s + w.nx * o, w.y + w.ty * s + w.ny * o, z, u, v}
end
-- a frame that stands at (s, o) of w, turned a quarter (its `along` runs out from the wall)
local function turned(w, s, o, left)
  local x, y = w.x + w.tx * s + w.nx * o, w.y + w.ty * s + w.ny * o
  if left then return {x = x, y = y, tx = -w.nx, ty = -w.ny, nx = w.tx, ny = w.ty, L = 1} end
  return {x = x, y = y, tx = w.nx, ty = w.ny, nx = -w.tx, ny = -w.ty, L = 1}
end

-- a paint cell's middle, and its whole face
local function cellUV(cell)
  return (cell % M.COLS + .5) / M.COLS, (floor(cell / M.COLS) + .5) / M.ROWS
end
-- A piece into the scene. A house that lies whole inside its tile (home.inside, generator.lua)
-- writes its quads by scene.quad: no clipping to the tile, one normal, a third of the time of
-- scene.polygon, which a house on the tile's edge and every other shape still takes. An upward
-- face a car could land on (a built-on room's roof) goes by scene.polygon as well: only it puts
-- the piece into the roofs' collision proxy.
local fast = false
M.FAST = true   -- false: every piece by scene.polygon, as before the fast way (an A/B)
local function emit(scene, kind, pts, up)
  if fast and #pts == 4 and scene.quad then
    local a, b, c, d = pts[1], pts[2], pts[3], pts[4]
    local ux, uy, uz = b[1] - a[1], b[2] - a[2], b[3] - a[3]
    local vx, vy, vz = c[1] - a[1], c[2] - a[2], c[3] - a[3]
    local nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    local len2 = nx * nx + ny * ny + nz * nz
    if len2 > 1e-6 and not (up and len2 >= 64 and abs(nz) > .7 * sqrt(len2)) then
      if up and nz < 0 then b, d = d, b end
      return scene.quad(kind, a, b, c, d)
    end
  end
  if fast and scene.triangle and not up then
    -- (a triangle, and a small convex piece as a fan of them)
    for k = 2, #pts - 1 do scene.triangle(kind, pts[1], pts[k], pts[k + 1], false) end
    return
  end
  scene.polygon(kind, pts, up)
end
local function flat(scene, cell, pts, up)
  local u, v = cellUV(cell)
  for k = 1, #pts do pts[k][4], pts[k][5] = u, v end
  emit(scene, M.KIND, pts, up or false)
end
-- a cell's picture on a quad: bottom left, bottom right, top right, top left
local function pictured(scene, cell, p1, p2, p3, p4, up)
  local u0, v0 = (cell % M.COLS) / M.COLS + M.PAD, floor(cell / M.COLS) / M.ROWS + M.PAD * 2
  local u1, v1 = (cell % M.COLS + 1) / M.COLS - M.PAD, (floor(cell / M.COLS) + 1) / M.ROWS - M.PAD * 2
  p1[4], p1[5], p2[4], p2[5], p3[4], p3[5], p4[4], p4[5] = u0, v1, u1, v1, u1, v0, u0, v0
  emit(scene, M.KIND, {p1, p2, p3, p4}, up or false)
end
local function cutoutOn(scene, name, p1, p2, p3, p4)
  local cell = DECO[name]
  if not cell then return end
  local u0, v0, u1, v1 = cell[1], cell[2], cell[3], cell[4]
  p1[4], p1[5], p2[4], p2[5], p3[4], p3[5], p4[4], p4[5] = u0, v1, u1, v1, u1, v0, u0, v0
  emit(scene, M.DECO_KIND, {p1, p2, p3, p4}, false)
end
local function cutoutRun(scene, name, w, s0, o0, s1, o1, z0, z1)
  cutoutOn(scene, name, wp(w, s0, o0, z0), wp(w, s1, o1, z0), wp(w, s1, o1, z1), wp(w, s0, o0, z1))
end
local function cutout(scene, name, w, s, o, z, scale)
  local cell = DECO[name]
  local half, tall = cell[5] * scale / 2, cell[6] * scale
  cutoutRun(scene, name, w, s - half, o, s + half, o, z, z + tall)
end
local function laceRun(scene, lace, w, s0, s1, o, top)
  if not lace or s1 - s0 < 1 then return end
  local n = min(8, max(1, floor((s1 - s0) / DECO[lace][5] + .5)))
  local wide, tall = (s1 - s0) / n, min(.34, DECO[lace][6] * .38)
  for k = 0, n - 1 do
    local s = s0 + k * wide
    cutoutRun(scene, lace, w, s, o, s + wide, o, top - tall, top)
  end
end
-- a painted box in a wall's frame, without its underside; noBack: its face to the wall left out
local function box(scene, cell, w, s0, s1, o0, o1, z0, z1, noBack, noTop)
  flat(scene, cell, {wp(w, s0, o1, z0), wp(w, s1, o1, z0), wp(w, s1, o1, z1), wp(w, s0, o1, z1)})
  flat(scene, cell, {wp(w, s1, o1, z0), wp(w, s1, o0, z0), wp(w, s1, o0, z1), wp(w, s1, o1, z1)})
  flat(scene, cell, {wp(w, s0, o0, z0), wp(w, s0, o1, z0), wp(w, s0, o1, z1), wp(w, s0, o0, z1)})
  if not noBack then flat(scene, cell, {wp(w, s1, o0, z0), wp(w, s0, o0, z0), wp(w, s0, o0, z1), wp(w, s1, o0, z1)}) end
  if not noTop then flat(scene, cell, {wp(w, s0, o0, z1), wp(w, s1, o0, z1), wp(w, s1, o1, z1), wp(w, s0, o1, z1)}, true) end
end
-- a wall of a kind from (sA, oA) to (sB, oB), its outside on the right of that way, from z0 up
-- to zA at its start and zB at its end; u runs on from `along`
local function wall(scene, kind, w, sA, oA, sB, oB, z0, zA, zB, base, along, scale)
  local length = sqrt((sB - sA) ^ 2 + (oB - oA) ^ 2)
  if length < .02 then return end
  scale = scale or env.scale(kind)
  along = along or 0
  emit(scene, kind, {wp(w, sA, oA, z0, along / scale, (z0 - base) / scale), wp(w, sB, oB, z0, (along + length) / scale, (z0 - base) / scale),
    wp(w, sB, oB, zB, (along + length) / scale, (zB - base) / scale), wp(w, sA, oA, zA, along / scale, (zA - base) / scale)}, false)
end
-- an atlas cell (a window, a door) on the same run
local function pane(scene, cell, w, sA, oA, sB, oB, z0, z1)
  emit(scene, env.cellKind[cell[7]], {wp(w, sA, oA, z0, cell[1], cell[4]), wp(w, sB, oB, z0, cell[3], cell[4]),
    wp(w, sB, oB, z1, cell[3], cell[2]), wp(w, sA, oA, z1, cell[1], cell[2])}, false)
end
-- a roof's piece of a kind over four corners in a wall's frame {s, o, z}: u along s, v down o
local function sheet(scene, kind, w, p1, p2, p3, p4)
  local m = env.repeats[kind] or 2
  local function at(p) return wp(w, p[1], p[2], p[3], p[1] / m, p[2] / m) end
  emit(scene, kind, {at(p1), at(p2), at(p3), at(p4)}, true)
end
-- a painted n-sided post round (s, o) of w from z0 to z1, radius r; a cap closes it
local function round(scene, cell, w, s, o, z0, z1, r, n, cap, r1)
  local ring, top = {}, {}
  for k = 1, n do
    local t = (k - .5) * 2 * pi / n
    ring[k] = {s + cos(t) * r, o + sin(t) * r}
    top[k] = {s + cos(t) * (r1 or r), o + sin(t) * (r1 or r)}
  end
  for k = 1, n do
    local p, q, pt, qt = ring[k], ring[k % n + 1], top[k], top[k % n + 1]
    flat(scene, cell, {wp(w, q[1], q[2], z0), wp(w, p[1], p[2], z0), wp(w, pt[1], pt[2], z1), wp(w, qt[1], qt[2], z1)})
  end
  if cap then
    local lid = {}
    for k = 1, n do lid[k] = wp(w, top[k][1], top[k][2], z1) end
    flat(scene, cell, lid, true)
  end
end

-- The house's plinth kind, the kind of a roof built on to it and the lowest ground under a run.
local function plinthKind(c)
  local p = c.dress.plinth
  return type(p) == 'string' and p or 'plinth'
end
local function lowest(c, w, s0, s1, o)
  local z = c.base
  for k = 0, 2 do
    local p = wp(w, s0 + (s1 - s0) * k / 2, o)
    z = min(z, c.ground(p[1], p[2]) or z)
  end
  return z
end
-- Whether the footprint of a part (a box s0..s1, 0..o in w's frame, with a margin) is free.
local function free(c, w, s0, s1, o, margin)
  margin = margin or .6
  if not c.clear then return true end
  -- three rays out of the wall and the part's far side: none may meet a wall of any building
  -- (this one's other wing too), a road, or a part another house has claimed
  local a0, a1 = s0 - margin * .5, s1 + margin * .5
  for i = 0, 2 do
    local s = a0 + (a1 - a0) * i / 2
    local p, q = wp(w, s, .12), wp(w, s, o + margin)
    if not c.clear(p[1], p[2], q[1], q[2], margin) then return false end
  end
  local p, q = wp(w, a0, o + margin), wp(w, a1, o + margin)
  return c.clear(p[1], p[2], q[1], q[2], margin)
end
-- Whether the wall that starts at ring corner a is one a neighbour hides a run of.
local function hiddenAt(c, a)
  for _, hid in ipairs(c.hidden or NONE) do
    if abs(hid[1][1] - a[1]) + abs(hid[1][2] - a[2]) < .01 then return true end
  end
  return false
end
-- Whether the door's wall lies on the ring's wall a -> b.
local function doorOn(c, a, b, length)
  local d = c.door
  if not d then return false end
  local mx, my = (d.a[1] + d.b[1]) / 2, (d.a[2] + d.b[2]) / 2
  local tx, ty = (b[1] - a[1]) / length, (b[2] - a[2]) / length
  local s = (mx - a[1]) * tx + (my - a[2]) * ty
  return s > -.1 and s < length + .1 and abs((mx - a[1]) * ty - (my - a[2]) * tx) < .15
end
-- A part's footprint for the tile: the scatter keeps trees and grass off it.
local function claim(c, w, s0, s1, o, inner)
  if not c.claims then return end
  c.claims[#c.claims + 1] = {wp(w, s0, inner or 0), wp(w, s1, inner or 0), wp(w, s1, o), wp(w, s0, o)}
end
local function clearPart(c, w, s0, s1, out, margin)
  -- Test the new part against footprints already attached to this house as well.
  for _, ring in ipairs(c.claims or NONE) do
    local left, right, near, far = math.huge, -math.huge, math.huge, -math.huge
    for _, p in ipairs(ring) do
      local dx, dy = p[1] - w.x, p[2] - w.y
      local s, o = dx * w.tx + dy * w.ty, dx * w.nx + dy * w.ny
      left, right, near, far = min(left, s), max(right, s), min(near, o), max(far, o)
    end
    if left < s1 + margin and right > s0 - margin and near < out + margin and far > .08 then return false end
  end
  return free(c, w, s0, s1, out, margin)
end
local function masonry(scene, kind, w, s0, s1, o0, o1, z0, z1)
  wall(scene, kind, w, s0, o1, s1, o1, z0, z1, z1, z0)
  wall(scene, kind, w, s1, o1, s1, o0, z0, z1, z1, z0)
  wall(scene, kind, w, s1, o0, s0, o0, z0, z1, z1, z0)
  wall(scene, kind, w, s0, o0, s0, o1, z0, z1, z1, z0)
end
-- The car meets an enclosed part's three walls.
local function shell(scene, c, w, s0, s1, o, z0, z1)
  if not env.collide then return end
  local p0, p1, p2, p3 = wp(w, s0, 0), wp(w, s0, o), wp(w, s1, o), wp(w, s1, 0)
  env.collide(scene, p0, p1, z0, z1)
  env.collide(scene, p1, p2, z0, z1)
  env.collide(scene, p2, p3, z0, z1)
end
local function note(c, name)
  c.parts[name] = (c.parts[name] or 0) + 1
end

-- The height a roof built on to wall w may start at: under the eaves' soffit on a wall along
-- the ridge of a house of one storey, under the first floor's sills of a taller one, a little
-- under the wall's top on a gable wall or under a flat roof.
local function attach(c, w)
  if c.floors >= 2 then return c.base + env.floor - .25 end
  local r = c.roof
  if r and (r.wings or abs(w.tx * r.frame.ax + w.ty * r.frame.ay) > .7) then return r.low - M.FASCIA - .03 end
  return c.top - .12
end

-- ---------------------------------------------------------------------------------------------
-- The roof's edge. Fascia boards along the eaves, barge boards up a gable's rakes, a soffit
-- that boxes the eaves in (the roof's sheet is double sided, and from the street its underside
-- was the sheet again), a ridge cap and gutters.
local function fp(f, u, v, z)
  return {u * f.ax + v * f.bx, u * f.ay + v * f.by, z}
end
local function roofWall(f, edge, sign)
  -- Always start at the end that keeps the outside on the right of this run.
  local nx, ny = f.bx * sign, f.by * sign
  local direction = f.ax * -ny + f.ay * nx > 0 and 1 or -1
  local point = fp(f, direction > 0 and f.u0 or f.u1, edge)
  return {x = point[1], y = point[2], tx = f.ax * direction, ty = f.ay * direction, nx = nx, ny = ny, L = f.u1 - f.u0}
end
-- Whether a wing's roof (r.taken, BLD.wingRoof) rises out of the slope on side d between u0 and u1.
local function winged(r, d, u0, u1)
  for _, t in ipairs(r.taken or NONE) do
    if t[1] == d and u0 < t[3] and u1 > t[2] then return true end
  end
  return false
end
-- r: the house's roof, or a wing's. Its eaves run from edge[0][side] to edge[1][side], and an end
-- that runs into another roof (ends) has no edge of its own.
local function roofPart(scene, c, r)
  local home = c.home
  local f, fh, cell = r.frame, M.FASCIA, home.trim
  local e = r.eave
  local u0, u1, v0, v1, low = f.u0 - e, f.u1 + e, f.v0 - e, f.v1 + e, r.low
  local hipped, ends = r.inset > 0, r.ends or NONE
  local at0, at1 = r.edge and r.edge[0] or {u0, u0}, r.edge and r.edge[1] or {u1, u1}
  -- the eaves' fascia on the two long sides, and the soffit behind each
  local a0, a1, b0, b1 = at0[1], at1[1], at0[2], at1[2]
  flat(scene, cell, {fp(f, a0, v0, low - fh), fp(f, a1, v0, low - fh), fp(f, a1, v0, low + .02), fp(f, a0, v0, low + .02)})
  flat(scene, cell, {fp(f, b1, v1, low - fh), fp(f, b0, v1, low - fh), fp(f, b0, v1, low + .02), fp(f, b1, v1, low + .02)})
  flat(scene, cell, {fp(f, a0, f.v0, low - fh), fp(f, a1, f.v0, low - fh), fp(f, a1, v0, low - fh), fp(f, a0, v0, low - fh)})
  flat(scene, cell, {fp(f, b0, v1, low - fh), fp(f, b1, v1, low - fh), fp(f, b1, f.v1, low - fh), fp(f, b0, f.v1, low - fh)})
  if hipped then
    if not ends[1] then
      flat(scene, cell, {fp(f, u1, v0, low - fh), fp(f, u1, v1, low - fh), fp(f, u1, v1, low + .02), fp(f, u1, v0, low + .02)})
      flat(scene, cell, {fp(f, f.u1, v0, low - fh), fp(f, u1, v0, low - fh), fp(f, u1, v1, low - fh), fp(f, f.u1, v1, low - fh)})
    end
    if not ends[0] then
      flat(scene, cell, {fp(f, u0, v1, low - fh), fp(f, u0, v0, low - fh), fp(f, u0, v0, low + .02), fp(f, u0, v1, low + .02)})
      flat(scene, cell, {fp(f, u0, v0, low - fh), fp(f, f.u0, v0, low - fh), fp(f, f.u0, v1, low - fh), fp(f, u0, v1, low - fh)})
    end
  else
    -- barge boards: the rake's edge from each eave up to the ridge, at both gables
    local zr = r.top + r.rise
    for n = 0, 1 do
      local u, out = n == 0 and u0 or u1, n == 0
      for side = 1, ends[n] and 0 or 2 do
        local v = side == 1 and v0 or v1
        local a, b = fp(f, u, v, low - fh), fp(f, u, r.mid, zr - fh)
        local a1, b1 = fp(f, u, v, low + .02), fp(f, u, r.mid, zr + .02)
        -- the board faces out of the gable: its winding by the side it is on
        if (side == 1) == out then flat(scene, cell, {b, a, a1, b1}) else flat(scene, cell, {a, b, b1, a1}) end
      end
    end
  end
  return at0, at1
end
local function roofRun(scene, c, r)
  local home, f, fh, e, low = c.home, r.frame, M.FASCIA, r.eave, r.low
  local v0, v1 = f.v0 - e, f.v1 + e
  local hipped = r.inset > 0
  local at0, at1 = roofPart(scene, c, r)
  local body = r == c.roof                  -- (a wing has no lace and no downpipe of its own)
  if body then note(c, 'edge') end
  if body and home.lace and home.entry ~= 'front' and not winged(r, c.streetV or -1, f.u0, f.u1) then
    local side = c.streetV or -1
    local w = roofWall(f, side < 0 and v0 or v1, side)
    laceRun(scene, home.lace, w, 0, w.L, .02, low - fh)
    note(c, 'lace')
  end
  -- gutters: a zinc trough along each eave, and a downpipe at a corner of the house
  if home.gutter then
    local g = M.CELL.zinc
    for k, side in ipairs({{v0, -1}, {v1, 1}}) do
      local v, d, u0, u1 = side[1], side[2], at0[k], at1[k]
      local a, b = v, v + d * .11
      flat(scene, g, {fp(f, u0, min(a, b), low - .1), fp(f, u1, min(a, b), low - .1), fp(f, u1, max(a, b), low - .1), fp(f, u0, max(a, b), low - .1)})
      if d < 0 then
        flat(scene, g, {fp(f, u0, b, low - .1), fp(f, u1, b, low - .1), fp(f, u1, b, low - .01), fp(f, u0, b, low - .01)})
      else
        flat(scene, g, {fp(f, u1, b, low - .1), fp(f, u0, b, low - .1), fp(f, u0, b, low - .01), fp(f, u1, b, low - .01)})
      end
    end
    -- the pipe: down the wall's corner on the side the hash names
    local uu = ih(home.h, 211) % 2 == 0 and f.u0 + .12 or f.u1 - .12
    local vv, d = ih(home.h, 213) % 2 == 0 and f.v0 or f.v1, 0
    d = vv == f.v0 and -1 or 1
    local w = {x = uu * f.ax + vv * f.bx, y = uu * f.ay + vv * f.by, tx = f.ax, ty = f.ay, nx = f.bx * d, ny = f.by * d, L = 1}
    if body and not winged(r, d, uu, uu) then box(scene, g, w, -.04, .04, .02, .1, c.base + .15, low - .1, true, true) end
    if body then note(c, 'gutter') end
  end
  -- a ridge cap of zinc over a roof of sheet, slate or tin: two strips, a hand wide
  if home.ridge and home.dressy and r.capped then
    local g, zr, wd = M.CELL.zinc, r.top + r.rise, .13
    local r0, r1 = f.u0 + (hipped and r.inset or -e), f.u1 - (hipped and r.inset or -e)
    if r.peak then r0, r1 = max(r.peak[0][1], r.peak[0][2]), min(r.peak[1][1], r.peak[1][2]) end
    if r1 - r0 > .4 then
      local dz = wd * r.slope
      flat(scene, g, {fp(f, r0, r.mid - wd, zr - dz + .035), fp(f, r1, r.mid - wd, zr - dz + .035), fp(f, r1, r.mid, zr + .045), fp(f, r0, r.mid, zr + .045)}, true)
      flat(scene, g, {fp(f, r0, r.mid, zr + .045), fp(f, r1, r.mid, zr + .045), fp(f, r1, r.mid + wd, zr - dz + .035), fp(f, r0, r.mid + wd, zr - dz + .035)}, true)
      if body then note(c, 'ridge') end
    end
  end
end
function M.roofEdge(scene, c)
  local r, home = c.roof, c.home
  if not r or r.broken then return end
  roofRun(scene, c, r)
  for _, wing in ipairs(r.wings or NONE) do roofRun(scene, c, wing) end
end

-- ---------------------------------------------------------------------------------------------
-- What breaks the roof.
-- The roof's height over (u, v) of its frame, nil off it.
local function roofZ(r, u, v)
  local f = r.frame
  local z = r.top + (min(v - f.v0, f.v1 - v)) * r.slope
  if r.inset > 0 then z = min(z, r.top + min(u - f.u0, f.u1 - u) * r.slope) end
  return z
end

-- A brick stack: a shaft through the slope near the ridge, a concrete cap, clay pots on some.
local function stackAt(scene, c, u, v, half, tall, pots)
  local r, f = c.roof, c.roof.frame
  local zr = r.top + r.rise
  local z0, z1 = roofZ(r, u, v) - half * r.slope - .1, zr + tall
  local p = fp(f, u, v)
  local w = {x = p[1], y = p[2], tx = f.ax, ty = f.ay, nx = f.ay, ny = -f.ax, L = 1}
  if c.home.stackKind == 'metal' then
    round(scene, M.CELL.zinc, w, 0, 0, z0, z1, .14, 6)
    round(scene, M.CELL.zinc, w, 0, 0, z1 + .04, z1 + .17, .23, 6, true, .02)
    return
  end
  local rendered = c.home.stackKind == 'render'
  masonry(scene, rendered and c.kind or 'chimney', w, -half, half, -half, half, z0, z1)
  if rendered then
    local e = half + .07
    sheet(scene, 'parapet', w, {-e, -e, z1}, {0, -e, z1 + .14}, {0, e, z1 + .14}, {-e, e, z1})
    sheet(scene, 'parapet', w, {0, -e, z1 + .14}, {e, -e, z1}, {e, e, z1}, {0, e, z1 + .14})
    return
  end
  box(scene, M.CELL.concrete, w, -half - .05, half + .05, -half - .05, half + .05, z1, z1 + .07)
  if pots then
    for k = 1, half > .3 and 2 or 1 do
      local s = half > .3 and (k == 1 and -half * .45 or half * .45) or 0
      round(scene, M.CELL.terracotta, w, s, 0, z1 + .07, z1 + .42, .1, 6, false, .085)
    end
  end
end
-- A steel flue of a gas boiler: a pipe through the slope and its hat.
local function flueAt(scene, c, u, v)
  local r, f = c.roof, c.roof.frame
  local z0 = roofZ(r, u, v) - .1
  local z1 = max(z0 + 1.1, r.top + r.rise + .35)
  local w = {x = u * f.ax + v * f.bx, y = u * f.ay + v * f.by, tx = f.ax, ty = f.ay, nx = f.bx, ny = f.by, L = 1}
  round(scene, M.CELL.zinc, w, 0, 0, z0, z1, .085, 6, false)
  round(scene, M.CELL.zinc, w, 0, 0, z1 + .06, z1 + .2, .17, 6, true, .02)
end
function M.chimneys(scene, c)
  local r, home, dress = c.roof, c.home, c.dress
  if not r or r.broken or dress.chimney == false then return end
  local f = r.frame
  local r0, r1 = f.u0 + r.inset, f.u1 - r.inset
  if r.width < 3 or r.length < 4 or r1 - r0 < .9 then return end
  local h = home.h
  local u = max(r0 + .4, min(r1 - .4, r0 + (r1 - r0) * range(h, 221, .2, .8)))
  -- off the ridge, down one slope, by up to a fifth of the roof's width
  local v = r.mid + (ih(h, 223) % 2 == 0 and -1 or 1) * r.width * range(h, 225, 0, .2)
  c.stackU = u
  if home.flue then
    flueAt(scene, c, u, v)
    note(c, 'flue')
  else
    local half = ih(h, 227) % 3 == 0 and .34 or .25
    stackAt(scene, c, u, v, half, range(h, 229, .45, 1.0), home.pots)
    note(c, 'stack')
    -- a long house has a second one at its other end
    if r1 - r0 > 9 and ih(h, 231) % 3 == 0 then
      c.stackU2 = max(r0 + .4, min(r1 - .4, r0 + r1 - u))
      if abs(c.stackU2 - u) > .8 then stackAt(scene, c, c.stackU2, r.mid, .25, .6, home.pots) end
    end
  end
end

-- An outside stack up a gable wall (an American fireplace, a British end stack): a broad base
-- to the eaves, shoulders, a shaft past the ridge.
function M.endStack(scene, c)
  local r, home = c.roof, c.home
  if not r or r.broken or r.inset > 0 or not home.stack or c.dress.chimney == false then return false end
  local f = r.frame
  local right = ih(home.h, 233) % 2 == 0
  -- (a wing stands against that gable: the other one)
  if r.shut and r.shut[right and 1 or 0] then right = not right end
  if r.shut and r.shut[right and 1 or 0] then return false end
  local u, d = right and f.u1 or f.u0, right and 1 or -1
  -- the gable wall as a frame: along +v, out along the ridge's way
  local w = {x = u * f.ax + f.v0 * f.bx, y = u * f.ay + f.v0 * f.by, tx = f.bx, ty = f.by, nx = f.ax * d, ny = f.ay * d, L = r.width}
  if not right then w = {x = u * f.ax + f.v1 * f.bx, y = u * f.ay + f.v1 * f.by, tx = -f.bx, ty = -f.by, nx = -f.ax, ny = -f.ay, L = r.width} end
  local s = r.width * range(home.h, 235, .42, .58)
  if not free(c, w, s - .9, s + .9, .6, .2) then return false end
  for _, hid in ipairs(c.hidden or NONE) do
    if abs((w.x - hid[1][1]) * w.nx + (w.y - hid[1][2]) * w.ny) < .3 and abs(w.tx * (hid[2][1] - hid[1][1]) + w.ty * (hid[2][2] - hid[1][2])) > hid[3] * .7 then return false end
  end
  local kind = c.kind:find('brick', 1, true) and c.kind or 'chimney'
  local scale = env.scale(kind)
  local z0, zs, z1 = lowest(c, w, s - .8, s + .8, .5) - .2, c.top - .2, r.top + r.rise + .75
  local function prism(hw, d0, za, zb)
    wall(scene, kind, w, s - hw, d0, s + hw, d0, za, zb, zb, c.base, 0, scale)
    wall(scene, kind, w, s + hw, d0, s + hw, 0, za, zb, zb, c.base, 0, scale)
    wall(scene, kind, w, s - hw, 0, s - hw, d0, za, zb, zb, c.base, 0, scale)
  end
  prism(.75, .5, z0, zs)
  -- shoulders: the base's top, sloping in to the shaft
  for _, sd in ipairs({-1, 1}) do
    emit(scene, kind, {wp(w, s + sd * .75, 0, zs, 0, 0), wp(w, s + sd * .75, .5, zs, .2, 0), wp(w, s + sd * .38, .5, zs + .5, .2, .2), wp(w, s + sd * .38, 0, zs + .5, 0, .2)}, true)
  end
  prism(.38, .5, zs, z1)
  wall(scene, kind, w, s + .38, 0, s - .38, 0, max(zs, r.top), z1, z1, c.base, 0, scale)
  box(scene, M.CELL.concrete, w, s - .43, s + .43, -.05, .55, z1, z1 + .07)
  if home.pots then round(scene, M.CELL.terracotta, w, s, .25, z1 + .07, z1 + .42, .1, 6, false, .085) end
  note(c, 'endstack')
  return true
end

-- A dormer under its own gable on the slope that looks down side `d` (-1: v0, 1: v1) at u.
local function dormerAt(scene, c, u, d, wide, shed)
  local r, f, dress = c.roof, c.roof.frame, c.dress
  if winged(r, d, u - wide / 2 - .2, u + wide / 2 + .2) then return false end
  local edge = d < 0 and f.v0 or f.v1
  -- a frame on the eaves' wall line under the dormer: s along the ridge, o out of the house
  local w = {x = u * f.ax + edge * f.bx, y = u * f.ay + edge * f.by, tx = d < 0 and f.ax or -f.ax, ty = d < 0 and f.ay or -f.ay,
    nx = f.bx * d, ny = f.by * d, L = 1}
  local back = min(.55, r.width * .08)               -- the dormer's face stands this far in from the wall
  local zf = r.top + back * r.slope                    -- the roof's height there
  local hw, tall = wide / 2, shed and .95 or 1.15
  local ze = zf + tall
  local zr = shed and ze or ze + hw * tan(rad(32))
  local zb = shed and ze + .25 or zr
  -- where its eaves and its ridge run into the house's roof
  local eb, rb = (ze - r.top) / r.slope, (zb - r.top) / r.slope
  if rb > r.width / 2 - .25 then return false end
  local kind = dress.gable or c.kind
  if kind == 'gable' or not kind then kind = c.kind end
  local scale = env.scale(kind)
  -- the face, its window, and its cheeks
  wall(scene, kind, w, -hw, -back, hw, -back, zf, ze, ze, c.base, 0, scale)
  local cell = (env.cells or NONE).hp_dormer_white or dress.kitWin
  if cell then
    local ww, wh = min(wide - .3, cell[5]), tall - .22
    ww = min(ww, wh * cell[5] / cell[6] * 1.35)
    pane(scene, cell, w, -ww / 2, -back + .03, ww / 2, -back + .03, zf + .12, zf + .12 + wh)
  elseif dress.cell and dress.win then
    local q = dress.cell
    emit(scene, dress.win, {wp(w, -.4, -back + .03, zf + .14, q[1], q[4]), wp(w, .4, -back + .03, zf + .14, q[3], q[4]),
      wp(w, .4, -back + .03, ze - .1, q[3], q[2]), wp(w, -.4, -back + .03, ze - .1, q[1], q[2])}, false)
  end
  for _, sd in ipairs({-1, 1}) do
    local s = sd * hw
    local a, b, t = wp(w, s, -back, zf, 0, (zf - c.base) / scale), wp(w, s, -back, ze, 0, (ze - c.base) / scale),
      wp(w, s, -eb, ze, (eb - back) / scale, (ze - c.base) / scale)
    if sd > 0 then emit(scene, kind, {a, t, b}, false) else emit(scene, kind, {a, b, t}, false) end
  end
  local roofKind, front = r.material, -back + .14
  if shed then
    sheet(scene, roofKind, w, {-hw - .1, front, ze - .03}, {hw + .1, front, ze - .03}, {hw + .1, -rb, zb}, {-hw - .1, -rb, zb})
    flat(scene, c.home.trim, {wp(w, -hw - .1, front, ze - .15), wp(w, hw + .1, front, ze - .15), wp(w, hw + .1, front, ze - .03), wp(w, -hw - .1, front, ze - .03)})
  else
    wall(scene, kind, w, -hw, -back, hw, -back, ze, ze, ze, c.base, 0, scale)
    emit(scene, kind, {wp(w, -hw, -back, ze, 0, (ze - c.base) / scale), wp(w, hw, -back, ze, wide / scale, (ze - c.base) / scale),
      wp(w, 0, -back, zr, hw / scale, (zr - c.base) / scale)}, false)
    local o = .12
    sheet(scene, roofKind, w, {-hw - o, front, ze - o * .6}, {0, front, zr}, {0, -rb, zr}, {-hw - o, -eb + o, ze - o * .6})
    sheet(scene, roofKind, w, {0, front, zr}, {hw + o, front, ze - o * .6}, {hw + o, -eb + o, ze - o * .6}, {0, -rb, zr})
    -- its barge boards
    local t = c.home.trim
    flat(scene, t, {wp(w, -hw - o, front, ze - o * .6 - .1), wp(w, 0, front, zr - .1), wp(w, 0, front, zr + .01), wp(w, -hw - o, front, ze - o * .6 + .01)})
    flat(scene, t, {wp(w, 0, front, zr - .1), wp(w, hw + o, front, ze - o * .6 - .1), wp(w, hw + o, front, ze - o * .6 + .01), wp(w, 0, front, zr + .01)})
  end
  return true
end
-- A roof window: a frame and its pane a hand over the slope.
local function skylightAt(scene, c, u, d)
  local r, f = c.roof, c.roof.frame
  if winged(r, d, u - .5, u + .5) then return false end
  local edge = d < 0 and f.v0 or f.v1
  local w = {x = u * f.ax + edge * f.bx, y = u * f.ay + edge * f.by, tx = d < 0 and f.ax or -f.ax, ty = d < 0 and f.ay or -f.ay,
    nx = f.bx * d, ny = f.by * d, L = 1}
  local half = r.width / 2
  local o0 = half * .32
  local o1 = min(half - .35, o0 + 1.05 / sqrt(1 + r.slope * r.slope))
  if o1 - o0 < .5 then return false end
  local z0, z1 = r.top + o0 * r.slope + .05, r.top + o1 * r.slope + .05
  pictured(scene, M.CELL.skylight, wp(w, -.39, -o0, z0), wp(w, .39, -o0, z0), wp(w, .39, -o1, z1), wp(w, -.39, -o1, z1), true)
  return true
end
-- Dormers or roof windows on the slope toward the street (c.streetV), else by the hash.
function M.roofLights(scene, c)
  local r, home = c.roof, c.home
  if not r or r.broken or not (home.dormer or home.skylight) then return end
  local f = r.frame
  local r0, r1 = f.u0 + max(r.inset, .9), f.u1 - max(r.inset, .9)
  if r.rise < 1.7 or r.slope < .45 or r1 - r0 < 1.6 then return end
  local d = c.streetV or (ih(home.h, 241) % 2 == 0 and -1 or 1)
  local n = max(1, min(3, floor((r1 - r0) / 3.2)))
  if home.skylight then n = min(n + 1, 4) end
  local shed = ih(home.h, 243) % 4 == 0
  local wide = shed and min(2.4, (r1 - r0) / n - .5) or 1.3
  local done = 0
  for k = 1, n do
    local u = r0 + (r1 - r0) * (k - .5) / n
    -- (not where the chimney stands: the stack is dealt its place first, off this slope's middle)
    local ok
    if home.skylight then ok = skylightAt(scene, c, u, d) else ok = dormerAt(scene, c, u, d, wide, shed) end
    if ok then done = done + 1 end
  end
  if done > 0 then note(c, home.skylight and 'skylight' or 'dormer') end
  -- a house with dormers to the street has roof windows to the yard as often as not
  if home.dormer and done > 0 and ih(home.h, 245) % 2 == 0 then skylightAt(scene, c, (r0 + r1) / 2, -d) end
end

-- Solar panels: two rows on the slope that looks nearest to the sun (south in the north, north in
-- the south: c.sunY), a picture a panel.
function M.solar(scene, c)
  local r, home = c.roof, c.home
  if not r or r.broken or not home.solar then return end
  local f = r.frame
  local d = (f.by * (c.sunY or -1)) > 0 and 1 or -1
  if winged(r, d, f.u0, f.u1) then return end
  local edge = d < 0 and f.v0 or f.v1
  local w = {x = f.u0 * f.ax + edge * f.bx, y = f.u0 * f.ay + edge * f.by, tx = f.ax, ty = f.ay, nx = f.bx * d, ny = f.by * d, L = r.length}
  local half = r.width / 2
  local run = sqrt(1 + r.slope * r.slope)
  local ph = 1.65 / run            -- a panel's length down the slope, in plan
  local rows = (half - .9) >= 2 * ph and 2 or 1
  if half - .7 < ph then return end
  local room = r.length - 2 * max(r.inset, .8)
  local n = min(6, floor(room / 1.02))
  if n < 2 then return end
  local s0 = max(r.inset, .8) + (room - n * 1.02) * (ih(home.h, 251) % 3) / 2
  for row = 1, rows do
    local o0 = .45 + (row - 1) * (ph + .03)
    for k = 0, n - 1 do
      local a, b = s0 + k * 1.02, s0 + k * 1.02 + 1
      local z0, z1 = r.top + o0 * r.slope + .06, r.top + (o0 + ph) * r.slope + .06
      if d < 0 then
        pictured(scene, M.CELL.solar, wp(w, a, -o0, z0), wp(w, b, -o0, z0), wp(w, b, -o0 - ph, z1), wp(w, a, -o0 - ph, z1), true)
      else
        pictured(scene, M.CELL.solar, wp(w, b, -o0, z0), wp(w, a, -o0, z0), wp(w, a, -o0 - ph, z1), wp(w, b, -o0 - ph, z1), true)
      end
    end
  end
  note(c, 'solar')
end

-- On a flat roof: a water tank on its stand, and the starter bars of a storey not built yet.
function M.flatTop(scene, c)
  local home, dress = c.home, c.dress
  if c.roof or not c.frame or dress.shape ~= 'flat' then return end
  local f = c.frame
  local z = c.top - (dress.rim or 0)
  local w = {x = f.u0 * f.ax + f.v0 * f.bx, y = f.u0 * f.ay + f.v0 * f.by, tx = f.ax, ty = f.ay, nx = f.bx, ny = f.by, L = 1}
  local length, width = f.u1 - f.u0, f.v1 - f.v0
  if home.tank and length > 4 and width > 4 then
    local s, o = length * range(home.h, 261, .25, .75), width * range(home.h, 263, .3, .7)
    local cell = M.CELL[pick(home.h, 265, M.TANKS)]
    box(scene, M.CELL.concrete, w, s - .5, s + .5, o - .5, o + .5, z, z + .35)
    round(scene, cell, w, s, o, z + .35, z + 1.45, .52, 8, false)
    round(scene, cell, w, s, o, z + 1.45, z + 1.62, .52, 8, true, .16)
    c.tankAt = wp(w, s, o)
    note(c, 'tank')
  end
  if home.rebar and (c.style and c.style.name or ''):find('unfinished', 1, true) then
    -- a column's stub at each corner and its bars
    for _, corner in ipairs({{.25, .25}, {length - .25, .25}, {length - .25, width - .25}, {.25, width - .25}}) do
      box(scene, M.CELL.concrete, w, corner[1] - .13, corner[1] + .13, corner[2] - .13, corner[2] + .13, c.top - .05, c.top + .45)
      for k = 0, 3 do
        local s, o = corner[1] + (k % 2 == 0 and -.08 or .08), corner[2] + (k < 2 and -.08 or .08)
        box(scene, M.CELL.rebar, w, s - .012, s + .012, o - .012, o + .012, c.top + .45, c.top + 1.1 + (ih(home.h, 270 + k) % 4) * .08, false, true)
      end
    end
    note(c, 'rebar')
  end
end

-- ---------------------------------------------------------------------------------------------
-- The way in. w: the door's wall, s: the door's middle along it.
-- Steps and a landing of concrete from the ground up to the threshold.
local function stoop(scene, c, w, s, half, deep, o0)
  o0 = o0 or 0
  local zt = c.base + .1
  local zg = lowest(c, w, s - half, s + half, o0 + deep + .6)
  local rise = zt - zg
  local n = max(0, min(5, floor(rise / .17 + .3)))
  local kind, scale = 'parapet', 3
  local function slab(d0, d1, z)
    local zb = zg - .25
    wall(scene, kind, w, s - half, d1, s + half, d1, zb, z, z, c.base, 0, scale)
    wall(scene, kind, w, s + half, d1, s + half, d0, zb, z, z, c.base, 0, scale)
    wall(scene, kind, w, s - half, d0, s - half, d1, zb, z, z, c.base, 0, scale)
    emit(scene, kind, {wp(w, s - half, d0, z, 0, d0 / scale), wp(w, s + half, d0, z, 2 * half / scale, d0 / scale),
      wp(w, s + half, d1, z, 2 * half / scale, d1 / scale), wp(w, s - half, d1, z, 0, d1 / scale)}, true)
  end
  slab(o0, o0 + deep, zt - .02)
  for k = 1, n do
    slab(o0 + deep + (k - 1) * .28, o0 + deep + k * .28, zt - .02 - k * rise / (n + 1))
  end
  return n
end

-- A small roof over the door on two brackets: a lean of boards, of polycarbonate or of the
-- house's own sheet, or a pair of slopes.
local function canopy(scene, c, w, s)
  local home, h = c.home, c.home.h
  local half, out = .95, .95
  local head = c.base + .1 + (c.door and c.door.dh or 2.05) + .12
  local gabled = ih(h, 301) % 3 == 0
  local kind = c.ownArt and ih(h, 303) % 3 == 0 and 'roof_o_poly' or (c.roofKind or 'roof_sheet')
  local t = home.trim
  if gabled then
    local zr = head + .42
    sheet(scene, kind, w, {s - half, .02, head}, {s, .02, zr}, {s, out, zr}, {s - half, out, head})
    sheet(scene, kind, w, {s, .02, zr}, {s + half, .02, head}, {s + half, out, head}, {s, out, zr})
    flat(scene, t, {wp(w, s - half, out, head - .09), wp(w, s, out, zr - .09), wp(w, s, out, zr + .01), wp(w, s - half, out, head + .01)})
    flat(scene, t, {wp(w, s, out, zr - .09), wp(w, s + half, out, head - .09), wp(w, s + half, out, head + .01), wp(w, s, out, zr + .01)})
  else
    local zo = head - .22
    sheet(scene, kind, w, {s - half, .02, head + .1}, {s + half, .02, head + .1}, {s + half, out, zo}, {s - half, out, zo})
    flat(scene, t, {wp(w, s - half, out, zo - .1), wp(w, s + half, out, zo - .1), wp(w, s + half, out, zo + .01), wp(w, s - half, out, zo + .01)})
  end
  -- brackets: a strut from the wall under each end
  for _, sd in ipairs({-1, 1}) do
    local x = s + sd * (half - .08)
    flat(scene, t, {wp(w, x - .03, .02, head - .75), wp(w, x + .03, .02, head - .75), wp(w, x + .03, out - .12, head - .2), wp(w, x - .03, out - .12, head - .2)}, true)
    flat(scene, t, {wp(w, x + .03 * sd, .02, head - .75), wp(w, x + .03 * sd, out - .12, head - .2), wp(w, x + .03 * sd, .02, head - .1)})
    flat(scene, t, {wp(w, x + .03 * sd, .02, head - .75), wp(w, x + .03 * sd, .02, head - .1), wp(w, x + .03 * sd, out - .12, head - .2)})
  end
  stoop(scene, c, w, s, .8, .9)
  note(c, 'canopy')
  return true
end

-- A porch under its own gable: a landing, two posts, a beam, two slopes that run back into the
-- house's roof, a boarded gable.
local function gablePorch(scene, c, w, s)
  local home, h = c.home, c.home.h
  local half, deep = range(h, 311, 1.0, 1.5), range(h, 313, 1.2, 1.9)
  if s - half < .2 or s + half > w.L - .2 then half = min(s - .2, w.L - .2 - s) end
  if half < .8 or not free(c, w, s - half, s + half, deep + .5) then return canopy(scene, c, w, s) end
  local floorZ = c.base + .1
  local ze = min(floorZ + 2.4, attach(c, w) + .1)
  if ze - floorZ < 2.15 then return canopy(scene, c, w, s) end
  local zr = ze + (half + .2) * tan(rad(range(h, 315, 24, 38)))
  local t, kind = home.trim, c.roofKind or 'roof_sheet'
  stoop(scene, c, w, s, half, deep)
  -- posts and the beam they carry
  local p = .06
  for _, sd in ipairs({-1, 1}) do
    box(scene, t, w, s + sd * (half - .1) - p, s + sd * (half - .1) + p, deep - .12 - p, deep - .12 + p, floorZ - .02, ze, false, true)
  end
  box(scene, t, w, s - half, s + half, deep - .2, deep - .04, ze - .14, ze, false, false)
  for _, sd in ipairs({-1, 1}) do
    box(scene, t, w, s + sd * (half - .1) - p, s + sd * (half - .1) + p, 0, deep - .12, ze - .14, ze, true, false)
  end
  -- the slopes: from the front back to where the ridge meets the house's roof
  local o = .22
  local rb = 0
  local r = c.roof
  if r and c.floors < 2 and (r.wings or abs(w.tx * r.frame.ax + w.ty * r.frame.ay) > .7) and zr > r.top then rb = (zr - r.top) / r.slope + .05 end
  local zl = ze - o * (zr - ze) / (half + .2)
  sheet(scene, kind, w, {s - half - o, deep + o, zl}, {s, deep + o, zr}, {s, -rb, zr}, {s - half - o, 0, zl})
  sheet(scene, kind, w, {s, deep + o, zr}, {s + half + o, deep + o, zl}, {s + half + o, 0, zl}, {s, -rb, zr})
  -- the gable: boards in the trim's paint, and its barge boards
  flat(scene, home.gableCell or t, {wp(w, s - half, deep - .04, ze), wp(w, s + half, deep - .04, ze), wp(w, s, deep - .04, zr - .05)})
  flat(scene, t, {wp(w, s - half - o, deep + o, zl - .11), wp(w, s, deep + o, zr - .11), wp(w, s, deep + o, zr + .01), wp(w, s - half - o, deep + o, zl + .01)})
  flat(scene, t, {wp(w, s, deep + o, zr - .11), wp(w, s + half + o, deep + o, zl - .11), wp(w, s + half + o, deep + o, zl + .01), wp(w, s, deep + o, zr + .01)})
  claim(c, w, s - half, s + half, deep + .4)
  note(c, 'gable')
  return true
end

-- The glazing of a veranda or a conservatory along a run: cells side by side, each about its
-- own width.
local function glazed(scene, cell, w, sA, oA, sB, oB, z0, z1)
  local length = sqrt((sB - sA) ^ 2 + (oB - oA) ^ 2)
  local n = max(1, floor(length / (cell[5] * (z1 - z0) / cell[6]) + .5))
  for k = 0, n - 1 do
    pane(scene, cell, w, sA + (sB - sA) * k / n, oA + (oB - oA) * k / n, sA + (sB - sA) * (k + 1) / n, oA + (oB - oA) * (k + 1) / n, z0, z1)
  end
end
M.GLAZING = {white = 'hp_veranda_white', cream = 'hp_veranda_white', grey = 'hp_veranda_white', blue = 'hp_veranda_blue',
  teal = 'hp_veranda_blue', green = 'hp_veranda_green', brown = 'hp_veranda_brown', darkbrown = 'hp_veranda_brown',
  wood = 'hp_veranda_brown', oxide = 'hp_veranda_brown', ochre = 'hp_veranda_brown', anthracite = 'hp_veranda_brown'}
local function glazeCell(c)
  local cells = env.cells or NONE
  return cells[M.GLAZING[c.home.trimName] or 'hp_veranda_white'] or cells.ua_veranda or c.dress.kitWin
end

-- A veranda: a glazed room before the door under a lean-to roof. A plinth, a panel of the
-- house's wall or of painted boards, a band of small panes, its own door and steps.
local function veranda(scene, c, w, s)
  local home, h, dress = c.home, c.home.h, c.dress
  local cell = glazeCell(c)
  if not cell then return gablePorch(scene, c, w, s) end
  local wide, deep = range(h, 321, 2.3, 3.6), range(h, 323, 1.5, 2.3)
  local s0, s1 = s - wide / 2, s + wide / 2
  -- (kept on the wall, and slid along it to keep clear of its ends)
  if s0 < .25 then s0, s1 = .25, .25 + wide end
  if s1 > w.L - .25 then s1 = w.L - .25; s0 = max(.25, s1 - wide) end
  wide = s1 - s0
  local floorZ = c.base + .1
  local za = attach(c, w)
  local fall = max(.05, min(.22, (za - floorZ - 2.12) / (deep + .25)))
  if wide < 2 or za - floorZ - fall * deep < 2.1 or not free(c, w, s0, s1, deep + .9) then return gablePorch(scene, c, w, s) end
  local zo = za - fall * deep                        -- the front wall's top
  local zg = lowest(c, w, s0, s1, deep) - .3
  local boards = ih(h, 325) % 2 == 0 or c.kind:find('log', 1, true) ~= nil
  local low = boards and 'gable' or c.kind
  local pk = plinthKind(c)
  local zp, zs, zh = floorZ + .22, floorZ + .92, min(zo - .12, floorZ + 2.12)
  local mid = (s0 + s1) / 2
  local dw, dh = .9, min(2.02, zo - floorZ - .08)
  local door = (env.cells or NONE).hp_door_veranda or dress.kitDoor
  -- the three sides: left, front, right. The door is in the front's middle.
  local runs = {{s0, 0, s0, deep, za, zo}, {s0, deep, s1, deep, zo, zo}, {s1, deep, s1, 0, zo, za}}
  for k, q in ipairs(runs) do
    wall(scene, pk, w, q[1], q[2], q[3], q[4], zg, zp, zp, c.base, 0, 3)
    wall(scene, low, w, q[1], q[2], q[3], q[4], zp, zs, zs, c.base)
    if k == 2 then
      local a, b = mid - dw / 2 - .1, mid + dw / 2 + .1
      if a - s0 > .45 then glazed(scene, cell, w, s0 + .06, deep, a, deep, zs, zh) end
      if s1 - b > .45 then glazed(scene, cell, w, b, deep, s1 - .06, deep, zs, zh) end
      -- the door's own leaf, and boards over what the panes leave
      wall(scene, low, w, a, deep, b, deep, zs, zh, zh, c.base)
      if door then
        pane(scene, door, w, mid - dw / 2, deep + .025, mid + dw / 2, deep + .025, floorZ, floorZ + dh)
      else
        emit(scene, 'door_house', {wp(w, mid - dw / 2, deep + .025, floorZ, 0, .5), wp(w, mid + dw / 2, deep + .025, floorZ, .25, .5),
          wp(w, mid + dw / 2, deep + .025, floorZ + dh, .25, 0), wp(w, mid - dw / 2, deep + .025, floorZ + dh, 0, 0)}, false)
      end
    else
      glazed(scene, cell, w, q[1], q[2] + (k == 1 and .06 or -.06), q[3], q[4] + (k == 1 and -.06 or .06), zs, zh)
    end
    wall(scene, low, w, q[1], q[2], q[3], q[4], zh, q[5], q[6], c.base)
  end
  -- corner posts in the trim's paint, and the roof with its board
  local t = home.trim
  for _, x in ipairs({s0, s1}) do
    box(scene, t, w, x - .05, x + .05, deep - .05, deep + .05, zp, zo, false, true)
  end
  local kind = c.roofKind or 'roof_sheet'
  local e = .22
  local ze = zo - fall * e
  sheet(scene, kind, w, {s0 - e, 0, za + .02}, {s1 + e, 0, za + .02}, {s1 + e, deep + e, ze}, {s0 - e, deep + e, ze})
  flat(scene, t, {wp(w, s0 - e, deep + e, ze - .12), wp(w, s1 + e, deep + e, ze - .12), wp(w, s1 + e, deep + e, ze + .01), wp(w, s0 - e, deep + e, ze + .01)})
  flat(scene, t, {wp(w, s1 + e, deep + e, ze - .12), wp(w, s1 + e, 0, za - .1), wp(w, s1 + e, 0, za + .03), wp(w, s1 + e, deep + e, ze + .01)})
  flat(scene, t, {wp(w, s0 - e, 0, za - .1), wp(w, s0 - e, deep + e, ze - .12), wp(w, s0 - e, deep + e, ze + .01), wp(w, s0 - e, 0, za + .03)})
  stoop(scene, c, w, mid, .7, .5, deep)
  shell(scene, c, w, s0, s1, deep, zg, zo)
  claim(c, w, s0 - .2, s1 + .2, deep + 1.2)
  note(c, 'veranda')
  return true
end

-- A porch along the front: a deck, posts, a rail between them, a shed roof from the wall.
local function frontPorch(scene, c, w, s)
  local home, h = c.home, c.home.h
  local deep = range(h, 331, 1.7, 2.5)
  local whole = ih(h, 333) % 5 < 3
  local s0, s1 = .15, w.L - .15
  if not whole or w.L > 13 then
    local wide = max(3.4, min(w.L - .3, w.L * range(h, 335, .45, .7)))
    s0 = max(.15, min(w.L - .15 - wide, s - wide / 2))
    s1 = s0 + wide
  end
  local floorZ = c.base + .1
  local za = attach(c, w)
  local flatRoof = home.deco and c.dress.shape == 'flat'
  local fall = flatRoof and 0 or max(.06, min(.3, (za - floorZ - 2.25) / (deep + .3)))
  if s1 - s0 < 3 or za - floorZ - fall * deep < 2.2 or not free(c, w, s0, s1, deep + .7) then return gablePorch(scene, c, w, s) end
  local zb = za - fall * deep                         -- the beam's top
  local zg = lowest(c, w, s0, s1, deep) - .25
  local pk, t = plinthKind(c), home.trim
  local wooden = c.family == 'us' or c.family == 'oz' or c.family == 'tropic' or c.family == 'nordic' or c.family == 'alpine'
  -- the deck: its three sides and its boards
  wall(scene, pk, w, s0, deep, s1, deep, zg, floorZ - .02, floorZ - .02, c.base, 0, 3)
  wall(scene, pk, w, s1, deep, s1, 0, zg, floorZ - .02, floorZ - .02, c.base, 0, 3)
  wall(scene, pk, w, s0, 0, s0, deep, zg, floorZ - .02, floorZ - .02, c.base, 0, 3)
  local deck = wooden and 'gable' or 'parapet'
  local m = wooden and 1.5 or 3
  emit(scene, deck, {wp(w, s0, 0, floorZ - .02, 0, 0), wp(w, s1, 0, floorZ - .02, 0, (s1 - s0) / m),
    wp(w, s1, deep, floorZ - .02, deep / m, (s1 - s0) / m), wp(w, s0, deep, floorZ - .02, deep / m, 0)}, true)
  -- posts: one at each end, the rest about 2.6 m apart, none before the door
  local n = max(1, floor((s1 - s0) / 2.6 + .5))
  local support = home.deco and home.r.porch
  local p, posts = support == 'piers' and .15 or .065, {}
  for k = 0, n do
    local x = s0 + .1 + (s1 - s0 - .2) * k / n
    if abs(x - s) > .75 or k == 0 or k == n then
      posts[#posts + 1] = x
      if support == 'piers' then
        masonry(scene, c.kind, w, x - p, x + p, deep - .1 - p, deep - .1 + p, floorZ - .02, zb - .14)
      elseif support == 'columns' then
        round(scene, M.CELL.white, w, x, deep - .1, floorZ - .02, zb - .14, .13, 6, false, .1)
      else
        box(scene, t, w, x - p, x + p, deep - .1 - p, deep - .1 + p, floorZ - .02, zb - .14, false, true)
      end
    end
  end
  box(scene, t, w, s0, s1, deep - .19, deep - .01, zb - .16, zb, false, false)
  laceRun(scene, home.lace, w, s0, s1, deep - .017, zb - .16)
  -- the rail: a top and a bottom bar between the posts, and at the ends back to the wall
  if home.dressy and ih(h, 337) % 4 ~= 0 then
    local function rail(a, b, o)
      box(scene, t, w, a, b, o - .03, o + .03, floorZ + .82, floorZ + .9, false, false)
      box(scene, t, w, a, b, o - .02, o + .02, floorZ + .1, floorZ + .16, false, false)
      -- the balusters as one louvred picture
      pictured(scene, home.louvre, wp(w, a, o, floorZ + .16), wp(w, b, o, floorZ + .16), wp(w, b, o, floorZ + .82), wp(w, a, o, floorZ + .82))
      pictured(scene, home.louvre, wp(w, b, o - .001, floorZ + .16), wp(w, a, o - .001, floorZ + .16), wp(w, a, o - .001, floorZ + .82), wp(w, b, o - .001, floorZ + .82))
    end
    for k = 1, #posts - 1 do
      local a, b = posts[k], posts[k + 1]
      if not (s > a and s < b) then rail(a + p, b - p, deep - .1) end
    end
  end
  if flatRoof then
    if home.pergola then
      for k = 0, max(1, floor((s1 - s0) / .55)) do
        local x = s0 + min(k * .55, s1 - s0)
        box(scene, t, w, x - .037, x + .037, 0, deep + .18, za, za + .11, true)
      end
      note(c, 'pergola')
    else
      box(scene, M.CELL.concrete, w, s0 - .1, s1 + .1, 0, deep + .17, za, za + .14, true)
      note(c, 'porch_slab')
    end
  else
  local kind = c.roofKind or 'roof_sheet'
  local e = .3
  local ze = zb - fall * e
  sheet(scene, kind, w, {s0 - e, 0, za + .02}, {s1 + e, 0, za + .02}, {s1 + e, deep + e, ze}, {s0 - e, deep + e, ze})
  flat(scene, t, {wp(w, s0 - e, deep + e, ze - .12), wp(w, s1 + e, deep + e, ze - .12), wp(w, s1 + e, deep + e, ze + .01), wp(w, s0 - e, deep + e, ze + .01)})
  flat(scene, t, {wp(w, s1 + e, deep + e, ze - .12), wp(w, s1 + e, 0, za - .1), wp(w, s1 + e, 0, za + .03), wp(w, s1 + e, deep + e, ze + .01)})
  flat(scene, t, {wp(w, s0 - e, 0, za - .1), wp(w, s0 - e, deep + e, ze - .12), wp(w, s0 - e, deep + e, ze + .01), wp(w, s0 - e, 0, za + .03)})
  -- the ceiling: the sheet's underside is the sheet again
  flat(scene, t, {wp(w, s0, 0, za - .08), wp(w, s1, 0, za - .08), wp(w, s1, deep, zb - .15), wp(w, s0, deep, zb - .15)})
  end
  stoop(scene, c, w, s, .8, .35, deep)
  claim(c, w, s0 - .2, s1 + .2, deep + 1)
  note(c, 'front')
  return true
end

M.ENTRY = {stoop = function(scene, c, w, s) stoop(scene, c, w, s, .8, .95); note(c, 'stoop'); return true end,
  canopy = canopy, gable = gablePorch, veranda = veranda, front = frontPorch}
function M.entrance(scene, c)
  local door = c.door
  if not door or c.home.entry == 'none' then return end
  local w = wallOf(door.a, door.b, door.length)
  -- a door on the pavement or a hand from the neighbour's wall has no room for steps
  if not free(c, w, door.s - .8, door.s + .8, 1.0, .25) then return end
  local entry = c.slab and c.slab.wall.door and c.home.entry == 'canopy' and 'stoop' or c.home.entry
  local draw = M.ENTRY[entry] or canopy
  draw(scene, c, w, door.s)
end

-- ---------------------------------------------------------------------------------------------
-- What was built on. A wall of the house other than its door's, free of neighbours, with room
-- before it.
-- a garage's door by the family: cells of the houses' library (house_art.py)
M.GARAGE_DOORS = {us = {'hp_garage_us', 'hp_garage_us2', 'hp_garage_panel'}, oz = {'hp_garage_us', 'hp_garage_us2', 'hp_garage_panel'},
  east = {'hp_garage_swing', 'hp_garage_swing', 'hp_garage_roller', 'hp_garage_panel', 'hp_garage_wood', 'hp_garage_oak'},
  steppe = {'hp_garage_swing', 'hp_garage_wood', 'hp_garage_roller'},
  any = {'hp_garage_panel', 'hp_garage_roller', 'hp_garage_wood', 'hp_garage_up', 'hp_garage_oak'}}
M.REGIONAL_DOORS = {
  us = {'hp_garage_us', 'hp_garage_us2', 'hp_garage_panel', 'hp_garage_slat'},
  japan = {'hp_garage_jp', 'hp_garage_slat', 'hp_garage_roller'},
  china = {'hp_garage_roller', 'hp_garage_jp', 'hp_garage_swing'},
  british = {'hp_garage_uk', 'hp_garage_up', 'hp_garage_wood'},
  med = {'hp_gate_med', 'hp_garage_slat', 'hp_garage_roller'},
  latin = {'hp_gate_la', 'hp_gate_tin', 'hp_garage_roller'},
  africa = {'hp_gate_tin', 'hp_garage_swing'},
  tropic = {'hp_gate_tin', 'hp_gate_la', 'hp_garage_roller'},
  south = {'hp_gate_ornate', 'hp_gate_med', 'hp_gate_tin', 'hp_garage_swing'},
  arid = {'hp_gate_med', 'hp_garage_slat', 'hp_garage_roller'},
}
local function garageDoor(scene, c, w, sA, oA, sB, oB, z0, wide)
  local cells, h = env.cells or NONE, c.home.h
  local names = c.home.doors and M.REGIONAL_DOORS[c.family] or M.GARAGE_DOORS[c.family] or M.GARAGE_DOORS.any
  local cell = cells[names[ih(h, 401) % #names + 1]]
  local dz = 2.15
  if cell then
    pane(scene, cell, w, sA, oA, sB, oB, z0, z0 + dz)
    return
  end
  local kinds = {'door_g_brown', 'door_g_cream', 'door_g_green', 'door_g_blue', 'door_garage'}
  local kind = kinds[ih(h, 403) % #kinds + 1]
  emit(scene, kind, {wp(w, sA, oA, z0, 0, 0), wp(w, sB, oB, z0, 1, 0), wp(w, sB, oB, z0 + dz, 1, 1), wp(w, sA, oA, z0 + dz, 0, 1)}, false)
end

-- A lean-to built on to wall w from s0 to s1, `deep` out. what: shed, garage, glass.
-- streetSide: -1 or 1 when the street lies along the wall's start or end (a garage's door
-- looks that way), nil when it lies before the wall or is not known.
local function leanTo(scene, c, w, s0, s1, deep, what, streetSide)
  local home, h, dress = c.home, c.home.h, c.dress
  local za = attach(c, w)
  local zg = lowest(c, w, s0, s1, deep) - .3
  local floorZ = c.base + .05
  local need = what == 'garage' and 2.3 or 2.0
  local fall = max(.06, min(.3, (za - floorZ - need) / (deep + .2)))
  local zo = za - fall * deep
  if zo - floorZ < need - .05 then return false end
  local kind = c.kind
  if what == 'shed' then
    local own = {'clad_o_boards', 'clad_o_bd_brown', 'clad_o_bd_green', 'clad_o_slab', 'clad_o_brick', 'clad_o_cinder'}
    local pickOwn = own[ih(h, 411) % #own + 1]
    if c.ownArt and ih(h, 413) % 3 ~= 0 then kind = pickOwn end
  end
  local runs = {{s0, 0, s0, deep, za, zo}, {s0, deep, s1, deep, zo, zo}, {s1, deep, s1, 0, zo, za}}
  local t = home.trim
  if what == 'glass' then
    local cell = (env.cells or NONE).hp_conservatory or glazeCell(c)
    local pk = plinthKind(c)
    for k, q in ipairs(runs) do
      wall(scene, c.kind, w, q[1], q[2], q[3], q[4], zg, floorZ + .55, floorZ + .55, c.base)
      if cell then glazed(scene, cell, w, q[1], q[2], q[3], q[4], floorZ + .55, min(q[5], q[6]) - .05)
      else pictured(scene, M.CELL.glass, wp(w, q[1], q[2], floorZ + .55), wp(w, q[3], q[4], floorZ + .55), wp(w, q[3], q[4], min(q[5], q[6])), wp(w, q[1], q[2], min(q[5], q[6]))) end
      flat(scene, t, {wp(w, q[1], q[2], min(q[5], q[6]) - .06), wp(w, q[3], q[4], min(q[5], q[6]) - .06), wp(w, q[3], q[4], q[6] + .02), wp(w, q[1], q[2], q[5] + .02)})
    end
    -- a glass roof: panes between white bars
    local n = max(2, floor((s1 - s0) / .8))
    for k = 0, n - 1 do
      local a, b = s0 + (s1 - s0) * k / n, s0 + (s1 - s0) * (k + 1) / n
      pictured(scene, M.CELL.glass, wp(w, a, deep + .1, zo - fall * .1), wp(w, b, deep + .1, zo - fall * .1), wp(w, b, 0, za + .02), wp(w, a, 0, za + .02), true)
    end
  else
    for k, q in ipairs(runs) do
      wall(scene, kind, w, q[1], q[2], q[3], q[4], zg, q[5], q[6], c.base)
    end
    local roofKind = c.roofKind or 'roof_sheet'
    if what == 'shed' and c.ownArt and ih(h, 415) % 2 == 0 then roofKind = pick(h, 417, {'roof_o_wave', 'roof_o_felt', 'roof_o_tin'}) end
    local e = .2
    local ze = zo - fall * e
    sheet(scene, roofKind, w, {s0 - e, 0, za + .02}, {s1 + e, 0, za + .02}, {s1 + e, deep + e, ze}, {s0 - e, deep + e, ze})
    flat(scene, t, {wp(w, s0 - e, deep + e, ze - .11), wp(w, s1 + e, deep + e, ze - .11), wp(w, s1 + e, deep + e, ze + .01), wp(w, s0 - e, deep + e, ze + .01)})
    flat(scene, t, {wp(w, s1 + e, deep + e, ze - .11), wp(w, s1 + e, 0, za - .09), wp(w, s1 + e, 0, za + .03), wp(w, s1 + e, deep + e, ze + .01)})
    flat(scene, t, {wp(w, s0 - e, 0, za - .09), wp(w, s0 - e, deep + e, ze - .11), wp(w, s0 - e, deep + e, ze + .01), wp(w, s0 - e, 0, za + .03)})
    if what == 'garage' then
      -- the door: in the end that looks to the street, else in the front
      local wide = 2.5
      if streetSide and deep >= wide + .5 then
        if streetSide < 0 then garageDoor(scene, c, w, s0 - .025, (deep - wide) / 2, s0 - .025, (deep + wide) / 2, floorZ, wide)
        else garageDoor(scene, c, w, s1 + .025, (deep + wide) / 2, s1 + .025, (deep - wide) / 2, floorZ, wide) end
      elseif s1 - s0 >= wide + .4 then
        local m = (s0 + s1) / 2
        garageDoor(scene, c, w, m - wide / 2, deep + .025, m + wide / 2, deep + .025, floorZ, wide)
      end
    else
      -- a shed: a plank door in its front and a small window beside it
      local m = s0 + (s1 - s0) * (ih(h, 419) % 2 == 0 and .3 or .7)
      local door = (env.cells or NONE).ua_door_plank
      if c.family ~= 'east' and c.family ~= 'steppe' then door = (env.cells or NONE).hp_door_back or dress.kitDoor or door end
      if door and s1 - s0 > 1.6 then
        pane(scene, door, w, m - .42, deep + .025, m + .42, deep + .025, floorZ, floorZ + min(1.95, zo - floorZ - .1))
      end
      local win = dress.kitWin
      if win and s1 - s0 > 3.2 then
        local x = s0 + (s1 - s0) * (ih(h, 419) % 2 == 0 and .72 or .28)
        pane(scene, win, w, x - .35, deep + .025, x + .35, deep + .025, floorZ + 1.05, floorZ + 1.05 + min(.7, zo - floorZ - 1.25))
      end
    end
  end
  shell(scene, c, w, s0, s1, deep, zg, zo)
  claim(c, w, s0 - .2, s1 + .2, deep + .4)
  return true
end

local function gabledWing(scene, c, w, s0, s1, deep, garage, streetSide)
  -- Build the wing in its own frame with its gable and door facing the street.
  local front, left, right, depth = w, s0, s1, deep
  if streetSide then
    front = turned(w, streetSide < 0 and s0 or s1, streetSide < 0 and 0 or deep, streetSide > 0)
    left, right, depth = 0, deep, s1 - s0
  else
    front = wallOf(wp(w, s0, deep), wp(w, s1, deep))
    left, right = 0, s1 - s0
  end
  local z0 = c.base + .05
  local eave = min(z0 + 2.65, attach(c, w) - .06)
  if eave < z0 + 2.25 then return false end
  local mid, peak = (left + right) / 2, eave + min(1.15, (right - left) * .29)
  local zg = lowest(c, w, s0, s1, deep) - .3
  local roof = c.roofKind or 'roof_sheet'
  local e = .12
  wall(scene, c.kind, front, left, 0, mid, 0, zg, eave, peak, z0)
  wall(scene, c.kind, front, mid, 0, right, 0, zg, peak, eave, z0)
  if streetSide then
    wall(scene, c.kind, front, right, -depth, mid, -depth, zg, eave, peak, z0)
    wall(scene, c.kind, front, mid, -depth, left, -depth, zg, peak, eave, z0)
  end
  wall(scene, c.kind, front, left, -depth, left, 0, zg, eave, eave, z0)
  wall(scene, c.kind, front, right, 0, right, -depth, zg, eave, eave, z0)
  sheet(scene, roof, front, {left - e, -depth, eave - .06}, {mid, -depth, peak}, {mid, e, peak}, {left - e, e, eave - .06})
  sheet(scene, roof, front, {mid, -depth, peak}, {right + e, -depth, eave - .06}, {right + e, e, eave - .06}, {mid, e, peak})
  if garage then
    garageDoor(scene, c, front, mid - 1.25, .025, mid + 1.25, .025, z0, 2.5)
  else
    local win = c.dress.kitWin
    if win then pane(scene, win, front, mid - .64, .025, mid + .64, .025, z0 + .95, z0 + 2.05) end
  end
  shell(scene, c, w, s0, s1, deep, zg, eave)
  claim(c, w, s0 - .2, s1 + .2, deep + .25)
  return true
end

-- A carport beside the wall: four posts, a flat roof, and a car under it for the tile's parking.
local function carport(scene, c, w, s0, s1, deep)
  local home = c.home
  local t = home.trim
  local zg = lowest(c, w, s0, s1, deep)
  local zt = max(zg + 2.3, c.base + 2.35)
  if zt > attach(c, w) + .6 then zt = attach(c, w) + .2 end
  local p = .06
  for _, corner in ipairs({{s0 + .15, deep - .15}, {s1 - .15, deep - .15}, {s0 + .15, .25}, {s1 - .15, .25}}) do
    box(scene, t, w, corner[1] - p, corner[1] + p, corner[2] - p, corner[2] + p, zg - .2, zt, false, true)
  end
  local kind = c.ownArt and ih(home.h, 421) % 2 == 0 and 'roof_o_poly' or (c.roofKind or 'roof_sheet')
  sheet(scene, kind, w, {s0 - .1, 0.05, zt + .14}, {s1 + .1, 0.05, zt + .14}, {s1 + .1, deep + .15, zt + .04}, {s0 - .1, deep + .15, zt + .04})
  box(scene, t, w, s0 - .1, s1 + .1, deep - .02, deep + .15, zt - .1, zt + .04, false, true)
  flat(scene, t, {wp(w, s1 + .1, deep + .15, zt - .1), wp(w, s1 + .1, .05, zt), wp(w, s1 + .1, .05, zt + .14), wp(w, s1 + .1, deep + .15, zt + .04)})
  flat(scene, t, {wp(w, s0 - .1, .05, zt), wp(w, s0 - .1, deep + .15, zt - .1), wp(w, s0 - .1, deep + .15, zt + .04), wp(w, s0 - .1, .05, zt + .14)})
  -- the car: along the wall
  if c.parking and s1 - s0 >= 5 then
    local m = wp(w, (s0 + s1) / 2, deep / 2 + .1)
    c.parking[#c.parking + 1] = {m[1], m[2], c.ground(m[1], m[2]) or zg, math.atan2(w.ty, w.tx) + (ih(home.h, 423) % 2 == 0 and pi or 0)}
  end
  claim(c, w, s0 - .2, s1 + .2, deep + .3)
  return true
end

function M.extension(scene, c)
  local home, h = c.home, c.home.h
  local what = home.side
  if what == 'none' or c.floors > 2 then return end
  local garage = what == 'garage' or what == 'gwing'
  -- the walls to choose from: whole ones, not the door's, long enough
  local best, bestScore
  local n = #c.ring
  for k = 1, n do
    local a, b = c.ring[k], c.ring[k % n + 1]
    local length = sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
    if length >= 4.2 and not hiddenAt(c, a) and not doorOn(c, a, b, length) then
      local w = wallOf(a, b, length)
      -- a garage and a carport stand on a wall across the street's way; a shed and a conservatory
      -- away from the street
      local score = ih(h, 431, k) % 100
      if c.streetX then
        local facing = w.nx * c.streetX + w.ny * c.streetY
        if garage or what == 'carport' then score = score + (abs(facing) < .4 and 300 or facing > 0 and -200 or 0)
        else score = score + (facing < -.4 and 300 or facing > .4 and -300 or 100) end
      end
      if not bestScore or score > bestScore then best, bestScore = w, score end
    end
  end
  if not best then return end
  local w = best
  local streetSide
  if c.streetX then
    local along = w.tx * c.streetX + w.ty * c.streetY
    if abs(along) > .6 then streetSide = along > 0 and 1 or -1 end
  end
  local wide, deep
  if garage then
    -- its long side runs to the street: across the wall when the street is at the wall's end
    if streetSide then wide, deep = min(w.L - .3, range(h, 433, 5.4, 6.4)), range(h, 435, 3.1, 3.8)
    else wide, deep = min(w.L - .3, range(h, 433, 3.2, 3.9)), range(h, 435, 4.5, 5.5) end
  elseif what == 'carport' then wide, deep = min(w.L - .2, 5.4), 2.9
  elseif what == 'glass' or what == 'wing' then wide, deep = min(w.L - .6, range(h, 433, 2.8, 4.2)), range(h, 435, 2.2, 3.2)
  else wide, deep = min(w.L - .4, range(h, 433, 2.4, 4.5)), range(h, 435, 1.8, 3.0) end
  if wide < 2.2 then return end
  -- at the end of the wall nearest the street for a garage, at either end or in the middle else
  local s0
  if streetSide and (garage or what == 'carport') then s0 = streetSide < 0 and .15 or w.L - .15 - wide
  else s0 = ({.2, (w.L - wide) / 2, w.L - .2 - wide})[ih(h, 437) % 3 + 1] end
  local s1 = s0 + wide
  if not clearPart(c, w, s0, s1, deep, .8) then
    -- a narrower shed where the garage has no room
    if garage or what == 'glass' or what == 'wing' then what, deep = 'shed', min(deep, 2.2) else return end
    wide = min(wide, 3.2); s1 = s0 + wide
    if not clearPart(c, w, s0, s1, deep, .6) then return end
  end
  local ok
  if what == 'carport' then ok = carport(scene, c, w, s0, s1, deep)
  elseif what == 'gwing' or what == 'wing' then
    ok = gabledWing(scene, c, w, s0, s1, deep, garage, garage and streetSide)
    if not ok then what = garage and 'garage' or 'shed' end
  end
  if not ok and what ~= 'carport' then ok = leanTo(scene, c, w, s0, s1, deep, what, streetSide) end
  if ok then note(c, what) end
end

-- ---------------------------------------------------------------------------------------------
-- The walls' dress.
-- A window's shutters (a louvred leaf each side, open against the wall) or its painted surround.
-- Called from the generator's openings for every window: s its middle, w its width, z0..z1.
function M.window(scene, home, a, b, length, s, ww, z0, z1)
  if not home then return end
  local w = wallOf(a, b, length)
  if home.deco then
    home.wins = home.wins or {}
    home.wins[#home.wins + 1] = {p = wp(w, s, 0), ww = ww, z0 = z0, z1 = z1, nx = w.nx, ny = w.ny}
  end
  if not (home.shutters or home.surround) then return end
  fast = M.FAST and home.inside and true or false
  if home.shutters then
    if ww > 1.7 then return end
    local lw = min(.6, ww * .48)
    if s - ww / 2 - lw < .15 or s + ww / 2 + lw > length - .15 then return end
    pictured(scene, home.louvre, wp(w, s - ww / 2 - lw, .035, z0), wp(w, s - ww / 2, .035, z0), wp(w, s - ww / 2, .035, z1), wp(w, s - ww / 2 - lw, .035, z1))
    pictured(scene, home.louvre, wp(w, s + ww / 2, .035, z0), wp(w, s + ww / 2 + lw, .035, z0), wp(w, s + ww / 2 + lw, .035, z1), wp(w, s + ww / 2, .035, z1))
  else
    local m = .09
    flat(scene, home.trim, {wp(w, s - ww / 2 - m, .018, z0 - m * .6), wp(w, s + ww / 2 + m, .018, z0 - m * .6),
      wp(w, s + ww / 2 + m, .018, z1 + m), wp(w, s - ww / 2 - m, .018, z1 + m)})
  end
end

local function wallsOf(c)
  local walls = {}
  for k, a in ipairs(c.ring) do
    local b = c.ring[k % #c.ring + 1]
    local length = sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
    if length >= 1.5 and not hiddenAt(c, a) then
      local w = wallOf(a, b, length)
      w.index, w.windows = k, {}
      if doorOn(c, a, b, length) then
        local d = c.door
        local p = wp(wallOf(d.a, d.b, d.length), d.s, 0)
        w.door = (p[1] - w.x) * w.tx + (p[2] - w.y) * w.ty
      end
      w.face = c.streetX and (w.nx * c.streetX + w.ny * c.streetY) or (w.door and 1 or 0)
      for _, opening in ipairs(c.home.wins or NONE) do
        local dx, dy = opening.p[1] - w.x, opening.p[2] - w.y
        local s = dx * w.tx + dy * w.ty
        if s > .05 and s < w.L - .05 and abs(dx * w.nx + dy * w.ny) < .08 and w.nx * opening.nx + w.ny * opening.ny > .98 then
          w.windows[#w.windows + 1] = {s = s, ww = opening.ww, z0 = opening.z0, z1 = opening.z1}
        end
      end
      walls[#walls + 1] = w
    end
  end
  return walls
end

local function windowOf(c, upper, width, where)
  local best, opening, score
  for _, w in ipairs(c.walls) do
    for _, v in ipairs(w.windows) do
      if (v.z0 >= c.base + env.floor) == upper and min(v.s, w.L - v.s) > width / 2 + .15
        and (upper or not w.door or abs(w.door - v.s) > width / 2 + (c.door.dw or 1) / 2 + .2) then
        local value = w.face * where + 1 - abs(v.s / w.L - .5)
        if not score or value > score then best, opening, score = w, v, value end
      end
    end
  end
  return best, opening
end

local function winOn(scene, c, w, s0, o0, s1, o1, z0, z1)
  if c.dress.kitWin then
    pane(scene, c.dress.kitWin, w, s0, o0, s1, o1, z0, z1)
  elseif c.dress.cell then
    local uv = c.dress.cell
    emit(scene, c.dress.win, {wp(w, s0, o0, z0, uv[1], uv[4]), wp(w, s1, o1, z0, uv[3], uv[4]),
      wp(w, s1, o1, z1, uv[3], uv[2]), wp(w, s0, o0, z1, uv[1], uv[2])}, false)
  end
end

function M.bay(scene, c)
  if not c.home.deco or not c.home.bay then return end
  local w, v = windowOf(c, false, 2.45, 2)
  if not w then return end
  local half, depth = min(1.25, v.ww * .5 + .36), .53
  local s0, s1 = v.s - half, v.s + half
  if not clearPart(c, w, s0, s1, depth + .12, .24) then return end
  local top = v.z1 + .14
  local left, right, base = s0 + .29, s1 - .29, v.z0 - .13
  local runs = {{s0, 0, left, depth}, {left, depth, right, depth}, {right, depth, s1, 0}}
  for _, q in ipairs(runs) do
    wall(scene, c.kind, w, q[1], q[2], q[3], q[4], base, top, top, c.base)
  end
  winOn(scene, c, w, left + .045, depth + .025, right - .045, depth + .025, v.z0, v.z1)
  winOn(scene, c, w, s0 + .06, .12, left - .006, depth + .011, v.z0 + .04, v.z1 - .04)
  winOn(scene, c, w, right + .006, depth + .011, s1 - .06, .12, v.z0 + .04, v.z1 - .04)
  sheet(scene, c.roofKind or 'roof_sheet', w, {s0 - .08, 0, top + .25}, {s1 + .08, 0, top + .25},
    {right + .08, depth + .08, top}, {left - .08, depth + .08, top})
  if env.collide then
    for _, q in ipairs(runs) do env.collide(scene, wp(w, q[1], q[2]), wp(w, q[3], q[4]), base, top) end
  end
  claim(c, w, s0, s1, depth + .08)
  v.used = true
  note(c, 'bay')
end

-- Corner boards (a timber house's) or quoins (a brick or rendered one's): a strip up each side
-- of every outer corner.
function M.corners(scene, c)
  local home = c.home
  if not (home.quoins or home.corner) or #c.ring > 8 then return end
  local wide = home.corner and .14 or .3
  local cell = home.corner and home.trim or (home.trimName == 'white' and M.CELL.cream or M.CELL.white)
  local n, z0 = #c.ring, c.base + (c.dress.plinth and env.plinth or 0)
  local z1 = c.roof and c.roof.low - M.FASCIA or c.top
  for k = 1, n do
    local a, b = c.ring[k], c.ring[k % n + 1]
    local length = sqrt((b[1] - a[1]) ^ 2 + (b[2] - a[2]) ^ 2)
    if length > 1.2 and not hiddenAt(c, a) then
      local w = wallOf(a, b, length)
      flat(scene, cell, {wp(w, -.02, .022, z0), wp(w, wide, .022, z0), wp(w, wide, .022, z1), wp(w, -.02, .022, z1)})
      flat(scene, cell, {wp(w, length - wide, .022, z0), wp(w, length + .02, .022, z0), wp(w, length + .02, .022, z1), wp(w, length - wide, .022, z1)})
    end
  end
  note(c, home.corner and 'corner' or 'quoins')
end

-- What hangs on the door's wall: a dish, an air conditioner, the gas pipe.
function M.fittings(scene, c)
  local home, h, door = c.home, c.home.h, c.door
  if not door then return end
  local w = wallOf(door.a, door.b, door.length)
  local top = c.roof and c.roof.low - M.FASCIA - .1 or c.top - .2
  if home.gas and w.L > 5 and c.floors < 2 then
    -- the yellow pipe: up out of the ground at one end of the wall, along it under the eaves,
    -- down to the meter by the door
    local g, z = M.CELL.gas, min(top - .1, c.base + 2.55)
    local s0 = door.s < w.L / 2 and w.L - .35 or .35
    local s1 = door.s + (s0 > door.s and 1.0 or -1.0)
    box(scene, g, w, min(s0, s1), max(s0, s1), .05, .09, z, z + .04, false, false)
    box(scene, g, w, s0 - .02, s0 + .02, .05, .09, lowest(c, w, s0 - .1, s0 + .1, .1), z, false, true)
    box(scene, g, w, s1 - .02, s1 + .02, .05, .09, c.base + 1.25, z, false, true)
    box(scene, M.CELL.grey, w, s1 - .16, s1 + .16, .03, .2, c.base + .95, c.base + 1.3, true, false)
    note(c, 'gas')
  end
  if home.dish and w.L > 3.5 then
    local s = door.s < w.L / 2 and w.L - .7 or .7
    local z = min(top - .35, c.base + c.height - .5)
    local d = turned(w, s, .32, false)
    round(scene, M.CELL.white, d, 0, 0, z - .02, z + .02, .3, 8, true)
    -- the dish: a disc tilted up to the sky, on an arm
    local disc = {}
    for k = 1, 8 do
      local t = (k - .5) * pi / 4
      disc[k] = wp(w, s + cos(t) * .3, .34 + sin(t) * .1, z + .12 + sin(t) * .27)
    end
    emit(scene, 'dish', disc, false)
    box(scene, M.CELL.zinc, w, s - .02, s + .02, .02, .3, z + .08, z + .12, true, false)
    note(c, 'dish')
  end
  if home.ac and w.L > 4 then
    local s = door.s < w.L / 2 and w.L * .72 or w.L * .28
    local z = c.floors >= 2 and c.base + env.floor + .3 or min(top - .65, c.base + 2.2)
    if c.family == 'us' or c.family == 'oz' then
      -- a condenser on a pad on the ground
      local zg = lowest(c, w, s - .5, s + .5, .9)
      box(scene, M.CELL.concrete, w, s - .5, s + .5, .25, 1.05, zg - .1, zg + .08, false, false)
      box(scene, M.CELL.grey, w, s - .4, s + .4, .3, 1.0, zg + .08, zg + .85, false, false)
      pictured(scene, M.CELL.vent, wp(w, s - .34, .36, zg + .852), wp(w, s + .34, .36, zg + .852), wp(w, s + .34, .94, zg + .852), wp(w, s - .34, .94, zg + .852), true)
    else
      box(scene, M.CELL.white, w, s - .4, s + .4, .06, .36, z, z + .55, false, false)
      pictured(scene, M.CELL.vent, wp(w, s - .34, .362, z + .05), wp(w, s + .12, .362, z + .05), wp(w, s + .12, .362, z + .5), wp(w, s - .34, .362, z + .5))
    end
    note(c, 'ac')
  end
end

-- Choose a clear run along a wall. Ground pieces register their footprint so other
-- pieces, nearby houses and vegetation all see it when they pick their positions.
local function site(c, width, depth, salt, facing, tall)
  local best, along, score
  local half = width / 2
  for _, w in ipairs(c.walls) do
    if w.L > width + .6 then
      for k, s in ipairs({half + .3, w.L - half - .3, w.L * .5}) do
        local value = w.face * facing + range(c.home.h, salt + k, 0, 1) + w.index * .0001
        if (not score or value > score)
          and (not w.door or abs(s - w.door) > half + (c.door.dw or 1) / 2 + .4) then
          local open = true
          if tall then
            for _, win in ipairs(w.windows) do
              if win.z0 < c.base + tall and abs(win.s - s) < (win.ww + width) / 2 + .12 then open = false; break end
            end
          end
          if open and clearPart(c, w, s - half, s + half, depth, .22) then best, along, score = w, s, value end
        end
      end
    end
  end
  return best, along
end

local function groundAt(c, w, s, out)
  local p = wp(w, s, out)
  return c.ground(p[1], p[2]) or c.base
end

local function cardsAtGround(scene, c, cell, salt, facing, crossed)
  local size = DECO[cell]
  local wide, depth = size[5], crossed and min(.9, size[5]) or .34
  local hives = cell == 'beehives'
  if hives then depth = 1.95 end
  local w, s = site(c, wide, depth + .1, salt, facing, not hives and size[6])
  if not w then return end
  local out = hives and 1.7 or depth * .6
  local z = groundAt(c, w, s, out) - .025
  cutout(scene, cell, w, s, out, z, 1)
  if crossed then
    cutoutRun(scene, cell, turned(w, s, out, false), -depth * .38, 0, depth * .38, 0, z, z + size[6])
  end
  claim(c, w, s - wide / 2, s + wide / 2, depth + .1, hives and out - .3 or nil)
  return true
end

local function windowDeco(scene, c)
  local home = c.home
  local name = home.box or home.awning or home.grille or home.blind
  if not name then return end
  local count = 0
  for _, w in ipairs(c.walls) do
    for _, v in ipairs(w.windows) do
      if count >= 3 then return end
      if not v.used and w.face >= 0 and chance(home.h, 608 + w.index * 11 + floor(v.s * 7 + v.z0 * 3), .58) then
        local half = v.ww * .5
        if home.box then
          cutoutRun(scene, name, w, v.s - half, .22, v.s + half, .22, v.z0 - .29, v.z0 + .22)
          box(scene, M.CELL.darkbrown, w, v.s - half * .9, v.s + half * .9, .045, .21, v.z0 - .275, v.z0 - .16, true, true)
        elseif home.awning then
          local left, right = v.s - half - .1, v.s + half + .1
          local top = v.z1 + .17
          cutoutOn(scene, name, wp(w, left, .68, top - .36), wp(w, right, .68, top - .36),
            wp(w, right, .05, top), wp(w, left, .05, top))
          flat(scene, home.trim, {wp(w, left, .05, top - .39), wp(w, right, .05, top - .39),
            wp(w, right, .67, top - .34), wp(w, left, .67, top - .34)})
        else
          cutoutRun(scene, name, w, v.s - half, .07, v.s + half, .07, v.z0, v.z1)
        end
        count = count + 1
        note(c, home.box and 'flower_box' or home.awning and 'awning' or home.grille and 'grille' or 'blind')
      end
    end
  end
end

local function clothesline(scene, c, name)
  local item = DECO[name]
  local rack = name == 'laundry_rack' or name == 'hoist'
  local w, s = site(c, item[5], 2.3, 619, -2)
  if not w then return end
  local out, half = 2.1, item[5] / 2
  local z = groundAt(c, w, s, out)
  if not rack then
    local top = z + 1.93
    for _, x in ipairs({s - half, s + half}) do
      box(scene, M.CELL.zinc, w, x - .028, x + .028, out - .028, out + .028, groundAt(c, w, x, out) - .04, top, false, true)
    end
    z = top - item[6]
  end
  cutout(scene, name, w, s, out, z, 1)
  claim(c, w, s - half, s + half, 2.3)
  note(c, 'washing')
end

function M.living(scene, c)
  local home = c.home
  windowDeco(scene, c)
  if home.vine then
    local item = DECO[home.vine]
    local scale = min(.85, (c.height - .3) / item[6])
    local wide, tall = min(item[5] * scale, 1.45), item[6] * scale
    local w, s = site(c, wide, .15, 629, 1, tall)
    if w then
      local z = groundAt(c, w, s, .07)
      cutoutRun(scene, home.vine, w, s - wide / 2, .055, s + wide / 2, .055, z, z + tall)
      note(c, 'vine')
    end
  end
  if home.pot then
    local hung = home.pot == 'pots_hanging'
    local w, s
    if hung then w, s = site(c, DECO[home.pot][5], .42, 639, 2, 2.3) end
    if w then
      local z = min(c.base + 2.18, attach(c, w) - .67)
      cutout(scene, home.pot, w, s, .38, z, 1)
      box(scene, home.trim, w, s - .012, s + .012, .02, .38, z + .51, z + .54, true)
      note(c, 'pot')
    elseif not hung and cardsAtGround(scene, c, home.pot, 639, 2, true) then
      note(c, 'pot')
    end
  end
  if home.wash and not c.washOnBalcony then clothesline(scene, c, home.wash) end
  for k = 1, home.things do
    local cell = cutPick(home.h, 651 + k * 2, home.r.thingList)
    if cell then
      if cell == 'hang_corn' or cell == 'hang_chili' then
        home.hanging = cell
      else
        local public = cell == 'bike' or cell == 'scooter' or cell == 'bench' or cell == 'chairs'
        if cardsAtGround(scene, c, cell, 665 + k * 3, public and 1 or -1, cell == 'barrel' or cell == 'cylinders') then
          note(c, 'yard_deco')
        end
      end
    end
  end
  for _, w in ipairs(c.walls) do
    if w.door then
      local s, half = w.door, (c.door.dw or 1) / 2
      local middle = c.base + 1.6
      if home.wreath then cutout(scene, 'wreath', w, s, .072, middle, .75); note(c, 'wreath') end
      for _, side in ipairs({-1, 1}) do
        local x = s + side * (half + .26)
        if min(x, w.L - x) > .19 and (home.lantern or (home.hanging and side == 1)) then
          cutout(scene, home.lantern and 'lantern' or home.hanging, w, x, .095, middle, .72)
          note(c, home.lantern and 'lantern' or 'hanging')
        end
      end
      break
    end
  end
end

function M.rainTank(scene, c)
  if not c.home.butt then return end
  local w, s = site(c, 1.25, 1.1, 683, -2, 1.45)
  if not w then return end
  local out, radius = .63, .51
  local z = groundAt(c, w, s, out) - .025
  local cell = c.family == 'oz' and M.CELL.tank_steel or M.CELL.tank_blue
  box(scene, M.CELL.concrete, w, s - .57, s + .57, .07, 1.18, z, z + .18)
  round(scene, cell, w, s, out, z + .18, z + 1.3, radius, 8)
  round(scene, cell, w, s, out, z + 1.3, z + 1.43, radius, 8, true, .14)
  claim(c, w, s - .57, s + .57, 1.18)
  note(c, 'rain_tank')
end

local function rail(scene, c, w, s0, s1, out, z)
  local name, trim = c.home.rail, c.home.trim
  local function run(a, b, x, y)
    if name then
      local length = sqrt((b - a) ^ 2 + (y - x) ^ 2)
      local panels = max(1, floor(length / DECO[name][5] + .5))
      for k = 0, panels - 1 do
        local l, r = k / panels, (k + 1) / panels
        cutoutRun(scene, name, w, a + (b - a) * l, x + (y - x) * l, a + (b - a) * r, x + (y - x) * r, z, z + 1.02)
      end
    else
      wall(scene, 'parapet', w, a, x, b, y, z, z + .92, z + .92, z)
      wall(scene, 'parapet', w, b, y, a, x, z, z + .92, z + .92, z)
    end
  end
  run(s0, s0, 0, out)
  run(s0, s1, out, out)
  run(s1, s1, out, 0)
  box(scene, trim, w, s0, s1, out - .04, out + .04, z + .94, z + 1.02, false)
end

local function slabOf(c)
  if not c.home.balcony or c.floors < 2 or c.family == 'alpine' or c.family == 'japan' then return end
  local w, v = windowOf(c, true, 2.5, 2)
  if not w or (w.door and c.home.entry ~= 'canopy' and c.home.entry ~= 'stoop' and c.home.entry ~= 'none') then return end
  local half = min(1.75, min(v.s, w.L - v.s) - .22)
  if free(c, w, v.s - half, v.s + half, 1.16, .28) then return {wall = w, win = v, half = half} end
end

local function slabBalcony(scene, c)
  local h, slab = c.home, c.slab
  if not slab then return end
  local w, v = slab.wall, slab.win
  local s0, s1, out = v.s - slab.half, v.s + slab.half, 1.15
  local z = c.base + env.floor + .08
  if c.dress.kitDoor then pane(scene, c.dress.kitDoor, w, v.s - v.ww * .5, .072, v.s + v.ww * .5, .072, z, v.z1) end
  box(scene, M.CELL.concrete, w, s0, s1, .005, out, z - .17, z, true)
  flat(scene, M.CELL.concrete, {wp(w, s1, .005, z - .17), wp(w, s0, .005, z - .17), wp(w, s0, out, z - .17), wp(w, s1, out, z - .17)})
  rail(scene, c, w, s0, s1, out - .05, z)
  if h.wash and h.wash ~= 'hoist' and h.wash ~= 'laundry_rack' then
    cutoutRun(scene, h.wash, w, s0 + .13, out + .016, s1 - .13, out + .016, z + .37, z + .98)
    c.washOnBalcony = true
  end
  v.used = true
  note(c, 'slab_balcony')
end

function M.outstair(scene, c)
  if not c.home.outstair then return end
  local w, v = windowOf(c, true, 2.4, -2)
  if v and v.used then return end
  local roofAccess = not w and not c.roof and c.dress.shape == 'flat' and (c.dress.rim or 0) <= .24
  if roofAccess then
    for _, wall in ipairs(c.walls) do
      if wall.L >= 6 and not wall.door and (not w or wall.face < w.face) then w = wall end
    end
    if w then v = {s = w.L * .23} end
  end
  if not w then return end
  local targetZ = roofAccess and c.top + .04 or c.base + env.floor + .08
  local run, landing, depth = 4.1, .95, 1.0
  local direction = v.s > w.L / 2 and -1 or 1
  local start, endAt = v.s - landing / 2, v.s + landing / 2
  if direction > 0 then endAt = endAt + run else start = start - run end
  if start < .18 or endAt > w.L - .18 or (w.door and w.door > start - .6 and w.door < endAt + .6)
    or not clearPart(c, w, start, endAt, depth + .1, .28) then return end
  local z0 = groundAt(c, w, direction > 0 and endAt or start, depth / 2)
  if targetZ - z0 < 1.1 or targetZ - z0 > 4 then return end
  local hi = v.s + direction * landing / 2
  local t = M.CELL.concrete
  box(scene, t, w, v.s - landing / 2, v.s + landing / 2, .04, depth, targetZ - .18, targetZ, true)
  local steps = min(23, max(8, floor((targetZ - z0) / .19 + .5)))
  for i = 1, steps do
    local a, b = hi + direction * run * (i - 1) / steps, hi + direction * run * i / steps
    local top = targetZ + (z0 - targetZ) * (i - 1) / steps
    box(scene, t, w, min(a, b), max(a, b), .06, depth, top - .23, top, true)
  end
  local endS = direction > 0 and endAt or start
  local trim = c.home.trim
  for k = 0, 4 do
    local s, z = hi + (endS - hi) * k / 4, targetZ + (z0 - targetZ) * k / 4
    box(scene, trim, w, s - .022, s + .022, depth - .046, depth, z, z + .9, false, true)
  end
  flat(scene, trim, {wp(w, hi, depth, targetZ + .84), wp(w, endS, depth, z0 + .84),
    wp(w, endS, depth, z0 + .91), wp(w, hi, depth, targetZ + .91)})
  if not roofAccess and c.dress.kitDoor then
    pane(scene, c.dress.kitDoor, w, v.s - v.ww * .5, .072, v.s + v.ww * .5, .072, targetZ, v.z1)
  end
  if env.collide then
    local mid = (hi + endS) / 2
    env.collide(scene, wp(w, hi, depth), wp(w, mid, depth), (z0 + targetZ) / 2 - .3, (z0 + targetZ) / 2 + .75)
    env.collide(scene, wp(w, hi, .06), wp(w, hi, depth), targetZ - .25, targetZ)
  end
  v.used = true
  claim(c, w, start, endAt, depth)
  note(c, 'outstair')
end

-- A long balcony across a gable wall's upper floor (a chalet's, a Japanese house's): a deck on
-- brackets, a rail, posts up to the eaves on some.
function M.balcony(scene, c)
  local home, r = c.home, c.roof
  if home.deco and c.family ~= 'alpine' and c.family ~= 'japan' then return slabBalcony(scene, c) end
  if not home.balcony or c.floors < 2 or not r or r.broken then return false end
  local f = r.frame
  -- on the wall along the ridge that looks to the street, else the first
  local d = c.streetV or (ih(home.h, 441) % 2 == 0 and -1 or 1)
  if winged(r, d, f.u0, f.u1) then return false end
  local edge = d < 0 and f.v0 or f.v1
  local w = roofWall(f, edge, d)
  for _, hid in ipairs(c.hidden or NONE) do
    if abs((hid[1][1] - w.x) * w.nx + (hid[1][2] - w.y) * w.ny) < .3 then return false end
  end
  local deep = 1.0
  local s0, s1 = r.length * .12, r.length * .88
  if not free(c, w, s0, s1, deep, .3) then return false end
  local z, t = c.base + env.floor - .05, home.trim
  box(scene, t, w, s0, s1, 0, deep, z - .12, z, true, false)
  flat(scene, t, {wp(w, s0, 0, z - .12), wp(w, s0, deep, z - .12), wp(w, s1, deep, z - .12), wp(w, s1, 0, z - .12)})
  if home.rail then
    rail(scene, c, w, s0, s1, deep, z)
    if home.wash and (home.wash == 'laundry_futon' or home.wash == 'laundry_pole') then
      cutout(scene, home.wash, w, (s0 + s1) / 2, deep + .045, z + .32, min(1, (s1 - s0) / DECO[home.wash][5]))
      c.washOnBalcony = true
    elseif home.box then
      cutout(scene, home.box, w, (s0 + s1) / 2, deep + .065, z + .6, .83)
    end
    note(c, 'balcony')
    return true
  end
  box(scene, t, w, s0, s1, deep - .05, deep, z + .92, z + 1.0, false, false)
  pictured(scene, home.louvre, wp(w, s0, deep - .02, z), wp(w, s1, deep - .02, z), wp(w, s1, deep - .02, z + .92), wp(w, s0, deep - .02, z + .92))
  pictured(scene, home.louvre, wp(w, s1, deep - .03, z), wp(w, s0, deep - .03, z), wp(w, s0, deep - .03, z + .92), wp(w, s1, deep - .03, z + .92))
  for _, x in ipairs({s0, s1}) do
    pictured(scene, home.louvre, wp(w, x, 0, z), wp(w, x, deep, z), wp(w, x, deep, z + .92), wp(w, x, 0, z + .92))
    pictured(scene, home.louvre, wp(w, x, deep, z), wp(w, x, 0, z), wp(w, x, 0, z + .92), wp(w, x, deep, z + .92))
  end
  note(c, 'balcony')
  return true
end

local function onRoof(c, w, s, o, radius)
  local p = wp(w, s, o)
  if not env.inside(c.rings, p[1], p[2]) or env.nearEdge(c.rings, p[1], p[2], radius) then return false end
  local tank = c.tankAt
  return not tank or (p[1] - tank[1]) ^ 2 + (p[2] - tank[2]) ^ 2 > (radius + .64) ^ 2
end

local function roofHeater(scene, w, s, o, z, rise)
  local a, b, front, back = s - .68, s + .68, o + .6, o - .57
  local hi = z + rise
  pictured(scene, M.CELL.solar, wp(w, a, front, z + .09), wp(w, b, front, z + .09),
    wp(w, b, back, hi), wp(w, a, back, hi), true)
  local radius = .16
  for k = 0, 7 do
    local t1, t2 = k * pi / 4, (k + 1) * pi / 4
    local o1, o2 = back + cos(t1) * radius, back + cos(t2) * radius
    local z1, z2 = hi + .12 + sin(t1) * radius, hi + .12 + sin(t2) * radius
    flat(scene, M.CELL.tank_steel, {wp(w, a, o1, z1), wp(w, b, o1, z1), wp(w, b, o2, z2), wp(w, a, o2, z2)})
    flat(scene, M.CELL.tank_steel, {wp(w, a, back, hi + .12), wp(w, a, o1, z1), wp(w, a, o2, z2)})
    flat(scene, M.CELL.tank_steel, {wp(w, b, back, hi + .12), wp(w, b, o2, z2), wp(w, b, o1, z1)})
  end
  box(scene, M.CELL.zinc, w, a, a + .08, back - .1, back + .1, hi - .33, hi + .18)
  box(scene, M.CELL.zinc, w, b - .08, b, back - .1, back + .1, hi - .33, hi + .18)
end

local function roofFlats(scene, c, w, z)
  local home, f = c.home, c.frame
  local width = f.v1 - f.v0
  if w.L < 4 or width < 3.5 then return end
  for k, part in ipairs({'head', 'shade', 'roofwash', 'heater', 'cooler', 'meshdish', 'aerial', 'vane'}) do
    if home[part] then
      local s = w.L * (k % 2 == 0 and .72 or .27)
      local o = -width * (.18 + floor((k - 1) / 2) * .218)
      local radius = part == 'head' and 1.33 or part == 'shade' and 1.45 or part == 'roofwash' and 1.25 or part == 'heater' and 1.04 or .59
      if onRoof(c, w, s, o, radius) then
        if part == 'head' then
          masonry(scene, c.kind, w, s - 1, s + 1, o - .68, o + .68, z, z + 2.27)
          box(scene, M.CELL.concrete, w, s - 1.07, s + 1.07, o - .75, o + .75, z + 2.27, z + 2.4)
          if c.dress.kitDoor then pane(scene, c.dress.kitDoor, w, s - .41, o + .71, s + .41, o + .71, z + .04, z + 2.05) end
        elseif part == 'shade' then
          for _, ds in ipairs({-1.08, 1.08}) do
            for _, doff in ipairs({-.72, .72}) do
              box(scene, home.trim, w, s + ds - .04, s + ds + .04, o + doff - .04, o + doff + .04, z, z + 2.02, false, true)
            end
          end
          sheet(scene, 'roof_sheet', w, {s - 1.19, o - .82, z + 2.08}, {s + 1.19, o - .82, z + 2.08},
            {s + 1.19, o + .82, z + 2.02}, {s - 1.19, o + .82, z + 2.02})
        elseif part == 'roofwash' then
          for _, x in ipairs({s - 1.2, s + 1.2}) do
            box(scene, M.CELL.zinc, w, x - .025, x + .025, o - .025, o + .025, z, z + 1.55, false, true)
          end
          cutoutRun(scene, home.roofwash, w, s - 1.2, o, s + 1.2, o, z + .94, z + 1.55)
        elseif part == 'heater' then
          roofHeater(scene, w, s, o, z, .57)
        elseif part == 'cooler' then
          box(scene, M.CELL.cream, w, s - .4, s + .4, o - .38, o + .38, z, z + .62)
          pictured(scene, M.CELL.vent, wp(w, s - .31, o + .382, z + .11), wp(w, s + .31, o + .382, z + .11),
            wp(w, s + .31, o + .382, z + .54), wp(w, s - .31, o + .382, z + .54))
        else
          cutout(scene, part == 'meshdish' and 'dish_mesh' or home[part], w, s, o, z, part == 'meshdish' and .72 or .88)
        end
        note(c, part)
      end
    end
  end
end

function M.roofThings(scene, c)
  local r, home, f = c.roof, c.home, c.frame
  if not r then
    if c.dress.shape == 'flat' then
      roofFlats(scene, c, roofWall(f, f.v0, -1), c.top - (c.dress.rim or 0))
    end
    return
  end
  if r.broken or r.length < 4 or r.width < 3.2 then return end
  f = r.frame
  local gap = r.length - 2 * r.inset
  local function clearStack(u)
    return abs(u - (c.stackU or math.huge)) > 1.05 and abs(u - (c.stackU2 or math.huge)) > 1.05
  end
  local u = f.u0 + r.inset + gap * .23
  if not clearStack(u) then u = f.u0 + r.inset + gap * .77 end
  if gap > 1.7 and clearStack(u) and (home.aerial or home.vane or home.meshdish) then
    local name = home.meshdish and 'dish_mesh' or home.aerial or home.vane
    local w = roofWall(f, r.mid, 1)
    local p = fp(f, u, r.mid)
    w.x, w.y = p[1], p[2]
    cutout(scene, name, w, 0, 0, roofZ(r, u, r.mid) - .015, home.meshdish and .76 or .85)
    note(c, home.meshdish and 'meshdish' or home.aerial and 'aerial' or 'vane')
  end
  if home.ladder and gap > 2.4 and not home.solar then
    local x = f.u0 + r.inset + gap * .48
    if clearStack(x) and not winged(r, -1, x - .4, x + .4) then
      local front, rear = f.v0 + .08, min(r.mid - .18, f.v0 + 2.6)
      local z0, z1 = roofZ(r, x, front) + .06, roofZ(r, x, rear) + .06
      cutoutOn(scene, 'ladder', fp(f, x - .32, front, z0), fp(f, x + .32, front, z0),
        fp(f, x + .32, rear, z1), fp(f, x - .32, rear, z1))
      note(c, 'ladder')
    end
  end
  if gap >= 2.9 and r.width > 4.5 and (home.cooler or (home.heater and not home.solar)) then
    local d = c.sunY * f.by > 0 and 1 or -1
    if winged(r, d, f.u0, f.u1) then return end
    local v = r.mid + d * 1.2
    local w = roofWall(f, v, d)
    local p = fp(f, f.u0 + r.inset + gap * .55, v)
    w.x, w.y = p[1], p[2]
    local zr = roofZ(r, f.u0 + r.inset + gap * .55, v)
    if home.cooler then
      box(scene, M.CELL.cream, w, -.36, .36, -.33, .33, zr - .22, zr + .59)
      pictured(scene, M.CELL.vent, wp(w, -.28, .332, zr + .08), wp(w, .28, .332, zr + .08),
        wp(w, .28, .332, zr + .51), wp(w, -.28, .332, zr + .51))
      note(c, 'cooler')
    else
      roofHeater(scene, w, 0, 0, zr - .55 * r.slope, .5 + r.slope)
      note(c, 'heater')
    end
  end
end

-- ---------------------------------------------------------------------------------------------
-- All of a house's parts. c: home (M.recipe), dress, style, h, kind (its wall), base, top,
-- height, ring (the outer ring, its outside on the right of each wall), hidden (the walls a
-- neighbour hides), door (dress.doorAt), roof (dress.roofInfo), frame (the ring's), roofKind,
-- ground(x, y), free(x, y, r), street {x, y} (the way to the nearest street, nil unknown),
-- claims, parking (lists the tile takes), ownArt, sunY. Returns the parts drawn by name.
function M.build(scene, c)
  local home = c.home
  fast = M.FAST and home.inside and true or false
  c.parts = {}
  c.floors = max(1, floor((c.height + .3) / env.floor))
  c.family = M.FAMILY[(c.style and c.style.name or ''):match('^[a-z]+') or ''] or 'central'
  if c.street then
    c.streetX, c.streetY = c.street[1], c.street[2]
    local f = c.roof and c.roof.frame
    if f then
      local across = c.streetX * f.bx + c.streetY * f.by
      if abs(across) > .6 then c.streetV = across > 0 and 1 or -1 end
    end
  end
  if home.deco then
    c.walls = wallsOf(c)
    c.slab = slabOf(c)
  end
  M.roofEdge(scene, c)
  M.entrance(scene, c)
  M.extension(scene, c)
  if not M.endStack(scene, c) then M.chimneys(scene, c) end
  M.roofLights(scene, c)
  M.balcony(scene, c)
  if home.dressy then
    M.solar(scene, c)
    M.flatTop(scene, c)
    M.corners(scene, c)
    M.fittings(scene, c)
    if home.deco then
      M.bay(scene, c)
      M.outstair(scene, c)
      M.roofThings(scene, c)
      M.rainTank(scene, c)
      M.living(scene, c)
    end
  end
  return c.parts
end

return M
