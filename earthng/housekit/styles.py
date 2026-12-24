"""What the houses of a region are made of: materials, windows, doors, and the houses to build.

A material word: 'w:<wall of wall_art.WALLS>[:paint]', 'r:<roof of wall_art.ROOFS>[:paint]',
'p:<paving of paving_art>', 'trim:<cell>', 'open:<cell>'. A paint is one of PAINT here.

A window is (width, height, spec) by the name a plan asks for: std, small, wide, tall, strip, french,
slider, wall, dormer. MODELS is the catalogue: every row becomes one shape of the game.
"""

PAINT = {
    'white': (236, 234, 228), 'warm': (232, 224, 206), 'cream': (226, 212, 180), 'beige': (206, 188, 158), 'sand': (208, 188, 152),
    'peach': (222, 184, 150), 'yellow': (224, 202, 142), 'ochre': (206, 168, 106), 'terracotta': (186, 118, 88), 'pink': (208, 164, 152),
    'olive': (158, 160, 130), 'sage': (160, 176, 150), 'mint': (178, 202, 184), 'sky': (164, 188, 206), 'blue': (104, 140, 172),
    'grey': (170, 171, 168), 'lightgrey': (200, 201, 198), 'taupe': (146, 134, 122), 'dark': (74, 77, 80), 'graphite': (58, 61, 65), 'black': (38, 40, 42),
    'mud': (160, 128, 98), 'brown': (84, 58, 46), 'choco': (66, 48, 42), 'cherry': (96, 36, 34), 'red': (122, 44, 36), 'falu': (126, 42, 32), 'green': (44, 74, 58),
    'moss': (92, 98, 70), 'larch': (168, 116, 72), 'oak': (146, 104, 66), 'walnut': (92, 64, 46), 'silver': (138, 134, 126), 'deck': (134, 100, 74),
    'stone': (112, 109, 104), 'tar': (46, 43, 41), 'zinc': (128, 134, 138), 'clay': (160, 84, 54), 'oldclay': (138, 80, 56), 'slate': (84, 89, 95), 'umber': (98, 85, 74),
}


def put(base, **over):
    """A copy of a style with some words changed; a dict in a dict is changed in place, but a
    door or a garage, which is another one whole."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ('garage', 'door'):
            out[k].update(v)
            if k == 'look' and 'roof' in v and 'ridge' not in v:
                out[k]['ridge'] = v['roof']
        else:
            out[k] = v
    return out


def roof(cover, trim, profile=None, **more):
    return dict({'roof': cover, 'trim': trim, 'profile': profile, 'gutter': trim, 'soffit': 'trim:white', 'verge': trim, 'ridge': cover}, **more)


def pvc(frame, **more):
    """The windows of a new or a renovated house of today's Europe: plain sashes in a deep reveal."""
    s = dict({'frame': frame, 'reveal': .17, 'sill': frame}, **more)
    f = dict(s, floor=True)
    return {'std': (1.4, 1.45, dict(s, sashes=2)), 'small': (.75, 1.2, dict(s, sashes=1)), 'wide': (2.1, 1.45, dict(s, sashes=3)),
            'tall': (1.0, 2.3, dict(f, sashes=1)), 'strip': (.6, 2.3, dict(f, sashes=1)), 'french': (1.6, 2.3, dict(f, sashes=2, rail='trim:steel')),
            'slider': (2.7, 2.3, dict(f, sashes=2)), 'wall': (4.8, 2.4, dict(f, sashes=(1, 1.5, 1.5, 1))), 'dormer': (1.1, 1.15, dict(s, sashes=2)),
            'attic': (1.2, 1.3, dict(s, sashes=2))}


MODERN = {'leaf': ['door_modern1', 'door_modern2', 'door_modern3', 'door_modern4'], 'frame': 'trim:anthracite', 'side': .42, 'w': 1.05, 'bar': True}
DARKLEAF = {'leaf': ['door_wood_black', 'door_modern1'], 'frame': 'trim:black'}
STEEL = {'leaf': ['door_steel1', 'door_steel2'], 'frame': 'trim:brown', 'w': 1.0}

