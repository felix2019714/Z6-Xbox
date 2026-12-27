@echo off
setlocal
title Nikon Z6 - Xbox 360 - joy.cpl
pushd "%~dp0" || exit /b 1
".venv\Scripts\python.exe" -B -X utf8 play.py --enable-xbox --joy
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
