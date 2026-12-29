#Requires -Version 5.1
<#
    ASUS Fan Control - uninstaller for the standalone ASUSFanControl.exe build.
    Stops ASUS Fan Service (returns fans to BIOS auto), removes the scheduled task, desktop shortcut and data.
#>
[CmdletBinding()]
param(
    [string]$Dir = "",
    [switch]$KeepData
)

$ErrorActionPreference = "Stop"

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Admin)) {
    $argLine = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($Dir) { $argLine += " -Dir `"$Dir`"" }
    if ($KeepData) { $argLine += " -KeepData" }
    Start-Process -FilePath "powershell.exe" -ArgumentList $argLine -Verb RunAs
    exit 0
}

$TaskName = "AsusFanService"
$LegacyTaskNames = @("AsusFanControlDaemon")
if (-not $Dir) { $Dir = $PSScriptRoot }
$Dir = (Resolve-Path -LiteralPath $Dir).Path
$DataDir = Join-Path $Dir "data"
$StatusFile = Join-Path $DataDir "status.json"
$CommandFile = Join-Path $DataDir "command.json"

# 1) Ask ASUS Fan Service to release the fans back to EC auto and exit
if (Test-Path -LiteralPath $StatusFile) {
    try {
        $st = Get-Content -LiteralPath $StatusFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $oldPid = [int]$st.pid
        $oldAge = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [long]$st.ts
        $oldProc = $null
        if ($oldPid -gt 0) { $oldProc = Get-Process -Id $oldPid -ErrorAction SilentlyContinue }
        if ($oldAge -le 15 -and $oldProc -and $oldProc.ProcessName -match 'python|ASUSFanControl') {
            $seq = ([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() * 1000000) + 999999
            $cmd = @{ seq = $seq; shutdown = $true } | ConvertTo-Json -Compress
            [IO.File]::WriteAllText($CommandFile, $cmd, (New-Object Text.UTF8Encoding($false)))
            Write-Host "Asked ASUS Fan Service (PID $oldPid) to stop and return fans to BIOS auto..."
            $deadline = (Get-Date).AddSeconds(5)
            while ((Get-Date) -lt $deadline) {
                if (-not (Get-Process -Id $oldPid -ErrorAction SilentlyContinue)) { break }
                Start-Sleep -Milliseconds 200
            }
            if (Get-Process -Id $oldPid -ErrorAction SilentlyContinue) {
                Write-Warning "Service did not exit by itself, terminating PID $oldPid"
                Stop-Process -Id $oldPid -Force -ErrorAction SilentlyContinue
            }
        } else {
            Write-Host "No running service found in status file."
        }
    } catch {
        Write-Warning "Could not stop service via command file: $($_.Exception.Message)"
    }
}

# 2) Remove scheduled task(s) (including legacy names and a source-install python service)
$remaining = @()
foreach ($tn in @($LegacyTaskNames + $TaskName)) {
    Stop-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue | Out-Null
    Unregister-ScheduledTask -TaskName $tn -Confirm:$false -ErrorAction SilentlyContinue | Out-Null
    Start-Sleep -Milliseconds 200
    if (Get-ScheduledTask -TaskName $tn -ErrorAction SilentlyContinue) { $remaining += $tn }
}
if ($remaining.Count -gt 0) {
    Write-Warning ("Scheduled task(s) still exist: " + ($remaining -join ", "))
} else {
    Write-Host "Scheduled task removed."
}
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'fan_(daemon|service)\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name='ASUSFanControl.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match '--service' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# 3) Remove desktop shortcut
try {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $lnk = Join-Path $desktop "ASUS Fan Control.lnk"
    if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force; Write-Host "Desktop shortcut removed." }
} catch { }

# 4) Remove runtime data
if (-not $KeepData -and (Test-Path -LiteralPath $DataDir)) {
    Remove-Item -LiteralPath $DataDir -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "Runtime data removed."
}

Write-Host "UNINSTALL OK. Fans are back under BIOS/EC control." -ForegroundColor Green
