@echo off
rem Lance Horaria pour qu'un téléphone connecté au MÊME Wi-Fi que ce PC puisse l'ouvrir.
rem Démonstration seulement : n'utilisez pas ce mode sur un Wi-Fi public.
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
  echo Installation d'abord : python -m venv venv puis venv\Scripts\pip install -r requirements.txt
  pause
  exit /b 1
)
for /f "usebackq delims=" %%i in (`powershell -NoProfile -Command "(Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.InterfaceAlias -notmatch 'Loopback|vEthernet|VirtualBox|VMware' -and $_.IPAddress -notlike '169.254*' } | Sort-Object InterfaceMetric | Select-Object -First 1).IPAddress"`) do set IP=%%i
if "%IP%"=="" (
  echo Ce PC ne semble connecté à aucun réseau Wi-Fi.
  pause
  exit /b 1
)
set DEBUG=True
set ALLOWED_HOSTS=%IP%,localhost,127.0.0.1
set NOUVELLE=0
if not exist db.sqlite3 set NOUVELLE=1
venv\Scripts\python.exe manage.py migrate --noinput >nul
if %NOUVELLE%==1 (
  echo Préparation de la démonstration, une minute...
  venv\Scripts\python.exe manage.py donnees_demo
)
echo.
echo  Sur le téléphone (même Wi-Fi que ce PC), ouvrez :  http://%IP%:8040/
echo.
echo  Si Windows demande d'autoriser Python sur le réseau, cochez « Réseaux privés » puis Autoriser.
echo  Pour arrêter : fermez cette fenêtre.
echo.
venv\Scripts\python.exe manage.py runserver 0.0.0.0:8040 --noreload
pause
