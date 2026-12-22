"""Where the files of earthng/ go (earthng/README.md): tests in tests/, measuring and preview tools in tools/."""
import ast
import re
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
TOOL = re.compile(r'(_census|_preview|_audit)$|^bench_(?!native$)')     # bench_native: static_bake builds with it


class LayoutTests(unittest.TestCase):
    def test_tests_and_tools_stay_out_of_the_shipped_modules(self):
        names = sorted(p.stem for p in HERE.glob('*.py'))
        self.assertEqual([n for n in names if n.startswith('test_') and n != 'test_world'], [], 'earthng/tests/')
        self.assertEqual([n for n in names if TOOL.search(n)], [], 'earthng/tools/')

    def test_no_shipped_module_imports_a_tool_or_a_test(self):
        inner = {p.stem for d in ('tools', 'tests') for p in (HERE / d).glob('*.py')}
        for p in sorted(HERE.glob('*.py')):
            for node in ast.walk(ast.parse(p.read_text(encoding='utf-8'))):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module or ''] if isinstance(node, ast.ImportFrom) else []
                self.assertFalse(inner & {n.split('.')[0] for n in names}, p.name)

    def test_a_name_is_used_once(self):
        # flat imports: the same name in two folders would be whichever the path finds first
        seen = {}
        for d in (HERE, HERE / 'tools', HERE / 'tests'):
            for p in d.glob('*.py'):
                if p.stem != '__init__':
                    self.assertNotIn(p.stem, seen, f'{p} and {seen.get(p.stem)}')
                    seen[p.stem] = p


if __name__ == '__main__':
    unittest.main()
