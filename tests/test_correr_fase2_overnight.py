"""Tests — lógica de reanudación en correr_fase2_overnight."""

from __future__ import annotations

from correr_fase2_overnight import _construir_cmd_pase1, decidir_modo_pase1


def test_decidir_modo_desde_cero_sin_progreso() -> None:
    resumen = {"fase2_completados": 0, "estado_fase2": "pendiente"}
    assert decidir_modo_pase1(resumen) == "desde_cero"
    assert decidir_modo_pase1(resumen, desde_cero=True) == "desde_cero"


def test_decidir_modo_resumir_con_progreso() -> None:
    resumen = {"fase2_completados": 42, "estado_fase2": "en_progreso"}
    assert decidir_modo_pase1(resumen) == "resumir"


def test_decidir_modo_desde_cero_fuerza_wipe() -> None:
    resumen = {"fase2_completados": 100, "estado_fase2": "en_progreso"}
    assert decidir_modo_pase1(resumen, desde_cero=True) == "desde_cero"


def test_decidir_modo_completado_no_resume() -> None:
    resumen = {"fase2_completados": 308, "estado_fase2": "completado"}
    assert decidir_modo_pase1(resumen) == "desde_cero"


def test_construir_cmd_pase1_desde_cero() -> None:
    cmd = _construir_cmd_pase1("python", "fundacional_qwen14_v1", modo="desde_cero", limite_rafagas=None)
    assert "--reiniciar-staging" in cmd
    assert "--forzar-redestilacion" in cmd
    assert "--solo-pendientes" not in cmd


def test_construir_cmd_pase1_resumir() -> None:
    cmd = _construir_cmd_pase1("python", "fundacional_qwen14_v1", modo="resumir", limite_rafagas=None)
    assert cmd == [
        "python",
        "correr_fase2_destilacion.py",
        "--checkpoint-id",
        "fundacional_qwen14_v1",
        "--solo-pendientes",
    ]


def test_construir_cmd_pase1_limite_rafagas() -> None:
    cmd = _construir_cmd_pase1("python", "ck", modo="desde_cero", limite_rafagas=10)
    assert cmd[-2:] == ["--limite-rafagas", "10"]
