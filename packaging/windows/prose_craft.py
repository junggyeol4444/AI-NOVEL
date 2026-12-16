"""웹소설 필력 보조 — 3단계.

모델이 쓴 원고를 직접 고치지 않습니다. 이 모듈은
1) 모델에게 줄 웹소설 문체 규칙과 장르별 문체 규칙,
2) AI 말투·번역투·상투 표현·반복을 세는 검사기,
3) 여러 후보 중 고르거나 고쳐 쓴 문단을 받아들일지 판단하는 점수,
4) 고쳐 쓰기·회차 끝 다시 쓰기용 프롬프트
만 제공합니다. 실제 문장은 항상 로컬 모델이 씁니다.

점수는 "흠을 줄이는 방향"을 고르기 위한 기계적 기준이며 문학적 품질 보증이 아닙니다.
"""
from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# 1. 문체 규칙
# ---------------------------------------------------------------------------

WEBNOVEL_RULES = (
    '한국 웹소설 연재 문체로 씁니다. '
    '문단은 한두 문장으로 짧게 끊고, 대사는 따로 한 줄로 씁니다. '
    '설명이나 요약 대신 인물의 행동, 대사, 감각으로 보여 줍니다. '
    '번역투(~에 대해, ~을 통해, ~하는 것이었다)와 상투적인 감정 표현을 쓰지 않습니다. '
    '같은 단어와 같은 문장 끝맺음을 연달아 반복하지 않습니다. '
    '교훈, 해설, 다음 화 예고, 작가의 말을 쓰지 않습니다.'
)
# 장면이 회차의 끝인지에 따라 하나만 붙입니다 (None = 알 수 없음 → 회차 끝으로 봄).
EPISODE_END_HINT = '이 장면으로 이번 회차가 끝납니다. 마지막은 다음 화가 궁금해지는 순간에서 끊습니다.'
SCENE_CONTINUES_HINT = ('이 장면 뒤에 같은 회차의 다음 장면이 이어지므로, '
                        '회차를 마무리하거나 다음 화 예고처럼 끝내지 않습니다.')

# 장르 키 -> (표시 이름, 별칭, 문체 규칙)
GENRE_STYLES = {
    'murim': ('무협', ('무협', '무림', '정통무협', '신무협'),
              '무협 문체: 강호, 문파, 내공, 초식 같은 무협 용어를 자연스럽게 씁니다. '
              '하오체·하게체 같은 고풍스러운 말투와 존칭(사형, 사부, 대협)을 인물 관계에 맞게 씁니다. '
              '싸움 장면은 초식의 흐름과 몸의 감각을 짧은 문장으로 빠르게 묘사합니다.'),
    'hyunpan': ('현대판타지', ('현대판타지', '현판', '회귀', '헌터', '게이트', '각성', '귀환'),
                '현대판타지 문체: 현대 한국의 구체적인 장소와 생활감을 살립니다. '
                '상태창·메시지 창은 [ ] 안에 짧게 씁니다. '
                '주인공의 속마음은 냉정하고 짧게, 상황 판단은 빠르게 보여 줍니다.'),
    'fantasy': ('판타지', ('판타지', '정통판타지', '이세계', '게임판타지', '아카데미'),
                '판타지 문체: 세계관 설명을 한꺼번에 늘어놓지 않고 사건 속에서 조금씩 드러냅니다. '
                '마법·검술 묘사는 원리보다 결과와 감각 위주로 씁니다.'),
    'rofan': ('로맨스판타지', ('로맨스판타지', '로판', '빙의', '악녀', '황궁'),
              '로맨스판타지 문체: 귀족 사회의 격식 있는 말투(경, 영애, 전하)를 씁니다. '
              '두 인물 사이의 긴장은 시선, 거리, 말의 날카로움으로 보여 줍니다. '
              '주인공의 속마음은 재치 있게, 대사는 짧고 날카롭게 씁니다.'),
    'romance': ('현대로맨스', ('현대로맨스', '로맨스', '현로'),
                '현대로맨스 문체: 일상적인 대화의 리듬을 살립니다. '
                '감정은 직접 말하기보다 행동과 망설임으로 보여 줍니다.'),
    'thriller': ('스릴러·미스터리', ('스릴러', '미스터리', '추리', '공포'),
                 '스릴러 문체: 단서는 장면 안에 숨기고 바로 설명하지 않습니다. '
                 '짧은 문장으로 긴장을 쌓고, 문단 끝에 불안한 정보를 하나씩 남깁니다.'),
}


