# Build CaffeinateBar.exe with PyInstaller (dev machine only; runtime needs no deps).
#
#   .\build.ps1            -> dist\CaffeinateBar.exe + CaffeinateBar-windows.zip
#
# Uses a throwaway venv in .venv-build so nothing is installed globally.

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$Py = Get-Command py -ErrorAction SilentlyContinue
if ($Py) {
    $Python = "py"
    $PythonArgs = @("-3")
} else {
    $Python = "python"
    $PythonArgs = @()
}

$Venv = Join-Path $Root ".venv-build"
if (-not (Test-Path $Venv)) {
    Write-Host "Creating build venv in $Venv ..."
    & $Python @PythonArgs -m venv $Venv
    if (-not $?) { throw "venv creation failed" }
}
$VenvPython = Join-Path $Venv "Scripts\python.exe"

Write-Host "Installing PyInstaller into the build venv ..."
& $VenvPython -m pip install --upgrade pip pyinstaller
if (-not $?) { throw "pip install failed" }

Write-Host "Building CaffeinateBar.exe ..."
& $VenvPython -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name CaffeinateBar `
    --icon (Join-Path $Root "assets\caffeinate_active.ico") `
    --add-data "assets;assets" `
    (Join-Path $Root "caffeinate_bar.py")
if (-not $?) { throw "PyInstaller build failed" }

$Exe = Join-Path $Root "dist\CaffeinateBar.exe"
if (-not (Test-Path $Exe)) { throw "Expected exe not found at $Exe" }

$Zip = Join-Path $Root "CaffeinateBar-windows.zip"
if (Test-Path $Zip) { Remove-Item $Zip }
Compress-Archive -Path $Exe -DestinationPath $Zip

Write-Host ""
Write-Host "Built $Exe"
Write-Host "Packaged $Zip"
Write-Host "Smoke test: launch dist\CaffeinateBar.exe and check the coffee cup appears in the system tray."
