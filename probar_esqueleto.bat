@echo off
title Monarca - Walking Skeleton v0.1
cd /d "%~dp0"
call "%~dp0monarca_env.bat" 2>nul

echo.
echo  ========================================
echo   Esqueleto 5 columnas - prueba headless
echo ========================================
echo.
echo  Requiere Ollama activo (iniciar_ollama.bat)
echo.

if "%~1"=="" (
  echo  Uso:
  echo    probar_esqueleto.bat segmentar   ^(solo cortar^)
  echo    probar_esqueleto.bat digierir     ^(pipeline completo^)
  echo    probar_esqueleto.bat validar      ^(Columna 5^)
  echo.
  goto :segmentar
)

if /I "%~1"=="segmentar" goto :segmentar
if /I "%~1"=="digierir" goto :digierir
if /I "%~1"=="validar" goto :validar
echo  Comando desconocido: %~1
exit /b 1

:segmentar
python digerir_documento.py fixtures\lote_analista\fragmento_01.md --solo-segmentar --modo-crudo
exit /b %ERRORLEVEL%

:digierir
python digerir_documento.py fixtures\lote_analista\fragmento_01.md --digierir --modo-crudo
echo.
echo  Exit code: %ERRORLEVEL%  ^(0=OK  2=conflicto Tribunal^)
exit /b %ERRORLEVEL%

:validar
python digerir_documento.py --validar --texto "[DECISIÓN OPERATIVA] Ejecutar si NETO >= 1%% tras Cerebro del Árbitro."
exit /b %ERRORLEVEL%
