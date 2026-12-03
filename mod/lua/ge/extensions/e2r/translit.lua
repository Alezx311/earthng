-- A Cyrillic name in Latin letters, for a player who reads the UI in English (25.11, the user: the
-- map's points, the card's facts and the street names were Ukrainian in English). A name with its
-- own English form (name:en) keeps that one; the rest are written out as the country's own rule
-- writes them on its signs and in its passports: Ukrainian by the national system of 2010 (the
-- Cabinet's resolution 55: 'Zghurivka', 'Yahotyn', 'Vinnytsia'), Russian by BGN/PCGN ('Tverskaya',
-- 'Ilyinka'), Serbian by Gaj's Latin alphabet, one letter for one ('Trg kralja Aleksandra', 'Niš';
-- issue #48: the Ukrainian rule wrote 'Trh kraља'), Macedonian by its government's romanization of
-- 2008 ('Gjorče', 'Kjustendil'), Bulgarian by the Streamlined System of 2009 ('Sofia', 'Shtip').
-- The rule is the country's the car landed in (M.rule, world.lua by M.ruleFor) while the name has
-- no letter that country's alphabet lacks; else the first alphabet that has all its letters
-- (Ukrainian, Russian, Serbian, Macedonian, Bulgarian), so a name with ы э ё ъ is Russian and one
-- with ђ ћ љ њ џ ј Serbian. A Cyrillic letter of another alphabet (Kazakh, Mongolian...) takes its
-- nearest Latin letter (M.OTHER): no Cyrillic is left in the English UI. Latin text, digits and the
-- rest pass as they are.
local M = {}

local LOWER = {
  ['А'] = 'а', ['Б'] = 'б', ['В'] = 'в', ['Г'] = 'г', ['Ґ'] = 'ґ', ['Д'] = 'д', ['Е'] = 'е', ['Є'] = 'є',
  ['Ё'] = 'ё', ['Ж'] = 'ж', ['З'] = 'з', ['И'] = 'и', ['І'] = 'і', ['Ї'] = 'ї', ['Й'] = 'й', ['К'] = 'к',
  ['Л'] = 'л', ['М'] = 'м', ['Н'] = 'н', ['О'] = 'о', ['П'] = 'п', ['Р'] = 'р', ['С'] = 'с', ['Т'] = 'т',
  ['У'] = 'у', ['Ф'] = 'ф', ['Х'] = 'х', ['Ц'] = 'ц', ['Ч'] = 'ч', ['Ш'] = 'ш', ['Щ'] = 'щ', ['Ъ'] = 'ъ',
  ['Ы'] = 'ы', ['Ь'] = 'ь', ['Э'] = 'э', ['Ю'] = 'ю', ['Я'] = 'я', ['Ў'] = 'ў',
  -- Serbian and Macedonian
  ['Ђ'] = 'ђ', ['Ј'] = 'ј', ['Љ'] = 'љ', ['Њ'] = 'њ', ['Ћ'] = 'ћ', ['Џ'] = 'џ', ['Ѓ'] = 'ѓ', ['Ќ'] = 'ќ', ['Ѕ'] = 'ѕ',
  ['Ѐ'] = 'ѐ', ['Ѝ'] = 'ѝ',
  -- the other alphabets' own letters (M.OTHER)
  ['Ә'] = 'ә', ['Ғ'] = 'ғ', ['Қ'] = 'қ', ['Ң'] = 'ң', ['Ө'] = 'ө', ['Ұ'] = 'ұ', ['Ү'] = 'ү', ['Һ'] = 'һ',
  ['Ҳ'] = 'ҳ', ['Ҷ'] = 'ҷ', ['Ӣ'] = 'ӣ', ['Ӯ'] = 'ӯ', ['Ҡ'] = 'ҡ', ['Ҙ'] = 'ҙ', ['Ҫ'] = 'ҫ', ['Ӑ'] = 'ӑ',
  ['Ӗ'] = 'ӗ', ['Ӳ'] = 'ӳ', ['Ӏ'] = 'ӏ'}

