"""The 2D asset library's job list for a rented GPU: every picture as (class, subject, variation).

A class is one sort of picture (window, door, wall material ...), a subject one thing of that sort
with the region it belongs to, a variation one seed with its own state and age words. Jobs go out
in rounds (variation 0 of every subject of every class, then variation 1 ...), so the library is
balanced whenever the rent ends.

    python spec.py > jobs.jsonl          # the whole list
    python spec.py --count               # jobs per class

Kinds of picture: 'object' alone on magenta (cut by the key, as kit_art's sheets are), 'tile' a
seamless material, 'decal' a mark on a plain surface (the decal is its difference from it), 'full' a whole frame.
Nothing here asks for words, brands or people: real brands come from data, never from a model.
"""
import re
import hashlib
import json
import random
import sys

OBJECT = (' Isolated on a plain flat solid pure magenta #FF00FF background that fills everything around it. '
          'Orthographic perfectly frontal view, straight-on, no perspective. The object is large: it fills about '
          'four fifths of the picture, whole, with only a narrow margin of background on every side. Flat even '
          'overcast daylight, no cast shadow, no frame or border round the picture. A real photograph, '
          'photorealistic, sharp focus. Only the object itself: no wall around it, no text, no letters, no numbers, '
          'no logos, no people. Nothing on the object is magenta or pink.')
TOPDOWN = (' Isolated on a plain flat solid pure magenta #FF00FF background that fills everything around it. Seen '
           'perfectly straight down from directly above, orthographic. The object is large: it fills about four '
           'fifths of the picture, whole, with only a narrow margin of background on every side. Flat even '
           'overcast daylight, no cast shadow. A real photograph, '
           'photorealistic, sharp focus. No text, no letters, no numbers, no logos. Nothing on the object is magenta '
           'or pink.')
WALL = (' Seamless tileable material texture photographed perfectly straight-on, orthographic, flat even overcast '
        'light, no cast shadows, no windows, no doors, no objects, no text, uniform over the whole image, the same '
        'scale and density from edge to edge. A real photograph, sharp.')
PLAN = (' Seamless tileable material texture photographed perfectly straight down from directly above, orthographic, '
        'flat even overcast light, no cast shadows, no objects, no text, uniform over the whole image, the same scale '
        'and density from edge to edge. A real photograph, sharp.')
DECAL = (' The rest of the surface is plain and even. Seen perfectly straight-on, square to the '
         'surface, orthographic, no perspective, flat even overcast light, no shadows, nothing else on it, no text. A real '
         'photograph, sharp.')
FULL = (' Orthographic perfectly frontal view, straight-on, no perspective, flat even overcast daylight. A real '
        'photograph, photorealistic, sharp focus. Absolutely no text, no letters, no numbers, no logos, no brand '
        'names, no price tags, no people.')

AGE = ('almost new and clean', 'a little weathered', 'a little weathered', 'worn, with dust and rain streaks',
       'old, with peeling paint and stains')
BEHIND = ('a white net curtain behind the glass', 'closed white horizontal blinds behind the glass',
          'heavy drawn curtains behind the glass', 'a dark room behind the glass', 'pot plants on the sill behind the glass',
          'a roller blind half down behind the glass', 'the glass reflecting an overcast sky',
          'a patterned curtain behind the glass', 'tulle and a houseplant behind the glass',
          'the glass reflecting trees and sky')
LIT = ('warm yellow lamp light and a net curtain', 'cold bluish television light in a dark room',
       'warm light behind closed orange curtains', 'a bright white kitchen light and a houseplant',
       'dim warm light behind a roller blind', 'warm light and a ceiling lamp seen through tulle')
PAINT = ('white', 'cream', 'light grey', 'dark grey', 'brown', 'dark green', 'blue', 'dark red', 'ochre yellow', 'black')


def S(key, region, text, size=None):
    return {'key': key, 'region': region, 'text': text, 'size': size}


CLASSES = {}


def cls(name, kind, size, rounds, subjects, make):
    CLASSES[name] = {'kind': kind, 'size': size, 'rounds': rounds, 'subjects': subjects, 'make': make}


WIDE = (1152, 896)
WINDOWS = [
    S('sov3', 'eeu', 'an old Soviet white painted wooden apartment window with three panes and a small ventilation pane'),
    S('pvc2', 'eeu', 'a white PVC double casement apartment window'),
    S('pvc_brown', 'eeu', 'a brown wood-grain PVC double casement apartment window'),
    S('panel3', 'eeu', 'a wide three-section Soviet panel-block window with white painted wooden frames', WIDE),
    S('pvc3', 'eeu', 'a wide white PVC three-section apartment window', WIDE),
    S('stalin6', 'eeu', 'a tall Stalin-era window with a transom, its cream wooden frame divided into six panes'),
    S('prewar_arch', 'eeu', 'a tall narrow pre-war window with a segmental arched top and a dark wooden frame'),
    S('kitchen', 'eeu', 'a small square kitchen window with a white wooden frame'),
    S('stair', 'eeu', 'a stairwell window of a Soviet apartment block, a grey steel frame with many small panes of ribbed glass'),
    S('grille', 'eeu', 'a ground-floor apartment window behind a welded decorative steel security grille painted white'),
    S('wood_blue', 'eeu', 'an old wooden window with peeling blue and white paint and a small air vent'),
    S('village_carved', 'eeu', 'a window of a Ukrainian village house with carved painted wooden surrounds in blue and white'),
    S('village_shutter', 'eeu', 'a small wooden window of an old rural house with open painted wooden shutters'),
    S('dacha', 'eeu', 'a small veranda window of a summer cottage with many small square panes in a green painted wooden frame'),
    S('anthracite', 'modern', 'a modern anthracite grey aluminium apartment window'),
    S('full_height', 'modern', 'a modern floor-to-ceiling window with a thin dark grey aluminium frame'),
    S('square_fixed', 'modern', 'a modern square fixed window with a thin black frame'),
    S('modern3', 'modern', 'a modern wide three-part window with slim white frames', WIDE),
    S('office', 'modern', 'an office window with a grey aluminium frame and tinted glass'),
    S('ceu_cross', 'ceu', 'a German white wooden casement window with a cross mullion and a stone sill'),
    S('ceu_roller', 'ceu', 'a German white PVC window with an external roller shutter half down'),
    S('ceu_kasten', 'ceu', 'a tall double window of a Central European tenement house with a brown wooden frame and a transom'),
    S('ceu_flowerbox', 'ceu', 'a small window of an Alpine house with green wooden shutters and a flower box of red geraniums'),
    S('ceu_french', 'ceu', 'a tall French window with grey-blue louvred wooden shutters folded open and a wrought-iron balconette'),
    S('ceu_haussmann', 'ceu', 'a tall Parisian Haussmann window with a white frame, small panes and an iron railing'),
    S('ceu_dutch', 'ceu', 'a large Dutch sash window with a white frame and a dark green surround'),
    S('ceu_tilt', 'ceu', 'a modern triple-glazed tilt-and-turn window with a white frame'),
    S('ceu_timber', 'ceu', 'a small leaded window of a half-timbered house with a dark oak frame'),
    S('nordic_red', 'nordic', 'a window of a Swedish wooden house with a white frame, a cross mullion and wide white trim'),
    S('nordic_modern', 'nordic', 'a Scandinavian window with a black wooden frame and one large pane'),
    S('brit_sash6', 'brit', 'a white painted timber sash window, six panes over six'),
    S('brit_sash1', 'brit', 'a Victorian sash window, one pane over one, with a stone lintel and sill'),
    S('brit_georgian', 'brit', 'a tall Georgian sash window with thin glazing bars'),
    S('brit_upvc', 'brit', 'a white uPVC casement window with a top opening light'),
    S('brit_cottage', 'brit', 'a small cottage casement window with a stone mullion and leaded panes'),
    S('brit_council', 'brit', 'a steel-framed window of a British council flat with small top lights'),
    S('brit_bay', 'brit', 'the front of a Victorian bay window with three sashes and painted stone columns', WIDE),
    S('med_green', 'med', 'a tall Mediterranean window with green louvred wooden shutters open against the sides'),
    S('med_closed', 'med', 'a tall Italian window with brown louvred wooden shutters closed'),
    S('med_greek', 'med', 'a small window of a Greek island house with a blue painted wooden frame and blue shutters'),
    S('med_rejas', 'med', 'a Spanish window behind a black wrought-iron grille'),
    S('med_tapparella', 'med', 'a window with a plastic roll-down shutter half closed'),
    S('med_stone', 'med', 'a Portuguese window with a granite stone surround and a white wooden frame'),
    S('med_slider', 'med', 'an aluminium sliding window of a Mediterranean apartment block', WIDE),
    S('usa_hung', 'usa', 'an American double-hung vinyl window with white trim and dark green louvred shutters'),
    S('usa_tenement', 'usa', 'a double-hung window of a New York tenement with a brownstone lintel and sill'),
    S('usa_picture', 'usa', 'a wide picture window of an American ranch house with white trim', WIDE),
    S('usa_ac', 'usa', 'a double-hung window with a window air conditioner in its lower half'),
    S('usa_loft', 'usa', 'a steel industrial loft window of many small panes', WIDE),
    S('usa_slider', 'usa', 'an aluminium sliding window of a 1960s American apartment building', WIDE),
    S('usa_craftsman', 'usa', 'a group of three craftsman bungalow windows with wide painted trim', WIDE),
    S('swahili_carved', 'swahili', 'a window of an old Zanzibar Stone Town house with carved dark wooden shutters'),
    S('swahili_louvre', 'swahili', 'a simple window with glass louvre slats behind steel burglar bars'),
    S('swahili_shutter', 'swahili', 'an unglazed window opening with a blue painted wooden shutter half open'),
]
cls('window', 'object', (896, 1152), 12, WINDOWS,
    lambda s, r: f"Photograph of {s['text']}, {r.choice(AGE)}, with {r.choice(BEHIND)}.")
