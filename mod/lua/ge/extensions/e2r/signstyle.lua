-- Road signs by country (docs/SIGNS.md, "Знаки за країною"). The game's sign set is Italian, and
-- most of Europe reads the same Vienna Convention faces; where a country's signs look otherwise
-- the generator draws them itself (generator.lua SIGNS.drawn*). Which country a tile is in comes
-- from the pack's id (Geofabrik's names: 'us-new-york', 'kyiv-oblast'), else from lat/lon boxes
-- (a spot pack, 'spot-london'; the live window), else from the pack's look. The boxes of the US and
-- Canada overlap from sea to sea: between the two the boundary itself decides (M.CANADA).
local M = {}
local okOrigin, ORIGIN = pcall(require, 'ge/extensions/e2r/origin')
if not okOrigin or type(ORIGIN) ~= 'table' then ORIGIN = nil end

-- ISO code by the words of a pack id: the whole id first, then its first word
M.IDS = {
  US = 'us united-states usa new-york california nevada kentucky indiana ohio us-midwest us-northeast us-pacific us-south us-west',
  CA = 'canada ontario quebec alberta british-columbia manitoba saskatchewan nova-scotia new-brunswick '
    .. 'newfoundland-and-labrador prince-edward-island yukon northwest-territories nunavut',
  GB = 'united-kingdom great-britain england scotland wales uk greater-london isle-of-man guernsey-jersey britain',
  IE = 'ireland ireland-and-northern-ireland',
  SE = 'sweden', FI = 'finland', IS = 'iceland', NO = 'norway', DK = 'denmark', PL = 'poland',
  DE = 'germany', FR = 'france', NL = 'netherlands', BE = 'belgium', AT = 'austria', CH = 'switzerland',
  IT = 'italy', ES = 'spain', PT = 'portugal', GR = 'greece', CZ = 'czech-republic', SK = 'slovakia',
  UA = 'ukraine kyiv kyiv-oblast crimea', RU = 'russia moscow moscow-oblast central-fed-district', BY = 'belarus',
  EE = 'estonia', LV = 'latvia', LT = 'lithuania', RO = 'romania', AL = 'albania',
  RS = 'serbia', ME = 'montenegro', BA = 'bosnia-herzegovina bosnia', MK = 'macedonia north-macedonia',
  BG = 'bulgaria', XK = 'kosovo', KZ = 'kazakhstan', KG = 'kyrgyzstan',
  AU = 'australia australia-oceania', NZ = 'new-zealand', JP = 'japan',
  BR = 'brazil sudeste sul nordeste norte centro-oeste', MX = 'mexico', AR = 'argentina', CL = 'chile',
  ZA = 'south-africa', TZ = 'tanzania zanzibar',
}
local byId
local function idTable()
  if byId then return byId end
  byId = {}
  for iso, words in pairs(M.IDS) do
    for id in words:gmatch('%S+') do byId[id] = iso end
  end
  return byId
end

