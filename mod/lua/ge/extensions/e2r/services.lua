-- What a driver does at a mapped place: fill the tank at a fuel station, charge at a charging
-- station, repair the car and change its parts at a car repair or a tyre shop.
--
-- The game's own freeroam does this at the pumps and garages its levels list in files it reads
-- once a level; EarthNG's places come with the tiles, so this is a layer of its own over the
-- same engine calls. The places are the streamed tiles' records (generator.lua: a record's
-- `service` is 'fuel', 'charge' or 'repair'). Stop within reach of one and the game's own prompt
-- card comes up with its buttons (the key of 'gameplay_interact', Shift+E, or a click); drive off
-- and it goes. Free mode: no money, no opening hours.
--
-- world.lua steps it four times a second while driving (M.step) and passes on the UI's play
-- state. Off: the option 'services', or E2R_SERVICES = false in the game's console.
local M = {}

-- m from a place's point within which its action is offered
M.RANGE = {fuel = 32, charge = 16, repair = 30}
-- m/s: the card comes up when the car stands (the game's own markers take a car under 1 km/h as
-- parked and close every prompt as it passes 3 km/h)
M.STOP, M.GO = .25, .85
M.DELAY = .35      -- s after the stop: the game's own marker step has closed its prompts by then
M.ICON = {fuel = 'fuelPump', charge = 'fuelPump', repair = 'garage01'}

function M.new()
  return {}
end

function M.enabled()
  return rawget(_G, 'E2R_SERVICES') ~= false
end

-- What a tile's record offers: 'fuel', 'charge', 'repair' or nil.
function M.kindOf(rec)
  return rec.service or (rec.kind == 'fuel' and 'fuel') or nil
end

-- The nearest place with an action within its reach of (x, y): record, kind, distance.
function M.nearest(tiles, x, y)
  local best, bestKind, bestD
  for _, tile in pairs(tiles or {}) do
    local list = tile.brandPOIs
    if list then
      for i = 1, #list do
        local rec = list[i]
        local kind = M.kindOf(rec)
        local reach = kind and M.RANGE[kind]
        if reach then
          local d2 = (rec.x - x) ^ 2 + (rec.y - y) ^ 2
          if d2 <= reach * reach and (not bestD or d2 < bestD) then best, bestKind, bestD = rec, kind, d2 end
        end
      end
    end
  end
  return best, bestKind, bestD and math.sqrt(bestD) or nil
end

local function say(text, icon)
  if guihooks then guihooks.trigger('Message', {msg = text, category = 'earthng_service', icon = icon or 'check', ttl = 7}) end
end
local function sound(event)
  pcall(function() Engine.Audio.playOnce('AudioGui', event) end)
end

-- Fill what the place sells: a fuel station every tank of liquid or gas fuel, a charger every
-- battery. done(filled, other): how many storages were filled and how many are of the other kind.
function M.refuel(veh, kind, done)
  if not (veh and core_vehicleBridge) then return end
  core_vehicleBridge.requestValue(veh, function(ret)
    local filled, other = 0, 0
    for _, tank in ipairs(ret and ret[1] or {}) do
      local electric = tank.energyType == 'electricEnergy'
      local nitrous = tank.energyType == 'n2o' or tank.storageType == 'n2oTank'
      if nitrous then
        -- (neither a pump nor a charger fills it)
      elseif electric == (kind == 'charge') then
        core_vehicleBridge.executeAction(veh, 'setEnergyStorageEnergy', tank.name, tank.maxEnergy)
        filled = filled + 1
      else
        other = other + 1
      end
    end
    if done then done(filled, other) end
  end, 'energyStorage')
end

-- Repair the car where it stands; what is in its tanks stays as it was.
function M.repair(veh, done)
  if not (veh and core_vehicleBridge and spawn and spawn.safeTeleport) then return end
  core_vehicleBridge.requestValue(veh, function(ret)
    local pos = vec3(veh:getPosition())
    local rot = quatFromDir(veh:getDirectionVector(), veh:getDirectionVectorUp())
    pcall(function() veh:resetBrokenFlexMesh() end)
    spawn.safeTeleport(veh, pos, rot, nil, nil, false, nil, true)
    for _, tank in ipairs(ret and ret[1] or {}) do
      core_vehicleBridge.executeAction(veh, 'setEnergyStorageEnergy', tank.name, tank.currentEnergy)
    end
    if done then done() end
  end, 'energyStorage')
end

-- The game's own parts, tuning and paint screens.
function M.parts()
  M.passing = true   -- (the card went for the game's screen, not by the driver's Close: it comes back)
  if ui_missionInfo and ui_missionInfo.closeDialogue then ui_missionInfo.closeDialogue() end
  if core_vehicles and core_vehicles.openPartsSelectorUI then core_vehicles.openPartsSelectorUI() end
end

