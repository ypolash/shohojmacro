@echo off
title Shohoj Macro Studio - Polash Khan (ypolash2)
cd /d "%~dp0"

if exist "dist\ShohojMacro\ShohojMacro.exe" (
    start "" "dist\ShohojMacro\ShohojMacro.exe"
    exit /b 0
)

set "PYTHON_EXE=python"
if exist "C:\Users\ryanh\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" (
    set "PYTHON_EXE=C:\Users\ryanh\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
)

start "" "%PYTHON_EXE%" main.py
exit /b 0
