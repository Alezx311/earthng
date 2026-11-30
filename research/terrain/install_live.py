"""Put the night's planet and the far-view add-on into the live mods folder (on the user's word).

    python research/terrain/install_live.py

out/terrain/planet-final.zip -> mods/earthng_planet.zip, out/terrain/packs/earthng_ukraine_far.zip ->
mods/earthng_ukraine_far.zip. Each is checked (a whole archive), copied under a name the game does
not mount, flushed to the disk and renamed over the old file, then read back and compared: a copy
cut short by a crash left zeroed archives in mods once (23.11), and one bad ZIP unmounts them all.
The country pack itself is not replaced: the add-on carries its far view.
"""
import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODS = Path(json.loads((ROOT / 'launcher.json').read_text(encoding='utf8'))['userfolder']) / 'mods'
FILES = (
    (ROOT / 'out/terrain/planet-final.zip', 'earthng_planet.zip'),
    (ROOT / 'out/terrain/packs/earthng_ukraine_far.zip', 'earthng_ukraine_far.zip'),
)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 22), b''):
            h.update(block)
    return h.hexdigest()


def main():
    if not MODS.is_dir():
        sys.exit(f'no mods folder: {MODS}')
    for src, name in FILES:
        with zipfile.ZipFile(src) as z:
            bad = z.testzip()
        if bad:
            sys.exit(f'{src}: broken entry {bad}')
        want = sha(src)
        dst = MODS / name
        tmp = MODS / (name + '.part')
        with open(src, 'rb') as fin, open(tmp, 'wb') as fout:
            shutil.copyfileobj(fin, fout, 1 << 22)
            fout.flush()
            os.fsync(fout.fileno())
        if sha(tmp) != want:
            tmp.unlink()
            sys.exit(f'{name}: the copy differs from its source')
        was = f'{dst.stat().st_size} bytes' if dst.exists() else 'new'
        os.replace(tmp, dst)
        with zipfile.ZipFile(dst) as z:
            entries = len(z.namelist())
        print(f'{name}: {dst.stat().st_size} bytes, {entries} entries, sha256 {want[:16]} (was {was})')


if __name__ == '__main__':
    main()
