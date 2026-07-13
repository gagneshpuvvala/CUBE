@echo off
echo ========================================================
echo NOVA Desktop App Builder
echo ========================================================
echo.

echo [1/3] Installing/verifying requirements...
py -3.12 -m pip install -q -r requirements.txt
py -3.12 -m pip install -q -r requirements-build.txt

echo.
echo [2/3] Building executable using PyInstaller...
py -3.12 -m PyInstaller NOVA.spec --noconfirm --clean

echo.
echo [3/3] Checking build status...
if exist "dist\NOVA.exe" (
    echo ========================================================
    echo SUCCESS: Build complete!
    echo The executable is located at: %cd%\dist\NOVA.exe
    echo ========================================================
) else (
    echo ========================================================
    echo ERROR: Build failed. dist\NOVA.exe not found.
    echo ========================================================
)

pause
