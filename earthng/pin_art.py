"""What a map point looks like where OSM gives only its kind: monuments, street machines, posters.

Three things, all made with fal and kept out of Git in data/fal/pin (every call is logged by `um`
in a fal_manifest.jsonl beside its files); nothing is generated without an explicit --generate:

    models     a monument as a textured low-poly shape (a picture by Nano Banana 2, its model by
               Tripo H3.1): a statue, a bust, an obelisk, a stele, a memorial stone, an abstract
               sculpture. No real person, no inscription, no symbol: OSM says only that a monument
               stands here. generator.lua BLD.pinModel picks one by the point's memorial= or
               artwork_type= and stands it as a solid Forest prop.
    skins      fronts of what stood as a box of one colour: a kiosk, a cash machine, a payment
               terminal, a water booth, a parcel locker, a toilet booth, a street cabinet, the
               posters of an advertising column. One atlas, a front a cell (kind pin_skin).
    posters    what a billboard shows: pictures without a word or a brand (kind pin_poster).
    fronts     the glazed front of a shop by what it sells, a window bay and a door bay a class,
               without a word (kind pin_front; generator.lua BLD.FRONT.more): twelve classes beside
               the eight fast_storefront.py draws.
    pictures   what an info stand shows of its place's type: an engraving in one style for a mark
               of poi_types.py (kind pin_picture; generator.lua BLD.poiStand).
    rural      a wayside shrine, a village well, a spring as models (the same way as a monument),
               picked by the point's category (CATS).
    materials  surfaces for the tall and the plain: rusty tank steel, stained concrete, sooty
               brick, rubble stone, weathered wood, limewash (PATINA; kinds pin_<name>).

    .venv\\Scripts\\python.exe earthng\\pin_art.py --generate [--only statue_man,sa]   (paid)
    .venv\\Scripts\\python.exe earthng\\pin_art.py --build       the models' shapes, without any call
    .venv\\Scripts\\python.exe earthng\\pin_art.py --look out/pin/look     check sheets for the eye
    .venv\\Scripts\\python.exe earthng\\pin_art.py --lua         rewrite pin_lib.lua from what is there

What takes them: fast_art (the atlases and maps of the real pack, build()), fast_style (the kinds,
where ready()), build_mod.py (level_files(): the cooked models) and generator.lua through the
generated pin_lib.lua. A checkout without the sources builds a planet without them, and the
generator draws its boxes and info stands as before.
"""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess

import numpy as np
from PIL import Image

import fal_mesh
import fast_dds

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / 'data' / 'fal' / 'pin'
OUT = ROOT / 'data' / 'pin-art'
LUA = ROOT / 'mod/lua/ge/extensions/e2r/pin_lib.lua'
VERSION = '4'           # change whenever a file this module cooks or draws changes
DIR = 'art/pins'        # the models' folder in the level
MAT = 'e2r_pin_'

IMAGE_MODEL = 'fal-ai/nano-banana-2'
MESH_MODEL = 'tripo3d/h3.1/image-to-3d'
MATERIAL_MODEL = 'fal-ai/patina/material'

# --- monuments -----------------------------------------------------------------------------------
MODEL_STYLE = (' One single object alone, centered, the entire object visible from its base to its top with a margin, '
               'three-quarter front view from slightly above eye level. Isolated on a plain light grey seamless '
               'background, flat even overcast daylight, no cast shadow, no ground, no grass, no trees, no people '
               'around it, no fence. No text, no letters, no numbers, no inscriptions, no plaques with writing, no '
               'emblems, no stars, no flags, no religious or political symbols. Photorealistic, weathered by decades '
               'outdoors.')
# name: (height m, faces, prompt). The figure is nobody: a monument OSM names only by its kind.
MODELS = {
    'statue_man': (4.6, 3000, 'A public monument: a dark bronze statue of a standing man in a long coat, his hands at '
                              'his sides, on a tall rectangular pedestal of polished red granite with a stepped base.'),
    'statue_woman': (4.2, 3000, 'A public monument: a pale grey stone statue of a standing woman in a long dress holding '
                                'a sheaf of wheat, on a rectangular pedestal of grey granite blocks.'),
    'bust_bronze': (1.05, 2400, 'A public monument: a dark bronze bust of a man with a moustache, head and shoulders, on '
                               'a tall narrow square column of polished dark red granite.'),
    'bust_stone': (2.4, 2400, 'A public monument: a light grey concrete bust of a man, head and shoulders, on a square '
                              'pedestal of whitewashed concrete with a low step, a little chipped.'),
    'obelisk': (7.0, 2000, 'A public monument: a tall slender four-sided obelisk of grey granite with a pointed top, on '
                           'a square stepped base of three granite steps.'),
    'stele': (3.2, 2000, 'A memorial stele: an upright rectangular slab of rough-hewn dark grey granite with one '
                         'polished blank face, on a low wide concrete base with two bunches of flowers laid at its foot.'),
    'memorial_stone': (1.5, 2000, 'A memorial stone: a large natural rounded boulder of pink-grey granite with a small '
                                  'blank bronze plate fixed to its front, on a low base of cobblestones.'),
    'memorial_wall': (2.4, 2400, 'A memorial: a long low wall of polished black granite slabs with a row of blank '
                                 'plates, a wreath of flowers leaning against it, on a base of grey paving, wide and low.'),
    'stone_cross': (3.0, 2000, 'A memorial: a tall plain stone cross of rough grey sandstone, thick and heavy, on a '
                               'mound of field stones set in mortar.'),
    'column': (9.0, 2400, 'A public monument: a tall classical stone column with a fluted shaft and a capital, a '
                          'gilded sphere on its top, on a square pedestal with three steps.'),
    'abstract_steel': (3.4, 2400, 'A modern public sculpture: an abstract form of wide twisted ribbons of brushed '
                                  'stainless steel curling upwards, on a low square plinth of concrete.'),
    'abstract_bronze': (2.4, 2400, 'A modern public sculpture: an abstract rounded organic form of green-patinated bronze '
                                   'with a large hole through it, smooth and massive, on a low round plinth of stone.'),
}
# The rural roadside set: what a village and a country road have, by the point's category. A cross
# on a shrine is the thing itself here; thin parts (a chain, a rope) are asked away: the model has
# two thousand triangles.
RURAL_STYLE = (' One single object alone, centered, the entire object visible from its base to its top with a margin, '
               'three-quarter front view from slightly above eye level. Isolated on a plain light grey seamless '
               'background, flat even overcast daylight, no cast shadow, no ground, no grass, no trees, no people, no '
               'fence round it. No text, no letters, no numbers, no inscriptions. Solid and chunky, every part thick '
               'and sturdy: no chains, no ropes, no wires, no thin rods. Photorealistic, weathered by decades outdoors.')
