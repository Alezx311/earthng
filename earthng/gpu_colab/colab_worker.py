"""EarthNG GPU worker for Google Colab. The home PC hands it jobs through a Google Drive folder.

No server, tunnel, open port or key: the PC (Google Drive for desktop) and the Colab runtime
(drive.mount) see the same folder, and the folder is the queue.

    EarthNG GPU/
      inbox/<id>/      the PC (submit.py) puts the job's files here, job.json last
      running/<id>/    the worker moved it here and is working on it
      done/<id>/       job.json, out/ (what the job made), log.txt
      failed/<id>/     job.json, error.txt, log.txt
      workers/<name>.json   heartbeat once a minute: GPU, state, current job
      cache/           Blender downloads, so the next session does not fetch them again

job.json:
  {"id": "...", "kind": "probe|python|blender", "files": {"scene.blend": 123456, ...},
   "script": "render.py", "args": [...], "pip": [...], "timeout": 3600, "gpu_mem_gb": 0,
   "blender": "4.5", "blend": "scene.blend", "frames": "1"}

  probe    GPU, CUDA, torch, a fp16 matmul benchmark -> out/result.json
  python   pip installs `pip`, then: python <script> --out <out> [args]   (cwd = the job's files)
  blender  Blender <blender> in the background on the GPU (OptiX, else CUDA):
           blender -b <blend> -P <script> -- --out <out> [args], or with no script renders `frames`
           to out/frame_####.png

The worker copies the job's files from Drive to the runtime's own disk before it starts, and copies
out/ back when it ends, so a job never reads or writes Drive file by file. Python 3.10+, stdlib only.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import traceback
import urllib.request
from pathlib import Path

FOLDERS = ('inbox', 'running', 'done', 'failed', 'workers', 'cache')
IDLE_S = 15
BEAT_S = 60
SYNC_WAIT_S = 30 * 60          # a job whose files never finish syncing fails after this long
NAME = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$')
KINDS = ('probe', 'python', 'blender')
BLENDER_RELEASES = 'https://download.blender.org/release/'

GPU_SETUP = r'''
import bpy
prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = kind
        prefs.get_devices()
        devices = [d for d in prefs.devices if d.type == kind]
        if devices:
            for d in prefs.devices:
                d.use = d.type == kind
            break
    except Exception:
        pass
for scene in bpy.data.scenes:
    scene.cycles.device = "GPU"
print("EarthNG: Cycles on", prefs.compute_device_type, [d.name for d in prefs.devices if d.use])
'''


def now_text():
    return time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())


def gpu_info():
    info = {'host': socket.gethostname(), 'python': sys.version.split()[0], 'cpus': os.cpu_count()}
    try:
        line = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total,driver_version',
                               '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=30).stdout
        name, mem, driver = [x.strip() for x in line.splitlines()[0].split(',')]
        info.update(gpu=name, vram_gb=round(float(mem) / 1024, 1), driver=driver)
    except Exception:
        info.update(gpu=None, vram_gb=0)
    try:
        with open('/proc/meminfo') as f:
            info['ram_gb'] = round(int(f.readline().split()[1]) / 1048576, 1)
    except OSError:
        pass
    info['disk_free_gb'] = round(shutil.disk_usage('/').free / 2 ** 30, 1)
    return info


def gpu_load():
    try:
        out = subprocess.run(['nvidia-smi', '--query-gpu=utilization.gpu,memory.used',
                              '--format=csv,noheader,nounits'], capture_output=True, text=True, timeout=10).stdout
        util, used = [x.strip() for x in out.splitlines()[0].split(',')]
        return {'gpu_util': int(util), 'vram_used_gb': round(float(used) / 1024, 1)}
    except Exception:
        return {}


def write_json(p, data):
    p = Path(p)
    tmp = p.with_name(f'.{p.name}.tmp')
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, p)


def run_probe(job, inp, out, log):
    result = {'info': gpu_info()}
    try:
        import torch
        result['torch'] = torch.__version__
        result['cuda'] = torch.cuda.is_available()
        if torch.cuda.is_available():
            n = 8192
            a = torch.randn(n, n, device='cuda', dtype=torch.float16)
            b = torch.randn(n, n, device='cuda', dtype=torch.float16)
            a @ b
            torch.cuda.synchronize()
            t = time.time()
            for _ in range(20):
                a @ b
            torch.cuda.synchronize()
            result['fp16_tflops'] = round(20 * 2 * n ** 3 / (time.time() - t) / 1e12, 1)
            result['cuda_version'] = torch.version.cuda
    except Exception as e:
        result['torch_error'] = repr(e)
    try:
        result['nvidia_smi'] = subprocess.run(['nvidia-smi'], capture_output=True, text=True).stdout[-4000:]
    except OSError:
        result['nvidia_smi'] = None
    write_json(out / 'result.json', result)
    return result


def pip_install(job, log):
    if job.get('pip'):
        p = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', *job['pip']],
                           stdout=log, stderr=subprocess.STDOUT, timeout=3600)
        if p.returncode != 0:
            raise RuntimeError('pip install failed, see log.txt')


def run_python(job, inp, out, log):
    pip_install(job, log)
    env = dict(os.environ, EARTHNG_JOB_ID=job['id'], EARTHNG_JOB_IN=str(inp), EARTHNG_JOB_OUT=str(out))
    p = subprocess.run([sys.executable, str(inp / job['script']), '--out', str(out), *job.get('args', [])],
                       cwd=inp, stdout=log, stderr=subprocess.STDOUT, env=env, timeout=job.get('timeout') or 3600)
    if p.returncode != 0:
        raise RuntimeError(f'{job["script"]} exited with {p.returncode}, see log.txt')
    return {'script': job['script']}


def blender_url(series):
    """The newest x.y.z of a Blender series (`4.5`) for Linux x64, from the release folder."""
    page = urllib.request.urlopen(f'{BLENDER_RELEASES}Blender{series}/', timeout=60).read().decode('utf-8', 'replace')
    names = set(re.findall(rf'blender-{re.escape(series)}\.(\d+)-linux-x64\.tar\.xz', page))
    if not names:
        raise RuntimeError(f'no Linux build of Blender {series} at {BLENDER_RELEASES}')
    patch = max(int(n) for n in names)
    name = f'blender-{series}.{patch}-linux-x64'
    return name, f'{BLENDER_RELEASES}Blender{series}/{name}.tar.xz'


def blender(series, cache, log, home=Path('/content')):
    """Path to the blender binary of `series`, unpacked on the runtime's disk, cached in Drive."""
    have = sorted(home.glob(f'blender-{series}.*-linux-x64/blender'))
    if have:
        return have[-1]
    cached = sorted(Path(cache).glob(f'blender-{series}.*-linux-x64.tar.xz'))
    if cached:
        tarball = cached[-1]
    else:
        name, url = blender_url(series)
        log.write(f'downloading {url}\n')
        log.flush()
        tarball = home / f'{name}.tar.xz'
        urllib.request.urlretrieve(url, tarball)
        try:
            shutil.copy2(tarball, Path(cache) / tarball.name)
        except OSError:
            pass
    with tarfile.open(tarball) as tar:
        tar.extractall(home, filter='data')
    found = sorted(home.glob(f'blender-{series}.*-linux-x64/blender'))
    if not found:
        raise RuntimeError(f'Blender {series} did not unpack')
    return found[-1]


