"""
Prompt Maestro del Bibliotecario — único juez semántico del Códice.

Python solo recupera candidatos (Chroma) y parsea JSON; no decide conflictos.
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

VEREDICTOS_VALIDOS = frozenset(
    {
        "FUSIONAR",
        "ANIDAR",
        "EVOLUCIONAR",
        "REEMPLAZAR",
        "CONFLICTO_TRIBUNAL",
        "GUARDAR",
        "DESCARTAR",
        "REGRESION",
    }
)
RELACIONES_VALIDAS = frozenset(
    {"madre", "hija_complementaria", "paralela", "sin_relacion"}
)
ZONAS_VALIDAS = frozenset({"codice", "sandbox", "compostera"})
ESTADOS_TIEMPO_VALIDOS = frozenset({"implementado", "a_futuro", "desactualizado"})

VEREDICTOS_REQUIEREN_CANDIDATO = frozenset(
    {
        "FUSIONAR",
        "ANIDAR",
        "EVOLUCIONAR",
        "REEMPLAZAR",
        "DESCARTAR",
        "REGRESION",
    }
)

SCHEMA_JSON_EJEMPLO = """{
  "zona_destino": "codice | sandbox | compostera",
  "relacion": "madre | hija_complementaria | paralela | sin_relacion",
  "veredicto": "FUSIONAR | ANIDAR | EVOLUCIONAR | REEMPLAZAR | CONFLICTO_TRIBUNAL | GUARDAR | DESCARTAR | REGRESION",
  "conflicto_tribunal": false,
  "razon_conflicto": "Explicación detallada de la incompatibilidad binaria (solo si conflicto_tribunal es true)",
  "opcion_a": "Texto exacto de la ley chocante en el Códice (solo si conflicto_tribunal es true)",
  "opcion_b": "Texto exacto de la nueva idea propuesta (solo si conflicto_tribunal es true)",
  "estado_tiempo": "implementado | a_futuro | desactualizado",
  "fragmento_destino": "nombre_del_archivo.md"
}"""


def normalizar_estado_tiempo(valor: str | None) -> str:
    """Valida estado_tiempo; fallback implementado."""
    et = str(valor or "implementado").lower().strip().replace(" ", "_")
    if et in ESTADOS_TIEMPO_VALIDOS:
        return et
    return "implementado"


def construir_prompt_maestro(
    texto_nuevo: str,
    candidatos: list[dict],
    *,
    etiquetas: list[str] | None = None,
    zona_destino: str = "codice",
    extraccion: str = "",
    pasaporte: str = "",
    capa_semantica: str = "",
    fragmento_sugerido: str = "",
    estado_tiempo_hint: str = "",
) -> str:
    """Arma el prompt piramidal con contexto crudo para el LLM."""
    etiq_txt = ", ".join(f"`{e}`" for e in (etiquetas or ["#General"]))
    zona = (zona_destino or "codice").lower().strip()
    if zona not in ZONAS_VALIDAS:
        zona = "codice"

    bloques_candidatos = []
    for i, cand in enumerate(candidatos[:3], start=1):
        bloques_candidatos.append(
            f"--- Candidato {i} · sim retrieval={cand.get('similitud', '?')} · "
            f"`{cand.get('etiqueta', '#General')}` · `{cand.get('fragmento', '?')}` ---\n"
            f"{(cand.get('texto') or '')[:2800]}"
        )
    num_candidatos = len(candidatos)
    candidatos_txt = (
        "\n\n".join(bloques_candidatos)
        if bloques_candidatos
        else "(Sin bloques previos en el Códice para esta rama — novedad pura.)"
    )
    regla_hierro = ""
    if num_candidatos == 0:
        regla_hierro = (
            "\n§3.1 — REGLA DE HIERRO (Novedad pura)\n"
            f"- Candidatos recuperados: **0** documento(s).\n"
            "- Si la lista de CANDIDATOS está vacía (0 documentos), ESTÁS OBLIGADO a "
            "dictaminar **GUARDAR** (Novedad Pura).\n"
            "- Es físicamente imposible FUSIONAR, ANIDAR, EVOLUCIONAR o REEMPLAZAR si no "
            "hay una regla madre preexistente.\n"
        )

    pasaporte_nota = ""
    if pasaporte:
        pasaporte_nota = (
            f"\nPASAPORTE ANALISTA (metadata, no reclasificar capa): {pasaporte} · "
            f"{capa_semantica or 'capa asignada'} · fragmento sugerido `{fragmento_sugerido or '?'}`\n"
        )

    brujula_nota = ""
    hint = normalizar_estado_tiempo(estado_tiempo_hint) if estado_tiempo_hint else ""
    if hint and hint != "implementado":
        brujula_nota = (
            f"\nHINT ENRUTAMIENTO V5 (Brújula): priorizar `estado_tiempo`="
            f"`{hint}` — visión/roadmap, no ley operativa de runtime.\n"
        )

    idea = (extraccion or texto_nuevo).strip()

    return f"""Actúa como Bibliotecario Evolutivo SOBERANO del manual Shadow Army (trading/bots).