RURAL = {
    'shrine_white': (3.0, 2400, 'A small roadside chapel shrine of a Ukrainian village: a square whitewashed brick '
                                'pillar house on a stone step, an arched niche with a small closed glazed door in its '
                                'front, a pyramid roof of blue painted sheet metal with a small plain cross on its top.'),
    'shrine_pillar': (2.6, 2400, 'A wayside shrine: a thick square pillar of grey fieldstone masonry with a deep arched '
                                 'niche near its top holding a bunch of flowers, under a small gabled roof of wooden '
                                 'shingles.'),
    'well_log': (2.5, 2400, 'A village draw well: a square well head of thick weathered logs with a wooden lid on it, a '
                            'gabled roof of wooden shingles on two thick posts over it, a thick wooden windlass roller '
                            'with a crank handle between the posts.'),
    'well_house': (2.2, 2400, 'A village well of Ukraine: a closed square well house of wooden boards painted light '
                              'blue with a small double door in its front, a gabled roof of grey sheet metal, one '
                              'short thick straight iron crank handle on its side wall, on a low concrete ring base. '
                              'No wheel, no ornament, no carved or painted pattern anywhere.'),
    'spring_wall': (1.4, 2000, 'A roadside spring: a low thick retaining wall of mossy field stones with a short thick '
                               'iron pipe in its middle, a rectangular stone trough full of water below the pipe, two '
                               'stone steps before it, wide and low.'),
    'spring_roof': (2.4, 2400, 'A spring with a shelter: a round concrete well ring full of clear water under a small '
                               'four-post wooden shelter with a pyramid roof of wooden shingles, a thick wooden bench '
                               'at its side, on a base of stone slabs.'),
}
MODELS.update(RURAL)
WIDE = ('memorial_wall', 'spring_wall')       # pictures asked for in landscape
# a point's category -> the models it may take (generator.lua BLD.pinModel; a cross: one in three,
# the rest stay the drawn wooden ones)
CATS = {'shrine': ('shrine_white', 'shrine_pillar'), 'well': ('well_log', 'well_house'),
        'spring': ('spring_wall', 'spring_roof'), 'cross': ('stone_cross',)}
# the turn (degrees about z) that brings a cooked model's front to -y: read off the --look sheet,
# since Tripo's model comes out at any yaw
# a model that came without the pedestal of its picture: (side m, height m, surface) of the one the
# generator draws under it (BLD.pin), the model's height above being its own
PLINTH = {'bust_bronze': (.62, 1.75, 'pin_concrete')}
YAW = {name: -90 for name in MODELS}       # Tripo H3.1 has kept the picture's front to +x every time
# Which model a point takes (generator.lua BLD.pinModel): the value of memorial= or artwork_type=,
# then of historic= / man_made= / tourism=; the first list that is there, a model by the point's id.
# A plaque is on a wall already (BLD.poiInfo); vehicles on plinths are left to their info stand.
PICK = {
    'statue': ('statue_man', 'statue_woman'), 'bust': ('bust_bronze', 'bust_stone'), 'obelisk': ('obelisk',),
    'stele': ('stele',), 'stone': ('memorial_stone',), 'war_memorial': ('stele', 'memorial_wall', 'obelisk'),
    'cross': ('stone_cross',), 'sculpture': ('abstract_steel', 'abstract_bronze', 'statue_woman'),
    'installation': ('abstract_steel', 'abstract_bronze'), 'monument': ('statue_man', 'column', 'obelisk', 'statue_woman'),
    'memorial': ('stele', 'memorial_stone', 'bust_stone', 'memorial_wall'), 'artwork': ('abstract_bronze', 'abstract_steel'),
}
SKIP = ('plaque', 'tank', 'aircraft', 'locomotive', 'railway_car', 'vehicle', 'ship', 'ghost_bike', 'stolperstein', 'bench',
        'mural', 'graffiti', 'painting', 'mosaic', 'relief', 'street_art', 'tree', 'blue_plaque')

# --- skins ---------------------------------------------------------------------------------------
SHEET_STYLE = (' Each one isolated on a plain flat solid pure magenta #FF00FF background, with wide clear magenta gaps '
               'between them: nothing touches or overlaps its neighbour. Orthographic perfectly frontal view, no '
               'perspective, flat even overcast light, photorealistic, used and a little weathered. Only the objects '
               'themselves, each filling its cell as one upright rectangle: no wall behind them, no ground, no cast '
               'shadows. Absolutely no text, no letters, no numbers, no logos, no brand marks, no labels anywhere: '
               'screens are dark and blank, stickers and posters are plain shapes of colour. Nothing in the picture '
               'is magenta or pink except the background.')
_GRID = 'Sprite sheet: a strict grid of {c} columns and {r} rows showing {n} different {what}'
# name: (columns, rows, prompt, cells in reading order as (cell, width m, height m)[, pick]).
# pick: {row: (objects the sheet has in that row, which of them are the cells)} where the model
# drew more than it was asked for.
SKINS = {
    'sa': (4, 2, _GRID.format(c=4, r=2, n=8, what='street machines and booths of a European city, each seen exactly from '
           'the front.') + ' Row 1: a freestanding outdoor bank cash machine, a grey steel cabinet with a small dark '
           'screen, a keypad shelf and a card slot; an orange self-service payment terminal with a large dark touch '
           'screen and a coin slot; a blue and white drinking water vending booth with a steel tap niche in its '
           'middle; a dark red coffee vending machine with a glass panel and a cup niche. Row 2: a wide grey parcel '
           'locker, a wall of many square steel compartment doors with a small dark screen in the middle; a blue '
           'plastic portable toilet booth with its closed door; a grey street electrical cabinet of two steel doors '
           'with vents, scratched and with torn sticker remains; a public payphone under a clear plastic hood on a '
           'steel panel.',
           [('atm', .76, 1.75), ('terminal', .56, 1.65), ('water', 1.1, 2.2), ('coffee', .8, 1.85),
            ('locker', 2.6, 2.0), ('toilet', 1.2, 2.25), ('cabinet', 1.1, 1.3), ('phone', .7, 1.0)],
           # (the sheet came with six machines in its first row: the first four are the ones asked for)
           {0: (6, (0, 1, 2, 3))}),
    'sb': (4, 2, _GRID.format(c=4, r=2, n=8, what='walls of small street kiosks and street objects of an Eastern '
           'European city, each seen exactly from the front as a flat facade.') + ' Row 1: the front of a white sheet-'
           'metal newspaper kiosk, a wide glass showcase full of magazines and small goods over a narrow counter; '
           'the front of a green snack kiosk with a serving window, shelves of drinks and packets behind the glass '
           'and a small counter; the front of a closed kiosk, a grey roller shutter fully down in a blue sheet-metal '
           'frame; the plain side wall of a kiosk, cream painted sheet metal with a small barred window and rust at '
           'the bottom. Row 2: a wide strip of an advertising column covered edge to edge with overlapping paper '
           'posters, colourful concert and theatre posters as blank shapes and photographs; a wide strip of an old '
           'advertising column with torn layered paper posters and bare patches; a glass-fronted snack and drinks '
           'vending machine full of bottles and packets; a small green street cabinet with a graffiti scribble.',
           [('kiosk_a', 2.6, 2.5), ('kiosk_b', 2.6, 2.5), ('kiosk_shut', 2.6, 2.5), ('kiosk_side', 2.0, 2.5),
            ('column_a', 3.5, 2.2), ('column_b', 3.5, 2.2), ('snack', .9, 1.85), ('cabinet_b', 1.1, 1.3)], None),
}
CELL_PX, CELL_GUTTER, CELL_COLS = 512, 6, 4