cls('window_night', 'object', (896, 1152), 4, WINDOWS,
    lambda s, r: f"Night photograph of {s['text']}, seen from the street after dark, lit from inside by "
                 f"{r.choice(LIT)}; the frame is dim, the glass glows.")

TALL = (768, 1344)
DOORS = [
    S('flats_steel', 'eeu', 'the entrance door of a Soviet apartment block, grey painted steel with a narrow wired-glass panel and an intercom keypad'),
    S('flats_brown', 'eeu', 'a brown steel entrance door of an apartment block with a door closer and an intercom panel'),
    S('flats_old', 'eeu', 'an old double wooden entrance door of a Stalin-era building with glazed upper panels'),
    S('flats_modern', 'modern', 'a modern glazed aluminium entrance door of an apartment building with a side light'),
    S('house_wood', 'eeu', 'a painted wooden front door of a village house with a small window in it'),
    S('house_steel', 'eeu', 'a dark steel front door of a private house with a decorative forged pattern'),
    S('prewar_double', 'eeu', 'a tall carved double door of a nineteenth century town house with a fanlight'),
    S('cellar', 'eeu', 'a low rusty steel door of a cellar'),
    S('service', 'modern', 'a plain grey steel service door with a ventilation grille'),
    S('shop_glass', 'modern', 'a glazed aluminium shop door with a push bar and a bare glass pane'),
    S('shop_wood', 'ceu', 'an old wooden shop door with a large glass pane and a brass handle'),
    S('ceu_town', 'ceu', 'a heavy panelled oak front door of a German town house with a brass letter slot'),
    S('ceu_french', 'ceu', 'a tall blue painted double door of a French town house with an iron grille over its glass'),
    S('ceu_dutch', 'ceu', 'a dark green Dutch front door with a fanlight and a white frame'),
    S('ceu_modern', 'ceu', 'a modern anthracite front door with a narrow vertical glass strip and a long steel handle'),
    S('nordic', 'nordic', 'a Scandinavian wooden front door painted white with a small square window'),
    S('brit_terrace', 'brit', 'a glossy painted panelled front door of a British terraced house with a fanlight, a brass knocker and a letter box'),
    S('brit_upvc', 'brit', 'a white uPVC front door with a frosted glass panel'),
    S('brit_cottage', 'brit', 'a ledged plank door of an English stone cottage with black iron hinges'),
    S('brit_pub', 'brit', 'a dark double door of a British pub with etched glass panels and brass handles'),
    S('med_wood', 'med', 'an old weathered double wooden door of a Mediterranean house with iron studs'),
    S('med_blue', 'med', 'a blue painted wooden door of a Greek island house'),
    S('med_portal', 'med', 'a tall arched double door of an Italian palazzo with a stone surround'),
    S('med_metal', 'med', 'a green painted sheet-metal door of a Mediterranean courtyard'),
    S('usa_panel', 'usa', 'an American six-panel front door with a storm door and a brass handle'),
    S('usa_brownstone', 'usa', 'a tall double front door of a New York brownstone with glass panels'),
    S('usa_craftsman', 'usa', 'a craftsman bungalow front door with three small windows at the top'),
    S('usa_steel', 'usa', 'a grey steel back door of an American commercial building with a kick plate'),
    S('swahili_carved', 'swahili', 'a carved wooden Zanzibar door with brass studs and a carved lintel'),
    S('swahili_plain', 'swahili', 'a plain painted wooden double door of an East African town house'),
]
PAINT = ('dark green', 'navy blue', 'oxblood red', 'white', 'black', 'grey-blue', 'cream', 'chocolate brown')
WOOD = ('dark stained oak', 'natural varnished wood', 'dark brown wood', 'weathered grey wood', 'honey-coloured pine')


def door(s, r):
    """A door with no colour in its text takes the background's: one in five came out magenta."""
    text = s['text']
    if not re.search('grey|brown|blue|green|white|anthracite|dark|rusty|glazed|oak|weathered', text):
        if 'painted' in text:
            text = text.replace('painted', r.choice(PAINT) + ' painted', 1)
        else:
            text += ', its leaves of ' + r.choice(WOOD)
    return f"Photograph of {text}, complete with its frame, {r.choice(AGE)}."


cls('door', 'object', TALL, 8, DOORS, door)

GATES = [
    S('garage_swing', 'eeu', 'double swing steel doors of a Soviet brick garage with a small wicket door'),
    S('garage_rust', 'eeu', 'rusty double steel doors of an old garage with a padlock'),
    S('garage_shell', 'eeu', 'the front of a sheet-metal shell garage with a lifting door'),
    S('garage_section', 'modern', 'a sectional overhead garage door with horizontal ribs'),
    S('garage_roller', 'modern', 'a roller shutter garage door of grey steel slats'),
    S('garage_wood', 'ceu', 'a wooden double garage door with diagonal boards'),
    S('garage_usa', 'usa', 'a white American two-car panelled garage door with a row of small windows'),
    S('garage_brit', 'brit', 'an up-and-over steel garage door with vertical ribs'),
    S('yard_sheet', 'eeu', 'a double yard gate of corrugated steel sheet in a welded frame with a wicket beside it'),
    S('yard_forged', 'eeu', 'a double forged iron yard gate with spear tops'),
    S('yard_wood', 'eeu', 'an old wooden plank village gate with a small roof over it'),
    S('yard_sliding', 'modern', 'a sliding gate of horizontal dark grey metal slats'),
    S('yard_mesh', 'modern', 'a double gate of welded wire mesh panels on steel posts'),
    S('yard_brit', 'brit', 'a wooden five-bar field gate'),
    S('yard_med', 'med', 'a double wrought-iron gate between two stone pillars'),
    S('yard_usa', 'usa', 'a chain-link double gate on galvanized posts'),
    S('shutter_shop', 'modern', 'a closed steel roller shutter of a shop'),
    S('shutter_perforated', 'modern', 'a closed perforated steel roller shutter of a shop'),
    S('barrier_boom', 'modern', 'a red and white boom barrier with its post'),
    S('warehouse', 'modern', 'a large sliding steel door of a warehouse'),
]
cls('gate', 'object', WIDE, 6, GATES,
    lambda s, r: f"Photograph of {s['text']}, painted {r.choice(PAINT)}, {r.choice(AGE)}.")

TRADES = {
    'grocery': 'a small grocery shop, shelves of food and crates of fruit seen through the glass',
    'supermarket': 'a supermarket entrance with sliding glass doors and rows of trolleys inside',
    'bakery': 'a bakery, loaves and pastries on shelves in the window',
    'pharmacy': 'a pharmacy, white shelves of medicine boxes seen through the glass',
    'cafe': 'a cafe, small tables, chairs and a counter seen through the glass',
    'restaurant': 'a restaurant, laid tables and warm lamps seen through the glass',
    'clothes': 'a clothes shop, dressed mannequins without faces in the window',
    'shoes': 'a shoe shop, rows of shoes on stepped shelves in the window',
    'hairdresser': 'a hairdresser, chairs and mirrors seen through the glass',
    'flowers': 'a flower shop, buckets of flowers and pot plants in the window and by the door',
    'butcher': 'a butcher, a refrigerated counter of meat seen through the glass',
    'electronics': 'an electronics shop, phones and gadgets on display stands in the window',
    'books': 'a bookshop, books stacked and standing in the window',
    'hardware': 'a hardware shop, tools, buckets and paint tins in the window',
    'pet': 'a pet shop, sacks of feed, cages and aquariums seen through the glass',
    'alcohol': 'a wine and spirits shop, bottles on wooden shelves in the window',
    'greengrocer': 'a greengrocer, crates of vegetables and fruit in the window',
    'chemist': 'a household goods shop, shelves of bottles and cleaning goods seen through the glass',
    'bank': 'a bank branch, a glass front with a cash machine recess beside the door',
    'jewellery': 'a jewellery shop, small lit display cases in the window',
    'toys': 'a toy shop, soft toys and boxes in the window',
    'furniture': 'a furniture shop, a sofa and lamps seen through the glass',
    'optician': 'an optician, rows of spectacle frames on white shelves in the window',
    'post': 'a parcel pick-up point, shelves of parcels behind a counter seen through the glass',
}
FRONT_LOOK = {
    'eeu': 'the ground floor of a Kyiv apartment block: white PVC and aluminium glazing, a steel door, a plain blank fascia band above',
    'ceu': 'the ground floor of a German town house: large glass panes in dark frames, a recessed door, a plain blank fascia above',
    'brit': 'a traditional British high street shop front: painted timber pilasters, a stall riser, a recessed door, a plain blank painted fascia board above',
    'med': 'the ground floor of an Italian town house: a stone arch opening, glass in a dark frame, a rolled-up awning, a plain blank fascia',
    'usa': 'an American main street storefront: big plate glass in aluminium frames, a recessed glass door, a transom, a plain blank sign band above',
}
FRONTS = [S(f'{t}_{g}', g, f"the front of {text}, {look}") for t, text in TRADES.items() for g, look in FRONT_LOOK.items()]
# Its colour said: a front with no colour took the magenta of the background (a third of them).
JOINERY = {
    'eeu': ('white', 'light grey', 'beige', 'dark grey', 'white'),
    'ceu': ('anthracite grey', 'dark green', 'cream', 'black', 'dark blue', 'white'),
    'brit': ('dark green', 'navy blue', 'black', 'burgundy red', 'cream', 'grey-blue', 'mustard yellow'),
    'med': ('dark green', 'dark brown', 'black', 'cream', 'faded blue'),
    'usa': ('black', 'dark bronze', 'white', 'brick red', 'forest green', 'navy blue'),
}


