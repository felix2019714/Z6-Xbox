@echo off
setlocal EnableExtensions DisableDelayedExpansion
title Z6-Xbox - Nikon Z6 Controller
pushd "%~dp0" || exit /b 1
set "VENV_PY=.venv\Scripts\python.exe"
set "PYTHONHOME="
set "PYTHONPATH="
set "VGAMEPAD_SKIP_VIGEMBUS_INSTALL=true"
if not exist "play.py" goto :incomplete
if not exist "requirements.txt" goto :incomplete
if not exist "settings.json" goto :incomplete

if exist "%VENV_PY%" goto :verify
if exist ".venv\pyvenv.cfg" goto :badvenv
echo Preparing local Python 3.12 environment...
py -3.12 -I -c "import sys; sys.exit(sys.maxsize < 2**32)" >nul 2>&1
if errorlevel 1 goto :fallback
py -3.12 -I -m venv .venv
if errorlevel 1 goto :badvenv
goto :verify

:fallback
python -I -c "import sys; sys.exit(sys.version_info[:2] != (3, 12) or sys.maxsize < 2**32)" >nul 2>&1
if errorlevel 1 goto :nopy
python -I -m venv .venv
if errorlevel 1 goto :badvenv

:verify
"%VENV_PY%" -I -c "import sys; sys.exit(sys.prefix == sys.base_prefix or sys.version_info[:2] != (3,12) or sys.maxsize < 2**32)"
if errorlevel 1 goto :badvenv
"%VENV_PY%" -I -c "import importlib.metadata as m,sys; sys.exit(m.version('vgamepad') != '0.2.0')" >nul 2>&1
if not errorlevel 1 goto :driver
echo Installing vgamepad in .venv from PyPI. No driver will be installed.
"%VENV_PY%" -I -m pip install --disable-pip-version-check --no-input --index-url https://pypi.org/simple -r requirements.txt
if errorlevel 1 goto :piperror

:driver
"%SystemRoot%\System32\sc.exe" query ViGEmBus >nul 2>&1
if errorlevel 1 goto :nodriver
if /i "%~1"=="--check" goto :check
echo Connect one Nikon Z6. Wait for ready. Press Q in this window to stop.
"%VENV_PY%" -B -X utf8 play.py --enable-xbox --stick
if errorlevel 1 goto :failed
goto :ok

:check
"%VENV_PY%" -B -X utf8 -m unittest -v
if errorlevel 1 goto :failed
echo Z6-Xbox setup and offline tests passed.
:ok
popd
exit /b 0

:incomplete
echo Extract the entire ZIP to a writable folder, then run Start-Z6.cmd there.
goto :failed
:nopy
echo Install Python 3.12 x64 with the Python Launcher, then retry.
echo https://www.python.org/downloads/release/python-31210/
goto :failed
:badvenv
echo Cannot use .venv. Check Python 3.12 x64 and folder permissions.
echo If this project was moved, rename .venv to .venv-old and retry.
goto :failed
:piperror
echo Dependency setup failed. Check your internet connection and retry.
goto :failed
:nodriver
echo ViGEmBus was not found. See README.md for driver setup.
echo https://github.com/nefarius/ViGEmBus/releases/tag/v1.22.0
:failed
popd
if /i not "%~1"=="--check" pause
exit /b 1
