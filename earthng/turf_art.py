"""The level's terrain materials for the engine's grass (mod/lua/ge/extensions/e2r/turf.lua).

The game's dense grass (GroundCover) grows only on a TerrainBlock, on the squares of the terrain
materials its types name. EarthNG's ground is its own mesh, so turf.lua keeps one small
TerrainBlock under the car that is never drawn: its heights are the ground's and its layer map
says where the lawn is and of which kind. These are the layers: materials with nothing to show
(flat maps, the smallest the engine takes without resizing them at every rebuild), a ground model
each and a name. They are part of the level, not made at run time: a TerrainMaterial made in Lua
cost about a second at every material update (BeamNG.Earth's finding, terrain.lua).
"""
import io
import json
import os
import uuid
import zipfile
from pathlib import Path

from PIL import Image

SIZE = 256                      # px of every map: the texture set's slots
TEXTURE_SET = 'e2rTurfTextureSet'
# layer (the TerrainMaterial's name; its place here is its number in the block's layer map):
# what the tyres feel, should a wheel ever reach the hidden block
LAYERS = (('e2rTurfNone', 'DIRT'), ('e2rTurfGrass', 'GRASS'), ('e2rTurfLush', 'GRASS'), ('e2rTurfDry', 'GRASS'),
          ('e2rTurfCrop', 'GRASS'),
          # a wood's floor under broadleaves and under conifers (generator.lua lawnCarpet)
          ('e2rTurfForest', 'DIRT'), ('e2rTurfPine', 'DIRT'),
          # the roadside: the squares within 3 m of a road (generator.lua VEG.verge)
          ('e2rTurfVerge', 'GRASS'),
          # bare slopes of the block that is the land itself (generator.lua VEG.fine)
          ('e2rTurfRock', 'ROCK'), ('e2rTurfRocky', 'ROCKYDIRT'),
          # and its other bare grounds: sand, mud, scree, the worn patches of a meadow
          ('e2rTurfSand', 'SAND'), ('e2rTurfMud', 'MUD'), ('e2rTurfScree', 'GRAVEL'), ('e2rTurfWorn', 'DIRT'),
          # a town's mown lawn and its trodden earth (generator.lua VEG.townGround)
          ('e2rTurfTown', 'GRASS'), ('e2rTurfTrod', 'DIRT'))