def front(s, r):
    return (f"Photograph of {s['text']}. Its frames, joinery and fascia are {r.choice(JOINERY[s['region']])}. "
            f"Every sign, fascia and sticker is blank and bare, {r.choice(AGE)}.")


cls('front', 'object', (1344, 768), 6, FRONTS, front)
cls('shopwindow', 'full', WIDE, 5, [S(t, 'any', text) for t, text in TRADES.items()],
    lambda s, r: f"Photograph through one large clean shop window of {s['text']}; the glass pane fills the whole "
                 f"picture from edge to edge, the room behind is evenly lit, a faint reflection of the street on the glass.")

SIGNS = [
    S('lightbox', 'any', 'a blank rectangular lightbox shop sign with an aluminium frame and a plain {c} acrylic face'),
    S('lightbox_long', 'any', 'a very long blank lightbox fascia sign with a thin frame and a plain {c} face'),
    S('banner', 'any', 'a blank {c} vinyl banner stretched on a steel frame with eyelets and cords'),
    S('composite', 'any', 'a blank fascia of {c} aluminium composite panels with fine joints'),
    S('board_wood', 'any', 'a blank painted {c} wooden sign board with a moulded frame'),
    S('board_old', 'eeu', 'an old blank sheet-metal sign painted {c}, rusty at the edges, with bolt heads'),
    S('awning', 'any', 'a striped {c} and white fabric shop awning seen from the front, extended'),
    S('awning_plain', 'any', 'a plain {c} fabric shop awning with a scalloped valance seen from the front'),
    S('canopy_dutch', 'any', 'a rounded {c} dutch canopy over a shop window seen from the front'),
    S('plate', 'any', 'a small blank {c} acrylic office door plate on four steel stand-off screws', (1024, 1024)),
    S('blade', 'any', 'a blank {c} projecting double-sided lightbox sign on a wall bracket, seen face on', (1024, 1024)),
    S('blade_round', 'any', 'a blank round {c} hanging sign on a wrought-iron bracket, seen face on', (1024, 1024)),
    S('aframe', 'any', 'a blank {c} A-frame pavement sign board seen from the front', (896, 1152)),
    S('chalk', 'any', 'a blank clean black chalkboard pavement sign in a wooden A-frame, seen from the front', (896, 1152)),
    S('pylon', 'any', 'a tall blank {c} pylon sign of a filling station with empty panels', (768, 1344)),
    S('cross', 'any', 'a blank green illuminated square pharmacy-style lightbox with no symbol, on a wall bracket', (1024, 1024)),
    S('menu', 'any', 'an empty glazed menu display case in a brass frame for a restaurant wall', (896, 1152)),
    S('poster_case', 'any', 'an empty illuminated poster case with an aluminium frame and a plain white inside', (896, 1152)),
    S('billboard', 'any', 'a large blank white street billboard on a steel frame seen from the front', WIDE),
    S('citylight', 'any', 'a blank city-light advertising panel with a grey frame and a white face on one leg', (896, 1152)),
]
SIGN_COLOURS = ('white', 'red', 'dark blue', 'green', 'yellow', 'orange', 'black', 'light blue', 'burgundy', 'grey')
cls('signbody', 'object', (1344, 576), 8, SIGNS,
    lambda s, r: f"Photograph of {s['text'].format(c=r.choice(SIGN_COLOURS))}, completely empty, {r.choice(AGE)}.")

BALCONIES = [
    S('sov_open', 'eeu', 'an open balcony of a Soviet apartment block with a flat asbestos cement parapet and a steel rail'),
    S('sov_glazed_wood', 'eeu', 'a Soviet balcony glazed in by its owner with old white wooden frames'),
    S('sov_glazed_pvc', 'eeu', 'a balcony of a panel apartment block glazed in with white PVC windows and clad in plastic siding'),
    S('sov_clutter', 'eeu', 'an open Soviet balcony with laundry lines, a bicycle and boxes'),
    S('loggia', 'eeu', 'a recessed loggia of a panel apartment block with a concrete parapet'),
    S('loggia_glazed', 'eeu', 'a recessed loggia glazed in with aluminium sliding frames'),
    S('stalin', 'eeu', 'a Stalin-era balcony with a classical baluster parapet'),
    S('prewar_iron', 'eeu', 'a small pre-war balcony with a wrought-iron railing on stone brackets'),
    S('modern_glass', 'modern', 'a modern balcony with a frameless glass balustrade'),
    S('modern_slats', 'modern', 'a modern balcony with a railing of vertical steel bars and a wooden handrail'),
    S('french', 'ceu', 'a French balcony with an ornate cast-iron railing and flower pots'),
    S('german', 'ceu', 'a German balcony with a sheet-metal parapet and a flower box of geraniums'),
    S('alpine', 'ceu', 'a carved wooden balcony of an Alpine house with flower boxes'),
    S('med_iron', 'med', 'a narrow Mediterranean balcony with a wrought-iron railing, laundry and pot plants'),
    S('med_awning', 'med', 'a Spanish balcony with a green fabric awning half down'),
    S('usa_fire', 'usa', 'a black iron fire escape landing of a New York tenement with a ladder'),
    S('usa_porch', 'usa', 'an upper wooden porch of an American house with white turned balusters'),
    S('swahili', 'swahili', 'a carved wooden balcony of a Zanzibar Stone Town house with a fretwork screen'),
]
cls('balcony', 'object', WIDE, 8, BALCONIES,
    lambda s, r: f"Photograph of {s['text']}, {r.choice(AGE)}.")

DETAILS = [
    S('ac_unit', 'any', 'an outdoor air conditioner unit on wall brackets'),
    S('ac_old', 'any', 'an old dusty outdoor air conditioner unit on rusty wall brackets with a drain hose'),
    S('dish', 'any', 'a satellite dish on a wall mount'),
    S('meter_gas', 'eeu', 'a yellow gas meter cabinet on a wall with a pipe'),
    S('meter_electric', 'any', 'a grey electric meter cabinet on a wall'),
    S('mailboxes', 'any', 'a block of metal apartment mailboxes'),
    S('intercom', 'any', 'an intercom panel with buttons on a steel plate'),
    S('lamp_wall', 'any', 'a wall lantern on a bracket'),
    S('lamp_bulkhead', 'any', 'a round bulkhead entrance lamp with a wire guard'),
    S('vent', 'any', 'a square louvred ventilation grille'),
    S('vent_cellar', 'eeu', 'a small cellar vent opening with a rusty grating'),
    S('downpipe', 'any', 'a section of galvanized drainpipe with brackets and an outlet shoe', (640, 1408)),
    S('downpipe_old', 'any', 'a section of rusty painted drainpipe with a hopper head', (640, 1408)),
    S('cctv', 'any', 'a security camera on a wall bracket'),
    S('hydrant_plate', 'any', 'a red wall-mounted fire hose cabinet'),
    S('junction', 'any', 'a wall junction box with bundles of cables running to it'),
    S('gas_pipe', 'eeu', 'a yellow gas pipe with a valve running along a wall, a straight section', WIDE),
    S('shutter_box', 'ceu', 'a pair of folded louvred wooden shutters'),
    S('flowerbox', 'ceu', 'a window flower box full of red and pink geraniums', WIDE),
    S('awning_small', 'any', 'a small fabric door canopy on a steel frame', WIDE),
    S('canopy_poly', 'eeu', 'a door canopy of bronze polycarbonate on forged brackets', WIDE),
    S('canopy_concrete', 'eeu', 'a concrete entrance canopy slab of a Soviet apartment block seen from the front', WIDE),
    S('steps', 'any', 'a short flight of concrete entrance steps with a steel handrail', WIDE),
    S('bench_front', 'any', 'a wooden bench by an entrance', WIDE),
    S('plaque', 'any', 'a blank bronze memorial plaque with a moulded border'),
    S('number_plate', 'any', 'a blank enamel house number plate'),
    S('atm', 'any', 'a cash machine set in a wall with a blank screen and a blank surround', (896, 1152)),
    S('vending', 'any', 'a drinks vending machine with a blank front', (896, 1152)),
    S('parcel_locker', 'any', 'a bank of blank grey steel parcel lockers', WIDE),
    S('water_tap', 'any', 'an outdoor wall tap over a small drain'),
]
cls('detail', 'object', (1024, 1024), 6, DETAILS,
    lambda s, r: f"Photograph of {s['text']}, {r.choice(AGE)}.")

