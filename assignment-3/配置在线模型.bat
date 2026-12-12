@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -X utf8 -u "%~dp0tools\launch.py" --configure
) else (
  python -X utf8 -u "%~dp0tools\launch.py" --configure
)
pause
