@echo off
rem Abre o VNZ Clipper: liga o servidor local e abre o navegador. Feche esta janela pra desligar.
title VNZ Clipper
cd /d "%~dp0backend"
if not exist ".venv\Scripts\python.exe" (
  echo Instalando o app pela primeira vez...
  py -3.12 -m venv .venv || python -m venv .venv
  ".venv\Scripts\python.exe" -m pip install -q -r requirements.txt
)
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8765"
".venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8765
