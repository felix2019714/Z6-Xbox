@echo off
setlocal
pushd "%~dp0" || exit /b 1
py -3.12 -B -X utf8 focus_probe.py
set "rc=%errorlevel%"
popd
pause
exit /b %rc%
