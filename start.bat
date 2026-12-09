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

rem Couleurs : meme palette que le site (gris/blanc + un seul accent vert), sequences ANSI 24 bits (Windows 10+)
for /f %%a in ('echo prompt $E ^| cmd') do set "ESC=%%a"
set "R=%ESC%[0m"
set "B=%ESC%[1m"
set "FG=%ESC%[38;2;250;250;250m"
set "MUTED=%ESC%[38;2;161;161;161m"
set "FAINT=%ESC%[38;2;118;118;118m"
set "LINE=%ESC%[38;2;58;58;58m"
set "GREEN=%ESC%[38;2;34;197;94m"
set "AMBER=%ESC%[38;2;245;158;11m"
set "KEY=%ESC%[30;48;2;250;250;250m"

set "FLAGS="
if /i "%~1"=="phone" goto run
if /i "%~1"=="pc" goto run

cls
echo.
echo    %LINE%╭────────────────────────────────────────────────────╮%R%
echo    %LINE%│%R%  %B%%FG%╭↓╮  Frame%R%                                        %LINE%│%R%
echo    %LINE%│%R%  %B%%FG%╰─╯  %R%%MUTED%Garde tout. Télécharge mieux.%R%                %LINE%│%R%
echo    %LINE%╰────────────────────────────────────────────────────╯%R%
echo.
echo    %FAINT%COMMENT VEUX-TU L'UTILISER ?%R%
echo.
echo      %KEY% P %R%  %B%%FG%Cet ordinateur seulement%R%
echo             %FAINT%Le plus sûr · choix par défaut%R%
echo.
echo      %KEY% T %R%  %B%%FG%Ordinateur + téléphone%R%
echo             %FAINT%Même Wi-Fi · protégé par un mot de passe%R%
echo.
echo    %LINE%──────────────────────────────────────────────────────%R%
<nul set /p "=   %FAINT%P dans 6 s · appuie sur %FG%P%FAINT% ou %FG%T%FAINT% %R%"
choice /c PT /t 6 /d P /n >nul
if errorlevel 2 goto askpw
goto go

:askpw
set "FLAGS=--phone"
cls
echo.
echo    %LINE%╭────────────────────────────────────────────────────╮%R%
echo    %LINE%│%R%  %B%%FG%╭↓╮  Frame%R%                                        %LINE%│%R%
echo    %LINE%│%R%  %B%%FG%╰─╯  %R%%MUTED%Garde tout. Télécharge mieux.%R%                %LINE%│%R%
echo    %LINE%╰────────────────────────────────────────────────────╯%R%
echo.
echo    %FAINT%MOT DE PASSE DU TÉLÉPHONE%R%
echo.
echo      %KEY% ↵ %R%  %B%%FG%En générer un automatiquement%R%
echo             %FAINT%Recommandé · affiché dans la fenêtre%R%
echo.
echo      %KEY% - %R%  %B%%FG%Aucun mot de passe%R%
echo             %AMBER%Déconseillé · tout le Wi-Fi peut entrer%R%
echo.
echo             %FAINT%ou tape le tien puis Entrée%R%
echo.
set "PW="
set /p "PW=   %GREEN%›%R% "
if "%PW%"=="-" set "FLAGS=--phone --no-password"
if defined PW if not "%PW%"=="-" set "FRAME_PASSWORD=%PW%"
goto go
:run
if /i "%~1"=="phone" set "FLAGS=--phone"
:go
py -3 -c "import gallery_dl, PIL" >nul 2>&1 || (
  echo.
  echo    %FAINT%Premier lancement : installation de gallery-dl et Pillow…%R%
  py -3 -m pip install -r requirements.txt
)
where ffmpeg >nul 2>&1 && goto ffok
if exist "%~dp0.noffmpeg" goto ffok
where winget >nul 2>&1 || goto ffok
echo.
echo    %FAINT%ffmpeg permet d'analyser aussi les vidéos similaires en arrière-plan.%R%
choice /c ON /n /m "   Installer ffmpeg maintenant ? [O]ui / [N]on : "
if errorlevel 2 (echo.>"%~dp0.noffmpeg") else winget install --id Gyan.FFmpeg -e --silent
:ffok
cls
start "" /b cmd /c "timeout /t 2 /nobreak >nul & start "" http://localhost:8765"
py -3 server\frame_server.py %FLAGS%
echo.
echo    %FAINT%Frame s'est arrêté. Appuie sur une touche pour fermer.%R%
pause >nul
