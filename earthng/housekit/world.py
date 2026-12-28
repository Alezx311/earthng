"""The private houses of the world by block: the styles over styles.py's words and the catalogue rows.

A row: (name, plan, (length, depth) of the footprint, style, the plan's options, seed). The sizes are
those a town's outlines come in (censused off the packs: eight cover nine houses of ten); every block
has most of them, so that a street finds a house of its size.
"""
from .styles import DARKLEAF, MODERN, STEEL, UA, UA_BARN, UA_CUBE, put, pvc, roof

C = 'classic'
A, B, D, E, F, G, H_, I = (12.5, 10.5), (10.5, 7.0), (16.0, 13.5), (15.0, 8.5), (8.5, 8.0), (13.0, 6.0), (18.5, 11.5), (9.5, 6.0)
K_, M_, N_ = (22.0, 18.0), (26.0, 15.5), (19.5, 6.4)       # a big suburban house, a long one, a village's long house
P_, Q_ = (24.5, 8.2), (29.0, 8.6)                         # two families under one roof, four in a row


def leaf(*cells, **more):
    return dict({'leaf': list(cells), 'frame': 'trim:white', 'w': 1.0}, **more)


def sash(frame='trim:white', bars=(2, 2), **more):
    """Windows with glazing bars that slide one over the other: Britain, North America."""
    s = dict({'frame': frame, 'reveal': .1, 'sill': frame, 'hung': True, 'bars': bars, 'sashes': 1}, **more)
    f = dict(s, hung=False, floor=True, sashes=2, bars=(2, 4))
    return {'std': (1.05, 1.55, s), 'small': (.7, 1.1, s), 'wide': (1.95, 1.55, dict(s, hung=False, sashes=(1, 1.7, 1), bars=None)),
            'tall': (.9, 2.1, dict(f, sashes=1)), 'strip': (.5, 1.5, dict(s, hung=False, bars=(1, 3))), 'french': (1.6, 2.2, f),
            'slider': (2.4, 2.2, dict(f, bars=None)), 'wall': (3.6, 2.3, dict(f, sashes=3, bars=None)), 'dormer': (.95, 1.2, dict(s, shutters=None)), 'attic': (.9, 1.3, s)}


def casement(frame, bars=(1, 2), **more):
    """Two leaves that open in or out, as on the continent's older houses."""
    s = dict({'frame': frame, 'reveal': .2, 'sill': frame, 'sashes': 2, 'bars': bars}, **more)
    f = dict(s, floor=True, bars=(1, 3) if bars else None)
    return {'std': (1.15, 1.4, s), 'small': (.65, .95, dict(s, sashes=1)), 'wide': (1.7, 1.4, dict(s, sashes=3)), 'tall': (1.0, 2.2, dict(f, sashes=2)),
            'strip': (.55, 1.4, dict(s, sashes=1)), 'french': (1.25, 2.2, f), 'slider': (2.3, 2.2, dict(f, bars=None)), 'wall': (3.4, 2.3, dict(f, sashes=3)),
            'dormer': (.95, 1.15, dict(s, shutters=None)), 'attic': (1.0, 1.2, s)}


# --- Europe -------------------------------------------------------------------------------------
CENTRAL = put(UA, wall='w:plaster_scratch:cream', accent='w:brick_clinker', look=roof('r:clay_tile:clay', 'trim:brown', 'tile', soffit='trim:soffit_wood', roundridge=True),
              win=pvc('trim:brown'), plinth='w:rubble_stone', chimney='w:brick_clinker', garage={'mat': 'trim:brown'})
DACH = put(UA, wall='w:plaster_scratch:white', win=pvc('trim:white', box='trim:lightgrey'), door=dict(MODERN), garage={'mat': 'trim:white'},
           look=roof('r:clay_tile:clay', 'trim:white', 'tile', gutter='trim:zinc', roundridge=True), plinth='w:plaster_scratch:grey', chimney='w:brick_clinker')
TIMBER = put(DACH, upper='w:half_timber', wall='w:plaster_rough:white', win=casement('trim:white', (1, 3), casing={'mat': 'trim:wood_dark', 'w': .1, 'd': .03}), band='trim:wood_dark',
             door=leaf('door_carved', 'door_dutch', frame='trim:wood_dark'), look=roof('r:beaver_tail:oldclay', 'trim:wood_dark', gutter='trim:copper', soffit='trim:soffit_wood', roundridge=True), plinth='w:sandstone')
BRICK_N = put(DACH, wall='w:brick_north_german', look=roof('r:pantile:oldclay', 'trim:white', 'pan', gutter='trim:zinc', roundridge=True), chimney='w:brick_north_german', plinth='w:brick_north_german',
              win=casement('trim:white', (1, 2)), door=leaf('door_brit_green', 'door_dutch'))
FRANCE = put(UA, wall='w:plaster_scratch:cream', accent='w:limestone', plinth='w:limestone', plinth_h=.25, trim='trim:white', pave='p:pave_square', porch='trim:limestone',
             win=casement('trim:white', (1, 3), shutters={'mat': 'trim:shut_white', 'w': .5}, surround=None, casing={'mat': 'trim:limestone', 'w': .13, 'd': .015}),
             door=leaf('door_wood_white', 'door_wood_blue', surround='trim:limestone'), garage={'mat': 'trim:white'}, chimney='w:brick_red',
             look=roof('r:slate:slate', 'trim:white', None, gutter='trim:zinc', ridge='trim:zinc'), chimneyh=.9)
FR_SOUTH = put(FRANCE, wall='w:stucco_warm:sand', look=roof('r:clay_tile:clay', 'trim:cream', 'pan', roundridge=True, soffit='trim:cream', gutter='trim:terracotta'),
               win=casement('trim:white', (1, 2), shutters={'mat': 'trim:shut_blue', 'w': .5}), door=leaf('door_med_wood', surround='trim:limestone'))
DUTCH = put(UA, wall='w:brick_dutch', accent='w:boards_vertical:graphite', plinth='w:brick_dutch', plinth_h=.12, plinthcap=None, trim='trim:white', door=leaf('door_brit_blue', 'door_dutch', 'door_modern1', side=.4),
            win=pvc('trim:white', reveal=.1, sill='trim:dark_stone', casing=None), chimney='w:brick_dutch', look=roof('r:concrete_tile:umber', 'trim:white', 'pan', gutter='trim:white', roundridge=True), pave='p:pave_block')
DUTCH['look'] = roof('r:pantile:oldclay', 'trim:white', 'pan', gutter='trim:zinc', roundridge=True)
CHALET = put(UA, wall='w:plaster_rough:white', accent='w:plank:oak', upper='w:plank:oak', plinth='w:rubble_stone', trim='trim:wood_dark', band='trim:wood_dark', balconymat='trim:wood_dark', guard='wood', railmat='trim:wood',
             win=casement('trim:wood', (1, 2), casing={'mat': 'trim:wood_dark', 'w': .1, 'd': .03}, shutters={'mat': 'trim:shut_green', 'w': .45}),
             door=leaf('door_us_wood', 'door_carved', frame='trim:wood_dark'), garage={'leaf': ['gate_wood']}, chimney='w:rubble_stone', chimneycap='trim:dark_stone', postmat='trim:wood_dark', postw=.2,
             look=roof('r:clay_tile:clay', 'trim:wood_dark', 'tile', soffit='trim:soffit_wood', gutter='trim:copper', roundridge=True), porch='trim:stone')
UK = put(UA, wall='w:brick_red_brit', accent='w:plaster_roughcast:white', plinth='w:brick_red_brit', plinth_h=.18, plinthcap=None, trim='trim:white', casing='trim:white', win=casement('trim:white', (1, 3), reveal=.09, sill='trim:limestone', lintel={'mat': 'trim:limestone', 'h': .16, 'd': .012}),
         door=leaf('door_brit_red', 'door_brit_blue', 'door_brit_green', 'door_brit_white', surround='trim:white', top=.32), garage={'leaf': ['gate_us_white']}, chimney='w:brick_red_brit', chimneyh=1.1, pots=2, pot='trim:clay', chimneyw=1.0,
         look=roof('r:slate:slate', 'trim:white', None, gutter='trim:black', ridge='trim:dark_stone', roundridge=True), pave='p:pave_flag', porch='trim:limestone')
UK_TILE = put(UK, look=roof('r:clay_tile:oldclay', 'trim:white', 'tile', gutter='trim:black', roundridge=True))
NORDIC = put(UA, wall='w:boards_vertical:falu', accent='w:boards_vertical:white', plinth='w:granite:stone', plinth_h=.5, trim='trim:white', corner='trim:white', plinthcap=None, dormermat='w:boards_vertical:falu',
             win=casement('trim:white', (1, 3), reveal=.05, casing={'mat': 'trim:white', 'w': .13, 'd': .035}, sill=None), door=leaf('door_nordic', 'door_wood_blue', casing={'mat': 'trim:white', 'w': .13}),
             garage={'mat': 'trim:white'}, postmat='trim:white', railmat='trim:white', porchguard='wood', porch='trim:deck', chimney='w:brick_red',
             look=roof('r:pantile:oldclay', 'trim:white', 'pan', gutter='trim:white', roundridge=True))
NORDIC_NEW = put(UA_BARN, wall='w:boards_vertical:tar', accent='w:boards_vertical:larch', plinth='trim:concrete')
MED = put(UA, wall='w:stucco_warm:warm', accent='w:med_rubble', plinth='w:limestone', plinth_h=.3, trim='trim:cream', win=casement('trim:wood_dark', (1, 2), shutters={'mat': 'trim:shut_green', 'w': .5}, sill='trim:limestone'),
          door=leaf('door_med_wood', surround='trim:limestone', frame='trim:wood_dark'), garage={'mat': 'trim:brown'}, guard='bars', railmat='trim:black', chimney='w:stucco_warm:warm', chimneycap='trim:terracotta', postmat='trim:limestone', postw=.26, porch='trim:terracotta',
          look=roof('r:clay_tile:clay', 'trim:cream', 'pan', soffit='trim:cream', gutter='trim:copper', roundridge=True), pave='p:pave_terra')
