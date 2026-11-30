@echo off
rem Pozabljeno geslo: odstrani geslo vsem skrbnikom (Administracija). Podatki ostanejo.
rem Samo enemu uporabniku:  py -3 server.py --config config.ini --reset-password --user Ime
cd /d "%~dp0"
py -3 server.py --config config.ini --reset-password
pause
