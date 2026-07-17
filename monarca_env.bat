@echo off
rem Perfil Monarca: i7 + 32 GB RAM + RTX 4060 (8 GB VRAM, laptop)
rem 4 slots paralelos: caben en VRAM con llama3 8B cuantizado sin saturar la GPU.

set MONARCA_MAP_WORKERS=4
set OLLAMA_NUM_PARALLEL=4
set OLLAMA_MAX_LOADED_MODELS=2
set OLLAMA_FLASH_ATTENTION=1
set OLLAMA_NUM_GPU=999

rem Enrutador hibrido (monarca_modelos.py)
set MONARCA_MODEL_DIRECTOR=llama3:latest
set MONARCA_MODEL_JUEZ=deepseek-coder-v2:latest
set MONARCA_MODEL_INGENIERO=qwen2.5-coder:latest
set MONARCA_JUEZ_SUPREMO_SIM=0.72
