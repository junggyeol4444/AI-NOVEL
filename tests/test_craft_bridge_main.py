"""--craft on 으로 브리지 main()을 끝까지 돌려, 단계별 시스템 지시가 실제
llama.cpp 명령줄에 들어가는지 확인합니다 (가짜 llama, 실제 모델 아님).
"""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'packaging' / 'windows'))
import prose_craft as pc  # noqa: E402

spec = importlib.util.spec_from_file_location(
    'anf_test_craft_main', ROOT / 'packaging' / 'windows' / 'local_model_bridge.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

PLACES = ['낡은 계단', '좁은 복도', '부엌 뒷문', '마구간', '빗물 고인 마당',
          '지붕 위', '술독 창고', '대들보 아래', '객잔 정문', '우물가',
          '장작 더미', '뒷골목', '등불 아래', '창고 문턱', '다락방']


def _arg(command, flag):
    return command[command.index(flag) + 1]


class CraftMainFlowTests(unittest.TestCase):
    @staticmethod
    def _fixture(_self, root: Path):
        runtime = root / 'cuda-runtime'
        runtime.mkdir()
        (runtime / 'llama-cli.exe').write_bytes(b'MZ')
        (runtime / 'llama-completion.exe').write_bytes(b'MZ')
        model = root / 'my-14b-q4.gguf'
        with model.open('wb') as writer:
            writer.write(b'GGUF' + (3).to_bytes(4, 'little')
                         + (200).to_bytes(8, 'little')
                         + (40).to_bytes(8, 'little'))
            writer.truncate(8_000_000)
        return runtime, model

    def test_rules_reach_each_stage(self):
        payload = {
            'protocol': bridge.MODEL_PROTO, 'task': 'scene_draft',
            'request': {
                'project_id': 'craft-main', 'episode_number': 1,
                'scene_number': 1,
                'novel_bible': '몰락한 청운검문의 마지막 제자 진하운의 이야기.',
                'scene_goal': '진하운이 객잔에서 백학문 제자와 맞선다',
                'scene_conflict': '정체를 숨겨야 한다',
                'scene_location': '낙양 외곽 객잔',
                'characters': ['진하운', '위무진'],
                'style_bible': '',
                'target_chars': 1000,
                'genre': '무협'}}
        calls = []
        counter = iter(range(1, 1000))

        def fake_native(command, **_kwargs):
            calls.append(list(command))
            system = _arg(command, '--system-prompt')
            n = next(counter)
            if pc.ENDING_RULE in system:
                prose = ('문이 벌컥 열렸다.\n\n'
                         '"찾았다, 청운검문의 마지막 제자."')
            else:
                place = PLACES[n % len(PLACES)]
                prose = (f'진하운은 {place} 쪽으로 몸을 낮췄다. 위무진의 검끝이 {n}치 앞에서 멈췄다.\n\n'
                         f'"{place}에서 끝장을 보자." 위무진이 이를 갈았다.\n\n'
                         f'진하운은 대답 대신 숨을 골랐다. 빗소리가 {n}번 처마를 때렸다.\n\n'
                         '그날 밤 진하운은 조용히 잠이 들었다.')
            return subprocess.CompletedProcess(command, 0, prose, '')

        with TemporaryDirectory() as tmp:
            runtime, model = self._fixture(None, Path(tmp))
            source = SimpleNamespace(buffer=io.BytesIO(
                json.dumps(payload, ensure_ascii=False).encode('utf-8')))
            target = SimpleNamespace(buffer=io.BytesIO())
            with patch.object(bridge.subprocess, 'run', side_effect=fake_native), \
                    patch.object(sys, 'stdin', source), patch.object(sys, 'stdout', target):
                result = bridge.main([
                    '--gguf', str(model), '--runtime', str(runtime),
                    '--gpu-layers', 'auto', '--ctx-size', '8192',
                    '--predict', '1536', '--reasoning', 'off',
                    '--craft', 'on', '--candidates', '1', '--revise', 'off'])
            self.assertEqual(result, 0)
            draft = json.loads(target.buffer.getvalue().decode('utf-8'))['draft']

        systems = [_arg(c, '--system-prompt') for c in calls]
        first = systems[0]
        # 1) First call: web-novel rules, genre style, scene length.
        self.assertIn(pc.WEBNOVEL_RULES, first)
        self.assertIn('무협 문체', first)
        self.assertIn('공백 제외 약 1000자', first)
        self.assertNotIn(pc.CONTINUATION_RULE, first)
        # GPU options reach llama.cpp.
        self.assertEqual(_arg(calls[0], '--n-gpu-layers'), 'auto')
        self.assertEqual(_arg(calls[0], '--reasoning'), 'off')
        # DRY repetition sampler: continuations and ending only, never the
        # first draft (it must reuse the setting's names and phrases).
        self.assertNotIn('--dry-multiplier', calls[0])
        dry_value = dict(zip(pc.DRY_SAMPLING[::2], pc.DRY_SAMPLING[1::2]))['--dry-multiplier']
        for command, system in zip(calls[1:], systems[1:]):
            if pc.CONTINUATION_RULE in system:
                self.assertEqual(_arg(command, '--dry-multiplier'), dry_value)
        self.assertEqual(Path(calls[0][0]).parent, runtime)
        # 2) Continuations carry the continue-right-here rule.
        continuations = [s for s in systems[1:] if pc.CONTINUATION_RULE in s
                         and pc.ENDING_RULE not in s]
        self.assertGreaterEqual(len(continuations), 1)
        # 3) A weak ending ("잠이 들었다") triggers the ending rule once or more.
        self.assertTrue(any(pc.ENDING_RULE in s for s in systems))
        # Result: long enough, ends on the stronger hook, no unfinished tail.
        self.assertGreaterEqual(pc.nonspace(draft), 900)
        self.assertTrue(draft.rstrip().endswith('마지막 제자."'))

    def test_craft_off_keeps_old_system_prompt(self):
        payload = {
            'protocol': bridge.MODEL_PROTO, 'task': 'scene_draft',
            'request': {
                'project_id': 'plain', 'episode_number': 1, 'scene_number': 1,
                'novel_bible': '가상 도서관의 기록', 'scene_goal': '열쇠를 찾는다',
                'scene_conflict': '열쇠가 사라졌다', 'scene_location': '서고',
                'characters': ['사서'], 'style_bible': ''}}
        calls = []

        def fake_native(command, **_kwargs):
            calls.append(list(command))
            return subprocess.CompletedProcess(
                command, 0, '사서는 서고 맨 안쪽 서가를 하나씩 더듬었다. ' * 6, '')

        with TemporaryDirectory() as tmp:
            runtime, model = self._fixture(None, Path(tmp))
            source = SimpleNamespace(buffer=io.BytesIO(
                json.dumps(payload, ensure_ascii=False).encode('utf-8')))
            target = SimpleNamespace(buffer=io.BytesIO())
            with patch.object(bridge.subprocess, 'run', side_effect=fake_native), \
                    patch.object(sys, 'stdin', source), patch.object(sys, 'stdout', target):
                self.assertEqual(bridge.main(['--gguf', str(model), '--runtime', str(runtime)]), 0)
        system = _arg(calls[0], '--system-prompt')
        self.assertNotIn(pc.WEBNOVEL_RULES, system)
        self.assertNotIn(pc.CONTINUATION_RULE, system)
        self.assertNotIn('--n-gpu-layers', calls[0])
        self.assertNotIn('--dry-multiplier', calls[0])


class CraftCallKindTests(unittest.TestCase):
    """기획 호출과 회차 중간 장면에서 craft 단계가 맞게 꺼지는지."""

    def _run(self, extra_request, root):
        runtime, model = CraftMainFlowTests._fixture(None, root)
        payload = {
            'protocol': bridge.MODEL_PROTO, 'task': 'scene_draft',
            'request': {
                'project_id': 'kind', 'episode_number': 1, 'scene_number': 1,
                'novel_bible': '등불 마을의 비밀', 'scene_goal': '우물을 조사한다',
                'scene_conflict': '마을 사람들이 막는다', 'scene_location': '우물가',
                'characters': ['하윤'], 'style_bible': '', 'genre': '판타지',
                **extra_request}}
        calls = []
        counter = iter(range(1, 1000))

        def fake_native(command, **_kwargs):
            calls.append(list(command))
            n = next(counter)
            place = PLACES[n % len(PLACES)]
            prose = (f'하윤은 {place}에서 등불을 들어 올렸다. 그림자가 {n}번 흔들렸다.\n\n'
                     f'"{place}까지 따라오지 마." 하윤이 낮게 말했다.\n\n'
                     '그날 밤 하윤은 조용히 잠이 들었다.')
            return subprocess.CompletedProcess(command, 0, prose, '')

        source = SimpleNamespace(buffer=io.BytesIO(
            json.dumps(payload, ensure_ascii=False).encode('utf-8')))
        target = SimpleNamespace(buffer=io.BytesIO())
        with patch.object(bridge.subprocess, 'run', side_effect=fake_native), \
                patch.object(sys, 'stdin', source), patch.object(sys, 'stdout', target):
            code = bridge.main(['--gguf', str(model), '--runtime', str(runtime),
                                '--ctx-size', '8192', '--craft', 'on',
                                '--candidates', '2', '--revise', 'on'])
        return code, [_arg(c, '--system-prompt') for c in calls]

    def test_plan_call_gets_no_prose_craft(self):
        with TemporaryDirectory() as tmp:
            code, systems = self._run({'purpose': 'plan'}, Path(tmp))
        self.assertEqual(code, 0)
        self.assertEqual(len(systems), 1)          # no extra candidates / revision / ending
        self.assertNotIn(pc.WEBNOVEL_RULES, systems[0])
        self.assertNotIn(pc.REVISION_SYSTEM, systems[0])

    def test_middle_scene_keeps_going_without_ending_rewrite(self):
        with TemporaryDirectory() as tmp:
            code, systems = self._run({'episode_end': False, 'target_chars': 1000},
                                      Path(tmp))
        self.assertEqual(code, 0)
        self.assertIn(pc.SCENE_CONTINUES_HINT, systems[0])
        self.assertNotIn(pc.EPISODE_END_HINT, systems[0])
        self.assertFalse(any(pc.ENDING_RULE in s for s in systems))

    def test_last_scene_gets_end_hint(self):
        with TemporaryDirectory() as tmp:
            code, systems = self._run({'episode_end': True, 'target_chars': 1000},
                                      Path(tmp))
        self.assertEqual(code, 0)
        self.assertIn(pc.EPISODE_END_HINT, systems[0])
        self.assertTrue(any(pc.ENDING_RULE in s for s in systems))

    def test_bad_kind_values_rejected(self):
        for extra in ({'purpose': 'poem'}, {'episode_end': 'yes'}):
            with self.subTest(extra=extra), TemporaryDirectory() as tmp:
                code, systems = self._run(extra, Path(tmp))
                self.assertNotEqual(code, 0)
                self.assertEqual(systems, [])


class CraftResampleTests(unittest.TestCase):
    def test_self_repeating_first_draft_is_resampled(self):
        payload = {
            'protocol': bridge.MODEL_PROTO, 'task': 'scene_draft',
            'request': {
                'project_id': 'loop', 'episode_number': 1, 'scene_number': 1,
                'novel_bible': '등불 마을', 'scene_goal': '우물을 조사한다',
                'scene_conflict': '막는 사람들', 'scene_location': '우물가',
                'characters': ['하윤'], 'style_bible': ''}}
        loop_text = '\n\n'.join(['하윤은 우물가에서 오래도록 서성이며 생각에 잠겼다. 그녀는 다시 고개를 들었다.'] * 2
                                + ['하윤은 다른 길을 찾으려 애썼지만 결국 우물가로 돌아왔다. 그녀는 다시 고개를 들었다.'] * 2)
        good = ('하윤은 우물 뚜껑에 손을 얹었다.\n\n'
                '"누가 이걸 잠가 놨지?"\n\n'
                '등 뒤에서 마을 촌장이 헛기침을 했다. 하윤은 돌아보지 않았다.')
        outputs = iter([loop_text, good])
        calls = []

        def fake_native(command, **_kwargs):
            calls.append(command)
            return subprocess.CompletedProcess(command, 0, next(outputs), '')

        with TemporaryDirectory() as tmp:
            runtime, model = CraftMainFlowTests._fixture(None, Path(tmp))
            source = SimpleNamespace(buffer=io.BytesIO(
                json.dumps(payload, ensure_ascii=False).encode('utf-8')))
            target = SimpleNamespace(buffer=io.BytesIO())
            with patch.object(bridge.subprocess, 'run', side_effect=fake_native), \
                    patch.object(sys, 'stdin', source), patch.object(sys, 'stdout', target):
                code = bridge.main(['--gguf', str(model), '--runtime', str(runtime),
                                    '--craft', 'on'])
            draft = json.loads(target.buffer.getvalue().decode('utf-8'))['draft']
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 2)
        self.assertEqual(draft, good)