FENCES = [
    S('concrete_slab', 'eeu', 'a Soviet precast concrete fence panel with a pattern of raised diamonds'),
    S('corrugated', 'eeu', 'a fence of {c} corrugated steel sheet on steel posts'),
    S('picket', 'eeu', 'a low village picket fence of painted {c} wooden slats'),
    S('plank_old', 'eeu', 'an old grey unpainted plank fence with gaps'),
    S('forged', 'eeu', 'a forged iron fence with spear tops between brick pillars'),
    S('mesh', 'any', 'a chain-link fence on steel posts'),
    S('mesh_panel', 'modern', 'a fence of green welded wire mesh panels'),
    S('slats', 'modern', 'a modern fence of horizontal {c} metal slats'),
    S('euro_picket', 'eeu', 'a fence of {c} metal picket strips on a low concrete base'),
    S('brick', 'any', 'a brick garden wall with a coping'),
    S('stone_dry', 'brit', 'a dry stone wall of a British field'),
    S('brit_hedge', 'brit', 'a clipped privet hedge'),
    S('brit_railing', 'brit', 'black Victorian cast-iron railings on a low stone plinth'),
    S('brit_panel', 'brit', 'a larch-lap wooden garden fence panel with a concrete post'),
    S('ceu_wood', 'ceu', 'a neat low wooden garden fence of rounded pickets, stained brown'),
    S('ceu_gabion', 'ceu', 'a gabion wall of grey stones in wire cages'),
    S('med_stone', 'med', 'a whitewashed stone garden wall with a tiled coping'),
    S('med_iron', 'med', 'a wrought-iron fence on a low rendered wall'),
    S('usa_picket', 'usa', 'a white American picket fence'),
    S('usa_chain', 'usa', 'a tall chain-link fence with a top rail'),
    S('usa_privacy', 'usa', 'a tall cedar privacy fence of vertical boards'),
    S('swahili_coral', 'swahili', 'a rough coral stone wall with patchy lime plaster'),
    S('swahili_makuti', 'swahili', 'a fence of woven palm leaf panels on poles'),
    S('site_hoarding', 'any', 'a construction site hoarding of blank {c} profiled steel sheets'),
    S('guard_rail', 'any', 'a section of galvanized steel road guard rail on posts'),
    S('pipe_rail', 'eeu', 'a low yard railing of welded steel pipe painted {c}'),
]
cls('fence', 'object', (1344, 768), 5, FENCES,
    lambda s, r: f"Photograph of one straight section of {s['text'].format(c=r.choice(PAINT))}, seen face on, "
                 f"{r.choice(AGE)}, running from the left edge to the right edge of the picture.")

