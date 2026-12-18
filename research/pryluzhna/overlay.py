"""Draw the square's OSM buildings over the orthophoto mosaic (a check that both line up).

    python research/pryluzhna/overlay.py out/pryluzhna [scale]
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ortho  # noqa: E402


def main(root, scale='0.25'):
    root, scale = Path(root), float(scale)
    meta = json.loads((root / 'ortho' / 'mosaic.json').read_text(encoding='utf-8'))
    im = Image.open(root / 'ortho' / 'mosaic_z19.jpg')
    im = im.resize((int(im.width * scale), int(im.height * scale)))
    d = ImageDraw.Draw(im)
    for b in json.loads((root / 'buildings.json').read_text(encoding='utf-8')):
        pts = [tuple(c * scale for c in ortho.pixel(meta, la, lo)) for la, lo in b['ring']]
        colour = 'yellow' if 'building:levels' in b['tags'] else 'red'
        d.line(pts + [pts[0]], fill=colour, width=2)
    im.save(root / 'overlay.jpg', quality=85)
    print(im.size)


if __name__ == '__main__':
    main(*sys.argv[1:])
