# Windows installer for Creality SVG CNC (source install into .venv)
# Run in PowerShell from the project directory:
#   Set-ExecutionPolicy -Scope Process Bypass
#   .\install.ps1

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$PythonBin = if ($env:PYTHON_BIN) { $env:PYTHON_BIN } else { "py" }
$VenvDir = if ($env:VENV_DIR) { $env:VENV_DIR } else { Join-Path $Root ".venv" }
$ScriptsDir = Join-Path $env:USERPROFILE "bin"

Write-Host "Creality SVG CNC — Windows installer"
Write-Host "Project: $Root"

function Resolve-Python {
  param([string]$Candidate)
  if ($Candidate -eq "py") {
    try {
      $ver = & py -3 -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
      if ($LASTEXITCODE -eq 0) { return @{ Exe = "py"; Args = @("-3"); Version = $ver } }
    } catch {}
  }
  $exe = Get-Command $Candidate -ErrorAction SilentlyContinue
  if ($exe) {
    $ver = & $exe.Source -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')"
    return @{ Exe = $exe.Source; Args = @(); Version = $ver }
  }
  throw "Python 3.10+ is required. Install from https://www.python.org/downloads/ and re-run."
}

$Py = Resolve-Python $PythonBin
$MajorMinor = [version]$Py.Version
if ($MajorMinor -lt [version]"3.10") {
  throw "Python 3.10+ required, found $($Py.Version)"
}
Write-Host "Using Python $($Py.Version)"

if (-not (Test-Path $VenvDir)) {
  Write-Host "Creating virtual environment at $VenvDir"
  & $Py.Exe @($Py.Args + @("-m", "venv", $VenvDir))
}

$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -e ".[dev]"
& $VenvPython (Join-Path $Root "scripts\fetch_svg2gcode.py") --platform windows

New-Item -ItemType Directory -Force -Path $ScriptsDir | Out-Null
$Launcher = Join-Path $ScriptsDir "ender-svg-cnc.cmd"
$Svg2cnc = Join-Path $ScriptsDir "svg2cnc.cmd"
$Send = Join-Path $ScriptsDir "send-gcode.cmd"

"@echo off`r`n`"$VenvPython`" `"$Root\start-web.py`" %*" | Set-Content -Encoding ASCII $Launcher
"@echo off`r`n`"$VenvPython`" `"$Root\svg2cnc.py`" %*" | Set-Content -Encoding ASCII $Svg2cnc
"@echo off`r`n`"$VenvPython`" `"$Root\send-gcode.py`" %*" | Set-Content -Encoding ASCII $Send

Write-Host ""
Write-Host "Install complete."
Write-Host "Launch with:"
Write-Host "  $Launcher"
Write-Host "or:"
Write-Host "  $VenvPython $Root\start-web.py"
Write-Host ""
Write-Host "Optional: add $ScriptsDir to your user PATH."
Write-Host "USB tip: install the CH340/CP210x driver if COM ports do not appear."
