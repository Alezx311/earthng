"""The second look of a house: its shape once more in another wall and another roof.

A copy in the game's Forest cannot be painted, and a footprint has two or three houses of its size
to choose from, so a street showed one house again and again. Here every house gets another set of
materials over the same mesh (cook.py writes it as <name>_v2.cdae): nothing is built in Blender
again, and a house more in the planet's ZIP costs 0.1 MB.

GROUPS: by region, the words that may stand for one another there, in the order they
follow, each unlike the one before it. A wall
or a roof in no group stays as it is; a flat roof ('r:membrane' unpainted) is in none.
"""


def paints(kind, names):
    return [f'{kind}:{n}' for n in names.split()]


CLAY = paints('r:clay_tile', 'clay oldclay umber')
SLATE = paints('r:slate', 'slate stone graphite')
CONCRETE = paints('r:concrete_tile', 'umber slate graphite oldclay')
SHEET = paints('r:membrane', 'graphite zinc choco slate')          # standing seams
TILE = paints('r:metal_tile', 'graphite choco slate brown cherry')
PAN = paints('r:pantile', 'oldclay graphite clay')
SHINGLE = paints('r:asphalt_shingle', 'umber slate graphite stone')
BEAVER = paints('r:beaver_tail', 'oldclay umber clay')
RENDER = paints('w:plaster_scratch', 'white beige warm lightgrey cream sand')
SMOOTH = paints('w:plaster_smooth', 'white lightgrey sand warm')
ROUGH = paints('w:plaster_rough', 'white cream warm')
STUCCO = paints('w:stucco_warm', 'white sand cream ochre beige peach')
BRICK = ['w:brick_red', 'w:brick_yellow', 'w:brick_silicate']
MUD = paints('w:mud_plaster', 'mud ochre sand')
PASTEL = paints('w:plaster_smooth', 'white yellow terracotta mint sky pink ochre cream peach sage')

GROUPS = {
    'ukraine': [RENDER + paints('w:plaster_scratch', 'peach olive'), SMOOTH, paints('w:siding_vinyl', 'sand lightgrey white'), BRICK,
                paints('w:boards_vertical', 'tar larch graphite'), TILE + paints('r:metal_tile', 'black green'), SHEET, paints('r:profiled', 'graphite choco green')],
    'central': [RENDER + paints('w:plaster_scratch', 'yellow sage'), SMOOTH, ROUGH + paints('w:plaster_rough', 'peach'), CLAY, BEAVER, SHEET, TILE, CONCRETE],
    'dach': [RENDER, SMOOTH, ROUGH, CLAY, BEAVER, CONCRETE, PAN, SLATE, TILE],
    'france': [RENDER, SMOOTH, ROUGH, STUCCO, CLAY, SLATE],
    'lowlands': [['w:brick_dutch', 'w:brick_north_german', 'w:brick_red', 'w:brick_yellow'], PAN, CONCRETE],
    'alpine': [ROUGH, paints('w:plank', 'walnut oak'), paints('w:boards_vertical', 'silver larch walnut'), CLAY, SHEET],
    'british': [['w:brick_red_brit', 'w:brick_london'], paints('w:plaster_roughcast', 'cream white grey'), SLATE, CLAY],
    'nordic': [paints('w:boards_vertical', 'falu ochre white sky tar silver'), PAN, SHEET, CONCRETE, SLATE],
    'mediterranean': [SMOOTH, STUCCO + paints('w:stucco_warm', 'warm terracotta yellow'), CLAY[:2]],
    'usa': [paints('w:siding_vinyl', 'cream grey sage white beige lightgrey'), paints('w:siding_clapboard', 'white sky sage yellow cream'),
            paints('w:boards_vertical', 'white silver sage'), ['w:brick_us', 'w:brick_red', 'w:brick_painted:white'], SMOOTH, SHINGLE, SHEET],
    'southwest': [STUCCO, MUD, SMOOTH, CLAY, SHINGLE, CONCRETE],
    'latin': [PASTEL, STUCCO, CLAY, SHEET],
    'japan': [SMOOTH, paints('w:fibre_panel', 'beige white brown'), RENDER, paints('w:corrugated', 'graphite white'), paints('w:siding_vinyl', 'cream grey white'),
              paints('w:boards_vertical', 'walnut silver'), CONCRETE, paints('r:slate_wave', 'slate graphite stone'), SHEET],
    'china': [SMOOTH, RENDER, paints('w:ceramic_granite', 'cream sand grey'), BRICK[:1] + ['w:brick_clinker'], paints('r:metal_tile', 'slate cherry blue'), CONCRETE, CLAY],
    'southasia': [PASTEL, CLAY],
    'seasia': [PASTEL, paints('w:boards_vertical', 'walnut oak silver'), paints('w:plank', 'oak walnut'), CLAY, SHEET, paints('r:metal_tile', 'blue brown green cherry')],
    'arid': [paints('w:plaster_smooth', 'sand white beige cream'), ['w:limestone', 'w:travertine'], MUD, CLAY],
    'africa': [PASTEL, MUD, paints('r:membrane', 'zinc green lightgrey red'), paints('r:metal_tile', 'red blue green brown'), CLAY],
    'oceania': [BRICK, paints('w:siding_clapboard', 'cream white mint sand sky'), SMOOTH, paints('w:corrugated', 'graphite white'),
                paints('r:membrane', 'zinc graphite lightgrey green red'), CONCRETE],
}


def after(word, groups, used):
    """The words that may stand for one, nearest first; one the house already wears is not another."""
    for group in groups:
        if word in group:
            k = group.index(word)
            return [w for w in group[k + 1:] + group[:k] if w not in used]
    return []


def second(rows):
    """{house: {word: the word in its place}} for the rows of styles.models(). No two houses of one
    region, plan and size come out in the same wall and roof."""
    from housekit import styles
    taken = {}
    for _, plan, size, style, _, _, block in rows:
        taken.setdefault((block, plan, tuple(size)), set()).add((style['wall'], style['look']['roof']))
    out = {}
    for name, plan, size, style, options, _, block in rows:
        wall, roof, groups = style['wall'], style['look']['roof'], GROUPS[block]
        used = set(styles.words(style)) | set(styles.words(options))
        walls, roofs = after(wall, groups, used), after(roof, groups, used)
        # the wall is what an eye tells two houses by: another roof alone where there is no other wall
        pairs = [(w, r) for r in roofs + [roof] for w in walls] or [(wall, r) for r in roofs]
        seen = taken[(block, plan, tuple(size))]
        best = next((p for p in pairs if p not in seen), None)
        if best:
            seen.add(best)
            out[name] = {a: b for a, b in ((wall, best[0]), (roof, best[1])) if a != b}
    return out
