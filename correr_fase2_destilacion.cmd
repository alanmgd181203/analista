@echo off
setlocal
cd /d "%~dp0"
set MONARCA_SOLO_DESTILACION=1
set MONARCA_SIM_V5_ONLY=1
set MONARCA_FASE2_VOZ_MONARCA=1
python correr_fase2_destilacion.py %*
