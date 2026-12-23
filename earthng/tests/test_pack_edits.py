"""A layer of edits baked into a pack (pack_edits.py) and taken into a project (app_service.py).

python -m unittest discover -s earthng -p test_pack_edits.py
"""
import json
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch

import app_service
import pack_edits
from test_app_service import Recorder, planet_zip


TARGET = {'kind': 'buildings', 'id': '100:0', 'at': [50.0, 30.0], 'box': [50.0, 30.0, 50.001, 30.001]}
ROAD = {'kind': 'roads', 'nodes': ['11', '12'], 'at': [50.0, 30.0], 'box': [50.0, 30.0, 50.001, 30.001],
        'ends': [[50.0, 30.0], [50.001, 30.001]], 'way': '4242'}
RING = [[50.0, 30.0], [50.0, 30.001], [50.001, 30.001]]
LINE = [[50.0, 30.0], [50.001, 30.001]]


def edit(op='hide', **fields):
    """An edit the game takes, of each op; fields replace its own (None takes one away)."""
    e = {'id': str(uuid.uuid4()), 'op': op}
    e.update({
        'hide': {'target': TARGET},
        'tag': {'target': TARGET, 'set': {'building:levels': '5'}},
        'shape': {'target': TARGET, 'ring': RING},
        'add': {'kind': 'buildings', 'tags': {'building': 'yes'}, 'ring': RING},
        'zone': {'area': RING, 'clear': ['trees']},
        'rule': {'kind': 'buildings', 'where': {'building': '*'}, 'tags': {'roof:shape': 'gabled'}},
        'ground': {'mode': 'cover', 'kind': 'meadow', 'area': RING},
        'node': {'node': '12', 'at': [50.0, 30.0], 'to': [50.0001, 30.0001]},
    }.get(op, {'target': TARGET}))
    e.update(fields)
    return {k: v for k, v in e.items() if v is not None}


def road(**fields):
    return edit('add', **{'kind': 'roads', 'tags': {'highway': 'residential'}, 'ring': None, 'line': LINE, **fields})


