@echo off
cd /d "%~dp0"

start "" "%~dp0runtime\python\python.exe" manage.py runserver 127.0.0.1:8000

timeout /t 3 /nobreak >nul

start "" "http://127.0.0.1:8000/"