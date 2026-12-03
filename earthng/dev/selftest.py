"""The developer's loop checks itself in a running session (dev.py start first).

    python earthng/dev/selftest.py [--session out/dev/session]

One pass, about three minutes in the centre of Kyiv:
  1. a generator whose buildings are twice as tall is pushed: the tile under the car gets taller
     by the number, the car does not move while its tile is built again, the workers took it;
  2. the repository's generator is pushed back: the number returns;
  3. a module that does not compile is refused and named; the module that was loaded stays;
  4. a generator that fails in every build: the watchdog names the error, the car still stands;
  5. the bench puts a structure in front of the car;
  6. no map of the tiles' materials is missing.
Prints a table and exits 1 when a line failed. The files it pushes are made in the session's
folder; the repository is not touched.
"""
import argparse
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dev  # noqa: E402

E2R = dev.ROOT / 'mod/lua/ge/extensions/e2r'
TAIL = 'M.ARCH, M.wallPlan, M.supportersWall = BLD.ARCH, BLD.wallPlan, BLD.supportersWall'


def variants(folder):
    """The generator with a known change, and broken files, beside the session."""
    folder.mkdir(parents=True, exist_ok=True)
    src = (E2R / 'generator.lua').read_text(encoding='utf8')
    if src.count(TAIL) != 1:
        raise SystemExit('generator.lua: the line the self-test hangs its change on is gone; update selftest.TAIL')

    def write(name, text):
        (folder / name).write_text(text, encoding='utf8', newline='\n')
        return str(folder / name)
    return {
        'tall': write('generator_tall.lua', src.replace(
            TAIL, TAIL + '\ndo local h0 = BLD.height; BLD.height = function(...) return h0(...) * 2 end end')),
        'failing': write('generator_failing.lua', src.replace(
            TAIL, TAIL + "\ndo BLD.height = function() error('dev selftest: a deliberate error') end end")),
        'broken': write('houses_broken.lua', (E2R / 'houses.lua').read_text(encoding='utf8') + '\nfunction M.broken( return end\n'),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--session', type=Path, default=dev.SESSION)
    a = p.parse_args()
    s = dev.Session(a.session)
    if not s.game():
        raise SystemExit('no session: python earthng/dev/dev.py start')
    files = variants(a.session / 'selftest')
    rows = []

    def row(name, ok, said):
        rows.append((name, bool(ok), said))
        print(('ok   ' if ok else 'FAIL ') + name + ': ' + str(said), flush=True)

    def own(result):
        again = result.get('again') or {}
        tiles = again.get('tiles') or [{}]
        return again, tiles[0]

    s.news()   # what was said before this run is not this run's
    before = s.dev('measure')
    top0 = before.get('topOverCar') or 0

    # 1. a known change in
    out, code = dev.push(s, [], radius=0, files={'generator': files['tall']})
    again, tile = own(out)
    top1 = (tile.get('after') or {}).get('topOverCar') or 0
    workers = (out.get('push') or {}).get('workers') or {}
    row('a changed generator is taken by GE Lua and the workers', (out.get('push') or {}).get('swaps', {}).get('generator') == 'swapped'
        and workers.get('sent', 0) > 0 and workers.get('answered') == workers.get('sent') and not workers.get('failed'),
        f"workers {workers.get('answered')}/{workers.get('sent')}")
    row('the tile under the car is built again with it', top1 > top0 * 1.4, f'top over the car {top0:.1f} -> {top1:.1f} m in {again.get("seconds", 0):.1f} s')
    row('the car stands while its tile is built again', abs(again.get('carDipM') or 0) < .3 and not again.get('timeout'),
        f"lowest {again.get('carDipM')} m under where it stood")
    news, _ = s.news()

    # 2. the repository's file back
    out, code = dev.push(s, [], radius=0)
    again, tile = own(out)
    top2 = (tile.get('after') or {}).get('topOverCar') or 0
    row("the repository's generator comes back at the next push", abs(top2 - top0) < 1, f'top over the car {top2:.1f} m')
    news, bad = s.news()
    row('no error was said while the good files were pushed', not bad, news or 'nothing')

    # 3. a file that does not compile
    out, code = dev.push(s, [], again=False, files={'houses': files['broken']})
    said = (out.get('push') or {}).get('swaps', {}).get('houses', '')
    news, bad = s.news()
    row('a module that does not compile is refused and named', code == 1 and said.startswith('ERROR') and 'houses.lua' in said, said[:120])
    row('the watchdog says so', any('swap_failed' in e for e in news.get('events', [])), (news.get('events') or ['nothing'])[0][:120])
    dev.push(s, [], again=False)   # the good file back
    s.news()

    # 4. a generator that fails in every build
    out, code = dev.push(s, [], radius=0, files={'generator': files['failing']})
    again, tile = own(out)
    news, bad = s.news()
    events = news.get('events', [])
    row('a build that fails is named by the watchdog', any('worker_failed' in e or 'tile_failed' in e or 'world_error' in e for e in events)
        and any('dev selftest' in e for e in events + news.get('log', [])), next((e for e in events if 'selftest' in e), events[:1])[:160] if events else 'nothing')
    row('and the car still stands on the tile from before', abs(again.get('carDipM') or 0) < .3, f"lowest {again.get('carDipM')} m")
    out, code = dev.push(s, [], radius=0)
    again, tile = own(out)
    top3 = (tile.get('after') or {}).get('topOverCar') or 0
    row('the good generator builds the tile again after it', abs(top3 - top0) < 1 and not again.get('failed'), f'top over the car {top3:.1f} m')
    s.news()

    # 5. the bench
    bench, code = dev.bench(s, argparse.Namespace(target='tower', param=['tiers=4'], distance=20, new_place=True))
    b = bench.get('bench') or {}
    row('the bench puts a structure in front of the car', code == 0 and (b.get('objects') or 0) > 0,
        f"{b.get('objects')} objects, {b.get('triangles')} triangles, built {b.get('buildMs', 0):.1f} ms, spawned {b.get('spawnMs', 0):.1f} ms, the command {bench.get('seconds')} s")
    s.dev('benchClear')

    # 6. the materials
    look = s.dev('look')
    missing = look.get('missing') or []
    row('every map of the tiles\' materials is a file', not missing, f"{look.get('checked')} materials, {len(missing)} missing" + (': ' + str(missing[0]) if missing else ''))

    failed = [name for name, ok, _ in rows if not ok]
    print(json.dumps({'passed': len(rows) - len(failed), 'failed': failed}, ensure_ascii=False))
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
