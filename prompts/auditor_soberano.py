"""
Auditor Soberano — evalúa discrepancias físicas manual ↔ Chroma (GAP_SYNC).

Solo se invoca cuando hay sospecha de desincronización; no decide novedad semántica
(esa responsabilidad es del Bibliotecario Maestro en fase Arquitecto).
"""

from __future__ import annotations

import json
import re
from typing import Any

import requests

from monarca_modelos import modelo_director

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_TIMEOUT = 90

CLASIFICACIONES_VALIDAS = frozenset(
    {
        "gap_sync",
        "manual_coherente",
        "novedad_genuina",
        "reingesta",
    }
)

SCHEMA_JSON_EJEMPLO = """{
  "clasificacion": "gap_sync | manual_coherente | novedad_genuina | reingesta",
  "gap_sync": true,
  "motivo": "Explicación ejecutiva de la discrepancia o coherencia detectada",
  "accion_reporte": "fusion_manual | ninguna | nuevas_reglas",
  "confianza": "alta | media | baja"
}"""


def construir_prompt_auditor_soberano(
    texto_idea: str,
    *,
    archivo_manual: str,
    excerpt_manual: str,
    candidato_chroma: dict | None = None,
    veredicto_maestro: dict[str, Any] | None = None,
    accion_arquitecto: str = "",
) -> str:
    """Arma prompt para evaluar gap manual físico vs memoria vectorial."""
    chroma_txt = "(Sin bloque relacionado en Chroma para esta rama.)"
    sim_retrieval = "?"
    if candidato_chroma:
        sim_retrieval = candidato_chroma.get("similitud", "?")
        chroma_txt = (
            f"--- Bloque Chroma · sim retrieval={sim_retrieval} · "
            f"`{candidato_chroma.get('etiqueta', '#General')}` · "
            f"`{candidato_chroma.get('fragmento', archivo_manual)}` ---\n"
            f"{(candidato_chroma.get('texto') or '')[:2400]}"
        )

    maestro_txt = ""
    if veredicto_maestro or accion_arquitecto:
        vm = veredicto_maestro or {}
        maestro_txt = (
            f"\nVEREDICTO BIBLIOTECARIO MAESTRO (fase Arquitecto — autoridad semántica):\n"
            f"- accion: {accion_arquitecto or vm.get('veredicto', '?')}\n"
            f"- relacion: {vm.get('relacion', '?')}\n"
            f"- fragmento_destino: {vm.get('fragmento_destino', '?')}\n"
        )

    manual_vacio = len((excerpt_manual or "").strip()) < 80

    return f"""Actúa como Auditor Soberano del manual Shadow Army (trading/bots).
Tu ÚNICO rol es evaluar DISCREPANCIAS DE SINCRONIZACIÓN entre:
- el manual físico (`manual_v2/{archivo_manual}`), y
- la memoria vectorial Chroma (Códice).

NO re-evalúes novedad semántica ni redundancia argumentativa — eso ya lo decidió el Bibliotecario Maestro.
{maestro_txt}
§1 — EXCERPT MANUAL (`{archivo_manual}`)
{"(Sección vacía o plantilla — sospecha de GAP.)" if manual_vacio else ""}
{(excerpt_manual or "(vacío)")[:2800]}

§2 — BLOQUE CHROMA RECUPERADO
{chroma_txt}

§3 — IDEA PROCESADA EN ESTE LOTE
{texto_idea[:2200]}

§4 — REGLAS
- `gap_sync: true` SOLO si Chroma contiene regla/contenido operativo que NO está reflejado
  en el manual físico (plantilla vacía, sección desactualizada, bloque ausente).
- Si el manual ya contiene el contenido (aunque redactado distinto) → `manual_coherente` o `reingesta`.
- Si no hay bloque Chroma relevante → `novedad_genuina`, gap_sync=false.
- Respeta el veredicto del Bibliotecario Maestro; no lo contradigas.

§5 — SALIDA
Responde SOLO un JSON válido (sin markdown):
{SCHEMA_JSON_EJEMPLO}
"""


def parsear_veredicto_auditor(raw: str) -> dict[str, Any] | None:
    texto = (raw or "").strip()
    if texto.startswith("```"):
        texto = re.sub(r"^```(?:json)?\s*", "", texto)
        texto = re.sub(r"\s*```$", "", texto)
    try:
        data = json.loads(texto)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", texto)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
    if not isinstance(data, dict):
        return None
    return normalizar_veredicto_auditor(data)


def normalizar_veredicto_auditor(data: dict[str, Any]) -> dict[str, Any]:
    clasificacion = str(data.get("clasificacion") or "novedad_genuina").lower().strip()
    if clasificacion not in CLASIFICACIONES_VALIDAS:
        clasificacion = "novedad_genuina"

    gap_sync = bool(data.get("gap_sync"))
    if clasificacion == "gap_sync":
        gap_sync = True
    elif clasificacion in ("manual_coherente", "novedad_genuina", "reingesta"):
        gap_sync = False

    accion = str(data.get("accion_reporte") or "ninguna").lower().strip()
    if accion not in ("fusion_manual", "ninguna", "nuevas_reglas"):
        accion = "fusion_manual" if gap_sync else "ninguna"

    confianza = str(data.get("confianza") or "media").lower().strip()
    if confianza not in ("alta", "media", "baja"):
        confianza = "media"

    return {
        "clasificacion": clasificacion,
        "gap_sync": gap_sync,
        "motivo": str(data.get("motivo") or "").strip(),
        "accion_reporte": accion,
        "confianza": confianza,
    }


def invocar_auditor_soberano(
    texto_idea: str,
    *,
    archivo_manual: str,
    excerpt_manual: str,
    candidato_chroma: dict | None = None,
    veredicto_maestro: dict[str, Any] | None = None,
    accion_arquitecto: str = "",
    model: str | None = None,
    timeout: int = OLLAMA_TIMEOUT,
) -> dict[str, Any] | None:
    """Llama Ollama para evaluar GAP_SYNC u otras discrepancias físicas."""
    prompt = construir_prompt_auditor_soberano(
        texto_idea,
        archivo_manual=archivo_manual,
        excerpt_manual=excerpt_manual,
        candidato_chroma=candidato_chroma,
        veredicto_maestro=veredicto_maestro,
        accion_arquitecto=accion_arquitecto,
    )
    payload = {
        "model": model or OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0},
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
        resp.raise_for_status()
        raw = (resp.json().get("response") or "").strip()
    except (requests.exceptions.RequestException, OSError):
        return None
    return parsear_veredicto_auditor(raw)
