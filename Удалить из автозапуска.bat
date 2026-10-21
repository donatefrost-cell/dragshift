@echo off
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" -m dragshift --uninstall
echo Чтобы закрыть уже запущенный DragShift: значок в трее - Quit.
pause