# --- posters -------------------------------------------------------------------------------------
POSTER_STYLE = (' Each poster is a wide landscape rectangle, twice as wide as tall, a clean modern advertising '
                'photograph on its own plain coloured backdrop with generous empty space. The four posters are '
                'separated from each other and from the picture\'s edges by wide bands of plain flat solid pure '
                'magenta #FF00FF. Absolutely no text, no letters, no numbers, no logos, no brand names, no price tags, '
                'no watermarks anywhere. No faces of people. Nothing inside a poster is magenta or pink.')
_FOUR = 'A sheet of four different outdoor billboard advertising posters in a strict grid of 2 columns and 2 rows. '
POSTERS = {
    'pa': _FOUR + 'Top left: fresh golden bread loaves and croissants on a warm cream backdrop. Top right: a steaming '
          'white cup of coffee with scattered coffee beans on a dark brown backdrop. Bottom left: a heap of ripe '
          'vegetables and fruit, tomatoes, peppers, apples and greens, on a light green backdrop. Bottom right: a '
          'pizza on a wooden board with basil on a dark slate backdrop.',
    'pb': _FOUR + 'Top left: a sunny sea beach with straw umbrellas and turquoise water. Top right: snowy mountain '
          'peaks under a deep blue sky with a small wooden chalet. Bottom left: a new white apartment block with '
          'balconies and a green courtyard under a clear sky. Bottom right: a cosy living room with a mustard yellow '
          'sofa and a floor lamp on a pale grey backdrop.',
    'pc': _FOUR + 'Top left: a new car tyre and a shiny alloy wheel on a bright yellow backdrop. Top right: open cans '
          'of paint in rainbow colours with brushes on a white backdrop. Bottom left: a modern smartphone with '
          'abstract colourful waves on its screen on a deep blue backdrop. Bottom right: a pair of bright orange '
          'running shoes on a light blue backdrop.',
    'pd': _FOUR + 'Top left: a bouquet of red and yellow tulips on a soft white backdrop. Top right: a jar of golden '
          'honey with a wooden dipper before a field of sunflowers. Bottom left: an abstract composition of large '
          'overlapping circles and stripes in blue and yellow. Bottom right: a concert stage with beams of coloured '
          'light and the dark silhouettes of raised hands.',
}
POSTER_PX = (1024, 512)     # a cell of the posters' atlas: a 6 x 3 m board
POSTER_COLS = 4

# --- shop fronts -----------------------------------------------------------------------------------
FRONT_STYLE = (' Every one of the eight is a square section, 3 metres wide and 3 metres tall, of the glazed ground-'
               'floor front of a small shop in a European city, seen exactly from the front: a painted aluminium frame '
               'all round it, a low solid plinth at its bottom, a narrow plain blank fascia strip at its top, the lit '
               'room of the shop seen through the clean glass. Each one isolated on a plain flat solid pure magenta '
               '#FF00FF background, with wide clear magenta gaps between them: nothing touches or overlaps its '
               'neighbour. Orthographic perfectly frontal view, no perspective, flat even overcast daylight. Every one is '
               'a real photograph with real glass, real goods and real light: not an illustration, not a drawing, '
               'not a cartoon, no outlines. No wall round them, no pavement, no people, no cast shadows. Absolutely no text, no '
               'letters, no numbers, no logos, no brand marks, no price tags, no signs, no stickers, no posters anywhere: the fascia '
               'strips are blank, the glass is bare. Nothing in the picture is magenta or pink except the '
               'background.')
_FRONTS = ('Photographic sprite sheet: a strict grid of 4 columns and 2 rows of photographs of the fronts of four '
           'different shops. Row 1: the '
           'display window bays of the four shops. Row 2: the entrance bays of the same four shops in the same order, '
           'each with a glazed door in its middle and a narrow fixed glass panel at each side, in the same frame '
           'colour as its window above, the same room with the same goods behind it. The four shops, left to right: ')
# sheet: (prompt, its four classes left to right). A class's cells in the atlas: window, then door.
FRONTS = {
    'fa': (_FRONTS + 'a clothes shop with a dark grey frame, mannequins in coats and dresses and a rail of clothes; a '
           'shoe shop with a white frame, shelves of shoes, boots and handbags; a hairdresser and beauty salon with a '
           'black frame, chairs before lit mirrors and shelves of bottles; a flower shop with a dark green frame, '
           'buckets of cut flowers and potted plants.', ('clothes', 'shoes', 'beauty', 'florist')),
    'fb': (_FRONTS + 'an electronics shop with a blue frame, phones, laptops and a television on white shelves; a '
           'bakery with a warm brown wooden frame, shelves of bread loaves and cakes on stands; a butcher and '
           'delicatessen with a dark red frame, a glass counter of sausages and cheeses and hanging salami; a bookshop '
           'with a bottle green frame, stacks of books without titles, a globe and stationery.',
           ('electronics', 'bakery', 'butcher', 'books')),
    'fc': (_FRONTS + 'a hardware shop with an orange frame, tools on a board, cans of paint and a ladder; a furniture '
           'shop with an anthracite frame, a sofa, an armchair and a floor lamp; a jeweller and optician with a black '
           'and gold frame, small lit stands of watches, rings and spectacles; a toy shop with a yellow frame, teddy '
           'bears, toy cars, balloons and coloured blocks.', ('hardware', 'furniture', 'jewelry', 'toys')),
    # what a Kyiv block's ground floor holds most beside groceries and chemists (19.12, Pryluzhna)
    'fd': (_FRONTS + 'a pet shop with a bright green frame, bags of pet food stacked on shelves, a bird cage, fish tanks '
           'and pet toys; a wine and spirits shop with a dark burgundy frame, rows of wine and spirit bottles on '
           'lit wooden shelves; a greengrocer with a dark green frame, wooden crates of apples, oranges, tomatoes, '
           'cucumbers and cabbages stacked behind the glass; a household and cosmetics drugstore with a white and '
           'light blue frame, bright shelves of shampoo bottles, detergents, toothpaste and soap.',
           ('pet', 'alcohol', 'greengrocer', 'chemist')),
}
# --- the doors and plinths of blocks of flats ----------------------------------------------------------
# (19.12, the user drove Pryluzhna: "entrances are badly missing", "framing and details on the lower
# part of the houses would help a lot") A sheet of four stair doors and four plinth strips as a
# Kyiv block of the 1960s-90s has them; their cells follow the fronts' in the same atlas (kind
# pin_front, unlit by night). generator.lua YARD.porch shows a door over its landing,
# YARD.plinth a strip along a yard wall's foot.
ENTRY_STYLE = (' Each one isolated on a plain flat solid pure magenta #FF00FF background, with wide clear magenta gaps '
               'between them: nothing touches or overlaps its neighbour. Orthographic perfectly frontal view, no '
               'perspective, flat even overcast daylight. Every one is a real photograph of a real worn surface: not '
               'an illustration, not a drawing, not a cartoon, no outlines. No people, no cast shadows, no plants, no '
               'ground, no pavement. Absolutely no text, no letters, no numbers, no logos, no signs, no stickers, no '
               'graffiti, no posters. Nothing in the picture is magenta or pink except the background.')
