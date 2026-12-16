"""여러 로컬 GGUF 모델로 같은 장면을 써서 나란히 비교합니다 (2단계).

같은 llama.cpp 폴더, 같은 GPU 설정, 같은 장르별 시나리오로 모델마다 1화
분량(기본 6,000자, 공백 제외)을 쓰게 한 뒤, 원고를 .txt로 저장하고 숫자
지표를 report.txt에 모읍니다. 어느 모델의 글이 좋은지는 사람이 원고를
직접 읽고 정합니다. 지표는 판단을 돕는 참고값일 뿐입니다.

사용 예 (Windows PowerShell):

    python scripts\\compare_models.py `
        --runtime "D:\\ANF\\cuda-runtime" `
        --model "D:\\models\\A.gguf" --model "D:\\models\\B.gguf" `
        --out "D:\\ANF\\compare-001"

모델 파일은 내려받지 않습니다. 사용 권한을 확인한 GGUF를 직접 지정하세요.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BRIDGE = ROOT / 'packaging' / 'windows' / 'local_model_bridge.py'
DEFAULT_SCENARIOS = ROOT / 'benchmarks' / 'model_compare' / 'scenarios.json'
PROTOCOL = 'anf-local-scene-v1'
BRIDGE_TIMEOUT_SECONDS = 1800

sys.path.insert(0, str(ROOT / 'src'))
from ai_novel_factory.korean_draft_quality import screen_korean_draft  # noqa: E402
sys.path.insert(0, str(ROOT / 'packaging' / 'windows'))
import prose_craft  # noqa: E402

_QUOTE = re.compile(r'["“]([^"”]{1,400})["”]')


def nonspace(text: str) -> int:
    return sum(not ch.isspace() for ch in text)


def prose_metrics(text: str, target_chars: int) -> dict:
    """Numbers that help a human compare drafts; not a quality verdict."""
    screen = screen_korean_draft(text, target_chars=target_chars)
    dialogue = sum(nonspace(m) for m in _QUOTE.findall(text))
    paragraphs = [p for p in re.split(r'\n\s*\n|\n', text) if p.strip()]
    return {
        'nonspace_chars': screen.nonspace_chars,
        'target_reached': screen.nonspace_chars >= target_chars,
        'hangul_share': round(screen.hangul_share, 3),
        'repeated_sentence_share': round(screen.repeated_sentence_share, 3),
        'repeated_chunk_share': round(screen.repeated_chunk_share, 3),
        'dialogue_share': round(dialogue / max(1, screen.nonspace_chars), 3),
        'paragraphs': len(paragraphs),
        'sentences': screen.sentence_units,
        'format_gate_pass': screen.format_gate_pass,
        'craft_score': prose_craft.craft_score(text),
        'ai_tells_per_1000': prose_craft.craft_metrics(text)['ai_tells_per_1000'],
        'ai_tells': prose_craft.ai_tell_counts(text),
        'ending_hook': prose_craft.ending_hook_score(text),
    }


def build_request(scenario: dict, target_chars: int) -> dict:
    return {
        'protocol': PROTOCOL, 'task': 'scene_draft',
        'request': {
            'project_id': 'model-compare', 'episode_number': 1,
            'scene_number': 1,
            'novel_bible': scenario['novel_bible'],
            'scene_goal': scenario['scene_goal'],
            'scene_conflict': scenario['scene_conflict'],
            'scene_location': scenario['scene_location'],
            'characters': list(scenario['characters']),
            'style_bible': scenario.get('style_bible', ''),
            'target_chars': target_chars,
            'genre': scenario.get('genre', ''),
        },
    }


def bridge_command(bridge: Path, model: Path, runtime: Path | None,
                   gpu_layers: str, ctx_size: int, predict: int,
                   reasoning: str = 'off', craft: str = 'on',
                   candidates: int = 1, revise: str = 'off',
                   dry: str = 'on') -> list[str]:
    head = ([sys.executable, str(bridge)] if bridge.suffix.lower() == '.py'
            else [str(bridge)])
    args = ['--gguf', str(model)]
    if runtime is not None:
        args += ['--runtime', str(runtime)]
    args += ['--gpu-layers', gpu_layers, '--ctx-size', str(ctx_size),
             '--predict', str(predict), '--reasoning', reasoning,
             '--craft', craft, '--candidates', str(candidates),
             '--revise', revise, '--dry', dry]
    return head + args


def run_one(command: list[str], request: dict, runner=subprocess.run,
            clock=time.monotonic) -> dict:
    started = clock()
    try:
        proc = runner(
            command, input=json.dumps(request, ensure_ascii=False).encode('utf-8'),
            capture_output=True, timeout=BRIDGE_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        return {'ok': False, 'seconds': round(clock() - started, 1),
                'error': 'TIMEOUT'}
    seconds = round(clock() - started, 1)
    stderr = proc.stderr.decode('utf-8', 'replace').strip()
    if proc.returncode != 0:
        # The bridge prints only fixed category codes, never author text.
        return {'ok': False, 'seconds': seconds,
                'error': (stderr.splitlines() or ['EXIT_' + str(proc.returncode)])[-1][:200]}
    try:
        draft = json.loads(proc.stdout.decode('utf-8'))['draft']
    except (ValueError, KeyError, TypeError):
        return {'ok': False, 'seconds': seconds, 'error': 'BAD_BRIDGE_OUTPUT'}
    return {'ok': True, 'seconds': seconds, 'draft': draft}


def safe_name(value: str) -> str:
    cleaned = re.sub(r'[^0-9A-Za-z가-힣._-]+', '_', value).strip('._')
    return cleaned[:80] or 'model'


def format_report(rows: list[dict], settings: dict) -> str:
    lines = ['모델 비교 결과', '=' * 40, '']
    for key, value in settings.items():
        lines.append(f'{key}: {value}')
    lines += ['', '※ 숫자는 참고값입니다. 좋은 글인지는 원고 파일을 직접 읽고 판단하세요.',
              '※ 반복은 낮을수록, 흠 점수·후킹은 높을수록 좋음 (기계적 기준)', '']
    for row in rows:
        lines.append(f"[{row['model']}] {row['genre']} ({row['scenario']})")
        if not row['ok']:
            lines.append(f"  실패: {row['error']}  ({row['seconds']}초)")
        else:
            m = row['metrics']
            lines.append(f"  시간 {row['seconds']}초 / 공백 제외 {m['nonspace_chars']}자"
                         f" (목표 도달: {'예' if m['target_reached'] else '아니오'})")
            lines.append(f"  한글 비율 {m['hangul_share']} / 문장 반복 {m['repeated_sentence_share']}"
                         f" / 구간 반복 {m['repeated_chunk_share']}")
            lines.append(f"  대사 비율 {m['dialogue_share']} / 문단 {m['paragraphs']}"
                         f" / 문장 {m['sentences']} / 형식 검사 {'통과' if m['format_gate_pass'] else '불통과'}")
            tells = ', '.join(f'{k} {v}' for k, v in sorted(m['ai_tells'].items())) or '없음'
            lines.append(f"  흠 점수 {m['craft_score']}/100 / AI 말투 {m['ai_tells_per_1000']}개/천자 ({tells})"
                         f" / 회차 끝 후킹 {m['ending_hook']}/10")
            lines.append(f"  원고: {row['file']}")
        lines.append('')
    return '\n'.join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='로컬 GGUF 모델 비교 집필')
    parser.add_argument('--model', action='append', required=True,
                        help='비교할 GGUF 파일 (여러 번 지정)')
    parser.add_argument('--runtime', help='CUDA llama.cpp 폴더 (없으면 기본 CPU 런타임)')
    parser.add_argument('--out', required=True, help='결과 저장 폴더')
    parser.add_argument('--bridge', default=str(DEFAULT_BRIDGE),
                        help='local_model_bridge.py 또는 ANF_Local_Model.exe')
    parser.add_argument('--scenarios', default=str(DEFAULT_SCENARIOS))
    parser.add_argument('--only', action='append',
                        help='특정 시나리오 id만 실행 (예: murim)')
    parser.add_argument('--target-chars', type=int, default=None,
                        help='공백 제외 목표 글자 수 (기본: 시나리오 파일 값)')
    parser.add_argument('--gpu-layers', default='auto')
    parser.add_argument('--ctx-size', type=int, default=8192)
    parser.add_argument('--predict', type=int, default=1536)
    parser.add_argument('--reasoning', default='off', choices=('off', 'on', 'auto'),
                        help='생각(추론) 모드. 원고에 추론 과정이 섞이지 않게 기본 off')
    parser.add_argument('--craft', default='on', choices=('on', 'off'),
                        help='웹소설 문체·장르 규칙 (기본 on)')
    parser.add_argument('--candidates', type=int, default=1, choices=(1, 2, 3, 4),
                        help='첫 부분 후보 수 (기본 1: 모델 자체 실력 비교)')
    parser.add_argument('--revise', default='off', choices=('on', 'off'),
                        help='조각별 고쳐 쓰기 (기본 off: 모델 자체 실력 비교)')
    parser.add_argument('--dry', default='on', choices=('on', 'off'),
                        help='이어쓰기 반복 억제 샘플러 DRY (기본 on). 켜고 끈 결과를 비교해 보세요')
    ns = parser.parse_args(argv)

    data = json.loads(Path(ns.scenarios).read_text(encoding='utf-8'))
    target = ns.target_chars or int(data.get('target_chars', 6000))
    if not 1000 <= target <= 10000:
        parser.error('--target-chars 는 1000~10000 사이여야 합니다.')
    scenarios = [s for s in data['scenarios'] if not ns.only or s['id'] in ns.only]
    if not scenarios:
        parser.error('실행할 시나리오가 없습니다.')
    models = [Path(m) for m in ns.model]
    for model in models:
        if not model.is_file() or model.suffix.lower() != '.gguf':
            parser.error(f'GGUF 파일이 아닙니다: {model}')
    runtime = Path(ns.runtime) if ns.runtime else None
    out = Path(ns.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for model in models:
        command = bridge_command(Path(ns.bridge), model, runtime,
                                 ns.gpu_layers, ns.ctx_size, ns.predict,
                                 ns.reasoning, ns.craft, ns.candidates,
                                 ns.revise, ns.dry)
        for scenario in scenarios:
            print(f'[실행] {model.name} / {scenario["genre"]}', flush=True)
            result = run_one(command, build_request(scenario, target))
            row = {'model': model.name, 'scenario': scenario['id'],
                   'genre': scenario['genre'], 'ok': result['ok'],
                   'seconds': result['seconds'], 'error': result.get('error')}
            if result['ok']:
                name = f"{safe_name(model.stem)}__{scenario['id']}.txt"
                (out / name).write_text(result['draft'], encoding='utf-8')
                row['file'] = name
                row['metrics'] = prose_metrics(result['draft'], target)
            print(f"  -> {'성공' if row['ok'] else '실패 ' + str(row['error'])}"
                  f" ({row['seconds']}초)", flush=True)
            rows.append(row)

    settings = {'목표(공백 제외)': f'{target}자', 'runtime': runtime or '기본 CPU',
                'gpu-layers': ns.gpu_layers, 'ctx-size': ns.ctx_size,
                'predict': ns.predict, 'reasoning': ns.reasoning,
                'craft': ns.craft, 'candidates': ns.candidates,
                'revise': ns.revise, 'dry': ns.dry}
    (out / 'report.txt').write_text(format_report(rows, settings), encoding='utf-8')
    (out / 'report.json').write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'\n보고서: {out / "report.txt"}')
    return 0 if any(r['ok'] for r in rows) else 1


if __name__ == '__main__':
    raise SystemExit(main())
