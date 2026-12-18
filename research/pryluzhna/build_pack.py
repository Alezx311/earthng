"""The 1 km spot pack round Pryluzhna 4/15 with the palette the vision model read off photos.

    python research/pryluzhna/build_pack.py out/pryluzhna pryl-ai [--source enriched.osm.pbf]

The pack is spot_pack's (same box, DEM and exporter as the base pack pryl-base); its look is
Ukraine's recommended one plus palette.json's 'palette' (looks.canonical_palette).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
import looks  # noqa: E402
import places  # noqa: E402
import spot_pack  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('root', type=Path)
    ap.add_argument('id')
    ap.add_argument('--source', default='area.osm.pbf')
    a = ap.parse_args()
    palette = json.loads((a.root / 'palette.json').read_text(encoding='utf-8'))['palette']
    look = looks.recommended('ukraine', places.by_id(places.load_index(ROOT)))
    look = looks.canonical({**look, 'palette': palette})
    print('look', json.dumps(look, ensure_ascii=False))
    print(spot_pack.build_spot(a.id, f'Pryluzhna ({a.id})', 50.4603, 30.3445, 1.0, str(a.root / a.source), look,
                               a.root / 'packs', landing=(50.46036, 30.34419)))


if __name__ == '__main__':
    main()
