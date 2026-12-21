@echo off
cd /d "%~dp0"
python install_runtime.py start
if errorlevel 1 goto end
if not exist .models\face_landmarker.task python setup_vision.py
python check_runtime.py
if errorlevel 1 goto end
python app.py
:end
pause
