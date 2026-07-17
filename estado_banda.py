"""
Estado de banda serial — memoria corta entre módulos guillotina (Fase 1 / checkpoint).

No sustituye hilo_sesion.py (pipeline en vivo). Persiste en manifest del checkpoint
para que S2 reciba pregunta_cierre del turno anterior aunque cruce el borde guillotina.
"""

from __future__ import annotations

import os
from typing import Any

PREFIJO = "[ESTADO-BANDA]"


def estado_vacio() -> dict[str, Any]:
    return {
        "ultima_pregunta_cierre_ia": "",
        "ultimo_contexto_ia": "",
        "ultima_etiqueta_hint": "",
        "ultimas_etiquetas_s3": [],
        "turno_global_idx": 0,
        "ultimo_modulo_guillotina": 0,
        "intencion_dominante_prev": "",
    }


def normalizar_estado(data: dict[str, Any] | None) -> dict[str, Any]:
    base = estado_vacio()
    if not data:
        return base
    for clave in base:
        if clave in data:
            base[clave] = data[clave]
    base["ultimas_etiquetas_s3"] = list(base.get("ultimas_etiquetas_s3") or [])
    base["turno_global_idx"] = int(base.get("turno_global_idx") or 0)
    base["ultimo_modulo_guillotina"] = int(base.get("ultimo_modulo_guillotina") or 0)
    return base


def pregunta_para_s2(estado: dict[str, Any]) -> str:
    return str(estado.get("ultima_pregunta_cierre_ia") or "").strip()


def contexto_para_s2(estado: dict[str, Any]) -> str:
    return str(estado.get("ultimo_contexto_ia") or "").strip()


def actualizar_desde_paquete(
    estado: dict[str, Any],
    paquete: dict[str, Any],
    *,
    modulo_guillotina_idx: int = 0,
) -> dict[str, Any]:
    """Avanza el estado tras S1–S4 de un turno."""
    estado = normalizar_estado(estado)
    radio = paquete.get("radiografia_ia") or {}
    pregunta = str(radio.get("pregunta_cierre") or "").strip()
    explicacion = str(radio.get("explicacion_util") or "").strip()

    if pregunta:
        estado["ultima_pregunta_cierre_ia"] = pregunta[:800]
    if explicacion:
        estado["ultimo_contexto_ia"] = explicacion[:2400]

    temas = list(paquete.get("temas_preliminares") or [])
    pos = paquete.get("temas_posibilidad") if isinstance(paquete.get("temas_posibilidad"), dict) else {}
    try:
        from perfil_posibilidad import etiquetas_s3_verdes

        verdes = etiquetas_s3_verdes(
            {"temas_preliminares": temas, "temas_posibilidad": pos or {}}
        )
    except ImportError:
        verdes = [t for t in temas if t][:6]

    if verdes:
        estado["ultimas_etiquetas_s3"] = verdes[:8]
        estado["ultima_etiqueta_hint"] = verdes[0]

    estado["intencion_dominante_prev"] = str(paquete.get("intencion_dominante") or "")
    estado["turno_global_idx"] = int(estado.get("turno_global_idx") or 0) + 1
    if modulo_guillotina_idx > 0:
        estado["ultimo_modulo_guillotina"] = modulo_guillotina_idx
    return estado


def purgar_memoria_banda(
    estado: dict[str, Any],
    *,
    conservar_turno_global: bool = True,
) -> dict[str, Any]:
    """Cierra banda temática — olvida hilo preliminar, no el lexicon en disco."""
    nuevo = estado_vacio()
    if conservar_turno_global:
        nuevo["turno_global_idx"] = int(estado.get("turno_global_idx") or 0)
    return nuevo


def debe_purgar_por_tema(
    estado: dict[str, Any],
    etiquetas_nuevas: list[str],
) -> bool:
    """
    Purga opcional al cambiar de tema (solo si no hay pregunta IA pendiente).
    Activar con MONARCA_BANDA_PURGA_TEMA=1.
    """
    flag = os.environ.get("MONARCA_BANDA_PURGA_TEMA", "").strip().lower()
    if flag not in ("1", "true", "yes"):
        return False
    if pregunta_para_s2(estado):
        return False
    previas = list(estado.get("ultimas_etiquetas_s3") or [])
    if not previas or not etiquetas_nuevas:
        return False
    try:
        from lote_tematico import comparten_etiqueta_s3

        return not comparten_etiqueta_s3(etiquetas_nuevas, previas)
    except ImportError:
        return False


def enriquecer_prompt_s2_con_banda(
    pregunta_turno_anterior: str,
    estado: dict[str, Any],
) -> str:
    """Combina pregunta inmediata del turno con estado de banda cross-módulo."""
    partes: list[str] = []
    banda = pregunta_para_s2(estado)
    if banda and banda != (pregunta_turno_anterior or "").strip():
        partes.append(banda)
    local = (pregunta_turno_anterior or "").strip()
    if local:
        partes.append(local)
    return partes[-1] if len(partes) == 1 else " | ".join(partes)[:900]
