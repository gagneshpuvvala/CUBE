# Build NOVA.exe (one-file, no console). Run from repo root:
#   powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "Installing build + runtime deps..." -ForegroundColor Cyan
python -m pip install -q -r requirements.txt
python -m pip install -q -r requirements-build.txt

Write-Host "Running PyInstaller..." -ForegroundColor Cyan
python -m PyInstaller NOVA.spec --noconfirm --clean

$exe = Join-Path $PWD "dist\NOVA.exe"
if (Test-Path $exe) {
    Write-Host "Built: $exe" -ForegroundColor Green
    Write-Host "Copy to Desktop or any folder. Config: %LOCALAPPDATA%\NOVA\.env (or .env next to the .exe)." -ForegroundColor Yellow
} else {
    Write-Host "Build failed: dist\NOVA.exe not found" -ForegroundColor Red
    exit 1
}
