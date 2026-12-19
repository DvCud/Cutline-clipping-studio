@echo off
cd /d "%~dp0"
if not exist .runtime\yt_dlp\__init__.py (
 python -m pip install --target .runtime -r requirements.txt
 if errorlevel 1 goto end
)
if not exist .models\face_landmarker.task python setup_vision.py
python check_runtime.py
if errorlevel 1 goto end
python app.py
:end
pause
