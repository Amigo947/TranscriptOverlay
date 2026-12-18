# Uninstalls Transcript Overlay (Settings > Apps runs this from the install folder).
# Removes the program, its shortcuts and its Settings entry. Keeps your transcripts
# (Documents\Lecture Transcripts) and settings/models (%LOCALAPPDATA%\TranscriptOverlay).
param([switch]$Quiet)   # -Quiet: no message boxes
$ErrorActionPreference = "Continue"

$AppName = "Transcript Overlay"
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\$AppName"
$DataDir = Join-Path $env:LOCALAPPDATA "TranscriptOverlay"
$shell = New-Object -ComObject WScript.Shell

$running = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($InstallDir, [StringComparison]::OrdinalIgnoreCase) }
if ($running) {
    if ($Quiet) { Write-Error "$AppName is running."; exit 1 }
    $shell.Popup("$AppName is running. Close it (the x button saves the recording), then uninstall again.", 0, $AppName, 48) | Out-Null
    exit 1
}

Set-Location $env:TEMP   # don't hold the install folder open
Remove-Item (Join-Path ([Environment]::GetFolderPath("Programs")) "$AppName.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk") -Force -ErrorAction SilentlyContinue
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptOverlay" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $InstallDir -Recurse -Force -ErrorAction SilentlyContinue

if ($Quiet) { Write-Host "$AppName was uninstalled."; exit 0 }
$shell.Popup("$AppName was uninstalled.`n`nYour transcripts are still in Documents\Lecture Transcripts, and the downloaded model and settings in $DataDir (delete that folder to free about 1.5 GB).", 0, $AppName, 64) | Out-Null
