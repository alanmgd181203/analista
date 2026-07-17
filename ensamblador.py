"""
Ensamblador (Combiner Map-Reduce) — Escriba sanitario pre-Bibliotecario.

Agrupa fragmentos del mismo lote con la misma etiqueta y los fusiona en bloques RAG
antes de que el Juez consulte ChromaDB.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable

from monarca_io import log_terminal
from monarca_pipeline import (
    agrupar_ideas_por_tema,
    etiqueta_por_tema,
    filtrar_miembros_para_ensamblaje,
    fragmento_seguro_por_etiqueta,
    purgar_contenido_codice,
    tiene_regla_sintetizada_completa,
)
from prompts.escriba_ensamblador import aplicar_escriba_a_textos, purgar_previo_escriba

PREFIJO = "[ENSAMBLADOR]"


def _log(mensaje: str) -> None:
    log_terminal(f"{PREFIJO} {mensaje}")


def _clave_grupo(idea: dict) -> str:
    """Separa texto y conceptos de código aunque compartan etiqueta."""
    etiqueta = idea.get("etiqueta", "#General")
    tipo = idea.get("tipo", "texto")
    return f"{etiqueta}|{tipo}"


def _meta_de_idea(idea: dict) -> dict | None:
    meta = idea.get("meta_pre_digestor")
    return dict(meta) if isinstance(meta, dict) else None


def _consolidar_grupo(
    textos: list[str],
    etiqueta: str,
    *,
    es_codigo: bool,
    meta_pre_digestor: dict | None = None,
    on_paso: Callable[[str], None] | None = None,
) -> tuple[str, bool]:
    if len(textos) == 1:
        salida, deg = aplicar_escriba_a_textos(
            textos,
            etiqueta,
            es_codigo=es_codigo,
            meta_pre_digestor=meta_pre_digestor,
            on_paso=on_paso,
        )
        return salida or purgar_contenido_codice(textos[0]), deg

    if not es_codigo and any(tiene_regla_sintetizada_completa(t) for t in textos):
        for texto in textos:
            if tiene_regla_sintetizada_completa(texto):
                salida, deg = aplicar_escriba_a_textos(
                    [texto],
                    etiqueta,
                    es_codigo=False,
                    meta_pre_digestor=meta_pre_digestor,
                    on_paso=on_paso,
                )
                return salida or purgar_contenido_codice(texto), deg

    if on_paso:
        on_paso(
            f"{PREFIJO} Escriba · `{etiqueta}` · "
            f"{len(textos)} fragmento(s) → bloque RAG..."
        )
    salida, deg = aplicar_escriba_a_textos(
        textos,
        etiqueta,
        es_codigo=es_codigo,
        meta_pre_digestor=meta_pre_digestor,
        on_paso=on_paso,
    )
    if salida:
        return salida, deg
    purgados = [purgar_previo_escriba(t, meta_pre_digestor=meta_pre_digestor) for t in textos]
    mejor = max((p for p in purgados if p.strip()), key=len, default="")
    return mejor or purgar_contenido_codice(textos[0]), True


def _aplicar_escriba_bloque_unico(bloque: dict) -> dict:
    if bloque.get("tipo") == "concepto_codigo" or bloque.get("atajo_codigo_operativo"):
        return bloque
    etiqueta = bloque.get("etiqueta", "#General")
    original = (bloque.get("texto") or "").strip()
    if not original:
        return bloque
    meta = _meta_de_idea(bloque)
    salida, degradacion = aplicar_escriba_a_textos(
        [original],
        etiqueta,
        es_codigo=False,
        meta_pre_digestor=meta,
    )
    bloque = dict(bloque)
    bloque["texto"] = salida or purgar_previo_escriba(original, meta_pre_digestor=meta) or original
    if degradacion:
        bloque["degradacion_escriba"] = True
    return bloque


def ensamblar_lote(
    ideas: list[dict],
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> tuple[list[dict], dict]:
    """
    Agrupa por etiqueta (+ tipo) y consolida grupos con 2+ fragmentos vía Escriba.
    Retorna (ideas_consolidadas, estadísticas).
    """
    if not ideas:
        return [], {"entrada": 0, "salida": 0, "grupos_fusionados": 0, "fragmentos_absorbidos": 0}

    def paso(mensaje: str) -> None:
        _log(mensaje.replace(f"{PREFIJO} ", ""))
        if on_progreso is not None:
            on_progreso(mensaje)

    grupos: dict[str, list[dict]] = defaultdict(list)
    for idea in ideas:
        grupos[_clave_grupo(idea)].append(idea)

    salida: list[dict] = []
    grupos_fusionados = 0
    fragmentos_absorbidos = 0
    degradaciones = 0

    for miembros in grupos.values():
        miembros = filtrar_miembros_para_ensamblaje(miembros)
        if len(miembros) == 1:
            salida.append(_aplicar_escriba_bloque_unico(dict(miembros[0])))
            continue

        etiqueta = miembros[0].get("etiqueta", "#General")
        es_codigo = miembros[0].get("tipo") == "concepto_codigo"
        textos = [
            m.get("texto", "").strip()
            for m in miembros
            if m.get("texto", "").strip()
        ]
        if not textos:
            continue

        paso(
            f"{PREFIJO} Grupo `{etiqueta}` · {len(textos)} fragmento(s) → 1 bloque RAG..."
        )
        consolidado, deg = _consolidar_grupo(
            textos,
            etiqueta,
            es_codigo=es_codigo,
            meta_pre_digestor=_meta_de_idea(miembros[0]),
            on_paso=paso,
        )

        bloque = dict(miembros[0])
        bloque["texto"] = consolidado
        if deg:
            bloque["degradacion_escriba"] = True
            degradaciones += 1
        if len(textos) > 1:
            bloque["ensamblado_de"] = len(textos)
        salida.append(bloque)

        grupos_fusionados += 1
        fragmentos_absorbidos += len(textos) - 1

    stats = {
        "entrada": len(ideas),
        "salida": len(salida),
        "grupos_fusionados": grupos_fusionados,
        "fragmentos_absorbidos": fragmentos_absorbidos,
        "degradacion_escriba": degradaciones,
    }
    return salida, stats


def ensamblar_tematica_sesion(
    ideas: list[dict],
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> tuple[list[dict], dict]:
    """
    Segunda pasada: fusiona ideas del mismo lote que comparten tema vía Escriba.
    """
    if len(ideas) < 2:
        return (
            [_aplicar_escriba_bloque_unico(dict(i)) for i in ideas],
            {"temas_fusionados": 0, "entrada": len(ideas), "salida": len(ideas)},
        )

    def paso(mensaje: str) -> None:
        _log(mensaje.replace(f"{PREFIJO} ", ""))
        if on_progreso is not None:
            on_progreso(mensaje)

    grupos = agrupar_ideas_por_tema(ideas)
    salida: list[dict] = []
    temas_fusionados = 0

    for tema, miembros in grupos.items():
        miembros = filtrar_miembros_para_ensamblaje(miembros)
        if tema == "_sin_tema" or len(miembros) < 2:
            for m in miembros:
                salida.append(_aplicar_escriba_bloque_unico(dict(m)))
            continue

        etiqueta = etiqueta_por_tema(tema)
        textos = [m.get("texto", "").strip() for m in miembros if m.get("texto", "").strip()]
        if len(textos) < 2:
            salida.extend(_aplicar_escriba_bloque_unico(dict(m)) for m in miembros)
            continue

        paso(
            f"{PREFIJO} Tema `{tema}` · {len(textos)} fragmento(s) → bloque RAG de sesión..."
        )
        consolidado, deg = _consolidar_grupo(
            textos,
            etiqueta,
            es_codigo=False,
            meta_pre_digestor=_meta_de_idea(miembros[0]),
            on_paso=paso,
        )
        bloque = dict(miembros[0])
        bloque["texto"] = consolidado
        bloque["etiqueta"] = etiqueta
        bloque["tema_sesion"] = tema
        if deg:
            bloque["degradacion_escriba"] = True
        if len(textos) > 1:
            bloque["ensamblado_de"] = len(textos)
        bloque["fragmento_pasaporte"] = fragmento_seguro_por_etiqueta(etiqueta)
        salida.append(bloque)
        temas_fusionados += 1

    stats = {
        "entrada": len(ideas),
        "salida": len(salida),
        "temas_fusionados": temas_fusionados,
    }
    return salida, stats
