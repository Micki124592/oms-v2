param(
    [ValidateSet('stdio', 'streamable-http')][string]$Transport = 'stdio',
    [int]$Port = 8799,
    [string]$Channels = 'allegro,empik,aliexpress,emag,erli,mediaexpert,vonhalsky,sellasist,chatwoot,temu'
)
$ErrorActionPreference = 'Stop'
$omsPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $omsPython)) { $omsPython = 'python' }
Push-Location -LiteralPath $PSScriptRoot
try {
    & $omsPython -m oms serve --transport $Transport --port $Port --channels $Channels
    $omsExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $omsExitCode
