"""
Flags de entrada, modos brainstorm y agrupación temática de sesión.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

FLAG_BRAINSTORM = re.compile(
    r"^\s*\[BRAINSTORM(?::([^\]]+))?\]\s*",
    re.IGNORECASE,
)

FLAG_MODO_DISENO = re.compile(
    r"^\s*\[MODO\s*:\s*([^\]]+)\]\s*",
    re.IGNORECASE,
)

TEMAS_SESION: dict[str, tuple[str, ...]] = {
    "reportes_telegram": (
        "telegram",
        "puente",
        "rastreador",
        "cron├│metro",
        "cronometro",
        "reporte horario",
        "reporte de la hora",
        "horas cerradas",
        "fill v├ílido",
        "fill valido",
        "contador_fills",
        "enviar_telegram",
        "botfather",
        "userinfobot",
        "chat_id",
    ),
    "gestion_riesgo": ("tolerancia a fallos", "stop loss", "drawdown", "riesgo"),
    "infraestructura_api": ("api", "bybit", "webhook", "endpoint", "conexi├│n api"),
}

BRAINSTORM_DEFAULT = "00_brainstorming.md"

def extraer_flags_entrada(texto: str) -> tuple[dict, str]:
    """Elimina flags al inicio y devuelve metadatos + cuerpo limpio."""
    flags: dict = {}
    cuerpo = texto.strip()
    while True:
        m = FLAG_BRAINSTORM.match(cuerpo)
        if m:
            flags["brainstorm"] = True
            slug = (m.group(1) or "").strip().lower()
            slug = re.sub(r"[^\w-]+", "_", slug).strip("_") if slug else ""
            flags["brainstorm_slug"] = slug or "general"
            cuerpo = cuerpo[m.end() :].strip()
            continue
        m = FLAG_MODO_DISENO.match(cuerpo)
        if m:
            modo = (m.group(1) or "").strip().lower()
            flags["modo_diseno"] = modo in ("dise├▒o", "diseno", "design", "d")
            cuerpo = cuerpo[m.end() :].strip()
            continue
        break
    return flags, cuerpo

def archivo_brainstorm(slug: str) -> str:
    if slug in ("general", ""):
        return BRAINSTORM_DEFAULT
    return f"00_brainstorm_{slug}.md"

def es_modo_brainstorm(flags: dict) -> bool:
    return bool(flags.get("brainstorm"))

def detectar_tema_sesion(texto: str) -> str | None:
    t = texto.lower()
    mejor: tuple[int, str | None] = (0, None)
    for tema, keywords in TEMAS_SESION.items():
        score = sum(1 for k in keywords if k in t)
        if score > mejor[0]:
            mejor = (score, tema)
    return mejor[1] if mejor[0] >= 2 else None

def agrupar_ideas_por_tema(ideas: list[dict]) -> dict[str, list[dict]]:
    """Agrupa ideas del mismo lote por tema detectado."""
    grupos: dict[str, list[dict]] = {}
    sueltos: list[dict] = []
    for idea in ideas:
        tema = detectar_tema_sesion(idea.get("texto", ""))
        if tema:
            grupos.setdefault(tema, []).append(idea)
        else:
            sueltos.append(idea)
    if sueltos:
        grupos["_sin_tema"] = sueltos
    return grupos

def append_brainstorm(archivo: str, titulo: str, contenido: str) -> None:
    """Anexa entrada timestamped al archivo de brainstorming."""
    from manual_zonas import MANUAL_ZONAS, ensure_manual_v2_structure, read_zona, write_zona

    ensure_manual_v2_structure()
    if archivo not in MANUAL_ZONAS:
        MANUAL_ZONAS[archivo] = {
            "titulo": f"Brainstorm ┬╖ {titulo}",
            "descripcion": "Caja de arena ΓÇö ideas sin pasar por ChromaDB.",
            "default": (
                f"# Brainstorm ┬╖ {titulo}\n\n"
                "> Modo `[BRAINSTORM]` ΓÇö no sincroniza con el Juez.\n\n"
            ),
        }
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    bloque = f"\n\n---\n\n## {stamp}\n\n{contenido.strip()}\n"
    actual = read_zona(archivo)
    write_zona(archivo, actual.rstrip() + bloque)

def es_modo_diseno(flags: dict, texto: str) -> bool:
    from pipeline_conversacion import es_documento_diseno
    if flags.get('modo_diseno'):
        return True
    return es_documento_diseno(texto)


def etiqueta_por_tema(tema: str) -> str:
    mapping = {
        "reportes_telegram": "#Notificaciones_Alertas",
        "gestion_riesgo": "#Gestion_Riesgo",
        "infraestructura_api": "#Infraestructura_API",
    }
    return mapping.get(tema, "#General")
