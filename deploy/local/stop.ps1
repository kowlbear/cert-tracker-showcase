# 파일럿 설치판 중지. 컨테이너만 멈추고 데이터(볼륨)는 남긴다.
param([string]$EnvFile = '')   # .env 경로(기본: PILOT_ENV_FILE, 없으면 저장소 루트의 .env)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $here '..\..')).Path
$compose = Join-Path $here 'compose.yml'
$envFile = $EnvFile
if (-not $envFile) { $envFile = $env:PILOT_ENV_FILE }
if (-not $envFile) { $envFile = Join-Path $root '.env' }
if (-not (Test-Path $envFile)) { $envFile = Join-Path $root '.env.example' }   # 중지에는 값이 필요 없다(경로만 넘김)
$env:PILOT_ENV_FILE = $envFile   # compose.yml의 env_file 경로
& docker compose -f $compose --env-file $envFile stop
if ($LASTEXITCODE -ne 0) { Write-Host '중지 실패'; exit 1 }
Write-Host '중지했습니다. 데이터는 유지됩니다.'
