"""Letters for signs: an atlas a face with each letter's own advance, from the open fonts the game ships.

    python earthng/assetlab/signfont.py           # data/library2d/fonts/<face>.png + <face>.json

Today the wall letters are one face (Noto Sans Mono Bold) in 64 px cells laid at one fixed step,
and a letter with a mark the atlas lacks is set as its base letter (Bäckerei -> Backerei). Here a
face is a 16 x 16 grid of 128 px cells (the same grid the generator already cuts), a glyph centred
on its advance in its cell, and a table: the advance of every glyph in cells, the cap height and
the baseline. A sign is then laid a quad a letter, each moved on by its own advance.

GLYPHS begins with fast_style.GLYPHS, so a cell index of the old atlas is the same here.
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'earthng'))
OUT = ROOT / 'data' / 'library2d' / 'fonts'
CELL, PER_ROW = 128, 16
FACES = {
    'sans': 'ui/common/Noto_Sans/static/NotoSans-ExtraBold.ttf',
    'cond': 'ui/common/Roboto/static/Roboto_Condensed-Bold.ttf',
    'narrow': 'ui/common/Noto_Sans/static/NotoSans_ExtraCondensed-Bold.ttf',
    'slab': 'ui/common/Roboto_Slab/static/RobotoSlab-Bold.ttf',
    'display': 'ui/common/RussoOne-Regular.ttf',
    'play': 'ui/common/Play-Bold.ttf',
}
# what shop names of Europe and the Americas use beyond the old set
MORE = ('&!+:;"?%@#*«»–' 'ÀÁÂÃÄÅÆÇÈÉÊËÍÎÏÑÓÔÕÖØÙÚÛÜÝàáâãäåæçèéêëíîïñóôõöøùúûüýß'
        'ĄĆĘŁŃŚŹŻąćęłńśźżČĎĚŇŘŠŤŮŽčďěňřšťůžŐŰőűĞİŞğışĂȘȚășț')


def glyphs():
    import fast_style
    seen = fast_style.GLYPHS
    return seen + ''.join(ch for ch in dict.fromkeys(MORE) if ch not in seen)[:PER_ROW * PER_ROW - len(seen)]


def font_path(face):
    import fast_art
    return Path(fast_art.game_dir()) / FACES[face]


def build(face):
    """(opacity atlas, table) of a face. A glyph the font lacks leaves its cell empty and has no
    advance in the table: the generator then folds it to its base letter as it does now."""
    path, chars = font_path(face), glyphs()
    from fontTools.ttLib import TTFont
    has = TTFont(path, lazy=True).getBestCmap()
    chars_in = [ch for ch in chars if ord(ch) in has]
    size = 96
    while True:
        font = ImageFont.truetype(str(path), size)
        boxes = [font.getbbox(ch) for ch in chars_in]
        top, bottom = min(b[1] for b in boxes), max(b[3] for b in boxes)
        widest = max(max(font.getlength(ch), b[2] - b[0]) for ch, b in zip(chars_in, boxes))
        if bottom - top <= CELL - 6 and widest <= CELL - 6:
            break
        size -= 1
    side = PER_ROW * CELL
    atlas = Image.new('L', (side, side), 0)
    d = ImageDraw.Draw(atlas)
    y0 = (CELL - (bottom - top)) // 2 - top                 # where the font's origin row lies in a cell
    table = {}
    for k, ch in enumerate(chars):
        if ord(ch) not in has:
            continue
        advance = font.getlength(ch)
        d.text(((k % PER_ROW) * CELL + (CELL - advance) / 2, (k // PER_ROW) * CELL + y0), ch, font=font, fill=255)
        table[ch] = round(advance / CELL, 4)
    cap = font.getbbox('H')
    return atlas, {'face': face, 'font': FACES[face], 'cell': CELL, 'perRow': PER_ROW, 'glyphs': chars,
                   'cap': round((cap[3] - cap[1]) / CELL, 4),              # cap height, in cells
                   'base': round((CELL - (y0 + cap[3])) / CELL, 4),       # the baseline over a cell's bottom
                   'advance': table}


_loaded = {}


def load(face):
    if face not in _loaded:
        if not (OUT / f'{face}.json').exists():
            main([face])
        _loaded[face] = (Image.open(OUT / f'{face}.png'), json.loads((OUT / f'{face}.json').read_text(encoding='utf8')))
    return _loaded[face]


def width(text, face, cap, track=0.):
    """Width in px of a line whose capitals are `cap` px tall, `track` of the cap between letters."""
    _, t = load(face)
    k = cap / (t['cap'] * t['cell'])
    return sum(t['advance'].get(ch, t['advance'].get(' ', .3)) * t['cell'] * k for ch in text) + track * cap * (len(text) - 1)


def lay(text, face, cap, track=0.):
    """The line as the game would lay it: each glyph's whole cell as a quad, centred on its
    advance. Returns its opacity (L) cropped to the ink."""
    atlas, t = load(face)
    k = cap / (t['cap'] * t['cell'])
    side = max(1, round(t['cell'] * k))
    out = Image.new('L', (int(width(text, face, cap, track)) + 2 * side, side + 4), 0)
    x = float(side)
    for ch in text:
        advance = t['advance'].get(ch)
        if advance is None:
            x += t['advance'].get(' ', .3) * side + track * cap
            continue
        n = t['glyphs'].index(ch)
        cell = atlas.crop(((n % PER_ROW) * CELL, (n // PER_ROW) * CELL, (n % PER_ROW + 1) * CELL, (n // PER_ROW + 1) * CELL))
        cell = cell.resize((side, side), Image.LANCZOS)
        at = round(x + advance * side / 2 - side / 2)
        out.paste(Image.composite(cell, out.crop((at, 2, at + side, 2 + side)), cell.point(lambda v: 255 if v else 0)), (at, 2))
        x += advance * side + track * cap
    return out.crop(out.getbbox())


def main(faces=None):
    OUT.mkdir(parents=True, exist_ok=True)
    for face in faces or FACES:
        atlas, table = build(face)
        atlas.save(OUT / f'{face}.png')
        (OUT / f'{face}.json').write_text(json.dumps(table, ensure_ascii=False, indent=1), encoding='utf8')
        missing = [ch for ch in table['glyphs'] if ch not in table['advance']]
        print(face, len(table['advance']), 'glyphs, cap', table['cap'], 'missing', len(missing))


if __name__ == '__main__':
    main()
