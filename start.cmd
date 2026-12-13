@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHON=.venv-bench\Scripts\python.exe"
if exist "%PYTHON%" goto start
py -3.12 -c "import sys" >nul 2>nul
if errorlevel 1 goto fallback
py -3.12 -m venv .venv-bench || goto error
goto start
:fallback
python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>nul
if errorlevel 1 (
    echo Install Python 3.12 x64 with the Python Launcher or add python to PATH.
    goto error
)
python -m venv .venv-bench || goto error
:start
"%PYTHON%" -m pip install --disable-pip-version-check --quiet --only-binary=:all: -r requirements.txt || goto error
"%PYTHON%" main.py %*
if errorlevel 1 goto error
exit /b 0
:error
if "%~1"=="" pause
exit /b 1
