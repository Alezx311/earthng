"""One line a replay (research/terrain/replay.sh): what was missing ahead, the pool, the frames.

    python research/terrain/replay_summary.py out/terrain/r1-nyc-base out/terrain/r2-nyc ...
"""
import json
import sys
from pathlib import Path


def row(folder):
    path = Path(folder) / 'report.json'
    try:
        g = json.loads(path.read_text(encoding='utf8')).get('game') or {}
    except (OSError, ValueError):
        return f'{Path(folder).name}: no report'
    a = g.get('ahead') or {}
    n = max(1, a.get('frames') or 0)

    def pc(key):
        return f'{100 * (a.get(key) or 0) / n:.1f}'

    p = (g.get('native') or {}).get('pool') or {}
    duty = 100 * (p.get('busyMs') or 0) / max(1, p.get('wallMs') or 0)
    need_n, need_ms = p.get('needN') or [], p.get('needMs') or []
    need = ' '.join(f'{k}:{need_n[k]}x{need_ms[k] / max(1, need_n[k]):.1f}' for k in range(len(need_n)) if need_n[k])
    f = g.get('driveFrames') or {}
    blocked = ' LANDING BLOCKED' if g.get('descentBlocked') else ''
    seen = ''
    if 'land0' in a:
        seen = (f' | NOT DRAWN land 0/4/8/12 s {pc("land0")}/{pc("land4")}/{pc("land8")}/{pc("land12")} % '
                f'city {pc("city0")}/{pc("city4")}/{pc("city8")}/{pc("city12")} %')
    if a.get('ringTiles'):
        rt = a['ringTiles']
        seen += (f" | NEAR at camera: no road {pc('near0')} no scene {pc('scene0')} no grass {pc('grass0')} % ; within 200 m "
                 f"road {100 * (a.get('ringRoad') or 0) / rt:.0f} scene {100 * (a.get('ringScene') or 0) / rt:.0f} "
                 f"grass {100 * (a.get('ringGrass') or 0) / rt:.0f} %")
    return (f'{Path(folder).name}: no road 4/8/12 s {pc("road4")}/{pc("road8")}/{pc("road12")} % | no scene {pc("scene4")}/{pc("scene8")}/'
            f'{pc("scene12")} % | no ground 2 km {pc("ground2km")} % | jobs {p.get("sent")}/{p.get("done")}/{p.get("cancelled")} '
            f'duty {duty:.0f} % | frame mean {f.get("meanFrameMs", 0):.1f} p99 {f.get("p99FrameMs", 0):.0f} >33 {f.get("over33")} '
            f'>100 {f.get("over100")} | scenes on time/behind {g.get("scenesOnTime")}/{g.get("scenesBehind")}'
            + seen + (f' | need {need}' if need else '') + blocked)


if __name__ == '__main__':
    for folder in sys.argv[1:]:
        print(row(folder))
