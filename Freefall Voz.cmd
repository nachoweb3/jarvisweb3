@echo off
setlocal
title Freefall Voz
chcp 65001 >nul
rem Abre Freefall con el CLI de Python en modo voz (micrófono).
rem Usa el modelo local de Ollama y el reconocimiento en español de config.toml.
cd /d "%~dp0freefall" || goto :no_dir
set "PYTHONIOENCODING=utf-8"
echo Freefall - control por voz (modelo local de Ollama, reconocimiento en español)
echo.
echo   - El programa preguntará si quieres activar el modo LIVE:
echo     escribe  live  y pulsa Enter para que pueda actuar en tu PC.
echo   - Habla en español cuando veas "voice: microphone".
echo   - Pulsa Esc dos veces seguidas para detenerlo todo.
echo   - Para solo simular (sin actuar), edita este archivo y quita --live.
echo.
rem Detecta el monitor de la ventana activa y lo pasa como --display N.
rem Si no se detecta, Freefall usa el monitor donde está el cursor.
set "DISP="
for /f "delims=" %%M in ('.venv\Scripts\python.exe ..\monitor_activo.py 2^>nul') do set "DISP=%%M"
if defined DISP goto :con_display
echo   - No se detectó la ventana activa: se usa el monitor del cursor.
".venv\Scripts\freefall.exe" run --live --voice %*
goto :run_done
:con_display
echo   - Ventana activa en el monitor %DISP%: se pasa --display %DISP%.
".venv\Scripts\freefall.exe" run --live --voice --display %DISP% %*
:run_done
set "CODE=%ERRORLEVEL%"
echo.
echo Freefall terminó (código %CODE%).
pause
endlocal & exit /b %CODE%

:no_dir
echo No se encontró la carpeta freefall junto a este archivo.
pause
exit /b 1
