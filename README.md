# jarvisweb3 — Jarvis: control por voz y visual del PC

Asistente de voz con interfaz futurista (J.A.R.V.I.S.) que controla tu PC en
Windows. Se activa con la palabra clave **«Actívate Jarvis»** y ejecuta tus
órdenes con [Freefall](https://github.com/walidboulanouar/freefall) sobre un
modelo local de [Ollama](https://ollama.com). Todo corre en tu máquina: el
reconocimiento de voz (Whisper) y el modelo de lenguaje son locales.

## Qué hace

- **Interfaz futurista** (`jarvis_gui.py`): ventana sin marco con un «cerebro»
  animado, ojos que siguen el cursor y un ecualizador de voz. Mientras está
  abierta, escucha siempre.
- **Activador por voz**: di «Actívate Jarvis» y tu orden. Si la orden va en la
  misma frase, se ejecuta ya; si no, Jarvis escucha la siguiente frase.
- **Apertura rápida de apps**: «abre el bloc de notas», «abre telegram»,
  «abre la calculadora» se resuelven al instante, sin llamar al modelo.
- **Voz en español** con reconocimiento local (Whisper `small`), sin enviar
  audio a la nube.
- **Multi-monitor**: detecta el monitor de la ventana activa y centra la app
  abierta en ese monitor.
- **Aviso sonoro** al empezar y al terminar cada orden.

## Requisitos

- Windows 10 u 11.
- Python 3.11 o superior (se recomienda 3.12 o 3.13).
- [Ollama](https://ollama.com) corriendo en local con un modelo descargado.
- Micrófono (se prefiere un RØDE; si no hay, usa el micrófono predeterminado
  de Windows).
- `ffmpeg` opcional (solo si grabas WAV de prueba).

## Instalación

1. Clona el repositorio:

   ```bat
   git clone https://github.com/nachoweb3/jarvisweb3.git
   cd jarvisweb3
   ```

2. Crea el entorno virtual de Freefall e instala las dependencias:

   ```bat
   cd freefall
   py -3.12 -m venv .venv
   .venv\Scripts\python.exe -m pip install -e ".[dev,voice,local-stt]"
   ```

3. Descarga el modelo de voz local (Whisper small):

   ```bat
   .venv\Scripts\freefall.exe speech-model install whisper:small
   ```

4. Descarga y arranca Ollama con tu modelo. Por ejemplo:

   ```bat
   ollama pull hf.co/mradermacher/Qwen3.5-4B-SOMPOA-heresy-v2-GGUF:Q4_K_M
   ollama serve
   ```

   (Ollama debe escuchar en `http://127.0.0.1:11435` si usas ese modelo; ajusta
   la URL en la configuración.)

5. Configura Freefall. Edita (o crea) el archivo
   `%USERPROFILE%\.config\freefall\config.toml`:

   ```toml
   provider = "ollama:hf.co/mradermacher/Qwen3.5-4B-SOMPOA-heresy-v2-GGUF:Q4_K_M"
   decider = "local"
   stt = "whisper:small"
   stt_language = "es"

   [base_urls]
   ollama = "http://127.0.0.1:11435/v1"
   ```

6. (Opcional) Coloca tu icono `jarvis.ico` en la raíz del proyecto (ya
   incluido).

## Uso

### Interfaz futurista (recomendado)

Doble clic en `Jarvis.cmd` o ejecuta:

```bat
freefall\.venv\Scripts\pythonw.exe jarvis_gui.py
```

Se abre la ventana de Jarvis. Mientras esté abierta, escucha siempre. Di:

- «Actívate Jarvis, abre el bloc de notas»
- «Actívate Jarvis, abre telegram»
- «Actívate Jarvis, abre la calculadora»

Las órdenes se ejecutan en modo *live* (actúa en tu PC). Pulsa `Esc` para
cerrar la ventana.

### Modo consola

```bat
freefall\.venv\Scripts\python.exe jarvis_escucha.py
```

Escucha continuamente y lanza Freefall en modo live. Para probar sin ejecutar
órdenes:

```bat
freefall\.venv\Scripts\python.exe jarvis_escucha.py --solo-escuchar
```

Para probar con un archivo WAV:

```bat
freefall\.venv\Scripts\python.exe jarvis_escucha.py --wav prueba.wav
```

### Solo Freefall (sin Jarvis)

```bat
cd freefall
.venv\Scripts\freefall.exe run --live --yes-live --no-confirm --text "abre el bloc de notas"
```

### Modo voz de Freefall

Doble clic en `Freefall Voz.cmd` o:

```bat
cd freefall
.venv\Scripts\freefall.exe run --live --voice
```

## Configuración

| Clave | Significado |
|---|---|
| `provider` | Modelo que planifica las acciones (`ollama:...`, `openai:...`, etc.). |
| `decider` | Modelo de decisiones rápidas. `local` = heurísticas sin red. |
| `stt` | Reconocimiento de voz. `whisper:small` = local, 99 idiomas. |
| `stt_language` | Idioma del reconocimiento (`es`, `en`, `fr`, ...). |
| `[base_urls].ollama` | URL del servidor Ollama. |

## Multi-monitor

`Freefall Voz.cmd` detecta el monitor de la ventana activa con
`monitor_activo.py` y pasa `--display N` a Freefall. Si no se detecta, se usa
el monitor donde está el cursor. En la interfaz GUI, las apps abiertas se
centran en el monitor capturado.

## Cierre de aplicaciones

Jarvis no cierra apps que ya estén abiertas. Solo abre y actúa sobre ellas.
Para detener una ejecución en curso, pulsa `Esc` dos veces seguidas.

## Pruebas

Las pruebas de Freefall se ejecutan con pytest:

```bat
cd freefall
.venv\Scripts\python.exe -m pytest -q
```

Pruebas añadidas para la apertura rápida:

- `tests/test_apps_win.py`
- `tests/test_cli_open_fast.py`
- casos en `tests/test_instant.py` y `tests/test_platform.py`

## Estructura del proyecto

```
jarvisweb3/
├── README.md
├── LICENSE
├── .gitignore
├── Jarvis.cmd                 # Abre la interfaz futurista sin consola
├── Freefall Voz.cmd           # Freefall en modo voz (español)
├── jarvis.ico                 # Icono de la ventana
├── jarvis_gui.py              # Interfaz futurista (Tkinter)
├── jarvis_escucha.py          # Escucha continua con palabra clave
├── monitor_activo.py          # Detecta el monitor de la ventana activa
└── freefall/                  # Motor Freefall (Python)
    ├── src/freefall/...
    ├── tests/...
    └── ...
```

## Solución de problemas

- **«The speech model whisper:small is not downloaded»**: ejecuta
  `freefall speech-model install whisper:small`.
- **Ollama no responde**: verifica que `ollama serve` esté corriendo y que la
  URL en `config.toml` coincida con el puerto.
- **No se reconoce la voz**: comprueba el micrófono y que `stt_language = "es"`.
- **La ventana de Jarvis no aparece**: asegúrate de usar `pythonw.exe` y de
  tener `jarvis.ico` en la raíz.
- **Una app no se abre**: revisa que esté instalada. Las apps de la Microsoft
  Store se abren por su AUMID.

## Créditos

Basado en [Freefall](https://github.com/walidboulanouar/freefall) (MIT).
Adaptado para Windows con voz en español, activador «Actívate Jarvis»,
interfaz futurista y apertura rápida de aplicaciones.

## Licencia

MIT. Ver [LICENSE](LICENSE).