ENTRIES = {
    'ea': ('Photographic sprite sheet: a strict grid of 4 columns and 2 rows. Row 1: four tall upright pictures, '
           'each exactly one stair entrance door of a Soviet-era block of flats in Kyiv with its steel frame and a '
           'narrow strip of the wall reveal round it, filling the picture from the threshold to just above the frame, '
           'about 1.4 m wide and 2.4 m tall: a brown painted steel door with a small wired glass window high up '
           'and a grey intercom keypad box on the frame at the right; a dark green painted steel door with a small '
           'barred window and an intercom panel beside the handle; a newer grey powder-coated steel door with a '
           'narrow vertical glass strip and a steel intercom panel; an old double door of wooden boards painted '
           'dark red-brown, a little scuffed, with a small transom window above. Row 2: four long low strips, each '
           'about 3 m long and 0.9 m tall, the plinth at the foot of a block of flats seen straight on: grey cast '
           'concrete with a small square basement vent covered by a rusty steel grille in its middle; grey-brown '
           'square ceramic tiles with a few chipped ones and a small vent with a grille; rough plaster painted dark '
           'grey, weathered, with a small barred basement window; brown-grey granite slab cladding with a small '
           'square vent.', ('door_brown', 'door_green', 'door_grey', 'door_wood'), ('plinth_concrete', 'plinth_tile',
           'plinth_paint', 'plinth_dark', 'plinth_green', 'plinth_stone'),
           # (the model drew the strips as two rows of three: rows of the sheet -> (objects, the ones taken))
           {1: (3, [0, 1, 2]), 2: (3, [0, 1, 2])}),
}


def entry_cells():
    """The doors' and plinths' names in the atlas's order, after the fronts' cells."""
    return [name for _, doors, plinths, _ in ENTRIES.values() for name in (*doors, *plinths)]


# the value of shop= (or amenity=) -> a class of the sheets above
FRONT_TAGS = {
    'clothes': ('clothes', 'boutique', 'fashion', 'fashion_accessories', 'tailor', 'fabric', 'second_hand', 'sports',
                'dry_cleaning', 'laundry'),
    'shoes': ('shoes', 'bag', 'leather', 'shoe_repair'),
    'beauty': ('hairdresser', 'beauty', 'cosmetics', 'perfumery', 'tattoo'),
    'florist': ('florist',),
    'electronics': ('electronics', 'mobile_phone', 'computer', 'appliance', 'hifi', 'telecommunication', 'photo'),
    'bakery': ('bakery', 'pastry', 'confectionery', 'chocolate'),
    'butcher': ('butcher', 'seafood', 'deli', 'cheese', 'dairy'),
    'books': ('books', 'stationery', 'newsagent', 'copyshop', 'art'),
    'hardware': ('hardware', 'paint', 'houseware', 'trade', 'electrical', 'bathroom_furnishing'),
    'furniture': ('furniture', 'interior_decoration', 'bed', 'kitchen', 'carpet', 'curtain', 'lighting'),
    'jewelry': ('jewelry', 'optician', 'watches', 'pawnbroker', 'money_lender'),
    'toys': ('toys', 'baby_goods', 'gift', 'games', 'variety_store'),
    'pet': ('pet', 'veterinary', 'pet_grooming'),
    'alcohol': ('alcohol', 'wine', 'beverages'),
    'greengrocer': ('greengrocer', 'farm', 'frozen_food', 'health_food', 'spices', 'tea', 'coffee'),
    'chemist': ('chemist', 'medical_supply', 'herbalist', 'household_linen'),
}
FRONT_PX, FRONT_COLS = 512, 4       # a bay a cell, as fast_storefront's
# the fascia a named shop of a class writes its name on: a plain sign's cell of the brands' atlas
# (generator.lua BLD.SHOP.service: 64 charcoal, 66 blue, 68 green, 69 navy, 70 brown)
FRONT_BANDS = {'clothes': 64, 'shoes': 69, 'beauty': 64, 'florist': 68, 'electronics': 66, 'bakery': 70,
               'butcher': 70, 'books': 68, 'hardware': 64, 'furniture': 64, 'jewelry': 64, 'toys': 66,
               'pet': 68, 'alcohol': 70, 'greengrocer': 68, 'chemist': 66}

# --- pictures for the info stands ------------------------------------------------------------------
PICTURE_STYLE = (' Every illustration is a square card of cream-coloured paper with a thin dark brown line border, and '
                 'all of them are drawn in exactly the same style: a detailed vintage engraving in dark sepia-brown '
                 'ink with fine cross-hatching, like a plate of an old encyclopedia, one subject filling its card. The '
                 'cards are separated from each other and from the picture\'s edges by wide bands of plain flat solid '
                 'pure magenta #FF00FF. Absolutely no text, no letters, no numbers, no captions, no signatures. '
                 'Nothing on a card is magenta or pink.')
_CARDS = ('A sheet of ten different square illustrations for the information boards of a travel guide, in a strict grid '
          'of 5 columns and 2 rows. In reading order: ')
# sheet: (its ten marks of poi_types.py in reading order, what each shows). Nothing military: a
# tank on a plinth keeps its pictogram.
PICTURES = {
    'ia': (('pass', 'spring', 'waterfall', 'cave', 'rock', 'view', 'castle', 'gate', 'manor', 'ruins'),
           'a mountain pass, a road winding up between two rocky peaks; a natural spring, water running from a pipe in '
           'a mossy stone wall into a trough; a waterfall dropping over a rock ledge into a pool among firs; the dark '
           'mouth of a cave in a limestone cliff; a tall weathered rock outcrop standing on a hill; a viewpoint, a '
           'railing and a bench on a cliff edge over a wide river valley; a medieval stone castle with towers and '
           'battlements on a hill; an old city gate, an arched gateway through a stone tower; a country manor house '
           'with columns and a pediment among old trees; ruined stone walls with an empty arched window, overgrown.'),
    'ib': (('dig', 'monument', 'memorial', 'statue', 'bust', 'cross', 'plane', 'locomotive', 'windmill', 'lighthouse'),
           'an archaeological excavation, trenches with exposed stone foundations and clay pots; a tall monument '
           'column on a stepped base in a town square; a rough memorial boulder with a wreath of flowers laid at its '
           'foot; a statue of a standing figure in a long coat on a pedestal; a sculpted bust on a tall narrow '
           'pedestal; a wayside wooden cross under a small roof beside a country road; a small propeller sports '
           'aeroplane standing on a grass airfield; an old steam locomotive seen from the side; a wooden windmill '
           'with four sails on a hill; a lighthouse on a rocky shore.'),
    'ic': (('tower', 'sculpture', 'star', 'paw', 'wheel', 'info', 'tree', 'flower', 'stadium', 'boat'),
           'an old brick water tower with a wide tank at its top; an abstract modern sculpture of curved forms on a '
           'plinth in a park; an ornate old town hall with a clock tower on a square; a giraffe and an elephant in a '
           'zoo; a Ferris wheel and a carousel of an amusement park; a wooden information board with a blank map '
           'under a small roof beside a path; a park alley of old trees with a bench; a formal garden of flower beds '
           'round a fountain; a football stadium with stands and floodlight masts; a river ferry carrying two cars '
           'at a landing.'),
}
# a card of the atlas (squeezed into a power of two; the stand draws it PICTURE_ASPECT wide a metre tall)
PICTURE_PX, PICTURE_COLS, PICTURE_ASPECT = (256, 512), 8, .73

