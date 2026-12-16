<#
.SYNOPSIS
  NVIDIA GPU(CUDA)용 llama.cpp 실행 파일을 내려받아 한 폴더에 풉니다.

.DESCRIPTION
  AI Novel Factory 기본 패키지의 llama.cpp는 CPU 전용입니다.
  이 스크립트는 llama.cpp 공식 GitHub 릴리스(ggml-org/llama.cpp)에서
  CUDA 12.4 빌드와 CUDA 런타임 DLL 두 개의 압축 파일을 받아
  SHA256을 확인한 뒤 같은 폴더에 풉니다.

  실행 후 프로그램에서 "GPU(CUDA) llama.cpp 폴더 선택" 버튼으로
  이 폴더를 고르면 됩니다.

  필요한 것: NVIDIA 그래픽카드(예: RTX 3080 Ti), CUDA 12.4를 지원하는
  NVIDIA 드라이버, 인터넷 연결(이 스크립트를 실행하는 동안만).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup_cuda_runtime.ps1 -Destination "D:\ANF\cuda-runtime"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$Destination
)

$ErrorActionPreference = 'Stop'
# Windows PowerShell 5.1: 진행 표시줄이 큰 파일 다운로드를 크게 느리게 만듭니다.
$ProgressPreference = 'SilentlyContinue'
# 오래된 .NET 설정에서도 GitHub(TLS 1.2)에 연결되게 합니다.
[Net.ServicePointManager]::SecurityProtocol = `
    [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

# 고정한 llama.cpp 빌드. 바꿀 때는 아래 해시도 같이 바꿔야 합니다.
$Build = 'b11669'
$Base = "https://github.com/ggml-org/llama.cpp/releases/download/$Build"
$Files = @(
    @{ Name = "llama-$Build-bin-win-cuda-12.4-x64.zip";
       Sha256 = 'c2da1f73ed176ae093ac5aceb978a7b167a16113f6d74c6789eeaee2135cb8dc' },
    @{ Name = 'cudart-llama-bin-win-cuda-12.4-x64.zip';
       Sha256 = '8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6' }
)

# 상대 경로는 PowerShell의 현재 위치 기준으로 풉니다.
$Destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Destination)
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$Temp = Join-Path ([System.IO.Path]::GetTempPath()) ("anf-cuda-" + [guid]::NewGuid())
New-Item -ItemType Directory -Force -Path $Temp | Out-Null

try {
    foreach ($file in $Files) {
        $zip = Join-Path $Temp $file.Name
        Write-Host "내려받는 중: $($file.Name)"
        Invoke-WebRequest -Uri "$Base/$($file.Name)" -OutFile $zip -UseBasicParsing
        $hash = (Get-FileHash -Algorithm SHA256 -Path $zip).Hash.ToLowerInvariant()
        if ($hash -ne $file.Sha256) {
            throw "SHA256 불일치: $($file.Name) (받은 값 $hash)"
        }
        Expand-Archive -Path $zip -DestinationPath $Destination -Force
    }

    $completion = Join-Path $Destination 'llama-completion.exe'
    if (-not (Test-Path $completion)) {
        throw 'llama-completion.exe 가 압축 해제 결과에 없습니다.'
    }

    Write-Host ''
    Write-Host '설치한 llama.cpp가 인식한 장치 목록:'
    # llama.cpp는 장치 목록을 stderr로도 씁니다. 이 호출에서는 오류로 멈추지 않게 합니다.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $completion --list-devices 2>&1 | ForEach-Object { Write-Host $_ }
    $listExit = $LASTEXITCODE
    $ErrorActionPreference = $previous
    Write-Host ''
    if ($listExit -ne 0) {
        Write-Host "주의: 장치 확인이 실패했습니다 (종료 코드 $listExit)."
        Write-Host 'NVIDIA 드라이버를 최신으로 업데이트한 뒤 아래 명령으로 다시 확인하세요:'
        Write-Host "  & '$completion' --list-devices"
        exit 1
    }
    Write-Host "완료: $Destination"
    Write-Host '위 목록에 CUDA0 (그래픽카드 이름)이 보이면 GPU를 쓸 수 있습니다.'
    Write-Host '보이지 않으면 NVIDIA 드라이버를 최신으로 업데이트한 뒤 다시 확인하세요.'
}
finally {
    Remove-Item -Recurse -Force -Path $Temp -ErrorAction SilentlyContinue
}
