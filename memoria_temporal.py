"""
Columna 2 — Memoria temporal (cursor de documento + peso viejo/reciente).

Extiende el buffer de hilo con posición en documento largo y fecha inferida
para que Tribunal y Triage distingan Opción A (Códice) vs B (idea nueva).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

PREFIJO = "[MEMORIA-TEMPORAL]"

PATRON_ISO = re.compile(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b")
PATRON_DMY = re.compile(r"\b(\d{1,2})[/-](\d{1,2})[/-](20\d{2}|\d{2})\b")
PATRON_MES_ANIO = re.compile(
    r"(?i)\b(?:enero|febrero|marzo|abril|mayo|junio|julio|agosto|"
    r"septiembre|octubre|noviembre|diciembre)\s+(20\d{2})\b"
)
MESES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fecha_valida(y: int, m: int, d: int) -> str | None:
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def inferir_fecha_desde_texto(texto: str, *, ventana: int = 1200) -> str | None:
    """Primera fecha plausible en el encabezado del bloque (ISO YYYY-MM-DD)."""
    muestra = (texto or "")[:ventana]
    if not muestra.strip():
        return None

    match = PATRON_ISO.search(muestra)
    if match:
        return _fecha_valida(int(match.group(1)), int(match.group(2)), int(match.group(3)))

    for match in PATRON_DMY.finditer(muestra):
        d, m, y = int(match.group(1)), int(match.group(2)), match.group(3)
        y = int(y) if len(y) == 4 else 2000 + int(y)
        iso = _fecha_valida(y, m, d)
        if iso:
            return iso

    match = PATRON_MES_ANIO.search(muestra)
    if match:
        mes_txt = match.group(0).split()[0].lower()
        anio = int(match.group(1))
        mes = MESES.get(mes_txt, 0)
        if mes:
            return _fecha_valida(anio, mes, 1)

    return None


def clasificar_peso_temporal(fecha_iso: str | None) -> str:
    """
    Peso relativo de la unidad respecto al presente.
    legacy = probable ley antigua · reciente = idea nueva.
    """
    if not fecha_iso:
        return "desconocido"
    try:
        d = date.fromisoformat(fecha_iso)
    except ValueError:
        return "desconocido"
    dias = (date.today() - d).days
    if dias < 0:
        return "reciente"
    if dias <= 120:
        return "reciente"
    if dias <= 540:
        return "intermedio"
    return "legacy"


def comparar_peso_temporal(fecha_a: str | None, fecha_b: str | None) -> str:
    """Relación temporal entre dos fechas inferidas."""
    if not fecha_a or not fecha_b:
        return "desconocido"
    try:
        da = date.fromisoformat(fecha_a)
        db = date.fromisoformat(fecha_b)
    except ValueError:
        return "desconocido"
    if db > da:
        return "b_mas_reciente"
    if da > db:
        return "a_mas_reciente"
    return "misma_epoca"


def registrar_contexto_unidad(
    *,
    texto: str,
    fuente: str = "",
    indice: int = 0,
    total: int = 0,
    offset_aprox: int = 0,
) -> dict[str, Any]:
    """Persiste cursor de documento en hilo_sesion.json (Columna 2)."""
    from hilo_sesion import actualizar_cursor_documento

    fecha = inferir_fecha_desde_texto(texto)
    peso = clasificar_peso_temporal(fecha)
    cursor = {
        "fuente": fuente or "pegado",
        "unidad_indice": int(indice or 0),
        "unidad_total": int(total or 0),
        "offset_aprox": int(offset_aprox or 0),
        "fecha_inferida": fecha,
        "peso_temporal": peso,
        "actualizado_utc": _utc_now(),
    }
    actualizar_cursor_documento(cursor)
    return cursor


def registrar_contexto_esqueleto(
    *,
    texto: str,
    fuente: str = "",
    indice: int = 0,
    total: int = 0,
) -> dict[str, Any]:
    """
    Columna 2 v0.1 — bloque_N secuencial + fecha inferida o hoy.

    La posición en el documento simula antigüedad cuando no hay fechas explícitas.
    """
    from hilo_sesion import actualizar_cursor_documento

    fecha = inferir_fecha_desde_texto(texto) or date.today().isoformat()
    idx = int(indice or 0)
    tot = int(total or 0)
    if tot > 1 and idx > 0:
        ratio = idx / tot
        if ratio <= 0.4:
            peso = "legacy"
        elif ratio <= 0.75:
            peso = "intermedio"
        else:
            peso = "reciente"
    else:
        peso = clasificar_peso_temporal(fecha)

    cursor = {
        "fuente": fuente or "documento",
        "unidad_indice": idx,
        "unidad_total": tot,
        "bloque_secuencial": f"bloque_{idx}" if idx else "bloque_0",
        "fecha_inferida": fecha,
        "peso_temporal": peso,
        "modo": "esqueleto_v01",
        "actualizado_utc": _utc_now(),
    }
    actualizar_cursor_documento(cursor)
    return cursor


def registrar_contexto_pegado(texto: str) -> dict[str, Any]:
    """Cursor mínimo para pegado manual (sin cola)."""
    return registrar_contexto_unidad(texto=texto, fuente="pegado_manual", indice=1, total=1)


def leer_contexto_temporal() -> dict[str, Any]:
    from hilo_sesion import leer_hilo_sesion

    return dict(leer_hilo_sesion().get("cursor_documento") or {})


def formatear_linea_temporal(meta: dict[str, Any] | None) -> str:
    if not meta:
        return "Temporal: desconocido"
    fuente = meta.get("fuente") or "?"
    idx = meta.get("unidad_indice")
    tot = meta.get("unidad_total")
    pos = f"{idx}/{tot}" if idx and tot else "—"
    fecha = meta.get("fecha_inferida") or "sin fecha"
    peso = meta.get("peso_temporal") or "desconocido"
    bloque = meta.get("bloque_secuencial")
    extra = f" · {bloque}" if bloque else ""
    return f"Doc `{fuente}` · u.{pos}{extra} · {fecha} · peso={peso}"


def enriquecer_meta_hilo(meta: dict[str, Any]) -> dict[str, Any]:
    ctx = leer_contexto_temporal()
    if ctx:
        meta["temporal"] = ctx
        meta["peso_temporal"] = ctx.get("peso_temporal", "desconocido")
        meta["fecha_inferida"] = ctx.get("fecha_inferida")
    return meta
