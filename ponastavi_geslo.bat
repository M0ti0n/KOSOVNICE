@echo off
rem Izbriše pozabljeno geslo za skupne nastavitve. Podatki ostanejo.
cd /d "%~dp0"
py -3 server.py --config config.ini --reset-password
pause
