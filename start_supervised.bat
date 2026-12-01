@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%ADMIN_PW%"=="" set ADMIN_PW=CHANGE_ME
echo 룸메 드래프트 서버 + 외부 접속 터널을 시작하고, 죽으면 자동으로 다시 켜는 감시를 실행해요.
echo 현재 접속 주소는 LINK.txt 에 저장돼요. (이 창을 닫으면 감시도 멈춰요)
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0supervisor.ps1"
pause
