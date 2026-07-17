"""
Clasificador (Etiquetadora) — asignación multi-etiqueta semántica.

Salida por idea:
  {
    "texto": str,
    "etiqueta": str,           # primaria (compatibilidad)
    "etiquetas": list[str],    # 1–3 ramas del grafo
    "fragmento_sugerido": str,
  }
"""

from __future__ import annotations

import json
import re
from typing import TypedDict

import requests

from monarca_io import log_terminal
from manual_zonas import formatear_taxonomia_viva, listar_etiquetas_maestras
from monarca_pipeline import (
    corregir_etiqueta_idea,
    cuerpo_tecnico_para_clasificacion,
    es_etiqueta_comodin_prohibida,
    etiqueta_fallback_sandbox,
    etiquetas_de_idea,
    fragmento_seguro_por_etiqueta,
    inferir_etiquetas_por_contenido,
    normalizar_lista_etiquetas,
)

OLLAMA_URL = "http://localhost:11434/api/generate"
from monarca_modelos import modelo_director

OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
TIMEOUT = 60
PREFIJO_LOG = "[ETIQUETADORA]"

# Compatibilidad UI — taxonomía viva (no estática)
LISTA_MAESTRA_ETIQUETAS = listar_etiquetas_maestras()


def _etiquetas_normalizadas() -> dict[str, str]:
    return {
        etiqueta.lower().lstrip("#"): etiqueta
        for etiqueta in listar_etiquetas_maestras()
    }


class IdeaEtiquetada(TypedDict, total=False):
    texto: str
    etiqueta: str
    etiquetas: list[str]
    etiqueta_principal: str
    etiquetas_secundarias: list[str]
    fragmento_sugerido: str


def _log(mensaje: str) -> None:
    log_terminal(f"{PREFIJO_LOG} {mensaje}")


def _llamar_ollama(prompt: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=TIMEOUT)
    response.raise_for_status()
    return response.json().get("response", "").strip()


def _construir_prompt(texto_destilado: str) -> str:
    taxonomia = formatear_taxonomia_viva()
    return f"""Actúa como clasificador experto del ecosistema Shadow Army (mapa neuronal del Códice).

Recibe este texto técnico ya destilado y asígnale entre 1 y 3 etiquetas de la taxonomía viva.
Ideas multidisciplinarias (ej. slippage + arbitraje) deben recibir varias ramas.

{taxonomia}

REGLAS:
- Devuelve SOLO JSON válido, sin markdown ni explicaciones.
- Formato exacto:
{{"etiquetas": ["#Tema1", "#Tema2"], "primaria": "#Tema1"}}
- `primaria` debe ser una de las entradas de `etiquetas` (mayor afinidad — nodo principal del grafo).
- Las demás etiquetas son ramas secundarias (solo punteros en el manual, no duplicar texto).
- PRIORIDAD: analiza el cuerpo técnico (código, APIs, contadores, Telegram) por encima de preguntas al inicio.
- PROHIBIDO #General, #Varios y cualquier etiqueta comodín. Enruta SOLO a ramas concretas del Códice.
- Si no hay afinidad clara con ninguna rama existente, usa la rama más cercana por contenido técnico (Telegram/API → #Notificaciones_Alertas, etc.).
- #Shadow_Army_General solo para visión/meta-doctrina sin implementación técnica.

TEXTO TÉCNICO:
{texto_destilado}"""


def _fallback_etiqueta(texto: str = "") -> str:
    return etiqueta_fallback_sandbox(texto=texto)


def normalizar_etiqueta(respuesta: str, *, texto: str = "") -> str:
    tags = normalizar_etiquetas(respuesta, texto=texto)
    return tags[0] if tags else _fallback_etiqueta(texto)


def normalizar_etiquetas(respuesta: str, *, texto: str = "") -> list[str]:
    fallback = _fallback_etiqueta(texto)
    if not respuesta or not respuesta.strip():
        return [fallback]

    crudo = respuesta.strip()
    if crudo.startswith("```"):
        crudo = re.sub(r"^```(?:json)?\s*", "", crudo)
        crudo = re.sub(r"\s*```$", "", crudo).strip()

    tags: list[str] = []
    try:
        data = json.loads(crudo)
        if isinstance(data, dict):
            raw_list = data.get("etiquetas")
            if isinstance(raw_list, list):
                tags = [str(t) for t in raw_list if t]
            prim = data.get("primaria") or data.get("etiqueta")
            if prim and str(prim) not in tags:
                tags.insert(0, str(prim))
        elif isinstance(data, list):
            tags = [str(t) for t in data if t]
    except json.JSONDecodeError:
        candidato = crudo.split("\n")[0].strip()
        candidato = re.sub(r"^[\"'`]+|[\"'`]+$", "", candidato).strip()
        if not candidato.startswith("#"):
            candidato = f"#{candidato}"
        clave = candidato.lower().lstrip("#")
        normalizadas = _etiquetas_normalizadas()
        if clave in normalizadas:
            tags = [normalizadas[clave]]
        else:
            for etiqueta in listar_etiquetas_maestras():
                if candidato.lower() == etiqueta.lower():
                    tags = [etiqueta]
                    break
            if not tags:
                _log(f"Etiqueta desconocida `{candidato}` → fallback sandbox `{fallback}`.")
                tags = [fallback]

    return normalizar_lista_etiquetas(tags, texto=texto)


