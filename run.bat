@echo off
rem 启动 idea forever。若还没建虚拟环境，先看 README 的「安装」一节。
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" app.py
) else (
    python app.py
)
pause
