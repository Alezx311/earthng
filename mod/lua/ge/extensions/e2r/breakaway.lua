-- Roadside things a car breaks off (1.12, the user: guard rails, traffic lights, most things but
-- the buildings are to be knocked down as the street furniture is; docs/KNOCKDOWN.md).
--
-- knock.lua knocks down items of the Forest, each a shape file of its own. A guard rail was part
-- of its tile's mesh, with every other thing of the scene in the same files and the same collision
-- proxy: nothing of it could leave. Here it is a row of sections, each an item of one of a few
-- shapes that are the same everywhere, so the Forest draws them as instances and knock.lua takes
-- one out when a car reaches it.
--
-- The shapes are written once a session into M.DIR (cdae.lua, as a tile's own files are) by the
-- game's own Lua before the first tile is planted (M.ensure, world.lua's arrival). The generator
-- (in a worker VM too) only names them: M.RAIL.shape, M.RAIL.shapePost. A shape's origin is the
-- middle of its base on the ground, its length runs along x (knock.lua's box: hx along, hy across).
local M = {}

M.DIR = '/temp/e2r_kit/'
M.VERSION = 1

local function path(name) return M.DIR .. name .. '_v' .. M.VERSION .. '.cdae' end

-- The W-beam of generator.lua ROADS.rail, a section `step` m long (`len`: its beam, a little
-- longer, so two sections meet through a bend), every other one with its post behind the beam.
M.RAIL = {step = 2, len = 2.08, height = .75, beam = .32, thick = .1, post = .14, sink = .3,
  profile = {{0, 0}, {.05, .04}, {.05, .09}, {.015, .155}, {.05, .22}, {.05, .27}, {0, .32}},
  material = 'e2rf_clad_metal', shape = path('e2r_rail2'), shapePost = path('e2r_rail2p')}

-- A traffic light (generator.lua SIGNS.drawLight): the pole with its head, and over a wide road the
-- taller pole whose arm carries a second head `reach` m out (a whole number of metres, ARMS). The
-- meshes are the generator's own (M.ensure's signalMeshes), so a shape looks as the drawn one did.
-- Its lit lenses stay meshes of the tile (signals.lua shows them by the phase); they go dark when
-- the pole is knocked down (world.lua's hide).
M.SIGNAL = {shape = path('e2r_signal'), arms = {}, ARMS = {5, 6, 7}}
for _, reach in ipairs(M.SIGNAL.ARMS) do M.SIGNAL.arms[reach] = path('e2r_signal_a' .. reach) end
-- the arm's whole metres for a road `width` m wide (nil: no arm), as SIGNS.head has it
function M.signalReach(width, armMin, armMax)
  if not width or width < armMin then return nil end
  local reach = math.floor(math.min(armMax, width / 2) + .5)
  return math.max(M.SIGNAL.ARMS[1], math.min(M.SIGNAL.ARMS[#M.SIGNAL.ARMS], reach))
end
function M.signalShape(reach) return reach and M.SIGNAL.arms[reach] or M.SIGNAL.shape end
function M.isSignal(shape) return type(shape) == 'string' and shape:find('/e2r_signal', 1, true) ~= nil end

-- knock.lua's specs by file name (lower case): a section tips and slides, the car loses a little
M.KINDS = {
  [('e2r_rail2_v' .. M.VERSION .. '.cdae')] = {class = 'heavy', mass = 26, r = .55, hx = 1.04, hy = .08, hz = .38,
    e = 0.12, lift = .1, spin = 0.35, keep = .7},
  [('e2r_rail2p_v' .. M.VERSION .. '.cdae')] = {class = 'heavy', mass = 44, r = .55, hx = 1.04, hy = .12, hz = .38,
    e = 0.1, lift = .08, spin = 0.3, keep = .6},
  [('e2r_signal_v' .. M.VERSION .. '.cdae')] = {class = 'heavy', mass = 110, r = .25, hx = .2, hy = .2, hz = 1.8,
    e = 0.08, lift = .03, spin = 0.16, keep = .55},
}
for _, reach in ipairs(M.SIGNAL.ARMS) do
  M.KINDS['e2r_signal_a' .. reach .. '_v' .. M.VERSION .. '.cdae'] = {class = 'heavy', mass = 190 + 12 * reach, r = .28,
    hx = .25, hy = .25, hz = 3.2, e = 0.06, lift = .02, spin = 0.12, keep = .45}
end

-- --- meshes -------------------------------------------------------------------------------------
-- a mesh of cdae.lua's builder: verts, normals, uvs as lists of {x, y, z} / {u, v}, faces of {v, n, u}
-- (0-based, three a triangle, clockwise seen from its front)
local function newMesh(material) return {verts = {}, normals = {}, uvs = {}, faces = {}, material = material} end

local function corner(mesh, p, n, uv)
  local v, nn, u = mesh.verts, mesh.normals, mesh.uvs
  v[#v + 1] = {x = p[1], y = p[2], z = p[3]}
  nn[#nn + 1] = {x = n[1], y = n[2], z = n[3]}
  u[#u + 1] = {u = uv[1], v = uv[2]}
  return #v - 1
end

-- a quad a, b, c, d (in order round it) that faces along (nx, ny, nz); ns: a normal a corner (else flat)
local function quad(mesh, a, b, c, d, nx, ny, nz, uvs, ns)
  -- the way the four go round (Newell: two of them may be one point, a fold's last quad)
  local gx, gy, gz = 0, 0, 0
  local ring = {a, b, c, d}
  for k = 1, 4 do
    local p, q = ring[k], ring[k % 4 + 1]
    gx, gy, gz = gx + (p[2] - q[2]) * (p[3] + q[3]), gy + (p[3] - q[3]) * (p[1] + q[1]), gz + (p[1] - q[1]) * (p[2] + q[2])
  end
  local flat = {nx, ny, nz}
  uvs = uvs or {{0, 0}, {1, 0}, {1, 1}, {0, 1}}
  local i = {}
  for k, p in ipairs({a, b, c, d}) do i[k] = corner(mesh, p, ns and ns[k] or flat, uvs[k]) end
  local f = mesh.faces
  local function tri(p, q, r)
    for _, k in ipairs({p, q, r}) do f[#f + 1] = {v = i[k], n = i[k], u = i[k]} end
  end
  if gx * nx + gy * ny + gz * nz > 0 then
    -- counter-clockwise from the front as given: the engine's front is clockwise
    tri(1, 3, 2); tri(1, 4, 3)
  else
    tri(1, 2, 3); tri(1, 3, 4)
  end
end

local function box(mesh, x0, x1, y0, y1, z0, z1)
  quad(mesh, {x0, y0, z0}, {x1, y0, z0}, {x1, y0, z1}, {x0, y0, z1}, 0, -1, 0)
  quad(mesh, {x0, y1, z0}, {x1, y1, z0}, {x1, y1, z1}, {x0, y1, z1}, 0, 1, 0)
  quad(mesh, {x0, y0, z0}, {x0, y1, z0}, {x0, y1, z1}, {x0, y0, z1}, -1, 0, 0)
  quad(mesh, {x1, y0, z0}, {x1, y1, z0}, {x1, y1, z1}, {x1, y0, z1}, 1, 0, 0)
  quad(mesh, {x0, y0, z1}, {x1, y0, z1}, {x1, y1, z1}, {x0, y1, z1}, 0, 0, 1)
end

-- Pure: one rail section's mesh (post: with its post, behind the beam at +y)
function M.railMesh(post)
  local R = M.RAIL
  local mesh = newMesh(R.material)
  local profile, low, half = R.profile, R.height - R.beam, R.len / 2
  -- the profile's vertex normals ({across, up}), as generator.lua ROADS.guardRail has them
  local pn = {}
  for i = 1, #profile do
    local nx, nz = 0, 0
    for _, e in ipairs({{i - 1, i}, {i, i + 1}}) do
      local p, q = profile[e[1]], profile[e[2]]
      if p and q then
        local dn, dz = q[1] - p[1], q[2] - p[2]
        local l = math.max(1e-9, math.sqrt(dn * dn + dz * dz))
        nx, nz = nx + dz / l, nz - dn / l
      end
    end
    local l = math.max(1e-9, math.sqrt(nx * nx + nz * nz))
    pn[i] = {nx / l, nz / l}
  end
  for _, side in ipairs({1, -1}) do
    for i = 1, #profile - 1 do
      local p, q = profile[i], profile[i + 1]
      local a = {-half, p[1] * side, low + p[2]}
      local b = {half, p[1] * side, low + p[2]}
      local c = {half, q[1] * side, low + q[2]}
      local d = {-half, q[1] * side, low + q[2]}
      local n1, n2 = {0, pn[i][1] * side, pn[i][2]}, {0, pn[i + 1][1] * side, pn[i + 1][2]}
      local v1, v2 = p[2] / R.beam * .25, q[2] / R.beam * .25
      quad(mesh, a, b, c, d, 0, (pn[i][1] + pn[i + 1][1]) * side, pn[i][2] + pn[i + 1][2],
        {{0, v1}, {R.len / 4, v1}, {R.len / 4, v2}, {0, v2}}, {n1, n1, n2, n2})
    end
  end
  -- the beam's ends: its two skins closed by the fold
  for _, s in ipairs({-1, 1}) do
    for i = 1, #profile - 1 do
      local p, q = profile[i], profile[i + 1]
      quad(mesh, {half * s, p[1], low + p[2]}, {half * s, q[1], low + q[2]}, {half * s, -q[1], low + q[2]},
        {half * s, -p[1], low + p[2]}, s, 0, 0)
    end
  end
  if post then
    local y0 = R.thick / 2
    box(mesh, -R.post / 2, R.post / 2, y0, y0 + R.post, -R.sink, R.height - .02)
  end
  return mesh
end

-- name -> {path, mesh function}
function M.shapes()
  return {
    {M.RAIL.shape, function() return M.railMesh(false) end},
    {M.RAIL.shapePost, function() return M.railMesh(true) end},
  }
end

-- The shape files written (the game's Lua; cdae: the module, write: function(path, bytes), exists and
-- mkdir of the game's FS). Returns how many were written, or nil and the error.
function M.ensure(cdae, write, mkdir, signalMeshes)
  local n = 0
  if mkdir then pcall(mkdir, M.DIR) end
  local list = M.shapes()
  -- signalMeshes(reach or nil): the generator's meshes of a light standing at the origin
  if signalMeshes then
    list[#list + 1] = {M.SIGNAL.shape, function() return signalMeshes(nil) end, true}
    for _, reach in ipairs(M.SIGNAL.ARMS) do
      list[#list + 1] = {M.SIGNAL.arms[reach], function() return signalMeshes(reach) end, true}
    end
  end
  for _, one in ipairs(list) do
    local b = cdae.builder()
    if one[3] then
      for _, mesh in ipairs(one[2]()) do b:add('quiet', mesh, 0, 0, 0) end
    else
      b:add('quiet', one[2](), 0, 0, 0)
    end
    local parts = b:encodeParts(1)
    b:release()
    if not parts then return nil, 'no geometry for ' .. one[1] end
    write(one[1], table.concat(parts))
    n = n + 1
  end
  M.ready, M.signalsReady = true, signalMeshes ~= nil
  return n
end

-- Pure: the sections of a rail along pts ({x, y, z} every M.RAIL.step m or less, as
-- generator.lua ROADS.guardRail samples it): for each stretch a section at its middle, turned
-- along it and tipped with its slope. behind: 1 or -1, the side of the posts (to the left of the
-- path, or to its right). mine(x, y): whether the tile owns the point. emit(shape, x, y, z, yaw, pitch).
function M.railSections(pts, behind, mine, emit)
  local R = M.RAIL
  for k = 1, #pts - 1 do
    local a, b = pts[k], pts[k + 1]
    local dx, dy, dz = b[1] - a[1], b[2] - a[2], b[3] - a[3]
    local l = math.sqrt(dx * dx + dy * dy)
    local mx, my = (a[1] + b[1]) / 2, (a[2] + b[2]) / 2
    if l > 1e-6 and (not mine or mine(mx, my)) then
      local yaw = math.atan2(dy, dx)
      if behind and behind < 0 then yaw = yaw + math.pi end
      local pitch = math.atan2(dz, l) * ((behind and behind < 0) and -1 or 1)
      emit(k % 2 == 1 and R.shapePost or R.shape, mx, my, (a[3] + b[3]) / 2, yaw, pitch)
    end
  end
end

return M
