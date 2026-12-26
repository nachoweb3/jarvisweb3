@echo off
setlocal
rem Abre la interfaz futurista de Jarvis (sin ventana de consola).
rem Si prefieres el modo consola: freefall\.venv\Scripts\python.exe jarvis_escucha.py
cd /d "%~dp0" || goto :no_dir
if not exist "freefall\.venv\Scripts\pythonw.exe" goto :no_python
start "" "freefall\.venv\Scripts\pythonw.exe" "jarvis_gui.py" %*
exit /b 0

:no_python
echo No se encontro el entorno de Python de Freefall.
pause
exit /b 1

:no_dir
echo No se encontro la carpeta del proyecto.
pause
exit /b 1
