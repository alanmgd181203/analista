"""
Lotes temáticos por concordancia S3 — banda de procesamiento por tema.

Racha cronológica de módulos que comparten al menos una etiqueta S3 con el
anterior; al romper concordancia se cierra el lote y se purga la memoria
preliminar de banda (hilo) antes del siguiente.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

PREFIJO = "[LOTE-TEMATICO]"


def _log(msg: str, on_progreso: Callable[[str], None] | None = None) -> None:
    linea = f"{PREFIJO} {msg}"
    if on_progreso:
        on_progreso(linea)


def etiquetas_s3_de_unidad(unidad: dict[str, Any]) -> list[str]:
    """Etiquetas S3 verdes de una unidad de cola (solo muy probables para lotes)."""
    meta = unidad.get("meta_pre_digestor") or {}
    if not isinstance(meta, dict):
        return []
    from perfil_posibilidad import etiquetas_s3_verdes

    return etiquetas_s3_verdes(meta)


def comparten_etiqueta_s3(
    etiquetas_nueva: list[str],
    etiquetas_anterior: list[str],
) -> bool:
    """True si hay al menos una etiqueta S3 en común entre módulos consecutivos."""
    if not etiquetas_nueva or not etiquetas_anterior:
        return False
    a = {e.strip().lower() for e in etiquetas_nueva if e.strip()}
    b = {e.strip().lower() for e in etiquetas_anterior if e.strip()}
    return bool(a & b)


def agrupar_unidades_en_lotes(unidades: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    Agrupa unidades cronológicas en lotes por concordancia S3 con el módulo anterior.
    """
    lotes: list[dict[str, Any]] = []
    actual: dict[str, Any] | None = None
    etiquetas_prev: list[str] = []

    for u in unidades:
        uid = str(u.get("id") or "")
        etiquetas = etiquetas_s3_de_unidad(u)
        if actual is None or not comparten_etiqueta_s3(etiquetas, etiquetas_prev):
            if actual is not None:
                lotes.append(actual)
            actual = {
                "id": f"lote_{len(lotes) + 1}",
                "unidad_ids": [uid] if uid else [],
                "etiquetas": list(etiquetas),
            }
        else:
            actual["unidad_ids"].append(uid)
            union = list(actual.get("etiquetas") or [])
            for e in etiquetas:
                if e not in union:
                    union.append(e)
            actual["etiquetas"] = union
        etiquetas_prev = etiquetas

    if actual is not None:
        lotes.append(actual)

    for i, lote in enumerate(lotes, start=1):
        lote["indice"] = i
        lote["total_lotes"] = len(lotes)
        lote["tamano"] = len(lote.get("unidad_ids") or [])

    return lotes


def asignar_lotes_en_cola(data: dict[str, Any]) -> dict[str, Any]:
    """Calcula lotes y anota cada unidad; persiste resumen en la cola."""
    unidades = list(data.get("unidades") or [])
    lotes = agrupar_unidades_en_lotes(unidades)
    id_a_lote: dict[str, dict[str, Any]] = {}
    for lote in lotes:
        ids = lote.get("unidad_ids") or []
        for pos, uid in enumerate(ids, start=1):
            id_a_lote[uid] = {
                "id": lote["id"],
                "indice": lote["indice"],
                "total_lotes": lote["total_lotes"],
                "posicion": pos,
                "tamano_lote": lote["tamano"],
                "continua_lote": pos > 1,
                "cierra_lote": pos == lote["tamano"],
                "etiquetas": list(lote.get("etiquetas") or []),
            }

    for u in unidades:
        uid = str(u.get("id") or "")
        if uid in id_a_lote:
            u["lote_tematico"] = id_a_lote[uid]
        else:
            u["lote_tematico"] = {
                "id": "lote_0",
                "indice": 0,
                "total_lotes": 0,
                "posicion": 1,
                "tamano_lote": 1,
                "continua_lote": False,
                "cierra_lote": True,
                "etiquetas": etiquetas_s3_de_unidad(u),
            }

    data["lotes_tematicos"] = [
        {
            "id": l["id"],
            "indice": l["indice"],
            "tamano": l["tamano"],
            "etiquetas": l.get("etiquetas") or [],
            "unidad_ids": l.get("unidad_ids") or [],
        }
        for l in lotes
    ]
    data["unidades"] = unidades
    return data


