"""Contact sheets of the portraits: python earthng/housekit/sheet.py [region] [--cols 4]"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[2] / 'out' / 'housekit'
p = argparse.ArgumentParser()
p.add_argument('region', nargs='?', default='')
p.add_argument('--cols', type=int, default=4)
p.add_argument('--w', type=int, default=480)
a = p.parse_args()
files = sorted(f for f in (OUT / 'look').glob(f'{a.region}*.png'))
first = Image.open(files[0])
h = a.w * first.height // first.width
page = Image.new('RGB', (a.cols * a.w, -(-len(files) // a.cols) * h))
d = ImageDraw.Draw(page)
for k, f in enumerate(files):
    x, y = k % a.cols * a.w, k // a.cols * h
    page.paste(Image.open(f).convert('RGB').resize((a.w, h), Image.LANCZOS), (x, y))
    d.text((x + 6, y + 4), f.stem, fill=(255, 255, 255))
page.save(OUT / f"sheet_{a.region or 'all'}.jpg", quality=88)
print(OUT / f"sheet_{a.region or 'all'}.jpg", len(files))
