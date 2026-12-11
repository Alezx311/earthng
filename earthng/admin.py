"""EarthNG admin: one local page with the state of the build server, Cloudflare, the site and Git,
each number set against its cap from cloud/limits.json, so a pack build does not run into a wall
nobody saw coming. It only reads: nothing on the server, in Cloudflare or in Git is changed.

The page lives on this computer (127.0.0.1) because this is where the access already is: the
Cloudflare token, the SSH key of the build server, both checkouts. No secret leaves the process;
the page gets numbers and names only.

    python earthng/admin.py                 the page at http://127.0.0.1:8797 (opens the browser)
    python earthng/admin.py limits          the caps and how close each is, as text
    python earthng/admin.py state           everything the page shows, as JSON
"""
import argparse
import concurrent.futures
import datetime
import json
import os
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

LIMITS = ROOT / 'cloud' / 'limits.json'
PAGE = HERE / 'admin.html'
SITE_REPO = ROOT.parent / 'EarthNG-site'
PORT = 8797
AGENT = 'earthng-admin/1'
GB = 1e9
GIB = 2 ** 30   # the server's memory and disk, as Contabo sells them

# How long a section's numbers stay fresh, in seconds. The server changes by the minute, the
# Cloudflare analytics lag by minutes anyway.
TTL = {'server': 20, 'site': 120, 'git': 120, 'cloud': 300}

# R2 operation classes, as Cloudflare bills them. Anything else that reads is class B, anything
# else that writes or lists is class A.
R2_FREE = {'DeleteObject', 'DeleteBucket', 'AbortMultipartUpload'}
R2_B = {'HeadBucket', 'HeadObject', 'GetObject', 'UsageSummary', 'GetBucketEncryption', 'GetBucketLocation',
        'GetBucketCors', 'GetBucketLifecycleConfiguration'}


def r2_class(action):
    if action in R2_FREE:
        return 'free'
    if action in R2_B or action.startswith(('Get', 'Head')):
        return 'b'
    return 'a'


def now():
    return time.time()


def iso_age(text, clock=None):
    """Seconds since an ISO time, or None."""
    if not text:
        return None
    try:
        stamp = datetime.datetime.fromisoformat(text.replace('Z', '+00:00'))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=datetime.timezone.utc)
    return round((clock or now()) - stamp.timestamp())


def run(args, cwd=None, timeout=60, stdin=None):
    """A command's stdout, or raises with its stderr."""
    done = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True, timeout=timeout,
                          encoding='utf-8', errors='replace')
    if done.returncode != 0:
        raise RuntimeError((done.stderr or done.stdout or f'exit {done.returncode}').strip()[-400:])
    return done.stdout


# ---- the build server: one ssh visit runs this probe there (stdlib python3, nothing installed)