# 반복 억제 샘플러(llama.cpp DRY). 2026-12-16 Qwen2.5-1.5B(CPU) 같은 이어쓰기 요청
# 6회씩 비교: 끔 → 6회 중 5회 앞 내용 반복으로 거부, 켬 → 0회. (작은 실험, 큰 모델 미검증)
# 이어쓰기·회차 끝 다시 쓰기에만 씁니다. 첫 생성에 켰을 때 설정 문구("허름한 객잔")를
# 피하려다 한자가 섞인 출력이 나와 첫 생성·고쳐 쓰기에서는 끕니다.
# --dry-penalty-last-n 에 -1 을 주면 llama-completion b11669가 인수로 못 읽어 숫자를 씁니다.
DRY_SAMPLING = ('--dry-multiplier', '0.8', '--dry-base', '1.75',
                '--dry-allowed-length', '2', '--dry-penalty-last-n', '2048')

# 이어쓰기·회차 마무리용 시스템 지시.
# llama-completion은 모델의 채팅 템플릿으로 시스템/사용자 턴을 나눕니다
# (llama.cpp b11669 + Qwen2.5에서 --verbose-prompt로 확인). 이어쓰기에서
# 사용자 턴의 끝은 실제 원고 조각이므로, "이어서 쓰라"는 뜻은 시스템 턴에만 둡니다.
CONTINUATION_RULE = (
    '사용자 메시지의 맨 끝은 지금까지 쓴 원고의 마지막 부분입니다. '
    '그 바로 다음 문장부터 같은 시점과 문체로 이어지는 본문만 씁니다. '
    '이미 쓴 문장을 되풀이하거나, 제목·회차 번호·요약·설명을 붙이거나, 처음부터 다시 쓰지 않습니다.'
)
ENDING_RULE = (
    '이번에 이어 쓰는 부분으로 이 회차를 마무리합니다. '
    '장면의 목표를 이루거나 무너뜨리는 결정적인 순간까지 쓰고, '
    '독자가 다음 화를 바로 열고 싶어지는 대사나 사건에서 끊습니다. '
    '하루를 정리하거나 교훈·다짐·요약으로 끝내지 않습니다.'
)


def length_rule(target_chars: int | None) -> str:
    """장면 분량 안내. 첫 생성부터 충분히 전개하도록 시스템 턴에 넣습니다."""
    if not target_chars or not 300 <= target_chars <= 20000:
        return ''
    return (f'이번 장면은 공백 제외 약 {target_chars}자 분량입니다. '
            '서두르지 말고 행동, 대사, 반응을 하나씩 쌓아 장면을 충분히 전개합니다.')


def revision_system(genre) -> str:
    """고쳐 쓰기용 시스템 지시에도 같은 장르 문체를 유지합니다."""
    key = resolve_genre(genre) if genre else None
    if key is None:
        return REVISION_SYSTEM
    return REVISION_SYSTEM + ' ' + GENRE_STYLES[key][2]