# (what, edit, the game takes it): each goes through pack_edits.check and through the game's own
# M.validate (edits.lua); the two must agree, and agree with the third column
CASES = [(op, edit(op), True) for op in ('hide', 'tag', 'shape', 'add', 'zone', 'rule', 'ground', 'node')] + [
    ('a road', road(), True),
    ('a road joined to the pack', road(ends={'a': '11'}, tees=[{'nodes': ['11', 'n' * 64], 'at': LINE[1], 'end': 'b'}]), True),
    ('a tee node of 65 characters', road(tees=[{'nodes': ['11', 'n' * 65], 'at': LINE[1], 'end': 'b'}]), False),
    ('a tee far from its end of the road', road(tees=[{'nodes': ['11', '12'], 'at': LINE[0], 'end': 'b'}]), False),
    ('a road target, nodes of 64', edit('tag', target=dict(ROAD, nodes=['a' * 64, '12'])), True),
    ('a road target, a node of 65', edit('tag', target=dict(ROAD, nodes=['a' * 65, '12'])), False),
    ('a target way that is no number', edit('tag', target=dict(ROAD, way='w42')), False),
    ('a target with neither id nor nodes', edit('hide', target={k: v for k, v in TARGET.items() if k != 'id'}), False),
    ('a target id of 65 bytes', edit('hide', target=dict(TARGET, id='1' * 65)), False),
    ('a target with no box', edit('hide', target={k: v for k, v in TARGET.items() if k != 'box'}), False),
    ('a target box 0.5 degrees wide', edit('hide', target=dict(TARGET, box=[50.0, 30.0, 50.001, 30.5])), False),
    ('a target on a world copy (lon 390)', edit('hide', target=dict(TARGET, at=[50.0, 390.0])), False),
    ('a tag edit with nothing to do', edit('tag', set=None), False),
    ('a tag edit that only unsets', edit('tag', set=None, unset=['height']), True),
    ('a tag with no key', edit('tag', set={'': 'x'}), False),
    ('a tag with no value', edit('tag', set={'name': ''}), False),
    ('a tag value of 255 bytes', edit('tag', set={'name': 'a' * 255}), True),
    ('a tag value of 256 bytes', edit('tag', set={'name': 'a' * 256}), False),
    ('a tag value of 130 Cyrillic letters (260 bytes)', edit('tag', set={'name': 'я' * 130}), False),
    ('a tag key of 256 bytes', edit('tag', set={'k' * 256: 'x'}), False),
    ('a tag value that is a number', edit('tag', set={'building:levels': 5}), False),
    ('an unset of an empty key', edit('tag', unset=['']), False),
    ('a model path', edit('tag', set={'e2r:shape': '/art/shapes/kiosk.dae', 'e2r:yaw': '90', 'e2r:scale': '1.5'}), True),
    ('a model with no folder', edit('tag', set={'e2r:shape': 'kiosk.dae'}), False),
    ('a model path that climbs', edit('tag', set={'e2r:shape': '/art/../kiosk.dae'}), False),
    ('a model on a drive', edit('tag', set={'e2r:shape': '/C:/kiosk.dae'}), False),
    ('a model that is no model', edit('tag', set={'e2r:shape': '/art/kiosk.exe'}), False),
    ('a yaw that is no number', edit('tag', set={'e2r:yaw': 'north'}), False),
    ('a yaw out of range', edit('tag', set={'e2r:yaw': '400'}), False),
    ('a scale of nothing', edit('tag', set={'e2r:scale': '0'}), False),
    ('a height that is not finite', edit('tag', set={'e2r:height': 'inf'}), False),
    ('a height with spaces round it', edit('tag', set={'e2r:height': ' 12.5 '}), True),
    ('an unknown field', edit('hide', colour='red'), False),
    ('a new building with a line', edit('add', line=LINE), False),
    ('a new building of two points', edit('add', ring=RING[:2]), False),
    ('a new building with no tags', edit('add', tags={}), False),
    ('a ring of 2001 points', edit('add', ring=[[50 + i * 1e-6, 30.0] for i in range(2001)]), False),
    ('a ring half a degree wide', edit('add', ring=[[50.0, 30.0], [50.0, 30.5], [50.001, 30.2]]), False),
    ('a ring with a latitude of 86', edit('add', ring=[[86.0, 30.0], [86.0, 30.001], [86.001, 30.001]]), False),
    ('a ring with a point of three numbers', edit('add', ring=[[50.0, 30.0, 1.0], [50.0, 30.001], [50.001, 30.001]]), False),
    ('a new point', edit('add', kind='points', tags={'natural': 'tree'}, ring=None, pos=[50.0, 30.0]), True),
    ('a new path line', edit('add', kind='lines', tags={'highway': 'footway'}, ring=None, line=LINE), True),
    ('a dirt track as a line', edit('add', kind='lines', tags={'highway': 'track'}, ring=None, line=LINE), True),
    ('a footway drawn as a road (kept as a line)', road(tags={'highway': 'footway'}), True),
    ('a dirt track drawn as a road (kept as a line)', road(tags={'highway': 'track'}), True),
    ('a footbridge drawn as a road', road(tags={'highway': 'footway', 'bridge': 'yes'}), False),
    ('a road being built', road(tags={'highway': 'construction'}), False),
    ('a race track', road(tags={'highway': 'raceway'}), True),
    ('a road that is closed', road(tags={'highway': 'service', 'access': 'no'}), False),
    ('a bus loop closed to cars', road(tags={'highway': 'service', 'access': 'no', 'bus': 'yes'}), True),
    ('a bus lane closed to cars', road(tags={'highway': 'primary', 'access': 'no', 'psv': 'designated'}), True),
    ('a fire road closed to cars', road(tags={'highway': 'service', 'access': 'no', 'emergency': 'yes', 'bus': 'no'}), False),
    ('a road that is a square', road(tags={'highway': 'residential', 'area': 'yes'}), False),
    ('a link road', road(tags={'highway': 'motorway_link'}), True),
    ('ends on a building', edit('add', ends={'a': '11'}), False),
    ('three tees', road(tees=[{'nodes': ['1', '2'], 'at': LINE[0], 'end': 'a'}] * 3), False),
    ('a shape a country away from its feature', edit('shape', ring=[[51.0, 30.0], [51.0, 30.001], [51.001, 30.001]]), False),
    ('a shape 3 km from its feature', edit('shape', ring=[[50.03, 30.0], [50.03, 30.001], [50.031, 30.001]]), True),
    ('a zone tag that is no number', edit('zone', clear=None, tags={'buildings': {'e2r:height': 'nan'}}), False),
    ('a rule tag that is no number', edit('rule', tags={'e2r:z': 'nan'}), False),
    ('a zone with nothing to change', edit('zone', clear=None), False),
    ('a zone that clears something else', edit('zone', clear=['roads']), False),
    ('a zone with options', edit('zone', clear=None, options={'houseStyle': 'ua', 'maxTrees': 10}), True),
    ('a zone option of the wrong kind', edit('zone', options={'maxTrees': 'many'}), False),
    ('a zone with tags by kind', edit('zone', clear=None, tags={'buildings': {'roof:shape': 'flat'}}), True),
    ('a zone with tags by no kind', edit('zone', tags={'houses': {'roof:shape': 'flat'}}), False),
    ('a rule with no where', edit('rule', where=None), False),
    ('a cover of no kind', edit('ground', kind='lava'), False),
    ('flat ground', edit('ground', mode='flat', kind=None, level=120.5, falloff=10), True),
    ('flat ground with no level', edit('ground', mode='flat', kind=None), False),
    ('raised ground', edit('ground', mode='raise', kind=None, dz=2), True),
    ('ground raised 200 m', edit('ground', mode='raise', kind=None, dz=200), False),
    ('a raster', edit('ground', mode='raster', kind=None, area=None, origin=[50.0, 30.0], step=2, nx=2, ny=2, dz=[0, 5, -5, 0]), True),
    ('a raster short of heights', edit('ground', mode='raster', kind=None, area=None, origin=[50.0, 30.0], step=2, nx=2, ny=2, dz=[0]), False),
    ('a grade', edit('ground', mode='grade', kind=None, area=None, line=LINE, levels=[100, 101], width=8), True),
    ('a grade of three points', edit('ground', mode='grade', kind=None, area=None, line=RING, levels=[100, 101], width=8), False),
    ('a node moved 100 m', edit('node', to=[50.001, 30.0]), False),
    ('a node id with a dot', edit('node', node='1.5'), False),
    ('an id that is no uuid', edit('hide', id='x'), False),
    ('an op the game has not', edit('melt'), False),
]


