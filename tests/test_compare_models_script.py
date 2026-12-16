"""scripts/compare_models.py: request/command building and report (no real model)."""
import importlib.util
import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'anf_compare_models', ROOT / 'scripts' / 'compare_models.py')
cm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cm)


class CompareModelsTests(unittest.TestCase):
    def test_scenarios_cover_several_genres_with_6000_target(self):
        data = json.loads(cm.DEFAULT_SCENARIOS.read_text(encoding='utf-8'))
        self.assertEqual(data['target_chars'], 6000)
        self.assertGreaterEqual(len({s['genre'] for s in data['scenarios']}), 3)
        for scenario in data['scenarios']:
            request = cm.build_request(scenario, 6000)['request']
            for key in ('novel_bible', 'scene_goal', 'scene_conflict',
                        'scene_location', 'characters'):
                self.assertTrue(request[key])
            self.assertEqual(request['target_chars'], 6000)
            self.assertEqual(request['genre'], scenario['genre'])

    def test_bridge_command_for_py_and_exe(self):
        py = cm.bridge_command(Path('b.py'), Path('m.gguf'), Path('/rt'),
                               'auto', 8192, 1536)
        self.assertEqual(py[1:3], ['b.py', '--gguf'])
        self.assertIn('--runtime', py)
        self.assertEqual(py[py.index('--reasoning') + 1], 'off')
        self.assertEqual(py[py.index('--craft') + 1], 'on')
        self.assertEqual(py[py.index('--revise') + 1], 'off')
        self.assertEqual(py[py.index('--dry') + 1], 'on')
        exe = cm.bridge_command(Path('ANF_Local_Model.exe'), Path('m.gguf'),
                                None, '0', 4096, 512)
        self.assertEqual(exe[:2], ['ANF_Local_Model.exe', '--gguf'])
        self.assertNotIn('--runtime', exe)

    def _fake(self, returncode, stdout=b'', stderr=b''):
        def runner(command, **kwargs):
            return subprocess.CompletedProcess(command, returncode, stdout, stderr)
        return runner

    def test_run_one_success_and_failure(self):
        ok = cm.run_one(['x'], {}, runner=self._fake(
            0, json.dumps({'draft': '본문'}).encode('utf-8')))
        self.assertTrue(ok['ok'])
        self.assertEqual(ok['draft'], '본문')
        bad = cm.run_one(['x'], {}, runner=self._fake(
            2, stderr=b'LOCAL_MODEL_GENERATION_FAILED;REASON=SHORT_DRAFT\n'))
        self.assertFalse(bad['ok'])
        self.assertIn('SHORT_DRAFT', bad['error'])

    def test_metrics_count_nonspace_and_dialogue(self):
        text = '진하운은 검을 뽑았다.\n\n"물러서라." 그가 말했다.'
        metrics = cm.prose_metrics(text, 1000)
        self.assertEqual(metrics['nonspace_chars'], cm.nonspace(text))
        self.assertFalse(metrics['target_reached'])
        self.assertGreater(metrics['dialogue_share'], 0)
        self.assertEqual(metrics['paragraphs'], 2)

    def test_report_lists_failures_and_files(self):
        rows = [
            {'model': 'A.gguf', 'scenario': 'murim', 'genre': '무협',
             'ok': False, 'seconds': 3.0, 'error': 'TIMEOUT'},
            {'model': 'B.gguf', 'scenario': 'murim', 'genre': '무협',
             'ok': True, 'seconds': 9.0, 'file': 'B__murim.txt',
             'metrics': cm.prose_metrics('가나다라마바사.' * 50, 1000)},
        ]
        report = cm.format_report(rows, {'gpu-layers': 'auto'})
        self.assertIn('실패: TIMEOUT', report)
        self.assertIn('B__murim.txt', report)
        self.assertIn('흠 점수', report)


if __name__ == '__main__':
    unittest.main()
