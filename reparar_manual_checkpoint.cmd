@echo off
setlocal
cd /d "%~dp0"
call "%~dp0monarca_env_fase3.cmd"

echo.
echo ============================================================
echo  REPARACION MANUAL — blindajes codigo sobre contenido existente
echo  Checkpoint: fundacional_qwen14_v1
echo  Reconstruye sandbox + Códice desde Chroma + staging
echo  NO re-corre Fase 1/2/3 completas
echo  Indice: logs_caja_negra\REPARACION_MANUAL.md
echo ============================================================
echo.

python reparar_manual_checkpoint.py --checkpoint-id fundacional_qwen14_v1 %*
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
  echo [OK] Revisar manual_v2\ y REPARACION_MANUAL.md
) else (
  echo [AVISO] Revisar consola
)
exit /b %RC%
