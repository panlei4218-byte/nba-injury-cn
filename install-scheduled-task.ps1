$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$taskName = 'NBA Injury Local Sync'
$command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$repoRoot\run-sync.ps1`""
schtasks.exe /Create /TN $taskName /TR $command /SC HOURLY /MO 12 /F | Out-Host
Write-Host "Created task '$taskName'. It runs every 12 hours while this Windows account is available."
