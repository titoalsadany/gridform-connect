# GRIDFORM Connect: one-click start on Windows.
# Right-click > "Run with PowerShell", or in a terminal in this folder:  powershell -ExecutionPolicy Bypass -File .\start-windows.ps1
# First run: creates .venv, installs the app and creates the demo user tito / 12345. Later runs just start it.
# Needs Python 3.11, 3.12 or 3.13 (newer versions have no ready-made pandas/scipy packages yet).
$ErrorActionPreference = 'Stop'
Set-Location -Path $PSScriptRoot
$py = '.\.venv\Scripts\python.exe'
$noPython = 'GRIDFORM needs Python 3.11, 3.12 or 3.13. Install Python 3.12: winget install Python.Python.3.12 - then run this script again.'

# "Python 3.12.4" -> 3.12.4 when it is a supported version (3.11 to 3.13), else $null.
function Get-SupportedVersion([string[]]$lines) {
    $m = [regex]::Match(($lines -join ' '), 'Python (\d+)\.(\d+)')
    if (-not $m.Success) { return $null }
    $major = [int]$m.Groups[1].Value; $minor = [int]$m.Groups[2].Value
    if ($major -eq 3 -and $minor -ge 11 -and $minor -le 13) { return "$major.$minor" }
    return $null
}
# Runs "<exe> <args> --version" and returns the supported version, or $null if it does not run or is not supported.
function Test-Python([string]$exe, [string[]]$exeArgs) {
    try {
        $out = & $exe @exeArgs --version 2>&1 | ForEach-Object { "$_" }
        if ($LASTEXITCODE -ne 0) { return $null }
        return Get-SupportedVersion $out
    } catch { return $null }
}

# An existing .venv made with an unsupported Python is removed and made again.
if (Test-Path $py) {
    $old = (& $py --version 2>&1 | ForEach-Object { "$_" }) -join ' '
    if (-not (Get-SupportedVersion $old)) {
        Write-Host "The existing environment (.venv) uses $old, which GRIDFORM does not support. Creating it again with a supported Python..."
        Remove-Item -Recurse -Force .venv
    }
}

if (-not (Test-Path $py)) {
    $make = $null
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($tag in '3.12', '3.13', '3.11') {
            if (Test-Python 'py' @("-$tag")) { $make = @{ exe = 'py'; args = @("-$tag") }; break }
        }
    }
    if (-not $make -and (Get-Command python -ErrorAction SilentlyContinue) -and (Test-Python 'python' @())) {
        $make = @{ exe = 'python'; args = @() }
    }
    if (-not $make) { throw $noPython }
    Write-Host "Creating the Python environment (.venv) with $($make.exe) $($make.args -join ' ')..."
    & $make.exe @($make.args) -m venv .venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $py)) { throw 'Could not create the Python environment (.venv).' }
}
$stamp = '.venv\gridform-installed.txt'
$version = (Select-String -Path pyproject.toml -Pattern '^version = "(.+)"').Matches[0].Groups[1].Value
if (-not (Test-Path $stamp) -or (Get-Content $stamp) -ne $version) {
    Write-Host "Installing GRIDFORM Connect $version (first time takes a few minutes)..."
    & $py -m pip install --upgrade pip --quiet
    # Ready-made packages only: if one is missing for this Python, stop here instead of trying to compile it.
    & $py -m pip install -e . --only-binary=numpy --only-binary=pandas --only-binary=scipy --quiet
    if ($LASTEXITCODE -ne 0) {
        throw 'GRIDFORM installation failed. If the messages above say that no matching distribution was found for numpy, pandas or scipy, this Python has no ready-made packages for them: install Python 3.12 (winget install Python.Python.3.12), delete the .venv folder and run this script again.'
    }
    Set-Content -Path $stamp -Value $version
}

& $py scripts\add_user.py tito 12345
if ($LASTEXITCODE -ne 0) { throw "Could not prepare the demo account." }
& $py scripts\start_local.py