PROBE = r'''
import json, os, subprocess, time
APP, QUEUE = %(app)r, %(queue)r
def sh(args, cwd=None, timeout=40, env=None):
    try:
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                              env=env).stdout
    except Exception:
        return ''
out = {'host': os.uname().nodename, 'cpus': os.cpu_count(), 'load': os.getloadavg()}
out['uptime_s'] = float(open('/proc/uptime').read().split()[0])
mem = {}
for line in open('/proc/meminfo'):
    key, value = line.split(':')
    mem[key] = int(value.split()[0]) * 1024
out['mem'] = {k: mem.get(k) for k in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree')}
vm = dict(line.split() for line in open('/proc/vmstat'))
out['oom_kill'] = int(vm.get('oom_kill', 0))
try:
    psi = {}
    for line in open('/proc/pressure/memory'):
        part = line.split()
        psi[part[0]] = {k: float(v) for k, v in (p.split('=') for p in part[1:])}
    out['mem_pressure'] = psi
except OSError:
    pass
def cpu():
    part = [int(x) for x in open('/proc/stat').readline().split()[1:]]
    return sum(part), part[3] + part[4]
a = cpu(); time.sleep(0.5); b = cpu()
out['cpu_busy'] = round(100 * (1 - (b[1] - a[1]) / max(1, b[0] - a[0])), 1)
st = os.statvfs('/srv/earthng' if os.path.isdir('/srv/earthng') else '/')
out['disk'] = {'total': st.f_blocks * st.f_frsize, 'free': st.f_bavail * st.f_frsize}
du = {}
for line in sh(['du', '-sb', 'out', 'data'], cwd=APP, timeout=40).splitlines():
    size, name = line.split('\t')
    du[name] = int(size)
out['du'] = du
nets = [n for n in os.listdir('/sys/class/net') if n != 'lo']
if nets:
    base = '/sys/class/net/%%s/statistics/' %% nets[0]
    out['net'] = {k: int(open(base + k + '_bytes').read()) for k in ('rx', 'tx')}
svc = {}
for line in sh(['systemctl', 'show', 'earthng-queue', '-p', 'ActiveState', '-p', 'SubState', '-p', 'MemoryPeak',
                '-p', 'MemoryCurrent', '-p', 'ActiveEnterTimestamp', '-p', 'NRestarts']).splitlines():
    if '=' in line:
        key, value = line.split('=', 1)
        svc[key] = value
out['service'] = svc
top = []
for line in sh(['ps', '-eo', 'rss=,etimes=,comm=', '--sort=-rss']).splitlines()[:6]:
    part = line.split(None, 2)
    if len(part) == 3:
        top.append({'rss': int(part[0]) * 1024, 'seconds': int(part[1]), 'name': part[2]})
out['top'] = top
env = dict(os.environ, EARTHNG_QUEUE=QUEUE)
py = os.path.join(APP, '.venv/bin/python')
try:
    out['queue'] = json.loads(sh([py, 'earthng/cloud_queue.py', 'status', '--json'], cwd=APP, env=env))
except ValueError:
    out['queue'] = None
logs = {}
for job in (out['queue'] or {}).get('running') or []:
    try:   # the queue's memory watch keeps the running job's peak so far beside it
        job['memory'] = json.load(open(os.path.join(QUEUE, 'running', job['name'] + '.memory')))
    except (OSError, ValueError):
        pass
    lines = sh([py, 'earthng/cloud_queue.py', 'log', job['name'], '--lines', '6'], cwd=APP, env=env).splitlines()
    build = os.path.join(APP, 'out', 'fleet', '%%s.log' %% job.get('place', ''))
    if job.get('place') and os.path.isfile(build):   # the build itself says more than the queue's lines
        lines += ['--- out/fleet/%%s.log' %% job['place']] + sh(['tail', '-n', '14', build]).splitlines()
    logs[job['name']] = lines
out['logs'] = logs
line = sh(['git', '-C', APP, 'log', '-1', '--format=%%H%%x09%%cI%%x09%%s']).strip().split('\t')
out['deployed'] = dict(zip(('sha', 'date', 'subject'), line)) if len(line) == 3 else None
print(json.dumps(out))
'''


def collect_server():
    import cloud_queue
    server = cloud_queue.vds()
    script = PROBE % {'app': server['app'], 'queue': server['queue']}
    text = run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', server['ssh'], 'python3', '-'],
               timeout=90, stdin=script)
    return json.loads(text)


# ---- Cloudflare: the account's token from this computer, read calls only

GRAPHQL = {
    'workers': 'workersInvocationsAdaptive(limit:500,filter:{date_geq:$s,date_leq:$e})'
               '{sum{requests errors subrequests} quantiles{cpuTimeP50 cpuTimeP99} dimensions{date scriptName}}',
    'r2ops': 'r2OperationsAdaptiveGroups(limit:500,filter:{date_geq:$s,date_leq:$e})'
             '{sum{requests} dimensions{actionType bucketName}}',
    'd1': 'd1AnalyticsAdaptiveGroups(limit:100,filter:{date_geq:$s,date_leq:$e})'
          '{sum{readQueries writeQueries rowsRead rowsWritten} dimensions{date}}',
    'do': 'durableObjectsInvocationsAdaptiveGroups(limit:100,filter:{date_geq:$s,date_leq:$e})'
          '{sum{requests} dimensions{date}}',
}


