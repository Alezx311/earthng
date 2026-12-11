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

    def test_author_is_none_until_registered(self):
        self.assertIsNone(self.service().cmd_hub_author()['author'])
        Path(hub_client.key_file()).parent.mkdir(parents=True, exist_ok=True)
        Path(hub_client.key_file()).write_text(json.dumps({'alias': 'Ann', 'key': 'k' * 43, 'hub': 'x'}), encoding='utf-8')
        self.assertEqual(self.service().cmd_hub_author()['author'], {'alias': 'Ann'})


if __name__ == '__main__':
    unittest.main()
