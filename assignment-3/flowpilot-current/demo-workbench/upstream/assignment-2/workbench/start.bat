@echo off
rem 双击启动作业 2 编排工作台（Windows）
chcp 65001 >nul 2>&1
cd /d "%~dp0..\.."
where python >nul 2>&1
if errorlevel 1 (
  echo [x] 没找到 python，请先安装 Python 3.10+ 并勾选 Add to PATH
  pause
  exit /b 1
)
python assignment-2\workbench\server.py --open
pause