def asegurar_lotes_en_cola() -> None:
    """Recalcula lotes si la cola no los tiene (colas antiguas)."""
    from cola_ingesta import _cargar, _guardar

    data = _cargar()
    if not data.get("unidades"):
        return
    if data.get("lotes_tematicos") and all(
        u.get("lote_tematico") for u in data.get("unidades") or []
    ):
        return
    _guardar(asignar_lotes_en_cola(data))


def meta_lote_para_unidad(unidad: dict[str, Any]) -> dict[str, Any]:
    """Metadata de lote para inyectar en meta_cola del pipeline."""
    asegurar_lotes_en_cola()
    lote = dict(unidad.get("lote_tematico") or {})
    if not lote:
        from cola_ingesta import obtener_unidad

        uid = str(unidad.get("id") or "")
        if uid:
            ref = obtener_unidad(uid)
            if ref:
                lote = dict(ref.get("lote_tematico") or {})
    if not lote:
        lote = {
            "id": "lote_1",
            "indice": 1,
            "total_lotes": 1,
            "posicion": 1,
            "tamano_lote": 1,
            "continua_lote": False,
            "cierra_lote": True,
            "etiquetas": etiquetas_s3_de_unidad(unidad),
        }
    return lote


def debe_preservar_hilo_para_unidad(unidad: dict[str, Any]) -> bool:
    """
    Metadata de lote temático — NO implica arrastre de ultimo_bloque.
    Delega en hilo_sesion (debe_encadenar V5 + turno corto).
    """
    from hilo_sesion import debe_preservar_hilo_encadenamiento

    texto = str(unidad.get("texto_crudo_unidad") or unidad.get("texto") or "")
    return debe_preservar_hilo_encadenamiento(
        {"meta_pre_digestor": unidad.get("meta_pre_digestor"), "texto_crudo_unidad": texto},
        texto_unidad=texto,
    )


def cerrar_memoria_banda_lote(
    lote: dict[str, Any] | None = None,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    """Purga buffer preliminar del lote (hilo); conserva cursor documental."""
    from hilo_sesion import reset_buffer_hilo_sesion

    reset_buffer_hilo_sesion(on_progreso=on_progreso)
    lote = lote or {}
    etiquetas = ", ".join(lote.get("etiquetas") or []) or "sin etiqueta S3"
    idx = lote.get("indice", "?")
    total = lote.get("total_lotes", "?")
    tam = lote.get("tamano_lote") or lote.get("tamano", "?")
    _log(
        f"Lote {idx}/{total} cerrado · {tam} módulo(s) · {etiquetas} · "
        "memoria de banda purgada.",
        on_progreso,
    )


def al_completar_unidad_cola(
    unidad_id: str,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> dict[str, Any] | None:
    """
    Tras procesar OK: cierra memoria de banda si era la última unidad del lote.
    Devuelve metadata del lote cerrado, o None.
    """
    from cola_ingesta import obtener_unidad

    u = obtener_unidad(unidad_id)
    if not u:
        return None
    lote = dict(u.get("lote_tematico") or meta_lote_para_unidad(u))
    if lote.get("cierra_lote"):
        cerrar_memoria_banda_lote(lote, on_progreso=on_progreso)
        return lote
    return None


def resumen_lotes_cola() -> list[dict[str, Any]]:
    asegurar_lotes_en_cola()
    from cola_ingesta import _cargar

    return list(_cargar().get("lotes_tematicos") or [])
