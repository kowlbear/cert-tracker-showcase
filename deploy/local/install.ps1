# 파일럿 설치판 설치 (ADR-015). 순서만 잡는 껍데기다. .env를 읽지 않고 비밀 값을 만들지 않는다.
# 사용: powershell -ExecutionPolicy Bypass -File deploy\local\install.ps1 [-PullModels]
param(
    [switch]$PullModels,   # 지정하면 litellm.cpu.yaml이 가리키는 모델을 ollama pull로 받는다
    [string]$EnvFile = ''  # .env 경로(기본: 환경 변수 PILOT_ENV_FILE, 없으면 저장소 루트의 .env). 경로로만 쓴다
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $here '..\..')).Path
$compose = Join-Path $here 'compose.yml'
$envFile = $EnvFile
if (-not $envFile) { $envFile = $env:PILOT_ENV_FILE }
if (-not $envFile) { $envFile = Join-Path $root '.env' }
$env:PILOT_ENV_FILE = $envFile   # compose.yml의 env_file 경로
$envExample = Join-Path $root '.env.example'

function Test-Tool([string]$name) {
    return [bool](Get-Command $name -ErrorAction SilentlyContinue)
}

Write-Host '== 1. 사전 점검 =='
$ok = $true
foreach ($t in 'docker', 'ollama') {
    if (Test-Tool $t) { Write-Host ("  [확인] {0}" -f $t) }
    else { Write-Host ("  [없음] {0} 명령을 찾을 수 없습니다" -f $t); $ok = $false }
}
if (Test-Tool 'docker') {
    & docker compose version | Out-Null
    if ($LASTEXITCODE -eq 0) { Write-Host '  [확인] docker compose' }
    else { Write-Host '  [없음] docker compose'; $ok = $false }
    # PS 5.1은 ErrorActionPreference=Stop 에서 네이티브 명령 stderr 를 2>$null 로 돌리면 NativeCommandError 로 끝난다 → 이 호출만 Continue 로 두고 종료 코드로 판단한다
    $eapPrev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    & docker info 2>$null | Out-Null
    $dockerInfoExit = $LASTEXITCODE
    $ErrorActionPreference = $eapPrev
    if ($dockerInfoExit -eq 0) { Write-Host '  [확인] Docker가 실행 중입니다' }
    else { Write-Host '  [실패] Docker Desktop이 떠 있지 않습니다. 실행한 뒤 다시 하세요'; $ok = $false }
}
$os = Get-CimInstance Win32_OperatingSystem
Write-Host ("  여유 메모리: {0:N1} GB / 전체 {1:N1} GB" -f ($os.FreePhysicalMemory / 1MB), ($os.TotalVisibleMemorySize / 1MB))
$drive = Get-PSDrive -Name ($root.Substring(0, 1)) -ErrorAction SilentlyContinue
if ($drive) { Write-Host ("  여유 디스크({0}:): {1:N1} GB" -f $drive.Name, ($drive.Free / 1GB)) }
if (-not $ok) { Write-Host '사전 점검 실패. 위 항목을 해결한 뒤 다시 실행하세요.'; exit 1 }

Write-Host '== 2. .env =='
if (-not (Test-Path $envFile)) {
    Copy-Item $envExample $envFile
    Write-Host "  .env가 없어 .env.example을 복사했습니다: $envFile"
    Write-Host '  값을 직접 채운 뒤(키·비밀번호 등) 이 스크립트를 다시 실행하세요.'
    exit 0
}
Write-Host "  .env가 이미 있습니다(내용은 읽지 않습니다): $envFile"

Write-Host '== 3. 모델 =='
Write-Host '  받을 모델은 deploy\local\litellm.cpu.yaml 의 model: 줄이 정합니다(ollama_chat/ 또는 ollama/ 뒤의 이름).'
Write-Host '  받는 명령: ollama pull <모델 이름>   (모델마다 한 번씩)'
if ($PullModels) {
    $cfg = Join-Path $here 'litellm.cpu.yaml'
    if (-not (Test-Path $cfg)) { Write-Host "  [실패] $cfg 가 없습니다"; exit 1 }
    $models = @()
    foreach ($line in Get-Content -Encoding UTF8 $cfg) {
        if ($line -match '^\s*model:\s*ollama(_chat)?/([^\s#]+)') { $models += $Matches[2] }
    }
    $models = $models | Select-Object -Unique
    foreach ($m in $models) {
        Write-Host "  ollama pull $m"
        & ollama pull $m
        if ($LASTEXITCODE -ne 0) { Write-Host "  [실패] $m 받기"; exit 1 }
    }
} else {
    Write-Host '  자동으로 받으려면 -PullModels 를 붙여 다시 실행하세요.'
}

Write-Host '== 4. 이미지 빌드 =='
& docker compose -f $compose --env-file $envFile build
if ($LASTEXITCODE -ne 0) { Write-Host '빌드 실패'; exit 1 }
Write-Host '설치 완료. 다음: deploy\local\start.ps1'
