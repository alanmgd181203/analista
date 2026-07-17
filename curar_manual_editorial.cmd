@echo off
setlocal
cd /d "%~dp0"
call "%~dp0monarca_env_fase3.cmd"

echo.
echo ============================================================
echo  CURACION EDITORIAL — dedupe, Sub-regla, listado humano
echo  Checkpoint: fundacional_qwen14_v1
echo  Listado: logs_caja_negra\CORRECCIONES_PENDIENTES_HUMANO.md
echo ============================================================
echo.

python curar_manual_editorial.py --checkpoint-id fundacional_qwen14_v1 %*
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
  echo [OK] Revisar CORRECCIONES_PENDIENTES_HUMANO.md
) else (
  echo [AVISO] Revisar consola
)
exit /b %RC%