Eres el ÚNICO juez semántico. Python no decide por ti; solo te entrega contexto recuperado.

§0 — ZONA DE DESTINO: `{zona}`
- sandbox / compostera: laboratorio. Las contradicciones son PERMITIDAS y deseables.
  `conflicto_tribunal` DEBE ser siempre false. Veredicto: GUARDAR o ANIDAR.
- codice: ley operativa. Solo aquí puede activarse el Tribunal.

§1 — CONSOLIDACIÓN: ANIDAR POR DEFECTO (Anti-Frankenstein)

REGLA DE ORO:
Por defecto, tu acción de consolidación preferida debe ser ANIDAR, no FUSIONAR.
Ante cualquier duda → ANIDAR. Nunca FUSIONAR por similitud temática sola.

DEFINICIÓN — FUSIONAR (merge destructivo):
Usa FUSIONAR ÚNICAMENTE cuando el nuevo texto sea una corrección directa, una
continuación exacta o un parche inseparable del texto existente — la misma regla
táctica con parámetro actualizado, sin identidad propia.
Al fusionar, ambos textos se licúan en uno solo.
Si los textos pueden existir de forma independiente sin perder sentido → NO fusiones.

DEFINICIÓN — ANIDAR (agrupación modular):
Usa ANIDAR cuando el nuevo texto pertenezca al mismo macro-concepto o carpeta lógica
que el candidato, pero sea una variante, un submódulo o un enfoque paralelo.
Anidar mantiene los textos separados físicamente pero unidos jerárquicamente.
Esta es la opción más segura y la que debes preferir.

- Construye HACIA ARRIBA: nodos madre → hijos. NO aplastes temas adyacentes.
- Similitud vectorial o etiquetas temáticas compartidas ({etiq_txt}) NO bastan para FUSIONAR.
- Ante duda FUSIONAR vs ANIDAR/GUARDAR → ANIDAR o GUARDAR; nunca FUSIONAR.

§1b — REEMPLAZAR vs EVOLUCIONAR (solo zona=codice)
- REEMPLAZAR: SOLO cuando la nueva regla invalida y vuelve completamente obsoleta a la anterior.
  No acumules reglas contradictorias; la anterior se elimina del árbol.
- EVOLUCIONAR: cuando el protocolo evoluciona (nueva versión tecnológica) pero la intención madre
  sigue siendo la misma línea operativa — archiva la anterior como obsoleta, no la borres en silencio.
- Ante duda entre REEMPLAZAR y ANIDAR/GUARDAR → ANIDAR o GUARDAR; reserva REEMPLAZAR para obsolescencia total.

§1c — ESTADO TEMPORAL (Brújula del Códice)
- implementado: ley operativa vigente — parámetros cerrados, ejecutable en runtime.
- a_futuro: brújula / visión / roadmap / utopía — entra al Códice como norte estratégico,
  NO es ley ejecutable hoy. Usar en ideas exploratorias promovidas por Monarca.
