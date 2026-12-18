# Installs Transcript Overlay for the current user, like a normal Windows program: Start
# menu and desktop shortcuts, and an entry in Settings > Apps for uninstalling. No admin
# rights needed. install.bat runs this.
#
#   -Mode exe     the built program (dist\TranscriptOverlay), copied to
#                 %LOCALAPPDATA%\Programs\Transcript Overlay
#   -Mode python  for PCs where Windows (Smart App Control) blocks self-built programs:
#                 the shortcuts start the app with this project's own Python (.venv),
#                 which Windows trusts. Keep the project folder: the app runs from it.
param(
    [ValidateSet("exe", "python")]
    [string]$Mode = "exe",
    [string]$Source = (Join-Path $PSScriptRoot "..\dist\TranscriptOverlay"),
    [string]$ModelsFrom = (Join-Path $PSScriptRoot "..\models"),
    [switch]$NoDesktopShortcut
)
$ErrorActionPreference = "Stop"

$AppName = "Transcript Overlay"
$Repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\$AppName"
$DataDir = Join-Path $env:LOCALAPPDATA "TranscriptOverlay"
$Exe = Join-Path $InstallDir "$AppName.exe"
$Icon = Join-Path $InstallDir "app.ico"
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\TranscriptOverlay"

if ($Mode -eq "exe") {
    $Source = (Resolve-Path $Source -ErrorAction SilentlyContinue).Path
    if (-not $Source -or -not (Test-Path (Join-Path $Source "$AppName.exe"))) {
        Write-Error "No built app found. Run build.bat first."
    }
} else {
    $Pythonw = Join-Path $Repo ".venv\Scripts\pythonw.exe"
    $Launcher = Join-Path $Repo "packaging\launcher.py"
    if (-not (Test-Path $Pythonw)) { Write-Error "No .venv found in $Repo. Run setup.bat first." }
}

# Files of a running copy can't be replaced.
$running = Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($InstallDir, [StringComparison]::OrdinalIgnoreCase) }
if ($running) {
    Write-Error "$AppName is running. Close it (the x button saves the recording), then run the installer again."
}

Write-Host "Installing to $InstallDir ..."
New-Item -ItemType Directory -Force $InstallDir | Out-Null
if ($Mode -eq "exe") {
    # /MIR makes the folder an exact copy of the new build (old files from earlier versions go).
    robocopy $Source $InstallDir /MIR /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { Write-Error "Copying the app failed (robocopy code $LASTEXITCODE)." }
} else {
    # Only the uninstaller and icon live here; remove a previously installed exe build.
    Get-ChildItem $InstallDir -Force | Remove-Item -Recurse -Force
}
Copy-Item (Join-Path $PSScriptRoot "uninstall.ps1") $InstallDir -Force
Copy-Item (Join-Path $PSScriptRoot "app.ico") $Icon -Force

# Reuse a model already downloaded by setup.bat instead of downloading it again.
$ModelsDir = Join-Path $DataDir "models"
if ((Test-Path $ModelsFrom) -and -not (Test-Path $ModelsDir) -and (Get-ChildItem $ModelsFrom -Recurse -Filter model.bin -ErrorAction SilentlyContinue)) {
    Write-Host "Copying the downloaded model to $ModelsDir ..."
    New-Item -ItemType Directory -Force $DataDir | Out-Null
    robocopy $ModelsFrom $ModelsDir /E /NFL /NDL /NJH /NJS /NP | Out-Null
}

# Shortcuts
$shell = New-Object -ComObject WScript.Shell
function New-Shortcut([string]$Path) {
    $lnk = $shell.CreateShortcut($Path)
    if ($Mode -eq "exe") {
        $lnk.TargetPath = $Exe
        $lnk.WorkingDirectory = $InstallDir
    } else {
        $lnk.TargetPath = $Pythonw
        $lnk.Arguments = "`"$Launcher`""
        $lnk.WorkingDirectory = $Repo
    }
    $lnk.IconLocation = "$Icon,0"
    $lnk.Description = "Record lecture transcripts"
    $lnk.Save()
}
$startMenu = Join-Path ([Environment]::GetFolderPath("Programs")) "$AppName.lnk"
New-Shortcut $startMenu
$desktop = Join-Path ([Environment]::GetFolderPath("Desktop")) "$AppName.lnk"
if (-not $NoDesktopShortcut) { New-Shortcut $desktop }

# Settings > Apps entry
if ($Mode -eq "exe") {
    $version = (Get-Item $Exe).VersionInfo.ProductVersion
    $sizeKb = [int]((Get-ChildItem $InstallDir -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
} else {
    $init = Get-Content (Join-Path $Repo "transcript_overlay\__init__.py") -Raw
    $version = [regex]::Match($init, '__version__\s*=\s*"([^"]+)"').Groups[1].Value
    $sizeKb = [int]((Get-ChildItem (Join-Path $Repo ".venv") -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1KB)
}
New-Item -Path $UninstallKey -Force | Out-Null
$values = @{
    DisplayName     = $AppName
    DisplayVersion  = $version
    DisplayIcon     = "$Icon,0"
    InstallLocation = $(if ($Mode -eq "exe") { $InstallDir } else { $Repo })
    UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$InstallDir\uninstall.ps1`""
}
foreach ($k in $values.Keys) { Set-ItemProperty -Path $UninstallKey -Name $k -Value $values[$k] }
Set-ItemProperty -Path $UninstallKey -Name NoModify -Value 1 -Type DWord
Set-ItemProperty -Path $UninstallKey -Name NoRepair -Value 1 -Type DWord
Set-ItemProperty -Path $UninstallKey -Name EstimatedSize -Value $sizeKb -Type DWord

Write-Host "Installed $AppName $version."
Write-Host "Start it from the Start menu$(if (-not $NoDesktopShortcut) { ' or the desktop icon' })."
if ($Mode -eq "python") { Write-Host "Keep the folder $Repo - the app runs from it." }
