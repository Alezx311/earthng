"""The developer's loop: one long game session, changed Lua taken by the running game.

    python earthng/dev/dev.py start [--place LAT,LON] [--planet ZIP] [--mod PACK.zip ...]
    python earthng/dev/dev.py push [generator houses ...]   # what changed in mod/, or the named modules
    python earthng/dev/dev.py watch                          # push whenever a file of mod/ changes
    python earthng/dev/dev.py again [--radius 300 | --all]
    python earthng/dev/dev.py bench kit_wall [--param floors=5] [--watch]   # one structure before the car
    python earthng/dev/dev.py shot NAME [--view over|top|street|bench]
    python earthng/dev/dev.py events | look | measure | status | goto LAT,LON | lua "return ..."
    python earthng/dev/dev.py restart | stop

The session is test_world.py --dev: a profile that stays (out/dev/session), the planet ZIP for
its art and level files, and the repository's mod/lua and mod/ui as an unpacked mod over it
(mirror.py). `push` copies what changed there and has the game swap those modules in place, in
GE Lua and in the tile workers (modules.py says how each module is taken), then builds the tiles
round the car again; a tile stands until its new one does (world.lua LIMIT.stage).

Every command prints JSON. With it comes `watch`: what the game's watchdog (e2rdev.lua) and the
game's log said since the command before: the car fell, nothing to stand on, a Lua error, a
worker that failed, a tile that does not finish, a tile drawn again unasked, a long frame.
Exit code: 1 when a step failed or the watchdog said an error, 2 when a changed module holds the
running world and needs `restart`.

One game process at a time, as for every run (AGENTS.md). A change is closed by a clean run of
test_world.py, not by this loop.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
import mirror  # noqa: E402
import modules  # noqa: E402
import probe  # noqa: E402

SESSION = ROOT / 'out/dev/session'
PLANET = ROOT / 'out/dev/planet/earthng_planet.zip'
KYIV = (50.4422, 30.5201)   # the centre: kerbs, blocks of flats, traffic lights
E2RDEV = 'lua/ge/extensions/e2rdev.lua'
# the game's log: an error line, or a Lua error at any level; and what a game says at every start
LOG_ERROR = re.compile(r'^\s*[\d.]+\|E\||attempt to |stack traceback')
LOG_NOISE = re.compile(r'ActionMap::addBinding|screenshot\w+: unknown job id|Cannot convert vehicleID to vehicleName'
                       r"|ground model not found for collision|licensePlate|Failed to delete dir")


def lua_value(value):
    """A Python value as a Lua literal."""
    if value is None:
        return 'nil'
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace('\\/', '/')
    if isinstance(value, (list, tuple)):
        return '{' + ', '.join(lua_value(v) for v in value) + '}'
    if isinstance(value, dict):
        return '{' + ', '.join(f'[{lua_value(k)}] = {lua_value(v)}' for k, v in value.items()) + '}'
    raise TypeError(type(value))


def unquote(text):
    """The probe writes a string answer as Lua's %q: back to the text it was."""
    if not (text.startswith('"') and text.endswith('"')):
        return text
    out, k, body = [], 0, text[1:-1]
    while k < len(body):
        c = body[k]
        if c == '\\' and k + 1 < len(body):
            nxt = body[k + 1]
            if nxt.isdigit():
                digits = body[k + 1:k + 4]
                n = len(digits) - len(digits.lstrip('0123456789'))
                out.append(chr(int(digits[:n])))
                k += 1 + n
                continue
            out.append({'n': '\n', 'r': '\r', 't': '\t', '\n': '\n'}.get(nxt, nxt))
            k += 2
        else:
            out.append(c)
            k += 1
    return ''.join(out)


