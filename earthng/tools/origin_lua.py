"""mod/lua/.../origin.lua from Geofabrik's index: which country each extract is a part of, and the
ISO code of every country. Run again when Geofabrik adds or splits an extract:

    python earthng/tools/origin_lua.py data/geofabrik/index-v1.json
"""
import argparse
import json
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / 'mod/lua/ge/extensions/e2r/origin.lua'
CONTINENTS = {'africa', 'antarctica', 'asia', 'australia-oceania', 'central-america', 'europe',
              'north-america', 'south-america'}
# Extracts far from the country they belong to: its road signs, but the houses, the walls and the
# plants of the block of countries they lie in
AWAY = {'canary-islands': ('ES', 'mediterranean'), 'guadeloupe': ('FR', 'latin'), 'martinique': ('FR', 'latin'),
        'guyane': ('FR', 'latin'), 'reunion': ('FR', 'africa'), 'mayotte': ('FR', 'africa')}
# Geofabrik's parent is not whose land it is
OWN = {'crimean-fed-district': 'ukraine'}


def slug(place):
    return place.replace('/', '-')


def tables(index):
    """({country: [its parts]}, {ISO code: [ids of countries]}) of an index-v1."""
    places = {f['properties']['id']: f['properties'] for f in index['features']}
    parts, codes = {}, {}
    for place, props in places.items():
        if place in CONTINENTS or place in AWAY:
            continue
        chain = [place]
        while (parent := places.get(chain[-1], {}).get('parent')) and parent not in CONTINENTS:
            chain.append(parent)
        top = slug(chain[-1]).split('-')[0] if chain[-1].startswith('us/') else slug(chain[-1])
        if 'england' in chain:      # Britain's nations keep their own houses
            top = 'england'
        top = OWN.get(place, top)
        name = slug(place)
        if top == 'united-kingdom' and name in ('england', 'scotland', 'wales'):
            top = name
        if name != top and not name.startswith(top + '-'):
            parts.setdefault(top, []).append(name)
        code = props.get('iso3166-1:alpha2') or []
        if name == top and code:
            codes.setdefault(code[0], []).append(name)
    for place, (code, _) in AWAY.items():
        codes.setdefault(code, []).append(place)
    for nation in ('england', 'scotland', 'wales'):
        codes['GB'].append(nation)
    return ({k: sorted(set(v)) for k, v in sorted(parts.items())},
            {k: sorted(set(v)) for k, v in sorted(codes.items())})


def words(names, indent):
    lines = textwrap.wrap(' '.join(names), 104, break_on_hyphens=False, break_long_words=False)
    return ("'\n" + ' ' * indent + ".. ' ").join(lines)


def source(parts, codes):
    rows = '\n'.join(f"  ['{k}'] = '{words(v, 4)}'," for k, v in parts.items())
    iso, line = [], ' '
    for code, ids in codes.items():
        item = f" {code} = '{words(ids, 4)}',"
        if len(line) + len(item) > 116:
            iso.append(line)
            line = ' '
        line += item
    iso.append(line)
    away = ', '.join(f"['{k}'] = '{block}'" for k, (_, block) in AWAY.items())
    return f"""-- Which country a pack is a part of, by its id. Written by earthng/tools/origin_lua.py from
-- Geofabrik's index: do not edit by hand.
-- A country's own houses, shop signs, paving and road signs are listed under the country's id; a
-- pack of one of its parts ('kanto', 'noord-holland') does not name it, and drew the houses of the
-- whole block of countries instead: Chinese ones in Tokyo, German ones in Amsterdam.
local M = {{}}

M.PARTS = {{
{rows}
}}

-- the ISO code of a country
M.CODES = {{
{chr(10).join(iso)}
}}

-- a part that lies far from its country, and the block of countries it looks like
M.BLOCKS = {{{away}}}

local countryOf, codeOf
local function index(of)
  local out = {{}}
  for name, ids in pairs(of) do
    for id in ids:gmatch('%S+') do out[id] = name end
  end
  return out
end

-- The country's id of a pack's id; the id itself where it is a country already or is not known.
function M.of(id)
  if type(id) ~= 'string' then return id end
  countryOf = countryOf or index(M.PARTS)
  return countryOf[id:lower()] or id
end

-- The ISO code of a pack's country, or nil.
function M.iso(id)
  codeOf = codeOf or index(M.CODES)
  return codeOf[tostring(M.of(id) or ''):lower()]
end

-- The look of a pack: its own, in the block of M.BLOCKS where the id is one of those.
function M.look(id, look)
  local block = type(id) == 'string' and M.BLOCKS[id:lower()]
  if not block or type(look) ~= 'table' or look.block == block then return look end
  local out = {{}}
  for k, v in pairs(look) do out[k] = v end
  out.block = block
  return out
end

return M
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('index', type=Path)
    args = ap.parse_args()
    LUA.write_text(source(*tables(json.loads(args.index.read_text(encoding='utf8')))), encoding='utf8', newline='\n')
    print(LUA)


if __name__ == '__main__':
    main()
