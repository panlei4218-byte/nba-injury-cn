param([switch]$ForcePush)
$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDirectory = Join-Path $repoRoot 'logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
$logFile = Join-Path $logDirectory ("sync-{0}.log" -f (Get-Date -Format 'yyyy-MM-dd'))
function Write-SyncLog([string]$Message) {
  $Message | Out-File -FilePath $logFile -Append -Encoding utf8
  Write-Host $Message
}
Push-Location $repoRoot
try {
  Write-SyncLog "[$timestamp] ===== Scheduled ESPN sync started ====="
  python .\scripts\collect_espn.py --log-file $logFile
  if ($LASTEXITCODE -ne 0) { throw "ESPN collector failed with exit code $LASTEXITCODE." }
  $changed = git status --porcelain -- data/espn-injuries.raw.json
  $shouldPush = [bool]$changed -or $ForcePush
  if ($shouldPush) {
    if ($changed) {
      Write-SyncLog "[$timestamp] Change detected; committing raw ESPN data."
      git add data/espn-injuries.raw.json
      git commit -m "data: update ESPN injuries" 2>&1 | ForEach-Object { Write-SyncLog $_ }
    } elseif ($ForcePush) {
      Write-SyncLog "[$timestamp] TEST MODE: forcing GitHub push despite unchanged ESPN data."
    }
    git push origin main 2>&1 | ForEach-Object { Write-SyncLog $_ }
    if ($LASTEXITCODE -ne 0) { throw "GitHub push failed with exit code $LASTEXITCODE." }
    Write-SyncLog "[$timestamp] Raw ESPN data pushed to GitHub."
  } else { Write-SyncLog "[$timestamp] No data change; no GitHub push." }
} catch {
  Write-SyncLog "[$timestamp] ERROR $($_.Exception.Message)"
  throw
} finally {
  Write-SyncLog "[$timestamp] ===== Scheduled ESPN sync finished ====="
  Pop-Location
}
