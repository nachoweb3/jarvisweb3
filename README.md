<p align="center">
  <img src="assets/jarvis-banner.jpg" alt="Banner de Jarvis" width="100%">
</p>

# jarvisweb3 — Jarvis: control por voz y visual del PC

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows-0078D4?style=for-the-badge&logo=windows" alt="Windows">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/voice-Whisper%20local-00d4ff?style=for-the-badge" alt="Whisper">
  <img src="https://img.shields.io/badge/AI-Ollama%20local-ffb020?style=for-the-badge" alt="Ollama">
  <img src="https://img.shields.io/badge/license-MIT-green?style=for-the-badge" alt="MIT">
  <img src="https://img.shields.io/github/stars/nachoweb3/jarvisweb3?style=for-the-badge" alt="Stars">
</p>

<p align="center">
  <b>Di «Actívate Jarvis» y tu PC obedece.</b><br>
  Asistente de voz con interfaz futurista que controla Windows por voz y visión,<br>
  con reconocimiento de voz y modelo de IA 100% locales.
</p>

<p align="center">
  <img src="assets/jarvis-interface.jpg" alt="Interfaz futurista de Jarvis" width="900">
</p>

---

## Índice

- [Qué es](#qué-es)
- [Demo visual](#demo-visual)
- [Características](#características)
- [Arquitectura](#arquitectura)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Uso](#uso)
- [Configuración](#configuración)
- [Multi-monitor](#multi-monitor)
- [Pruebas](#pruebas)
- [Estructura](#estructura-del-proyecto)
- [Solución de problemas](#solución-de-problemas)
- [Créditos y licencia](#créditos-y-licencia)

---

## Qué es

**jarvisweb3** es un asistente de voz con una interfaz futurista (J.A.R.V.I.S.)
que controla tu PC en Windows. Se activa con la palabra clave
**«Actívate Jarvis»** y ejecuta tus órdenes con
[Freefall](https://github.com/walidboulanouar/freefall) sobre un modelo local de
[Ollama](https://ollama.com). Todo corre en tu máquina: el reconocimiento de
voz (Whisper) y el modelo de lenguaje son locales. Nada se envía a la nube.

## Demo visual

<p align="center">
  <img src="assets/jarvis-interface.jpg" alt="Interfaz futurista de Jarvis" width="900">
</p>

La ventana muestra un «cerebro» animado con red neuronal, ojos que siguen el
 cursor, un ecualizador de voz en tiempo real y el estado actual (en espera,
 escuchando, procesando, trabajando).

## Características

- 🧠 **Interfaz futurista** (`jarvis_gui.py`): ventana sin marco con un
  «cerebro» animado, ojos que siguen el cursor, red neuronal con pulsos y un
  ecualizador de voz en tiempo real.
- 🎙️ **Activador por voz**: di «Actívate Jarvis» y tu orden. Si la orden va en
  la misma frase, se ejecuta ya; si no, Jarvis escucha la siguiente frase.
- ⚡ **Apertura rápida de apps**: «abre el bloc de notas», «abre telegram»,
  «abre la calculadora» se resuelven al instante, sin llamar al modelo.
- 🇪🇸 **Voz en español** con reconocimiento local (Whisper `small`), sin
  enviar audio a la nube.
- 🖥️ **Multi-monitor**: detecta el monitor de la ventana activa y centra la
  app abierta en ese monitor.
- 🔔 **Aviso sonoro** al empezar y al terminar cada orden.
- 🛑 **No cierra apps** que ya estén abiertas; solo abre y actúa.
- 🛡️ **Parada de emergencia**: pulsa `Esc` dos veces seguidas para detener
  todo.

## Arquitectura

```mermaid
flowchart LR
    A[🎙️ Micrófono] --> B[jarvis_escucha.py<br/>palabra clave]
    B -->|orden| C[jarvis_gui.py<br/>interfaz futurista]
    C --> D[Freefall CLI<br/>modo live]
    D --> E{¿apertura rápida?}
    E -->|sí| F[apps_win.py<br/>abre al instante]
    E -->|no| G[Ollama local<br/>modelo de IA]
    G --> H[Ejecutor<br/>ratón y teclado]
    H --> I[🖥️ Tu PC]
    I -->|frames| G
    J[monitor_activo.py] --> D
```

## Requisitos

- Windows 10 u 11.
- Python 3.11 o superior (se recomienda 3.12 o 3.13).
- [Ollama](https://ollama.com) corriendo en local con un modelo descargado.
- Micrófono (se prefiere un RØDE; si no hay, usa el predeterminado de
  Windows).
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

   (Ollama debe escuchar en `http://127.0.0.1:11435` si usas ese modelo;
   ajusta la URL en la configuración.)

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

6. (Opcional) El icono `jarvis.ico` ya está incluido en la raíz.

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

## Herramientas incluidas

- `instalar.cmd`: instala todo (venv, dependencias, modelo de voz).
- `configurar.py`: editor visual de `config.toml`.
- `doctor.py`: comprueba el entorno (Python, Freefall, config, modelo, Ollama, micrófono).
- `build_exe.cmd`: genera `dist/Jarvis.exe` con PyInstaller.
- `monitor_activo.py`: detecta el monitor de la ventana activa.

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

## Créditos y licencia

Basado en [Freefall](https://github.com/walidboulanouar/freefall) (MIT).
Adaptado para Windows con voz en español, activador «Actívate Jarvis»,
interfaz futurista y apertura rápida de aplicaciones.

Licencia MIT. Ver [LICENSE](LICENSE).
