"""자동 집필이 브리지에 "기획 호출인지", "회차 마지막 장면인지"를 알려 주는지.

기획(전체 줄거리·회차 플롯)에는 웹소설 문체 규칙이 붙지 않아야 하고,
회차 끝 후킹 강화는 마지막 장면에만 적용되어야 합니다.
가짜 모델 결과만 씁니다. 실제 모델·사용자 원고는 쓰지 않습니다.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai_novel_factory.auto_novel_run import run_auto_novel
from ai_novel_factory.database.episodes import EpisodeStore
from ai_novel_factory.local_models import (
    LocalExecutableProvider, LocalModelError, SceneDraftRequest, SceneDraftResult,
    _message, validate_request)

SENTENCES = [
    '하윤은 등불을 높이 들고 젖은 골목으로 걸음을 옮겼다.',
    '"누가 거기 있어?" 그녀의 목소리가 담장에 부딪혀 돌아왔다.',
    '대답 대신 오래된 종이 한 번 울렸다.',
    '하윤은 품속의 지도를 꺼내 표시된 우물 자리를 손끝으로 짚었다.',
    '우물 뚜껑 아래에서 희미한 푸른빛이 새어 나왔다.',
    '"이번엔 놓치지 않아." 하윤이 이를 악물고 뚜껑을 밀어냈다.',
]


class CallPurposeTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'purpose.sqlite'
        with EpisodeStore(self.path) as store:
            self.project_id = store.create_project('등불 마을').project_id
            for key, value in (('genre', '판타지'), ('subject', '등불 마을의 비밀'),
                               ('mood', '긴장감'), ('target_episodes', '30')):
                store.save_rule(self.project_id, key, value)
        self.provider = object.__new__(LocalExecutableProvider)

    def test_plan_calls_and_last_scene_are_marked(self):
        requests = []
        counter = iter(range(10_000))

        def fake(request, _provider):
            requests.append(request)
            n = next(counter)
            text = '\n\n'.join(SENTENCES[(n + i) % len(SENTENCES)] + f' ({n}-{i})'
                               for i in range(len(SENTENCES)))
            return SceneDraftResult(request.project_id, request.episode_number,
                                    request.scene_number, text, 'local-executable-v1')

        with patch('ai_novel_factory.auto_novel_run.draft_scene', side_effect=fake):
            run_auto_novel(self.path, self.project_id, self.provider,
                           through_episode=1, target_chars=600,
                           scenes_per_episode=2)
        plans = [r for r in requests if r.purpose == 'plan']
        prose = [r for r in requests if r.purpose != 'plan']
        # Whole-story synopsis + episode plot are planning calls.
        self.assertGreaterEqual(len(plans), 2)
        self.assertTrue(all(r.episode_end is None for r in plans))
        self.assertTrue(prose)
        first_scene = [r for r in prose if r.scene_number == 1]
        last_scene = [r for r in prose if r.scene_number == 2]
        self.assertTrue(first_scene and last_scene)
        self.assertTrue(all(r.episode_end is False for r in first_scene))
        self.assertTrue(all(r.episode_end is True for r in last_scene))
        self.assertTrue(all(r.genre == '판타지' for r in requests))


class RequestFieldTests(unittest.TestCase):
    def _request(self, **extra):
        return SceneDraftRequest('p', 1, 1, '설정', '목표', '갈등', '장소', ('인물',),
                                 **extra)

    def test_message_carries_fields_only_when_set(self):
        plain = _message(self._request())['request']
        self.assertNotIn('purpose', plain)
        self.assertNotIn('episode_end', plain)
        marked = _message(self._request(purpose='plan', episode_end=False))['request']
        self.assertEqual(marked['purpose'], 'plan')
        self.assertIs(marked['episode_end'], False)

    def test_invalid_values_rejected(self):
        for extra in ({'purpose': 'poem'}, {'episode_end': 'yes'}):
            with self.subTest(extra=extra):
                with self.assertRaises(LocalModelError):
                    validate_request(self._request(**extra))


if __name__ == '__main__':
    unittest.main()