class DryOffTests(unittest.TestCase):
    def test_dry_off_removes_sampler_from_continuations(self):
        payload = {
            'protocol': bridge.MODEL_PROTO, 'task': 'scene_draft',
            'request': {
                'project_id': 'dryoff', 'episode_number': 1, 'scene_number': 1,
                'novel_bible': '청운검문', 'scene_goal': '객잔에서 맞선다',
                'scene_conflict': '정체를 숨긴다', 'scene_location': '객잔',
                'characters': ['진하운'], 'style_bible': '', 'target_chars': 1000}}
        calls = []
        counter = iter(range(1, 1000))

        def fake_native(command, **_kwargs):
            calls.append(list(command))
            n = next(counter)
            place = PLACES[n % len(PLACES)]
            return subprocess.CompletedProcess(command, 0, (
                f'진하운은 {place}에서 {n}번째로 검을 고쳐 쥐었다. 바람이 {n}번 처마를 흔들었다.\n\n'
                f'"{n}번째 경고다, {place}에서 기다려라." 진하운이 낮게 말했다.\n\n'
                f'객잔 안의 등불 {n}개가 한꺼번에 흔들렸다.'), '')

        with TemporaryDirectory() as tmp:
            runtime, model = CraftMainFlowTests._fixture(None, Path(tmp))
            source = SimpleNamespace(buffer=io.BytesIO(
                json.dumps(payload, ensure_ascii=False).encode('utf-8')))
            target = SimpleNamespace(buffer=io.BytesIO())
            with patch.object(bridge.subprocess, 'run', side_effect=fake_native), \
                    patch.object(sys, 'stdin', source), patch.object(sys, 'stdout', target):
                code = bridge.main(['--gguf', str(model), '--runtime', str(runtime),
                                    '--craft', 'on', '--dry', 'off'])
        self.assertEqual(code, 0)
        self.assertGreater(len(calls), 1)
        self.assertTrue(all('--dry-multiplier' not in c for c in calls))


