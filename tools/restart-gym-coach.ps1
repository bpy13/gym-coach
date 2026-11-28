# Restarts the gym coach bot through its scheduled task, then checks its log.
# Steps: refuse while Brian is messaging it (a message in the last 15 minutes) unless -Force;
# stop the task; end the process named in data\bot.pid and any other "-m gym_coach" python
# (Stop-ScheduledTask alone can leave python running); start the task; wait for "bot started"
# in data\bot.log; then watch the log for -WatchSeconds (default 180) for a traceback or an
# ERROR line, and check the process is still alive. Exit 0 when it serves cleanly, 1 if not.
# Usage: powershell -NoProfile -File tools\restart-gym-coach.ps1 [-Force] [-WatchSeconds 180]
param(
    [switch]$Force,
    [int]$WatchSeconds = 180,
    [int]$StartTimeoutSeconds = 120
)
$ErrorActionPreference = 'Stop'
$task = 'gym-coach-bot'
$project = Split-Path -Parent $PSScriptRoot
$data = Join-Path $project 'data'
$logPath = Join-Path $data 'bot.log'
$pidPath = Join-Path $data 'bot.pid'

function Get-LogLinesSince([string]$since) {
    # Log lines start "yyyy-MM-dd HH:mm:ss,mmm"; the text compare works on that form.
    if (-not (Test-Path $logPath)) { return @() }
    $lines = Get-Content -Path $logPath -Encoding UTF8 -Tail 2000
    $out = @()
    $keep = $false
    foreach ($line in $lines) {
        if ($line -match '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}') {
            $keep = ($line.Substring(0, 19) -ge $since)
        }
        if ($keep) { $out += $line }  # traceback lines have no stamp: they follow their line
    }
    return $out
}

function Get-BotProcesses {
    $found = @{}
    if (Test-Path $pidPath) {
        $id = (Get-Content $pidPath -Raw).Trim()
        if ($id -match '^\d+$') {
            $p = Get-CimInstance Win32_Process -Filter "ProcessId = $id" -ErrorAction SilentlyContinue
            if ($p -and $p.Name -like 'python*' -and $p.CommandLine -like '*gym_coach*') {
                $found[[int]$id] = $p
            }
        }
    }
    Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
        Where-Object { $_.CommandLine -like '*-m gym_coach*' } |
        ForEach-Object { $found[[int]$_.ProcessId] = $_ }
    return $found.Values
}

# 1. Not while he is messaging the bot (the log's last "received" line)
if (-not $Force -and (Test-Path $logPath)) {
    $last = Get-Content -Path $logPath -Encoding UTF8 -Tail 2000 |
        Where-Object { $_ -match ' received ' } | Select-Object -Last 1
    if ($last) {
        $when = [datetime]::ParseExact($last.Substring(0, 19), 'yyyy-MM-dd HH:mm:ss', $null)
        $ago = (Get-Date) - $when
        if ($ago.TotalMinutes -lt 15) {
            $minutes = [math]::Round($ago.TotalMinutes)
            Write-Output "Not restarted: his last message was $minutes minutes ago (mid-workout?). Use -Force to restart anyway."
            exit 1
        }
    }
}

# 2. Stop the task and every bot process
Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
foreach ($p in @(Get-BotProcesses)) {
    Write-Output "Ending bot process $($p.ProcessId)"
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
}
$deadline = (Get-Date).AddSeconds(20)
while (@(Get-BotProcesses).Count -gt 0) {
    if ((Get-Date) -gt $deadline) { Write-Output 'Not restarted: the old bot process did not end.'; exit 1 }
    Start-Sleep -Milliseconds 500
}

# 3. Start the task and wait for "bot started"
$since = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
Start-ScheduledTask -TaskName $task
$deadline = (Get-Date).AddSeconds($StartTimeoutSeconds)
$started = $false
while ((Get-Date) -lt $deadline) {
    if (Get-LogLinesSince $since | Where-Object { $_ -match 'bot started' }) { $started = $true; break }
    Start-Sleep -Seconds 2
}
if (-not $started) {
    Write-Output "Restart failed: no 'bot started' line within $StartTimeoutSeconds s. Log since ${since}:"
    Get-LogLinesSince $since | ForEach-Object { Write-Output "  $_" }
    exit 1
}
$botPid = (Get-Content $pidPath -Raw).Trim()
Write-Output "Bot started (pid $botPid) at $since; watching the log for $WatchSeconds s"

# 4. Watch: no traceback or ERROR line, and the process stays alive
$deadline = (Get-Date).AddSeconds($WatchSeconds)
while ((Get-Date) -lt $deadline) {
    $bad = Get-LogLinesSince $since | Where-Object { $_ -match 'Traceback| ERROR ' }
    if ($bad) {
        Write-Output 'Restart failed: an error in the log:'
        Get-LogLinesSince $since | ForEach-Object { Write-Output "  $_" }
        exit 1
    }
    if (@(Get-BotProcesses).Count -eq 0) {
        Write-Output 'Restart failed: the bot process ended.'
        Get-LogLinesSince $since | ForEach-Object { Write-Output "  $_" }
        exit 1
    }
    Start-Sleep -Seconds 5
}
Write-Output "OK: the bot has served for $WatchSeconds s with no error. Log since ${since}:"
Get-LogLinesSince $since | ForEach-Object { Write-Output "  $_" }
exit 0