MED_STONE = put(MED, wall='w:med_rubble', accent='w:stucco_warm:warm', plinth='w:med_rubble', win=casement('trim:wood', (1, 2), lintel={'mat': 'trim:wood_dark', 'h': .18, 'd': .02}, sill='trim:limestone'), chimney='w:med_rubble')
MED_WHITE = put(MED, wall='w:whitewash', accent='w:whitewash', plinth='w:whitewash', win=casement('trim:blue', (1, 2), shutters={'mat': 'trim:shut_blue', 'w': .5}, sill='trim:white'), door=leaf('door_med_blue', frame='trim:blue'), trim='trim:white',
                look=dict(roof='r:clay_tile:clay', trim='trim:white'))


def central():
    fg = {'w': 4.0, 'at': .5, 'top': 'attic'}
    return [
        ('mansard_a', C, A, CENTRAL, dict(pitch=40, eave=.6, verge=.6, knee=.8, entry=1, bays=3, frontgable=fg, porch='gabled', accent='none', atticwin='attic', roofwindows=2), 3),
        ('mansard_b', C, D, put(CENTRAL, wall='w:plaster_scratch:white', win=pvc('trim:anthracite'), look=dict(roof='r:beaver_tail:oldclay', trim='trim:anthracite')), dict(pitch=38, eave=.6, verge=.6, knee=.7, entry=1, bays=3, garage=4, garageroof='shed', frontgable=dict(fg, top='french', balcony=True), porch='slab', accent='none', atticwin='attic'), 9),
        ('kostka_a', C, A, put(CENTRAL, wall='w:plaster_scratch:yellow', plinth='w:plaster_scratch:grey', win=pvc('trim:white'), look=roof('r:membrane:zinc', 'trim:white', 'sheet')), dict(floors=2, roof='hip', pitch=14, eave=.5, entry=0, bays=3, porch='glass', accent='none', balcony=True, over='french'), 5),
        ('kostka_b', C, F, put(CENTRAL, wall='w:plaster_scratch:sage', plinth='w:rubble_stone', win=pvc('trim:white'), look=roof('r:metal_tile:brown', 'trim:white', 'tile')), dict(floors=2, roof='hip', pitch=22, eave=.45, entry=1, bays=2, porch='slab', accent='none'), 12),
        ('village_a', C, B, put(CENTRAL, wall='w:plaster_rough:warm', win=casement('trim:white', (1, 2)), door=leaf('door_wood_brown', frame='trim:brown')), dict(pitch=42, eave=.4, verge=.3, entry=1, bays=3, porch='none', accent='none', atticwin='small', terrace=False), 7),
        ('village_b', C, G, put(CENTRAL, wall='w:plaster_rough:peach', win=casement('trim:white', (1, 2), casing={'mat': 'trim:white', 'w': .12, 'd': .02}), look=dict(roof='r:beaver_tail:oldclay', profile=None)), dict(pitch=44, eave=.4, verge=.3, entry=2, bays=4, porch='gabled', accent='none', atticwin='small', terrace=False, attictwo=False), 14),
        ('stodola_a', 'barn', E, put(UA_BARN, wall='w:plaster_smooth:white', accent='w:boards_vertical:oak'), dict(entry=1), 21),
        ('stodola_b', 'barn', H_, put(UA_BARN, wall='w:plaster_smooth:lightgrey', accent='w:brick_clinker'), dict(entry=2, pitch=38, roofwindows=3), 25),
        ('bungalow_a', 'bungalow', D, put(CENTRAL, wall='w:plaster_scratch:white', win=pvc('trim:anthracite'), look=dict(roof='r:concrete_tile:umber', trim='trim:anthracite', soffit='trim:soffit_white')), dict(pitch=25), 4),
        ('bungalow_b', 'bungalow', H_, CENTRAL, dict(pitch=25, garage=4.2), 16),
        ('long_a', C, N_, put(CENTRAL, wall='w:plaster_rough:warm', win=casement('trim:white', (1, 2)), door=leaf('door_wood_brown', frame='trim:brown')), dict(floors=1, pitch=42, eave=.4, verge=.3, entry=2, bays=6, porch='none', accent='none', atticwin='small', terrace=False, attictwo=False), 31),
        ('long_b', C, N_, put(CENTRAL, wall='w:plaster_scratch:white', win=pvc('trim:anthracite'), look=dict(roof='r:beaver_tail:oldclay', profile=None, trim='trim:anthracite')), dict(floors=1, pitch=42, eave=.4, verge=.3, entry=3, bays=6, porch='gabled', accent='none', atticwin='small', terrace=False, attictwo=False, roofwindows=3), 34),
        ('modern_a', 'cube', A, put(UA_CUBE, accent='w:plaster_smooth:graphite'), dict(upper=.7), 28),
        ('small_a', C, I, put(CENTRAL, wall='w:plaster_scratch:sand', win=pvc('trim:white')), dict(pitch=40, eave=.4, verge=.35, entry=0, bays=2, porch='tambour', accent='none', atticwin='small', terrace=False, attictwo=False), 18),
    ]


def dach():
    steep = dict(pitch=45, eave=.4, verge=.25, knee=.5, accent='none', atticwin='attic')
    return [
        ('siedlung_a', C, B, DACH, dict(steep, entry=1, bays=3, porch='glass', dormers=0, roofwindows=2), 3),
        ('haus_a', C, A, DACH, dict(steep, entry=1, bays=4, porch='slab', dormers=2, dormerkind='shed', solar=0, garage=0), 6),
        ('haus_b', C, D, put(DACH, wall='w:plaster_scratch:warm', look=dict(roof='r:slate:slate', trim='trim:anthracite', gutter='trim:zinc', profile=None)), dict(steep, pitch=38, entry=1, bays=3, garage=3.8, porch='slab', solar=7, frontgable=None), 9),
        ('haus_c', C, E, put(DACH, wall='w:plaster_scratch:white', win=pvc('trim:anthracite', box='trim:anthracite'), look=dict(roof='r:concrete_tile:umber', trim='trim:anthracite')), dict(steep, pitch=38, entry=2, bays=4, porch='slab', roofwindows=3, accent='between'), 12),
        ('stadtvilla_a', C, A, put(DACH, wall='w:plaster_scratch:white', win=pvc('trim:anthracite', box='trim:anthracite'), look=dict(roof='r:metal_tile:slate', trim='trim:white')), dict(floors=2, roof='hip', pitch=22, eave=.7, entry=1, bays=3, porch='slab', accent='entry', over='french'), 15),
        ('stadtvilla_b', C, F, put(DACH, wall='w:brick_north_german', accent='w:plaster_scratch:white'), dict(floors=2, roof='hip', pitch=25, eave=.6, entry=0, bays=2, porch='glass', accent='none'), 17),
        ('fachwerk_a', C, E, TIMBER, dict(floors=2, pitch=48, eave=.45, verge=.35, entry=1, bays=5, porch='none', accent='none', upper='w:half_timber', jetty=.12, attictwo=True, atticwin='small', terrace=False, storey=2.6), 20),
        ('fachwerk_b', C, I, TIMBER, dict(floors=2, pitch=50, eave=.4, verge=.3, entry=0, bays=3, porch='none', accent='none', upper='w:half_timber', jetty=.1, atticwin='small', attictwo=False, terrace=False, storey=2.55), 22),
        ('doppel_a', C, P_, DACH, dict(steep, floors=2, pitch=36, knee=0, entry=2, more=(3,), bays=6, porch='slab', porchw=1.8, atticwin='attic', roofwindows=4), 30),
        ('klinker_a', C, G, BRICK_N, dict(steep, entry=1, bays=4, porch='none', atticwin='small', attictwo=False), 24),
        ('klinker_b', C, H_, BRICK_N, dict(steep, pitch=42, entry=2, bays=5, porch='gabled', dormers=2, dormerkind='gable'), 27),
        ('bauhaus_a', 'cube', D, put(UA_CUBE, wall='w:plaster_smooth:white', accent='w:plaster_smooth:white'), dict(upper=.68, entrywood=False, garage=3.6), 30),
        ('bungalow_a', 'bungalow', D, put(DACH, look=dict(roof='r:concrete_tile:umber', trim='trim:white')), dict(pitch=22), 33),
    ]


