# AI Novel Factory

내 PC에서만 돌아가는 **한국어 웹소설 자동 집필 프로그램**입니다 (Windows 데스크톱, PySide6).
인터넷 없이 로컬 GGUF 모델(llama.cpp)로 회차를 쓰고, 설정·인물·복선을 관리하며, EPUB까지 만듭니다.

> 목표: 연재 사이트에 올릴 수 있는 수준의 한국어 웹소설 문장.
> 현재 상태: 집필 파이프라인과 필력 보조 기능은 있으나, **실제 한국어 모델로 품질을 검증한 적은 아직 없습니다.**

## 주요 기능

| 영역 | 내용 |
|---|---|
| 설정 관리 | Novel Bible(세계관·인물·시간선·관계·복선), Style Bible |
| 기획 | 스토리 아크 → 회차 → 장면 |
| 집필 | 로컬 GGUF 모델로 장면 초고, 30·100·250화 연속 집필, 회차 기본 분량 공백 제외 6,000자 |
| 필력 보조 | 웹소설 문체 규칙, 장르별 문체 6종, 첫 부분 후보 중 선택, 조각별 고쳐 쓰기, 약한 회차 끝 다시 쓰기, AI 말투 검사 |
| 검사 | 연속성·시간선·반복·참고작 유사성 등 (자동 승인 없음, 사람이 검수) |
| 출판 준비 | 표지, 메타데이터, EPUB3, 회차별 업로드 초안 (실제 사이트 업로드는 없음) |

## 설치 (소스에서 실행)

Python 3.12가 필요합니다.

```powershell
git clone https://github.com/junggyeol4444/AI-NOVEL.git
cd AI-NOVEL
pip install -e ".[desktop]"
python -m ai_novel_factory.desktop
```

## NVIDIA GPU로 집필하기 (권장)

1. CUDA용 llama.cpp 받기:
   `powershell -ExecutionPolicy Bypass -File scripts\setup_cuda_runtime.ps1 -Destination "D:\ANF\cuda-runtime"`
2. 프로그램에서 **소설 집필용 로컬 GGUF 직접 선택** → **GPU(CUDA) llama.cpp 폴더 선택**
3. 실행 인수가 자동으로 채워집니다:
   `--gpu-layers auto --ctx-size 8192 --predict 1536 --reasoning off --craft on --candidates 2 --revise on`

자세히: [docs/gpu_local_setup.md](docs/gpu_local_setup.md)

## 모델 고르기

12GB VRAM(RTX 3080 Ti 등)에 맞는 후보와 라이선스: [docs/model_candidates.md](docs/model_candidates.md)

여러 모델로 같은 장면(무협·현판 회귀·로판, 1화 6,000자)을 써서 비교:

```powershell
python scripts\compare_models.py --runtime "D:\ANF\cuda-runtime" `
  --model "D:\models\A.gguf" --model "D:\models\B.gguf" --out "D:\ANF\compare-001"
