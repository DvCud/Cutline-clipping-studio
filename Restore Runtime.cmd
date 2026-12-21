@echo off
cd /d "%~dp0"
python install_runtime.py restore
if errorlevel 1 goto end
python check_runtime.py
:end
pause
