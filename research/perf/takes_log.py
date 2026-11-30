"""Tiles taken again in a drive, by layer and by why they were dropped (world.lua LIMIT.countTake ->
result.takes {kind = {taken, again}} and result.takesLog rows {kind, key, s since drop, why, d, speed at
drop, now}).

  python research/perf/takes_log.py out/perf/p44-user-s [more dirs]
"""
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path


def main(paths):
    for path in paths:
        g = json.loads((Path(path) / 'report.json').read_text(encoding='utf8')).get('game', {})
        print(f'== {Path(path).name}  takes {g.get("takes")}  riders {g.get("riders")}'
              f'  horizonCovered {g.get("horizonCovered")}  farDrops {g.get("farDrops")}')
        log = g.get('takesLog') or []
        by = defaultdict(list)
        for row in log:
            by[(row[0], row[3])].append(row)
        for (kind, why), rows in sorted(by.items(), key=lambda kv: -len(kv[1])):
            back = [r[2] for r in rows if isinstance(r[2], (int, float))]
            spd = [r[5] for r in rows if isinstance(r[5], (int, float))]
            dist = [r[4] for r in rows if isinstance(r[4], (int, float))]
            print(f'  {kind:8s} {str(why):10s} {len(rows):4d}  back after median {statistics.median(back) if back else 0:6.1f} s'
                  f' (<10 s {sum(1 for b in back if b < 10)}), speed at drop median {statistics.median(spd) if spd else 0:5.1f}'
                  f', d median {statistics.median(dist) if dist else 0:6.0f}')
        keys = Counter((r[0], r[1]) for r in log)
        top = [f'{k[0]}:{k[1]} x{n}' for k, n in keys.most_common(8) if n > 1]
        if top:
            print('  most taken again: ' + ', '.join(top))
        # horizon keys by form: 1000 m blocks against 500 m quads
        forms = Counter(str(r[1]).split(':')[0] for r in log if r[0] == 'horizon')
        if forms:
            print('  horizon forms taken again: ' + ', '.join(f'{k} {v}' for k, v in forms.most_common()))


if __name__ == '__main__':
    main(sys.argv[1:])
