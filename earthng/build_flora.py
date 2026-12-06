"""The flora pack: FoliMesh models as the game's plants, in a mod ZIP of their own.

    python earthng/build_flora.py                       # every recipe: convert what is fetched, pack it
    python earthng/build_flora.py --fetch 20            # export up to 20 more models first
    python earthng/build_flora.py --region ukraine      # one recipe alone

A recipe (earthng/flora/<region>.json) names the species of a part of the world with their
FoliMesh slug, seed and age. earthng/folimesh.py exports each model once into data/folimesh/ (the
user's key, one download each); earthng/flora_mesh.py turns it into a Collada shape with the
game's levels of detail. This script does that for every fetched model of the recipes and writes

    data/flora/<pack>/art/shapes/earthng/flora/...          shapes, textures, materials
    data/flora/<pack>/art/shapes/earthng/flora/flora.json   species -> models (flora.lua reads it)
    out/flora/earthng_flora.zip                             the mod: beside earthng_planet.zip in mods/
    out/flora/blocks.json                                   the same list without the models: what
                                                            there is to build with, by place and layer

A shape goes into the pack with what the game cooked of it (its compiled .cdae and its imposter
sheets, earthng/flora_cook.py) where a test run has left that: a pack that bakes its imposters at
a landing reset the graphics device (flora_cook.py). The build says how many shapes are still raw.

The mod ZIP carries a shape as its .cdae alone, never the Collada .dae: FoliMesh licence 4(b)
forbids the models in a form anyone can open apart from EarthNG, and allows the game's own
runtime format (FoliMesh asked for exactly this, 5.12.2026). The game loads `<name>.cdae` for a
`<name>.dae` it does not find, as it does 187 shapes of its own levels, and flora.lua counts a
shape as there by either file. So the ZIP is refused while a shape is raw: without its .dae and
its imposters it would not load at all, or bake at the landing. `--with-dae` makes the local
pack of a cook run instead (out/flora/cook/), which is never published.

<pack> is the recipe's name, or `all` for every recipe in one pack (the default: the planet reads
one manifest). The planet works without the pack (the game's own trees stand in), and takes a
species' own models as soon as the pack has them. Nothing of it is in Git: the FoliMesh licence
(4a, 4b) does not allow the models in an open repository; the .dae and the GLB stay in data/.
"""
import argparse
import json
from pathlib import Path
import shutil
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import flora_cook  # noqa: E402
import flora_mesh  # noqa: E402
import flora_tint  # noqa: E402
import folimesh  # noqa: E402

DATA = ROOT / 'data' / 'flora'
ZIP = 'earthng_flora.zip'
STAMP = (2026, 11, 21, 0, 0, 0)
NOTICE = """EarthNG flora pack

Vegetation created with FoliMesh (https://folimesh.com), a procedural vegetation generator by
individual entrepreneur Voliansky Filipp Andriyovych, Kyiv. The models are licensed to the
maker of this pack under the FoliMesh License Agreement (https://folimesh.com/license) for use
inside EarthNG. They are not to be extracted, redistributed or resold separately from it.
"""


def shape_name(model, plant, source):
    """A shape's name: the recipe's species, another slug's own name where a variant has one,
    and the variant (seed, age)."""
    own = model['species'].replace('-', '_')
    variant = source.stem[len(own):]
    return model['name'] + ('_' + own if model['species'] != plant['slug'] else '') + variant


def build(region='all', cache=folimesh.CACHE, data=DATA, say=print, hero=True):
    """Convert every fetched model of a recipe (or of all of them); returns (pack folder, manifest)."""
    names = folimesh.regions() if region == 'all' else [region]
    pack = Path(data) / region
    art = pack / flora_mesh.ROOT.lstrip('/')
    if art.exists():
        shutil.rmtree(art)
    species = {}
    missing = 0
    for one in names:
        recipe = folimesh.recipe(one)
        for model in folimesh.wanted(recipe):
            plant = recipe['species'][model['name']]
            source = Path(cache) / f"{folimesh.slug_of(model['species'], model['seed'], model['age'], model['style'])}.glb"
            if not source.exists():
                missing += 1
                continue
            group = plant.get('group', 'trees')
            try:
                entry = flora_mesh.convert(source, pack, model['name'], shape_name(model, plant, source), group, hero=hero)
            except (ValueError, KeyError, OSError) as error:
                say(f'  {source.name}: {error}')
                continue
            entry.update(seed=model['seed'], age=model['age'], slug=model['species'])
            kept = species.setdefault(model['name'], {
                'latin': plant.get('latin', ''), 'uk': plant.get('uk', ''), 'slug': plant['slug'], 'group': group,
                'layer': plant.get('layer'), 'use': plant.get('use', []), 'region': one, 'models': []})
            kept['models'].append(entry)
            say(f"  {entry['shape'].rsplit('/', 1)[-1]:34s} {entry['height']:6.2f} m  {entry['triangles']}  a{entry['lods']}")
    cooked, raw = flora_cook.serve(pack) if region == 'all' else ([], [])
    manifest = {'schema': 2, 'region': region, 'regions': names, 'source': 'FoliMesh (folimesh.com), realistic style',
                'cooked': len(cooked), 'raw': len(raw), 'species': species}
    art.mkdir(parents=True, exist_ok=True)
    (art / 'flora.json').write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding='utf8')
    (art / 'NOTICE.txt').write_text(NOTICE, encoding='utf8')
    models = sum(len(s['models']) for s in species.values())
    say(f'{region}: {models} models of {len(species)} species; {missing} of the recipes not fetched yet')
    if region == 'all':
        say(f'cooked: {len(cooked)} shapes; raw (the game would bake them at a landing): {len(raw)}'
            + (': ' + ', '.join(rel.rsplit('/', 1)[-1][:-4] for rel in raw[:40]) if raw else ''))
    return pack, manifest