def _empaquetar_resultado(
    texto: str,
    etiquetas: list[str],
    *,
    fuente_clasificacion: str = "heuristica",
) -> IdeaEtiquetada:
    primaria = etiquetas[0]
    resultado: IdeaEtiquetada = {
        "texto": texto,
        "etiqueta": primaria,
        "etiquetas": etiquetas,
        "fragmento_sugerido": fragmento_seguro_por_etiqueta(primaria),
    }
    if fuente_clasificacion == "llm" and not es_etiqueta_comodin_prohibida(primaria):
        resultado["etiqueta_autoridad"] = "clasificador"
        resultado["etiqueta_autoridad_firme"] = True
        resultado["clasificador_llm"] = True
    corregido = corregir_etiqueta_idea(resultado)
    finales = etiquetas_de_idea(corregido)
    if len(finales) > 1:
        _log(f"Multi-etiqueta: {', '.join(finales)} (primaria `{finales[0]}`).")
    elif corregido.get("etiqueta") != primaria:
        _log(
            f"Corrección post-clasificación: {primaria} → {corregido['etiqueta']} "
            f"· `{corregido.get('fragmento_sugerido')}`."
        )
    return {
        "texto": corregido.get("texto", texto),
        "etiqueta": finales[0],
        "etiquetas": finales,
        "etiqueta_principal": finales[0],
        "etiquetas_secundarias": finales[1:],
        "fragmento_sugerido": corregido.get(
            "fragmento_sugerido", fragmento_seguro_por_etiqueta(finales[0])
        ),
    }


def procesar(texto_destilado: str) -> IdeaEtiquetada:
    """
    Clasifica un fragmento destilado con soporte multi-etiqueta.
    """
    if not texto_destilado or not texto_destilado.strip():
        fb = _fallback_etiqueta()
        _log(f"Entrada vacía → sandbox `{fb}`.")
        return {
            "texto": texto_destilado,
            "etiqueta": fb,
            "etiquetas": [fb],
            "etiqueta_principal": fb,
            "etiquetas_secundarias": [],
        }

    cuerpo = cuerpo_tecnico_para_clasificacion(texto_destilado)
    heuristica = inferir_etiquetas_por_contenido(texto_destilado)
    if len(heuristica) > 1 or (
        heuristica and not es_etiqueta_comodin_prohibida(heuristica[0])
    ):
        _log(f"Heurística multi-rama → {', '.join(heuristica)}.")
        return _empaquetar_resultado(texto_destilado, heuristica)

    _log("Clasificando fragmento (taxonomía viva)...")
    try:
        respuesta = _llamar_ollama(_construir_prompt(cuerpo or texto_destilado))
        etiquetas = normalizar_etiquetas(respuesta, texto=texto_destilado)
        if any(es_etiqueta_comodin_prohibida(e) for e in etiquetas):
            override = inferir_etiquetas_por_contenido(texto_destilado)
            if override:
                _log(f"Override comodín prohibido → {', '.join(override)}.")
                etiquetas = override
        if "#Shadow_Army_General" in etiquetas:
            override = inferir_etiquetas_por_contenido(texto_destilado)
            if override and override[0] != "#Shadow_Army_General":
                _log(f"Override Shadow_Army_General → {', '.join(override)}.")
                etiquetas = override
    except requests.exceptions.RequestException as exc:
        fb = _fallback_etiqueta(texto_destilado)
        _log(f"Error de red ({exc}) → sandbox `{fb}`.")
        etiquetas = [fb]
    except (KeyError, ValueError, json.JSONDecodeError) as exc:
        fb = _fallback_etiqueta(texto_destilado)
        _log(f"Respuesta inválida ({exc}) → sandbox `{fb}`.")
        etiquetas = [fb]

    _log(f"Etiquetas asignadas: {', '.join(etiquetas)}.")
    return _empaquetar_resultado(texto_destilado, etiquetas, fuente_clasificacion="llm")


def ideas_a_json(ideas: list[IdeaEtiquetada]) -> str:
    return json.dumps(ideas, ensure_ascii=False, indent=2)
