-- Jobs at the wheel on real points of the packs in hand (docs/MISSIONS.md): offers round the car
-- (missionoffers.lua), their routes looked at without touching the GPS, one taken at a time.
--
-- The GPS has one owner while a job runs: this module. A job's route is found whole when its offer
-- is looked at (navigator.preview); accepting puts its first leg on the GPS only when that route
-- is there (a search that failed leaves the GPS as it was). Each stop is a zone round the road's
-- end of its leg: the car stands in it (under STILL m/s) for HOLD s of game time. A pause, a free
-- camera, a replay, another car, a reset or a teleport does not count: after a jump the car must
-- drive MUST_DRIVE m first. The last stop ends the job with one summary.
--
-- world.lua: attach(env) once, step(now, dt) while driving, stop() at the level's end and the
-- extension's unload; worldmap.lua: drawTab, drawPlan, planBox, pickAt, offerCount; navpanel.lua:
-- hud(). env = {navigator, index(), toLocal(lat, lon), toGeo(x, y), lang(), car(), flags(), read(),
-- write(t)}: car() -> {x, y, lat, lon, speed, vx, vy, id}; flags() -> {freeCam, replay}.
local M = {}

local offers = require('ge/extensions/e2r/missionoffers')
M.offers = offers

local floor, sqrt, min, max = math.floor, math.sqrt, math.min, math.max

M.HOLD = 2            -- s standing in a stop's zone
M.STILL = .25         -- m/s: standing
M.SCAN_KM = 3.5       -- the box round the car the points come from
M.RESCAN_M = 1200     -- offers made again when the car is this far from where they were made
M.REPREVIEW_M = 150   -- an offer's route is found again when the car is this far from its start
M.HARD = 6.5          -- m/s2 of braking or swerving held .3 s: a hard moment (no tip)
M.JUMP = 45           -- m/s: faster than a car drives: a reset or a teleport
M.MUST_DRIVE = 60     -- m driven after a jump before a zone counts
M.NEAR_LEG = 60       -- m from the next leg's start: it goes to the GPS as found with the plan
M.SLICE = .0015       -- s of the scan a step
M.TOAST = 12          -- s the summary stays over the panel
M.FILE = 'settings/earthng-missions.json'

local S = {shift = true, seed = 1, offers = {}, k = 1, role = nil, cands = nil, scan = nil, scanAt = nil,
  job = nil, summary = nil, toastUntil = 0, now = 0, lookedAt = -1,
  totals = {done = 0, points = 0, cancelled = 0}}
M.state = S
local env

local function L(uk, en) return env and env.lang() == 'en' and en or uk end
local function dist(a, b) return sqrt((a.x - b.x) ^ 2 + (a.y - b.y) ^ 2) end

function M.attached() return env ~= nil end
function M.attach(e)
  env = e
  local ok, saved = pcall(function() return env.read and env.read() end)
  if ok and type(saved) == 'table' and type(saved.totals) == 'table' then
    for k, v in pairs(saved.totals) do if type(v) == 'number' then S.totals[k] = v end end
  end
end

local function save()
  if env and env.write then pcall(env.write, {totals = S.totals}) end
end

-- --- the points round the car -------------------------------------------------------------------
local function scanJob(car)
  return coroutine.create(function()
    local index = env.index()
    if not index then return {} end
    local kinds, enabled = offers.kinds(), {}
    for id, name in pairs(index.CATS) do
      if kinds[name] or kinds[index.PARENT[id] or ''] then enabled[id] = true end
    end
    local dLat = M.SCAN_KM / 111
    local dLon = dLat / max(.2, math.cos(math.rad(car.lat)))
    local list, n, seen = {}, 0, {}
    local walk = index.walk or function(w, s, e, n, on, add, pause) return index.collect(w, s, e, n, 400, on, add, pause) end
    walk(car.lon - dLon, car.lat - dLat, car.lon + dLon, car.lat + dLat, enabled, function(e, i)
      n = n + 1
      if n % 32 == 0 then coroutine.yield() end
      local name = index.name(e, i, 'uk')
      if name == '' then return end
      local lat, lon = index.position(e, i)
      local x, y = env.toLocal(lat, lon)
      if not x then return end
      -- one point a name and kind in 250 m: the ten entrances of one station are one place (a
      -- square and the cinema on it with the same name are two)
      local id = e.cat[i]
      local key = name .. '|' .. id .. '|' .. floor(x / 250) .. '|' .. floor(y / 250)
      if seen[key] then return end
      seen[key] = true
      list[#list + 1] = {key = tostring(e.c and e.c.id or '') .. ':' .. i, e = e, i = i, cat = index.CATS[id],
        parent = index.PARENT[id], lat = lat, lon = lon, x = x, y = y, name = name, nameEn = index.name(e, i, 'en')}
    end, function() coroutine.yield() end)
    return list
  end)
