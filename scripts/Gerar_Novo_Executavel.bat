@echo off
chcp 65001 >nul
title Compilador - Central de Musica
cd /d "%~dp0.."

echo ========================================================
echo    COMPILANDO NOVO EXECUTAVEL (CentralDeMusica.exe)
echo ========================================================
echo.

echo [1/3] Fechando instancias abertas do CentralDeMusica.exe (se houver)...
taskkill /F /IM CentralDeMusica.exe >nul 2>&1

echo [2/3] Gerando o novo executavel com PyInstaller + FFmpeg...
python apps\desktop\build_exe.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERRO] Ocorreu uma falha durante a compilacao!
    pause
    exit /b %ERRORLEVEL%
)

echo.
echo [3/3] Tudo pronto!
echo ========================================================
echo Executavel atualizado em:
echo %~dp0..\dist\CentralDeMusica\CentralDeMusica.exe
echo ========================================================
echo.
set /p ABRIR="Deseja abrir o programa agora? (S/N): "
if /I "%ABRIR%"=="S" (
    start "" "%~dp0..\dist\CentralDeMusica\CentralDeMusica.exe"
)