-- Ukrainian (KMU 2010): the forms at a word's start apart
M.UK = {['а'] = 'a', ['б'] = 'b', ['в'] = 'v', ['г'] = 'h', ['ґ'] = 'g', ['д'] = 'd', ['е'] = 'e', ['є'] = 'ie',
  ['ж'] = 'zh', ['з'] = 'z', ['и'] = 'y', ['і'] = 'i', ['ї'] = 'i', ['й'] = 'i', ['к'] = 'k', ['л'] = 'l',
  ['м'] = 'm', ['н'] = 'n', ['о'] = 'o', ['п'] = 'p', ['р'] = 'r', ['с'] = 's', ['т'] = 't', ['у'] = 'u',
  ['ф'] = 'f', ['х'] = 'kh', ['ц'] = 'ts', ['ч'] = 'ch', ['ш'] = 'sh', ['щ'] = 'shch', ['ь'] = '', ['ю'] = 'iu',
  ['я'] = 'ia', ['ё'] = 'io', ['ы'] = 'y', ['э'] = 'e', ['ъ'] = '', ['ў'] = 'w'}
M.UK_START = {['є'] = 'ye', ['ї'] = 'yi', ['й'] = 'y', ['ю'] = 'yu', ['я'] = 'ya'}
-- Russian (BGN/PCGN, without its diacritics)
M.RU = {['а'] = 'a', ['б'] = 'b', ['в'] = 'v', ['г'] = 'g', ['д'] = 'd', ['е'] = 'e', ['ё'] = 'yo', ['ж'] = 'zh',
  ['з'] = 'z', ['и'] = 'i', ['й'] = 'y', ['к'] = 'k', ['л'] = 'l', ['м'] = 'm', ['н'] = 'n', ['о'] = 'o',
  ['п'] = 'p', ['р'] = 'r', ['с'] = 's', ['т'] = 't', ['у'] = 'u', ['ф'] = 'f', ['х'] = 'kh', ['ц'] = 'ts',
  ['ч'] = 'ch', ['ш'] = 'sh', ['щ'] = 'shch', ['ъ'] = '', ['ы'] = 'y', ['ь'] = '', ['э'] = 'e', ['ю'] = 'yu',
  ['я'] = 'ya', ['є'] = 'ye', ['і'] = 'i', ['ї'] = 'yi', ['ґ'] = 'g', ['ў'] = 'w'}
M.RU_START = {['е'] = 'ye'}
-- Serbian (Gaj's Latin alphabet: the country's own second script, one letter for one)
M.SR = {['а'] = 'a', ['б'] = 'b', ['в'] = 'v', ['г'] = 'g', ['д'] = 'd', ['ђ'] = 'đ', ['е'] = 'e', ['ж'] = 'ž',
  ['з'] = 'z', ['и'] = 'i', ['ј'] = 'j', ['к'] = 'k', ['л'] = 'l', ['љ'] = 'lj', ['м'] = 'm', ['н'] = 'n',
  ['њ'] = 'nj', ['о'] = 'o', ['п'] = 'p', ['р'] = 'r', ['с'] = 's', ['т'] = 't', ['ћ'] = 'ć', ['у'] = 'u',
  ['ф'] = 'f', ['х'] = 'h', ['ц'] = 'c', ['ч'] = 'č', ['џ'] = 'dž', ['ш'] = 'š', ['ѐ'] = 'e', ['ѝ'] = 'i'}