def graphql(api, part, start, end):
    query = 'query($a:String!,$s:Date!,$e:Date!){viewer{accounts(filter:{accountTag:$a}){%s}}}' % GRAPHQL[part]
    doc = api.call('POST', '/graphql', body={'query': query, 'variables': {'a': api.account, 's': start, 'e': end}},
                   whole=True)
    if doc.get('errors'):
        raise RuntimeError(doc['errors'][0].get('message', 'graphql error'))
    accounts = ((doc.get('data') or {}).get('viewer') or {}).get('accounts') or [{}]
    return list(accounts[0].values())[0] if accounts[0] else []


def summarize_cloud(raw, today):
    """Raw Cloudflare answers -> the numbers the page and the caps need."""
    ops = {'a': 0, 'b': 0, 'free': 0}
    by_action = {}
    for row in raw.get('r2ops') or []:
        action = row['dimensions']['actionType']
        count = row['sum']['requests']
        ops[r2_class(action)] += count
        by_action[action] = by_action.get(action, 0) + count
    workers_today = [r for r in raw.get('workers') or [] if r['dimensions']['date'] == today]
    workers_month = sum(r['sum']['requests'] for r in raw.get('workers') or [])
    cpu_p99 = max((r['quantiles']['cpuTimeP99'] for r in workers_today), default=0) / 1000
    cpu_p50 = max((r['quantiles']['cpuTimeP50'] for r in workers_today), default=0) / 1000
    d1_today = next((r['sum'] for r in raw.get('d1') or [] if r['dimensions']['date'] == today), {})
    do_today = sum(r['sum']['requests'] for r in raw.get('do') or [] if r['dimensions']['date'] == today)
    objects = raw.get('objects') or {}
    sizes = sorted(((size or 0, key) for key, size in objects.items()), reverse=True)
    countries = {key.split('/')[1] for key in objects if key.startswith('packs/') and key.count('/') >= 2}
    return {
        'buckets': raw.get('buckets') or {},
        'storage_bytes': sum(b.get('bytes', 0) for b in (raw.get('buckets') or {}).values()),
        'r2_ops': ops, 'r2_actions': by_action,
        'workers': {'today': sum(r['sum']['requests'] for r in workers_today),
                    'errors_today': sum(r['sum']['errors'] for r in workers_today),
                    'month': workers_month, 'cpu_p50_ms': cpu_p50, 'cpu_p99_ms': cpu_p99},
        'd1': {'rows_read_today': d1_today.get('rowsRead', 0), 'rows_written_today': d1_today.get('rowsWritten', 0),
               'size_bytes': raw.get('d1_size', 0)},
        'do_today': do_today,
        'largest': [{'key': key, 'bytes': size} for size, key in sizes[:5]],
        'over_cache': sum(1 for size, _ in sizes if size > 512e6),
        'countries': len(countries),
        'token': raw.get('token'),
        'errors': raw.get('errors') or {},
    }


def collect_cloud():
    import cloud
    api = cloud.Api(cloud.credentials())
    wanted = cloud.resources()
    today = datetime.datetime.now(datetime.timezone.utc).date()
    start, end = str(today.replace(day=1)), str(today)
    raw, errors = {'buckets': {}}, {}

    def guard(name, fn):
        try:
            return fn()
        except Exception as error:   # noqa: BLE001 - one missing number must not blank the page
            errors[name] = f'{type(error).__name__}: {str(error)[:200]}'
            return None

    for bucket in wanted['buckets']:
        usage = guard(f'r2 {bucket["name"]}', lambda b=bucket: api.call('GET', f'/accounts/{{account}}/r2/buckets/{b["name"]}/usage'))
        if usage:
            raw['buckets'][bucket['name']] = {'bytes': int(usage.get('payloadSize') or 0),
                                              'objects': int(usage.get('objectCount') or 0)}
    for part in GRAPHQL:
        raw[part] = guard(part, lambda p=part: graphql(api, p, start, end))
    dbs = guard('d1', lambda: api.call('GET', '/accounts/{account}/d1/database?per_page=100')) or []
    raw['d1_size'] = sum(int(d.get('file_size') or 0) for d in dbs if d['name'] in {x['name'] for x in wanted['databases']})
    raw['objects'] = guard('listing', lambda: cloud.listing(api, wanted['buckets'][0]['name'], 'packs/'))

    def token():
        for path in ('/user/tokens/verify', '/accounts/{account}/tokens/verify'):
            try:
                found = api.call('GET', path)
                return {'status': found.get('status'), 'expires_on': found.get('expires_on')}
            except cloud.CloudError:
                continue
        raise RuntimeError('the token could not verify itself')
    raw['token'] = guard('token', token)
    raw['errors'] = errors
    return summarize_cloud(raw, end)


