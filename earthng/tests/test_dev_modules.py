"""earthng/dev/modules.py: every Lua file of the mod is classified for the developer's loop."""
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / 'dev'))
import modules  # noqa: E402

E2R = HERE.parent / 'mod/lua/ge/extensions/e2r'


class ManifestTests(unittest.TestCase):
    def test_every_file_has_an_entry_and_every_entry_a_file(self):
        files = {p.stem for p in E2R.glob('*.lua')}
        self.assertEqual(sorted(files - set(modules.MODULES)), [], 'classify the new module in earthng/dev/modules.py')
        self.assertEqual(sorted(set(modules.MODULES) - files), [], 'the module is gone: drop its entry')

    def test_a_worker_module_is_one_the_workers_can_reach(self):
        # what tileworker.lua requires, and what those require at file level or lazily
        reach, todo = set(), ['tileworker']
        while todo:
            name = todo.pop()
            if name in reach or not (E2R / f'{name}.lua').exists():
                continue
            reach.add(name)
            text = (E2R / f'{name}.lua').read_text(encoding='utf8')
            todo += re.findall(r"""['"]ge/extensions/e2r/(\w+)['"]""", text)
            # (houses.lua and kit.lua take their generated tables through a helper: data('house_lib'))
            todo += re.findall(r"""data\(['"](\w+)['"]\)""", text)
        marked = {name for name, spec in modules.MODULES.items() if spec['worker']}
        self.assertEqual(sorted(marked - reach), [], 'marked worker but tileworker.lua never reaches it')
        # (a module GE Lua alone runs may be named in a worker-side file's comment or guard: the
        # mark is what the workers reload, so only the direction above is held exactly)
        for name in ('generator', 'houses', 'kit', 'flora', 'shore', 'biome', 'tileshapes', 'cdae', 'bridge_codec'):
            self.assertIn(name, marked)

    def test_holders_and_recipes_name_real_things(self):
        for name, spec in modules.MODULES.items():
            for holder in spec.get('holders', []):
                self.assertIn(holder, modules.MODULES, name)
                self.assertNotEqual(modules.MODULES[holder]['tier'], modules.C, f'{name}: holder {holder} cannot be swapped')
            if spec['tier'] == modules.A:
                self.assertFalse(spec.get('carry') or spec.get('before') or spec.get('after'), f'{name}: a recipe makes it B')
            if spec['tier'] == modules.C:
                self.assertTrue(spec.get('note'), f'{name}: say what it holds')

    def test_the_plan_orders_data_before_its_holders_and_blocks_the_world(self):
        entries, blocked = modules.plan(['generator', 'house_lib', 'world'])
        names = [e['name'] for e in entries]
        self.assertEqual(names, ['house_lib', 'houses', 'generator'])
        self.assertTrue(entries[0]['data'])
        self.assertIn('after', entries[2])
        self.assertEqual(list(blocked), ['world'])
        entries, blocked = modules.plan(['kit', 'kit_cells', 'nothing_like_it'])
        self.assertEqual([e['name'] for e in entries], ['kit_cells', 'kit', 'houses'])
        self.assertIn('nothing_like_it', blocked)


if __name__ == '__main__':
    unittest.main()
