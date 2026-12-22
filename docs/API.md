# EarthNG API for other mods

EarthNG loads a small extension, `earthng`, next to its world. Another mod (a sat-nav, a radio
that follows the country, a speed-limit HUD, a career or delivery mod) reads from it where the
player is on the real map: the road and its posted limit, the place, the route in hand and the
mapped places nearby.

```lua
-- GE Lua of your mod
if earthng and earthng.active() then
  local limit, unit = earthng.speedLimit()        -- 50, 'km/h'   or   30, 'mph'
  local place = earthng.place()                   -- {country = 'Ukraine', town = 'Kyiv', street = ...}
  local fuel = earthng.placesNear(place.lat, place.lon, 2000, 'fuel')
end
```

The extension is there whenever EarthNG is installed, on every level. Check `earthng ~= nil` to
know EarthNG is installed and `earthng.active()` to know the player is driving in its world.
Outside a drive `active()` is `false`, `placesNear` returns an empty list, and every other
function returns `nil`: none of them raises an error.

Every table a function returns is your own copy.

The API's version is `earthng.version()` (now `1`). It grows only when an answer changes shape;
new functions and new fields do not raise it.

## Functions

| Call | Returns |
| --- | --- |
| `earthng.version()` | The API version, a number. |
| `earthng.active()` | `true` while the player drives in the EarthNG world. |
| `earthng.position()` | `{x, y, z, lat, lon, speed, heading}`. `speed` is m/s over the ground. `heading` is degrees clockwise from north, and is missing while the car stands still. |
| `earthng.toGeo(x, y)` | `lat, lon` (WGS 84) of a point of the level. |
| `earthng.toWorld(lat, lon)` | `x, y` of the level, in metres. |
| `earthng.road()` | The road under the player, or `nil` off the roads. See below. |
| `earthng.speedLimit()` | `limit, unit, kmh` of that road, or `nil` when the map has no limit for it. |
| `earthng.inTunnel()` | `true` in a tunnel, `false` on an open road, `nil` off the roads. |
| `earthng.place()` | Where the player is. See below. |
| `earthng.route(withPoints)` | The route in hand, or `nil` without one. See below. |
| `earthng.setDestination(lat, lon)` | Starts a route from the car to the point. `true` when the search began; its result arrives with `onEarthNGRouteChanged`. `false` while a job at the wheel holds the GPS ([MISSIONS.md](MISSIONS.md)). |
| `earthng.clearDestination()` | Drops the route. `false` while a job at the wheel holds the GPS. |
| `earthng.driven()` | `{edges, metres}`: the pieces of road the player has driven so far and their length, or `nil` while the player keeps that record off. |
| `earthng.placesNear(lat, lon, radius, category, most)` | `list, ready`. See below. |

### The road

```lua
{name = 'Хрещатик', nameUk = nil, nameEn = 'Khreshchatyk Street', ref = 'T1001',
 class = 'primary', link = false, tunnel = false,
 limit = 50, unit = 'km/h', limitKmh = 50,
 destination = nil, destinationRef = nil, junctionRef = nil}
```

- `name`, `nameUk` and `nameEn` are OpenStreetMap's `name`, `name:uk` and `name:en`.
- `class` is the OSM highway class without `_link`: `motorway`, `trunk`, `primary`, `secondary`,
  `tertiary`, `unclassified`, `residential`, `living_street`. `link` is `true` on a slip road.
- `limit` is the number on the road's sign and `unit` is `'km/h'` or `'mph'`; `limitKmh` is
  always km/h. A limit mapped as a zone is resolved by country: `RU:urban` is 60, `UA:urban` is
  50, `GB:nsl_single` is 60 mph. A road without a mapped limit, and one with no limit at all
  (`maxspeed=none`, a German motorway), has no `limit`.
- `destination`, `destinationRef` and `junctionRef` are the exit's signposting on a slip road.

Service roads, tracks and private roads are not in the road graph: on them `road()` is `nil` or
still names the street the car has just left for a few seconds.

### The place

```lua
{country = 'Ukraine', region = 'Kyiv Oblast', town = 'Kyiv', district = 'Pechersk', near = nil,
 street = 'Khreshchatyk Street', ref = nil, pack = 'kyiv-oblast', lat = 50.4470, lon = 30.5220}
```

Names are in the language EarthNG is set to (English or Ukrainian). `near` is the nearest town
when the car is outside one. `pack` is the id of the installed pack the landing is in. A field
the map has no word for is `nil`.

### The route

