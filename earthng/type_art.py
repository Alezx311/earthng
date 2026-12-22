"""The letters of shop signs: an atlas a face, each letter with its own advance.

  python earthng/type_art.py --lua            # mod/lua/ge/extensions/e2r/type_lib.lua
  python earthng/type_art.py --sheet out/type.png

The address plates and road signs are set in one monospace face at a fixed step (fast_art.glyph_art,
generator.lua BLD.glyphs). A shop's own name is set here (20.12, the user: the signs' font is poor,
make it more readable): four open faces the game itself ships in ui/common, bold and wide enough
to read from a car, and a letter moves the line on by its own advance. A face is one opacity atlas
of PER x PER cells of CELL px, a glyph centred on its advance in its cell, so the generator lays
a quad a letter from the cell and steps by the table (type_lib.lua: the glyphs' string, and per
face the cap height, the baseline and every advance, all in cells).

GLYPHS begins with the plates' set without its Latin-1 letters (fast_style.GLYPHS up to z) and goes
on with what European names add to it (Bäckerei, Łódź). The plates got the 62 Latin-1 letters of
their own later; taken from there whole, they would leave no cells for ť, ő, ğ and the like.

The fonts are read from the BeamNG install at build time, as glyph_art does; only the drawn atlas
goes into the planet. Noto Sans, Roboto, Roboto Slab: OFL / Apache 2.0; Russo One: OFL.
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
LUA = HERE.parent / 'mod/lua/ge/extensions/e2r/type_lib.lua'
VERSION = '1'           # change whenever a face, a glyph or the cell changes
CELL, PER = 128, 16
FACES = {
    'sans': 'ui/common/Noto_Sans/static/NotoSans-ExtraBold.ttf',
    'cond': 'ui/common/Roboto/static/Roboto_Condensed-Bold.ttf',
    'slab': 'ui/common/Roboto_Slab/static/RobotoSlab-Bold.ttf',
    'display': 'ui/common/RussoOne-Regular.ttf',
}
# a line too long for its room is set in the narrower face before it shrinks
NARROWER = {'sans': 'cond', 'slab': 'cond', 'display': 'cond'}
# what shop names of Europe and the Americas use beyond the plates' set
MORE = ('&!+:;"?%@#*«»–' 'ÀÁÂÃÄÅÆÇÈÉÊËÍÎÏÑÓÔÕÖØÙÚÛÜÝàáâãäåæçèéêëíîïñóôõöøùúûüýß'
        'ĄĆĘŁŃŚŹŻąćęłńśźżČĎĚŇŘŠŤŮŽčďěňřšťůžŐŰőűĞİŞğışĂȘȚășț')


def glyphs():
    import fast_style
    seen = ''.join(ch for ch in fast_style.GLYPHS if not 'À' <= ch <= 'ÿ')
    return seen + ''.join(ch for ch in dict.fromkeys(MORE) if ch not in seen)[:PER * PER - len(seen)]


def font_path(face):
    import fast_art
    game = fast_art.game_dir()
    return Path(game) / FACES[face] if game else None


def ready():
    return all((p := font_path(face)) and p.exists() for face in FACES)


_built = {}


def face_art(face):
    """(opacity atlas, table) of a face. A glyph the font lacks leaves its cell empty and has no
    advance: the generator then sets its base letter, as on the plates."""
    if face in _built:
        return _built[face]
    path, chars = font_path(face), glyphs()
    probe = ImageFont.truetype(str(path), 48)
    blank = bytes(probe.getmask('\U0010fffe')), probe.getlength('\U0010fffe')      # what the face draws for a letter it lacks
    drawn = [ch for ch in chars if ch == ' ' or (bytes(probe.getmask(ch)), probe.getlength(ch)) != blank]
    has = set(drawn)
    size = 96
    while True:
        font = ImageFont.truetype(str(path), size)
        boxes = [font.getbbox(ch) for ch in drawn]
        top, bottom = min(b[1] for b in boxes), max(b[3] for b in boxes)
        widest = max(max(font.getlength(ch), b[2] - b[0]) for ch, b in zip(drawn, boxes))
        if bottom - top <= CELL - 12 and widest <= CELL - 12:       # 6 px clear on every side: a neighbour's mips stay out
            break
        size -= 1
    atlas = Image.new('L', (PER * CELL, PER * CELL), 0)
    d = ImageDraw.Draw(atlas)
    y0 = (CELL - (bottom - top)) // 2 - top                 # where the font's origin row lies in a cell
    advance = {}
    for k, ch in enumerate(chars):
        if ch not in has:
            continue
        step = font.getlength(ch)
        d.text(((k % PER) * CELL + (CELL - step) / 2, (k // PER) * CELL + y0), ch, font=font, fill=255)
        advance[ch] = round(step / CELL, 4)
    cap = font.getbbox('H')
    _built[face] = atlas, {'cap': round((cap[3] - cap[1]) / CELL, 4),             # cap height, in cells
                           'base': round((CELL - (y0 + cap[3])) / CELL, 4),       # the baseline over a cell's bottom
                           'advance': advance}
    return _built[face]


def build(r):
    """type_<face>_o.data.png for every face, flipped like the facades so v grows upward (the
    letters' white is the plates' glyphs.color). Missing fonts leave no file."""
    if not ready():
        return False
    for face in FACES:
        face_art(face)[0].convert('RGB').transpose(Image.FLIP_TOP_BOTTOM).save(r / f'type_{face}_o.data.png')
    (r / 'type.version').write_text(VERSION)
    return True


def lua_text():
    import fast_style
    chars = glyphs()
    lines = ['-- Generated by earthng/type_art.py --lua from the fonts of the BeamNG install; do not edit.',
             "-- The letters of shop signs (generator.lua BLD.TYPE): a face is an atlas of perRow x perRow cells,",
             '-- glyph k (0-based, in the order of `glyphs`) in cell k, centred on its advance. cap, base and',
             '-- adv are in cells: the capitals\' height, the baseline over the cell\'s bottom, and the step',
             '-- of each glyph (0: the face lacks it).',
             'return {',
             f"  art = '{fast_style.ART}/real/type_sans_o.data.dds',",
             f'  version = {VERSION}, perRow = {PER},',
             f'  glyphs = [==[{chars}]==],',
             '  narrower = {' + ', '.join(f"{a} = '{b}'" for a, b in NARROWER.items()) + '},',
             '  faces = {']
    for face in FACES:
        _, t = face_art(face)
        steps = ', '.join(f"{t['advance'].get(ch, 0):g}" for ch in chars)
        lines.append(f"    {face} = {{cap = {t['cap']:g}, base = {t['base']:g}, adv = {{{steps}}}}},")
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def write_lua():
    LUA.write_text(lua_text(), encoding='utf8', newline='\n')
    return LUA


def width(text, face, cap, track=0.):
    """Width in px of a line whose capitals are `cap` px tall, `track` of the cap between letters."""
    t = face_art(face)[1]
    k = cap / t['cap']
    return sum(t['advance'].get(ch, t['advance'].get(' ', .3)) * k for ch in text) + track * cap * (len(text) - 1)


def lay(text, face, cap, track=0.):
    """The line as the generator lays it: each glyph's whole cell as a quad, centred on its
    advance. Returns its opacity (L) cropped to the ink."""
    atlas, t = face_art(face)
    chars = glyphs()
    side = max(1, round(cap / t['cap']))
    out = Image.new('L', (int(width(text, face, cap, track)) + 2 * side, side + 4), 0)
    x = float(side)
    for ch in text:
        step = t['advance'].get(ch)
        if step is None:
            x += t['advance'].get(' ', .3) * side + track * cap
            continue
        n = chars.index(ch)
        cell = atlas.crop(((n % PER) * CELL, (n // PER) * CELL, (n % PER + 1) * CELL, (n // PER + 1) * CELL))
        cell = cell.resize((side, side), Image.LANCZOS)
        at = round(x + step * side / 2 - side / 2)
        out.paste(Image.composite(cell, out.crop((at, 2, at + side, 2 + side)), cell.point(lambda v: 255 if v else 0)), (at, 2))
        x += step * side + track * cap
    return out.crop(out.getbbox())


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--lua', action='store_true', help='rewrite type_lib.lua')
    ap.add_argument('--sheet', help='write a picture of every face to this file')
    a = ap.parse_args()
    if not ready():
        raise SystemExit('the fonts of the BeamNG install were not found (BEAMNG_DIR)')
    if a.lua:
        print(write_lua())
    if a.sheet:
        rows = [(face, text) for face in FACES for text in ("Кав'ярня на розі", 'Bäckerei Müller & Söhne', 'Żabka 24/7')]
        sheet = Image.new('L', (1400, 90 * len(rows)), 24)
        for n, (face, text) in enumerate(rows):
            sheet.paste(lay(text, face, 44, .03), (20, n * 90 + 18))
        Path(a.sheet).parent.mkdir(parents=True, exist_ok=True)
        sheet.save(a.sheet)
        print(a.sheet)


if __name__ == '__main__':
    main()
