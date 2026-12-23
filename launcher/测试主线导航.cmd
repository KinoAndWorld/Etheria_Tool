@echo off
setlocal
cd /d "%~dp0.."
chcp 65001 >nul
echo Navigation test only. Stops before entering combat. F8 to stop.
".venv\Scripts\python.exe" -X utf8 -u -m etheria_tool.automation.worker navigate
if errorlevel 1 pause
