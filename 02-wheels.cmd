@echo off
setlocal
pushd "%~dp0" || exit /b 1
py -3.12 -B -X utf8 probe.py --wheels
if errorlevel 1 goto done
echo.
echo ===== WHEEL REPORT =====
py -3.12 -B -X utf8 report.py
:done
popd
pause
