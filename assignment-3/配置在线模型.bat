@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
py -3 -c "import sys;sys.exit(not (sys.version_info.major == 3 and sys.version_info.minor >= 10))" >nul 2>nul
if not errorlevel 1 (
  py -3 -X utf8 "flowpilot-current\launch.py" --configure
) else (
  python -c "import sys;sys.exit(not (sys.version_info.major == 3 and sys.version_info.minor >= 10))" >nul 2>nul
  if errorlevel 1 (
    echo 未找到 Python 3.10+。请安装并加入 PATH。
  ) else (
    python -X utf8 "flowpilot-current\launch.py" --configure
  )
)
pause
