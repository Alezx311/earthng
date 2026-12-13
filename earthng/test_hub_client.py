"""One-step publishing from EarthNG.exe (hub_client.share, app_service.cmd_edit_publish)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hub_client

LAYER = {'schema': 'earthng-edits-v1', 'title': 'Kyiv_Yard', 'edits': [
    {'id': '00000000-0000-4000-8000-0000000000a1', 'op': 'tag',
     'target': {'kind': 'buildings', 'id': '634330402:0', 'at': [50.46055, 30.34905], 'box': [50.4605, 30.349, 50.4606, 30.3491]},
     'set': {'building:levels': '12'}}]}


class FakeHub:
    """Answers _call like the hub does, recording what was sent."""
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def __call__(self, method, path, body=None, key=None, hub=None, raw=False):
        self.calls.append((method, path, body))
        status, answer = self.answers.pop(0)
        if status >= 400:
            raise hub_client.HubError(status, answer.get('error', 'x'), answer)
        return answer


class Share(unittest.TestCase):
    def run_share(self, answers):
        fake = FakeHub(answers)
        with mock.patch.object(hub_client, '_call', fake):
            got = hub_client.share(LAYER, 'kyiv_yard', title='Kyiv yard', rights_confirmed=True, key='k' * 40,
                                   hub='https://earthng.com/api/hub/v1/')
        return got, fake.calls

    def test_new_layer_has_no_parent_and_a_full_link(self):
        got, calls = self.run_share([(404, {}), (201, {'revision': 'a' * 12, 'url': '/edits/kyiv_yard/' + 'a' * 12, 'status': 'checked'})])
        self.assertIsNone(calls[1][2]['parent'])
        self.assertEqual(got['link'], 'https://earthng.com/edits/kyiv_yard/' + 'a' * 12)

    def test_next_revision_sits_on_the_current_one(self):
        _, calls = self.run_share([(200, {'manifest': {'revision': 'a' * 12}}), (201, {'revision': 'b' * 12, 'url': '/x'})])
        self.assertEqual(calls[1][2]['parent'], 'a' * 12)

    def test_a_revision_published_in_between_is_taken_as_parent_once(self):
        _, calls = self.run_share([(200, {'manifest': {'revision': 'a' * 12}}), (409, {'error': 'changed', 'current': 'c' * 12}),
                                   (201, {'revision': 'd' * 12, 'url': '/x'})])
        self.assertEqual(calls[2][2]['parent'], 'c' * 12)

    def test_a_name_of_another_author_is_refused(self):
        with self.assertRaises(hub_client.HubError) as caught:
            self.run_share([(404, {}), (403, {'error': 'This layer name belongs to another author. Choose another name.'})])
        self.assertEqual(caught.exception.status, 403)

    def test_hub_names_from_game_names(self):
        self.assertEqual(hub_client.slug_for('Kyiv_Yard'), 'kyiv_yard')
        self.assertEqual(hub_client.slug_for('My Yard!'), 'my-yard')
        self.assertEqual(hub_client.slug_for('---'), 'my-edits')


class AppPublish(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        os.environ['LOCALAPPDATA'] = self.tmp.name

    def service(self):
        import app_service
        service = app_service.Service(out=open(os.devnull, 'w'), root=Path(self.tmp.name) / 'home')
        self.addCleanup(service.out.close)
        return service

    def test_publish_needs_the_rights_confirmed(self):
        with mock.patch.object(type(self.service()), 'mods', new_callable=mock.PropertyMock, return_value=Path(self.tmp.name)):
            with self.assertRaises(ValueError):
                self.service().cmd_edit_publish('Kyiv_Yard', 'Kyiv yard')

    def test_publish_sends_the_saved_layer_and_returns_its_link(self):
        import edit_layers
        user = Path(self.tmp.name) / 'game'
        user.mkdir()
        edit_layers.save_layer(user, 'Kyiv_Yard', LAYER)
        service = self.service()
        sent = {}

        def share(layer, slug, **options):
            sent.update(layer=layer, slug=slug, **options)
            return {'revision': 'a' * 12, 'url': '/edits/kyiv_yard/' + 'a' * 12, 'link': 'https://earthng.com/edits/kyiv_yard/' + 'a' * 12,
                    'status': 'checked'}
        with mock.patch.object(type(service), 'mods', new_callable=mock.PropertyMock, return_value=user), \
                mock.patch.object(hub_client, 'share', share):
            got = service.cmd_edit_publish('Kyiv_Yard', 'Kyiv yard', rights=True, pack='earthng_ukraine.zip')
        self.assertEqual(got['slug'], 'kyiv_yard')
        self.assertEqual(got['link'], 'https://earthng.com/edits/kyiv_yard/' + 'a' * 12)
        self.assertEqual(sent['layer']['edits'], LAYER['edits'])
        self.assertEqual(sent['base'], {'pack': 'earthng_ukraine'})
        self.assertEqual(sent['nature'], 'fix')

    def test_a_layer_called_mine_is_published_under_its_title_or_not_at_all(self):
        import edit_layers
        user = Path(self.tmp.name) / 'game'
        user.mkdir()
        edit_layers.save_layer(user, 'mine', dict(LAYER, title='mine'))
        service = self.service()
        slugs = []

        def share(layer, slug, **options):
            slugs.append(slug)
            return {'revision': 'a' * 12, 'url': '/x', 'link': 'https://earthng.com/x', 'status': 'checked'}
        with mock.patch.object(type(service), 'mods', new_callable=mock.PropertyMock, return_value=user), \
                mock.patch.object(hub_client, 'share', share):
            self.assertEqual(service.cmd_edit_publish('mine', 'Kyiv yard fixes', rights=True)['slug'], 'kyiv-yard-fixes')
            for title in ('', 'Mine', 'osm-update'):
                with self.assertRaisesRegex(ValueError, 'title of its own'):
                    service.cmd_edit_publish('mine', title, rights=True)
        self.assertEqual(slugs, ['kyiv-yard-fixes'], 'the hub never asked for the name "mine"')

    def test_install_writes_under_its_own_file_name_whatever_the_manifest_says(self):
        import io
        import zipfile
        import hashlib
        data = io.BytesIO()
        with zipfile.ZipFile(data, 'w') as z:
            z.writestr('earthng/edits/kyiv_yard/edits.json', json.dumps(LAYER))
        data = data.getvalue()
        mods = Path(self.tmp.name) / 'game'
        outside = Path(self.tmp.name) / 'Startup' / 'evil.zip'
        revision = 'a' * 12
        for named in ('..\\..\\Startup\\evil.zip', '../../Startup/evil.zip', str(outside)):
            manifest = {'manifest': {'revision': revision, 'zip': {'file': named, 'size': len(data),
                                                                   'sha256': hashlib.sha256(data).hexdigest()}}}
            with mock.patch.object(hub_client, '_call', FakeHub([(200, manifest), (200, (data, {}))])):
                with self.assertRaisesRegex(ValueError, 'plain file name'):
                    hub_client.install('kyiv_yard', revision, mods)
        self.assertFalse(outside.exists())
        manifest['manifest']['zip']['file'] = 'anything.zip'
        with mock.patch.object(hub_client, '_call', FakeHub([(200, manifest), (200, (data, {}))])):
            got = hub_client.install('kyiv_yard', revision, mods)
        self.assertEqual(got, mods / 'mods' / 'earthng_edits_kyiv_yard.zip')
        self.assertEqual(sorted(p.name for p in (mods / 'mods').iterdir()), ['earthng_edits_kyiv_yard.zip'])

    def test_author_is_none_until_registered(self):
        self.assertIsNone(self.service().cmd_hub_author()['author'])
        Path(hub_client.key_file()).parent.mkdir(parents=True, exist_ok=True)
        Path(hub_client.key_file()).write_text(json.dumps({'alias': 'Ann', 'key': 'k' * 43, 'hub': 'x'}), encoding='utf-8')
        self.assertEqual(self.service().cmd_hub_author()['author'], {'alias': 'Ann'})


if __name__ == '__main__':
    unittest.main()
