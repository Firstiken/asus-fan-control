#Requires -Version 5.1
<#
    Builds the standalone Windows executable dist\ASUSFanControl.exe with PyInstaller.

    Requirements: Python 3.10+ (64-bit) with tkinter, pystray, pillow and pyinstaller
    (pip install -r requirements.txt pyinstaller).
#>
[CmdletBinding()]
param(
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
$Dir = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $Dir

if (-not $Python) {
    $cands = New-Object System.Collections.Generic.List[string]
    foreach ($ver in @("Python313", "Python312", "Python311", "Python310")) {
        $cands.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\$ver\python.exe"))
    }
    foreach ($base in @("C:\Python312", "C:\Python311", "C:\Program Files\Python312", "C:\Program Files\Python311")) {
        $cands.Add((Join-Path $base "python.exe"))
    }
    $cmd = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notmatch 'WindowsApps') { $cands.Add($cmd.Source) }
    foreach ($c in $cands) {
        if ($c -and (Test-Path -LiteralPath $c)) { $Python = $c; break }
    }
}
if (-not $Python) { throw "python.exe not found. Pass -Python C:\Path\python.exe" }

$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $Python -c "import PyInstaller, PIL, pystray, tkinter" 2>&1 | Out-Null
$depsOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevEap
if (-not $depsOk) {
    throw "Missing build packages. Run: `"$Python`" -m pip install -r requirements.txt pyinstaller"
}

$icon = Join-Path $Dir "fan.ico"
if (-not (Test-Path -LiteralPath $icon)) {
    & $Python (Join-Path $Dir "make_icon.py")
}

$ErrorActionPreference = "Continue"
& $Python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name "ASUSFanControl" `
    --icon $icon `
    --add-data "$icon;." `
    --version-file (Join-Path $Dir "version_info.txt") `
    --hidden-import "pystray._win32" `
    --collect-submodules "pystray" `
    --distpath (Join-Path $Dir "dist") `
    --workpath (Join-Path $Dir "build") `
    --specpath (Join-Path $Dir "build") `
    (Join-Path $Dir "fan_exe.py")
$ErrorActionPreference = "Stop"
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

$exe = Join-Path $Dir "dist\ASUSFanControl.exe"
if (-not (Test-Path -LiteralPath $exe)) { throw "Build finished but $exe is missing." }
$size = [Math]::Round((Get-Item -LiteralPath $exe).Length / 1MB, 1)
Write-Host "Built: $exe ($size MB)" -ForegroundColor Green
