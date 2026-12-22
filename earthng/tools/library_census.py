"""How much of the picture library the game draws: by class, by region, by subject.

    python earthng/tools/library_census.py                 # a line a class; exit 1 if a subject has no use and no reason
    python earthng/tools/library_census.py --regions       # and a line a region of every class
    python earthng/tools/library_census.py --subjects wall # the subjects of a class with their counts
    python earthng/tools/library_census.py --json out.json

The pictures are data/library2d/raw (kept out of Git); what draws them is library2d.named(), what
does not, library2d.UNUSED with the reason. Without the library the counts are those of its
specification (assetlab/spec.py), or what is drawn where that is more, so the subjects are checked on
any machine.
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'assetlab'))

import library2d  # noqa: E402
import spec  # noqa: E402


def census():
    """{class: {subject: {region, have, used, reason}}}"""
    named, raw = library2d.named(), library2d.raw()
    used = defaultdict(int)
    for name in named:
        used[library2d.subject(name)] += 1
    out = defaultdict(dict)
    for cls, row in spec.CLASSES.items():
        folder = raw / cls
        for s in row['subjects']:
            key = f"{cls}-{s['key']}"
            # (the specification's rounds are the first order; later orders added takes)
            have = len(list(folder.glob(f'{key}-*.png'))) if folder.is_dir() else max(row['rounds'], used[key])
            if have:
                out[cls][s['key']] = {'region': s['region'], 'have': have, 'used': min(have, used[key]),
                                      'reason': library2d.UNUSED.get(key)}
    return out


def forgotten(found):
    """The subjects nothing draws and nobody gave a reason for, and those with a reason that are drawn."""
    rows = [(f'{cls}-{key}', row) for cls, subjects in found.items() for key, row in subjects.items()]
    return [k for k, r in rows if not r['used'] and not r['reason']], [k for k, r in rows if r['used'] and r['reason']]


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--regions', action='store_true')
    ap.add_argument('--subjects', metavar='CLASS')
    ap.add_argument('--json', type=Path)
    a = ap.parse_args()
    found = census()
    total = [0, 0, 0]
    print(f"{'class':14}{'pictures':>9}{'drawn':>8}{'fit for it':>12}{'subjects':>10}{'with a reason':>15}")
    for cls, subjects in found.items():
        have, drawn = sum(r['have'] for r in subjects.values()), sum(r['used'] for r in subjects.values())
        fit = sum(r['have'] for r in subjects.values() if not r['reason'])
        left = sum(1 for r in subjects.values() if r['reason'])
        total = [total[0] + have, total[1] + drawn, total[2] + fit]
        print(f'{cls:14}{have:9}{drawn:8}{fit:12}{len(subjects):10}{left:15}')
        if a.regions:
            by = defaultdict(lambda: [0, 0])
            for r in subjects.values():
                by[r['region']][0] += r['have']
                by[r['region']][1] += r['used']
            for region, (h, d) in sorted(by.items()):
                print(f'    {region:12}{h:7}{d:8}')
        if a.subjects == cls:
            for key, r in sorted(subjects.items()):
                print(f"    {key:24}{r['region']:10}{r['have']:5}{r['used']:6}  {r['reason'] or ''}")
    print(f"{'all':14}{total[0]:9}{total[1]:8}{total[2]:12}")
    if a.json:
        a.json.write_text(json.dumps(found, indent=1), encoding='utf8')
    none, both = forgotten(found)
    for key in none:
        print('not drawn, no reason:', key)
    for key in both:
        print('drawn, yet listed as not:', key)
    sys.exit(1 if none or both else 0)
