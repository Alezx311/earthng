"""Run a lab probe in a running test session of the game and bring its stills back.

    python terrainlab/tools/ingame.py blocks vermont_farm [--drive] [--no-shots] [--user out/dev/session/user]

`blocks` stands the set of tools/make_blocks.py in the world (probes/p_blocks.lua) and copies
the stills into out/terrainlab/ingame/<sample>/, with one sheet per view (the variants side by side).
The session is the developer's (earthng/dev/dev.py start) unless --user names another.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import probe  # noqa: E402

LAB = Path(__file__).resolve().parents[1]
OUT = ROOT / 'out' / 'terrainlab' / 'ingame'


def sheets(folder: Path, sample: str, variants: list[str]) -> list[Path]:
    from PIL import Image, ImageDraw
    views = sorted({p.stem.split('-', 3)[3] for p in folder.glob(f'lab-{sample}-*-*.png') if len(p.stem.split('-', 3)) == 4})
    made = []
    for view in views:
        tiles = [(v, folder / f'lab-{sample}-{v}-{view}.png') for v in variants]
        tiles = [(v, Image.open(p).convert('RGB')) for v, p in tiles if p.exists()]
        if not tiles:
            continue
        w, h = tiles[0][1].size
        sheet = Image.new('RGB', (w * len(tiles) + 8 * (len(tiles) - 1), h), 'white')
        for k, (v, image) in enumerate(tiles):
            sheet.paste(image, (k * (w + 8), 0))
            ImageDraw.Draw(sheet).text((k * (w + 8) + 12, 10), v, fill=(255, 255, 255))
        path = folder / f'sheet-{view}.jpg'
        sheet.save(path, quality=88)
        made.append(path)
    return made


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('what', choices=('blocks', 'ground'))
    parser.add_argument('sample', help='blocks: the set of make_blocks.py; ground: a tag for the stills of the ground block round the car')
    parser.add_argument('--user', type=Path, default=ROOT / 'out' / 'dev' / 'session' / 'user')
    parser.add_argument('--drive', action='store_true', help='put the car on the first block')
    parser.add_argument('--no-shots', action='store_true')
    parser.add_argument('--sky', type=int, default=400)
    parser.add_argument('--time', type=float, default=.9, help="the game's time of day for the stills (0 noon, .5 midnight)")
    parser.add_argument('--timeout', type=float, default=900)
    parser.add_argument('--variants', default='base,synth,truth')
    args = parser.parse_args(argv)
    if args.what == 'ground':
        # the ground block as the game has it round the car (probes/p_ground.lua)
        head = f"LAB = {{tag = '{args.sample}', shots = {'false' if args.no_shots else 'true'}, time = {args.time}}}\n"
        code = head + (LAB / 'probes' / 'p_ground.lua').read_text(encoding='utf-8')
        print(probe.run(args.user, code, args.timeout))
        folder = OUT / f'ground-{args.sample}'
        folder.mkdir(parents=True, exist_ok=True)
        for path in (args.user / 'current' / 'screenshots').glob(f'ground-{args.sample}-*.png'):
            shutil.copy2(path, folder / path.name)
            print('still', folder / path.name)
        return 0
    head = (f"LAB = {{sample = '{args.sample}', shots = {'false' if args.no_shots else 'true'}, "
            f"drive = {'true' if args.drive else 'false'}, sky = {args.sky}, time = {args.time}}}\n")
    code = head + (LAB / 'probes' / 'p_blocks.lua').read_text(encoding='utf-8')
    shots = args.user / 'current' / 'screenshots'
    before = {p.name: p.stat().st_mtime for p in shots.glob(f'lab-{args.sample}-*.png')} if shots.exists() else {}
    print(probe.run(args.user, code, args.timeout))
    folder = OUT / args.sample
    folder.mkdir(parents=True, exist_ok=True)
    copied = 0
    for p in shots.glob(f'lab-{args.sample}-*.png'):
        if before.get(p.name) != p.stat().st_mtime:
            shutil.copy2(p, folder / p.name)
            copied += 1
    print(f'{copied} stills -> {folder}')
    for path in sheets(folder, args.sample, args.variants.split(',')):
        print('sheet', path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
