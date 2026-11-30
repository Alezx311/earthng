"""One line a run: frames, the spawn queue's depth and the near detail (research/goal).

    python research/goal/frames_row.py out/goal/<run> ...
"""
import json
import sys
from pathlib import Path

for folder in sys.argv[1:]:
    try:
        g = json.loads((Path(folder) / 'report.json').read_text(encoding='utf8'))['game']
    except (OSError, ValueError, KeyError):
        print(Path(folder).name, 'no report')
        continue
    f, a = g.get('driveFrames') or {}, g.get('ahead') or {}
    q = [r[-1] for r in g.get('trace') or [] if isinstance(r[-1], (int, float))]
    n, rt = max(1, a.get('frames') or 0), max(1, a.get('ringTiles') or 0)
    ms = g.get('ledger', {}).get('over') if isinstance(g.get('ledger'), dict) else None
    errs = g.get('luaErrors')
    print(f"{Path(folder).name:22s} mean {f.get('meanFrameMs', 0):5.1f} p50 {f.get('p50FrameMs')} p99 {f.get('p99FrameMs')} "
          f">33 {f.get('over33')} >100 {f.get('over100')} worst {f.get('worstFrameMs', 0):.0f} | queue max {max(q) if q else '-'} "
          f"end {q[-1] if q else '-'} | at camera no scene {100 * (a.get('scene0') or 0) / n:.0f} no grass {100 * (a.get('grass0') or 0) / n:.0f} % "
          f"| 200 m: road {100 * (a.get('ringRoad') or 0) / rt:.0f} scene {100 * (a.get('ringScene') or 0) / rt:.0f} "
          f"grass {100 * (a.get('ringGrass') or 0) / rt:.0f} %" + (f' | lua errors {errs}' if errs else ''))
