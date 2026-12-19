@echo off
cd /d "%~dp0"
echo Close Cutline before repairing dependencies. Your clips and preferences will be kept.
python -m pip install --target .runtime --upgrade -r requirements.txt
if errorlevel 1 goto end
python setup_vision.py
if errorlevel 1 goto end
python check_runtime.py
:end
pause
