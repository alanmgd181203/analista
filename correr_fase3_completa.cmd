@echo off
setlocal
cd /d "%~dp0"
call "%~dp0monarca_env_fase3.cmd"

echo.
echo ============================================================
echo  FASE 3 COMPLETA — Códice + Compostera/Chroma
echo  Checkpoint: fundacional_qwen14_v1
echo  Modelo: llama3:latest (Bibliotecario — NO gemma Fase 2)
echo  Pendientes: reanuda automatico (21/308 ya hechos si corriste prueba 10)
echo.
echo  Requisito: Ollama + llama3
echo  Indice: logs_caja_negra\ULTIMA_CORRIDA_FASE3.md
echo ============================================================
echo.

python preparar_fase3.py
if errorlevel 1 (
  echo.
  echo ERROR preflight. Corrige Ollama/modelo antes de continuar.
  exit /b 1
)

python correr_fase3_codice.py --checkpoint-id fundacional_qwen14_v1 --sync
set RC=%ERRORLEVEL%

echo.
if %RC% EQU 0 (
  echo [OK] Fase 3 finalizada o sin pendientes. Revisar ULTIMA_CORRIDA_FASE3.md y manual_v2
  echo Si manual_v2\01-04 sigue en plantilla: sincronizar_codice_fase3.cmd
) else (
  echo [AVISO] Revisar consola — relanza este mismo .cmd para reanudar
)
exit /b %RC%