# --- Ukraine: what has been built and rebuilt since 2005 ------------------------------------------
UA = {
    'wall': 'w:plaster_scratch:white', 'accent': 'w:hpl_wood', 'plinth': 'w:granite:stone', 'plinth_h': .45, 'trim': 'trim:anthracite',
    'win': pvc('trim:anthracite'), 'door': MODERN, 'garage': {'mat': 'trim:anthracite'}, 'guard': 'glass', 'pave': 'p:pave_square',
    'porch': 'trim:stone', 'chimney': 'w:brick_clinker', 'deck': 'w:boards_vertical:deck',
    'look': roof('r:metal_tile:graphite', 'trim:anthracite', 'tile'),
}
UA_WHITE = put(UA, win=pvc('trim:white'), trim='trim:white', door=dict(STEEL), look=roof('r:metal_tile:choco', 'trim:brown', 'tile'), chimney='w:brick_red')
# the old one-storey house after foam insulation, render, new windows and a metal roof
UA_RENO = put(UA_WHITE, wall='w:plaster_scratch:cream', accent='w:brick_clinker', plinth='w:rubble_stone', garage={'mat': 'trim:brown'}, ac=True,
              win=pvc('trim:white', casing={'mat': 'trim:white', 'w': .11, 'd': .025}), porch='trim:concrete', guard='bars', apron=.8, pave='p:pave_hex')
UA_BRICK = put(UA_WHITE, wall='w:brick_yellow', accent='w:brick_clinker', plinth='w:rubble_stone', quoins=None,
               win=pvc('trim:white', lintel={'mat': 'trim:limestone', 'h': .18, 'd': .02}))
UA_BARN = put(UA, wall='w:plaster_smooth:white', accent='w:boards_vertical:larch', plinth_h=.18, plinth='trim:concrete', win=pvc('trim:black'),
              trim='trim:black', look=roof('r:membrane:graphite', 'trim:black', 'seam', ridge='trim:black', soffit='trim:soffit_dark'))
UA_CUBE = put(UA, wall='w:plaster_smooth:white', accent='w:hpl_wood', plinth_h=.18, plinth='trim:concrete',
              look=roof('r:membrane', 'trim:anthracite', soffit='trim:soffit_wood'))

BLOCK_UA = 'ukraine'
_G40 = dict(roof='gable', pitch=40, eave=.55, verge=.5)


