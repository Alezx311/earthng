-- The panel in the corner while driving (docs/MAP.md «Мінікарта»): EarthNG's own map in the place
-- of the game's minimap, in the theme of the maps (maptheme.lua). A rectangle about 300 x 205
-- logical px where the game's Navigation app stands (bottom left in the default layout):
--
--   banner   the top 44-46 px while a route runs: the manoeuvre, the metres to it in large type,
--            the street in at most two lines; searching, no road and arrival say so in words. In
--            free driving there is no banner and the map takes the whole panel;
--   map      the roads round the car from the tiles' navigation segments (S.nav, world frame),
--            heading up, the car at the bottom centre, two thirds down the field; the route ahead
--            on a dark rim; the target's zone and an edge pointer when it is off the field;
--            north in a corner;
--   chip     bottom left: the metres to the current target and the job's mark (missions.lua).
--
-- The game's app is not replaced or edited: its rectangle is read where the app hands it to its
-- own Lua (ui_apps_minimap_minimap.setDrawTransform, wrapped here) and the app is hidden through
-- its own switch (ui_apps_minimap_additionalInfo.setVisible). The game's option minimapMode is
-- never written. 'stock' (the option earthngMinimap) puts the game's app back as it was; leaving
-- the level and unloading put the wrap back. One set of ImVec2 for the session; every frame draws
-- from arrays the steps fill (no table, no string unless a number shown changed).
local M = {}
local floor, max, min, abs, sqrt, atan2, cos, sin, pi = math.floor, math.max, math.min, math.abs, math.sqrt, math.atan2, math.cos, math.sin, math.pi

M.mode = 'styled'        -- or 'stock' (option earthngMinimap)
M.W, M.H = 300, 205      -- logical px; the height follows the width
M.BANNER = 45            -- logical px
M.BASE = .5              -- m a logical px at zoom x1 (the game shows 200 m across its 400 px)
M.REFRESH, M.MOVED = .3, 25  -- s, m: the road list is taken again after either

local rect = {x = 0, y = 0, w = 0, h = 0, known = false}   -- the app's rectangle, fractions of the screen
local wrap = {}          -- {module, original, wrapper}
local on = false

local function minimapModule() return rawget(_G, 'ui_apps_minimap_minimap') end
local function infoModule() return rawget(_G, 'ui_apps_minimap_additionalInfo') end

local function record(x, y, w, h)
  if type(x) ~= 'number' or type(w) ~= 'number' or w <= 0 or h <= 0 then return end
  rect.x, rect.y, rect.w, rect.h, rect.known = x, y, w, h, true
  rawset(_G, 'e2r_navpanelRect', {x, y, w, h})   -- (a Lua reload keeps it: the hidden app will not send it again)
end

-- the stock app hidden through its own switch (its Vue box goes with it), or shown again
local function stockVisible(visible)
  local info = infoModule()
  if info and info.setVisible then pcall(info.setVisible, visible) end
  if not visible then
    local mm = minimapModule()
    if mm and mm.hide then pcall(mm.hide) end
  end
end

-- the app's rectangle as the game has it now (the upvalue drawTransform of setDrawTransform)
local function readTransform(fn)
  if not (debug and debug.getupvalue) or type(fn) ~= 'function' then return end
  for i = 1, 40 do
    local name, value = debug.getupvalue(fn, i)
    if not name then return end
    if name == 'drawTransform' and type(value) == 'table' then
      if (value[3] or 0) > 0 then record(value[1], value[2], value[3], value[4]) end
      return
    end
  end
end

-- the wrap on (again, when the game reloaded its module); styled: the app hidden
function M.install()
  on = true
  local saved = rawget(_G, 'e2r_navpanelRect')
  if not rect.known and type(saved) == 'table' then
    local r = saved
    record(r[1], r[2], r[3], r[4])
  end
  local mm = minimapModule()
  if type(mm) == 'table' and type(mm.setDrawTransform) == 'function' and mm.setDrawTransform ~= wrap.wrapper then
    readTransform(mm.setDrawTransform)
    local original = mm.setDrawTransform
    local function wrapper(x, y, w, h, ...)
      record(x, y, w, h)
      if on and M.mode == 'styled' then
        stockVisible(false)
        return
      end
      return original(x, y, w, h, ...)
    end
    wrap = {module = mm, original = original, wrapper = wrapper}
    mm.setDrawTransform = wrapper
  elseif not rect.known and wrap.original then
    readTransform(wrap.original)
  end
  -- Hidden only once its place is known: until then the app stays (it sends its rectangle when it
  -- shows; an app taken off the layout never does, and then neither panel is drawn).
  if M.mode == 'styled' then stockVisible(not rect.known) end