# ---- the site, from outside, as a player sees it

def fetch(url, timeout=20):
    request = urllib.request.Request(url, headers={'User-Agent': AGENT, 'Cache-Control': 'no-cache'})
    started = now()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            body = answer.read()
            return {'url': url, 'status': answer.status, 'ms': round(1000 * (now() - started)),
                    'bytes': len(body), 'cache': answer.headers.get('cf-cache-status'), 'body': body}
    except urllib.error.HTTPError as error:
        return {'url': url, 'status': error.code, 'ms': round(1000 * (now() - started)), 'error': str(error)}
    except (urllib.error.URLError, OSError) as error:
        return {'url': url, 'status': None, 'ms': None, 'error': str(error)}


def site_assets(folder):
    """Files, the largest and the total of the site's built folder (what wrangler would upload)."""
    if not folder.is_dir():
        return None
    files = [p for p in folder.rglob('*') if p.is_file()]
    largest = max(files, key=lambda p: p.stat().st_size, default=None)
    return {'files': len(files), 'bytes': sum(p.stat().st_size for p in files),
            'largest': str(largest.relative_to(folder)).replace('\\', '/') if largest else None,
            'largest_bytes': largest.stat().st_size if largest else 0,
            'built': datetime.datetime.fromtimestamp(folder.stat().st_mtime, datetime.timezone.utc).isoformat()}


def collect_site():
    pages = {name: fetch(url) for name, url in (('home', 'https://earthng.com/'),
                                                 ('index', 'https://dl.earthng.com/index.json'),
                                                 ('status', 'https://dl.earthng.com/status.json'))}
    out = {name: {k: v for k, v in page.items() if k != 'body'} for name, page in pages.items()}
    try:
        index = json.loads(pages['index'].get('body') or b'{}')
        countries = index.get('countries') or []
        out['index']['countries'] = len(countries)
        out['index']['bytes_whole'] = sum(((c.get('whole') or {}).get('size') or 0) for c in countries)
    except ValueError:
        pass
    try:
        status = json.loads(pages['status'].get('body') or b'{}')
        out['status'].update({key: status.get(key) for key in ('updated', 'built', 'failed', 'paused', 'blocked',
                                                                 'declared', 'build_seconds')})
        out['status']['age_s'] = iso_age(status.get('updated'))
        out['status']['building'] = [b.get('title') for b in status.get('building') or []]
        out['status']['waiting'] = len(status.get('waiting') or [])
    except ValueError:
        pass
    out['assets'] = site_assets(SITE_REPO / 'dist')
    return out


# ---- Git: both checkouts, what the server runs, GitHub releases

def git(repo, *args):
    return run(['git', '-C', str(repo), *args], timeout=30).strip()


def repo_state(repo):
    if not (repo / '.git').exists():
        return None
    out = {'path': str(repo), 'branch': git(repo, 'rev-parse', '--abbrev-ref', 'HEAD'),
           'head': git(repo, 'rev-parse', '--short', 'HEAD')}
    out['dirty'] = len([line for line in git(repo, 'status', '--porcelain').splitlines() if line.strip()])
    try:
        behind, ahead = git(repo, 'rev-list', '--left-right', '--count', '@{u}...HEAD').split()
        out['upstream'] = {'name': git(repo, 'rev-parse', '--abbrev-ref', '@{u}'), 'ahead': int(ahead), 'behind': int(behind)}
    except RuntimeError:
        out['upstream'] = None
    fetched = repo / '.git' / 'FETCH_HEAD'
    out['fetched_age_s'] = round(now() - fetched.stat().st_mtime) if fetched.exists() else None
    out['commits'] = [dict(zip(('sha', 'date', 'subject'), line.split('\t', 2)))
                      for line in git(repo, 'log', '-6', '--format=%h%x09%cI%x09%s').splitlines()]
    try:
        out['github'] = github_name(git(repo, 'remote', 'get-url', 'origin'))
    except RuntimeError:
        out['github'] = None
    return out


