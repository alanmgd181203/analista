"""
Coordenadas del Códice: índice etiqueta → fragmento .md y contexto filtrado.

Módulo separado para evitar imports circulares con manual_zonas / panel_sombras.
"""

from __future__ import annotations

import re


def fragmentos_desde_lote(ideas: list[dict]) -> list[str]:
    """Fragmentos .md implicados por las etiquetas del lote."""
    from manual_zonas import cargar_extensiones, fragmento_por_etiqueta

    cargar_extensiones()
    vistos: list[str] = []
    from monarca_pipeline import fragmento_destino_autoritario

    for idea in ideas:
        archivo = fragmento_destino_autoritario(idea) or fragmento_por_etiqueta(
            idea.get("etiqueta", "#General")
        )
        if archivo not in vistos:
            vistos.append(archivo)
    return vistos


def etiquetas_desde_lote(ideas: list[dict]) -> list[str]:
    from manual_zonas import cargar_extensiones

    cargar_extensiones()
    vistos: list[str] = []
    for idea in ideas:
        etiqueta = idea.get("etiqueta", "#General")
        if etiqueta not in vistos:
            vistos.append(etiqueta)
    return vistos


def _titulo_desde_etiqueta(etiqueta: str) -> str:
    return etiqueta.lstrip("#").replace("_", " ").strip()


def extraer_seccion_por_etiqueta(
    contenido: str,
    etiqueta: str,
    *,
    max_chars: int = 2800,
) -> str:
    """Recorta el fragmento .md a la sección que corresponde a la etiqueta."""
    if not contenido.strip():
        return contenido

    titulo_buscado = _titulo_desde_etiqueta(etiqueta).lower()
    tag_raw = (etiqueta or "").strip()
    if not tag_raw.startswith("#"):
        tag_raw = f"#{tag_raw.lstrip('#')}"
    tag_norm = tag_raw.lstrip("#").lower()

    bloques = [b.strip() for b in re.split(r"\n(?=#{1,4} )", contenido) if b.strip()]

    for bloque in bloques:
        encabezado = bloque.split("\n", 1)[0].lower()
        enc_norm = encabezado.replace("#", "").replace("_", " ").strip()
        if tag_norm in enc_norm.replace(" ", "") or tag_norm.replace("_", " ") in enc_norm:
            return bloque[:max_chars]
        enc_limpio = encabezado.replace("#", "").strip()
        if titulo_buscado in enc_limpio or enc_limpio in titulo_buscado:
            return bloque[:max_chars]

    palabras = [p for p in titulo_buscado.split() if len(p) > 3]
    for bloque in bloques:
        encabezado = bloque.split("\n", 1)[0].lower()
        if palabras and any(p in encabezado for p in palabras):
            return bloque[:max_chars]

    return contenido.strip()[:max_chars]


def construir_contexto_filtrado(
    archivos: list[str],
    ideas: list[dict],
    *,
    max_chars_por_seccion: int = 2800,
) -> dict[str, str]:
    """Contexto mínimo para el Juez: solo secciones del .md del lote."""
    from manual_zonas import cargar_extensiones, fragmento_por_etiqueta, read_zona

    cargar_extensiones()
    etiquetas_por_archivo: dict[str, list[str]] = {}
    for idea in ideas:
        etiqueta = idea.get("etiqueta", "#General")
        archivo = fragmento_por_etiqueta(etiqueta)
        if archivo in archivos:
            etiquetas_por_archivo.setdefault(archivo, [])
            if etiqueta not in etiquetas_por_archivo[archivo]:
                etiquetas_por_archivo[archivo].append(etiqueta)

    contexto: dict[str, str] = {}
    for archivo in archivos:
        contenido = read_zona(archivo)
        etiquetas = etiquetas_por_archivo.get(archivo, [])
        if not etiquetas:
            contexto[archivo] = contenido[:max_chars_por_seccion]
            continue

        partes = []
        for etiqueta in etiquetas:
            seccion = extraer_seccion_por_etiqueta(
                contenido,
                etiqueta,
                max_chars=max_chars_por_seccion,
            )
            partes.append(
                f"<!-- coordenada: {etiqueta} → `{archivo}` -->\n{seccion}"
            )
        contexto[archivo] = "\n\n".join(partes)

    return contexto
