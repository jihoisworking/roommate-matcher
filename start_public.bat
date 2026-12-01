@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%ADMIN_PW%"=="" set ADMIN_PW=CHANGE_ME
echo [1/2] 서버 시작 (관리자 비번: %ADMIN_PW%)
start "룸더 서버" python server.py
timeout /t 2 >nul
echo [2/2] 외부 접속 터널 시작
echo.
echo  ★ 아래 로그에 나오는  https://xxxx.trycloudflare.com  주소를 참가자에게 공유하세요.
echo  ★ 이 창을 닫으면 외부 접속이 끊겨요. (서버 창도 같이 켜 둬야 해요)
echo.
tools_cloudflared\cloudflared.exe tunnel --url http://localhost:8000 --no-autoupdate
pause
