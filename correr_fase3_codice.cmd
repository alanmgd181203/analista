@echo off
setlocal
cd /d "%~dp0"
call "%~dp0monarca_env_fase3.cmd"
python correr_fase3_codice.py %*
