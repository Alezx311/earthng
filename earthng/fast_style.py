"""Look of the fast generator: materials from the game's own tileable textures, UV scale per
surface kind, and a facade per building. No textures are shipped; all paths are BeamNG's
/assets (resolved to their .dds). Kinds are the Mesh face groups; material = 'e2rf_' + kind."""
import math
import os
import zlib
import nature
import retail
import fast_tone as _tone

TEXTURES = {
    'asphalt': {
        'baseColorMap': '/assets/materials/tileable/road/m_road_asphalt_rough_01/t_road_asphalt_rough_01_b.color.png',
        'normalMap': '/assets/materials/tileable/road/m_road_asphalt_rough_01/t_road_asphalt_rough_01_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/road/m_road_asphalt_rough_01/t_road_asphalt_rough_01_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/road/m_road_asphalt_rough_01/t_road_asphalt_rough_01_ao.data.png',
    },
    'asphalt_major': {
        'baseColorMap': '/assets/materials/tileable/road/m_asphalt_new_01/t_asphalt_02_b.color.png',
        'normalMap': '/assets/materials/tileable/road/m_asphalt_new_01/t_asphalt_02_nm.normal.png',
        'ambientOcclusionMap': '/assets/materials/tileable/road/m_asphalt_new_01/t_asphalt_02_ao.data.png',
    },
    'sidewalk': {
        'baseColorMap': '/assets/materials/tileable/concrete/sidewalk1/t_sidewalk1_b.color.png',
        'normalMap': '/assets/materials/tileable/concrete/sidewalk1/t_sidewalk1_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/concrete/sidewalk1/t_sidewalk1_r.data.png',
    },
    'grass': {
        'baseColorMap': '/assets/materials/terrain/grass/groundmesh_grass2/groundmesh_grass_b.color.png',
    },
    'concrete': {
        'baseColorMap': '/assets/materials/tileable/concrete/concrete_plain/t_concrete_plain_b.color.png',
        'normalMap': '/assets/materials/tileable/concrete/concrete_plain/t_concrete_plain_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/concrete/concrete_plain/t_concrete_plain_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/concrete/concrete_plain/t_concrete_plain_ao.data.png',
    },
    'panel': {
        'baseColorMap': '/assets/materials/tileable/concrete/slabs_brutalist/t_slabs_brutalist_b.color.png',
        'normalMap': '/assets/materials/tileable/concrete/slabs_brutalist/t_slabs_brutalist_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/concrete/slabs_brutalist/t_slabs_brutalist_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/concrete/slabs_brutalist/t_slabs_brutalist_ao.data.png',
    },
    'precast': {
        'baseColorMap': '/assets/materials/tileable/concrete/concrete_precast1/t_concrete_precast1_b.color.png',
        'normalMap': '/assets/materials/tileable/concrete/concrete_precast1/t_concrete_precast1_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/concrete/concrete_precast1/t_concrete_precast1_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/concrete/concrete_precast1/t_concrete_precast1_ao.data.png',
    },
    'brick': {
        'baseColorMap': '/assets/materials/tileable/brick/brick_plain/t_brick_plain_b.color.png',
        'normalMap': '/assets/materials/tileable/brick/brick_plain/t_bricks_red_01_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/brick/brick_plain/t_bricks_red_01_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/brick/brick_plain/t_bricks_red_01_ao.data.png',
    },
    'brick_red': {
        'baseColorMap': '/assets/materials/tileable/brick/brick_plain/t_bricks_red_01_b.color.png',
        'normalMap': '/assets/materials/tileable/brick/brick_plain/t_bricks_red_01_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/brick/brick_plain/t_bricks_red_01_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/brick/brick_plain/t_bricks_red_01_ao.data.png',
    },
    'brick_white': {
        'baseColorMap': '/assets/materials/tileable/brick/t_brick_white_paint_01/t_brick_white_paint_01_b.color.png',
        'normalMap': '/assets/materials/tileable/brick/t_brick_white_paint_01/t_brick_white_paint_01_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/brick/t_brick_white_paint_01/t_brick_white_paint_01_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/brick/t_brick_white_paint_01/t_brick_white_paint_01_ao.data.png',
    },
    'plaster': {
        'baseColorMap': '/assets/materials/tileable/plaster/m_plaster_worn_01/t_plaster_worn_01_b.color.png',
        'normalMap': '/assets/materials/tileable/plaster/m_plaster_worn_01/t_plaster_worn_01_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/plaster/m_plaster_worn_01/t_plaster_worn_01_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/plaster/m_plaster_worn_01/t_plaster_worn_01_ao.data.png',
    },
    'stucco': {
        'baseColorMap': '/assets/materials/tileable/plaster/m_stucco_white/t_stucco_white_b.color.png',
        'normalMap': '/assets/materials/tileable/plaster/m_stucco_white/t_stucco_white_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/plaster/m_stucco_white/t_stucco_white_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/plaster/m_stucco_white/t_stucco_white_ao.data.png',
    },
    'glass': {
        'baseColorMap': '/assets/materials/tileable/glass/modernstripwindow/t_window_strips_01_b.color.png',
        'normalMap': '/assets/materials/tileable/glass/modernstripwindow/t_window_strips_01_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/glass/modernstripwindow/t_window_strips_01_r.data.png',
    },
    'windows': {
        'baseColorMap': '/assets/materials/tileable/glass/windows1/t_bld_ind_windows_b.color.png',
        'normalMap': '/assets/materials/tileable/glass/windows1/t_bld_ind_windows_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/glass/windows1/t_bld_ind_windows_r.data.png',
    },
    'block': {
        'baseColorMap': '/assets/materials/tileable/brick/ind_blockwall/t_concrete_cinderblock_01_b.color.png',
        'normalMap': '/assets/materials/tileable/brick/ind_blockwall/t_concrete_cinderblock_01_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/brick/ind_blockwall/t_concrete_cinderblock_01_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/brick/ind_blockwall/t_concrete_cinderblock_01_ao.data.png',
    },
    'roof': {
        'baseColorMap': '/assets/materials/tileable/roofing/asphalt_roof/t_asphalt_roof_b.color.png',
        'normalMap': '/assets/materials/tileable/roofing/asphalt_roof/t_asphalt_roof_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/roofing/asphalt_roof/t_asphalt_roof_r.data.png',
        'ambientOcclusionMap': '/assets/materials/tileable/roofing/asphalt_roof/t_asphalt_roof_ao.data.png',
    },
    'roof_tile': {
        'baseColorMap': '/assets/materials/tileable/roofing/t_italy_bld_roof_tiles/t_italy_bld_roof_tiles_b.color.png',
        'normalMap': '/assets/materials/tileable/roofing/t_italy_bld_roof_tiles/t_italy_bld_roof_tiles_nm.normal.png',
        'roughnessMap': '/assets/materials/tileable/roofing/t_italy_bld_roof_tiles/t_italy_bld_roof_tiles_r.data.png',
    },
    'roof_metal': {
        'baseColorMap': '/assets/materials/tileable/metal/corrugated_modern/t_metal_corrugated_01_b.color.png',
        'normalMap': '/assets/materials/tileable/metal/corrugated_modern/t_metal_corrugated_01_nm.normal.png',
        'ambientOcclusionMap': '/assets/materials/tileable/metal/corrugated_modern/t_metal_corrugated_01_ao.data.png',
    },
    'dirt': {
        'baseColorMap': '/assets/materials/terrain/soil/dirt_crumbly/t_dirt_crumbly_b.color.png',
        'normalMap': '/assets/materials/terrain/soil/dirt_crumbly/t_dirt_crumbly_nm.normal.png',
        'roughnessMap': '/assets/materials/terrain/soil/dirt_crumbly/t_dirt_crumbly_r.data.png',
        'ambientOcclusionMap': '/assets/materials/terrain/soil/dirt_crumbly/t_dirt_crumbly_ao.data.png',
    },
}


def _maps(folder, stem, *suffixes):
    """A stock material's maps by suffix: b, nm, r, ao, o."""
    names = {'b': ('baseColorMap', 'color'), 'nm': ('normalMap', 'normal'), 'r': ('roughnessMap', 'data'),
             'ao': ('ambientOcclusionMap', 'data'), 'o': ('opacityMap', 'data')}
    return {names[s][0]: f'{folder}/{stem}_{s}.{names[s][1]}.png' for s in suffixes}


# Road decals and the curb from the game's decal-road and trim sets, laid out along the road
# by the generator (uv mode 'strip': u across, v along). The worn line is the one East Coast
# paints 0.15 m wide with a 6.4 m repeat; the edges are 2 m wide with an 8 m repeat, the
# asphalt side at u = 0. The curb is the top row of the trim sheet. Of the game's grass edges
# t_road_edge_grass_02 is nearest the photo ground (linear means .107 .126 .051 against .090
# .131 .037) and fades out on both sides.
_DR = '/assets/materials/decalroad'
TEXTURES['line_worn'] = _maps(f'{_DR}/lines/line_white_damage_01', 't_line_white_damaged_01', 'b', 'nm', 'r', 'ao', 'o')
TEXTURES['edge_grass'] = _maps(f'{_DR}/vegetation/dirt_road_edge_grassy_d', 't_road_edge_grass_02', 'b', 'nm', 'r', 'ao', 'o')
TEXTURES['edge_dirt'] = _maps(f'{_DR}/asphalt/m_asphalt_dirt_edge', 't_asphalt_dirt_edge_02', 'b', 'nm', 'r', 'ao', 'o')
TEXTURES['curb_trim'] = _maps('/assets/materials/trim/concrete/m_sidewalk_curb_trim_01', 't_sidewalk_curb_trim_01',
                              'b', 'nm', 'r', 'ao')

# kind: (texture, fallback colour, groundType, metres per texture repeat, uv mode)
# uv mode 'plan' projects from above; 'wall' runs u along the wall and v up it; 'strip' runs
# u across a road strip and v along it (the generator's own UVs).
KINDS = {
    'road':        ('asphalt',       [.18, .19, .20, 1], 'ASPHALT', 6.0, 'plan'),
    'road_major':  ('asphalt_major', [.16, .17, .18, 1], 'ASPHALT', 6.0, 'plan'),
    'sidewalk':    ('sidewalk',      [.55, .55, .52, 1], 'ASPHALT', 3.0, 'plan'),
    'mark':        ('line_worn',     [.92, .91, .86, 1], 'ASPHALT', 6.4, 'strip'),
    'mark_yellow': ('line_worn',     [.93, .74, .12, 1], 'ASPHALT', 6.4, 'strip'),
    'ground':      ('grass',         [.29, .36, .22, 1], 'GRASS',   8.0, 'plan'),
    'paved':       ('concrete',      [.45, .45, .43, 1], 'ASPHALT', 6.0, 'plan'),
    'water':       (None,            [.12, .29, .38, 1], 'MUD',     8.0, 'plan'),
    'roof':        ('roof',          [.32, .31, .30, 1], 'ROCK',    6.0, 'plan'),
    'forest':      ('grass',         [.20, .30, .16, 1], 'GRASS',   8.0, 'plan'),
    'curb':        ('curb_trim',     [.70, .70, .68, 1], 'ASPHALT', 2.0, 'strip'),
    'edge_grass':  ('edge_grass',    [.29, .36, .22, 1], 'GRASS',   8.0, 'strip'),
    'edge_dirt':   ('edge_dirt',     [.45, .40, .32, 1], 'DIRT',    8.0, 'strip'),
}
# What these kinds were before the decals (texture or None for the flat colour): the material
# world.lua loads when the game lacks a map (an older BeamNG). The generator draws no edge
# strips then (generator.lua decalsPresent).
DECAL_FALLBACK = {'mark': None, 'mark_yellow': None, 'curb': 'concrete', 'edge_grass': None, 'edge_dirt': None}
EDGES = ('edge_grass', 'edge_dirt')
ART = '/e2r_stream/fast-art/v10'      # fast_art.ensure writes the facades there
WALLS = ('panel', 'precast', 'brick', 'brick_red', 'brick_white', 'plaster', 'stucco', 'glass', 'windows', 'block')
for w in WALLS:
    # walls carry their own UVs (one 3 m window cell per repeat, floors from the base)
    KINDS['wall_' + w] = (w, [.58, .55, .49, 1], 'ROCK', 3.0, 'wall')
# photographs written into the art folder by fast_art (ambientCG paving and earth, Panelka fence)
TEXTURES['paving'] = {'baseColorMap': f'{ART}/real/paving.color.png', 'normalMap': f'{ART}/real/paving.normal.png'}
TEXTURES['trodden'] = {'baseColorMap': f'{ART}/real/trodden.color.png', 'normalMap': f'{ART}/real/trodden.normal.png'}
TEXTURES['fence_po2'] = {'baseColorMap': f'{ART}/real/fence_po2.color.png'}
# Asphalt and line paint from CC0 photos (fast_art.road_sheets). Every asphalt has the same base,
# Poly Haven's 30 m aerial photo of a street over the road's repeat (ROAD_M, generator.lua
# COVER_SCALE), and its own detail over DETAIL_M: Poly Haven asphalt_01 in town, ambientCG
# Asphalt026C worn, Asphalt025C fresh. The game adds the detail maps to the base, linear (base +
# (2 * detail - 1) * strength); detailScale is the detail's UVs over the base's.
ROAD_M, DETAIL_M = 30.0, 2.0
_BASE = {'baseColorMap': f'{ART}/real/road_base.color.png', 'normalMap': f'{ART}/real/road_base.normal.png',
         'roughnessMap': f'{ART}/real/road_base.data.png', 'ambientOcclusionMap': f'{ART}/real/road_base_ao.data.png',
         'detailScale': [ROAD_M / DETAIL_M] * 2, 'detailNormalMapStrength': 1.0, 'detailRoughnessMapStrength': .15}
# grain strength: at .12 in town the stones speckled white a metre from the camera (park-vis-03)
for _name, _grain in (('road_city', .08), ('road_worn', .10), ('road_fresh', .05)):
    TEXTURES[_name] = {**_BASE, 'detailMap': f'{ART}/real/{_name}_dc.data.png', 'detailBaseColorMapStrength': _grain,
                       'detailNormalMap': f'{ART}/real/{_name}_dn.normal.png',
                       'roughnessDetailMap': f'{ART}/real/{_name}_dr.data.png'}
TEXTURES['line_paint'] = {'baseColorMap': f'{ART}/real/line.color.png', 'normalMap': f'{ART}/real/line.normal.png',
                          'roughnessMap': f'{ART}/real/line.data.png', 'opacityMap': f'{ART}/real/line_o.data.png'}
for _kind, _tex in (('road', 'road_city'), ('road_major', 'road_fresh'), ('mark', 'line_paint'),
                    ('mark_yellow', 'line_paint')):
    KINDS[_kind] = (_tex,) + KINDS[_kind][1:]
# the lines are our own art now: no older game lacks them
for _kind in ('mark', 'mark_yellow'):
    DECAL_FALLBACK.pop(_kind)
TEXTURES['fence_mesh'] = {
    'baseColorMap': '/assets/materials/tileable/metal/chainlink/t_chainlink_fence_b.color.png',
    'normalMap': '/assets/materials/tileable/metal/chainlink/t_chainlink_fence_nm.normal.png',
    'opacityMap': f'{ART}/real/chainlink_o.data.png',
}
CHAINLINK_OPACITY = '/assets/materials/tileable/metal/chainlink/t_chainlink_fence_o.data.png'
TEXTURES['car'] = {'baseColorMap': f'{ART}/real/cars.color.png'}
# material fields beyond the stage: see-through fences, both sides of a single quad
# The chain-link opacity mips keep the share of texels over CHAINLINK_MIP_REF (fast_dds). The
# material tests at 30: at 80 the wire dropped out after bilinear filtering and BC1 from ~6 m
# to ~35 m, so a fence vanished as the car came close (night-fence-02: ref 80 gone at 8 and
# 20 m, ref 30 drawn at 8, 20 and 40 m from the same DDS).
CHAINLINK_MIP_REF = 80
EXTRA = {'fence_mesh': {'alphaTest': True, 'alphaRef': 30, 'doubleSided': True, 'castShadows': False},
         'fence_wall': {'doubleSided': True}}
# Road decals are cut by their opacity, not blended: a translucent ProceduralMesh is lit in the
# forward pass, and an edge came out 0.8 of the verge in the sun and 1.1 in the shade beside it
# (decals-trunk-01). The game's own decal roads draw into the deferred buffers instead.
for _k in ('mark', 'mark_yellow') + EDGES:
    EXTRA[_k] = {'alphaTest': True, 'alphaRef': 77, 'castShadows': False}
