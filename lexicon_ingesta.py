"""
Glosario vivo (S3.5) — taxonomía de etiquetas acumulada durante ingest de referencia.

Se persiste en data/lexicon_ingesta.json y se inyecta en S3 para reutilizar etiquetas
cronológicamente o proponer conceptos inéditos.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any

ROOT = Path(__file__).resolve().parent
LEXICON_PATH = ROOT / "data" / "lexicon_ingesta.json"
PREFIJO = "[LEXICON-INGESTA]"

_lock = Lock()
_PAT_ETIQUETA = re.compile(r"^#[A-Za-z][\w]{2,}$")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _normalizar_etiqueta(raw: str) -> str:
    t = (raw or "").strip()
    if not t:
        return ""
    if not t.startswith("#"):
        t = f"#{t.lstrip('#')}"
    if not _PAT_ETIQUETA.match(t):
        return ""
    partes = t[1:].split("_")
    return "#" + "_".join(p[:1].upper() + p[1:] if p else p for p in partes if p)


def _cargar_raw() -> dict[str, Any]:
    if not LEXICON_PATH.exists():
        return {
            "version": 1,
            "actualizado_utc": "",
            "checkpoint_id": "",
            "etiquetas": {},
        }
    try:
        data = json.loads(LEXICON_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("lexicon no es objeto")
        data.setdefault("version", 1)
        data.setdefault("etiquetas", {})
        return data
    except (OSError, json.JSONDecodeError, ValueError):
        return {
            "version": 1,
            "actualizado_utc": "",
            "checkpoint_id": "",
            "etiquetas": {},
        }


def _guardar_raw(data: dict[str, Any]) -> None:
    LEXICON_PATH.parent.mkdir(parents=True, exist_ok=True)
    data["actualizado_utc"] = _utc_now()
    LEXICON_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def listar_etiquetas_lexicon() -> list[str]:
    """Etiquetas registradas en el glosario vivo, ordenadas por uso descendente."""
    with _lock:
        data = _cargar_raw()
        items = data.get("etiquetas") or {}
    ordenadas = sorted(
        items.items(),
        key=lambda kv: (-int((kv[1] or {}).get("usos") or 0), kv[0].lower()),
    )
    return [k for k, _ in ordenadas if k]


def etiquetas_para_supervisor(
    base_maestras: list[str] | None = None,
    *,
    max_total: int = 120,
) -> list[str]:
    """
    Lista fusionada para prompts S3: maestras del manual + lexicon vivo.
    Las del lexicon van primero (más recientes en la ingest).
    """
    vistos: set[str] = set()
    salida: list[str] = []
    for etq in listar_etiquetas_lexicon():
        key = etq.lower()
        if key in vistos:
            continue
        vistos.add(key)
        salida.append(etq)
    if base_maestras:
        for etq in base_maestras:
            key = etq.lower()
            if key in vistos:
                continue
            vistos.add(key)
            salida.append(etq)
    return salida[:max_total]


def registrar_etiquetas_modulo(
    temas: list[str],
    temas_posibilidad: dict[str, str] | None = None,
    *,
    modulo_indice: int | None = None,
    checkpoint_id: str = "",
) -> list[str]:
    """
    Tras S3: añade etiquetas nuevas al lexicon e incrementa usos.
    Devuelve las etiquetas nuevas registradas en esta llamada.
    """
    pos = dict(temas_posibilidad or {})
    candidatas: list[str] = []
    for t in temas or []:
        n = _normalizar_etiqueta(t)
        if n:
            candidatas.append(n)
    for t, color in pos.items():
        if str(color).lower() in ("verde", "amarillo"):
            n = _normalizar_etiqueta(t)
            if n:
                candidatas.append(n)

    nuevas: list[str] = []
    with _lock:
        data = _cargar_raw()
        if checkpoint_id:
            data["checkpoint_id"] = checkpoint_id
        registro = dict(data.get("etiquetas") or {})
        for etq in candidatas:
            key = etq
            entry = dict(registro.get(key) or {})
            if not entry:
                entry = {
                    "primera_vez_utc": _utc_now(),
                    "usos": 0,
                    "modulo_origen": modulo_indice,
                }
                nuevas.append(etq)
            entry["usos"] = int(entry.get("usos") or 0) + 1
            entry["ultimo_uso_utc"] = _utc_now()
            if modulo_indice is not None:
                entry["ultimo_modulo"] = modulo_indice
            registro[key] = entry
        data["etiquetas"] = registro
        _guardar_raw(data)
    return nuevas


def vincular_checkpoint(checkpoint_id: str) -> None:
    """Asocia el lexicon activo a un fascículo de checkpoint."""
    cid = (checkpoint_id or "").strip()
    if not cid:
        return
    with _lock:
        data = _cargar_raw()
        data["checkpoint_id"] = cid
        _guardar_raw(data)


def resetear_lexicon() -> None:
    """Solo tests / nueva ingest fundacional."""
    with _lock:
        if LEXICON_PATH.exists():
            LEXICON_PATH.unlink()


def resumen_lexicon() -> dict[str, Any]:
    with _lock:
        data = _cargar_raw()
    etiquetas = data.get("etiquetas") or {}
    return {
        "total": len(etiquetas),
        "checkpoint_id": data.get("checkpoint_id") or "",
        "actualizado_utc": data.get("actualizado_utc") or "",
    }
