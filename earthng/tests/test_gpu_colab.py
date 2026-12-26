"""The Colab GPU queue in a Drive folder (earthng/gpu_colab): the PC side and the worker, without Colab."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'gpu_colab'))
import colab_worker  # noqa: E402
import submit  # noqa: E402


class GpuColabTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / 'EarthNG GPU'
        self.work = Path(self.tmp.name) / 'work'
        self.worker = colab_worker.Worker(self.root, work=self.work, name='test', say=lambda *a: None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_python_job_goes_from_inbox_to_done_with_its_out_folder(self):
        src = Path(self.tmp.name) / 'src'
        src.mkdir()
        (src / 'data.txt').write_text('7', encoding='utf-8')
        (src / 'job.py').write_text(
            'import sys, pathlib\nout = pathlib.Path(sys.argv[sys.argv.index("--out") + 1])\n'
            'n = int(open("src/data.txt").read()) * int(sys.argv[-1])\n'
            '(out / "answer.txt").write_text(str(n))\nprint("ok", n)\n', encoding='utf-8')
        job = submit.make_job(self.root, 'python', script=src / 'job.py', files=[src], args=['6'])
        self.assertEqual(submit.state_of(self.root, job['id']), 'inbox')
        self.worker.serve(once=True)
        self.assertEqual(submit.state_of(self.root, job['id']), 'done')
        done = self.root / 'done' / job['id']
        self.assertEqual((done / 'out' / 'answer.txt').read_text(), '42')
        self.assertIn('ok 42', (done / 'log.txt').read_text())
        self.assertFalse((self.root / 'running' / job['id']).exists())
        state, dst = submit.fetch(self.root, job['id'], Path(self.tmp.name) / 'back')
        self.assertEqual((dst / 'out' / 'answer.txt').read_text(), '42')

    def test_a_job_whose_files_are_still_syncing_waits(self):
        job = submit.make_job(self.root, 'probe', files=[])
        spec = self.root / 'inbox' / job['id'] / 'job.json'
        data = json.loads(spec.read_text())
        data['files'] = {'scene.blend': 1000}
        spec.write_text(json.dumps(data))
        self.assertEqual(self.worker.ready_jobs(), [])
        (self.root / 'inbox' / job['id'] / 'scene.blend').write_bytes(b'x' * 1000)
        self.assertEqual([j['id'] for j in self.worker.ready_jobs()], [job['id']])

    def test_a_failing_job_lands_in_failed_with_the_reason(self):
        src = Path(self.tmp.name) / 'bad.py'
        src.write_text('raise SystemExit(3)\n', encoding='utf-8')
        job = submit.make_job(self.root, 'python', script=src)
        self.worker.serve(once=True)
        self.assertEqual(submit.state_of(self.root, job['id']), 'failed')
        self.assertIn('exited with 3', (self.root / 'failed' / job['id'] / 'error.txt').read_text())

    def test_a_probe_without_a_gpu_still_reports_and_the_heartbeat_is_written(self):
        job = submit.make_job(self.root, 'probe')
        self.worker.serve(once=True)
        r = json.loads((self.root / 'done' / job['id'] / 'out' / 'result.json').read_text())
        self.assertIn('info', r)
        beat = json.loads((self.root / 'workers' / 'test.json').read_text())
        self.assertEqual(beat['state'], 'stopped')
        self.assertEqual(beat['done'], 1)
        self.assertEqual([w['worker'] for w in submit.workers(self.root)], ['test'])

    def test_the_notebook_carries_the_current_worker(self):
        import build_notebook
        nb = json.loads(build_notebook.build().read_text(encoding='utf-8'))
        sources = [''.join(c['source']) for c in nb['cells']]
        worker = (Path(build_notebook.HERE) / 'colab_worker.py').read_text(encoding='utf-8')
        self.assertIn('%%writefile /content/colab_worker.py\n' + worker.strip('\n'), sources)
        self.assertEqual(nb['metadata']['colab']['gpuType'], 'L4')


if __name__ == '__main__':
    unittest.main()
