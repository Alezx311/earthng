"""The street slots of a pack's palette from the model's street answers (vlm_street.py):
the trees planted (flora species) and the fences of the place, written into palette.json beside
the walls (palette.py).

A field goes in only where the model was right often enough on the photos read by eye
(judge.py): `--trust` lists the fields allowed.

The trees are added to the zone's own lists (flora.lua M.planted), and a species only where two
sources agree: the model named it on `--photos` photos or more, or on one and the area's OSM maps
`--mapped` trees or more of it (`--osm`). The model named 11 crowns of 159 on 20 photos (148
'unsure', none wrong); OSM's 976 species tags round Pryluzhna are 881 Lombardy poplars, one
mapper's rows. Neither is a mix to plant whole, so each confirmed species is `--weight` against
the zone's 100.

    python research/pryluzhna/palette_street.py out/pryluzhna/street-vlm.json out/pryluzhna/palette.json \
        --osm out/pryluzhna/area.osm.pbf --trust trees,fences
"""
import argparse
import json
import unicodedata
from collections import Counter
from pathlib import Path

# the model's names -> flora.lua species
SPECIES = {'lombardy_poplar': 'poplar_lombardy', 'black_poplar': 'poplar', 'birch': 'birch', 'linden': 'linden',
           'horse_chestnut': 'chestnut', 'maple': 'maple', 'willow': 'willow', 'ash': 'ash', 'walnut': 'walnut',
           'fruit_tree': 'fruit', 'pine': 'pine', 'spruce': 'spruce', 'thuja': 'thuja'}
SHRUBS = {'lilac': 'lilac', 'clipped_hedge': 'hedge'}
# OSM's Latin genus -> flora species (flora.lua M.GENUS, M.COLUMN)
COLUMN = ('pyramidalis', 'italica', 'fastigiata')
GENUS = {'populus': 'poplar', 'betula': 'birch', 'tilia': 'linden', 'acer': 'maple', 'aesculus': 'chestnut',
         'quercus': 'oak', 'salix': 'willow', 'picea': 'spruce', 'pinus': 'pine', 'thuja': 'thuja', 'juglans': 'walnut',
         'malus': 'fruit', 'prunus': 'fruit', 'pyrus': 'fruit', 'fraxinus': 'ash', 'syringa': 'lilac'}
# the model's fence -> the generator's fence kinds (generator.lua BLD.fenceKind); a sheet by its colour
FENCE = {'concrete_slab_wall': 'fence_wall', 'brick_wall': 'fence_brick', 'green_mesh': 'fence_mesh', 'grey_chain_link': 'fence_mesh',
         'wood_planks': 'fence_boards', 'metal_bars': 'fence_mesh', 'decorative_metal': 'fence_mesh', 'low_metal_bars': 'fence_mesh',
         'brick_pillars_with_sheet': 'fence_brick'}
SHEET = {'green': 'fence_prof_green', 'brown': 'fence_prof_brown', 'red': 'fence_prof_brown', 'grey': 'fence_prof_grey',
         'blue': 'fence_prof_grey', 'black': 'fence_prof_grey', 'white': 'fence_prof_grey'}


def osm_species(path):
    """natural=tree nodes by flora species (the Latin part of flora.lua M.ofTags)."""
    import osmium
    out = Counter()

    class H(osmium.SimpleHandler):
        def node(self, n):
            if n.tags.get('natural') != 'tree':
                return
            text = n.tags.get('species') or n.tags.get('genus') or n.tags.get('taxon') or ''
            text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
            first = text.split(' ')[0] if text else ''
            if first == 'populus' and any(c in text for c in COLUMN):
                out['poplar_lombardy'] += 1
            elif first in GENUS:
                out[GENUS[first]] += 1
    H().apply_file(str(path))
    return out


def words(counter, cap=99):
    top = max(counter.values())
    scale = cap / top if top > cap else 1
    return ' '.join(f'{k} {max(1, round(v * scale))}' for k, v in counter.most_common())


def main():
    p = argparse.ArgumentParser()
    p.add_argument('answers', type=Path)
    p.add_argument('palette', type=Path)
    p.add_argument('--trust', default='trees,fences')
    p.add_argument('--osm', type=Path)
    p.add_argument('--photos', type=int, default=2)
    p.add_argument('--mapped', type=int, default=50)
    p.add_argument('--weight', type=int, default=15)
    a = p.parse_args()
    trust = set(a.trust.split(','))
    rows = json.loads(a.answers.read_text(encoding='utf-8'))
    trees, seen, fences, unsure = Counter(), Counter(), Counter(), 0
    for key, row in sorted(rows.items()):
        g, s = row.get('green') or {}, row.get('street') or {}
        for name, n in (g.get('trees') or {}).items():
            if name == 'unsure_broadleaf':
                unsure += n or 0
            elif n and name in SPECIES:
                trees[SPECIES[name]] += min(n, 10)
                seen[SPECIES[name]] += 1
        for name, n in (g.get('shrubs') or {}).items():
            if n and name in SHRUBS:
                trees[SHRUBS[name]] += min(n, 5)
                seen[SHRUBS[name]] += 1
        for slot in ('fence_main', 'fence_second'):
            kind = s.get(slot)
            if kind == 'corrugated_sheet':
                fences[SHEET.get(s.get('fence_colour'), 'fence_prof_grey')] += 2 if slot == 'fence_main' else 1
            elif kind in FENCE:
                fences[FENCE[kind]] += 2 if slot == 'fence_main' else 1
    mapped = osm_species(a.osm) if a.osm else Counter()
    confirmed = sorted(k for k in seen if seen[k] >= a.photos or mapped[k] >= a.mapped)
    palette = json.loads(a.palette.read_text(encoding='utf-8')) if a.palette.exists() else {}
    slots = palette.setdefault('palette', {})
    if 'trees' in trust:
        slots.pop('trees', None)
        if confirmed:
            slots['trees'] = ' '.join(f'{k} {a.weight}' for k in confirmed)
    if 'fences' in trust and fences:
        slots['fences'] = words(fences)
    palette['street'] = {'trees': dict(trees), 'photos': dict(seen), 'osm': dict(mapped.most_common(12)),
                         'confirmed': confirmed, 'unsure_crowns': unsure, 'fences': dict(fences), 'trust': sorted(trust)}
    a.palette.write_text(json.dumps(palette, ensure_ascii=False, indent=1), encoding='utf-8')
    print('trees', slots.get('trees'), '| named on photos', dict(seen), '| OSM', dict(mapped.most_common(5)), '| unsure', unsure)
    print('fences', slots.get('fences'))


if __name__ == '__main__':
    main()