def france():
    return [
        ('pavillon_a', C, A, FRANCE, dict(pitch=40, eave=.3, verge=.15, entry=1, bays=4, porch='none', accent='none', dormers=2, front=('std',), atticwin='attic'), 3),
        ('pavillon_b', C, D, put(FRANCE, wall='w:plaster_scratch:sand', look=dict(roof='r:clay_tile:clay', profile='tile', ridge='r:clay_tile:clay')), dict(roof='hip', pitch=36, eave=.35, entry=1, bays=4, garage=3.6, porch='none', accent='none', front=('std',)), 6),
        ('longere_a', C, E, put(FRANCE, wall='w:rubble_stone', win=casement('trim:white', (1, 3), shutters={'mat': 'trim:shut_blue', 'w': .5}, casing={'mat': 'trim:limestone', 'w': .13, 'd': .015})), dict(pitch=45, eave=.25, verge=.1, entry=2, bays=5, porch='none', accent='none', dormers=3, attictwo=False), 9),
        ('maison_a', C, B, put(FRANCE, win=casement('trim:white', (1, 3), shutters={'mat': 'trim:shut_grey', 'w': .45}, casing={'mat': 'trim:limestone', 'w': .13, 'd': .015})), dict(floors=2, pitch=42, eave=.25, verge=.1, entry=1, bays=3, porch='none', accent='none', chimneyat='end', quoin=True, attictwo=False, atticwin='small'), 12),
        ('maison_b', C, F, put(FRANCE, wall='w:brick_red', look=dict(roof='r:slate:slate')), dict(floors=2, roof='hip', pitch=42, eave=.3, entry=0, bays=2, porch='none', accent='none'), 15),
        ('provence_a', C, E, FR_SOUTH, dict(floors=1, pitch=17, eave=.35, verge=.15, entry=1, bays=4, porch='veranda', verandato=.55, verandatop=3.0, accent='none', pergola=True, attic=False), 18),
        ('provence_b', C, A, put(FR_SOUTH, wall='w:stucco_warm:ochre', win=casement('trim:white', (1, 2), shutters={'mat': 'trim:shut_grey', 'w': .5})), dict(floors=2, pitch=17, eave=.35, verge=.15, entry=1, bays=3, porch='none', accent='none', attic=False, pergola=True), 21),
        ('provence_c', C, G, put(FR_SOUTH, wall='w:med_rubble'), dict(floors=1, pitch=18, eave=.3, verge=.15, entry=1, bays=4, porch='none', accent='none', attic=False, pergola=True), 24),
        ('moderne_a', 'cube', H_, put(UA_CUBE, wall='w:plaster_smooth:white', accent='w:plaster_smooth:taupe'), dict(upper=.55, garage=5.6), 27),
        ('petite_a', C, I, put(FRANCE, wall='w:plaster_rough:white'), dict(pitch=42, eave=.25, verge=.1, entry=1, bays=3, porch='none', accent='none', attictwo=False, atticwin='small'), 30),
    ]


def lowlands():
    return [
        ('huis_a', C, B, DUTCH, dict(floors=2, pitch=42, eave=.3, verge=.1, entry=0, bays=3, porch='slab', accent='between', attictwo=False, atticwin='attic', roofwindows=1, front=('wide', 'std')), 3),
        ('huis_b', C, A, put(DUTCH, wall='w:brick_red', look=dict(roof='r:concrete_tile:umber')), dict(floors=2, pitch=40, eave=.35, verge=.15, entry=1, bays=3, porch='slab', accent='none', atticwin='attic', front=('wide', 'std')), 6),
        ('hoeve_a', C, E, put(DUTCH, look=dict(roof='r:thatch', profile=None, ridge='r:thatch', trim='trim:white', nogutter=True)), dict(floors=1, pitch=50, eave=.5, verge=.2, knee=.4, entry=2, bays=5, porch='none', accent='none', dormers=2, atticwin='attic', chimneyat='end', chimney=2), 9),
        ('dertig_a', C, F, put(DUTCH, accent='w:plaster_scratch:white'), dict(floors=2, roof='hip', pitch=45, eave=.6, entry=0, bays=2, porch='slab', accent='none', bay=1), 12),
        ('bungalow_a', 'bungalow', D, put(DUTCH, wall='w:brick_yellow', look=dict(roof='r:concrete_tile:umber')), dict(pitch=20, garage=3.8), 15),
        ('nieuw_a', 'barn', H_, put(UA_BARN, wall='w:brick_dutch', plinth='w:brick_dutch', look=dict(roof='r:pantile:oldclay', profile='pan')), dict(entry=2, pitch=40), 18),
        ('nieuw_b', 'cube', D, put(UA_CUBE, wall='w:brick_dutch', plinth='w:brick_dutch', accent='w:plaster_smooth:white'), dict(upper=.66, garage=3.8), 21),
        ('rij_a', C, Q_, DUTCH, dict(floors=2, pitch=38, eave=.3, verge=.1, entry=0, more=(2, 4, 6), bays=8, porch='slab', porchw=1.6, accent='none', attic=False, roofwindows=4, front=('wide', 'wide')), 30),
        ('twee_a', C, P_, put(DUTCH, wall='w:brick_yellow', look=dict(roof='r:concrete_tile:umber')), dict(floors=2, pitch=40, eave=.35, verge=.15, entry=0, more=(5,), bays=6, porch='slab', accent='none', attic=False, roofwindows=2, front=('wide', 'std')), 33),
        ('klein_a', C, G, DUTCH, dict(floors=1, pitch=46, eave=.3, verge=.1, entry=1, bays=4, porch='none', accent='none', attictwo=False, atticwin='attic', dormers=1), 24),
        ('klein_b', C, I, put(DUTCH, wall='w:brick_painted:white'), dict(floors=1, pitch=48, eave=.3, verge=.1, entry=0, bays=3, porch='none', accent='none', attictwo=False, atticwin='attic'), 27),
    ]


def alpine():
    low = dict(pitch=22, eave=1.1, verge=1.1, gablefront=True, accent='none', upper='w:plank:oak', balcony='wide', over='french', front=('std',), attic=False)
    return [
        ('chalet_a', C, A, CHALET, dict(low, floors=2, entry=1, bays=3, porch='slab'), 3),
        ('chalet_b', C, D, put(CHALET, look=dict(roof='r:cedar_shake', profile=None, ridge='trim:wood_grey')), dict(low, floors=2, entry=1, bays=4, porch='slab', eave=1.2, verge=1.2), 6),
        ('chalet_c', C, F, put(CHALET, wall='w:rubble_stone', look=dict(roof='r:stone_slate:taupe', profile=None, ridge='trim:dark_stone')), dict(low, floors=2, eave=.8, verge=.9, entry=0, bays=2, porch='none'), 9),
        ('chalet_d', C, H_, put(CHALET, wall='w:plank:walnut', upper=None), dict(low, floors=2, entry=2, bays=5, porch='slab', upper='w:plank:walnut'), 12),
        ('hof_a', C, E, put(CHALET, win=casement('trim:white', (1, 2), shutters={'mat': 'trim:shut_green', 'w': .45})), dict(floors=2, pitch=24, eave=.9, verge=.9, entry=2, bays=4, porch='slab', accent='none', upper='w:plank:oak', balcony='wide', over='french', attic=False), 15),
        ('log_a', C, B, put(CHALET, wall='w:log', accent='w:plank:oak', plinth_h=.6), dict(floors=1, pitch=35, eave=.7, verge=.7, entry=1, bays=3, porch='gabled', accent='gables', atticwin='small', attictwo=False), 18),
        ('neu_a', 'barn', E, put(UA_BARN, wall='w:boards_vertical:silver', accent='w:boards_vertical:oak'), dict(entry=2, pitch=30, knee=.6), 21),
        ('klein_a', C, I, put(CHALET, wall='w:plank:oak'), dict(floors=1, pitch=26, eave=.8, verge=.8, entry=0, bays=2, porch='gabled', accent='none', attic=False), 24),
    ]


def british():
    b = dict(accent='none', porch='portico', chimneyat='end', eave=.3, verge=.1, terrace=True)
    return [
        ('detached_a', C, B, UK, dict(b, floors=2, pitch=40, entry=1, bays=3, atticwin=None, attic=False, bay=0), 3),
        ('detached_b', C, A, UK_TILE, dict(b, floors=2, pitch=38, entry=1, bays=3, attic=False, front=('wide', 'std'), frontgable={'w': 4.2, 'at': .84, 'storeys': True, 'own': True, 'top': None, 'pitch': 40, 'mat': 'w:plaster_roughcast:white'}, porch='gabled', chimney=2), 6),
        ('semi_a', C, E, put(UK_TILE, upper='w:plaster_roughcast:white'), dict(b, floors=2, roof='hip', pitch=36, eave=.4, entry=1, bays=4, upper='w:plaster_roughcast:white', bay=2, chimneyat='ridge', chimney=2, front=('wide', 'std')), 9),
        ('dash_a', C, F, put(UK, wall='w:plaster_roughcast:cream', plinth='w:plaster_roughcast:grey', win=pvc('trim:white', reveal=.08)), dict(b, floors=2, pitch=38, entry=0, bays=2, attic=False, bay=1), 12),
        ('stone_a', C, G, put(UK, wall='w:sandstone', plinth='w:sandstone', chimney='w:sandstone', dormermat='w:sandstone'), dict(b, floors=1, pitch=44, knee=.3, entry=1, bays=4, attic=False, porch='gabled', dormers=3, chimney=2), 15),
        ('stone_b', C, D, put(UK, wall='w:rubble_stone', plinth='w:rubble_stone', chimney='w:rubble_stone', quoins='trim:limestone'), dict(b, floors=2, pitch=40, entry=1, bays=4, garage=3.6, garageroof='shed', attic=False, chimney=1), 18),
        ('cottage_a', C, I, put(UK, wall='w:whitewash', plinth='trim:black', chimney='w:whitewash', dormermat='w:whitewash', look=dict(roof='r:thatch', ridge='r:thatch', nogutter=True)), dict(b, floors=1, pitch=50, eave=.45, verge=.2, knee=.4, entry=1, bays=3, porch='none', dormers=2, dormerkind='shed', attictwo=False, atticwin='small'), 21),
        ('flint_a', C, B, put(UK_TILE, wall='w:flint', plinth='w:brick_red_brit', quoins='trim:clay'), dict(b, floors=2, pitch=45, entry=1, bays=3, porch='gabled', attic=False), 24),
        ('new_a', C, H_, put(UK, wall='w:brick_london', plinth='w:brick_london', chimney='w:brick_london', win=pvc('trim:white', reveal=.08, bars=(1, 2))), dict(b, floors=2, pitch=38, entry=1, bays=4, garage=4.6, garageroof='shed', frontgable={'w': 4.0, 'at': .86, 'storeys': True, 'own': True, 'top': None}, attic=False, chimney=0), 27),
        ('bungalow_a', 'bungalow', E, put(UK_TILE, wall='w:plaster_roughcast:white', plinth='w:brick_red_brit'), dict(pitch=32, eave=.45), 30),
        # two and four families under one roof, as one outline on the map
        ('pair_a', C, P_, put(UK_TILE, upper='w:plaster_roughcast:white'), dict(b, floors=2, roof='hip', pitch=36, eave=.4, entry=1, more=(4,), bays=6, bay=(0, 5), upper='w:plaster_roughcast:white', chimneyat='ridge', chimney=2, front=('wide', 'std')), 36),
        ('pair_b', C, P_, put(UK, wall='w:plaster_roughcast:grey', plinth='w:plaster_roughcast:grey', win=pvc('trim:white', reveal=.08)), dict(b, floors=2, pitch=36, entry=2, more=(3,), bays=6, attic=False, chimney=2, porch='slab'), 39),
        ('row_a', C, Q_, put(UK, wall='w:plaster_roughcast:cream', plinth='w:plaster_roughcast:grey', win=pvc('trim:white', reveal=.08)), dict(b, floors=2, pitch=36, entry=0, more=(3, 4, 7), bays=8, attic=False, chimneyat='ridge', chimney=2, porch='slab'), 42),
        ('row_b', C, Q_, UK_TILE, dict(b, floors=2, pitch=38, entry=1, more=(2, 5, 6), bays=8, attic=False, chimneyat='ridge', chimney=2, porch='none'), 45),
        ('modern_a', 'cube', D, put(UA_CUBE, wall='w:brick_london', plinth='w:brick_london', accent='w:boards_vertical:silver'), dict(upper=.6, garage=3.8), 33),
    ]


