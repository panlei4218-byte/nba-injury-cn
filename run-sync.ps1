$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDirectory = Join-Path $repoRoot 'logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
Push-Location $repoRoot
try {
  python .\scripts\collect_espn.py 2>&1 | Tee-Object -FilePath (Join-Path $logDirectory 'sync.log') -Append
  $changed = git status --porcelain -- data/espn-injuries.raw.json
  if ($changed) { git add data/espn-injuries.raw.json; git commit -m "data: update ESPN injuries"; git push origin main; "[$timestamp] Raw ESPN data pushed to GitHub." | Tee-Object -FilePath (Join-Path $logDirectory 'sync.log') -Append }
  else { "[$timestamp] No change; no GitHub push." | Tee-Object -FilePath (Join-Path $logDirectory 'sync.log') -Append }
} finally { Pop-Location }