def resolve_genre(value) -> str | None:
    """'무협', '현판(회귀)', 'rofan' 같은 입력을 장르 키로 바꿉니다."""
    if type(value) is not str or not value.strip():
        return None
    text = value.strip()
    if text in GENRE_STYLES:
        return text
    # 가장 긴 별칭이 이깁니다: "로맨스판타지"가 "판타지"·"로맨스"보다 우선.
    best_key, best_len = None, 0
    for key, (_label, aliases, _style) in GENRE_STYLES.items():
        for alias in aliases:
            if alias in text and len(alias) > best_len:
                best_key, best_len = key, len(alias)
    return best_key


def craft_system_prompt(base: str, genre: str | None,
                        episode_end: bool | None = None) -> str:
    parts = [base.rstrip(), WEBNOVEL_RULES,
             SCENE_CONTINUES_HINT if episode_end is False else EPISODE_END_HINT]
    key = resolve_genre(genre) if genre else None
    if key is not None:
        parts.append(GENRE_STYLES[key][2])
    return ' '.join(parts)


# ---------------------------------------------------------------------------
# 2. AI 말투·흠 검사
# ---------------------------------------------------------------------------

# 각 항목: (분류, 정규식). 웹소설 독자가 "AI 같다"고 느끼기 쉬운 표현들.
AI_TELL_PATTERNS = (
    ('번역투', r'에 대해(?:서)?\b|을 통해(?:서)?|를 통해(?:서)?|함에 있어|에 있어서|하는 것이었다|인 것이었다'),
    ('번역투', r'그것은 [^.!?\n]{0,30}(?:이었다|였다)\.'),
    ('상투 감정', r'형언할 수 없는|말로 표현할 수 없는|알 수 없는 감정|묘한 기분|가슴 한(?:켠|편)|심장이 (?:쿵|철렁)|소름이 돋'),
    ('상투 감정', r'마치 [^.!?\n]{1,40}(?:처럼|듯(?:한|이)?)'),
    ('막연한 표현', r'무언가가?|어떤 알 수 없는|왠지 모르게|뭔가 모를'),
    ('요약·해설 결말', r'시작에 불과했다|이렇게 [^.!?\n]{0,30}시작되었다|앞으로 (?:어떤|무슨) 일이|운명의 수레바퀴|새로운 (?:여정|모험)이 시작'),
    ('메타 표현', r'이 이야기는|독자(?:여러분|들)|다음 (?:장|화)에서|이번 (?:장면|회차)|작가의 말'),
)
_COMPILED_TELLS = tuple((kind, re.compile(pattern)) for kind, pattern in AI_TELL_PATTERNS)

_SENTENCE_SPLIT = re.compile(r'(?<=[.!?…])\s+|\n+')
_QUOTE = re.compile(r'["“]([^"”\n]{1,400})["”]')
_NON_LETTERS = re.compile(r'[^가-힣A-Za-z0-9]')


def nonspace(text: str) -> int:
    return sum(not ch.isspace() for ch in text)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r'\n\s*\n|\n', text) if p.strip()]


def ai_tell_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for kind, pattern in _COMPILED_TELLS:
        found = len(pattern.findall(text))
        if found:
            counts[kind] = counts.get(kind, 0) + found
    return counts


def _ending(sentence: str) -> str:
    core = sentence.rstrip('"”\'’ .!?…')
    return core[-2:] if len(core) >= 2 else core


