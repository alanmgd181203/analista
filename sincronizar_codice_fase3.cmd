@echo off
setlocal
cd /d "%~dp0"
call "%~dp0monarca_env_fase3.cmd"

echo.
echo ============================================================
echo  SYNC CODICE — Chroma produccion -^> manual_v2/01-04
echo  Checkpoint: fundacional_qwen14_v1
echo  No re-procesa Compostera ni duplica vectores
echo  Indice: logs_caja_negra\SYNC_CODICE_FASE3.md
echo ============================================================
echo.

python sincronizar_codice_fase3.py --checkpoint-id fundacional_qwen14_v1 %*
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
  echo [OK] Revisar manual_v2\01-04 y SYNC_CODICE_FASE3.md
) else (
  echo [AVISO] Revisar consola
)
exit /b %RC%
