"""Build the Earth2Road planet mod for BeamNG.drive (docs/NATIVE_MODS.md).

    .venv/Scripts/python.exe earthng/build_mod.py --out out/mod
    .venv/Scripts/python.exe earthng/build_mod.py --out out/mod --install %LOCALAPPDATA%/BeamNG/BeamNG.drive/current

Writes earthng_planet.zip with a carrier level, native Lua generator, offline map and
shared art. Install it alongside earthng_<country>.zip in the normal BeamNG mods folder.
No launcher or external runtime is required. --lang uk selects Ukrainian (English by default).
"""
import argparse
import io
import json
import math
import os
from pathlib import Path
import shutil
import zipfile

from PIL import Image, ImageDraw

import flow_art  # noqa: E402 (earthng/ is on sys.path for every caller)
import people_art  # noqa: E402
import traffic_art  # noqa: E402
from housekit import cook as housekit, cook_fronts as frontkit  # noqa: E402
import pin_art  # noqa: E402
import ped_body  # noqa: E402
import worker_vehicle  # noqa: E402
import blood_art  # noqa: E402
import turf_art  # noqa: E402
import town_art  # noqa: E402

HERE = Path(__file__).resolve().parent
MOD = HERE.parent / 'mod'
LEVEL = 'e2r_world'
PAD = (-3000.0, 0.0)
ZIP = 'earthng_planet.zip'

SKY = [
    {'class': 'ScatterSky', 'name': 'sunsky', 'azimuth': 142, 'elevation': 48, 'brightness': 0.85, 'castShadows': True,
     'flareType': 'BNG_Sunflare_2', 'flareScale': 3, 'moonEnabled': True, 'moonMat': 'Moon_Glow_Mat', 'moonScale': 0.06,
     'nightCubemap': 'BNG_Sky_02_cubemap', 'shadowDistance': 1400, 'shadowSoftness': 0.2, 'skyBrightness': 26,
     'texSize': 2048, 'ambientScale': [0.36, 0.4, 0.48, 1], 'colorize': [0.42, 0.55, 0.74, 1], 'colorizeAmount': 0.3,
     'fogScale': [0.55, 0.66, 0.82, 1], 'sunScale': [1, 0.97, 0.92, 1], 'mieScattering': 0.0018,
     'rayleighScattering': 0.0032, 'nightColor': [0.07, 0.08, 0.12, 1], 'nightFogColor': [0.09, 0.11, 0.16, 1]},
    {'class': 'CloudLayer', 'name': 'clouds', 'baseColor': [0.93, 0.94, 0.96, 1], 'coverage': 0.35, 'exposure': 0.5,
     'height': 4.5, 'position': [0, 0, 400], 'texture': 'art/skies/clouds/clouds_normal_displacement.png', 'windSpeed': 1.2,
     'Textures': [{'texDirection': [0.3, 0.1], 'texScale': 0.55, 'texSpeed': 0.0035},
                  {'texDirection': [0.2, 0.9], 'texScale': 0.75, 'texSpeed': 0.005},
                  {'texDirection': [0.1, 0.4], 'texScale': 0.95, 'texSpeed': 0.0065}]},
    # the game's own environment controls (time of day, rain, wind, weather presets of
    # core_weather) act on the level's first TimeOfDay/Precipitation/ForestWindEmitter: without
    # them those sliders did nothing here. Rain starts off; world.lua moves the sun to the landing.
    # The engine counts `day` from about the June solstice (measured at Kyiv, time 0.08: day 20 ->
    # 61 degrees, 110 -> 40, 200 -> 15, 290 -> 37): 'day 200' meant July but lit a green summer
    # world with the December sun, low, long-shadowed and blue (docs/VISUAL_1_0.md). Day 40 is mid
    # July. The hour is the dawn (23.11, the user: the default time, for its light): 0.757 is 6:09 by
    # Kyiv's clock, the sun 9 degrees up in the east-north-east (until then 0.16, an afternoon sun at
    # ~47 degrees). world.lua LIMIT.DAWN works the same hour out for every landing's own place and
    # knows this value as the level's untouched one (DAWN.level): change both together.
    {'class': 'TimeOfDay', 'name': 'tod', 'position': [0, 0, 0], 'axisTilt': 23.44, 'day': 40, 'dayLength': 1800,
     'latitude': 50.45, 'longitude': 30.52, 'play': False, 'startTime': 0.757, 'time': 0.757, 'version': 2},
    {'class': 'Precipitation', 'name': 'e2r_weather_rain', 'position': [0, 0, 0], 'dataBlock': 'rain_drop', 'numDrops': 0,
     'boxWidth': 50, 'boxHeight': 50, 'dropSize': 0.2, 'splashSize': 0.2, 'minSpeed': 0.35, 'maxSpeed': 0.4,
     'hitVehicles': True, 'useTurbulence': True},
    {'class': 'ForestWindEmitter', 'name': 'e2r_wind', 'position': [0, 0, 0], 'strength': 0.4},
    {'class': 'LevelInfo', 'name': 'theLevelInfo', 'canvasClearColor': [0.58, 0.66, 0.76, 255],      'fogAtmosphereHeight': 700,
     # 8 km clears the scheduled DEM horizon (native.lua). far.lua raises the far plane and
     # lightens the fog while its skirt is up, and puts it back on reset.
     'fogColor': [0.66, 0.71, 0.77, 1], 'fogDensity': 0.00015, 'globalEnviromentMap': 'BNG_Sky_02_cubemap', 'gravity': -9.81,
     'visibleDistance': 8000},
]


