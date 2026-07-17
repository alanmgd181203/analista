"""
Protocolo cero destrucción, inbox anti-duplicado y validación de reportes.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

UMBRAL_DEDUP_INBOX = 0.85

MSG_DUPLICADO_CUARENTENA = "ΓÜá∩╕Å DUPLICADO EN CUARENTENA OMITIDO"

def validar_reporte_auditoria(
    reporte: str,
    evaluaciones: list[dict] | None,
) -> tuple[bool, str]:
    """
    True si el reporte es accionable y coherente con las evaluaciones.
    Retorna (valido, motivo_rechazo).
    """
    if not reporte or not reporte.strip():
        return False, "Reporte vac├¡o."

    evaluaciones = evaluaciones or []
    if evaluaciones and all(ev.get("sync_atomico_vip") for ev in evaluaciones):
        return True, ""

    hay_novedad = any(not ev.get("redundante") for ev in evaluaciones)
    hay_gap = any(ev.get("gap_sync") for ev in evaluaciones)

    reporte_lower = reporte.lower()

    def _seccion(nombre: str) -> str:
        marcador = f"## {nombre}"
        if marcador not in reporte:
            return ""
        return reporte.split(marcador, 1)[-1].split("##", 1)[0].lower()

    verde = _seccion("≡ƒƒó Nuevas Reglas") or _seccion("≡ƒƒó")
    amarillo = _seccion("≡ƒƒí Fusiones/Complementos") or _seccion("≡ƒƒí")
    zonas = _seccion("≡ƒÄ» Zonas Afectadas") or _seccion("≡ƒÄ»")

    verde_vacio = "ninguna" in verde and len(verde.strip()) < 80
    amarillo_vacio = "ninguna" in amarillo and len(amarillo.strip()) < 120

    contradice = (
        any(
            p in reporte_lower
            for p in (
                "no es redundante",
                "matices valiosos",
                "no descartable",
                "conservar",
            )
        )
        and verde_vacio
        and amarillo_vacio
    )
    if contradice:
        return False, "Prosa contradice secciones ≡ƒƒó/≡ƒƒí vac├¡as."

    if (hay_novedad or hay_gap) and verde_vacio and amarillo_vacio:
        return False, "Hay novedad/GAP_SYNC pero ≡ƒƒó y ≡ƒƒí est├ín vac├¡as."

    if hay_gap and ".md" not in zonas and "ninguna" in zonas:
        return False, "GAP_SYNC detectado pero zonas objetivo vac├¡as."

    if PATRON_REGLA_AUDITOR_PELIGROSA.search(verde):
        return (
            False,
            "Regla peligrosa: propone notificar cada ajuste de grid "
            "(contradice la prohibici├│n de saturar Telegram).",
        )

    if PATRONES_BORRADO_EN_REPORTE.search(verde) or PATRONES_BORRADO_EN_REPORTE.search(amarillo):
        return (
            False,
            "Protocolo Cero Destrucci├│n: el reporte propone borrar/eliminar reglas existentes.",
        )

    hay_cuarentena = any(ev.get("cuarentena_destructiva") is True for ev in evaluaciones)
    if hay_cuarentena:
        rojo = _seccion("≡ƒö┤ Contradicciones/Descartes") or _seccion("≡ƒö┤")
        if not rojo or "inbox" not in rojo:
            return (
                False,
                "Ideas destructivas detectadas: deben ir a ≡ƒö┤ ΓåÆ `00_inbox_huerfanos.md`, no a ≡ƒƒó/Capa 1-2.",
            )
        for capa in ("01_capas_reglas", "02_perfiles_bots", "03_gestion_intercambios"):
            if capa in verde and "inbox" not in verde:
                return (
                    False,
                    f"Cuarentena activa: no proponer ≡ƒƒó en `{capa}.md` para ideas destructivas.",
                )

    return True, ""

def detectar_idea_destructiva(texto: str) -> dict:
    """Se├▒ala propuestas de borrado o cambio radical en texto crudo."""
    t = texto.strip()
    if not t:
        return {"destructiva": False, "motivo": "", "senal": []}

    lineas_validas: list[str] = []
    for linea in t.split("\n"):
        ln = linea.strip()
        if not ln:
            continue
        if re.search(
            r"\b(?:no|nunca|jam[a├í]s|prohibido)\s+(?:eliminar|borrar|quitar|descartar)\b",
            ln,
            re.I,
        ):
            continue
        lineas_validas.append(ln)

    texto_eval = "\n".join(lineas_validas) if lineas_validas else t
    senales = PATRONES_IDEA_DESTRUCTIVA.findall(texto_eval)
    if not senales:
        return {"destructiva": False, "motivo": "", "senal": []}

    unicas = sorted({s.lower() for s in senales})
    return {
        "destructiva": True,
        "motivo": f"Cuarentena destructiva ΓÇö se├▒ales: {', '.join(unicas[:6])}",
        "senal": unicas,
    }

def aplicar_protocolo_cero_destruccion(idea: dict) -> dict:
    """
    Decoración de cuarentena Capa 3 solo si el Analista ya dictaminó PASAPORTE_C3.
    ``detectar_idea_destructiva`` queda como hint para Auditor/reportes, sin ruteo.
    """
    bloque = dict(idea)
    texto = (bloque.get("texto") or "").strip()
    eval_destr = detectar_idea_destructiva(texto)
    if eval_destr["destructiva"]:
        bloque["hint_destruccion_lexica"] = {
            "senal": eval_destr["senal"],
            "motivo": eval_destr["motivo"],
        }
    else:
        bloque.pop("hint_destruccion_lexica", None)

    pasaporte = str(bloque.get("pasaporte") or "").upper()
    if pasaporte != "PASAPORTE_C3":
        bloque["cero_destruccion"] = {"activo": False}
        bloque.pop("cuarentena_destructiva", None)
        return bloque

    motivo_analista = str(bloque.get("motivo_pasaporte") or "").strip()
    bloque["cero_destruccion"] = {
        "activo": True,
        "motivo": motivo_analista or "Pasaporte C3 — Analista de Guardia",
        "senal": eval_destr.get("senal") or [],
        "nota": NOTA_CERO_DESTRUCCION,
    }
    bloque["cuarentena_destructiva"] = True
    bloque["capa_semantica"] = "Capa 3 · Incubación · Cuarentena destructiva"
    bloque["fragmento_pasaporte"] = INBOX_CERO_DESTRUCCION
    bloque["etiqueta"] = bloque.get("etiqueta") or "#General"
    from pipeline_purga import MARCA_CONTRADICCION_CODICE, _PAT_CONTRADICCION_RESCATE

    marca = MARCA_CONTRADICCION_CODICE
    if marca not in texto and not _PAT_CONTRADICCION_RESCATE.search(texto):
        bloque["texto"] = f"{marca} — {NOTA_CERO_DESTRUCCION}\n\n{texto}"
    return bloque

def _partir_entradas_inbox(contenido: str) -> list[str]:
    """Segmenta entradas append-only del inbox (separador ---)."""
    from manual_zonas import INBOX_HUERFANOS, MANUAL_ZONAS

    default = MANUAL_ZONAS[INBOX_HUERFANOS]["default"].strip()
    cuerpo = contenido.strip()
    if not cuerpo or cuerpo == default:
        return []
    if cuerpo.startswith(default):
        cuerpo = cuerpo[len(default) :].strip()
    return [p.strip() for p in re.split(r"\n---\n", cuerpo) if p.strip()]

def _nucleo_texto_inbox(entrada: str) -> str:
    """Extrae el texto operativo de una entrada del inbox (sin metadatos)."""
    lineas: list[str] = []
    for ln in entrada.split("\n"):
        s = ln.strip()
        if not s:
            if lineas and lineas[-1]:
                lineas.append("")
            continue
        if re.match(r"^## \d{4}-\d{2}-\d{2}", s):
            continue
        if s.startswith("**") and ":**" in s:
            continue
        if s.startswith("> "):
            continue
        lineas.append(ln.rstrip())
    return "\n".join(lineas).strip()

def max_similitud_inbox_huerfanos(texto: str, *, contenido: str | None = None) -> float:
    """Similitud vectorial m├íxima del texto contra entradas existentes en inbox."""
    from arquitecto_archivo import similitud_coseno
    from manual_zonas import read_zona

    nucleo = _nucleo_texto_inbox(texto) or texto.strip()
    if not nucleo:
        return 0.0

    if contenido is None:
        contenido = read_zona(INBOX_CERO_DESTRUCCION)

    entradas = _partir_entradas_inbox(contenido)
    if not entradas:
        return 0.0

    return max(
        similitud_coseno(nucleo, _nucleo_texto_inbox(entrada) or entrada)
        for entrada in entradas
    )

def escudo_duplicados_inbox(texto: str) -> dict:
    """
    Escudo Capa 3: evita acumular la misma queja/hu├⌐rfano en el inbox.
    Retorna omitir=True si sim ΓëÑ UMBRAL_DEDUP_INBOX.
    """
    sim = max_similitud_inbox_huerfanos(texto)
    return {
        "omitir": sim >= UMBRAL_DEDUP_INBOX,
        "similitud": round(sim, 3),
        "umbral": UMBRAL_DEDUP_INBOX,
    }

def inbox_permite_anexar(texto: str) -> tuple[bool, dict]:
    """True si el texto puede a├▒adirse al inbox; False si es duplicado en cuarentena."""
    info = escudo_duplicados_inbox(texto)
    return not info["omitir"], info

def compilar_reporte_gap_sync(evaluaciones: list[dict]) -> str:
    """Genera reporte accionable cuando Chroma tiene la info pero el manual no."""
    gap = [ev for ev in evaluaciones if ev.get("gap_sync")]
    if not gap:
        return ""

    zonas = sorted({ev["archivo"] for ev in gap})
    fusiones = []
    for ev in gap:
        fusiones.append(
            f"- `{ev['archivo']}` ┬╖ `{ev.get('etiqueta', '#General')}`: "
            f"sincronizar al manual (Chroma={ev.get('similitud_chroma', '?')}, "
            f"Zona={ev.get('similitud_zona', '?')}) ΓÇö "
            f"{_preview_limpio(ev.get('preview', ''))}"
        )

    zonas_txt = "\n".join(f"- `{z}`" for z in zonas)
    fusiones_txt = "\n".join(fusiones)

    return f"""## ≡ƒÄ» Zonas Afectadas
{zonas_txt}

