@echo off
setlocal
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"
if exist "backend\.venv\Scripts\python.exe" (
    "backend\.venv\Scripts\python.exe" -I -B -X utf8 launch.py live
) else if exist "C:\Python313\python.exe" (
    "C:\Python313\python.exe" -I -S -B -X utf8 launch.py live
) else (
    py -3.13 -I -B -X utf8 launch.py live
)
if errorlevel 1 pause