MAPS = {'b': (96, 104, 70), 'nm': (128, 128, 255), 'r': (236, 236, 236), 'ao': (255, 255, 255), 'h': (128, 128, 128)}
# The block as the drawn land (turf.lua M.GROUND, the player's 'groundBlock' option): a second
# family of the same layers, e2rLand<...>, that can be looked at, with a texture set of its own.
# Each borrows the detail and macro maps of a stock East Coast USA terrain material by path (the
# game's own files in the player's install: nothing of them is in the planet) and has a flat base
# colour of its own. A second family, not the first one made real: the engine cooks a block's real
# maps into the profile's cache at the block's first file (8 s with these), and the hidden block of
# the grass is every player's; the land's is theirs who switch it on.
# The colours are a temperate meadow's and wood's seen from above: grass three ways, two wood
# floors, and the bare grounds apart in hue as well as in value.
# A wood's floor is darker than its litter is in the sun: from above it is seen in its crowns'
# shade, which the block does not have (5.12: 76 66 48 and 90 72 50 read as bright ochre through
# a wood's gaps at Holosiiv; now a shaded litter with the herbs' green in it).
# (17.12, the user: "such saturated greens do not exist"; "a grass texture over the ground, what
# for? The ground itself will have relief, and grass grows on it anyway.") The grass layers are the
# soil under the engine's grass: West Coast USA's earth with litter, stems and small leaves
# (t_dirt_vegetation), the verge its trodden dry grass (t_dirt_dry_grass), not East Coast's
# pictures of blades. Their colours are a meadow's floor, olive at a saturation of a third: the
# lush layer had 0.5 and drew Glen Coe's hollows acid green (64 87 42 in Scotland's palette).
# Through Scotland's gain the grass layer is the far ring's ground (87 82 56), so the two meet.
# A source is the East Coast's material by name, or another level's as 'level:name'.
LAND_SET = 'e2rLandTextureSet'
LAND_LEVEL = 'east_coast_usa'
LAND = {
    'None': ('Dirt', (104, 90, 70)), 'Grass': ('west_coast_usa:Forest', (90, 92, 62)),
    'Lush': ('west_coast_usa:Forest', (76, 84, 56)),
    'Dry': ('dirt_grass', (114, 112, 70)), 'Crop': ('dirt_grass', (148, 132, 84)),
    'Forest': ('forest_floor', (58, 54, 38)), 'Pine': ('forest_floor', (68, 58, 42)),
    'Verge': ('west_coast_usa:grass', (96, 96, 66)),
    'Rock': ('ROCK', (120, 118, 114)), 'Rocky': ('RockyDirt', (112, 100, 84)), 'Sand': ('Dirt', (192, 174, 134)),
    'Mud': ('Mud', (78, 66, 52)), 'Scree': ('rocks_large', (128, 124, 116)), 'Worn': ('dirt_grass', (118, 104, 74)),
    # A courtyard's mown lawn (19.12, Pryluzhna's photos) is the soil under its grass too, as the
    # meadow's (21.12, the user on the lawn painted green with a grey grain of its own: the colours
    # and the texture look weak; grow the grass on bare earth with a good texture, as the country
    # does, and keep the painted lawn as an option). Its short dense blades are the lawn
    # (turf.lua M.TOWN). The painted lawn is the same layer in LAWN's colour (palette.lua
    # M.lawnPaint, the player's switch): the layer's hue is that colour alone and the engine's
    # light adds blue to it: (76, 85, 60) drew a teal lawn at noon, (96, 98, 36) a bright
    # yellow-green one (the dev session at Pryluzhna, 21.12: sunlit 86 124 95 and 136 145 66 on
    # the screen); blue well under half of the green keeps it a lawn: 101 129 67 on the screen.
    # The trodden earth of its lines is grey-brown, not the meadow's sandy worn ground, with a
    # detail map of its own (town_art.py, data/textures/own_town).
    'Town': ('west_coast_usa:Forest', (90, 92, 62)), 'Trod': ('dirt_grass', (100, 91, 79)),
}
LAWN = (80, 88, 36)
# the layers whose detail maps are town_art.py's, and how strong: colour grain, height, normal, roughness
OWN_DETAIL = {'Trod': (.7, .8, 1.0, .7)}
GAME_CANDIDATES = (
    r'C:\Program Files (x86)\Steam\steamapps\common\BeamNG.drive',
    r'D:\SteamLibrary\steamapps\common\BeamNG.drive',
    r'E:\SteamLibrary\steamapps\common\BeamNG.drive',
)
_SLOTS = (('baseColor', 'b'), ('normal', 'nm'), ('roughness', 'r'), ('ao', 'ao'), ('height', 'h'))


def _png(rgb):
    out = io.BytesIO()
    Image.new('RGB', (SIZE, SIZE), rgb).save(out, 'PNG')
    return out.getvalue()


def _id(name):
    # the same file from the same sources: no random ids
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'earthng/turf/' + name))


def material(root, name, ground):
    m = {'name': name, 'internalName': name, 'class': 'TerrainMaterial', 'persistentId': _id(name),
         'groundmodelName': ground, 'detailDistances': [0, 0, 30, 60], 'macroDistances': [0, 10, 100, 3000],
         'baseColorDetailStrength': [0, 0], 'normalDetailStrength': [0, 0], 'roughnessDetailStrength': [0, 0],
         'aoDetailStrength': [0, 0], 'baseColorMacroStrength': [0, 0], 'normalMacroStrength': [0, 0],
         'roughnessMacroStrength': [0, 0]}
    for slot, suffix in _SLOTS:
        path = f'/{root}/art/terrains/turf_{suffix}.png'
        for part, size in (('Base', SIZE), ('Detail', 2), ('Macro', 64)):
            m[f'{slot}{part}Tex'] = path
            m[f'{slot}{part}TexSize'] = size
    return m


def land_name(name):
    """The drawn family's name of a layer: e2rTurfGrass -> e2rLandGrass."""
    return 'e2rLand' + name[len('e2rTurf'):]


def find_game(given=None):
    """The installed game's folder, or None: --game, BEAMNG_GAME, the usual Steam places."""
    for candidate in (given, os.environ.get('BEAMNG_GAME'), *GAME_CANDIDATES):
        if candidate and (Path(candidate) / 'content' / 'levels' / f'{LAND_LEVEL}.zip').is_file():
            return Path(candidate)
    return None


