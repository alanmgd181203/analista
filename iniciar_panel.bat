@echo off
title Panel de Sombras
cd /d "%~dp0"
call "%~dp0monarca_env.bat"

echo.
echo  ========================================
echo   Panel de Sombras - Shadow Army
echo  ========================================
echo.
echo  Perfil: i7 + 32 GB RAM + RTX 4060
echo  Map-Reduce: %MONARCA_MAP_WORKERS% hilos ^| Ollama parallel: %OLLAMA_NUM_PARALLEL%
echo.
echo  IMPORTANTE: inicia Ollama con iniciar_ollama.bat ANTES de usar La Licuadora.
echo  Abriendo http://localhost:8501 en el navegador...
echo  NO cierres esta ventana mientras uses la app.
echo.

python -m streamlit run panel_sombras.py

if errorlevel 1 (
    echo.
    echo  ERROR al iniciar. Prepara el entorno con:
    echo    preparar_entorno.bat
    echo  o manualmente:
    echo    pip install -r requirements.txt
    echo.
    pause
)