def github_name(url):
    """owner/name of a GitHub remote, or None."""
    if 'github.com' not in (url or ''):
        return None
    tail = url.split('github.com', 1)[1].lstrip(':/')
    return tail[:-4] if tail.endswith('.git') else tail


_GITHUB_TOKEN = []


def github_token():
    """The GitHub token Git already holds (Git Credential Manager), or None. Without it the API
    allows 60 calls an hour per address, which a page that refreshes uses up. Never shown."""
    if not _GITHUB_TOKEN:
        try:
            done = subprocess.run(['git', 'credential', 'fill'], input='protocol=https\nhost=github.com\n\n',
                                  capture_output=True, text=True, timeout=20,
                                  env=dict(os.environ, GCM_INTERACTIVE='Never', GIT_TERMINAL_PROMPT='0'))
            found = dict(line.split('=', 1) for line in done.stdout.splitlines() if '=' in line)
            _GITHUB_TOKEN.append(found.get('password') if done.returncode == 0 else None)
        except (OSError, subprocess.SubprocessError):
            _GITHUB_TOKEN.append(None)
    return _GITHUB_TOKEN[0]


def github(path):
    head = {'User-Agent': AGENT, 'Accept': 'application/vnd.github+json'}
    token = github_token()
    if token:
        head['Authorization'] = f'Bearer {token}'
    request = urllib.request.Request('https://api.github.com/' + path, headers=head)
    with urllib.request.urlopen(request, timeout=20) as answer:
        return json.loads(answer.read())


def collect_git():
    import cloud_queue
    out = {'repos': {}}
    for name, repo in (('EarthNG', ROOT), ('EarthNG-site', SITE_REPO)):
        try:
            out['repos'][name] = repo_state(repo)
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            out['repos'][name] = {'error': str(error)}
    main = out['repos'].get('EarthNG') or {}
    try:
        main['master_vs_head'] = dict(zip(('master_only', 'head_only'), map(int, git(
            ROOT, 'rev-list', '--left-right', '--count', 'master...HEAD').split())))
    except RuntimeError:
        pass
    try:
        packs = int(next(line.split()[1] for line in git(ROOT, 'count-objects', '-v').splitlines()
                         if line.startswith('size-pack')))
        out['repo_bytes'] = packs * 1024
    except (RuntimeError, StopIteration, ValueError):
        out['repo_bytes'] = None
    # what the build server runs: its deploy branch, set against this checkout
    server = cloud_queue.vds()
    try:
        line = run(['git', 'ls-remote', f'{server["ssh"]}:{server["git"]}', 'refs/heads/deploy'], cwd=ROOT, timeout=40)
        sha = line.split()[0] if line.strip() else None
        deploy = {'sha': sha[:7] if sha else None}
        if sha:
            try:
                deploy['subject'] = git(ROOT, 'log', '-1', '--format=%s', sha)
                deploy['date'] = git(ROOT, 'log', '-1', '--format=%cI', sha)
                deploy['master_ahead'] = int(git(ROOT, 'rev-list', '--count', f'{sha}..master'))
                deploy['head_ahead'] = int(git(ROOT, 'rev-list', '--count', f'{sha}..HEAD'))
            except RuntimeError:
                deploy['unknown_here'] = True
        out['deploy'] = deploy
    except (RuntimeError, subprocess.SubprocessError) as error:
        out['deploy'] = {'error': str(error)[:200]}
    name = main.get('github')
    if name:
        try:
            info = github(f'repos/{name}')
            out['github'] = {'name': name, 'open_issues': info.get('open_issues_count'), 'stars': info.get('stargazers_count'),
                             'pushed_at': info.get('pushed_at'), 'private': info.get('private')}
            releases = github(f'repos/{name}/releases?per_page=5')
            out['releases'] = [{'tag': r.get('tag_name'), 'name': r.get('name'), 'published': r.get('published_at'),
                                'prerelease': r.get('prerelease'),
                                'assets': [{'name': a['name'], 'bytes': a['size'], 'downloads': a.get('download_count')}
                                           for a in r.get('assets') or []]} for r in releases]
        except (urllib.error.URLError, OSError, ValueError) as error:
            out['github'] = {'name': name, 'error': str(error)[:200]}
    return out