end

local function makeOffers(car)
  for _, o in ipairs(S.offers) do
    if o.pending then env.navigator.cancelPreview(o.pending) end
  end
  S.offers = offers.make(S.cands or {}, car, S.seed, S.role)
  S.k = 1
  S.madeAt = {x = car.x, y = car.y}
end

local function scanStep(car)
  if not S.scan then
    S.scan = scanJob(car)
    S.scanFrom = {x = car.x, y = car.y, lat = car.lat, lon = car.lon}
  end
  local t0 = os.clock()
  while S.scan and os.clock() - t0 < M.SLICE do
    local ok, list = coroutine.resume(S.scan)
    if not ok then
      S.scan, S.cands = nil, {}
      S.scanError = tostring(list)
    elseif coroutine.status(S.scan) == 'dead' then
      S.scan, S.cands = nil, list or {}
      S.scanAt = S.scanFrom
      makeOffers(car)
    end
  end
end

-- --- an offer's route ---------------------------------------------------------------------------
local function stopsOf(offer)
  local out = {}
  for k, s in ipairs(offer.stops) do out[k] = {x = s.x, y = s.y, lat = s.lat, lon = s.lon, name = s.name} end
  return out
end

local install
local function preview(offer, car)
  local navigator = env.navigator
  if offer.pending then navigator.cancelPreview(offer.pending) end
  offer.route, offer.failed, offer.legs = nil, nil, nil
  offer.pending = navigator.preview(car.x, car.y, stopsOf(offer), env.lang(), function(state, route)
    offer.pending = nil
    if state == 'ok' and route then
      offer.route, offer.from = route, {x = car.x, y = car.y}
      offer.fitted = nil
    else
      offer.failed = state or 'error'
    end
    if S.accepting == offer then
      S.accepting = nil
      if offer.route then install(offer) else S.acceptFailed = offer.failed end
    end
  end)
end

-- the legs of an offer's route, cut once (navigator.slice)
local function legsOf(offer)
  if offer.legs or not offer.route then return offer.legs end
  local legs = {}
  for k = 1, #offer.stops do
    legs[k] = env.navigator.slice(offer.route, k)
    if not legs[k] then return nil end
  end
  offer.legs = legs
  return legs
end
M.legsOf = legsOf