def nordic():
    n = dict(accent='none', pitch=38, eave=.45, verge=.4, atticwin='attic')
    ochre = put(NORDIC, wall='w:boards_vertical:ochre', dormermat='w:boards_vertical:ochre')
    white = put(NORDIC, wall='w:boards_vertical:white', dormermat='w:boards_vertical:white', look=roof('r:slate:slate', 'trim:white', None, gutter='trim:white', ridge='trim:dark_stone'))
    return [
        ('villa_a', C, B, NORDIC, dict(n, knee=.6, entry=1, bays=3, porch='gabled', attictwo=False), 3),
        ('villa_b', C, A, ochre, dict(n, knee=.8, entry=1, bays=3, porch='slab', frontgable={'w': 3.6, 'at': .5, 'top': 'attic', 'bump': .0}, porchw=2.8), 6),
        ('villa_c', C, E, white, dict(n, floors=2, pitch=34, entry=2, bays=5, porch='veranda', verandafrom=.2, verandato=.8, attictwo=False), 9),
        ('villa_d', C, F, put(NORDIC, wall='w:boards_vertical:sky', look=dict(roof='r:membrane:graphite', profile='seam', ridge='trim:black')), dict(n, floors=2, pitch=30, entry=0, bays=2, porch='gabled', attic=False), 12),
        ('stuga_a', C, I, NORDIC, dict(n, entry=0, bays=2, porch='gabled', atticwin='small', attictwo=False), 15),
        ('stuga_b', C, G, put(NORDIC, look=dict(roof='r:turf_roof', profile=None, ridge='trim:wood_grey', nogutter=True), wall='w:boards_tarred', corner='trim:wood_dark', dormermat='w:boards_tarred'), dict(n, pitch=28, entry=1, bays=4, porch='veranda', verandato=.6, attic=False), 18),
        ('mur_a', C, D, put(NORDIC, wall='w:brick_yellow', corner=None, win=pvc('trim:brown'), look=dict(roof='r:concrete_tile:umber'), plinth='trim:concrete', postmat='trim:wood_dark'), dict(accent='none', pitch=22, eave=.6, verge=.5, entry=1, bays=4, garage=3.8, garageroof='shed', porch='slab', attic=False), 21),
        ('ny_a', 'barn', E, NORDIC_NEW, dict(entry=2, pitch=38, endmat='w:boards_vertical:tar'), 24),
        ('ny_b', 'cube', A, put(UA_CUBE, wall='w:boards_vertical:tar', accent='w:boards_vertical:larch', plinth='trim:concrete'), dict(upper=.66), 27),
        ('ny_c', 'barn', H_, put(NORDIC_NEW, wall='w:boards_vertical:white', look=dict(roof='r:membrane:graphite')), dict(entry=2, pitch=34, knee=.4), 30),
        ('is_a', C, B, put(NORDIC, wall='w:corrugated:white', corner='trim:white', look=roof('r:membrane:red', 'trim:white', 'sheet'), dormermat='w:corrugated:white', plinth='trim:concrete'), dict(n, floors=2, pitch=40, entry=1, bays=3, porch='gabled', attictwo=False), 33),
    ]


def mediterranean():
    b = dict(accent='none', pitch=18, eave=.45, verge=.25, attic=False, porch='none')
    return [
        ('villa_a', C, A, MED, dict(b, floors=2, roof='hip', entry=1, bays=3, porch='veranda', verandafrom=.3, verandato=1, verandatop=2.95, over='french', pergola=True), 3),
        ('villa_b', C, D, put(MED, wall='w:stucco_warm:ochre', chimney='w:stucco_warm:ochre'), dict(b, floors=2, roof='hip', entry=1, bays=4, garage=3.8, balcony=True, over='french', porch='slab'), 6),
        ('villa_c', C, E, put(MED, wall='w:stucco_warm:terracotta', chimney='w:stucco_warm:terracotta', win=casement('trim:white', (1, 2), shutters={'mat': 'trim:shut_grey', 'w': .5}, sill='trim:limestone')), dict(b, floors=2, entry=2, bays=5, porch='none', chimney=2), 9),
        ('rustico_a', C, B, MED_STONE, dict(b, floors=2, entry=1, bays=3, pergola=True), 12),
        ('rustico_b', C, G, MED_STONE, dict(b, floors=1, entry=1, bays=4, porch='veranda', verandato=.6, verandatop=2.95), 15),
        ('casa_a', C, F, put(MED, wall='w:stucco_warm:yellow', chimney='w:stucco_warm:yellow'), dict(b, floors=2, roof='hip', entry=0, bays=2, balcony=True, over='french', porch='slab'), 18),
        ('blanca_a', C, I, MED_WHITE, dict(b, floors=1, entry=1, bays=3, porch='none'), 21),
        ('blanca_b', 'cube', A, put(MED_WHITE, look=dict(deck='r:membrane:lightgrey', parapet='trim:white', trim='trim:white')), dict(upper=.6, hang=.02, front=('std',), upfront=('french', 'std'), back=('french', 'std'), end='small', parapet=.6, entrywood=False, pergola=True), 24),
        ('blanca_c', C, H_, put(MED_WHITE, wall='w:plaster_smooth:white', win=casement('trim:brown', None, sill='trim:white'), door=leaf('door_med_wood', frame='trim:wood_dark')), dict(b, floors=2, roof='hip', entry=1, bays=4, garage=4.4, porch='veranda', verandafrom=.4, verandatop=3.0, balcony=False, over='french', pergola=True), 27),
        ('moderna_a', 'cube', D, put(UA_CUBE, accent='w:travertine', wall='w:plaster_smooth:white'), dict(upper=.66, garage=3.8, pergola=True), 30),
    ]


# --- the Americas -------------------------------------------------------------------------------
US = put(UA, wall='w:siding_clapboard:white', accent='w:brick_us', plinth='w:brick_us', plinth_h=.4, plinthcap=None, trim='trim:white', corner='trim:white', casing='trim:white', dormermat='w:siding_clapboard:white',
         win=sash(casing={'mat': 'trim:white', 'w': .1, 'd': .03, 'head': .02}, shutters={'mat': 'trim:shut_black', 'w': .42}), door=leaf('door_us_black', 'door_brit_red', 'door_us_white', side=.32, casing={'mat': 'trim:white', 'w': .14}),
         garage={'leaf': ['gate_us_white']}, postmat='trim:white', railmat='trim:white', porchguard='wood', porch='trim:concrete', chimney='w:brick_us', chimneyw=.9, pave='p:pave_slab',
         look=roof('r:asphalt_shingle:umber', 'trim:white', None))
US_PLAIN = put(US, wall='w:siding_vinyl:beige', dormermat='w:siding_vinyl:beige', win=sash(bars=None, casing={'mat': 'trim:white', 'w': .09, 'd': .03}))
US_FARM = put(US, wall='w:boards_vertical:white', dormermat='w:boards_vertical:white', win=sash('trim:black', (2, 2), casing={'mat': 'trim:white', 'w': .09, 'd': .03}), door=leaf('door_us_black', 'door_wood_black', side=.36, frame='trim:black'), garage={'mat': 'trim:black'},
              look=roof('r:membrane:graphite', 'trim:white', 'seam', gutter='trim:black', ridge='trim:black'), plinth='trim:concrete')
US_CRAFT = put(US, wall='w:shingle_cedar', accent='w:rubble_stone', plinth='w:rubble_stone', dormermat='w:shingle_cedar', corner='trim:wood_dark', trim='trim:cream', win=sash('trim:cream', (3, 1), casing={'mat': 'trim:cream', 'w': .12, 'd': .035}),
               door=leaf('door_us_wood', casing={'mat': 'trim:cream', 'w': .13}), postmat='trim:cream', postw=.3, postbase='trim:stone', railmat='trim:cream', look=dict(trim='trim:cream', soffit='trim:soffit_wood'), garage={'leaf': ['gate_us_cream']})
