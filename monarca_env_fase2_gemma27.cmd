@echo off
rem Fase 2 — Gemma 2 27B Director + destilador forzado + Analista LLM.
rem Fase 1 (Aduana) sigue siendo checkpoint qwen14; cambia tuberia MAP/Escriba.
set MONARCA_SOLO_DESTILACION=1
set MONARCA_SIM_V5_ONLY=0
set MONARCA_FASE2_VOZ_MONARCA=1
set MONARCA_FASE2_PERFIL=gemma27_forzado
set MONARCA_FORZAR_DESTILADOR_OLLAMA=1
set MONARCA_COMPOSTERA_SOLO_EXPLICACION_UTIL=1
set MONARCA_MODEL_DIRECTOR=gemma2:27b
set MONARCA_MAP_WORKERS=1
set OLLAMA_NUM_PARALLEL=1
set OLLAMA_MAX_LOADED_MODELS=1
set MONARCA_TIMEOUT_OBRERO=900
set MONARCA_OLLAMA_KEEP_ALIVE=30m
set MONARCA_CHECKPOINT_DIR=data\checkpoints
rem Limite solo para pruebas 10/20 (correr_fase2_prueba_*_gemma_forzado.cmd).
rem Corrida completa / overnight: correr_fase2_overnight_gemma27.cmd (sin limite).
set MONARCA_FASE2_LIMITE_RAFAGAS=20
