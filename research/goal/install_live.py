"""Put a planet into the live mods folder (on the user's word), as research/terrain/install_live.py does.

    python research/goal/install_live.py out/goal/planet-g6.zip

The archive is checked whole, copied under a name the game does not mount, flushed to the disk,
renamed over mods/earthng_planet.zip, then read back and compared: a copy cut short by a crash left
zeroed archives in mods once (23.11), and one bad ZIP unmounts them all. Country packs and add-ons
are not touched. Refuses while the game runs (it holds the mounted archive).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODS = Path(json.loads((ROOT / 'launcher.json').read_text(encoding='utf8'))['userfolder']) / 'mods'
NAME = 'earthng_planet.zip'


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 22), b''):
            h.update(block)
    return h.hexdigest()


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    src = Path(sys.argv[1])
    if not MODS.is_dir():
        sys.exit(f'no mods folder: {MODS}')
    tasks = subprocess.run(['tasklist'], capture_output=True, text=True, errors='replace').stdout
    if 'BeamNG.drive' in tasks:
        sys.exit('the game is running: close it first')
    with zipfile.ZipFile(src) as z:
        bad = z.testzip()
    if bad:
        sys.exit(f'{src}: broken entry {bad}')
    want = sha(src)
    dst, tmp = MODS / NAME, MODS / (NAME + '.part')
    was = f'{dst.stat().st_size} bytes, sha256 {sha(dst)[:16]}' if dst.exists() else 'new'
    with open(src, 'rb') as fin, open(tmp, 'wb') as fout:
        shutil.copyfileobj(fin, fout, 1 << 22)
        fout.flush()
        os.fsync(fout.fileno())
    if sha(tmp) != want:
        tmp.unlink()
        sys.exit('the copy differs from its source')
    os.replace(tmp, dst)
    if sha(dst) != want:
        sys.exit('the installed file differs from its source')
    with zipfile.ZipFile(dst) as z:
        entries = len(z.namelist())
        bad = z.testzip()
    print(f'{NAME}: {dst.stat().st_size} bytes, {entries} entries, broken {bad}, sha256 {want[:16]} (was {was})')


if __name__ == '__main__':
    main()