COLLECT = {'server': collect_server, 'cloud': collect_cloud, 'site': collect_site, 'git': collect_git}


# ---- the caps

def load_limits(path=LIMITS):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def level(kind, pct):
    """good / warning / serious / critical for a share of the cap, or None when there is no share."""
    if pct is None:
        return None
    if kind == 'info':
        return 'info'
    if kind == 'bill':
        return 'good' if pct < 80 else 'warning'
    if pct < 60:
        return 'good'
    if pct < 80:
        return 'warning'
    if pct < 95:
        return 'serious'
    return 'critical'


def queue_pace(queue):
    """How long the waiting packs take and how many MB they add, from the packs finished last."""
    if not queue:
        return None
    builds = [j for j in queue.get('last') or [] if j.get('ok') and j.get('kind', 'pack') in ('pack', 'area')
              and (j.get('result') or {}).get('megabytes') is not None]
    waiting = [j for j in queue.get('pending') or [] if j.get('kind', 'pack') in ('pack', 'area')]
    if not builds:
        return {'waiting': len(waiting)}
    seconds = statistics.median(int(j.get('seconds') or 0) for j in builds)
    megabytes = statistics.median(float(j['result']['megabytes']) for j in builds)
    return {'waiting': len(waiting), 'median_s': seconds, 'median_mb': megabytes,
            'eta_s': seconds * len(waiting), 'adds_gb': megabytes * len(waiting) / 1000, 'sample': len(builds)}


def job_peak(queue):
    """The job with the most memory among the running one and those finished last:
    {place, peak_gib, live}, or None before the queue measured any."""
    found = []
    for state, live in (('running', True), ('last', False), ('pending', False)):
        for job in (queue or {}).get(state) or []:
            marks = [job.get('memory')] + [f.get('memory') for f in job.get('failures') or []] + list(job.get('deaths') or [])
            for mark in marks:
                if mark and mark.get('peak_gib') is not None:
                    found.append({'place': job.get('place') or job['name'], 'peak_gib': mark['peak_gib'], 'live': live})
    return max(found, key=lambda item: item['peak_gib'], default=None)