-- {iso, west, south, east, north}: the smaller and the more particular first (Northern Ireland
-- before Ireland, both before Britain)
M.BOXES = {
  {'GB', -8.2, 54.0, -5.4, 55.35}, {'IE', -10.7, 51.3, -5.9, 55.5}, {'GB', -8.7, 49.8, 1.9, 60.9},
  {'IS', -24.6, 63.2, -13.4, 66.6}, {'NL', 3.3, 50.75, 7.25, 53.6}, {'BE', 2.5, 49.5, 6.4, 51.5},
  {'CH', 5.95, 45.8, 10.5, 47.8}, {'AT', 9.5, 46.4, 17.2, 49.0}, {'DK', 8.0, 54.5, 15.2, 57.8},
  {'CZ', 12.1, 48.55, 18.9, 51.06}, {'PL', 14.1, 49.0, 24.15, 54.9}, {'DE', 5.85, 47.27, 15.05, 55.1},
  {'PT', -9.6, 36.9, -6.2, 42.2}, {'ES', -9.4, 36.0, 3.4, 43.8}, {'FR', -5.2, 41.3, 9.6, 51.1},
  {'IT', 6.6, 36.6, 18.6, 47.1}, {'GR', 19.3, 34.8, 28.3, 41.8},
  -- the Balkans' Cyrillic countries (translit.lua takes their rule from here): Macedonia before
  -- Bulgaria, Bulgaria from 22.6 E before Serbia (Vidin and Kyustendil Bulgarian, Pirot Serbian)
  {'ME', 18.43, 41.85, 20.36, 43.56}, {'MK', 20.45, 40.85, 23.04, 42.37}, {'BG', 22.6, 41.23, 28.61, 44.22},
  {'RS', 18.8, 42.23, 23.0, 46.19}, {'BA', 15.72, 42.55, 19.62, 45.28},
  {'SE', 11.0, 55.3, 24.2, 69.1}, {'FI', 20.0, 59.7, 31.6, 70.1}, {'NO', 4.5, 57.9, 31.1, 71.2},
  {'EE', 21.7, 57.5, 28.2, 59.7}, {'UA', 22.1, 44.3, 40.3, 52.4}, {'RU', 27.0, 41.0, 180, 82},
  {'US', -125, 24.5, -66.9, 49.4}, {'US', -170, 51, -129, 71.5}, {'US', -161, 18.8, -154.7, 22.3},
  {'CA', -141, 41.6, -52.6, 83.1}, {'MX', -118.4, 14.5, -86.7, 32.7},
  {'AU', 112, -44, 154, -10}, {'NZ', 166, -47.5, 179, -34}, {'JP', 129, 30, 146, 46},
  {'BR', -74, -34, -34.8, 5.3}, {'AR', -73.6, -55.1, -53.6, -21.8}, {'CL', -75.7, -56, -66.4, -17.5},
  {'ZA', 16.4, -34.9, 32.9, -22.1},
}

