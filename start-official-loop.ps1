param([switch]$Once)
$ErrorActionPreference = 'Stop'
$env:PYTHONIOENCODING = 'utf-8'
$logDirectory = Join-Path $PSScriptRoot 'logs'
New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
$checkout = Join-Path $logDirectory 'official-publisher'
$runGuard = New-Object System.Threading.Mutex($false, 'Local\NBAOfficialInjuryPublisher')
try {
    try { $ownsGuard = $runGuard.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $ownsGuard = $true }
    if (-not $ownsGuard) {
        Write-Host 'NBA 官方伤病同步已经在运行。'
        return
    }

    function Invoke-CheckedGit {
        & git -c http.version=HTTP/1.1 @args
        if ($LASTEXITCODE -ne 0) { throw "Git $($args[0]) 执行失败，退出码 $LASTEXITCODE。" }
    }

    function Write-LoopStatus([string]$text) {
        $line = "[{0:yyyy-MM-dd HH:mm:ss}] {1}" -f (Get-Date), $text
        Write-Host $line
        $logPath = Join-Path $logDirectory ('official-{0:yyyy-MM-dd}.log' -f (Get-Date))
        Add-Content -LiteralPath $logPath -Encoding UTF8 -Value $line
    }

    $bundledPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
    $python = if (Test-Path -LiteralPath $bundledPython) { $bundledPython } else { (Get-Command python).Source }
    & $python -c 'import pdfplumber; from zoneinfo import ZoneInfo; ZoneInfo("America/New_York")'
    if ($LASTEXITCODE -ne 0) {
        & $python -m pip install 'pdfplumber>=0.11,<0.12' tzdata
        if ($LASTEXITCODE -ne 0) { throw '无法安装官方报告的解析依赖。' }
    }

    Write-Host 'NBA 官方伤病同步，每 15 分钟找一次官网最新报告。'
    do {
        $tick = [System.Diagnostics.Stopwatch]::StartNew()
        try {
            Write-LoopStatus '开始查找最新官方报告。'
            if (-not (Test-Path -LiteralPath (Join-Path $checkout '.git'))) {
                $remote = & git -C $PSScriptRoot remote get-url origin
                if ($LASTEXITCODE -ne 0 -or -not $remote) { throw '无法读取发布仓库地址。' }
                Invoke-CheckedGit clone --branch main -- $remote $checkout
            }

            Invoke-CheckedGit -C $checkout pull --rebase origin main
            Push-Location -LiteralPath $checkout
            try {
                $out = & $python .\scripts\collect_official.py
                if ($LASTEXITCODE -ne 0) { throw '读取或解析官方伤病报告失败。' }
                foreach ($line in $out) { Write-LoopStatus $line }
                $rawFile = 'data/official-injury-report.raw.json'
                if (& git status --porcelain -- $rawFile) {
                    Invoke-CheckedGit add -- $rawFile
                    Invoke-CheckedGit -c 'user.name=NBA Official Injury Sync' -c 'user.email=official-injury-sync@users.noreply.github.com' commit --only -m 'data: queue latest NBA official injury report' -- $rawFile
                }
                $pending = & git log --oneline origin/main..HEAD
                if ($pending) {
                    Invoke-CheckedGit push origin HEAD:main
                    Write-LoopStatus '已提交到 GitHub，自动补译后更新网页。'
                }
            } finally {
                Pop-Location
            }
        } catch {
            Write-LoopStatus "$($_.Exception.Message) 下轮继续重试。"
            if ($Once) { exit 1 }
        }
        if (-not $Once) { Start-Sleep -Seconds ([Math]::Max(1, [Math]::Ceiling(900 - $tick.Elapsed.TotalSeconds))) }
    } while (-not $Once)
} finally {
    if ($ownsGuard) { $runGuard.ReleaseMutex() }
    $runGuard.Dispose()
}
