param([int]$Port = 8798)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$stateRoot = Join-Path $projectRoot 'data\admin-panel'
New-Item -ItemType Directory -Path $stateRoot -Force | Out-Null
$pythonBin = (Get-Command python.exe -ErrorAction Stop).Source
$existing = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    throw "Port $Port jest już zajęty. Zatrzymaj poprzedni panel lub wybierz inny port."
} else {
    Start-Process -FilePath $pythonBin -ArgumentList '-m','admin_panel','--port',"$Port" -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $stateRoot 'server.out.log') -RedirectStandardError (Join-Path $stateRoot 'server.err.log') | Out-Null
    $ready = $false
    for ($probeIndex = 0; $probeIndex -lt 30; $probeIndex++) {
        Start-Sleep -Milliseconds 250
        try {
            $response = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200 -and $response.Content -match 'OMS Control') { $ready = $true; break }
        } catch {}
    }
    if (-not $ready) { throw 'Panel nie uruchomil sie. Sprawdz data/admin-panel/server.err.log.' }
}
Write-Output "OMS Control: http://127.0.0.1:$Port/"
