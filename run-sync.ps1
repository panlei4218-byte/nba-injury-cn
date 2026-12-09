$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDirectory = Join-Path $repoRoot 'logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
$logFile = Join-Path $logDirectory 'sync.log'
Push-Location $repoRoot
try {
  "[$timestamp] ===== Scheduled ESPN sync started =====" | Tee-Object -FilePath $logFile -Append
  python .\scripts\collect_espn.py --log-file $logFile
  if ($LASTEXITCODE -ne 0) { throw "ESPN collector failed with exit code $LASTEXITCODE." }
  $changed = git status --porcelain -- data/espn-injuries.raw.json
  if ($changed) {
    "[$timestamp] Change detected; committing raw ESPN data." | Tee-Object -FilePath $logFile -Append
    git add data/espn-injuries.raw.json
    git commit -m "data: update ESPN injuries" 2>&1 | Tee-Object -FilePath $logFile -Append
    git push origin main 2>&1 | Tee-Object -FilePath $logFile -Append
    if ($LASTEXITCODE -ne 0) { throw "GitHub push failed with exit code $LASTEXITCODE." }
    "[$timestamp] Raw ESPN data pushed to GitHub." | Tee-Object -FilePath $logFile -Append
  } else { "[$timestamp] No data change; no GitHub push." | Tee-Object -FilePath $logFile -Append }
} catch {
  "[$timestamp] ERROR $($_.Exception.Message)" | Tee-Object -FilePath $logFile -Append
  throw
} finally {
  "[$timestamp] ===== Scheduled ESPN sync finished =====" | Tee-Object -FilePath $logFile -Append
  Pop-Location
}
