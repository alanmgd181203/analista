#!/usr/bin/env python3
"""
Preflight Fase 3 — Ollama + llama3 (Bibliotecario / Track B ligero).

Uso:
  call monarca_env_fase3.cmd
  python preparar_fase3.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

OLLAMA_TAGS = "http://127.0.0.1:11434/api/tags"
OLLAMA_GENERATE = "http://127.0.0.1:11434/api/generate"
MODELO_DEFAULT = "llama3:latest"


def _modelo() -> str:
    return (
        os.environ.get("MONARCA_MODEL_BIBLIOTECARIO")
        or os.environ.get("MONARCA_MODEL_DIRECTOR")
        or MODELO_DEFAULT
    ).strip()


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
    base = obj.split(":")[0]
    return any(nl.startswith(base) for nl in instalados)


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
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return False


def main() -> int:
    modelo = _modelo()
    print(f"[PREFLIGHT-FASE3] Modelo Bibliotecario/Director: {modelo}", flush=True)

    try:
        tags = _ollama_tags()
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"[PREFLIGHT-FASE3] ERROR: Ollama no responde ({exc})", flush=True)
        print("  Inicia Ollama y vuelve a intentar.", flush=True)
        return 1

    if not _modelo_disponible(tags, modelo):
        print(f"[PREFLIGHT-FASE3] ERROR: modelo `{modelo}` no instalado.", flush=True)
        print(f"  Modelos: {', '.join(tags[:8])}{'…' if len(tags) > 8 else ''}", flush=True)
        print(f"  Sugerencia: ollama pull {modelo.split(':')[0]}", flush=True)
        return 1

    print("[PREFLIGHT-FASE3] Ping modelo…", flush=True)
    if not _ping_modelo(modelo):
        print(f"[PREFLIGHT-FASE3] ERROR: `{modelo}` no generó respuesta.", flush=True)
        return 1

    from staging_fase2 import StagingFase2Store

    ck = os.environ.get("MONARCA_CHECKPOINT_ID", "fundacional_qwen14_v1").strip()
    staging = StagingFase2Store(ck)
    res = staging.resumen()
    if res["fase2_completados"] < res["objetivo_shards"]:
        print(
            f"[PREFLIGHT-FASE3] AVISO: Fase 2 incompleta "
            f"({res['fase2_completados']}/{res['objetivo_shards']})",
            flush=True,
        )
        return 1

    pend = res["objetivo_shards"] - res["fase3_completados"]
    print(
        f"[PREFLIGHT-FASE3] OK · Fase 2 {res['fase2_completados']}/{res['objetivo_shards']} · "
        f"Fase 3 pendientes ~{pend} shard(s)",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
