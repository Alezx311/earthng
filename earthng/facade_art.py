"""Windows, doors, balconies and facade fittings from the picture library, an atlas a region.

  python earthng/facade_art.py --sheet out/lib140/facade   # the chosen takes of every atlas, to look at
  python earthng/facade_art.py --lua                       # choose anew: facade_takes.json, facade_lib.lua

The building kit (kit.lua) draws a flat's window from one of two fal-made atlases (kit_art.py):
some sixty cells for the whole world, so every `w_sov3` of a street is the same window with the
same curtain, and Britain, the Mediterranean and America borrow each other's. The library
(earthng/assetlab, data/library2d/raw, kept out of Git) has each subject photographed many times:
other curtains, another age, other dirt. Here the usable takes are chosen, cut from their magenta
and packed an atlas a regional look, in rows of a fixed height:

  kit_lib_<atlas>.color       the takes
  kit_lib_<atlas>_o.data      their outlines (a railing, a dish, open shutters are cut; a window in
                              its reveal is a whole rectangle)
  kit_lib_<atlas>_r.data      roughness and
  kit_lib_<atlas>_m.data      metal, from the panes found as kit_art.cell_maps finds them: the glass
                              mirrors the sky
  kit_lit_<atlas>.color       the same subjects after dark, lit from inside (class window_night):
                              the generator lays one over a share of a block's panes by night

and facade_lib.lua says, per atlas, the takes of every cell name the kit draws (the kit's own names
where the library's subject is the kit's cell, new names for the subjects the kit lacked), each
as a kit cell {u0, v0, u1, v1, metres wide, metres high, atlas}. kit.lua takes one of a cell's
takes by the building's hash, the floor and the place along the wall.

A take is used when its picture has the magenta to its rim (some came with a white border), the
object is whole, alone, not painted the background's colour, and of its subject's usual proportions
(judge). What was chosen is written to facade_takes.json, so a planet build repeats it without
choosing again. A planet built where the library is absent has no atlas, and the kit keeps its own.

An atlas comes in volumes (library2d.py): kit_lib_eeu, kit_lib_eeu_2 ..., each with takes of every
subject of the look that the others do not have. A quarter of a town draws from one of them
(kit.lua M.facadeOf), so the next quarter has other windows, doors and balconies.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

import library2d

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = library2d.raw()
LUA = ROOT / 'mod/lua/ge/extensions/e2r/facade_lib.lua'
CHOSEN = HERE / 'facade_takes.json'         # what build() packs: written by --lua
VERSION = '2'                               # change whenever a take, its place or a map changes
JUDGE = '2'                                 # change whenever judge() or night_judge() would say something else
VOLUMES = 5                                 # of an atlas at most; as many as its takes fill
SIZE, GUTTER = 4096, 8
SMALL, MASK = 2048, 1024                    # the outlines; roughness and metal (a pane is a soft shape)
LIT = 2048                                  # the night atlas: a glow needs no more
REF = 128
# rows of cells, px tall, down the atlas: windows and doors; balconies; fittings
ROWS = (352,) * 8 + (256,) * 2 + (176,) * 4
ROW_OF = {'window': 352, 'door': 352, 'balcony': 256, 'detail': 176}
# balconies photographed a storey tall, or two: their railing would be lost in a low row
TALL = ('usa_fire', 'med_awning', 'sov_clutter', 'sov_open', 'sov_glazed_front', 'sov_glazed_pvc')
WIDEST = {'window': 640, 'door': 352, 'balcony': 600, 'detail': 300}
# how many takes of a subject a volume has at most, and the least share of its picture an object fills
TAKES = {'window': 8, 'door': 5, 'balcony': 5, 'detail': 3}
LEAST = {'window': .1, 'door': .1, 'balcony': .05, 'detail': .012}
# the atlases, the seventh number of their cells (0..3 are the kit's two and the houses' two) and the
# library's regions each holds; `modern` and `any` subjects go into every one
ATLASES = {'eeu': 4, 'ceu': 5, 'brit': 6, 'med': 7, 'usa': 8}
MEMBERS = {'eeu': ('eeu',), 'ceu': ('ceu', 'nordic'), 'brit': ('brit',), 'med': ('med', 'swahili'), 'usa': ('usa',)}
EVERYWHERE = ('modern', 'any')
# the look of a block of countries (generator.lua BLD.spec), and the atlas a look is in
BLOCKS = {'postsoviet': 'eeu', 'central': 'ceu', 'western': 'ceu', 'nordic': 'nordic', 'british': 'brit', 'oceania': 'brit',
          'mediterranean': 'med', 'latin': 'med', 'middle-east': 'med', 'africa': 'swahili', 'north-america': 'usa'}
ELSE = 'ceu'
LOOKS = {'eeu': 'eeu', 'ceu': 'ceu', 'nordic': 'ceu', 'brit': 'brit', 'med': 'med', 'swahili': 'med', 'usa': 'usa'}

# subject: (cell, metres high, mode). Modes: 'rect' a whole rectangle that stands in a reveal (its
# sill's overhang and a hood are trimmed, an arch's corners take the frame's colour); 'proud' cut by
# its outline and laid on the wall at its own size (open shutters, a carved surround); 'card' cut
# by its outline (fittings, balconies).
SUBJECTS = {
    'window': {
        'sov3': ('w_sov3', 1.5, 'rect'), 'pvc2': ('w_pvc_blinds', 1.5, 'rect'), 'pvc_brown': ('w_pvc_brown', 1.5, 'rect'),
        'panel3': ('w_panel3', 1.5, 'rect'), 'pvc3': ('w_pvc3', 1.5, 'rect'), 'stalin6': ('w_stalin6', 1.9, 'rect'),
        'prewar_arch': ('w_arch', 2.0, 'rect'), 'kitchen': ('w_kitchen', 1.2, 'rect'), 'stair': ('w_stair', 1.4, 'rect'),
        'grille': ('w_grille', 1.5, 'rect'), 'wood_blue': ('w_wood_blue', 1.5, 'rect'),
        'village_carved': ('w_village_carved', 1.7, 'proud'), 'village_shutter': ('w_village_shutter', 1.3, 'proud'),
        'dacha': ('w_dacha', 1.3, 'rect'),
        'anthracite': ('w_dark', 1.6, 'rect'), 'full_height': ('w_full', 2.3, 'rect'),
        'square_fixed': ('w_square_fixed', 1.3, 'rect'), 'modern3': ('w_modern3', 1.5, 'rect'), 'office': ('w_office', 1.7, 'rect'),
        'ceu_cross': ('w_ceu_cross', 1.5, 'rect'), 'ceu_roller': ('w_german', 1.6, 'rect'), 'ceu_kasten': ('w_ceu_kasten', 2.0, 'rect'),
        'ceu_flowerbox': ('w_ceu_flowerbox', 1.4, 'proud'), 'ceu_french': ('w_shutters', 2.2, 'proud'),
        'ceu_haussmann': ('w_paris', 2.2, 'rect'), 'ceu_dutch': ('w_ceu_dutch', 1.9, 'rect'), 'ceu_tilt': ('w_upvc', 1.4, 'rect'),
        'ceu_timber': ('w_ceu_timber', 1.1, 'rect'),
        'nordic_red': ('w_nordic_red', 1.5, 'rect'), 'nordic_modern': ('w_nordic_modern', 1.4, 'rect'),
        'brit_sash6': ('w_sash66', 1.8, 'rect'), 'brit_sash1': ('w_sash22', 1.9, 'rect'), 'brit_georgian': ('w_brit_georgian', 2.0, 'rect'),
        'brit_upvc': ('w_upvc', 1.4, 'rect'), 'brit_cottage': ('w_cottage', 1.3, 'rect'), 'brit_council': ('w_brit_council', 1.4, 'rect'),
        'brit_bay': ('w_brit_bay', 2.3, 'proud'),
        'med_green': ('m_shut_green', 2.0, 'proud'), 'med_closed': ('m_shut_brown', 1.9, 'rect'), 'med_greek': ('m_small', 1.0, 'proud'),
        'med_rejas': ('w_med_rejas', 1.6, 'rect'), 'med_tapparella': ('m_blind', 1.7, 'rect'), 'med_stone': ('w_med_stone', 1.7, 'rect'),
        'med_slider': ('w_med_slider', 1.3, 'rect'),
        'usa_hung': ('w_hung', 1.6, 'proud'), 'usa_tenement': ('w_usa_tenement', 1.8, 'rect'), 'usa_picture': ('w_usa_picture', 1.5, 'rect'),
        'usa_ac': ('w_usa_ac', 1.9, 'rect'), 'usa_loft': ('w_usa_loft', 2.0, 'rect'), 'usa_slider': ('w_usa_slider', 1.2, 'rect'),
        'usa_craftsman': ('w_usa_craftsman', 1.5, 'rect'),
        'swahili_carved': ('w_swahili_carved', 1.7, 'proud'), 'swahili_louvre': ('w_swahili_louvre', 1.3, 'rect'),
        'swahili_shutter': ('w_swahili_shutter', 1.5, 'proud'),
    },
    'door': {
        'flats_steel': ('d_steel_grey', 2.1, 'rect'), 'flats_brown': ('d_steel_brown', 2.1, 'rect'), 'flats_old': ('d_flats_old', 2.4, 'rect'),
        'flats_modern': ('d_glass', 2.3, 'rect'), 'house_wood': ('d_house_wood', 2.0, 'rect'), 'house_steel': ('d_house_steel', 2.05, 'rect'),
        'prewar_double': ('d_old_double', 2.9, 'rect'), 'cellar': ('d_basement', 1.6, 'rect'), 'service': ('d_service', 2.1, 'rect'),
        'shop_glass': ('d_shop', 2.1, 'rect'), 'shop_wood': ('d_shop_green', 2.2, 'rect'), 'ceu_town': ('d_ceu_town', 2.3, 'rect'),
        'ceu_french': ('d_french', 2.6, 'rect'), 'ceu_dutch': ('d_ceu_dutch', 2.5, 'rect'), 'ceu_modern': ('d_modern', 2.1, 'rect'),
        'nordic': ('d_nordic', 2.1, 'rect'), 'brit_terrace': ('d_uk_red', 2.6, 'rect'), 'brit_upvc': ('d_brit_upvc', 2.1, 'rect'),
        'brit_cottage': ('d_brit_cottage', 2.0, 'rect'), 'brit_pub': ('d_brit_pub', 2.3, 'rect'), 'med_wood': ('md_brown', 2.6, 'rect'),
        'med_blue': ('md_blue', 2.2, 'rect'), 'med_portal': ('md_portal', 3.0, 'rect'), 'med_metal': ('md_metal', 2.1, 'rect'),
        'usa_panel': ('d_us_white', 2.1, 'rect'), 'usa_brownstone': ('d_brownstone', 2.8, 'rect'),
        'usa_craftsman': ('d_usa_craftsman', 2.1, 'rect'), 'usa_steel': ('d_usa_steel', 2.1, 'rect'),
        'swahili_carved': ('d_swahili_carved', 2.6, 'rect'), 'swahili_plain': ('d_swahili_plain', 2.3, 'rect'),
    },
    # whole balconies seen from the street: a slab on its brackets and a railing or a parapet
    'balcony': {
        'prewar_iron': ('b_prewar_iron', 1.25, 'card'), 'stalin': ('b_stalin', 1.3, 'card'), 'french': ('b_french', 1.35, 'card'),
        'german': ('b_german', 1.3, 'card'), 'alpine': ('b_alpine', 1.35, 'card'), 'med_iron': ('b_med_iron', 1.4, 'card'),
        'modern_glass': ('b_modern_glass', 1.25, 'card'), 'modern_slats': ('b_modern_slats', 1.25, 'card'),
        'usa_porch': ('b_usa_porch', 1.3, 'card'), 'swahili': ('b_swahili', 1.6, 'card'),
        # an iron balcony behind its green awning; a flight of a fire escape with the landings at its ends
        'med_awning': ('b_med_awning', 2.2, 'card'), 'usa_fire': ('b_usa_fire', 4.9, 'card'),
        # what the flats have made of a block's balconies: the glazing over a parapet (wood, aluminium),
        # and fronts a storey tall: boarded and glazed, white plastic, the washing and the bicycle, open
        'sov_glazed_wood': ('g_sov_wood', 1.6, 'rect'), 'loggia_glazed': ('g_loggia', 1.6, 'rect'),
        'sov_glazed_front': ('b_sov_glazed', 2.7, 'rect'), 'sov_glazed_pvc': ('b_sov_pvc', 2.7, 'rect'),
        'sov_clutter': ('b_sov_clutter', 2.7, 'rect'), 'sov_open': ('b_sov_open', 2.7, 'rect'),
    },
    'detail': {
        'ac_unit': ('x_ac_white', .55, 'rect'), 'ac_old': ('x_ac_old', .55, 'rect'), 'dish': ('x_dish', .75, 'card'),
        'meter_gas': ('x_meter_gas', .6, 'card'), 'meter_electric': ('x_meter', .7, 'rect'), 'mailboxes': ('x_mail', .6, 'rect'),
        'intercom': ('x_intercom', .3, 'rect'), 'lamp_wall': ('x_lamp', .55, 'card'), 'lamp_bulkhead': ('x_bulkhead', .26, 'card'),
        'vent': ('x_vent', .3, 'rect'), 'vent_cellar': ('x_grate', .3, 'rect'), 'downpipe': ('x_downpipe', 3.0, 'card'),
        'downpipe_old': ('x_downpipe_old', 3.0, 'card'), 'cctv': ('x_cctv', .25, 'card'), 'hydrant_plate': ('x_hydrant', .7, 'rect'),
        'junction': ('x_junction', .4, 'card'), 'gas_pipe': ('x_gas_pipe', .4, 'card'),
        'flowerbox': ('x_flowerbox', .38, 'card'), 'canopy_poly': ('x_canopy_poly', .55, 'card'),
        'plaque': ('x_plaque', .5, 'rect'), 'number_plate': ('x_number', .2, 'rect'), 'water_tap': ('x_tap', .5, 'card'),
    },
}
# subjects of another region lent to an atlas: the kit's cells a style of that look draws anyway
LENT = {'eeu': {'window': ('ceu_kasten',)}}
# subjects made of another's pictures: the takes of `sov_glazed_wood` that show the boarded parapet
# too are fronts a storey tall
PART = {'sov_glazed_front': ('sov_glazed_wood', (5, 6, 7, 9, 11, 14, 16, 20, 21))}
# pictures of a whole block's front, of which a balcony is one square: per take the edges of its
# storeys down the picture and of its bays across it (shares of 1000)
SQUARES = {'sov_glazed_pvc': {
    6: ((406, 629, 844), ((148, 363), (683, 856))),
    7: ((205, 381, 589, 802), ((148, 317), (317, 494), (498, 669), (669, 842))),
    10: ((183, 406, 626, 844), ((115, 327), (675, 887))),
    15: ((158, 403, 644, 884), ((173, 354), (625, 821))),
    18: ((208, 411, 624, 824), ((154, 367), (631, 846))),
    19: ((203, 436, 658, 879), ((138, 356), (650, 863))),
    21: ((171, 374), ((160, 385), (610, 840))),
}}
# a kit cell with no subject of its own takes another's takes in an atlas, so that a building
# draws from one atlas: the cell = the cell whose takes it shares
ALIAS = {
    'eeu': {'w_pvc_cat': 'w_pvc_blinds', 'w_laundry': 'w_pvc_blinds', 'w_stalin2': 'w_ceu_kasten', 'd_wood_brown': 'd_house_wood'},
    'ceu': {'w_pvc_blinds': 'w_upvc', 'w_pvc_cat': 'w_upvc', 'w_cottage': 'w_ceu_timber', 'd_wood_brown': 'd_ceu_town'},
    'brit': {'w_pvc_blinds': 'w_upvc', 'w_pvc_cat': 'w_upvc', 'd_uk_black': 'd_uk_red', 'd_modern': 'd_brit_upvc',
             'd_wood_brown': 'd_brit_cottage'},
    'med': {'w_pvc_blinds': 'w_med_slider', 'w_pvc_cat': 'w_med_slider', 'm_shut_turq': 'm_shut_green', 'm_balc_rail': 'm_shut_green',
            'm_arch': 'w_med_stone', 'm_modern': 'm_blind', 'md_green': 'md_brown', 'md_brown2': 'md_brown', 'md_white': 'md_metal',
            'md_modern': 'd_glass', 'md_red': 'md_blue'},
    'usa': {'w_pvc_blinds': 'w_usa_slider', 'w_pvc_cat': 'w_usa_slider', 'w_sash22': 'w_usa_tenement', 'w_upvc': 'w_usa_slider',
            'd_modern': 'd_usa_craftsman', 'd_wood_brown': 'd_usa_craftsman'},
}
BLEED = ('gas_pipe',)                       # a run of pipe crosses its picture from side to side
BLEED_Y = ('downpipe', 'downpipe_old')      # and a section of drainpipe from top to bottom
# the background shows through these (bars, a lantern's glass, brackets): it goes wherever it is
OPEN = ('lamp_wall', 'junction', 'water_tap', 'cctv', 'canopy_poly', 'meter_gas')
# the model left these windows' panes the background's colour: they are painted as dark glass
PANES = ('med_rejas', 'swahili_carved', 'loggia_glazed')
PINK = {'flowerbox': .2, 'ceu_flowerbox': .12}      # pink geraniums are no background
# balconies whose background shows between their bars; the others are boxes and stand whole
RAILED = ('prewar_iron', 'stalin', 'french', 'german', 'alpine', 'med_iron', 'modern_glass', 'modern_slats', 'usa_porch', 'swahili',
          'med_awning', 'usa_fire')
GLAZED = ('sov_glazed_wood', 'loggia_glazed', 'sov_glazed_front', 'sov_glazed_pvc')     # their panes mirror the sky
GLASS_DOORS = ('flats_modern', 'shop_glass', 'shop_wood', 'usa_brownstone', 'brit_pub')
# file stems a look at the sheet threw out: two storeys or a house's front for a balcony, half a fire
# escape or one with the windows behind it, the background showing in a niche
REJECT = {f'balcony-{k}-{n:02d}' for k, numbers in {
    'sov_open': (5, 8, 18, 22), 'usa_fire': (0, 3, 7, 8, 11, 16, 17, 18, 22), 'sov_clutter': (1, 3, 10, 14, 17, 18, 21),
    'loggia_glazed': (6, 19)}.items() for n in numbers}


def ready():
    return (SOURCE / 'window').is_dir() and CHOSEN.exists()


def chosen():
    return json.loads(CHOSEN.read_text(encoding='utf8')) if CHOSEN.exists() else {}


def kinds():
    """The atlases that have takes (facade_takes.json), as material kinds."""
    return tuple(f'kit_lib_{a}' for a in chosen().get('atlases', {})) if ready() else ()


def lit_kinds():
    return tuple(f'kit_lit_{a}' for a, v in chosen().get('atlases', {}).items() if v.get('lit')) if ready() else ()


def cut(path, open_=False, panes=False):
    """(RGB array, opacity 0..255, the object's box x0, y0, x1, y1, share of it in the background's
    colour, how large the second piece is beside the first, the panes filled) of an object
    photographed on flat magenta, or None where the picture's rim is not that background (a white
    border round it). Only the background joined to the rim goes, so a pane of its colour stays; a
    shadow under a sill is the background darker and goes with it. Small pieces apart from the
    object stay (a shutter off its frame, a pot), a second object of its size is told by the
    number. open_: the background seen through the object goes too (a railing's bars, a lantern).
    panes: the background enclosed in the object is its glass, left unpainted, and is painted dark
    (kit_art.GLASS_FILL)."""
    import cv2
    bgr = cv2.imread(str(path))
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(int)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    edge = np.concatenate([hsv[:12].reshape(-1, 3), hsv[-12:].reshape(-1, 3), hsv[:, :12].reshape(-1, 3),
                           hsv[:, -12:].reshape(-1, 3)])
    bh, bs = np.median(edge[:, 0]), np.median(edge[:, 1])
    if bs < 70 or not 135 <= bh <= 178:
        return None
    like = ((np.abs((h - bh + 90) % 180 - 90) < 14) & (s > .4 * bs) & (v > 50)).astype(np.uint8)
    if open_:
        # (22.12) A thin dark bar before the background has taken its hue: what is told from a soft
        # shadow by being much darker than the wall a few pixels to either side of it
        wall = cv2.morphologyEx(v.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((19, 19), np.uint8)).astype(int)
        like[(v < .7 * wall) & (like > 0)] = 0
    count, labels = cv2.connectedComponents(like, connectivity=4)
    rim = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    back = (like > 0) if open_ else np.isin(labels, rim[rim > 0]) & (like > 0)
    solid = (~back).astype(np.uint8)
    if open_:
        # (opening and eroding by 3 px took the bars too: a wrought-iron balcony stood as a slab with
        # its two end posts.) Only specks go, and the background's glow on what is left: red and
        # blue that are both over the green
        speck = cv2.connectedComponentsWithStats(solid, connectivity=8)
        solid = np.isin(speck[1], 1 + np.where(speck[2][1:, cv2.CC_STAT_AREA] >= 24)[0]).astype(np.uint8)
        near = (cv2.dilate(back.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2) > 0) | (np.abs((h - bh + 90) % 180 - 90) < 12)
        spill = np.clip(np.minimum(bgr[..., 2], bgr[..., 0]).astype(int) - bgr[..., 1], 0, 255) * near
        bgr = np.dstack([bgr[..., 0] - spill, bgr[..., 1], bgr[..., 2] - spill]).clip(0, 255).astype(np.uint8)
    else:
        solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if count < 2:
        return None
    areas = stats[1:, cv2.CC_STAT_AREA]
    first = 1 + int(np.argmax(areas))
    second = float(np.sort(areas)[-2] / areas[first - 1]) if count > 2 else 0.
    keep = [k + 1 for k, a in enumerate(areas) if a >= .02 * areas[first - 1]]
    solid = np.isin(labels, keep).astype(np.uint8)
    inside = float((like > 0)[labels == first].mean())
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    filled = np.zeros(solid.shape, bool)
    if panes:
        # the glass and what it has bled into, a little wider than the background's own test
        filled = cv2.dilate(((like > 0) & (solid > 0)).astype(np.uint8), np.ones((3, 3), np.uint8), iterations=2) > 0
        filled &= solid > 0
        ys = np.where(filled.any(axis=1))[0]
        if len(ys):
            ramp = np.interp(np.arange(solid.shape[0]), [ys[0], ys[-1] + 1], [1.15, .8])[:, None, None]
            rgb = np.where(filled[..., None], np.clip(np.array([58., 66, 76])[None, None, :] * ramp, 0, 255), rgb).astype(np.uint8)
    if not open_:
        solid = cv2.erode(solid, np.ones((3, 3), np.uint8), iterations=2)
    alpha = cv2.GaussianBlur(solid * 255, (0, 0), .7 if open_ else 1.0)
    # (a crack of the wall running out from a balcony is not the balcony: a line or a column with a
    # few pixels of the object is outside its box)
    least = 6 if open_ else 1
    ys, xs = np.where((alpha > 16).sum(axis=1) >= least)[0], np.where((alpha > 16).sum(axis=0) >= least)[0]
    if not len(ys) or not len(xs):
        return None
    return (rgb, alpha, (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1), inside, second, filled)


def flags(cls, key):
    """(open, panes) of a subject for cut()."""
    return cls == 'balcony' and key in RAILED or key in OPEN, key in PANES


def core(alpha, box):
    """The rectangle of an object that is a frame: the columns and rows at least a quarter as full
    as the fullest, so a sill's overhang, a hood and the brackets under a unit fall away."""
    x0, y0, x1, y1 = box
    m = alpha[y0:y1, x0:x1] > 128
    cols, rows = m.mean(axis=0), m.mean(axis=1)
    xs, ys = np.where(cols >= .25 * cols.max())[0], np.where(rows >= .25 * rows.max())[0]
    return x0 + int(xs[0]), y0 + int(ys[0]), x0 + int(xs[-1]) + 1, y0 + int(ys[-1]) + 1


def judge(path, cls, key):
    """A usable take of a library picture: its file, the box cut from it and its proportions; or None."""
    path = Path(path)
    if path.stem in REJECT:
        return None
    open_, panes = flags(cls, key)
    got = cut(path, open_, panes)
    if got is None:
        return None
    rgb, alpha, box, inside, second, _ = got
    H, W = alpha.shape
    x0, y0, x1, y1 = box
    mode = SUBJECTS[cls][key][2]
    if (not open_ and inside >= (.4 if panes else PINK.get(key, .06))) or second > .35:
        return None                                 # painted the background's colour; two objects
    if (x1 - x0) * (y1 - y0) < LEAST[cls] * W * H:
        return None
    if (key not in BLEED_Y and (y0 < 3 or y1 > H - 3)) or (key not in BLEED and (x0 < 3 or x1 > W - 3)):
        return None                                 # not whole in its picture
    if mode == 'rect':
        box = core(alpha, box)
        x0, y0, x1, y1 = box
        if (alpha[y0:y1, x0:x1] > 128).mean() < .8:
            return None                             # no rectangle: its corners would be most of it
    return {'file': f'{cls}/{path.name}', 'box': list(box), 'aspect': (x1 - x0) / (y1 - y0), 'k': int(path.stem.rsplit('-', 1)[1])}


def subjects(atlas):
    """[(class, subject)] of an atlas: its regions' own, the lent ones, then the ones that go everywhere."""
    import sys
    sys.path.insert(0, str(HERE / 'assetlab'))
    import spec
    out = []
    for cls, table in SUBJECTS.items():
        region = {s['key']: s['region'] for s in spec.CLASSES[cls]['subjects']}
        own = [k for k in table if region.get(k) in MEMBERS[atlas] or k in LENT.get(atlas, {}).get(cls, ())]
        out += [(cls, k) for k in own] + [(cls, k) for k in table if region.get(k) in EVERYWHERE]
    return out


def pictures(cls, key):
    """The library's pictures of a subject, in the order of their numbers."""
    base, only = PART.get(key, (key, None))
    others = {n for a, (b, numbers) in PART.items() if b == key for n in numbers}
    out = []
    for p in sorted((SOURCE / cls).glob(f'{cls}-{base}-[0-9]*.png')):
        n = int(p.stem.rsplit('-', 1)[1])
        if n not in others and (only is None or n in only):
            out.append(p)
    return out


def squares(cls, key):
    """The takes of a subject cut from pictures of a whole front (SQUARES)."""
    out = []
    for n, (storeys, bays) in SQUARES[key].items():
        path = SOURCE / cls / f'{cls}-{key}-{n:02d}.png'
        if not path.exists():
            continue
        W, H = Image.open(path).size
        for y0, y1 in zip(storeys, storeys[1:]):
            for x0, x1 in bays:
                box = [round(x0 * W / 1000), round(y0 * H / 1000), round(x1 * W / 1000), round(y1 * H / 1000)]
                out.append({'file': f'{cls}/{path.name}', 'box': box, 'aspect': (box[2] - box[0]) / (box[3] - box[1]), 'k': n})
    # (a front's squares apart, so that a volume does not have one front's alone)
    return out[::3] + out[1::3] + out[2::3]


# how far from its subject's usual proportions a take may be: a balcony's glazing and front are drawn
# to the bay they stand in
AWAY = {'sov_glazed_wood': .4, 'loggia_glazed': .4, 'sov_glazed_front': .4, 'sov_glazed_pvc': .4, 'sov_clutter': .4, 'sov_open': .4,
        'usa_fire': .25, 'med_awning': .25}


def usual(found, key=None):
    """The takes of the proportions most of them have."""
    if not found:
        return []
    mid = float(np.median([t['aspect'] for t in found]))
    return [t for t in found if abs(t['aspect'] / mid - 1) <= AWAY.get(key, .15)]


def takes(wanted):
    """{(class, subject): its usable takes in the order of their numbers}."""
    jobs = [(str(p), cls, key) for cls, key in wanted if key not in SQUARES for p in pictures(cls, key)]
    said = library2d.judged('facade', JUDGE + '-' + str(len(REJECT)), judge, jobs)
    out = {(cls, key): [] for cls, key in wanted}
    for (path, cls, key), t in zip(jobs, said):
        if t:
            out[cls, key].append(t)
    return {ck: squares(*ck) if ck[1] in SQUARES else usual(found, ck[1]) for ck, found in out.items()}


def size_of(t, cls, key):
    """(the row's height, px wide, px tall) of a take in an atlas: at its own proportions."""
    tall = ROW_OF[cls]
    if key in TALL or (cls == 'detail' and t['aspect'] < .45):
        tall = ROW_OF['window']                 # tall things in the rows of windows
    h = tall - GUTTER                           # a gutter between the rows too
    w = max(8, round(h * t['aspect']))
    if w > WIDEST[cls]:
        w, h = WIDEST[cls], max(8, round(WIDEST[cls] / t['aspect']))
    return tall, w, h


def choose(emit=None):
    """{atlas: {cell: {...}}}, an atlas a volume of a look: every volume has a first take of every
    subject of the look, then second and third ones while its rows have room. As many volumes as
    the usable takes fill (VOLUMES at most)."""
    wanted = sorted({ck for look in ATLASES for ck in subjects(look)})
    cache = takes(wanted)
    out = {}
    for look in ATLASES:
        subs = [ck for ck in subjects(look) if cache[ck]]
        # the rows of windows are what fills first
        full = sum(size_of(t, *ck)[1] + GUTTER for ck in subs for t in cache[ck] if size_of(t, *ck)[0] == ROW_OF['window'])
        volumes = max(1, min(VOLUMES, round(full / (SIZE * ROWS.count(ROW_OF['window'])))))
        used = 0
        for volume in range(volumes):
            rows, cells = [0] * len(ROWS), {}
            dealt = {ck: library2d.spread(cache[ck], volumes)[volume] for ck in subs}
            for n in range(max(TAKES.values())):
                for cls, key in subs:
                    found = dealt[cls, key]
                    if n >= TAKES[cls] or n >= len(found):
                        continue
                    cell, metres, mode = SUBJECTS[cls][key]
                    t = found[n]
                    tall, w, h = size_of(t, cls, key)
                    row = next((r for r in range(len(ROWS)) if ROWS[r] == tall and rows[r] + w + GUTTER <= SIZE), None)
                    if row is None:
                        if n == 0:
                            raise ValueError(f'{look} volume {volume + 1}: no room for a first take of {key}')
                        continue
                    at = [rows[row] + GUTTER // 2, sum(ROWS[:row]) + GUTTER // 2]
                    rows[row] += w + GUTTER
                    mid = float(np.median([f['aspect'] for f in cache[cls, key]]))
                    c = cells.setdefault(cell, {'class': cls, 'subject': key, 'mode': mode, 'h': metres,
                                                'w': round(metres * mid, 3), 'takes': []})
                    c['takes'].append({'file': t['file'], 'box': t['box'], 'at': at, 'px': [w, h]})
                    used += 1
            name = library2d.kind(look, volume + 1)
            out[name] = {'look': look, 'cells': cells,
                         'alias': {a: b for a, b in ALIAS.get(look, {}).items() if b in cells and a not in cells}}
            if emit:
                count = {cls: sum(len(c['takes']) for c in cells.values() if c['class'] == cls) for cls in SUBJECTS}
                emit(f"{name}: {len(cells)} cells, " + ', '.join(f'{n} {cls}' for cls, n in count.items())
                     + f"; rows filled {', '.join(str(round(100 * r / SIZE)) for r in rows)} %")
        if emit:
            emit(f'{look}: {volumes} volumes, {used} of {sum(len(cache[ck]) for ck in subs)} usable takes')
    return out


def choose_lit(atlases, emit=None):
    """The night takes of the cells of the chosen windows: their places in the atlas of lit windows,
    kit_lit_<atlas>, in rows of a fixed height. A subject with no usable night take has none: its
    panes stay dark."""
    tall, gutter = 176, 6
    wanted = sorted({c['subject'] for data in atlases.values() for c in data['cells'].values() if c['class'] == 'window'})
    jobs = [(str(p), key) for key in wanted for p in sorted((SOURCE / 'window_night').glob(f'window_night-{key}-[0-9]*.png'))]
    found = {key: [] for key in wanted}
    for (path, key), t in zip(jobs, library2d.judged('facade-night', JUDGE, night_judge, jobs)):
        if t:
            found[key].append(t)
    cache = {key: usual(v) for key, v in found.items()}
    volumes = {}
    for name, data in atlases.items():
        volumes.setdefault(data['look'], []).append(name)
    for name, data in atlases.items():
        own = volumes[data['look']]
        rows, lit = [0] * (LIT // tall), {}
        subs = [(cell, c['subject']) for cell, c in data['cells'].items() if c['class'] == 'window']
        dealt = {key: library2d.spread(cache[key], len(own))[own.index(name)] for _, key in subs}
        for n in range(4):
            for cell, key in subs:
                if n >= len(dealt[key]):
                    continue
                t = dealt[key][n]
                w = min(360, max(8, round((tall - gutter) * t['aspect'])))
                row = next((r for r in range(len(rows)) if rows[r] + w + gutter <= LIT), None)
                if row is None:
                    continue
                lit.setdefault(cell, []).append({'file': t['file'], 'box': t['box'], 'at': [rows[row] + gutter // 2, row * tall + gutter // 2],
                                                 'px': [w, tall - gutter]})
                rows[row] += w + gutter
        data['lit'] = lit
        if emit:
            emit(f'{name}: {sum(len(v) for v in lit.values())} lit windows of {len(lit)} cells')
    return atlases


def night_judge(path, key):
    """A usable night take of a window: the pane's box alone, found as the lit part of the cut
    object (the frame is dim after dark, and the day take's frame stays under the glow); or None."""
    path = Path(path)
    got = cut(path)
    if got is None:
        return None
    rgb, alpha, box, inside, second, _ = got
    H, W = alpha.shape
    x0, y0, x1, y1 = box
    if inside >= .06 or second > .35 or (x1 - x0) * (y1 - y0) < LEAST['window'] * W * H:
        return None
    if x0 < 3 or y0 < 3 or x1 > W - 3 or y1 > H - 3:
        return None
    if SUBJECTS['window'][key][2] == 'rect':
        x0, y0, x1, y1 = core(alpha, box)
    lum = rgb[y0:y1, x0:x1].astype(float) @ (.299, .587, .114)
    if (lum > 110).mean() < .12:
        return None                                 # a dark room: nothing to light a pane with
    return {'file': f'window_night/{path.name}', 'box': [x0, y0, x1, y1], 'aspect': (x1 - x0) / (y1 - y0)}


def spread(rgb, alpha):
    """The colours pushed out past the outline (shop_art.spread), so the mips, the alpha test's edge
    and the corners of an arch in its rectangle take the object's own colour and not the magenta."""
    import cv2
    rgb = rgb.astype(np.float32)
    alpha = (alpha.astype(np.float32) / 255)[..., None]
    out = rgb * alpha
    weight = alpha.copy()
    for sigma in (2, 6, 18, 54):
        blur = cv2.GaussianBlur(rgb * alpha, (0, 0), sigma)
        w = cv2.GaussianBlur(alpha, (0, 0), sigma)
        w = w[..., None] if w.ndim == 2 else w
        fill = blur / np.maximum(w, 1e-4)
        take = (weight < .999) & (w > .02)
        out = np.where(take, out + fill * (1 - weight), out)
        weight = np.where(take, 1., weight)
    return np.clip(out, 0, 255).astype(np.uint8)


def piece(take, cls, key, source=None):
    """(RGB, opacity, the panes painted in) of a chosen take at its size in the atlas."""
    got = cut((source or SOURCE) / take['file'], *flags(cls, key))
    rgb, alpha, filled = got[0], got[1], got[5]
    x0, y0, x1, y1 = take['box']
    rgb = spread(rgb, alpha)[y0:y1, x0:x1]
    size = tuple(take['px'])
    rgb = np.asarray(Image.fromarray(rgb).resize(size, Image.LANCZOS))
    alpha = np.asarray(Image.fromarray(alpha[y0:y1, x0:x1]).resize(size, Image.LANCZOS))
    filled = np.asarray(Image.fromarray((filled[y0:y1, x0:x1] * 255).astype(np.uint8)).resize(size, Image.BILINEAR)) / 255.
    return rgb, alpha, filled


def panes(cell, cls, subject, mode, rgb, alpha):
    """The glass of a take, 0..1, as the kit finds its own cells' (kit_art.cell_maps): what is far
    from the frame's colour and not pale. Fittings, balconies and most doors have none."""
    import kit_art
    if (cls == 'balcony' and subject not in GLAZED) or cls == 'detail' or (cls == 'door' and subject not in GLASS_DOORS) or subject in ('med_closed',):
        return np.zeros(alpha.shape)
    solid = alpha > 128
    _, mask = kit_art.cell_maps(cell, rgb, ~solid if mode != 'rect' else np.zeros(alpha.shape, bool), glass=True, fill=False)
    if mode != 'rect':
        # open shutters are the rim there: only what is dark is glass
        mask = mask * ((rgb.astype(float) @ (.299, .587, .114)) < 150) * solid
    return mask


def atlas(name, data, source=None):
    """(colour, outlines, roughness, metal) of an atlas from its records (facade_takes.json)."""
    colour = np.zeros((SIZE, SIZE, 3), np.float32)
    weight = np.zeros((SIZE, SIZE), np.uint8)       # where a take's own pixels lie, for the spread
    alpha = np.zeros((SIZE, SIZE), np.uint8)
    glass = np.zeros((SIZE, SIZE), np.float32)
    from concurrent.futures import ThreadPoolExecutor
    jobs = [(cell, c, take) for cell, c in data['cells'].items() for take in c['takes']]
    with ThreadPoolExecutor(6) as pool:
        pieces = list(pool.map(lambda j: piece(j[2], j[1]['class'], j[1]['subject'], source), jobs))
    for (cell, c, take), (rgb, a, filled) in zip(jobs, pieces):
        (x, y), (w, h) = take['at'], take['px']
        colour[y:y + h, x:x + w] = rgb
        glass[y:y + h, x:x + w] = np.maximum(panes(cell, c['class'], c['subject'], c['mode'], rgb, a), filled)
        if c['mode'] == 'rect':
            weight[y:y + h, x:x + w] = 255
            g = GUTTER // 2 - 1                 # whole to its edge and a little past it
            alpha[max(0, y - g):y + h + g, max(0, x - g):x + w + g] = 255
        else:
            weight[y:y + h, x:x + w] = a
            alpha[y:y + h, x:x + w] = a
    colour = spread(colour, weight)
    rough = ((.82 - .72 * glass) * 255).astype(np.uint8)
    small, mask = (SMALL, SMALL), (MASK, MASK)
    return (Image.fromarray(colour), Image.fromarray(alpha).resize(small, Image.LANCZOS).convert('RGB'),
            Image.fromarray(rough).resize(mask, Image.BILINEAR).convert('RGB'),
            Image.fromarray((glass * 255).astype(np.uint8)).resize(mask, Image.BILINEAR).convert('RGB'))


def lit_atlas(data, source=None):
    """The atlas of lit windows of an atlas: each night take's box, black round them."""
    out = np.zeros((LIT, LIT, 3), np.uint8)
    for cell, found in data.get('lit', {}).items():
        for take in found:
            got = cut((source or SOURCE) / take['file'])
            x0, y0, x1, y1 = take['box']
            part = Image.fromarray(got[0][y0:y1, x0:x1]).resize(tuple(take['px']), Image.LANCZOS)
            (x, y), (w, h) = take['at'], take['px']
            out[y:y + h, x:x + w] = np.asarray(part)
    return Image.fromarray(out)


def build(r, source=None):
    """The atlases of facade_takes.json, flipped like the facades so v grows upward. Without the
    library there is no file."""
    if not ready():
        return False
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(write, r, name, data, source) for name, data in chosen()['atlases'].items()]:
            future.result()
    (r / 'kit_lib.version').write_text(VERSION)
    return True


def write(r, name, data, source=None):
    """The maps of one atlas."""
    flip = Image.FLIP_TOP_BOTTOM
    colour, outline, rough, metal = atlas(name, data, source)
    colour.transpose(flip).save(r / f'kit_lib_{name}.color.png', compress_level=1)
    outline.transpose(flip).save(r / f'kit_lib_{name}_o.data.png', compress_level=1)
    rough.transpose(flip).save(r / f'kit_lib_{name}_r.data.png')
    metal.transpose(flip).save(r / f'kit_lib_{name}_m.data.png')
    if data.get('lit'):
        lit_atlas(data, source).transpose(flip).save(r / f'kit_lit_{name}.color.png', compress_level=1)


def lua_text(data=None):
    import fast_style
    data = data if data is not None else chosen()

    def uv(take, size):
        (x, y), (w, h) = take['at'], take['px']
        # half a pixel in from the cell's edge; v0 is the top of the picture as stored (flipped)
        return ((x + .5) / size, 1 - (y + .5) / size, (x + w - .5) / size, 1 - (y + h - .5) / size)

    atlases, volumes = data.get('atlases', {}), {}
    for name, a in atlases.items():
        volumes.setdefault(a.get('look', name), []).append(name)

    def index(name, a):
        look = a.get('look', name)
        return ATLASES[look] + len(ATLASES) * volumes[look].index(name)

    lines = ['-- Generated by earthng/facade_art.py --lua from the picture library; do not edit.',
             '-- The takes of every cell the building kit draws (kit.lua), an atlas a regional look. A take is a',
             '-- kit cell {u0, v0, u1, v1, metres wide, metres high, atlas}: v0 is its top (v grows upward). A',
             '-- list of takes has the cell\'s own size (w, h), `proud` where it is cut by its outline and lies on',
             '-- the wall (open shutters), `card` where it is a fitting or a balcony cut by its outline, and `lit`',
             '-- the boxes {u0, v0, u1, v1} of its night takes in the atlas of lit windows.',
             'return {',
             f'  version = {VERSION},',
             '  -- the look of a block of countries, the atlas a look is in, the material of an atlas by number',
             '  blocks = {' + ', '.join(f"['{b}'] = '{r}'" for b, r in BLOCKS.items()) + '},',
             f"  other = '{ELSE}', looks = {{" + ', '.join(f"{a} = '{b}'" for a, b in LOOKS.items()) + '},',
             '  kinds = {' + ', '.join(f"[{index(a, d)}] = 'kit_lib_{a}'" for a, d in atlases.items()) + '},',
             '  -- the volumes of a look\'s atlas: a quarter of a town draws from one (kit.lua M.facadeOf)',
             '  volumes = {' + ', '.join(f"{look} = {{" + ', '.join(f"'{a}'" for a in names) + '}' for look, names in volumes.items()) + '},',
             '  atlases = {']
    for name, a in atlases.items():
        number = index(name, a)
        lit = f", lit = 'kit_lit_{name}'" if a.get('lit') else ''
        lines.append(f"    {name} = {{kind = 'kit_lib_{name}'{lit}, art = '{fast_style.ART}/real/kit_lib_{name}.color.dds', index = {number},")
        lines.append('      alias = {' + ', '.join(f"{x} = '{y}'" for x, y in sorted(a.get('alias', {}).items())) + '},')
        lines.append('      cells = {')
        for cell, c in sorted(a['cells'].items()):
            rows = []
            for take in c['takes']:
                u0, v0, u1, v1 = uv(take, SIZE)
                w = c['h'] * take['px'][0] / take['px'][1]
                rows.append(f"{{{u0:.5f}, {v0:.5f}, {u1:.5f}, {v1:.5f}, {w:.3g}, {c['h']:g}, {number}}}")
            flags = f"w = {c['w']:g}, h = {c['h']:g}" + (', proud = true' if c['mode'] == 'proud' else '') + (', card = true' if c['mode'] == 'card' else '')
            night = a.get('lit', {}).get(cell)
            if night:
                flags += ', lit = {' + ', '.join('{{{:.5f}, {:.5f}, {:.5f}, {:.5f}}}'.format(*uv(t, LIT)) for t in night) + '}'
            lines.append(f'        {cell} = {{{flags},')
            lines += ['          ' + row + ',' for row in rows]
            lines.append('        },')
        lines.append('      }},')
    lines += ['  },', '}', '']
    return '\n'.join(lines)


def sheet(data, out, source=None):
    """A picture an atlas of the chosen takes on grey with their cells named, to look at."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(library2d.ATLASES) as pool:
        for future in [pool.submit(sheet_of, name, a, out, source) for name, a in data['atlases'].items()]:
            future.result()


def sheet_of(name, a, out, source=None):
    from PIL import ImageDraw
    if True:
        colour, outline, rough, metal = atlas(name, a, source)
        back = Image.new('RGB', (SIZE, SIZE), (70, 110, 150))
        back.paste(colour, (0, 0), outline.convert('L').resize((SIZE, SIZE), Image.BILINEAR).point(lambda v: 255 if v >= REF else 0))
        d = ImageDraw.Draw(back)
        for cell, c in a['cells'].items():
            for take in c['takes']:
                d.text((take['at'][0] + 3, take['at'][1] + take['px'][1] - 12), cell, fill=(255, 255, 0))
        back.resize((SIZE // 2, SIZE // 2), Image.LANCZOS).save(out / f'lib-{name}.jpg', quality=88)
        metal.save(out / f'lib-{name}-glass.jpg', quality=85)
        if a.get('lit'):
            lit_atlas(a, source).resize((LIT // 2, LIT // 2), Image.LANCZOS).save(out / f'lit-{name}.jpg', quality=88)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--lua', action='store_true', help='choose the takes anew, rewrite facade_takes.json and facade_lib.lua')
    ap.add_argument('--sheet', help='write a picture an atlas of the chosen takes to this folder')
    ap.add_argument('--build', type=Path, help='write the maps (PNG) into this folder')
    a = ap.parse_args()
    if not (SOURCE / 'window').is_dir():
        raise SystemExit(f'no picture library at {SOURCE}')
    if a.lua:
        data = {'version': VERSION, 'atlases': choose_lit(choose(print), print)}
        CHOSEN.write_text(library2d.dump(data), encoding='utf8', newline='\n')
        LUA.write_text(lua_text(data), encoding='utf8', newline='\n')
        print(CHOSEN, LUA)
    if a.sheet:
        sheet(chosen(), a.sheet)
    if a.build:
        a.build.mkdir(parents=True, exist_ok=True)
        build(a.build)


if __name__ == '__main__':
    main()
