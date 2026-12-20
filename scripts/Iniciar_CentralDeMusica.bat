@echo off
if exist "%~dp0..\dist\CentralDeMusica\CentralDeMusica.exe" (
    start "" "%~dp0..\dist\CentralDeMusica\CentralDeMusica.exe"
) else (
    start "" pythonw "%~dp0..\apps\desktop\app.py"
)
exit
