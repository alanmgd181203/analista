#!/usr/bin/env python3
"""
Preflight Fase 2 con Gemma 2 27B como Director (destilador / escriba / clasificador).

Uso:
  call monarca_env_fase2_gemma27.cmd
  python preparar_fase2_gemma27.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OLLAMA_TAGS = "http://127.0.0.1:11434/api/tags"
OLLAMA_GENERATE = "http://127.0.0.1:11434/api/generate"
MODELO_DIRECTOR = "gemma2:27b"


def _log(msg: str) -> None:
    print(msg, flush=True)


def _modelo_director() -> str:
    return (os.environ.get("MONARCA_MODEL_DIRECTOR") or MODELO_DIRECTOR).strip()


def _ollama_tags() -> list[str]:
    req = urllib.request.Request(OLLAMA_TAGS, method="GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [str(m.get("name") or "") for m in data.get("models") or []]


def _modelo_disponible(nombres: list[str], objetivo: str) -> bool:
    obj = objetivo.strip().lower()
    instalados = {n.lower() for n in nombres}
    if obj in instalados:
        return True
    return any(nl == obj or nl.startswith(obj + "-") for nl in instalados)


def _ping_modelo(modelo: str) -> bool:
    body = json.dumps(
        {"model": modelo, "prompt": "OK", "stream": False, "options": {"num_predict": 1}}
    ).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA_GENERATE,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            json.loads(resp.read().decode("utf-8"))
        return True
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, OSError):
        return False


def main() -> int:
    modelo = _modelo_director()
    map_w = os.environ.get("MONARCA_MAP_WORKERS", "?")
    parallel = os.environ.get("OLLAMA_NUM_PARALLEL", "?")

    _log(f"[PREFLIGHT-FASE2] Director (MAP): {modelo}")
    _log(f"[PREFLIGHT-FASE2] MAP_WORKERS={map_w} · OLLAMA_NUM_PARALLEL={parallel}")

    ck = (os.environ.get("MONARCA_CHECKPOINT_ID") or "fundacional_qwen14_v1").strip()
    staging = ROOT / "data" / "staging_fase2" / ck
    _log(f"[PREFLIGHT-FASE2] Checkpoint fuente: {ck}")
    _log(f"[PREFLIGHT-FASE2] Staging destino: {staging}")

    if int(map_w) if str(map_w).isdigit() else 0 > 1:
        _log(
            "[PREFLIGHT-FASE2] AVISO: MAP_WORKERS>1 con gemma2:27b en 8GB VRAM "
            "puede fallar — usa MONARCA_MAP_WORKERS=1."
        )

    try:
        nombres = _ollama_tags()
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, json.JSONDecodeError) as exc:
        _log(f"[PREFLIGHT-FASE2] ERROR: Ollama no responde ({exc})")
        return 1

    if not _modelo_disponible(nombres, modelo):
        _log(f"[PREFLIGHT-FASE2] ERROR: «{modelo}» no está instalado.")
        _log(f"  Ejecuta: ollama pull {modelo}")
        return 1

    _log("[PREFLIGHT-FASE2] Ping corto al Director (primera carga puede tardar ~1-2 min)…")
    if not _ping_modelo(modelo):
        _log(f"[PREFLIGHT-FASE2] ERROR: ping falló con «{modelo}».")
        return 1

    _log("[PREFLIGHT-FASE2] OK — listo para correr_fase2_prueba_10_gemma_forzado.cmd")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