class CraftRuleTextTests(unittest.TestCase):
    def test_length_rule(self):
        self.assertIn('6000자', pc.length_rule(6000))
        self.assertEqual(pc.length_rule(None), '')
        self.assertEqual(pc.length_rule(50), '')

    def test_revision_system_keeps_genre(self):
        self.assertIn('로맨스판타지 문체', pc.revision_system('로판'))
        self.assertEqual(pc.revision_system(None), pc.REVISION_SYSTEM)

    def test_continuation_tail_length(self):
        seen = []

        def invoke(prompt, timeout):
            seen.append(prompt)
            raise ValueError('model process failed')
        draft = '가' * 3000
        bridge.continue_korean_scene(draft, original_prompt='문맥', target_chars=5000,
                                     invoke=invoke, deadline=1000,
                                     clock=lambda: 0, tail_chars=1500)
        self.assertTrue(seen[0].endswith('가' * 1500 + '\n\n'))
        seen.clear()
        bridge.continue_korean_scene(draft, original_prompt='문맥', target_chars=5000,
                                     invoke=invoke, deadline=1000, clock=lambda: 0)
        self.assertIn('가' * 480 + '\n\n', seen[0])
        self.assertNotIn('가' * 481, seen[0])


if __name__ == '__main__':
    unittest.main()