SPANISH = put(MED, wall='w:stucco_warm:white', accent='w:stucco_warm:sand', win=pvc('trim:brown', reveal=.2, sill='trim:terracotta'), door=leaf('door_med_wood', 'door_us_wood', frame='trim:wood_dark'), garage={'leaf': ['gate_us_cream']}, plinth='w:stucco_warm:beige', plinth_h=.15, chimney='w:stucco_warm:white', postmat='w:stucco_warm:white', postw=.4, pave='p:pave_slab')
ADOBE = put(SPANISH, wall='w:mud_plaster:mud', accent='w:mud_plaster:mud', plinth='w:mud_plaster:mud', win=pvc('trim:blue', reveal=.25, sill=None, lintel={'mat': 'trim:wood_dark', 'h': .16, 'd': .02}), door=leaf('door_med_blue', 'door_carved', frame='trim:wood_dark'), look=dict(trim='trim:sand', parapet='trim:sand', deck='r:gravel_roof', soffit='trim:soffit_wood'))


def usa():
    c = dict(accent='none', pitch=34, eave=.4, verge=.3)
    return [
        ('colonial_a', C, A, US, dict(c, floors=2, entry=2, bays=5, porch='portico', chimneyat='end', attic=False, front=('std',)), 3),
        ('colonial_b', C, H_, put(US, wall='w:brick_us', corner=None, dormermat='w:siding_clapboard:white'), dict(c, floors=2, entry=2, bays=5, garage=5.4, garageroof='shed', garagepitch=20, garagemat='w:siding_clapboard:white', porch='gabled', attic=False, dormers=3, dormerside=0, front=('std',)), 6),
        ('suburb_a', C, D, US_PLAIN, dict(c, floors=2, pitch=36, entry=0, bays=3, garage=5.6, garageroof='shed', garagepitch=16, porch='gabled', attic=False, frontgable={'w': 4.0, 'at': .8, 'storeys': True, 'own': True, 'top': None, 'mat': 'w:brick_us'}, chimney=0), 9),
        ('suburb_b', C, A, put(US_PLAIN, wall='w:siding_vinyl:grey', dormermat='w:siding_vinyl:grey', win=sash(bars=(2, 2), casing={'mat': 'trim:white', 'w': .09, 'd': .03}, shutters={'mat': 'trim:shut_blue', 'w': .42})), dict(c, floors=2, entry=1, bays=4, porch='veranda', verandato=.75, attic=False, chimney=0), 12),
        ('ranch_a', C, H_, put(US_PLAIN, wall='w:brick_us', corner=None), dict(c, floors=1, pitch=22, eave=.6, verge=.4, entry=1, bays=4, garage=5.6, garageroof='shed', garagepitch=8, porch='slab', attic=False, front=('wide', 'std')), 15),
        ('ranch_b', C, E, put(US_PLAIN, wall='w:siding_vinyl:sage', dormermat='w:siding_vinyl:sage'), dict(c, floors=1, pitch=24, eave=.5, verge=.35, entry=1, bays=4, porch='gabled', attic=False, front=('wide', 'std')), 18),
        ('ranch_c', 'bungalow', D, put(US_PLAIN, wall='w:siding_vinyl:cream', accent='w:rubble_stone'), dict(pitch=24, eave=.6, garage=5.2), 20),
        ('craftsman_a', C, B, US_CRAFT, dict(c, floors=1, pitch=30, eave=.7, verge=.7, knee=.9, entry=1, bays=3, porch='veranda', dormers=1, atticwin='attic', attictwo=False), 21),
        ('craftsman_b', C, A, put(US_CRAFT, wall='w:siding_clapboard:sage', dormermat='w:shingle_cedar', corner='trim:cream'), dict(c, floors=1, pitch=32, eave=.7, verge=.7, knee=.9, entry=1, bays=3, porch='veranda', frontgable=None, dormers=1, atticwin='attic'), 24),
        ('farmhouse_a', C, D, US_FARM, dict(c, floors=2, pitch=40, eave=.35, verge=.3, entry=1, bays=3, garage=5.0, garageroof='shed', garagepitch=18, porch='veranda', attic=False, frontgable={'w': 4.2, 'at': .82, 'storeys': True, 'own': True, 'top': None, 'pitch': 45}, chimney=0), 27),
        ('farmhouse_b', C, E, US_FARM, dict(c, floors=1, pitch=40, knee=.6, entry=2, bays=5, porch='veranda', dormers=3, chimney=0, atticwin='attic'), 30),
        ('cape_a', C, B, put(US, wall='w:siding_clapboard:sky', dormermat='w:siding_clapboard:sky'), dict(c, floors=1, pitch=42, eave=.25, verge=.15, entry=1, bays=3, porch='portico', dormers=2, atticwin='attic', attictwo=False, front=('std',)), 33),
        ('foursquare_a', C, F, put(US, wall='w:siding_clapboard:yellow', dormermat='w:siding_clapboard:yellow', win=sash(casing={'mat': 'trim:white', 'w': .1, 'd': .03})), dict(c, floors=2, roof='hip', pitch=30, eave=.7, entry=0, bays=2, porch='veranda'), 36),
        ('small_a', C, I, put(US_PLAIN, wall='w:siding_vinyl:white'), dict(c, floors=1, pitch=30, entry=1, bays=3, porch='gabled', attictwo=False, atticwin='small', chimney=0), 39),
        ('trailer_a', C, G, put(US_PLAIN, wall='w:siding_vinyl:cream', plinth='w:siding_vinyl:lightgrey'), dict(c, floors=1, pitch=16, eave=.3, verge=.2, entry=1, bays=4, porch='gabled', attic=False, chimney=0), 42),
        ('modern_a', 'cube', D, put(UA_CUBE, wall='w:plaster_smooth:white', accent='w:boards_vertical:walnut'), dict(upper=.6, garage=5.0), 45),
        # the big houses of the newer suburbs, a garage for two or three cars in front
        ('estate_a', C, K_, put(US, wall='w:brick_us', corner=None, dormermat='w:siding_clapboard:white'), dict(c, floors=2, roof='hip', pitch=30, entry=1, bays=5, garage=6.2, garageroof='shed', garagepitch=16, garagemat='w:brick_us', porch='portico', attic=False, frontgable={'w': 5.0, 'at': .82, 'storeys': True, 'own': True, 'top': None}, front=('wide', 'std')), 48),
        ('estate_b', C, K_, put(US_PLAIN, wall='w:siding_vinyl:beige', dormermat='w:siding_vinyl:beige'), dict(c, floors=2, pitch=32, entry=1, bays=4, garage=6.2, garageroof='shed', garagepitch=16, porch='gabled', attic=False, frontgable={'w': 4.6, 'at': .8, 'storeys': True, 'own': True, 'top': None, 'mat': 'w:rubble_stone'}, chimney=0, front=('wide', 'std')), 51),
        ('estate_c', 'bungalow', K_, put(US_PLAIN, wall='w:siding_vinyl:cream', accent='w:rubble_stone'), dict(pitch=24, eave=.6, garage=6.2), 54),
        ('estate_d', C, M_, US_FARM, dict(c, floors=1, pitch=36, knee=.7, entry=2, bays=5, garage=6.4, garageroof='shed', garagepitch=16, porch='veranda', dormers=3, chimney=0, atticwin='attic'), 57),
        ('estate_e', 'bungalow', M_, put(US_PLAIN, wall='w:brick_us', accent='w:brick_us', corner=None), dict(pitch=24, eave=.6, garage=6.2), 60),
    ]


def southwest():
    b = dict(accent='none', pitch=18, eave=.5, verge=.3, attic=False)
    return [
        ('spanish_a', C, D, SPANISH, dict(b, floors=2, roof='hip', entry=0, bays=3, garage=5.4, garageroof='shed', porch='gabled', porchpitch=20), 3),
        ('spanish_b', C, H_, put(SPANISH, wall='w:stucco_warm:sand', chimney='w:stucco_warm:sand', postmat='w:stucco_warm:sand'), dict(b, floors=1, roof='hip', entry=1, bays=4, garage=5.6, garageroof='shed', garagepitch=9, porch='gabled', porchpitch=20), 6),
        ('spanish_c', C, E, SPANISH, dict(b, floors=1, entry=1, bays=4, porch='veranda', verandatop=3.0), 9),
        ('ranch_a', 'bungalow', D, put(SPANISH, wall='w:stucco_warm:beige'), dict(pitch=18, garage=5.2), 12),
        ('adobe_a', 'cube', A, ADOBE, dict(floors=1, parapet=.55, front=('std',), back=('std', 'slider'), end='small', entrywood=False), 15),
        ('adobe_b', 'cube', E, ADOBE, dict(floors=1, parapet=.55, front=('std',), back=('std', 'slider'), end='small', entrywood=False), 18),
        ('small_a', C, B, put(SPANISH, wall='w:stucco_warm:peach', look=dict(roof='r:asphalt_shingle:umber', profile=None, ridge='r:asphalt_shingle:umber', trim='trim:white')), dict(b, floors=1, pitch=20, entry=1, bays=3, porch='gabled', porchpitch=22), 21),
        ('desert_a', 'cube', H_, put(UA_CUBE, wall='w:plaster_smooth:sand', accent='w:sandstone'), dict(floors=1, garage=5.4), 24),
        ('small_b', C, I, put(SPANISH, wall='w:stucco_warm:cream'), dict(b, floors=1, entry=0, bays=2, porch='gabled', porchpitch=20), 27),
        ('villa_a', 'bungalow', K_, put(SPANISH, wall='w:stucco_warm:sand'), dict(pitch=18, garage=6.2), 30),
        ('villa_b', C, K_, SPANISH, dict(b, floors=2, roof='hip', entry=1, bays=4, garage=6.2, garageroof='shed', porch='gabled', porchpitch=20, front=('wide', 'std')), 33),
        ('villa_c', 'bungalow', M_, put(SPANISH, wall='w:stucco_warm:beige', look=dict(roof='r:concrete_tile:umber', ridge='r:concrete_tile:umber')), dict(pitch=18, garage=6.2), 36),
        ('desert_b', 'cube', K_, put(UA_CUBE, wall='w:plaster_smooth:sand', accent='w:sandstone'), dict(floors=1, garage=6.2), 39),
        ('villa_d', C, K_, put(SPANISH, wall='w:stucco_warm:beige', look=dict(roof='r:concrete_tile:umber', ridge='r:concrete_tile:umber')), dict(b, floors=2, roof='hip', entry=2, bays=4, garage=6.2, garageroof='shed', porch='gabled', porchpitch=20, front=('std', 'wide'), frontgable={'w': 4.8, 'at': .2, 'storeys': True, 'own': True, 'top': None, 'mat': 'w:sandstone'}), 42),
        ('villa_e', 'bungalow', K_, put(SPANISH, wall='w:stucco_warm:peach', accent='w:sandstone', look=dict(roof='r:concrete_tile:slate', ridge='r:concrete_tile:slate')), dict(pitch=20, garage=6.2), 45),
        ('villa_f', C, M_, put(SPANISH, wall='w:stucco_warm:cream', look=dict(roof='r:asphalt_shingle:umber', profile=None, ridge='r:asphalt_shingle:umber', trim='trim:white')), dict(b, floors=1, roof='hip', pitch=20, entry=2, bays=5, garage=6.4, garageroof='shed', garagepitch=9, porch='gabled', porchpitch=20, front=('wide', 'std')), 48),
    ]


