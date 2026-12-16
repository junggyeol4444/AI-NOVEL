"""3단계 필력 보조(prose_craft)와 브리지의 후보 선택·고쳐 쓰기·결말 강화.

실제 모델 없이, 가짜 invoke 함수로 "받아들일지/버릴지" 규칙만 확인합니다.
문학적 품질을 증명하지 않습니다.
"""
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'packaging' / 'windows'))
import prose_craft as pc  # noqa: E402

spec = importlib.util.spec_from_file_location(
    'anf_test_craft_bridge', ROOT / 'packaging' / 'windows' / 'local_model_bridge.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

CLEAN = (
    '진하운은 검집을 쥔 손에 힘을 줬다.\n\n'
    '"객잔에서 칼을 뽑을 생각인가?"\n\n'
    '위무진이 웃었다. 뒤에 선 제자 둘이 슬금슬금 퍼졌다.\n\n'
    '소연이 탁자 아래로 몸을 숨겼다.\n\n'
    '"뽑을지 말지는 네가 정해라."\n\n'
    '진하운의 목소리는 낮았다. 창밖에서 빗소리가 굵어졌다.\n\n'
    '위무진의 검이 먼저 움직였다.\n\n'
    '"그 초식, 어디서 배웠느냐?"'
)
AI_LIKE = (
    '그는 형언할 수 없는 감정을 느꼈다. 마치 폭풍 전야처럼 고요한 분위기였다. '
    '그리고 그는 검에 대해 생각했다. 그리고 그는 운명을 통해 무언가를 깨달았다. '
    '그것은 시작에 불과했다. 앞으로 어떤 일이 펼쳐질지 아무도 몰랐다. '
    '그는 하늘을 바라보았다. 그는 숨을 내쉬었다. 그는 다시 걸었다.'
)


class GenreTests(unittest.TestCase):
    def test_resolve_aliases(self):
        self.assertEqual(pc.resolve_genre('무협'), 'murim')
        self.assertEqual(pc.resolve_genre('현판(회귀)'), 'hyunpan')
        self.assertEqual(pc.resolve_genre('로맨스판타지'), 'rofan')
        self.assertEqual(pc.resolve_genre('rofan'), 'rofan')
        self.assertEqual(pc.resolve_genre('현대판타지'), 'hyunpan')
        self.assertEqual(pc.resolve_genre('정통판타지'), 'fantasy')
        self.assertEqual(pc.resolve_genre('현대로맨스'), 'romance')
        self.assertIsNone(pc.resolve_genre('요리'))
        self.assertIsNone(pc.resolve_genre(None))

    def test_system_prompt_adds_rules_and_genre(self):
        prompt = pc.craft_system_prompt('기본 지시.', '무협')
        self.assertIn('기본 지시.', prompt)
        self.assertIn(pc.WEBNOVEL_RULES, prompt)
        self.assertIn('무협 문체', prompt)
        self.assertNotIn('무협 문체', pc.craft_system_prompt('기본.', None))


class MetricTests(unittest.TestCase):
    def test_ai_tells_found(self):
        tells = pc.ai_tell_counts(AI_LIKE)
        for kind in ('상투 감정', '번역투', '요약·해설 결말', '막연한 표현'):
            self.assertIn(kind, tells)
        self.assertEqual(pc.ai_tell_counts(CLEAN), {})

    def test_clean_webnovel_scores_higher(self):
        self.assertGreater(pc.craft_score(CLEAN), pc.craft_score(AI_LIKE) + 15)

    def test_long_paragraph_penalised(self):
        one_block = CLEAN.replace('\n\n', ' ')
        self.assertLess(pc.craft_score(one_block), pc.craft_score(CLEAN))

    def test_ending_hook(self):
        self.assertGreaterEqual(pc.ending_hook_score(CLEAN), 7)
        weak = CLEAN + '\n\n그날 밤 진하운은 조용히 잠이 들었다. 그것은 시작에 불과했다.'
        self.assertLess(pc.ending_hook_score(weak), 5)


class OutputCleanupTests(unittest.TestCase):
    """Patterns seen in a real Qwen2.5-1.5B Korean run (2026-12-15)."""

    def test_clean_generated_drops_headings_and_markdown(self):
        raw = '제목: 취선루의 초식\n\n# 1화\n\n**진하운은** 검을 쥐었다.\n\n"물러서라."'
        self.assertEqual(pc.clean_generated(raw), '진하운은 검을 쥐었다.\n\n"물러서라."')

    def test_script_format_detected_and_penalised(self):
        script = ('**진하운:** 왜 저녁까지 기다려야 해?\n\n'
                  '**위무진:** 백학문의 초식은 강하다.\n\n'
                  '소연: 그만들 하세요.')
        self.assertEqual(pc.script_line_count(script), 3)
        self.assertEqual(pc.script_line_count(CLEAN), 0)
        self.assertLess(pc.craft_score(script), pc.craft_score(CLEAN) - 15)

    def test_trim_incomplete_tail(self):
        self.assertEqual(pc.trim_incomplete_tail('검을 뽑았다. "저는 백학문 삼'),
                         '검을 뽑았다.')
        self.assertEqual(pc.trim_incomplete_tail('"물러서라."'), '"물러서라."')
        self.assertEqual(pc.trim_incomplete_tail('끝맺음 없는 조각'), '끝맺음 없는 조각')

    def test_repetition_loop(self):
        earlier = ('"그럼 네가 왜 이렇게 상대를 괴롭히는 걸까?"\n\n'
                   '"저의 목적은 검문의 모든 것을 알리는 것입니다."')
        loop = ('"그럼 네가 왜 이렇게 상대를 괴롭히는 걸까?"\n\n'
                '"저의 목적은 검문의 모든 것을 알리는 것입니다."\n\n'
                '진하운이 고개를 저었다.')
        self.assertTrue(pc.is_repetition_loop(loop, earlier))
        self.assertFalse(pc.is_repetition_loop('문이 벌컥 열렸다. 낯선 노인이 들어섰다.', earlier))


class RepeatAndLatinTests(unittest.TestCase):
    """2026-12-16 실제 Qwen2.5-1.5B 출력에서 본 패턴."""

    def test_drop_repeated_paragraphs(self):
        loop = ('진하운은 객잔에서 고군분투하며 자신의 정체를 숨겨야 했다.\n\n'
                '그런데 그의 심한 고민과 노력은 결국 위기를 불렀다. 그는 상황을 극복하려 애썼다.\n\n'
                '그러나 그의 심한 고민과 노력은 결국 위기를 불렀다. 그는 상황을 극복하려 애썼다.\n\n'
                '"네."\n\n"네."\n\n'
                '그 순간 문이 열렸다.')
        cleaned = pc.drop_repeated_paragraphs(loop)
        self.assertEqual(cleaned.count('극복하려 애썼다'), 1)
        self.assertEqual(cleaned.count('"네."'), 2)        # short lines untouched
        self.assertTrue(cleaned.endswith('그 순간 문이 열렸다.'))
        self.assertEqual(pc.drop_repeated_paragraphs(CLEAN), CLEAN)

    def test_latin_words(self):
        self.assertEqual(pc.latin_word_count('"소연 sister, 이 객잔 주인의 딸이라서"'), 1)
        self.assertEqual(pc.latin_word_count('S급 헌터가 HP 회복 물약과 VIP 카드를 꺼냈다.'), 0)
        self.assertLess(pc.craft_score(CLEAN.replace('객잔에서', 'the inn에서')),
                        pc.craft_score(CLEAN))

    def test_dry_flags_shape(self):
        flags = dict(zip(pc.DRY_SAMPLING[::2], pc.DRY_SAMPLING[1::2]))
        self.assertGreater(float(flags['--dry-multiplier']), 0)
        # llama-completion b11669 rejects "-1" as a value; must be a count.
        self.assertTrue(flags['--dry-penalty-last-n'].isdecimal())


class RevisionRuleTests(unittest.TestCase):
    def test_accepts_better_same_length_keeping_names(self):
        original = AI_LIKE.replace('그는', '진하운은')
        better = CLEAN + '\n\n진하운은 숨을 골랐다.\n\n"다음."'
        # Make lengths comparable.
        while pc.nonspace(better) < pc.nonspace(original) * 0.95:
            better += '\n\n진하운은 한 걸음 물러섰다.'
        self.assertTrue(pc.accept_revision(original, better, names=['진하운']))

    def test_rejects_dropped_name_short_or_worse(self):
        original = CLEAN
        self.assertFalse(pc.accept_revision(original, CLEAN.replace('진하운', '그'),
                                            names=['진하운']))
        self.assertFalse(pc.accept_revision(original, CLEAN[:40], names=[]))
        self.assertFalse(pc.accept_revision(original, AI_LIKE + AI_LIKE, names=[]))

    def test_split_keeps_all_text(self):
        text = '\n\n'.join(['가나다라마바사아자차.' * 10] * 12)
        chunks = pc.split_for_revision(text, 300)
        self.assertGreater(len(chunks), 1)
        self.assertEqual(pc.nonspace(''.join(chunks)), pc.nonspace(text))


class BridgeCraftTests(unittest.TestCase):
    def test_parse_craft_options(self):
        options = bridge.parse_bridge_arguments(
            ['--gguf', 'x.gguf', '--craft', 'on', '--candidates', '3',
             '--revise', 'on'])
        self.assertEqual((options.craft, options.candidates, options.revise),
                         ('on', 3, 'on'))
        self.assertEqual(options.dry, 'on')                       # default
        self.assertEqual(bridge.parse_bridge_arguments(
            ['--gguf', 'x.gguf', '--dry', 'off']).dry, 'off')
        for bad in (['--candidates', '5'], ['--craft', 'yes'], ['--revise', '1'],
                    ['--dry', 'maybe']):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    bridge.parse_bridge_arguments(['--gguf', 'x.gguf', *bad])

    def test_pick_best_opening(self):
        outputs = iter([CLEAN])
        best = bridge.pick_best_opening(
            AI_LIKE, 'prompt', 1, lambda p, t: next(outputs),
            deadline=1000, clock=lambda: 0)
        self.assertEqual(best, CLEAN)
        kept = bridge.pick_best_opening(
            CLEAN, 'prompt', 1, lambda p, t: AI_LIKE, deadline=1000,
            clock=lambda: 0)
        self.assertEqual(kept, CLEAN)

    def test_pick_best_skips_when_time_short(self):
        calls = []
        bridge.pick_best_opening(AI_LIKE, 'p', 2,
                                 lambda p, t: calls.append(1) or CLEAN,
                                 deadline=100, clock=lambda: 0)
        self.assertEqual(calls, [])

    def test_revise_replaces_only_accepted_chunks(self):
        original = AI_LIKE.replace('그는', '진하운은')
        improved = CLEAN
        while pc.nonspace(improved) < pc.nonspace(original):
            improved += '\n\n진하운은 한 걸음 물러섰다.'
        seen = []

        def invoke(prompt, timeout, budget, system):
            seen.append(system)
            return '고친 원고:\n' + improved
        result = bridge.revise_manuscript(original, ['진하운'], invoke,
                                          deadline=1000, clock=lambda: 0,
                                          chunk_chars=5000)
        self.assertEqual(seen, [pc.REVISION_SYSTEM])
        self.assertNotIn('고친 원고', result)
        self.assertGreater(pc.craft_score(result), pc.craft_score(original))

    def test_revise_never_drops_below_min_chars(self):
        original = AI_LIKE.replace('그는', '진하운은')
        result = bridge.revise_manuscript(
            original, [], lambda *a: CLEAN, deadline=1000, clock=lambda: 0,
            chunk_chars=5000, min_chars=pc.nonspace(original) + 1)
        self.assertEqual(result, original)

    def test_continuation_rejects_repetition_loop(self):
        start = CLEAN.replace('\n\n', '\n\n') + '\n\n' + ('진하운은 숨을 골랐다. ' * 3)
        loop_piece = CLEAN
        calls = []

        def invoke(prompt, timeout):
            calls.append(1)
            return loop_piece
        result = bridge.continue_korean_scene(
            start, original_prompt='문맥', target_chars=3000, invoke=invoke,
            deadline=1000, clock=lambda: 0,
            reject_addition=pc.is_repetition_loop)
        self.assertEqual(result, start)
        self.assertGreaterEqual(len(calls), 1)

    def test_strengthen_ending(self):
        weak = CLEAN + '\n\n그날 밤 진하운은 조용히 잠이 들었다. 그것은 시작에 불과했다.'
        strong_ending = '문이 벌컥 열렸다.\n\n"찾았다, 청운검문의 마지막 제자."'
        result = bridge.strengthen_ending(
            weak, '문맥', lambda p, t: strong_ending, deadline=1000,
            target=None, clock=lambda: 0)
        self.assertTrue(result.endswith('마지막 제자."'))
        self.assertGreater(pc.ending_hook_score(result), pc.ending_hook_score(weak))
        # Already strong ending: untouched, no model call.
        untouched = bridge.strengthen_ending(
            CLEAN, '문맥', lambda p, t: 1 / 0, deadline=1000, target=None,
            clock=lambda: 0)
        self.assertEqual(untouched, CLEAN)


if __name__ == '__main__':
    unittest.main()
