"""The long frames that waited for the vehicles' Lua (PhysicsAndVLUA), against what the workers saw:
a big fall of a VM's heap (the engine's full collection, workers.lua bigAt) near the frame, or a
Forest commit named in it.  python research/perf/vlua.py out/perf/p9-w ... [--min 50]"""
import argparse, json
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('folders', nargs='+')
p.add_argument('--min', type=float, default=50)
a = p.parse_args()
for folder in a.folders:
    g = json.loads((Path(folder) / 'report.json').read_text(encoding='utf-8'))['game']
    long = (g.get('ledger') or {}).get('long') or []
    if isinstance(long, dict):
        long = list(long.values())
    big = []
    for s in ((g.get('native') or {}).get('pool') or {}).get('bigAt') or []:
        t, gap, mb = s.split('/')
        big.append((float(t), float(gap), int(mb)))
    rows = [r for r in long if r[3] >= a.min]
    tally = {'vm fall': 0, 'forest': 0, 'both': 0, 'neither': 0}
    print(f'\n{Path(folder).name}: {len(rows)} frames with VLUA >= {a.min:g} ms, bigAt {len(big)}')
    for r in sorted(rows, key=lambda r: r[0]):
        near = [b for b in big if abs(b[0] - r[0]) < .35]
        did = r[-1] if isinstance(r[-1], str) else ''
        forest = 'forest=1' in did or 'F:' in did
        key = 'both' if near and forest else 'vm fall' if near else 'forest' if forest else 'neither'
        tally[key] += 1
        print(f'  {r[0]:6.1f} {r[1]:6.1f} VLUA {r[3]:6.1f}  {key:8} {near[:1]} {did[:90]}')
    print(' ', tally)