# photo facades (fast_photo: Panelka pack): a 6 m repeat, the II-68 loggia sheet 33 m
import fast_photo as _photo
for w, (_family, _colour, _metres) in _photo.PHOTO_WALLS.items():
    KINDS['wall_' + w] = (None, [*_colour, 1], 'ROCK', _metres, 'wall')
# roofs: the parapet's inner face and pitched tile roofs of houses
KINDS['parapet'] = ('concrete', [.55, .55, .53, 1], 'ROCK', 3.0, 'wall')
KINDS['roof_tile'] = ('roof_tile', [.45, .22, .16, 1], 'ROCK', 2.0, 'roof')
KINDS['roof_metal'] = ('roof_metal', [.36, .42, .40, 1], 'ROCK', 2.0, 'roof')
# Post-Soviet roofs and outbuildings from the game's tileable set: asbestos-cement slate (шифер)
# on the light corrugation, painted metal tile on the grey slates sheet, garage doors, metal
# cladding of sheds and warehouses, a plinth. Uv mode 'roof': u along the ridge, v down the
# slope (generator.lua pitchedRoof).
_T = '/assets/materials/tileable'
TEXTURES['sheet'] = _maps(f'{_T}/metal/corrugation', 't_corrugation', 'b', 'nm', 'r', 'ao')
TEXTURES['metal_tile'] = _maps(f'{_T}/roofing/m_roof_slates_ochre', 't_roof_slates_ochre', 'b', 'nm', 'r', 'ao')
TEXTURES['rollup'] = _maps(f'{_T}/metal/t_italy_bld_rollupdoor', 't_italy_bld_rollupdoor', 'b', 'nm', 'r')
TEXTURES['rust_door'] = {'baseColorMap': f'{_T}/metal/WareHouse_door/Warehouse_door_d.png',
                         'normalMap': f'{_T}/metal/WareHouse_door/Warehouse_door_n.png'}
TEXTURES['cladding'] = _maps(f'{_T}/metal/m_metal_wall_corrugate', 't_metal_wall_corrugated', 'b', 'nm', 'r', 'ao')
TEXTURES['tin'] = _maps(f'{_T}/metal/m_corrugated_tin_v1', 't_corrugated_tin_v1', 'b', 'nm', 'r')
# PBR maps only: the legacy cement_coating with its old-style _n normal rendered the plinth near
# black in the shade (bld-hatne-03)
TEXTURES['plinth'] = _maps(f'{_T}/concrete/concrete_painted', 't_concrete_painted', 'b', 'nm', 'r')
TEXTURES['boards'] = _maps(f'{_T}/wood/weatherboards', 't_weatherboards', 'b', 'nm', 'r', 'ao')
KINDS['roof_sheet'] = ('sheet', [.62, .62, .60, 1], 'ROCK', 1.75, 'roof')
for _c, _rgb in (('red', [.44, .15, .13]), ('brown', [.29, .20, .18]), ('green', [.13, .28, .21])):
    KINDS['roof_mtile_' + _c] = ('metal_tile', [*_rgb, 1], 'METAL', 1.4, 'roof')
KINDS['door_garage'] = ('rollup', [.42, .42, .41, 1], 'METAL', 3.0, 'wall')
KINDS['door_rust'] = ('rust_door', [.30, .26, .22, 1], 'METAL', 3.0, 'wall')
KINDS['clad_metal'] = ('cladding', [.69, .71, .74, 1], 'METAL', 3.0, 'wall')
KINDS['clad_tin'] = ('tin', [.55, .45, .38, 1], 'METAL', 3.0, 'wall')
KINDS['plinth'] = ('plinth', [.46, .45, .42, 1], 'ROCK', 3.0, 'wall')
# the gables of pitched roofs: boards (a facade's windows ran on into the gable askew)
KINDS['gable'] = ('boards', [.58, .52, .44, 1], 'ROCK', 1.5, 'wall')
# What the building kinds fall back to in a game without one of their maps (world.lua)
BUILDING_FALLBACK = {'roof_sheet': 'roof_metal', 'roof_mtile_red': 'roof_tile', 'roof_mtile_brown': 'roof_tile',
                     'roof_mtile_green': 'roof_tile', 'door_garage': 'block', 'door_rust': 'block',
                     'clad_metal': 'block', 'clad_tin': 'block', 'plinth': 'concrete', 'gable': None}
FALLBACK = {**DECAL_FALLBACK, **BUILDING_FALLBACK}
# Pitched roofs are seen from below under their eaves (generator.lua pitchedRoof)
ROOFS = ('roof_tile', 'roof_metal', 'roof_sheet', 'roof_mtile_red', 'roof_mtile_brown', 'roof_mtile_green')
for _k in ROOFS:
    EXTRA[_k] = {'doubleSided': True}
# Houses of one or two floors (generator.lua BLD.house): plain walls from the game's tileable set
# with windows and a door as their own quads from its atlases, so a village is not one photo
# facade with the same window rhythm. Colours are set below (TINT, by _factor).
TEXTURES['hw_stucco'] = _maps(f'{_T}/plaster/stucco1_white', 't_stucco1_white', 'b', 'nm', 'r', 'ao')
TEXTURES['hw_aged'] = _maps(f'{_T}/plaster/m_worn_brushed_plaster', 't_worn_brushed_plaster', 'b', 'nm', 'r', 'ao')
_brick = _maps(f'{_T}/brick/brick_painted', 't_brick_plain', 'nm', 'r', 'ao')
TEXTURES['hw_brick'] = {'baseColorMap': f'{_T}/brick/brick_plain/t_brick_plain_b.color.png', **_brick}
TEXTURES['hw_silicate'] = {'baseColorMap': f'{_T}/brick/brick_painted/t_brick_painted_b.color.png', **_brick}
TEXTURES['hw_siding'] = {'baseColorMap': f'{_T}/wood/eca_bld_woodcladding_new/eca_bld_woodcladding_new_d.png',
                         'normalMap': f'{_T}/wood/eca_bld_woodcladding_new/eca_bld_woodcladding_new_n.png'}
TEXTURES['hw_wood'] = _maps(f'{_T}/wood/ut_bld_wood_old', 't_ut_bld_wood_old', 'b', 'nm', 'r', 'ao')
TEXTURES['hw_oldbrick'] = _maps(f'{_T}/brick/t_italy_bld_old_bricks', 't_italy_bld_old_bricks', 'b', 'nm', 'r')
TEXTURES['hw_flatbrick'] = _maps(f'{_T}/brick/t_italy_bld_big_flat_bricks', 't_italy_bld_big_flat_bricks', 'b', 'nm', 'r')
TEXTURES['hw_stone'] = _maps(f'{_T}/brick/stone_brick_irregular', 't_stone_brick_irregular', 'b', 'nm', 'r', 'ao')
TEXTURES['win_pvc'] = _maps('/assets/materials/trim/plastic/windows_doors', 't_windows_doors', 'b', 'nm', 'r', 'ao')
TEXTURES['win_wood'] = _maps('/assets/materials/atlas/t_italy_bld_windows', 't_italy_bld_windows', 'b', 'nm', 'r')
TEXTURES['door_house'] = {'baseColorMap': '/assets/materials/atlas/m_door/doors1_d.png',
                          'normalMap': '/assets/materials/atlas/m_door/doors1_n.png'}
HOUSE_WALLS = {   # kind: (texture, flat colour for a game without the maps)
    'hw_white': ('hw_stucco', [.86, .85, .82]), 'hw_yellow': ('hw_stucco', [.78, .66, .38]),
    'hw_blue': ('hw_stucco', [.55, .64, .72]), 'hw_green': ('hw_stucco', [.6, .7, .55]),
    'hw_pink': ('hw_stucco', [.78, .64, .6]), 'hw_aged': ('hw_aged', [.6, .57, .48]),
    'hw_brick_red': ('hw_brick', [.55, .32, .26]), 'hw_silicate': ('hw_silicate', [.82, .8, .76]),
    'hw_siding': ('hw_siding', [.72, .68, .58]), 'hw_wood': ('hw_wood', [.36, .3, .24]),
    'hw_oldbrick': ('hw_oldbrick', [.48, .28, .22]), 'hw_flatbrick': ('hw_flatbrick', [.62, .4, .32]),
    'hw_stone': ('hw_stone', [.62, .6, .56]), 'hw_boards': ('boards', [.72, .64, .5]),
}
for _k, (_tex, _rgb) in HOUSE_WALLS.items():
    KINDS[_k] = (_tex, [*_rgb, 1], 'ROCK', 3.0, 'wall')
KINDS['win_pvc'] = ('win_pvc', [.22, .26, .3, 1], 'GLASS', 1.0, 'wall')
KINDS['win_wood'] = ('win_wood', [.3, .22, .15, 1], 'GLASS', 1.0, 'wall')
KINDS['door_house'] = ('door_house', [.32, .24, .18, 1], 'WOOD', 1.0, 'wall')
KINDS['plinth_brown'] = ('plinth', [.36, .22, .18, 1], 'ROCK', 3.0, 'wall')
# A house chimney shares the red-brick maps. One slot for the whole tile, not a texture per house.
KINDS['chimney'] = ('hw_brick', [.42, .24, .20, 1], 'ROCK', 1.6, 'wall')
# flat colours in a game without the maps: every house kind keeps its look's colour
BUILDING_FALLBACK.update({k: None for k in (*HOUSE_WALLS, 'win_pvc', 'win_wood', 'door_house', 'chimney')})
BUILDING_FALLBACK['plinth_brown'] = 'concrete'
# Facade details (generator.lua BLD.details, options.experimentalDetail): galvanised downpipes
# as a flat grey, air-conditioner boxes on the game's metal cladding
KINDS['pipe'] = (None, [.50, .51, .52, 1], 'METAL', 1.0, 'wall')
# Bridge structures (generator.lua ROADS.structures): the arches, trusses and towers' steel in a
# weathered grey-green paint, and the stays, hangers and main cables in a dark galvanised grey
KINDS['bridge_steel'] = (None, [.40, .45, .45, 1], 'METAL', 1.0, 'wall')
KINDS['bridge_cable'] = (None, [.22, .23, .24, 1], 'METAL', 1.0, 'wall')
# Address plates (generator.lua BLD.addressPlate, options.experimentalDetail): a dark blue plate
# and white letters cut from a glyph atlas (fast_art.glyph_art: Noto Sans Mono Bold, OFL, from the
# game's own UI fonts), GLYPHS_PER_ROW to a row, row 0 at the top before the flip. The generator
# keeps the same string (BLD.GLYPHS).
GLYPHS = "0123456789/-.,'’№ ()АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯабвгґдеєжзиіїйклмнопрстуфхцчшщьюяЁЭЪЫёэъыABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyzÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõöøùúûüýþÿ"
GLYPHS_PER_ROW = 16
TEXTURES['glyphs'] = {'baseColorMap': f'{ART}/real/glyphs.color.png', 'opacityMap': f'{ART}/real/glyphs_o.data.png'}
KINDS['glyphs'] = ('glyphs', [.96, .96, .94, 1], 'METAL', 1.0, 'wall')
KINDS['plate'] = (None, [.08, .18, .40, 1], 'METAL', 1.0, 'wall')
# a lift gate's red stripes (generator.lua BLD.liftGate); the white ones are the dish metal
KINDS['paint_red'] = (None, [.72, .10, .08, 1], 'METAL', 1.0, 'wall')
# a shop's sign board under its real name (generator.lua BLD.storeFront)
KINDS['fascia'] = (None, [.11, .12, .13, 1], 'METAL', 1.0, 'wall')
# drawn road signs (generator.lua SIGNS.drawLimit, drawTown): the white of the board, black letters
KINDS['sign_white'] = (None, [.9, .9, .88, 1], 'METAL', 1.0, 'wall')
KINDS['glyphs_dark'] = ('glyphs', [.03, .03, .035, 1], 'METAL', 1.0, 'wall')
EXTRA['glyphs_dark'] = {'alphaTest': True, 'alphaRef': 110, 'castShadows': False}
# the faces a country's own signs need (signstyle.lua, generator.lua SIGNS.drawWarn and the North
# American set): the yellow of warnings, guide-sign green and blue, black ink, red letters (YIELD)
SIGN_COLOURS = {'sign_yellow': [.97, .77, .06], 'sign_green': [.0, .42, .23], 'sign_blue': [.04, .26, .58],
                'sign_black': [.04, .04, .045]}
for _kind, _rgb in SIGN_COLOURS.items():
    KINDS[_kind] = (None, [*_rgb, 1], 'METAL', 1.0, 'wall')
KINDS['glyphs_red'] = ('glyphs', [.72, .08, .06, 1], 'METAL', 1.0, 'wall')
EXTRA['glyphs_red'] = {'alphaTest': True, 'alphaRef': 110, 'castShadows': False}
# a traffic light's lenses (generator.lua SIGNS.lamp): the dark glass, and what signals.lua shows lit
KINDS['lens_dark'] = (None, [.05, .05, .055, 1], 'METAL', 1.0, 'wall')
LENS = {'lens_red': (1., .09, .05), 'lens_yellow': (1., .62, .05), 'lens_green': (.1, 1., .42)}
for _kind, _glow in LENS.items():
    KINDS[_kind] = (None, [*_glow, 1], 'METAL', 1.0, 'wall')
EXTRA['glyphs'] = {'alphaTest': True, 'alphaRef': 110, 'castShadows': False}
# The pictograms of the points of interest (poi_art.py, generator.lua BLD.poiMark): marks cut by
# opacity like the letters, white on a plate of its group's colour and dark on a white board
TEXTURES['poi_marks'] = {'baseColorMap': f'{ART}/real/poi_marks.color.png', 'opacityMap': f'{ART}/real/poi_marks_o.data.png'}
KINDS['poi_marks'] = ('poi_marks', [.96, .96, .94, 1], 'METAL', 1.0, 'wall')
KINDS['poi_marks_dark'] = ('poi_marks', [.03, .03, .035, 1], 'METAL', 1.0, 'wall')
POI_MARKS_REF = 110
for _kind in ('poi_marks', 'poi_marks_dark'):
    EXTRA[_kind] = {'alphaTest': True, 'alphaRef': POI_MARKS_REF, 'castShadows': False}
# The world tour's town signs (tour_names_art.py, generator.lua SIGNS.drawTown): each stop's name in
# its own script, drawn whole, cut by opacity like the letters; white or dark ink by the country's board
TEXTURES['tour_names'] = {'baseColorMap': f'{ART}/real/tour_names.color.png', 'opacityMap': f'{ART}/real/tour_names_o.data.png'}
KINDS['tour_names'] = ('tour_names', [.96, .96, .94, 1], 'METAL', 1.0, 'wall')
KINDS['tour_names_dark'] = ('tour_names', [.03, .03, .035, 1], 'METAL', 1.0, 'wall')
TOUR_NAMES_REF = 110
for _kind in ('tour_names', 'tour_names_dark'):
    EXTRA[_kind] = {'alphaTest': True, 'alphaRef': TOUR_NAMES_REF, 'castShadows': False}
# The letters of shop signs (type_art.py, generator.lua BLD.TYPE): a proportional face an atlas, each
# light (on a coloured band) and dark (on a pale fascia); their white is the plates' glyphs.color.
import shop_art as _shop
# Whole shop fronts of the picture library by region (shop_art.py, generator.lua BLD.libFront), cut by
# their outlines, lit by night like storefront's. Only where the library is there.
SHOP_FRONTS = tuple(f'shop_front_{_r}' for _r in _shop.regions()) if _shop.ready() else ()
for _kind in SHOP_FRONTS:
    TEXTURES[_kind] = {'baseColorMap': f'{ART}/real/{_kind}.color.png', 'opacityMap': f'{ART}/real/{_kind}_o.data.png'}
    KINDS[_kind] = (_kind, [1, 1, 1, 1], 'METAL', 1.0, 'wall')
    EXTRA[_kind] = {'alphaTest': True, 'alphaRef': _shop.REF, 'castShadows': False}
# What stands off a shop's wall, the goods behind its glass, and a town's murals and posters
# (sign_art.py, generator.lua BLD.SIGN): the cut objects an atlas with its outlines, the rest whole
# pictures. Only where the library is there.
import sign_art as _sign  # noqa: E402
SIGN_KINDS = _sign.kinds()
for _kind in SIGN_KINDS:
    TEXTURES[_kind] = {'baseColorMap': f'{ART}/real/{_kind}.color.png', 'roughnessFactor': .7}
    KINDS[_kind] = (_kind, [1, 1, 1, 1], 'METAL', 1.0, 'wall')
    if _kind.startswith('sign_body'):
        TEXTURES[_kind]['opacityMap'] = f'{ART}/real/{_kind}_o.data.png'
        EXTRA[_kind] = {'alphaTest': True, 'alphaRef': _sign.REF, 'castShadows': False, 'doubleSided': True}