```lua
{state = 'route', destination = {x = 2000, y = 1000, lat = 50.01, lon = 30.02},
 stops = {{x = 900, y = 400, lat = 50.004, lon = 30.009}, {x = 2000, y = 1000, lat = 50.01, lon = 30.02}},
 length = 12400, time = 840, remaining = 9100, remainingTime = 616,
 steps = {{at = 600, ahead = 350, turn = 90, name = 'Side Street', ref = nil, roundabout = false, stop = nil}, ...},
 points = {x1, y1, x2, y2, ...}}   -- only with route(true)
```

- `state` is `searching`, `rerouting`, `route` (found and followed), `arrived`, or the reason there is no route:
  `nograph` (the pack has no routing graph), `far` (the point is far from any road), `noroad`,
  `noroute`, `error`.
- Lengths are metres, times are seconds. A step's `at` is measured from the start of the route
  and `ahead` from the car; a negative `ahead` is a step already passed. `turn` is degrees,
  positive to the left.
- `stops` are the points still ahead, the destination last; a stop leaves the list as the car
  passes it. The player adds stops on the world map. A step with `stop = true` is a stop on the
  way, not a turn.
- `points` is the route's line in world metres as one flat list. Convert with `toGeo`.
- A route keeps off motorways when the player has switched that on in the settings.

### Places nearby

`earthng.placesNear(lat, lon, radius, category, most)` returns the mapped places within
`radius` metres (500 by default, at most 20 000), the nearest first, and at most `most` of them
(20 by default, at most 200):

```lua
{{name = 'OKKO', category = 'service_map/fuel', lat = 50.4501, lon = 30.5112, distance = 412,
  tags = {brand = 'OKKO', opening_hours = '24/7'}}, ...}
```

`category` is optional. It matches the whole category, its broad part or its finer kind, so
`'fuel'`, `'service_map'` and `'service_map/fuel'` all work. The broad categories and their
kinds are those of EarthNG's world map; among them:

| Broad | Kinds |
| --- | --- |
| `service_map` | `fuel`, `charging_station`, `car_wash`, `car_repair`, `tyres`, `pharmacy`, `bank`, `post_office`, `veterinary` |
| `food` | `cafe`, `restaurant`, `fast_food`, `bar`, `pub`, `ice_cream`, `food_court` |
| `sight` | `museum`, `attraction`, `artwork`, `gallery`, `zoo`, `theme_park`, `aquarium`, `information`, `ruins`, `archaeological_site`, `building` |
| `leisure_map` | `park`, `garden`, `playground`, `stadium`, `sports_centre`, `swimming_pool`, `fitness_centre`, `pitch`, `cinema`, `theatre`, `arts_centre`, `nightclub` |
| `station_map` | `bus_stop`, `bus_station` |

`tags` are the place's OpenStreetMap tags that the pack keeps; a pack built before the tags were
kept returns places without them, under their broad category only.

The places come from the pack's index of points and from the tiles loaded round the car. A pack
built before its points were indexed has only the second, so there `placesNear` reaches about as
far as the world is drawn, and its places carry no `tags`.

The second value says whether the index of places is ready. EarthNG reads it a little a frame
after a landing, so an empty list with `false` means "ask again in a moment".

## Hooks

Listen to them as to any hook of the game, by defining the function in your extension:

```lua
local M = {}
function M.onEarthNGRoadChanged(road)
  -- road is what earthng.road() returns, or nil off the roads
end
return M
```

| Hook | When | Argument |
| --- | --- | --- |
| `onEarthNGLanded(info)` | The player starts driving in the EarthNG world. | `{pack, position}` |
| `onEarthNGLeft()` | The drive ends: another landing begins or the level is left. | none |
| `onEarthNGRoadChanged(road)` | The road under the player, its limit or its tunnel changes. | As `earthng.road()`, or `nil`. |
| `onEarthNGPlaceChanged(place)` | The country, region, town or district changes. | As `earthng.place()`. |
| `onEarthNGRouteChanged(route)` | A route is asked for, found, replaced, finished or dropped. | As `earthng.route()`, or `nil`. |

EarthNG looks at these four times a second, not every frame, so a hook arrives up to a quarter
of a second after the change.

## Notes for mod authors

- The world is generated round the car, so nothing exists far from the player: there are no
  objects to query at a place before the player drives there. `placesNear` and `route` read the
  pack's data and work at any distance within the installed packs.
- World coordinates belong to one landing. After the player lands somewhere else the same
  `x, y` is another place; keep `lat, lon` if you store positions.
- The code is in [`mod/lua/ge/extensions/e2r/api.lua`](../mod/lua/ge/extensions/e2r/api.lua) and
  [`mod/lua/ge/extensions/earthng.lua`](../mod/lua/ge/extensions/earthng.lua); the tests are
  `earthng/tests/test_api.py`.
