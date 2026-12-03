-- EarthNG's API for other mods (docs/API.md). The extension is loaded with the mod, so another
-- mod calls it as `earthng.speedLimit()` or `extensions.earthng.road()`, and listens to its
-- hooks (onEarthNGLanded, onEarthNGLeft, onEarthNGRoadChanged, onEarthNGPlaceChanged,
-- onEarthNGRouteChanged) like to any of the game's. Every function is forwarded to
-- e2r/api.lua, which holds the meaning; outside the EarthNG level active() is false and the rest
-- return nil.
local M = {}

local function api()
  local world = rawget(_G, 'e2r_world')
  return world and world.api or nil
end

local function forward(name, empty)
  M[name] = function(...)
    local a = api()
    local f = a and a[name]
    if not f then return empty end
    return f(...)
  end
end

-- (a list, not a metatable: the game asks every extension for functions by the names of its hooks)
for _, name in ipairs({'toGeo', 'toWorld', 'position', 'road', 'speedLimit', 'inTunnel', 'place', 'route', 'driven'}) do
  forward(name, nil)
end
forward('active', false)
forward('setDestination', false)
forward('clearDestination', false)

function M.version()
  local a = api()
  return a and a.VERSION or 1
end

function M.placesNear(...)
  local a = api()
  if not (a and a.placesNear) then return {}, false end
  return a.placesNear(...)
end

function M.onExtensionLoaded()
  -- stays through level changes, as the world it speaks for does
  if setExtensionUnloadMode then setExtensionUnloadMode(M, 'manual') end
end

return M
