@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0.."
set PYTHONPATH=
set PYTHONHOME=
set PYTHONUTF8=1
if exist "FlowPilot\runtime\python.exe" (
  "FlowPilot\runtime\python.exe" -u "assignment-3\FlowPilot-统一网站\server.py" --project-env --port 8918 --open
) else (
  py -3 -u "assignment-3\FlowPilot-统一网站\server.py" --project-env --port 8918 --open
)
pause
