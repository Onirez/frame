@echo off
chcp 65001 >nul
setlocal
set PYTHONUTF8=1
title Frame
cd /d "%~dp0"

rem Usage : start.bat          -> demande le mode (P par defaut au bout de 6 s)
rem         start.bat pc       -> cet ordinateur seulement, sans question
rem         start.bat phone    -> ordinateur + telephone, sans question (mot de passe genere,
rem                               ou celui de la variable FRAME_PASSWORD)

rem Couleurs (sequences ANSI, Windows 10+)
for /f %%a in ('echo prompt $E ^| cmd') do set "ESC=%%a"
set "DIM=%ESC%[90m"
set "BOLD=%ESC%[97;1m"
set "GREEN=%ESC%[92;1m"
set "RESET=%ESC%[0m"

set "FLAGS="
if /i "%~1"=="phone" goto run
if /i "%~1"=="pc" goto run

cls
echo.
echo    %BOLD%▛▀▜  Frame%RESET%
echo    %BOLD%▙▄▟%RESET%  %DIM%Garde tout. Télécharge mieux.%RESET%
echo.
echo    Comment veux-tu l'utiliser ?
echo.
echo      %BOLD%P%RESET%   Cet ordinateur seulement     %DIM%le plus sûr · par défaut%RESET%
echo      %BOLD%T%RESET%   Ordinateur + téléphone       %DIM%même Wi-Fi · protégé par un mot de passe%RESET%
echo.
choice /c PT /t 6 /d P /n /m "   Ton choix (P ou T, P dans 6 s) : " >nul
if errorlevel 2 goto askpw
goto go
:askpw
set "FLAGS=--phone"
echo.
echo.
echo    Mot de passe pour le téléphone :
echo.
echo      %BOLD%Entrée%RESET%   en générer un automatiquement   %DIM%recommandé%RESET%
echo      %BOLD%-%RESET%        aucun mot de passe               %DIM%déconseillé%RESET%
echo      %DIM%ou tape le tien puis Entrée%RESET%
echo.
set "PW="
set /p "PW=   > "
if "%PW%"=="-" set "FLAGS=--phone --no-password"
if defined PW if not "%PW%"=="-" set "FRAME_PASSWORD=%PW%"
goto go
:run
if /i "%~1"=="phone" set "FLAGS=--phone"
:go
py -3 -c "import gallery_dl" >nul 2>&1 || (
  echo.
  echo    %DIM%Premier lancement : installation de gallery-dl…%RESET%
  py -3 -m pip install -r requirements.txt
)
cls
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://localhost:8765"
py -3 server\frame_server.py %FLAGS%
echo.
echo    %DIM%Frame s'est arrêté. Appuie sur une touche pour fermer.%RESET%
pause >nul
