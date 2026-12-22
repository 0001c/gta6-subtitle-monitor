@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "GAMESUB_PY=%~dp0GameSub\runtime\python.exe"

if exist "%GAMESUB_PY%" (
    "%GAMESUB_PY%" "%~dp0main.py" --exit-with-window %*
) else (
    python "%~dp0main.py" --exit-with-window %*
)

if errorlevel 1 (
    echo.
    echo [错误] 程序异常退出，请检查上方错误信息。
    pause
)