def game_check():
    """The game's own check of a layer document (edits.lua M.validate, LuaJIT through lupa): doc -> why or None."""
    from lupa.luajit21 import LuaRuntime
    lua = LuaRuntime(unpack_returned_tuples=True)
    root = Path(__file__).resolve().parents[2] / 'mod' / 'lua'
    lua.execute(f"package.path = '{root.as_posix()}/?.lua;' .. package.path")
    edits = lua.eval("require('ge/extensions/e2r/edits')")

    def table(value):
        if isinstance(value, dict):
            return lua.table_from({k: table(v) for k, v in value.items()})
        if isinstance(value, (list, tuple)):
            return lua.table_from([table(v) for v in value])
        return value

    def check(doc):
        got = edits.validate(table(doc))
        return got[1] or 'refused' if isinstance(got, tuple) and got[0] is None else None
    return check


def layer(*edits):
    return {'schema': pack_edits.SCHEMA, 'edits': list(edits)}


class PackEditsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.pack = self.dir / 'earthng_ukraine_kyiv.zip'
        with zipfile.ZipFile(self.pack, 'w') as archive:
            archive.writestr('earthng/countries/ukraine/manifest.json', '{}')

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_refuses_what_the_game_would(self):
        pack_edits.check(layer(edit(), edit('tag')))
        same = edit()
        for bad in ({'schema': 'nope', 'edits': []}, {'schema': pack_edits.SCHEMA},
                    layer(dict(edit(), id='x')), layer(same, same), layer(dict(edit(), op='melt')), layer(42)):
            with self.assertRaises(ValueError, msg=bad):
                pack_edits.check(bad)

    def test_each_edit_is_taken_or_refused_as_the_game_does(self):
        for what, e, good in CASES:
            with self.subTest(what):
                why = pack_edits.problem(e)
                self.assertEqual(why is None, good, why)

    def test_the_game_itself_agrees_on_every_case(self):
        try:
            game = game_check()
        except ImportError:
            self.skipTest('lupa (LuaJIT) is not installed')
        for what, e, good in CASES:
            with self.subTest(what):
                self.assertEqual(game(layer(e)) is None, good, f'the game: {game(layer(e))}')
        for what, doc, good in (('a title of 201 bytes', dict(layer(edit()), title='t' * 201), False),
                                ('a title in Cyrillic', dict(layer(edit()), title='Двір на Прилужній'), True),
                                ('a field the format has not', dict(layer(edit()), colour='red'), False),
                                ('the same id twice', layer(CASES[0][1], CASES[0][1]), False)):
            with self.subTest(what):
                self.assertEqual(game(doc) is None, good)
                self.assertEqual(self.refusal(doc) is None, good)

    def test_what_is_closed_is_one_rule_in_the_builder_the_editor_and_the_game(self):
        import fast_sources
        try:
            from lupa.luajit21 import LuaRuntime
        except ImportError:
            self.skipTest('lupa (LuaJIT) is not installed')
        lua = LuaRuntime()
        source = Path(__file__).resolve().parents[2] / 'mod/lua/ge/extensions/e2r/osmrules.lua'
        game = lua.execute(source.read_text(encoding='utf-8')).closed
        values = (None, 'yes', 'designated', 'no', 'private', 'official')
        for access in (None, 'yes', 'no', 'private'):
            for bus in values:
                for psv in values:
                    tags = {k: v for k, v in (('access', access), ('bus', bus), ('psv', psv), ('taxi', 'yes')) if v}
                    want = access == 'no' and not {bus, psv} & {'yes', 'designated'}
                    self.assertEqual((fast_sources.closed(tags), pack_edits.closed(tags), game(lua.table_from(tags))),
                                     (want,) * 3, tags)

    def test_a_layer_is_sifted_as_the_game_sifts_it(self):
        """What a layer loads as (edits.lua M.sift): the edits the game takes, in order, the others left out."""
        edits = [e for _, e, _ in CASES] + [CASES[0][1], 'not an edit']
        wanted = [e['id'] for _, e, good in CASES if good]
        kept, skipped = pack_edits.sift(layer(*edits))
        self.assertEqual([e['id'] for e in kept], wanted)
        self.assertEqual(len(skipped), len(edits) - len(wanted))
        self.assertRegex(skipped[-2], r'^edit \d+ \(hide buildings 100:0\): id .* twice')
        self.assertEqual(pack_edits.check(layer(*kept)), kept, 'what is left the game takes whole')
        self.assertEqual(pack_edits.sift({'schema': pack_edits.SCHEMA}), ([], []), 'a layer with no edits yet')
        for no_layer in ({'schema': 'nope', 'edits': []}, dict(layer(), colour='red'), dict(layer(), edits=42), [], None):
            with self.assertRaises(ValueError, msg=no_layer):
                pack_edits.sift(no_layer)
        try:
            from lupa.luajit21 import LuaRuntime
        except ImportError:
            self.skipTest('lupa (LuaJIT) is not installed')
        lua = LuaRuntime(unpack_returned_tuples=True)
        root = Path(__file__).resolve().parents[2] / 'mod' / 'lua'
        lua.execute(f"package.path = '{root.as_posix()}/?.lua;' .. package.path")
        game = lua.eval("require('ge/extensions/e2r/edits')")

        def table(value):
            if isinstance(value, dict):
                return lua.table_from({k: table(v) for k, v in value.items()})
            if isinstance(value, (list, tuple)):
                return lua.table_from([table(v) for v in value])
            return value
        game_kept, game_skipped, first = game.sift(table(layer(*edits)))
        self.assertEqual([e['id'] for e in game_kept.values()], wanted)
        self.assertEqual(game_skipped, len(skipped))

    def refusal(self, doc):
        try:
            pack_edits.check(doc)
        except ValueError as error:
            return str(error)
        return None

    def test_a_refusal_names_the_edit_and_the_reason(self):
        doc = layer(edit(), edit('tag', set={'name': 'я' * 130}), edit('tag', set={'': 'x'}))
        self.assertRegex(self.refusal(doc), r'^edit 2 \(tag buildings 100:0\): the value of name is longer than 255 bytes')
        self.assertIn('a road needs a drivable highway tag', self.refusal(layer(road(tags={'highway': 'construction'}))))
        self.assertIn('e2r:shape must be a model path', self.refusal(layer(edit('tag', set={'e2r:shape': 'kiosk.dae'}))))
        self.assertIn('lat -85..85, lon -180..180', self.refusal(layer(edit('add', ring=[[50.0, 390.0]] * 3))))
        self.assertIn('needs set or unset', self.refusal(layer(edit('tag', set=None))))
        self.assertEqual(pack_edits.clean_tags({'name': 'я' * 130, 'shop': '', 'building': 'yes', '': 'x'}),
                         ({'building': 'yes'}, 3))

    def test_a_bake_that_fails_leaves_the_pack_as_it_was(self):
        before = self.pack.read_bytes()
        real = zipfile.ZipFile.writestr
        for round_ in ('the first bake', 'a bake over an earlier one'):
            def full_disk(archive, info, data, *a, **kw):
                if str(getattr(info, 'filename', info)).endswith('edits.json'):
                    raise OSError(28, 'No space left on device')
                return real(archive, info, data, *a, **kw)
            with patch.object(zipfile.ZipFile, 'writestr', full_disk):
                with self.assertRaises(OSError, msg=round_):
                    pack_edits.bake(self.pack, layer(edit(), edit()))
            self.assertEqual(self.pack.read_bytes(), before, round_)
            self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [self.pack.name], round_)
            pack_edits.bake(self.pack, layer(edit()))
            before = self.pack.read_bytes()
        self.assertEqual(len(pack_edits.baked(self.pack)['earthng_ukraine_kyiv']['edits']), 1)

    def test_no_second_zip_stands_in_mods_while_a_pack_is_written(self):
        # (the game mounts every zip of mods/: one it cannot read unmounts them all)
        seen = []
        real = pack_edits.os.replace

        def replace(source, dest):
            seen.append((Path(source).name, sorted(p.name for p in self.dir.glob('*.zip'))))
            return real(source, dest)
        for _ in range(2):                  # the first bake, and one over it
            with patch.object(pack_edits.os, 'replace', replace):
                pack_edits.bake(self.pack, layer(edit()))
        self.assertEqual(seen, [('earthng_ukraine_kyiv.zip.part', ['earthng_ukraine_kyiv.zip'])] * 2)

    def test_bake_adds_the_layer_and_replaces_it_again(self):
        first = layer(edit())
        name = pack_edits.bake(self.pack, first)
        self.assertEqual(name, 'earthng_ukraine_kyiv')
        carried = pack_edits.baked(self.pack)
        self.assertEqual(list(carried), [name])
        self.assertEqual(carried[name]['layer'], name)
        second = layer(edit(), edit())
        pack_edits.bake(self.pack, second)
        carried = pack_edits.baked(self.pack)
        self.assertEqual(len(carried[name]['edits']), 2, 'the entry is replaced, not added twice')
        with zipfile.ZipFile(self.pack) as archive:
            names = archive.namelist()
        self.assertEqual(names.count(f'earthng/edits/{name}/edits.json'), 1)
        self.assertIn('earthng/countries/ukraine/manifest.json', names)
        self.assertEqual(list(self.dir.glob('*.zip')), [self.pack], 'no temporary zip left')

    def test_layer_names_are_what_the_game_takes(self):
        self.assertEqual(pack_edits.layer_name('earthng ukraine (kyiv).zip'), 'earthng-ukraine-kyiv')
        self.assertEqual(pack_edits.layer_name('_x.zip'), 'x')
        with self.assertRaises(ValueError):
            pack_edits.bake(self.pack, layer(edit()), name='../x')

    def test_command_line(self):
        path = self.dir / 'mine.json'
        path.write_text(json.dumps(layer(edit())), encoding='utf-8')
        self.assertEqual(pack_edits.main(['check', str(path)]), 0)
        self.assertEqual(pack_edits.main(['bake', str(path), str(self.pack), '--name', 'kyiv-fixes']), 0)
        self.assertIn('kyiv-fixes', pack_edits.baked(self.pack))


class ProjectEditsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        game = self.root / 'BeamNG' / 'current'
        (game / 'mods').mkdir(parents=True)
        self.out = Recorder()
        with patch.object(app_service.country_fetch, 'default_mods', return_value=game):
            self.service = app_service.Service(out=self.out, root=self.root / 'home')

    def tearDown(self):
        self.tmp.cleanup()

    def ask(self, **request):
        self.service.handle({'id': 7, **request})
        return self.out.messages()[-1]

    def test_a_layer_file_goes_into_a_project_and_out_as_the_build_layer(self):
        project = {'schema': app_service.PROJECT_SCHEMA, 'id': 'kyiv-yard', 'title': 'Kyiv yard',
                   'selection': {'place': 'ukraine', 'box': [30.4, 50.4, 30.45, 50.43]}}
        self.assertTrue(self.ask(cmd='project_save', project=project)['ok'])
        self.assertIsNone(self.service.project_layer('kyiv-yard'), 'no edits: nothing to bake')
        path = self.root / 'mine.json'
        path.write_text(json.dumps(layer(edit(), edit('tag'))), encoding='utf-8')
        answer = self.ask(cmd='project_edits', name='kyiv-yard', path=str(path))
        self.assertTrue(answer['ok'], answer)
        self.assertEqual(answer['edits'], 2)
        built = self.service.project_layer('kyiv-yard')
        self.assertEqual(built['schema'], pack_edits.SCHEMA)
        self.assertEqual(built['title'], 'Kyiv yard')
        self.assertEqual(len(built['edits']), 2)
        path.write_text(json.dumps({'schema': 'nope'}), encoding='utf-8')
        self.assertFalse(self.ask(cmd='project_edits', name='kyiv-yard', path=str(path))['ok'])


    def test_a_build_of_the_project_bakes_its_edits_into_the_pack(self):
        self.service.addons_path = self.root / 'no-addons.json'
        self.service.places = [{'id': 'albania', 'name': 'Albania', 'pbf': 'https://x/albania.osm.pbf'}]
        self.service.by_id = {'albania': self.service.places[0]}
        self.service.boundaries = {}
        game = Path(self.service.mods)
        planet_zip(game / 'mods' / app_service.PLANET, '0.7.0')
        project = {'schema': app_service.PROJECT_SCHEMA, 'id': 'tirana', 'edits': [edit()],
                   'selection': {'place': 'albania', 'box': [19.8, 41.3, 19.85, 41.34]}}
        self.assertTrue(self.ask(cmd='project_save', project=project)['ok'])

        def fake_build(place, mods, **kw):
            pack = Path(mods) / 'mods' / 'earthng_albania.zip'
            with zipfile.ZipFile(pack, 'w') as archive:
                archive.writestr('earthng/countries/albania/manifest.json', '{}')
            return pack
        with patch.object(app_service, 'build_info', return_value={'planetVersion': '0.7.0'}),                 patch.object(app_service.country_fetch, 'build_place', side_effect=fake_build):
            self.assertTrue(self.ask(cmd='build', place='albania', box=[19.8, 41.3, 19.85, 41.34], project='tirana')['ok'])
            self.service.job.join(30)
        done = [m for m in self.out.messages() if m.get('event') == 'done'][-1]
        self.assertEqual(done['result'], 'complete', done)
        carried = pack_edits.baked(game / 'mods' / 'earthng_albania.zip')
        self.assertEqual(len(carried['earthng_albania']['edits']), 1)

    def test_a_build_of_several_packs_bakes_into_those_and_no_other_zip(self):
        self.service.addons_path = self.root / 'no-addons.json'
        self.service.places = [{'id': 'ukraine', 'name': 'Ukraine', 'pbf': 'https://x/u.osm.pbf'}]
        self.service.by_id = {'ukraine': self.service.places[0]}
        self.service.boundaries = {}
        mods = Path(self.service.mods) / 'mods'
        planet_zip(mods / app_service.PLANET, '0.7.0')
        others = ('SOME_CAR_MOD.zip', 'earthng_us-california.zip', 'earthng_flora.zip')     # what else a player keeps there
        for name in others:
            with zipfile.ZipFile(mods / name, 'w') as archive:
                archive.writestr('earthng/countries/us-california/manifest.json' if 'california' in name else 'x/info.json', '{}')
        project = {'schema': app_service.PROJECT_SCHEMA, 'id': 'trip', 'edits': [edit()],
                   'selection': {'place': 'ukraine', 'box': [30.4, 50.4, 30.45, 50.43]}}
        self.assertTrue(self.ask(cmd='project_save', project=project)['ok'])
        built = ('earthng_ukraine_area-aaaa.zip', 'earthng_ukraine_area-bbbb.zip')

        def fake_build(plan, by_id, mods_folder, root, **kw):
            for name in built:
                with zipfile.ZipFile(mods / name, 'w') as archive:
                    archive.writestr('earthng/countries/ukraine/regions/r/manifest.json', '{}')
            return [mods / name for name in built]
        plan = {'parts': [{'place': 'ukraine'}, {'place': 'ukraine'}]}       # a route, a box over a border
        with patch.object(app_service, 'build_info', return_value={'planetVersion': '0.7.0'}), \
                patch.object(self.service, 'selection_plan', return_value=plan), \
                patch.object(app_service.selection_build, 'build', side_effect=fake_build):
            self.assertTrue(self.ask(cmd='build', selection={'box': [30.4, 50.4, 30.45, 50.43]}, project='trip',
                                     allow_pbf=True)['ok'])
            self.service.job.join(30)
        done = [m for m in self.out.messages() if m.get('event') == 'done'][-1]
        self.assertEqual((done['result'], done['path']), ('complete', str(mods)), done)
        for name in built:
            self.assertEqual(list(pack_edits.baked(mods / name)), [name[:-4]])
        for name in others + (app_service.PLANET,):
            self.assertEqual(pack_edits.baked(mods / name), {}, f'{name} is not this build\'s')


if __name__ == '__main__':
    unittest.main()
