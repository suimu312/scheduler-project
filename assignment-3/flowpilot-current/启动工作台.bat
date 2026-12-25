@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PYTHONHOME="
set "PYTHONPATH="
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -X utf8 "FlowPilot-统一网站\server.py" --port 8895 --open
) else (
  python -X utf8 "FlowPilot-统一网站\server.py" --port 8895 --open
)
pause
