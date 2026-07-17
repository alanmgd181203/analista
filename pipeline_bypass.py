"""
Brainstorm, síntesis temática y meta-triage del pre-digestor.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

def sintetizar_idea_arbitraje_mercado(texto: str) -> str | None:
    """Resume pl├íticas sobre desequilibrio lineal/inverso (Centinela de convergencia)."""
    t = texto.lower()
    if not (
        ("inverso" in t and "lineal" in t)
        or ("inverso" in t and "normal" in t)
    ):
        return None
    if not any(k in t for k in ("desequilibrio", "diferencial", "arbitraje", "convergencia", "lag")):
        return None
    lineas = [
        "**Idea (arbitraje lineal/inverso):** en volatilidad extrema el mercado lineal (USDT) "
        "ajusta antes; el inverso arrastra por menor liquidez en el libro ΓÇö posible "
        "┬½vistazo al futuro┬╗ / descuento temporal hasta convergencia.",
        "**Monitor Centinela (borrador):** ticker simult├íneo lineal + inverso, ╬ö% normalizado "
        "(USDT/USD), alerta si supera umbral; orden solo si slippage inverso < beneficio esperado.",
    ]
    if "0.8" in t or "1.2" in t or "1%" in t:
        lineas.append(
            "**Umbrales mencionados (sin cerrar):** aviso ~0.8%, ejecuci├│n ~1.2% ΓÇö validar vs slippage."
        )
    return "\n\n".join(lineas)

PATRON_META_TRIAGE_DESTILADO = re.compile(
    r"(?im)"
    r"(?:^\s*\*{0,2}Notas triage\*{0,2}\s*:.*$"
    r"|^\s*\*{0,2}Notas del pipeline\*{0,2}\s*:.*$"
    r"|^\s*El Monarca sugiere\b.*$)"
)

PROMPT_BYPASS_V4_CARNITA = """Eres un radar de coordenadas. PROHIBIDO reescribir, resumir o extraer texto con tus palabras.
Lee el bloque etiquetado con marcadores [NN] al inicio de cada línea.
Identifica la "carnita" conversacional útil:
- INICIO: primera línea ### [ARQUITECTO · …] (contenido del Monarca).
- FIN: última línea de contenido útil de la IA (incluye ### [IA · …] y ### [IA · TEXTO COMPLETO TURNO] si existen).
EXCLUYE andamiaje S1/S2/S3 y hints de supervisores.

Devuelve SOLO JSON válido, sin markdown fence:
{{"inicio_carnita": N, "fin_carnita": M}}

Los números N y M corresponden a los marcadores [NN] (1-based, fin inclusive).

BLOQUE ETIQUETADO:
{bloque_etiquetado}"""

def _coordenadas_carnita_heuristica(lineas: list[str]) -> tuple[int, int] | None:
    """Fallback Python puro — sin LLM, sin reescritura."""
    inicio: int | None = None
    for i, ln in enumerate(lineas, start=1):
        if re.match(r"^### \[ARQUITECTO ·", ln.strip()):
            inicio = i
            break
    if inicio is None:
        return None
    fin = len(lineas)
    while fin > inicio and not lineas[fin - 1].strip():
        fin -= 1
    return inicio, fin

def _llamar_ollama_bypass_v4(prompt: str) -> str:
    import requests

    from monarca_modelos import modelo_director

    payload = {
        "model": modelo_director(),
        "prompt": prompt,
        "stream": False,
        "keep_alive": "5m",
        "options": {"temperature": 0.0, "num_predict": 96},
    }
    response = requests.post(
        "http://localhost:11434/api/generate",
        json=payload,
        timeout=240,
    )
    response.raise_for_status()
    return str(response.json().get("response") or "").strip()

def _parsear_coordenadas_carnita(raw: str, max_lineas: int) -> tuple[int, int] | None:
    texto = (raw or "").strip()
    if not texto:
        return None
    inicio: int | None = None
    fin: int | None = None
    try:
        import json as _json

        bloque = texto
        fence = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", texto, re.DOTALL | re.I)
        if fence:
            bloque = fence.group(1).strip()
        if not bloque.lstrip().startswith("{"):
            i, j = bloque.find("{"), bloque.rfind("}")
            if i >= 0 and j > i:
                bloque = bloque[i : j + 1]
        data = _json.loads(bloque)
        if isinstance(data, dict):
            if data.get("inicio_carnita") is not None:
                inicio = int(data["inicio_carnita"])
            if data.get("fin_carnita") is not None:
                fin = int(data["fin_carnita"])
    except (ValueError, TypeError, json.JSONDecodeError):
        pass
    if inicio is None:
        m = re.search(r'"inicio_carnita"\s*:\s*(\d+)', texto, re.I)
        if m:
            inicio = int(m.group(1))
    if fin is None:
        m = re.search(r'"fin_carnita"\s*:\s*(\d+)', texto, re.I)
        if m:
            fin = int(m.group(1))
    if inicio is None or fin is None:
        return None
    i0 = max(1, min(inicio, max_lineas))
    i1 = max(i0, min(fin, max_lineas))
    return i0, i1

def destilar_para_brainstorm(cuerpo: str) -> str:
    """
    Resumen compacto para 00_brainstorm*.md — sin revertir al texto crudo del chat.
    """
    from pipeline_conversacion import _directrices_novedosas, detectar_platica_pre_codigo, extraer_directrices_usuario
    from pipeline_purga import purgar_contenido_codice
    t = cuerpo.strip()
    if not t:
        return t
    if detectar_platica_pre_codigo(t):
        partes: list[str] = []
        arbitraje = sintetizar_idea_arbitraje_mercado(t)
        if arbitraje:
            partes.append(arbitraje)
        else:
            sintetizado = sintetizar_diseno_tres_piezas(t)
            if sintetizado:
                partes.append(sintetizado)
        directrices = _directrices_novedosas(extraer_directrices_usuario(t), '\n'.join(partes))
        if directrices:
            partes.append('**Notas del Arquitecto:** ' + '; '.join(directrices[:3]))
        if partes:
            return extirpar_meta_triage_destilado('\n\n'.join(partes).strip())
        return extirpar_meta_triage_destilado(extirpar_monologo_ia_brainstorm(t)[:2500].strip())
    limpio = purgar_contenido_codice(t)
    if limpio.strip():
        return extirpar_meta_triage_destilado(limpio.strip())
    return extirpar_meta_triage_destilado(extirpar_monologo_ia_brainstorm(t)[:2500].strip())


def extirpar_andamiaje_pre_digestor(texto: str, *, para_operativo: bool = False) -> str:
    """
    Quita andamiaje interno S1/S2/S3 del pre-digestor V4.
    Conserva bloques ARQUITECTO / IA con contenido conversacional.

    Con ``para_operativo=True`` no convierte ``### [IA · X]`` a negritas legacy
    (la purga contractual elimina bloques de telemetría por cabecera exacta).
    """
    from pipeline_purga import _PATRON_BLOQUE_SUPERVISOR_S, _PATRON_HINTS_SUPERVISORES
    if not texto or not texto.strip():
        return texto or ''
    t = texto.strip()
    if t.startswith('---'):
        try:
            from pre_digestor import extraer_cuerpo_sin_frontmatter
            _, t = extraer_cuerpo_sin_frontmatter(t)
        except ImportError:
            partes = t.split('---', 2)
            if len(partes) >= 3:
                t = partes[2].strip()
    t = _PATRON_BLOQUE_SUPERVISOR_S.sub('', t)
    t = _PATRON_HINTS_SUPERVISORES.sub('', t)
    if not para_operativo:
        t = re.sub('(?m)^### \\[ARQUITECTO · ([^\\]]+)\\]\\s*\\n', '**Monarca (\\1):** ', t)
        t = re.sub('(?m)^### \\[IA · ([^\\]]+)\\]\\s*\\n', '**IA (\\1):** ', t)
        t = re.sub('(?m)^\\*\\*Monarca:\\*\\* .{0,400}\\n(?=\\*\\*IA|\\*\\*Monarca|\\Z)', '', t)
    else:
        t = _PATRON_BLOQUE_SUPERVISOR_S.sub('', t)
        t = re.sub(r'(?m)^### \[(?:ARQUITECTO|IA) ·[^\]]*\]\s*\n', '', t)
    t = re.sub('\\n{3,}', '\n\n', t).strip()
    return t


def extirpar_meta_triage_destilado(texto: str) -> str:
    """Elimina comentarios meta de triage/IA en salida Track B (compostera)."""
    from pipeline_conversacion import PATRON_SEPARADOR_EXPORT
    if not texto or not texto.strip():
        return texto or ''
    lineas = [ln for ln in texto.splitlines() if not PATRON_META_TRIAGE_DESTILADO.match(ln.strip()) and (not PATRON_SEPARADOR_EXPORT.match(ln.strip()))]
    t = '\n'.join(lineas)
    t = re.sub('\\n{3,}', '\n\n', t).strip()
    return t


def extirpar_monologo_ia_brainstorm(texto: str) -> str:
    """Quita párrafos de brainstorming IA (opiniones, invitaciones, ejemplos hipotéticos)."""
    from pipeline_conversacion import PATRON_DETONADOR_IA, PATRON_MONOLOGO_IA_BRAINSTORM
    if not texto.strip():
        return texto
    parrafos = [p.strip() for p in re.split('\\n\\s*\\n', texto) if p.strip()]
    limpios: list[str] = []
    for p in parrafos:
        if PATRON_MONOLOGO_IA_BRAINSTORM.search(p):
            continue
        if PATRON_DETONADOR_IA.match(p.split('\n', 1)[0].strip()):
            if p.count('?') >= 2:
                continue
        if re.search('twitter|vix|sentimiento de twitter', p, re.I):
            continue
        limpios.append(p)
    return '\n\n'.join(limpios).strip()


def extraer_carnita_bypass_v4(texto: str, *, llamar_ollama: Callable[[str], str] | None=None) -> str:
    """
    Fix 3 — Bypass V4 por coordenadas: LLM solo devuelve índices; Python corta el original.
    Fallback heurístico si el JSON falla. Último recurso: extirpar_andamiaje (legacy).
    """
    from pipeline_conversacion import cortar_lineas_por_coordenadas, lineas_desde_texto_ingesta, numerar_lineas_referencia_espacial
    if not texto or not texto.strip():
        return texto or ''
    t = texto.strip()
    if t.startswith('---'):
        try:
            from pre_digestor import extraer_cuerpo_sin_frontmatter
            _, t = extraer_cuerpo_sin_frontmatter(t)
        except ImportError:
            partes = t.split('---', 2)
            if len(partes) >= 3:
                t = partes[2].strip()
    lineas = lineas_desde_texto_ingesta(t)
    if not lineas:
        return ''
    coords = _coordenadas_carnita_heuristica(lineas)
    if len(lineas) > 6:
        llamada = llamar_ollama or _llamar_ollama_bypass_v4
        try:
            etiquetado = numerar_lineas_referencia_espacial(lineas)
            prompt = PROMPT_BYPASS_V4_CARNITA.format(bloque_etiquetado=etiquetado[:14000])
            raw = llamada(prompt)
            parsed = _parsear_coordenadas_carnita(raw, len(lineas))
            if parsed:
                coords = parsed
        except Exception:
            pass
    if coords:
        inicio, fin = coords
        return cortar_lineas_por_coordenadas(lineas, inicio, fin)
    return extirpar_andamiaje_pre_digestor(texto)


def sintetizar_diseno_tres_piezas(texto: str) -> str | None:
    """Colapsa diseño Puente/Rastreador/Cronómetro a reglas compactas del Códice."""
    t = texto.lower()
    piezas = sum(1 for k in ("puente", "rastreador", "cronómetro", "cronometro") if k in t)
    numerado = len(re.findall(r"(?m)^\s*\d+\.\s+\S", texto))
    if piezas < 2 and numerado < 3:
        return None

    lineas: list[str] = []
    if "puente" in t or ("telegram" in t and "tolerancia a fallos" in t):
        lineas.append(
            "**Puente Telegram:** función aislada que envía texto; fallos de red o API "
            "se absorben en silencio sin detener el bot de trading."
        )
    if "rastreador" in t or ("contador" in t and "fill" in t):
        lineas.append(
            "**Rastreador (`CONTADOR_FILLS`):** contador en memoria +1 por fill válido "
            "(tras confirmar orden propia), conectado en `procesar_fill`."
        )
    if "cronómetro" in t or "cronometro" in t or "60 minutos" in t or "while true" in t:
        if "horas cerradas" in t:
            lineas.append(
                "**Cronómetro (horas cerradas):** reporte consolidado al inicio de cada "
                "hora del reloj (10:00, 11:00…), no bloques de 60 min desde arranque; "
                "tras enviar, contador a cero."
            )
        else:
            lineas.append(
                "**Cronómetro:** en el loop principal, cada 3600 s envía el reporte "
                "con el contador y lo reinicia."
            )
    return "\n\n".join(lineas) if lineas else None
