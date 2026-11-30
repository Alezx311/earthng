-- What MatrixF gives a Forest item's transform (1.12, the rail sections on a slope): the axes after
-- setFromEuler with a pitch, and whether the columns can be set outright.
local out = {}
local function cols(m)
  local t = {}
  for i = 0, 3 do
    local ok, c = pcall(function() return m:getColumn(i) end)
    t[i + 1] = ok and c and string.format('%.3f %.3f %.3f', c.x, c.y, c.z) or tostring(c)
  end
  return t
end
for name, e in pairs({yaw = vec3(0, 0, .5), pitchX = vec3(.3, 0, 0), pitchY = vec3(0, .3, 0), xz = vec3(.3, 0, .5), yz = vec3(0, .3, .5)}) do
  local m = MatrixF(true)
  m:setFromEuler(e)
  out[name] = cols(m)
end
local m = MatrixF(true)
out.setColumn = tostring(pcall(function() m:setColumn(0, vec3(0, 1, 0)) end))
out.afterSetColumn = cols(m)
local names = {}
local mt = getmetatable(m)
for _, t in ipairs({mt, mt and mt.__index}) do
  if type(t) == 'table' then
    for k in pairs(t) do if type(k) == 'string' then names[#names + 1] = k end end
  end
end
table.sort(names)
out.methods = table.concat(names, ' ')
local q = quatFromDir(vec3(1, 0, .2):normalized(), vec3(0, 0, 1))
out.quatDir = string.format('%.4f %.4f %.4f %.4f', q.x, q.y, q.z, q.w)
local okQ, mq = pcall(function()
  local mm = MatrixF(true)
  mm:setFromQuatF(QuatF(q.x, q.y, q.z, q.w))
  return cols(mm)
end)
out.fromQuat = okQ and mq or tostring(mq)
return out