class Session:
    def __init__(self, out=SESSION):
        self.out = Path(out)
        self.user = self.out / 'user'
        self.meta_path = self.out / 'session.json'

    def meta(self):
        try:
            return json.loads(self.meta_path.read_text(encoding='utf8'))
        except (OSError, ValueError):
            return {}

    def save(self, **fields):
        meta = self.meta()
        meta.update(fields)
        self.out.mkdir(parents=True, exist_ok=True)
        tmp = self.meta_path.with_suffix('.tmp')
        tmp.write_text(json.dumps(meta, indent=1), encoding='utf8')
        tmp.replace(self.meta_path)

    def planet(self):
        """The planet ZIP this session was started with."""
        last = self.meta().get('start') or {}
        return Path(last['planet']) if last.get('planet') else PLANET

    def call(self, code, timeout=200):
        """Run Lua in the game; the JSON it answers with, as Python."""
        text = probe.run(self.user, code, timeout)
        if text.startswith(('ERROR', 'COMPILE', 'TIMEOUT')):
            raise RuntimeError(text)
        text = unquote(text)
        try:
            return json.loads(text)
        except ValueError:
            return text

    def dev(self, function, *args, timeout=200):
        return self.call(f'return e2rdev.{function}({", ".join(lua_value(a) for a in args)})', timeout)

    def game(self):
        """The game process of this session, or None."""
        import psutil
        want = str(self.user.resolve()).lower()
        for p in psutil.process_iter(['name', 'cmdline']):
            try:
                line = ' '.join(p.info['cmdline'] or []).lower()
                # (the game's own helper processes carry the profile's path too: --type=renderer ...)
                if (p.info['name'] or '').lower().startswith('beamng.drive') and want in line and '--type=' not in line:
                    return p
            except psutil.Error:
                pass
        return None

    def log_news(self):
        """The error lines the game's log has gained since the last look, each kind once with its count."""
        path = self.user / 'current/beamng.log'
        meta = self.meta()
        offset = meta.get('logOffset', 0)
        try:
            size = path.stat().st_size
        except OSError:
            return []
        if size < offset:
            offset = 0   # a new log
        with open(path, 'rb') as f:
            f.seek(offset)
            text = f.read().decode('utf8', 'replace')
        self.save(logOffset=size)
        counts, first, order = {}, {}, []
        for line in text.splitlines():
            if LOG_ERROR.search(line) and not LOG_NOISE.search(line) and '|GELua.e2rdev.' not in line:
                said = re.sub(r'^\s*[\d.]+\|', '', line).strip()[:300]
                # (one kind of line whatever its numbers: tile keys, addresses, counts)
                kind = re.sub(r'-?\d+', '#', said)
                if kind not in counts:
                    order.append(kind)
                    first[kind] = said
                counts[kind] = counts.get(kind, 0) + 1
        return [f'{first[kind]}  (x{counts[kind]})' if counts[kind] > 1 else first[kind] for kind in order][:20]

    def news(self):
        """What the watchdog and the log said since the last command: ({events, log}, an error among them)."""
        out, bad = {}, False
        try:
            seen = self.meta().get('events', 0)
            got = self.dev('events', seen, timeout=30)
            if isinstance(got, dict):
                events = got.get('events') or []
                if isinstance(events, list) and events:
                    out['events'] = [f"{e.get('t')} s {e.get('severity')} {e.get('id')}: {e.get('text')}" for e in events]
                    bad = any(e.get('severity') == 'error' for e in events)
                self.save(events=got.get('serial', seen))
        except RuntimeError as e:
            out['events'] = [f'the watchdog does not answer: {e}']
        log = self.log_news()
        if log:
            out['log'], bad = log, True
        return out, bad


def live_mods():
    return Path(os.environ.get('LOCALAPPDATA', '')) / 'BeamNG/BeamNG.drive/current/mods'


