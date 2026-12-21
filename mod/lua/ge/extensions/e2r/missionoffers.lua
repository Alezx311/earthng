-- The jobs a driver can take (missions.lua): each a few real points of the packs in hand, picked
-- by kind round the car. Plain Lua: the points come in as a list, the offers go out as tables.
--
-- A point (candidate): {key, cat, parent, lat, lon, x, y, name, nameEn}: cat is poiindex.lua's
-- category ('hotel', 'leisure_map/cinema'), parent its broad one, x/y the world's metres.
-- An offer: {id, role, stops = {point, ...}, straight = metres car -> stops, limit = s or nil}.
-- The words of an offer (title, text, hint) are made in the player's language when shown.
--
-- Roles (docs/MISSIONS.md): taxi, courier (two drops), excursion (two sights and back to the
-- hotel), food (in a time), ambulance (in a time), patrol (three points). Every role is data:
-- the kinds it starts and ends at and how far apart they may stand.
local M = {}

local floor, sqrt, min, max = math.floor, math.sqrt, math.min, math.max

-- the kinds by name: {genitive uk, en} ('near the cinema «...»'), used in the offers' words
local KIND = {
  ['leisure_map/cinema'] = {'кінотеатру', 'the cinema'}, ['leisure_map/theatre'] = {'театру', 'the theatre'},
  ['leisure_map/stadium'] = {'стадіону', 'the stadium'}, ['leisure_map/park'] = {'парку', 'the park'},
  ['leisure_map/arts_centre'] = {'центру мистецтв', 'the arts centre'},
  station = {'станції', 'the station'}, metro = {'метро', 'the metro'}, hotel = {'готелю', 'the hotel'},
  motel = {'мотелю', 'the motel'}, mall = {'торгового центру', 'the mall'}, culture = {'закладу культури', 'the venue'},
  ['sight/museum'] = {'музею', 'the museum'}, ['sight/gallery'] = {'галереї', 'the gallery'},
  ['sight/attraction'] = {'атракції', 'the attraction'}, sight = {'пам’ятки', 'the sight'},
  monument = {'пам’ятника', 'the monument'}, viewpoint = {'оглядового майданчика', 'the viewpoint'},
  castle = {'замку', 'the castle'}, ['food/restaurant'] = {'ресторану', 'the restaurant'},
  ['food/cafe'] = {'кафе', 'the cafe'}, ['food/fast_food'] = {'закладу', 'the diner'}, food = {'закладу', 'the place'},
  hospital = {'лікарні', 'the hospital'}, clinic = {'клініки', 'the clinic'}, school = {'школи', 'the school'},
  parcel_locker = {'поштомату', 'the parcel locker'}, ['service_map/post_office'] = {'пошти', 'the post office'},
  shop_map = {'магазину', 'the shop'}, diy = {'будівельного магазину', 'the DIY store'}, library = {'бібліотеки', 'the library'},
}
M.KIND = KIND

-- who waits at a kind of place (taxi): {uk accusative, en}
local WHO = {
  ['leisure_map/cinema'] = {'глядача', 'a moviegoer'}, ['leisure_map/theatre'] = {'глядача', 'a theatregoer'},
  ['leisure_map/stadium'] = {'вболівальника', 'a fan'}, station = {'пасажира', 'a passenger'},
  metro = {'пасажира', 'a passenger'}, hotel = {'гостя', 'a guest'}, mall = {'покупця', 'a shopper'},
  ['food/restaurant'] = {'відвідувача', 'a diner'}, hospital = {'пацієнта', 'a patient'}, clinic = {'пацієнта', 'a patient'},
  ['sight/museum'] = {'відвідувача', 'a visitor'}, culture = {'відвідувача', 'a visitor'},
}

-- the taxi's title by the kind it starts at
local TAXI_TITLE = {
  ['leisure_map/cinema'] = {'Після сеансу', 'After the show'}, ['leisure_map/theatre'] = {'Після вистави', 'After the play'},
  ['leisure_map/stadium'] = {'Після матчу', 'After the match'}, station = {'Зі станції', 'From the station'},
  metro = {'Від метро', 'From the metro'}, hotel = {'Гість готелю', 'A hotel guest'}, mall = {'З покупками', 'With the shopping'},
  ['food/restaurant'] = {'Після вечері', 'After dinner'}, hospital = {'Після прийому', 'After the appointment'},
  clinic = {'Після прийому', 'After the appointment'}, ['sight/museum'] = {'Після виставки', 'After the exhibition'},
}

