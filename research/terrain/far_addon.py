"""The far view of a pack as an add-on ZIP beside it (the pack itself is not touched).

    python research/terrain/far_addon.py --from-pack out/terrain/packs/earthng_ukraine.zip --out out/terrain/packs/earthng_ukraine_far.zip
    python research/terrain/far_addon.py --pack <earthng_ukraine.zip> --region e0240-n480 --region e0240-n470 \
        --into out/terrain/packs/earthng_ukraine_far.zip [--preview out/terrain/far-new]

--from-pack: every far/ entry of a pack that has them, copied into a new add-on.
--pack with --region: those regions built again by the native Map Builder (rust/target/release, the
tree's far_tex.rs) and put into the add-on in place of their old files. The live Ukraine pack has no
far view of its own (13.11), so the add-on's files are the only ones the game finds:
earthng/countries/<country>/far/<region>.bin, .color.dds, _r.data.dds.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import native_tool  # noqa: E402

SUFFIXES = ('.bin', '.color.dds', '_r.data.dds')


def write(path, files):
    tmp = path.with_suffix('.zip.tmp')
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as out:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2020, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o600 << 16
            out.writestr(info, files[name])
    tmp.replace(path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--from-pack', type=Path)
    p.add_argument('--out', type=Path)
    p.add_argument('--pack', type=Path)
    p.add_argument('--region', action='append', default=[])
    p.add_argument('--into', type=Path)
    p.add_argument('--preview', type=Path, help='a folder for the regions\' colour maps as PNG pictures')
    a = p.parse_args()
    if a.from_pack:
        with zipfile.ZipFile(a.from_pack) as z:
            files = {n: z.read(n) for n in z.namelist() if '/far/' in n and n.endswith(SUFFIXES)}
        a.out.parent.mkdir(parents=True, exist_ok=True)
        write(a.out, files)
        print(f'{len(files)} far files -> {a.out} ({a.out.stat().st_size / 1e6:.0f} MB)')
        return
    exe = native_tool.tool()
    if exe is None:
        sys.exit('no native Map Builder (cargo build --release in rust/)')
    with zipfile.ZipFile(a.into) as z:
        files = {n: z.read(n) for n in z.namelist()}
    root = next(iter(files)).rsplit('/far/', 1)[0] + '/far/'
    with tempfile.TemporaryDirectory(prefix='earthng-far-') as folder:
        cmd = [str(exe), 'far', str(a.pack), '--out', folder]
        for region in a.region:
            cmd += ['--region', region]
        if a.preview:
            cmd.append('--preview')
        done = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8')
        if done.returncode:
            sys.exit(done.stderr[-2000:])
        for line in done.stdout.splitlines():
            info = json.loads(line)
            print(f"far view {info['region']}: {info['cells']} cells")
        for path in Path(folder).iterdir():
            if path.name.endswith(SUFFIXES):
                files[root + path.name] = path.read_bytes()
            elif a.preview and path.suffix == '.ppm':
                from PIL import Image
                a.preview.mkdir(parents=True, exist_ok=True)
                Image.open(path).save(a.preview / (path.stem + '.png'))
    write(a.into, files)
    print(f'{len(files)} far files in {a.into} ({a.into.stat().st_size / 1e6:.0f} MB)')


if __name__ == '__main__':
    main()