_GAP_SYNC: contenido en memoria vectorial; falta consolidar en manual f├¡sico._

## ≡ƒƒó Nuevas Reglas
Ninguna

## ≡ƒƒí Fusiones/Complementos
{fusiones_txt}

## ≡ƒö┤ Contradicciones/Descartes
Ninguna
"""

CAPAS_PROTEGIDAS_APPEND = frozenset(
    {
        "01_capas_reglas.md",
        "02_perfiles_bots.md",
        "03_gestion_intercambios.md",
        "04_logica_tecnica.md",
    }
)

INBOX_CERO_DESTRUCCION = "00_inbox_huerfanos.md"

NOTA_CERO_DESTRUCCION = (
    "Requiere revisión manual del Arquitecto para evaluar el impacto en la estrategia."
)

PATRONES_BORRADO_EN_REPORTE = re.compile(
    r"(?:eliminar|borrar|quitar|descartar|anular|sobrescribir).{0,50}"
    r"(?:regla|l[oó]gica|capa|protocolo|cobertura|estrategia|manual)",
    re.IGNORECASE,
)

PATRONES_IDEA_DESTRUCTIVA = re.compile(
    r"\b("
    r"eliminar|eliminemos|borrar|borremos|quitar|quitemos|"
    r"descartar|descartemos|anular|anulemos|"
    r"dejemos solo|dejar solo|dejemos ?únicamente|dejar ?únicamente|"
    r"revertir(?: todo| la)|sin cobertura|ya no usemos|"
    r"no usemos m[aá]s|reemplazar completamente|sustituir toda|"
    r"borremos toda|eliminemos toda"
    r")\b",
    re.IGNORECASE,
)

PATRON_REGLA_AUDITOR_PELIGROSA = re.compile(
    r"(?:notificar|avisa(?:r)?)\s+cada vez que (?:pone|cancela|coloca)|"
    r"(?:notificar|avisa(?:r)?)\s+cada (?:vez|orden) que (?:pone|cancela|coloca)",
    re.IGNORECASE,
)

PROMPT_BLOQUE_CERO_DESTRUCCION = """
PROTOCOLO DE CERO DESTRUCCIÓN (OBLIGATORIO — ingestión de historial):
1. APPEND-ONLY: PROHIBIDO proponer borrar, eliminar, sobrescribir o anular reglas ya existentes en los .md.
   Solo expandir (🟢) o fusionar aportando matices (🟡). Jamás destruir Capa 1 o Capa 2 en caliente.
