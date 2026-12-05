"""The world tour's town signs: each stop's name in its own language and script, drawn once.

  python earthng/tour_names_art.py --render     # earthng/tour_names.png by headless Edge, then --lua
  python earthng/tour_names_art.py --lua        # mod/lua/ge/extensions/e2r/tour_names_lib.lua
  python earthng/tour_names_art.py --sheet out/tour_names.png

The planet's glyph atlas (fast_art.glyph_art) holds Latin and Cyrillic letters cut one by one; Thai,
Devanagari, Arabic, Han, Myanmar, Tibetan or Ethiopic letters are shaped from their neighbours,
which a cell a letter cannot do (and Pillow here has no shaping engine). So each sign is drawn
whole by a browser (5.12, the user: the tour's signs said every name in Ukrainian): its own names
(proving_tour.LOCAL) and a Latin line under a name not in Latin letters, white on black, one cell
of PER x ROWS cells of CELL px. The picture is kept in earthng/tour_names.png, so a planet build
needs no browser; the generator draws a cell as the board's face (generator.lua SIGNS.drawTown on
the tour, tour_names_lib.lua: each stop's cell and the share of its width the letters use).

The fonts: Noto Sans (Latin, Cyrillic, Greek), Noto Sans SC/TC/JP/KR, all OFL, from the game's own
UI fonts; the scripts they lack from Windows' own (Nirmala UI, Leelawadee UI, Myanmar Text,
Microsoft Himalaya, Ebrima, MV Boli, Gadugi, Segoe UI). Only the drawn letters are kept.
"""
import argparse
import html
import os
from pathlib import Path
import subprocess
import tempfile
import unicodedata

from PIL import Image

HERE = Path(__file__).resolve().parent
SOURCE = HERE / 'tour_names.png'
LUA = HERE.parent / 'mod/lua/ge/extensions/e2r/tour_names_lib.lua'
VERSION = '1'           # change whenever a sign's picture or its cell changes
PER, ROWS, CELL = 8, 32, (512, 128)
PAD = 10                # px of a cell kept clear round its letters
GAME_FONTS = Path(os.environ.get('BEAMNG_DIR', r'C:/Program Files (x86)/Steam/steamapps/common/BeamNG.drive')) / 'ui/common'
EDGE = [Path(r'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'),
        Path(r'C:/Program Files/Microsoft/Edge/Application/msedge.exe')]
# the game's fonts by the name the page gives them
FACES = {'EarthNG Sans': 'Noto_Sans/static/NotoSans-Bold.ttf', 'EarthNG SC': 'Noto_Sans_SC/static/NotoSansSC-Bold.ttf',
         'EarthNG TC': 'Noto_Sans_TC/static/NotoSansTC-Bold.ttf', 'EarthNG JP': 'Noto_Sans_JP/static/NotoSansJP-Bold.ttf',
         'EarthNG KR': 'Noto_Sans_KR/static/NotoSansKR-Bold.ttf'}
# a script's font, and how large it draws against Noto Sans at one size (Himalaya's letters are small)
SCRIPT_FONT = {'latin': ('EarthNG Sans', 1.), 'cyrillic': ('EarthNG Sans', 1.), 'greek': ('EarthNG Sans', 1.),
               'han': ('EarthNG SC', 1.), 'hangul': ('EarthNG KR', 1.), 'arabic': ('Segoe UI', 1.),
               'hebrew': ('Segoe UI', 1.), 'devanagari': ('Nirmala UI', 1.), 'bengali': ('Nirmala UI', 1.),
               'sinhala': ('Nirmala UI', 1.), 'tamil': ('Nirmala UI', 1.), 'thai': ('Leelawadee UI', 1.),
               'lao': ('Leelawadee UI', 1.), 'khmer': ('Leelawadee UI', 1.), 'myanmar': ('Myanmar Text', .9),
               'tibetan': ('Microsoft Himalaya', 2.), 'ethiopic': ('Ebrima', 1.), 'tifinagh': ('Ebrima', 1.),
               'thaana': ('MV Boli', 1.), 'canadian': ('Gadugi', 1.)}