def craft_metrics(text: str) -> dict:
    """원고의 흠을 숫자로 셉니다 (높을수록 나쁜 항목에는 _per_1000 / _share)."""
    size = max(1, nonspace(text))
    sents = sentences(text)
    paras = paragraphs(text)
    tells = ai_tell_counts(text)
    normalized = [_NON_LETTERS.sub('', s) for s in sents]
    long_units = [s for s in normalized if len(s) >= 12]
    repeated = 1 - len(set(long_units)) / max(1, len(long_units))
    endings = [_ending(s) for s in sents]
    # 같은 끝맺음(예: "었다")이 세 문장 이상 연속되는 구간 수
    same_run = 0
    run = 1
    for prev, cur in zip(endings, endings[1:]):
        run = run + 1 if cur and cur == prev else 1
        if run == 3:
            same_run += 1
    starts = [s[:3] for s in sents]
    conj_start = sum(s.startswith(('그리고', '하지만', '그러나', '그런데', '그래서'))
                     for s in starts)
    dialogue = sum(nonspace(m) for m in _QUOTE.findall(text))
    para_sizes = [nonspace(p) for p in paras] or [0]
    return {
        'nonspace_chars': nonspace(text),
        'script_lines': script_line_count(text),
        'latin_words': latin_word_count(text),
        'ai_tells': tells,
        'ai_tells_per_1000': round(sum(tells.values()) * 1000 / size, 2),
        'repeated_sentence_share': round(repeated, 3),
        'same_ending_runs': same_run,
        'conjunction_start_share': round(conj_start / max(1, len(sents)), 3),
        'dialogue_share': round(dialogue / size, 3),
        'avg_paragraph_chars': round(sum(para_sizes) / len(para_sizes), 1),
        'long_paragraphs': sum(1 for n in para_sizes if n > 220),
        'paragraphs': len(paras),
        'sentences': len(sents),
    }


def craft_score(text: str) -> float:
    """흠이 적을수록 높은 점수 (0~100). 후보 선택·고쳐 쓰기 수락용."""
    m = craft_metrics(text)
    score = 100.0
    score -= min(30.0, m['ai_tells_per_1000'] * 6.0)
    score -= min(25.0, m['repeated_sentence_share'] * 100.0)
    score -= min(10.0, m['same_ending_runs'] * 1.5)
    score -= min(8.0, max(0.0, m['conjunction_start_share'] - 0.12) * 60.0)
    # 웹소설은 짧은 문단 위주
    score -= min(12.0, max(0.0, m['avg_paragraph_chars'] - 90.0) / 10.0)
    score -= min(8.0, m['long_paragraphs'] * 1.0)
    # 대본 형식("이름: 대사")은 웹소설 원고가 아님
    score -= min(30.0, m['script_lines'] * 5.0)
    # 한국어 원고에 섞인 영어 단어
    score -= min(15.0, m['latin_words'] * 3.0)
    # 대사가 전혀 없거나 대사만 있는 원고 감점
    dialogue = m['dialogue_share']
    if dialogue < 0.08:
        score -= (0.08 - dialogue) * 100.0
    elif dialogue > 0.65:
        score -= (dialogue - 0.65) * 60.0
    return round(max(0.0, score), 2)


# ---------------------------------------------------------------------------
# 3. 회차 끝(후킹) 검사
# ---------------------------------------------------------------------------

_WEAK_ENDING = re.compile(
    r'시작에 불과했다|이렇게 [^.!?\n]{0,30}(?:시작되었다|끝났다|흘러갔다)'
    r'|앞으로 (?:어떤|무슨) 일이|하루가 (?:저물|끝나)|잠이 들었다|평화로운'
    r'|다짐했다\.?$|생각했다\.?$')


def ending_hook_score(text: str) -> float:
    """마지막 부분이 다음 화를 궁금하게 만드는지 대략 봅니다 (0~10)."""
    paras = paragraphs(text)
    if not paras:
        return 0.0
    tail = '\n'.join(paras[-2:])
    last = paras[-1]
    score = 5.0
    if _WEAK_ENDING.search(tail):
        score -= 4.0
    if re.search(r'["”]\s*$', last):
        score += 2.0          # 대사로 끊김
    if re.search(r'[?!…]["”]?\s*$|\.\.\.\s*$', last):
        score += 1.5          # 질문·놀람·말줄임
    if re.search(r'^\[.{1,80}\]$', last):
        score += 2.0          # 상태창·메시지로 끊김
    if nonspace(last) <= 40:
        score += 1.0          # 짧고 강한 마지막 줄
    if nonspace(last) > 200:
        score -= 2.0
    return max(0.0, min(10.0, score))


