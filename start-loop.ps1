param(
  [ValidateRange(1, 168)]
  [int]$IntervalHours = 12,
  [switch]$RunOnce
)

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$logDirectory = Join-Path $repoRoot 'logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$logFile = Join-Path $logDirectory ("loop-{0}.log" -f (Get-Date -Format 'yyyy-MM-dd'))

function Write-LoopLog([string]$Message) {
  $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message
  $line | Out-File -FilePath $logFile -Append -Encoding utf8
  Write-Host $line
}

Write-Host ''
Write-Host 'NBA 伤停自动同步已启动。按 Ctrl+C 可停止；最小化窗口不会停止。' -ForegroundColor Cyan
Write-Host "同步间隔：每 $IntervalHours 小时；循环日志：$logFile" -ForegroundColor Cyan

while ($true) {
  $nextRunAt = (Get-Date).AddHours($IntervalHours)
  Write-LoopLog '开始执行 ESPN 伤停同步。'

  try {
    & (Join-Path $repoRoot 'run-sync.ps1')
    Write-LoopLog '本次同步完成。'
  } catch {
    Write-LoopLog "本次同步失败：$($_.Exception.Message)"
  }

  if ($RunOnce) {
    Write-LoopLog '单次模式完成，程序退出。'
    break
  }

  Write-LoopLog ("下次同步时间：{0}" -f $nextRunAt.ToString('yyyy-MM-dd HH:mm:ss'))
  while ((Get-Date) -lt $nextRunAt) {
    $remaining = [Math]::Ceiling(($nextRunAt - (Get-Date)).TotalSeconds)
    Start-Sleep -Seconds ([Math]::Min(60, [Math]::Max(1, $remaining)))
  }
}