end

-- the game's app as it was: the wrap off, the app shown (leaving the level, unloading, 'stock')
function M.restore()
  on = false
  local mm = wrap.module
  if mm and mm.setDrawTransform == wrap.wrapper then mm.setDrawTransform = wrap.original end
  wrap = {}
  stockVisible(true)
end

function M.setMode(mode)
  mode = mode == 'stock' and 'stock' or 'styled'
  if mode == M.mode then return end
  M.mode = mode
  if mode == 'stock' then
    stockVisible(true)
  elseif on then
    stockVisible(not rect.known)
  end
end

function M.rect() return rect end

-- --- the roads round the car --------------------------------------------------------------------
-- A segment's class by its speed and half width (S.nav: {id, a, b, lanes, speed m/s, radius,
-- drive, x, y, z, ...}): 3 a highway, 2 an avenue, 1 a street.
local function classOf(s)
  local speed, radius = s[5] or 0, s[6] or 3
  if speed >= 22 or radius >= 8 then return 3 end
  if speed >= 16 or radius >= 5 or #(s[4] or '') >= 4 then return 2 end
  return 1
end
M.classOf = classOf

local near, nearN, nearClass = {}, 0, {}
local listAt, listX, listY, listVersion = -math.huge, 0, 0, nil
local function refreshRoads(nav, cx, cy, reach, now, version)
  if now - listAt < M.REFRESH and (cx - listX) ^ 2 + (cy - listY) ^ 2 < M.MOVED * M.MOVED and version == listVersion then return end
  listAt, listX, listY, listVersion = now, cx, cy, version
  nearN = 0
  if not nav then return end
  for _, seg in pairs(nav) do
    local b = seg.box
    if b and b[1] - reach <= cx and b[3] + reach >= cx and b[2] - reach <= cy and b[4] + reach >= cy then
      nearN = nearN + 1
      near[nearN], nearClass[nearN] = seg.s, classOf(seg.s)
    end
  end
  for k = nearN + 1, #near do near[k] = nil end
end

-- --- drawing ------------------------------------------------------------------------------------
local v        -- ImVec2s and flags, made once
local function vecs(im)
  if v then return v end
  v = {a = im.ImVec2(0, 0), b = im.ImVec2(0, 0), c = im.ImVec2(0, 0), d = im.ImVec2(0, 0), pos = im.ImVec2(0, 0),
    size = im.ImVec2(0, 0), zero = im.ImVec2(0, 0), lo = im.ImVec2(0, 0), hi = im.ImVec2(0, 0),
    flags = im.WindowFlags_NoDecoration + im.WindowFlags_NoInputs + im.WindowFlags_NoNav + im.WindowFlags_NoSavedSettings
      + im.WindowFlags_NoFocusOnAppearing + im.WindowFlags_NoBringToFrontOnFocus + im.WindowFlags_NoBackground
      + (im.WindowFlags_NoDocking or 0)}
  return v
end

-- the car's frame: heading eased (the body sways), the scale eased by speed
local view = {heading = nil, mpp = nil, fx = 0, fy = 1, rx = 1, ry = 0, cx = 0, cy = 0, sx = 0, sy = 0}
local function toScreen(x, y)
  local dx, dy = x - view.cx, y - view.cy
  return view.sx + (dx * view.rx + dy * view.ry) / view.mpp, view.sy - (dx * view.fx + dy * view.fy) / view.mpp
end
M.toScreen = toScreen

-- texts that change only when their number does: kept by key
local texts = {}
local function cachedText(key, value, make)
  local t = texts[key]
  if t and t.value == value then return t.text end
  t = t or {}
  t.value, t.text = value, make(value)
  texts[key] = t
  return t.text