-- reach: m in a straight line from the car to the first point; leg: between two points; zone: m
-- round a point's road end where the car stops (missions.lua); limit: s per km of the plan
M.ROLES = {
  taxi = {
    name = {'Таксі', 'Taxi'},
    pick = {'leisure_map/cinema', 'leisure_map/theatre', 'leisure_map/stadium', 'station', 'metro', 'hotel', 'mall',
      'food/restaurant', 'hospital', 'sight/museum', 'culture'},
    drop = {'hotel', 'station', 'mall', 'culture', 'leisure_map/cinema', 'leisure_map/theatre', 'food/restaurant',
      'hospital', 'sight/museum', 'motel'},
    drops = 1, reach = {150, 1500}, leg = {600, 4000}, zone = 25,
    points = {base = 30, km = 16}, tip = .25,
  },
  courier = {
    name = {'Кур’єр', 'Courier'},
    pick = {'service_map/post_office', 'parcel_locker', 'mall', 'diy', 'shop_map'},
    drop = {'parcel_locker', 'service_map/post_office', 'school', 'clinic', 'hotel', 'library', 'shop_map', 'food/cafe'},
    drops = 2, reach = {150, 1800}, leg = {400, 2500}, zone = 25, anyOrder = true,
    points = {base = 25, km = 14, stop = 10}, tip = .15,
  },
  excursion = {
    name = {'Екскурсія', 'Sightseeing'},
    pick = {'hotel', 'motel'},
    drop = {'sight/museum', 'monument', 'sight', 'sight/attraction', 'sight/gallery', 'viewpoint', 'castle', 'culture',
      'leisure_map/park'},
    drops = 2, back = true, reach = {150, 2000}, leg = {400, 2500}, zone = 30,
    points = {base = 35, km = 15, stop = 12}, tip = .3,
  },
  food = {
    name = {'Доставка їжі', 'Food delivery'},
    pick = {'food/restaurant', 'food/fast_food', 'food/cafe', 'food'},
    drop = {'hotel', 'school', 'clinic', 'station', 'library', 'culture', 'mall', 'hospital'},
    drops = 1, reach = {150, 1500}, leg = {500, 3000}, zone = 25,
    points = {base = 25, km = 15}, tip = .2, limit = {start = 120, perKm = 150},
  },
  ambulance = {
    name = {'Швидка', 'Ambulance'},
    pick = {'station', 'metro', 'mall', 'leisure_map/park', 'sight', 'monument', 'school', 'culture', 'hotel'},
    drop = {'hospital', 'clinic'},
    drops = 1, reach = {200, 2000}, leg = {600, 4500}, zone = 30,
    points = {base = 45, km = 20}, tip = 0, limit = {start = 90, perKm = 110},
  },
  patrol = {
    name = {'Патруль', 'Patrol'},
    pick = {'station', 'metro', 'school', 'mall'},
    drop = {'monument', 'sight', 'station', 'metro', 'mall', 'leisure_map/park', 'culture', 'school', 'library'},
    drops = 2, reach = {150, 1500}, leg = {500, 2000}, zone = 35,
    points = {base = 20, km = 12, stop = 8}, tip = 0,
  },
}
M.ORDER = {'taxi', 'courier', 'excursion', 'food', 'ambulance', 'patrol'}
M.MOST, M.PER_ROLE = 6, 2

local sets = {}
local function setOf(list)
  local s = sets[list]
  if not s then
    s = {}
    for _, name in ipairs(list) do s[name] = true end
    sets[list] = s
  end
  return s
end

-- every kind the roles start or end at (the scan's filter)
function M.kinds()
  local out = {}
  for _, role in pairs(M.ROLES) do
    for _, name in ipairs(role.pick) do out[name] = true end
    for _, name in ipairs(role.drop) do out[name] = true end
  end
  return out
end

local function fits(set, c) return set[c.cat] or (c.parent and set[c.parent]) end

local function dist(a, b) return sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2) end
M.dist = dist