def start(s, a):
    import psutil
    if s.game():
        return {'error': 'the session is already running', 'user': str(s.user)}
    other = [p.pid for p in psutil.process_iter(['name']) if (p.info['name'] or '').lower().startswith('beamng.drive')]
    if other:
        return {'error': 'another game is running: one process at a time', 'pids': other}
    planet = Path(a.planet) if a.planet else PLANET
    if not planet.is_file():
        return {'error': f'no planet at {planet}: python earthng/build_mod.py --out {planet.parent}'}
    lat, lon = (float(v) for v in a.place.split(',')) if a.place else KYIV
    packs = a.mod or [str(live_mods() / 'earthng_kyiv-oblast.zip')]
    command = [sys.executable, str(HERE.parent / 'test_world.py'), '--dev', '--out', str(s.out), '--planet', str(planet),
               '--lat', str(lat), '--lon', str(lon), '--quality', str(a.quality), '--graphics', a.graphics,
               '--resolution', a.resolution, '--renderer', a.renderer, '--timeout', '1500']
    for pack in packs:
        command += ['--mod', pack]
    command += list(getattr(a, 'arg', None) or [])
    shaders = ROOT / 'out/terrain/shaders-live-vk'
    if shaders.is_dir() and a.renderer == 'Vulkan':
        command += ['--shader-cache', str(shaders)]
    s.out.mkdir(parents=True, exist_ok=True)
    # (the landing of the start before this one must not read as this one's; nor its events)
    (s.user / 'current/e2r-world-result.json').unlink(missing_ok=True)
    (s.user / 'current/e2r_dev/events.jsonl').unlink(missing_ok=True)
    s.save(events=0, logOffset=0, started=time.strftime('%Y-%m-%d %H:%M:%S'),
           start={'place': a.place, 'planet': a.planet, 'mod': a.mod, 'quality': a.quality, 'graphics': a.graphics,
                  'resolution': a.resolution, 'renderer': a.renderer, 'wait': a.wait})
    began = time.perf_counter()
    with open(s.out / 'session.log', 'w', encoding='utf8') as log:
        flags = getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0) | getattr(subprocess, 'DETACHED_PROCESS', 0)
        subprocess.Popen(command, cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         creationflags=flags)
    deadline = time.time() + a.wait
    while time.time() < deadline and not (s.user / 'current').is_dir():
        time.sleep(0.5)
    time.sleep(3)
    landed = probe.wait_landed(s.user, max(1, deadline - time.time()))
    out = {'landed': landed, 'seconds': round(time.perf_counter() - began, 1), 'place': [lat, lon], 'user': str(s.user),
           'planet': str(planet), 'packs': packs}
    if landed:
        try:
            out['status'] = s.dev('status', timeout=60)
        except RuntimeError as e:
            out['error'] = f'landed, but the developer extension does not answer: {e}'
    else:
        out['error'] = 'not landed: see ' + str(s.out / 'session.log')
    return out


def stop(s, _a=None):
    p = s.game()
    if not p:
        return {'stopped': False, 'note': 'no game of this session'}
    import psutil
    p.kill()
    # (the game's helper processes go a few seconds after it: a start right now would count them)
    want, deadline = str(s.user.resolve()).lower(), time.time() + 20
    while time.time() < deadline:
        left = [q for q in psutil.process_iter(['name', 'cmdline'])
                if (q.info['name'] or '').lower().startswith('beamng.drive') and want in ' '.join(q.info['cmdline'] or []).lower()]
        if not left:
            break
        time.sleep(0.5)
    return {'stopped': True, 'pid': p.pid}


def restart(s, a):
    """The world again, for a change in world.lua, native.lua and the like (modules.py tier C).

    Inside the running game (e2rdev.restart: the extension and its modules from their files, the
    level started again, the same landing); with --game the game's own process again, with what
    it was started with.
    """
    last = s.meta().get('start')
    if not last:
        return {'error': 'no start to repeat: dev.py start'}
    if a.game or not s.game():
        out = {'stop': stop(s)}
        out.update(start(s, argparse.Namespace(**last)))
        return out
    changed, removed = mirror.sync(s.user, s.planet())
    # the landing is asked for by the file test_world.py wrote: world.lua takes it with a fresh stamp
    test = s.user / 'current/e2r-world-test.json'
    try:
        asked = json.loads(test.read_text(encoding='utf8'))
    except (OSError, ValueError):
        return {'error': f'{test} is gone: dev.py restart --game'}
    asked['stamp'] = int(time.time())
    test.write_text(json.dumps(asked), encoding='utf8')
    (s.user / 'current/e2r-world-result.json').unlink(missing_ok=True)
    out = {'changed': changed, 'removed': removed}
    if E2RDEV in changed:
        out['e2rdev'] = s.call('extensions.reload("e2rdev") return "reloaded"', 60)
        s.save(events=0)
    out['restart'] = s.dev('restart', timeout=700)
    return out