end

local function metresText(m, L)
  if m < 1000 then
    local r = m < 100 and floor(m / 5 + .5) * 5 or floor(m / 10 + .5) * 10
    return r, function(x) return string.format(L('%d м', '%d m'), x) end
  end
  local r = floor(m / 100 + .5) / 10
  return r, function(x) return string.format(L('%.1f км', '%.1f km'), x) end
end

-- Text at a size: the window's font scaled (the game's GetFont binding cannot be called, so no
-- AddText2); base is the font's own size at scale 1.
local base = 13
local function sized(im, size) im.SetWindowFontScale(size / base) end
local function textAt(im, dl, size, x, y, colour, str)
  sized(im, size)
  v.pos.x, v.pos.y = x, y
  im.ImDrawList_AddText1(dl, v.pos, colour, str)
end
local function widthOf(im, size, str)
  sized(im, size)
  return im.CalcTextSize(str).x
end

-- the street in at most two lines of width w at size, cut with … when longer (kept per text)
local wrapped, wrappedN = {}, 0
local function twoLines(im, text, size, w)
  local key = text .. '|' .. floor(w) .. '|' .. floor(size)
  local hit = wrapped[key]
  if hit then return hit[1], hit[2] end
  local words = {}
  for word in text:gmatch('%S+') do words[#words + 1] = word end
  local lines, line = {}, ''
  local k = 1
  while k <= #words and #lines < 2 do
    local try = line == '' and words[k] or (line .. ' ' .. words[k])
    if widthOf(im, size, try) <= w or line == '' then
      line, k = try, k + 1
    else
      lines[#lines + 1], line = line, ''
    end
  end
  if #lines < 2 and line ~= '' then lines[#lines + 1], line = line, '' end
  if k <= #words then   -- more words than two lines: the second ends with …
    local last = lines[2] or ''
    while last ~= '' and widthOf(im, size, last .. '…') > w do last = last:gsub('%s*%S+$', '') end
    lines[2] = last .. '…'
  end
  if wrappedN > 200 then wrapped, wrappedN = {}, 0 end
  wrapped[key], wrappedN = {lines[1] or '', lines[2]}, wrappedN + 1
  return lines[1] or '', lines[2]
end

-- a manoeuvre's mark in a box of size s at (x, y): a bent arrow, a ring, a U, a flag
local function turnIcon(im, dl, kind, x, y, s, colour)
  local a, b, c, d = v.a, v.b, v.c, v.d
  local w = s * .13
  local function line(x1, y1, x2, y2) a.x, a.y, b.x, b.y = x1, y1, x2, y2; im.ImDrawList_AddLine(dl, a, b, colour, w) end
  local function head(tx, ty, ux, uy)   -- a head at (tx, ty) pointing along (ux, uy)
    local px, py = -uy, ux
    local h = s * .26
    a.x, a.y = tx + ux * h * .55, ty + uy * h * .55
    b.x, b.y = tx - ux * h * .45 + px * h * .7, ty - uy * h * .45 + py * h * .7
    c.x, c.y = tx - ux * h * .45 - px * h * .7, ty - uy * h * .45 - py * h * .7
    im.ImDrawList_AddTriangleFilled(dl, a, b, c, colour)
  end
  local mx, bottom, top = x + s / 2, y + s * .92, y + s * .1
  if kind == 'straight' then
    line(mx, bottom, mx, top + s * .2)
    head(mx, top + s * .14, 0, -1)
  elseif kind == 'left' or kind == 'right' or kind == 'sharpLeft' or kind == 'sharpRight' then
    local dir = (kind == 'left' or kind == 'sharpLeft') and -1 or 1
    local knee = y + s * .5
    line(mx, bottom, mx, knee)
    if kind == 'sharpLeft' or kind == 'sharpRight' then
      local ex, ey = mx + dir * s * .34, knee + s * .3
      line(mx, knee, ex, ey)
      head(ex, ey, dir * .75, .66)
    else
      local ex = mx + dir * s * .34
      line(mx, knee, ex, knee)
      head(ex + dir * s * .04, knee, dir, 0)
    end
  elseif kind == 'uturn' then
    local r = s * .2
    line(mx + r, bottom, mx + r, y + s * .42)
    a.x, a.y = mx, y + s * .42
    im.ImDrawList_PathArcTo(dl, a, r, 0, -pi, 12)
    im.ImDrawList_PathStroke(dl, colour, 0, w)
    line(mx - r, y + s * .42, mx - r, y + s * .62)
    head(mx - r, y + s * .68, 0, 1)
  elseif kind == 'ring' then
    a.x, a.y = mx, y + s * .42
    im.ImDrawList_AddCircle(dl, a, s * .2, colour, 16, w)
    line(mx, bottom, mx, y + s * .62)
    line(mx + s * .14, y + s * .28, mx + s * .32, y + s * .12)
    head(mx + s * .36, y + s * .09, .75, -.66)
  elseif kind == 'arrive' or kind == 'stop' or kind == 'arrived' then
    line(mx - s * .18, bottom, mx - s * .18, top)
    a.x, a.y, b.x, b.y, c.x, c.y = mx - s * .18, top, mx + s * .3, top + s * .17, mx - s * .18, top + s * .34
    im.ImDrawList_AddTriangleFilled(dl, a, b, c, colour)
  else   -- searching and the rest: three dots
    for k = -1, 1 do
      a.x, a.y = mx + k * s * .26, y + s * .5
      im.ImDrawList_AddCircleFilled(dl, a, s * .07, colour, 8)
    end
  end
end
M.turnIcon = turnIcon

-- a job's mark in a box of size s: drawn shapes, no font glyph needed
local function jobIcon(im, dl, role, x, y, s, colour, ink)
  local a, b = v.a, v.b
  a.x, a.y, b.x, b.y = x, y, x + s, y + s
  im.ImDrawList_AddRectFilled(dl, a, b, colour, s * .25)
  local cx, cy = x + s / 2, y + s / 2
  if role == 'taxi' then
    a.x, a.y, b.x, b.y = x + s * .18, y + s * .44, x + s * .82, y + s * .7
    im.ImDrawList_AddRectFilled(dl, a, b, ink, s * .08)
    a.x, a.y, b.x, b.y = x + s * .3, y + s * .28, x + s * .7, y + s * .46
    im.ImDrawList_AddRectFilled(dl, a, b, ink, s * .06)
  elseif role == 'courier' or role == 'food' then
    a.x, a.y, b.x, b.y = x + s * .24, y + s * .3, x + s * .76, y + s * .74
    im.ImDrawList_AddRect(dl, a, b, ink, s * .05, 0, s * .09)
    a.x, a.y, b.x, b.y = cx, y + s * .3, cx, y + s * .74
    im.ImDrawList_AddLine(dl, a, b, ink, s * .08)
  elseif role == 'ambulance' then
    a.x, a.y, b.x, b.y = cx - s * .1, y + s * .2, cx + s * .1, y + s * .8
    im.ImDrawList_AddRectFilled(dl, a, b, ink)
    a.x, a.y, b.x, b.y = x + s * .2, cy - s * .1, x + s * .8, cy + s * .1
    im.ImDrawList_AddRectFilled(dl, a, b, ink)
  elseif role == 'patrol' then
    a.x, a.y = cx, cy
    im.ImDrawList_AddCircle(dl, a, s * .28, ink, 12, s * .09)
    im.ImDrawList_AddCircleFilled(dl, a, s * .1, ink, 8)
  else   -- excursion and the rest: a pin
    a.x, a.y = cx, y + s * .42
    im.ImDrawList_AddCircleFilled(dl, a, s * .2, ink, 12)
    a.x, a.y, b.x, b.y = cx - s * .14, y + s * .5, cx + s * .14, y + s * .5
    v.c.x, v.c.y = cx, y + s * .82
    im.ImDrawList_AddTriangleFilled(dl, a, b, v.c, ink)
  end
end
M.jobIcon = jobIcon

-- what to draw: env = {im, col, L, car = {x, y, fx, fy, speed}, nav = S.nav, navVersion, now,
-- zoom, route = navigator.routePoints(), state = navigator.state(), mission = missions.hud() or nil}
local inner
function M.draw(env, theme)
  if M.mode ~= 'styled' or not rect.known then return false end
  local im = env.im
  local vp = im.GetMainViewport()
  if not vp then return false end
  vecs(im)
  im.PushStyleVar2(im.StyleVar_WindowPadding, v.zero)
  im.PushStyleVar1(im.StyleVar_WindowBorderSize, 0)
  -- the window: no inputs, no background, only for its draw list in the main viewport; End and
  -- the style's pops come whatever the drawing did
  local ok, err = pcall(inner, env, theme, im, vp)
  im.SetWindowFontScale(1)
  im.End()
  im.PopStyleVar(2)
  if not ok then error(err, 0) end
  return true
end

inner = function(env, theme, im, vp)
  local c = theme
  local L = env.L
  -- the rectangle: the app's left and bottom, its width (at least the panel's), the panel's height
  local W, H = vp.Size.x, vp.Size.y
  local k = max(.7, min(2.2, rect.w * W / M.W))
  local pw = M.W * k
  local ph = M.H * k
  local px = vp.Pos.x + max(4, min(W - pw - 4, rect.x * W))
  local bottom = vp.Pos.y + min(H - 4, (rect.y + rect.h) * H)
  local py = max(vp.Pos.y + 4, bottom - ph)
  local radius = 10 * k
  -- the window: no inputs, no background, only for its draw list in the main viewport
  -- (the window reaches over the panel too: a job's summary is drawn there; it takes no input)
  local over = 72 * k
  v.pos.x, v.pos.y, v.size.x, v.size.y = px, py - over, pw + 4 * k, ph + over + 4 * k
  if im.SetNextWindowViewport then im.SetNextWindowViewport(vp.ID) end
  im.SetNextWindowPos(v.pos, im.Cond_Always, v.zero)
  im.SetNextWindowSize(v.size, im.Cond_Always)
  im.Begin('EarthNG##navpanel', nil, v.flags)
  local dl = im.GetWindowDrawList()
  im.SetWindowFontScale(1)
  base = im.GetFontSize() or 13
  local st = env.state
  local routing = (st and st.state ~= 'none') or (env.mission and env.mission.words ~= nil)
  local banner = routing and M.BANNER * k or 0
  -- the panel: a shadow, the land, the frame
  v.lo.x, v.lo.y, v.hi.x, v.hi.y = px + 2 * k, py + 3 * k, px + pw + 2 * k, py + ph + 3 * k
  im.ImDrawList_AddRectFilled(dl, v.lo, v.hi, c.shadow, radius)
  v.lo.x, v.lo.y, v.hi.x, v.hi.y = px, py, px + pw, py + ph
  im.ImDrawList_AddRectFilled(dl, v.lo, v.hi, c.land, radius)
  -- the field below the banner, clipped
  local fx0, fy0, fx1, fy1 = px, py + banner, px + pw, py + ph
  v.lo.x, v.lo.y, v.hi.x, v.hi.y = fx0, fy0, fx1, fy1
  im.ImDrawList_PushClipRect(dl, v.lo, v.hi, true)
  local car = env.car
  if car then
    -- heading up, eased; the scale by the option and by speed
    local h = atan2(car.fx, car.fy)
    if not view.heading then view.heading = h end
    local d = (h - view.heading + pi) % (2 * pi) - pi
    view.heading = view.heading + d * min(1, (env.dt or .016) * 6)
    local hx, hy = sin(view.heading), cos(view.heading)
    view.fx, view.fy, view.rx, view.ry = hx, hy, hy, -hx
    local target = M.BASE * (env.zoom or 3) * (1 + min(car.speed or 0, 30) / 30 * .6) / k
    view.mpp = view.mpp and view.mpp + (target - view.mpp) * min(1, (env.dt or .016) * 2) or target
    view.cx, view.cy = car.x, car.y
    view.sx, view.sy = (fx0 + fx1) / 2, fy0 + (fy1 - fy0) * 2 / 3
    local reach = sqrt(pw * pw + ph * ph) * view.mpp * .75
    refreshRoads(env.nav, car.x, car.y, reach, env.now or 0, env.navVersion)
    -- the roads: all the rims, then the bodies by class, lightest first; as wide as the road is
    -- at this scale, no thinner than the theme's width for the class
    local lineTo, stroke = im.ImDrawList_PathLineTo, im.ImDrawList_PathStroke
    local minW = {c.streetW * k, c.avenueW * k, c.highwayW * k}
    local colours = {c.street, c.avenue, c.highway}
    local rimW = c.roadRimW * k * 2
    for pass = 0, 3 do
      for i = 1, nearN do
        local cls = nearClass[i]
        if pass == 0 or cls == pass then
          local s = near[i]
          local w = min(14 * k, max(minW[cls], (s[6] or 3) * 1.6 / view.mpp))
          for j = 8, #s - 2, 3 do
            v.a.x, v.a.y = toScreen(s[j], s[j + 1])
            lineTo(dl, v.a)
          end
          if pass == 0 then stroke(dl, c.rim, 0, w + rimW)
          else stroke(dl, colours[cls], 0, w) end
        end
      end
    end
    -- the route ahead: from the car's piece on, as far as the field reaches
    local pts = env.route
    if pts and st and st.state == 'route' then
      local first = max(1, (st.seg or 1))
      local reach2 = reach * reach * 1.2
      for pass = 1, 2 do
        v.a.x, v.a.y = toScreen(car.x, car.y)
        local nearest = 2 * first - 1
        v.a.x, v.a.y = toScreen(pts[nearest + 2] or pts[nearest], pts[nearest + 3] or pts[nearest + 1])
        lineTo(dl, v.a)
        for j = nearest + 2, #pts - 1, 2 do
          local x, y = pts[j], pts[j + 1]
          v.a.x, v.a.y = toScreen(x, y)
          lineTo(dl, v.a)
          if (x - car.x) ^ 2 + (y - car.y) ^ 2 > reach2 then break end
        end
        if pass == 1 then stroke(dl, c.routeRim, 0, c.routeRimW * k) else stroke(dl, c.route, 0, c.routeW * k) end
      end
    end
    -- the job's zone and the target (or the destination)
    local mission = env.mission
    local tgt = mission and mission.target or (st and st.state ~= 'none' and st.dest) or nil
    if tgt and tgt.x then
      local tx, ty = toScreen(tgt.x, tgt.y)
      local inside = tx > fx0 + 6 * k and tx < fx1 - 6 * k and ty > fy0 + 6 * k and ty < fy1 - 6 * k
      if inside then
        if mission and mission.zoneR then
          v.a.x, v.a.y = tx, ty
          local r = max(5 * k, mission.zoneR / view.mpp)
          im.ImDrawList_AddCircleFilled(dl, v.a, r, c.routeGlow, 32)
          im.ImDrawList_AddCircle(dl, v.a, r, c.route, 32, 1.5 * k)
          if (mission.progress or 0) > 0 then
            im.ImDrawList_PathArcTo(dl, v.a, r + 3 * k, -pi / 2, -pi / 2 + 2 * pi * min(1, mission.progress), 32)
            im.ImDrawList_PathStroke(dl, c.car, 0, 3 * k)
          end
        end
        v.a.x, v.a.y = tx, ty
        im.ImDrawList_AddCircleFilled(dl, v.a, 6.5 * k, c.routeRim, 16)
        im.ImDrawList_AddCircleFilled(dl, v.a, 4.5 * k, c.dest, 16)
      else
        -- the pointer on the field's edge, towards the target
        local dx, dy = tx - view.sx, ty - view.sy
        local len = sqrt(dx * dx + dy * dy)
        if len > 0 then
          local ux, uy = dx / len, dy / len
          local m = 12 * k
          local t = math.huge
          if ux > 0 then t = min(t, (fx1 - m - view.sx) / ux) elseif ux < 0 then t = min(t, (fx0 + m - view.sx) / ux) end
          if uy > 0 then t = min(t, (fy1 - m - view.sy) / uy) elseif uy < 0 then t = min(t, (fy0 + m - view.sy) / uy) end
          local ex, ey = view.sx + ux * t, view.sy + uy * t
          local s = 9 * k
          v.a.x, v.a.y = ex + ux * s, ey + uy * s
          v.b.x, v.b.y = ex - ux * s * .6 - uy * s * .8, ey - uy * s * .6 + ux * s * .8
          v.c.x, v.c.y = ex - ux * s * .6 + uy * s * .8, ey - uy * s * .6 - ux * s * .8
          im.ImDrawList_AddTriangleFilled(dl, v.a, v.b, v.c, c.routeRim)
          v.a.x, v.a.y = ex + ux * s * .7, ey + uy * s * .7
          v.b.x, v.b.y = ex - ux * s * .4 - uy * s * .55, ey - uy * s * .4 + ux * s * .55
          v.c.x, v.c.y = ex - ux * s * .4 + uy * s * .55, ey - uy * s * .4 - ux * s * .55
          im.ImDrawList_AddTriangleFilled(dl, v.a, v.b, v.c, c.dest)
        end
      end
    end
    -- the car: an arrow with a white edge
    local s = 9 * k
    v.a.x, v.a.y = view.sx, view.sy - s * 1.25
    v.b.x, v.b.y = view.sx - s * .85, view.sy + s * .85
    v.c.x, v.c.y = view.sx, view.sy + s * .35
    v.d.x, v.d.y = view.sx + s * .85, view.sy + s * .85
    v.pos.x, v.pos.y = view.sx, view.sy
    im.ImDrawList_AddCircleFilled(dl, v.pos, s * 2, c.carGlow, 24)
    im.ImDrawList_AddQuadFilled(dl, v.a, v.b, v.c, v.d, c.car)
    im.ImDrawList_AddQuad(dl, v.a, v.b, v.c, v.d, c.carRim, 1.6 * k)
    -- north, in the field's top right corner
    local nx, ny = fx1 - 17 * k, fy0 + 17 * k
    v.a.x, v.a.y = nx, ny
    im.ImDrawList_AddCircleFilled(dl, v.a, 12 * k, c.panelSoft, 20)
    im.ImDrawList_AddCircle(dl, v.a, 12 * k, c.rule, 20, 1)
    local ux, uy = view.ry, -view.fy        -- north (world +y) on the screen
    v.b.x, v.b.y = nx + ux * 11 * k, ny + uy * 11 * k
    v.c.x, v.c.y = nx + ux * 5 * k - uy * 3.5 * k, ny + uy * 5 * k + ux * 3.5 * k
    v.d.x, v.d.y = nx + ux * 5 * k + uy * 3.5 * k, ny + uy * 5 * k - ux * 3.5 * k
    im.ImDrawList_AddTriangleFilled(dl, v.b, v.c, v.d, c.accent)
    local size = 10 * k
    textAt(im, dl, size, nx - ux * 5 * k - size * .3, ny - uy * 5 * k - size * .5, c.text, 'N')
  end
  im.ImDrawList_PopClipRect(dl)
  -- the banner
  if banner > 0 then
    v.lo.x, v.lo.y, v.hi.x, v.hi.y = px, py, px + pw, py + banner
    im.ImDrawList_AddRectFilled(dl, v.lo, v.hi, c.banner, radius, im.ImDrawFlags_RoundCornersTop or 0)
    local pad = 8 * k
    local iconS = banner - 2 * pad
    local big, small = 27 * k, 14 * k
    local x = px + pad
    local state = st and st.state or 'none'
    local mission = env.mission
    if mission and mission.words then
      -- a job's stop: what to do there instead of the turn
      turnIcon(im, dl, 'arrived', x, py + pad, iconS, c.bannerIcon)
      x = x + iconS + pad
      textAt(im, dl, small * 1.2, x, py + (banner - small * 1.2) / 2, c.bannerText, mission.words)
    elseif state == 'route' and st.turnM then
      turnIcon(im, dl, st.turn, x, py + pad, iconS, c.bannerIcon)
      x = x + iconS + pad
      local value, make = metresText(st.turnM, L)
      local text = cachedText('turn' .. (env.lang or ''), value, make)
      textAt(im, dl, big, x, py + (banner - big) / 2 - 1 * k, c.bannerText, text)
      x = x + widthOf(im, big, text) + pad
      -- the divider and the street, two lines at most
      v.a.x, v.a.y, v.b.x, v.b.y = x, py + pad, x, py + banner - pad
      im.ImDrawList_AddLine(dl, v.a, v.b, c.bannerMuted, 1)
      x = x + pad
      local street = st.street or st.ref
      if st.turn == 'arrive' then street = mission and mission.targetName or L('Ціль', 'Destination')
      elseif st.turn == 'stop' then street = L('Зупинка', 'The stop') end
      if street then
        local w = px + pw - pad - x
        local one, two = twoLines(im, street, small, w)
        local lh = small * 1.15
        local top = py + (banner - (two and 2 * lh or lh)) / 2
        textAt(im, dl, small, x, top, c.bannerText, one)
        if two then textAt(im, dl, small, x, top + lh, c.bannerText, two) end
      end
    else
      local words
      if state == 'searching' then words = L('Будую маршрут…', 'Finding the route…')
      elseif state == 'rerouting' then words = L('Перебудовую маршрут…', 'Finding a new route…')
      elseif state == 'arrived' then words = L('Ви на місці', 'You have arrived')
      elseif state == 'nograph' then words = L('Немає графа доріг тут', 'No road graph here')
      elseif state == 'far' then words = L('Ціль далеко від доріг', 'Far from the roads')
      elseif state == 'noroad' or state == 'noroute' then words = L('Маршруту немає', 'No route')
      elseif state == 'error' then words = L('Помилка маршруту', 'Route error') end
      turnIcon(im, dl, state == 'arrived' and 'arrived' or 'wait', x, py + pad, iconS, c.bannerIcon)
      x = x + iconS + pad
      if words then textAt(im, dl, small * 1.2, x, py + (banner - small * 1.2) / 2, c.bannerText, words) end
    end
  end
  -- the chip: the metres to the current target and the job's mark
  local mission = env.mission
  local chipM = mission and mission.targetM or (st and st.state == 'route' and st.targetM) or nil
  if chipM then
    local value, make = metresText(chipM, L)
    local text = cachedText('chip' .. (env.lang or ''), value, make)
    local size = 13 * k
    local tw = widthOf(im, size, text)
    local icon = mission and 16 * k or 0
    local cw, chh = 8 * k + icon + (icon > 0 and 5 * k or 0) + tw + 9 * k, 24 * k
    local cx0, cy0 = px + 7 * k, py + ph - chh - 7 * k
    v.lo.x, v.lo.y, v.hi.x, v.hi.y = cx0, cy0, cx0 + cw, cy0 + chh
    im.ImDrawList_AddRectFilled(dl, v.lo, v.hi, c.panelSoft, 6 * k)
    im.ImDrawList_AddRect(dl, v.lo, v.hi, c.rule, 6 * k, 0, 1)
    local x = cx0 + 6 * k
    if icon > 0 then
      jobIcon(im, dl, mission.role, x, cy0 + (chh - icon) / 2, icon, c.action, c.actionText)
      x = x + icon + 5 * k
    end
    textAt(im, dl, size, x, cy0 + (chh - size) / 2, c.text, text)
  end
  -- the frame over it all
  v.lo.x, v.lo.y, v.hi.x, v.hi.y = px, py, px + pw, py + ph
  im.ImDrawList_AddRect(dl, v.lo, v.hi, c.rule, radius, 0, 1.2)
  -- a finished job's summary for a while, over the panel (missions.lua hud().toast)
  if mission and mission.toast then
    local th = 58 * k
    v.lo.x, v.lo.y, v.hi.x, v.hi.y = px, py - th - 8 * k, px + pw, py - 8 * k
    im.ImDrawList_AddRectFilled(dl, v.lo, v.hi, c.panel, radius)
    im.ImDrawList_AddRect(dl, v.lo, v.hi, c.accent, radius, 0, 1.2)
    local icon = 18 * k
    jobIcon(im, dl, mission.role, px + 10 * k, v.lo.y + (th - icon) / 2, icon, c.action, c.actionText)
    textAt(im, dl, 22 * k, px + 38 * k, v.lo.y + 6 * k, c.text, mission.toast)
    if mission.toastKey then textAt(im, dl, 16 * k, px + 38 * k, v.lo.y + 33 * k, c.muted, mission.toastKey) end
  end
end

return M