def blocks(manifest):
    """The pack as a list of building blocks, a model each, without anything of the model itself:
    {id, species, uk, latin, layer, use, height, radius, triangles}. The constructor's catalogue."""
    out = []
    for name, plant in manifest['species'].items():
        for model in plant['models']:
            out.append({'id': model['shape'].rsplit('/', 1)[-1][:-4], 'species': name, 'uk': plant.get('uk', ''),
                        'latin': plant.get('latin', ''), 'group': plant.get('group'), 'layer': plant.get('layer') or 'canopy',
                        'use': plant.get('use', []), 'region': plant.get('region'), 'height': model['height'],
                        'radius': model['radius'], 'triangles': model['triangles'], 'shape': model['shape']})
    out.sort(key=lambda b: (b['region'] or '', b['layer'], b['species'], b['id']))
    return out


class RawShapes(ValueError):
    """Shapes the game has not cooked yet: a ZIP without their .dae cannot carry them."""


def raw_shapes(pack):
    """The pack's shapes that lack their compiled .cdae or an imposter sheet (paths in the pack)."""
    pack = Path(pack)
    raw = []
    for dae in sorted((pack / 'art').rglob('*.dae')):
        parts = [dae.with_suffix('.cdae')] + [dae.with_name(dae.name + end) for end in ('.imposter.dds', '.imposter_normals.dds')]
        if not all(p.is_file() for p in parts):
            raw.append(dae.relative_to(pack).as_posix())
    return raw


def pack_zip(pack, out, changed=None, dae=False):
    """The pack folder as a mod ZIP: art/ at its root. A shape goes in as its compiled .cdae and
    imposters, without its Collada .dae (FoliMesh licence 4b); RawShapes if one is not cooked.
    dae: the .dae too, for a local cook run (never published). A texture goes in as its DDS
    alone where it has one (the game reads `name.color.dds` for a material's `name.color.png`).
    changed: {path in the pack: bytes} that go in instead of the folder's file (flora_tint.plan)."""
    changed = changed or {}
    if not dae:
        raw = raw_shapes(pack)
        if raw:
            raise RawShapes(f'{len(raw)} shapes are not cooked (no .cdae or imposter beside the .dae), so the pack '
                            f'cannot ship without their Collada files: cook them (flora_cook.py) or build with '
                            f'--with-dae for a cook run. ' + ', '.join(r.rsplit('/', 1)[-1] for r in raw[:12]))
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as z:
        for src in sorted((Path(pack) / 'art').rglob('*')):
            if not src.is_file() or (src.suffix.lower() == '.png' and src.with_suffix('.dds').exists()):
                continue
            if src.suffix.lower() == '.dae' and not dae:
                continue
            # textures are compressed already
            stored = src.suffix.lower() in ('.png', '.jpg')
            # one date for every file, as in the game's own archives: a shape newer than its
            # compiled copy or its imposter is cooked again
            rel = src.relative_to(pack).as_posix()
            entry = zipfile.ZipInfo(rel, date_time=STAMP)
            entry.compress_type = zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED
            z.writestr(entry, changed[rel] if rel in changed else src.read_bytes())
    temporary.replace(out)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--region', default='all', help="a recipe of earthng/flora/, or 'all' (the default)")
    parser.add_argument('--fetch', type=int, metavar='N', help='export up to N missing models first (one download each)')
    parser.add_argument('--reserve', type=int, default=0, help='downloads to leave on the balance')
    parser.add_argument('--no-hero', action='store_true', help="leave every model's level 0 out (a lighter pack)")
    parser.add_argument('--out', type=Path, help=f'the ZIP (default out/flora/{ZIP}; with --with-dae out/flora/cook/{ZIP})')
    parser.add_argument('--zip-only', action='store_true', help='zip the pack folder as it is built (no conversion)')
    parser.add_argument('--no-tint', action='store_true', help="the atlases' own leaf colours (flora_tint.py)")
    parser.add_argument('--with-dae', action='store_true',
                        help='keep the Collada shapes in the ZIP: the local pack of a cook run, never to publish (FoliMesh licence 4b)')
    a = parser.parse_args()
    a.out = a.out or ROOT / 'out' / 'flora' / ('cook' if a.with_dae else '.') / ZIP

    def write(pack, changed):
        try:
            return pack_zip(pack, a.out, changed, dae=a.with_dae)
        except RawShapes as error:
            raise SystemExit(str(error))

    if a.zip_only:
        pack = DATA / a.region
        changed = {} if a.no_tint else flora_tint.plan(pack)
        print(f'tint: {len(changed)} files')
        print(write(pack, changed))
        return
    if a.fetch:
        try:
            folimesh.fetch(folimesh.Client(), a.region, a.fetch, a.reserve)
        except folimesh.FoliMeshError as error:
            raise SystemExit(f'FoliMesh: {error}')
    pack, manifest = build(a.region, hero=not a.no_hero)
    if not manifest['species']:
        raise SystemExit('no models to pack: fetch some first (python earthng/build_flora.py --fetch 10)')
    listing = a.out.with_name('blocks.json')
    a.out.parent.mkdir(parents=True, exist_ok=True)
    listing.write_text(json.dumps(blocks(manifest), indent=1, ensure_ascii=False), encoding='utf8')
    changed = {} if a.no_tint else flora_tint.plan(pack)
    print(f'tint: {len(changed)} files')
    print(write(pack, changed))
    print(listing)


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf8')
    main()
