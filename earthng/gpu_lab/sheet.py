"""Contact sheets: reference picture | TRELLIS.2 | Hunyuan3D-2.1, one row per object; textures in a row."""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

results, pics, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
lab = json.loads(Path(sys.argv[4]).read_text())
S = 256
names = list(lab['objects'])
sheet = Image.new('RGB', (S * 3, S * len(names)), (40, 40, 40))
d = ImageDraw.Draw(sheet)
for i, n in enumerate(names):
    for j, p in enumerate((results / 'images' / f'{n}.png', pics / f'trellis_{n}.png', pics / f'hunyuan_{n}.png')):
        if p.exists():
            sheet.paste(Image.open(p).convert('RGB').resize((S, S)), (j * S, i * S))
    d.text((4, i * S + 4), n, fill=(255, 255, 0))
sheet.save(out / 'lab_objects.jpg', quality=85)
tex = sorted((results / 'textures').glob('*.png'))
if tex:
    row = Image.new('RGB', (S * len(tex), S))
    for k, p in enumerate(tex):
        row.paste(Image.open(p).convert('RGB').resize((S, S)), (k * S, 0))
    row.save(out / 'lab_textures.jpg', quality=85)
