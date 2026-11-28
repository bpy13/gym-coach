# Watcher: restarts the gym coach bot if its process is gone. Run every 5 minutes and at log-on
# by the scheduled task `gym-coach-watch` (see tools\register-gym-coach-watch.ps1).
# Alive = the process named in data\bot.pid exists and is a python running gym_coach. (The bot
# logs only when something happens, so a quiet log is normal and is not used as a signal.)
# Dead -> calls tools\restart-gym-coach.ps1 -Force (a dead bot cannot be mid-workout).
# One line per run goes to data\watch.log: "alive", "restarted" or "restart failed".
# -CheckOnly prints ALIVE or DEAD and changes nothing (used by the tests).
# -Project and -RestartScript are overrides for the tests.
param(
    [switch]$CheckOnly,
    [string]$Project = (Split-Path -Parent $PSScriptRoot),
    [string]$RestartScript = (Join-Path $PSScriptRoot 'restart-gym-coach.ps1')
)
$ErrorActionPreference = 'Stop'
$data = Join-Path $Project 'data'
$pidPath = Join-Path $data 'bot.pid'
$watchLog = Join-Path $data 'watch.log'

function Test-BotAlive {
    if (-not (Test-Path $pidPath)) { return $false }
    $id = (Get-Content $pidPath -Raw).Trim()
    if ($id -notmatch '^\d+$') { return $false }
    $p = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
    return [bool]($p -and $p.Name -like 'python*' -and $p.CommandLine -like '*gym_coach*')
}

function Write-WatchLog([string]$text) {
    New-Item -ItemType Directory -Force -Path $data | Out-Null
    $line = '{0} {1}' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss'), $text
    Add-Content -Path $watchLog -Value $line -Encoding UTF8
    # keep the file small: the last 500 lines
    $all = @(Get-Content -Path $watchLog -Encoding UTF8)
    if ($all.Count -gt 1000) { $all | Select-Object -Last 500 | Set-Content -Path $watchLog -Encoding UTF8 }
}

$alive = Test-BotAlive
if ($CheckOnly) { if ($alive) { 'ALIVE' } else { 'DEAD' }; exit 0 }
if ($alive) { Write-WatchLog 'alive'; exit 0 }

Write-WatchLog 'bot not running; restarting'
& powershell -NoProfile -File $RestartScript -Force -WatchSeconds 30 | Out-Null
if ($LASTEXITCODE -eq 0) { Write-WatchLog 'restarted'; exit 0 }
Write-WatchLog "restart failed (exit $LASTEXITCODE); see data\bot.log"
exit 1
