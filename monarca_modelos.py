"""
Enrutador híbrido de modelos Ollama — Monarca / Shadow Army.

Roles:
  - Director (Llama 3): tubería principal — compat legacy.
  - Obrero: Aduana / S1–S4 (pre-digestor) — render de referencia 16B.
  - Analista: Juez de consenso / triage profundo — 32B.
  - Bibliotecario: Arquitecto / fusión Códice — 32B.
  - Juez Supremo (DeepSeek): selector UI / rol legacy en panel.
  - Ingeniero (Qwen): chat / traducción a código (panel).

Sobrescribible vía variables de entorno (ver monarca_env.bat).
"""

from __future__ import annotations

import os

MODEL_DIRECTOR = os.environ.get("MONARCA_MODEL_DIRECTOR", "llama3:latest")
MODEL_JUEZ_SUPREMO = os.environ.get("MONARCA_MODEL_JUEZ", "deepseek-coder-v2:latest")
MODEL_INGENIERO = os.environ.get("MONARCA_MODEL_INGENIERO", "qwen2.5-coder:latest")

MODEL_OBRERO = os.environ.get("MONARCA_MODEL_OBRERO", MODEL_DIRECTOR)
MODEL_ANALISTA = os.environ.get("MONARCA_MODEL_ANALISTA", MODEL_DIRECTOR)
MODEL_BIBLIOTECARIO = os.environ.get("MONARCA_MODEL_BIBLIOTECARIO", MODEL_DIRECTOR)
MODEL_MAP = os.environ.get("MONARCA_MODEL_MAP", MODEL_DIRECTOR)

TIMEOUT_OBRERO = int(os.environ.get("MONARCA_TIMEOUT_OBRERO", "300"))
TIMEOUT_ANALISTA = int(os.environ.get("MONARCA_TIMEOUT_ANALISTA", "600"))
TIMEOUT_BIBLIOTECARIO = int(os.environ.get("MONARCA_TIMEOUT_BIBLIOTECARIO", "420"))


def modelo_director() -> str:
    return MODEL_DIRECTOR


def modelo_obrero() -> str:
    return MODEL_OBRERO


def modelo_analista() -> str:
    return MODEL_ANALISTA


def modelo_bibliotecario() -> str:
    return MODEL_BIBLIOTECARIO


def modelo_map() -> str:
    return MODEL_MAP


def modelo_juez_supremo() -> str:
    return MODEL_JUEZ_SUPREMO


def modelo_ingeniero() -> str:
    return MODEL_INGENIERO


def resumen_roles() -> dict[str, str]:
    return {
        "Director": MODEL_DIRECTOR,
        "Obrero": MODEL_OBRERO,
        "Analista": MODEL_ANALISTA,
        "Bibliotecario": MODEL_BIBLIOTECARIO,
        "MAP": MODEL_MAP,
        "Juez Supremo": MODEL_JUEZ_SUPREMO,
        "Ingeniero": MODEL_INGENIERO,
    }