def pad_dae(size=60.0):
    h = size / 2
    pos = f'{-h} {-h} 0 {h} {-h} 0 {h} {h} 0 {-h} {h} 0'
    return f'''<?xml version="1.0" encoding="utf-8"?>
<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
<asset><unit name="meter" meter="1"/><up_axis>Z_UP</up_axis></asset>
<library_effects><effect id="e2r_world_pad-fx"><profile_COMMON><technique sid="common"><lambert><diffuse><color>0.5 0.5 0.5 1</color></diffuse></lambert></technique></profile_COMMON></effect></library_effects>
<library_materials><material id="e2r_world_pad" name="e2r_world_pad"><instance_effect url="#e2r_world_pad-fx"/></material></library_materials>
<library_geometries><geometry id="g0" name="g0"><mesh>
<source id="g0-pos"><float_array id="g0-pos-array" count="12">{pos}</float_array><technique_common><accessor source="#g0-pos-array" count="4" stride="3"><param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/></accessor></technique_common></source>
<source id="g0-uv"><float_array id="g0-uv-array" count="8">0 0 8 0 8 8 0 8</float_array><technique_common><accessor source="#g0-uv-array" count="4" stride="2"><param name="S" type="float"/><param name="T" type="float"/></accessor></technique_common></source>
<vertices id="g0-vtx"><input semantic="POSITION" source="#g0-pos"/></vertices>
<triangles material="e2r_world_pad" count="2"><input semantic="VERTEX" source="#g0-vtx" offset="0"/><input semantic="TEXCOORD" source="#g0-uv" offset="0" set="0"/><p>0 1 2 0 2 3</p></triangles>
</mesh></geometry></library_geometries>
<library_visual_scenes><visual_scene id="Scene"><node id="base00" name="base00"><node id="start01" name="start01"><node id="pad" name="pad"><instance_geometry url="#g0"><bind_material><technique_common><instance_material symbol="e2r_world_pad" target="#e2r_world_pad"/></technique_common></bind_material></instance_geometry></node></node></node></visual_scene></library_visual_scenes>
<scene><instance_visual_scene url="#Scene"/></scene></COLLADA>
'''


def far_white():
    """A flat albedo the far-view colours multiply. BeamNG tints baseColorMap by baseColorFactor."""
    img = Image.new('RGB', (4, 4), (255, 255, 255))
    out = io.BytesIO()
    img.save(out, 'PNG')
    return out.getvalue()


def preview():
    """A plain globe for the level list (no map data, no third-party art)."""
    img = Image.new('RGB', (512, 288), (14, 22, 40))
    d = ImageDraw.Draw(img)
    cx, cy, r = 256, 144, 118
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(30, 90, 160))
    for lat in range(-60, 61, 30):
        y = cy - r * math.sin(math.radians(lat))
        w = r * math.cos(math.radians(lat))
        d.line([cx - w, y, cx + w, y], fill=(90, 150, 210), width=1)
    for k in range(-2, 3):
        w = abs(r * math.sin(math.radians(k * 30)))
        d.ellipse([cx - w, cy - r, cx + w, cy + r], outline=(90, 150, 210))
    d.ellipse([cx + 22, cy - 66, cx + 34, cy - 54], fill=(230, 60, 50), outline=(255, 255, 255))
    out = io.BytesIO()
    img.save(out, 'JPEG', quality=90)
    return out.getvalue()


# the level in the Freeroam list: title, description, spawn point. Since 0.40 the list shows
# one tile per spawn point, named "<spawn point> (<title>)" with the spawn point's own preview.
INFO = {
    'uk': ('EarthNG - Планета', 'Оберіть установлену країну на мапі та висадіться. '
                                 'Lua генерує світ із даних активних earthng_<країна>.zip під час гри.', 'Вибір країни'),
    'en': ('EarthNG - Planet', 'Pick an installed country on the map and land there. '
                                 'Lua generates the world from active earthng_<country>.zip data packs while you drive.',
           'Country picker'),
}
WORLD_LUA = 'lua/ge/extensions/e2r/world.lua'


