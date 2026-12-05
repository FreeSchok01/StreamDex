@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Bitte zuerst run_windows.bat ausfuehren.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 goto :error

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name StreamDexStudio --collect-all websockets app.py
if errorlevel 1 goto :error

echo.
echo Build fertig: dist\StreamDexStudio\StreamDexStudio.exe
pause
exit /b 0

:error
echo Build fehlgeschlagen.
pause
exit /b 1