def push(s, names, again=True, radius=300, every=False, hold='none', files=None):
    """Sync the mirror, swap what changed (or `names`), build the tiles round the car again.

    files: {module: path}: that file is taken in the module's place without touching the
    repository (selftest.py: a known change in, the repository's file back at the next push).
    """
    began = time.perf_counter()
    changed, removed = mirror.sync(s.user, s.planet())
    for name, path in (files or {}).items():
        target = mirror.folder(s.user) / 'lua/ge/extensions/e2r' / f'{name}.lua'
        shutil.copyfile(path, target)   # (its own time: the next sync sees it differs and puts the repository's back)
        changed.append(f'lua/ge/extensions/e2r/{name}.lua')
    asked = list(names) or sorted({m for m in (mirror.module_of(rel) for rel in changed) if m})
    out = {'changed': changed, 'removed': removed}
    if E2RDEV in changed:
        # the developer's own extension: the game loads it again whole; its watchdog starts anew
        out['e2rdev'] = s.call('extensions.reload("e2rdev") return "reloaded"', 60)
        s.save(events=0)
    ui = [rel for rel in changed if rel.startswith('ui/')]
    if ui:
        out['ui'] = 'the page files changed: F5 in the game reloads the UI'
    # art written since the planet was built (or put back): the materials that use it reload
    art = ['/' + rel for rel in changed + removed if rel.startswith('e2r_stream/') and rel.endswith('.dds')]
    if art:
        out['art'] = s.dev('art', art)
    if not asked:
        out['note'] = 'no module changed'
        return out, 0
    entries, blocked = modules.plan(asked)
    code = 0
    if blocked:
        out['restart'] = blocked
        code = 2
    if entries:
        out['push'] = s.dev('push', entries)
        if isinstance(out['push'], dict) and out['push'].get('failed'):
            return out, 1
        if again:
            out['again'] = s.dev('again', {'all': True, 'hold': hold} if every else {'radius': radius, 'hold': hold})
            if isinstance(out['again'], dict) and (out['again'].get('timeout') or out['again'].get('failed')):
                code = code or 1
    out['seconds'] = round(time.perf_counter() - began, 2)
    return out, code


def stamps():
    return {path: path.stat().st_mtime_ns for source, _ in mirror.SOURCES for path in source.rglob('*') if path.is_file()}


def watch(s, a):
    seen = stamps()
    print(json.dumps({'watching': [str(source) for source, _ in mirror.SOURCES], 'files': len(seen)}), flush=True)
    while True:
        time.sleep(0.4)
        if stamps() != seen:
            time.sleep(0.3)   # the editor may still be writing
            seen = stamps()
            out, code = push(s, [], radius=a.radius, every=a.all, hold=a.hold)
            news, bad = s.news()
            print(json.dumps({'at': time.strftime('%H:%M:%S'), 'code': code or int(bad), **brief(out), 'watch': news},
                             ensure_ascii=False), flush=True)


def bench_target(name):
    path = Path(name)
    if not path.is_file():
        path = HERE / 'bench' / (name if name.endswith('.lua') else name + '.lua')
    if not path.is_file():
        raise RuntimeError(f'no bench target {name}: a .lua file, or a name in {HERE / "bench"}')
    return path


def bench(s, a):
    """One structure in front of the car, drawn by a target file; the modules that changed are taken first."""
    target = bench_target(a.target)
    params = {}
    for item in a.param:
        key, value = item.split('=', 1)
        try:
            params[key] = float(value) if '.' in value else int(value)
        except ValueError:
            params[key] = value
    began = time.perf_counter()
    out, code = push(s, [], again=False)
    out = {k: v for k, v in out.items() if k != 'note'}
    place = s.user / 'current/e2r_dev/bench'
    place.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(target, place / target.name)
    opts = {'file': f'/e2r_dev/bench/{target.name}', 'params': params, 'distance': a.distance}
    if a.new_place:
        opts['keep'] = False
    out['bench'] = s.dev('bench', opts)
    out['seconds'] = round(time.perf_counter() - began, 2)
    if isinstance(out['bench'], dict) and out['bench'].get('error'):
        code = 1
    return out, code


