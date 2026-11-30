"""A copy of a country pack with the far view's rasters added (build_country._add_far, the native
Map Builder's `far` stage: no network, from the pack's own cells).

    python research/terrain/add_far.py <earthng_ukraine.zip> out/terrain/packs/earthng_ukraine.zip

The live Ukraine pack (13.11.2026) was built before packs carried the far view: far.lua says
'no far data' there, and from Hoverla's summit the land past the far ring was an empty plane
(out/terrain/hov-summit-b7, 30.11). The source pack is only read.
"""
import shutil
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import build_country  # noqa: E402


def main():
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix('.zip.tmp')
    t = time.time()
    shutil.copy2(src, tmp)
    print(f'copied {src.stat().st_size / 1e9:.2f} GB in {time.time() - t:.0f} s', flush=True)
    t = time.time()
    build_country._add_far(tmp, lambda text: print(text, flush=True), required=True)
    with zipfile.ZipFile(tmp) as archive:
        far = [n for n in archive.namelist() if '/far/' in n]
    tmp.replace(dst)
    print(f'far view: {len(far)} files in {time.time() - t:.0f} s -> {dst} ({dst.stat().st_size / 1e9:.2f} GB)')


if __name__ == '__main__':
    main()
