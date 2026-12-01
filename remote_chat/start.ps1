param([switch]$Tunnel, [int]$Port = 8795)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$pythonBin = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonBin)) {
    $env:OMS_MCP_PYTHON = (Get-Command python.exe -ErrorAction Stop).Source
    $pythonBin = 'C:\Users\agnieszka\Documents\Specjalista Allegro\.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $pythonBin)) { throw 'Zainstaluj środowisko z remote_chat/README.md.' }
$stateDirectory = Join-Path $projectRoot 'data\remote-chat'
New-Item -ItemType Directory -Path $stateDirectory -Force | Out-Null
$env:OMS_CHAT_PORT = "$Port"
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { throw "Port $Port jest już zajęty. Zatrzymaj poprzednią instancję przed przełączeniem." }
Start-Process -FilePath $pythonBin -ArgumentList '-m','remote_chat.app' -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $stateDirectory 'server.out.log') -RedirectStandardError (Join-Path $stateDirectory 'server.err.log')
if ($Tunnel) {
    & $pythonBin -m remote_chat.tunnel
}
Write-Output "Panel lokalny: http://127.0.0.1:$Port/"
