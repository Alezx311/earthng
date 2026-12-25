"""Hand a GPU job to the Colab worker from the home PC, through the Google Drive folder.

The folder is the `EarthNG GPU` folder in My Drive as Google Drive for desktop shows it on this PC
(on Windows usually `G:/My Drive/EarthNG GPU`; set EARTHNG_GPU_DRIVE or pass --drive). See
colab_worker.py for the layout and the job kinds.

  python earthng/gpu_colab/submit.py probe
  python earthng/gpu_colab/submit.py blender --blend scene.blend --script fit.py --wait -- --steps 200
  python earthng/gpu_colab/submit.py python --script train.py --file data/ --pip trimesh --wait
  python earthng/gpu_colab/submit.py status
  python earthng/gpu_colab/submit.py fetch <id> --to out/colab

--wait follows the job and copies its out/ folder here when it is done. Stdlib only.
"""
import argparse
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

DEFAULT = os.environ.get('EARTHNG_GPU_DRIVE', 'G:/My Drive/EarthNG GPU')


def make_job(root, kind, script=None, blend=None, files=(), pip=(), args=(), timeout=3600, gpu_mem_gb=0,
             blender='4.5', frames='1', priority=5, jid=None):
    root = Path(root)
    jid = jid or f'{kind}-{time.strftime("%Y%m%d-%H%M%S")}-{uuid.uuid4().hex[:4]}'
    staging = root / 'inbox' / f'.{jid}.part'      # names starting with a dot are skipped by the worker
    staging.mkdir(parents=True)
    sizes = {}

    def put(src):
        src = Path(src)
        if src.is_dir():
            for p in sorted(src.rglob('*')):
                if p.is_file():
                    rel = Path(src.name) / p.relative_to(src)
                    (staging / rel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, staging / rel)
                    sizes[rel.as_posix()] = p.stat().st_size
        else:
            shutil.copy2(src, staging / src.name)
            sizes[src.name] = src.stat().st_size
        return src.name

    for f in list(files) + [x for x in (script, blend) if x]:
        put(f)
    job = {'id': jid, 'kind': kind, 'files': sizes, 'script': Path(script).name if script else None,
           'blend': Path(blend).name if blend else None, 'pip': list(pip), 'args': list(args),
           'timeout': int(timeout), 'gpu_mem_gb': float(gpu_mem_gb), 'blender': str(blender),
           'frames': str(frames), 'priority': int(priority), 'created': time.strftime('%Y-%m-%d %H:%M:%S')}
    (staging / 'job.json').write_text(json.dumps(job, indent=1), encoding='utf-8')
    os.replace(staging, root / 'inbox' / jid)        # one rename, so the worker never sees half a job
    return job


def state_of(root, jid):
    for s in ('done', 'failed', 'running', 'inbox'):
        if (Path(root) / s / jid).is_dir():
            return s
    return None


def workers(root):
    out = []
    for p in sorted((Path(root) / 'workers').glob('*.json')):
        try:
            w = json.loads(p.read_text(encoding='utf-8'))
        except ValueError:
            continue
        w['ago_s'] = int(time.time() - w.get('unix', 0))
        out.append(w)
    return out


def fetch(root, jid, to):
    state = state_of(root, jid)
    if state not in ('done', 'failed'):
        raise SystemExit(f'{jid} is {state or "not there"}')
    dst = Path(to) / jid
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(Path(root) / state / jid, dst)
    return state, dst


def wait(root, jid, to, poll=10):
    last = None
    while True:
        s = state_of(root, jid)
        if s != last:
            print(f'{time.strftime("%H:%M:%S")} {jid}: {s}')
            last = s
        if s in ('done', 'failed'):
            state, dst = fetch(root, jid, to)
            if state == 'failed':
                print((dst / 'error.txt').read_text(encoding='utf-8', errors='replace')[-2000:])
            print(f'copied to {dst}')
            return 0 if state == 'done' else 1
        time.sleep(poll)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--drive', default=DEFAULT, help=f'the EarthNG GPU folder (default {DEFAULT})')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for kind in ('probe', 'python', 'blender'):
        j = sub.add_parser(kind)
        j.add_argument('--script')
        j.add_argument('--blend')
        j.add_argument('--file', action='append', default=[], help='file or folder the job needs (repeat)')
        j.add_argument('--pip', action='append', default=[])
        j.add_argument('--timeout', type=int, default=3600)
        j.add_argument('--gpu-mem-gb', type=float, default=0)
        j.add_argument('--blender', default='4.5', help='Blender series on Colab, e.g. 4.5')
        j.add_argument('--frames', default='1', help='no --script: frames to render, e.g. 1 or 1..48')
        j.add_argument('--priority', type=int, default=5)
        j.add_argument('--wait', action='store_true')
        j.add_argument('--to', default='out/colab')
        j.add_argument('args', nargs='*')
    sub.add_parser('status')
    f = sub.add_parser('fetch')
    f.add_argument('id')
    f.add_argument('--to', default='out/colab')
    a = ap.parse_args(argv)
    root = Path(a.drive)
    if not root.is_dir():
        raise SystemExit(f'{root} not found: is Google Drive for desktop running, and has the notebook run once?')
    if a.cmd == 'status':
        for w in workers(root):
            print(f'{w["worker"]}: {w.get("state")}, {w.get("gpu")}, seen {w["ago_s"]} s ago, done {w.get("done")}')
        for s in ('inbox', 'running', 'done', 'failed'):
            names = sorted(p.name for p in (root / s).iterdir() if not p.name.startswith('.')) if (root / s).is_dir() else []
            print(f'{s}: {len(names)} {" ".join(names[-5:])}')
        return 0
    if a.cmd == 'fetch':
        state, dst = fetch(root, a.id, a.to)
        print(f'{state}: {dst}')
        return 0
    if a.cmd == 'python' and not a.script:
        raise SystemExit('a python job needs --script')
    job = make_job(root, a.cmd, a.script, a.blend, a.file, a.pip, a.args, a.timeout, a.gpu_mem_gb,
                   a.blender, a.frames, a.priority)
    alive = [w for w in workers(root) if w['ago_s'] < 180 and w.get('state') != 'stopped']
    print(f'queued {job["id"]}' + ('' if alive else ' (no Colab worker seen in the last 3 minutes: run the notebook)'))
    return wait(root, job['id'], a.to) if a.wait else 0


if __name__ == '__main__':
    sys.exit(main())
