# 룸메 드래프트 감시 스크립트
# - 30초마다 서버/터널을 점검해서 죽었으면 자동으로 다시 켭니다.
# - ngrok 고정 주소(ngrok_domain.txt)와 인증 토큰이 준비되면 자동으로 ngrok 로 전환합니다.
#   (준비 전에는 임시 주소(cloudflared)로 동작)
# - 현재 외부 접속 주소는 LINK.txt 에 저장됩니다.
$ErrorActionPreference = 'SilentlyContinue'
Set-Location $PSScriptRoot
if (-not $env:ADMIN_PW) { $env:ADMIN_PW = 'CHANGE_ME' }
$Port = 8000

function Test-Local {
    try { (Invoke-WebRequest "http://127.0.0.1:$Port/state" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200 } catch { $false }
}
function Get-NgrokDomain {
    if (Test-Path ngrok_domain.txt) { (Get-Content ngrok_domain.txt -Raw).Trim().TrimEnd('/') }
}
function Test-NgrokReady {
    $d = Get-NgrokDomain
    if (-not $d -or -not (Test-Path .\tools_ngrok\ngrok.exe)) { return $false }
    foreach ($f in @("$env:LOCALAPPDATA\ngrok\ngrok.yml", "$env:USERPROFILE\.config\ngrok\ngrok.yml")) {
        if ((Test-Path $f) -and (Select-String -Path $f -Pattern '^\s*authtoken:' -Quiet)) { return $true }
    }
    return $false
}
function Test-Public($url) {
    try {
        (Invoke-WebRequest "$url/state" -UseBasicParsing -TimeoutSec 15 -Headers @{ 'ngrok-skip-browser-warning' = 'true' }).StatusCode -eq 200
    } catch { $false }
}
function Get-CfLink {
    if (Test-Path tunnel.log) {
        $m = Select-String -Path tunnel.log -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -Last 1
        if ($m) { $m.Matches[0].Value }
    }
}
function Start-CfTunnel {
    Get-Process cloudflared | Stop-Process -Force
    Remove-Item tunnel.log
    Start-Process .\tools_cloudflared\cloudflared.exe -ArgumentList 'tunnel', '--url', "http://localhost:$Port", '--no-autoupdate' -WindowStyle Hidden -RedirectStandardError tunnel.log
    Start-Sleep 12
    $l = Get-CfLink
    if ($l) { Set-Content -Path LINK.txt -Value $l -Encoding utf8 }
}
function Start-Ngrok($domain) {
    Get-Process ngrok | Stop-Process -Force
    Get-Process cloudflared | Stop-Process -Force
    Start-Process .\tools_ngrok\ngrok.exe -ArgumentList 'http', "$Port", '--url', $domain, '--log', 'stdout' -WindowStyle Hidden -RedirectStandardOutput ngrok.log
    Start-Sleep 8
}

$fail = 0
while ($true) {
    if (-not (Test-Local)) {
        Start-Process python -ArgumentList '-I', 'server.py' -WindowStyle Hidden
        Start-Sleep 3
    }

    if (Test-NgrokReady) {
        # ---- ngrok 고정 주소 모드 ----
        $domain = Get-NgrokDomain
        $alive = Get-Process ngrok
        $pubOk = $false
        if ($alive) { $pubOk = Test-Public $domain }
        if ($pubOk) { $fail = 0; Set-Content -Path LINK.txt -Value $domain -Encoding utf8 } else { $fail++ }
        if (-not $alive -or $fail -ge 3) { Start-Ngrok $domain; $fail = 0 }
    }
    else {
        # ---- 임시 주소(cloudflared) 모드 ----
        $link = Get-CfLink
        $alive = Get-Process cloudflared
        $pubOk = $false
        if ($link -and $alive) { $pubOk = Test-Public $link }
        if ($pubOk) { $fail = 0; Set-Content -Path LINK.txt -Value $link -Encoding utf8 } else { $fail++ }
        if (-not $alive -or $fail -ge 3) { Start-CfTunnel; $fail = 0 }
    }
    Start-Sleep 30
}