M = lambda key, region, metres, text: {'key': key, 'region': region, 'text': text, 'size': None, 'metres': metres}
WALLS = [
    M('brick_yellow', 'eeu', 3, 'Wall of pale yellow ceramic facing brick of a 1970s apartment block seen from several metres away, small bricks in a regular running bond, about forty courses from top to bottom, grey cement mortar joints, mild soot weathering.'),
    M('brick_red', 'eeu', 3, 'Wall of red-brown ceramic brick seen from several metres away, small slightly uneven bricks in a regular running bond, about forty courses from top to bottom, pale grey mortar, a few darker burnt bricks.'),
    M('brick_silicate', 'eeu', 3, 'Wall of white-grey silicate sand-lime brick seen from several metres away, small bricks in a regular running bond, about forty courses from top to bottom, grey mortar, faint grey rain staining.'),
    M('brick_old', 'eeu', 3, 'Wall of nineteenth century yellow-ochre brick seen from several metres away, small worn hand-made bricks in a regular bond, about forty courses from top to bottom, eroded dark joints, soot.'),
    M('brick_clinker', 'modern', 3, 'Wall of dark brown clinker facing brick of a modern building seen from several metres away, small crisp bricks in a regular running bond, about forty courses from top to bottom, dark grey joints.'),
    M('brick_london', 'brit', 3, 'Wall of London stock brick seen from several metres away, small yellow-brown bricks with soot-darkened faces in Flemish bond, about forty courses from top to bottom, weathered lime mortar.'),
    M('brick_red_brit', 'brit', 3, 'Wall of smooth red Accrington engineering brick of a northern English terrace seen from several metres away, small bricks in English garden wall bond, about forty courses from top to bottom, dark mortar.'),
    M('brick_us', 'usa', 3, 'Wall of old American red common brick seen from several metres away, small bricks in running bond with a header course every sixth row, about forty courses from top to bottom, worn grey mortar, patches of soot.'),
    M('brick_painted', 'usa', 3, 'Wall of old brick covered in thick white paint, the bond still visible, a little paint flaking, seen from several metres away, about forty courses from top to bottom.'),
    M('brick_dutch', 'ceu', 3, 'Wall of dark purple-brown Dutch brick with white pointed joints in a regular bond, seen from several metres away, about forty courses from top to bottom.'),
    M('brick_north_german', 'ceu', 3, 'Wall of deep red North German clinker brick with varied burnt tones in a regular bond, seen from several metres away, about forty courses from top to bottom.'),
    M('plaster_smooth', 'any', 4, 'Smooth painted facade stucco in plain light neutral grey, very fine sand grain, a few faint hairline cracks and subtle uneven trowel marks, barely visible dust streaks.'),
    M('plaster_aged', 'any', 4, 'Old lime plaster facade in plain light neutral grey, patchy repairs in slightly different tones, fine cracks, faint water stains and a little flaking paint.'),
    M('plaster_rough', 'eeu', 2, 'Rough sprayed cement render on a facade, coarse pebbly grain in plain light neutral grey, evenly distributed, slightly dusty.'),
    M('plaster_flaking', 'eeu', 3, 'Old facade plaster in plain light neutral grey with patches fallen away showing brick beneath, cracks and stains, evenly scattered.'),
    M('plaster_scratch', 'ceu', 2, 'German scratch render on a facade, fine even vertical scraped grain in plain light neutral grey.'),
    M('plaster_roughcast', 'brit', 2, 'British pebble-dash roughcast render, small stones thrown into cement, plain light neutral grey-beige, evenly distributed.'),
    M('insulation_patch', 'eeu', 4, 'Facade of thin acrylic render over insulation boards in plain light neutral grey, faint outlines of the boards and dowels, slight dirt streaks.'),
    M('panel_pebble', 'eeu', 1.5, 'Surface of a precast concrete wall panel with exposed fine gravel aggregate, small grey and beige pebbles densely set in cement, evenly distributed, light weathering.'),
    M('panel_tile', 'eeu', 1.2, 'Facade clad in small square glazed ceramic mosaic tiles, each tile about two centimetres, light neutral grey-white tiles in a strict regular grid with thin grey grout, a few slightly darker tiles, seen from two metres away.'),
    M('panel_smooth', 'eeu', 3, 'Painted precast concrete wall panel in plain light neutral grey, faint formwork texture, hairline cracks, old paint layers showing through.'),
    M('concrete', 'any', 3, 'Plain cast concrete wall, light grey, faint horizontal formwork board marks, small air pores, light rain streaks and stains.'),
    M('concrete_block', 'any', 3, 'Wall of grey concrete masonry blocks in running bond with flush mortar joints, about fifteen courses from top to bottom.'),
    M('cinder_block', 'eeu', 3, 'Wall of rough grey cinder blocks with uneven thick mortar joints, about fifteen courses from top to bottom.'),
    M('shell_limestone', 'eeu', 3, 'Wall of sawn yellow shell limestone blocks of southern Ukraine, porous, in regular courses with thin joints, about fifteen courses from top to bottom.'),
    M('rustic', 'eeu', 2.4, 'Rusticated stucco ground floor: rectangular plaster blocks about sixty centimetres long and thirty high in running bond with deep bevelled V joints, plain light neutral grey paint, slightly dusty.'),
    M('granite', 'any', 2.4, 'Plinth cladding of large rectangular slabs of grey-pink granite with a rough bush-hammered face, about one metre long and half a metre high, thin dark joints.'),
    M('limestone', 'ceu', 2.4, 'Ashlar wall of pale beige limestone blocks about sixty centimetres long and thirty high in regular courses, fine joints, soot in the joints and light weathering.'),
    M('sandstone', 'brit', 2.4, 'Wall of coursed honey-coloured sandstone blocks of an English town, roughly dressed faces, lime mortar, soot-darkened.'),
    M('rubble_stone', 'brit', 2.4, 'Wall of grey random rubble stone with lime mortar, stones of many sizes tightly fitted.'),
    M('flint', 'brit', 1.5, 'Wall of knapped flint set in lime mortar, dark glossy split flints closely packed.'),
    M('brownstone', 'usa', 2.4, 'Facade of large smooth chocolate-brown sandstone ashlar blocks in regular courses with fine joints, slight flaking and weathering.'),
    M('med_rubble', 'med', 2.4, 'Wall of warm ochre Mediterranean rubble stone with wide pale mortar joints.'),
    M('travertine', 'med', 2.4, 'Cladding of cream travertine slabs with pitted faces, about one metre long and half a metre high, fine joints.'),
    M('coral_stone', 'swahili', 2.4, 'Old coral rag wall of the East African coast with lime plaster worn away in patches, grey and cream.'),
    M('mud_plaster', 'swahili', 3, 'Wall of dried red-brown earth plaster over poles, cracked, with straw fibres.'),
    M('fibre_panel', 'modern', 2.4, 'Modern ventilated facade of flat fibre cement panels in plain light neutral grey, each panel about 1.2 metres wide and 0.6 high, in a strict grid with thin dark open joints and small rivets at the corners.'),
    M('hpl_wood', 'modern', 2.4, 'Modern facade of wood-effect laminate panels in warm brown, long horizontal boards with fine joints.'),
    M('ceramic_granite', 'modern', 2.4, 'Ventilated facade of porcelain stoneware tiles in plain light neutral grey, each sixty centimetres square, in a strict grid with thin joints and small visible clips.'),
    M('alucobond', 'modern', 3, 'Facade of flat aluminium composite cassettes in plain light neutral grey with a faint metallic sheen, a strict grid of joints.'),
    M('corrugated', 'any', 1.2, 'Painted corrugated steel sheet, vertical trapezoid ribs about ten centimetres apart, plain light neutral grey paint, slightly chalky, tiny scratches.'),
    M('corrugated_rust', 'any', 1.2, 'Old corrugated iron sheet with wavy ribs, patches of rust through faded paint.'),
    M('sandwich', 'modern', 3, 'Wall of insulated steel sandwich panels with fine micro-ribs in plain light neutral grey, vertical joints every metre.'),
    M('siding_vinyl', 'usa', 2, 'Horizontal vinyl lap siding in plain light neutral grey, boards about twelve centimetres high with shadow lines, slightly chalky.'),
    M('siding_clapboard', 'usa', 2, 'Old painted wooden clapboard siding in plain light neutral grey, boards about twelve centimetres high, paint cracking along the grain.'),
    M('siding_plastic', 'eeu', 2, 'Cream plastic lining boards with narrow grooves, the cheap cladding of a balcony, slightly dirty.'),
    M('shingle_cedar', 'usa', 1.5, 'Wall of weathered grey cedar shingles in regular rows.'),
    M('boards_vertical', 'nordic', 2, 'Vertical board-and-batten timber cladding painted Falu red, slightly weathered.'),
    M('boards_tarred', 'nordic', 2, 'Vertical timber cladding stained black-brown with tar, the grain showing.'),
    M('log', 'eeu', 2.4, 'Wall of an old log house, round dark grey weathered logs laid horizontally with moss and tow in the joints, about ten logs from top to bottom.'),
    M('log_painted', 'eeu', 2.4, 'Wall of horizontal planed boards of a village house painted in plain light neutral grey, paint peeling, about fifteen boards from top to bottom.'),
    M('limewash', 'eeu', 3, 'Whitewashed clay wall of a Ukrainian village house, soft uneven hand-applied surface, chalky white with a faint blue tint, fine cracks.'),
    M('whitewash', 'med', 3, 'Rough whitewashed lime wall of a Mediterranean village house, uneven hand-applied plaster with soft bumps, thick chalky white paint, a few hairline cracks and faint grey rain marks.'),
    M('stucco_warm', 'med', 4, 'Mediterranean lime stucco facade in plain light neutral grey, soft cloudy patina, sun-bleached, faint cracks and a few stains.'),
    M('azulejo', 'med', 1.4, 'Facade covered in traditional Portuguese azulejo ceramic tiles, each square tile about fourteen centimetres with a repeating blue and white geometric floral pattern, glossy glaze, thin grout lines, a few chipped and faded tiles, seen from three metres away.'),
    M('half_timber', 'ceu', 3, 'Half-timbered wall, dark oak beams in a regular square grid with white plaster panels between them.'),
    M('slate_hung', 'ceu', 1.5, 'Wall hung with small dark grey slates in overlapping curved rows.'),
    M('glass_curtain', 'modern', 3, 'Glass curtain wall of an office tower seen straight-on, a strict grid of bluish reflective panes with thin aluminium mullions, reflecting an even overcast sky.'),
    M('glass_dark', 'modern', 3, 'Curtain wall of dark bronze tinted glass in a strict grid with black mullions, reflecting an even overcast sky.'),
    M('graffiti_wall', 'any', 3, 'Old grey rendered wall with patches of buff paint where graffiti was painted over, stains and a few posters torn away leaving paper scraps.'),
    M('garage_metal', 'eeu', 2, 'Flat welded sheet steel of a garage wall painted in plain light neutral grey, rust at the seams and rivets, layers of old paint.'),
    M('tile_metro', 'any', 1.2, 'Wall of glazed white rectangular ceramic tiles in running bond with dark grout, a few cracked.'),
]
ROOFS = [
    M('bitumen', 'any', 4, 'Flat roof covered with dark grey bituminous roofing felt with mineral granules, overlapping strips about one metre wide with tar seams, patches of repair and dry puddle marks.'),
    M('zinc', 'any', 1.5, 'Standing seam roof of galvanized steel sheet, dull grey zinc with vertical seams about fifty centimetres apart, light oxidation spots and faint streaks.'),
    M('seam_painted', 'eeu', 1.5, 'Old standing seam sheet-iron roof painted red-brown, the paint faded and rusting along the seams.'),
    M('slate_wave', 'eeu', 2, 'Roof of grey asbestos cement corrugated sheets with wide round waves running from top to bottom, overlapping rows, lichen and dark streaks.'),
    M('metal_tile', 'eeu', 2, 'Roof of pressed steel tile-effect sheets in plain mid grey with a satin coating, regular stepped rows.'),
    M('clay_tile', 'ceu', 2, 'Roof of red clay interlocking tiles in regular rows, slightly weathered with darker patches.'),
    M('beaver_tail', 'ceu', 2, 'Roof of flat red-brown beaver-tail clay tiles with rounded ends in overlapping rows, moss in places.'),
    M('pantile', 'med', 2, 'Roof of old Mediterranean terracotta barrel tiles in rows from top to bottom, sun-bleached orange and buff with lichen.'),
    M('slate', 'brit', 2, 'Roof of Welsh blue-grey slates in regular overlapping rows, a few chipped, faint lichen.'),
    M('stone_slate', 'brit', 2, 'Roof of thick Cotswold stone slates in diminishing courses, grey-brown with moss.'),
    M('concrete_tile', 'brit', 2, 'Roof of brown concrete interlocking roof tiles in regular rows, weathered.'),
    M('asphalt_shingle', 'usa', 2, 'Roof of grey-brown asphalt shingles with mineral granules in regular staggered rows.'),
    M('cedar_shake', 'usa', 2, 'Roof of weathered silver-grey cedar shakes in rows.'),
    M('corrugated_roof', 'any', 1.5, 'Roof of galvanized corrugated iron sheets with wavy ribs running from top to bottom, dull grey with rust streaks at the laps.'),
    M('profiled', 'modern', 1.5, 'Roof of coated trapezoid profiled steel sheet in plain mid grey, ribs running from top to bottom.'),
    M('thatch', 'any', 2, 'Old thatched roof of reed, grey-brown, combed from top to bottom, with a little moss.'),
    M('makuti', 'swahili', 2, 'Roof thatch of dried palm leaves in overlapping layers, grey-brown.'),
    M('turf_roof', 'nordic', 3, 'Scandinavian turf roof, dense grass and moss.'),
    M('gravel_roof', 'modern', 3, 'Flat roof covered with a layer of washed grey round gravel.'),
    M('membrane', 'modern', 4, 'Flat roof of light grey PVC membrane with welded seams every two metres, a little dust and dry puddle marks.'),
    M('copper', 'ceu', 1.5, 'Old standing seam copper roof covered with pale green verdigris, vertical seams about fifty centimetres apart.'),
    M('polycarbonate', 'eeu', 1.5, 'Canopy of bronze cellular polycarbonate sheet seen straight-on, fine parallel channels, dusty.'),
]
GROUND = [
    M('asphalt_new', 'any', 4, 'Fresh dark asphalt road surface, fine even aggregate.'),
    M('asphalt_worn', 'any', 4, 'Worn grey asphalt road surface, polished aggregate showing, fine cracks.'),
    M('asphalt_cracked', 'any', 4, 'Old cracked asphalt with a net of alligator cracks, pale grey, a little sand in the cracks.'),
    M('asphalt_patched', 'eeu', 6, 'Old asphalt road surface with many rectangular patches of darker newer asphalt and sealed cracks.'),
    M('asphalt_coarse', 'brit', 3, 'Chip-seal road surface, coarse stone chippings bedded in bitumen, grey-brown.'),
    M('concrete_road', 'usa', 4, 'Old concrete road slab surface, pale grey, broom-finished with fine transverse grooves, stains and hairline cracks.'),
    M('concrete_slabs', 'eeu', 6, 'Road of large precast concrete slabs with wide joints filled with tar and grass.'),
    M('paver_fem', 'eeu', 2, 'Pavement of small grey concrete paving blocks in the shape of rounded waves, laid tightly, sand in the joints, slightly worn.'),
    M('paver_brick', 'eeu', 2, 'Pavement of rectangular concrete block pavers in grey and red laid in herringbone, sand in the joints.'),
    M('paver_square', 'eeu', 2, 'Old pavement of square grey concrete slabs thirty centimetres across, uneven, grass in the joints.'),
    M('paver_big', 'modern', 3, 'Pavement of large light grey granite slabs with fine joints, clean.'),
    M('cobble_granite', 'eeu', 2, 'Street of grey and pink granite setts in regular rows, worn smooth, dirt in the joints.'),
    M('cobble_fan', 'ceu', 3, 'Street of small granite setts laid in overlapping fan arcs, grey with a few darker stones.'),
    M('cobble_round', 'ceu', 2, 'Old street of rounded river cobblestones, tightly packed, moss between them.'),
    M('cobble_basalt', 'med', 2, 'Street of large dark basalt blocks of an Italian town, polished by wear, tight joints.'),
    M('calcada', 'med', 2, 'Portuguese pavement of small irregular white limestone cubes, tightly laid.'),
    M('york_stone', 'brit', 3, 'Pavement of large riven Yorkstone flags of mixed sizes, buff-grey, worn, dark joints.'),
    M('brit_slab', 'brit', 3, 'Pavement of grey concrete flagstones sixty centimetres across in a staggered bond, chewing gum spots.'),
    M('usa_sidewalk', 'usa', 3, 'American concrete sidewalk surface, pale grey broom-finished squares about one and a half metres across with tooled joints, stains.'),
    M('brick_sidewalk', 'usa', 2, 'Old red brick sidewalk in herringbone, uneven, moss in the joints.'),
    M('gravel', 'any', 2, 'Compacted grey crushed stone gravel surface.'),
    M('gravel_pea', 'brit', 2, 'Drive of golden pea gravel.'),
    M('dirt_road', 'any', 3, 'Dry compacted earth road surface, light brown, with small stones and fine dust.'),
    M('dirt_ruts', 'eeu', 4, 'Dry dark earth with scattered small stones, crushed dry grass stems and bits of straw lying on it.'),
    M('sand_track', 'any', 3, 'Loose pale sand with scattered pine needles and small twigs lying on it.'),
    M('laterite', 'swahili', 3, 'Red laterite earth road surface, compacted, with small pebbles.'),
    M('coral_sand', 'swahili', 3, 'White coral sand with bits of shell and dry seaweed lying on it.'),
    M('mud_dry', 'any', 2, 'Dried cracked mud, grey-brown polygons.'),
    M('forest_floor', 'any', 3, 'Forest floor covered with brown fallen oak and beech leaves, twigs and a little moss.'),
    M('pine_floor', 'any', 3, 'Pine forest floor covered with dry brown needles, cones and small twigs.'),
    M('lawn_mown', 'any', 2, 'Short mown green lawn grass seen from above, a few clover leaves.'),
    M('lawn_worn', 'eeu', 3, 'Trampled yard grass with bare patches of grey earth and plantain leaves.'),
    M('meadow_dry', 'any', 3, 'Dry summer meadow grass, straw-coloured and green blades lying mixed, seen from above.'),
    M('weeds_gravel', 'any', 3, 'Gravel yard overgrown with low weeds, dandelion leaves and moss.'),
    M('leaves_wet', 'any', 3, 'Wet asphalt covered with yellow and brown fallen autumn leaves.'),
    M('snow_packed', 'nordic', 3, 'Packed dirty snow on a road with grit and tyre-pressed texture.'),
    M('tactile', 'modern', 1.2, 'Yellow tactile paving tiles with rows of round studs.'),
    M('rubber_play', 'modern', 3, 'Playground surface of bonded rubber crumb in plain mid grey.'),
    M('ploughed', 'any', 4, 'Freshly ploughed dark brown field soil with clods, furrows running from top to bottom.'),
    M('stubble', 'any', 3, 'Wheat stubble field, short cut golden straw stalks in rows running from top to bottom on dry earth.'),
    M('rail_ballast', 'any', 2, 'Railway ballast of grey-brown crushed granite stones, rust-stained.'),
    M('scree', 'any', 3, 'Mountain scree of angular grey stones of many sizes.'),
    M('heather', 'brit', 3, 'Moorland ground of dense low heather and bilberry with tufts of dry grass, seen from above.'),
    M('moss', 'nordic', 2, 'Thick green moss and lichen covering the ground.'),
    M('pebble_beach', 'any', 2, 'Beach of smooth rounded grey and white pebbles.'),
]
for name, subjects, style, rounds in (('wall', WALLS, WALL, 8), ('roof', ROOFS, PLAN, 4), ('ground', GROUND, PLAN, 12)):
    cls(name, 'tile', (1024, 1024), rounds, subjects, lambda s, r: s['text'])
