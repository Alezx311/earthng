"""The far palette's asphalt family drawn as asphalt (1.12).

    python research/goal/fix_far_asphalt.py --planet out/terrain/planet-final.zip --out out/goal/overlay

research/perf/far_palette.py --ground put every material of ground type ASPHALT into one family, and
a family's base is its brightest member: the sidewalk's paving tiles. So every road of a far tile was
drawn in tinted paving tiles (the user, 1.12: "something like sidewalk tiles instead of asphalt";
far tiles lay under the car wherever the near road was late). Here the family is two:

  e2rf_fv_g_asphalt  the carriageways (base: e2rf_road_worn, the plain asphalt)
  e2rf_fv_g_paving   sidewalks, paved squares, footways, setts (base: the old one, the tiles)

A member's vertex colour is its mean colour over its base's, as far_palette.py has it, so the
carriageways' are divided by the new base's own. Writes the planet's paths into --out for
research/perf/patch_planet.py --overlay: materials.json, far_palette.json, packs.json.
"""
import argparse
import copy
import json
import zipfile
from pathlib import Path

MATERIALS = 'earthng/planet/materials.json'
PALETTE = 'earthng/planet/far_palette.json'
PACKS = 'e2r_stream/fast-art/v10/packs.json'
OLD, ROADS, PAVING = 'e2rf_fv_g_asphalt', 'e2rf_fv_g_asphalt', 'e2rf_fv_g_paving'
BASE = 'e2rf_road_worn'
CARRIAGEWAYS = {'e2rf_road', 'e2rf_road_lane', 'e2rf_road_major', 'e2rf_road_major_lane', 'e2rf_road_worn',
                'e2rf_road_worn_lane', 'e2rf_footway_asphalt'}


def to_linear(c):
    return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4


def to_srgb(c):
    return c * 12.92 if c <= .0031308 else 1.055 * c ** (1 / 2.4) - .055


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--planet', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    with zipfile.ZipFile(a.planet) as z:
        mats = json.loads(z.read(MATERIALS))
        palette = json.loads(z.read(PALETTE))
        packs = json.loads(z.read(PACKS))
    if PAVING in mats:
        raise SystemExit('this planet has the paving family already')
    members = {name: row[1] for name, row in palette.items() if row[0] == OLD}
    if BASE not in members:
        raise SystemExit(f'{BASE} is not in the family {OLD}')
    # the old base under its new name, for the members that are paving
    mats[PAVING] = copy.deepcopy(mats[OLD])
    mats[PAVING]['name'] = mats[PAVING]['mapTo'] = PAVING
    # the carriageways' base: the plain asphalt, with the meshes' vertex colours
    road = copy.deepcopy(mats[BASE])
    road['name'] = road['mapTo'] = ROADS
    road['Stages'][0]['vertColor'] = True
    mats[ROADS] = road
    for look, fields in (packs.get('fields') or {}).items():
        if OLD in fields:
            fields[PAVING] = copy.deepcopy(fields[OLD])
        if BASE in fields:
            fields[ROADS] = copy.deepcopy(fields[BASE])
    base_tint = [to_linear(c) for c in members[BASE][:3]]
    for name, tint in members.items():
        if name in CARRIAGEWAYS:
            rgb = [round(min(1.0, to_srgb(min(1.0, to_linear(c) / b))), 4) for c, b in zip(tint[:3], base_tint)]
            palette[name] = [ROADS, rgb + [1]]
        else:
            palette[name] = [PAVING, tint]
    for path, data in ((MATERIALS, mats), (PALETTE, palette), (PACKS, packs)):
        out = a.out / path
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf8')
    for name in sorted(members):
        print(f'{name:28s} -> {palette[name][0]:20s} {palette[name][1][:3]}')


if __name__ == '__main__':
    main()