GRILLE = 'trim:black'
LATIN = put(MED, wall='w:plaster_smooth:yellow', accent='w:plaster_smooth:white', plinth='w:plaster_smooth:taupe', plinth_h=.35, trim='trim:white', win=pvc('trim:alu', reveal=.12, grille=GRILLE, sill='trim:concrete'), door=leaf('door_med_wood', 'door_med_metal', 'door_us_wood', frame='trim:black'),
            look=roof('r:clay_tile:clay', 'trim:white', 'pan', deck='r:bitumen', parapet='trim:concrete', soffit='trim:white', roundridge=True), garage={'mat': 'trim:black'}, chimney=None, pave='p:pave_slab', guard='bars', railmat='trim:black')


def latin():
    b = dict(accent='none', chimney=0, attic=False)
    t = dict(front=('std',), upfront=('std', 'french'), back=('std', 'french'), end='small', entrywood=False, hang=.7, tank='trim:black', roofterrace=True)
    return [
        ('casa_a', 'cube', B, LATIN, dict(t, upper=.99, parapet=.5, roofterrace=False), 3),
        ('casa_b', 'cube', A, put(LATIN, wall='w:plaster_smooth:terracotta', accent='w:plaster_smooth:cream'), dict(t, upper=.7), 6),
        ('casa_c', C, E, put(LATIN, wall='w:plaster_smooth:white', plinth='w:plaster_smooth:terracotta'), dict(b, floors=1, pitch=20, eave=.6, verge=.4, entry=1, bays=4, porch='veranda', verandatop=2.95), 9),
        ('casa_d', C, F, put(LATIN, wall='w:plaster_smooth:mint'), dict(b, floors=2, roof='hip', pitch=20, eave=.6, entry=0, bays=2, porch='slab', balcony=True, over='french'), 12),
        ('casa_e', 'cube', G, put(LATIN, wall='w:plaster_smooth:sky'), dict(t, floors=1, parapet=.45), 15),
        ('casa_f', C, I, put(LATIN, wall='w:plaster_smooth:pink', look=roof('r:membrane:zinc', 'trim:white', 'sheet')), dict(b, floors=1, pitch=15, eave=.5, verge=.35, entry=1, bays=3, porch='gabled', porchpitch=16), 18),
        ('colonial_a', C, H_, put(LATIN, wall='w:stucco_warm:white', win=casement('trim:wood_dark', (1, 2), grille=GRILLE, casing={'mat': 'trim:ochre', 'w': .14, 'd': .02}), door=leaf('door_med_wood', 'door_carved', surround='trim:limestone', frame='trim:wood_dark')), dict(b, floors=1, pitch=22, eave=.7, verge=.3, entry=2, bays=6, porch='veranda', verandatop=3.0), 21),
        ('moderna_a', 'cube', D, put(UA_CUBE, wall='w:plaster_smooth:white', accent='w:plaster_smooth:taupe', win=pvc('trim:black')), dict(upper=.7, garage=5.2), 24),
        ('villa_a', C, D, put(LATIN, wall='w:stucco_warm:peach'), dict(b, floors=2, roof='hip', pitch=20, eave=.6, entry=1, bays=3, garage=4, balcony=True, over='french', porch='slab'), 27),
        ('casa_g', C, B, put(LATIN, wall='w:plaster_smooth:ochre'), dict(b, floors=1, roof='hip', pitch=20, eave=.6, entry=1, bays=3, porch='veranda', verandato=.7, verandatop=2.95), 30),
    ]


# --- Asia ----------------------------------------------------------------------------------------
JP = put(UA, wall='w:fibre_panel:beige', accent='w:fibre_panel:brown', plinth='trim:concrete', plinth_h=.45, plinthcap='trim:lightgrey', trim='trim:brown', win=pvc('trim:brown', reveal=.05, sill=None), door=dict(MODERN, leaf=['door_modern1', 'door_wood_brown'], side=.0, frame='trim:brown'),
         chimney=None, ac=True, garage={'mat': 'trim:lightgrey'}, guard='slats', railmat='trim:brown', look=roof('r:slate_wave:slate', 'trim:brown', None, gutter='trim:brown', soffit='trim:cream'), pave='p:pave_conc', porch='trim:stone')
JP_OLD = put(JP, wall='w:plaster_smooth:white', accent='w:boards_tarred', plinth='trim:dark_stone', win=casement('trim:wood_dark', (2, 4), reveal=.06, sill='trim:wood_dark'), corner='trim:wood_dark', postmat='trim:wood_dark', look=roof('r:concrete_tile:graphite', 'trim:wood_dark', 'pan', gutter='trim:copper', soffit='trim:soffit_wood', roundridge=True), door=leaf('door_wood_brown', frame='trim:wood_dark'))


def japan():
    b = dict(chimney=0, accent='none', attic=False, terrace=False)
    return [
        ('ie_a', C, B, JP, dict(b, floors=2, pitch=22, eave=.5, verge=.4, entry=0, bays=3, porch='slab', accent='column', balcony=False), 3),
        ('ie_b', C, F, put(JP, wall='w:fibre_panel:white', accent='w:fibre_panel:graphite', win=pvc('trim:black', reveal=.05, sill=None), look=dict(roof='r:membrane:graphite', trim='trim:black', gutter='trim:black', profile='seam')), dict(b, floors=2, pitch=16, eave=.35, verge=.3, entry=0, bays=2, porch='slab', accent='entry'), 6),
        ('ie_c', C, A, put(JP, wall='w:plaster_scratch:warm', look=dict(roof='r:concrete_tile:umber', profile='pan')), dict(b, floors=2, roof='hip', pitch=24, eave=.6, entry=1, bays=4, porch='slab', balcony=True, over='french'), 9),
        ('minka_a', C, E, JP_OLD, dict(b, floors=1, pitch=30, eave=1.0, verge=.7, entry=1, bays=5, porch='gabled', front=('slider', 'std')), 12),
        ('minka_b', C, D, JP_OLD, dict(b, floors=2, roof='hip', pitch=27, eave=.9, entry=1, bays=4, porch='gabled', front=('slider', 'std'), upper='w:plaster_smooth:white'), 15),
        ('box_a', 'cube', B, put(UA_CUBE, wall='w:corrugated:graphite', accent='w:boards_vertical:oak', plinth='trim:concrete'), dict(upper=.99, hang=.6, front=('strip',), upfront=('std', 'strip'), roofterrace=False, parapet=.25), 18),
        ('box_b', 'cube', A, put(UA_CUBE, wall='w:plaster_smooth:lightgrey', accent='w:concrete'), dict(upper=.75, front=('strip', 'tall'), garage=3.4), 21),
        ('chiisai_a', C, I, put(JP, wall='w:siding_vinyl:cream'), dict(b, floors=2, pitch=24, eave=.4, verge=.35, entry=1, bays=3, porch='slab'), 24),
        ('hiraya_a', C, G, put(JP, wall='w:boards_vertical:walnut', accent='w:plaster_smooth:white', look=dict(roof='r:membrane:graphite', profile='seam', trim='trim:black', gutter='trim:black')), dict(b, floors=1, pitch=16, eave=.8, verge=.5, entry=1, bays=4, porch='none', front=('slider', 'std')), 27),
        ('ie_d', C, H_, put(JP, wall='w:plaster_smooth:white', look=dict(roof='r:concrete_tile:graphite', profile='pan', trim='trim:brown')), dict(b, floors=2, roof='hip', pitch=25, eave=.7, entry=2, bays=5, porch='gabled', garage=3.6), 30),
    ]


CN = put(UA, wall='w:panel_tile', accent='w:ceramic_granite:sand', plinth='w:granite:grey', plinth_h=.4, trim='trim:white', win=pvc('trim:alu', reveal=.1, sill='trim:limestone', hood={'mat': 'trim:concrete', 'd': .3}), door=leaf('door_steel1', 'door_steel2', frame='trim:burgundy', w=1.5), chimney=None, ac=True,
         guard='bars', railmat='trim:steel', look=roof('r:metal_tile:slate', 'trim:white', 'tile', parapet='trim:concrete', deck='r:bitumen'), pave='p:pave_slab', garage={'mat': 'trim:steel'})