2. CUARENTENA: Si el texto sugiere eliminar/borrar/descartar lógica consolidada o un cambio radical,
   clasificar como 🔴 Contradicción / Riesgo de impacto → ÚNICAMENTE `00_inbox_huerfanos.md` (Capa 3).
3. Nota obligatoria en cuarentena: «Requiere revisión manual del Arquitecto para evaluar el impacto en la estrategia.»
"""

def _preview_limpio(texto: str, limite: int=100) -> str:
    """Preview sin artefactos JSON del destilador."""
    from pipeline_purga import extirpar_artefactos_json_destilador
    if not texto:
        return ''
    t = extirpar_artefactos_json_destilador(texto)
    if 'DIRECTRIZ DEL ARQUITECTO' in t:
        t = t.split('DIRECTRIZ DEL ARQUITECTO', 1)[-1]
    return t.replace('\n', ' ')[:limite]


def fragmento_sync_permitido(archivo: str, idea: dict) -> str:
    """Append-only: ideas en cuarentena solo pueden sincronizar al inbox."""
    from pipeline_etiquetas import destino_sync_por_idea
    if idea.get('cuarentena_destructiva') or idea.get('cero_destruccion', {}).get('activo'):
        return INBOX_CERO_DESTRUCCION
    archivo = destino_sync_por_idea(archivo, idea)
    if archivo in CAPAS_PROTEGIDAS_APPEND:
        return archivo
    return archivo or INBOX_CERO_DESTRUCCION