```

결과 폴더의 원고 `.txt`를 직접 읽고, `report.txt`의 숫자(분량, 반복, 대사 비율, AI 말투, 회차 끝 후킹)는 참고만 하세요.

## 필력 보조 기능이 하는 일

`packaging/windows/prose_craft.py`

- **문체 규칙**: 짧은 문단, 대사 줄바꿈, 설명 대신 행동·대사, 번역투·상투 표현 금지, 회차 끝은 다음 화가 궁금한 지점에서 끊기
- **장르 문체**: 무협, 현대판타지, 판타지, 로맨스판타지, 현대로맨스, 스릴러 (작품에 저장한 장르로 자동 선택)
- **후보 선택** (`--candidates N`): 첫 부분을 N번 써서 흠이 가장 적은 것을 고름
- **고쳐 쓰기** (`--revise on`): 1,000자 조각마다 같은 모델이 다시 쓰고, 분량·인물 이름이 유지되고 점수가 좋아질 때만 바꿈
- **회차 끝 다시 쓰기** (`--craft on`): "잠이 들었다", "시작에 불과했다" 같은 약한 끝맺음이면 마지막 부분을 다시 써 봄
- **AI 말투 검사**: 번역투, 상투 감정 표현, 막연한 표현, 요약·해설 결말, 메타 표현, 같은 끝맺음 반복
- **호출 구분**: 자동 집필이 "기획(줄거리·플롯) 호출"과 "회차 마지막 장면"을 브리지에 알려 줌 → 기획에는 문체 규칙·후보 선택·고쳐 쓰기를 적용하지 않고, 회차 끝 다시 쓰기는 마지막 장면에만 적용
- **분량·이어쓰기 지시** (`--craft on`): 첫 요청부터 장면 분량(공백 제외)을 알려 주고, 이어쓰기에는 "원고 바로 다음 문장부터" 지시를 시스템 지시로 전달 (GPU 문맥 8192 이상이면 원고 끝 1,500자를 보여 줌). 목표 분량의 100%까지 이어 써서 회차 끝 교체·끝문장 정리 여유를 둠
- **반복 억제** (`--craft on`, `--dry on|off`): 이어쓰기·회차 끝 다시 쓰기에만 llama.cpp 반복 억제 샘플러(DRY)를 켬. 작은 실험(Qwen2.5-1.5B, 같은 이어쓰기 요청)에서 쓸 수 있는 출력이 6회 중 1회 → 3회로 늘었지만, 반복을 피하려다 다른 언어 단어("まさに")를 쓰는 부작용도 6회 중 1회 있었음. 첫 생성에 켜면 설정 문구를 피하다 한자가 섞여 첫 생성·고쳐 쓰기에서는 끔. 큰 모델에서는 `compare_models.py --dry on/off`로 직접 비교 권장. 한 번에 생성한 출력 안의 반복 문단(첫머리 접속사만 다른 경우 포함)은 지우고, 루프에 빠진 출력은 한 번 다시 생성. 영어 단어 섞임은 흠 점수에서 감점
- **출력 정리** (`--craft on`): `제목:`·`#` 머리줄과 `**굵게**` 표식 제거, 문장 중간에서 끊긴 끝 잘라내기, `이름: 대사` 대본 형식이면 다시 생성, 앞 문장을 되풀이하는 이어쓰기 거부

점수는 흠을 줄이는 방향을 고르는 기계적 기준이며, 문학적 품질을 보증하지 않습니다.

## 테스트

```powershell
$env:PYTHONPATH="src"; python -m unittest discover -s tests
```

## 검증 상태 (2026-12-15)

| 항목 | 상태 |
|---|---|
| 전체 단위 테스트 | 통과 3,717개 (Linux, Python 3.12.13 / 3.13 + PySide6 6.12) |
| GitHub Actions CI (Windows) | 이 브랜치에서는 미실행 (CI는 main 푸시·수동 실행만, 수동 실행 권한 없음) |
| llama.cpp 인수 전달 (`--runtime` 등) | Linux CPU 빌드 b11669로 실제 실행 확인 |
| Windows + NVIDIA GPU 실행 | 미검증 |
| 실제 한국어 모델의 문장 품질 | 12~14B급 미검증. Qwen2.5-1.5B(CPU)로 시험: 정리 기능 추가 전엔 대본 형식·반복이 섞인 원고를 통과시켰고, 추가 후엔 분량 미달로 거부됨 (작은 모델 한계) |
| Windows EXE 빌드·실행 | 미검증 |
| 연재 사이트 실제 업로드 | 기능 없음 (초안 파일만 생성) |

## 문서

- [docs/gpu_local_setup.md](docs/gpu_local_setup.md) — GPU 설정
- [docs/model_candidates.md](docs/model_candidates.md) — 모델 후보·라이선스
- [docs/development_history.md](docs/development_history.md) — 이전 단계별 개발 기록
- [docs/pending_user_actions.md](docs/pending_user_actions.md) — 사용자 확인이 필요한 항목
