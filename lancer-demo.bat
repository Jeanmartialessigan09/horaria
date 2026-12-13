@echo off
rem Lance la démonstration de Horaria sur ce PC (Windows), puis ouvre le navigateur.
cd /d "%~dp0"
if not exist venv\Scripts\python.exe (
  echo Installation d'abord : python -m venv venv puis venv\Scripts\pip install -r requirements.txt
  pause
  exit /b 1
)
set DEBUG=True
set NOUVELLE=0
if not exist db.sqlite3 set NOUVELLE=1
venv\Scripts\python.exe manage.py migrate --noinput >nul
if %NOUVELLE%==1 (
  echo Préparation de la démonstration, une minute...
  venv\Scripts\python.exe manage.py donnees_demo
)
echo.
echo Horaria est ouvert sur http://127.0.0.1:8040/
echo Pour arrêter : fermez cette fenêtre.
echo.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8040/"
venv\Scripts\python.exe manage.py runserver 127.0.0.1:8040 --noreload
pause
