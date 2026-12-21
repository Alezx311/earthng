"""The exhibition of the asset library: an island south of the proving ground (proving_ground.BLOCKS
'expo'), nine tiles of three streets each, where every take of every library table stands once with
its name on it. One drives along a street and has a whole class on either hand.

This file says which show stands on which side of which street (HALLS); what is in a show is read
from the planet's tables by the game (mod/lua/ge/extensions/e2r/expo.lua), so a take the library
gains is on the island with the next planet. The pack's manifest carries `catalogue()`
(country.polygon.expo), native.lua hands a tile its hall, the generator draws it.

    north   A3 windows, doors, balconies   B3 the entrance, shop fronts   C3 signs, fences, plants
    middle  A2 walls and roofs             B2 trees, shrubs, herbs        C2 pavings, litter, models
    south   the gallery: every picture of the raw library on long walls (expo_gallery.py)
"""
from proving_ground import BLOCK, EXPO, TILE, code, expo_outline
from proving_zones import _round, origin, tags

STREETS = (410., 250., 90.)         # a tile's streets, metres north of its south edge
FRONT = 12.                         # a stand's front line from its street's middle
SPAN = (14., 486.)                  # the stretch of a street that has stands, metres of the tile
I0, I1, J0, J1 = BLOCK['expo']['tiles']
CAUSEWAY = 250.                     # x of the road from the main island: it meets the first street
RING_END = (250., -5450.)           # the main island's road it goes on from (proving_zones)


def show(kind, title=None, **more):
    return {'kind': kind, **({'title': title} if title else {}), **more}


REGIONS = {'eeu': 'Eastern Europe', 'ceu': 'Central Europe', 'brit': 'Britain', 'med': 'Mediterranean', 'usa': 'North America'}


def facades(look):
    return show('facades', f'Windows, doors, balconies: {REGIONS[look]}', look=look)


def shops(look, first):
    return show('shops', f'Shop fronts: {REGIONS[look]}', look=look, first=first)


def parts(kind, title, of, **more):
    return [show(kind, f'{title} {k + 1}/{of}' if of > 1 else title, part=k + 1, of=of, **more) for k in range(of)]


_walls, _flora = parts('walls', 'Walls and roofs', 6), parts('flora', 'Trees, shrubs, herbs', 6)
_plants, _gallery = parts('plants', 'Garden plants', 2), parts('gallery', 'The whole library', 18)
_murals = parts('murals', 'Murals', 2)
# (column, row from the south): (zone, title, English title, ((north side, south side) of a street from the north))
HALLS = {
    (0, 2): ('expo-facades', 'Вікна, двері, балкони', 'Windows, doors, balconies',
             ((facades('eeu'), facades('ceu')), (facades('brit'), facades('med')), (facades('usa'), _murals[0]))),
    (1, 2): ('expo-entrance', 'Вхід і вітрини', 'Entrance and shop fronts',
             ((None, show('entrance', 'Entrance')), (shops('eeu', 0), shops('ceu', 3)), (shops('med', 7), shops('usa', 11)))),
    (2, 2): ('expo-street', 'Вивіски, паркани, рослини', 'Signs, fences, plants',
             ((show('signs', 'Signs and shop windows'), show('posters', 'Posters and lettering')),
              (show('fences', 'Fences'), show('gates', 'Gates and garage doors')), (_plants[0], _plants[1]))),
    (0, 1): ('expo-walls', 'Стіни й дахи', 'Walls and roofs',
             ((_walls[0], _walls[1]), (_walls[2], _walls[3]), (_walls[4], _walls[5]))),
    (1, 1): ('expo-flora', 'Дерева, кущі, трави', 'Trees, shrubs, herbs',
             ((_flora[0], _flora[1]), (_flora[2], _flora[3]), (_flora[4], _flora[5]))),
    (2, 1): ('expo-ground', 'Бруківка, листя, моделі', 'Pavings, litter, models',
             ((show('pads', 'Pavings', of='pave'), show('pads', 'Roads and land', of='land')),
              (show('details', 'Leaves, litter, cracks, covers'), _murals[1]),
              (show('models', 'Monuments and wells', of='monuments'), show('models', 'Cars, people, street things', of='cars')))),
    **{(c, 0): ('expo-gallery', f'Уся бібліотека, зал {c + 1}', f'The whole library, hall {c + 1}',
                tuple((_gallery[6 * c + 2 * s], _gallery[6 * c + 2 * s + 1]) for s in range(3))) for c in range(3)},
}
# the hard ground in front of the stands, metres from the street's middle, by what stands there:
# (its far edge); a show that needs the soil has none
HARD = {'facades': 15.5, 'signs': 15.5, 'posters': 15., 'shops': 14., 'entrance': 24., 'gallery': 15.5, 'murals': 17.,
        'gates': 17.5, 'fences': 13.5, 'models': 20., 'pads': 25., 'details': 25.}
