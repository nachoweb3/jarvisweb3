@echo off
setlocal
cd /d "%~dp0freefall"
echo [1/4] Creando entorno virtual...
py -3.12 -m venv .venv || py -3.11 -m venv .venv || (echo No se encontro Python 3.11+ & exit /b 1)
echo [2/4] Instalando dependencias...
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -e ".[dev,voice,local-stt]"
echo [3/4] Descargando modelo de voz (whisper:small)...
.venv\Scripts\freefall.exe speech-model install whisper:small
echo [4/4] Listo. Configura freefall en %%USERPROFILE%%\.config\freefall\config.toml
pause