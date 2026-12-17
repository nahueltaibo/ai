# Windows counterpart of install_daily.sh: registers (or with -Remove, deletes) a daily Task Scheduler job.
# Usage: scripts\install_daily.ps1 [-At 08:30] [-Remove]
param([string]$At = "08:30", [switch]$Remove)
$name = "Grocery savings daily deals"
if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false; "Removed daily deal check."; return }
$cmd = Join-Path $PSScriptRoot "run_daily.cmd"
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$cmd`""
$trigger = New-ScheduledTaskTrigger -Daily -At $At
# StartWhenAvailable: a run missed while the PC was asleep or off happens at next wake.
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
  -Principal $principal -Description "grocery-savings skill: deals check --email" -Force | Out-Null
"Daily deal check at $At. Log: $env:USERPROFILE\Grocery\deals.log"
