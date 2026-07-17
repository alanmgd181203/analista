"""
Validación rápida de integridad del código extraído del chat (Gemini/exports).
"""

from __future__ import annotations

import re

PATRONES_CODIGO_INCOMPLETO: tuple[re.Pattern[str], ...] = (
    re.compile(r"^\s*#\s*\.\.\.", re.MULTILINE),
    re.compile(r"\(agrega el resto", re.IGNORECASE),
    re.compile(r"agrega el resto de", re.IGNORECASE),
    re.compile(r"\.\.\.\s*\(", re.IGNORECASE),
    re.compile(r"Aquí van las funciones", re.IGNORECASE),
    re.compile(r"No olvides incluir", re.IGNORECASE),
    re.compile(r"resto de tus monedas", re.IGNORECASE),
    re.compile(r"funciones de soporte que ya tenías", re.IGNORECASE),
)

MENSAJE_HUD = "[⚠️ Código incompleto en origen Gemini]"
MENSAJE_FORMATO_IRRECONOCIBLE = "[⚠️ Formato Irreconocible]"

_MARCADORES_METADATOS_PIPELINE = (
    "meta_pre_digestor:",
    "pre_etiqueta:",
    "masticador_v4:",
    "supervisores:",
    "codigo_encapsulado:",
    "perfil_intencion:",
)
_MARCADOR_CUERPO_ADUANA = re.compile(
    r"(?m)^### \[(?:ARQUITECTO|CONTEXTO(?: IA)?|CONTEXTO ·)"
)


def _es_paquete_pre_digestor_valido(texto: str) -> bool:
    """Frontmatter V4 + cuerpo ### [ARQUITECTO · …] — ingesta normal, no basura."""
    t = (texto or "").strip()
    if "META_PRE_DIGESTOR:" not in t:
        return False
    if not _MARCADOR_CUERPO_ADUANA.search(t):
        return False
    partes = re.split(r"(?m)^---\s*$", t, maxsplit=2)
    if len(partes) >= 3:
        return bool(_MARCADOR_CUERPO_ADUANA.search(partes[2]))
    return True


def detectar_metadatos_pipeline_reingestados(texto: str) -> bool:
    """True si el pegado parece YAML/frontmatter accidental, no conversación V4."""
    t = (texto or "").strip()
    if not t:
        return False
    if _es_paquete_pre_digestor_valido(t):
        return False
    if re.search(r"(?m)^META_PRE_DIGESTOR\s*:", t):
        return True
    if re.search(r"(?m)^---\s*\nMETA_PRE_DIGESTOR\s*:", t):
        return True
    low = t.lower()
    hits = sum(1 for m in _MARCADORES_METADATOS_PIPELINE if m in low)
    return hits >= 3


def detectar_codigo_incompleto_en_origen(codigo: str) -> tuple[bool, str]:
    """
    True si el maletín parece truncado o con placeholders del chat de origen.
    """
    texto = (codigo or "").strip()
    if not texto:
        return False, ""
    for patron in PATRONES_CODIGO_INCOMPLETO:
        coincidencia = patron.search(texto)
        if coincidencia:
            fragmento = texto[max(0, coincidencia.start() - 20) : coincidencia.end() + 40]
            return True, fragmento.replace("\n", " ")[:120]
    return False, ""
