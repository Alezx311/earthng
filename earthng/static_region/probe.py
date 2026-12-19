"""What the build server is and has: CPU, memory, GPU, disk and what fills it, Python, the packs
and planet a static_bake run would need, and whether fal and Overpass answer from there.

`clean` removes only what rebuilds itself and belongs to this user: pip/uv/npm download caches
and this user's temporary files older than a day. Everything else is listed with its size for the
owner to decide.
"""
import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path


def sh(cmd, timeout=120):
    try:
        out = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return (out.stdout + out.stderr).strip()
    except Exception as error:
        return f'({error})'


def du(path, depth=1, top=25):
    """The biggest folders under path (those this user may read), largest first, in GB."""
    text = sh(f"du -x -k --max-depth={depth} {path} 2>/dev/null | sort -rn | head -{top}", timeout=600)
    rows = []
    for line in text.splitlines():
        try:
            kb, name = line.split('\t', 1)
            rows.append({'path': name, 'gb': round(int(kb) / 1048576, 2)})
        except ValueError:
            continue
    return rows


def reach(url):
    try:
        req = urllib.request.Request(url, method='GET', headers={'User-Agent': 'EarthNG probe'})
        with urllib.request.urlopen(req, timeout=20) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code
    except Exception as error:
        return str(error)[:80]


def probe():
    home = Path.home()
    app = Path('/srv/earthng/app')
    info = {
        'time': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'host': sh('hostname'), 'user': sh('whoami'), 'os': sh('. /etc/os-release && echo $PRETTY_NAME'),
        'cpus': os.cpu_count(), 'cpu': sh("grep -m1 'model name' /proc/cpuinfo | cut -d: -f2"),
        'memory': sh('free -g | head -2'), 'swap': sh('swapon --show'),
        'gpu': sh("lspci 2>/dev/null | grep -iE 'vga|3d|nvidia' ; nvidia-smi -L 2>&1 | head -3"),
        'disk': sh('df -h / /srv /home /tmp 2>/dev/null | sort -u'),
        'pythons': sh('ls /usr/bin/python3* 2>/dev/null | tr "\\n" " "'),
        'blender': sh('command -v blender || echo none'),
        'x_libs': sh('ldconfig -p | grep -cE "libX11.so.6|libGL.so.1|libxkbcommon.so.0|libXi.so.6"'),
        'app_head': sh(f'git -C {app} log --oneline -1 2>&1'),
        'queue': sh(f'cd {app} && .venv/bin/python earthng/cloud_queue.py status 2>&1 | head -25'),
        'packs': sh(f'ls -la {app}/out/packs {app}/out/mod 2>&1 | head -40; find {app}/out -maxdepth 3 -name "*.zip" -size +1M 2>/dev/null | head -40'),
        'planet': sh(f'find / -xdev -name "earthng_planet*.zip" 2>/dev/null | head; find {app}/data -maxdepth 2 -type d 2>/dev/null | head -40'),
        'own_textures': sh(f'ls -d {app}/data/textures/own_* {app}/data/textures/hs_* 2>/dev/null | head -40'),
        'fal_key': bool(os.environ.get('FAL_KEY')),
        'reach': {'fal_queue': reach('https://queue.fal.run/'), 'overpass': reach('https://overpass-api.de/api/status'),
                  'pypi': reach('https://pypi.org/simple/bpy/')},
    }
    info['disk_usage'] = {
        'root_top': du('/', 1),
        'srv': du('/srv/earthng', 2),
        'home': du(str(home), 2),
        'app_out': du(str(app / 'out'), 2),
        'app_data': du(str(app / 'data'), 2),
        'caches': du(str(home / '.cache'), 1) + du(str(home / '.npm'), 0) + du('/tmp', 1),
    }
    return info


def clean():
    """Only download caches of this user and its own temp files older than a day. Returns GB freed."""
    home = Path.home()
    before = shutil.disk_usage('/').free
    done = []
    for cache in (home / '.cache' / 'pip', home / '.cache' / 'uv', home / '.npm' / '_cacache',
                  home / '.cache' / 'pypoetry' / 'cache', home / '.cargo' / 'registry' / 'cache'):
        if cache.exists():
            size = sh(f'du -sh {cache} | cut -f1')
            shutil.rmtree(cache, ignore_errors=True)
            done.append(f'{cache} ({size})')
    me = os.getuid()
    old = time.time() - 86400
    for entry in Path('/tmp').iterdir() if Path('/tmp').exists() else []:
        try:
            st = entry.lstat()
            if st.st_uid == me and st.st_mtime < old:
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink()
                done.append(str(entry))
        except OSError:
            continue
    freed = (shutil.disk_usage('/').free - before) / 1e9
    return {'removed': done, 'freed_gb': round(freed, 2), 'free_gb_now': round(shutil.disk_usage('/').free / 1e9, 1)}


if __name__ == '__main__':
    print(json.dumps(probe(), indent=1, ensure_ascii=False))
