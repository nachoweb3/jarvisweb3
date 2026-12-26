"""Editor sencillo de la configuración de Freefall (config.toml)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import tkinter as tk
from tkinter import messagebox

RAIZ = Path(__file__).resolve().parent
CONFIG = Path.home() / ".config" / "freefall" / "config.toml"


def cargar() -> dict:
    if CONFIG.is_file():
        with CONFIG.open("rb") as f:
            return tomllib.load(f)
    return {}


def guardar(datos: dict) -> None:
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    lineas = []
    for k in ("provider", "decider", "stt", "stt_language"):
        if k in datos and datos[k]:
            lineas.append(f'{k} = "{datos[k]}"')
    lineas.append("")
    lineas.append("[base_urls]")
    lineas.append(f'ollama = "{datos.get("ollama", "http://127.0.0.1:11434/v1")}"')
    CONFIG.write_text("\n".join(lineas) + "\n", encoding="utf-8")


def main() -> None:
    cfg = cargar()
    root = tk.Tk()
    root.title("Configurar Jarvis")
    root.geometry("520x320")
    campos = [
        ("provider", "Modelo (provider)", cfg.get("provider", "")),
        ("decider", "Decisor (decider)", cfg.get("decider", "local")),
        ("stt", "Reconocimiento (stt)", cfg.get("stt", "whisper:small")),
        ("stt_language", "Idioma (stt_language)", cfg.get("stt_language", "es")),
        ("ollama", "URL Ollama", (cfg.get("base_urls") or {}).get("ollama", "http://127.0.0.1:11434/v1")),
    ]
    entradas = {}
    for i, (clave, etiqueta, valor) in enumerate(campos):
        tk.Label(root, text=etiqueta).grid(row=i, column=0, sticky="w", padx=10, pady=6)
        e = tk.Entry(root, width=46)
        e.insert(0, valor)
        e.grid(row=i, column=1, padx=10, pady=6)
        entradas[clave] = e

    def guardar_y_cerrar():
        datos = {k: v.get().strip() for k, v in entradas.items()}
        try:
            guardar(datos)
            messagebox.showinfo("Configurar Jarvis", f"Guardado en {CONFIG}")
            root.destroy()
        except Exception as exc:
            messagebox.showerror("Error", str(exc))

    tk.Button(root, text="Guardar", command=guardar_y_cerrar).grid(row=len(campos), column=0, columnspan=2, pady=12)
    root.mainloop()


if __name__ == "__main__":
    main()