@echo off
if exist "%~dp0dist\CentralDeMusica\CentralDeMusica.exe" (
    start "" "%~dp0dist\CentralDeMusica\CentralDeMusica.exe"
) else (
    start "" pythonw "%~dp0app.py"
)
exit
