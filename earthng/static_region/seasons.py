"""Material swaps for the seasonal variants of a static level."""

# the winter variant: the same shapes with snow textures under the same material names
WINTER = {'grass_yard': 'snow_ground', 'grass_park': 'snow_ground', 'grass_verge': 'snow_ground', 'dirt': 'snow_ground',
          'forest_floor': 'snow_ground', 'sand': 'snow_ground', 'flowers': 'snow_ground', 'gutter_leaves': 'snow_ground',
          'pitch_rubber': 'snow_pavement', 'playground_rubber': 'snow_pavement',
          'asphalt_road': 'snow_road', 'asphalt_yard': 'snow_road', 'asphalt_patch': 'snow_road', 'cycle_red': 'snow_road',
          'pavement_tiles': 'snow_pavement', 'roof_bitumen': 'snow_roof', 'roof_metal': 'snow_roof',
          'roof_red': 'snow_roof', 'roof_green': 'snow_roof', 'roof_blue': 'snow_roof',
          'puddle': 'ice', 'water_surface': 'ice', 'leaf_card': 'twig_card', 'leaves': 'twig_card'}
WINTER_SKIP = ('tuft_', 'leafpile_', 'leafbags_')
