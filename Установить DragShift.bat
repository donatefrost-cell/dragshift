@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === DragShift: установка ===
if not exist ".venv\Scripts\python.exe" (
    echo Создаю окружение Python...
    python -m venv .venv || (echo Нужен Python 3.11+: https://www.python.org/downloads/ & pause & exit /b 1)
)
echo Ставлю зависимости (первый раз — несколько минут)...
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt || (pause & exit /b 1)
".venv\Scripts\python.exe" -m dragshift --install
echo.
echo Готово. Значок DragShift — в трее (у часов, возможно под стрелкой ^).
pause
