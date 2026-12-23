@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python。请先安装 Python 3.10 或更高版本，并勾选 Add Python to PATH。
  pause
  exit /b 1
)
echo 正在启动 zASR 中文听写工作台，浏览器会自动打开……
python -X utf8 demo\app.py --port 8765 --open
if errorlevel 1 (
  echo 启动失败，请检查依赖是否已安装：python -m pip install -r requirements-zh.txt
  pause
)