import type_art as _type
TYPE_REF = 110
TYPE_KINDS = {}
for _face in _type.FACES:
    TEXTURES[f'type_{_face}'] = {'baseColorMap': f'{ART}/real/glyphs.color.png', 'opacityMap': f'{ART}/real/type_{_face}_o.data.png'}
    for _kind, _rgb in ((f'type_{_face}', [.96, .96, .94, 1]), (f'type_{_face}_dark', [.03, .03, .035, 1])):
        KINDS[_kind] = (f'type_{_face}', _rgb, 'METAL', 1.0, 'wall')
        EXTRA[_kind] = {'alphaTest': True, 'alphaRef': TYPE_REF, 'castShadows': False}
        TYPE_KINDS[_kind] = _rgb
# covers in the asphalt (generator.lua ROADS.covers): the Italy manhole sheet and the grid
# drain, cut by their opacity like the lines; drawn only where the game has these maps
TEXTURES['manhole'] = _maps('/assets/materials/baked_props/italy_ground_parts', 't_manhole_01_decal', 'b', 'nm', 'r', 'ao', 'o')
TEXTURES['drain'] = _maps(f'{_DR}/detail/m_metal_grid_drain', 't_metal_grid_drain', 'b', 'nm', 'r', 'ao', 'o')
KINDS['manhole'] = ('manhole', [.42, .41, .40, 1], 'METAL', 1.0, 'strip')
KINDS['drain'] = ('drain', [.30, .29, .28, 1], 'METAL', 1.0, 'strip')
TEXTURES['patch'] = _maps(f'{_DR}/asphalt/road_patches1', 't_asphalt_patchstrip', 'b', 'o')
KINDS['patch'] = ('patch', [.17, .17, .18, 1], 'ASPHALT', 1.0, 'strip')
for _k in ('manhole', 'drain', 'patch'):
    EXTRA[_k] = {'alphaTest': True, 'alphaRef': 77, 'castShadows': False}
    BUILDING_FALLBACK[_k] = None
# Small things on the ground (generator.lua ROADS.BITS, scatter_art.py): sheets of leaves, grit, litter
# and weeds cut from the picture library, an atlas cut by its outlines. The autumn pack has its own
# (the same sheets under fallen leaves); without the library there is no kind.
import scatter_art as _bits  # noqa: E402
STREET_BITS = _bits.KINDS if _bits.ready() else ()
for _k in STREET_BITS:
    TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'opacityMap': f'{ART}/real/{_k}_o.data.png'}
    if _k == 'street_bits_autumn':
        continue  # alternate texture for street_bits
    KINDS[_k] = (_k, [1, 1, 1, 1], 'METAL' if _k == _bits.COVER_KIND else 'ASPHALT', 1.0, 'strip')
    EXTRA[_k] = {'alphaTest': True, 'alphaRef': _bits.REF, 'castShadows': False}
    BUILDING_FALLBACK[_k] = None
# The wear of a seated road's asphalt (generator.lua ROADS.covers `worn`), the game's own decal
# sheets cut by their opacity: a net of cracks and a single long crack (their colour is the
# asphalt's; darkened, they read as open cracks on ours, which is darker than the game's), and
# a stretch worn through to the stone (paler than the asphalt round it). No older game: none drawn.
TEXTURES['crack_net'] = _maps(f'{_DR}/asphalt/m_asphalt_cracks', 't_asphalt_cracks_02', 'b', 'nm', 'r', 'ao', 'o')
TEXTURES['crack_line'] = _maps(f'{_DR}/detail/road_crack', 't_road_crack', 'b', 'nm', 'o')
TEXTURES['wear'] = _maps(f'{_DR}/asphalt/m_asphalt_damaged_01', 't_asphalt_damaged_01', 'b', 'nm', 'r', 'ao', 'o')
# (the single crack at .14 was a ruled black line down a yard's driveway in the game, roads run-02)
WEAR = {'crack_net': ([.06, .06, .065, 1], 60, [.24, .24, .24, 1]), 'crack_line': ([.05, .05, .055, 1], 70, [.3, .3, .3, 1]),
        'wear': ([.24, .24, .23, 1], 105, [.5, .5, .49, 1])}
for _k, (_colour, _ref, _tint) in WEAR.items():
    KINDS[_k] = (_k, _colour, 'ASPHALT', 1.0, 'strip')
    EXTRA[_k] = {'alphaTest': True, 'alphaRef': _ref, 'castShadows': False}
    BUILDING_FALLBACK[_k] = None
KINDS['ac_unit'] = ('cladding', [.84, .84, .82, 1], 'METAL', 1.0, 'wall')
KINDS['dish'] = ('cladding', [.86, .86, .85, 1], 'METAL', 1.0, 'wall')
BUILDING_FALLBACK['ac_unit'] = BUILDING_FALLBACK['dish'] = None
FALLBACK.update(BUILDING_FALLBACK)
# footpaths and fences (decoration, no collision)
KINDS['footway'] = ('paving', [.50, .48, .46, 1], 'ASPHALT', 2.0, 'plan')
KINDS['footway_asphalt'] = ('road_city', [.20, .21, .22, 1], 'ASPHALT', 6.0, 'plan')
KINDS['trodden'] = ('trodden', [.42, .36, .28, 1], 'DIRT', 3.0, 'plan')
KINDS['fence_wall'] = ('fence_po2', [.62, .62, .60, 1], 'ROCK', 2.5, 'wall')
KINDS['fence_mesh'] = ('fence_mesh', [.30, .32, .30, 1], 'METAL', 2.0, 'wall')
KINDS['car'] = ('car', [.6, .6, .62, 1], 'METAL', 1.0, 'wall')       # parked cars carry their own UVs
# A yard's own things (generator.lua YARD): playground frames, sandpits, mushrooms and container
# screens take a cell of the paint atlas (fast_art.YARD_COLOURS), as cars do. Front gardens and
# playgrounds are fenced with a low railing of bars: one quad, the bars cut by opacity, the paint
# a tint over a white map (an sRGB factor: the colour itself over 255).
TEXTURES['yard'] = {'baseColorMap': f'{ART}/real/yard.color.png'}
KINDS['yard'] = ('yard', [.6, .6, .6, 1], 'METAL', 1.0, 'wall')
# the paints of a house's parts (homes.lua, fast_art.home_art): trim boards, posts, shutters,
# gutters, tanks and panels take a cell of this atlas; thin boards are seen from both sides
TEXTURES['home_trim'] = {'baseColorMap': f'{ART}/real/home_trim.color.png'}
KINDS['home_trim'] = ('home_trim', [.6, .6, .6, 1], 'METAL', 1.0, 'wall')
EXTRA['home_trim'] = {'doubleSided': True}
# cut-out decorations of a house (home_deco.py, homes.lua M.living): one atlas of vines, pots, washing,
# ironwork and aerials, each cut by opacity and seen from both sides; only where its paid sheets are there
import home_deco as _deco
HOME_DECO_MIP_REF = _deco.REF
TEXTURES['home_deco'] = {'baseColorMap': f'{ART}/real/home_deco.color.png', 'opacityMap': f'{ART}/real/home_deco_o.data.png'}
KINDS['home_deco'] = ('home_deco', [.45, .5, .4, 1], 'ROCK', 1.0, 'wall')
EXTRA['home_deco'] = {'alphaTest': True, 'alphaRef': _deco.REF, 'doubleSided': True, 'castShadows': False}
# the flags of the world's countries on their poles (flag_art.py, generator.lua 'flagpole'): one
# atlas, a flag a cell, cut by opacity (Nepal's is no rectangle)
TEXTURES['flags'] = {'baseColorMap': f'{ART}/real/flags.color.png', 'opacityMap': f'{ART}/real/flags_o.data.png'}
KINDS['flags'] = ('flags', [.94, .94, .94, 1], 'METAL', 1.0, 'wall')
FLAGS_REF = 128
EXTRA['flags'] = {'alphaTest': True, 'alphaRef': FLAGS_REF}
TEXTURES['brand_sign'] = {'baseColorMap': f'{ART}/real/brand_sign.color.png'}
KINDS['brand_sign'] = ('brand_sign', [1, 1, 1, 1], 'METAL', 1.0, 'wall')
# photographs of real stores squared up into facades (fast_art.SHOP_PHOTOS)
TEXTURES['brand_photo'] = {'baseColorMap': f'{ART}/real/brand_photo.color.png'}
KINDS['brand_photo'] = ('brand_photo', [1, 1, 1, 1], 'ROCK', 1.0, 'wall')
# shop fronts drawn at art build time (fast_storefront.py), by night their rooms glow
TEXTURES['storefront'] = {'baseColorMap': f'{ART}/real/storefront.color.png'}
KINDS['storefront'] = ('storefront', [1, 1, 1, 1], 'METAL', 1.0, 'wall')
# a low-voltage line's wires (generator.lua BLD.powerLines): thin upright ribbons, seen from both sides
KINDS['wire'] = (None, [.05, .05, .05, 1], 'METAL', 1.0, 'wall')
EXTRA['wire'] = {'doubleSided': True, 'castShadows': False}
# Railway tracks (generator.lua RAIL): the bed is concrete sleepers on ballast drawn at art build
# (fast_art.rail_art), u across it and v along it, its stony shoulders cut by opacity. The rails
# are steel boxes, worn bright on top and rusty down the sides.
TEXTURES['track'] = {'baseColorMap': f'{ART}/real/track.color.png', 'normalMap': f'{ART}/real/track.normal.png',
                     'opacityMap': f'{ART}/real/track_o.data.png', 'roughnessFactor': .95}
KINDS['track'] = ('track', [.44, .42, .39, 1], 'GRAVEL', 1.0, 'strip')
EXTRA['track'] = {'alphaTest': True, 'alphaRef': 60, 'castShadows': False}
TRACK_MIP_REF = 80
# Field tracks in the real pack (generator.lua ROADS.ruts): the game's dirt-road decal (crown,
# wheel ruts, dusty edges; its maps through the VFS) laid over the track's bed, u across and v
# along. The opacity is our own (fast_art.ruts_art): solid over the middle RUTS_CORE of the width,
# where the bed lies, and ragged outside it, on the verge. 'ruts_two' opens a ragged gap down the
# middle where the bed's grass shows. The bed and its collision stay the carriageway they were:
# every other pack hides these (fast_art.pack_fields) and keeps its old track.
RUTS_STEM = '/assets/materials/decalroad/dirt/Dirt_road_variation_02/t_dirt_variation_02'
RUTS_CORE = 1 / 1.45          # the bed's share of the decal's width (generator.lua DECAL.rutsWide)
_RUTS_MAPS = _maps('/assets/materials/decalroad/dirt/Dirt_road_variation_02', 't_dirt_variation_02', 'b', 'nm', 'r', 'ao')
TEXTURES['ruts'] = {**_RUTS_MAPS, 'opacityMap': f'{ART}/real/ruts_o.data.png'}
TEXTURES['ruts_two'] = {**_RUTS_MAPS, 'opacityMap': f'{ART}/real/ruts_two_o.data.png'}
# tints over the map's sRGB mean (155 146 128): the dirt of the bed they cover, grey gravel, the
# pale dry dirt of the map as it is. The dirt is matched in game to the bed (road_dirt) on the
# far tiles, which have no ruts: at Vytachiv in sun the bed came out 159 134 93 and .78 .72 .68
# ruts 178 153 124, pale pink sand (rural-ruts-20261117).
RUTS = {'ruts_dirt': ('ruts', [.70, .63, .51, 1], 'DIRT'), 'ruts_two': ('ruts_two', [.70, .63, .51, 1], 'DIRT'),
        'ruts_gravel': ('ruts', [.86, .88, .94, 1], 'GRAVEL'), 'ruts_dry': ('ruts', [1, 1, 1, 1], 'DIRT')}
RUTS_REF = 100
for _k, (_tex, _tint, _ground) in RUTS.items():
    KINDS[_k] = (_tex, _tint, _ground, 1.0, 'strip')
    EXTRA[_k] = {'alphaTest': True, 'alphaRef': RUTS_REF, 'castShadows': False}
# an older game without the maps loads a flat colour; the generator then draws no ruts at all
FALLBACK.update({_k: None for _k in RUTS})
# Deep mud (universe.lua): the game's own terrain mud every 4 m, and its mud under the tyres. The
# open land, the fields and the unpaved roads of the mud universe are drawn with it.
_MUD = '/assets/materials/terrain/mud/mud/t_mud'
TEXTURES['mud'] = {'baseColorMap': _MUD + '_b.png', 'normalMap': _MUD + '_nm.png', 'roughnessMap': _MUD + '_r.png',
                   'ambientOcclusionMap': _MUD + '_ao.png'}
KINDS['mud'] = ('mud', [.23, .18, .13, 1], 'MUD', 4.0, 'plan')
FALLBACK['mud'] = None
KINDS['rail'] = (None, [.58, .58, .59, 1], 'METAL', 1.0, 'wall')
KINDS['rail_side'] = (None, [.31, .23, .18, 1], 'METAL', 1.0, 'wall')
# gilded domes (generator.lua BLD.dome)
KINDS['roof_gold'] = (None, [.83, .66, .22, 1], 'METAL', 2.0, 'roof')
TEXTURES['railing'] = {'baseColorMap': f'{ART}/real/railing.color.png', 'opacityMap': f'{ART}/real/railing_o.data.png'}
RAILINGS = {'railing_blue': (52, 98, 150), 'railing_green': (46, 104, 70), 'railing_dark': (52, 54, 56)}
for _k, _rgb in RAILINGS.items():
    KINDS[_k] = ('railing', [_c / 255 for _c in _rgb] + [1], 'METAL', 1.0, 'wall')
    EXTRA[_k] = {'alphaTest': True, 'alphaRef': 60, 'doubleSided': True, 'castShadows': False}
RAILING_MIP_REF = 80
# A far tile's trees (generator.lua VEG.CARD): cards cut out of one drawn sheet of four tree
# silhouettes (far_tree_art.py), seen from both sides. 'strip': the generator's own UVs.
TEXTURES['far_tree'] = {'baseColorMap': f'{ART}/real/far_trees.color.png', 'opacityMap': f'{ART}/real/far_trees_o.data.png'}
KINDS['far_tree'] = ('far_tree', [.22, .30, .16, 1], 'GRASS', 1.0, 'strip')
EXTRA['far_tree'] = {'alphaTest': True, 'alphaRef': 96, 'doubleSided': True, 'castShadows': False}
FAR_TREE_MIP_REF = 96
# A wood's floor in a far tile (generator.lua emitTri) is its crowns in their own shade, not the
# litter of the near floor: the leaves' photo (fast_photo forest: leaves_brown) read rust-brown
# between the far cards from 1-4 km (visual night 16.12, Kukul's ridges). far_tree_art's dark and
# mid crowns, flat: no map, nothing to stream.
KINDS['forest_far'] = (None, [.14, .21, .10, 1], 'GRASS', 24.0, 'plan')
# a playground's sand: a flat colour (the beach sheet read as grey asphalt in the yard)
KINDS['sand'] = (None, [.80, .71, .53, 1], 'SAND', 3.0, 'plan')
# the photo ground covers a 24 m sheet (fast_photo.GROUND_M)
for _k in ('ground', 'forest'):
    KINDS[_k] = KINDS[_k][:3] + (_photo.GROUND_M,) + KINDS[_k][4:]
KINDS['park'] = ('grass', [.30, .40, .22, 1], 'GRASS', _photo.GROUND_M, 'plan')


# baseColorFactor per kind: the game's grass is dry West Coast grass; Kyiv's is green
TINT = {'ground': [.55, .85, .42, 1], 'forest': [.36, .58, .28, 1], 'paved': [.62, .62, .60, 1]}
TINT.update({_k: _v[1] for _k, _v in RUTS.items()})
TINT['glyphs_dark'] = [.03, .03, .035, 1]
TINT['glyphs_red'] = [.72, .08, .06, 1]
TINT['poi_marks_dark'] = [.03, .03, .035, 1]
TINT['tour_names_dark'] = [.03, .03, .035, 1]
TINT.update({_k: _v for _k, _v in TYPE_KINDS.items() if _k.endswith('_dark')})
TINT.update({_k: [_c / 255 for _c in _rgb] + [1] for _k, _rgb in RAILINGS.items()})
# Lines as East Coast paints them. The edge grass tint was set from linear means but acts as an
# sRGB factor (_factor below); in game it sits at .9 of the verge, so it stays. The dirt edge is
# twice as bright as the asphalt: a little darker and less yellow reads as a gravel shoulder; a
# blue-grey tint made a second, darker asphalt (decals-trunk-05).
TINT.update({'mark': [.99, .99, .99, 1], 'mark_yellow': [.94, .79, .27, 1],
             'edge_grass': [.84, 1, .73, 1], 'edge_dirt': [.74, .72, .70, 1]})
