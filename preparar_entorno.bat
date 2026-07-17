@echo off
title Preparar Monarca - Shadow Army
cd /d "%~dp0"

echo.
echo  ========================================
echo   Preparar entorno limpio - Monarca
echo  ========================================
echo.
echo  - Restaura manual_v2/ vacio
echo  - Borra ChromaDB y logs previos
echo  - Instala dependencias Python
echo  - Verifica Ollama
echo.

python preparar_entorno.py
if errorlevel 1 (
    echo.
    echo  Preparacion completada con avisos. Revisa la salida arriba.
) else (
    echo.
    echo  Entorno listo para empezar pruebas.
)
echo.
pause