STYLE = {'object': OBJECT, 'full': FULL, 'decal': DECAL, 'wall': WALL, 'roof': PLAN, 'ground': PLAN}

MARKS = [
    S('crack_long', 'any', 'one long thin crack running across the picture'),
    S('crack_net', 'any', 'a patch of alligator cracking, a dense network of thin cracks'),
    S('crack_branch', 'any', 'a branching crack like a river with thin side cracks'),
    S('oil', 'any', 'a dark oil stain with soft blotchy edges, as left under a parked car'),
    S('oil_drips', 'any', 'a trail of small dark oil drips and spots'),
    S('tyre', 'any', 'two parallel black rubber skid marks of tyres'),
    S('puddle_dry', 'any', 'the grey ring-shaped tide marks of a dried puddle'),
    S('rust_run', 'any', 'brown rust streaks running straight down a wall from a point'),
    S('rain_streak', 'any', 'grey dirt streaks running straight down a wall under a sill'),
    S('soot', 'any', 'a soft cloud of black soot staining spreading upward'),
    S('moss_patch', 'any', 'an irregular patch of dark green moss and algae'),
    S('damp', 'any', 'a dark rising damp stain along the bottom of the wall, its upper edge uneven'),
    S('tar_seal', 'any', 'wavy black lines of tar crack sealant'),
    S('paint_splash', 'any', 'a dried spill of white paint with splashes and drops'),
    S('leaves', 'any', 'a few brown and yellow fallen leaves, dropped far apart, some overlapping'),
    S('litter', 'any', 'a few cigarette ends, a bottle cap and scraps of paper dropped carelessly, far apart'),
    S('gum', 'any', 'scattered dark flattened chewing gum spots'),
    S('pothole', 'any', 'the dark ragged outline of a shallow pothole with broken edges and loose stones'),
    S('patch_edge', 'any', 'a dark square asphalt repair patch with a sealed black border'),
    S('mud_tracks', 'any', 'brown muddy tyre tread tracks'),
]
ON_WALL = {'rust_run', 'rain_streak', 'soot', 'moss_patch', 'damp'}


def mark(s, r):
    """A mark where it lies, on a plain surface: the decal is its difference from that surface. Marks
    asked alone on white came as studio pictures (a drawn net for cracks, litter laid in a ring)."""
    surface = ('a plain pale grey smooth plastered wall' if s['key'] in ON_WALL
               else 'plain smooth mid-grey asphalt, seen from directly above,')
    return (f"Photograph of {surface} filling the whole frame from edge to edge, with {s['text']} on it: bold, "
            f"clearly visible and large, spreading over about two thirds of the frame.")


# Three wordings gave the same: a mark comes small and drawn (a ring for a tyre mark, a square for a patch),
# so the rounds already made are the last; marks are to be taken from whole worn surfaces instead.
cls('mark', 'decal', (1024, 1024), 8, MARKS, mark)

COVERS = [
    S('manhole_round', 'any', 'a round cast-iron manhole cover with a pattern of raised squares, with its ring frame'),
    S('manhole_old', 'eeu', 'an old worn round cast-iron sewer cover with radial ribs, rusty'),
    S('manhole_square', 'brit', 'a square cast-iron inspection cover with a diamond tread pattern'),
    S('manhole_concrete', 'any', 'a round concrete manhole lid with two lifting holes'),
    S('drain_grate', 'any', 'a rectangular cast-iron storm drain grate with bars'),
    S('drain_kerb', 'any', 'a short straight section of a narrow cast-iron channel drain grating, lying flat'),
    S('hatch_telecom', 'any', 'a rectangular steel telecom hatch cover with two halves'),
    S('valve_cover', 'any', 'a small round cast-iron water valve cover'),
    S('tree_grate', 'modern', 'a square cast-iron tree grate with a round hole in the middle'),
    S('plate_steel', 'any', 'a steel road plate with a raised tread pattern'),
]
cls('cover', 'object', (1024, 1024), 12, COVERS,
    lambda s, r: f"Photograph of {s['text']}, {r.choice(AGE)}.")
STYLE['cover'] = TOPDOWN

PLANTS = [
    S('tussock', 'any', 'a single tussock of long green grass'),
    S('tussock_dry', 'any', 'a single tussock of dry straw-coloured grass'),
    S('weeds', 'any', 'a clump of tall roadside weeds with burdock leaves'),
    S('nettle', 'any', 'a clump of stinging nettles'),
    S('wormwood', 'eeu', 'a clump of grey-green wormwood and tall dry stems'),
    S('reed', 'any', 'a clump of reeds with brown plumes'),
    S('cattail', 'any', 'a clump of cattails with brown heads'),
    S('fern', 'any', 'a single green fern'),
    S('heather', 'brit', 'a clump of purple flowering heather'),
    S('gorse', 'brit', 'a gorse bush with yellow flowers'),
    S('bush_round', 'any', 'a round clipped box bush'),
    S('bush_wild', 'any', 'a wild elder bush'),
    S('lilac', 'eeu', 'a lilac bush in flower'),
    S('rose_bush', 'any', 'a rose bush with red flowers'),
    S('hydrangea', 'ceu', 'a hydrangea bush with blue and pink flower heads'),
    S('thuja', 'eeu', 'a narrow conical thuja'),
    S('juniper', 'any', 'a low spreading juniper'),
    S('sunflower', 'eeu', 'a group of tall sunflowers'),
    S('hollyhock', 'eeu', 'a group of tall hollyhocks with pink and red flowers'),
    S('flowerbed', 'any', 'a clump of marigolds and petunias in flower'),
    S('tulips', 'ceu', 'a group of red and yellow tulips'),
    S('lavender', 'med', 'a lavender bush in flower'),
    S('oleander', 'med', 'an oleander bush with pink flowers'),
    S('agave', 'med', 'a large agave plant'),
    S('prickly_pear', 'med', 'a prickly pear cactus'),
    S('bougainvillea', 'med', 'a bougainvillea with deep pink flowers climbing'),
    S('yucca', 'usa', 'a yucca plant with a flower spike'),
    S('sagebrush', 'usa', 'a grey-green sagebrush'),
    S('tumbleweed', 'usa', 'a dry tumbleweed'),
    S('banana', 'swahili', 'a young banana plant'),
    S('palm_small', 'swahili', 'a small fan palm'),
    S('cassava', 'swahili', 'a cassava plant'),
    S('maize', 'any', 'a few stalks of maize with cobs'),
    S('vine', 'any', 'a grape vine on a wire trellis'),
    S('ivy', 'any', 'a sheet of green ivy climbing, wider at the bottom'),
    S('creeper_red', 'any', 'a sheet of red autumn Virginia creeper climbing'),
    S('pumpkins', 'eeu', 'a pumpkin plant with large leaves and orange pumpkins on the ground'),
    S('cabbage', 'eeu', 'a short row of cabbages'),
    S('potato', 'eeu', 'a short row of potato plants'),
    S('tomato', 'eeu', 'tomato plants tied to stakes'),
]
cls('plant', 'object', (1024, 1024), 6, PLANTS,
    lambda s, r: f"Photograph of {s['text']}, the whole plant seen from the side at eye level, every leaf sharp.")

