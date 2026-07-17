@echo off
setlocal
cd /d "%~dp0"
call "%~dp0monarca_env_fase2_gemma27.cmd"
rem Corrida COMPLETA: ignorar limite de prueba (20) del env
set MONARCA_FASE2_LIMITE_RAFAGAS=

echo.
echo ============================================================
echo  FASE 2 OVERNIGHT — TODAS las rafagas del checkpoint
echo  fundacional_qwen14_v1: ~185 rafagas, ~308 shards
echo  Estimado: ~13 h (gemma2:27b, MAP workers=1)
echo  Perfil: gemma27_forzado + reintentos automaticos (x3)
echo.
echo  Requisito: Ollama corriendo con gemma2:27b
echo.
echo  Si se interrumpe (crash, apagado): reanudar con
echo    correr_fase2_reanudar_gemma27.cmd
echo  (continua solo pendientes, sin borrar staging)
echo.
echo  Al volver revisar:
echo    logs_caja_negra\PREPARACION_FASE3.md
echo    logs_caja_negra\ULTIMA_CORRIDA_FASE2.md
echo    data\staging_fase2\fundacional_qwen14_v1\progreso_fase2.log
echo ============================================================
echo.

python correr_fase2_overnight.py --checkpoint-id fundacional_qwen14_v1
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
  echo [OK] Fase 2 completa. Siguiente: correr_fase3_codice.cmd
) else (
  echo [AVISO] Revisar PREPARACION_FASE3.md — puede haber shards pendientes
)
exit /b %RC%
