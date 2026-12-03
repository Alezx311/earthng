-- A bench target (python earthng/dev/dev.py bench tower --param tiers=4): a stepped tower of
-- boxes under a pyramid roof. It shows what a generator of single structures is to the bench: a
-- function that draws into `scene` round api.at and knows nothing of tiles.
--
-- scene.quad(kind, a, b, c, d): corners in order, the face looks to where (b - a) x (c - a)
-- points; a corner is {x, y, z, u, v} in the level's metres, u and v in repeats of the material
-- e2rf_<kind> (earthng/fast_style.py MATERIALS: hw_* walls, roof_* roofs, ...).
return function(scene, api, params)
  local at = api.at
  local tiers = params.tiers or 3
  local width, height = params.width or 12, params.height or 9
  local wall, roof, ledge = params.wall or 'hw_brick_red', params.roof or 'roof_clay', params.ledge or 'roof_concrete'
  local shrink = params.shrink or .72
  local M = 3   -- metres a repeat

  -- the four walls of a square box, counter-clockwise from above so each looks outwards
  local function box(half, z0, z1, kind)
    local c = {{at.x - half, at.y - half}, {at.x + half, at.y - half}, {at.x + half, at.y + half}, {at.x - half, at.y + half}}
    local len, v0, v1 = 2 * half / M, (z0 - at.z) / M, (z1 - at.z) / M
    for k = 1, 4 do
      local a, b = c[k], c[k % 4 + 1]
      scene.quad(kind, {a[1], a[2], z0, 0, v0}, {b[1], b[2], z0, len, v0}, {b[1], b[2], z1, len, v1}, {a[1], a[2], z1, 0, v1})
    end
    return c
  end

  local z, w = at.z, width
  local top
  for _ = 1, tiers do
    top = box(w / 2, z, z + height, wall)
    z = z + height
    -- the ledge the next tier stands on
    local r = w / M
    scene.quad(ledge, {top[1][1], top[1][2], z, 0, 0}, {top[2][1], top[2][2], z, r, 0}, {top[3][1], top[3][2], z, r, r}, {top[4][1], top[4][2], z, 0, r})
    w = w * shrink
  end
  -- the roof: four faces from the last tier's edge to the apex
  local apex = {at.x, at.y, z + (params.rise or 6), .5, 1}
  for k = 1, 4 do
    local a, b = top[k], top[k % 4 + 1]
    scene.triangle(roof, {a[1], a[2], z, 0, 0}, {b[1], b[2], z, 1, 0}, apex)
  end
end
