param([string]$Url, [string]$Out, [int]$WaitMs = 5000, [int]$Port = 9223, [string]$Js = '')
$ErrorActionPreference = 'Stop'
$sp = Split-Path -Parent $MyInvocation.MyCommand.Path
$chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$prof = Join-Path $sp ("shots\cdp_prof_" + [guid]::NewGuid().ToString('N').Substring(0, 6))
$proc = Start-Process -FilePath $chrome -ArgumentList @('--headless=new', '--disable-gpu', '--hide-scrollbars', '--no-sandbox', "--remote-debugging-port=$Port", "--user-data-dir=$prof", 'about:blank') -PassThru -WindowStyle Hidden
try {
    $ws = $null
    for ($i = 0; $i -lt 40; $i++) {
        Start-Sleep -Milliseconds 300
        try { $tabs = Invoke-RestMethod "http://127.0.0.1:$Port/json" -TimeoutSec 2; $ws = ($tabs | Where-Object { $_.type -eq 'page' } | Select-Object -First 1).webSocketDebuggerUrl; if ($ws) { break } } catch {}
    }
    if (-not $ws) { throw 'no debugger endpoint' }
    $sock = New-Object System.Net.WebSockets.ClientWebSocket
    $null = $sock.ConnectAsync([Uri]$ws, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
    $script:id = 0
    function Send($method, $params = @{}) {
        $script:id++
        $msg = @{ id = $script:id; method = $method; params = $params } | ConvertTo-Json -Depth 8 -Compress
        $bytes = [Text.Encoding]::UTF8.GetBytes($msg)
        $null = $sock.SendAsync([ArraySegment[byte]]$bytes, 'Text', $true, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
        $buf = New-Object byte[] 262144
        $sb = New-Object System.Text.StringBuilder
        while ($true) {
            $sb.Clear() | Out-Null
            do {
                $res = $sock.ReceiveAsync([ArraySegment[byte]]$buf, [Threading.CancellationToken]::None).GetAwaiter().GetResult()
                $null = $sb.Append([Text.Encoding]::UTF8.GetString($buf, 0, $res.Count))
            } while (-not $res.EndOfMessage)
            $o = $sb.ToString() | ConvertFrom-Json
            if ($o.id -eq $script:id) { return $o }
        }
    }
    $null = Send 'Page.enable'
    $null = Send 'Emulation.setDeviceMetricsOverride' @{ width = 390; height = 844; deviceScaleFactor = 2; mobile = $true }
    $null = Send 'Page.navigate' @{ url = $Url }
    Start-Sleep -Milliseconds $WaitMs
    if ($Js) { $null = Send 'Runtime.evaluate' @{ expression = $Js; awaitPromise = $true; returnByValue = $true }; Start-Sleep -Milliseconds 1800 }
    $r = Send 'Page.captureScreenshot' @{ format = 'png'; captureBeyondViewport = $false }
    [IO.File]::WriteAllBytes($Out, [Convert]::FromBase64String($r.result.data))
    "saved $Out"
    $sock.Dispose()
}
finally {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue }
    Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'chrome.exe' -and $_.CommandLine -like "*$([IO.Path]::GetFileName($prof))*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
}
