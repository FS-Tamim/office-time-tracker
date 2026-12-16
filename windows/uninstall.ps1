# Focus Time Tracker - Windows uninstaller
$ErrorActionPreference = "Continue"
Write-Host ""
Write-Host "  Uninstalling Focus Time Tracker..." -ForegroundColor Yellow

Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*FocusTimeTracker.pyw*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 1

$programs = [Environment]::GetFolderPath("Programs")
$desktop  = [Environment]::GetFolderPath("Desktop")
$startup  = [Environment]::GetFolderPath("Startup")
Remove-Item (Join-Path $desktop  "Focus Time Tracker.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $programs "Focus Time Tracker.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $programs "Uninstall Focus Time Tracker.lnk") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $startup  "FocusTimeTracker.vbs") -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:LOCALAPPDATA "FocusTimeTracker") -Recurse -Force -ErrorAction SilentlyContinue

$data = Join-Path $env:USERPROFILE ".focus_time_tracker"
$answer = Read-Host "  Also delete your tracked history on this computer? (y/N)"
if ($answer -match "^[yY]") {
    Remove-Item $data -Recurse -Force -ErrorAction SilentlyContinue
    Write-Host "  History deleted. (Copies in your sync folder were not touched.)"
} else {
    Write-Host "  History kept in $data"
}
Write-Host ""
Write-Host "  Focus Time Tracker has been removed." -ForegroundColor Green
Read-Host "  Press Enter to close"