def measure(limits, state, clock=None):
    """Each cap with what is used now: {id, used, cap, pct, level, note}. A section that did not
    answer leaves its caps without a number, never with a guessed one."""
    data = {name: (section or {}).get('data') or {} for name, section in state.items()}
    server, cloud, site, gitdoc = data.get('server', {}), data.get('cloud', {}), data.get('site', {}), data.get('git', {})
    mem = server.get('mem') or {}
    svc = server.get('service') or {}
    disk = server.get('disk') or {}
    pace = queue_pace(server.get('queue'))
    used, cap, note = {}, {}, {}

    def num(text):
        try:
            return int(text)
        except (TypeError, ValueError):
            return None

    if mem.get('MemTotal'):
        cap['server.ram'] = round(mem['MemTotal'] / GIB, 1)
        parts = [f'зараз зайнято {round((mem["MemTotal"] - mem["MemAvailable"]) / GIB, 1)} ГіБ',
                 f'swap {round((mem["SwapTotal"] - mem["SwapFree"]) / GIB, 1)} з {round(mem["SwapTotal"] / GIB)} ГіБ']
        top = job_peak(server.get('queue'))
        peak = num(svc.get('MemoryPeak'))
        if top:
            used['server.ram'] = top['peak_gib']
            parts.insert(0, f'найбільший: {top["place"]}{" (іде зараз)" if top["live"] else ""}')
        elif peak:   # no pack measured yet: the service's own peak, file cache included
            used['server.ram'] = round(peak / GIB, 1)
            parts.insert(0, 'пік служби з кешем файлів: паки ще не міряні')
        if peak and top:
            parts.append(f'пік служби з кешем файлів {round(peak / GIB, 1)} ГіБ')
        note['server.ram'] = '; '.join(parts)
    if disk.get('total'):
        cap['server.disk'] = round(disk['total'] / GIB)
        used['server.disk'] = round((disk['total'] - disk['free']) / GIB, 1)
        du = server.get('du') or {}
        if du:
            note['server.disk'] = ', '.join(f'{k} {round(v / GIB, 1)} ГіБ' for k, v in sorted(du.items()))
    if 'oom_kill' in server:
        used['server.oom'] = server['oom_kill']
    if server.get('net') and server.get('uptime_s'):
        used['server.port'] = round(server['net']['tx'] * 8 / server['uptime_s'] / 1e6, 1)
        note['server.port'] = (f'у середньому від завантаження; віддано {round(server["net"]["tx"] / GB)} ГБ, '
                               f'прийнято {round(server["net"]["rx"] / GB)} ГБ')

    if cloud:
        used['r2.storage'] = round(cloud.get('storage_bytes', 0) / GB, 1)
        if pace and pace.get('adds_gb') is not None:
            after = used['r2.storage'] + pace['adds_gb']
            note['r2.storage'] = (f'після черги ≈ {round(after)} ГБ, ≈ ${max(0, after - 10) * 0.015:.2f} на місяць; '
                                  f'зараз ≈ ${max(0, used["r2.storage"] - 10) * 0.015:.2f} на місяць')
        ops = cloud.get('r2_ops') or {}
        if ops:
            used['r2.class_a'] = ops.get('a', 0)
            used['r2.class_b'] = ops.get('b', 0)
        largest = cloud.get('largest') or []
        if largest:
            used['r2.object'] = round(largest[0]['bytes'] / GB, 2)
            used['cdn.cache_file'] = used['r2.object']
            note['r2.object'] = largest[0]['key']
            note['cdn.cache_file'] = f'{cloud.get("over_cache", 0)} файлів понад 512 МБ'
        workers = cloud.get('workers') or {}
        if workers:
            used['workers.requests'] = workers.get('today', 0)
            used['workers.cpu'] = round(workers.get('cpu_p99_ms', 0), 1)
            note['workers.requests'] = f'за місяць {workers.get("month", 0)}, помилок сьогодні {workers.get("errors_today", 0)}'
            note['workers.cpu'] = f'p50 {round(workers.get("cpu_p50_ms", 0), 1)} мс'
        used['do.requests'] = cloud.get('do_today', 0)
        d1 = cloud.get('d1') or {}
        used['d1.rows_read'] = d1.get('rows_read_today', 0)
        used['d1.rows_written'] = d1.get('rows_written_today', 0)
        used['d1.size'] = round(d1.get('size_bytes', 0) / GB, 4)
        token = cloud.get('token') or {}
        left = iso_age(token.get('expires_on'), clock)
        if left is not None:
            used['token.days'] = round(-left / 86400)
            note['token.days'] = f'до {token["expires_on"][:10]}'

    assets = site.get('assets') or {}
    if assets:
        used['site.assets_files'] = assets['files']
        used['site.asset_size'] = round(assets['largest_bytes'] / 2**20, 1)
        note['site.asset_size'] = f'{assets["largest"]} (локальна збірка dist)'
        note['site.assets_files'] = 'локальна збірка dist'

    releases = gitdoc.get('releases') or []
    assets_all = [(a['bytes'], r['tag'], a['name']) for r in releases for a in r['assets']]
    if assets_all:
        size, tag, name = max(assets_all)
        used['github.asset'] = round(size / 2**30, 2)
        note['github.asset'] = f'{name} у {tag}'
    if gitdoc.get('repo_bytes'):
        used['github.repo'] = round(gitdoc['repo_bytes'] / GB, 2)

    rows = []
    for item in limits['limits']:
        key = item['id']
        value = used.get(key)
        top = cap.get(key, item['cap'])
        pct = None
        if value is not None and top:
            pct = round(100 * value / top, 1)
        state_level = level(item['kind'], pct)
        if key == 'server.oom' and value is not None:
            state_level = 'good' if value == 0 else 'critical'
        if key == 'token.days' and value is not None:
            state_level = 'good' if value > 60 else 'warning' if value > 30 else 'serious' if value > 14 else 'critical'
        rows.append(dict(item, cap=top, used=value, pct=pct, level=state_level, note=note.get(key)))
    return {'rows': rows, 'pace': pace}


# ---- sections, cached; the page asks for all of them and gets what is fresh