# --- materials -----------------------------------------------------------------------------------
MATERIAL_STYLE = (' Seamless tileable material texture photographed perfectly straight-on, orthographic, flat even '
                  'overcast light, no shadows, no perspective, no objects, no text, no markings.')
# kind: (metres a repeat, roughness, mean sRGB luma the colour map is brought to, prompt)
MATERIALS = {
    'pin_rust': (2.5, .78, 96, 'Old riveted steel plates of a water tank, silver-grey paint almost gone, covered with '
                               'brown and orange rust in vertical streaks, rows of rivets and welded seams between plates.'),
    'pin_steel': (3.0, .55, 168, 'Welded steel plates of a large storage tank painted off-white, horizontal and vertical '
                                 'weld seams, light rust streaks running down from the seams, dust.'),
    'pin_concrete': (3.0, .9, 132, 'Old board-formed cast concrete wall, grey, with horizontal formwork lines, dark rain '
                                   'stains running down, a few hairline cracks and patches of moss-green tint.'),
    'pin_brick': (1.6, .9, 92, 'Old dark red brick masonry of a factory chimney, soot-darkened uneven bricks in running '
                               'bond, grey mortar joints, some bricks blackened, some chipped.'),
    'pin_stone': (1.4, .92, 118, 'Rubble masonry wall of rough field stones of grey and brown-grey granite and sandstone '
                                 'of mixed sizes set in pale lime mortar, weathered, a little lichen.'),
    'pin_wood': (1.2, .88, 98, 'Old weathered wooden planks laid side by side, vertical grain, grey-brown sun-bleached '
                               'wood with deep cracks, knots and darker water stains, narrow gaps between the planks.'),
    'pin_white': (2.0, .86, 196, 'Old whitewashed lime plaster wall, chalky white with faint grey stains, fine cracks '
                                 'and a few small spots where the plaster has flaked.'),
}


def um(*args):
    """One `um fal` call (it downloads the outputs and logs the call beside them)."""
    exe = shutil.which('um')
    if not exe:
        raise SystemExit('`um` (universal-modder) is not on PATH: it makes and logs the fal calls')
    subprocess.run([exe, 'fal', *args], check=True, cwd=str(ROOT))


def found(folder, stem, suffixes=('.png', '.jpg', '.webp')):
    for suffix in suffixes:
        hit = folder / (stem + suffix)
        if hit.is_file():
            return hit


def sheet_of(name):
    return found(SRC / 'sheet', name)


def material_ready(name):
    return all((SRC / 'mat' / f'{name}_{role}.png').is_file() for role in ('color', 'normal'))


def ready():
    """Every sheet and material the kinds draw from is there (fast_style declares the kinds then)."""
    return (all(sheet_of(name) for name in list(SKINS) + list(POSTERS) + list(FRONTS) + list(PICTURES) + list(ENTRIES))
            and all(material_ready(name) for name in MATERIALS))


def generate(only=None, pictures=False):
    """Paid fal calls for the sources that are missing. Returns what was made. pictures: stop a
    model at its picture (to look at it before its model is paid for)."""
    made = []
    wanted = lambda name: not only or name in only
    for name, (_, _, prompt, _, _) in SKINS.items():
        if wanted(name) and not sheet_of(name):
            um('image', prompt + SHEET_STYLE, '--model', IMAGE_MODEL, '--res', '2K', '--aspect', '16:9',
               '--out', str(SRC / 'sheet'), '--name', name)
            made.append(name)
    for name, prompt in POSTERS.items():
        if wanted(name) and not sheet_of(name):
            um('image', prompt + POSTER_STYLE, '--model', IMAGE_MODEL, '--res', '2K', '--aspect', '16:9',
               '--out', str(SRC / 'sheet'), '--name', name)
            made.append(name)
    for name, (prompt, _) in FRONTS.items():
        if wanted(name) and not sheet_of(name):
            um('image', prompt + FRONT_STYLE, '--model', IMAGE_MODEL, '--res', '2K', '--aspect', '16:9',
               '--out', str(SRC / 'sheet'), '--name', name)
            made.append(name)
    for name, (prompt, _, _, _) in ENTRIES.items():
        if wanted(name) and not sheet_of(name):
            um('image', prompt + ENTRY_STYLE, '--model', IMAGE_MODEL, '--res', '2K', '--aspect', '16:9',
               '--out', str(SRC / 'sheet'), '--name', name)
            made.append(name)
    for name, (_, prompt) in PICTURES.items():
        if wanted(name) and not sheet_of(name):
            um('image', _CARDS + prompt + PICTURE_STYLE, '--model', IMAGE_MODEL, '--res', '2K', '--aspect', '16:9',
               '--out', str(SRC / 'sheet'), '--name', name)
            made.append(name)
    for name, (_, _, _, prompt) in MATERIALS.items():
        if wanted(name) and not material_ready(name):
            tmp = SRC / 'mat' / 'tmp' / name
            tmp.mkdir(parents=True, exist_ok=True)
            um('run', MATERIAL_MODEL, 'prompt=' + prompt + MATERIAL_STYLE, 'image_size=square_hd',
               'maps:=["basecolor","normal","roughness","height"]', 'enable_prompt_expansion:=false',
               '--out', str(tmp), '--name', name)
            for suffix, role in (('', 'lit'), ('_2', 'color'), ('_3', 'normal'), ('_4', 'rough'), ('_5', 'height')):
                shutil.move(tmp / f'{name}{suffix}.png', SRC / 'mat' / f'{name}_{role}.png')
            log = tmp / 'fal_manifest.jsonl'
            if log.exists():
                with (SRC / 'mat' / 'fal_manifest.jsonl').open('a', encoding='utf8') as book:
                    book.write(log.read_text(encoding='utf8'))
            made.append(name)
    for name, (height, faces, prompt) in MODELS.items():
        if not wanted(name):
            continue
        picture = found(SRC / 'img', name)
        if not picture:
            um('image', prompt + (RURAL_STYLE if name in RURAL else MODEL_STYLE), '--model', IMAGE_MODEL,
               '--out', str(SRC / 'img'), '--name', name, '--aspect', '4:3' if name in WIDE else '3:4')
            picture = found(SRC / 'img', name)
            made.append(name + ' (picture)')
        if not pictures and not (SRC / 'mesh' / f'{name}.glb').is_file():
            um('run', MESH_MODEL, f'image_url=@{picture}', f'face_limit:={faces}', 'pbr:=false', 'texture:=true',
               'texture_quality=standard', '--out', str(SRC / 'mesh'), '--name', name)
            made.append(name + ' (model)')
    return made


# --- cutting a sheet -----------------------------------------------------------------------------
def _runs(mask, least):
    out, start = [], None
    for k, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = k
        elif not v and start is not None:
            if k - start >= least:
                out.append((start, k))
            start = None
    return out