def china():
    b = dict(chimney=0, accent='none', attic=False, terrace=False)
    return [
        ('lou_a', C, A, CN, dict(b, floors=3, roof='hip', pitch=24, eave=.6, entry=1, bays=3, porch='pillars', balcony=True, over='french', storey=3.1), 3),
        ('lou_b', C, B, put(CN, wall='w:plaster_smooth:white', look=dict(roof='r:concrete_tile:graphite', profile='pan', trim='trim:dark_stone')), dict(b, floors=2, pitch=26, eave=.6, verge=.3, entry=1, bays=3, porch='slab', storey=3.1), 6),
        ('lou_c', 'cube', F, CN, dict(floors=3, upper=.99, hang=.5, front=('std',), upfront=('std',), back=('std', 'small'), end='small', entrywood=False, parapet=.9, tank='trim:steel', roofterrace=False), 9),
        ('ping_a', C, E, put(CN, wall='w:brick_red', accent='w:plaster_smooth:white', plinth='trim:concrete', look=dict(roof='r:concrete_tile:slate', profile='pan', trim='trim:clay')), dict(b, floors=1, pitch=26, eave=.4, verge=.2, entry=2, bays=5, porch='none', front=('wide',)), 12),
        ('ping_b', C, G, put(CN, wall='w:brick_old', plinth='trim:concrete', look=dict(roof='r:concrete_tile:slate', profile='pan', trim='trim:dark_stone')), dict(b, floors=1, pitch=28, eave=.4, verge=.2, entry=2, bays=4, porch='none', front=('wide',)), 15),
        ('villa_a', C, D, put(CN, wall='w:ceramic_granite:cream', look=dict(roof='r:clay_tile:clay', profile='tile', trim='trim:cream')), dict(b, floors=2, roof='hip', pitch=25, eave=.7, entry=1, bays=4, porch='pillars', balcony=True, over='french', storey=3.2), 18),
        ('villa_b', C, H_, put(CN, wall='w:plaster_scratch:beige', look=dict(roof='r:clay_tile:clay', profile='tile', trim='trim:cream')), dict(b, floors=2, roof='hip', pitch=25, eave=.6, entry=2, bays=5, porch='pillars', storey=3.1), 21),
        ('xiao_a', C, I, put(CN, wall='w:plaster_smooth:lightgrey'), dict(b, floors=2, pitch=22, eave=.4, verge=.2, entry=0, bays=2, porch='slab', storey=3.0), 24),
        ('korea_a', 'cube', A, put(CN, wall='w:brick_clinker', accent='w:brick_red', win=pvc('trim:white', reveal=.1, sill='trim:limestone'), look=dict(deck='r:membrane:sage', trim='trim:concrete')), dict(floors=2, upper=.8, hang=.4, front=('std',), upfront=('std', 'wide'), end='small', entrywood=False, parapet=.8), 27),
        ('modern_a', 'cube', D, put(UA_CUBE, accent='w:ceramic_granite:grey'), dict(upper=.7, garage=4), 30),
    ]


INDIA = put(LATIN, wall='w:plaster_smooth:cream', accent='w:plaster_smooth:terracotta', win=casement('trim:wood_dark', None, reveal=.12, grille='trim:white', hood={'mat': 'trim:concrete', 'd': .5}, sill='trim:concrete'), door=leaf('door_carved', 'door_us_wood', frame='trim:wood_dark'),
            look=dict(deck='trim:terracotta', parapet='trim:cream', trim='trim:white'), guard='bars', railmat='trim:steel')


def south_asia():
    t = dict(front=('std',), upfront=('french', 'std'), back=('std', 'std'), end='small', entrywood=True, hang=1.0, tank='trim:black', roofterrace=True, parapet=.9, storey=3.15)
    b = dict(chimney=0, accent='none', attic=False, terrace=False)
    return [
        ('makan_a', 'cube', A, INDIA, dict(t, upper=.8), 3),
        ('makan_b', 'cube', B, put(INDIA, wall='w:plaster_smooth:pink', accent='w:plaster_smooth:white'), dict(t, upper=.99, roofterrace=False), 6),
        ('makan_c', 'cube', E, put(INDIA, wall='w:plaster_smooth:mint', accent='w:plaster_smooth:yellow'), dict(t, upper=.66), 9),
        ('makan_d', 'cube', F, put(INDIA, wall='w:plaster_smooth:sky', accent='w:plaster_smooth:white'), dict(t, floors=3, upper=.99, roofterrace=False), 12),
        ('makan_e', 'cube', G, put(INDIA, wall='w:brick_red', accent='w:plaster_smooth:cream', plinth='trim:concrete'), dict(t, floors=1), 15),
        ('makan_f', 'cube', I, put(INDIA, wall='w:plaster_smooth:yellow'), dict(t, floors=1), 18),
        ('kerala_a', C, D, put(INDIA, wall='w:plaster_smooth:white', plinth='w:sandstone', look=roof('r:clay_tile:clay', 'trim:wood_dark', 'pan', soffit='trim:white', roundridge=True), postmat='trim:white', postw=.3), dict(b, floors=2, roof='hip', pitch=28, eave=.9, entry=1, bays=4, porch='gabled', balcony=False), 21),
        ('kerala_b', C, E, put(INDIA, wall='w:sandstone', plinth='w:sandstone', look=roof('r:clay_tile:clay', 'trim:wood_dark', 'pan', soffit='trim:soffit_wood', roundridge=True), postmat='trim:wood_dark'), dict(b, floors=1, pitch=30, eave=.9, verge=.6, entry=2, bays=5, porch='veranda', verandatop=2.95), 24),
        ('bungalow_a', 'cube', H_, put(INDIA, wall='w:plaster_smooth:white', accent='w:sandstone', win=pvc('trim:black', hood={'mat': 'trim:concrete', 'd': .5})), dict(t, upper=.65, garage=4.4), 27),
    ]


SEA = put(LATIN, wall='w:plaster_smooth:white', accent='w:boards_vertical:walnut', plinth='trim:concrete', plinth_h=.6, win=casement('trim:wood_dark', None, reveal=.1, sill='trim:wood_dark'), door=leaf('door_us_wood', 'door_carved', frame='trim:wood_dark'), postmat='trim:white', postw=.24,
          look=roof('r:clay_tile:clay', 'trim:wood_dark', 'tile', soffit='trim:white', roundridge=True), porchguard='slats', railmat='trim:white', ac=True, porch='trim:terracotta')


def southeast_asia():
    b = dict(chimney=0, accent='none', attic=False, terrace=False)
    return [
        ('baan_a', C, A, SEA, dict(b, floors=1, roof='hip', pitch=32, eave=1.0, entry=1, bays=4, porch='gabled'), 3),
        ('baan_b', C, B, put(SEA, wall='w:plaster_smooth:cream', look=dict(roof='r:metal_tile:blue', trim='trim:white')), dict(b, floors=1, roof='hip', pitch=30, eave=.9, entry=1, bays=3, porch='veranda', verandato=.7, verandatop=2.95), 6),
        ('baan_c', C, D, put(SEA, look=dict(roof='r:metal_tile:brown')), dict(b, floors=2, roof='hip', pitch=30, eave=.9, entry=1, bays=4, porch='pillars', balcony=True, over='french', upper='w:boards_vertical:walnut'), 9),
        ('baan_d', C, E, put(SEA, wall='w:plaster_smooth:sage', look=dict(roof='r:metal_tile:green', trim='trim:white')), dict(b, floors=1, pitch=30, eave=.9, verge=.7, entry=1, bays=4, porch='veranda', verandatop=2.95), 12),
        ('rumah_a', C, F, put(SEA, wall='w:plaster_smooth:peach'), dict(b, floors=2, roof='hip', pitch=32, eave=.7, entry=0, bays=2, porch='slab', balcony=True, over='french'), 15),
        ('kayu_a', C, G, put(SEA, wall='w:boards_vertical:walnut', look=roof('r:membrane:zinc', 'trim:wood_dark', 'sheet', soffit='trim:soffit_wood'), plinth='trim:wood_dark', plinth_h=1.0, porch='trim:deck', railmat='trim:wood'), dict(b, floors=1, pitch=30, eave=.7, verge=.6, entry=1, bays=4, porch='veranda', verandato=.6, verandatop=2.9), 18),
        ('kayu_b', C, I, put(SEA, wall='w:plank:oak', look=roof('r:membrane:zinc', 'trim:wood_dark', 'sheet', soffit='trim:soffit_wood'), plinth='trim:wood_dark', plinth_h=.9, porch='trim:deck', railmat='trim:wood'), dict(b, floors=1, pitch=30, eave=.6, verge=.5, entry=0, bays=2, porch='gabled'), 21),
        ('moden_a', 'cube', H_, put(UA_CUBE, accent='w:boards_vertical:walnut'), dict(upper=.66, garage=5.2), 24),
        ('beton_a', 'cube', B, put(LATIN, wall='w:plaster_smooth:lightgrey', look=dict(trim='trim:concrete')), dict(floors=2, upper=.99, hang=.8, front=('std',), upfront=('french', 'std'), end='small', back=('std', 'std'), entrywood=False, parapet=.8, tank='trim:blue', roofterrace=False), 27),
    ]


ARID = put(LATIN, wall='w:plaster_smooth:sand', accent='w:limestone', plinth='w:limestone', plinth_h=.35, win=pvc('trim:brown', reveal=.22, sill='trim:limestone', casing={'mat': 'trim:limestone', 'w': .13, 'd': .02}), door=leaf('door_med_metal', 'door_med_wood', surround='trim:limestone', frame='trim:brown', w=1.3),
           look=dict(deck='trim:sand', parapet='trim:sand', trim='trim:limestone'), ac=True, porch='trim:limestone', guard='bars')