def brief(out):
    """The answer of push or again in a few lines: what was swapped, how long, what each tile is now."""
    if not isinstance(out, dict):
        return out
    again = out.get('again', out if 'tiles' in out else {})
    short = {k: out[k] for k in ('changed', 'restart', 'note', 'error', 'seconds', 'e2rdev', 'ui', 'art') if out.get(k)}
    if isinstance(out.get('push'), dict):
        pushed = out['push']
        short['push'] = {'swaps': pushed.get('swaps'), 'failed': pushed.get('failed'), 'cancelled': pushed.get('cancelled'),
                         'geMs': round(pushed.get('geMs') or 0), 'workers': pushed.get('workers')}
        if any(v != 'ok' for v in (pushed.get('recipes') or {}).values()):
            short['push']['recipes'] = pushed['recipes']
    if isinstance(again, dict) and again.get('tiles') is not None:
        def r(v):
            return None if v is None else round(v, 1)
        short['again'] = {k: again.get(k) for k in ('seconds', 'hold', 'dropped', 'timeout', 'failed', 'carFellM', 'carDipM') if again.get(k) is not None}
        short['tiles'] = [f"{t['key']}: road {r(t.get('roadS'))} s, scene {r(t.get('sceneS'))} s, done {r(t.get('settledS'))} s, "
                          f"top over the car {r(t['before'].get('topOverCar'))} -> {r(t['after'].get('topOverCar'))} m, objects "
                          f"{t['before'].get('road')}+{t['before'].get('scene')} -> {t['after'].get('road')}+{t['after'].get('scene')}"
                          for t in again['tiles']]
    return short


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--session', type=Path, default=SESSION, help='the session folder (its profile is <session>/user)')
    p.add_argument('--brief', action='store_true', help='push and again: a few lines instead of every number')
    sub = p.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('start')
    c.add_argument('--place', help='LAT,LON (default: the centre of Kyiv)')
    c.add_argument('--planet', help=f'planet ZIP (default: {PLANET.relative_to(ROOT)})')
    c.add_argument('--mod', action='append', help='pack ZIP (default: earthng_kyiv-oblast.zip of the live mods folder)')
    c.add_argument('--quality', type=int, default=50)
    c.add_argument('--graphics', default='Normal')
    c.add_argument('--resolution', default='1280x720')
    c.add_argument('--renderer', default='Vulkan', choices=('D3D12', 'Vulkan'))
    c.add_argument('--wait', type=float, default=600, help='s to wait for the landing')
    c.add_argument('--arg', action='append', default=[], metavar='ARG',
                   help='another argument of test_world.py, as --arg=--ground-block (may repeat)')
    for name in ('stop', 'status', 'events', 'look'):
        sub.add_parser(name)
    c = sub.add_parser('restart')
    c.add_argument('--game', action='store_true', help="the game's process again, not only the world inside it")
    c = sub.add_parser('push')
    c.add_argument('names', nargs='*', help='modules to take anew (default: what changed in mod/)')
    c.add_argument('--no-again', action='store_true', help='swap only, build nothing again')
    c.add_argument('--file', action='append', default=[], metavar='MODULE=PATH',
                   help="take this file in the module's place for now (the repository's comes back at the next push)")
    for c in (c, sub.add_parser('again'), sub.add_parser('watch')):
        c.add_argument('--radius', type=float, default=300, help='the tiles within this many m of the car')
        c.add_argument('--all', action='store_true', help='every tile')
        c.add_argument('--hold', choices=('none', 'pause'), default='none', help='pause: the game paused while the tiles are built again')
    c = sub.add_parser('bench')
    c.add_argument('target', help='a target file, or its name in earthng/dev/bench')
    c.add_argument('--param', action='append', default=[], metavar='KEY=VALUE')
    c.add_argument('--distance', type=float, default=20, help='m in front of the car (the first time, or with --new-place)')
    c.add_argument('--new-place', action='store_true', help='in front of the car again, not where the last one stood')
    c.add_argument('--watch', action='store_true', help='again whenever the target or a file of mod/ changes')
    c.add_argument('--clear', action='store_true', help='take the structure away')
    c = sub.add_parser('measure')
    c.add_argument('key', nargs='?')
    c = sub.add_parser('shot')
    c.add_argument('name')
    c.add_argument('--view', help='over, top, street, bench (from the car or the bench), or car: the camera before the still')
    c = sub.add_parser('view')
    c.add_argument('name', help='over, top, street, bench, or car for the car\'s own camera')
    c = sub.add_parser('goto')
    c.add_argument('place', help='LAT,LON')
    c = sub.add_parser('lua')
    c.add_argument('code')
    a = p.parse_args()
    s = Session(a.session)
    code = 0
    try:
        if a.cmd == 'start':
            out = start(s, a)
        elif a.cmd == 'stop':
            out = stop(s, a)
        elif a.cmd == 'restart':
            out = restart(s, a)
        elif a.cmd == 'status':
            out = s.dev('status')
        elif a.cmd == 'events':
            out = {}
        elif a.cmd == 'look':
            out = s.dev('look')
        elif a.cmd == 'push':
            out, code = push(s, a.names, not a.no_again, a.radius, a.all, a.hold,
                             dict(item.split('=', 1) for item in a.file))
        elif a.cmd == 'again':
            out = s.dev('again', {'all': True, 'hold': a.hold} if a.all else {'radius': a.radius, 'hold': a.hold})
        elif a.cmd == 'watch':
            watch(s, a)
            return
        elif a.cmd == 'bench':
            if a.clear:
                out = s.dev('benchClear')
            elif a.watch:
                seen, at = None, None
                while True:
                    now = (stamps(), bench_target(a.target).stat().st_mtime_ns)
                    if now != seen:
                        seen = now
                        out, code = bench(s, a)
                        news, bad = s.news()
                        print(json.dumps({'at': time.strftime('%H:%M:%S'), 'code': code or int(bad), **out, 'watch': news},
                                         ensure_ascii=False), flush=True)
                        a.new_place = False
                    time.sleep(0.3)
            else:
                out, code = bench(s, a)
        elif a.cmd == 'measure':
            out = s.dev('measure', a.key) if a.key else s.dev('measure')
        elif a.cmd == 'view':
            out = s.dev('view', False if a.name == 'car' else a.name)
        elif a.cmd == 'shot':
            if a.view:
                s.dev('view', False if a.view == 'car' else a.view)
                time.sleep(1.0)   # the camera's frame, and what it brings into sight
            out = s.dev('shot', a.name)
            if isinstance(out, dict) and out.get('file'):
                out['path'] = str(s.user / 'current' / out['file'])
        elif a.cmd == 'goto':
            lat, lon = (float(v) for v in a.place.split(','))
            out = s.dev('land', lat, lon, timeout=700)
        else:
            out = s.call(a.code)
    except RuntimeError as e:
        out, code = {'error': str(e)}, 1
    if isinstance(out, dict) and out.get('error'):
        code = code or 1
    if a.brief and a.cmd in ('push', 'again'):
        out = brief(out)
    if a.cmd not in ('start', 'stop', 'lua') and isinstance(out, dict) and s.game():
        news, bad = s.news()
        if news:
            out['watch'] = news
        if bad:
            code = code or 1
    elif a.cmd == 'start' and isinstance(out, dict) and out.get('landed'):
        news, _ = s.news()
        if news:
            out['watch'] = news
    print(json.dumps(out, indent=1, ensure_ascii=False) if not isinstance(out, str) else out)
    sys.exit(code)


if __name__ == '__main__':
    main()