def level_files(lang='uk'):
    root = f'levels/{LEVEL}'
    title, description, spawn = INFO[lang]
    objects = [
        {'__parent': 'MissionGroup', 'class': 'SimGroup', 'name': 'Sky'},
        {'__parent': 'MissionGroup', 'class': 'SpawnSphere', 'dataBlock': 'SpawnSphereMarker', 'name': 'spawn_pad',
         'position': [PAD[0], PAD[1], 0.6], 'radius': 2},
        {'__parent': 'MissionGroup', 'class': 'TSStatic', 'name': 'e2r_world_pad_object',
         'shapeName': f'/{root}/art/pad.dae', 'position': [PAD[0], PAD[1], 0.0],
         'collisionType': 'Visible Mesh Final', 'decalType': 'Visible Mesh', 'useInstanceRenderData': True},
    ]
    return {
        f'{root}/info.json': json.dumps({
            'title': title, 'authors': 'Earth2Road', 'description': description,
            'defaultSpawnPointName': 'spawn_pad', 'size': [8192, 8192], 'previews': ['preview.jpg'],
            'spawnPoints': [{'name': spawn, 'objectname': 'spawn_pad', 'preview': 'preview.jpg'}]},
            ensure_ascii=False, indent=2),
        f'{root}/preview.jpg': preview(),
        f'{root}/main/items.level.json': json.dumps({'class': 'SimGroup', 'name': 'MissionGroup'}) + '\n',
        f'{root}/main/MissionGroup/items.level.json': ''.join(json.dumps(o) + '\n' for o in objects),
        f'{root}/main/MissionGroup/Sky/items.level.json': ''.join(json.dumps({**o, '__parent': 'Sky'}) + '\n' for o in SKY),
        f'{root}/art/pad.dae': pad_dae(),
        f'{root}/art/far_white.png': far_white(),
        f'{root}/art/main.materials.json': json.dumps({'e2r_world_pad': {
            'name': 'e2r_world_pad', 'mapTo': 'e2r_world_pad', 'class': 'Material', 'version': 1.5,
            'Stages': [{'baseColorMap': '/assets/materials/terrain/grass/groundmesh_grass2/groundmesh_grass_b.color.png',
                        'baseColorFactor': [0.55, 0.55, 0.5, 1], 'roughnessFactor': 0.9}, {}, {}, {}]}}, indent=2),
        **flow_art.level_files(LEVEL),
        **people_art.level_files(LEVEL),
        # the blood stains (their atlas takes the place of people_art's drawn one)
        **blood_art.level_files(LEVEL),
        # the fal models of the flow and the walkers, when they are cooked (data/traffic-art)
        **traffic_art.level_files(LEVEL),
        # the houses of the kit, when they are cooked (data/housekit)
        **housekit.level_files(LEVEL),
        # the feet and the balconies of its blocks of flats (data/frontkit)
        **frontkit.level_files(LEVEL),
        # the monuments of map points, when they are cooked (data/pin-art)
        **pin_art.level_files(LEVEL),
        **ped_body.vehicle_files(),
        # the bodiless vehicle a tile worker lives in (workers.lua)
        **worker_vehicle.vehicle_files(),
        # the hidden terrain block's layers, for the engine's grass (turf.lua), and their drawn
        # family for the land on the block where the game is installed here (turf_art.LAND)
        **turf_art.level_files(LEVEL, turf_art.stock_materials(), town_art.files()),
    }


