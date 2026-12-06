# 파일럿 설치판 점검: 상태 -> 개발 로그인 -> 대시보드 진척 -> 코파일럿 질문 1건(SSE) 시간 측정.
# 로그인 이메일은 매개변수로 받는다(.env를 읽지 않는다). 기본은 파일럿 시드의 자리표시 관리자.
# 사용: powershell -ExecutionPolicy Bypass -File deploy\local\smoke.ps1 [-BaseUrl http://127.0.0.1:8080] [-Question "..."] [-TimeoutSec 180]
param(
    [string]$BaseUrl = '',
    [string]$Email = 'pilot-admin@pilot.example',
    [string]$Question = '우리 회사 인증 목표별 진척률과 갭 수를 알려 줘',
    [int]$TimeoutSec = 180,
    [string]$EnvFile = ''   # .env 경로(기본: PILOT_ENV_FILE, 없으면 저장소 루트의 .env). 경로로만 쓴다, 읽지 않는다
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $here '..\..')).Path

if (-not $BaseUrl) {
    $envFile = $EnvFile
    if (-not $envFile) { $envFile = $env:PILOT_ENV_FILE }
    if (-not $envFile) { $envFile = Join-Path $root '.env' }
    $env:PILOT_ENV_FILE = $envFile
    if (-not (Test-Path $envFile)) { $envFile = Join-Path $root '.env.example' }   # 경로만 넘김, 읽지 않음
    # PS 5.1은 ErrorActionPreference=Stop 에서 네이티브 명령 stderr 를 2>$null 로 돌리면 NativeCommandError 로 끝난다 → 이 호출만 Continue 로 두고 종료 코드로 판단한다
    $eapPrev = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    $p = & docker compose -f (Join-Path $here 'compose.yml') --env-file $envFile port web 80 2>$null
    $portExit = $LASTEXITCODE
    $ErrorActionPreference = $eapPrev
    if ($portExit -eq 0 -and $p) { $BaseUrl = 'http://127.0.0.1:' + ($p | Select-Object -First 1).ToString().Split(':')[-1] }
    else { $BaseUrl = 'http://127.0.0.1:8080' }
}
$BaseUrl = $BaseUrl.TrimEnd('/')
$fail = 0

Write-Host "== 1. 상태 ($BaseUrl) =="
try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri "$BaseUrl/" -TimeoutSec 10
    Write-Host "  화면 응답 $($r.StatusCode)"
    $c = Invoke-RestMethod -Uri "$BaseUrl/api/v1/auth/config" -TimeoutSec 10
    Write-Host '  API 응답 정상 (web -> api 프록시)'
} catch { Write-Host "  [실패] 웹/API에 닿지 않습니다: $($_.Exception.Message)"; exit 1 }

Write-Host "== 2. 로그인 ($Email) =="
try {
    $body = @{ email = $Email } | ConvertTo-Json
    $login = Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/v1/auth/dev-login" -ContentType 'application/json; charset=utf-8' -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) -TimeoutSec 15
    $headers = @{ Authorization = "Bearer $($login.access_token)" }
    Write-Host "  역할: $($login.org_role)"
} catch { Write-Host "  [실패] 로그인 실패: $($_.Exception.Message)"; exit 1 }

Write-Host '== 3. 대시보드 진척 =='
try {
    $dash = Invoke-RestMethod -Uri "$BaseUrl/api/v1/dashboard" -Headers $headers -TimeoutSec 20
    foreach ($t in $dash.targets) {
        Write-Host ("  {0}  진척 {1}%  갭 {2}  (완료 {3}/{4})" -f $t.target_code, $t.progress_pct, $t.gap_count, $t.done, $t.total)
    }
    if (-not $dash.targets) { Write-Host '  [실패] 목표가 없습니다(파일럿 시드가 들어갔는지 확인)'; $fail++ }
} catch { Write-Host "  [실패] 대시보드 실패: $($_.Exception.Message)"; $fail++ }

Write-Host '== 4. 코파일럿 질문 =='
Write-Host "  질문: $Question"
Add-Type -AssemblyName System.Net.Http
$state = '시간 초과'
$first = $null
$answer = New-Object System.Text.StringBuilder
$sw = [System.Diagnostics.Stopwatch]::StartNew()
$client = $null
try {
    $s = Invoke-RestMethod -Method Post -Uri "$BaseUrl/api/v1/copilot/sessions" -Headers $headers -ContentType 'application/json' -Body '{}' -TimeoutSec 15
    $client = New-Object System.Net.Http.HttpClient
    $client.Timeout = [TimeSpan]::FromSeconds($TimeoutSec + 30)
    $uri = "$BaseUrl/api/v1/copilot/sessions/$($s.session_id)/messages"
    $req = New-Object System.Net.Http.HttpRequestMessage ([System.Net.Http.HttpMethod]::Post), $uri
    $req.Headers.Add('Authorization', "Bearer $($login.access_token)")
    $req.Headers.Add('Accept', 'text/event-stream')
    $payload = @{ question = $Question } | ConvertTo-Json
    $req.Content = New-Object System.Net.Http.StringContent ($payload, [System.Text.Encoding]::UTF8, 'application/json')
    $resp = $client.SendAsync($req, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
    if (-not $resp.IsSuccessStatusCode) { throw "HTTP $([int]$resp.StatusCode)" }
    $stream = $resp.Content.ReadAsStreamAsync().GetAwaiter().GetResult()
    $reader = New-Object System.IO.StreamReader ($stream, [System.Text.Encoding]::UTF8)
    $event = ''
    while ($sw.Elapsed.TotalSeconds -lt $TimeoutSec) {
        $readTask = $reader.ReadLineAsync()
        $remaining = [int][Math]::Max(1, ($TimeoutSec - $sw.Elapsed.TotalSeconds) * 1000)
        if (-not $readTask.Wait($remaining)) { break }
        $line = $readTask.Result
        if ($null -eq $line) { $state = '스트림이 종료 이벤트 없이 끝남'; break }
        if ($line.StartsWith('event:')) {
            $event = $line.Substring(6).Trim()
            if (-not $first) { $first = $sw.Elapsed.TotalSeconds }
            if ($event -eq 'done') { $state = '정상'; break }
            if ($event -eq 'error') { $state = '오류 이벤트'; break }
        } elseif ($line.StartsWith('data:') -and $event -eq 'token') {
            try { [void]$answer.Append(($line.Substring(5).Trim() | ConvertFrom-Json).text) } catch { }
        }
    }
} catch { $state = "요청 실패: $($_.Exception.Message)" }
$sw.Stop()
if ($client) { $client.Dispose() }
if ($first) { Write-Host ("  첫 이벤트까지: {0:N1} 초" -f $first) } else { Write-Host '  첫 이벤트까지: 받지 못함' }
Write-Host ("  완료까지: {0:N1} 초" -f $sw.Elapsed.TotalSeconds)
Write-Host "  종료 상태: $state"
if ($answer.Length -gt 0) { Write-Host ("  답변(앞 300자): " + $answer.ToString().Substring(0, [Math]::Min(300, $answer.Length))) }
if ($state -ne '정상') { $fail++ }

if ($fail -gt 0) { Write-Host "점검 결과: 문제 $fail 건"; exit 1 }
Write-Host '점검 결과: 정상'
