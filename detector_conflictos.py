"""
Columna 3 — Detector de colisiones (Tribunal · fase 1).

Recuperación Chroma (top-K) + Prompt Maestro del Bibliotecario.
Python no decide conflictos; solo parsea JSON y enruta.
"""

from __future__ import annotations

from typing import Any

from prompts.bibliotecario_maestro import (
    colision_desde_veredicto,
    invocar_bibliotecario_maestro,
)


def _recuperar_candidatos(
    texto: str,
    etiquetas: list[str] | None = None,
    *,
    limite: int = 3,
) -> list[dict]:
    """Top-K candidatos del Códice — sin umbral de similitud."""
    from arquitecto_archivo import buscar_candidatos_codice_top_k

    return buscar_candidatos_codice_top_k(
        texto,
        etiquetas,
        limite=limite,
    )


def evaluar_colision(
    texto_nuevo: str,
    anclaje: dict[str, Any] | None = None,
    *,
    extraccion: str = "",
    meta_temporal: dict[str, Any] | None = None,
    etiquetas: list[str] | None = None,
    zona_destino: str = "codice",
    pasaporte: str = "",
    capa_semantica: str = "",
    fragmento_sugerido: str = "",
) -> dict[str, Any]:
    """
    Consulta al Bibliotecario Maestro contra candidatos Chroma.

    Retorna dict con `conflicto: bool` y metadatos para el ticket.
    """
    _ = anclaje  # compat legacy — retrieval vía top-K
    from monarca_pipeline import normalizar_lista_etiquetas

    ramas = normalizar_lista_etiquetas(etiquetas or [])
    etiqueta = ramas[0] if ramas else "#General"
    idea = (extraccion or texto_nuevo).strip()

    candidatos = _recuperar_candidatos(idea, ramas or None, limite=3)
    sim = float(candidatos[0].get("similitud") or 0.0) if candidatos else 0.0

    vacio: dict[str, Any] = {
        "conflicto": False,
        "conflicto_tribunal": False,
        "similitud": sim,
        "etiqueta": etiqueta,
        "motivo": "",
        "razon_conflicto": "",
        "fuente": "llm",
        "veredicto": "GUARDAR",
    }

    if zona_destino.lower() in ("sandbox", "compostera"):
        if not candidatos:
            vacio["motivo"] = (
                "Sandbox sin candidatos previos — Bibliotecario omitido (nada con qué chocar)."
            )
            return vacio
        veredicto = invocar_bibliotecario_maestro(
            texto_nuevo,
            candidatos,
            etiquetas=ramas,
            zona_destino=zona_destino,
            extraccion=extraccion,
            pasaporte=pasaporte,
            capa_semantica=capa_semantica,
            fragmento_sugerido=fragmento_sugerido,
        )
        if not veredicto:
            vacio["motivo"] = "Bibliotecario no respondió — default sandbox GUARDAR."
            return vacio
        col = colision_desde_veredicto(
            veredicto,
            etiqueta=etiqueta,
            candidato=candidatos[0] if candidatos else None,
            similitud=sim,
        )
        col["conflicto"] = False
        col["conflicto_tribunal"] = False
        return _envolver_temporal(col, candidatos, idea, meta_temporal)

    veredicto = invocar_bibliotecario_maestro(
        texto_nuevo,
        candidatos,
        etiquetas=ramas,
        zona_destino="codice",
        extraccion=extraccion,
        pasaporte=pasaporte,
        capa_semantica=capa_semantica,
        fragmento_sugerido=fragmento_sugerido,
    )
    if not veredicto:
        vacio["motivo"] = "Bibliotecario no respondió — sin conflicto asumido."
        return vacio

    col = colision_desde_veredicto(
        veredicto,
        etiqueta=etiqueta,
        candidato=candidatos[0] if candidatos else None,
        similitud=sim,
    )
    return _envolver_temporal(col, candidatos, idea, meta_temporal)


def _envolver_temporal(
    base: dict[str, Any],
    candidatos: list[dict],
    idea: str,
    meta_temporal: dict[str, Any] | None,
) -> dict[str, Any]:
    from memoria_temporal import comparar_peso_temporal, inferir_fecha_desde_texto

    texto_codice = (candidatos[0].get("texto") or "") if candidatos else ""
    fecha_a = inferir_fecha_desde_texto(texto_codice)
    fecha_b = (meta_temporal or {}).get("fecha_inferida") or inferir_fecha_desde_texto(idea)
    relacion_temporal = comparar_peso_temporal(fecha_a, fecha_b)
    base["relacion_temporal"] = relacion_temporal
    base["fecha_codice"] = fecha_a
    base["fecha_idea"] = fecha_b
    if relacion_temporal == "b_mas_reciente" and base.get("conflicto"):
        base["motivo"] = (
            f"{base.get('motivo', '')} · Idea más reciente ({fecha_b or '?'}) "
            f"choca con ley anclada ({fecha_a or '?'})."
        ).strip(" ·")
        if base.get("razon_conflicto"):
            base["razon_conflicto"] = base["motivo"]
    return base


def evaluar_colision_holistica(
    texto_nuevo: str,
    etiquetas: list[str],
    *,
    extraccion: str = "",
    meta_temporal: dict[str, Any] | None = None,
    zona_destino: str = "codice",
    pasaporte: str = "",
    capa_semantica: str = "",
    fragmento_sugerido: str = "",
) -> dict[str, Any]:
    """
    Evalúa multi-rama con un solo llamado al Bibliotecario Maestro.
    Si hay conflicto tribunal, aborta transacción atómica.
    """
    from monarca_pipeline import normalizar_lista_etiquetas

    ramas = normalizar_lista_etiquetas(etiquetas)
    idea = (extraccion or texto_nuevo).strip()
    candidatos = _recuperar_candidatos(idea, ramas, limite=3)

    col = evaluar_colision(
        texto_nuevo,
        None,
        extraccion=extraccion,
        meta_temporal=meta_temporal,
        etiquetas=ramas,
        zona_destino=zona_destino,
        pasaporte=pasaporte,
        capa_semantica=capa_semantica,
        fragmento_sugerido=fragmento_sugerido,
    )

    if len(ramas) > 1:
        col["holistico"] = True
        col["etiquetas"] = ramas
        col["ramas_evaluadas"] = ramas
        if col.get("conflicto"):
            rama = col.get("etiqueta") or ramas[0]
            col["rama_conflicto"] = rama
            col["motivo"] = (
                f"Transacción atómica abortada — rama `{rama}`: "
                f"{col.get('razon_conflicto') or col.get('motivo', '')}"
            )
            col["razon_conflicto"] = col["motivo"]

    if not col.get("conflicto"):
        col.setdefault("motivo", "Sin choque tribunal en ramas evaluadas.")
        col.setdefault("ramas_evaluadas", ramas)

    return col


def debe_escanear_colision(
    triage: dict[str, Any],
    *,
    texto: str = "",
) -> bool:
    """Escanea colisión si la idea puede escribir en Códice (sin gates de similitud)."""
    _ = texto
    if triage.get("promocion_tribunal"):
        return False
    if triage.get("estado") == "CONFLICTO_DETECTADO":
        return False
    if triage.get("estado") == "EXPLORACION":
        return False
    if triage.get("modo_brainstorm"):
        return False
    return True
