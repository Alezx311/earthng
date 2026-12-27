"""The build server's queue: jobs are handed in from anywhere and done one at a time in the background.

A job is a JSON file. Its folder is its state, and moving the file is the only way a state changes:

    <queue>/pending/   waiting, taken in the order of their names (priority, then time added), an
                       area drawn on the site ahead of the packs and a place asked for there, which
                       has no map yet, ahead of the rebuilds (order_of); a pack that failed waits
                       here again, behind everything that waited then
    <queue>/running/   the one the worker has now
    <queue>/done/      finished, with what came of it
    <queue>/failed/    out of the queue: dropped after its retries, failed, or cancelled; `retry`
                       puts it back
    <queue>/logs/      <job>.log, everything the job printed
    <queue>/dropped.log  one line for each pack the queue gave up on
    <queue>/worker.json  who works and on what, refreshed every half a minute

With EARTHNG_QUEUE_STATUS=1 (the server) the worker also writes status.json into the download
bucket whenever what it runs changes: the packs being built, waiting and built, and the hub's
count of edits. The site reads it.

Kinds of job:

    pack PLACE      build the pack of a place and publish it (cloud_fleet.py does both); the place's
                    options and revision come from cloud/packs.json when it is declared there. With
                    EARTHNG_QUEUE_CLEAN=1 (the server) its sources and the index cache are dropped
                    once it is published, and the files that a publication at least
                    EARTHNG_QUEUE_PRUNE hours old (6) replaced are deleted from the bucket. What
                    a pack that failed leaves is kept for its retries, until the disk holds more
                    than EARTHNG_QUEUE_CAP_GB (300): then the least downloaded go first (sweep)
    fleet           look at what is published and queue a pack job for all that is not current;
                    --order demand queues the most downloaded packs first (cloud/demand.json)
    update          take the deployed code, its Python packages and its native tools, then let the
                    worker start again on the new code
    command ARGS    any command line, run in the checkout
    area            an area drawn on the site (queue_web_requests.py adds it, release_area.py builds
                    it): minutes of work, so it is taken before every pack that waits, in the order
                    the areas were asked for; only what was added with --first goes before it

On the server (a systemd service keeps `work` alive):

    python earthng/cloud_queue.py work
    python earthng/cloud_queue.py add pack monaco [--first] [--fresh] [--keep]
    python earthng/cloud_queue.py add fleet [--only ID ...] [--force] [--order demand]
    python earthng/cloud_queue.py add command -- python earthng/cloud_fleet.py plan
    python earthng/cloud_queue.py status [--json]      log JOB [--lines N]
    python earthng/cloud_queue.py cancel JOB           retry JOB | --failed [--first]
    python earthng/cloud_queue.py pause | resume       dropped [--lines N]

From a developer's computer the same words go to the server over SSH (the host and the folder are
in ~/.earthng/vds.env: EARTHNG_VDS_QUEUE_SSH, EARTHNG_VDS_APP, EARTHNG_VDS_QUEUE):

    python earthng/cloud_queue.py remote status
    python earthng/cloud_queue.py remote add pack monaco
    python earthng/cloud_queue.py deploy               push HEAD to the server and queue `update` first

One job runs at a time: a country build takes the machine's memory. A job the worker died on goes
back to pending when the worker starts again, three times at most. A pack job that fails goes to
the end of the queue with its count of retries, an area to the end of the areas; after RETRIES of
them it is dropped: a line in dropped.log and in the worker's own output, and the job in failed/.
A JOB is named by its whole name or by any part that fits one job only (`monaco`).
"""
import argparse
import contextlib
import datetime
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATES = ('pending', 'running', 'done', 'failed')
KINDS = ('pack', 'area', 'fleet', 'update', 'command')
NORMAL, FIRST = 5, 1
SITE_AREA = 3   # an area drawn on the site: after --first, before the packs (order_of)
NEW_MAP = 4     # a place asked for on the site: nothing of it is published, every other pack is a rebuild
ATTEMPTS = 3
# A pack that failed is tried again this many times, each time from the end of the queue: most
# failures are the network's (a download reset, a map service that did not answer) and pass.
RETRIES = 2
RETRIED = ('pack', 'area')
BUILDS = ('pack', 'area')
BEAT = 30
VDS_ENV = Path.home() / '.earthng' / 'vds.env'
# Below this much free disk a finished pack job also drops the elevation cache: neighbours share
# its tiles, so it is kept while there is room.
FREE_GB = float(os.environ.get('EARTHNG_QUEUE_FREE_GB', '60'))
# Only a machine that says so drops a pack's sources after publishing it: the build server does
# (its service sets this), a developer's computer keeps its cuts and caches.
CLEAN = os.environ.get('EARTHNG_QUEUE_CLEAN', '0').strip() in ('1', 'yes', 'on', 'true')
# A machine that cleans up after itself also deletes, after each pack it publishes, the files that
# a publication at least this many hours old replaced (cloud_publish.prune): the old pack stays
# until the new one is out and for the downloads that began before it. 0 keeps everything.
PRUNE_HOURS = float(os.environ.get('EARTHNG_QUEUE_PRUNE', '6' if CLEAN else '0') or 0)
# A pack that failed keeps its cut for the retries, and nothing dropped it after the last of them:
# on 27.12.2026 the cuts of four such packs held 252 GB, and the disk full with them stopped a site
# that shares the server. With more than this many GB of the disk used, the worker drops leftovers
# between two jobs (sweep). Published packs are in the bucket and are not touched. 0: no cap.
CAP_GB = float(os.environ.get('EARTHNG_QUEUE_CAP_GB', '300' if CLEAN else '0') or 0)
# The source of the packs that wait is fetched while the one before them is built: this many packs
# ahead. The server's OpenStreetMap source gives it about 1.2 MB/s a connection (measured 21.12:
# Poland's 1.9 GB took 20 of the build's 82 minutes, and the machine's twelve cores stood idle for
# all of them), so a download that starts with its build is the slowest stage of a country. One
# more connection, the same bytes: no more is asked of the source than before. 0: no fetching ahead.
PREFETCH = int(os.environ.get('EARTHNG_QUEUE_PREFETCH', '2' if CLEAN else '0') or 0)
# And only the server tells the site what its queue is doing (status.json in the download bucket).
PUBLIC = os.environ.get('EARTHNG_QUEUE_STATUS', '0').strip() in ('1', 'yes', 'on', 'true')


class JobError(Exception):
    pass


class Refused(JobError):
    """A job that another try would not help: it is never put back."""


def is_site_area(job):
    return job.get('kind') == 'area' and bool(job.get('web_request'))


def order_of(job):
    """What pending jobs are sorted by: the name, or the later place a failed job was given. An area
    from the site moves up here, whatever its name or order says, so a retry, a job put back after
    the worker died and one queued before this rule all keep to it. A place from the site moves up
    too, behind the areas: it was taken only because no map of it is published (do_pack asks again),
    while the fleet's packs replace maps that players can already download (22.12.2026: Quebec
    waited behind 112 of them, and a pack without downloads never rises by demand)."""
    place = job.get('order') or job['name']
    if place.startswith(f'{NORMAL}-') and job.get('web_request'):
        ahead = {'area': SITE_AREA, 'pack': NEW_MAP}.get(job.get('kind'), NORMAL)
        place = place.replace(f'{NORMAL}-', f'{ahead}-', 1)
    return place, job['name']


