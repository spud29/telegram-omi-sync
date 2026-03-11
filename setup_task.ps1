# setup_task.ps1 — Register a Windows Task Scheduler job for telegram-omi-sync
# Run this once from an elevated (Administrator) PowerShell prompt.

$ErrorActionPreference = "Stop"

$TaskName   = "TelegramOmiSync"
$ScriptDir  = Split-Path -Parent $MyInvocation.MyCommand.Definition
$PythonExe  = (Get-Command python).Source  # uses whichever python is on PATH
$SyncScript = Join-Path $ScriptDir "sync.py"
$LogFile    = Join-Path $ScriptDir "sync.log"

# 11:55 PM CST = 05:55 UTC next day (CST is UTC-6)
# Task Scheduler uses local time, so we just set 11:55 PM.
$TriggerTime = "11:55 PM"

Write-Host "Task Name   : $TaskName"
Write-Host "Python      : $PythonExe"
Write-Host "Script      : $SyncScript"
Write-Host "Log File    : $LogFile"
Write-Host "Trigger     : Daily at $TriggerTime"
Write-Host ""

# Build the action — run python sync.py and tee output to a log file
$Action = New-ScheduledTaskAction `
    -Execute $PythonExe `
    -Argument "`"$SyncScript`"" `
    -WorkingDirectory $ScriptDir

# Daily trigger at 11:55 PM local time
$Trigger = New-ScheduledTaskTrigger -Daily -At $TriggerTime

# Settings: run whether or not user is logged on, don't stop if on battery
$Settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 15)

# Use current user principal — runs in the user's context so the .session file works
$Principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType S4U -RunLevel Limited

# Remove old task if it exists
$existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "Removing existing task '$TaskName'..."
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
}

# Register the task
Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Principal $Principal `
    -Description "Sync Telegram conversations to Omi nightly at 11:55 PM CST"

Write-Host ""
Write-Host "Task '$TaskName' registered successfully."
Write-Host "To test it right now:  schtasks /run /tn $TaskName"
Write-Host "To remove it later:   Unregister-ScheduledTask -TaskName $TaskName"
