@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%ADMIN_PW%"=="" set ADMIN_PW=CHANGE_ME
python server.py
pause