TINT.update({_k: _v[2] for _k, _v in WEAR.items()})     # a seated road's cracks and worn stretches
def _factor(srgb, mean):
    """baseColorFactor that takes a map whose linear mean is `mean` to the colour `srgb` (0-255).
    The game reads the factor as an sRGB colour: it multiplies by about factor ** 2.2. A plinth
    with a .26 factor came out at a twentieth of the wall above it in the same shade, where .26
    of the map's albedo would have been a third (bld-hatne-04)."""
    def linear(c):
        c /= 255
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4

    def encode(m):
        return 12.92 * m if m <= .0031308 else 1.055 * m ** (1 / 2.4) - .055
    return [round(min(1., encode(min(1., linear(c) / mean))), 3) for c in srgb] + [1]


# Building colours (sRGB) over the maps' linear means: aged asbestos slate (158 158 150), metal
# tile in RAL 3009 (112 38 32), 8017 (74 52 46) and 6005-ish (32 72 54), pale cladding (176 182
# 188), a grey plinth (130 127 120), brown-grey stained boards (150 140 125).
TINT.update({'roof_sheet': _factor((158, 158, 150), .677), 'roof_mtile_red': _factor((112, 38, 32), .355),
             'roof_mtile_brown': _factor((74, 52, 46), .355), 'roof_mtile_green': _factor((32, 72, 54), .355),
             'clad_metal': _factor((176, 182, 188), .677), 'plinth': _factor((130, 127, 120), .862),
             'ac_unit': _factor((214, 214, 208), .677), 'dish': _factor((222, 222, 218), .677),
             'gable': _factor((150, 140, 125), .641)})
# House walls: lime-washed white, ochre, the blue and green of village houses, a pink; aged
# plaster as it is; red brick as it is; silicate brick off-white; beige siding; old dark wood as
# it is. Plinths grey or painted red-brown.
TINT.update({'hw_white': _factor((236, 234, 226), .885), 'hw_yellow': _factor((226, 196, 124), .885),
             'hw_blue': _factor((170, 196, 216), .885), 'hw_green': _factor((182, 206, 168), .885),
             'hw_pink': _factor((226, 192, 182), .885), 'hw_silicate': _factor((222, 218, 206), .948),
             'hw_siding': _factor((188, 180, 156), .486), 'plinth_brown': _factor((112, 68, 56), .862),
             # mild soot darkening; the game treats the factor as sRGB (see _factor)
             'chimney': [.86, .8, .76, 1]})

# Stock PBR textures: referenced in the installed game, never copied into the mod.
for _name, _path in {
    'rock': 'rock/macro_rocky/t_macro_rocky',
    'scree': 'rock/terrain_dirt_rocky/t_dirt_rocky',
    'sand': 'sand/t_sand/t_sand',
}.items():
    _base = '/assets/materials/terrain/' + _path
    TEXTURES[_name] = {'baseColorMap': _base + '_b.color.dds',
                       'normalMap': _base + '_nm.normal.dds',
                       'roughnessMap': _base + '_r.data.dds'}

# A rock wall (generator.lua VEG.CLIFF: bare rock steeper than 50 deg, with the place's description):
# the game's cliff stone, its layers across the wall, at a wall's scale; its own detail map for the
# grain up close. The macro rock of bare_rock is gravel 12 m a repeat: from a kilometre a Dolomite
# tower's face was one smooth grey (visual night 16.12). The cliff's base colour has no .dds in the
# game (0.40): the .png is the file the game loads.
_cliff = '/assets/materials/terrain/rock/t_rock_cliff_01/t_rock_cliff_01'
TEXTURES['cliff'] = {'baseColorMap': _cliff + '_b.png', 'normalMap': _cliff + '_nm.normal.dds',
                     'roughnessMap': _cliff + '_r.data.dds', 'detailMap': _cliff + '_detail_b.data.dds',
                     'detailScale': [10, 10], 'detailBaseColorMapStrength': .35}
KINDS['cliff'] = ('cliff', [.88, .86, .80, 1], 'ROCK', 40, 'plan')
TINT['cliff'] = KINDS['cliff'][1]

# Macrocolour comes from mapped land use; fine grain uses existing tileable PBR.
for _kind, _tex, _tint, _ground, _scale in (
    ('meadow', 'grass', [.72, .83, .48, 1], 'GRASS', 24),
    ('farmland', 'dirt', [.68, .60, .36, 1], 'DIRT', 24),
    ('orchard', 'grass', [.59, .72, .38, 1], 'GRASS', 24),
    ('vineyard', 'dirt', [.70, .65, .46, 1], 'DIRT', 12),
    ('scrub', 'grass', [.57, .64, .37, 1], 'GRASS', 24),
    ('heath', 'grass', [.68, .62, .43, 1], 'GRASS', 24),
    ('bare_rock', 'rock', [.87, .87, .84, 1], 'ROCK', 12),
    ('scree', 'scree', [.85, .82, .76, 1], 'GRAVEL', 12),
    ('beach', 'sand', [1, .96, .85, 1], 'SAND', 12),
    ('wetland', 'dirt', [.40, .44, .32, 1], 'MUD', 12),
    ('glacier', None, [.88, .92, .95, 1], 'SNOW', 24),
    ('bare_ground', 'dirt', [.86, .78, .62, 1], 'DIRT', 12),
):
    KINDS[_kind] = (_tex, _tint, _ground, _scale, 'plan')
    TINT[_kind] = _tint
# A station's or a yard's ground (landuse=railway, a 'paved' area: generator.lua draws it in
# this): grey ballast, not the concrete of a car park
KINDS['ballast'] = ('scree', [.60, .58, .55, 1], 'GRAVEL', 4, 'plan')
TINT['ballast'] = KINDS['ballast'][1]

# Country carriageways, worst last. groundType is what the tyres feel.
for _kind, _tex, _tint, _ground, _scale in (
    ('road_worn', 'road_worn', [1, 1, 1, 1], 'ASPHALT', 6),
    ('road_gravel', 'scree', [.78, .74, .68, 1], 'GRAVEL', 4),
    ('road_dirt', 'dirt', [.70, .58, .40, 1], 'DIRT', 4),
    ('road_broken', 'dirt', [.58, .52, .36, 1], 'DIRT', 3),
    ('road_track', 'grass', [.62, .68, .40, 1], 'DIRT', 4),
):
    KINDS[_kind] = (_tex, _tint, _ground, _scale, 'plan')
    TINT[_kind] = _tint
# Asphalt over the one aerial base (linear mean .12, fast_art.BASE_MEAN): a town street of grey
# aged asphalt, a worn one lighter and warmer, a fresh one dark.
for _kind, _srgb in (('road', (83, 83, 82)), ('footway_asphalt', (83, 83, 82)), ('road_worn', (99, 97, 92)),
                     ('road_major', (62, 62, 63))):
    KINDS[_kind] = KINDS[_kind][:3] + (ROAD_M,) + KINDS[_kind][4:]
    TINT[_kind] = _factor(_srgb, .12)
# The same asphalts drawn as lanes (generator.lua ROADS.laneBands; the real pack's near tiles): one
# sheet over a lane, LANE_W m across and LANE_M m along it (uv mode 'strip'), with what a world
# projection cannot carry: wheel paths, the lane's dark middle, the seam between lanes
# (fast_art.lane_sheets). Its linear mean is the base's (fast_art.BASE_MEAN), so a lane and the
# plain asphalt of the junction it runs into are one colour under one tint; each keeps the fine
# detail of its plain asphalt over DETAIL_M.
LANE_W, LANE_M = 3.5, 28.0
_LANE = {'baseColorMap': f'{ART}/real/road_lane.color.png', 'normalMap': f'{ART}/real/road_lane.normal.png',
         'roughnessMap': f'{ART}/real/road_lane.data.png',
         'detailScale': [LANE_W / DETAIL_M, LANE_M / DETAIL_M], 'detailNormalMapStrength': 1.0,
         'detailRoughnessMapStrength': .15}
LANES = {'road_lane': 'road', 'road_major_lane': 'road_major', 'road_worn_lane': 'road_worn'}
for _kind, _plain in LANES.items():
    _detail = TEXTURES[KINDS[_plain][0]]
    TEXTURES[_kind] = {**_LANE, **{_k: _detail[_k] for _k in ('detailMap', 'detailBaseColorMapStrength', 'detailNormalMap',
                                                               'roughnessDetailMap')}}
    KINDS[_kind] = (_kind, KINDS[_plain][1], 'ASPHALT', LANE_M, 'strip')
    TINT[_kind] = TINT[_plain]

# OSM areas that change the ground under them (anything else stays grass)
PAVED = {'industrial', 'commercial', 'retail', 'railway', 'garages', 'construction', 'depot'}
WOODS = {'forest', 'wood'}


PARKS = {'park', 'garden', 'recreation_ground', 'cemetery', 'village_green'}


ISLANDS = {'area:highway': 'traffic_island', 'traffic_calming': 'island'}
# Zones that keep their ground free (GENERATION_GAPS G03): each takes the cover that plants like
# it. A sports ground is open, a school or hospital site a yard, allotments an orchard.
FIELDS = {'pitch', 'track'}
HARD_FIELDS = {'asphalt', 'concrete', 'tartan', 'rubber', 'acrylic', 'paving_stones', 'paved', 'clay', 'sand', 'dirt', 'gravel'}
SITES = {'school', 'kindergarten', 'college', 'university', 'hospital', 'clinic'}


def ground_kind(tags):
    """'island' (a raised traffic island: the generator shapes it on the road), 'paved', 'forest',
    'park', 'residential', 'pier' (a deck over the water, drawn by the generator; no ground of its
    own), 'pool' (an outdoor swimming pool, the same) or None for an OSM area's tags. An airfield's
    paved apron, helipad or runway outline is 'paved'."""
    if any(tags.get(k) == v for k, v in ISLANDS.items()) and tags.get('area') != 'no':
        return 'island'
    if tags.get('leisure') == 'playground':
        return 'playground'           # a yard's sandpit and swings (generator.lua YARD.playground)
    if tags.get('railway') == 'platform' and tags.get('area') != 'no':
        if buried(tags):
            return None               # a metro station's, under the street: nothing on the ground
        return 'paved'                # its slab: generator.lua SCATTER.platform
    if tags.get('man_made') == 'pier' and tags.get('area') == 'yes':
        return 'pier'                 # its deck on piles: generator.lua SCATTER.pierArea (issue #45)
    if (tags.get('leisure') == 'swimming_pool' and tags.get('location') not in ('indoor', 'roof', 'rooftop', 'underground')
            and tags.get('indoor') != 'yes' and tags.get('covered') != 'yes'):
        return 'pool'                 # its water and coping: generator.lua SCATTER.pool (issue #46)
    if tags.get('aeroway') in AERO_AREAS and tags.get('surface') not in UNPAVED:
        return 'paved'                # an apron, a helipad, a runway mapped as an area (issue #43)
    if tags.get('leisure') in FIELDS:
        return 'paved' if tags.get('surface') in HARD_FIELDS else 'meadow'     # generator.lua VEG.fields
    if tags.get('amenity') in SITES or tags.get('leisure') in ('sports_centre', 'stadium'):
        return 'residential'
    if tags.get('landuse') == 'allotments':
        return 'orchard'
    if (tags.get('landuse') in PAVED or tags.get('amenity') == 'parking' or tags.get('place') == 'square'
            or tags.get('highway') == 'pedestrian' and tags.get('area') == 'yes'):
        return 'paved'                # a pedestrian area is a square to the generator
    if tags.get('landuse') in WOODS or tags.get('natural') in WOODS:
        return 'forest'
    if tags.get('leisure') in PARKS or tags.get('landuse') in PARKS:
        return 'park'
    if tags.get('landuse') == 'residential':
        return 'residential'          # yards: trees between the blocks, ground stays grass
    return nature.ground_kind(tags)


PATHS = {'footway': 2.0, 'path': 1.2, 'pedestrian': 4.0, 'cycleway': 2.0, 'steps': 2.0, 'bridleway': 1.5,
         'track': 3.0}
UNPAVED = {'unpaved', 'dirt', 'ground', 'earth', 'grass', 'sand', 'gravel', 'fine_gravel', 'compacted', 'mud', 'wood'}


# Railway tracks the generator lays (generator.lua RAIL): rails on a ballast bed, flush with the
# carriageway where they cross or run along a road. A track in a tunnel stays off the map, and a
# metro (railway=subway) runs in tunnels nearly everywhere, often with no tunnel tag: only its
# pieces up on a bridge or a layer over the ground are laid (a guideway, generator.lua
# RAIL.ELEVATED; issue #44). A monorail is laid like a light rail.
RAILS = ('rail', 'light_rail', 'tram', 'narrow_gauge', 'monorail')
RAILS_UP = ('subway',)
# An airfield (issue #43): a runway or a taxiway way is a line the generator paves and marks
# (generator.lua AERO; a closed one is its area, Store.build_scene), these areas are paved ground
AEROWAYS = ('runway', 'taxiway')
AERO_AREAS = ('apron', 'runway', 'taxiway', 'helipad')
# the tags of a track the generator reads: the rest (names, operators, voltages) only grow the pack
RAIL_TAGS = ('railway', 'gauge', 'usage', 'service', 'electrified', 'embedded', 'bridge', 'layer', 'embankment')


def up(tags):
    """True for a way on a bridge or a layer over the ground (1 and up)."""
    if tags.get('bridge') not in (None, 'no'):
        return True
    try:
        return int(str(tags.get('layer') or '0').split(';')[0]) >= 1
    except ValueError:
        return False


def buried(tags):
    """True for a thing mapped under the ground by its own tags: its location, a tunnel, a layer or
    a level below zero. A metro station's platform lies on the map where the street is: it is no
    paved ground and no slab there (generator.lua SCATTER.buried; Kyiv's Akademmistechko stood as a
    concrete block across Palladina and Yefremova)."""
    if tags.get('location') == 'underground' or tags.get('tunnel') not in (None, 'no'):
        return True
    for key in ('layer', 'level'):
        value = str(tags.get(key) or '').lstrip()
        if value.startswith('-') and value[1:].lstrip()[:1] in tuple('0123456789'):
            return True
    return False


def rail_tags(tags):
    """The RAIL_TAGS of a track way, as a plain dict."""
    return {k: tags.get(k) for k in RAIL_TAGS if tags.get(k) is not None}


def line_kind(tags):
    """'path', 'fence', 'guard_rail', 'hedge', 'gantry' (an overhead sign frame across a road), 'tree_row',
    'rail' (a railway or tram track), 'aeroway' (a runway or taxiway), 'pier', 'platform' (a railway
    platform mapped as a line; a closed one, like a closed aeroway, is an area, Store.build_scene) or
    'power' (a street's own wires) for an OSM way drawn as a
    line, 'coastline' for the shore the exporter fixes the DEM with (never drawn), else None."""
    if tags.get('natural') == 'coastline':
        return 'coastline'
    if ((tags.get('railway') in RAILS or tags.get('railway') in RAILS_UP and up(tags)) and tags.get('tunnel') in (None, 'no')
            and tags.get('covered') in (None, 'no') and tags.get('area') != 'yes'):
        return 'rail'
    if tags.get('aeroway') in AEROWAYS and tags.get('area') != 'yes':
        return 'aeroway'
    if tags.get('man_made') == 'gantry':
        return 'gantry'
    h = tags.get('highway')
    if (h in PATHS and tags.get('area') != 'yes'
            and tags.get('bridge') in (None, 'no') and tags.get('tunnel') in (None, 'no')
            and tags.get('layer', '0') in ('0', '')):
        return 'path'
    if tags.get('natural') == 'tree_row':
        return 'tree_row'
    if tags.get('barrier') in ('fence', 'wall'):
        return 'fence'
    if tags.get('barrier') == 'guard_rail':
        return 'guard_rail'
    if tags.get('barrier') == 'hedge':
        return 'hedge'
    # a pier nobody mapped a way along (one with highway=footway is a path above, and keeps this tag):
    # the generator lays a deck on piles along either (YARD.scatter)
    if tags.get('man_made') == 'pier' and tags.get('area') != 'yes':
        return 'pier'
    if tags.get('railway') == 'platform' and tags.get('area') != 'yes' and not buried(tags):
        return 'platform'
    # a street's own wires. The main grid (power=line, its towers, substations) stays off the map
    if tags.get('power') == 'minor_line':
        return 'power'
    return None