def stock_materials(game=None):
    """{'materials': {internalName: definition}, 'set': the level's texture set} of the stock level the
    land's layers borrow from, read from the installed game; None without the game."""
    game = find_game(game)
    if not game:
        return None
    def read(level):
        with zipfile.ZipFile(game / 'content' / 'levels' / f'{level}.zip') as archive:
            return json.loads(archive.read(f'levels/{level}/art/terrains/main.materials.json'))
    defs = read(LAND_LEVEL)
    materials = {v.get('internalName'): v for v in defs.values() if isinstance(v, dict) and v.get('class') == 'TerrainMaterial'}
    sets = [v for v in defs.values() if isinstance(v, dict) and v.get('class') == 'TerrainMaterialTextureSet']
    # another level's material: 'level:name'
    for level in sorted({source.split(':')[0] for source, _ in LAND.values() if ':' in source}):
        try:
            other = read(level)
        except (OSError, KeyError, ValueError):
            return None
        for v in other.values():
            if isinstance(v, dict) and v.get('class') == 'TerrainMaterial':
                materials[f"{level}:{v.get('internalName')}"] = v
    if not sets or any(source not in materials for source, _ in LAND.values()):
        return None
    return {'materials': materials, 'set': sets[0]}


def land_files(root, stock, town=None):
    """(definitions, {path: bytes}) of the drawn family for a level, from stock_materials(). town:
    town_art.files(), the detail maps of the layers that have their own (OWN_DETAIL)."""
    defs, files = {}, {}
    for name, ground in LAYERS:
        suffix = name[len('e2rTurf'):]
        source, colour = LAND[suffix]
        src = stock['materials'][source]
        own = land_name(name)
        m = {'name': own, 'internalName': own, 'class': 'TerrainMaterial', 'persistentId': _id(own), 'groundmodelName': ground}
        for key, value in src.items():
            # the base maps span the whole block: flat ones of our own
            if key in m or key == 'annotation' or 'Base' in key:
                continue
            m[key] = value
        own_maps = town.get(suffix) if town and suffix in OWN_DETAIL else None
        if own_maps:
            metres, maps = own_maps
            sb, sh, sn, sr = OWN_DETAIL[suffix]
            for slot, short, strength in (('baseColor', 'b', sb), ('height', 'h', sh), ('normal', 'nm', sn),
                                          ('roughness', 'r', sr)):
                path = f'{root}/art/terrains/town_{suffix.lower()}_{short}.png'
                files[path] = maps[short]
                m[f'{slot}DetailTex'], m[f'{slot}DetailTexSize'] = '/' + path, metres
                m[f'{slot}DetailStrength'] = [strength, 0]
            # (its ao stays the source's: the set wants every detail map at 1024 px, and the flat
            # 256 px one of the hidden block's made the engine drop the layer's detail, 19.12)
            m['aoDetailTexSize'] = metres
            m['detailDistances'] = [0, 0, 40, 80]
        base = f'{root}/art/terrains/land_b_{suffix.lower()}.png'
        files[base] = _png(colour)
        m['baseColorBaseTex'], m['baseColorBaseTexSize'] = '/' + base, SIZE
        for slot, short in _SLOTS[1:]:
            m[f'{slot}BaseTex'], m[f'{slot}BaseTexSize'] = f'/{root}/art/terrains/turf_{short}.png', SIZE
        defs[own] = m
    detail, macro = stock['set'].get('detailTexSize') or [1024, 1024], stock['set'].get('macroTexSize') or [1024, 1024]
    defs[LAND_SET] = {'name': LAND_SET, 'class': 'TerrainMaterialTextureSet', 'persistentId': _id(LAND_SET),
                      'baseTexSize': [SIZE, SIZE], 'detailTexSize': list(detail), 'macroTexSize': list(macro)}
    return defs, files


def level_files(level, stock=None, own=None):
    """{path in the planet ZIP: bytes or text} of the turf's terrain assets for a level. stock
    (stock_materials()): with it the planet also has the drawn family of the layers (LAND)."""
    root = f'levels/{level}'
    defs = {name: material(root, name, ground) for name, ground in LAYERS}
    defs[TEXTURE_SET] = {'name': TEXTURE_SET, 'class': 'TerrainMaterialTextureSet', 'persistentId': _id(TEXTURE_SET),
                         'baseTexSize': [SIZE, SIZE], 'detailTexSize': [SIZE, SIZE], 'macroTexSize': [SIZE, SIZE]}
    files = {}
    if stock:
        land, files = land_files(root, stock, own)
        defs.update(land)
    files[f'{root}/art/terrains/main.materials.json'] = json.dumps(defs, indent=1)
    for suffix, rgb in MAPS.items():
        files[f'{root}/art/terrains/turf_{suffix}.png'] = _png(rgb)
    return files