PICTURES = [
    S('mural_geometric', 'any', 'an abstract flat graphic illustration of large overlapping geometric shapes in bright colours', WIDE),
    S('mural_nature', 'any', 'a flat graphic illustration of a forest with birds'),
    S('mural_sea', 'any', 'a flat graphic illustration of waves and fish in blue and white', WIDE),
    S('mural_soviet', 'eeu', 'a Soviet-era mosaic of abstract suns, wheat and geometric rays in small coloured tiles'),
    S('mural_flowers', 'eeu', 'a flat graphic illustration of large folk-style flowers in red, black and yellow'),
    S('mural_city', 'any', 'a flat graphic illustration of a stylised city skyline at sunset', WIDE),
    S('poster_concert', 'any', 'an abstract colourful photograph of stage lights'),
    S('poster_food', 'any', 'one appetising photograph of a burger and fries on a plain backdrop'),
    S('poster_coffee', 'any', 'one photograph of a cup of coffee and beans on a plain backdrop'),
    S('poster_travel', 'any', 'one photograph of a beach with a palm tree'),
    S('poster_mountain', 'any', 'one photograph of snowy mountains and a lake'),
    S('poster_car', 'any', 'one photograph of an unbranded generic car on a plain studio backdrop', WIDE),
    S('poster_fashion', 'any', 'one photograph of a pair of trainers on a plain colourful backdrop'),
    S('poster_fruit', 'any', 'one photograph of fresh fruit and vegetables on a plain backdrop', WIDE),
    S('poster_phone', 'any', 'one photograph of an unbranded smartphone on a plain gradient backdrop'),
    S('poster_circus', 'any', 'a flat graphic illustration of a striped circus tent and balloons'),
    S('poster_film', 'any', 'one dramatic photograph of a road at night'),
    S('poster_house', 'any', 'one photograph of a new apartment building against the sky', WIDE),
]
cls('picture', 'full', (896, 1152), 8, PICTURES,
    lambda s, r: f"{s['text'][0].upper()}{s['text'][1:]}. The image itself is the artwork, full bleed from edge to "
                 f"edge: no paper, no frame, no border, no wall, no surroundings.")


# Pink and purple flowers melt into a magenta background: these are asked on cyan.
# Small things lying on the ground, many in a picture and apart from one another: each is cut out and
# scattered by the generator over pavements, verges and yards (the marks asked on white came laid out in
# rows like this by themselves, which is exactly what a sheet of separate pieces needs).
SCATTER = (' They lie on a plain flat solid pure magenta #FF00FF background that shows between and around them. '
           'Seen perfectly straight down from directly above, orthographic. Every piece lies whole and apart from '
           'the others, none touching or overlapping, with clear background between them, the pieces spread over '
           'the whole picture. Flat even overcast daylight, no cast shadow. A real photograph, photorealistic, '
           'sharp focus. No text, no letters, no numbers, no logos, no labels. Nothing is magenta or pink.')
SCATTERS = [
    S('leaf_maple', 'any', 'about twenty fallen autumn maple leaves, yellow, orange and brown, of different sizes'),
    S('leaf_oak', 'any', 'about twenty dry brown fallen oak leaves, some curled'),
    S('leaf_birch', 'any', 'about thirty small yellow fallen birch and lime tree leaves'),
    S('leaf_poplar', 'eeu', 'about twenty fallen poplar and chestnut leaves, yellow-green and brown, some torn'),
    S('leaf_green', 'any', 'about twenty fresh green leaves torn off by wind, with short twigs'),
    S('leaf_plane', 'med', 'about fifteen large dry plane tree leaves, brown and ochre'),
    S('leaf_rot', 'any', 'about twenty dark wet rotting fallen leaves, almost black, flattened'),
    S('leaf_pile', 'any', 'six small flat heaps of fallen autumn leaves swept together, each heap separate'),
    S('needles', 'any', 'twelve small bunches of dry brown pine needles and a few pine cones'),
    S('cones', 'any', 'about fifteen pine and spruce cones, open and closed, brown and grey'),
    S('twigs', 'any', 'about fifteen broken dry twigs and small branches of different lengths, some with lichen'),
    S('bark', 'any', 'about twenty pieces of tree bark and wood chips'),
    S('chestnuts', 'ceu', 'about twenty horse chestnuts, acorns and their split husks'),
    S('seeds', 'any', 'about thirty maple seeds with wings, linden seeds and catkins'),
    S('petals', 'any', 'about forty fallen white and pale yellow blossom petals and small fallen flowers'),
    S('apples', 'eeu', 'about fifteen small fallen apples and pears, some bruised and half rotten'),
    S('pebbles', 'any', 'about thirty grey, brown and white pebbles and small stones of different sizes'),
    S('stones', 'any', 'about twelve rough angular grey fieldstones of different sizes, from fist-sized to head-sized'),
    S('chippings', 'any', 'ten small flat spills of grey crushed stone chippings and grit, each spill separate'),
    S('sand_drift', 'any', 'eight thin flat drifts of pale sand and dust with soft feathered edges, each separate'),
    S('soil_clods', 'any', 'about fifteen clods and crumbs of dark dry earth'),
    S('mud_splat', 'any', 'eight flat dried splats and smears of brown mud, each separate'),
    S('asphalt_bits', 'any', 'about fifteen broken chunks and crumbs of old black asphalt'),
    S('brick_bits', 'any', 'about fifteen broken pieces of red brick and bits of grey mortar'),
    S('concrete_bits', 'any', 'about fifteen broken lumps of grey concrete, some with a bit of rusty wire'),
    S('glass', 'any', 'about thirty small shards of broken green, brown and clear bottle glass'),
    S('butts', 'any', 'about twenty-five trodden cigarette ends and burnt matches'),
    S('caps', 'any', 'about twenty plain metal crown bottle caps and plastic bottle caps, some rusty and flattened'),
    S('cans', 'any', 'eight crushed and flattened plain aluminium drink cans without any print, dirty'),
    S('bottles', 'any', 'eight empty plain plastic bottles without labels, crushed and dirty, and a few plain glass bottles'),
    S('paper', 'any', 'about fifteen crumpled blank scraps of paper, blank torn cardboard and blank paper cups, dirty'),
    S('bags', 'any', 'eight crumpled plain plastic bags and food wrappers without any print, white, blue and black'),
    S('rags', 'any', 'eight dirty rags, a lost glove, a piece of rope and a bit of plastic sheet'),
    S('iron', 'any', 'about twenty rusty nails, bolts, washers, bits of wire and small pieces of scrap iron'),
    S('planks', 'any', 'eight short weathered grey wooden planks and broken boards, one with a rusty nail'),
    S('bricks', 'any', 'ten whole and half bricks, red and yellow, old, with mortar on them'),
    S('tyre_bits', 'any', 'eight torn pieces of black tyre tread and a strip of rubber'),
    S('hubcaps', 'any', 'four lost plain plastic car wheel covers, grey, scratched and dirty, without any badge'),
    S('grass_tufts', 'any', 'twelve small tufts of green grass seen from directly above, each tuft separate, its blades spreading out from the middle'),
    S('grass_dry', 'any', 'twelve small tufts of dry straw-coloured grass seen from directly above, each tuft separate'),
    S('dandelion', 'any', 'ten dandelion plants seen from directly above, flat rosettes of toothed leaves, some with a yellow flower'),
    S('plantain', 'any', 'ten broadleaf plantain rosettes and low weeds seen from directly above, flat on the ground'),
    S('clover', 'any', 'ten small patches of clover and daisies seen from directly above, each patch separate'),
    S('moss', 'any', 'twelve small cushions of green moss of different shapes, each separate'),
    S('weeds_crack', 'any', 'ten small weeds and grass blades that grow out of pavement cracks, seen from directly above, each plant separate'),
    S('nettles', 'eeu', 'eight low clumps of nettles, burdock leaves and goosefoot seen from directly above, each clump separate'),
    S('mushrooms', 'any', 'about fifteen wild mushrooms seen from directly above, brown and white caps'),
    S('thistle', 'med', 'eight dry thistles, spiny rosettes and tufts of dry Mediterranean herbs seen from directly above'),
    S('palm', 'swahili', 'six dry brown fallen palm fronds and a few coconut husks'),
    S('shells', 'swahili', 'about thirty seashells, bits of white coral and dry seaweed'),
    S('cactus_bits', 'usa', 'ten dry tumbleweed pieces, dry desert twigs and small pale desert stones'),
    S('snow_lumps', 'nordic', 'twelve lumps and small flat patches of dirty melting snow with grit on them'),
    S('puddle_leaves', 'any', 'six small flat dark wet patches of mud with wet leaves pressed into them, each patch separate'),
    S('feathers', 'any', 'about fifteen grey and white pigeon feathers and a few bread crumbs'),
]
cls('scatter', 'object', (1024, 1024), 6, SCATTERS, lambda s, r: f"Photograph of {s['text']}.")
STYLE['scatter'] = SCATTER

