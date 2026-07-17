@echo off
title Instalando modelos Ollama - Shadow Army
cd /d "%~dp0"

echo.
echo  ========================================
echo   Instalando modelos para Panel Sombras
echo  ========================================
echo.
echo  Ya instalados: llama3, qwen2.5-coder, deepseek-coder-v2
echo  Pendientes: llava, mistral-nemo, gemma2
echo.
echo  NO cierres esta ventana hasta que termine.
echo.

echo [1/3] Descargando llava...
ollama pull llava
if errorlevel 1 goto error

echo [2/3] Descargando mistral-nemo...
ollama pull mistral-nemo
if errorlevel 1 goto error

echo [3/3] Descargando gemma2...
ollama pull gemma2
if errorlevel 1 goto error

echo.
echo  Todos los modelos instalados correctamente.
ollama list
echo.
pause
exit /b 0

:error
echo.
echo  ERROR en la descarga. Verifica tu conexion e intenta de nuevo.
pause
exit /b 1