def middle_east():
    t = dict(front=('std',), upfront=('std',), back=('std', 'small'), end='small', entrywood=False, hang=.0, parapet=1.0, storey=3.2, tank='trim:white')
    return [
        ('bayt_a', 'cube', A, ARID, dict(t, upper=.99, roofterrace=False), 3),
        ('bayt_b', 'cube', D, put(ARID, wall='w:limestone', plinth='w:limestone'), dict(t, upper=.99, roofterrace=False, garage=4), 6),
        ('bayt_c', 'cube', E, put(ARID, wall='w:plaster_smooth:white'), dict(t, upper=.6), 9),
        ('bayt_d', 'cube', B, put(ARID, wall='w:plaster_smooth:beige'), dict(t, floors=1), 12),
        ('bayt_e', 'cube', F, put(ARID, wall='w:travertine'), dict(t, upper=.99, roofterrace=False), 15),
        ('tin_a', 'cube', G, put(ARID, wall='w:mud_plaster:mud', accent='w:mud_plaster:mud', plinth='w:mud_plaster:mud', win=casement('trim:wood_dark', None, reveal=.3, lintel={'mat': 'trim:wood_dark', 'h': .14, 'd': .02}, sill=None), door=leaf('door_carved', frame='trim:wood_dark')), dict(t, floors=1, storey=2.9, parapet=.5, tank=None), 18),
        ('tin_b', 'cube', I, put(ARID, wall='w:mud_plaster:mud', accent='w:mud_plaster:mud', plinth='w:mud_plaster:mud', win=casement('trim:blue', None, reveal=.3, sill=None), door=leaf('door_med_blue', frame='trim:blue')), dict(t, floors=1, storey=2.9, parapet=.5, tank=None), 21),
        ('villa_a', 'cube', H_, put(UA_CUBE, wall='w:travertine', accent='w:plaster_smooth:white', plinth='w:travertine', win=pvc('trim:black')), dict(upper=.7, garage=5.4, parapet=.8), 24),
        ('levant_a', C, A, put(ARID, wall='w:limestone', look=roof('r:clay_tile:clay', 'trim:limestone', 'tile', soffit='trim:limestone', roundridge=True)), dict(floors=2, roof='hip', pitch=28, eave=.45, entry=1, bays=3, porch='pillars', balcony=True, over='french', accent='none', chimney=0, terrace=False, storey=3.1), 27),
    ]


# --- Africa, Oceania --------------------------------------------------------------------------
TINROOF = roof('r:membrane:zinc', 'trim:white', 'sheet', soffit='trim:white')
AFRICA = put(LATIN, wall='w:plaster_smooth:cream', accent='w:plaster_smooth:terracotta', plinth='w:plaster_smooth:terracotta', win=pvc('trim:alu', reveal=.1, grille=GRILLE, sill='trim:concrete'), look=TINROOF, postmat='trim:white', porch='trim:concrete')


def africa():
    b = dict(chimney=0, accent='none', attic=False, terrace=False)
    return [
        ('nyumba_a', C, B, AFRICA, dict(b, floors=1, roof='hip', pitch=22, eave=.6, entry=1, bays=3, porch='veranda', verandafrom=.25, verandato=.8, verandatop=2.95), 3),
        ('nyumba_b', C, A, put(AFRICA, wall='w:plaster_smooth:white', look=dict(roof='r:metal_tile:red', profile='tile')), dict(b, floors=1, roof='hip', pitch=28, eave=.6, entry=1, bays=4, porch='pillars'), 6),
        ('nyumba_c', C, G, put(AFRICA, wall='w:concrete_block', plinth='trim:concrete'), dict(b, floors=1, pitch=14, eave=.5, verge=.4, entry=1, bays=4, porch='none'), 9),
        ('nyumba_d', C, E, put(AFRICA, wall='w:brick_red', plinth='trim:concrete', look=dict(roof='r:membrane:green')), dict(b, floors=1, pitch=20, eave=.6, verge=.5, entry=2, bays=5, porch='veranda', verandato=1, verandatop=2.95), 12),
        ('nyumba_e', C, F, put(AFRICA, wall='w:plaster_smooth:yellow', look=dict(roof='r:metal_tile:blue', profile='tile')), dict(b, floors=1, roof='hip', pitch=28, eave=.6, entry=0, bays=2, porch='gabled'), 15),
        ('nyumba_f', C, I, put(AFRICA, wall='w:mud_plaster:mud', plinth='w:mud_plaster:mud', win=casement('trim:wood_dark', None, reveal=.15, sill=None), door=leaf('door_plain', frame='trim:wood_dark'), look=dict(roof='r:corrugated_roof', profile=None)), dict(b, floors=1, pitch=18, eave=.5, verge=.4, entry=0, bays=2, porch='none'), 18),
        ('makuti_a', C, E, put(AFRICA, wall='w:coral_stone', plinth='w:coral_stone', postmat='trim:wood', look=roof('r:makuti', 'trim:wood', None, nogutter=True, soffit='trim:wood_grey'), win=casement('trim:wood_dark', None, reveal=.2), door=leaf('door_carved', frame='trim:wood_dark')), dict(b, floors=1, roof='hip', pitch=38, eave=.9, entry=2, bays=4, porch='slab'), 21),
        ('villa_a', C, D, put(AFRICA, wall='w:plaster_smooth:white', look=roof('r:clay_tile:clay', 'trim:white', 'pan', roundridge=True)), dict(b, floors=2, roof='hip', pitch=26, eave=.6, entry=1, bays=4, porch='pillars', balcony=True, over='french', garage=4), 24),
        ('villa_b', 'cube', H_, put(UA_CUBE, wall='w:plaster_smooth:white', accent='w:sandstone'), dict(upper=.6, garage=5.2), 27),
    ]


OZ = put(US, wall='w:siding_clapboard:cream', dormermat='w:siding_clapboard:cream', win=sash(bars=None, casing={'mat': 'trim:white', 'w': .09, 'd': .03}), look=roof('r:membrane:zinc', 'trim:white', 'sheet'), door=leaf('door_wood_white', 'door_us_wood', casing={'mat': 'trim:white', 'w': .12}), chimney='w:brick_red', postw=.12, garage={'mat': 'trim:cream'})
OZ_BRICK = put(OZ, wall='w:brick_red', corner=None, plinth='w:brick_red', accent='w:brick_clinker', win=pvc('trim:white', reveal=.09, sill='trim:clay'), look=roof('r:concrete_tile:umber', 'trim:cream', 'pan', roundridge=True), door=leaf('door_wood_brown', 'door_modern1', frame='trim:white', side=.35))


def oceania():
    b = dict(chimney=0, accent='none', attic=False)
    return [
        ('brick_a', C, D, OZ_BRICK, dict(b, floors=1, roof='hip', pitch=24, eave=.6, entry=1, bays=4, garage=5.2, garageroof='shed', garagepitch=9, porch='gabled', front=('wide', 'std')), 3),
        ('brick_b', 'bungalow', H_, put(OZ_BRICK, wall='w:brick_silicate', look=dict(roof='r:membrane:graphite', profile='sheet', trim='trim:anthracite')), dict(pitch=22, eave=.5, garage=5.4, chimney=0), 6),
        ('brick_c', C, A, put(OZ_BRICK, wall='w:brick_yellow'), dict(b, floors=1, roof='hip', pitch=25, eave=.6, entry=1, bays=4, porch='slab', front=('wide', 'std')), 9),
        ('queens_a', C, A, put(OZ, plinth_h=1.1, plinth='trim:wood_white', porch='trim:deck'), dict(b, floors=1, roof='hip', pitch=28, eave=.4, entry=2, bays=4, porch='veranda', verandatop=2.95, porchd=2.3, front=('french', 'std')), 12),
        ('weather_a', C, B, OZ, dict(b, floors=1, pitch=30, eave=.4, verge=.3, entry=1, bays=3, porch='veranda', verandatop=2.95, chimney=1, chimneyat='end'), 15),
        ('weather_b', C, E, put(OZ, wall='w:siding_clapboard:sky', look=dict(roof='r:membrane:red', trim='trim:white')), dict(b, floors=1, pitch=28, eave=.4, verge=.3, entry=2, bays=5, porch='veranda', verandatop=2.95), 18),
        ('kiwi_a', C, F, put(OZ, wall='w:siding_clapboard:white', look=dict(roof='r:membrane:green')), dict(b, floors=1, roof='hip', pitch=28, eave=.4, entry=0, bays=2, porch='gabled'), 21),
        ('fibro_a', C, G, put(OZ, wall='w:siding_clapboard:mint'), dict(b, floors=1, pitch=20, eave=.5, verge=.35, entry=1, bays=4, porch='gabled'), 24),
        ('fibro_b', C, I, put(OZ, wall='w:siding_clapboard:sand'), dict(b, floors=1, pitch=22, eave=.45, verge=.35, entry=0, bays=2, porch='gabled'), 27),
        ('modern_a', 'cube', D, put(UA_CUBE, wall='w:plaster_smooth:white', accent='w:boards_vertical:silver'), dict(upper=.62, garage=5.2), 30),
        ('modern_b', 'barn', E, put(UA_BARN, wall='w:corrugated:graphite', accent='w:boards_vertical:oak'), dict(entry=2, pitch=26, knee=.3), 33),
        ('estate_a', 'bungalow', K_, OZ_BRICK, dict(pitch=24, eave=.6, garage=5.8, chimney=0), 36),
        ('estate_b', 'bungalow', M_, put(OZ_BRICK, wall='w:brick_silicate', look=dict(roof='r:membrane:graphite', profile='sheet', trim='trim:anthracite')), dict(pitch=22, eave=.5, garage=5.8, chimney=0), 39),
    ]


REGIONS = {'central': central, 'dach': dach, 'france': france, 'lowlands': lowlands, 'alpine': alpine, 'british': british, 'nordic': nordic,
           'mediterranean': mediterranean, 'usa': usa, 'southwest': southwest, 'latin': latin, 'japan': japan, 'china': china,
           'southasia': south_asia, 'seasia': southeast_asia, 'arid': middle_east, 'africa': africa, 'oceania': oceania}
