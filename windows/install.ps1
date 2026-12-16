# Focus Time Tracker - Windows installer (per-user, no admin needed)
$ErrorActionPreference = "Continue"
$src  = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$dest = Join-Path $env:LOCALAPPDATA "FocusTimeTracker"

Write-Host ""
Write-Host "  Installing Focus Time Tracker..." -ForegroundColor Green
Write-Host ""

function Test-Python($exe) {
    if (-not $exe -or -not (Test-Path $exe)) { return $false }
    try {
        & $exe -c "import tkinter, sqlite3, sys; assert sys.version_info >= (3, 9)" 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Find-Python {
    $cands = @()
    try { $p = & py -3 -c "import sys; print(sys.executable)" 2>$null; if ($p) { $cands += $p.Trim() } } catch {}
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") { $cands += $cmd.Source }
    $cands += Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\python.exe" -ErrorAction SilentlyContinue |
              Sort-Object FullName -Descending | ForEach-Object { $_.FullName }
    $cands += Get-ChildItem "$env:ProgramFiles\Python3*\python.exe" -ErrorAction SilentlyContinue |
              Sort-Object FullName -Descending | ForEach-Object { $_.FullName }
    foreach ($c in $cands) { if (Test-Python $c) { return $c } }
    return $null
}

$python = Find-Python
if (-not $python) {
    Write-Host "  Python was not found. Installing Python 3.12 (one time, about 2 minutes)..." -ForegroundColor Yellow
    $ok = $false
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        try {
            winget install -e --id Python.Python.3.12 --scope user --silent `
                --accept-package-agreements --accept-source-agreements | Out-Host
            $ok = $true
        } catch { $ok = $false }
    }
    $python = Find-Python
    if (-not $python) {
        try {
            $url = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
            $tmp = Join-Path $env:TEMP "python-3.12-installer.exe"
            Write-Host "  Downloading Python from python.org..."
            Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing
            Start-Process $tmp -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_tcltk=1 Include_launcher=1" -Wait
        } catch { }
        $python = Find-Python
    }
    if (-not $python) {
        Write-Host ""
        Write-Host "  Could not install Python automatically." -ForegroundColor Red
        Write-Host "  Please install it from python.org (tick 'Add python.exe to PATH'), then run this installer again."
        Start-Process "https://www.python.org/downloads/windows/"
        exit 1
    }
}
Write-Host "  Using Python: $python"

# Stop a running copy so files can be replaced
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*FocusTimeTracker.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item (Join-Path $src "FocusTimeTracker.pyw") $dest -Force
Copy-Item (Join-Path $src "icon.ico") $dest -Force
Copy-Item (Join-Path $src "icon.png") $dest -Force
Copy-Item (Join-Path $src "windows\uninstall.ps1") $dest -Force

Write-Host "  Adding the system-tray icon support..."
& $python -m pip install --user --quiet --disable-pip-version-check pystray pillow sv-ttk 2>$null | Out-Null

$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $python }
$app = Join-Path $dest "FocusTimeTracker.pyw"

$shell = New-Object -ComObject WScript.Shell
function New-Shortcut($path, $target, $arguments) {
    $s = $shell.CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $dest
    $s.IconLocation = (Join-Path $dest "icon.ico")
    $s.Description = "Focus Time Tracker"
    $s.Save()
}
$programs = [Environment]::GetFolderPath("Programs")
$desktop  = [Environment]::GetFolderPath("Desktop")
New-Shortcut (Join-Path $desktop  "Focus Time Tracker.lnk") $pythonw "`"$app`""
New-Shortcut (Join-Path $programs "Focus Time Tracker.lnk") $pythonw "`"$app`""
New-Shortcut (Join-Path $programs "Uninstall Focus Time Tracker.lnk") "powershell.exe" `
    "-NoProfile -ExecutionPolicy Bypass -File `"$dest\uninstall.ps1`""

Write-Host ""
Write-Host "  Done! 'Focus Time Tracker' is on your Desktop and in the Start menu." -ForegroundColor Green
Write-Host "  It will also start by itself every time you log in."
Write-Host ""
Start-Process $pythonw -ArgumentList "`"$app`"" -WorkingDirectory $dest
