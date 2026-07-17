@echo off
title Ollama - Panel de Sombras
cd /d "%~dp0"
call "%~dp0monarca_env.bat"

echo.
echo  Ollama con perfil RTX 4060 / 32 GB RAM
echo  OLLAMA_NUM_PARALLEL=%OLLAMA_NUM_PARALLEL%
echo  MONARCA_MAP_WORKERS=%MONARCA_MAP_WORKERS%
echo.
echo  Deja esta ventana abierta mientras uses La Licuadora.
echo.

ollama serve

pause