# Road details painted or shaped by the generator at a way node (it finds the road under the
# node). 'stop_sign' because 'stop' is a bus stop: an older runtime skips unknown kinds.
ROAD_DETAILS = ('crossing', 'give_way', 'stop_sign', 'mini_roundabout', 'turning_circle', 'passing_place')
UNMARKED = ('no', 'none', 'unmarked')


# Every key point_kind reads: the exporter hands Python only nodes with one of them.
POINT_KEYS = ('highway', 'traffic_sign', 'railway', 'natural', 'public_transport', 'entrance', 'leisure', 'amenity', 'barrier', 'shop', 'man_made', 'vending', 'tourism', 'historic', 'mountain_pass', 'advertising', 'emergency', 'aeroway', 'healthcare', 'waterway', 'brand', 'operator', 'name',
              'brand:uk', 'brand:en', 'name:uk', 'name:en', 'name:ru', 'operator:uk',
              'operator:en', 'operator:ru', 'brand:wikidata', 'operator:wikidata')


def point_kind(tags):
    """'stop', 'signal' or one of ROAD_DETAILS for an OSM node, else None."""
    retail_kind = retail.kind(tags)
    # a pack with the storefront experiment keeps its shops as POIs with their real names
    if retail_kind and not (POIS and retail_kind == 'service' and poi(tags)):
        return retail_kind
    highway = tags.get('highway')
    if tags.get('natural') == 'tree':
        return 'tree'
    if highway == 'street_lamp':
        return 'lamp'
    if highway == 'crossing':
        marked = tags.get('crossing:markings', tags.get('crossing'))
        return None if marked in UNMARKED else 'crossing'
    if highway == 'give_way':
        return 'give_way'
    if highway == 'stop':
        return 'stop_sign'
    if highway == 'mini_roundabout':
        return 'mini_roundabout'
    if highway in ('turning_circle', 'turning_loop'):
        return 'turning_circle'
    if highway == 'passing_place':
        return 'passing_place'
    # Retain the surveyed fact even when an older runtime does not draw it.
    if highway == 'traffic_signals':
        return 'signal'
    if highway == 'speed_camera':
        return 'speed_camera'
    if tags.get('railway') == 'level_crossing':
        return 'level_crossing'
    if tags.get('traffic_sign'):
        return 'traffic_sign'
    if tags.get('highway') == 'bus_stop' or (tags.get('public_transport') == 'platform' and
                                              any(tags.get(k) == 'yes' for k in ('bus', 'trolleybus', 'tram'))):
        return 'stop'
    # a block's stair doors (benches, a canopy and a gap in the front garden) and a playground
    # drawn as a node
    if tags.get('entrance') in ENTRANCES:
        return 'entrance'
    if tags.get('leisure') == 'playground':
        return 'playground'
    # street furniture where it stands (generator.lua: the points' loop, BLD.openGates)
    if tags.get('amenity') == 'bench':
        return 'bench'
    if tags.get('amenity') == 'waste_basket':
        return 'waste_basket'
    if tags.get('barrier') == 'lift_gate':
        return 'lift_gate'
    if tags.get('barrier') in ('gate', 'swing_gate', 'sliding_gate', 'wicket_gate'):
        return 'gate'
    if POIS and poi(tags):
        return 'poi'
    if pin_category(tags):
        return 'pin'
    if POIS and tags.get('entrance') in DOORS:
        return 'door'
    return None


# Points of interest a driver looks for (docs/POI.md, wave 1): (key, value, category), the
# first match wins. A node becomes a 'pin' point, an area a pin at a point inside it unless a
# node of the same category stands there. The runtime draws a category's icon on the map and,
# for some, an object in the world (generator.lua PIN); a category it does not know it skips.
# Mirrored by rust/crates/cells (rules.rs pin_category) through native_tool.scene_rules.
PIN_RULES = (
    # nothing military, ever (docs/POI.md): a rule of no category stops the search
    ('military', '*', ''), ('aerodrome:type', 'military', ''), ('landuse', 'military', ''),
    ('amenity', 'atm', 'atm'), ('amenity', 'payment_terminal', 'payment_terminal'),
    ('amenity', 'bureau_de_change', 'exchange'),
    ('vending', 'water', 'water_vending'), ('vending', 'drinking_water', 'water_vending'),
    ('vending', 'coffee', 'coffee_vending'),
    ('amenity', 'toilets', 'toilets'), ('amenity', 'parking', 'parking'),
    ('amenity', 'drinking_water', 'drinking_water'), ('amenity', 'bbq', 'picnic'),
    ('shop', 'car', 'car_dealer'), ('shop', 'car_parts', 'car_parts'), ('shop', 'motorcycle', 'car_parts'),
    ('shop', 'kiosk', 'kiosk'),
    ('highway', 'rest_area', 'rest_area'), ('highway', 'services', 'rest_area'),
    ('tourism', 'motel', 'motel'), ('tourism', 'hotel', 'hotel'), ('tourism', 'hostel', 'hotel'),
    ('tourism', 'guest_house', 'hotel'), ('tourism', 'apartment', 'hotel'), ('tourism', 'chalet', 'hotel'),
    ('tourism', 'picnic_site', 'picnic'), ('leisure', 'picnic_table', 'picnic'),
    ('tourism', 'viewpoint', 'viewpoint'),
    ('historic', 'wayside_cross', 'cross'), ('man_made', 'cross', 'cross'), ('historic', 'wayside_shrine', 'shrine'),
    ('natural', 'peak', 'peak'), ('natural', 'volcano', 'peak'),
    ('mountain_pass', 'yes', 'pass'), ('natural', 'saddle', 'pass'),
    ('natural', 'spring', 'spring'), ('man_made', 'water_well', 'well'),
    ('railway', 'tram_stop', 'tram_stop'),
    # the street (wave 5): objects in the world, not on the map (generator.lua BLD.PIN.street);
    # nothing a car drives over or into: no speed bumps, no bollards or blocks on the carriageway
    ('advertising', 'billboard', 'billboard'), ('advertising', 'column', 'ad_column'),
    ('amenity', 'waste_disposal', 'waste_disposal'), ('amenity', 'recycling', 'recycling'),
    *((('shelter_type', v, 'gazebo') for v in ('gazebo', 'pavilion', 'picnic_shelter', 'weather_shelter'))),
    ('emergency', 'fire_hydrant', 'hydrant'), ('man_made', 'flagpole', 'flagpole'),
    ('amenity', 'telephone', 'telephone'), ('amenity', 'hunting_stand', 'hunting_stand'),
    ('man_made', 'street_cabinet', 'street_cabinet'), ('amenity', 'post_box', 'post_box'),
    ('amenity', 'clock', 'clock'), ('amenity', 'taxi', 'taxi'),
    ('amenity', 'bicycle_parking', 'bicycle_parking'), ('amenity', 'bicycle_rental', 'bicycle_rental'),
    ('leisure', 'fitness_station', 'fitness_station'),
    # networks and big formats (wave 2): on the map now, their look later
    *((('shop', v, 'mall') for v in ('mall', 'department_store'))),
    *((('shop', v, 'diy') for v in ('doityourself', 'hardware', 'furniture', 'garden_centre', 'agrarian'))),
    *((('amenity', v, 'clinic') for v in ('clinic', 'doctors', 'dentist'))), ('healthcare', 'laboratory', 'clinic'),
    ('amenity', 'parcel_locker', 'parcel_locker'),
    # sights (wave 4): on the map now, their look later
    ('historic', 'monument', 'monument'), ('historic', 'memorial', 'monument'), ('man_made', 'obelisk', 'monument'),
    *((('historic', v, 'castle') for v in ('castle', 'fort', 'city_gate', 'manor'))),
    ('man_made', 'windmill', 'windmill'), ('natural', 'cave_entrance', 'cave'),
    ('natural', 'rock', 'rock'), ('natural', 'stone', 'rock'), ('waterway', 'waterfall', 'waterfall'),
    # the grey zone (the user's decision of 15.11.2026): civil places a driver finds the way by
    ('railway', 'subway_entrance', 'metro'), ('railway', 'station', 'station'), ('railway', 'halt', 'station'),
    ('aeroway', 'aerodrome', 'airfield'), ('aeroway', 'airstrip', 'airfield'),
    ('man_made', 'lighthouse', 'lighthouse'), ('amenity', 'ferry_terminal', 'ferry'),
    ('man_made', 'water_tower', 'water_tower'), ('amenity', 'library', 'library'),
    ('amenity', 'community_centre', 'culture'), ('amenity', 'hospital', 'hospital'),
    *((('amenity', v, 'school') for v in ('school', 'kindergarten', 'college', 'university'))),
    ('man_made', 'chimney', 'chimney'), ('man_made', 'silo', 'silo'), ('man_made', 'storage_tank', 'storage_tank'),
    *((('amenity', v, 'food') for v in ('cafe', 'restaurant', 'fast_food', 'bar', 'pub', 'ice_cream', 'food_court'))),
    *((('amenity', v, 'service_map') for v in ('bank', 'pharmacy', 'veterinary', 'post_office', 'car_wash', 'charging_station', 'fuel'))),
    *((('shop', v, 'service_map') for v in ('car_repair', 'tyres'))),
    *((('tourism', v, 'sight') for v in ('museum', 'attraction', 'artwork', 'gallery', 'zoo', 'theme_park', 'aquarium', 'information'))),
    *((('historic', v, 'sight') for v in ('ruins', 'archaeological_site', 'building'))),
    *((('leisure', v, 'leisure_map') for v in ('park', 'garden', 'playground', 'stadium', 'sports_centre', 'swimming_pool', 'fitness_centre', 'pitch'))),
    *((('amenity', v, 'leisure_map') for v in ('cinema', 'theatre', 'arts_centre', 'nightclub'))),
    ('highway', 'bus_stop', 'station_map'), ('amenity', 'bus_station', 'station_map'),
    ('shop', '*', 'shop_map'),
)
# The tags a pin keeps, in this order, then e2r_cat and (money points of a known bank) e2r_brand
PIN_TAGS = ('name', 'name:uk', 'name:en', 'brand', 'operator', 'ele', 'access', 'fee', 'summit:cross',
            'support', 'fire_hydrant:type', 'recycling_type', 'country', 'height',
            # what the coming looks read (docs/POI.md: a tag only when it shows something)
            'shop', 'cuisine', 'historic', 'memorial', 'artwork_type', 'tower:type', 'brand:wikidata',
            # what the point is and what is known of it (poi_types.py: its type by the most telling
            # key; the info stand's year, the card's author and article). No free text: a
            # description or an inscription stays in the map sidecar (build_map.POI_DETAILS)
            'tourism', 'amenity', 'leisure', 'natural', 'man_made', 'railway', 'aeroway', 'waterway', 'information',
            'healthcare', 'start_date', 'heritage', 'wikipedia', 'architect', 'artist_name')
PIN_MONEY = ('atm', 'payment_terminal', 'exchange')
# categories drawn in the world and on no map or search (generator.lua BLD.PIN.offMap)
PIN_OFF_MAP = frozenset(('billboard', 'ad_column', 'waste_disposal', 'recycling', 'gazebo', 'hydrant', 'flagpole',
                         'telephone', 'hunting_stand', 'street_cabinet', 'post_box', 'clock', 'taxi',
                         'bicycle_parking', 'bicycle_rental', 'fitness_station', 'chimney', 'silo', 'storage_tank'))


def pin_category(tags):
    """The PIN_RULES category of an OSM object, else None."""
    for key, value, category in PIN_RULES:
        if tags.get(key) == value or (value == '*' and tags.get(key) not in (None, '', 'no', 'vacant', 'closed', 'disused', 'abandoned')):
            return category or None
    return None


def pin_inside(tags):
    """Under ground or indoors (a passage's ATM, a mall's kiosk): the map shows it, the street
    has no object for it."""
    return (tags.get('level', '').strip().startswith('-') or tags.get('indoor', 'no') != 'no'
            or tags.get('location') in ('underground', 'indoor'))


def pin_tags(tags):
    """A pin's tags: PIN_TAGS it has, its category, its bank (retail's network) for money points,
    e2r_in = yes under ground or indoors."""
    tags = tags if isinstance(tags, dict) else dict(tags)
    category = pin_category(tags)
    out = {key: tags[key] for key in PIN_TAGS if tags.get(key)}
    out['e2r_cat'] = category
    if category in PIN_MONEY:
        network = retail._recognized(tags)
        if network in retail.SERVICE_NETWORKS:
            out['e2r_brand'] = network
    if pin_inside(tags):
        out['e2r_in'] = 'yes'
    return out


# Pins whose OSM area is kept as a 'pin_site' outline (docs/POI.md, L3): generator.lua lays a car
# dealer's lot, a rest area's pocket and a motel's or dealer's name pylon out on it
PIN_SITES = ('car_dealer', 'rest_area', 'motel')


def pin_site_tags(tags):
    """A pin site's tags: its pin_tags, e2r_bld = yes when the outline is a building (no lot)."""
    tags = tags if isinstance(tags, dict) else dict(tags)
    out = pin_tags(tags)
    if tags.get('building') not in (None, 'no'):
        out['e2r_bld'] = 'yes'
    return out


ENTRANCES = ('staircase', 'main', 'home')

# Commercial OSM nodes kept as facts (kind 'poi') for the storefront experiment: a shop, office
# or craft, or an amenity from this list (amenity alone is a bench or a school as often as a
# shop). Off unless EARTHNG_POIS=1 at build time: packs built without it are unchanged, and a
# runtime that does not know the kind skips it. All the node's tags travel with it.
POIS = os.environ.get('EARTHNG_POIS') == '1'
POI_KEYS = ('shop', 'office', 'craft', 'amenity', 'entrance', 'barrier')
POI_AMENITY = frozenset(('cafe', 'restaurant', 'fast_food', 'bar', 'pub', 'ice_cream', 'bank',
                         'bureau_de_change', 'money_transfer', 'payment_centre', 'pharmacy',
                         'post_office', 'dentist', 'doctors', 'clinic', 'veterinary', 'internet_cafe'))
POI_NOT = ('no', 'vacant', 'closed', 'disused', 'abandoned')
# Other mapped doors on a building's outline, with POIS: the evidence of which wall a shop opens
# on (a staircase, main or home door is an 'entrance' already)
DOORS = ('yes', 'shop', 'service', 'secondary')


def poi(tags):
    """True for a commercial node as defined above."""
    for key in ('shop', 'office', 'craft'):
        value = tags.get(key)
        if value and value not in POI_NOT:
            return True
    return tags.get('amenity') in POI_AMENITY


def point_keys():
    """Keys whose nodes the exporter hands to point_kind."""
    return POINT_KEYS + (POI_KEYS if POIS else ())


BUS_STOP = '/art/shapes/objects/s_busstop_jri.dae'
TRAFFIC_LIGHT = '/art/shapes/objects/trafficlight_city1.dae'
# the shapes' own facing: the yaw that turns their front to +x of the world (measured in game)
BUS_STOP_YAW = math.pi       # vis-12-stops: the open side faced away from the road
TRAFFIC_LIGHT_YAW = 0.0


def path_kind(tags):
    """Material of a footpath: paving tiles in the city, trodden earth on paths and tracks."""
    surface = tags.get('surface')
    if surface in UNPAVED or (surface is None and tags.get('highway') in ('path', 'track', 'bridleway')):
        return 'trodden'
    if surface == 'asphalt' or tags.get('highway') == 'cycleway':
        return 'footway_asphalt'
    return 'footway'


# the game's own tree shapes (precompiled .cdae next to each .dae); no collision, so a forest
# adds nothing to be:reloadCollision
TREES = ['/assets/meshes/foliage/trees_library/beech/tree_beech_forest_a.dae',
         '/assets/meshes/foliage/trees_library/beech/tree_beech_small_b.dae',
         '/assets/meshes/foliage/trees_library/birch/tree_aspen_forest_a.dae',
         '/assets/meshes/foliage/trees_library/birch/tree_aspen_small_b.dae',
         '/assets/meshes/foliage/trees_library/oak/tree_oak_forest_a.dae',
         '/assets/meshes/foliage/trees_library/oak/tree_oak_sml_a.dae']
