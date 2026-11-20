@echo off
title Bot AutoCaptura - CatalogoCNC + UGS
cd /d "%~dp0"
echo ======================================================================
echo   Bot AutoCaptura · CatalogoCNC + Universal Gcode Sender (UGS)
echo ======================================================================

python -c "import mss, PIL, requests, numpy" 2>nul
if errorlevel 1 (
    echo [*] Instalando dependencias necesarias desde requirements.txt ...
    python -m pip install -r requirements.txt
)

start "" python gui_bot.py
