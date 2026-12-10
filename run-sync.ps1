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

function Invoke-SyncGit {
  $ErrorActionPreference = 'Continue'
  $PSNativeCommandUseErrorActionPreference = $false
  $output = & git @args 2>&1
  $gitExitCode = $LASTEXITCODE
  if ($gitExitCode -ne 0) {
    foreach ($line in $output) { Write-SyncLog ([string]$line) }
    throw "git $($args[0]) failed with exit code $gitExitCode."
  }
  foreach ($line in $output) { [string]$line }
}

Push-Location $repoRoot
try {
  Write-SyncLog "[$timestamp] ===== Scheduled ESPN sync started ====="
  if ((Invoke-SyncGit branch --show-current) -ne 'main') {
    throw 'Switch to the main branch before syncing injury data.'
  }
  python .\scripts\collect_espn.py --log-file $logFile
  if ($LASTEXITCODE -ne 0) { throw "ESPN collector failed with exit code $LASTEXITCODE." }
  $rawPath = 'data/espn-injuries.raw.json'
  $changed = Invoke-SyncGit status --porcelain -- $rawPath
  if ($changed) {
    Write-SyncLog "[$timestamp] Change detected; committing raw ESPN data."
    Invoke-SyncGit add -- $rawPath | ForEach-Object { Write-SyncLog $_ }
    Invoke-SyncGit commit -m 'data: update ESPN injuries' --only -- $rawPath | ForEach-Object { Write-SyncLog $_ }
  }

  $pending = Invoke-SyncGit rev-list --count origin/main..HEAD
  if ([int]$pending -gt 0 -or $ForcePush) {
    Write-SyncLog "[$timestamp] Checking GitHub before push; $pending local commit(s) pending."
    Invoke-SyncGit fetch origin main | ForEach-Object { Write-SyncLog $_ }

    $remoteCommits = Invoke-SyncGit rev-list --count HEAD..origin/main
    if ([int]$remoteCommits -gt 0) {
      $remoteFiles = Invoke-SyncGit log --format= --name-only HEAD..origin/main
      $generatedFiles = @('data/injuries.json', 'data/translation-cache.json')
      $otherFiles = @($remoteFiles | Where-Object { $_ -and $_ -notin $generatedFiles })
      if ($otherFiles.Count -gt 0) {
        throw "GitHub changed files outside the generated translations. Local commits were kept. Review: $($otherFiles -join ', ')"
      }

      $localFiles = Invoke-SyncGit diff --name-only origin/main...HEAD
      $overlap = @($localFiles | Where-Object { $_ -in $remoteFiles })
      if ($overlap.Count -gt 0) {
        throw "Local and GitHub changes overlap. Local commits were kept. Review: $($overlap -join ', ')"
      }

      Invoke-SyncGit merge --no-edit origin/main | ForEach-Object { Write-SyncLog $_ }
    }

    Invoke-SyncGit push origin main | ForEach-Object { Write-SyncLog $_ }
    Write-SyncLog "[$timestamp] Raw ESPN data pushed to GitHub."
  } else { Write-SyncLog "[$timestamp] No local commits to push." }
} catch {
  Write-SyncLog "[$timestamp] ERROR $($_.Exception.Message)"
  throw
} finally {
  Write-SyncLog "[$timestamp] ===== Scheduled ESPN sync finished ====="
  Pop-Location
}