LAMP = '/art/shapes/objects/lamp1.dae'     # the street lamp roadgen-v2 used
TREE_SPACING = {'forest': 9.0, 'park': 14.0}
TREES_PER_TILE = 900
_T = '/assets/meshes/foliage/trees_library'
# which trees where: Kyiv's streets are lined with chestnuts and lindens (oak and beech stand in),
# its yards with birches, poplars and old broad trees
TREE_SETS = {
    'street': [f'{_T}/oak/tree_oak_sml_a.dae', f'{_T}/oak/tree_oak_sml_b.dae', f'{_T}/beech/tree_beech_small_b.dae',
               f'{_T}/beech/tree_beech_small_c.dae'],
    'row': [f'{_T}/beech/tree_beech_small_b.dae', f'{_T}/beech/tree_beech_small_c.dae', f'{_T}/birch/tree_aspen_small_a.dae'],
    'yard': [f'{_T}/birch/tree_aspen_large_a.dae', f'{_T}/birch/tree_aspen_small_b.dae', f'{_T}/oak/tree_oak_large_a.dae',
             f'{_T}/beech/tree_beech_large_c.dae', f'{_T}/oak/tree_oak_sml_b.dae', f'{_T}/birch/tree_aspen_small_d.dae'],
    'park': [f'{_T}/oak/tree_oak_large_b.dae', f'{_T}/beech/tree_beech_large_c.dae', f'{_T}/birch/tree_aspen_large_b.dae',
             f'{_T}/oak/tree_oak_sml_a.dae'],
    'forest': TREES,
}
ALL_TREES = sorted({t for v in TREE_SETS.values() for t in v})


# Other climates' open ground (generator.lua bio.ground): their own photo sheets of GROUND_M,
# with what the tyres feel. The glacier was a flat colour until it had a sheet.
BIOME_GROUND = {'desert': 'DIRT', 'dune': 'SAND', 'steppe': 'GRASS', 'dry_grass': 'GRASS', 'tundra': 'GRASS',
                'alpine': 'GRAVEL', 'snow': 'SNOW', 'snow_edge': 'SNOW'}
for _k, _ground in BIOME_GROUND.items():
    KINDS[_k] = (None, [*(_c / 255 for _c in {'desert': (184, 152, 112), 'dune': (214, 176, 126), 'steppe': (162, 146, 96),
                                              'dry_grass': (176, 146, 80), 'tundra': (122, 124, 86), 'alpine': (124, 118, 98),
                                              'snow': (232, 236, 242), 'snow_edge': (206, 212, 204)}[_k]), 1],
                 _ground, _photo.GROUND_M, 'plan')
KINDS['glacier'] = KINDS['glacier'][:3] + (_photo.GROUND_M,) + KINDS['glacier'][4:]
# A seated road's verge near the car (generator.lua emit, options.vergeSheet): the roadside's own
# sheet of coarse dusty grass, plantain and grit (fast_photo.GROUND verge, EarthNG's own sets)
# under the short grass that grows on it. It was the open land's sheet, and read as a bare band.
KINDS['verge'] = (None, [.36, .36, .26, 1], 'GRASS', _photo.GROUND_M, 'plan')
PHOTO_GROUND = ('ground', 'park', 'forest', *BIOME_GROUND, 'glacier', 'verge')

# Lawns, parks and meadows are soil with a fine relief, not the flat lawn photo. The mesh UV
# repeats every COVER_SCALE metre (generator.lua, 24). The detail maps tile every 2 m, the same
# grain BeamNG uses on a terrain block. Blades are the streamed tufts; this only replaces the sheet.
TURF = ('park',)
_SOIL = '/assets/materials/terrain/soil/macro_clumply/t_macro_clumpy'
_VEG = '/assets/materials/terrain/grass/t_dirt_vegetation/t_dirt_vegetation'
TURF_BASE_M, TURF_DETAIL_M = 24.0, 2.0


def turf_stage(kind):
    """Stock soil (macro) plus a 2 m vegetation detail. Parks take a little more of the detail colour."""
    return {
        'baseColorMap': _SOIL + '_b.color.dds',
        'normalMap': _SOIL + '_nm.normal.dds',
        'roughnessMap': _SOIL + '_r.data.dds',
        'roughnessFactor': .94,
        'detailMap': _VEG + '_b.png',
        'detailNormalMap': _VEG + '_nm.png',
        'roughnessDetailMap': _VEG + '_r.png',
        'detailScale': [TURF_BASE_M / TURF_DETAIL_M, TURF_BASE_M / TURF_DETAIL_M],
        'detailBaseColorMapStrength': .55 if kind == 'park' else .38,
        'detailNormalMapStrength': 1.0,
        'detailRoughnessMapStrength': .4,
    }


# Open land (generator.lua VEG.land): the common grass, grass dried on slopes and ridges, lush
# grass in hollows and bare loam on steep ground. Each is a colour sheet MACRO_M wide
# (fast_photo.macro_sheet) under one of the game's grey terrain detail maps over LAND_DETAIL_M,
# which the engine adds to it (base + (2 * detail - 1) * strength).
# Where one land passes into another the generator draws both in the same place, each cut by
# the dissolve mask: fade_<land><level> is the land coming in, over LAND_COVER[level] of the
# area, and cut_<land><level> the land it comes into, over the rest (the inverse mask). They
# do not overlap but for LAND_OVERLAP grey levels of the mask, so nothing fights for depth and
# no hole shows the sky through a compressed texel.
MACRO_M, LAND_DETAIL_M = _photo.MACRO_M, 2.0
_TERRAIN = '/assets/materials/terrain/'
# land: (sheet, detail map stem, detail colour strength, groundType, fallback colour)
LANDS = {
    'grass': ('grass', 'grass/t_grass_01/t_grass_01', .45, 'GRASS', (84, 100, 42)),
    'dry':   ('dry', 'grass/t_dirt_dry_grass/t_dirt_dry_grass', .48, 'GRASS', (142, 134, 76)),
    'lush':  ('lush', 'grass/t_grass_02/t_grass_02', .40, 'GRASS', (62, 92, 34)),
    'earth': ('earth', 'soil/dirt_crumbly/t_dirt_crumbly', .50, 'DIRT', (150, 124, 88)),
}
# six levels, a seventh of the area each (generator.lua VEG.land.levels, collision.lua QUIET):
# with three, a quarter each, the levels' borders read as a grid of 12.5 m squares
LAND_LEVELS = 6
LAND_COVER = tuple(round(k / (LAND_LEVELS + 1), 3) for k in range(1, LAND_LEVELS + 1))
LAND_OVERLAP = 6
LAND_OF = {'ground': 'grass', 'meadow': 'grass', 'grass_dry': 'dry', 'grass_lush': 'lush', 'earth': 'earth'}
FADES, CUTS = {}, {}
for _level, _cover in enumerate(LAND_COVER, 1):
    for _land in ('dry', 'lush', 'earth'):
        FADES[f'fade_{_land}{_level}'] = (_land, _cover)
    for _land in ('grass', 'dry', 'lush'):
        CUTS[f'cut_{_land}{_level}'] = (_land, _cover)
for _k, _land in list(LAND_OF.items()) + [(k, v[0]) for k, v in {**FADES, **CUTS}.items()]:
    _l = LANDS[_land]
    KINDS[_k] = (None, [*(c / 255 for c in _l[4]), 1], _l[3], MACRO_M, 'plan')
    # cut, not blended (a translucent ProceduralMesh is lit in the forward pass); the masks'
    # mips keep every level's coverage down to 3 m texels, then cut each piece at half
    # (fast_art.MIP_REFS 'uniform', fast_dds.UNIFORM_MIN_SIDE)
    if _k in FADES:
        EXTRA[_k] = {'alphaTest': True, 'alphaRef': round(255 * (1 - FADES[_k][1])), 'castShadows': False}
    elif _k in CUTS:
        EXTRA[_k] = {'alphaTest': True, 'alphaRef': round(255 * CUTS[_k][1]) - LAND_OVERLAP, 'castShadows': False}
MACRO = tuple(LAND_OF) + tuple(FADES) + tuple(CUTS)


def macro_stage(kind):
    land = LAND_OF.get(kind) or (FADES.get(kind) or CUTS[kind])[0]
    sheet, detail, strength, _, _ = LANDS[land]
    stage = {
        'baseColorMap': f'{ART}/real/macro_{sheet}.color.png',
        # the ground's own mounds, tussocks and clods (fast_photo.relief_normal), one for every land
        'normalMap': f'{ART}/real/macro_relief.normal.png',
        'roughnessFactor': .96 if land == 'earth' else .93,
        'detailMap': _TERRAIN + detail + '_b.png',
        'detailNormalMap': _TERRAIN + detail + '_nm.png',
        'roughnessDetailMap': _TERRAIN + detail + '_r.png',
        'detailScale': [MACRO_M / LAND_DETAIL_M] * 2,
        'detailBaseColorMapStrength': strength,
        'detailNormalMapStrength': 1.0,
        'detailRoughnessMapStrength': .4,
    }
    if kind in FADES:
        stage['opacityMap'] = f'{ART}/real/land_blend_o.data.png'
    elif kind in CUTS:
        stage['opacityMap'] = f'{ART}/real/land_blend_inv_o.data.png'
    return stage


# Fields (generator.lua FIELD): one crop a field, its rows along x or, in the '_y' kinds, along y
# (fast_photo.field_sheet), under one of the game's grey terrain detail maps over 2 m. Other
# packs draw every crop as their farmland (fast_art.pack_fields, CROP_LIKE). (FIELDS are the
# mapped pitches and tracks.)
CROPS = {}
for _crop, _kind in (('soil', 'farmland'), ('wheat', 'farmland_wheat'), ('stubble', 'farmland_stubble'), ('rows', 'farmland_rows')):
    CROPS[_kind], CROPS[_kind + '_y'] = (_crop, False), (_crop, True)
for _k in CROPS:
    KINDS[_k] = KINDS['farmland'][:3] + (_photo.FIELD_M,) + KINDS['farmland'][4:]
CROP_LIKE = {_k: 'farmland' for _k in CROPS if _k != 'farmland'}
_CROP_DETAIL = {'soil': ('soil/dirt_crumbly/t_dirt_crumbly', .3), 'wheat': ('grass/t_dirt_dry_grass/t_dirt_dry_grass', .22),
                 'stubble': ('grass/t_dirt_dry_grass/t_dirt_dry_grass', .3), 'rows': ('soil/dirt_crumbly/t_dirt_crumbly', .22)}


def crop_stage(kind):
    crop, along_y = CROPS[kind]
    name = f'field_{crop}{"_y" if along_y else ""}'
    detail, strength = _CROP_DETAIL[crop]
    return {
        'baseColorMap': f'{ART}/real/{name}.color.png',
        'normalMap': f'{ART}/real/{name}.normal.png',
        'roughnessFactor': .96 if crop == 'soil' else .93,
        'detailMap': _TERRAIN + detail + '_b.png',
        'detailNormalMap': _TERRAIN + detail + '_nm.png',
        'roughnessDetailMap': _TERRAIN + detail + '_r.png',
        'detailScale': [_photo.FIELD_M / LAND_DETAIL_M] * 2,
        'detailBaseColorMapStrength': strength,
        'detailNormalMapStrength': .7,
        'detailRoughnessMapStrength': .3,
    }


def real_stage(kind):
    """Stage-0 maps of a kind in the 'real' pack."""
    tex, colour, _, _, _ = KINDS[kind]
    if kind in MACRO:
        return macro_stage(kind)
    if kind in TURF:
        return turf_stage(kind)
    if kind in nature.NATURAL and tex == 'grass':
        return {'baseColorMap': f'{ART}/real/ground_ground.color.png',
                'normalMap': f'{ART}/real/ground_ground.normal.png', 'roughnessFactor': .95}
    if kind.startswith('wall_') and kind[5:] in _photo.PHOTO_WALLS:
        w = kind[5:]
        stage = {'baseColorMap': f'{ART}/real/{w}.color.png'}
        if _photo.PHOTO_WALLS[w][0] == 'curtain':
            # glass that mirrors the sky: smooth and part metal (BeamNG PBR)
            stage.update(roughnessFactor=.12, metallicFactor=.55)
        if _photo.PHOTO_WALLS[w][0] in ('brick', 'end_brick', 'facade', 'end_facade'):
            stage['normalMap'] = f'{ART}/real/{w}.normal.png'
        return stage
    if kind.startswith('wall_'):
        w = kind[5:]
        stage = {'baseColorMap': f'{ART}/real/{w}.color.png'}
        if 'normalMap' in TEXTURES[w]:
            stage['normalMap'] = TEXTURES[w]['normalMap']
        return stage
    if kind in CROPS:
        return crop_stage(kind)
    if kind in PHOTO_GROUND:
        stage = {'baseColorMap': f'{ART}/real/ground_{kind}.color.png', 'normalMap': f'{ART}/real/ground_{kind}.normal.png'}
        if kind == 'forest':
            # A wood's floor at arm's length: the game's own forest floor detail (twigs, needles,
            # leaves) every 2 m over the 24 m sheet. The sheet alone was 85 px a metre and lay
            # under the ferns as smooth as sand (flora-02). The relief only, and matt: with the
            # detail's roughness the leaves shone with the sky under the canopy, a floor of
            # pale blue (flora-03, -04).
            detail = _TERRAIN + 'forest/t_forest_ground/t_forest_ground'
            stage.update(detailMap=detail + '_b.png', detailNormalMap=detail + '_nm.png',
                         detailScale=[_photo.GROUND_M / LAND_DETAIL_M] * 2, detailBaseColorMapStrength=.2,
                         detailNormalMapStrength=.8, roughnessFactor=1.)
        return stage
    return dict(TEXTURES[tex]) if tex else {'diffuseColor': colour}


def material(kind):
    _, colour, ground, _, _ = KINDS[kind]
    stage = real_stage(kind)
    if kind in TINT and kind not in PHOTO_GROUND and kind not in TURF and kind not in MACRO and kind not in CROPS:
        stage['baseColorFactor'] = TINT[kind]
    toned = _tone.factor(kind, stage)     # the real pack's one tone (fast_tone)
    if toned:
        stage['baseColorFactor'] = toned
    if kind in ('road_worn', 'road_worn_lane'):
        stage['roughnessFactor'] = .96
    elif kind in ('road_gravel', 'road_dirt', 'road_broken', 'road_track') or kind in RUTS:
        stage['roughnessFactor'] = .98
    out = {'name': 'e2rf_' + kind, 'mapTo': 'e2rf_' + kind, 'class': 'Material', 'version': 1.5,
           'groundType': ground, 'Stages': [stage, {}, {}, {}], 'doubleSided': False, **EXTRA.get(kind, {})}
    if kind in FALLBACK:
        old = FALLBACK[kind]
        out['e2rFallback'] = {'name': 'e2rf_' + kind, 'mapTo': 'e2rf_' + kind, 'class': 'Material', 'version': 1.5,
                              'groundType': ground, 'doubleSided': EXTRA.get(kind, {}).get('doubleSided', False),
                              'Stages': [dict(TEXTURES[old]) if old else {'diffuseColor': colour}, {}, {}, {}]}
    return out


# Plain sheets of CC0 photos (fast_facade.SHEETS), made at art build and shipped with the planet:
# a roughness for the whole sheet, no map, to keep them small. The walls of houses go with the
# game's own (HOUSE_WALLS; generator.lua BLD.regions, BLD.wallScale), the roofs with ROOFS
# (BLD.regions, BLD.repeats).
import fast_facade as _facade
_ROUGH = {'sh_o_steel': (.6, .45), 'sh_o_tin': (.68, .45), 'sh_o_poly': (.32, 0), 'sh_o_felt': (.84, 0), 'sh_o_osb': (.8, 0),
          'sh_tin_rust': (.72, .4), 'sh_tin_zinc': (.55, .6), 'sh_profile': (.5, .55), 'sh_roof_tin': (.72, .4),
          'sh_roof_zinc': (.55, .6), 'sh_roof_profile': (.5, .55), 'sh_roof_slate': (.6, 0), 'sh_setts': (.8, 0)}
for _s in _facade.SHEETS:
    _rough, _metal = _ROUGH.get(_s, (.92, 0))
    TEXTURES[_s] = {'baseColorMap': f'{ART}/real/{_s}.color.png', 'normalMap': f'{ART}/real/{_s}.normal.png',
                    'roughnessFactor': _rough, 'metallicFactor': _metal}
