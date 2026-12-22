-- The volumes of the picture library's atlases (earthng/library2d.py). Every atlas of windows, shop
-- fronts, plants and fences comes in several, each with other takes of the same subjects. A quarter
-- of the world, a square of M.SIDE metres on the world's own lattice, draws from one of them:
-- a tile's materials stay as many as with one atlas, and the next quarter has other windows. The
-- square is the place's own and not the tile's, so what stands across two tiles (a house, a run
-- of fence, a shop's wall) is of one volume in both.
--
-- On Potato and Low (detail under M.DETAIL) every place takes the first volume: one texture to load.
-- options.volumes caps their number (1: as before the volumes); E2R_VOLUMES = 1 in the console too.
local M = {SIDE = 500, DETAIL = 40}
local floor, max, min = math.floor, math.max, math.min
local found = {}

-- is the file there (asked once)
function M.there(art)
  local f = found[art]
  if f == nil then
    f = (FS and FS:fileExists(art)) and true or false
    found[art] = f
  end
  return f
end

-- Which of n volumes the place (x, y) takes, 1..n. Neighbours along either axis differ.
function M.at(x, y, n, options)
  if options then
    if (tonumber(options.detail) or 65) < M.DETAIL then return 1 end
    n = min(n, tonumber(options.volumes) or n)
  end
  n = min(n, tonumber(rawget(_G, 'E2R_VOLUMES')) or n)
  if n <= 1 or not x or not y then return 1 end
  return (floor(x / M.SIDE) + max(1, floor(n / 2)) * floor(y / M.SIDE)) % n + 1
end

-- The volume of a place among `list` ({{art = path, ...}, ...}): its record, the first one where
-- the planet lacks the place's own, nil where it has none. sure: a test or a bench says the
-- planet has them.
function M.pick(list, x, y, options, sure)
  local one = list[M.at(x, y, #list, options)]
  if sure or M.there(one.art) then return one end
  one = list[1]
  return M.there(one.art) and one or nil
end

return M
