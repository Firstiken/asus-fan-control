#Requires -Version 5.1
<#
    ASUS Fan Control - installer.
    Registers the SYSTEM scheduled task for fan_service.py (ASUS Fan Service) and creates a desktop shortcut for the GUI.
    Run from an elevated PowerShell (the script will ask for elevation itself).
#>
[CmdletBinding()]
param(
    [string]$PythonPath = ""
)

$ErrorActionPreference = "Stop"

function Test-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    return $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Admin)) {
    $argLine = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    if ($PythonPath) { $argLine += " -PythonPath `"$PythonPath`"" }
    Start-Process -FilePath "powershell.exe" -ArgumentList $argLine -Verb RunAs
    exit 0
}

$TaskName = "AsusFanService"
$LegacyTaskNames = @("AsusFanControlDaemon")
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Service = Join-Path $Dir "fan_service.py"
$Gui = Join-Path $Dir "fan_gui.py"
$DataDir = Join-Path $Dir "data"
$StatusFile = Join-Path $DataDir "status.json"
$CommandFile = Join-Path $DataDir "command.json"
$ConfigFile = Join-Path $DataDir "config.json"
$IconFile = Join-Path $Dir "fan.ico"

if (-not (Test-Path -LiteralPath $Service) -or -not (Test-Path -LiteralPath $Gui)) {
    throw "fan_service.py / fan_gui.py not found in $Dir"
}

function Find-Python {
    param([string]$Hint)
    $cands = New-Object System.Collections.Generic.List[string]
    if ($Hint) { $cands.Add($Hint) }
    $local = $env:LOCALAPPDATA
    foreach ($ver in @("Python313", "Python312", "Python311", "Python310")) {
        $cands.Add((Join-Path $local "Programs\Python\$ver\pythonw.exe"))
    }
    foreach ($base in @("C:\Python313", "C:\Python312", "C:\Python311", "C:\Python310", "C:\Program Files\Python312", "C:\Program Files\Python311")) {
        $cands.Add((Join-Path $base "pythonw.exe"))
    }
    $cmd = Get-Command pythonw.exe -ErrorAction SilentlyContinue
    if ($cmd) { $cands.Add($cmd.Source) }
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        $w = Join-Path (Split-Path -Parent $cmd.Source) "pythonw.exe"
        $cands.Add($w)
    }
    foreach ($c in $cands) {
        if (-not $c) { continue }
        $c = $c.Trim('"')
        if ($c -match '(?i)python\.exe$') { $c = Join-Path (Split-Path -Parent $c) "pythonw.exe" }
        if (Test-Path -LiteralPath $c) { return $c }
    }
    return $null
}

$Pythonw = Find-Python -Hint $PythonPath
if (-not $Pythonw) {
    throw "Python 3 (pythonw.exe) not found. Install Python 3.10+ or pass -PythonPath C:\Path\python.exe"
}
$PythonExe = Join-Path (Split-Path -Parent $Pythonw) "python.exe"
Write-Host "Python: $Pythonw"

# Check tkinter availability (needed by the GUI only)
if (Test-Path -LiteralPath $PythonExe) {
    & $PythonExe -c "import tkinter" 2>$null
    if ($LASTEXITCODE -ne 0) { Write-Warning "Python tkinter module not found - the GUI may not start." }
    & $PythonExe -c "import ast,sys; [ast.parse(open(p,encoding='utf-8').read()) for p in sys.argv[1:]]" $Service $Gui (Join-Path $Dir "fan_core.py") (Join-Path $Dir "fan_cli.py")
    if ($LASTEXITCODE -ne 0) { throw "Python syntax check failed." }
}

New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
if (Test-Path -LiteralPath $IconFile) { } elseif (Test-Path -LiteralPath $PythonExe) {
    & $PythonExe (Join-Path $Dir "make_icon.py") | Out-Null
}

# 1) Stop an existing service cleanly (it releases fans back to EC auto on exit)
if (Test-Path -LiteralPath $StatusFile) {
    try {
        $old = Get-Content -LiteralPath $StatusFile -Raw -Encoding UTF8 | ConvertFrom-Json
        $oldPid = [int]$old.pid
        $oldAge = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [long]$old.ts
        $oldProc = $null
        if ($oldPid -gt 0) { $oldProc = Get-Process -Id $oldPid -ErrorAction SilentlyContinue }
        if ($oldAge -le 15 -and $oldProc -and $oldProc.ProcessName -match 'python') {
            $seq = ([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() * 1000000) + 999999
            $cmd = @{ seq = $seq; shutdown = $true } | ConvertTo-Json -Compress
            [IO.File]::WriteAllText($CommandFile, $cmd, (New-Object Text.UTF8Encoding($false)))
            $deadline = (Get-Date).AddSeconds(4)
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
# Make sure no leftover GUI/service pythonw process from a previous version is still running.
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match 'fan_(daemon|service)\.py' } |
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
$Action = New-ScheduledTaskAction -Execute $Pythonw -Argument "`"$Service`"" -WorkingDirectory $Dir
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
$deadline = (Get-Date).AddSeconds(25)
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
    $lnk.TargetPath = $Pythonw
    $lnk.Arguments = "`"$Gui`""
    $lnk.WorkingDirectory = $Dir
    if (Test-Path -LiteralPath $IconFile) { $lnk.IconLocation = "$IconFile,0" }
    $lnk.Description = "ASUS Fan Control"
    $lnk.Save()
    Write-Host "Shortcut: $lnkPath"
} catch {
    Write-Warning "Could not create desktop shortcut: $($_.Exception.Message)"
}

Write-Host ""
if ($connected) {
    $eff = $lastStatus.effective
    Write-Host "INSTALL OK: ASUS Fan Service is running as SYSTEM (mode=$($lastStatus.mode), state=$eff, CPU=$($lastStatus.cpu_temp)C, fans=$($lastStatus.cpu_rpm)/$($lastStatus.gpu_rpm) RPM)." -ForegroundColor Green
} else {
    Write-Host "Task registered, but ASUS Fan Service has not reported connected yet." -ForegroundColor Yellow
    if ($lastStatus) { Write-Host ("Last status: connected={0} effective={1} error={2}" -f $lastStatus.connected, $lastStatus.effective, $lastStatus.last_error) }
    Write-Host "Check $DataDir\service.log"
    exit 1
}