_G = _facade.GREY_MEAN
SHEET_WALLS = {   # kind: (sheet, colour of the wall, metres a repeat, linear mean of the sheet when tinted)
    'hw_dash': ('sh_dash', (176, 170, 156), 1.5, .31), 'hw_dash_cream': ('sh_dash', (204, 188, 150), 1.5, .31),
    'hw_flaking': ('sh_flaking', (168, 166, 154), 2.5, None), 'hw_flaking_yellow': ('sh_flaking_yellow', (190, 166, 96), 2.5, None),
    'hw_render_white': ('sh_render', (232, 228, 218), 2.5, .67), 'hw_render_ochre': ('sh_render', (208, 158, 100), 2.5, .67),
    'hw_render_terracotta': ('sh_render', (184, 112, 84), 2.5, .67), 'hw_render_sand': ('sh_render', (214, 192, 150), 2.5, .67),
    'hw_render_teal': ('sh_render', (106, 164, 164), 2.5, .67), 'hw_render_pink': ('sh_render', (214, 148, 136), 2.5, .67),
    'hw_adobe': ('sh_adobe', (150, 110, 74), 2.0, None), 'hw_block': ('sh_block', (150, 142, 128), 3.0, None),
    'hw_ashlar': ('sh_ashlar', (190, 180, 160), 2.0, None), 'hw_sandstone': ('sh_sandstone', (186, 164, 130), 3.0, None),
    'hw_fieldstone': ('sh_fieldstone', (130, 120, 100), 3.0, None),
    'hw_clapboard_white': ('sh_clapboard', (232, 230, 222), 1.2, _G), 'hw_clapboard_blue': ('sh_clapboard', (150, 176, 194), 1.2, _G),
    'hw_clapboard_yellow': ('sh_clapboard', (222, 200, 140), 1.2, _G),
    'hw_vinyl_white': ('sh_vinyl', (226, 226, 216), 2.0, _G), 'hw_vinyl_grey': ('sh_vinyl', (168, 172, 170), 2.0, _G),
    'hw_vinyl_cream': ('sh_vinyl', (218, 204, 170), 2.0, _G),
    'hw_falu': ('sh_boards_red', (130, 50, 40), 2.0, None), 'hw_stock': ('sh_stock', (176, 136, 90), 2.0, None),
    'hw_brick_dark': ('sh_brick_dark', (84, 66, 58), 1.9, None), 'hw_clinker': ('sh_clinker', (120, 66, 48), 2.0, None),
    'hw_tin': ('sh_tin_rust', (120, 60, 36), 2.0, None), 'hw_zinc': ('sh_tin_zinc', (120, 118, 114), 1.8, None),
}
for _k, (_tex, _rgb, _m, _mean) in SHEET_WALLS.items():
    KINDS[_k] = (_tex, [_c / 255 for _c in _rgb] + [1], 'ROCK', _m, 'wall')
    if _mean:
        TINT[_k] = _factor(_rgb, _mean)
SHEET_ROOFS = {   # kind: (sheet, colour, metres a repeat, linear mean of the sheet when tinted)
    'roof_clay': ('sh_roof_clay', (150, 80, 56), 2.0, None), 'roof_pantile': ('sh_roof_pantile', (168, 96, 70), 2.0, None),
    'roof_concrete': ('sh_roof_concrete', (58, 58, 64), 2.0, None), 'roof_slate': ('sh_roof_slate', (92, 96, 100), 3.0, None),
    'roof_shingle': ('sh_roof_shingle', (96, 96, 96), 8.0, None), 'roof_thatch': ('sh_roof_thatch', (120, 100, 76), 2.0, None),
    'roof_tin': ('sh_roof_tin', (120, 60, 36), 2.0, None), 'roof_zinc': ('sh_roof_zinc', (124, 122, 118), 1.8, None),
    'roof_prof_red': ('sh_roof_profile', (112, 38, 32), 2.0, _G), 'roof_prof_green': ('sh_roof_profile', (40, 84, 62), 2.0, _G),
    'roof_prof_brown': ('sh_roof_profile', (74, 52, 46), 2.0, _G), 'roof_prof_grey': ('sh_roof_profile', (120, 124, 124), 2.0, _G),
}
for _k, (_tex, _rgb, _m, _mean) in SHEET_ROOFS.items():
    KINDS[_k] = (_tex, [_c / 255 for _c in _rgb] + [1], 'METAL' if _tex in ('sh_roof_tin', 'sh_roof_zinc', 'sh_roof_profile') else 'ROCK', _m, 'roof')
    if _mean:
        TINT[_k] = _factor(_rgb, _mean)
    EXTRA[_k] = {'doubleSided': True}
ROOFS += tuple(SHEET_ROOFS)
# EarthNG's own surfaces (own_art.py, fast_facade.OWN_SHEETS), where its paid sources are there.
# Outbuildings (generator.lua BLD.small): 'clad_o_*' walls, a garage's sheet steel and a shed's
# or a house's painted boards each in several paints, and the roofs of garages and sheds (wave
# slate, roofing felt, bituminous sheet in three paints, rusting tin). Garage doors are the
# game's roll-up door in the paints garage doors take (no map of their own).
import own_art as _own
OWN_WALLS, OWN_ROOFS, OWN_DOORS = {}, {}, {}
if _own.ready():
    OWN_WALLS = {   # kind: (sheet, colour of the wall, metres a repeat, linear mean of the sheet when tinted)
        'clad_o_cinder': ('sh_o_cinder', (150, 148, 142), 2.4, None), 'clad_o_shell': ('sh_o_shell', (206, 190, 150), 2.4, None),
        'clad_o_silicate': ('sh_o_silicate', (196, 192, 182), 2.4, None), 'clad_o_brick': ('sh_o_brick', (140, 84, 62), 2.4, None),
        'clad_o_boards': ('sh_o_boards', (128, 124, 116), 2.0, None), 'clad_o_osb': ('sh_o_osb', (176, 144, 96), 2.4, None),
        'clad_o_poly': ('sh_o_poly', (212, 218, 214), 2.0, None), 'clad_o_log': ('sh_o_log', (104, 84, 66), 2.4, None),
        'clad_o_limewash': ('sh_o_limewash', (226, 222, 210), 3.0, None), 'clad_o_slab': ('sh_o_slab', (150, 148, 142), 3.0, None),
        'clad_o_bd_green': ('sh_o_paint', (88, 122, 92), 2.0, _G), 'clad_o_bd_blue': ('sh_o_paint', (104, 140, 170), 2.0, _G),
        'clad_o_bd_brown': ('sh_o_paint', (118, 78, 58), 2.0, _G), 'clad_o_bd_ochre': ('sh_o_paint', (196, 160, 96), 2.0, _G),
        'clad_o_st_green': ('sh_o_steel', (70, 104, 80), 2.5, _G), 'clad_o_st_brown': ('sh_o_steel', (110, 70, 54), 2.5, _G),
        'clad_o_st_grey': ('sh_o_steel', (132, 134, 132), 2.5, _G), 'clad_o_st_blue': ('sh_o_steel', (84, 116, 150), 2.5, _G),
        'clad_o_st_white': ('sh_o_steel', (214, 214, 206), 2.5, _G),
        # the same boards, limewash, logs and shell stone as a house's walls (BLD.house, BLD.dress)
        'hw_bd_green': ('sh_o_paint', (96, 132, 100), 2.0, _G), 'hw_bd_blue': ('sh_o_paint', (112, 150, 180), 2.0, _G),
        'hw_bd_brown': ('sh_o_paint', (124, 84, 62), 2.0, _G), 'hw_bd_ochre': ('sh_o_paint', (204, 168, 104), 2.0, _G),
        'hw_limewash': ('sh_o_limewash', (228, 224, 212), 3.0, None), 'hw_log': ('sh_o_log', (104, 84, 66), 2.4, None),
        'hw_shell': ('sh_o_shell', (206, 190, 150), 2.4, None),
    }
    for _k, (_tex, _rgb, _m, _mean) in OWN_WALLS.items():
        KINDS[_k] = (_tex, [_c / 255 for _c in _rgb] + [1], 'METAL' if _tex == 'sh_o_steel' else 'ROCK', _m, 'wall')
        if _mean:
            TINT[_k] = _factor(_rgb, _mean)
    EXTRA['clad_o_poly'] = {'doubleSided': True}
    OWN_ROOFS = {
        'roof_o_wave': ('sh_o_wave', (150, 150, 142), 1.75, None), 'roof_o_felt': ('sh_o_felt', (70, 70, 74), 4.0, None),
        'roof_o_tin': ('sh_o_tin', (128, 104, 88), 1.8, None), 'roof_o_poly': ('sh_o_poly', (212, 218, 214), 2.0, None),
        'roof_o_ond_red': ('sh_o_ondulin', (116, 50, 42), 1.9, _G), 'roof_o_ond_green': ('sh_o_ondulin', (52, 88, 62), 1.9, _G),
        'roof_o_ond_brown': ('sh_o_ondulin', (82, 60, 50), 1.9, _G),
    }
    for _k, (_tex, _rgb, _m, _mean) in OWN_ROOFS.items():
        KINDS[_k] = (_tex, [_c / 255 for _c in _rgb] + [1], 'METAL' if _tex == 'sh_o_tin' else 'ROCK', _m, 'roof')
        if _mean:
            TINT[_k] = _factor(_rgb, _mean)
        EXTRA[_k] = {'doubleSided': True}
    ROOFS += tuple(OWN_ROOFS)
    # (the roll-up door's own grey is .42: a paint is that door under a colour)
    OWN_DOORS = {'door_g_green': (.44, .62, .48), 'door_g_brown': (.64, .44, .36), 'door_g_blue': (.42, .54, .72),
                 'door_g_red': (.68, .34, .30), 'door_g_cream': (.84, .80, .66)}
    for _k, _rgb in OWN_DOORS.items():
        KINDS[_k] = ('rollup', [_c * .42 for _c in _rgb] + [1], 'METAL', 3.0, 'wall')
        TINT[_k] = [*_rgb, 1]
        BUILDING_FALLBACK[_k] = 'block'
        FALLBACK[_k] = 'block'
    # the atlas of garage and shed doors (own_art.cells), where its sheet is there: a door a cell
    if _own.cells_ready():
        TEXTURES['ob_cells'] = {'baseColorMap': f'{ART}/real/ob_cells.color.png', 'roughnessFactor': .72, 'metallicFactor': .15}
        KINDS['door_ob'] = ('ob_cells', [.42, .40, .38, 1], 'METAL', 3.0, 'wall')
        OWN_WALLS['door_ob'] = ('ob_cells', (107, 102, 97), 3.0, None)
# Fences (generator.lua BLD.fenceKind): profiled sheet in its three usual paints, brick and rubble
# walls, a fence of upright boards with its gaps cut by opacity
TEXTURES['fence_boards'] = {'baseColorMap': f'{ART}/real/fence_boards.color.png', 'opacityMap': f'{ART}/real/fence_boards_o.data.png',
                            'roughnessFactor': .92}
FENCE_BOARDS_MIP_REF = 80
for _k, _rgb in (('fence_prof_green', (46, 96, 70)), ('fence_prof_brown', (92, 62, 50)), ('fence_prof_grey', (140, 144, 144))):
    KINDS[_k] = ('sh_profile', [_c / 255 for _c in _rgb] + [1], 'METAL', 2.0, 'wall')
    TINT[_k] = _factor(_rgb, _G)
    EXTRA[_k] = {'doubleSided': True}
KINDS['fence_brick'] = ('sh_brick_red', [.5, .3, .25, 1], 'ROCK', 2.0, 'wall')
KINDS['fence_stone'] = ('sh_fieldstone', [.5, .46, .4, 1], 'ROCK', 3.0, 'wall')
KINDS['fence_boards'] = ('fence_boards', [.42, .34, .26, 1], 'WOOD', 2.0, 'wall')
EXTRA['fence_boards'] = {'alphaTest': True, 'alphaRef': 60, 'doubleSided': True}
for _k in ('fence_brick', 'fence_stone'):
    EXTRA[_k] = {'doubleSided': True}
# a street of granite setts: what the tyres feel stays asphalt, as the worn road it replaces
KINDS['road_sett'] = ('sh_setts', [.45, .44, .42, 1], 'ASPHALT', 3.0, 'plan')
# The houses' library (house_art.py, fast_facade.HOUSE_SHEETS), where its paid sources are there:
# the walls and roofs of the world's one- and two-storey houses (houses.lua's styles), a grey
# sheet in each of its paints, and two atlases of windows and doors whose glass mirrors the sky.
import house_art as _house
HOUSE_KINDS = ()
_HOUSE_ROUGH = {'sh_h_tile_white': (.3, 0), 'sh_h_tile_strip': (.38, 0), 'sh_h_slate_hung': (.6, 0), 'sh_h_tinpatch': (.66, .4),
                'sh_h_jp_siding': (.7, 0), 'sh_h_yakisugi': (.75, 0), 'sh_hr_kawara': (.36, 0), 'sh_hr_seam': (.5, .55),
                'sh_hr_corr': (.5, .6), 'sh_hr_stone': (.8, 0)}
if _facade.HOUSE_SHEETS:
    for _s in _facade.HOUSE_SHEETS:
        _rough, _metal = _HOUSE_ROUGH.get(_s, (.92, 0))
        TEXTURES.setdefault(_s, {'baseColorMap': f'{ART}/real/{_s}.color.png', 'normalMap': f'{ART}/real/{_s}.normal.png',
                                 'roughnessFactor': _rough, 'metallicFactor': _metal})
    _means = _house.means()
    for _k, (_tex, _rgb, _m, _painted) in _house.wall_kinds().items():
        _flat = _rgb or _means[_tex]
        KINDS[_k] = (_tex, [_c / 255 for _c in _flat] + [1], 'METAL' if _tex in ('sh_h_tinpatch', 'sh_profile') else 'ROCK', _m, 'wall')
        if _painted:
            TINT[_k] = _factor(_rgb, _house.GREY if _tex in _facade.HOUSE_SHEETS else _G)
    for _k, (_tex, _rgb, _m, _painted) in _house.roof_kinds().items():
        _flat = _rgb or _means[_tex]
        KINDS[_k] = (_tex, [_c / 255 for _c in _flat] + [1], 'METAL' if _tex in ('sh_hr_seam', 'sh_hr_corr') else 'ROCK', _m, 'roof')
        if _painted:
            TINT[_k] = _factor(_rgb, _house.GREY if _tex in _facade.HOUSE_SHEETS else _G)
        EXTRA[_k] = {'doubleSided': True}
    ROOFS += tuple(_house.roof_kinds())
    for _k in _house.ATLASES:
        TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'roughnessMap': f'{ART}/real/{_k}_r.data.png',
                        'metallicMap': f'{ART}/real/{_k}_m.data.png', 'metallicFactor': .5}
        KINDS[_k] = (_k, [.62, .64, .66, 1], 'ROCK', 3.0, 'wall')
    HOUSE_KINDS = (*_house.wall_kinds(), *_house.roof_kinds(), *_house.ATLASES)
SHEET_KINDS = (*SHEET_WALLS, *SHEET_ROOFS, *OWN_WALLS, *OWN_ROOFS, 'fence_prof_green', 'fence_prof_brown', 'fence_prof_grey',
               'fence_brick', 'fence_stone', 'fence_boards', 'road_sett', *HOUSE_KINDS)
# The building kit (kit.lua, generator.lua BLD.kit): its walls, each a generated PBR surface and
# some in several paints; one atlas of windows and doors whose glass mirrors the sky; one sheet
# of trim bands. Only where its paid sources are present (kit_art.ready): a checkout without
# them builds the planet as before, and the kit stays off in the game.
import kit_art as _kit
KIT_KINDS = ()
if _kit.ready():
    for _k, (_tex, _rgb, _m, _cls) in _kit.wall_kinds().items():
        TEXTURES['kw_' + _tex] = {'baseColorMap': f'{ART}/real/kw_{_tex}.color.png', 'normalMap': f'{ART}/real/kw_{_tex}.normal.png',
                                  'roughnessFactor': _kit.ROUGH[_cls], 'metallicFactor': .3 if _cls == 'metal' else 0}
        KINDS['kw_' + _k] = ('kw_' + _tex, [_c / 255 for _c in (_rgb or (170, 160, 150))] + [1],
                             'METAL' if _cls == 'metal' else 'ROCK', _m, 'roof' if _cls == 'roof' else 'wall')
        if _rgb:
            TINT['kw_' + _k] = _factor(_rgb, _kit.GREY)
    for _k in ('kit_cells', 'kit_cells2'):
        TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'roughnessMap': f'{ART}/real/{_k}_r.data.png',
                        'metallicMap': f'{ART}/real/{_k}_m.data.png', 'metallicFactor': .5}
        KINDS[_k] = (_k, [.62, .64, .66, 1], 'ROCK', 3.0, 'wall')
    TEXTURES['kit_trim'] = {'baseColorMap': f'{ART}/real/kit_trim.color.png', 'roughnessFactor': .9}
    KINDS['kit_trim'] = ('kit_trim', [.8, .78, .72, 1], 'ROCK', 3.0, 'wall')
    KIT_KINDS = tuple(_k for _k in KINDS if _k.startswith(('kw_', 'kit_')))

