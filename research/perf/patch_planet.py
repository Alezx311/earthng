"""A planet with the working tree's Lua, made from an already built planet ZIP.

    python research/perf/patch_planet.py --base out/perf/planet-base.zip --out out/perf/planet-x.zip

Copies every entry of the base planet and replaces each file under mod/lua (and any other path
given with --also) with the working tree's copy. world.lua gets the base planet's language line,
as build_mod.build writes it. A full build_mod.build takes minutes; this takes seconds, so A/B
runs of Lua changes share every other byte of one planet.
"""
import argparse
import re
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[2]
MOD = HERE / 'mod'
WORLD_LUA = 'lua/ge/extensions/e2r/world.lua'


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--base', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--also', action='append', default=[], help='another mod/ path to take from the tree')
    p.add_argument('--overlay', type=Path, help="a folder of the planet's own paths that replace or add entries"
                   ' (research/perf/far_palette.py --out)')
    a = p.parse_args()
    tree = {src.relative_to(MOD).as_posix(): src for src in (MOD / 'lua').rglob('*.lua')}
    for extra in a.also:
        src = MOD / extra
        tree[src.relative_to(MOD).as_posix()] = src
    if a.overlay:
        for src in a.overlay.rglob('*'):
            if src.is_file() and not src.name.endswith('.tmp'):
                tree[src.relative_to(a.overlay).as_posix()] = src
    replaced, added = [], []
    tmp = a.out.with_suffix('.zip.tmp')
    with zipfile.ZipFile(a.base) as zin, zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as zout:
        lang = 'en'
        if WORLD_LUA in zin.namelist():
            m = re.search(r"local LANG = '(\w+)'", zin.read(WORLD_LUA).decode('utf8'))
            lang = m.group(1) if m else 'en'
        seen = set()
        for info in zin.infolist():
            name = info.filename
            seen.add(name)
            if name in tree:
                data = tree[name].read_bytes()
                if name == WORLD_LUA:
                    text = data.decode('utf8').replace("local LANG = 'uk'", f"local LANG = '{lang}'")
                    data = text.encode('utf8')
                if data != zin.read(name):
                    replaced.append(name)
                zout.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
            else:
                zout.writestr(info, zin.read(name), compress_type=info.compress_type)
        for name, src in sorted(tree.items()):
            if name not in seen:
                zout.writestr(name, src.read_bytes())
                added.append(name)
    tmp.replace(a.out)
    print('replaced', replaced)
    print('added', added)


if __name__ == '__main__':
    main()
