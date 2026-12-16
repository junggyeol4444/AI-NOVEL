# NVIDIA GPU(CUDA)로 로컬 모델 돌리기

기본 패키지에 들어 있는 llama.cpp는 CPU 전용입니다. NVIDIA 그래픽카드가 있으면
CUDA용 llama.cpp를 따로 받아 연결해서 훨씬 큰 모델을 빠르게 돌릴 수 있습니다.

## 1. CUDA용 llama.cpp 받기

PowerShell에서 저장소 폴더 기준으로 실행합니다. 경로는 원하는 곳으로 바꾸세요.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_cuda_runtime.ps1 -Destination "D:\ANF\cuda-runtime"
```

- llama.cpp 공식 릴리스 `b11669`의 CUDA 12.4 빌드와 CUDA 런타임 DLL을 받습니다.
- 받은 파일의 SHA256을 확인한 뒤 한 폴더에 풉니다.
- 끝나면 `llama-completion.exe --list-devices` 결과를 보여 줍니다.
  `CUDA0`과 그래픽카드 이름이 보이면 GPU를 쓸 수 있습니다.
- 보이지 않으면 NVIDIA 드라이버를 최신으로 업데이트하세요.

직접 받고 싶다면 아래 두 파일을 같은 폴더에 풀면 됩니다.

- `llama-b11669-bin-win-cuda-12.4-x64.zip`
- `cudart-llama-bin-win-cuda-12.4-x64.zip`

(https://github.com/ggml-org/llama.cpp/releases/tag/b11669)

## 2. 프로그램에서 연결하기

1. **소설 집필용 로컬 GGUF 직접 선택**으로 사용할 GGUF 모델을 고릅니다.
2. **GPU(CUDA) llama.cpp 폴더 선택**으로 1번에서 푼 폴더를 고릅니다.
3. 실행 인수 칸이 아래처럼 바뀝니다.

```
--gguf '모델 경로.gguf' --runtime 'D:\ANF\cuda-runtime' --gpu-layers auto --ctx-size 8192 --predict 1536 --reasoning off --craft on --candidates 2 --revise on
```

4. 실행 승인 체크 후 생성합니다.

## 3. 실행 인수 설명

| 인수 | 뜻 | 허용 값 | 기본값(GPU 버튼) |
|---|---|---|---|
| `--runtime` | llama.cpp 폴더 | `llama-completion.exe`가 있는 절대 경로 | 선택한 폴더 |
| `--gpu-layers` | VRAM에 올릴 층 수 | `auto`, `all`, 0~999 | `auto` |
| `--ctx-size` | 한 번에 볼 수 있는 문맥 길이(토큰) | 2048~131072 | 8192 |
| `--predict` | 한 번에 생성할 최대 토큰 | 128~8192 | 1536 |
| `--reasoning` | 생각(추론) 모드 | `off`, `on`, `auto` | `off` (추론 과정이 원고에 섞이지 않게) |
| `--craft` | 웹소설 문체·장르 규칙, 약한 회차 끝 다시 쓰기 | `on`, `off` | `on` |
| `--candidates` | 첫 부분을 몇 개 써서 가장 나은 것을 고를지 | 1~4 | 2 |
| `--revise` | 1,000자 조각별 고쳐 쓰기 | `on`, `off` | `on` |
| `--dry` | 이어쓰기 반복 억제 샘플러(DRY) | `on`, `off` | `on` (따로 적지 않아도 켜짐) |

- `--candidates`, `--revise`는 시간이 더 듭니다. 장면 제한 시간(1,400초) 안에서 시간이 모자라면 자동으로 건너뜁니다.

- `auto`는 llama.cpp가 VRAM에 맞춰 올릴 수 있는 만큼 GPU에 올립니다.
- VRAM이 부족해 오류가 나면 `--ctx-size`를 줄이거나 `--gpu-layers`에 숫자를 넣으세요.
- `--gpu-layers 0`은 GPU를 쓰지 않습니다.

## 4. 장치 확인만 하기

```
ANF_Local_Model.exe --list-devices --runtime "D:\ANF\cuda-runtime"
```

모델을 불러오지 않고, 이 llama.cpp가 인식한 장치 목록만 출력합니다.

## 5. 12GB VRAM(RTX 3080 Ti 등)에서의 모델 크기

- Q4_K_M 양자화 기준 12~14B 모델이 현실적인 상한입니다.
- 어떤 모델이 한국어 웹소설 문장을 잘 쓰는지는 다음 단계(모델 비교 테스트)에서
  같은 조건으로 직접 써 보고 정합니다.
- 모델 파일은 프로그램이 자동으로 내려받지 않습니다. 사용 권한(라이선스)을 확인한
  GGUF를 직접 준비하세요.

## 검증 범위

- Linux에서 llama.cpp `b11669` CPU 빌드로 `--runtime`, `--gpu-layers 0`,
  `--ctx-size`, `--predict` 인수가 실제 실행 파일까지 전달되는 것을 확인했습니다.
- 실제 Windows + NVIDIA GPU에서는 아직 실행해 보지 않았습니다.
- `setup_cuda_runtime.ps1`은 Windows에서 아직 실행해 보지 않았습니다.
  Windows PowerShell 5.1 기준으로 코드 검토만 했습니다 (진행 표시 끔, TLS 1.2, 상대 경로, 장치 확인 실패 시 종료 코드 1).
  (두 압축 파일의 이름, SHA256, 안에 `llama-completion.exe`와 CUDA DLL이 들어 있는 것은 확인함)
