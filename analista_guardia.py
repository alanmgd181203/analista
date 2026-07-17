"""
Analista de Guardia — pre-arquitectura (Pensamiento Pre-Analítico).

Asigna un «pasaporte» de madurez (Capa 1/2/3) a cada bloque tras el Ensamblador,
antes de que el Juez valide contexto. Agente independiente del Combiner.
"""

from __future__ import annotations

from collections.abc import Callable

import requests

from manual_zonas import INBOX_HUERFANOS, fragmento_por_etiqueta
from monarca_pipeline import (
    PROMPT_BLOQUE_CERO_DESTRUCCION,
    aplicar_protocolo_cero_destruccion,
    corregir_etiqueta_idea,
    debiera_ser_capa2,
    detectar_tema_sesion,
    fragmento_destino_por_etiqueta,
    fragmento_seguro_por_etiqueta,
    inferir_etiqueta_por_contenido,
)
from monarca_io import log_terminal
from monarca_modelos import modelo_director

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_TIMEOUT = 45
PREFIJO = "[ANALISTA-GUARDIA]"

PASAPORTE_C1 = "PASAPORTE_C1"
PASAPORTE_C2 = "PASAPORTE_C2"
PASAPORTE_C3 = "PASAPORTE_C3"
PASAPORTES_VALIDOS = frozenset({PASAPORTE_C1, PASAPORTE_C2, PASAPORTE_C3})

CAPA_POR_PASAPORTE = {
    PASAPORTE_C1: "Capa 1 · Cimientos",
    PASAPORTE_C2: "Capa 2 · Estrategia activa",
    PASAPORTE_C3: "Capa 3 · Incubación",
}


def _log(mensaje: str) -> None:
    log_terminal(f"{PREFIJO} {mensaje}")


def _llamar_ollama(prompt: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=OLLAMA_TIMEOUT)
    response.raise_for_status()
    return response.json().get("response", "").strip()


def _ajustar_pasaporte_semantico(texto: str, etiqueta: str, meta: dict) -> dict:
    """Corrige PASAPORTE_C1 erróneo usando reglas globales de madurez (no whitelists por tema)."""
    if meta.get("pasaporte") == PASAPORTE_C3:
        return meta
    if meta.get("pasaporte") != PASAPORTE_C1:
        return meta
    if not debiera_ser_capa2(texto, etiqueta):
        return meta
    corregido = dict(meta)
    corregido["pasaporte"] = PASAPORTE_C2
    corregido["capa_semantica"] = CAPA_POR_PASAPORTE[PASAPORTE_C2]
    corregido["fragmento_pasaporte"] = fragmento_destino_por_etiqueta(etiqueta)
    motivo = (corregido.get("motivo_pasaporte") or "").strip()
    corregido["motivo_pasaporte"] = (
        f"{motivo} · corregido: madurez operativa → C2".strip(" ·")
    )
    return corregido


def _fragmento_por_pasaporte(pasaporte: str, etiqueta: str) -> str:
    if pasaporte == PASAPORTE_C3:
        return INBOX_HUERFANOS
    if pasaporte == PASAPORTE_C1:
        return "01_capas_reglas.md"
    return fragmento_seguro_por_etiqueta(etiqueta)


def _pasaporte_heuristico(texto: str, etiqueta: str) -> dict:
    t = texto.strip().lower()
    if any(
        k in t
        for k in (
            "sin madre",
            "experimental",
            "por probar",
            "corazonada",
            "nota aislada",
            "inbox",
            "huérfano",
            "huerfano",
            "provisional",
        )
    ):
        p = PASAPORTE_C3
    elif any(
        k in t
        for k in (
            "arbitraje",
            "delta-neutral",
            "delta neutral",
            "estrategia",
            "táctica",
            "tactica",
            "umbral",
            "spread",
            "slippage",
            "parametro",
            "parámetro",
        )
    ) or debiera_ser_capa2(texto, etiqueta):
        p = PASAPORTE_C2
    elif any(
        k in t
        for k in (
            "capa 2",
            "lógica madura",
            "logica madura",
            "protocolo base",
            "regla consolidada",
            "variable constante",
        )
    ):
        p = PASAPORTE_C1
    else:
        p = PASAPORTE_C2

    return {
        "pasaporte": p,
        "capa_semantica": CAPA_POR_PASAPORTE[p],
        "fragmento_pasaporte": _fragmento_por_pasaporte(p, etiqueta),
        "motivo_pasaporte": "heurística local (Ollama no disponible)",
        "confianza_pasaporte": "media",
    }


def _parsear_pasaporte(respuesta: str, etiqueta: str) -> dict:
    texto = respuesta.upper().replace("Ó", "O").replace("Í", "I")
    pasaporte = PASAPORTE_C2
    for candidato in (PASAPORTE_C1, PASAPORTE_C2, PASAPORTE_C3):
        if candidato in texto or candidato.replace("PASAPORTE_", "PASAPORTE ") in texto:
            pasaporte = candidato
            break

    motivo = ""
    for linea in respuesta.splitlines():
        if linea.strip().lower().startswith("motivo"):
            motivo = linea.split(":", 1)[-1].strip()[:200]
            break
    if not motivo:
        motivo = respuesta.strip()[:160]

    confianza = "alta" if pasaporte in respuesta else "media"
    return {
        "pasaporte": pasaporte,
        "capa_semantica": CAPA_POR_PASAPORTE[pasaporte],
        "fragmento_pasaporte": _fragmento_por_pasaporte(pasaporte, etiqueta),
        "motivo_pasaporte": motivo,
        "confianza_pasaporte": confianza,
    }


