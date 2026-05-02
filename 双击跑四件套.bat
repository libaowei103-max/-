@echo off
chcp 65001 >nul
title 四件套批量生成器
echo.
echo ╔══════════════════════════════════════╗
echo ║       四件套批量生成器              ║
echo ╚══════════════════════════════════════╝
echo.

cd /d "%~dp0"

rem 尝试找 Python
set PYTHON_CMD=
where python 2>nul >nul
if %errorlevel%==0 (
    set PYTHON_CMD=python
) else (
    where python3 2>nul >nul
    if %errorlevel%==0 (
        set PYTHON_CMD=python3
    ) else (
        if exist "C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe" (
            set PYTHON_CMD="C:\Users\Administrator\AppData\Local\Programs\Python\Python312\python.exe"
        )
    )
)

if "%PYTHON_CMD%"=="" (
    echo ❌ 找不到 Python，请先安装 Python
    pause
    exit /b 1
)

echo 🔧 使用: %PYTHON_CMD%
echo.
%PYTHON_CMD% 批量四件套.py

if %errorlevel% neq 0 (
    echo.
    echo ❌ 运行出错，请检查上面的错误信息
) else (
    echo.
    echo ✅ 全部完成！
)
echo.
pause
