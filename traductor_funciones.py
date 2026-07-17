"""
Traductor de Funciones — estandariza bloques de código en protocolos del Códice.

Traducción + clasificación en un solo paso (sin segunda llamada al Etiquetador).
"""

from __future__ import annotations

from destilador import traducir_codigo_a_concepto
from separador_tierras import BloqueCodigo, bloque_codigo_es_operativo
from manual_zonas import ETIQUETA_A_FRAGMENTO, MANUAL_ZONAS
from monarca_io import log_terminal
from monarca_pipeline import (
    es_contenido_meta_pipeline,
    extirpar_meta_autoridad,
)

PREFIJO_LOG = "[TRADUCTOR]"
ETIQUETA_LOGICA = "#Logica_Tecnica"


def _log(mensaje: str) -> None:
    log_terminal(f"{PREFIJO_LOG} {mensaje}")


_PREVIEW_LINEAS_APENDICE = 30


def formatear_apendice_tecnico(
    bloque: BloqueCodigo,
    *,
    preview_only: bool = False,
) -> str:
    """Adjunta código al protocolo. Por defecto incluye bloque completo (persistencia)."""
    lang = (bloque.lenguaje or "python").strip() or "python"
    codigo = bloque.codigo.strip()
    if not codigo:
        return ""
    lineas = codigo.splitlines()
    if preview_only and len(lineas) > _PREVIEW_LINEAS_APENDICE:
        mostrar = "\n".join(lineas[:_PREVIEW_LINEAS_APENDICE])
        restantes = len(lineas) - _PREVIEW_LINEAS_APENDICE
        mostrar += (
            f"\n# ... ({restantes} línea(s) omitida(s) — "
            "código completo preservado en origen de ingesta)"
        )
    else:
        mostrar = codigo
    return f"\n\n### Código Fuente Original (preservado)\n\n```{lang}\n{mostrar}\n```"


def procesar_bloque(
    bloque: BloqueCodigo,
    *,
    apendice_completo: bool = True,
) -> dict:
    """Interpreta un bloque de código → protocolo estandarizado + categoría .md."""
    if not bloque.codigo.strip() or not bloque_codigo_es_operativo(bloque):
        _log(f"Bloque {bloque.indice} omitido — no es código operativo de bot.")
        return {"texto": "", "etiqueta": ETIQUETA_LOGICA, "tipo": "concepto_codigo"}

    contexto = f"{bloque.contexto_antes}\n\n{bloque.contexto_despues}".strip()
    traduccion = traducir_codigo_a_concepto(contexto, bloque.codigo, bloque.lenguaje)
    texto_prosa = extirpar_meta_autoridad((traduccion.get("texto") or "").strip())
    if es_contenido_meta_pipeline(texto_prosa):
        texto_prosa = ""
    apendice = formatear_apendice_tecnico(
        bloque,
        preview_only=not apendice_completo,
    )
    if apendice:
        texto = f"{texto_prosa}{apendice}" if texto_prosa else apendice.lstrip()
    else:
        texto = texto_prosa
    if not texto.strip() or es_contenido_meta_pipeline(texto):
        _log(f"Bloque {bloque.indice + 1} descartado — salida meta o vacía.")
        return {"texto": "", "etiqueta": ETIQUETA_LOGICA, "tipo": "concepto_codigo"}

    categoria = "04_logica_tecnica.md"

    _log(
        f"Bloque {bloque.indice + 1} estandarizado → {ETIQUETA_LOGICA} "
        f"→ `{categoria}` · {len(bloque.codigo):,} chars código preservado."
    )

    return {
        "texto": texto,
        "etiqueta": ETIQUETA_LOGICA,
        "categoria_sugerida": categoria,
        "fragmento_forzado": categoria,
        "etiqueta_seccion": ETIQUETA_LOGICA,
        "tipo": "concepto_codigo",
        "lenguaje": bloque.lenguaje,
        "origen": "bloque_codigo",
        "atajo_codigo_operativo": True,
    }


def _etiqueta_por_fragmento(archivo: str) -> str:
    for etiqueta, frag in ETIQUETA_A_FRAGMENTO.items():
        if frag == archivo and etiqueta not in ("#General", ETIQUETA_LOGICA):
            return etiqueta
    return ETIQUETA_LOGICA


def procesar_bloques(
    bloques: list[BloqueCodigo],
    *,
    workers: int = 1,
    apendice_completo: bool = True,
) -> list[dict]:
    if not bloques:
        return []

    if workers <= 1 or len(bloques) == 1:
        ideas: list[dict] = []
        for bloque in bloques:
            idea = procesar_bloque(bloque, apendice_completo=apendice_completo)
            if idea.get("texto", "").strip():
                ideas.append(idea)
        _log(f"{len(ideas)} protocolo(s) estandarizado(s).")
        return ideas

    from concurrent.futures import ThreadPoolExecutor, as_completed

    from monarca_io import silenciar_consola

    hilos = max(1, min(workers, len(bloques)))
    resultados: dict[int, dict] = {}

    def _traducir(bloque: BloqueCodigo) -> tuple[int, dict]:
        with silenciar_consola():
            return bloque.indice, procesar_bloque(
                bloque,
                apendice_completo=apendice_completo,
            )

    with ThreadPoolExecutor(max_workers=hilos) as pool:
        futures = [pool.submit(_traducir, bloque) for bloque in bloques]
        for future in as_completed(futures):
            indice, idea = future.result()
            if idea.get("texto", "").strip():
                resultados[indice] = idea

    ideas = [resultados[i] for i in sorted(resultados)]
    _log(f"{len(ideas)} protocolo(s) estandarizado(s) ({hilos} hilos).")
    return ideas