# More of the street and of the yard, as seamless materials (PLAN): what lies between the carriageway and the
# house, and the same asphalt at different ages, so that one street is not one sheet.
STREETS = [
    M('asphalt_sidewalk', 'eeu', 3, 'Old grey asphalt of a pavement, uneven, with fine cracks, sand and small stones pressed into it.'),
    M('asphalt_sidewalk_patch', 'eeu', 4, 'Old pavement asphalt with patches of newer black asphalt, sealed cracks and a little grass in the cracks.'),
    M('asphalt_yard', 'eeu', 4, 'Broken old asphalt of a yard with potholes filled with gravel, cracks with grass and dry mud.'),
    M('asphalt_gravel_edge', 'any', 3, 'Crumbling edge of old asphalt mixed with gravel, sand and dry grass stems.'),
    M('asphalt_seams', 'any', 5, 'Grey asphalt road surface with long sealed black tar seams and a few round core patches.'),
    M('asphalt_oil', 'any', 4, 'Grey parking lot asphalt with dark oil stains and tyre marks.'),
    M('asphalt_dusty', 'med', 4, 'Pale sun-bleached asphalt with fine dust, small cracks and bits of dry leaves.'),
    M('asphalt_wet_leaves', 'any', 3, 'Dark damp asphalt with scattered small yellow leaves and twigs pressed flat.'),
    M('asphalt_frost', 'nordic', 4, 'Old asphalt broken by frost, wide cracks, loose chippings and sand left from winter gritting.'),
    M('asphalt_red', 'ceu', 3, 'Red-brown asphalt of a cycle path, slightly worn, fine aggregate.'),
    M('concrete_yard', 'eeu', 4, 'Old cast concrete yard surface, cracked into large pieces, weeds in the cracks, rust stains.'),
    M('concrete_broom', 'usa', 3, 'Pale grey broom-finished concrete with a tooled joint, a few stains and hairline cracks.'),
    M('concrete_exposed', 'modern', 2, 'Exposed aggregate concrete paving, small rounded pebbles set in grey cement.'),
    M('paver_old_mix', 'eeu', 3, 'Old pavement of grey concrete paving blocks, some sunken and cracked, sand, moss and small weeds in the wide joints.'),
    M('paver_red_grey', 'ceu', 2, 'Pavement of small red and anthracite clay pavers laid in running bond, a little moss in the joints.'),
    M('paver_hex', 'eeu', 2, 'Pavement of old grey hexagonal concrete tiles, chipped corners, grass in the joints.'),
    M('paver_grass', 'any', 2, 'Parking surface of concrete grass pavers, a grid of square holes filled with grass and earth.'),
    M('paver_terracotta', 'med', 2, 'Pavement of old terracotta tiles and worn limestone slabs, dusty.'),
    M('paver_dutch', 'ceu', 2, 'Dutch street of dark red clinker bricks laid in herringbone, worn, sand in the joints.'),
    M('slab_big_worn', 'eeu', 4, 'Old pavement of large square concrete slabs half a metre across, cracked and tilted, earth and grass in the joints.'),
    M('granite_kerb_side', 'any', 2, 'Tightly laid rows of long grey granite kerbstones, rough hewn top, dirt in the joints.'),
    M('gutter_leaves', 'any', 2, 'Road gutter surface: dark asphalt with a layer of sand, wet leaves, small twigs and grit washed together.'),
    M('gutter_sand', 'any', 2, 'Asphalt at a kerb covered with a thin uneven layer of pale sand, dust and small stones.'),
    M('dirt_yard', 'eeu', 3, 'Trodden bare grey earth of a yard with small stones, bits of brick, sparse grass and plantain.'),
    M('dirt_path', 'any', 2, 'Trodden earth footpath surface, hard light brown, small roots and stones showing.'),
    M('dirt_wet', 'any', 3, 'Dark wet mud with tyre tread prints and small puddles.'),
    M('dirt_gravel', 'any', 3, 'Earth road surface with gravel pressed into it, brown and grey, a few tufts of grass.'),
    M('clay_cracked', 'med', 2, 'Dry ochre clay ground with fine cracks, small stones and dry herb stems.'),
    M('sand_play', 'any', 2, 'Sandpit sand with footprints, small sticks and a few leaves.'),
    M('gravel_weeds', 'any', 3, 'Grey gravel parking with patches of low weeds, moss and dry leaves.'),
    M('gravel_coarse', 'any', 2, 'Coarse grey and brown crushed stone with dust between the stones.'),
    M('bark_mulch', 'modern', 2, 'Brown bark mulch covering a flower bed.'),
    M('soil_bed', 'any', 2, 'Dark crumbly garden soil of a flower bed with small stones and a few dry leaves.'),
    M('soil_roots', 'any', 3, 'Bare compacted earth under a tree with roots showing, dry leaves and twigs.'),
    M('lawn_dandelions', 'any', 3, 'Green lawn grass with dandelion leaves, yellow dandelion flowers and clover, seen from directly above.'),
    M('lawn_daisies', 'ceu', 3, 'Short green lawn with many small white daisies, seen from directly above.'),
    M('lawn_dry', 'med', 3, 'Dry yellowed summer lawn with bare patches of dusty earth, seen from directly above.'),
    M('lawn_leaves', 'any', 3, 'Green lawn grass partly covered with yellow and brown fallen leaves, seen from directly above.'),
    M('lawn_tall', 'any', 3, 'Unmown tall green grass with seed heads, yarrow and plantain, seen from directly above.'),
    M('lawn_moss', 'nordic', 3, 'Mossy lawn, moss and short grass mixed, a few small leaves, seen from directly above.'),
    M('roadside_weeds', 'any', 3, 'Roadside verge of dusty low grass, wormwood, burdock leaves and bits of litter, seen from directly above.'),
    M('roadside_gravel_grass', 'any', 3, 'Road shoulder of grey gravel and sand with sparse dusty grass growing through, seen from directly above.'),
    M('verge_dry', 'med', 3, 'Dry roadside earth with pale stones, dry grass and thistle stems, seen from directly above.'),
    M('field_edge', 'any', 3, 'Field margin of wild grass with chamomile, cornflowers and clover, seen from directly above.'),
    M('tram_paving', 'ceu', 3, 'Granite setts between tram rails, dark, oily and dusty, regular rows.'),
    M('manhole_asphalt_ring', 'any', 3, 'Asphalt road surface with rough patched repairs of darker asphalt of irregular shapes and sealed cracks around them.'),
]
cls('street', 'tile', (1024, 1024), 10, STREETS, lambda s, r: s['text'])
STYLE['street'] = PLAN

ON_CYAN = {('plant', key) for key in ('heather', 'lilac', 'hydrangea', 'hollyhock', 'flowerbed', 'lavender', 'oleander',
                                      'bougainvillea')}


def jobs():
    """Every job, round by round."""
    out = []
    most = max(c['rounds'] for c in CLASSES.values())
    for k in range(most * 3):                       # three seeds of every variation: the best is kept
        for name, c in CLASSES.items():
            if k >= c['rounds'] * 3:
                continue
            for s in c['subjects']:
                ident = f"{name}-{s['key']}-{k:02d}"
                seed = int(hashlib.sha1(ident.encode()).hexdigest()[:8], 16)
                r = random.Random(seed)
                w, h = s.get('size') or c['size']
                prompt = c['make'](s, r) + STYLE.get(name, STYLE.get(c['kind'], ''))
                back = 'magenta' if c['kind'] == 'object' else None
                if (name, s['key']) in ON_CYAN:
                    back = 'cyan'
                    prompt = (prompt.replace('pure magenta #FF00FF', 'pure cyan #00FFFF')
                              .replace('is magenta or pink', 'is cyan or turquoise'))
                out.append({'id': ident, 'class': name, 'kind': c['kind'], 'key': s['key'], 'region': s['region'],
                            'k': k, 'seed': seed, 'w': w, 'h': h, 'metres': s.get('metres'), 'back': back,
                            'prompt': prompt})
    return out


if __name__ == '__main__':
    all_jobs = jobs()
    if '--count' in sys.argv:
        count = {}
        for j in all_jobs:
            count[j['class']] = count.get(j['class'], 0) + 1
        for name, n in count.items():
            print(f"{name:14} {len(CLASSES[name]['subjects']):4} subjects {n:6} jobs")
        print(f"{'all':14} {sum(len(c['subjects']) for c in CLASSES.values()):4} subjects {len(all_jobs):6} jobs")
    else:
        for j in all_jobs:
            print(json.dumps(j, ensure_ascii=False))
