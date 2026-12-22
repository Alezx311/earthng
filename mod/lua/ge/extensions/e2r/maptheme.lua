-- The look of EarthNG's two maps (docs/MAP.md "Вигляд"): the atlas on M and the panel in the
-- corner while driving. One table of semantic colours and sizes per theme; the maps ask it for a
-- colour by meaning (land, water, a street, the route, the car) and never hold their own.
--
--   mapTheme      site (default, «EarthNG»: the colours of earthng.com), night («Нічне місто»),
--                 day («Денна карта»), contrast («Високий контраст»): the atlas, the landing
--                 chooser and, unless it has its own, the panel;
--   minimapTheme  inherit (default: as the atlas) or one of the four for the panel alone.
--
-- A change bumps M.revision: the maps keep their engine colours (U32) made once per revision and
-- remake them when it moves, so a frame makes no colour and no table. Geometry (sizes, places of
-- the buttons) is the same in every theme; only colours and the route's width differ.
--
-- Pure Lua: no engine call at load (lupa tests run it as is, earthng/tests/test_map_theme.py).
local M = {}

M.THEMES = {'site', 'night', 'day', 'contrast'}
M.NAMES = {
  site = {'EarthNG', 'EarthNG'},
  night = {'Нічне місто', 'Night city'},
  day = {'Денна карта', 'Day map'},
  contrast = {'Високий контраст', 'High contrast'},
  inherit = {'Як на великій карті', 'As the big map'},
}
M.DEFAULT, M.INHERIT = 'site', 'inherit'
-- a short name under a swatch where four stand in a row (the atlas's Layers tab)
M.SHORT = {site = {'EarthNG', 'EarthNG'}, night = {'Ніч', 'Night'}, day = {'День', 'Day'}, contrast = {'Контраст', 'Contrast'}}

local function hex(s)
  local r, g, b, a = s:match('^#(%x%x)(%x%x)(%x%x)(%x?%x?)$')
  return {tonumber(r, 16) / 255, tonumber(g, 16) / 255, tonumber(b, 16) / 255, a ~= '' and tonumber(a, 16) / 255 or 1}
end
M.hex = hex

-- The palettes of the approved mock-ups (Knowledge/docs/NIGHT_CITY_OPUS.md, refs 01, 02, 08, 09).
-- panel: the cards and bars; panel2: a second level (a row, a field); rule: a divider;
-- text, muted, accent; action (the one filled button) and actionText;
-- banner, bannerText, bannerMuted: the manoeuvre strip of the driving panel;
-- land, built, green, water, waterEdge: the ground of the chart; street, avenue, highway: roads
-- by class, rim: their soft dark edge; label, labelHalo: names on the chart;
-- route, routeRim, routeLater (legs after the active one), car, carRim; dest, destInk.
--
-- site: earthng.com's own (EarthNG-site src/site.css: background #11151a, panel #191f27, line
-- #333c46, text #f4f2eb, muted #aab4be, accent #ff8a43 with ink #171209; the coverage map's land
-- #304749 and the globe's sea #15232f). The route and the one filled button are the accent.
local P = {
  site = {
    panel = '#191F27', panel2 = '#232B35', rule = '#333C46', shadow = '#05080C70',
    text = '#F4F2EB', muted = '#AAB4BE', accent = '#FF8A43', warn = '#FFC857', good = '#8FD6A6',
    action = '#FF8A43', actionText = '#171209', button = '#262F3A', buttonHover = '#35404C',
    banner = '#191F27', bannerText = '#F4F2EB', bannerMuted = '#AAB4BE', bannerIcon = '#FF8A43',
    land = '#2A3D3F', built = '#35494B', green = '#2F5546', water = '#15232F', waterEdge = '#3B566B',
    street = '#566A6C', avenue = '#839594', highway = '#BAC4BC', rim = '#18252A',
    label = '#D6DCE0', labelHalo = '#11151AE6',
    route = '#FF8A43', routeRim = '#22130A', routeLater = '#C2764A', car = '#F4F2EB', carRim = '#171209',
    dest = '#FF8A43', destInk = '#171209', pinRim = '#11151A', tint = '#34494B', tintRoads = '#D5DBD6',
  },
  night = {
    panel = '#101A2A', panel2 = '#1C2A40', rule = '#30415B', shadow = '#03061260',
    text = '#F6F8FF', muted = '#A9B7CB', accent = '#BCABFF', warn = '#FFB27A', good = '#7DE5AC',
    action = '#BCABFF', actionText = '#141127', button = '#1B2640', buttonHover = '#26355A',
    banner = '#101A2A', bannerText = '#F6F8FF', bannerMuted = '#A9B7CB', bannerIcon = '#BCABFF',
    land = '#152334', built = '#213248', green = '#1F4241', water = '#103E60', waterEdge = '#315C77',
    street = '#425774', avenue = '#6C8397', highway = '#97A8B8', rim = '#0B1422',
    label = '#BED2DD', labelHalo = '#0D1626E6',
    route = '#B7A0FF', routeRim = '#1A1236', routeLater = '#8F7DD0', car = '#72F2FF', carRim = '#FFFFFF',
    dest = '#B7A0FF', destInk = '#141127', pinRim = '#0F1721', tint = '#26364F', tintRoads = '#C9D3E2',
  },
  day = {
    panel = '#FFFDF5', panel2 = '#F0EEE3', rule = '#DADBCF', shadow = '#253A3930',
    text = '#203338', muted = '#536663', accent = '#174E4B', warn = '#BD4820', good = '#1F7A4A',
    action = '#174E4B', actionText = '#FFFFFF', button = '#F0EEE3', buttonHover = '#E4E2D5',
    banner = '#075D51', bannerText = '#FFFFFF', bannerMuted = '#CDE6DF', bannerIcon = '#FFFFFF',
    land = '#ECE7D9', built = '#D7D1C4', green = '#B6CEA2', water = '#83C6CB', waterEdge = '#66B1B9',
    street = '#FFFDF4', avenue = '#FFFEF8', highway = '#FFF6D9', rim = '#B5AE9E',
    label = '#465F60', labelHalo = '#FFFDF5E6',
    route = '#125AFF', routeRim = '#FFFFFF', routeLater = '#6E93E8', car = '#2174FF', carRim = '#FFFFFF',
    dest = '#125AFF', destInk = '#FFFFFF', pinRim = '#FFFFFF', tint = '#FFFFFF', tintRoads = '#FFFFFF',
  },
  contrast = {
    panel = '#131819', panel2 = '#242B2C', rule = '#3A4647', shadow = '#00000070',
    text = '#FAFBF7', muted = '#A4AEAF', accent = '#D7FF47', warn = '#FFB347', good = '#D7FF47',
    action = '#D7FF47', actionText = '#101410', button = '#1E2526', buttonHover = '#2C3536',
    banner = '#D6FF38', bannerText = '#101410', bannerMuted = '#2A3411', bannerIcon = '#101410',
    land = '#1E2325', built = '#292E30', green = '#283C35', water = '#263B4A', waterEdge = '#374D5A',
    street = '#515958', avenue = '#78817E', highway = '#A9AEAA', rim = '#0D1214',
    label = '#B5C5C6', labelHalo = '#0D1214E6',
    route = '#D7FF47', routeRim = '#0D1214', routeLater = '#9DBA34', car = '#FCFFF3', carRim = '#101410',
    dest = '#D7FF47', destInk = '#101410', pinRim = '#0D1214', tint = '#2E3537', tintRoads = '#D0D5D2',
  },
}
M.PALETTES = P

-- Sizes in logical px (scaled by the UI's scale where the map draws them). The route is about
-- 5 px over a dark rim of 8-9; the contrast theme draws it thicker.
local SIZES = {
  site = {route = 5, routeRim = 8.5, street = 2, avenue = 3.2, highway = 4.6, roadRim = 1.6, radius = 8},
  night = {route = 5, routeRim = 8.5, street = 2, avenue = 3.2, highway = 4.6, roadRim = 1.6, radius = 12},
  day = {route = 5, routeRim = 8.5, street = 2, avenue = 3.2, highway = 4.6, roadRim = 1.6, radius = 14},
  contrast = {route = 6.5, routeRim = 10, street = 2.2, avenue = 3.4, highway = 5, roadRim = 1.8, radius = 3},
}
M.SIZES = SIZES

-- the colours as numbers once
local RGBA = {}
for name, palette in pairs(P) do
  local t = {}
  for key, value in pairs(palette) do t[key] = hex(value) end
  RGBA[name] = t
end
M.RGBA = RGBA

local function valid(name) return name ~= nil and P[name] ~= nil end

-- what the settings page draws as the theme's sample crossroads (Knob.vue): plain hex strings
function M.swatch(name)
  local p = P[name] or P[M.DEFAULT]
  return {land = p.land, built = p.built, green = p.green, water = p.water, street = p.street, avenue = p.avenue,
    route = p.route, routeRim = p.routeRim, car = p.car, panel = p.panel, text = p.text, accent = p.accent,
    banner = p.banner, bannerText = p.bannerText}
end
M.valid = valid

-- the state: what the atlas and the panel show now
local S = {map = M.DEFAULT, minimap = M.INHERIT}
M.revision = 1

-- an unknown value is the default (an old or hand-edited settings file)
function M.normalMap(value) return valid(value) and value or M.DEFAULT end
function M.normalMinimap(value)
  if value == M.INHERIT or valid(value) then return value end
  return M.INHERIT
end

function M.setMap(value)
  value = M.normalMap(value)
  if value ~= S.map then S.map, M.revision = value, M.revision + 1 end
  return value
end
function M.setMinimap(value)
  value = M.normalMinimap(value)
  if value ~= S.minimap then S.minimap, M.revision = value, M.revision + 1 end
  return value
end
function M.map() return S.map end
function M.minimapSetting() return S.minimap end
-- the theme the panel draws: its own, or the atlas's when it inherits
function M.minimap()
  local own = S.minimap
  if own == M.INHERIT then return S.map end
  return own
end
-- both back to the defaults (the action «Скинути оформлення»: only the look)
function M.reset()
  M.setMap(M.DEFAULT)
  M.setMinimap(M.INHERIT)
end

-- the colours {key = {r, g, b, a}} of a theme ('map', 'minimap' or a theme's name)
function M.rgba(which)
  local name = which == 'map' and S.map or which == 'minimap' and M.minimap() or which
  return RGBA[valid(name) and name or M.DEFAULT]
end
function M.sizes(which)
  local name = which == 'map' and S.map or which == 'minimap' and M.minimap() or which
  return SIZES[valid(name) and name or M.DEFAULT]
end

-- The engine's colours of a theme for ImGui draw lists: col(r, g, b, a) -> U32. Kept per theme
-- and made again only when the revision moves (or the maker changes: another frame's wrapper).
local made = {}
function M.colours(which, col)
  local name = which == 'map' and S.map or which == 'minimap' and M.minimap() or which
  if not valid(name) then name = M.DEFAULT end
  local m = made[name]
  if m and m.col == col then return m.u32 end
  local u32 = {}
  for key, c in pairs(RGBA[name]) do u32[key] = col(c[1], c[2], c[3], c[4]) end
  -- a few shades made from the palette
  local r = RGBA[name]
  u32.landSoft = col(r.land[1], r.land[2], r.land[3], .82)
  u32.panelSoft = col(r.panel[1], r.panel[2], r.panel[3], .94)
  u32.routeGlow = col(r.route[1], r.route[2], r.route[3], .22)
  u32.carGlow = col(r.car[1], r.car[2], r.car[3], .24)
  u32.textSoft = col(r.text[1], r.text[2], r.text[3], .72)
  -- where a landing works (the landing chooser, the atlas's coverage layer): the accent, faint
  u32.cover = col(r.accent[1], r.accent[2], r.accent[3], .13)
  u32.coverNear = col(r.accent[1], r.accent[2], r.accent[3], .035)
  u32.coverRim = col(r.accent[1], r.accent[2], r.accent[3], .55)
  -- the widths as numbers beside the colours (logical px)
  local z = SIZES[name]
  u32.routeW, u32.routeRimW, u32.rimW = z.route, z.routeRim, z.routeRim
  u32.streetW, u32.avenueW, u32.highwayW, u32.roadRimW, u32.radius = z.street, z.avenue, z.highway, z.roadRim, z.radius
  u32.name = name
  made[name] = {col = col, u32 = u32}
  return u32
end

-- ImGui style colours of the theme's panels (ImVec4), for the atlas window only: pushed round
-- its Begin/End by worldmap.lua, popped after (the game's own windows keep their style).
local styles = {}
function M.style(im, which)
  local name = which == 'map' and S.map or which == 'minimap' and M.minimap() or which
  if not valid(name) then name = M.DEFAULT end
  local s = styles[name]
  if s and s.im == im then return s end
  local c = RGBA[name]
  local function v(t, a) return im.ImVec4(t[1], t[2], t[3], a or t[4]) end
  s = {im = im, name = name,
    colors = {
      {im.Col_WindowBg, v(c.panel)}, {im.Col_ChildBg, v(c.panel, 0)}, {im.Col_PopupBg, v(c.panel)},
      {im.Col_Border, v(c.rule)}, {im.Col_FrameBg, v(c.panel2)}, {im.Col_FrameBgHovered, v(c.buttonHover)},
      {im.Col_FrameBgActive, v(c.buttonHover)}, {im.Col_Button, v(c.button)}, {im.Col_ButtonHovered, v(c.buttonHover)},
      {im.Col_ButtonActive, v(c.panel2)}, {im.Col_Header, v(c.panel2)}, {im.Col_HeaderHovered, v(c.buttonHover)},
      {im.Col_HeaderActive, v(c.buttonHover)}, {im.Col_Separator, v(c.rule)}, {im.Col_Text, v(c.text)},
      {im.Col_TextDisabled, v(c.muted)}, {im.Col_CheckMark, v(c.accent)}, {im.Col_SliderGrab, v(c.accent)},
      {im.Col_ScrollbarBg, v(c.panel, 0)}, {im.Col_ScrollbarGrab, v(c.rule)},
      {im.Col_TitleBg, v(c.panel)}, {im.Col_TitleBgActive, v(c.panel2)},
    },
    muted = v(c.muted), accent = v(c.accent), warn = v(c.warn), text = v(c.text), good = v(c.good),
    actionText = v(c.actionText), action = v(c.action), selected = v(c.panel2),
    green = v(c.good)}
  -- (an enum this build of the game does not export is left out, not pushed as nil)
  local kept = {}
  for _, p in ipairs(s.colors) do if p[1] ~= nil then kept[#kept + 1] = p end end
  s.colors = kept
  styles[name] = s
  return s
end

return M
