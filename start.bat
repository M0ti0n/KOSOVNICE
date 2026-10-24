@echo off
rem Zagon Kosovnic (ročno). Za trajno delovanje glej README – Windows storitev.
cd /d "%~dp0"
if not exist config.ini copy config.example.ini config.ini >nul
py -3 server.py --config config.ini
pause
