@echo off
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
    py -3 -B app.py --open %*
) else (
    python -B app.py --open %*
)
if errorlevel 1 pause