def emitir_pasaporte(
    texto: str,
    etiqueta: str,
    *,
    contexto_maletin: str = "",
) -> dict:
    """Clasificación lógica pre-analítica (Director / Llama 3)."""
    preview = texto.strip()[:2400]
    bloque_maletin = ""
    ctx = (contexto_maletin or "").strip()
    if ctx:
        bloque_maletin = f"""
CONTEXTO CRISTALIZACIÓN (maletín efímero — NO es idea, solo variables/símbolos):
{ctx[:900]}
"""
    prompt = f"""Actúa como Analista de Guardia del Códice Shadow Army.

Tarea: asignar UN pasaporte de madurez al bloque (NO juzgar redundancia ni fusionar).

{PROMPT_BLOQUE_CERO_DESTRUCCION}

PASAPORTE_C1 — Cimientos / Lógica madura: reglas base, constantes, protocolos ya probados.
PASAPORTE_C2 — Estrategia activa: parámetros, tácticas, umbrales, bots, reglas operativas numeradas.
PASAPORTE_C3 — Incubación / huérfano: notas aisladas, ideas nuevas, dudas, cambios destructivos o sin madre clara.

Si el bloque trae listas numeradas, prohibiciones (NUNCA/JAMÁS), ejemplos con métricas o reglas de ejecución → PASAPORTE_C2 (NO C1).
Si detectas propuesta de eliminar/borrar/descartar lógica existente → PASAPORTE_C3 obligatorio (inbox).

Etiqueta del lote: `{etiqueta}`
{bloque_maletin}
BLOQUE:
{preview}

Responde EXACTAMENTE en 2 líneas:
PASAPORTE: PASAPORTE_C1 o PASAPORTE_C2 o PASAPORTE_C3
Motivo: una frase operativa (sin saludos)."""

    try:
        respuesta = _llamar_ollama(prompt)
        if respuesta.strip():
            return _ajustar_pasaporte_semantico(
                texto, etiqueta, _parsear_pasaporte(respuesta, etiqueta)
            )
    except requests.exceptions.RequestException as exc:
        _log(f"Ollama falló ({exc}) — pasaporte heurístico.")

    return _ajustar_pasaporte_semantico(texto, etiqueta, _pasaporte_heuristico(texto, etiqueta))


def emitir_pasaportes_lote(
    ideas: list[dict],
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> tuple[list[dict], dict]:
    """
    Enriquece cada idea con pasaporte pre-analítico.
    Retorna (ideas, stats).
    """
    if not ideas:
        return [], {"total": 0, "c1": 0, "c2": 0, "c3": 0}

    def paso(msg: str) -> None:
        _log(msg.replace(f"{PREFIJO} ", ""))
        if on_progreso is not None:
            on_progreso(f"{PREFIJO} {msg}" if not msg.startswith(PREFIJO) else msg)

    salida: list[dict] = []
    conteo = {PASAPORTE_C1: 0, PASAPORTE_C2: 0, PASAPORTE_C3: 0}

    for indice, idea in enumerate(ideas, start=1):
        idea = corregir_etiqueta_idea(dict(idea))
        texto = (idea.get("texto") or "").strip()
        etiqueta = idea.get("etiqueta", "#General")
        if not texto:
            salida.append(dict(idea))
            continue

        paso(f"Pasaporte {indice}/{len(ideas)} · `{etiqueta}`...")
        ctx_m = str(idea.get("contexto_maletin") or "").strip()
        meta = emitir_pasaporte(texto, etiqueta, contexto_maletin=ctx_m)
        bloque = dict(idea)
        bloque.update(meta)
        frag_oficial = fragmento_destino_por_etiqueta(bloque.get("etiqueta") or etiqueta)
        if bloque.get("pasaporte") == PASAPORTE_C3:
            bloque["fragmento_pasaporte"] = INBOX_HUERFANOS
        else:
            bloque["fragmento_pasaporte"] = frag_oficial
        bloque = aplicar_protocolo_cero_destruccion(bloque)
        bloque = corregir_etiqueta_idea(bloque)
        tema = bloque.get("tema_sesion") or detectar_tema_sesion(texto)
        if tema:
            bloque["tema_sesion"] = tema
        salida.append(bloque)
        pasaporte_final = bloque.get("pasaporte", PASAPORTE_C2)
        conteo[pasaporte_final] = conteo.get(pasaporte_final, 0) + 1
        if bloque.get("cuarentena_destructiva"):
            paso(
                f"⚠️ CUARENTENA destructiva → `{INBOX_HUERFANOS}` · "
                f"{bloque.get('cero_destruccion', {}).get('motivo', '')[:80]}"
            )
        else:
            paso(
                f"{bloque.get('pasaporte')} → {bloque.get('fragmento_pasaporte')} · "
                f"{bloque.get('capa_semantica')}"
            )

    stats = {
        "total": len(salida),
        "c1": conteo[PASAPORTE_C1],
        "c2": conteo[PASAPORTE_C2],
        "c3": conteo[PASAPORTE_C3],
    }
    return salida, stats
