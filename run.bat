@echo off
cd /d "%~dp0"

where pythonw >nul 2>&1
if %errorlevel% equ 0 (
    start "" pythonw.exe main.py
) else (
    start "" python.exe main.py
)