-- Macedonian (the government's romanization of 2008)
M.MK = {['а'] = 'a', ['б'] = 'b', ['в'] = 'v', ['г'] = 'g', ['д'] = 'd', ['ѓ'] = 'gj', ['е'] = 'e', ['ж'] = 'zh',
  ['з'] = 'z', ['ѕ'] = 'dz', ['и'] = 'i', ['ј'] = 'j', ['к'] = 'k', ['л'] = 'l', ['љ'] = 'lj', ['м'] = 'm',
  ['н'] = 'n', ['њ'] = 'nj', ['о'] = 'o', ['п'] = 'p', ['р'] = 'r', ['с'] = 's', ['т'] = 't', ['ќ'] = 'kj',
  ['у'] = 'u', ['ф'] = 'f', ['х'] = 'h', ['ц'] = 'c', ['ч'] = 'ch', ['џ'] = 'dzh', ['ш'] = 'sh', ['ѐ'] = 'e',
  ['ѝ'] = 'i'}
-- Bulgarian (the Streamlined System, the law of 2009; -ия at a word's end is -ia: Sofia)
M.BG = {['а'] = 'a', ['б'] = 'b', ['в'] = 'v', ['г'] = 'g', ['д'] = 'd', ['е'] = 'e', ['ж'] = 'zh', ['з'] = 'z',
  ['и'] = 'i', ['й'] = 'y', ['к'] = 'k', ['л'] = 'l', ['м'] = 'm', ['н'] = 'n', ['о'] = 'o', ['п'] = 'p',
  ['р'] = 'r', ['с'] = 's', ['т'] = 't', ['у'] = 'u', ['ф'] = 'f', ['х'] = 'h', ['ц'] = 'ts', ['ч'] = 'ch',
  ['ш'] = 'sh', ['щ'] = 'sht', ['ъ'] = 'a', ['ь'] = 'y', ['ю'] = 'yu', ['я'] = 'ya', ['ѝ'] = 'i'}
-- the letters of the other Cyrillic alphabets (Kazakh, Kyrgyz, Mongolian, Tajik, Bashkir, Chuvash)
-- and of the five above that a rule lacks: the nearest plain Latin letter
M.OTHER = {['ә'] = 'a', ['ғ'] = 'gh', ['қ'] = 'q', ['ң'] = 'ng', ['ө'] = 'o', ['ұ'] = 'u', ['ү'] = 'u', ['һ'] = 'h',
  ['ҳ'] = 'h', ['ҷ'] = 'j', ['ӣ'] = 'i', ['ӯ'] = 'u', ['ҡ'] = 'q', ['ҙ'] = 'z', ['ҫ'] = 's', ['ӑ'] = 'a',
  ['ӗ'] = 'e', ['ӳ'] = 'u', ['ӏ'] = '', ['ђ'] = 'dj', ['ј'] = 'j', ['љ'] = 'lj', ['њ'] = 'nj', ['ћ'] = 'c',
  ['џ'] = 'dzh', ['ѓ'] = 'gj', ['ќ'] = 'kj', ['ѕ'] = 'dz', ['ѐ'] = 'e', ['ѝ'] = 'i'}
M.TABLES = {uk = M.UK, ru = M.RU, sr = M.SR, mk = M.MK, bg = M.BG}
M.STARTS = {uk = M.UK_START, ru = M.RU_START}
-- each rule's own alphabet (what makes a name that rule's); the order is the guess without a country
local function set(list) local t = {} for ch in list:gmatch('[\208-\211][\128-\191]') do t[ch] = true end return t end
local COMMON = 'абвгдежзиклмнопрстуфхцчш'
M.ALPHABETS = {uk = set(COMMON .. 'ґєіїйщьюя'), ru = set(COMMON .. 'ёйщъыьэюя'), sr = set(COMMON .. 'ђјљњћџ'),
  mk = set(COMMON .. 'ѓѕјљњќџ'), bg = set(COMMON .. 'йщъьюяѝ')}
M.ORDER = {'uk', 'ru', 'sr', 'mk', 'bg'}
-- in a South Slavic country a name its alphabet cannot write is a neighbour's first (Кюстендил
-- in a Macedonian landing is Bulgarian, not Ukrainian)
M.NEAR = {sr = {'sr', 'mk', 'bg', 'ru', 'uk'}, mk = {'mk', 'sr', 'bg', 'ru', 'uk'}, bg = {'bg', 'mk', 'sr', 'ru', 'uk'}}
-- Latin capitals of the letters string.upper does not know
local UPPER = {['đ'] = 'Đ', ['ć'] = 'Ć', ['č'] = 'Č', ['ž'] = 'Ž', ['š'] = 'Š'}
local CHAR = '[%z\1-\127\194-\244][\128-\191]*'
local function upperAll(t) return (t:gsub(CHAR, function(c) return UPPER[c] or c:upper() end)) end
local function upperFirst(t)
  local c = t:match('^' .. CHAR)
  return (UPPER[c] or c:upper()) .. t:sub(#c + 1)
end
-- The rule of a country by its pack's id or name (world.lua at a landing); nil: by the letters,
-- Ukrainian when they say nothing
M.COUNTRIES = {{'russia', 'ru'}, {'moscow', 'ru'}, {'fed%-district', 'ru'}, {'kazakhstan', 'ru'}, {'kyrgyz', 'ru'},
  {'serbia', 'sr'}, {'montenegro', 'sr'}, {'bosnia', 'sr'}, {'srpska', 'sr'}, {'kosovo', 'sr'},
  {'macedonia', 'mk'}, {'bulgaria', 'bg'}}
-- ISO code (signstyle.lua M.country: by the pack's id, else by lat/lon) first, then the id's words
M.ISO = {RU = 'ru', KZ = 'ru', KG = 'ru', RS = 'sr', ME = 'sr', BA = 'sr', XK = 'sr', MK = 'mk', BG = 'bg'}
function M.ruleFor(country, iso)
  if iso and M.ISO[iso] then return M.ISO[iso] end
  local c = tostring(country or ''):lower()
  for _, row in ipairs(M.COUNTRIES) do
    if c:find(row[1]) then return row[2] end
  end
  return nil
end
-- the apostrophes inside a word (В'язовий, Обʼєкт): not written
local APOSTROPHE = {["'"] = true, ['’'] = true, ['ʼ'] = true}
-- the rule of the country landed in (world.lua, M.ruleFor): 'ru', 'sr', 'mk', 'bg' or nil
M.rule = nil

-- the rule for a name's letters (chars: its characters): the country's while its alphabet has them
-- all, else the first alphabet that has them all, else the country's or Ukrainian
local function ruleOf(chars)
  local function fits(rule)
    local A = M.ALPHABETS[rule]
    for _, ch in ipairs(chars) do
      local low = LOWER[ch] or ch
      if #low == 2 and low:byte(1) >= 208 and low:byte(1) <= 211 and not A[low] then return false end
    end
    return true
  end
  if M.rule and M.ALPHABETS[M.rule] and fits(M.rule) then return M.rule end
  for _, rule in ipairs(M.NEAR[M.rule or ''] or M.ORDER) do
    if fits(rule) then return rule end
  end
  return M.TABLES[M.rule or ''] and M.rule or 'uk'
end

local cache, cached = {}, 0

-- s in Latin letters ('uk', 'ru', 'sr', 'mk' or 'bg' forces the rule); s itself when it has no Cyrillic
function M.latin(s, rule)
  if type(s) ~= 'string' or not s:find('[\208-\211]') then return s end
  local key = (rule or M.rule or '') .. '\0' .. s
  local hit = cache[key]
  if hit then return hit end
  local chars = {}
  for ch in s:gmatch('[%z\1-\127\194-\244][\128-\191]*') do chars[#chars + 1] = ch end
  if not M.TABLES[rule or ''] then rule = ruleOf(chars) end
  local T, START = M.TABLES[rule], M.STARTS[rule] or {}
  local OTHER = M.OTHER
  local out, n = {}, #chars
  local function cyrillic(ch) return ch ~= nil and (LOWER[ch] or T[ch] or OTHER[ch]) ~= nil end
  local function letter(ch) return cyrillic(ch) or (ch ~= nil and ch:find('^%a$') ~= nil) end
  for k = 1, n do
    local ch = chars[k]
    local low = LOWER[ch]
    local lower = low or ch
    local tr = T[lower] or OTHER[lower]
    if tr then
      local prev = chars[k - 1]
      -- a word starts after anything that is not a letter or an apostrophe inside one
      local start = not (prev and (letter(prev) or (APOSTROPHE[prev] and letter(chars[k - 2]))))
      if start and START[lower] then tr = START[lower] end
      -- зг is zgh, apart from ж (Згурівка: Zghurivka)
      if rule == 'uk' and lower == 'г' and prev and (LOWER[prev] or prev) == 'з' then tr = 'gh' end
      -- Bulgarian -ия at a word's end (София: Sofia)
      if rule == 'bg' and lower == 'я' and prev and (LOWER[prev] or prev) == 'и' and not letter(chars[k + 1]) then
        tr = 'a'
      end
      if low and tr ~= '' then
        -- a capital: the whole word in capitals when the next letter is one too
        local nextCh = chars[k + 1]
        if nextCh and LOWER[nextCh] then tr = upperAll(tr)
        else tr = upperFirst(tr) end
      end
      out[#out + 1] = tr
    elseif APOSTROPHE[ch] and cyrillic(chars[k - 1]) and cyrillic(chars[k + 1]) then
      -- (dropped between two Cyrillic letters)
    else
      out[#out + 1] = ch
    end
  end
  local text = table.concat(out)
  cached = cached + 1
  if cached > 8000 then cache, cached = {}, 1 end
  cache[key] = text
  return text
end

-- The name a player reading `lang` sees: the English form when there is one, else in Latin
-- letters for English, else the name itself
function M.show(name, en, lang)
  if lang ~= 'en' then return name end
  if en and en ~= '' then return M.latin(en) end
  return M.latin(name)
end

return M
