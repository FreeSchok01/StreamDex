@echo off
setlocal
cd /d "%~dp0"

echo.
echo  =========================================
echo       StreamDex Studio - Windows Start
echo  =========================================
echo.

where py >nul 2>nul
if errorlevel 1 (
    echo [FEHLER] Python Launcher wurde nicht gefunden.
    echo Bitte Python 3.11 oder neuer installieren.
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Erstelle virtuelle Python-Umgebung ...
    py -3.11 -m venv .venv
    if errorlevel 1 goto :error
)

echo [2/3] Pruefe / installiere Abhaengigkeiten ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :error
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo [3/3] Starte StreamDex Studio ...
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo [FEHLER] StreamDex Studio konnte nicht gestartet werden.
pause
exit /b 1
