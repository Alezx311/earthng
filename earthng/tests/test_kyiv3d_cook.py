"""The Kyiv pavilions of the planet: compiled shapes that draw what the Collada files draw, a light mesh to
drive into, maps in the game's formats, and nothing left for the game to compile (kyiv3d_cook.py)."""
import json
import re
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

import cdae
import fast_dds
import kyiv3d_cook as cook

ASSETS = sorted(p.name for p in cook.SOURCE.iterdir() if (p / f'{p.name}.dae').is_file())


def box(low, high):
    """The twelve triangles of a box, seen from outside, each corner its own vertex."""
    corners = np.array([[(low, high)[k >> a & 1][a] for a in range(3)] for k in range(8)], np.float32)
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    faces = np.array([t for a, b, c, d in quads for t in ((a, b, c), (a, c, d))])
    return corners[faces.ravel()], np.arange(36).reshape(-1, 3)


def read(data):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / 'x.cdae'
        path.write_bytes(data)
        return cdae.read(path)


def soup(shape, mesh):
    """The triangles of one mesh, corner positions and uvs: (n, 3, 5), in a fixed order."""
    n = mesh['verts'][0]
    p = np.frombuffer(mesh['verts'][2], np.float32).reshape(n, 3)
    t = np.frombuffer(mesh['tverts'][2], np.float32).reshape(n, 2)
    return np.concatenate([p, t], 1)[np.frombuffer(mesh['indices'][2], np.uint32).reshape(-1, 3)]


def ordered(triangles):
    turn = np.lexsort(np.moveaxis(triangles, 2, 0)[::-1], axis=1)[:, 0]
    turned = np.stack([triangles[np.arange(len(triangles)), (turn + k) % 3] for k in range(3)], 1)
    flat = turned.reshape(len(turned), -1)
    return flat[np.lexsort(flat.T[::-1])]


class ShapeTests(unittest.TestCase):
    def test_the_compiled_shape_draws_the_collada_file(self):
        # the lightest and the heaviest (that one takes three meshes of 16-bit indices)
        for name in ('coffee', 'flowers'):
            with self.subTest(name=name):
                P, _, T, F, material = cook.collada(cook.SOURCE / name / f'{name}.dae')
                data, info = cook.shape(name)
                shape = read(data)
                self.assertEqual(shape['left'], 0)
                self.assertEqual([m['name'] for m in shape['materials']], [material])
                # each drawn object has a mesh for the level it is seen in and none for the collision's
                drawn = [m for m in shape['meshes'] if m['type'] != cdae.NULL_MESH][:-1]
                self.assertEqual(len(drawn), info['meshes'])
                self.assertLessEqual(max(m['verts'][0] for m in drawn), cdae.MESH_VERTICES)
                got = np.concatenate([soup(shape, m) for m in drawn])
                want = np.concatenate([P, T], 1)[F[:, ::-1]]             # clockwise from the front
                self.assertEqual(len(got), len(F))
                np.testing.assert_array_equal(ordered(got), ordered(want.astype(np.float32)))

    def test_the_level_of_detail_and_the_mesh_to_drive_into(self):
        data, info = cook.shape('coffee')
        shape = read(data)
        rows = [struct.unpack_from('<3i3fi2i2IfI', shape['details'][2], k * 52) for k in range(shape['details'][0])]
        self.assertEqual([r[3] for r in rows], [100.0, -1.0])            # (as node coffee_a100 of the source)
        self.assertEqual(rows[1][6], info['collision'])
        self.assertIn('Collision-1', shape['names'])
        self.assertIn('Colmesh', shape['names'])
        solid = shape['meshes'][-1]
        self.assertEqual(solid['indices'][0], info['collision'] * 3)
        # the shell stands where the pavilion stands
        P = cook.collada(cook.SOURCE / 'coffee/coffee.dae')[0]
        C = np.frombuffer(solid['verts'][2], np.float32).reshape(-1, 3)
        self.assertLess(np.abs(C.min(0) - P.min(0)).max(), cook.CELL)
        self.assertLess(np.abs(C.max(0) - P.max(0)).max(), cook.CELL)

    def test_collision_stays_separate_from_the_drawn_levels_and_materials(self):
        mesh = cdae.grid(2, materials=2)
        low = cdae.grid(1)
        solid = (low['positions'], low['parts'][0][1])
        shape = read(cdae.write(None, [mesh], 100, lower=[(10, [low])], collision=solid))
        drawn, far, blank, blank_far, collision = shape['meshes']
        self.assertEqual(struct.unpack_from('<3I', drawn['primitives'][2], 12), (12, 12, cdae.INDEXED | 1))
        self.assertEqual(far['indices'][0], 6)
        self.assertEqual([blank['type'], blank_far['type']], [cdae.NULL_MESH] * 2)
        self.assertEqual(struct.unpack('<3I', collision['primitives'][2]), (0, 6, cdae.INDEXED | cdae.NO_MATERIAL))
        self.assertEqual(shape['left'], 0)

    def test_a_shape_without_a_collision_mesh_is_written_as_before(self):
        grid = cdae.grid(4, size=8.0)
        shape = read(cdae.write(None, [grid], visible_size=2.0))
        self.assertEqual((shape['details'][0], shape['objects'][0], len(shape['meshes'])), (1, 1, 1))
        self.assertNotIn('Collision-1', shape['names'])


