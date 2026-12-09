"""A baked level's files: where things land, whose materials it carries, what stays in the game."""
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import static_bake

PLANET_MATERIALS = {
    'e2rf_road': {'name': 'e2rf_road', 'mapTo': 'e2rf_road', 'class': 'Material', 'groundType': 'ASPHALT',
                  'Stages': [{'baseColorMap': '/e2r_stream/art/road.color.png',
                              'detailMap': '/assets/materials/stock_detail.png'}, {}, {}, {}]},
    'e2rf_col_ground': {'name': 'e2rf_col_ground', 'mapTo': 'e2rf_col_ground', 'class': 'Material',
                        'groundType': 'GRASS', 'Stages': [{'baseColorMap': '/e2r_stream/art/grass.color.dds'}]},
    'm_leaf': {'name': 'm_leaf', 'mapTo': 'm_leaf', 'class': 'Material', 'Stages': [{}]},
}
DAE = '<COLLADA><library_materials><material id="{0}-material" name="{0}"></material></library_materials></COLLADA>'


def planet(path):
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('earthng/planet/materials.json', json.dumps(PLANET_MATERIALS))
        archive.writestr('e2r_stream/art/road.color.dds', b'road')       # the .png map's real file
        archive.writestr('e2r_stream/art/grass.color.dds', b'grass')
        archive.writestr('levels/e2r_world/art/pins/statue.dae', DAE.format('pin_stone'))
        archive.writestr('levels/e2r_world/art/pins/pin.materials.json', json.dumps({
            'pin_stone': {'name': 'pin_stone', 'mapTo': 'pin_stone', 'Stages': [
                {'baseColorMap': '/levels/e2r_world/art/pins/stone.color.png'}]}}))
        archive.writestr('levels/e2r_world/art/pins/stone.color.png', b'stone')
    return path


def game(folder):
    levels = folder / 'content' / 'levels'
    levels.mkdir(parents=True)
    with zipfile.ZipFile(levels / 'east.zip', 'w') as archive:
        archive.writestr('levels/east/art/shapes/clutter/Bench.dae', DAE.format('wood'))
        # (the game's own files end an object with a comma)
        archive.writestr('levels/east/art/shapes/buildings/main.materials.json',
                         '{"wood": {"name": "wood", "mapTo": "wood", "Stages": [{"baseColorMap": "/levels/east/w.png"}]},\n}')
        archive.writestr('levels/east/art/shapes/clutter/main.materials.json',
                         json.dumps({'bolt': {'name': 'bolt', 'mapTo': 'bolt'}}))
    assets = folder / 'content' / 'assets'
    assets.mkdir()
    with zipfile.ZipFile(assets / 'meshes.zip', 'w') as archive:
        archive.writestr('assets/meshes/trees/oak.dae', DAE.format('m_leaf'))
    return folder


class Numbers(unittest.TestCase):
    def test_a_yaw_reads_as_the_forest_files_do(self):
        import math
        t = math.radians(30)
        got = static_bake.rotation_matrix((0, 0, math.sin(t / 2), math.cos(t / 2)))
        want = [math.cos(t), math.sin(t), 0, -math.sin(t), math.cos(t), 0, 0, 0, 1]
        for a, b in zip(got, want):
            self.assertAlmostEqual(a, b, places=5)
        self.assertEqual(static_bake.rotation_matrix((0, 0, 0, 1)), [1, 0, 0, 0, 1, 0, 0, 0, 1])

    def test_the_square_of_tiles_is_round_the_point(self):
        self.assertEqual(static_bake.tiles_round(-16173.6, -5004.6, 2), [(-33, -11), (-33, -10), (-32, -11), (-32, -10)])
        self.assertEqual(static_bake.tiles_round(260, 260, 1), [(0, 0)])
        self.assertEqual(sorted(set(i for i, _ in static_bake.tiles_round(260, 260, 3))), [-1, 0, 1])
        # an even square takes the tile corner nearest to the point as its middle
        self.assertEqual(sorted(set(i for i, _ in static_bake.tiles_round(-16350, 0, 2))), [-34, -33])