-- The prompt's entries for a place: {{heading, preheadings, icon, buttonLabel, buttonFun}, ...}.
-- env: L(uk, en), name(rec) (the place's name in the UI's language, or nil), told(event, rec, kind).
function M.entries(rec, kind, env)
  local L = env.L
  local title = {fuel = L('АЗС', 'Fuel station'), charge = L('Зарядна станція', 'Charging station'),
    repair = L('СТО', 'Car repair')}
  local name = env.name and env.name(rec) or nil
  if not name or name == '' then name = title[kind] end
  local function entry(label, fun)
    return {icon = M.ICON[kind], heading = name, preheadings = {'EarthNG · ' .. title[kind]}, buttonLabel = label,
      buttonFun = fun, buttonSoundClass = 'bng_hover_generic'}
  end
  local function used(action)
    if env.told then env.told('used', rec, kind, action) end
  end
  if kind == 'repair' then
    return {
      entry(L('Відремонтувати авто', 'Repair the car'), function()
        M.repair(getPlayerVehicle(0), function()
          sound('event:>UI>Missions>Vehicle_Recover')
          say(L('Авто відремонтовано', 'The car is repaired'))
          used('repair')
        end)
      end),
      entry(L('Запчастини, тюнінг, фарба', 'Parts, tuning, paint'), function()
        used('parts')
        M.parts()
      end)}
  end
  return {entry(kind == 'charge' and L('Зарядити', 'Charge') or L('Заправити повний бак', 'Fill the tank'), function()
    M.refuel(getPlayerVehicle(0), kind, function(filled, other)
      if filled > 0 then
        sound(kind == 'charge' and 'event:>UI>Career>Fueling_Electric_Simple' or 'event:>UI>Career>Fueling_Petrol_Simple')
        say(kind == 'charge' and L('Батарею заряджено', 'The battery is charged') or L('Бак заправлено', 'The tank is full'))
        used(kind)
      elseif kind == 'charge' then
        say(L('Тут лише зарядка: цьому авто потрібна АЗС', 'A charger only: this car needs a fuel station'), 'warning')
      else
        say(L('Тут лише пальне: електромобілю потрібна зарядна станція', 'Fuel only: an electric car needs a charging station'), 'warning')
      end
    end)
  end)}
end

local function close(t)
  if t.shown then
    t.shown = false
    -- (only the card this module put up: another prompt's content is not ours to close)
    if ui_missionInfo and ui_missionInfo.closeDialogue and t.ours and ui_missionInfo.buttonsTable == t.ours then
      ui_missionInfo.closeDialogue()
    end
    t.ours = nil
  end
end

local function open(t, env)
  if not (ui_missionInfo and ui_missionInfo.openActivityAcceptDialogue) then return end
  -- (the game's own prompt, a mission's or a facility's, keeps the card)
  if ui_missionInfo.buttonsTable and ui_missionInfo.buttonsTable ~= t.ours then return end
  ui_missionInfo.openActivityAcceptDialogue(M.entries(t.rec, t.kind, env))
  t.ours, t.shown = ui_missionInfo.buttonsTable, true
end

-- Four times a second while driving. x, y: the car in the world; speed in m/s; tiles: the
-- streamed tiles; env: now (s), L, name, told, play (false while a menu is over the game), peak
-- (the car's fastest since the step before, m/s).
function M.step(t, x, y, speed, tiles, env)
  if not M.enabled() or env.off then
    close(t)
    t.rec, t.kind = nil, nil
    return nil
  end
  local rec, kind = M.nearest(tiles, x, y)
  if rec ~= t.rec then
    close(t)
    if t.rec and env.told then env.told('left', t.rec, t.kind) end
    t.rec, t.kind, t.stoodAt, t.away = rec, kind, nil, nil
    if rec and env.told then env.told('entered', rec, kind) end
  end
  if not rec then return nil end
  if math.max(speed, env.peak or 0) > M.GO then
    -- (the game has closed the prompt itself as the car moved off; a card it left is closed here)
    close(t)
    t.shown, t.ours, t.stoodAt, t.away = false, nil, nil, nil
  end
  if speed <= M.STOP then
    t.stoodAt = t.stoodAt or env.now
    -- the card is gone: a screen of the game took it away (the parts screen, the pause menu) and it
    -- comes back after it, or the driver closed it, and it stays away until the car moves
    if t.shown and ui_missionInfo and ui_missionInfo.buttonsTable ~= t.ours then
      t.shown, t.ours = false, nil
      if env.play ~= false and not M.passing then t.away = true end
    end
    if env.play ~= false then M.passing = nil end
    if not t.shown and not t.away and env.play ~= false and env.now - t.stoodAt >= M.DELAY then open(t, env) end
  end
  return kind
end

-- The world is left, or the option is switched off.
function M.stop(t)
  close(t)
  t.rec, t.kind, t.stoodAt, t.away = nil, nil, nil, nil
end

return M
