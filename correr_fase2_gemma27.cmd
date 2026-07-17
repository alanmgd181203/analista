@echo off
setlocal
cd /d "%~dp0"
call "%~dp0monarca_env_fase2_gemma27.cmd"
python correr_fase2_destilacion.py %*