def _ua():
    c = 'classic'
    gable = {'w': 4.0, 'at': .5, 'top': 'attic', 'accent': True}
    return [
        # a storey and a mansard under a steep gable, a gable over the way in
        ('mansard_a', c, (12.5, 10.5), UA, dict(_G40, knee=.9, entry=1, bays=3, frontgable=gable, porch='slab', roofwindows=2, accent='none', atticwin='attic', front=('wide', 'std')), 3),
        ('mansard_b', c, (12.5, 10.5), put(UA_WHITE, wall='w:plaster_scratch:warm', accent='w:brick_clinker'),
         dict(_G40, knee=.9, entry=1, bays=3, frontgable=dict(gable, top='french', balcony=True), porch='slab', roofwindows=2, accent='none', atticwin='attic'), 11),
        ('mansard_c', c, (16.0, 13.5), put(UA, wall='w:plaster_scratch:lightgrey', accent='w:brick_clinker', look=dict(roof='r:metal_tile:black')),
         dict(_G40, pitch=36, knee=.7, entry=1, bays=3, garage=3.9, frontgable=dict(gable, w=4.4), porch='slab', roofwindows=3, accent='none', atticwin='attic', front=('wide', 'std'), solar=5, solarside=0), 23),
        # two storeys under a low hip
        ('hip2_a', c, (12.5, 10.5), UA, dict(floors=2, roof='hip', pitch=23, eave=.7, entry=1, bays=4, accent='column', balcony=False, over='strip', porch='slab', front=('std', 'std')), 5),
        ('hip2_b', c, (16.0, 13.5), put(UA, wall='w:plaster_scratch:warm', accent='w:brick_clinker', look=dict(roof='r:metal_tile:choco', trim='trim:brown', gutter='trim:brown', ridge='r:metal_tile:choco', soffit='trim:soffit_wood')),
         dict(floors=2, roof='hip', pitch=23, eave=.7, entry=1, bays=3, garage=4.4, accent='column', balcony=True, over='french', porch='slab', front=('wide', 'std')), 8),
        ('hip2_c', c, (10.5, 7.0), put(UA, accent='w:hpl_wood'), dict(floors=2, roof='hip', pitch=24, eave=.5, entry=0, bays=3, accent='between', over='strip', porch='glass'), 14),
        ('hip2_d', c, (8.5, 8.0), put(UA_WHITE, wall='w:plaster_scratch:beige', accent='w:brick_clinker', look=dict(roof='r:metal_tile:cherry', trim='trim:white', gutter='trim:white', ridge='r:metal_tile:cherry')),
         dict(floors=2, roof='hip', pitch=26, eave=.5, entry=0, bays=2, accent='entry', over='std', porch='glass'), 31),
        # the barn house
        ('barn_a', 'barn', (15.0, 8.5), UA_BARN, dict(entry=2, roofwindows=2), 2),
        ('barn_b', 'barn', (13.0, 6.0), put(UA_BARN, wall='w:boards_vertical:tar', accent='w:boards_vertical:larch'), dict(entry=1, roofwindows=1, pitch=45, endmat='w:boards_vertical:tar'), 9),
        ('barn_c', 'barn', (18.5, 11.5), put(UA_BARN, accent='w:hpl_wood'), dict(entry=2, roofwindows=3, pitch=38, carport=False), 17),
        ('barn_d', 'barn', (10.5, 7.0), put(UA_BARN, wall='w:plaster_smooth:lightgrey'), dict(entry=1, roofwindows=1, pitch=44), 21),
        # flat roofs
        ('cube_a', 'cube', (12.5, 10.5), UA_CUBE, dict(upper=.66), 4),
        ('cube_b', 'cube', (18.5, 11.5), put(UA_CUBE, accent='w:fibre_panel:dark'), dict(upper=.6, garage=6.2, uppermat='w:plaster_smooth:white', solar=5), 12),
        ('cube_c', 'cube', (16.0, 13.5), put(UA_CUBE, wall='w:plaster_smooth:lightgrey', accent='w:boards_vertical:larch'), dict(upper=.62, garage=4.2, upperleft=True), 19),
        # one storey under a wide hip
        ('bungalow_a', 'bungalow', (16.0, 13.5), put(UA, look=dict(soffit='trim:soffit_wood')), dict(garage=0), 6),
        ('bungalow_b', 'bungalow', (18.5, 11.5), put(UA, wall='w:plaster_scratch:warm', accent='w:brick_clinker'), dict(garage=4.2), 13),
        ('bungalow_c', 'bungalow', (15.0, 8.5), put(UA_BARN, plinth_h=.25, look=dict(roof='r:membrane:graphite')), dict(roof='gable', pitch=30, eave=.55), 27),
        # two flats side by side
        ('duplex_a', c, (18.5, 11.5), put(UA, wall='w:plaster_scratch:lightgrey', accent='w:hpl_wood'), dict(floors=2, roof='gable', pitch=30, eave=.4, verge=.3, entry=2, bays=5, accent='between', over='strip', porch='slab', roofwindows=4, atticwin='attic'), 7),
        # the insulated one-storey house: half of every street
        ('reno_a', c, (10.5, 7.0), UA_RENO, dict(floors=1, roof='gable', pitch=33, eave=.45, verge=.4, entry=0, bays=3, porch='tambour', accent='none', attic=True, attictwo=False, atticwin='small', terrace=False), 1),
        ('reno_b', c, (10.5, 7.0), put(UA_RENO, wall='w:plaster_scratch:peach', look=roof('r:metal_tile:cherry', 'trim:white', 'tile')), dict(floors=1, roof='hip', pitch=30, eave=.45, entry=1, bays=3, porch='gabled', accent='none', terrace=False), 10),
        ('reno_c', c, (8.5, 8.0), put(UA_RENO, wall='w:plaster_scratch:olive', accent='w:plaster_scratch:warm', look=roof('r:profiled:graphite', 'trim:white', 'sheet')), dict(floors=1, roof='hip', pitch=32, eave=.45, entry=0, bays=2, porch='tambour', accent='none', terrace=False), 15),
        ('reno_d', c, (13.0, 6.0), put(UA_RENO, wall='w:plaster_scratch:warm', look=roof('r:profiled:green', 'trim:green', 'sheet', soffit='trim:white')), dict(floors=1, roof='gable', pitch=34, eave=.4, verge=.35, entry=1, bays=4, porch='tambour', accent='none', terrace=False, attictwo=False, atticwin='small'), 18),
        ('reno_e', c, (9.5, 6.0), put(UA_RENO, wall='w:siding_vinyl:sand', win=pvc('trim:white'), look=roof('r:metal_tile:choco', 'trim:white', 'tile')), dict(floors=1, roof='gable', pitch=38, eave=.4, verge=.4, entry=1, bays=2, porch='gabled', accent='none', terrace=False, attictwo=False, atticwin='small', porchw=2.0), 22),
        ('reno_f', c, (12.5, 10.5), put(UA_RENO, wall='w:plaster_scratch:lightgrey', accent='w:brick_clinker', plinth='w:granite:stone', win=pvc('trim:white'), look=roof('r:metal_tile:graphite', 'trim:white', 'tile')), dict(floors=1, roof='hip', pitch=28, eave=.5, entry=1, bays=4, porch='gabled', accent='between'), 26),
        ('reno_g', c, (19.5, 6.4), put(UA_RENO, wall='w:plaster_scratch:beige', win=pvc('trim:white'), look=roof('r:metal_tile:graphite', 'trim:white', 'tile')), dict(floors=1, roof='gable', pitch=36, eave=.45, verge=.4, entry=2, bays=6, porch='gabled', accent='none', attic=True, attictwo=False, atticwin='small', terrace=False), 37),
        ('villa_a', c, (22.0, 18.0), put(UA, wall='w:plaster_scratch:white', accent='w:hpl_wood'), dict(floors=2, roof='hip', pitch=23, eave=.8, entry=1, bays=4, garage=6.2, accent='column', balcony=True, over='french', porch='slab', front=('wide', 'std')), 41),
        # the brick cottage of the 2000s
        ('brick_a', c, (12.5, 10.5), UA_BRICK, dict(_G40, floors=1, knee=.9, entry=1, bays=3, porch='gabled', frontgable=None, dormers=1, dormerside=0, roofwindows=0, atticwin='attic', accent='none'), 16),
        ('brick_b', c, (15.0, 8.5), put(UA_BRICK, wall='w:brick_red', look=roof('r:metal_tile:green', 'trim:white', 'tile')), dict(floors=2, roof='hip', pitch=28, eave=.5, entry=1, bays=4, porch='gabled', accent='none', over='std'), 20),
    ]


# what a plan draws with where a style says nothing
ALWAYS = ('p:pave_square', 'w:boards_vertical:deck', 'w:brick_clinker', 'r:membrane')


def regions():
    from .world import REGIONS
    return {BLOCK_UA: _ua, **REGIONS}


def models(region=None):
    """[(name, plan, (L, W), style, options, seed, region)]"""
    out = []
    for block, rows in regions().items():
        if region and block != region:
            continue
        for name, plan, size, style, options, seed in rows():
            out.append((f'{block}_{name}', plan, size, style, options, seed, block))
    return out


def words(x):
    if isinstance(x, str):
        if x[:2] in ('w:', 'r:', 'p:'):
            yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from words(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from words(v)


def kinds():
    found = set(ALWAYS)
    for row in models():
        found.update(words(row[3]))
        found.update(words(row[4]))
    return found
