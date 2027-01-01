@echo off
cd /d "%~dp0"
python -c "import app" 2>nul
if errorlevel 1 python -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Open http://127.0.0.1:8765 in your browser.
python app.py
:failed
pause