# scripts that reach far above or below their line keep it apart from the next one
TALL = {'arabic': 1.4, 'hebrew': 1.3, 'thai': 1.3, 'lao': 1.3, 'khmer': 1.3, 'myanmar': 1.3, 'devanagari': 1.3,
        'bengali': 1.3, 'sinhala': 1.3, 'tamil': 1.3, 'tibetan': 1.1, 'ethiopic': 1.25, 'thaana': 1.4}
# Han characters by the country's own forms: Japan's, Hong Kong's and Taiwan's traditional ones
HAN = {'JP': 'EarthNG JP', 'HK': 'EarthNG TC', 'TW': 'EarthNG TC'}
# the size of a sign's lines (px of a 128 px cell), by how many it has; a name shrinks to its cell
SIZES = {1: (78,), 2: (60, 36), 3: (42, 38, 28)}
TWO_NAMES = (50, 50)    # two names of one rank in Latin letters (Helsinki, Helsingfors)


def script(text):
    """The script of a text's first letter: 'latin', 'han', 'thai' and so on."""
    for ch in text:
        if not ch.isalpha():
            continue
        name = unicodedata.name(ch, '')
        if name.startswith('CJK') or name.startswith('HIRAGANA') or name.startswith('KATAKANA'):
            return 'han'
        if name.startswith('HANGUL'):
            return 'hangul'
        if name.startswith('CANADIAN SYLLABICS'):
            return 'canadian'
        first = name.split(' ')[0].lower()
        return first if first in SCRIPT_FONT else 'latin'
    return 'latin'


def plates():
    """[(stop id, [(line, script)], iso)] in the stops' order: a stop's cell is its place here."""
    import proving_tour
    return [(st.id, [(line, script(line)) for line in st.sign], st.iso) for st in proving_tour.stops()]


def page():
    """The HTML of the whole atlas: PER x ROWS cells, white letters on black, each line fitted to
    its cell's width by the page's own script before the shot."""
    w, h = CELL
    faces = '\n'.join(f"@font-face {{font-family: '{name}'; src: url('{(GAME_FONTS / rel).as_uri()}'); font-weight: 700;}}"
                      for name, rel in FACES.items())
    cells = []
    for k, (sid, lines, iso) in enumerate(plates()):
        x, y = (k % PER) * w, (k // PER) * h
        sizes = TWO_NAMES if len(lines) == 2 and all(s == 'latin' for _, s in lines) else SIZES[len(lines)]
        spans = []
        for (text, sc), size in zip(lines, sizes):
            family, scale = SCRIPT_FONT[sc]
            if sc == 'han':
                family = HAN.get(iso, family)
            direction = 'rtl' if sc in ('arabic', 'hebrew', 'thaana') else 'ltr'
            spans.append(f'<div class="l" dir="{direction}" style="font-family: \'{family}\', \'Segoe UI\'; '
                         f'font-size: {size * scale:.1f}px; line-height: {TALL.get(sc, 1.12)}">{html.escape(text)}</div>')
        cells.append(f'<div class="c" id="{sid}" style="left: {x}px; top: {y}px">{"".join(spans)}</div>')
    return f'''<!DOCTYPE html><html><head><meta charset="utf-8"><style>
{faces}
html, body {{margin: 0; padding: 0; background: #000; overflow: hidden;}}
.c {{position: absolute; width: {w}px; height: {h}px; display: flex; flex-direction: column;
     align-items: center; justify-content: center; overflow: hidden;}}
.l {{color: #fff; font-weight: 700; white-space: nowrap; line-height: 1.12;}}
</style></head><body style="width: {PER * w}px; height: {ROWS * h}px">
{''.join(cells)}
<script>
document.fonts.ready.then(() => {{
  for (const c of document.querySelectorAll('.c')) {{
    const lines = [...c.querySelectorAll('.l')];
    for (const l of lines) {{
      let size = parseFloat(l.style.fontSize);
      while (l.scrollWidth > {w - 2 * PAD} && size > 8) {{ size -= 1; l.style.fontSize = size + 'px'; }}
    }}
    const tall = () => lines.reduce((a, l) => a + l.getBoundingClientRect().height, 0);
    let guard = 0;
    while (tall() > {h - 4} && guard++ < 40) {{
      for (const l of lines) l.style.fontSize = (parseFloat(l.style.fontSize) * .96) + 'px';
    }}
  }}
  document.title = 'ready';
}});
</script></body></html>'''


def edge():
    for path in EDGE:
        if path.exists():
            return path
    raise FileNotFoundError('Microsoft Edge (msedge.exe) is needed to draw the signs')


def render(emit=print):
    """earthng/tour_names.png: the page shot by headless Edge, kept as one grey picture."""
    w, h = CELL
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / 'names.html').write_text(page(), encoding='utf-8')
        shot = tmp / 'shot.png'
        subprocess.run([str(edge()), '--headless', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1',
                        f'--window-size={PER * w},{ROWS * h}', '--virtual-time-budget=15000',
                        '--allow-file-access-from-files', f'--user-data-dir={tmp / "profile"}',
                        f'--screenshot={shot}', (tmp / 'names.html').as_uri()],
                       check=True, capture_output=True, timeout=180)
        im = Image.open(shot).convert('L')
    if im.size != (PER * w, ROWS * h):
        raise RuntimeError(f'the shot is {im.size}, not {(PER * w, ROWS * h)}')
    im.save(SOURCE, optimize=True)
    emit(f'tour names: {len(plates())} signs -> {SOURCE}')
    return im


