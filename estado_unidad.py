"""
Reset de lienzo por unidad de cola — sin arrastrar auditoría ni metadatos previos.
"""

from __future__ import annotations

from typing import Any, Callable


def reset_estado_unidad(
    on_progreso: Callable[[str], None] | None = None,
    *,
    meta_cola: dict[str, Any] | None = None,
    preservar_hilo: bool | None = None,
) -> None:
    """
    Purga buffers de la unidad anterior antes de procesar la siguiente.
    Limpia reporte de auditoría, resultados Chroma/sync e ideas del lote previo.

    Aislamiento estricto del buffer hilo_sesion (anti bola de nieve).
    preservar_hilo obsoleto — usar meta_cola; solo se conservan hints V4 si
    debe_encadenar + turno corto/engrapado.
    """
    texto_unidad = str(
        (meta_cola or {}).get("texto_crudo_unidad")
        or (meta_cola or {}).get("texto")
        or ""
    )
    try:
        import streamlit as st

        _limpiar_session_state(st.session_state)
    except Exception:
        pass

    from hilo_sesion import reset_aislamiento_unidad

    reset_aislamiento_unidad(
        meta_cola,
        texto_unidad=texto_unidad,
        on_progreso=on_progreso,
    )

    if on_progreso is not None:
        on_progreso(
            "[PIPELINE] reset_estado_unidad · lienzo en blanco "
            "(auditoría, Chroma, buffer aislado por unidad)"
        )


def _limpiar_session_state(state) -> None:
    state.reporte_cambios = ""
    state.evaluacion_deduplicacion = []
    state.reporte_sin_cambios = False
    state.zonas_objetivo = []
    state.mensaje_auditoria = ""
    state.archivo_resultados = []
    state.sync_resultados = []
    state.manual_listo = False
    state.ideas_etiquetadas = []
    state.fragmentos_carnicero = []
    state.fragmentos_destilados = []
    state.conceptos_codigo = []
    state.texto_procesado_ultimo = ""
    state.ensamblador_stats = {}
    state.pipeline_reingesta_absorbida = False