def build(out, lang='en'):
    # Fail before writing a partial ZIP when building from a fresh source checkout.
    import fast_photo
    import fast_art
    import kyiv3d_cook
    shared = HERE.parent / 'data/art-distributable' / fast_art.VERSION
    if not (shared / 'packs.json').is_file() and not (fast_photo.TEXTURES / 'panelka_panels/albedo.jpg').is_file():
        raise FileNotFoundError('Planet assets are missing. Extract earthng-developer-assets.zip from the release '
                                'into the repository, or install the ready earthng_planet.zip. See docs/DEVELOPMENT.md.')
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / ZIP
    temporary = path.with_suffix('.zip.tmp')
    with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as z:
        for notice in ('LICENSE', 'THIRD_PARTY_NOTICES.md'):
            z.write(HERE.parent / notice, f'earthng/planet/{notice}')
        for src in sorted(MOD.rglob('*')):
            if not src.is_file():
                continue
            name = src.relative_to(MOD).as_posix()
            if name.startswith(kyiv3d_cook.FOLDER + '/'):
                continue                  # (as compiled shapes and textures, below)
            if name.startswith(('earthng/countries/', 'earthng/planet/maps/', 'earthng/planet/far/')) or name == 'earthng/planet/guide.json':
                raise ValueError(f'Regional data belongs in country/section packs: {name}')
            if name == WORLD_LUA:
                text = src.read_text(encoding='utf8')
                line = "local LANG = 'uk'"
                if text.count(line) != 1:
                    raise SystemExit(f'{WORLD_LUA}: no single "{line}" line to set the language')
                text = text.replace(line, f"local LANG = '{lang}'")
                z.writestr(name, text)
            else:
                z.write(src, name)
        for name, data in level_files(lang).items():
            z.writestr(name, data)
        # the Kyiv street pavilions as the game would compile them at the first look, 0.6-1.9 s a model
        for name, data in kyiv3d_cook.files(MOD / kyiv3d_cook.FOLDER).items():
            z.writestr(name, data)
        z.writestr('earthng/planet/manifest.json', json.dumps({
            'schemaVersion': 1, 'kind': 'earthng-planet', 'version': '1.5.0', 'natureVersion': 1,
            'countrySchemaVersion': 1, 'runtime': 'lua',
        }))
        import fast_art
        art = fast_art.prebuild(distributable=True)
        z.writestr('earthng/planet/materials.json', json.dumps(fast_art.planet_materials(fast_art.home_deco.built(art / 'real'))))
        for src in sorted(art.rglob('*')):
            if src.is_file() and src.suffix in ('.dds', '.json'):
                z.write(src, f'e2r_stream/fast-art/{fast_art.VERSION}/' + src.relative_to(art).as_posix())
        credits = fast_art.logo_credits()
        if credits:
            z.writestr('earthng/planet/LOGOS.md', credits)
        # the climate of every place (Köppen-Geiger, Beck et al. 2023, CC BY 4.0): biome.lua
        import build_climate
        climate = build_climate.build()
        for src in sorted(climate.glob('*.bin')):
            z.write(src, 'earthng/planet/climate/' + src.name)
        # how much of the woods of every place is coniferous (Copernicus Land Cover 2019, CC BY 4.0): biome.lua
        import build_woods
        for src in sorted(build_woods.build().glob('*.bin')):
            z.write(src, 'earthng/planet/woods/' + src.name)
        # the picker's offline base map (Natural Earth tiles and labels; PNGs are stored as is)
        import build_basemap
        base = build_basemap.build()
        for src in sorted(base.rglob('*')):
            if src.is_file() and src.suffix in ('.png', '.json'):
                z.write(src, 'earthng/planet/basemap/' + src.relative_to(base).as_posix(),
                        compress_type=zipfile.ZIP_STORED if src.suffix == '.png' else zipfile.ZIP_DEFLATED)
        # Regional maps, imagery and far rasters belong to their country/section ZIPs.
        # In particular, a developer's out/ must never become a planet dependency.
    import prepare_release
    prepare_release.check_planet(temporary)
    lost = prepare_release.unnamed_pin_sheets(temporary)
    if lost:
        print(f'WARNING: not a planet to release, {len(lost)} map point sheets have no material: data/fal/pin is not here')
    temporary.replace(path)
    return path


def install(source, target):
    """Put the planet into the game's mods folder whole or not at all.

    The game unmounts every ZIP mod when one ZIP in mods/ is not a valid archive. A plain copy cut
    short (23.11.2026: the machine went down in the middle of one) left half a planet under the
    planet's own name. So the bytes go to a name the game does not read, are flushed to the disk,
    and only then take the planet's name in one step.
    """
    source, target = Path(source), Path(target)
    partial = target.with_name(target.stem + '.installing')
    with open(source, 'rb') as src, open(partial, 'wb') as dst:
        shutil.copyfileobj(src, dst, 1 << 22)
        dst.flush()
        os.fsync(dst.fileno())
    if partial.stat().st_size != source.stat().st_size:
        size = partial.stat().st_size
        partial.unlink()
        raise SystemExit(f'{target}: the copy is {size} bytes, not {source.stat().st_size}')
    shutil.copystat(source, partial)
    os.replace(partial, target)
    return target


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--install', type=Path, help='BeamNG user folder (…/BeamNG.drive/current)')
    p.add_argument('--lang', choices=sorted(INFO), default='en')
    a = p.parse_args()
    path = build(a.out, a.lang)
    print(path)
    if a.install:
        mods = a.install / 'mods'
        mods.mkdir(parents=True, exist_ok=True)
        old = mods / 'earth2road_world.zip'
        if old.exists():
            backup = mods / 'earth2road_world.zip.disabled'
            if backup.exists():
                raise SystemExit(f'Old and backed-up legacy mods both exist; move {old} aside before installing')
            old.rename(backup)
            print('legacy mod backed up', backup)
        install(path, mods / ZIP)
        print('installed', mods / ZIP)


if __name__ == '__main__':
    main()
