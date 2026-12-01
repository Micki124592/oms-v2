param([switch]$Up)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $python)) { $python = (Get-Command python.exe).Source }
Push-Location -LiteralPath $root
try {
    $envFile = & $python -c "from oms.config import existing_root; print(existing_root() / 'chatwoot' / '.env')"
    if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $envFile)) { throw 'Nie znaleziono konfiguracji Chatwoot.' }
    $previous = $env:OMS_CHATWOOT_ENV
    $env:OMS_CHATWOOT_ENV = $envFile
    try {
        $compose = Join-Path $PSScriptRoot 'compose.yaml'
        $composeArgs = @('compose','--env-file',$envFile,'-f',$compose)
        if ($Up) { docker @composeArgs up -d } else { docker @composeArgs ps -a }
        if ($LASTEXITCODE -ne 0) { throw 'Polecenie Docker Compose nie powiodło się.' }
    } finally { $env:OMS_CHATWOOT_ENV = $previous }
} finally { Pop-Location }
