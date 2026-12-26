@echo off
setlocal
cd /d "%~dp0"
if not exist freefall\.venv\Scripts\pyinstaller.exe (
  echo Instalando PyInstaller...
  freefall\.venv\Scripts\python.exe -m pip install pyinstaller
)
freefall\.venv\Scripts\pyinstaller.exe --noconsole --onefile --icon jarvis.ico --name Jarvis jarvis_gui.py
echo Ejecutable en dist\Jarvis.exe