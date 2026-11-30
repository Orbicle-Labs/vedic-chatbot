# The nightly run (task D3.1), for the Answer laptop until the server exists (#46).
#
# It starts Postgres and Qdrant if they are down, then runs smoke on the mini library (the one
# paid step, at most 2.50 US dollars), exact-v0 on the full library and the gate's replay. The
# morning report goes to ../vedic-local/reports/d/nightly/<date>.md and this script's output to
# <date>.log beside it. Numbers and IDs only.
#
# When: 05:45 India time (00:15 UTC), just after the gateway's daily cap starts again, so the
# night's run never meets a day's cap that the day's work has used up.
#
# Registering it is a system setting and spends every night, so only a person does it, once,
# from this folder, in PowerShell:
#
#   $run = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PWD\infra\nightly.ps1`"" -WorkingDirectory "$PWD"
#   $at = New-ScheduledTaskTrigger -Daily -At "05:45"
#   $when = New-ScheduledTaskSettingsSet -StartWhenAvailable -WakeToRun -ExecutionTimeLimit (New-TimeSpan -Hours 2)
#   Register-ScheduledTask -TaskName "vedic-nightly" -Action $run -Trigger $at -Settings $when
#
# To stop it: Unregister-ScheduledTask -TaskName "vedic-nightly"

$ErrorActionPreference = "Continue"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
$day = (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd")
$folder = Join-Path (Split-Path -Parent $repo) "vedic-local\reports\d\nightly"
New-Item -ItemType Directory -Force -Path $folder | Out-Null
Start-Transcript -Path (Join-Path $folder "$day.log") -Append | Out-Null

uv run poe up
uv run vedic eval nightly --max-usd 2.5
$code = $LASTEXITCODE

Stop-Transcript | Out-Null
exit $code
