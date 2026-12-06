# 파일럿 설치판 시작. compose up 후 준비될 때까지 기다리고 접속 주소를 출력한다.
# 사용: powershell -ExecutionPolicy Bypass -File deploy\local\start.ps1 [-TimeoutSec 900]
param(
    [int]$TimeoutSec = 900,  # 첫 기동은 마이그레이션·시드 때문에 오래 걸릴 수 있다
    [string]$EnvFile = ''    # .env 경로(기본: 환경 변수 PILOT_ENV_FILE, 없으면 저장소 루트의 .env). 경로로만 쓴다
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $here '..\..')).Path
$compose = Join-Path $here 'compose.yml'
$envFile = $EnvFile
if (-not $envFile) { $envFile = $env:PILOT_ENV_FILE }
if (-not $envFile) { $envFile = Join-Path $root '.env' }
$env:PILOT_ENV_FILE = $envFile   # compose.yml의 env_file 경로
if (-not (Test-Path $envFile)) { Write-Host '.env가 없습니다. 먼저 install.ps1을 실행하세요.'; exit 1 }

& docker compose -f $compose --env-file $envFile up -d
if ($LASTEXITCODE -ne 0) { Write-Host 'compose up 실패'; exit 1 }

$deadline = (Get-Date).AddSeconds($TimeoutSec)
$url = $null
while ((Get-Date) -lt $deadline) {
    if (-not $url) {
        # PS 5.1은 ErrorActionPreference=Stop 에서 네이티브 명령 stderr 를 2>$null 로 돌리면 NativeCommandError 로 끝난다 → 이 호출만 Continue 로 두고 종료 코드로 판단한다
        $eapPrev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
        $p = & docker compose -f $compose --env-file $envFile port web 80 2>$null
        $portExit = $LASTEXITCODE
        $ErrorActionPreference = $eapPrev
        if ($portExit -eq 0 -and $p) {
            $port = ($p | Select-Object -First 1).ToString().Split(':')[-1]
            $url = "http://127.0.0.1:$port"
        }
    }
    if ($url) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -Uri "$url/api/v1/auth/config" -TimeoutSec 5
            if ($r.StatusCode -eq 200) {
                Write-Host "준비됨: $url"
                Write-Host '임베딩 적재(embed-ingest)는 별도로 진행됩니다. 진행 확인: docker compose -f deploy\local\compose.yml --env-file .env logs embed-ingest'
                Write-Host '다음: deploy\local\smoke.ps1'
                exit 0
            }
        } catch { }
    }
    Start-Sleep -Seconds 5
}
Write-Host "시간 초과($TimeoutSec 초). 확인: docker compose -f deploy\local\compose.yml --env-file .env ps / logs"
exit 1