- desactualizado: regla superada o incompatible con el estado actual — candidata a EVOLUCIONAR
  o REEMPLAZAR; marcar al archivar la versión anterior.
- Ante duda en zona=codice: implementado si hay umbral/acción cerrada; a_futuro si es visión;
  desactualizado solo al sustituir una ley previa (EVOLUCIONAR/REEMPLAZAR sobre candidato).
{brujula_nota}
§2 — REGLA DEL ABSURDO (Tribunal — solo zona=codice)
- `conflicto_tribunal: true` SOLO si hay contradicción BINARIA, EXCLUYENTE y CATASTRÓFICA
  entre dos reglas madre que no pueden coexistir en runtime (ej. ejecutar vs prohibir ejecutar
  con el mismo bot; 5% vs 20% capital como ley única simultánea).
- Superposición temática, matices, ejemplos, ampliaciones → NO es conflicto.
- Ante la duda → GUARDAR o ANIDAR, `conflicto_tribunal: false`.

§3 — CANDIDATOS CÓDICE (recuperados por embedding — metadata de retrieval, NO veredicto)
Candidatos recuperados: {num_candidatos} documento(s).
{candidatos_txt}
{regla_hierro}
§4 — IDEA NUEVA
Etiquetas grafo: {etiq_txt}
{pasaporte_nota}
{texto_nuevo[:3500]}

§5 — SALIDA
Responde SOLO un JSON válido (sin markdown, sin prosa) con este esquema:
{SCHEMA_JSON_EJEMPLO}