# ---------------------------------------------------------------------------
# 3-1. 모델 출력 정리 (실제 Qwen2.5-1.5B 출력에서 확인한 문제들)
#   - "제목: ..." / "# ..." 머리줄, **굵게** 마크다운
#   - "**이름:** 대사" 같은 대본 형식
#   - 출력 한도에 걸려 문장 중간에서 끊긴 끝부분
#   - 앞에서 한 대사·문장을 그대로 되풀이하는 이어쓰기
# 내용은 바꾸지 않고, 원고가 아닌 표식만 지우거나 덩어리째 거부합니다.
# ---------------------------------------------------------------------------

_HEADING_LINE = re.compile(r'^\s*(?:#{1,6}\s.*|(?:제목|소제목|챕터|chapter)\s*[:：].*)$',
                           re.I | re.M)
_MARKDOWN = re.compile(r'\*\*|__|^\s*[-*]\s+(?=\S)', re.M)
_SCRIPT_LINE = re.compile(r'^\s*[가-힣A-Za-z][가-힣A-Za-z ]{0,11}\s*[:：]\s*\S', re.M)


def clean_generated(text: str) -> str:
    """원고가 아닌 표식(머리줄, 마크다운)만 제거합니다."""
    cleaned = _HEADING_LINE.sub('', text)
    cleaned = _MARKDOWN.sub('', cleaned)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)
    return cleaned.strip()


def script_line_count(text: str) -> int:
    """'진하운: 대사' 처럼 대본 형식으로 쓴 줄 수."""
    return len(_SCRIPT_LINE.findall(text.replace('**', '')))


_SENTENCE_END = re.compile(r'[.!?…](?:["”』」’]+)?')


def _is_complete(text: str) -> bool:
    if text[-1] in '.!?…':
        return True
    if text[-1] in '”』」’':
        return True
    # ASCII 큰따옴표는 짝이 맞을 때만 닫는 따옴표로 봅니다.
    return text[-1] == '"' and text.count('"') % 2 == 0


def trim_incomplete_tail(text: str) -> str:
    """문장 중간에서 끊긴 마지막 조각을 잘라냅니다. 끝맺은 문장이 없으면 그대로."""
    stripped = text.rstrip()
    if not stripped or _is_complete(stripped):
        return stripped
    ends = list(_SENTENCE_END.finditer(stripped))
    if not ends:
        return stripped
    return stripped[:ends[-1].end()].rstrip()


def drop_repeated_paragraphs(text: str, threshold: float = 0.8) -> str:
    """앞 문단을 거의 그대로 되풀이한 문단(문장 80% 이상 중복)을 지웁니다.

    작은 모델이 한 번의 출력 안에서 같은 문단을 여러 번 쓰는 경우를 정리합니다.
    새 문장을 만들지 않고, 중복 문단만 뺍니다. 짧은 대사(8자 미만)는 건드리지 않습니다.
    """
    kept, seen = [], set()
    for para in paragraphs(text):
        units = _units(para)
        if units:
            repeated = sum(1 for unit in units if unit in seen)
            if repeated / len(units) >= threshold:
                continue
            seen.update(units)
        kept.append(para)
    return '\n\n'.join(kept)


_LATIN_WORD = re.compile(r'(?<![A-Za-z])[A-Za-z]*[a-z][A-Za-z]{2,}(?![A-Za-z])')


def latin_word_count(text: str) -> int:
    """한국어 원고에 섞인 영어 단어 수 (S급·HP·VIP 같은 대문자 약어는 제외)."""
    return len(_LATIN_WORD.findall(text))


_LEADING_CONJUNCTION = re.compile(
    r'^(?:그리고|그러나|그런데|하지만|그래서|또한|결국|그러자|그러면|그러니|게다가)')