class CollisionTests(unittest.TestCase):
    def test_what_stands_behind_the_walls_is_left_out(self):
        P, F = box((0, 0, 0), (4, 3, 3))
        inner, more = box((1.5, 1, 1), (2.5, 2, 2))
        points, faces = cook.collision(np.concatenate([P, inner]), np.concatenate([F, more + len(P)]), .2)
        self.assertEqual(len(faces), 12)
        np.testing.assert_allclose([points.min(0), points.max(0)], [(0, 0, 0), (4, 3, 3)], atol=1e-6)

    def test_a_wall_of_many_small_triangles_becomes_few_in_its_own_plane(self):
        n = 100
        y, z = np.meshgrid(np.linspace(0, 4, n + 1), np.linspace(0, 3, n + 1), indexing='ij')
        P = np.stack([np.zeros(y.size), y.ravel(), z.ravel()], 1).astype(np.float32)
        a = (np.arange(n)[:, None] * (n + 1) + np.arange(n)).ravel()
        F = np.concatenate([np.stack([a, a + 1, a + n + 2], 1), np.stack([a, a + n + 2, a + n + 1], 1)])
        points, faces = cook.collision(P, F, .2)
        self.assertLess(len(faces), len(F) / 20)
        self.assertEqual(np.abs(points[:, 0]).max(), 0)

    def test_pieces_keep_every_face_and_their_size(self):
        rng = np.random.default_rng(3)
        F = rng.integers(0, 5000, (4000, 3))
        out = cook.pieces(np.zeros((5000, 3)), F, most=900)
        self.assertGreater(len(out), 1)
        self.assertLessEqual(max(len(np.unique(p)) for p in out), 900)
        self.assertEqual(sorted(map(tuple, np.concatenate(out))), sorted(map(tuple, F)))


