# Registers (or, with -Remove, deletes) the scheduled task `gym-coach-watch` for the current
# user: runs tools\watch-gym-coach.ps1 at log-on and every 5 minutes, no admin rights, no
# window (conhost --headless), no sound. Usage:
#   powershell -NoProfile -File tools\register-gym-coach-watch.ps1 [-Remove]
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$name = 'gym-coach-watch'
if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Write-Output "Removed task $name"
    exit 0
}
$script = Join-Path $PSScriptRoot 'watch-gym-coach.ps1'
$action = New-ScheduledTaskAction -Execute 'conhost.exe' `
    -Argument "--headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$script`""
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date).Date `
    -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -Hidden `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" `
    -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($logon, $repeat) `
    -Settings $settings -Principal $principal -Force | Out-Null
Write-Output "Registered task $name"
