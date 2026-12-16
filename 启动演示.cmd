@echo off
setlocal DisableDelayedExpansion
cd /d "%~dp0" || (pause & exit /b 1)
set "PYTHONDONTWRITEBYTECODE=1"
if exist "runtime\python.exe" (
    "runtime\python.exe" -I -S -B -X utf8 launch.py demo --open-browser
) else if exist "START-HERE.txt" (
    echo Missing runtime. Extract the complete Windows ZIP to a new folder.
    pause
    exit /b 1
) else if exist "backend\.venv\Scripts\python.exe" (
    "backend\.venv\Scripts\python.exe" -I -B -X utf8 launch.py demo
) else if exist "C:\Python313\python.exe" (
    "C:\Python313\python.exe" -I -S -B -X utf8 launch.py demo
) else (
    py -3.13 -I -B -X utf8 launch.py demo
)
if errorlevel 1 (pause & exit /b 1)