def _magenta(im):
    r, g, b = im[..., 0], im[..., 1], im[..., 2]
    return (r > 150) & (b > 150) & (g < 120) & ((r + b) // 2 - g > 70)


def cut(path, cols, rows, fill=True, pick=None):
    """The objects of a sheet in reading order, each tight on its own edge (RGB arrays). fill: the
    magenta that is left inside an object's box (its corners, what bled into its edge) takes the
    object's own middle colour; a poster keeps every texel."""
    im = np.asarray(Image.open(path).convert('RGB')).astype(np.int32)
    bg = _magenta(im)
    bands = _runs((~bg).mean(axis=1) > .04, 40)
    bands = sorted(sorted(bands, key=lambda q: q[0] - q[1])[:rows])
    if len(bands) != rows:
        raise ValueError(f'{path.name}: {len(bands)} rows of cells, expected {rows}')
    out = []
    for row, (y0, y1) in enumerate(bands):
        spans = _runs((~bg[y0:y1]).mean(axis=0) > .04, 40)
        if pick and row in pick:
            count, take = pick[row]
            if len(spans) != count:
                raise ValueError(f'{path.name}: {len(spans)} objects in row {row}, its pick expects {count}')
            spans = [spans[k] for k in take]
        else:
            spans = sorted(sorted(spans, key=lambda q: q[0] - q[1])[:cols])
        if len(spans) != cols and not (pick and row in pick):
            raise ValueError(f'{path.name}: {len(spans)} cells in row {row}, expected {cols}')
        for x0, x1 in spans:
            part = ~bg[y0:y1, x0:x1]
            ys, xs = np.where(part.mean(axis=1) > .5)[0], np.where(part.mean(axis=0) > .5)[0]
            cy0, cy1, cx0, cx1 = y0 + ys[0] + 3, y0 + ys[-1] - 2, x0 + xs[0] + 3, x0 + xs[-1] - 2
            piece = im[cy0:cy1, cx0:cx1].astype(np.float64)
            if fill:
                hole = bg[cy0:cy1, cx0:cx1] | ((piece[..., 0] + piece[..., 2]) / 2 - piece[..., 1] > 34)
                if (~hole).any():
                    piece[hole] = np.median(piece[~hole], axis=0)
            out.append(piece.astype(np.uint8))
    return out


def skin_cells():
    """[(cell, width m, height m)] of the skins' atlas in its order."""
    return [cell for _, _, _, cells, _ in SKINS.values() for cell in cells]


def skins():
    """The atlas of fronts: CELL_COLS cells of CELL_PX across, each front squeezed into its cell
    with a gutter of its own edge round it."""
    pieces = [piece for name, (cols, rows, _, _, pick) in SKINS.items() for piece in cut(sheet_of(name), cols, rows, pick=pick)]
    rows = -(-len(pieces) // CELL_COLS)
    atlas = Image.new('RGB', (CELL_COLS * CELL_PX, rows * CELL_PX), (120, 120, 120))
    inner = CELL_PX - 2 * CELL_GUTTER
    for k, piece in enumerate(pieces):
        pic = np.asarray(Image.fromarray(piece).resize((inner, inner), Image.LANCZOS))
        pic = np.pad(pic, ((CELL_GUTTER,) * 2, (CELL_GUTTER,) * 2, (0, 0)), mode='edge')
        atlas.paste(Image.fromarray(pic), (k % CELL_COLS * CELL_PX, k // CELL_COLS * CELL_PX))
    return atlas


def posters():
    """The posters' atlas: POSTER_COLS cells of POSTER_PX across, a poster a cell, cut to 2:1 about
    its middle."""
    pieces = [piece for name in POSTERS for piece in cut(sheet_of(name), 2, 2, fill=False)]
    w, h = POSTER_PX
    rows = -(-len(pieces) // POSTER_COLS)
    atlas = Image.new('RGB', (POSTER_COLS * w, rows * h), (120, 120, 120))
    for k, piece in enumerate(pieces):
        im = Image.fromarray(piece)
        pw, ph = im.size
        if pw > ph * 2:
            keep = ph * 2
            im = im.crop(((pw - keep) // 2, 0, (pw - keep) // 2 + keep, ph))
        else:
            keep = pw // 2
            im = im.crop((0, (ph - keep) // 2, pw, (ph - keep) // 2 + keep))
        atlas.paste(im.resize((w, h), Image.LANCZOS), (k % POSTER_COLS * w, k // POSTER_COLS * h))
    return atlas


def rows_of(count, cols):
    """The rows an atlas of `count` cells has: a power of two, so that its compressed mips go all the way down."""
    rows = 1
    while rows * cols < count:
        rows *= 2
    return rows


def front_classes():
    """The classes of the shop fronts' atlas in its order: class k has cells 2k (window), 2k + 1 (door)."""
    return [name for _, classes in FRONTS.values() for name in classes]


def fronts():
    """The atlas of shop fronts and its night map: FRONT_COLS bays of FRONT_PX across, a class's
    window then its door. By night the room behind the glass glows: the picture, dimmed."""
    cells = len(front_classes()) * 2 + len(entry_cells())
    atlas = Image.new('RGB', (FRONT_COLS * FRONT_PX, rows_of(cells, FRONT_COLS) * FRONT_PX), (60, 60, 60))
    k = 0
    for name, (_, classes) in FRONTS.items():
        pieces = cut(sheet_of(name), 4, 2, fill=False)
        for n in range(len(classes)):
            for piece in (pieces[n], pieces[4 + n]):
                bay = Image.fromarray(piece).resize((FRONT_PX, FRONT_PX), Image.LANCZOS)
                atlas.paste(bay, (k % FRONT_COLS * FRONT_PX, k // FRONT_COLS * FRONT_PX))
                k += 1
    glow = atlas.point(lambda v: round(v * .62))
    # the doors and plinths (ENTRIES): no room behind them to light
    for name, (_, doors, plinths, pick) in ENTRIES.items():
        rows = 1 + max(pick) if pick else 2
        pieces = cut(sheet_of(name), len(doors), rows, fill=False, pick=pick)
        for piece in pieces[:len(doors) + len(plinths)]:
            box = (k % FRONT_COLS * FRONT_PX, k // FRONT_COLS * FRONT_PX)
            atlas.paste(Image.fromarray(piece).resize((FRONT_PX, FRONT_PX), Image.LANCZOS), box)
            glow.paste((0, 0, 0), box + (box[0] + FRONT_PX, box[1] + FRONT_PX))
            k += 1
    return atlas, glow


def picture_marks():
    """The marks that have a picture, in the order of the pictures' atlas."""
    return [mark for marks, _ in PICTURES.values() for mark in marks]


def pictures():
    """The atlas of the stands' pictures: PICTURE_COLS cards of PICTURE_PX across."""
    pieces = [piece for name in PICTURES for piece in cut(sheet_of(name), 5, 2, fill=False)]
    w, h = PICTURE_PX
    atlas = Image.new('RGB', (PICTURE_COLS * w, rows_of(len(pieces), PICTURE_COLS) * h), (236, 226, 200))
    for k, piece in enumerate(pieces):
        atlas.paste(Image.fromarray(piece).resize((w, h), Image.LANCZOS), (k % PICTURE_COLS * w, k // PICTURE_COLS * h))
    return atlas


def material_maps(name, size=1024):
    """A material's colour map at its luma and its normal map with the green flipped (the game's
    normals are DirectX's)."""
    _, _, luma, _ = MATERIALS[name]
    rgb = np.asarray(Image.open(SRC / 'mat' / f'{name}_color.png').convert('RGB').resize((size, size), Image.LANCZOS),
                     dtype=np.float64)
    mean = float((rgb @ np.array([.299, .587, .114])).mean())
    colour = Image.fromarray(np.clip(rgb * (luma / max(mean, 1.)), 0, 255).astype(np.uint8))
    r, g, b = Image.open(SRC / 'mat' / f'{name}_normal.png').convert('RGB').resize((size, size), Image.LANCZOS).split()
    return colour, Image.merge('RGB', (r, g.point(lambda v: 255 - v), b))


def build(real):
    """The atlases and the materials' maps as PNGs in `real` (the real pack's folder; fast_art turns
    them into DDS)."""
    skins().save(real / 'pin_cells.color.png')
    posters().save(real / 'pin_posters.color.png')
    colour, glow = fronts()
    colour.save(real / 'pin_front.color.png')
    glow.save(real / 'pin_front.glow.png')
    pictures().save(real / 'pin_picture.color.png')
    for name in MATERIALS:
        colour, normal = material_maps(name)
        colour.save(real / f'{name}.color.png')
        normal.save(real / f'{name}.normal.png')
    (real / 'pin.version').write_text(VERSION)


# --- the models ----------------------------------------------------------------------------------
def merged(primitives):
    """One primitive of them all (a model here has one material)."""
    pos, nrm, uv, faces, at = [], [], [], [], 0
    for q in primitives:
        if q.uv is None:
            raise ValueError('a model without texture coordinates')
        pos.append(q.positions); nrm.append(q.normals); uv.append(q.uv); faces.append(q.faces + at)
        at += len(q.positions)
    return fal_mesh.Primitive(np.concatenate(pos), np.concatenate(nrm), np.concatenate(uv), np.concatenate(faces), 0)


def texture_of(glb):
    """The base colour map of the model's first textured material, RGB."""
    for material in glb.doc.get('materials', []):
        spec = material.get('pbrMetallicRoughness', {}).get('baseColorTexture')
        if spec:
            tex = glb.doc['textures'][spec['index']]
            index = tex.get('source')
            for extension in ('EXT_texture_webp', 'EXT_texture_avif'):
                if index is None:
                    index = tex.get('extensions', {}).get(extension, {}).get('source')
            return glb.image(index).convert('RGB')
    raise ValueError('a model without a base colour map')


def foot_box(q, share=.3, grow=.02):
    """The collision: a box round what stands in the lowest `share` of the model (its pedestal),
    as tall as the whole of it. A car stops at the plinth; the figure above it is out of reach."""
    pos = q.positions
    top = float(pos[:, 2].max())
    low = pos[pos[:, 2] <= top * share]
    (x0, y0), (x1, y1) = low[:, :2].min(axis=0) - grow, low[:, :2].max(axis=0) + grow
    corners = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
    positions = np.array([(x, y, 0.) for x, y in corners] + [(x, y, top) for x, y in corners])
    faces = []
    for k in range(4):
        n = (k + 1) % 4
        faces += [(k, n, 4 + n), (k, 4 + n, 4 + k)]
    faces += [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7)]
    return positions, np.array(faces, dtype=np.int64)


def loaded(name):
    """A model's primitive in the game's axes at its height, its front to -y, and its map."""
    height, _, _ = MODELS[name]
    glb = fal_mesh.GLB(SRC / 'mesh' / f'{name}.glb')
    q = merged(glb.primitives())
    fal_mesh.fit([q], height=height, yaw=YAW.get(name, 0))
    return q, texture_of(glb)


def cook(name, out, size=1024):
    if not (SRC / 'mesh' / f'{name}.glb').is_file():
        return None
    q, image = loaded(name)
    image = image.resize((size, size), Image.LANCZOS)
    image.save(out / f'{name}.color.png')
    fast_dds.save(image, out / f'{name}.color.dds')
    label = MAT + name
    (out / f'{name}.dae').write_bytes(fal_mesh.collada([q], {0: label}, name, collision=foot_box(q)))
    lo, hi = q.positions.min(axis=0), q.positions.max(axis=0)
    return {'name': name, 'shape': f'{name}.dae', 'material': label, 'triangles': int(len(q.faces)),
            'size': [round(float(v), 2) for v in hi - lo]}


def cooked():
    return OUT / VERSION


def build_models(only=None):
    """The shapes and maps of every model whose source is there, into cooked(); returns the manifest."""
    out = cooked()
    out.mkdir(parents=True, exist_ok=True)
    models = [m for m in (cook(name, out) for name in MODELS if not only or name in only) if m]
    manifest = {'version': VERSION, 'models': models}
    if not only:
        (out / 'models.json').write_text(json.dumps(manifest, indent=1), encoding='utf8')
    return manifest


def manifest():
    index = cooked() / 'models.json'
    return json.loads(index.read_text(encoding='utf8')) if index.is_file() else None


def level_files(level):
    """The cooked models for the planet ZIP (build_mod.py): {} when nothing is cooked."""
    listed = manifest()
    if not listed or not listed['models']:
        return {}
    root = f'levels/{level}/{DIR}/'
    files, materials = {}, {}
    for model in listed['models']:
        name = model['name']
        files[root + model['shape']] = (cooked() / model['shape']).read_bytes()
        # the DDS goes into the planet under the PNG's name with its own suffix: the game loads it
        # where the material names the PNG
        files[root + f'{name}.color.dds'] = (cooked() / f'{name}.color.dds').read_bytes()
        materials[model['material']] = {
            'name': model['material'], 'mapTo': model['material'], 'class': 'Material', 'version': 1.5,
            'Stages': [{'baseColorMap': f'/{root}{name}.color.png', 'roughnessFactor': .82}, {}, {}, {}]}
    files[root + 'pin.materials.json'] = json.dumps(materials, indent=1)
    # what says the planet has them (generator.lua BLD.pinModels)
    files[root + 'models.json'] = json.dumps({'version': VERSION, 'models': [m['name'] for m in listed['models']]})
    return files


# --- the library generator.lua reads ---------------------------------------------------------------
def lua_text(level='e2r_world'):
    listed = manifest() or {'models': []}
    lines = ['-- Generated by earthng/pin_art.py --lua: do not edit.',
             '-- The monuments, fronts, posters and surfaces of map points (generator.lua BLD.PIN).',
             'return {',
             f"  version = '{VERSION}',",
             f"  models = '/levels/{level}/{DIR}/models.json',",
             f"  art = '/e2r_stream/fast-art/v10/real/pin_cells.color.dds',",
             '  -- a monument: its shape, its width (x), depth (y) and height in metres; foot, lift: a drawn pedestal',
             '  shapes = {']
    for model in listed['models']:
        w, d, h = model['size']
        foot = PLINTH.get(model['name'])
        plinth = f", foot = {foot[0]}, lift = {foot[1]}, footKind = '{foot[2]}'" if foot else ''
        lines.append(f"    {model['name']} = {{shape = '/levels/{level}/{DIR}/{model['shape']}', w = {w}, d = {d}, h = {h}{plinth}}},")
    lines += ['  },', '  -- the value of memorial= / artwork_type= / historic= / tourism=: the models it may take', '  pick = {']
    have = {m['name'] for m in listed['models']}
    for key, names in PICK.items():
        names = [n for n in names if n in have]
        if names:
            lines.append(f"    {key} = {{{', '.join(repr(n) for n in names)}}},")
    lines += ['  },', '  skip = {' + ', '.join(f'{k} = true' for k in SKIP) + '},',
              "  -- a point's category: the models it may take", '  cats = {']
    for key, names in CATS.items():
        names = [n for n in names if n in have]
        if names:
            lines.append(f"    {key} = {{{', '.join(repr(n) for n in names)}}},")
    lines += ['  },',
              f'  -- the fronts\' atlas (kind pin_skin): cells of {CELL_PX} px with a gutter, counted from 0',
              f'  cells = {{cols = {CELL_COLS}, rows = {-(-len(skin_cells()) // CELL_COLS)}, px = {CELL_PX}, gutter = {CELL_GUTTER + .5},']
    for k, (cell, w, h) in enumerate(skin_cells()):
        lines.append(f'    {cell} = {{{k}, {w}, {h}}},')
    count = len(POSTERS) * 4
    lines += ['  },', f'  -- the posters\' atlas (kind pin_poster): a 2:1 picture a cell, counted from 0',
              f'  posters = {{cols = {POSTER_COLS}, rows = {-(-count // POSTER_COLS)}, count = {count}}},',
              '  -- the surfaces (kinds of their own names): metres a repeat', '  surfaces = {']
    for name, (metres, _, _, _) in MATERIALS.items():
        lines.append(f'    {name} = {metres},')
    import poi_types
    classes = front_classes()
    lines += ['  },', "  -- the shop fronts' atlas (kind pin_front): class k has cells 2k (its window) and 2k + 1 (its door);",
              '  -- classes: the value of shop= or amenity= -> k',
              f"  fronts = {{art = '/e2r_stream/fast-art/v10/real/pin_front.color.dds', cols = {FRONT_COLS}, "
              f'rows = {rows_of(len(classes) * 2 + len(entry_cells()), FRONT_COLS)}, classes = {{']
    for k, name in enumerate(classes):
        lines.append('    ' + ' '.join(f'{value} = {k},' for value in FRONT_TAGS[name]))
    order = poi_types.marks()
    marks = picture_marks()
    lines += ['  },', '  -- bands: class k -> the plain sign whose colour the fascia of a named shop takes (BLD.SHOP.service)',
              '  bands = {' + ' '.join(f'[{k}] = {FRONT_BANDS[name]},' for k, name in enumerate(classes)) + '},',
              "  -- the stair doors and plinth strips of blocks of flats (ENTRIES): their cells, after the fronts'",
              '  doors = {' + ', '.join(str(len(classes) * 2 + k) for k, n in enumerate(entry_cells()) if n.startswith('door_')) + '},',
              '  plinths = {' + ', '.join(str(len(classes) * 2 + k) for k, n in enumerate(entry_cells()) if n.startswith('plinth_')) + '}},',
              "  -- the info stands' pictures (kind pin_picture): a mark's cell in poi_marks -> its card, counted from 0",
              f"  pictures = {{art = '/e2r_stream/fast-art/v10/real/pin_picture.color.dds', cols = {PICTURE_COLS}, aspect = {PICTURE_ASPECT}, "
              f'rows = {rows_of(len(marks), PICTURE_COLS)}, cards = {{'
              + ' '.join(f'[{order.index(mark)}] = {k},' for k, mark in enumerate(marks)) + '}},',
              '}', '']
    return '\n'.join(lines)


# --- a look without the game ---------------------------------------------------------------------
def look(folder):
    """Check sheets: the atlases as they are cut, the materials tiled, each model from four sides."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made = []
    if all(sheet_of(n) for n in SKINS):
        skins().save(folder / 'skins.png'); made.append('skins.png')
    if all(sheet_of(n) for n in POSTERS):
        posters().resize((2048, 1024), Image.LANCZOS).save(folder / 'posters.jpg', quality=88); made.append('posters.jpg')
    if all(sheet_of(n) for n in FRONTS):
        fronts()[0].save(folder / 'fronts.jpg', quality=90); made.append('fronts.jpg')
    if all(sheet_of(n) for n in PICTURES):
        pictures().save(folder / 'pictures-stand.png'); made.append('pictures-stand.png')
    names = [n for n in MATERIALS if material_ready(n)]
    if names:
        px = 256
        sheet = Image.new('RGB', (len(names) * (px * 2 + 8), px * 2), (20, 20, 20))
        for k, name in enumerate(names):
            tile = material_maps(name, px)[0]
            for i in range(2):
                for j in range(2):
                    sheet.paste(tile, (k * (px * 2 + 8) + i * px, j * px))
        sheet.save(folder / 'materials.jpg', quality=88); made.append('materials.jpg')
    import traffic_art
    from PIL import ImageDraw
    have = [n for n in MODELS if (SRC / 'mesh' / f'{n}.glb').is_file()]
    if have:
        # each model as the road will see it (from -y) at its YAW, then turned on by -90, 180 and 90
        # degrees: the column that shows its front names what to add to its YAW; last, from above
        px, turns = 260, (0, -90, 180, 90)
        sheet = Image.new('RGB', ((len(turns) + 1) * px, len(have) * px), (238, 238, 238))
        for row, name in enumerate(have):
            q, image = loaded(name)
            for col, extra in enumerate(turns):
                turned = fal_mesh.Primitive(q.positions.copy(), q.normals.copy(), q.uv, q.faces, 0)
                traffic_art.turn(turned, math.radians(extra))
                sheet.paste(traffic_art.preview(turned, image, 'side', size=px), (col * px, row * px))
            sheet.paste(traffic_art.preview(q, image, 'top', size=px), (len(turns) * px, row * px))
            ImageDraw.Draw(sheet).text((6, row * px + 4), f'{name}  yaw {YAW.get(name, 0)}  | +0 | -90 | 180 | +90 | top', fill=(0, 0, 0))
        sheet.save(folder / 'models.jpg', quality=88); made.append('models.jpg')
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--generate', action='store_true', help='paid: make the missing sources with fal')
    ap.add_argument('--only', help='comma-separated names (models, sheets, materials)')
    ap.add_argument('--pictures', action='store_true', help='with --generate: only the pictures of the models, no models yet')
    ap.add_argument('--build', action='store_true', help='cook the models whose sources are there')
    ap.add_argument('--look', metavar='FOLDER', help='write check sheets there')
    ap.add_argument('--lua', action='store_true', help='rewrite pin_lib.lua')
    args = ap.parse_args()
    only = set(args.only.split(',')) if args.only else None
    if args.generate:
        for line in generate(only, args.pictures):
            print('made', line, flush=True)
    if args.build:
        for model in build_models()['models']:
            print(model['name'], model['triangles'], 'triangles', model['size'])
    if args.look:
        print(*look(args.look))
    if args.lua:
        LUA.write_text(lua_text(), encoding='utf8', newline='\n')
        print(LUA)
    if not (args.generate or args.build or args.look or args.lua):
        print('ready' if ready() else 'sources missing', '|', len(manifest()['models']) if manifest() else 0, 'models cooked')


if __name__ == '__main__':
    main()