local function legEnd(leg)
  local p = leg.points
  return p[#p - 1], p[#p]
end

install = function(offer)
  local legs = legsOf(offer)
  if not legs then S.acceptFailed = 'error'; return false end
  local car = env.car()
  S.job = {offer = offer, legs = legs, k = 1, started = S.now, driven = 0, hard = 0, hardT = 0, hold = 0,
    mustDrive = 0, last = car and {x = car.x, y = car.y}, vx = car and car.vx, vy = car and car.vy,
    id = car and car.id, done = {}}
  for k = #S.offers, 1, -1 do if S.offers[k] == offer then table.remove(S.offers, k) end end
  S.k = math.max(1, math.min(S.k, #S.offers))
  S.summary, S.acceptFailed = nil, nil
  env.navigator.adopt(legs[1], {stopsOf(offer)[1]}, env.lang(), 'mission')
  return true
end

-- Take the offer (the one shown when nil): its route goes to the GPS when it is found; a route
-- found from far back is found again first. false when nothing can be taken now.
function M.accept(offer)
  offer = offer or S.offers[S.k]
  if not offer or S.job or not env then return false end
  local car = env.car()
  if not car then return false end
  S.acceptFailed = nil
  if offer.route and offer.from and dist(car, offer.from) <= M.REPREVIEW_M then return install(offer) end
  S.accepting = offer
  preview(offer, car)
  return true
end

local function clearGps()
  if env and env.navigator.owner() == 'mission' then env.navigator.clear() end
end

function M.cancel()
  if S.accepting then
    if S.accepting.pending then env.navigator.cancelPreview(S.accepting.pending) end
    S.accepting = nil
  end
  if not S.job then return end
  clearGps()
  S.job = nil
  S.totals.cancelled = S.totals.cancelled + 1
  S.cancelledAt = S.now
  save()
end

-- after a summary: the next offers (a new seed) or the end of the shift
function M.nextOrder()
  S.summary, S.toastUntil = nil, 0
  S.shift = true
  S.seed = S.seed + 1
  local car = env and env.car()
  if car and S.cands and S.scanAt and dist(car, S.scanAt) < M.RESCAN_M / 2 then makeOffers(car)
  else S.cands, S.offers = nil, {} end
end
function M.endShift()
  S.summary, S.toastUntil = nil, 0
  S.shift, S.offers = false, {}
end
function M.startShift()
  S.shift, S.seed, S.cands, S.offers = true, S.seed + 1, nil, {}
end
function M.setRole(role)
  if S.role == role then return end
  S.role = role
  local car = env and env.car()
  if car and S.cands then makeOffers(car) end
end

-- the level's end, the extension's unload: no job, no search left behind
function M.stop()
  if S.job then clearGps() end
  if env then
    for _, o in ipairs(S.offers) do if o.pending then env.navigator.cancelPreview(o.pending) end end
  end
  S.job, S.accepting, S.scan, S.cands, S.offers, S.summary, S.toastUntil = nil, nil, nil, nil, {}, nil, 0
end

function M.active() return S.job ~= nil end
function M.offerCount() return (S.shift and not S.job) and #S.offers or 0 end
-- the atlas opens on the Missions tab while a job runs or its summary waits
function M.wantsTab() return S.job ~= nil or S.summary ~= nil end

-- --- a job under way ----------------------------------------------------------------------------
local function finish()
  local job = S.job
  local km = job.driven / 1000
  local seconds = S.now - job.started
  local late = job.offer.limit ~= nil and seconds > job.offer.limit
  local points, tip = offers.points(job.offer, km, late, job.hard)
  S.summary = {offer = job.offer, km = km, seconds = seconds, points = points, tip = tip, late = late,
    hard = job.hard, limit = job.offer.limit}
  S.totals.done = S.totals.done + 1
  S.totals.points = S.totals.points + points + tip
  S.toastUntil = S.now + M.TOAST
  clearGps()
  S.job = nil
  save()
end

local function reached(car)
  local job = S.job
  job.done[job.k] = S.now
  -- the next stop not yet done (a courier's drops may come in either order)
  local k = job.k + 1
  while job.done[k] do k = k + 1 end
  if k > #job.offer.stops then finish(); return end
  job.k, job.hold = k, 0
  local leg = job.legs[job.k]
  local stop = stopsOf(job.offer)[job.k]
  local p = leg.points
  if sqrt((car.x - p[1]) ^ 2 + (car.y - p[2]) ^ 2) <= M.NEAR_LEG then
    env.navigator.adopt(leg, {stop}, env.lang(), 'mission')
  else
    env.navigator.setStops({stop}, car, env.lang(), 'mission')
  end
end

local function jobStep(car, dt)
  local job = S.job
  local flags = env.flags and env.flags() or {}
  -- the distance driven, jumps, another car
  local d = job.last and dist(car, job.last) or 0
  local jump = d > 50 or (dt > 0 and d / dt > M.JUMP)
  if car.id ~= job.id then job.id, jump = car.id, true end
  if jump then
    job.mustDrive, job.hold, job.hardT = M.MUST_DRIVE, 0, 0
  elseif not flags.replay then
    job.driven = job.driven + d
    job.mustDrive = max(0, job.mustDrive - d)
    -- a hard moment: the velocity changing faster than HARD for .3 s (a bump is shorter)
    if dt > 0 and job.vx then
      local a = sqrt((car.vx - job.vx) ^ 2 + (car.vy - job.vy) ^ 2) / dt
      if a > M.HARD then
        job.hardT = job.hardT + dt
        if job.hardT >= .3 and not job.hardCounted then job.hard, job.hardCounted = job.hard + 1, true end
      else
        job.hardT, job.hardCounted = 0, false
      end
    end
  end
  job.last = job.last or {}
  job.last.x, job.last.y, job.vx, job.vy = car.x, car.y, car.vx, car.vy
  -- the zone round the road's end of the leg
  local zx, zy = legEnd(job.legs[job.k])
  local R = offers.ROLES[job.offer.role].zone
  local gap = sqrt((car.x - zx) ^ 2 + (car.y - zy) ^ 2)
  job.inZone = gap <= R
  local counts = job.inZone and car.speed <= M.STILL and dt > 0 and not flags.freeCam and not flags.replay
    and job.mustDrive <= 0
  job.hold = counts and job.hold + dt or 0
  if job.hold >= M.HOLD then reached(car); return end
  -- a role whose drops come in any order (the courier's): past the pick-up, another drop's zone
  -- counts too; the GPS then leads to the one left
  if offers.ROLES[job.offer.role].anyOrder and job.k >= 2 and not job.inZone then
    local still = car.speed <= M.STILL and dt > 0 and not flags.freeCam and not flags.replay and job.mustDrive <= 0
    job.alt = job.alt or {}
    for j = job.k + 1, #job.offer.stops do
      if not job.done[j] then
        local ax, ay = legEnd(job.legs[j])
        local inside = sqrt((car.x - ax) ^ 2 + (car.y - ay) ^ 2) <= R
        job.alt[j] = (inside and still) and (job.alt[j] or 0) + dt or 0
        if inside then job.inZone, job.hold = true, job.alt[j] end
        if job.alt[j] >= M.HOLD then
          job.done[j], job.alt[j], job.hold = S.now, 0, 0
          env.navigator.setStops({stopsOf(job.offer)[job.k]}, car, env.lang(), 'mission')
          return
        end
      end
    end
  end
  -- the GPS lost its route (a failed search from off the line): asked again from the car, now and then
  local navigator = env.navigator
  if navigator.owner() ~= 'mission' and gap > R + 30 and S.now >= (job.gpsAt or 0) then
    job.gpsAt = S.now + 4
    navigator.setStops({stopsOf(job.offer)[job.k]}, car, env.lang(), 'mission')
  end
end

-- one step while driving: now in s, dt the game's (0 while paused)
function M.step(now, dt)
  S.now = now
  if not env then return end
  local car = env.car()
  if not car then return end
  if S.job then jobStep(car, dt or 0); return end
  if not S.shift then return end
  -- the points: when there are none, or the car went far from where they were taken
  if S.scan or not S.cands or (S.scanAt and dist(car, S.scanAt) > M.RESCAN_M) then
    scanStep(car)
  elseif #S.offers == 0 and (S.emptyAt or 0) < now - 20 then
    S.emptyAt = now
    makeOffers(car)
  end
  -- the offer looked at (the Missions tab open): its route, found again when the car moved
  local offer = S.offers[S.k]
  if offer and (now - S.lookedAt < 1.5 or S.accepting == offer) and not offer.pending and not offer.failed then
    if not offer.route or (offer.from and dist(car, offer.from) > M.REPREVIEW_M) then preview(offer, car) end
  end
end

-- --- the panel ----------------------------------------------------------------------------------
local H = {target = {}}
-- a stop's name in the game's language
local function stopName(stop)
  if env.lang() == 'en' and stop.nameEn ~= '' then return stop.nameEn end
  return stop.name
end

-- text cut to width w with an ellipsis (whole UTF-8 characters); cached by text and width
local cut, cuts = {}, 0
local function fitted(im, text, w)
  if im.CalcTextSize(text).x <= w then return text end
  local key = text .. '\0' .. floor(w)
  if cut[key] then return cut[key] end
  if cuts > 300 then cut, cuts = {}, 0 end
  cuts = cuts + 1
  local n = #text
  while n > 1 do
    n = n - 1
    while n > 1 and text:byte(n + 1) and text:byte(n + 1) >= 128 and text:byte(n + 1) < 192 do n = n - 1 end
    local t = text:sub(1, n) .. '…'
    if im.CalcTextSize(t).x <= w then
      cut[key] = t
      return t
    end
  end
  return '…'
end

-- the word for n in the game's language: Ukrainian one/few/many, English one/other
local function plural(n, one, few, many, en1, en)
  if env.lang() == 'en' then return n == 1 and en1 or en end
  local d, h = n % 10, n % 100
  if d == 1 and h ~= 11 then return one end
  if d >= 2 and d <= 4 and (h < 12 or h > 14) then return few end
  return many
end

function M.hud()
  local job = S.job
  if not job then
    if S.summary and S.now < S.toastUntil then
      local s = S.summary
      H.role, H.target, H.zoneR, H.progress, H.targetM, H.targetName, H.words = s.offer.role, nil, nil, nil, nil, nil, nil
      local got = s.points + s.tip
      H.toast = string.format(L('Виконано · +%d %s%s', 'Done · +%d %s%s'), got,
        plural(got, 'бал', 'бали', 'балів', 'point', 'points'), s.tip > 0 and L(' (з чайовими)', ' (with a tip)') or '')
      H.toastKey = L('M — наступне замовлення', 'M — the next order')
      return H
    end
    return nil
  end
  H.target = H.target or {}
  local zx, zy = legEnd(job.legs[job.k])
  H.target.x, H.target.y = zx, zy
  H.role = job.offer.role
  H.zoneR = offers.ROLES[job.offer.role].zone
  H.progress = job.hold / M.HOLD
  local st = env.navigator.state()
  H.targetM = (st and st.state == 'route' and (st.targetM or st.leftM)) or nil
  if not H.targetM then
    local car = env.car()
    H.targetM = car and sqrt((car.x - zx) ^ 2 + (car.y - zy) ^ 2) or nil
  end
  local stop = job.offer.stops[job.k]
  H.targetName = env.lang() == 'en' and (stop.nameEn ~= '' and stop.nameEn or stop.name) or stop.name
  H.words = nil
  if job.inZone then
    local what = offers.stopWord(job.offer, job.k, env.lang())
    if job.mustDrive > 0 then H.words = L('Під’їдьте своїм ходом', 'Drive in yourself')
    elseif job.hold > 0 then H.words = what .. '…'
    else H.words = string.format(L('%s: зупиніться', '%s: stop here'), what) end
  end
  H.toast, H.toastKey = nil, nil
  if job.offer.limit then
    H.left = job.offer.limit - (S.now - job.started)
  else
    H.left = nil
  end
  return H
end

-- --- the atlas ----------------------------------------------------------------------------------
-- the plan shown: the job's, or the offer looked at in the Missions tab
local function shownPlan()
  if S.job then return S.job.offer, S.job.legs, S.job.k end
  -- (the summary is about the job just done: no other offer's plan under it)
  if S.summary then return nil end
  local offer = S.offers[S.k]
  if offer and S.now - S.lookedAt < 1.5 then return offer, legsOf(offer), 1 end
  return nil
end

function M.planBox()
  local offer, legs = shownPlan()
  if not offer then return nil end
  local s, w, n, e = math.huge, math.huge, -math.huge, -math.huge
  local function add(lat, lon) s, w, n, e = min(s, lat), min(w, lon), max(n, lat), max(e, lon) end
  if legs then
    for _, leg in ipairs(legs) do
      for _, c in ipairs(leg.chunks or {}) do add(c.box[1], c.box[2]); add(c.box[3], c.box[4]) end
    end
  end
  for _, stop in ipairs(offer.stops) do add(stop.lat, stop.lon) end
  local car = env and env.car()
  if car and car.lat then add(car.lat, car.lon) end
  return s < n and {s, w, n, e} or nil
end

local P0, P1
function M.drawPlan(api, im, dl, z, ox, oy, merc, north, west, south, east, f)
  local offer, legs, active = shownPlan()
  if not offer then return end
  local look = api.mapLook and api.mapLook()
  if not look then return end
  local navigator = env.navigator
  P0, P1 = P0 or im.ImVec2(0, 0), P1 or im.ImVec2(0, 0)
  if legs then
    for k, leg in ipairs(legs) do
      -- the job's active leg is the GPS's (navigator.draw); an offer's first leg is drawn here
      if (k > active and not (S.job and S.job.done[k])) or (not S.job and k == active) then
        local solid = not S.job and k == active
        navigator.drawChunks(im, dl, leg.chunks, z, ox, oy, merc, f, look.routeRim, look.routeRimW * (solid and 1 or .75),
          nil, north, west, south, east)
        navigator.drawChunks(im, dl, leg.chunks, z, ox, oy, merc, f, solid and look.route or look.routeLater,
          look.routeW * (solid and 1 or .8), not solid and 10 or nil, north, west, south, east)
      end
    end
  end
end

-- the plan's stops over the map's points (worldmap.lua view.planTop): numbered discs, a done one
-- in the theme's green, the name beside each
function M.drawStops(api, im, dl, z, ox, oy, merc, north, west, south, east, f)
  local offer = shownPlan()
  if not offer then return end
  local look = api.mapLook and api.mapLook()
  if not look then return end
  P0, P1 = P0 or im.ImVec2(0, 0), P1 or im.ImVec2(0, 0)
  local lang = env.lang()
  local seen = {}
  for k, stop in ipairs(offer.stops) do
    if not seen[stop] then
      seen[stop] = true
      local x, y = merc(stop.lat, stop.lon, z)
      x, y = x * f + ox, y * f + oy
      local done = S.job and S.job.done[k]
      local r = 13
      P0.x, P0.y = x, y + 1.5
      im.ImDrawList_AddCircleFilled(dl, P0, r + 3, look.routeRim, 24)
      P0.y = y
      im.ImDrawList_AddCircleFilled(dl, P0, r + 2, look.pinRim, 24)
      im.ImDrawList_AddCircleFilled(dl, P0, r, (done or (S.job and k < S.job.k)) and (look.good or look.green) or look.dest, 24)
      local label = tostring(k)
      if offer.role == 'excursion' and k == #offer.stops then label = '1' end
      local tw = im.CalcTextSize(label).x
      P0.x, P0.y = x - tw / 2, y - 7
      im.ImDrawList_AddText1(dl, P0, look.destInk, label)
      local name = lang == 'en' and (stop.nameEn ~= '' and stop.nameEn or stop.name) or stop.name
      local nw = im.CalcTextSize(name).x
      P0.x, P0.y, P1.x, P1.y = x + r + 6, y - 11, x + r + 18 + nw, y + 11
      im.ImDrawList_AddRectFilled(dl, P0, P1, look.panelSoft, 6)
      P0.x, P0.y = x + r + 12, y - 7
      im.ImDrawList_AddText1(dl, P0, look.text, name)
    end
  end
end

-- a click on the map at lat, lon: an offer's stop there is looked at (true)
function M.pickAt(lat, lon, view)
  if S.job or not view then return false end
  local mpp = 156543.03 * math.cos(math.rad(lat)) / 2 ^ (view.zoom or 15)
  local reach = 16 * mpp
  for k, offer in ipairs(S.offers) do
    for _, stop in ipairs(offer.stops) do
      local dy = (stop.lat - lat) * 111320
      local dx = (stop.lon - lon) * 111320 * math.cos(math.rad(lat))
      if dx * dx + dy * dy <= reach * reach then S.k = k; return true end
    end
  end
  return false
end

-- the Missions tab of the atlas's card (worldmap.lua drawCardWindow)
local function minutes(s) return max(1, floor(s / 60 + .5)) end

local function roleLine(api, theme, role)
  local im = api.im
  local r = offers.ROLES[role]
  im.TextColored(theme.accent, (r and r.name[env.lang() == 'en' and 2 or 1] or role):upper())
end

-- a wide button; strong: in the theme's action colour (worldmap.lua's style)
local function bigButton(api, label, strong, style)
  local im = api.im
  local pushed = 0
  if strong and style then
    im.PushStyleColor2(im.Col_Button, style.action)
    im.PushStyleColor2(im.Col_ButtonHovered, style.action)
    im.PushStyleColor2(im.Col_Text, style.actionText)
    pushed = 3
  end
  local hit = im.Button(label, im.ImVec2(im.GetContentRegionAvailWidth(), 34))
  if pushed > 0 then im.PopStyleColor(pushed) end
  return hit
end

local function drawSummary(api, view, theme, style)
  local im = api.im
  local s = S.summary
  roleLine(api, theme, s.offer.role)
  im.SetWindowFontScale(1.3)
  im.TextUnformatted(L('Замовлення виконано', 'Order complete'))
  im.SetWindowFontScale(1)
  local title = offers.words(s.offer, env.lang())
  im.TextColored(theme.muted, title)
  im.Separator()
  im.TextUnformatted(string.format(L('Шлях: %.1f км · %d хв', 'Distance: %.1f km · %d min'), s.km, minutes(s.seconds)))
  if s.limit then
    im.TextColored(s.late and theme.warn or theme.green, s.late and L('Із запізненням', 'Late')
      or L('Вчасно', 'On time'))
  end
  im.TextUnformatted(string.format(L('Бали: %d', 'Points: %d'), s.points))
  if s.tip > 0 then im.TextColored(theme.green, string.format(L('Чайові: +%d', 'Tip: +%d'), s.tip))
  elseif (s.hard or 0) > 0 then im.TextColored(theme.muted, string.format(L('Різких моментів: %d — без чайових', 'Hard moments: %d — no tip'), s.hard)) end
  im.TextColored(theme.muted, string.format(L('Усього: %d %s, %d %s', 'In all: %d %s, %d %s'),
    S.totals.points, plural(S.totals.points, 'бал', 'бали', 'балів', 'point', 'points'),
    S.totals.done, plural(S.totals.done, 'замовлення', 'замовлення', 'замовлень', 'order', 'orders')))
  im.Separator()
  if bigButton(api, L('Наступне замовлення', 'Next order') .. '##mnext', true, style) then M.nextOrder() end
  if bigButton(api, L('Завершити зміну', 'End the shift') .. '##mend') then M.endShift() end
end

local function drawJob(api, view, theme)
  local im = api.im
  local job = S.job
  local offer = job.offer
  local title, text = offers.words(offer, env.lang())
  roleLine(api, theme, offer.role)
  im.SetWindowFontScale(1.3)
  im.TextUnformatted(title)
  im.SetWindowFontScale(1)
  im.TextWrapped(text)
  if offer.limit then
    local left = offer.limit - (S.now - job.started)
    im.TextColored(left < 0 and theme.warn or theme.accent, left >= 0
      and string.format(L('Лишилось %d:%02d', 'Time left %d:%02d'), floor(left / 60), floor(left % 60))
      or L('Час вийшов — бали зменшено', 'Out of time — fewer points'))
  end
  im.Separator()
  for k, stop in ipairs(offer.stops) do
    im.TextColored(job.done[k] and theme.green or (k == job.k and theme.accent or theme.muted), tostring(k))
    im.SameLine(28)
    local word = offers.stopWord(offer, k, env.lang())
    im.TextUnformatted(fitted(im, word .. ' · ' .. stopName(stop), im.GetContentRegionAvailWidth()))
  end
  local st = env.navigator.state()
  if st and st.state == 'route' and st.leftM then
    im.TextColored(theme.muted, string.format(L('До точки %s', 'To the stop %s'), api.distance(st.leftM)))
  end
  im.Separator()
  if im.Button(L('Показати на мапі', 'Show on the map') .. '##mfit') and view.onFit then view.onFit(nil, nil, 'plan') end
  im.SameLine()
  if im.Button(L('Скасувати місію', 'Cancel the job') .. '##mcancel') then M.cancel() end
end

function M.drawTab(api, view, theme, wm)
  if not env then return end
  local im = api.im
  S.lookedAt = S.now
  local style = wm and wm.state and wm.state.style
  if S.summary then return drawSummary(api, view, theme, style) end
  if S.job then return drawJob(api, view, theme) end
  if not S.shift then
    im.TextWrapped(L('Зміну завершено. Нові замовлення з’являться, коли почнете зміну.',
      'The shift is over. New orders come when you start a shift.'))
    if bigButton(api, L('Почати зміну', 'Start a shift') .. '##mstart') then M.startShift() end
    return
  end
  -- the roles as chips: all, or one
  local choice = wm and wm.choice or function(_, label) return im.Button(label) end
  local right = im.GetWindowPos().x + im.GetWindowContentRegionMax().x
  if choice(api, L('Усі', 'All') .. '##mrole', S.role == nil) then M.setRole(nil) end
  for _, name in ipairs(offers.ORDER) do
    local r = offers.ROLES[name]
    local label = r.name[env.lang() == 'en' and 2 or 1]
    local w = im.CalcTextSize(label).x + 18
    if im.GetItemRectMax().x + 4 + w <= right then im.SameLine(0, 4) end
    if choice(api, label .. '##mrole' .. name, S.role == name) then M.setRole(name) end
  end
  im.Separator()
  if S.cancelledAt and S.now - S.cancelledAt < 6 then im.TextColored(theme.muted, L('Місію скасовано.', 'Job cancelled.')) end
  local offer = S.offers[S.k]
  if not offer then
    if S.scan or not S.cands then im.TextColored(theme.muted, L('Шукаю замовлення поруч…', 'Looking for orders nearby…'))
    else
      im.TextWrapped(L('Поруч немає замовлень цієї ролі. Під’їдьте ближче до міста або виберіть іншу роль.',
        'No orders of this role nearby. Drive closer to a town or pick another role.'))
    end
    return
  end
  local title, text, hint = offers.words(offer, env.lang())
  roleLine(api, theme, offer.role)
  im.SetWindowFontScale(1.3)
  im.TextUnformatted(title)
  im.SetWindowFontScale(1)
  im.TextWrapped(text)
  im.TextColored(theme.muted, hint)
  -- the plan's length: as found, or in a straight line until it is
  if offer.route then
    im.TextUnformatted(string.format(L('%s · ≈ %d хв', '%s · ≈ %d min'), api.distance(offer.route.length),
      minutes(offer.route.time or 0)))
    if not offer.fitted and view.onFit then offer.fitted = true; view.onFit(nil, nil, 'plan') end
  elseif offer.failed then
    im.TextColored(theme.warn, L('Шляху немає — візьміть інше замовлення', 'No route — take another order'))
  else
    im.TextColored(theme.muted, string.format(L('Шукаю шлях… (%s по прямій)', 'Finding the route… (%s in a line)'),
      api.distance(offer.straight)))
  end
  if offer.limit then
    im.TextColored(theme.muted, string.format(L('Час: %d хв', 'Time: %d min'), minutes(offer.limit)))
  end
  im.Separator()
  local at = offer.route and offer.route.stopsAt
  for k, stop in ipairs(offer.stops) do
    local d = at and at[k] and api.distance(at[k] - (k > 1 and at[k - 1] or 0))
    local dw = d and im.CalcTextSize(d).x + 12 or 0
    im.TextColored(theme.accent, tostring(k))
    im.SameLine(28)
    im.TextUnformatted(fitted(im, stopName(stop), im.GetContentRegionAvailWidth() - dw))
    if d then
      im.SameLine(im.GetWindowWidth() - dw - 10)
      im.TextColored(theme.muted, d)
    end
  end
  im.Separator()
  if S.accepting == offer then
    im.TextColored(theme.muted, L('Будую маршрут…', 'Finding the route…'))
  elseif bigButton(api, L('Прийняти місію', 'Accept the job') .. '##maccept', true, style) and not offer.failed then
    M.accept(offer)
  end
  if S.acceptFailed then im.TextColored(theme.warn, L('Маршрут не знайдено — GPS лишився як був', 'No route found — the GPS stays as it was')) end
  -- the pager: back, k of n, on
  local n = #S.offers
  local label = string.format(L('%d / %d місій', '%d / %d jobs'), S.k, n)
  local width = im.GetContentRegionAvailWidth()
  if im.Button('‹##mprev', im.ImVec2(30, 0)) and n > 0 then S.k = (S.k - 2) % n + 1 end
  im.SameLine((width - im.CalcTextSize(label).x) / 2 + 8)
  im.TextColored(theme.muted, label)
  im.SameLine(width - 22)
  if im.Button('›##mnextoffer', im.ImVec2(30, 0)) and n > 0 then S.k = S.k % n + 1 end
end

-- other mods (api.lua) and tests: an offer of `role` through the points of the packs whose keys
-- (catalog id ':' line, as scanned) or OSM ids are given, looked at in the tab
function M.offerAt(role, ids)
  if not (env and offers.ROLES[role] and S.cands) then return nil end
  local stops = {}
  for k, id in ipairs(ids) do
    for _, c in ipairs(S.cands) do
      if c.key == id or M.osmOf(c) == id then stops[k] = c; break end
    end
    if not stops[k] then return nil end
  end
  if offers.ROLES[role].back then stops[#stops + 1] = stops[1] end
  local car = env.car()
  local offer = offers.offer(role, stops, car or stops[1])
  table.insert(S.offers, 1, offer)
  S.k = 1
  return offer
end

-- a point's OSM id ('n123', 'w45') from its poi_tags.tsv line, or nil
function M.osmOf(c)
  if c.osm ~= nil then return c.osm or nil end
  local e = c.e
  if e and e.tags and e.tagOff then
    local at = e.tagOff[c.i]
    local text = e.tags
    if text:sub(at, at + 3) == 'osm=' then
      local stop = text:find('[\t\n]', at)
      c.osm = text:sub(at + 4, (stop or #text + 1) - 1)
      return c.osm
    end
  end
  c.osm = false
  return nil
end

return M