APRON = 5.4                         # its near edge: the sidewalk's
STREET = 'highway=residential lanes=2 sidewalk=both surface=asphalt lit=yes maxspeed=20'


def tile_of(column, row):
    return I0 + column, J0 + row


def lawns(plan, x0, y0, streets):
    """Mown grass under a hall but for the hard ground before its stands: two covers of one place
    would grow tufts out of the paving."""
    hard = sorted(sorted((y + sign * APRON, y + sign * HARD[s['kind']])) for y, sides in zip(STREETS, streets)
                  for s, sign in zip(sides, (1, -1)) if s and s['kind'] in HARD)
    at = 0.
    for a, b in hard + [[TILE, TILE]]:
        if a - at > 1:
            plan.rect(x0, y0 + at, x0 + TILE, y0 + a, tags('landuse=meadow'))
        at = b


def views(x0, y0, streets):
    """The cameras of a hall: along every side of every street that has a show and square to it."""
    out = []
    for n, (y, sides) in enumerate(zip(STREETS, streets), 1):
        for side, s, sign in zip(('n', 's'), sides, (1, -1)):
            if not s:
                continue
            tall = s['kind'] in ('shops', 'murals', 'entrance', 'flora', 'walls')
            wall = y0 + y + sign * FRONT
            if s['kind'] == 'entrance':          # a board as tall as a house: from across the lawn
                out.append({'id': f'{side}{n}f', 'eye': (x0 + 251, y0 + y - sign * 26, 5.), 'target': (x0 + 250, wall - sign, 9.), 'fov': 62})
                continue
            eye = y0 + y - sign * (6. if tall else 2.)
            # (a side is read from its left: the camera of the north side looks east along it)
            a, b = (x0 + 60, x0 + 150) if sign > 0 else (x0 + 440, x0 + 350)
            out += [{'id': f'{side}{n}', 'eye': (a, eye, 5.5 if tall else 3.4), 'target': (b, wall - sign, 4. if tall else 2.6), 'fov': 58},
                    {'id': f'{side}{n}f', 'eye': (x0 + 250, y0 + y - sign * (9. if tall else 5.), 5. if tall else 3.),
                     'target': (x0 + 250, wall - sign, 4.6 if tall else 3.), 'fov': 65}]
    return out


