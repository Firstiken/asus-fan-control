#Requires -Version 5.1
<#
    ASUS Fan Control - installer for the standalone ASUSFanControl.exe build.
    Registers the SYSTEM scheduled task (ASUSFanControl.exe --service) and creates a desktop shortcut.
    Usage: put ASUSFanControl.exe next to this script and run it (it requests elevation itself).
#>
[CmdletBinding()]
param(
    [string]$ExePath = ""
)

$ErrorActionPreference = "Stop"

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Admin)) {
    $argLine = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($ExePath) { $argLine += " -ExePath `"$ExePath`"" }
    Start-Process -FilePath "powershell.exe" -ArgumentList $argLine -Verb RunAs
    exit 0
}

$TaskName = "AsusFanService"
$LegacyTaskNames = @("AsusFanControlDaemon")
if (-not $ExePath) { $ExePath = Join-Path $PSScriptRoot "ASUSFanControl.exe" }
if (-not (Test-Path -LiteralPath $ExePath)) {
    throw "ASUSFanControl.exe not found: $ExePath. Put it next to this script or pass -ExePath C:\Path\ASUSFanControl.exe"
}
$ExePath = (Resolve-Path -LiteralPath $ExePath).Path
$Dir = Split-Path -Parent $ExePath
$DataDir = Join-Path $Dir "data"
$StatusFile = Join-Path $DataDir "status.json"
$CommandFile = Join-Path $DataDir "command.json"
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
Write-Host "Executable: $ExePath"

# 1) Stop an existing service cleanly (it releases the fans back to EC auto on exit)
if (Test-Path -LiteralPath $StatusFile) {
    try {
        $old = Get-Content -LiteralPath $StatusFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $oldPid = [int]$old.pid
        $oldAge = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [long]$old.ts
        $oldProc = $null
        if ($oldPid -gt 0) { $oldProc = Get-Process -Id $oldPid -ErrorAction SilentlyContinue }
        if ($oldAge -le 15 -and $oldProc -and $oldProc.ProcessName -match 'python|ASUSFanControl') {
            $seq = ([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() * 1000000) + 999999
            $cmd = @{ seq = $seq; shutdown = $true } | ConvertTo-Json -Compress
            [IO.File]::WriteAllText($CommandFile, $cmd, (New-Object Text.UTF8Encoding($false)))
            $deadline = (Get-Date).AddSeconds(5)
            while ((Get-Date) -lt $deadline) {
                if (-not (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) { break }
                Start-Sleep -Milliseconds 200
            }
            if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) {
                Write-Warning "Old service did not exit by itself, terminating PID $oldPid"
                Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
            }
        }
    } catch { }
}
# Leftover service processes from a previous version (source install or an older copy of the exe)
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'fan_(daemon|service)\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name='ASUSFanControl.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match '--service' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
foreach ($oldTask in @($LegacyTaskNames + $TaskName)) {
    Stop-ScheduledTask -TaskName $oldTask -ErrorAction SilentlyContinue | Out-Null
    Unregister-ScheduledTask -TaskName $oldTask -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
}
Remove-Item -LiteralPath $CommandFile -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $StatusFile -Force -ErrorAction SilentlyContinue

# 2) Make sure ASUS System Analysis service is running (it starts the AsusSAIO driver)
foreach ($svc in @("ASUSSystemAnalysis", "ASUSSystemDiagnosis")) {
    try {
        $s = Get-Service -Name $svc -ErrorAction Stop
        if ($s.Status -ne "Running") { Start-Service -Name $svc -ErrorAction SilentlyContinue }
    } catch { }
}
Start-Sleep -Seconds 2

# 3) Register SYSTEM scheduled task (AtStartup + minute keep-alive; singleton mutex prevents duplicates)
$Action = New-ScheduledTaskAction -Execute $ExePath -Argument "--service" -WorkingDirectory $Dir
$TriggerStartup = New-ScheduledTaskTrigger -AtStartup
$TriggerRepeat = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(1)) -RepetitionInterval (New-TimeSpan -Minutes 1) -RepetitionDuration (New-TimeSpan -Days 3650)
$Principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger @($TriggerStartup, $TriggerRepeat) `
    -Principal $Principal -Settings $Settings -Force `
    -Description "ASUS Fan Service (SYSTEM) - background fan control for ASUS Fan Control via AsusSAIO" | Out-Null
Start-ScheduledTask -TaskName $TaskName

# 4) Wait for the service to connect
$deadline = (Get-Date).AddSeconds(40)
$connected = $false
$lastStatus = $null
while ((Get-Date) -lt $deadline) {
    if (Test-Path -LiteralPath $StatusFile) {
        try {
            $st = Get-Content -LiteralPath $StatusFile -Raw -Encoding UTF8 | ConvertFrom-Json
            $lastStatus = $st
            $age = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [long]$st.ts
            if ($age -le 4 -and $st.connected) { $connected = $true; break }
        } catch { }
    }
    Start-Sleep -Milliseconds 500
}

# 5) Desktop shortcut for the GUI
try {
    $ws = New-Object -ComObject WScript.Shell
    $desktop = [Environment]::GetFolderPath("Desktop")
    $lnkPath = Join-Path $desktop "ASUS Fan Control.lnk"
    $lnk = $ws.CreateShortcut($lnkPath)
    $lnk.TargetPath = $ExePath
    $lnk.Arguments = ""
    $lnk.WorkingDirectory = $Dir
    $lnk.IconLocation = "$ExePath,0"
    $lnk.Description = "ASUS Fan Control"
    $lnk.Save()
    Write-Host "Shortcut: $lnkPath"
} catch {
    Write-Warning "Could not create desktop shortcut: $($_.Exception.Message)"
}

Write-Host ""
if ($connected) {
    $eff = $lastStatus.effective
    Write-Host "INSTALL OK: ASUS Fan Service is running as SYSTEM from ASUSFanControl.exe (mode=$($lastStatus.mode), state=$eff, CPU=$($lastStatus.cpu_temp)C, fans=$($lastStatus.cpu_rpm)/$($lastStatus.gpu_rpm) RPM)." -ForegroundColor Green
} else {
    Write-Host "Task registered, but ASUS Fan Service has not reported connected yet." -ForegroundColor Yellow
    if ($lastStatus) { Write-Host ("Last status: connected={0} effective={1} error={2}" -f $lastStatus.connected, $lastStatus.effective, $lastStatus.last_error) }
    Write-Host "Check $DataDir\service.log"
    exit 1
}
