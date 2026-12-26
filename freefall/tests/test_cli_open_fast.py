"""Apertura rápida de apps en la CLI de Windows («abre <app>»).

La ruta rápida abre la app sin modelo, sin captura y sin bucle del planner.
Aquí apps_win se sustituye por un doble: no se abre ninguna app real.
"""

import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from freefall import cli
from freefall.config import Config


@pytest.fixture
def apps_win_falso(monkeypatch):
    import freefall.act

    class AppNotFound(LookupError):
        pass

    fake = SimpleNamespace(AppNotFound=AppNotFound, launch=Mock())
    monkeypatch.setitem(sys.modules, "freefall.act.apps_win", fake)
    monkeypatch.setattr(freefall.act, "apps_win", fake, raising=False)
    return fake


def _args(*flags):
    return cli.build_parser().parse_args(["run", "--provider", "fake:demo", *flags])


def _cfg(tmp_path):
    return Config(provider="fake:demo", decider="fake", data_dir=str(tmp_path), runs_dir=str(tmp_path / "runs"))


def _sin_modelo(*args, **kwargs):
    raise AssertionError("se construyó el modelo")


@pytest.mark.parametrize(
    "text, name",
    [
        ("Abre la calculadora.", "calculadora"),
        ("abre el bloc de notas", "bloc de notas"),
        ("abre youtube.com", "https://youtube.com"),
    ],
)
def test_abrir_al_instante_abre_app_y_responde_en_dos_lineas(apps_win_falso, text, name):
    apps_win_falso.launch.return_value = SimpleNamespace(name="calc")
    lines = []
    assert cli._abrir_al_instante(text, lines.append) == 0
    apps_win_falso.launch.assert_called_once_with(name)
    assert lines == [
        f"task: {text}",
        "result: done after 0 turn(s), 0 command(s): abierto calc (al instante, sin modelo)",
    ]


@pytest.mark.parametrize(
    "text",
    ["escribe hola", "abre el bloc de notas y escribe hola", "abre"],
)
def test_abrir_al_instante_deja_pasar_lo_demas(apps_win_falso, text):
    lines = []
    assert cli._abrir_al_instante(text, lines.append) is None
    apps_win_falso.launch.assert_not_called()
    assert lines == []


def test_abrir_al_instante_deja_pasar_si_la_app_no_existe(apps_win_falso):
    apps_win_falso.launch.side_effect = apps_win_falso.AppNotFound("no encontré la app «xyz»")
    lines = []
    assert cli._abrir_al_instante("abre la calculadora", lines.append) is None
    assert lines == []


def test_run_live_en_windows_usa_la_ruta_rapida_sin_modelo(tmp_path, monkeypatch, capsys, apps_win_falso):
    apps_win_falso.launch.return_value = SimpleNamespace(name="calc")
    tele = Mock()
    monkeypatch.setattr(cli, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr("freefall.telemetry.Telemetry", Mock(return_value=tele))
    monkeypatch.setattr("freefall.providers.get_provider", _sin_modelo)
    args = _args("--live", "--yes-live", "--no-confirm", "--text", "abre la calculadora")
    assert asyncio.run(cli._run_async(args, _cfg(tmp_path))) == 0
    apps_win_falso.launch.assert_called_once_with("calculadora")
    out = capsys.readouterr().out
    assert "task: abre la calculadora" in out
    assert "result: done after 0 turn(s), 0 command(s): abierto calc (al instante, sin modelo)" in out
    tele.close.assert_called_once()


@pytest.mark.parametrize(
    "platform, flags",
    [
        ("win32", []),  # dry-run: nunca abre de verdad
        ("linux", ["--live", "--yes-live", "--no-confirm"]),
        ("darwin", ["--live", "--yes-live", "--no-confirm"]),
    ],
)
def test_run_solo_usa_la_ruta_rapida_en_live_windows(tmp_path, monkeypatch, apps_win_falso, platform, flags):
    def ruta_rapida_prohibida(*args, **kwargs):
        raise AssertionError("no debe usarse la ruta rápida")

    monkeypatch.setattr(cli, "sys", SimpleNamespace(platform=platform))
    monkeypatch.setattr(cli, "_abrir_al_instante", ruta_rapida_prohibida)
    monkeypatch.setattr("freefall.telemetry.Telemetry", Mock())
    monkeypatch.setattr("freefall.providers.get_provider", _sin_modelo)
    args = _args(*flags, "--text", "abre la calculadora")
    with pytest.raises(AssertionError, match="se construyó el modelo"):
        asyncio.run(cli._run_async(args, _cfg(tmp_path)))
    apps_win_falso.launch.assert_not_called()


@pytest.mark.parametrize(
    "text, no_existe",
    [
        ("abre el bloc de notas y escribe hola", False),
        ("abre la calculadora", True),
    ],
    ids=["tarea-compuesta", "app-inexistente"],
)
def test_run_live_en_windows_cae_al_modelo_si_no_se_abre(tmp_path, monkeypatch, apps_win_falso, text, no_existe):
    if no_existe:
        apps_win_falso.launch.side_effect = apps_win_falso.AppNotFound("no encontré la app")
    monkeypatch.setattr(cli, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr("freefall.telemetry.Telemetry", Mock())
    monkeypatch.setattr("freefall.providers.get_provider", _sin_modelo)
    args = _args("--live", "--yes-live", "--no-confirm", "--text", text)
    with pytest.raises(AssertionError, match="se construyó el modelo"):
        asyncio.run(cli._run_async(args, _cfg(tmp_path)))
    assert apps_win_falso.launch.call_count == int(no_existe)