-- a number from a seed and a key, the same on every machine (a polynomial over the bytes, exact
-- in doubles: every product stays under 2^53)
local function hash(seed, key)
  local h = 7
  local text = tostring(seed) .. ':' .. tostring(key)
  for i = 1, #text do h = (h * 131 + text:byte(i)) % 4294967291 end
  for _ = 1, 3 do h = (h * 48271) % 2147483647 end
  return h
end
M.hash = hash

-- The kind a point counts as for the words: its own when known, else its broad one
local function kindOf(c) return (KIND[c.cat] and c.cat) or (KIND[c.parent or ''] and c.parent) or c.cat end
M.kindOf = kindOf

-- The points of one role's plan from `first`: drops more, each `leg` from the one before, none
-- named as one before it; nil when the points round do not allow it.
local function chain(role, first, cands, seed, used)
  local stops = {first}
  local set = setOf(role.drop)
  local prev = first
  for d = 1, role.drops do
    local best, bestH
    for _, c in ipairs(cands) do
      if c ~= first and not used[c.key] and fits(set, c) and c.name ~= '' then
        local same = false
        for _, s in ipairs(stops) do if s.name == c.name or s.key == c.key then same = true end end
        local m = dist(prev, c)
        if not same and m >= role.leg[1] and m <= role.leg[2] then
          local h = hash(seed, c.key .. '#' .. d)
          if not bestH or h < bestH then best, bestH = c, h end
        end
      end
    end
    if not best then return nil end
    stops[#stops + 1] = best
    prev = best
  end
  if role.back then stops[#stops + 1] = first end
  return stops
end

local function straight(car, stops)
  local m, prev = 0, car
  for _, s in ipairs(stops) do m, prev = m + dist(prev, s), s end
  return m
end

local function make(roleName, role, stops, car)
  local m = straight(car, stops)
  local keys = {}
  for k, s in ipairs(stops) do keys[k] = s.key end
  local offer = {id = roleName .. ':' .. table.concat(keys, '>'), role = roleName, stops = stops, straight = m}
  if role.limit then
    -- the roads are about a third longer than the straight line
    offer.limit = floor(role.limit.start + role.limit.perKm * m * 1.35 / 1000 + .5)
  end
  return offer
end
M.offer = function(roleName, stops, car) return make(roleName, M.ROLES[roleName], stops, car) end

-- Offers round car ({x, y}) from cands: at most `most`, `perRole` of each, the roles taken in
-- turn; seed picks which points (a new shift, a new seed). only: a role name or nil for all.
function M.make(cands, car, seed, only, most, perRole)
  most, perRole = most or M.MOST, perRole or M.PER_ROLE
  local byRole = {}
  for _, name in ipairs(M.ORDER) do
    local role = M.ROLES[name]
    if not only or only == name then
      local set, starts = setOf(role.pick), {}
      for _, c in ipairs(cands) do
        if c.name ~= '' and fits(set, c) then
          local m = dist(car, c)
          if m >= role.reach[1] and m <= role.reach[2] then
            starts[#starts + 1] = {c = c, h = hash(seed, name .. c.key)}
          end
        end
      end
      table.sort(starts, function(a, b) return a.h < b.h end)
      local list, used = {}, {}
      for t = 1, min(#starts, 12) do
        local stops = chain(role, starts[t].c, cands, seed + t, used)
        if stops then
          for _, s in ipairs(stops) do used[s.key] = true end
          list[#list + 1] = make(name, role, stops, car)
          if #list >= perRole then break end
        end
      end
      byRole[name] = list
    end
  end
  local out = {}
  for round = 1, perRole do
    for _, name in ipairs(M.ORDER) do
      local o = byRole[name] and byRole[name][round]
      if o and #out < most then out[#out + 1] = o end
    end
  end
  return out
end

-- The offer's words in lang ('uk' or 'en'): title, text, hint
local function named(c, lang) return lang == 'en' and (c.nameEn ~= '' and c.nameEn or c.name) or c.name end
local function at(c, lang)
  local kind = KIND[kindOf(c)]
  local where = kind and kind[lang == 'en' and 2 or 1]
  if lang == 'en' then return (where and (where .. ' ') or '') .. named(c, lang) end
  return (where and (where .. ' ') or '') .. '«' .. named(c, lang) .. '»'
end
M.at = at

function M.words(offer, lang)
  local en = lang == 'en'
  local L = function(uk, enText) return en and enText or uk end
  local s = offer.stops
  local role = offer.role
  local title, text, hint
  if role == 'taxi' then
    local t = TAXI_TITLE[kindOf(s[1])] or {'Пасажир', 'A passenger'}
    local who = WHO[kindOf(s[1])] or {'пасажира', 'a passenger'}
    title = t[en and 2 or 1]
    text = en and string.format('Pick up %s at %s and drive them to %s.', who[2], at(s[1], lang), at(s[2], lang))
      or string.format('Заберіть %s біля %s і довезіть до %s.', who[1], at(s[1], lang), at(s[2], lang))
    hint = L('Плавна їзда дає чайові.', 'A smooth ride earns a tip.')
  elseif role == 'courier' then
    title = L('Дві посилки', 'Two parcels')
    text = en and string.format('Collect the parcels at %s and deliver them to %s and %s.', at(s[1], lang), at(s[2], lang), at(s[3], lang))
      or string.format('Заберіть посилки біля %s і доставте до %s та %s.', at(s[1], lang), at(s[2], lang), at(s[3], lang))
    hint = L('Посилки не люблять різких гальм.', 'Parcels dislike hard braking.')
  elseif role == 'excursion' then
    title = L('Оглядова поїздка', 'A sightseeing ride')
    text = en and string.format('Pick up the tourists at %s, show them %s and %s, and bring them back.', at(s[1], lang), at(s[2], lang), at(s[3], lang))
      or string.format('Заберіть туристів біля %s, покажіть %s і %s та поверніть назад.', at(s[1], lang), at(s[2], lang), at(s[3], lang))
    hint = L('Зупинка в кожній точці — 2 секунди.', 'Stop for 2 seconds at every point.')
  elseif role == 'food' then
    title = L('Гаряче замовлення', 'A hot order')
    text = en and string.format('Collect the order at %s and bring it to %s.', at(s[1], lang), at(s[2], lang))
      or string.format('Заберіть замовлення біля %s і довезіть до %s.', at(s[1], lang), at(s[2], lang))
    hint = L('Встигніть, поки не охололо.', 'Make it before it gets cold.')
  elseif role == 'ambulance' then
    title = L('Терміновий виклик', 'An urgent call')
    text = en and string.format('Pick up the patient at %s and take them to %s.', at(s[1], lang), at(s[2], lang))
      or string.format('Заберіть пацієнта біля %s і доставте до %s.', at(s[1], lang), at(s[2], lang))
    hint = L('Час іде від прийняття виклику.', 'The clock runs from the call.')
  else
    title = L('Патруль району', 'A district patrol')
    local names = {}
    for k, stop in ipairs(s) do names[k] = at(stop, lang) end
    text = en and ('Drive past ' .. table.concat(names, ', ') .. ' and stop at each.')
      or ('Об’їдьте ' .. table.concat(names, ', ') .. ' і зупиніться біля кожного.')
    hint = L('Зупинка в кожній точці — 2 секунди.', 'Stop for 2 seconds at every point.')
  end
  return title, text, hint
end

-- what a stop is for, in the panel's banner and the card ('Посадка', 'Видача'...)
function M.stopWord(offer, k, lang)
  local en = lang == 'en'
  local role, last = offer.role, k == #offer.stops
  local t
  if role == 'taxi' or role == 'ambulance' then t = k == 1 and {'Посадка', 'Pick-up'} or {'Висадка', 'Drop-off'}
  elseif role == 'courier' or role == 'food' then t = k == 1 and {'Забрати', 'Collect'} or {'Віддати', 'Deliver'}
  elseif role == 'excursion' then t = k == 1 and {'Посадка', 'Pick-up'} or last and {'Повернення', 'Return'} or {'Огляд', 'Sight'}
  else t = {'Точка', 'Checkpoint'} end
  return t[en and 2 or 1]
end

-- points for a finished job: base + per km driven + per stop past the second, less for a late
-- arrival; the tip for a smooth ride (no hard braking or swerving)
function M.points(offer, km, late, hard)
  local role = M.ROLES[offer.role]
  local p = role.points
  local base = p.base + p.km * km + (p.stop or 0) * max(0, #offer.stops - 2)
  if late then base = base * .5 end
  local tip = (hard or 0) == 0 and floor(base * (role.tip or 0) + .5) or 0
  return floor(base + .5), tip
end

return M
