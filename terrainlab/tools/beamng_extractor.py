"""Stock BeamNG levels as terrain samples: heights, material layers, roads, water.

Reads the level archives of the installed game in place (nothing of the game is copied into the
repository) and writes one sample set per level into data/terrainlab/beamng/ (ignored by Git):

    <level>.npz    heights   float32 [n, n] metres above the level's zero, row 0 south
                   layers    uint8   [n, n] index into meta['materials'] (255: hole)
    <level>.json   meta: square size, origin, material names with ground model and annotation,
                   decal roads (nodes x, y, z, width), mesh roads, water levels

    python terrainlab/tools/beamng_extractor.py                 every level with a terrain
    python terrainlab/tools/beamng_extractor.py italy Utah      named levels
    python terrainlab/tools/beamng_extractor.py --list          what the game has

.ter version 9: u8 version, u32 size, u16 heights[size^2] (row 0 south), u8 layer[size^2],
u32 count, names as u8 length + bytes. Height = block z + value * maxHeight / 65535.
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'data' / 'terrainlab' / 'beamng'
GAME_CANDIDATES = (
    r'C:\Program Files (x86)\Steam\steamapps\common\BeamNG.drive',
    r'D:\SteamLibrary\steamapps\common\BeamNG.drive',
    r'E:\SteamLibrary\steamapps\common\BeamNG.drive',
    r'F:\SteamLibrary\steamapps\common\BeamNG.drive',
)
ROAD_CLASSES = ('DecalRoad', 'MeshRoad')
WATER_CLASSES = ('WaterPlane', 'WaterBlock', 'River')


def game_folder(given: str | None = None) -> Path:
    for candidate in (given, os.environ.get('BEAMNG_GAME'), *GAME_CANDIDATES):
        if candidate and (Path(candidate) / 'content' / 'levels').is_dir():
            return Path(candidate)
    raise SystemExit('BeamNG.drive not found: pass --game or set BEAMNG_GAME')


def level_archives(game: Path) -> dict[str, Path]:
    return {p.stem: p for p in sorted((game / 'content' / 'levels').glob('*.zip'))}


def read_ter(data: bytes) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """(u16 heights [n, n], u8 layers [n, n], material names) of a version 9 .ter."""
    version, size = struct.unpack_from('<BI', data, 0)
    # 7 (older levels) has the same layout up to the names
    if version not in (7, 8, 9):
        raise ValueError(f'.ter version {version}, expected 7-9')
    count = size * size
    if len(data) < 5 + count * 3 + 4:
        raise ValueError(f'.ter of {len(data)} bytes is short for size {size}')
    heights = np.frombuffer(data, '<u2', count, 5).reshape(size, size)
    layers = np.frombuffer(data, 'u1', count, 5 + count * 2).reshape(size, size)
    at = 5 + count * 3
    (names_n,) = struct.unpack_from('<I', data, at)
    at += 4
    names = []
    for _ in range(names_n):
        length = data[at]
        names.append(data[at + 1:at + 1 + length].decode('utf-8', 'replace'))
        at += 1 + length
    return heights, layers, names


def level_objects(archive: zipfile.ZipFile, level: str):
    """Every object of the level's MissionGroup (items.level.json holds one JSON a line)."""
    prefix = f'levels/{level}/main/'.lower()
    for name in archive.namelist():
        if name.lower().startswith(prefix) and name.endswith('items.level.json'):
            for line in archive.read(name).decode('utf-8', 'replace').splitlines():
                line = line.strip()
                if line.startswith('{'):
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError:
                        continue


def terrain_materials(archive: zipfile.ZipFile, level: str) -> dict[str, dict]:
    """internalName -> the fields a generator needs: ground model, annotation, texture paths."""
    found = {}
    for name in archive.namelist():
        low = name.lower()
        if low.startswith(f'levels/{level}/'.lower()) and low.endswith('art/terrains/main.materials.json'):
            try:
                defs = json.loads(archive.read(name).decode('utf-8', 'replace'))
            except json.JSONDecodeError:
                continue
            for item in defs.values():
                if isinstance(item, dict) and item.get('class') == 'TerrainMaterial':
                    found[item.get('internalName') or item.get('name')] = {
                        key: item[key] for key in (
                            'groundmodelName', 'annotation', 'baseColorDetailTex', 'baseColorMacroTex',
                            'normalDetailTex', 'heightDetailTex', 'roughnessDetailTex', 'aoDetailTex',
                            'detailDistances', 'macroDistances', 'baseColorBaseTex') if key in item}
    return found


def extract(level: str, path: Path, out: Path) -> dict | None:
    with zipfile.ZipFile(path) as archive:
        names = {n.lower(): n for n in archive.namelist()}
        block, roads, waters = None, [], []
        for item in level_objects(archive, level):
            cls = item.get('class')
            if cls == 'TerrainBlock' and item.get('terrainFile'):
                block = block or item
            elif cls in ROAD_CLASSES and item.get('nodes'):
                roads.append({'class': cls, 'material': item.get('material') or item.get('topMaterial'),
                              'nodes': item['nodes'], 'overObjects': item.get('overObjects', False),
                              'drivability': item.get('drivability')})
            elif cls in WATER_CLASSES:
                waters.append({'class': cls, 'position': item.get('position'), 'scale': item.get('scale'),
                               'nodes': item.get('nodes')})
        if not block:
            return None
        ter = names.get(block['terrainFile'].lstrip('/').lower())
        if not ter:
            return None
        raw, layers, mats = read_ter(archive.read(ter))
        square = float(block.get('squareSize', 1))
        top = float(block.get('maxHeight', 2048))
        origin = [float(v) for v in block.get('position', (0, 0, 0))]
        heights = (raw.astype(np.float32) * (top / 65535.0) + origin[2]).astype(np.float32)
        defs = terrain_materials(archive, level)
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / f'{level}.npz', heights=heights, layers=layers)
    meta = {
        'level': level, 'size': int(raw.shape[0]), 'square': square, 'origin': origin, 'maxHeight': top,
        'step_m': top / 65535.0,
        'materials': [{'name': n, **defs.get(n, {})} for n in mats],
        'roads': roads, 'waters': waters,
    }
    (out / f'{level}.json').write_text(json.dumps(meta), encoding='utf-8')
    return meta


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('levels', nargs='*')
    parser.add_argument('--game')
    parser.add_argument('--out', type=Path, default=OUT)
    parser.add_argument('--list', action='store_true')
    args = parser.parse_args(argv)
    archives = level_archives(game_folder(args.game))
    if args.list:
        print('\n'.join(archives))
        return 0
    wanted = args.levels or list(archives)
    for level in wanted:
        path = archives.get(level)
        if not path:
            print(f'{level}: no such level', file=sys.stderr)
            continue
        try:
            meta = extract(level, path, args.out)
        except (ValueError, struct.error, KeyError) as error:
            print(f'{level}: {error}')
            continue
        if not meta:
            print(f'{level}: no terrain')
            continue
        n, sq = meta['size'], meta['square']
        print(f"{level}: {n}x{n} @ {sq:g} m = {n * sq / 1000:.2f} km, height step {meta['step_m'] * 100:.2f} cm, "
              f"{len(meta['materials'])} layers, {len(meta['roads'])} roads, {len(meta['waters'])} waters")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