def build(plan):
    x0, y0, x1, y1 = I0 * TILE, J0 * TILE, I1 * TILE, J1 * TILE
    west, south, east, north = expo_outline()
    sides = [_round(plan, s, (west, south, east, north), EXPO['corner']) for s in 'senw']
    plan.area(sum((s[:-1] for s in sides), []), tags('natural=coastline'))
    plan.rect(x0, south + 60, x1, y0, tags('landuse=meadow'))
    # the roads across the island: along the tiles' edges, the first street's height to the last's
    top, bottom = y1 - TILE + STREETS[0], y0 + STREETS[-1]
    rows = sorted((y0 + r * TILE + s for r in range(J1 - J0) for s in STREETS), reverse=True)
    for k in range(I1 - I0 + 1):
        x = x0 + k * TILE
        name = ('Західна дорога', 'Друга дорога', 'Третя дорога', 'Східна дорога')[k]
        plan.way([(x, y) for y in rows], tags('highway=tertiary lanes=2 sidewalk=both surface=asphalt lit=yes maxspeed=40', name=name))
    # the road from the main island, over the strait by a bridge
    shore = -5900.
    plan.way([RING_END, (CAUSEWAY, shore)], tags('highway=tertiary lanes=2 surface=asphalt', name='Дорога до виставки'))
    plan.way([(CAUSEWAY, shore), (CAUSEWAY, north - 40)], tags('highway=tertiary lanes=2 surface=asphalt bridge=viaduct layer=1', name='Міст до виставки'))
    plan.way([(CAUSEWAY, north - 40), (CAUSEWAY, y1), (CAUSEWAY, top)], tags('highway=tertiary lanes=2 surface=asphalt lit=yes', name='Дорога до виставки'))
    zones = {}
    for (column, row), (zone, title, title_en, streets) in HALLS.items():
        i, j = tile_of(column, row)
        tx, ty = origin(i, j)
        lawns(plan, tx, ty, streets)
        for n, (y, sides) in enumerate(zip(STREETS, streets), 1):
            xs = [tx, tx + TILE]
            if (column, row, n) == (1, 2, 1):
                xs.insert(1, CAUSEWAY)
            plan.way([(x, ty + y) for x in xs], tags(STREET, name=f'{code(i, j)} {n}'))
            for s, sign in zip(sides, (1, -1)):
                deep = HARD.get(s['kind']) if s else None
                if deep:
                    ya, yb = sorted((ty + y + sign * APRON, ty + y + sign * deep))
                    plan.rect(tx + 8, ya, tx + TILE - 8, yb, tags('aeroway=apron surface=concrete'))
        at = (tx + 30, ty + STREETS[0] - 1.6)
        plan.tiles[code(i, j)] = {
            'i': i, 'j': j, 'block': 'expo', 'zone': zone, 'title': title, 'titleEn': title_en, 'tags': '',
            'at': at, 'yaw': 90,
            'views': [{'id': 'street', 'eye': (tx + 24, ty + STREETS[0] - 1, 3.2), 'target': (tx + 200, ty + STREETS[0], 3.), 'fov': 62},
                      {'id': 'over', 'eye': (tx + 250, ty - 60, 170), 'target': (tx + 250, ty + 270, 0), 'fov': 62},
                      {'id': 'top', 'eye': (tx + 250, ty + 249, 520), 'target': (tx + 250, ty + 250, 0), 'fov': 55}]
            + views(tx, ty, streets)}
        zones.setdefault(zone, (title.split(',')[0] if zone == 'expo-gallery' else title,
                                title_en.split(',')[0] if zone == 'expo-gallery' else title_en, at))
    order = ['expo-entrance'] + sorted(z for z in zones if z != 'expo-entrance')
    for zone in order:
        title, title_en, at = zones[zone]
        if zone == 'expo-entrance':
            at = (CAUSEWAY - 60, y1 - TILE + STREETS[0] - 1.6)
        plan.zones.append({'id': zone, 'title': f'Виставка: {title[0].lower() + title[1:]}', 'titleEn': f'Exhibition: {title_en[0].lower() + title_en[1:]}',
                           'start': at})


def catalogue():
    """What the game reads (expo.lua): the streets of a hall and the shows on their sides."""
    import expo_gallery
    return {'x0': SPAN[0], 'x1': SPAN[1], 'front': FRONT, 'streets': list(STREETS), 'gallery': expo_gallery.catalogue(),
            'halls': [{'i': tile_of(*at)[0], 'j': tile_of(*at)[1],
                       'streets': [{k: s for k, s in zip(('north', 'south'), sides) if s} for sides in streets]}
                      for at, (_, _, _, streets) in HALLS.items()]}
