@echo off
cd /d "%~dp0"
py -3 publicar.py
if errorlevel 1 (
    echo.
    echo No se pudo publicar el repositorio. Revisa el error anterior.
    pause
    exit /b 1
)
echo.
echo Repositorio de Kodi publicado en GitHub.
pause
