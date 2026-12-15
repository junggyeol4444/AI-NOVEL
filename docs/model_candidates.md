# 12GB VRAM(RTX 3080 Ti)용 로컬 모델 후보 — 2단계 비교 대상

조사일: 2026-12-15. 라이선스는 바뀔 수 있으니 **내려받기 전에 모델 페이지의 LICENSE를 다시 확인**하세요.
이 문서는 법률 자문이 아닙니다.

## 후보 (Q4_K_M 기준 12GB 안에 들어갈 크기)

| 모델 | 크기 | 라이선스 | 상업 이용 | 비고 |
|---|---|---|---|---|
| Gemma 4 12B (Google) | 12B | Apache 2.0 | 가능 | 생각(추론) 모드 있음 → `--reasoning off` |
| Qwen3-14B (Alibaba) | 14B | Apache 2.0 | 가능 | 생각 모드 있음 → `--reasoning off` |
| Qwen3.5-9B (Alibaba) | 9B | Apache 2.0 | 가능 | |
| Mi:dm 2.0 Base (KT) | 11.5B | MIT | 가능 | 한국 기업 모델 |
| KORMo-10B-sft | 10.8B | Apache 2.0 (모델 카드 기준) | 가능 | 저장소에 LICENSE 파일 없음 |
| Kanana-1.5-8b-instruct (카카오) | 8B | Apache 2.0 | 가능 | |
| A.X 4.0 Light (SKT) | 7B | Apache 2.0 | 가능 | |
| HyperCLOVA X SEED 14B Think (네이버) | 14B | 네이버 자체 라이선스 | 무료 상업 이용 가능으로 공개 | 세부 조건은 모델 페이지 확인 필요. 추론 모델 → `--reasoning off` |

## 제외

| 모델 | 이유 |
|---|---|
| EXAONE 3.x / 4.x / 4.5 (LG) | 비상업(NC) 라이선스. 수익 목적 사용 금지 |
| Kanana 2 30B, HyperCLOVA X SEED 32B, EXAONE 4.5 33B 등 | Q4_K_M로도 18~20GB 수준이라 12GB VRAM에 다 안 들어감 |

## 아직 확인 안 된 것

- 위 모델 각각이 llama.cpp `b11669`에서 실제로 실행되는지 (아키텍처 지원 여부)
- 각 모델의 GGUF 파일이 공식/신뢰할 만한 곳에 있는지
- 한국어 웹소설 문장 품질 — `scripts/compare_models.py`로 같은 조건에서 직접 써 보고 판단

## 비교 실행 예

```powershell
python scripts\compare_models.py `
  --runtime "D:\ANF\cuda-runtime" `
  --model "D:\models\gemma-4-12b-it-Q4_K_M.gguf" `
  --model "D:\models\Qwen3-14B-Q4_K_M.gguf" `
  --model "D:\models\Midm-2.0-Base-Instruct-Q4_K_M.gguf" `
  --out "D:\ANF\compare-001"
```

- 장르 3개(무협 / 현대판타지 회귀 / 로맨스판타지) × 모델 수만큼 1화(공백 제외 6,000자)를 씁니다.
- 결과 폴더에 모델별 원고 `.txt`와 `report.txt`(시간, 글자 수, 반복 비율, 대사 비율 등)가 생깁니다.
- 특정 장르만: `--only murim` (murim / hyunpan / rofan)

## 출처

- Gemma 4 Apache 2.0: https://opensource.googleblog.com/2026/03/gemma-4-expanding-the-gemmaverse-with-apache-20.html
- Qwen3.5-9B 모델 카드(apache-2.0): https://huggingface.co/Qwen/Qwen3.5-9B
- Qwen3-14B: https://apxml.com/models/qwen3-14b
- 한국 오픈 LLM 라이선스 비교(Mi:dm, KORMo, A.X, EXAONE 4.5 등): https://www.ssdnodes.com/learn/lang/ko/korean-open-llm-licences-compared
- Kanana 1.5 Apache 2.0: https://www.kakaocorp.com/page/detail/11566
- HyperCLOVA X SEED 14B Think 공개: https://navercorp.com/media/pressReleasesDetail?seq=33113
- EXAONE NC 라이선스 예: https://huggingface.co/maywell/EXAONE-3.0-7.8B-Instruct-Llamafied/raw/acf8bb539683c27cae333b419eedd1aba029bed3/LICENSE