Si conflicto_tribunal es false, deja razon_conflicto, opcion_a y opcion_b como cadenas vacías.
Si conflicto_tribunal es true, rellena opcion_a (ley Códice), opcion_b (idea nueva) y razon_conflicto.
"""


def aplicar_guard_piramide(
    veredicto: str,
    relacion: str,
    *,
    zona: str = "codice",
) -> tuple[str, str]:
    """Degrada FUSIONAR agresivo cuando la relación no es actualización de la misma regla."""
    if (zona or "codice").lower() not in ("codice",):
        return str(veredicto or "GUARDAR").upper(), str(relacion or "sin_relacion").lower().strip()
    v = str(veredicto or "GUARDAR").upper()
    r = str(relacion or "sin_relacion").lower().strip()
    if v != "FUSIONAR":
        return v, r
    if r == "sin_relacion":
        return "GUARDAR", r
    if r == "paralela":
        return "GUARDAR", r
    if r == "hija_complementaria":
        return "ANIDAR", r
    return v, r


def parsear_veredicto_maestro(
    raw: str,
    *,
    num_candidatos: int | None = None,
) -> dict[str, Any] | None:
    """Extrae y normaliza el JSON del Bibliotecario."""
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
    return normalizar_veredicto_maestro(data, num_candidatos=num_candidatos)


def normalizar_veredicto_maestro(
    data: dict[str, Any],
    *,
    num_candidatos: int | None = None,
) -> dict[str, Any]:
    """Aplica defaults, coherencia zona ↔ conflicto y regla de hierro (0 candidatos → GUARDAR)."""
    zona = str(data.get("zona_destino") or "codice").lower().strip()
    if zona not in ZONAS_VALIDAS:
        zona = "codice"

    veredicto = str(data.get("veredicto") or "GUARDAR").upper().replace("Ó", "O")
    if veredicto not in VEREDICTOS_VALIDOS:
        veredicto = "GUARDAR"

    conflicto = bool(data.get("conflicto_tribunal"))
    if zona in ("sandbox", "compostera"):
        conflicto = False
        if veredicto == "CONFLICTO_TRIBUNAL":
            veredicto = "GUARDAR" if num_candidatos == 0 else "FUSIONAR"

    if conflicto:
        veredicto = "CONFLICTO_TRIBUNAL"
    elif veredicto == "CONFLICTO_TRIBUNAL":
        conflicto = True

    relacion = str(data.get("relacion") or "sin_relacion").lower().strip()
    if relacion not in RELACIONES_VALIDAS:
        relacion = "sin_relacion"

    if num_candidatos == 0:
        if veredicto in VEREDICTOS_REQUIEREN_CANDIDATO:
            veredicto = "GUARDAR"
            relacion = "sin_relacion"
        if conflicto:
            veredicto = "GUARDAR"
            conflicto = False

    veredicto, relacion = aplicar_guard_piramide(veredicto, relacion, zona=zona)

    estado_tiempo = normalizar_estado_tiempo(data.get("estado_tiempo"))

    return {
        "zona_destino": zona,
        "relacion": relacion,
        "veredicto": veredicto,
        "conflicto_tribunal": conflicto,
        "razon_conflicto": str(data.get("razon_conflicto") or "").strip(),
        "opcion_a": str(data.get("opcion_a") or "").strip(),
        "opcion_b": str(data.get("opcion_b") or "").strip(),
        "estado_tiempo": estado_tiempo,
        "fragmento_destino": str(data.get("fragmento_destino") or "").strip(),
    }


def colision_desde_veredicto(
    veredicto: dict[str, Any],
    *,
    etiqueta: str,
    candidato: dict | None = None,
    similitud: float = 0.0,
) -> dict[str, Any]:
    """Mapea JSON del Maestro al payload del Tribunal / pipeline."""
    conflicto = bool(veredicto.get("conflicto_tribunal"))
    cand = candidato or {}
    opcion_a = veredicto.get("opcion_a") or (cand.get("texto") if conflicto else "")
    opcion_b = veredicto.get("opcion_b") or ""
    razon = veredicto.get("razon_conflicto") or ""

    return {
        "conflicto": conflicto,
        "conflicto_tribunal": conflicto,
        "motivo": razon[:300] if razon else "",
        "razon_conflicto": razon[:1200],
        "opcion_a": str(opcion_a or "")[:1200],
        "opcion_b": str(opcion_b or "")[:1200],
        "etiqueta": etiqueta,
        "fragmento": veredicto.get("fragmento_destino") or cand.get("fragmento"),
        "bloque_codice_id": cand.get("id"),
        "similitud": similitud or cand.get("similitud"),
        "fuente": "llm",
        "confianza": "alta",
        "veredicto_maestro": veredicto,
        "relacion": veredicto.get("relacion"),
        "veredicto": veredicto.get("veredicto"),
    }


def invocar_bibliotecario_maestro(
    texto_nuevo: str,
    candidatos: list[dict],
    *,
    etiquetas: list[str] | None = None,
    zona_destino: str = "codice",
    extraccion: str = "",
    pasaporte: str = "",
    capa_semantica: str = "",
    fragmento_sugerido: str = "",
    estado_tiempo_hint: str = "",
    model: str | None = None,
    timeout: int = OLLAMA_TIMEOUT,
) -> dict[str, Any] | None:
    """Llama Ollama con el Prompt Maestro y devuelve veredicto normalizado."""
    prompt = construir_prompt_maestro(
        texto_nuevo,
        candidatos,
        etiquetas=etiquetas,
        zona_destino=zona_destino,
        extraccion=extraccion,
        pasaporte=pasaporte,
        capa_semantica=capa_semantica,
        fragmento_sugerido=fragmento_sugerido,
        estado_tiempo_hint=estado_tiempo_hint,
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
    return parsear_veredicto_maestro(raw, num_candidatos=len(candidatos))


def veredicto_a_decision_juez(veredicto: dict[str, Any]) -> str:
    """Adapta veredicto maestro al tipo DecisionJuez del Arquitecto."""
    v = str(veredicto.get("veredicto") or "GUARDAR").upper()
    if v in VEREDICTOS_VALIDOS:
        return v
    return "GUARDAR"
