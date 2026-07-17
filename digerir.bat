@echo off
cd /d "%~dp0"
if "%~1"=="" (
  echo Uso: digerir.bat archivo.md [--digierir]
  echo Ejemplo: digerir.bat historial.md --digierir
  exit /b 1
)
python digerir_documento.py %*
exit /b %ERRORLEVEL%