def end_of(job):
    """Where a failed job waits for its next try, in words for the logs."""
    if is_site_area(job):
        return "the end of the site's areas"
    return 'the end of the new maps' if job.get('web_request') else 'the end of the queue'


def home(path=None):
    return Path(path or os.environ.get('EARTHNG_QUEUE') or ROOT / 'out' / 'queue')


def stamp(seconds):
    return datetime.datetime.fromtimestamp(seconds, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def label(text):
    return re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-')[:40] or 'job'


class Queue:
    def __init__(self, folder=None, clock=time.time):
        self.folder = home(folder)
        self.clock = clock
        self._taking = threading.Lock()   # the worker and its lane for shared edits take from one queue
        for state in STATES + ('logs',):
            (self.folder / state).mkdir(parents=True, exist_ok=True)

    # ---- reading
    def jobs(self, state):
        found = []
        for path in sorted((self.folder / state).glob('*.json')):
            try:
                found.append(json.loads(path.read_text(encoding='utf-8')))
            except (OSError, ValueError):
                continue   # a file caught in the middle of a move
        if state == 'pending':
            found.sort(key=order_of)
        return found

    def path(self, state, name):
        return self.folder / state / f'{name}.json'

    def log_path(self, name):
        return self.folder / 'logs' / f'{name}.log'

    def memory_path(self, name):
        """The peak so far of a running job (not .json: jobs() must not read it as a job)."""
        return self.folder / 'running' / f'{name}.memory'

    memory_reader = None   # tests put a fake here; None reads this machine

    def find(self, ident, states=STATES):
        """(state, job) of the one job `ident` names: its whole name, or a part only it has."""
        exact, partial = [], []
        for state in states:
            for job in self.jobs(state):
                if job['name'] == ident:
                    exact.append((state, job))
                elif ident in job['name']:
                    partial.append((state, job))
        found = exact or partial
        if not found:
            raise JobError(f'no job named {ident!r}')
        if len(found) > 1:
            raise JobError(f'{ident!r} fits {len(found)} jobs: ' + ', '.join(j['name'] for _, j in found[:6]))
        return found[0]

    # ---- writing
    def _write(self, state, job):
        target = self.path(state, job['name'])
        part = target.with_suffix('.part')
        part.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding='utf-8')
        part.replace(target)

    def _move(self, job, source, target):
        self._write(target, job)
        self.path(source, job['name']).unlink(missing_ok=True)

    def add(self, kind, first=False, **fields):
        if kind not in KINDS:
            raise JobError(f'unknown kind of job {kind!r}')
        now = self.clock()
        what = fields.get('place') or (fields.get('argv') or [''])[0] or ''
        base = f'{FIRST if first else NORMAL}-{datetime.datetime.fromtimestamp(now, datetime.timezone.utc):%Y%m%dT%H%M%S}'
        taken = {p.stem for state in STATES for p in (self.folder / state).glob(base + '-*.json')}
        n = 0
        while True:
            name = f'{base}-{n:02d}-{kind}' + (f'-{label(Path(what).name if kind == "command" else what)}' if what else '')
            if fields.get('web_request'):
                name += '-web'
            if not any(t.startswith(f'{base}-{n:02d}-') for t in taken):
                break
            n += 1
        job = dict(fields, name=name, kind=kind, added=stamp(now), attempts=0)
        self._write('pending', job)
        return job

    def queued(self, kind, **same):
        """A pending or running job of this kind with these fields, or None."""
        for state in ('pending', 'running'):
            for job in self.jobs(state):
                if job['kind'] == kind and all(job.get(k) == v for k, v in same.items()):
                    return job
        return None

    def take(self, accept=None):
        """The first pending job (that `accept` takes, if given), now running. None when nothing waits."""
        with self._taking:
            for job in self.jobs('pending'):
                if accept and not accept(job):
                    continue
                job.update(started=stamp(self.clock()), attempts=job.get('attempts', 0) + 1)
                self._move(job, 'pending', 'running')
                return job
            return None

    def finish(self, job, ok, **result):
        if result.get('memory', 0) is None:   # a machine without /proc/meminfo writes no memory
            del result['memory']
        job.update(result, ok=ok, finished=stamp(self.clock()))
        self._move(job, 'running', 'done' if ok else 'failed')
        return job

    def _last(self, first=False):
        """An order behind every job that waits now (or ahead of them all)."""
        now = datetime.datetime.fromtimestamp(self.clock(), datetime.timezone.utc)
        return f'{FIRST if first else NORMAL}-{now:%Y%m%dT%H%M%S}-again'

    def again(self, job, error, seconds, memory=None):
        """A running job that failed: back to pending at the end of the queue, one more retry
        counted and the failure kept. Returns what was written."""
        kept = {key: value for key, value in job.items()
                if key not in ('started', 'ok', 'error', 'finished', 'seconds', 'result', 'memory')}
        failure = {'at': stamp(self.clock()), 'error': error, 'seconds': seconds}
        if memory:
            failure['memory'] = memory
        kept.update(retries=job.get('retries', 0) + 1, attempts=0, order=self._last(),
                    failures=list(job.get('failures') or []) + [failure])
        self._move(kept, 'running', 'pending')
        return kept

    def drop(self, job, error, seconds, memory=None):
        """A job that failed on its last retry: out of the queue, and a line in dropped.log."""
        tries = job.get('retries', 0) + 1
        done = self.finish(job, False, error=error, seconds=seconds, dropped=True, memory=memory)
        line = (f'{done["finished"]}  {job.get("place") or job["kind"]}  {job["name"]}  '
                f'failed {tries} times, the last one: {error}')
        with open(self.folder / 'dropped.log', 'a', encoding='utf-8') as log:
            log.write(line.replace('\n', ' ') + '\n')
        return done

    def dropped(self, lines=40):
        path = self.folder / 'dropped.log'
        return path.read_text(encoding='utf-8', errors='replace').splitlines()[-lines:] if path.is_file() else []

    def recover(self):
        """What a dead worker left in running: back to pending, or failed after ATTEMPTS tries or
        when it was cancelled. Returns the names put back."""
        back = []
        for job in self.jobs('running'):
            left = self.memory_path(job['name'])   # what the job reached before the worker died
            if left.is_file():
                try:
                    reached = json.loads(left.read_text(encoding='utf-8'))
                    job['deaths'] = list(job.get('deaths') or []) + [dict(reached, at=stamp(self.clock()))]
                except (OSError, ValueError):
                    pass
                left.unlink(missing_ok=True)
            flag = self.folder / 'running' / f'{job["name"]}.cancel'
            if flag.exists():
                flag.unlink()
                job.update(ok=False, error='cancelled', finished=stamp(self.clock()))
                self._move(job, 'running', 'failed')
            elif job.get('attempts', 0) >= ATTEMPTS:
                job.update(ok=False, error=f'the worker died on it {ATTEMPTS} times', finished=stamp(self.clock()))
                self._move(job, 'running', 'failed')
            else:
                self._move(job, 'running', 'pending')
                back.append(job['name'])
        return back

    def cancel(self, ident):
        """A pending job goes to failed as cancelled. A running one is flagged and its worker is
        stopped; whoever starts the worker again (systemd) finds the flag."""
        state, job = self.find(ident, ('pending', 'running'))
        if state == 'pending':
            job.update(ok=False, error='cancelled', finished=stamp(self.clock()))
            self._move(job, 'pending', 'failed')
            return job, False
        (self.folder / 'running' / f'{job["name"]}.cancel').write_text('', encoding='utf-8')
        return job, True

    def retry(self, ident=None, first=False):
        """Failed jobs back in the queue with their counts at zero: at its end, or ahead of it."""
        picked = self.jobs('failed') if ident is None else [self.find(ident, ('failed',))[1]]
        for job in picked:
            for key in ('ok', 'error', 'finished', 'started', 'result', 'seconds', 'retries', 'failures', 'dropped'):
                job.pop(key, None)
            job.update(attempts=0, order=self._last(first))
            self._move(job, 'failed', 'pending')
        return picked

    # ---- the worker's sign of life
    @property
    def paused(self):
        return (self.folder / 'paused').exists()

    def pause(self, on=True):
        flag = self.folder / 'paused'
        if on:
            flag.write_text(stamp(self.clock()), encoding='utf-8')
        else:
            flag.unlink(missing_ok=True)

    def beat(self, job=None, since=None):
        doc = {'pid': os.getpid(), 'host': socket.gethostname(), 'job': job and job['name'],
               'since': since, 'beat': stamp(self.clock())}
        part = self.folder / f'worker-{threading.get_ident()}.part'
        part.write_text(json.dumps(doc), encoding='utf-8')
        part.replace(self.folder / 'worker.json')

    def worker(self):
        try:
            return json.loads((self.folder / 'worker.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None


# ---- what a job does

def fleet_item(place, options=None):
    """The fleet's own entry of a place (its options and revision), or one made for a place the
    fleet does not declare."""
    import cloud_fleet
    import places
    fleet = cloud_fleet.load()
    ident = places.slug(place)
    for item in cloud_fleet.wanted(fleet):
        if item['id'] == ident or item['place'] == place:
            if options:
                item = dict(item, options=options, recipe=dict(item['recipe'], options=options))
            return item
    options = dict(options or {})
    return {'place': place, 'id': ident, 'options': options,
            'recipe': {'revision': fleet['revision'], 'options': options}}


def sources_of(root, ident):
    """What a pack's build leaves on disk and nothing else needs once it is published."""
    root = Path(root)
    return [*leftovers(root).get(ident, []),
            # the region index and its record: one build at a time, so nothing else is in them
            root / 'out' / 'world' / 'fast-index', root / 'out' / 'world' / 'builds']


# what a build names after its pack: (folder, the name; the pack's id is the group)
LEFT = (('data/pbf', re.compile(r'(.+?)\.osm\.pbf(?:\.part)?')),
        ('data/osm_tiles', re.compile(r'(.+)-user(?:\.recut|\.part|\.work)?')),
        ('out/map-data', re.compile(r'([^.].*)')),
        # (the first is a zip a stopped build was writing, build_country.py: tempfile.mkstemp)
        ('out/country-setup', re.compile(r'earthng_(.+)-[a-z0-9_]{8}\.zip\.tmp|earthng_(.+?)\.zip(?:\..+)?|\.earthng_(.+)\.parts')))


def leftovers(root):
    """{pack id: [paths]} of what builds left on disk, whatever became of the build."""
    found = {}
    for folder, name in LEFT:
        for path in sorted((Path(root) / folder).glob('*')):
            hit = name.fullmatch(path.name)
            if hit:
                found.setdefault(hit.group(hit.lastindex), []).append(path)
    return found


def used_gb(path):
    return shutil.disk_usage(path).used / 2**30


def drop(path):
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def sweep(root, queue, emit=print, cap=None, counts=None, used=used_gb, dry=False):
    """Bring the disk under the cap by dropping what builds left: the packs players download least
    go first (cloud/demand.json; never downloaded before all others), of two alike the older one. A
    pack that is built or waits, a retry too, keeps its files. Returns the ids dropped, in order."""
    import cloud_fleet
    cap = CAP_GB if cap is None else cap
    if cap <= 0 or used(root) <= cap:
        return []
    counts = cloud_fleet.demand() if counts is None else counts
    left = leftovers(root)

    def age(ident):
        times = []
        for path in left[ident]:
            with contextlib.suppress(OSError):
                times.append(path.stat().st_mtime)
        return max(times, default=0)
    gone = []
    for ident in sorted(left, key=lambda i: (counts.get(i, 0), age(i), i)):
        # asked again for every pack: a rebuild for shared edits may start beside this
        busy = {fleet_item(job['place'], job.get('options'))['id'] for state in ('running', 'pending')
                for job in queue.jobs(state) if job.get('kind') == 'pack' and job.get('place')}
        if ident in busy:
            continue
        before = used(root)
        if before <= cap:
            break
        if dry:
            emit(f'would drop what the build of {ident} left ({counts.get(ident, 0):g} downloads): '
                 + ', '.join(p.name for p in left[ident]))
        else:
            for path in left[ident]:
                drop(path)
            emit(f'dropped what the build of {ident} left ({counts.get(ident, 0):g} downloads): {before - used(root):.0f} GB')
        gone.append(ident)
    if not dry and used(root) > cap:
        emit(f'{used(root):.0f} GB used, still over the cap of {cap:.0f}: the rest is in use or is not a build\'s')
    return gone


def sweep_due(queue, emit):
    """The worker's sweep: a disk or a file that will not answer must not stop the queue."""
    try:
        return sweep(ROOT, queue, emit)
    except (OSError, ValueError, KeyError) as error:
        emit(f'disk not swept: {type(error).__name__}: {error}')
        return []


def free_gb(path):
    return shutil.disk_usage(path).free / 2**30


def cleanup(root, ident, emit=print, floor=None):
    """Drop a published pack's sources; with little disk left, the shared elevation cache too."""
    freed = []
    for path in sources_of(root, ident):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
            freed.append(path.name)
        elif path.is_file():
            path.unlink(missing_ok=True)
            freed.append(path.name)
    floor = FREE_GB if floor is None else floor
    dem = Path(root) / 'out' / 'world' / 'cache'
    if dem.is_dir() and free_gb(root) < floor:
        emit(f'{free_gb(root):.0f} GB free, under {floor:.0f}: dropping the elevation cache')
        shutil.rmtree(dem, ignore_errors=True)
        freed.append('elevation cache')
    emit(f'cleaned: {", ".join(freed) or "nothing"}; {free_gb(root):.0f} GB free')
    return freed


class Prefetch:
    """The lane that fetches the sources of the packs that wait (PREFETCH). One file at a time, with
    the build's own download (country_fetch.download: a part file that is picked up where it
    stopped), to the place the build looks for it, so a build finds its source whole and starts on
    the cut. A build whose source is coming at that moment waits for it (`wait`), and while an area
    is built the lane fetches nothing (`aside`): two writers never share a part file."""

    def __init__(self, queue, root, say=print, ahead=None, fetch=None, floor=None, lookup=None):
        self.queue, self.root, self.say = queue, Path(root), say
        self.ahead = PREFETCH if ahead is None else ahead
        self.floor = FREE_GB if floor is None else floor
        self.fetch, self.lookup = fetch, lookup
        self.lock = threading.Lock()
        self.idle = threading.Condition(self.lock)
        self.current = None
        self.failed = {}
        self.halt = threading.Event()   # set while an area is built

    def source(self, place):
        """(pack id, url, where the build wants the file) of a place, or None."""
        import country_fetch
        import places
        if self.lookup is None:
            index = places.by_id(places.load_index(self.root, emit=lambda *_: None))
            self.lookup = index.get
        found = self.lookup(place)
        if not found or not found.get('pbf'):
            return None
        ident = places.slug(found['id'])
        return ident, found['pbf'], country_fetch.pbf_path(self.root, ident)

    def next(self):
        """The first waiting pack, of the `ahead` first, whose source is not on disk; None when
        there is none, the queue is paused, an area is built or the disk is nearly full."""
        if self.ahead <= 0 or self.halt.is_set() or self.queue.paused or free_gb(self.root) < self.floor:
            return None
        waiting = [job for job in self.queue.jobs('pending')
                   if job.get('kind') == 'pack' and not job.get('review_build')][:self.ahead]
        for job in waiting:
            try:
                found = self.source(job['place'])
            except (OSError, ValueError, KeyError):
                return None
            if found and not found[2].is_file() and self.failed.get(found[0], 0) < 3:
                return found
        return None

    def once(self):
        """Fetch one source, if one is wanted. True when a file was fetched."""
        with self.lock:
            found = self.next()
            if not found:
                return False
            self.current = found[0]
        ident, url, dest = found
        try:
            if self.fetch is None:
                import country_fetch
                self.fetch = lambda url, dest, emit: country_fetch.download(url, dest, emit, cancel=self.halt)
            self.say(f'fetching ahead: {dest.name}')
            self.fetch(url, dest, lambda line: None if line.endswith(' MB') else self.say(f'ahead: {line}'))
            self.say(f'fetched ahead: {dest.name}, {dest.stat().st_size / 2**20:.0f} MB')
            return True
        except Exception as error:   # the build fetches it itself, and says what is wrong
            if self.halt.is_set():   # stopped for an area: not the source's fault, and picked up later
                self.say(f'set aside while an area is built: {dest.name}')
                return False
            self.failed[ident] = self.failed.get(ident, 0) + 1
            self.say(f'not fetched ahead: {dest.name}: {type(error).__name__}: {error}')
            return False
        finally:
            with self.idle:
                self.current = None
                self.idle.notify_all()

    def wait(self, ident, emit=print):
        """Called by the build of `ident` before it starts: until its source is no longer coming."""
        with self.idle:
            if self.current == ident:
                emit('the source is already coming (fetched ahead): waiting for it')
                while self.current == ident:
                    self.idle.wait(5)

    @contextlib.contextmanager
    def aside(self):
        """While an area is built. Its regions are known only to the release builder, which writes the
        same files in data/pbf as this lane, so the lane stops the file it is on (the part stays, and
        whoever wants that file next goes on from it) and starts no other until the area is done."""
        self.halt.set()
        try:
            with self.idle:
                while self.current is not None:
                    self.idle.wait(5)
            yield
        finally:
            self.halt.clear()

    def run(self, stop, every=20):
        while not stop.is_set():
            if not self.once():
                stop.wait(every)


AHEAD = None    # the worker's Prefetch, when this machine fetches ahead


def is_review(job):
    """A rebuild for shared edits: light (a few sections repacked), so it has a lane of its own."""
    return job.get('kind') == 'pack' and isinstance(job.get('review_build'), dict)


def do_pack(job, queue, emit):
    import cloud
    import cloud_fleet
    api = cloud.store()
    bucket = cloud.resources()['buckets'][0]['name']
    if job.get('review_build'):
        return do_review(job, api, bucket, emit)
    item = fleet_item(job['place'], job.get('options'))
    if job.get('web_request'):
        import country_fetch
        import places
        import queue_web_requests
        if item['id'] in queue_web_requests.published(api, bucket):
            return {'id': item['id'], 'already_published': True}
        place = places.by_id(places.load_index(ROOT, emit=emit)).get(job['place'])
        if not queue_web_requests.allowed(place):
            raise Refused('the requested extract is no longer available')
        size = country_fetch.pbf_size(place)
        if size is None or size > queue_web_requests.MAX_SOURCE_BYTES:
            raise Refused('the source size is unavailable or exceeds the public build limit')
    row = dict(item, why=job.get('why') or 'queued')
    if AHEAD is not None:
        AHEAD.wait(item['id'], emit)
    result = cloud_fleet.run(api, bucket, [row], ROOT / 'out' / 'fleet', fresh=bool(job.get('fresh')), emit=emit)[0]
    if not result.get('ok'):
        log = ROOT / 'out' / 'fleet' / f'{item["id"]}.log'
        if log.is_file():
            emit('--- the end of the build log')
            for line in log.read_text(encoding='utf-8', errors='replace').splitlines()[-40:]:
                emit(line)
        raise JobError(result.get('error') or 'the pack failed')
    if CLEAN and not job.get('keep'):
        cleanup(ROOT, item['id'], emit)
    edits_back(queue, item['id'], emit)
    out = {k: result[k] for k in ('id', 'build_s', 'publish_s', 'sent', 'kept', 'megabytes', 'index') if k in result}
    # Revisit only replaced packs, including the last one after the queue empties.
    if PRUNE_HOURS > 0 and result.get('stale'):
        try:
            schedule_prune(queue, item['id'])
        except OSError as error:
            emit(f'could not schedule cleanup: {error}')
    return out


def schedule_prune(queue, ident):
    folder = queue.folder / 'replaced'
    folder.mkdir(exist_ok=True)
    (folder / ident).touch()


def prune_due(queue, emit):
    import cloud
    import cloud_publish
    if PRUNE_HOURS <= 0:
        return
    folder = queue.folder / 'replaced'
    try:
        due = [p for p in folder.glob('*') if p.is_file() and queue.clock() - p.stat().st_mtime >= PRUNE_HOURS * 3600]
        if not due:
            return
        api, bucket = cloud.store(), cloud.resources()['buckets'][0]['name']
        done = cloud_publish.prune(api, bucket, PRUNE_HOURS, only={p.name for p in due}, emit=emit)
        for p in due:
            if p.name in done:
                p.unlink(missing_ok=True)
    except (cloud.CloudError, OSError, ValueError, KeyError) as error:
        emit(f'replaced files not pruned: {type(error).__name__}: {error}')


def edits_back(queue, pack, emit):
    """A full build publishes sections without shared edits: queue the job that bakes them back
    (review_builds.reapply). Only on a build server for shared edits (the fleet key); a hub that
    cannot be reached is said and does not fail the build that is already published."""
    import hub_client
    import review_builds
    try:
        key = hub_client.fleet_key()
    except ValueError:
        return None
    try:
        return review_builds.reapply(queue, pack, hub_client.builds(key), emit)
    except (OSError, ValueError, hub_client.HubError) as error:
        emit(f'shared edits of {pack} not queued again: {type(error).__name__}: {error}')
        return None


def do_review(job, api, bucket, emit):
    """A rebuild for shared edits (review_publish.py): the reached sections of the published pack
    get the admitted layers; nothing is built from OpenStreetMap again."""
    import hub_client
    import review_publish
    build = job['review_build']
    key = hub_client.fleet_key()
    work = ROOT / 'out' / 'review' / job['name']
    try:
        tell = (lambda status, **extra: None) if build.get('reapply') else \
            (lambda status, **extra: hub_client.report_build(build, status, key, **extra))
        result = review_publish.publish(review_publish.Store(api, bucket), build, work, hub_client.layer_zip,
                                        report=tell, emit=emit)
    except review_publish.BuildError as error:
        raise JobError(str(error)) from None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return {'id': build['pack'], 'generation': build.get('generation'), 'sent': len(result['sent']),
            'kept': len(result['kept']), 'index': result['index']}


def do_area(job, queue, emit):
    """An area drawn on the site (queue_web_requests.py): built by the pinned release builder in its
    own worktree (release_area.py), checked, published under areas/<key>/ with its readiness manifest."""
    import cloud
    import release_area
    api = cloud.store()
    bucket = cloud.resources()['buckets'][0]['name']
    marker = job['area']
    if release_area.published(api, bucket, marker['key']):
        return {'id': job['place'], 'already_published': True}
    try:
        with AHEAD.aside() if AHEAD is not None else contextlib.nullcontext():
            manifest, paths = release_area.build(marker, ROOT, emit=emit)
    except release_area.AreaRefused as error:
        raise Refused(str(error)) from None
    started = time.monotonic()
    key = release_area.publish(api, bucket, manifest, paths, emit=emit)
    if CLEAN and not job.get('keep'):
        import shutil
        shutil.rmtree(ROOT / 'out' / 'areas' / marker['key'], ignore_errors=True)
    return {'id': job['place'], 'manifest': key, 'files': len(paths), 'build_s': manifest['request']['build_s'],
            'publish_s': round(time.monotonic() - started),
            'megabytes': round(sum(f['size'] for f in manifest['files']) / 2**20, 1)}


def do_fleet(job, queue, emit):
    import cloud
    import cloud_fleet
    api = cloud.store()
    bucket = cloud.resources()['buckets'][0]['name']
    before = cloud.fetch(api, bucket, 'index.json')
    rows = cloud_fleet.plan(cloud_fleet.load(), json.loads(before) if before else None)
    added, waiting = [], []
    todo = cloud_fleet.chosen(rows, job.get('only') or None, bool(job.get('force')))
    if job.get('by') == 'demand':   # what players download most is built first
        todo = cloud_fleet.by_demand(todo, cloud_fleet.demand())
    # the jobs keep the order they are queued in whatever their number: a name sorts by its
    # second and a two-digit counter, which a fleet of over a hundred packs added at once outruns
    base = f'{NORMAL}-{datetime.datetime.fromtimestamp(queue.clock(), datetime.timezone.utc):%Y%m%dT%H%M%S}'
    for row in todo:
        if queue.queued('pack', place=row['place']):
            waiting.append(row['id'])
            continue
        queue.add('pack', place=row['place'], why=row['why'], fresh=bool(job.get('fresh')),
                  order=f'{base}-{len(added):04d}')
        added.append(row['id'])
        emit(f'queued {row["id"]}: {row["why"]}')
    return {'queued': added, 'already': waiting}


def do_update(job, queue, emit):
    """The deployed branch, its packages and its native tools. The worker ends after it."""
    ref = job.get('ref') or 'origin/deploy'
    python = sys.executable
    cargo = Path.home() / '.cargo' / 'bin' / 'cargo'
    steps = [['git', 'fetch', '--prune', 'origin'], ['git', 'reset', '--hard', ref],
             [python, '-m', 'pip', 'install', '-q', '--disable-pip-version-check', '-r', 'requirements-fast.txt']]
    for step in steps:
        run_logged(step, ROOT, emit)
    if not job.get('no_native'):
        run_logged([str(cargo) if cargo.is_file() else 'cargo', 'build', '--release', '--locked', '--workspace',
                    '--exclude', 'app'], ROOT / 'rust', emit)
    commit = subprocess.check_output(['git', 'rev-parse', '--short', 'HEAD'], cwd=str(ROOT), text=True).strip()
    emit(f'now at {commit}')
    return {'commit': commit, 'restart': True}


def do_command(job, queue, emit):
    run_logged(job['argv'], ROOT, emit)
    return {}


def run_logged(argv, cwd, emit):
    emit('$ ' + ' '.join(shlex.quote(str(a)) for a in argv))
    environ = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
    try:
        proc = subprocess.Popen([str(a) for a in argv], cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding='utf-8', errors='replace', env=environ)
    except OSError as error:
        raise JobError(f'{argv[0]}: {error}') from None
    for line in proc.stdout:
        emit(line.rstrip('\n'))
    if proc.wait() != 0:
        raise JobError(f'{argv[0]} ended with {proc.returncode}')


DOERS = {'pack': do_pack, 'area': do_area, 'fleet': do_fleet, 'update': do_update, 'command': do_command}


# ---- how much memory a job took: the build server has 47 GiB and the biggest countries come last

GIB = 2 ** 30
# How often the watch looks. A build's peak lasts minutes (a cut, an export), so 2 s catches it.
MEMORY_EVERY = 2.0


def cgroup_folder(read=None):
    """This process's cgroup v2 folder (the service's, on the server), or None."""
    try:
        text = (read or (lambda p: Path(p).read_text(encoding='ascii')))('/proc/self/cgroup')
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith('0::'):
            folder = Path('/sys/fs/cgroup' + line[3:].strip())
            return folder if (folder / 'memory.stat').is_file() else None
    return None


def read_memory(cgroup=None):
    """{total, used, swap, anon} in bytes, or None where /proc/meminfo is not there. `used` is
    what the machine cannot give back (MemTotal - MemAvailable), not counting the file cache;
    `anon` is the service's own memory (cgroup v2), file cache left out too. systemd's MemoryPeak
    counts the cache and never resets on this kernel, so it says less about a single pack."""
    try:
        info = {}
        for line in Path('/proc/meminfo').read_text(encoding='ascii').splitlines():
            key, _, rest = line.partition(':')
            info[key] = int(rest.split()[0]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    out = {'total': info.get('MemTotal', 0), 'used': info.get('MemTotal', 0) - info.get('MemAvailable', 0),
           'swap': info.get('SwapTotal', 0) - info.get('SwapFree', 0), 'anon': None}
    if cgroup is not None:
        try:
            for line in (cgroup / 'memory.stat').read_text(encoding='ascii').splitlines():
                if line.startswith('anon '):
                    out['anon'] = int(line.split()[1])
                    break
        except (OSError, ValueError):
            pass
    return out


class MemoryWatch:
    """The peak of memory while one job runs, sampled on a thread. With `path` the peak so far is
    also kept in a file beside the running job: if the job takes the worker down with it (the
    kernel's OOM killer), recover() still finds what it reached."""

    def __init__(self, path=None, every=None, read=None, clock=time.monotonic):
        self.path, self.every, self.clock = path, every or MEMORY_EVERY, clock
        self.read = read or (lambda cgroup=cgroup_folder(): read_memory(cgroup))
        self.peak = None
        self.stop = threading.Event()
        self.thread = None
        self.started = None

    def sample(self):
        found = self.read()
        if not found:
            return
        at = round(self.clock() - self.started)
        if self.peak is None:
            self.peak = {'total': found['total'], 'used': 0, 'swap': 0, 'anon': None, 'at_s': at}
        changed = False
        for key in ('used', 'swap', 'anon'):
            if found.get(key) is not None and found[key] > (self.peak[key] or 0):
                self.peak[key] = found[key]
                changed = True
                if key == 'used':
                    self.peak['at_s'] = at
        if changed and self.path is not None:
            # whole or not at all: the job, or recover() after the worker died mid-write, may read it any moment
            part = self.path.with_name(self.path.name + '.part')
            try:
                part.write_text(json.dumps(self.result()), encoding='utf-8')
                part.replace(self.path)
            except OSError:
                pass

    def _loop(self):
        while True:
            self.sample()
            if self.stop.wait(self.every):
                return

    def __enter__(self):
        self.started = self.clock()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join(timeout=10)
        self.sample()
        if self.path is not None:
            self.path.unlink(missing_ok=True)
            self.path.with_name(self.path.name + '.part').unlink(missing_ok=True)
        return False

    def result(self):
        """{peak_gib, swap_gib, anon_gib, total_gib, at_s} or None where memory cannot be read."""
        if not self.peak:
            return None
        gib = lambda value: None if value is None else round(value / GIB, 1)
        return {'peak_gib': gib(self.peak['used']), 'swap_gib': gib(self.peak['swap']), 'anon_gib': gib(self.peak['anon']),
                'total_gib': gib(self.peak['total']), 'at_s': self.peak['at_s']}


def memory_text(memory):
    """'31.2 of 47.0 GiB at 412 s, swap 0.5' for a job's memory, or ''."""
    if not memory:
        return ''
    text = f'memory {memory["peak_gib"]} of {memory["total_gib"]} GiB at {memory["at_s"]} s'
    if memory.get('swap_gib'):
        text += f', swap {memory["swap_gib"]}'
    return text


def run_job(job, queue, doers=DOERS):
    """Do one taken job with its log open, and file the outcome: done, failed, or (a pack that
    failed) back at the end of the queue until its retries are spent. Returns the job with `ok`,
    `finished` and `seconds`; `again` is the number of the retry it now waits for."""
    started = queue.clock()
    retries = job.get('retries', 0)
    with open(queue.log_path(job['name']), 'a', encoding='utf-8') as log:
        def emit(line):
            log.write(f'{stamp(queue.clock())[11:19]} {line}\n')
            log.flush()
        emit(f'=== {job["name"]}, attempt {job.get("attempts", 1)}' + (f', retry {retries} of {RETRIES}' if retries else ''))
        watch = MemoryWatch(queue.memory_path(job['name']), read=queue.memory_reader)
        try:
            with watch:
                result = doers[job['kind']](job, queue, emit) or {}
            memory = watch.result()
            emit(f'=== done in {round(queue.clock() - started)} s' + (f'; {memory_text(memory)}' if memory else ''))
            return queue.finish(job, True, result=result, seconds=round(queue.clock() - started), memory=memory)
        except Exception as error:   # noqa: BLE001 - one job must not stop the queue
            text = str(error) if isinstance(error, JobError) else f'{type(error).__name__}: {error}'
            seconds = round(queue.clock() - started)
            memory = watch.result()
            emit(f'=== FAILED: {text}' + (f'; {memory_text(memory)}' if memory else ''))
            if job['kind'] not in RETRIED or isinstance(error, Refused):
                return queue.finish(job, False, error=text, seconds=seconds, memory=memory)
            if retries < RETRIES:
                kept = queue.again(job, text, seconds, memory)
                emit(f'=== back at {end_of(job)}: retry {kept["retries"]} of {RETRIES}')
                return dict(kept, ok=False, error=text, seconds=seconds, finished=kept['failures'][-1]['at'],
                            again=kept['retries'], memory=memory)
            emit(f'=== dropped from the queue: it failed {retries + 1} times')
            return queue.drop(job, text, seconds, memory)


LANE = 60   # seconds between two looks of the lane for shared edits


def work(queue, once=False, idle=15, sleep=time.sleep, doers=DOERS, say=print, tell=None, intake=None, lane=None):
    """Take jobs until there are none (`once`) or for ever. Ends after an `update` so that whoever
    keeps the worker alive starts the new code. `lane` (a callable, review_lane) runs beside it every
    LANE seconds: rebuilds for shared edits do not wait for a country build to end."""
    for name in queue.recover():
        say(f'back in the queue after a stop: {name}')
    tell = tell or (lambda: None)   # the public status, after every change of what runs
    quiet = False
    next_intake = next_prune = next_sweep = 0
    current = {'job': None, 'since': None}
    stop = threading.Event()
    public_lock = threading.Lock()

    def publish():
        with public_lock:
            tell()

    def pulse():
        while not stop.wait(BEAT):
            queue.beat(current['job'], current['since'])
            publish()

    threading.Thread(target=pulse, daemon=True).start()
    if lane:
        def side():
            while not stop.wait(LANE):
                try:
                    lane(lambda: (current['job'] or {}).get('place'))
                except Exception as error:   # noqa: BLE001 - the lane must not stop the worker
                    say(f'lane for shared edits: {type(error).__name__}: {error}')
        threading.Thread(target=side, daemon=True).start()
    try:
        while True:
            if PRUNE_HOURS > 0 and not queue.paused and time.monotonic() >= next_prune:
                prune_due(queue, say)
                next_prune = time.monotonic() + 900
            if CAP_GB > 0 and not queue.paused and time.monotonic() >= next_sweep:
                sweep_due(queue, say)
                next_sweep = time.monotonic() + 900
            if intake and time.monotonic() >= next_intake:
                if intake():
                    quiet = False
                next_intake = time.monotonic() + 45
            job = None if queue.paused else queue.take((lambda j: not is_review(j)) if lane else None)
            if job is None:
                current.update(job=None, since=None)
                queue.beat()
                if not quiet:
                    publish()
                    quiet = True
                if once:
                    return 0
                sleep(idle)
                continue
            quiet = False
            current.update(job=job, since=job['started'])
            queue.beat(job, job['started'])
            publish()
            say(f'{job["started"]} start {job["name"]}')
            done = run_job(job, queue, doers)
            say(f'{done["finished"]} {"done" if done["ok"] else "FAILED"} {job["name"]} in {done["seconds"]} s'
                + ('' if done['ok'] else f': {done["error"]}')
                + (f'; retry {done["again"]} of {RETRIES} from {end_of(job)}' if done.get('again') else '')
                + (f'; DROPPED after {RETRIES} retries' if done.get('dropped') else ''))
            next_sweep = 0   # a build just ended, well or not: look at the disk before the next one
            if done['ok'] and (done.get('result') or {}).get('restart'):
                return 0
    finally:
        stop.set()
        queue.beat()


def review_lane(queue, doers=None, say=print, intake=None):
    """One look of the lane: the hub's new builds into the queue, then every waiting rebuild for
    shared edits, except one for the pack the worker builds right now (that build publishes the
    pack, and edits_back queues the edits again after it)."""
    def one(busy):
        if intake:
            intake()
        tried = set()   # a job that failed waits for the next look, so a hub that is down costs one try
        while not queue.paused:
            place = busy()
            job = queue.take(lambda j: is_review(j) and j.get('place') != place and j['name'] not in tried)
            if job is None:
                return
            tried.add(job['name'])
            say(f'{job["started"]} start {job["name"]} (lane)')
            done = run_job(job, queue, doers or DOERS)
            say(f'{done["finished"]} {"done" if done["ok"] else "FAILED"} {job["name"]} in {done["seconds"]} s (lane)'
                + ('' if done['ok'] else f': {done["error"]}'))
    return one


# ---- what a person sees

def status(queue, last=8):
    worker = queue.worker()
    age = None
    if worker and worker.get('beat'):
        beat = datetime.datetime.strptime(worker['beat'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
        age = round(queue.clock() - beat.timestamp())
    done, failed = queue.jobs('done'), queue.jobs('failed')
    return {'worker': dict(worker or {}, alive=age is not None and age < 4 * BEAT, beat_age_s=age),
            'paused': queue.paused, 'free_gb': round(free_gb(queue.folder)),
            'running': queue.jobs('running'), 'pending': queue.jobs('pending'),
            'done': len(done), 'failed': len(failed),
            'last': sorted(done + failed, key=lambda j: j.get('finished', ''))[-last:]}


def describe(doc):
    worker = doc['worker']
    lines = [f'worker: {"alive" if worker["alive"] else "NOT RUNNING"}'
             + (f' on {worker.get("host")}, pid {worker.get("pid")}' if worker.get('pid') else '')
             + (', PAUSED' if doc['paused'] else '') + f'; {doc["free_gb"]} GB free']
    for job in doc['running']:
        lines.append(f'running  {job["name"]}  since {job.get("started")}  attempt {job.get("attempts")}'
                     + (f'  retry {job["retries"]} of {RETRIES}' if job.get('retries') else ''))
    lines.append(f'pending: {len(doc["pending"])}   done: {doc["done"]}   failed: {doc["failed"]}')
    for job in doc['pending'][:40]:
        lines.append(f'  wait   {job["name"]}' + (f'  retry {job["retries"]} of {RETRIES}' if job.get('retries') else ''))
    if len(doc['pending']) > 40:
        lines.append(f'  ... and {len(doc["pending"]) - 40} more')
    for job in doc['last']:
        result = job.get('result') or {}
        extra = f'{result["megabytes"]} MB sent' if 'megabytes' in result else (job.get('error') or '')
        memory = job.get('memory')
        lines.append(f'  {"ok    " if job.get("ok") else "FAILED"} {job["name"]}  {job.get("seconds", "?")} s  {extra}'
                     + (f'  {memory["peak_gib"]} GiB' if memory else '')
                     + ('  (dropped)' if job.get('dropped') else ''))
    return '\n'.join(lines)


# ---- what everybody sees: status.json beside the packs, read by the site

STATUS_KEY = 'status.json'
STATUS_SCHEMA = 'earthng-status-v1'
HUB_COUNTS = ('SELECT (SELECT count(*) FROM edits) AS edits, (SELECT count(*) FROM authors) AS authors, '
              '(SELECT count(*) FROM layers) AS layers')


def title_of(place, job=None):
    if job is not None and job.get('kind') == 'area':
        return job.get('title') or 'Selected area'
    import places
    return places.readable(place, place)


def public_status(queue, declared=None, hub=None, last=12, web_requests=False, fleet=None):
    """The queue as the site shows it: names and times of packs, never a path or an error text."""
    packs = lambda jobs: [job for job in jobs if job['kind'] in BUILDS]
    active = queue.jobs('running')
    running = packs(active)
    active_names = {job['name'] for job in active}
    waiting = [job for job in packs(queue.jobs('pending')) if job['name'] not in active_names]
    failed = packs(queue.jobs('failed'))
    done = [job for job in packs(queue.jobs('done'))
            if job.get('ok') and not (job.get('result') or {}).get('already_published')]
    doc = {'schema': STATUS_SCHEMA, 'updated': stamp(queue.clock()),
           'building': [{'place': job['place'], 'title': title_of(job['place'], job), 'since': job.get('started')}
                        for job in running],
           'waiting': [{'place': job['place'], 'title': title_of(job['place'], job)} for job in waiting],
           'built': len(done), 'failed': len(failed),
           'paused': queue.paused, 'blocked': any(job['kind'] not in BUILDS for job in active),
           'build_seconds': sum(int(job.get('seconds') or 0) for job in done),
           'recent': [{'place': job['place'], 'title': title_of(job['place'], job), 'finished': job.get('finished'),
                       'seconds': job.get('seconds'), 'megabytes': (job.get('result') or {}).get('megabytes')}
                      for job in sorted(done, key=lambda j: j.get('finished', ''))[-last:]][::-1]}
    if declared is not None:   # the ids of the fleet: the site counts which of them the index has
        doc['declared'] = len(declared)
        doc['planned'] = list(declared)
    if fleet:   # the revision the server builds now and what each brought: a pack of an older one is to be replaced
        doc['fleet'] = fleet
    if hub:
        doc['hub'] = hub
    if web_requests:
        import places
        doc['web_requests'] = True
        doc['failed_requests'] = [places.slug(job['place']) for job in failed if job.get('web_request')]
    return doc


def announce(queue, emit=print):
    """Write status.json into the download bucket. The queue never waits on it or fails with it."""
    try:
        import cloud
        import cloud_fleet
        api = cloud.store()
        wanted = cloud.resources()
        hub = None
        if isinstance(api, cloud.Api):   # a build server's bucket key cannot ask the hub, and should not
            try:
                rows = cloud.d1_rows(api, wanted['databases'][0]['name'], HUB_COUNTS)
                hub = {key: int(rows[0].get(key) or 0) for key in ('edits', 'authors', 'layers')} if rows else None
            except (cloud.CloudError, OSError, LookupError, ValueError) as error:
                emit(f'status: the hub did not answer ({error})')
        fleet = cloud_fleet.load()
        doc = public_status(queue, [item['id'] for item in cloud_fleet.wanted(fleet)], hub, web_requests=True,
                            fleet=dict(cloud_fleet.generations(fleet), earthng=cloud_fleet.version()))
        data = json.dumps(doc, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        cloud.put(api, wanted['buckets'][0]['name'], STATUS_KEY, data, 'index')
    except Exception as error:   # noqa: BLE001 - a sign for the site, not a part of the work
        emit(f'status: not published ({type(error).__name__}: {error})')


# ---- from a developer's computer

def vds(path=None):
    import cloud
    path = Path(path or VDS_ENV)
    found = cloud.parse_env(path.read_text(encoding='utf-8-sig')) if path.is_file() else {}
    return {'ssh': os.environ.get('EARTHNG_VDS_QUEUE_SSH') or found.get('EARTHNG_VDS_QUEUE_SSH') or 'earthng-build',
            'app': os.environ.get('EARTHNG_VDS_APP') or found.get('EARTHNG_VDS_APP') or '/srv/earthng/app',
            'git': os.environ.get('EARTHNG_VDS_GIT') or found.get('EARTHNG_VDS_GIT') or '/srv/earthng/repo.git',
            'queue': os.environ.get('EARTHNG_VDS_QUEUE') or found.get('EARTHNG_VDS_QUEUE') or '/srv/earthng/queue'}


def remote_command(server, args):
    line = (f'cd {shlex.quote(server["app"])} && EARTHNG_QUEUE={shlex.quote(server["queue"])} '
            '.venv/bin/python earthng/cloud_queue.py ' + ' '.join(shlex.quote(a) for a in args))
    return ['ssh', '-o', 'BatchMode=yes', server['ssh'], line]


def deploy(server, run=subprocess.call):
    """HEAD of this checkout becomes the server's `deploy` branch, and an update goes first in its queue."""
    code = run(['git', 'push', '--force', f'{server["ssh"]}:{server["git"]}', 'HEAD:refs/heads/deploy'], cwd=str(ROOT))
    if code != 0:
        return code
    return run(remote_command(server, ['add', 'update', '--first']))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ['remote']:
        return subprocess.call(remote_command(vds(), argv[1:]))
    if argv[:1] == ['deploy']:
        return deploy(vds())
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--queue', type=Path, help='the queue folder (default EARTHNG_QUEUE or out/queue)')
    sub = parser.add_subparsers(dest='command', required=True)
    worker = sub.add_parser('work')
    worker.add_argument('--once', action='store_true', help='end when nothing waits')
    add = sub.add_parser('add')
    add.add_argument('kind', choices=KINDS)
    add.add_argument('what', nargs='*', help='pack: places; command: the command line after --')
    add.add_argument('--first', action='store_true', help='ahead of everything that waits')
    add.add_argument('--fresh', action='store_true', help="pack, fleet: today's OpenStreetMap, not a cached cut")
    add.add_argument('--keep', action='store_true', help='pack: leave its sources on disk')
    add.add_argument('--force', action='store_true', help='fleet: current packs too')
    add.add_argument('--only', nargs='*', help='fleet: these ids or places')
    add.add_argument('--order', choices=('fleet', 'demand'), default='fleet',
                     help='fleet: demand queues the most downloaded packs first')
    add.add_argument('--ref', help='update: another ref than origin/deploy')
    add.add_argument('--no-native', action='store_true', help='update: do not build the native tools')
    state = sub.add_parser('status')
    state.add_argument('--json', action='store_true')
    log = sub.add_parser('log')
    log.add_argument('job')
    log.add_argument('--lines', type=int, default=40)
    sub.add_parser('cancel').add_argument('job')
    again = sub.add_parser('retry')
    again.add_argument('job', nargs='?')
    again.add_argument('--failed', action='store_true', help='every failed job')
    again.add_argument('--first', action='store_true', help='ahead of everything that waits, not behind it')
    sub.add_parser('dropped').add_argument('--lines', type=int, default=40)
    tidy = sub.add_parser('sweep', help='say what the cap on the disk would drop now; --go drops it')
    tidy.add_argument('--cap', type=float, default=CAP_GB or 300, help='GB of the disk that may be used')
    tidy.add_argument('--go', action='store_true')
    sub.add_parser('pause')
    sub.add_parser('resume')
    args = parser.parse_args(argv)
    queue = Queue(args.queue)
    try:
        if args.command == 'work':
            import queue_web_requests
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
            say = lambda line: print(line, flush=True)
            import review_builds
            lane = review_lane(queue, say=say, intake=review_builds.intake(queue, say, every=120)) if PUBLIC else None
            if PREFETCH > 0 and not args.once:
                global AHEAD
                AHEAD = Prefetch(queue, ROOT, say)
                threading.Thread(target=AHEAD.run, args=(threading.Event(),), daemon=True).start()
            return work(queue, args.once, say=say, tell=(lambda: announce(queue, say)) if PUBLIC else None,
                        intake=(lambda: queue_web_requests.intake(queue, ROOT, say)) if PUBLIC else None, lane=lane)
        if args.command == 'add':
            if args.kind == 'pack':
                if not args.what:
                    raise JobError('add pack needs a place')
                for place in args.what:
                    fleet_item(place)   # refuses a place that cannot name a pack
                    job = queue.add('pack', args.first, place=place, fresh=args.fresh, keep=args.keep)
                    print(job['name'])
            elif args.kind == 'fleet':
                print(queue.add('fleet', args.first, only=args.only, force=args.force, fresh=args.fresh,
                                by=None if args.order == 'fleet' else args.order)['name'])
            elif args.kind == 'update':
                print(queue.add('update', args.first, ref=args.ref, no_native=args.no_native)['name'])
            else:
                if not args.what:
                    raise JobError('add command needs a command line after --')
                print(queue.add('command', args.first, argv=args.what)['name'])
        elif args.command == 'status':
            doc = status(queue)
            print(json.dumps(doc, ensure_ascii=False, indent=1) if args.json else describe(doc))
        elif args.command == 'log':
            _, job = queue.find(args.job)
            path = queue.log_path(job['name'])
            text = path.read_text(encoding='utf-8', errors='replace') if path.is_file() else ''
            print('\n'.join(text.splitlines()[-args.lines:]))
        elif args.command == 'cancel':
            job, running = queue.cancel(args.job)
            if running:
                # the worker and the build under it: the service's whole process group
                pid = (queue.worker() or {}).get('pid')
                if pid and hasattr(os, 'killpg'):
                    try:
                        os.killpg(os.getpgid(pid), signal.SIGTERM)
                    except (OSError, PermissionError) as error:
                        print(f'flagged; stop the worker yourself ({error})', file=sys.stderr)
            print(f'cancelled {job["name"]}' + (' (was running)' if running else ''))
        elif args.command == 'retry':
            if not args.job and not args.failed:
                raise JobError('retry needs a job or --failed')
            for job in queue.retry(args.job, args.first):
                print(f'back in the queue: {job["name"]}')
        elif args.command == 'dropped':
            print('\n'.join(queue.dropped(args.lines)) or 'nothing was dropped')
        elif args.command == 'sweep':
            print(f'{used_gb(ROOT):.0f} GB used, the cap is {args.cap:.0f}')
            sweep(ROOT, queue, print, cap=args.cap, dry=not args.go)
        elif args.command == 'pause':
            queue.pause(True)
            print('paused: the running job ends, the next one waits for `resume`')
        elif args.command == 'resume':
            queue.pause(False)
            print('resumed')
    except (JobError, ValueError, OSError) as error:
        print(f'queue: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
