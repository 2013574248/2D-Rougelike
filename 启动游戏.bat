@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

rem 1) 优先用打包好的 exe（不需要 Python）
if exist "dist\裂界炉心\裂界炉心.exe" (
    start "" "dist\裂界炉心\裂界炉心.exe"
    exit /b 0
)

rem 2) 项目自带虚拟环境
if exist ".venv-dev\Scripts\pythonw.exe" (
    start "" ".venv-dev\Scripts\pythonw.exe" "run_game.pyw"
    exit /b 0
)
if exist ".venv-dev\Scripts\python.exe" (
    start "" ".venv-dev\Scripts\python.exe" "main.py"
    exit /b 0
)

rem 3) 系统 Python
where py >nul 2>nul
if %errorlevel%==0 (
    start "" py -3 "main.py"
    exit /b 0
)
where python >nul 2>nul
if %errorlevel%==0 (
    start "" python "main.py"
    exit /b 0
)

echo 没有找到可用的运行方式：
echo   1) 先跑 tools\build_exe.py 打包出 dist\裂界炉心\裂界炉心.exe；
echo   2) 或装 Python 3.11+ 与 pygame 后重试。
pause
exit /b 1
