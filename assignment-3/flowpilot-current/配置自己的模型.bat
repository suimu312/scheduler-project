@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONHOME="
set "PYTHONPATH="
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -X utf8 configure_model.py
) else (
  python -X utf8 configure_model.py
)
pause