def run_blender(job, inp, out, log, cache=None):
    exe = blender(str(job.get('blender') or '4.5'), cache or inp, log)
    setup = inp / '_earthng_gpu_setup.py'
    setup.write_text(GPU_SETUP, encoding='utf-8')
    argv = [str(exe), '-b']
    if job.get('blend'):
        argv.append(str(inp / job['blend']))
    argv += ['--python', str(setup)]
    if job.get('script'):
        argv += ['--python', str(inp / job['script']), '--', '--out', str(out), *job.get('args', [])]
    else:
        argv += ['-o', str(out / 'frame_####'), '-F', 'PNG', '-f', str(job.get('frames') or 1)]
    env = dict(os.environ, EARTHNG_JOB_ID=job['id'], EARTHNG_JOB_IN=str(inp), EARTHNG_JOB_OUT=str(out))
    t = time.time()
    p = subprocess.run(argv, cwd=inp, stdout=log, stderr=subprocess.STDOUT, env=env,
                       timeout=job.get('timeout') or 3600)
    if p.returncode != 0:
        raise RuntimeError(f'Blender exited with {p.returncode}, see log.txt')
    return {'blender': exe.parent.name, 'seconds': round(time.time() - t, 1)}


class Worker:
    def __init__(self, root, work='/content/earthng_jobs', name=None, say=print):
        self.root = Path(root)
        for f in FOLDERS:
            (self.root / f).mkdir(parents=True, exist_ok=True)
        self.work = Path(work)
        self.name = name or ('colab-' + ''.join(c for c in socket.gethostname().lower() if c.isalnum())[:12])
        self.say = say
        self.done = self.failed = 0
        self.current = None
        self.started = time.time()
        self.info = gpu_info()
        self._stop = threading.Event()

    # -- heartbeat: workers/<name>.json, so the PC (and a phone, in the Drive app) sees it is alive
    def beat(self, state='waiting'):
        data = {'worker': self.name, 'state': state, 'job': self.current, 'at': now_text(), 'unix': time.time(),
                'done': self.done, 'failed': self.failed, 'up_min': round((time.time() - self.started) / 60),
                **self.info, **gpu_load()}
        try:
            write_json(self.root / 'workers' / f'{self.name}.json', data)
        except OSError as e:
            self.say(f'  heartbeat not written: {e}')

    def _beat_loop(self):
        while not self._stop.wait(BEAT_S):
            self.beat('working' if self.current else 'waiting')

    # -- queue
    def ready_jobs(self):
        """Job folders in inbox whose job.json is there and whose listed files have fully synced."""
        jobs = []
        for d in sorted((self.root / 'inbox').iterdir(), key=lambda p: p.name):
            spec = d / 'job.json'
            if not d.is_dir() or not NAME.match(d.name) or not spec.is_file():
                continue
            try:
                job = json.loads(spec.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                continue                                         # still syncing
            job['id'] = d.name
            missing = [f for f, size in (job.get('files') or {}).items()
                       if not (d / f).is_file() or (d / f).stat().st_size != size]
            if missing:
                if time.time() - spec.stat().st_mtime > SYNC_WAIT_S:
                    jobs.append(dict(job, _error=f'files never finished syncing: {missing[:5]}'))
                continue
            jobs.append(job)
        return sorted(jobs, key=lambda j: (j.get('priority', 5), j['id']))

    def claim(self, job):
        src, dst = self.root / 'inbox' / job['id'], self.root / 'running' / job['id']
        if dst.exists():
            shutil.rmtree(dst, ignore_errors=True)
        os.replace(src, dst)
        return dst

    def finish(self, job, held, local_out, log_path, error=None):
        state = 'failed' if error else 'done'
        final = self.root / state / job['id']
        part = self.root / state / f'.{job["id"]}.part'
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(parents=True)
        record = {k: v for k, v in job.items() if not k.startswith('_')}
        record.update(state=state, worker=self.name, finished=now_text(), gpu=self.info.get('gpu'))
        write_json(part / 'job.json', record)
        if local_out and local_out.is_dir() and any(local_out.iterdir()):
            shutil.copytree(local_out, part / 'out')
        if log_path and log_path.exists():
            shutil.copy2(log_path, part / 'log.txt')
        if error:
            (part / 'error.txt').write_text(error, encoding='utf-8')
        if final.exists():
            shutil.rmtree(final, ignore_errors=True)
        os.replace(part, final)
        shutil.rmtree(held, ignore_errors=True)

    def run(self, job):
        jid = job['id']
        held = self.claim(job)
        base = self.work / jid
        shutil.rmtree(base, ignore_errors=True)
        inp, out = base / 'in', base / 'out'
        out.mkdir(parents=True)
        log_path = base / 'log.txt'
        self.current = jid
        self.beat('working')
        t = time.time()
        try:
            if job.get('_error'):
                raise RuntimeError(job['_error'])
            if job.get('kind') not in KINDS:
                raise RuntimeError(f'kind must be one of {KINDS}')
            need, have = job.get('gpu_mem_gb') or 0, self.info.get('vram_gb') or 0
            if need and have < need:
                raise RuntimeError(f'job needs {need} GB of GPU memory, this runtime has {have} GB')
            shutil.copytree(held, inp)
            with open(log_path, 'w', encoding='utf-8') as log:
                if job['kind'] == 'probe':
                    summary = run_probe(job, inp, out, log)
                elif job['kind'] == 'python':
                    summary = run_python(job, inp, out, log)
                else:
                    summary = run_blender(job, inp, out, log, cache=self.root / 'cache')
            if not (out / 'result.json').exists():
                write_json(out / 'result.json', summary or {})
            job['seconds'] = round(time.time() - t, 1)
            self.finish(job, held, out, log_path)
            self.done += 1
            self.say(f'  done {jid} in {job["seconds"]:.0f} s -> done/{jid}')
        except KeyboardInterrupt:
            back = self.root / 'inbox' / jid
            if held.exists() and not back.exists():
                os.replace(held, back)
            self.say(f'  stopped; {jid} went back to inbox')
            raise
        except Exception:
            self.failed += 1
            note = traceback.format_exc()[-6000:]
            self.finish(job, held, out, log_path, error=note)
            self.say(f'  failed {jid}: {note.strip().splitlines()[-1][:200]} -> failed/{jid}')
        finally:
            self.current = None
            shutil.rmtree(base, ignore_errors=True)
            self.beat()

    def serve(self, once=False):
        self.say(f'{self.name}: {self.info.get("gpu")} {self.info.get("vram_gb")} GB GPU, '
                 f'{self.info.get("ram_gb")} GB RAM. Waiting for jobs in {self.root / "inbox"}')
        self.beat()
        threading.Thread(target=self._beat_loop, daemon=True).start()
        last_line = time.time()
        try:
            while True:
                jobs = self.ready_jobs()
                if jobs:
                    self.say(f'{time.strftime("%H:%M")} job {jobs[0]["id"]} ({jobs[0].get("kind")})')
                    self.run(jobs[0])
                    if once:
                        return
                    continue
                if once:
                    return
                if time.time() - last_line > 600:
                    self.say(f'{time.strftime("%H:%M")} waiting; done {self.done}, failed {self.failed}')
                    last_line = time.time()
                time.sleep(IDLE_S)
        finally:
            self._stop.set()
            self.beat('stopped')


def main(root, once=False, **kw):
    w = Worker(root, **kw)
    try:
        w.serve(once=once)
    except KeyboardInterrupt:
        print(f'Stopped. Done {w.done}, failed {w.failed}.')
    return w