-- Canada's land boundary with the US, for the points the boxes above cannot tell apart: Toronto,
-- Montreal, Vancouver and Whitehorse lie in the US boxes too. The surveyed line (U.S. Department of
-- State LSIB, "Line from IBC"; public domain) kept to 300 m, less than a tile: 'lon lat' of the
-- first point, then steps, in thousandths of a degree. Made by earthng/tools/border_line.py.
--   main: Bay of Fundy to the Strait of Juan de Fuca; alaska: Dixon Entrance to the Arctic.
-- Within some 300 m of the line, and in the one tile the line crosses, either answer may come.
M.CANADA = {
  main = [[
    -66903 44777 18 17 -48 32 -32 3 -10 13 -7 25 13 43 -28 18 -25 26 -91 159 -46 49 -32 4 -14 5 -22 -8 -16 9 -4 9
    -22 10 -14 1 -8 -4 0 -17 -8 -2 -4 -8 9 -7 -2 -6 -24 -6 -1 -11 -25 -5 -35 26 -24 8 4 18 -28 15 -10 33 -30 25
    -7 24 -13 6 4 10 9 -2 10 5 -2 5 8 1 8 18 -5 7 28 19 -2 6 6 7 -10 8 16 12 -42 45 -13 3 -6 16 4 2 -9 10 3 6 -19 20
    -2 11 13 -1 5 7 7 1 10 -2 4 2 -7 7 7 4 14 -9 0 11 20 -9 7 5 7 -5 -19 27 3 12 7 0 4 10 -8 18 6 4 -8 12 -26 20
    -36 -3 5 -5 -11 -9 -20 1 -29 10 -14 -3 -28 12 -18 -1 -31 19 -5 -2 4 -7 -6 -3 -29 18 -35 50 -8 -2 -10 10 -7 0
    5 -12 12 -9 -2 -6 -7 1 -17 10 -10 -5 -15 9 -35 1 -14 16 15 2 -7 33 28 2 -11 20 -13 4 0 39 4 9 21 15 26 5 -42 37
    1 5 -9 4 1 14 16 12 20 3 3 12 10 2 4 6 -8 8 -19 8 -3 9 -9 1124 -31 16 -62 21 -8 22 -19 21 -19 9 -22 27 -6 17
    -33 10 -30 29 -54 20 -8 12 -54 25 -16 14 -3 15 -60 15 -19 15 -31 -3 -20 8 -18 -5 -25 5 -35 -5 -15 -11 -7 -20
    7 -37 -32 1 -20 -7 -19 1 -26 15 -15 -3 -27 2 -33 -14 -30 5 -18 -17 4 -11 -24 -16 -42 -7 -27 8 -19 -6 -11 3
    -47 -19 -47 -7 -46 -25 -39 -8 -4 -4 -24 19 -17 9 -10 -4 -2 5 -8 -1 -19 14 -54 20 -17 16 4 16 -8 43 0 63 15 6
    -5 9 1 4 6 0 -5 5 8 0 -7 3 10 -3 1 5 -6 1 2 7 -7 1 -1 11 -9 -5 0 8 -12 4 -4 -7 -22 -3 -9 7 -9 -3 0 7 -14 8 -17 4
    -2 -3 -15 8 -6 -5 -17 10 -26 -5 -19 8 -773 -764 -60 -280 -19 -6 -21 -1 -11 -21 -6 -3 -3 3 -10 -8 0 -9 -9 -1
    -12 -11 -25 0 -18 -9 -18 -20 6 -16 -3 -14 -26 -9 -21 -32 2 -10 -16 -30 -7 -2 3 -6 -22 -20 2 -6 55 -40 -19 -31
    2 -14 -33 0 -6 -13 -10 -5 -1 -12 -8 -6 11 -3 16 2 6 -7 -19 -15 -4 -13 -17 -9 12 -9 4 -11 18 -4 -23 -12 -9 -20
    33 1 6 3 3 -6 8 3 8 -5 -3 -7 8 3 14 -11 -24 -20 6 -6 -3 -8 7 -3 -13 -13 7 -3 -49 -32 -34 -7 -17 -17 -12 0 -1 -7
    -25 -20 1 -9 -21 -3 1 -11 10 -8 -1 -14 19 -13 -6 -10 10 -5 -6 -6 -7 0 -3 -9 -39 -16 -26 3 -61 -41 -8 5 -8 -5
    -17 0 -32 -36 -16 -4 -12 -14 -26 -5 -33 -36 -10 -2 -1 -7 12 -10 -10 -3 -12 -19 -24 -16 0 -7 11 -5 -4 -16 24 -12
    -1 -8 11 -4 1 -10 30 -7 23 -22 -7 -12 14 -8 -15 -8 1 -12 -24 -5 -3 8 -16 8 -34 -4 -12 6 -31 32 -9 -2 -17 5 -7 -5
    -10 1 -28 -27 2 -9 10 -3 11 -22 -11 -9 4 -8 -10 -9 14 -18 -9 -14 3 -4 -4 -6 -19 -4 5 -4 -2 -11 -17 -16 0 -18
    11 -10 -20 -6 -37 11 -4 18 -22 21 9 17 -8 9 2 7 -21 8 -13 19 -15 -7 -18 0 -25 16 -2 -14 10 -6 -7 -9 -25 -9 -25 4
    -39 -12 -26 -47 -9 -10 -15 -6 -14 11 -18 -10 -16 14 -17 -4 -9 3 -9 -4 -15 20 -13 3 -6 22 -16 1 -3 7 -12 -3
    -12 -12 -23 -7 -5 -7 -24 -3 3 -16 -21 -10 -6 -10 -18 9 -19 -11 -22 6 -1 -3 28 -17 13 -3 6 -11 -17 -19 -12 -32
    -12 -11 12 -13 -2 -5 -12 -10 -9 -1 0 -9 -15 -11 -4 -9 -10 0 -9 -5 -1 -8 -10 -1 2 -5 -5 -6 4 -3 -10 -8 16 -5
    -10 -30 -811 -9 -243 4 -80 7 -430 1 -776 -14 -309 -11 -513 8 -8 7 -2 -5 -29 2 -20 -5 -9 -8 -29 5 -3 11 -30 -2
    -8 11 -16 -3 -10 4 -39 -16 -22 0 -20 -16 -65 -1 -20 -5 -12 -20 -22 -11 -38 -17 -31 -3 -9 -7 -13 1 -17 -6 -5 -18
    -25 -3 -38 -16 -15 0 -10 -10 -13 -1 -15 -10 -29 -9 -22 -11 5 -11 -32 -20 -10 3 -26 -26 -27 -9 -17 -2 -10 -16
    -81 -51 -262 -190 -41 -43 -13 -40 -92 -64 -9 1 -8 -10 -40 -16 -12 4 -19 1 -45 -16 -51 -32 -34 -4 -31 -15 -2 -41
    -43 -25 -38 -11 -42 0 -26 -5 -40 -65 -86 -40 -358 -463 -1893 0 -511 -181 131 -188 14 -7 -1 -45 8 -10 -4 -26
    11 -30 -12 -15 -16 -9 12 -13 -16 -29 67 -12 7 -10 -23 -40 3 -21 8 -10 37 -16 13 -11 29 -2 24 -22 3 -34 -29 -72
    -1145 -434 -1166 -186 -1151 -531 -283 0 -389 187 -81 177 28 84 -12 50 6 64 31 51 18 19 16 9 44 11 30 3 44 15
    117 26 166 168 29 16 27 -8 15 1 11 14 61 50 9 24 -1 27 44 97 -15 46 14 48 -2 31 15 40 38 40 4 10 -11 21 301 593
    -396 1748 -1078 482 163 177 -138 108 -83 16 -105 -19 -66 16 -78 -59 -52 -3 -20 45 -30 16 0 31 -71 38 -9 23
    -22 31 10 15 -17 12 -5 47 14 7 -33 50 -7 47 35 85 -18 26 -49 -3 -16 13 -32 -6 -29 -33 -21 -8 -49 7 -17 8 -32 1
    -22 -10 -25 2 -24 -12 -31 -36 -81 8 -206 173 -97 255 -871 369 -871 357 -883 351 -884 340 -310 -62 -658 -270
    -152 40 -76 -11 -16 -7 -5 6 -22 5 -3 11 -7 -7 -20 -2 1 -5 -14 0 -7 6 -9 -3 -6 5 -29 -6 -15 4 0 7 -7 -3 3 6 -28 4
    -26 -1 -4 -4 -23 -5 -5 4 -13 -2 -11 -16 -14 3 -2 -10 -21 -3 -4 -4 -25 2 -25 9 -13 19 -16 0 -2 -5 -41 17 -4 30
    -11 11 -6 -2 -8 18 -51 16 -42 3 -20 8 -40 0 -13 -4 -36 0 -64 -9 -21 7 -20 -4 -14 -8 -23 1 -7 -4 -29 14 -35 -6
    -29 10 -20 -10 -70 -3 -13 11 14 10 -3 5 -17 -1 -4 3 -11 -7 -36 -5 -15 -8 -110 -13 -9 7 -8 19 -21 13 8 6 -16 1
    20 11 0 16 -18 -5 -8 19 -14 1 -3 6 -4 -8 -8 -3 -3 3 -3 63 -9 5 -27 -7 -11 8 -29 -15 -62 -11 -47 -30 -31 -2
    -10 -7 -17 0 -38 -20 -23 -6 6 -6 -46 -27 -7 3 -25 -22 -52 -24 -64 -9 -9 4 -25 -7 -6 3 -20 -13 -39 -8 -9 1 -11 19
    -38 -1 -80 -24 -7 5 0 18 6 27 16 9 -6 6 -81 -12 -12 17 -13 -7 -23 5 6 11 -21 -9 -9 1 14 27 -10 11 3 18 -19 0
    14 22 -5 7 -27 5 0 -6 -6 0 -8 7 -33 -10 -2 7 -18 3 -6 6 -49 -5 -4 12 -16 8 -9 11 -22 1 -27 -9 -16 3 0 11 10 2
    -6 6 -16 2 -6 -10 -13 16 -18 5 -6 32 13 24 -31 5 -16 9 2 11 -10 13 -23 -1 -6 -4 -60 2 -1 10 -32 -9 -2 -5 -14 -3
    -11 3 -3 -6 -10 -1 -5 4 -41 6 -26 -12 -6 -19 -9 -1 -2 -7 11 -10 -6 -18 6 -17 25 -23 -67 -12 -33 -16 -46 75
    -21 14 -33 43 -7 20 21 29 0 13 -19 5 -32 29 -149 -12 -32 8 -25 19 14 32 38 1 7 6 17 -3 10 4 -5 4 6 11 -9 25
    -23 3 -70 -7 -167 56 -15 1 -20 11 -20 1 0 22 -5 2 -30 -8 -105 4 -88 -5 -30 20 -47 0 -94 -17 -4 -13 -9 1 -9 -8
    -24 -2 -11 6 -34 -16 -25 -2 7 -32 -9 -14 -76 -16 -33 -3 -14 3 -22 -8 -16 10 -15 -13 -16 -3 -129 0 -30 15 7 10
    5 39 -27 46 -11 4 -109 4 -54 9 -29 -2 -30 5 -60 -2 -63 6 -35 -1 -23 5 -8 7 4 23 -10 13 -48 13 -34 -7 -41 9
    -32 -1 -23 -16 -13 -3 -81 9 -16 14 -39 3 -31 19 -22 4 -11 15 -39 22 -4 31 -9 15 2 8 16 8 -7 13 1 16 8 3 1 12
    -67 215 -23 22 -25 77 1 16 -29 80 10 27 -38 3 -103 46 -32 -1 -25 -13 -44 -3 -71 17 -24 14 0 -385 -14268 1
    -2155 -3 -2786 4 -6973 0 -416 -4 -347 5 -1224 0 313 -171 0 -64 -259 -73 49 -145 59 -95 45 -31 -133 -139 -293 -59
    -138 15 -333 57 -715 196
  ]],
  alaska = [[
    -130616 54707 -13 18 3 13 -33 25 30 20 61 9 88 45 134 81 73 56 85 89 7 28 78 102 129 89 -3 18 -44 38 -20 114
    -49 46 -38 83 16 102 -36 32 -4 51 27 40 41 16 80 85 0 5 -14 0 14 96 -100 115 -142 -27 -104 33 -76 13 -42 101
    -73 4 -82 20 -159 100 -305 39 -86 44 -299 103 -109 59 -254 -13 -26 104 -40 51 28 52 -251 68 79 171 -324 47
    121 119 -122 139 -184 147 -107 120 -90 79 -118 144 -201 160 -102 154 -173 122 -117 112 85 43 -181 92 -149 89
    -134 117 -131 38 -286 94 -78 62 22 39 -93 17 25 60 -65 50 -36 43 -83 -1 -113 61 -22 57 -259 32 -71 65 41 41
    -111 41 24 24 49 23 -1 89 -89 59 -40 3 -62 37 -14 33 -19 2 -107 40 -119 60 -474 -136 -240 -22 -161 -40 114 -41
    1 -35 -66 -59 -63 -16 -109 17 8 -182 -27 -9 6 -15 -94 -94 -245 -6 -48 -24 -93 -35 -313 -101 -169 -92 -74 -2
    26 79 -42 121 -65 138 -1019 525 -43 41 -38 96 -92 19 -255 70 -145 93 127 231 -3 34 -618 -18 -288 -153 -477 126
    -62 -88 -249 40 -233 46 1 9341
  ]],
  -- the rest of the ring runs through open sea, round everything of Canada: from Juan de Fuca out
  -- to the Pacific and in at Dixon Entrance (Haida Gwaii in, Prince of Wales Island out), then
  -- from the Arctic round Newfoundland and back to the Bay of Fundy
  pacific = {-125.5, 48.5, -138, 48.5, -138, 54.6, -132.68, 54.663},
  atlantic = {-141, 83.1, -52.6, 83.1, -52.6, 41.6, -66.9, 41.6},
}
local ring
local function canadaRing()
  if ring then return ring end
  local out = {}
  local function line(steps)
    local x, y = 0, 0
    for dx, dy in steps:gmatch('(%-?%d+) (%-?%d+)') do
      x, y = x + tonumber(dx), y + tonumber(dy)
      out[#out + 1], out[#out + 2] = x / 1000, y / 1000
    end
  end
  local function sea(points) for _, v in ipairs(points) do out[#out + 1] = v end end
  line(M.CANADA.main)
  sea(M.CANADA.pacific)
  line(M.CANADA.alaska)
  sea(M.CANADA.atlantic)
  ring = out
  return ring
end
-- is the point on Canada's side of the boundary? (even-odd: edges crossed going east)
function M.inCanada(lat, lon)
  local r = canadaRing()
  local n, inside = #r, false
  local x0, y0 = r[n - 1], r[n]
  for k = 1, n, 2 do
    local x1, y1 = r[k], r[k + 1]
    if (y0 > lat) ~= (y1 > lat) and lon < x0 + (lat - y0) / (y1 - y0) * (x1 - x0) then inside = not inside end
    x0, y0 = x1, y1
  end
  return inside
end

-- The faces, by country:
--   warn: 'triangle' (the game's), 'yellow' (a yellow triangle, drawn), 'diamond' (a yellow
--     diamond, drawn); limit: 'disc' (the game's 30-100, the rest drawn), 'yellow' (a yellow disc),
--     'uk' (a roundel without units, miles), 'us' (SPEED LIMIT board), 'ca' (MAXIMUM board);
--   us: the MUTCD regulatory set (YIELD, DO NOT ENTER, ONE WAY, DO NOT PASS, no priority road);
--   giveWay: 'yellow' (the give-way triangle's field yellow, drawn: Poland, Sweden, Finland);
--   town and blade: board and letter colours (materials); exitBlue: a motorway's exits on blue
--   boards (else green); allGreen: every road's guide signs green;
--   leftYellow: the road's lines by side, in the real style only: yellow to a driver's left (between the two directions,
--     the left edge of a one-way carriageway), white between lanes of one direction, on the right
--     edge, at a stop and in the lane arrows. A crossing keeps the look's paint: Quebec's are
--     yellow where nothing stops the traffic, other provinces' white.
local DEFAULT = {warn = 'triangle', limit = 'disc', town = {'sign_white', 'glyphs_dark'}, blade = {'plate', 'glyphs'},
  exitBlue = true}
M.DEFAULT = DEFAULT
local function family(base)
  local out = {}
  for k, v in pairs(DEFAULT) do out[k] = v end
  for k, v in pairs(base) do out[k] = v end
  return out
end
local GREEN_BOARD, BLUE_BOARD = {'sign_green', 'glyphs', 'glyphs'}, {'sign_blue', 'glyphs'}
local WHITE_BLADE = {'sign_white', 'glyphs_dark'}
M.FAMILIES = {
  US = family({warn = 'diamond', limit = 'us', us = true, cross = 'white', town = GREEN_BOARD, blade = GREEN_BOARD, exitBlue = false, allGreen = true}),
  -- symbols: the faces Canada has without words (generator.lua SIGNS.canadian)
  CA = family({warn = 'diamond', limit = 'ca', us = true, symbols = true, cross = 'red_edge', town = GREEN_BOARD, blade = GREEN_BOARD, exitBlue = false, allGreen = true,
    leftYellow = true}),
  MX = family({warn = 'diamond', exitBlue = false}),
  GB = family({limit = 'uk', blade = WHITE_BLADE}),
  IE = family({warn = 'diamond', blade = WHITE_BLADE}),
  SE = family({warn = 'yellow', limit = 'yellow', giveWay = 'yellow', blade = WHITE_BLADE}),
  FI = family({warn = 'yellow', limit = 'yellow', giveWay = 'yellow', blade = WHITE_BLADE, exitBlue = false}),
  IS = family({warn = 'yellow'}),
  PL = family({warn = 'yellow', giveWay = 'yellow'}),
  DE = family({town = {'sign_yellow', 'glyphs_dark'}, blade = WHITE_BLADE}),
  AT = family({blade = WHITE_BLADE, exitBlue = false}),
  CH = family({blade = WHITE_BLADE, exitBlue = false}),
  FR = family({town = {'sign_white', 'glyphs_dark', 'paint_red'}, blade = BLUE_BOARD}),
  NL = family({town = BLUE_BOARD, blade = WHITE_BLADE}),
  IT = family({town = {'sign_white', 'glyphs_dark', 'glyphs_dark'}, exitBlue = false}),
  AU = family({warn = 'diamond', exitBlue = false, allGreen = true}),
  NZ = family({warn = 'diamond', exitBlue = false, allGreen = true}),
  JP = family({warn = 'diamond', exitBlue = false, allGreen = true}),
  BR = family({warn = 'diamond', exitBlue = false, allGreen = true}),
  AR = family({warn = 'diamond'}),
  CL = family({warn = 'diamond'}),
}
-- countries whose signs are a neighbour's
for like, isos in pairs({FR = 'MC', ES = 'AD', CH = 'LI', ZA = 'LS SZ BW NA', MX = 'GT BZ HN SV NI CR PA CO VE EC PE BO PY UY GY SR'}) do
  for iso in isos:gmatch('%S+') do M.FAMILIES[iso] = M.FAMILIES[like] end
end

-- the ISO code of a pack id, or of a point when the id says nothing
function M.country(id, lat, lon)
  local ids = idTable()
  id = tostring(id or ''):lower()
  local iso = ids[id] or ids[id:match('^[^-]+') or '']
  if iso then return iso end
  -- a part of a country, or a country with no signs of its own here (origin.lua): never a box's guess,
  -- which gave Lorraine Germany's boards and Xinjiang Russia's
  iso = ORIGIN and ORIGIN.iso(id)
  if iso then return iso end
  -- a spot or a section: 'spot-london', 'uk-wales' (its first word above), 'europe-italy'
  for word in id:gmatch('[^-]+') do
    if ids[word] then return ids[word] end
  end
  if type(lat) == 'number' and type(lon) == 'number' then
    for _, b in ipairs(M.BOXES) do
      if lon >= b[2] and lon <= b[4] and lat >= b[3] and lat <= b[5] then
        if b[1] == 'US' and M.inCanada(lat, lon) then return 'CA' end
        return b[1]
      end
    end
  end
  return nil
end

-- The family of the signs: by country, a North American look without one
function M.family(id, look, lat, lon)
  local iso = M.country(id, lat, lon)
  local f = iso and M.FAMILIES[iso]
  if not f and type(look) == 'table' then
    if look.block == 'north-america' then f = M.FAMILIES.US
    elseif look.block == 'british' then f = M.FAMILIES.GB end
  end
  return f or DEFAULT, iso
end

return M