# Regional facade cells share the kit's glass maps. The outlines keep holes in rails and shutters.
import facade_art as _facade
import plant_art as _plants
FACADE_KINDS = _facade.kinds()
LIT_KINDS = _facade.lit_kinds()
PLANT_KINDS = tuple(_plants.kind(f) for f in _plants.families()) if _plants.ready() else ()
for _k in FACADE_KINDS + LIT_KINDS + PLANT_KINDS:
    TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'roughnessFactor': .9}
    KINDS[_k] = (_k, [1, 1, 1, 1], 'GRASS' if _k in PLANT_KINDS else 'ROCK', 1.0, 'wall')
    if _k in LIT_KINDS:
        TEXTURES[_k].update(emissiveMap=TEXTURES[_k]['baseColorMap'], emissiveFactor=[.65, .58, .49])
    if _k in FACADE_KINDS:
        TEXTURES[_k].update(roughnessMap=f'{ART}/real/{_k}_r.data.png', metallicMap=f'{ART}/real/{_k}_m.data.png', metallicFactor=.5)
    if _k not in LIT_KINDS:
        TEXTURES[_k]['opacityMap'] = f'{ART}/real/{_k}_o.data.png'
        EXTRA[_k] = {'alphaTest': True, 'alphaRef': _plants.REF if _k in PLANT_KINDS else _facade.REF,
                     'doubleSided': True, 'castShadows': False}

# A town's walking surfaces (street_art: fal-made, the sources kept out of Git): the block paving
# of a main street's sidewalk and the cracked asphalt of the rest (generator.lua
# ROADS.YARD.paving). Only where the sources are present, as the kit's.
import street_art as _street
STREET_KINDS = ()
if _street.ready():
    for _k, (_m, _rough, _) in _street.MATERIALS.items():
        TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'normalMap': f'{ART}/real/{_k}.normal.png',
                        'roughnessMap': f'{ART}/real/{_k}.data.png'}
        KINDS[_k] = (_k, [.5, .5, .5, 1], 'ASPHALT', _m, 'plan')
    STREET_KINDS = tuple(_street.MATERIALS)

# Photographed fences, gates and garage doors (fence_art: objects of the library cut with their holes,
# generator.lua BLD.FENCE): one atlas for every region, cut by its opacity, a panel seen from both
# sides. Only where the library is.
import fence_art as _fence
FENCE_LIB = _fence.kinds() if _fence.ready() else ()
for _k in FENCE_LIB:
    TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'opacityMap': f'{ART}/real/{_k}_o.data.png', 'roughnessFactor': .85}
    KINDS[_k] = (_k, [.5, .48, .45, 1], 'METAL', 1.0, 'wall')
    EXTRA[_k] = {'alphaTest': True, 'alphaRef': _fence.REF, 'doubleSided': True}
    BUILDING_FALLBACK[_k] = None
    FALLBACK[_k] = None

# A region's own pavements (paving_art: seamless pictures of the library, generator.lua
# ROADS.YARD.region). Only where the library is.
import paving_art as _paving
PAVE_KINDS = ()
if _paving.ready():
    for _k, _m in _paving.MATERIALS.items():
        TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'normalMap': f'{ART}/real/{_k}.normal.png',
                        'roughnessMap': f'{ART}/real/{_k}.data.png'}
        # (an unpaved kind is what the tyres feel: dirt, gravel, sand)
        KINDS[_k] = (_k, [.55, .55, .52, 1], _paving.FEEL.get(_k, 'ASPHALT'), _m[3], 'plan')
        if _paving.tint(_k):
            TINT[_k] = _paving.tint(_k)
        # the library's asphalts wear the roads' own grain over their 1K sheet: a street of one lay flat
        # beside a road (Monaco, 22.12)
        if _m[1].startswith('asphalt'):
            _worn = TEXTURES['road_fresh' if _k == 'pave_new' else 'road_worn']
            TEXTURES[_k] = {**TEXTURES[_k], **{_f: _worn[_f] for _f in _worn if _f.startswith('detail') or _f == 'roughnessDetailMap'},
                            'detailScale': [_m[3] / DETAIL_M] * 2, 'detailBaseColorMapStrength': .08}
    PAVE_KINDS = tuple(_paving.MATERIALS)

# A region's own walls and roofs (wall_art: seamless pictures of the library; wall_lib.lua says
# who builds of what: kit.lua's blocks, houses.lua's houses, generator.lua's outbuildings, sheds
# and roofs). A painted one is a grey sheet under each of its paints. Only where the library is.
import wall_art as _wall
WALL_LIB_KINDS = ()
if _wall.ready():
    for _tex, (_cls, _painted) in _wall.textures().items():
        TEXTURES[_tex] = {'baseColorMap': f'{ART}/real/{_tex}.color.png', 'normalMap': f'{ART}/real/{_tex}.normal.png',
                          'roughnessFactor': _wall.ROUGH[_cls][0], 'metallicFactor': _wall.ROUGH[_cls][1]}
    for _uv, _kinds in (('wall', _wall.wall_kinds()), ('roof', _wall.roof_kinds())):
        for _k, (_tex, _rgb, _m, _cls, _flat) in _kinds.items():
            KINDS[_k] = (_tex, [_c / 255 for _c in _flat] + [1], 'METAL' if _cls in ('metal', 'sheet') else 'ROCK', _m, _uv)
            if _rgb:
                TINT[_k] = _factor(_rgb, _wall.GREY)
            if _uv == 'roof':
                EXTRA[_k] = {'doubleSided': True}
    ROOFS += tuple(_wall.roof_kinds())
    WALL_LIB_KINDS = (*_wall.wall_kinds(), *_wall.roof_kinds())
    SHEET_KINDS += WALL_LIB_KINDS       # the other packs draw them as their plain sheets

# What a map point looks like (pin_art: fal-made, the sources kept out of Git): the atlas of
# fronts of street machines and kiosks, the atlas of billboard posters, and plain surfaces for
# the tall and the simple (generator.lua BLD.PIN, pin_lib.lua). Only where the sources are there.
import pin_art as _pin
PIN_KINDS = ()
if _pin.ready():
    TEXTURES['pin_cells'] = {'baseColorMap': f'{ART}/real/pin_cells.color.png', 'roughnessFactor': .66, 'metallicFactor': .1}
    KINDS['pin_skin'] = ('pin_cells', [.5, .5, .5, 1], 'METAL', 3.0, 'wall')
    TEXTURES['pin_posters'] = {'baseColorMap': f'{ART}/real/pin_posters.color.png', 'roughnessFactor': .5}
    KINDS['pin_poster'] = ('pin_posters', [.6, .6, .6, 1], 'METAL', 6.0, 'wall')
    for _k, (_m, _rough, _, _) in _pin.MATERIALS.items():
        TEXTURES[_k] = {'baseColorMap': f'{ART}/real/{_k}.color.png', 'normalMap': f'{ART}/real/{_k}.normal.png',
                        'roughnessFactor': _rough, 'metallicFactor': .35 if _k in ('pin_rust', 'pin_steel') else 0}
        KINDS[_k] = (_k, [.5, .5, .5, 1], 'METAL' if _k in ('pin_rust', 'pin_steel') else 'ROCK', _m, 'wall')
    # shop fronts by what the shop sells (generator.lua BLD.FRONT.more), lit by night like storefront's,
    # and the engravings of the info stands (BLD.poiStand)
    TEXTURES['pin_front'] = {'baseColorMap': f'{ART}/real/pin_front.color.png'}
    KINDS['pin_front'] = ('pin_front', [1, 1, 1, 1], 'METAL', 1.0, 'wall')
    TEXTURES['pin_picture'] = {'baseColorMap': f'{ART}/real/pin_picture.color.png', 'roughnessFactor': .8}
    KINDS['pin_picture'] = ('pin_picture', [.9, .88, .8, 1], 'METAL', 1.0, 'wall')
    PIN_KINDS = ('pin_skin', 'pin_poster', 'pin_front', 'pin_picture', *_pin.MATERIALS)


def dds(obj):
    """Our art paths with the .dds the art folder holds (fast_art writes no PNG): the game finds
    either, but warns for every '.png' it corrects."""
    if isinstance(obj, dict):
        return {k: dds(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [dds(v) for v in obj]
    if isinstance(obj, str) and obj.startswith('/e2r_stream/fast-art/') and obj.endswith('.png'):
        return obj[:-4] + '.dds'
    return obj


MATERIALS = dds({'e2rf_' + k: material(k) for k in KINDS})


def _proxy(name, source):
    """An invisible collision stand-in. Same maps as `source`, its own material name."""
    src = MATERIALS['e2rf_' + source]
    stage0 = dict(src['Stages'][0])
    return {**src, 'name': name, 'mapTo': name, 'Stages': [stage0, *src['Stages'][1:]]}


MATERIALS['e2rf_col_ground'] = _proxy('e2rf_col_ground', 'ground')
MATERIALS['e2rf_col_bldg'] = _proxy('e2rf_col_bldg', 'ground')
# the ground a universe is felt by (generator.lua ROADS.FEEL): snow, sand and mud under the tyres
MATERIALS['e2rf_col_snow'] = _proxy('e2rf_col_snow', 'snow')
MATERIALS['e2rf_col_sand'] = _proxy('e2rf_col_sand', 'dune')
MATERIALS['e2rf_col_mud'] = _proxy('e2rf_col_mud', 'mud')
MATERIALS['e2rf_col_dirt'] = _proxy('e2rf_col_dirt', 'desert')
for _kind, _glow in LENS.items():
    MATERIALS['e2rf_' + _kind]['Stages'][0]['emissiveFactor'] = [c * 4 for c in _glow]
# The tree shapes' own materials (game textures under /assets): this level does not define
# them, and without them every tree rendered as the orange NO MATERIAL (fast-game-detail-03).
import json as _json
from pathlib import Path as _Path
MATERIALS.update(_json.loads((_Path(__file__).with_name('fast_tree_materials.json')).read_text(encoding='utf8')))
# the thin-leaf physics material (no stages: what a car feels in a bush) of Italy's generibush and
# East Coast's fir bush, as leaves_strong above; the levels define it in a file that would also
# overwrite our leaves_strong
MATERIALS['leaves_thin'] = {**MATERIALS['leaves_strong'], 'name': 'leaves_thin', 'mapTo': 'leaves_thin', 'groundType': 'leaves_thin'}
# Poplar leaves (Automation Test Track's poplars, generator.lua VEG.poplar) as that level defines
# them but summer green: its leaves are autumn yellow (sRGB 154 132 58) and stood out in every
# village (veg-hatne-a). The autumn pack gives the level's own colour back, winter drops them.
# Their billboards (the level's baked imposter) stay yellow: the generator plants few poplars.
_POPLAR = '/assets/materials/tree/poplar'
POPLAR_LEAVES = {}
for _name, _folder, _stem in (('m_poplar_leaves_01', 't_poplar_leaves_01', 't_poplar_leaves'),
                              ('m_poplar_leaves_02', 't_poplar_leaves_02', 't_poplar_leaves_02')):
    POPLAR_LEAVES[_name] = {
        'name': _name, 'mapTo': _name, 'class': 'Material', 'version': 1.5, 'alphaTest': True, 'alphaRef': 70,
        'Stages': [{**_maps(f'{_POPLAR}/{_folder}', _stem, 'b', 'nm', 'r', 'ao', 'o'),
                    'baseColorFactor': [.5, .8, .74, 1]}, {}, {}, {}]}
POPLAR_AUTUMN = '1 0.962 0.872 1'
MATERIALS.update(POPLAR_LEAVES)

INDUSTRIAL = {'industrial', 'warehouse', 'factory', 'garages', 'garage', 'shed', 'hangar', 'service', 'storage_tank'}
OFFICE = {'office', 'commercial', 'retail', 'supermarket', 'mall', 'hotel'}
HOUSE = {'house', 'detached', 'semidetached_house', 'terrace', 'bungalow', 'cabin', 'farm', 'hut'}


def wall(tags, height, fid, central=False):
    """Facade for a building by its tags, height and district; a stable hash picks among the
    similar. Photo walls (fast_photo) for housing, the game's textures for offices and sheds."""
    b = tags.get('building', 'yes')
    h = zlib.crc32(str(fid).encode())
    if b in INDUSTRIAL:
        return 'wall_block'
    # glass only by use: a tall block without tags is a residential panel high-rise here
    # (fast-game-detail-02 dressed Akademmistechko's 16-storey blocks as offices)
    word = _photo.colour_word(tags.get('building:colour'))
    if b in OFFICE or tags.get('office'):
        # towers in curtain glass, lower offices in ribbon windows; the old town keeps plaster
        if height > 20:
            return 'wall_' + (_photo.pick(['off_blue', 'off_green', 'off_grey'], word, h // 7) if h % 10 < 7 else 'off_ribbon')
        if central and h % 10 < 6:
            return 'wall_' + _photo.pick(['pls_yellow', 'pls_cream', 'pls_peach', 'pls_grey'], word, h // 7)
        return 'wall_' + ('off_ribbon' if h % 3 else 'off_ribbon_dark')
    material = tags.get('building:material', '')
    pnl = ['pnl_grey', 'pnl_beige', 'pnl_pink', 'pnl_blue', 'pnl_white', 'pnl_grey', 'pnl_beige']
    lgg = ['lgg_cream', 'lgg_grey', 'lgg_pink']
    brk = ['brk_red', 'brk_white', 'brk_white']
    pls = ['pls_yellow', 'pls_cream', 'pls_peach', 'pls_green', 'pls_blue', 'pls_grey']
    if material == 'brick':
        family = brk
    elif material in ('panel', 'concrete', 'reinforced_concrete'):
        family = lgg if height >= 26 and h % 3 else pnl
    elif material in ('plaster', 'stucco'):
        family = pls
    elif b in HOUSE or height < 8:
        family = brk if h % 5 < 2 else pls
    elif height >= 26:                     # nine storeys and up: panel or loggia blocks
        family = lgg if h % 9 < 4 else pnl
    elif height >= 14:                     # five to eight storeys: khrushchovky, panel and brick
        r = h % 20
        family = (pls if r < 12 else brk if r < 17 else pnl) if central else (pnl if r < 8 else brk if r < 15 else pls)
    else:                                  # three, four storeys: the old town and stalinky
        family = pls if h % 5 < 3 else brk
    return 'wall_' + _photo.pick(family, word, h // 7)


def shopfront(tags, height, fid, central, kind):
    """The storefront kind for the ground floor of a building in the old town (or tagged with a
    shop), or None."""
    b = tags.get('building', 'yes')
    h = zlib.crc32(str(fid).encode()) // 11
    family = kind[5:].split('_')[0]
    if family in ('off', 'lgg') or b in INDUSTRIAL or b in HOUSE or height < 9:
        return None
    if tags.get('shop') or tags.get('amenity') in ('cafe', 'restaurant', 'bank', 'pharmacy') or \
            (central and b in ('yes', 'apartments', 'residential', 'commercial', 'retail') and h % 10 < 6):
        return 'wall_' + ('shop_dark', 'shop_red', 'shop_green', 'shop_blue', 'shop_dark')[h % 5]
    return None


SHOP_HEIGHT = 4.2


def end_wall(kind):
    """The blank end-wall kind of a facade, or the facade itself."""
    end = kind + '_end'
    return end if end in KINDS else kind


def pitched(tags, height, area):
    """True for a pitched (gabled) roof: by roof:shape, else houses and small low buildings."""
    shape = tags.get('roof:shape')
    if shape:
        return shape in ('gabled', 'hipped', 'pyramidal', 'half-hipped', 'saltbox', 'mansard', 'gambrel')
    b = tags.get('building', 'yes')
    return (b in HOUSE or (height < 8 and area < 260)) and b not in INDUSTRIAL and area < 900
