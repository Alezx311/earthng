-- Which textures of the picture library a landing loads ahead (world.lua, the packs' warm-up): those
-- of its own region. The library has walls, roofs, windows, shop fronts, plants and pavings for
-- every region of the world, over a gigabyte of them, and a landing loaded all.
--
-- A map is regional when the libraries' tables name it for a block of countries, a country or a
-- style of house; a landing passes over a regional map that its own block and country do not name.
-- What no table names (roads, the generator's own walls, signs) is loaded everywhere. A map
-- passed over is no loss: its material loads it when it is first drawn, as any material does.
local M = {}

local function data(name)
  local ok, value = pcall(require, 'ge/extensions/e2r/' .. name)
  return ok and type(value) == 'table' and value or {}
end

-- The kinds of a table of 'word weight' lists, a list of words or a word: 'l_x' of the walls is
-- hw_l_x, of the roofs roof_l_x; a name that is no kind finds no map.
local function names(out, value)
  if type(value) == 'table' then
    for _, v in pairs(value) do names(out, v) end
  elseif type(value) == 'string' then
    for word in value:gmatch('[%w_]+') do
      if not tonumber(word) then out[word], out['hw_' .. word], out['roof_' .. word] = true, true, true end
    end
  end
end

-- The kit's styles a block's flats and offices take (kit.lua M.styleOf).
local STYLES = {'low', 'mid', 'high', 'tall'}
local function styles(K, block)
  local out = {modern = true}
  local function add(region)
    for _, key in ipairs(STYLES) do
      for _, name in ipairs(region and region[key] or {}) do out[name] = true end
    end
  end
  add(K.regions and (K.regions[block or ''] or K.regions.general))
  if block == 'postsoviet' or block == 'central' then add(K.oldcity) end
  if block == 'postsoviet' then out.panel, out.brick, out.stalin, out.oldtown = true, true, true, true end
  return out
end

-- The library's kinds a place of a block and a country (a pack's id) may draw.
function M.kinds(block, country)
  local out = {}
  country = tostring(country or '')
  local F, S, P, V, W = data('facade_lib'), data('shop_lib'), data('plant_lib'), data('paving_lib'), data('wall_lib')
  local K = data('kit')
  local taken = styles(K, block)
  -- the windows of the block's own look, and of a style that keeps its home's wherever it stands
  local looks = {}
  if F.looks then
    looks[F.blocks[block or ''] or F.other] = true
    for style in pairs(taken) do
      local home = K.HOME and K.HOME[style]
      if home then looks[home] = true end
    end
  end
  for look in pairs(looks) do
    for _, v in ipairs(F.volumes and F.volumes[F.looks[look]] or {}) do
      local A = F.atlases[v]
      if A then names(out, {A.kind, A.lit}) end
    end
  end
  local front = S.blocks and (S.blocks[block or ''] or S.other)
  for _, v in ipairs(S.volumes and S.volumes[front] or {front}) do names(out, 'shop_front_' .. v) end
  local family = P.blocks and (P.blocks[block or ''] or P.other)
  for _, name in ipairs({family, P.byClimate and P.byClimate[block or ''] and 'south' or nil}) do
    for _, v in ipairs(P.volumes and P.volumes[name] or {name}) do names(out, 'plant_lib_' .. v) end
  end
  for _, key in ipairs({'any', block or '', country}) do
    for _, part in ipairs({'blocks', 'countries', 'more', 'ground'}) do names(out, V[part] and V[part][key]) end
  end
  local rows = {'*', block or '', country}
  for _, belt in ipairs(W.belts and W.belts[block or ''] or {}) do rows[#rows + 1] = belt.row end
  for name, style in pairs(W.kit or {}) do
    for _, row in ipairs(taken[name] and rows or {}) do names(out, style[row]) end
  end
  names(out, {W.small or {}, W.industrial or ''})
  names(out, W.blocks and (W.blocks[block or ''] or W.blocks.general))
  local H = data('houses')
  local region = H.region and H.region(block, country)
  for zone, spec in pairs(region or {}) do
    if type(spec) == 'string' then
      for name in spec:gmatch('[%w_]+') do
        local style = H.styles[name]
        if style then names(out, {style.walls or '', style.roofs or '', style.flat or '', W.houses and W.houses[name] or ''}) end
      end
    end
  end
  return out
end

-- Every block and every country the tables know.
local function places()
  local blocks, countries = {}, {}
  for _, t in ipairs({data('facade_lib').blocks or {}, data('paving_lib').blocks or {}, data('houses').regions or {}}) do
    for block in pairs(t) do blocks[block] = true end
  end
  for _, t in ipairs({data('paving_lib').countries or {}, data('houses').countries or {}}) do
    for country in pairs(t) do countries[country] = true end
  end
  return blocks, countries
end

-- fields: the real pack's {e2rf_kind = {baseColorMap = ...}} (packs.json). A function of a material's
-- name: is it left for later? Nothing is where the place's block is not known (the proving ground
-- and the world tour draw every region).
function M.foreign(fields, block, country)
  if not block or type(fields) ~= 'table' then return function() return false end end
  local function maps(kinds, out)
    for kind in pairs(kinds) do
      for n = 1, 5 do
        local f = fields['e2rf_' .. kind .. (n > 1 and '_' .. n or '')]
        if f and f.baseColorMap then out[f.baseColorMap] = true elseif n > 1 then break end
      end
    end
    return out
  end
  local own, all = maps(M.kinds(block, country), {}), {}
  local blocks, countries = places()
  for b in pairs(blocks) do maps(M.kinds(b), all) end
  for c in pairs(countries) do maps(M.kinds(nil, c), all) end
  return function(name)
    local f = fields[name]
    local map = f and f.baseColorMap
    return map and all[map] and not own[map] or false
  end
end

return M
