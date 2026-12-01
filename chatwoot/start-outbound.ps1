param([switch]$Enable)
$ErrorActionPreference = 'Stop'
$omsRoot = Split-Path -Parent $PSScriptRoot
$pythonBin = Join-Path $omsRoot '.venv/Scripts/python.exe'
if (!(Test-Path -LiteralPath $pythonBin)) { $pythonBin = (Get-Command python.exe).Source }
Push-Location -LiteralPath $omsRoot
try { $outboxData = & $pythonBin -c "from oms.config import existing_data; print(existing_data('chatwoot-outbound'))" }
finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw 'Nie udało się rozpoznać stanu kolejki.' }
New-Item -ItemType Directory -Force -Path $outboxData | Out-Null
$pidFile = Join-Path $outboxData 'worker.pid'
if (Test-Path -LiteralPath $pidFile) {
    $previousPid = [int](Get-Content -LiteralPath $pidFile -Raw)
    if (Get-Process -Id $previousPid -ErrorAction SilentlyContinue) {
        throw "Proces modułu odpowiedzi już działa (PID $previousPid)."
    }
}
$outboxArgs = @('-u', (Join-Path $PSScriptRoot 'outbound_worker.py'), '--watch', '--interval', '15')
if ($Enable) { $outboxArgs += '--enable' }
$quotedArgs = $outboxArgs | ForEach-Object { '"' + $_ + '"' }
$process = Start-Process -FilePath $pythonBin `
    -ArgumentList $quotedArgs -WorkingDirectory $omsRoot -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $outboxData 'worker.stdout.log') `
    -RedirectStandardError (Join-Path $outboxData 'worker.stderr.log') -PassThru
$process.Id | Set-Content -Encoding ascii (Join-Path $outboxData 'worker.pid')
Write-Output "Uruchomiono moduł odpowiedzi. PID: $($process.Id)"
