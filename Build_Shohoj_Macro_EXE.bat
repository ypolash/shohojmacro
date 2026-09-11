@echo off
title Build Shohoj Macro EXE - Polash Khan (ypolash2)
cd /d "%~dp0"
echo ==================================================
echo   Building Shohoj Macro Standalone Executable
echo   Developer: Polash Khan (ypolash2)
echo ==================================================
echo.

set "PYTHON_EXE=python"
if exist "C:\Users\ryanh\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" (
    set "PYTHON_EXE=C:\Users\ryanh\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
)

"%PYTHON_EXE%" build_exe.py
echo.
pause
