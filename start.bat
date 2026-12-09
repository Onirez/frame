@echo off
title Frame
cd /d "%~dp0"
rem Premier lancement : installe gallery-dl s'il manque.
py -3 -c "import gallery_dl" >nul 2>&1 || py -3 -m pip install -r requirements.txt
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://localhost:8765"
py -3 server\frame_server.py
pause