def used(im=None):
    """{stop id: the share of its cell's width its letters take, centred}, from the picture."""
    im = im or Image.open(SOURCE).convert('L')
    w, h = CELL
    out = {}
    for k, (sid, _, _) in enumerate(plates()):
        x, y = (k % PER) * w, (k // PER) * h
        box = im.crop((x, y, x + w, y + h)).point(lambda v: 255 if v > 40 else 0).getbbox()
        if not box:
            raise RuntimeError(f'{sid}: its cell is empty')
        half = max(w / 2 - box[0], box[2] - w / 2) + PAD / 2
        out[sid] = round(min(1., 2 * half / w), 3)
    return out


def ready():
    return SOURCE.exists()


def build(r):
    """tour_names.color.png (white) and tour_names_o.data.png in the art folder r, flipped like the
    glyphs so v grows upward. Without the picture nothing is written (the signs keep the glyphs)."""
    if not ready():
        return False
    alpha = Image.open(SOURCE).convert('L')
    Image.new('RGB', alpha.size, (255, 255, 255)).save(r / 'tour_names.color.png')
    alpha.convert('RGB').transpose(Image.FLIP_TOP_BOTTOM).save(r / 'tour_names_o.data.png')
    (r / 'tour_names.version').write_text(VERSION)
    return True


def lua_text(im=None):
    """tour_names_lib.lua: the atlas's grid and each stop's cell, width share and lines."""
    share = used(im)
    rows = []
    for k, (sid, lines, _) in enumerate(plates()):
        rows.append(f"  ['{sid}'] = {{{k}, {share[sid]:g}, {len(lines)}}},")
    return ("-- Generated by earthng/tour_names_art.py --lua: do not edit. The world tour's town signs\n"
            "-- (fast_style 'tour_names'): per x rows cells of aspect w / h, row 0 at the top;\n"
            "-- cells[stop id] = {cell from the top-left, the share of its width the letters take (centred), lines}.\n"
            f"return {{version = '{VERSION}', per = {PER}, rows = {ROWS}, aspect = {CELL[0] / CELL[1]:g}, count = {len(rows)},\n"
            ' cells = {\n' + '\n'.join(rows) + '\n }}\n')


def write_lua(im=None):
    LUA.write_text(lua_text(im), encoding='utf8', newline='\n')
    return LUA


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--render', action='store_true', help='draw earthng/tour_names.png with headless Edge, then the Lua')
    p.add_argument('--lua', action='store_true', help='write tour_names_lib.lua from the picture')
    p.add_argument('--html', type=Path, help='write the page, to look at in a browser')
    p.add_argument('--sheet', type=Path, help='write the atlas as one picture, to look at')
    a = p.parse_args()
    im = None
    if a.html:
        a.html.write_text(page(), encoding='utf-8')
        print(a.html)
    if a.render:
        im = render()
    if a.render or a.lua:
        print(write_lua(im))
    if a.sheet:
        a.sheet.parent.mkdir(parents=True, exist_ok=True)
        Image.open(SOURCE).save(a.sheet)
        print(a.sheet)


if __name__ == '__main__':
    main()
