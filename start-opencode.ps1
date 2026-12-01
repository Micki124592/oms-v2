param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$OpenCodeArguments
)
$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    & py -X utf8 (Join-Path $PSScriptRoot 'tools\local_models\client.py') opencode @OpenCodeArguments
    $agentExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $agentExitCode