class Level(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.assets = static_bake.Assets(planet(self.folder / 'planet.zip'), game(self.folder / 'game'), 'spot')
        work = self.folder / 'work'
        work.mkdir()
        for name in ('0_0_road_solid.cdae', '0_0_road_quiet.cdae', '0_0_road_col_solid.cdae'):
            (work / name).write_bytes(b'shape')
        self.result = {
            'tiles': [(0, 0), (0, 1), (1, 0), (1, 1)], 'spawn': [510.0, 520.0, 100.0], 'skipped': {},
            'shapes': [{'file': work / '0_0_road_solid.cdae', 'pos': [0.0, 0.0, 0.0], 'solid': True, 'mats': ['e2rf_road']},
                       {'file': work / '0_0_road_quiet.cdae', 'pos': [0.0, 0.0, 0.0], 'solid': False, 'mats': ['unknown']}],
            'proxies': [{'file': work / '0_0_road_col_solid.cdae', 'pos': [0.0, 0.0, 0.0], 'solid': True,
                         'mats': ['e2rx_e2rf_col_ground']}],
            'statics': [
                {'shape': '/levels/east/art/shapes/clutter/bench.dae', 'pos': [600.0, 400.0, 101.0], 'rot': [0, 0, 0, 1],
                 'scale': [1.0, 1.0, 1.0], 'collision': '', 'prop': True},
                {'shape': '/levels/east/art/shapes/clutter/bench.dae', 'pos': [601.0, 400.0, 101.0], 'rot': [0, 0, 0, 1],
                 'scale': [1.0, 2.0, 1.0], 'collision': 'None', 'prop': False},
                {'shape': '/assets/meshes/trees/oak.dae', 'pos': [500.0, 500.0, 100.0], 'rot': [0, 0, 0, 1],
                 'scale': [1.5, 1.5, 1.5], 'collision': '', 'prop': False},
                {'shape': '/levels/e2r_world/art/pins/statue.dae', 'pos': [400.0, 600.0, 100.0], 'rot': [0, 0, 0, 1],
                 'scale': [1.0, 1.0, 1.0], 'collision': '', 'prop': False}],
            'water': [{'kind': 'water', 'pos': [700.0, 700.0, 99.0], 'scale': [40, 30, 8]},
                      {'kind': 'river', 'nodes': [[1, 2, 3, 4, 5]]}]}
        self.out = self.folder / 'out'
        self.report = static_bake.write_level(self.result, self.assets, 'spot', 'Spot', (50.0, 30.0), self.out,
                                              emit=lambda *_: None)
        self.root = self.out / 'levels' / 'spot'
        self.materials = json.loads((self.root / 'art' / 'main.materials.json').read_text(encoding='utf8'))
        self.objects = [json.loads(line) for line in
                        (self.root / 'main' / 'MissionGroup' / 'tiles' / 'items.level.json').read_text().splitlines()]

    def tearDown(self):
        for archive, _ in self.assets.stock_zips.values():
            if archive is not None:
                archive.close()
        self.assets.planet.close()
        self.temp.cleanup()

    def test_positions_are_measured_from_the_middle_of_the_square(self):
        shape = next(o for o in self.objects if o.get('name') == 'e2r_0_0_road_solid')
        self.assertEqual(shape['position'], [-500.0, -500.0, 0.0])
        spawn = [json.loads(line) for line in
                 (self.root / 'main' / 'MissionGroup' / 'items.level.json').read_text().splitlines()]
        sphere = next(o for o in spawn if o['class'] == 'SpawnSphere')
        self.assertEqual(sphere['position'], [10.0, 20.0, 100.8])

    def test_a_solid_shape_collides_a_quiet_one_is_drawn_and_a_proxy_only_collides(self):
        by = {o.get('name'): o for o in self.objects}
        self.assertEqual(by['e2r_0_0_road_solid']['collisionType'], 'Visible Mesh Final')
        self.assertEqual(by['e2r_0_0_road_quiet']['collisionType'], 'None')
        self.assertEqual(by['e2r_0_0_road_col_solid']['collisionType'], 'Visible Mesh Final')
        proxy = self.materials['e2rx_e2rf_col_ground']
        self.assertEqual((proxy['groundType'], proxy['translucent'], proxy['Stages'][0]['opacityFactor']), ('GRASS', True, 0))

    def test_the_planets_maps_are_copied_and_the_games_stay(self):
        stage = self.materials['e2rf_road']['Stages'][0]
        self.assertEqual(stage['baseColorMap'], '/levels/spot/art/planet/e2r_stream/art/road.color.png')
        self.assertTrue((self.root / 'art' / 'planet' / 'e2r_stream' / 'art' / 'road.color.dds').is_file())
        self.assertEqual(stage['detailMap'], '/assets/materials/stock_detail.png')
        self.assertEqual(self.report['missingMaterials'], ['unknown'])

    def test_a_stock_models_materials_come_by_name_from_anywhere_in_its_level(self):
        self.assertEqual(self.materials['wood']['Stages'][0]['baseColorMap'], '/levels/east/w.png')
        self.assertIn('bolt', self.materials)       # and the file beside the model, whole
        self.assertIn('m_leaf', self.materials)     # a shared model's material the game does not define

    def test_the_planets_own_model_moves_into_the_level_with_its_materials(self):
        self.assertTrue((self.root / 'art' / 'planet' / 'levels' / 'e2r_world' / 'art' / 'pins' / 'statue.dae').is_file())
        self.assertEqual(self.materials['pin_stone']['Stages'][0]['baseColorMap'],
                         '/levels/spot/art/planet/levels/e2r_world/art/pins/stone.color.png')
        kinds = json.loads((self.root / 'art' / 'forest' / 'managedItemData.json').read_text())
        self.assertEqual(kinds['e2r_statue']['shapeFile'], '/levels/spot/art/planet/levels/e2r_world/art/pins/statue.dae')

    def test_even_models_go_to_the_forest_and_a_stretched_one_stays_an_object(self):
        self.assertEqual((self.report['forest'], self.report['loose']), (3, 1))
        line = json.loads((self.root / 'forest' / 'e2r_oak.forest4.json').read_text().splitlines()[0])
        self.assertEqual((line['pos'], line['scale'], line['type']), ([0.0, 0.0, 100.0], 1.5, 'e2r_oak'))
        loose = next(o for o in self.objects if o.get('scale') == [1.0, 2.0, 1.0])
        self.assertEqual((loose['shapeName'], loose['collisionType']), ('/levels/east/art/shapes/clutter/bench.dae', 'None'))

    def test_a_lake_is_a_water_block_and_a_river_is_counted_as_left_out(self):
        water = next(o for o in self.objects if o['class'] == 'WaterBlock')
        self.assertEqual((water['position'], water['scale']), ([200.0, 200.0, 99.0], [40, 30, 8]))
        self.assertEqual(self.result['skipped'], {'water river': 1})

    def test_the_marker_says_where_on_earth_the_level_is(self):
        marker = json.loads((self.root / 'earthng.json').read_text())
        self.assertEqual((marker['schema'], marker['lat'], marker['lon'], marker['origin']),
                         ('earthng-static-v0', 50.0, 30.0, [500.0, 500.0]))
        info = json.loads((self.root / 'info.json').read_text(encoding='utf8'))
        self.assertEqual((info['title'], info['size'], info['defaultSpawnPointName']), ('Spot', [1000, 1000], 'spawn_default'))

    def test_the_zip_holds_the_level_and_nothing_else(self):
        archive = static_bake.pack_zip(self.out, 'spot')
        with zipfile.ZipFile(archive) as packed:
            names = packed.namelist()
        self.assertTrue(all(n.startswith('levels/spot/') for n in names))
        self.assertIn('levels/spot/art/tiles/0_0_road_solid.cdae', names)


if __name__ == '__main__':
    unittest.main()
