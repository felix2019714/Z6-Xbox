@echo off
setlocal
title Nikon Z6 - Left Stick - joy.cpl
pushd "%~dp0" || exit /b 1
".venv\Scripts\python.exe" -B -X utf8 play.py --enable-xbox --stick --joy --seconds 180
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
