@echo off

setlocal

cd /d "%~dp0"

call "%~dp0monarca_env_fase2_gemma27.cmd"

rem Corrida completa: ignorar limite de prueba (20) del env

set MONARCA_FASE2_LIMITE_RAFAGAS=



echo.

echo ============================================================

echo  FASE 2 REANUDAR — continuar tras crash / interrupcion

echo  fundacional_qwen14_v1 · gemma2:27b · sin wipe staging

echo.

echo  Solo shards pendientes (--solo-pendientes)

echo  NO usa --reiniciar-staging ni --forzar-redestilacion

echo.

echo  Requisito: Ollama corriendo con gemma2:27b

echo.

echo  Progreso: data\staging_fase2\fundacional_qwen14_v1\progreso_fase2.log

echo  Auditoria: logs_caja_negra\ULTIMA_CORRIDA_FASE2.md

echo ============================================================

echo.



python correr_fase2_destilacion.py --checkpoint-id fundacional_qwen14_v1 --solo-pendientes

set RC=%ERRORLEVEL%



echo.

if %RC% EQU 0 (

  echo [OK] Reanudacion terminada. Revisar staging y ULTIMA_CORRIDA_FASE2.md

) else (

  echo [AVISO] Revisar progreso_fase2.log — puede haber shards pendientes

)

exit /b %RC%

