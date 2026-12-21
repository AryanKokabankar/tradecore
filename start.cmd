@echo off
cd /d "%~dp0"
python -c "import aiohttp" >nul 2>&1
if errorlevel 1 (
  echo Install the Python dependency with: python -m pip install -r requirements.txt
  pause
  exit /b 1
)
where g++ >nul 2>&1
if errorlevel 1 (
  echo Install a C++17 g++ compiler or run python server.py --engine python --open
  pause
  exit /b 1
)
python server.py --open
if errorlevel 1 pause
