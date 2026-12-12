# Run CaffeinateBar from source (no build step, stdlib only).
#
#   .\run.ps1                      tray app (no console window)
#   .\run.ps1 --headless --minutes 30
#   .\run.ps1 --self-test

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Root "caffeinate_bar.py"

if ($args -contains "--headless" -or $args -contains "--self-test" -or $args -contains "-h" -or $args -contains "--help") {
    # Console modes need a real console python.
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 $App @args
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python $App @args
    } else {
        throw "Python 3.10+ not found on PATH. Install it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')."
    }
    exit $LASTEXITCODE
}

# Tray mode: pythonw.exe has no console window.
$Pythonw = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    $PyExe = & py -3 -c "import sys; print(sys.executable)"
    $candidate = Join-Path (Split-Path $PyExe) "pythonw.exe"
    if (Test-Path $candidate) { $Pythonw = $candidate }
}
if (-not $Pythonw -and (Get-Command pythonw -ErrorAction SilentlyContinue)) {
    $Pythonw = (Get-Command pythonw).Source
}
if (-not $Pythonw -and (Get-Command python -ErrorAction SilentlyContinue)) {
    $Python = (Get-Command python).Source
    $candidate = Join-Path (Split-Path $Python) "pythonw.exe"
    if (Test-Path $candidate) { $Pythonw = $candidate }
}
if (-not $Pythonw) {
    throw "pythonw.exe not found. Install Python 3.10+ from https://www.python.org/downloads/ first."
}
Write-Host "Launching CaffeinateBar (look for the coffee cup in the system tray) ..."
Start-Process -FilePath $Pythonw -ArgumentList (@($App) + $args) -WorkingDirectory $Root