def _units(text: str) -> list[str]:
    # 첫머리 접속사만 다른 문장("그런데 …" / "그러나 …")도 같은 문장으로 봅니다.
    units = (_LEADING_CONJUNCTION.sub('', _NON_LETTERS.sub('', s))
             for s in sentences(text))
    return [u for u in units if len(u) >= 8]


def is_repetition_loop(addition: str, manuscript: str,
                       threshold: float = 0.34) -> bool:
    """새 덩어리의 문장 중 threshold 이상이 이미 원고(또는 자기 안)에 있으면 반복."""
    units = _units(addition)
    if not units:
        return False
    earlier = set(_units(manuscript))
    seen, repeated = set(), 0
    for unit in units:
        if unit in earlier or unit in seen:
            repeated += 1
        seen.add(unit)
    return repeated / len(units) >= threshold


# ---------------------------------------------------------------------------
# 4. 고쳐 쓰기
# ---------------------------------------------------------------------------

REVISION_SYSTEM = (
    '당신은 한국 웹소설 전문 교정 작가입니다. 주어진 원고 조각을 같은 사건, 같은 인물, '
    '같은 순서로 유지한 채 문장만 더 생생하게 다시 씁니다. 새 사건이나 새 인물을 넣지 않고, '
    '내용을 빼거나 요약하지 않습니다. 고친 원고 본문만 출력합니다.')


def revision_prompt(chunk: str, metrics: dict) -> str:
    problems = []
    if metrics['ai_tells']:
        problems.append('AI 같은 상투 표현·번역투(' + ', '.join(sorted(metrics['ai_tells'])) + ')를 자연스러운 한국어로 바꿉니다.')
    if metrics['avg_paragraph_chars'] > 90 or metrics['long_paragraphs']:
        problems.append('긴 문단을 한두 문장 단위로 나눕니다.')
    if metrics['same_ending_runs']:
        problems.append('"~었다"처럼 같은 끝맺음이 이어지지 않게 문장 길이와 끝을 바꿉니다.')
    if metrics['repeated_sentence_share'] > 0.05:
        problems.append('같은 내용을 되풀이한 문장을 줄입니다.')
    if metrics['conjunction_start_share'] > 0.12:
        problems.append('"그리고/하지만"으로 시작하는 문장을 줄입니다.')
    if not problems:
        problems.append('문장을 더 생생하게 다듬습니다.')
    return ('고칠 점:\n- ' + '\n- '.join(problems) + '\n\n원고:\n' + chunk.strip()
            + '\n\n고친 원고:\n')


def split_for_revision(text: str, chunk_chars: int = 1000) -> list[str]:
    """문단 경계를 지키며 원고를 대략 chunk_chars(공백 제외) 단위로 나눕니다."""
    chunks, current, size = [], [], 0
    for para in paragraphs(text):
        current.append(para)
        size += nonspace(para)
        if size >= chunk_chars:
            chunks.append('\n\n'.join(current))
            current, size = [], 0
    if current:
        chunks.append('\n\n'.join(current))
    return chunks


def _names_kept(original: str, revised: str, names: list[str]) -> bool:
    for name in names:
        name = name.strip()
        if len(name) >= 2 and name in original and name not in revised:
            return False
    return True


def accept_revision(original: str, revised: str, *, names: list[str]) -> bool:
    """고친 조각을 받아들일지: 분량 유지, 인물 이름 유지, 점수 개선."""
    if not revised or not revised.strip():
        return False
    ratio = nonspace(revised) / max(1, nonspace(original))
    if not 0.9 <= ratio <= 1.3:
        return False
    if not _names_kept(original, revised, names):
        return False
    return craft_score(revised) > craft_score(original) + 0.5


def ending_prompt(context: str, body_before_ending: str) -> str:
    """회차 끝을 다시 쓰게 할 때 모델에게 줄 이어쓰기 입력."""
    return (context.rstrip() + '\n\n' + body_before_ending[-900:].strip() + '\n\n')
