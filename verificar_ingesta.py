#!/usr/bin/env python3
"""Preflight — Ollama + modelo Obrero antes de corrida larga ingest_checkpoint."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

OLLAMA_TAGS = "http://127.0.0.1:11434/api/tags"
OLLAMA_GENERATE = "http://127.0.0.1:11434/api/generate"


def _modelo_obrero() -> str:
    return (os.environ.get("MONARCA_MODEL_OBRERO") or "gemma2:27b").strip()


def _ollama_tags() -> list[str]:
    req = urllib.request.Request(OLLAMA_TAGS, method="GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [str(m.get("name") or "") for m in data.get("models") or []]


def _modelo_disponible(nombres: list[str], objetivo: str) -> bool:
    """Coincidencia estricta de tag (qwen2.5:14b ≠ qwen2.5:32b)."""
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
        with urllib.request.urlopen(req, timeout=180) as resp:
            json.loads(resp.read().decode("utf-8"))
        return True
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, OSError):
        return False


def main() -> int:
    modelo = _modelo_obrero()
    print(f"[PREFLIGHT] Modelo Obrero: {modelo}")

    try:
        nombres = _ollama_tags()
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, json.JSONDecodeError) as exc:
        print(f"[PREFLIGHT] ERROR: Ollama no responde en {OLLAMA_TAGS} ({exc})")
        print("  Inicia Ollama y vuelve a intentar.")
        return 1

    if not _modelo_disponible(nombres, modelo):
        print(f"[PREFLIGHT] ERROR: modelo «{modelo}» no está en ollama list.")
        print("  Modelos locales:", ", ".join(nombres[:8]), "…" if len(nombres) > 8 else "")
        print(f"  Ejecuta: ollama pull {modelo}")
        return 1

    print("[PREFLIGHT] Modelo encontrado — ping corto (puede tardar ~30s la primera vez)…")
    if not _ping_modelo(modelo):
        print(f"[PREFLIGHT] ERROR: Ollama no generó con «{modelo}».")
        return 1

    print("[PREFLIGHT] OK — listo para ingest_checkpoint.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
