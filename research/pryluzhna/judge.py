"""Scores the model's street answers (vlm_street.py) against the photos read by eye (judge.json).

    python research/pryluzhna/judge.py out/pryluzhna/street-vlm.json

Per field the share of photos where the model's coarse class is the eye's. Species: the
named ones only (lombardy poplar, black poplar, birch, willow, fruit tree, pine, conifer,
lilac); the model naming one the photo lacks is a false claim, missing one is a miss.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NAMED = {'lombardy_poplar', 'black_poplar', 'birch', 'willow', 'fruit_tree', 'pine', 'conifer', 'lilac'}
SEASON = {'summer_leaves': 'green', 'spring_fresh': 'green', 'autumn_yellow': 'autumn', 'bare_winter': 'bare'}
ROAD = {'asphalt_smooth': 'asphalt', 'asphalt_worn_patched': 'asphalt_worn', 'concrete_slabs': 'asphalt', 'paving_tiles': 'asphalt',
        'packed_dirt': 'dirt', 'gravel': 'dirt', 'not_visible': 'none'}
GROUND = {'lawn_kept': 'lawn', 'grass_long_weedy': 'long_grass', 'grass_worn_with_dirt': 'worn_grass', 'bare_soil': 'soil',
          'packed_dirt': 'soil', 'gravel': 'soil'}
FENCE = {'concrete_slab_wall': 'slab_wall', 'brick_wall': 'brick', 'corrugated_sheet': 'sheet', 'brick_pillars_with_sheet': 'pillars_sheet',
         'green_mesh': 'mesh', 'grey_chain_link': 'mesh', 'metal_bars': 'metal_rail', 'decorative_metal': 'metal_rail',
         'low_metal_bars': 'metal_rail', 'wood_planks': 'planks', 'none': 'none'}
POLES = {'concrete': 'concrete', 'wooden': 'wood', 'metal_round': 'metal', 'metal_multi_arm': 'metal', 'none': 'none'}
# a near miss: both asphalt, both grass
LOOSE = {'asphalt_worn': 'asphalt', 'long_grass': 'grass', 'worn_grass': 'grass', 'lawn': 'grass'}


def coarse(row):
    g, s = row.get('green', {}), row.get('street', {})
    trees = g.get('trees', {})
    species = set()
    for name, n in trees.items():
        if not n:
            continue
        species.add('conifer' if name in ('spruce', 'thuja') else name if name in NAMED else 'unsure')
    if (g.get('shrubs') or {}).get('lilac'):
        species.add('lilac')
    ground = g.get('open_ground')
    if ground in (None, 'not_visible') or ground not in GROUND:
        ground = g.get('verge')
    cars = s.get('parked_cars', 0) or 0
    return {'species': species, 'season': SEASON.get(g.get('season')), 'road': ROAD.get(g.get('road'), g.get('road')),
            'ground': GROUND.get(ground, 'none'), 'fence': FENCE.get(s.get('fence_main')), 'poles': POLES.get(s.get('poles')),
            'trolley': s.get('trolleybus_wires'), 'power': s.get('power_lines_on_poles'),
            'kerb': 'yes' if s.get('kerb') in ('high_concrete', 'low_concrete') else 'no',
            'cars': 'none' if cars == 0 else 'few' if cars < 5 else 'many', 'kiosk': s.get('kiosk_or_booth')}


def main():
    model = json.load(open(sys.argv[1], encoding='utf-8'))
    eye = {k: v for k, v in json.load(open(HERE / 'judge.json', encoding='utf-8')).items() if not k.startswith('_')}
    fields = ['season', 'road', 'ground', 'fence', 'poles', 'trolley', 'power', 'kerb', 'cars', 'kiosk']
    hit = {f: 0 for f in fields}
    loose = {f: 0 for f in fields}
    claims = misses = right = 0
    n = 0
    for key, truth in sorted(eye.items()):
        if key not in model:
            continue
        n += 1
        m = coarse(model[key])
        named_true = set(truth['species']) & NAMED
        named_said = m['species'] & NAMED
        right += len(named_true & named_said)
        claims += len(named_said - named_true)
        misses += len(named_true - named_said)
        line = []
        for f in fields:
            ok = m[f] == truth[f]
            hit[f] += ok
            loose[f] += ok or (LOOSE.get(m[f], m[f]) == LOOSE.get(truth[f], truth[f]))
            if not ok:
                line.append(f'{f}: {m[f]} (eye {truth[f]})')
        print(key, 'species said', sorted(m['species']), 'eye', sorted(truth['species']), '|', '; '.join(line))
    print(f'\nphotos {n}')
    for f in fields:
        print(f'  {f:8} {hit[f]}/{n}  loose {loose[f]}/{n}')
    print(f'  named species: right {right}, false claims {claims}, missed {misses}')


if __name__ == '__main__':
    main()