class TextureTests(unittest.TestCase):
    def picture(self):
        y, x = np.mgrid[0:64, 0:64]
        return np.stack([x * 4, y * 4, 128 + 60 * np.sin(x / 9)], 2).astype(np.uint8)

    def decoded(self, data):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'x.dds'
            path.write_bytes(data)
            with Image.open(path) as image:
                return np.asarray(image).astype(int)

    def test_each_kind_has_the_format_of_the_games_cooker_and_all_its_mips(self):
        rgb = self.picture()
        for kind, dxgi, block in (('bc7', fast_dds.BC7_UNORM_SRGB, 16), ('bc5', fast_dds.BC5_UNORM, 16),
                                   ('bc4', fast_dds.BC4_UNORM, 8)):
            with self.subTest(kind=kind):
                image = Image.fromarray(rgb if kind != 'bc4' else rgb[:, :, 0])
                data = fast_dds.pack(image, kind)
                self.assertEqual(struct.unpack_from('<I', data, 128)[0], dxgi)
                sizes = [64 >> k for k in range(7)]
                self.assertEqual(struct.unpack_from('<I', data, 28)[0], len(sizes))
                self.assertEqual(len(data), 148 + sum(max(1, s // 4) ** 2 * block for s in sizes))
        self.assertLess(np.abs(self.decoded(fast_dds.pack(Image.fromarray(rgb), 'bc7'))[:, :, :3] - rgb).mean(), 2)
        grey = self.decoded(fast_dds.pack(Image.fromarray(rgb[:, :, 0]), 'bc4'))
        self.assertLess(np.abs(grey.reshape(64, 64, -1)[:, :, 0] - rgb[:, :, 0]).mean(), 2)


class PlanetTests(unittest.TestCase):
    def test_the_planet_gets_compiled_files_only_and_the_materials_name_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, cache = Path(tmp) / 'kyiv3d', Path(tmp) / 'cache'
            folder = source / 'kiosk'
            folder.mkdir(parents=True)
            P, F = box((0, 0, 0), (4, 3, 3))
            flat = lambda a: ' '.join(f'{v:g}' for v in np.asarray(a).ravel())
            (folder / 'kiosk.dae').write_text(
                f'<geometry id="g0"><float_array id="g0-pos-array" count="108">{flat(P)}</float_array>'
                f'<float_array id="g0-nrm-array" count="108">{flat(np.tile([0, 0, 1], (36, 1)))}</float_array>'
                f'<float_array id="g0-uv-array" count="72">{flat(P[:, :2])}</float_array>'
                f'<triangles material="e2r_kiosk"><p>{flat(np.repeat(F.ravel(), 3))}</p></triangles></geometry>')
            for end in ('b.color', 'r.data', 'nm.normal'):
                Image.new('RGB' if end != 'r.data' else 'L', (8, 8)).save(folder / f'k_{end}.png')
            root = f'/{cook.FOLDER}/kiosk/'
            (folder / 'main.materials.json').write_text(json.dumps({'e2r_kiosk': {'Stages': [
                {'baseColorMap': root + 'k_b.color.png', 'roughnessMap': root + 'k_r.data.png'}]}}))
            (source / 'provenance.json').write_text('{}')
            out = cook.files(source, cache, workers=1)
            self.assertEqual(sorted(out), sorted(f'{cook.FOLDER}/{n}' for n in (
                'kiosk/kiosk.cdae', 'kiosk/k_b.color.dds', 'kiosk/k_r.data.dds', 'kiosk/k_nm.normal.dds',
                'kiosk/main.materials.json', 'provenance.json')))
            maps = json.loads(out[f'{cook.FOLDER}/kiosk/main.materials.json'])['e2r_kiosk']['Stages'][0]
            self.assertTrue(all(path.lstrip('/') in out for path in maps.values()), maps)
            # a second build takes them from the cache, a changed source does not
            kept = {p: p.stat().st_mtime_ns for p in cache.iterdir()}
            self.assertEqual(cook.files(source, cache, workers=1), out)
            self.assertEqual({p: p.stat().st_mtime_ns for p in cache.iterdir()}, kept)
            Image.new('L', (8, 8), 200).save(folder / 'k_r.data.png')
            self.assertNotEqual(cook.files(source, cache, workers=1)[f'{cook.FOLDER}/kiosk/k_r.data.dds'],
                                out[f'{cook.FOLDER}/kiosk/k_r.data.dds'])

    def test_a_tree_without_the_models_gives_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(cook.files(Path(tmp) / 'none', Path(tmp)), {})

    def test_every_map_of_the_real_models_has_a_kind(self):
        self.assertEqual(ASSETS, ['bakery', 'coffee', 'flower_display', 'flowers', 'pharmacy', 'produce'])
        for name in ASSETS:
            text = (cook.SOURCE / name / 'main.materials.json').read_text(encoding='utf8')
            for path in re.findall(r'"(/art/shapes/earthng/kyiv3d/[^"]+)"', text):
                self.assertRegex(path, r'\.(color|data|normal)\.png$')
                self.assertTrue((cook.SOURCE / path.split('kyiv3d/')[1]).is_file(), path)


if __name__ == '__main__':
    unittest.main()