class Board:
    def __init__(self, collect=None, ttl=None, clock=now):
        self.collect = collect or COLLECT
        self.ttl = ttl or TTL
        self.clock = clock
        self.cache = {}
        self.locks = {name: threading.Lock() for name in self.collect}

    def section(self, name, fresh=False):
        with self.locks[name]:
            held = self.cache.get(name)
            if held and not fresh and self.clock() - held['at'] < self.ttl.get(name, 60):
                return held
            started = self.clock()
            try:
                held = {'ok': True, 'data': self.collect[name](), 'at': self.clock()}
            except Exception as error:   # noqa: BLE001 - shown on the page, the rest goes on
                old = (self.cache.get(name) or {}).get('data')
                held = {'ok': False, 'error': f'{type(error).__name__}: {str(error)[:300]}', 'data': old,
                        'at': self.clock()}
            held['took_ms'] = round(1000 * (self.clock() - started))
            self.cache[name] = held
            return held

    def state(self, fresh=()):
        with concurrent.futures.ThreadPoolExecutor(len(self.collect)) as pool:
            jobs = {name: pool.submit(self.section, name, name in fresh) for name in self.collect}
            sections = {name: job.result() for name, job in jobs.items()}
        doc = {'at': self.clock(), 'sections': sections}
        doc['limits'] = measure(load_limits(), sections, self.clock())
        return doc


# ---- the page

class Handler(BaseHTTPRequestHandler):
    board = None
    port = PORT

    def log_message(self, *args):
        pass

    def send(self, code, body, kind):
        self.send_response(code)
        self.send_header('Content-Type', kind)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        # only this computer, by its own names: a page elsewhere cannot rebind a name to 127.0.0.1
        host = (self.headers.get('Host') or '').lower()
        if host not in (f'127.0.0.1:{self.port}', f'localhost:{self.port}'):
            return self.send(403, b'forbidden', 'text/plain')
        url = urllib.parse.urlparse(self.path)
        if url.path == '/':
            return self.send(200, PAGE.read_bytes(), 'text/html; charset=utf-8')
        if url.path == '/api/state':
            query = urllib.parse.parse_qs(url.query)
            fresh = set((query.get('fresh') or [''])[0].split(',')) - {''}
            if 'all' in fresh:
                fresh = set(COLLECT)
            body = json.dumps(self.board.state(fresh), ensure_ascii=False, default=str).encode('utf-8')
            return self.send(200, body, 'application/json; charset=utf-8')
        return self.send(404, b'not found', 'text/plain')


def serve(port, open_page=True):
    Handler.board = Board()
    Handler.port = port
    httpd = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    url = f'http://127.0.0.1:{port}/'
    print(f'EarthNG admin: {url}  (Ctrl+C to stop)', flush=True)
    if open_page:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def figure(value):
    return '—' if value is None else f'{value:,}'.replace(',', ' ')


def describe(limits):
    marks = {'good': ' ok ', 'warning': 'WARN', 'serious': 'HIGH', 'critical': 'FULL', 'info': 'info', None: ' -- '}
    lines = []
    for row in limits['rows']:
        share = '' if row['pct'] is None else f' ({row["pct"]}%)'
        lines.append(f'[{marks[row["level"]]}] {row["name"]}: {figure(row["used"])} / {figure(row["cap"])} {row["unit"]}{share}'
                     + (f' — {row["note"]}' if row.get('note') else ''))
    pace = limits.get('pace')
    if pace and pace.get('eta_s') is not None:
        lines.append(f'черга: {pace["waiting"]} паків, ≈ {round(pace["eta_s"] / 3600, 1)} год, '
                     f'+≈ {round(pace["adds_gb"])} ГБ у R2 (медіана {pace["sample"]} останніх)')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command')
    page = sub.add_parser('serve')
    page.add_argument('--port', type=int, default=PORT)
    page.add_argument('--no-open', action='store_true')
    sub.add_parser('limits')
    sub.add_parser('state')
    args = parser.parse_args(argv)
    if args.command in (None, 'serve'):
        return serve(getattr(args, 'port', PORT), not getattr(args, 'no_open', False))
    doc = Board().state()
    if args.command == 'state':
        print(json.dumps(doc, ensure_ascii=False, indent=1, default=str))
    else:
        for name, section in doc['sections'].items():
            if not section['ok']:
                print(f'{name}: {section["error"]}')
        print(describe(doc['limits']))
    return 0


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
