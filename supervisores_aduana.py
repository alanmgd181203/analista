"""
Tres supervisores de la Aduana Monarca (pre-digestor V4).

S1 · Inyección espacial: Python etiqueta líneas [N]; LLM deduce frontera; Python corta texto original.
S1.5 · Pulido ortográfico: solo voz Monarca; corrige typos/comillas sin cambiar el sentido.
S2 · Clasificador (LLM): perfil de intención en semáforo (verde/amarillo/rojo) solo sobre texto Monarca; radiografía sobre texto IA.
S3 · Etiquetador (LLM): temas preliminares multietiqueta con posibilidad — hint al Analista.
S3.5 · Lexicon vivo: repertorio cronológico de etiquetas (lexicon_ingesta.json).
S4 · Ficha Bibliotecario (LLM): resumen de alta fidelidad para posproducción 32B.

Ninguno enruta ni escribe al Códice. Autoridad final: Analista Principal → Bibliotecario.
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable, TypedDict

import requests

from monarca_io import log_terminal
from monarca_modelos import TIMEOUT_OBRERO, modelo_obrero

PREFIJO_S1 = "[S1-VOCES]"
PREFIJO_S1_5 = "[S1.5-PULIDO]"
PREFIJO_S2 = "[S2-CLASIFICADOR]"
PREFIJO_S3 = "[S3-TEMAS]"
PREFIJO_S4 = "[S4-FICHA]"

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_KEEP_ALIVE = os.environ.get("MONARCA_OLLAMA_KEEP_ALIVE", "30m")


def _modelo_aduana() -> str:
    return modelo_obrero()


def _timeout_aduana() -> int:
    """Respeta MONARCA_TIMEOUT_OBRERO; mínimo 240s para módulos pesados."""
    raw = os.environ.get("MONARCA_TIMEOUT_OBRERO", str(TIMEOUT_OBRERO))
    try:
        return max(240, int(raw))
    except ValueError:
        return max(240, TIMEOUT_OBRERO)


from perfil_posibilidad import CLAVES_PERFIL

INTENCION_BASURA_IRRECONOCIBLE = "basura_irreconocible"
MAPEO_INTENCION_LEGACY = {
    "orden": "orden",
    "especificacion": "especificacion",
    "vision": "vision",
    "pregunta": "orden",
    "idea": "idea",
    "respuesta": "respuesta",
    "confirmacion_negacion": "respuesta",
}


class VocesTurno(TypedDict):
    texto_arquitecto: str
    texto_ia: str


class PerfilIntencion(TypedDict):
    pregunta: str
    idea: str
    respuesta: str
    confirmacion_negacion: str
    orden: str
    especificacion: str
    vision: str


def _perfil_completo_desde_norm(perfil_norm: dict[str, str]) -> PerfilIntencion:
    from perfil_posibilidad import CLAVES_PERFIL

    return {k: perfil_norm[k] for k in CLAVES_PERFIL}  # type: ignore[return-value]


def _perfil_vacio_rojo() -> PerfilIntencion:
    from perfil_posibilidad import CLAVES_PERFIL, POS_ROJO

    return {k: POS_ROJO for k in CLAVES_PERFIL}  # type: ignore[return-value]


class RadiografiaIA(TypedDict, total=False):
    saludo_basura: str
    explicacion_util: str
    pregunta_cierre: str
    peso_saludo: float
    peso_explicacion: float
    peso_pregunta: float


class ClasificacionTurno(TypedDict, total=False):
    perfil_intencion: PerfilIntencion
    intenciones_verdes: list[str]
    requiere_revision_s2: bool
    intencion_dominante: str
    intencion_arquitecto: str
    radiografia_ia: RadiografiaIA
    texto_arquitecto_limpio: str
    codigo_cristalizado: str | None
    referencia_contexto: str | None
    responde_a: str | None


def _log(prefijo: str, msg: str) -> None:
    log_terminal(f"{prefijo} {msg}")


def cargar_temas_conocidos(*, incluir_lexicon: bool = True) -> list[str]:
    try:
        from manual_zonas import listar_etiquetas_maestras

        maestras = listar_etiquetas_maestras()[:80]
    except Exception:
        maestras = ["#General", "#Logica_Tecnica"]
    if not incluir_lexicon:
        return maestras
    try:
        from lexicon_ingesta import etiquetas_para_supervisor

        return etiquetas_para_supervisor(maestras)
    except Exception:
        return maestras


def _extraer_json(raw: str) -> dict[str, Any]:
    texto = (raw or "").strip()
    if not texto:
        raise ValueError("Respuesta vacía del supervisor LLM")
    fence = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", texto, re.DOTALL | re.I)
    candidato = fence.group(1).strip() if fence else texto
    bloques = [candidato]
    if not candidato.lstrip().startswith("{"):
        inicio = candidato.find("{")
        fin = candidato.rfind("}")
        if inicio >= 0 and fin > inicio:
            bloques.append(candidato[inicio : fin + 1])
    ultimo_error: json.JSONDecodeError | None = None
    for bloque in bloques:
        try:
            data = json.loads(bloque)
            if isinstance(data, dict):
                return data
        except json.JSONDecodeError as exc:
            ultimo_error = exc
            continue
    if ultimo_error is not None:
        raise ValueError(
            f"JSON inválido del supervisor LLM ({ultimo_error.msg})"
        ) from ultimo_error
    raise ValueError("Respuesta del supervisor sin objeto JSON")


def _clasificacion_basura_fallback() -> ClasificacionTurno:
    perfil = _perfil_vacio_rojo()
    return {
        "perfil_intencion": perfil,
        "intenciones_verdes": [],
        "requiere_revision_s2": False,
        "intencion_dominante": INTENCION_BASURA_IRRECONOCIBLE,
        "intencion_arquitecto": "idea",
        "radiografia_ia": {},
        "texto_arquitecto_limpio": "",
        "codigo_cristalizado": None,
        "referencia_contexto": None,
        "responde_a": None,
    }


def _llamar_ollama(prompt: str) -> str:
    payload = {
        "model": _modelo_aduana(),
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0, "num_predict": 4096},
    }
    timeout = _timeout_aduana()
    for intento in (1, 2):
        try:
            response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
            response.raise_for_status()
            return str(response.json().get("response") or "").strip()
        except requests.exceptions.Timeout:
            if intento == 2:
                raise
            _log(PREFIJO_S2, f"Timeout Ollama ({timeout}s) — reintento 2/2…")
            time.sleep(3)


def _parse_float_flexible(val: Any) -> float:
    """Convierte números con '%', comas o texto mixto (ej. '70%')."""
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", ".")
    s = re.sub(r"[%\s]", "", s)
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        m = re.search(r"[\d.]+", s)
        return float(m.group(0)) if m else 0.0


def _normalizar_porcentajes(raw: Any, claves: tuple[str, ...]) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {k: 0.0 for k in claves}
    out: dict[str, float] = {}
    for clave in claves:
        out[clave] = max(0.0, min(100.0, _parse_float_flexible(raw.get(clave))))
    total = sum(out.values())
    if total <= 0:
        return {k: 0.0 for k in claves}
    if abs(total - 100.0) > 0.5:
        factor = 100.0 / total
        out = {k: round(v * factor, 1) for k, v in out.items()}
    return out


def _intencion_dominante(perfil: PerfilIntencion) -> str:
    from perfil_posibilidad import dominante_hint

    return dominante_hint(perfil)


def _enriquecer_perfil_clasificacion(clasif: ClasificacionTurno) -> ClasificacionTurno:
    from perfil_posibilidad import (
        intenciones_verdes,
        normalizar_perfil_posibilidad,
        requiere_revision_perfil,
    )

    perfil_raw = clasif.get("perfil_intencion") or {}
    perfil_norm = normalizar_perfil_posibilidad(perfil_raw)
    clasif["perfil_intencion"] = _perfil_completo_desde_norm(perfil_norm)
    clasif["intenciones_verdes"] = intenciones_verdes(perfil_norm)
    clasif["requiere_revision_s2"] = requiere_revision_perfil(perfil_norm)
    return clasif


def _normalizar_temas(raw: Any, temas_conocidos: list[str]) -> list[str]:
    if not isinstance(raw, list):
        return ["#General"]
    conocidos = {t.lower(): t for t in temas_conocidos}
    out: list[str] = []
    for item in raw:
        t = str(item or "").strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = f"#{t.lstrip('#')}"
        canon = conocidos.get(t.lower())
        out.append(canon or t)
    return out[:4] or ["#General"]


# ── S1 · Inyección espacial + deducción semántica ─────────────────────────────

PROMPT_S1_INYECCION_ESPACIAL = """Lee este diálogo etiquetado con marcadores [NN] al inicio de cada línea (ej. [01], [02]).
Tu tarea: encontrar el límite del PRIMER turno — dónde TERMINA el humano (Monarca) y empieza la PRIMERA respuesta de la IA.
Ignora preguntas posteriores del humano más abajo; solo el primer choque de estilos cuenta.

REGLAS:
1. El humano habla al principio: tono informal, directo, a veces sin acentos perfectos.
2. La IA responde después: tono estructurado, formal, listas, entusiasmo ("¡Esa es una jugada!", "¡Qué maravilla!").
3. Un cambio de turno NUNCA ocurre a mitad de una línea. Usa los marcadores [NN] — el humano termina en la línea [NN] antes de la primera línea formal de la IA.
4. Devuelve el número de línea donde TERMINA el humano (no la línea donde empieza la IA).
5. PROHIBIDO reescribir o copiar texto — solo devuelve el número.

Devuelve SOLO JSON válido, sin markdown fence:
{{"linea_corte": X}}

DIÁLOGO ETIQUETADO:
{bloque_etiquetado}"""


def _inyectar_referencias_espaciales(lineas: list[str]) -> str:
    """Paso 2 — Python pinta baldosas [01], [02]… antes de que el LLM lea."""
    from monarca_pipeline import numerar_lineas_referencia_espacial

    return numerar_lineas_referencia_espacial(lineas, ancho=2)


def _enumerar_lineas_modulo(bloque: str) -> tuple[list[str], str]:
    """Sanitiza bloque y devuelve líneas + texto con inyección espacial [N]."""
    from monarca_pipeline import expandir_lineas_frontera_ia, sanitizar_modulo_guillotina

    t = sanitizar_modulo_guillotina(bloque)
    lineas = expandir_lineas_frontera_ia(t.split("\n") if t else [])
    return lineas, _inyectar_referencias_espaciales(lineas)


def _parsear_linea_corte_s1(raw: str, max_lineas: int) -> int | None:
    """Extrae linea_corte del JSON de S1."""
    texto = (raw or "").strip()
    if not texto:
        return None
    try:
        data = _extraer_json(texto)
        val = data.get("linea_corte")
        if val is not None:
            return max(1, min(int(val), max_lineas))
    except (ValueError, TypeError, json.JSONDecodeError):
        pass
    m = re.search(r'"linea_corte"\s*:\s*(\d+)', texto, re.I)
    if m:
        return max(1, min(int(m.group(1)), max_lineas))
    m = re.search(r"\[(\d+)\]", texto)
    if m:
        return max(1, min(int(m.group(1)), max_lineas))
    m = re.search(r"\b(\d+)\b", texto)
    if m:
        return max(1, min(int(m.group(1)), max_lineas))
    return None


def _limpiar_inicio_ia(texto: str) -> str:
    t = (texto or "").lstrip("\n\r \t")
    while True:
        prev = t
        t = re.sub(r"^_{3,}\s*", "", t)
        t = re.sub(r"^[-*]{3,}\s*", "", t)
        t = re.sub(r'^["\']+\s*\?\s*', "", t)
        t = t.lstrip("\n\r \t")
        if t == prev:
            break
    return t.strip()


def _bloque_parece_tener_ia(lineas: list[str]) -> bool:
    from monarca_pipeline import _indice_frontera_respuesta_ia

    return _indice_frontera_respuesta_ia(lineas) is not None


_PATRON_PICO_IA_S1 = re.compile(
    r"(?i)(?:"
    r"aqu[ií]\s+te\s+analizo|"
    r"esa es una jugada|"
    r"paso\s+[a-z0-9]+|"
    r"^#{1,6}\s+\S|"
    r"^\d+\.\s+[A-ZÁÉÍÓÚÑ]"
    r")"
)

_PATRON_MULETILLA_IA_POST_MONARCA = re.compile(
    r"^(?:¡)?(?:"
    r"perfecto|me encanta|excelente|magistral|genial|brillante|maravilloso|"
    r"impresionante|as[ií] es|exactamente|correcto|muy bien|gran idea|"
    r"excelente observaci[oó]n|tienes toda la raz[oó]n|me parece excelente"
    r")[,\.]?\s",
    re.I,
)


def _linea_parece_ia_s1(stripped: str) -> bool:
    """Detonadores IA en líneas posteriores al primer párrafo Monarca."""
    if not stripped:
        return False
    from monarca_pipeline import PATRONES_APERTURA_IA, _linea_es_detonador_ia

    return bool(
        _linea_es_detonador_ia(stripped)
        or PATRONES_APERTURA_IA.match(stripped)
        or _PATRON_PICO_IA_S1.search(stripped)
        or _PATRON_MULETILLA_IA_POST_MONARCA.match(stripped)
    )


def voces_corruptas_ia_en_arquitecto(voces: VocesTurno) -> bool:
    """True si voz IA sigue pegada a texto_arquitecto tras el primer párrafo Monarca."""
    arq = (voces.get("texto_arquitecto") or "").strip()
    if not arq:
        return False
    parrafos = [p.strip() for p in re.split(r"\n\s*\n", arq) if p.strip()]
    if len(parrafos) <= 1:
        lineas = [ln.strip() for ln in arq.split("\n") if ln.strip()]
        if len(lineas) <= 1:
            return False
        return any(_linea_parece_ia_s1(ln) for ln in lineas[1:])
    return any(
        _linea_parece_ia_s1(p.split("\n", 1)[0].strip()) for p in parrafos[1:]
    )


def guard_voces_monarca(voces: VocesTurno) -> VocesTurno:
    """
    Post-S1 Fase 2: mueve muletillas IA tras el primer párrafo Monarca a texto_ia.
    No reescribe — solo re-segmenta voces en memoria.
    """
    arq = (voces.get("texto_arquitecto") or "").strip()
    ia = (voces.get("texto_ia") or "").strip()
    if not arq:
        return voces

    parrafos = re.split(r"\n\s*\n", arq)
    if not parrafos:
        return voces

    monarca_parts: list[str] = []
    extra_ia: list[str] = []
    primer = True

    for bloque in parrafos:
        bloque = bloque.strip()
        if not bloque:
            continue
        primera_linea = bloque.split("\n", 1)[0].strip()
        if primer:
            monarca_parts.append(bloque)
            primer = False
            continue
        if _linea_parece_ia_s1(primera_linea):
            extra_ia.append(bloque)
        else:
            monarca_parts.append(bloque)

    arq_nuevo = "\n\n".join(monarca_parts).strip()
    if extra_ia:
        cola = _limpiar_inicio_ia("\n\n".join(extra_ia))
        ia = _limpiar_inicio_ia(f"{cola}\n{ia}".strip()) if ia else cola

    return {"texto_arquitecto": arq_nuevo, "texto_ia": ia}


def _indice_handbrake_frontera_ia(lineas: list[str]) -> int | None:
    """
    S1 handbrake — evalúa línea a línea; al primer pico claro de voz IA devuelve
    el índice de corte (fin Monarca) e ignora el resto del bloque.
    """
    from monarca_pipeline import (
        PATRONES_APERTURA_IA,
        _indice_frontera_respuesta_ia,
        _linea_es_detonador_ia,
        _puntaje_voz_arquitecto,
        _puntaje_voz_ia,
    )

    umbral_salto = 0.15
    for indice, linea in enumerate(lineas):
        if indice == 0:
            continue
        ln = linea.strip()
        if not ln or re.match(r"^_{3,}$", ln):
            continue
        if _linea_es_detonador_ia(ln) or PATRONES_APERTURA_IA.match(ln):
            return indice
        if _PATRON_PICO_IA_S1.search(ln):
            return indice
        pi = _puntaje_voz_ia(ln)
        pa = _puntaje_voz_arquitecto(ln)
        if pi >= 0.45 and pi > pa + umbral_salto:
            return indice

    idx_heur = _indice_frontera_respuesta_ia(lineas)
    if idx_heur is not None and idx_heur > 0:
        return idx_heur
    return None


def _aplicar_handbrake_s1(lineas: list[str]) -> VocesTurno | None:
    """Corte mecánico temprano cuando la frontera IA es inequívoca."""
    idx = _indice_handbrake_frontera_ia(lineas)
    if idx is None or idx <= 0:
        return None
    voces = _partir_por_indice_linea(lineas, idx)
    if not (voces.get("texto_ia") or "").strip():
        return None
    return voces


def _validar_voces_indice(
    lineas: list[str],
    voces: VocesTurno,
    linea_corte: int,
) -> bool:
    if not lineas:
        return True
    arq = (voces.get("texto_arquitecto") or "").strip()
    ia = (voces.get("texto_ia") or "").strip()
    n = len(lineas)
    chars_total = sum(len(ln) for ln in lineas)

    if _bloque_parece_tener_ia(lineas):
        if linea_corte >= n:
            return False
        if not ia and chars_total > 250:
            return False
        if ia and chars_total > 500 and len(ia) < chars_total * 0.06:
            return False
    elif arq and not ia and chars_total > 250:
        return False
    return True


def _partir_por_indice_linea(lineas: list[str], linea_corte: int) -> VocesTurno:
    """Paso 3 — corte físico sobre texto original (sin etiquetas [N])."""
    if not lineas:
        return {"texto_arquitecto": "", "texto_ia": ""}
    n = len(lineas)
    corte = max(1, min(int(linea_corte), n))
    arq = "\n".join(lineas[:corte]).strip()
    ia = _limpiar_inicio_ia("\n".join(lineas[corte:]))
    return _refinar_voces_s1({"texto_arquitecto": arq, "texto_ia": ia})


def _refinar_voces_s1(voces: VocesTurno) -> VocesTurno:
    """
    Post-corte S1: quita arranques IA pegados a Monarca (misma línea o párrafo siguiente).
    No reescribe — solo mueve texto al bloque IA.
    """
    from monarca_pipeline import (
        PATRON_FRONTERA_IA_INLINE,
        PATRONES_APERTURA_IA,
        _linea_es_detonador_ia,
        expandir_lineas_frontera_ia,
    )

    arq = (voces.get("texto_arquitecto") or "").strip()
    ia = (voces.get("texto_ia") or "").strip()
    if not arq:
        return voces

    lineas = expandir_lineas_frontera_ia(arq.split("\n"))
    extra_ia: list[str] = []
    limpio: list[str] = []

    for i, linea in enumerate(lineas):
        stripped = linea.strip()
        if not stripped:
            if limpio and not extra_ia:
                limpio.append(linea)
            continue
        if i == 0:
            m = PATRON_FRONTERA_IA_INLINE.search(linea)
            if m:
                antes = linea[: m.start(1)].rstrip()
                despues = linea[m.start(1) :].strip()
                if antes:
                    limpio.append(antes)
                if despues:
                    extra_ia.append(despues)
                continue
        if extra_ia or (i > 0 and _linea_parece_ia_s1(stripped)):
            extra_ia.append(stripped)
            continue
        limpio.append(linea)

    arq_nuevo = "\n".join(limpio).strip()
    if extra_ia:
        cola = _limpiar_inicio_ia("\n".join(extra_ia))
        ia = _limpiar_inicio_ia(f"{cola}\n{ia}".strip()) if ia else cola

    return guard_voces_monarca({"texto_arquitecto": arq_nuevo, "texto_ia": ia})


# ── S1.5 · Pulido ortográfico (solo voz Monarca) ─────────────────────────────

PROMPT_S1_5_PULIDO = """Corrige SOLO ortografía, tildes, puntuación y espacios del texto del Arquitecto (Monarca).
PROHIBIDO: cambiar el significado, añadir ideas, quitar condiciones, resumir o reformular el fondo.
PROHIBIDO: tocar bloques de código, variables o identificadores técnicos (CONTADOR_FILLS, BTCUSDT, etc.).
Si no hay errores claros, devuelve el texto tal cual.

Devuelve ÚNICAMENTE el párrafo corregido, sin comillas ni explicación.

TEXTO:
{texto}"""

_PATRON_PARS = re.compile(r"\bpars\b", re.I)


def _pulido_ortografia_mecanico(texto: str) -> str:
    t = (texto or "").strip()
    if not t:
        return t
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    t = _PATRON_PARS.sub("para", t)
    t = re.sub(r"\bUK\s+porcentaje\b", "un porcentaje", t, flags=re.I)
    t = re.sub(r"\bUK\s+%\b", "un %", t, flags=re.I)
    t = re.sub(r"\bUK\s+(\d)", r"un \1", t, flags=re.I)
    t = re.sub(r'(\w)"\s*\?', r"\1?", t)
    t = re.sub(r'\s+"\s*\?', "?", t)
    if t.endswith("?") and not t.startswith("¿"):
        if re.search(r"[a-záéíóúñ]", t, re.I):
            t = "¿" + t.lstrip()
    return t.strip()


def _tokens_significativos(texto: str) -> set[str]:
    stop = frozenset(
        {"que", "como", "para", "con", "los", "las", "una", "eso", "osea", "solo", "tipo"}
    )
    return {
        w.lower()
        for w in re.findall(r"\w{3,}", texto)
        if w.lower() not in stop
    }


def _significado_preservado(original: str, pulido: str) -> bool:
    o = (original or "").strip()
    p = (pulido or "").strip()
    if not p:
        return False
    if o == p:
        return True
    len_o, len_p = len(o), len(p)
    if len_o < 8:
        return abs(len_p - len_o) <= 4
    ratio = len_p / len_o
    if ratio < 0.72 or ratio > 1.35:
        return False
    toks_o = _tokens_significativos(o)
    if not toks_o:
        return True
    toks_p = _tokens_significativos(p)
    return len(toks_o & toks_p) / len(toks_o) >= 0.72


def supervisor_1_5_pulir_arquitecto(
    texto: str,
    *,
    llamar_ollama: Callable[[str], str] | None = None,
) -> str:
    """S1.5 — ortografía y puntuación del Monarca sin alterar el sentido."""
    original = (texto or "").strip()
    if len(original) < 8:
        return original

    base = _pulido_ortografia_mecanico(original)
    llamada = llamar_ollama or _llamar_ollama
    prompt = PROMPT_S1_5_PULIDO.format(texto=base[:6000])
    try:
        raw = llamada(prompt).strip()
    except Exception as exc:
        _log(PREFIJO_S1_5, f"Ollama falló ({exc}) — pulido mecánico.")
        return base

    pulido = raw.strip().strip('"').strip("'")
    pulido = re.sub(r"^```\w*\s*", "", pulido)
    pulido = re.sub(r"\s*```$", "", pulido).strip()
    if not _significado_preservado(base, pulido):
        _log(PREFIJO_S1_5, "LLM alteró el sentido — se conserva pulido mecánico.")
        return base
    if pulido != original:
        _log(PREFIJO_S1_5, f"OK · {len(original)} → {len(pulido)} chars")
    return pulido


def _aplicar_s1_5_a_voces(
    voces: VocesTurno,
    *,
    llamar_ollama: Callable[[str], str] | None = None,
) -> VocesTurno:
    arq = (voces.get("texto_arquitecto") or "").strip()
    if not arq:
        return voces
    pulido = supervisor_1_5_pulir_arquitecto(arq, llamar_ollama=llamar_ollama)
    if pulido == arq:
        return voces
    return {"texto_arquitecto": pulido, "texto_ia": voces.get("texto_ia") or ""}


def _fallback_frontera_heuristica(bloque: str) -> VocesTurno:
    from monarca_pipeline import expandir_lineas_frontera_ia, sanitizar_modulo_guillotina

    t = sanitizar_modulo_guillotina(bloque)
    lineas = expandir_lineas_frontera_ia(t.split("\n") if t else [])
    voces_hb = _aplicar_handbrake_s1(lineas)
    if voces_hb is not None:
        return _refinar_voces_s1(voces_hb)
    from monarca_pipeline import _indice_frontera_respuesta_ia

    idx_ia = _indice_frontera_respuesta_ia(lineas)
    if idx_ia is not None and idx_ia > 0:
        return _partir_por_indice_linea(lineas, idx_ia)
    return {"texto_arquitecto": t.strip(), "texto_ia": ""}


def _llamar_ollama_s1(prompt: str) -> str:
    """S1 — deducción semántica sobre diálogo etiquetado."""
    payload = {
        "model": _modelo_aduana(),
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0, "num_predict": 128},
    }
    timeout = _timeout_aduana()
    response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    return str(response.json().get("response") or "").strip()


def supervisor_1_separar_voces_llm(
    bloque: str,
    *,
    indice: int = 1,
    total: int = 1,
    llamar_ollama: Callable[[str], str] | None = None,
) -> VocesTurno:
    """S1 — inyección espacial Python → linea_corte LLM → split Python → S1.5 pulido Monarca."""

    def _salida(voces: VocesTurno) -> VocesTurno:
        return _aplicar_s1_5_a_voces(voces, llamar_ollama=llamar_ollama)

    from monarca_pipeline import sanitizar_modulo_guillotina

    t = sanitizar_modulo_guillotina(bloque)
    if not t:
        return {"texto_arquitecto": "", "texto_ia": ""}

    lineas, etiquetado = _enumerar_lineas_modulo(t)
    if len(lineas) <= 1 and not _bloque_parece_tener_ia(lineas):
        return _salida({"texto_arquitecto": t, "texto_ia": ""})

    llamada = llamar_ollama or _llamar_ollama_s1
    prompt = PROMPT_S1_INYECCION_ESPACIAL.format(bloque_etiquetado=etiquetado[:14000])
    _log(
        PREFIJO_S1,
        f"Inyección espacial turno {indice}/{total} · {len(lineas)} líneas · "
        f"Ollama ({_modelo_aduana()})",
    )
    raw = llamada(prompt)
    corte = _parsear_linea_corte_s1(raw, len(lineas))
    if corte is None:
        _log(PREFIJO_S1, f"linea_corte inválida «{raw[:80]}» — fallback heurístico")
        return _salida(_fallback_frontera_heuristica(t))

    idx_hb = _indice_handbrake_frontera_ia(lineas)
    if idx_hb is not None and corte > idx_hb:
        _log(
            PREFIJO_S1,
            f"Handbrake · LLM corte={corte} tardío vs frontera={idx_hb} — corrigiendo",
        )
        corte = idx_hb

    voces = _partir_por_indice_linea(lineas, corte)
    if not _validar_voces_indice(lineas, voces, corte):
        _log(PREFIJO_S1, f"Corte línea {corte} sospechoso — fallback heurístico")
        voces_hb = _aplicar_handbrake_s1(lineas)
        if voces_hb is not None:
            return _salida(_refinar_voces_s1(voces_hb))
        return _salida(_refinar_voces_s1(_fallback_frontera_heuristica(t)))

    _log(
        PREFIJO_S1,
        f"Línea corte={corte}/{len(lineas)} · Monarca {len(voces['texto_arquitecto']):,} chars · "
        f"IA {len(voces['texto_ia']):,} chars",
    )
    return _salida(voces)


# Legacy — compat tests
def _partir_por_indice_linea_bloque(bloque: str, linea_corte: int) -> VocesTurno:
    from monarca_pipeline import sanitizar_modulo_guillotina

    t = sanitizar_modulo_guillotina(bloque)
    return _partir_por_indice_linea(t.split("\n") if t else [], linea_corte)


def supervisor_1_separar_voces(
    segmentos: list[tuple[str, str]],
) -> VocesTurno:
    """Legacy: fusiona segmentos pre-partidos (tests / compat). Preferir supervisor_1_separar_voces_llm."""
    arq: list[str] = []
    ia: list[str] = []
    for rol, texto in segmentos:
        t = texto.strip()
        if not t:
            continue
        if rol == "usuario":
            arq.append(t)
        else:
            ia.append(t)
    voces: VocesTurno = {
        "texto_arquitecto": "\n\n".join(arq).strip(),
        "texto_ia": "\n\n".join(ia).strip(),
    }
    _log(
        PREFIJO_S1,
        f"Monarca {len(voces['texto_arquitecto']):,} chars · "
        f"IA {len(voces['texto_ia']):,} chars",
    )
    return voces


def _inferir_perfil_desde_anexo(texto: str) -> PerfilIntencion | None:
    """Fallback heurístico cuando S2 devuelve perfil vacío — solo anexo Monarca."""
    from perfil_posibilidad import POS_AMARILLO, POS_ROJO, POS_VERDE

    t = (texto or "").strip()
    if not t or len(t) < 2:
        return None
    perfil = _perfil_vacio_rojo()
    if len(t) <= 40 and re.match(
        r"^(?:s[ií]|dale|ok|exacto|claro|no|n[oó]pe|perfecto|va)\b",
        t,
        re.I,
    ):
        perfil["confirmacion_negacion"] = POS_VERDE
        perfil["respuesta"] = POS_AMARILLO
        return perfil
    if "?" in t:
        if re.search(r"\by si\b|posibilidad|otra|ser[ií]a|qu[eé] tal", t, re.I):
            perfil["idea"] = POS_VERDE
            perfil["pregunta"] = POS_VERDE
        else:
            perfil["pregunta"] = POS_VERDE
            perfil["idea"] = POS_AMARILLO
        return perfil
    if re.search(r"\by si\b|posibilidad|otra|quisiera|podr[ií]amos", t, re.I):
        perfil["idea"] = POS_VERDE
        perfil["pregunta"] = POS_AMARILLO
        return perfil
    perfil["idea"] = POS_VERDE
    perfil["pregunta"] = POS_AMARILLO
    return perfil


# ── S2 · Clasificador (LLM) ──────────────────────────────────────────────────


def prompt_supervisor_2(*, pregunta_turno_anterior: str = "") -> str:
    ctx = (
        f'Pregunta IA turno anterior: "{pregunta_turno_anterior[:400]}"'
        if pregunta_turno_anterior
        else "Sin pregunta IA previa."
    )
    return f"""Eres el Supervisor 2 (Clasificador) de la Aduana Monarca.
NO enrutas. NO etiquetas temas. NO decides destino.

Recibirás dos bloques SEPARADOS:
- ANEXO MONARCA: solo las palabras del Arquitecto (autoridad 100%).
- TEXTO IA: solo la respuesta de la IA (para radiografía; PROHIBIDO usarlo para perfil_intencion).

Contexto hilo: {ctx}

Devuelve UN objeto JSON:

1. perfil_intencion: objeto con 7 claves — SOLO valores "verde", "amarillo" o "rojo" (posibilidad, NO porcentajes).
   EVALÚA ÚNICAMENTE el ANEXO MONARCA. PROHIBIDO inferir intención desde TEXTO IA.
   - verde = muy probable · amarillo = algo probable (revisar) · rojo = poco probable
   - pregunta: el Monarca pregunta, solicita información o formula duda al sistema
   - idea: exploración, posibilidad, hipótesis, lluvia de ideas
   - respuesta: réplica a una pregunta previa de la IA en el hilo
   - confirmacion_negacion: afirmación/negación breve ("sí dale", "no", "exacto", "ok")
   - orden: indicación cerrada, mandato o decisión sin interrogante abierto ("así será", "usa solo", "nunca")
   - especificacion: parámetros, umbrales, reglas tácticas concretas que el Monarca fija
   - vision: brújula, roadmap, utopía, horizonte futuro ("en el futuro", "documenta como brújula")
   Pueden coexistir dos o más verdes. Los amarillos siempre implican revisión.
   Ejemplo mixto: {{"pregunta":"amarillo","idea":"verde","respuesta":"rojo","confirmacion_negacion":"rojo"}}
   Ejemplo cierre: {{"pregunta":"rojo","idea":"rojo","respuesta":"amarillo","confirmacion_negacion":"verde"}}

2. radiografia_ia: objeto con (EVALÚA ÚNICAMENTE el TEXTO IA):
   - saludo_basura: SOLO paja introductoria/cortesía (texto literal) — bisturí SEMÁNTICO, NO corte físico
   - explicacion_util: cuerpo técnico COMPLETO e intacto de la IA — TODOS los incisos, listas y sub-puntos tácticos; PROHIBIDO resumir a 1-2 oraciones
   - pregunta_cierre: pregunta o sugerencia final de la IA (texto literal)
   - peso_saludo, peso_explicacion, peso_pregunta: números 0–100 que suman ~100
   Las tres cadenas son ETIQUETAS semánticas; explicacion_util debe copiar literalmente todo el cuerpo útil de la voz IA excepto saludo_basura y pregunta_cierre.

3. texto_arquitecto_limpio: copia literal del ANEXO MONARCA (sin código si va en codigo_cristalizado).

4. codigo_cristalizado: código Python/script completo si existe en ANEXO o TEXTO IA; else null.

5. referencia_contexto: cita breve si respuesta/confirmacion responde a la IA; else null.

6. responde_a: "pregunta_anterior" si aplica; else null.

REGLAS:
- perfil_intencion = psicólogo del Monarca solamente.
- radiografia_ia = bisturí del TEXTO IA solamente.
- Extrae texto literal; no inventes.
- Responde ÚNICAMENTE JSON válido, sin markdown fence."""


def parsear_clasificacion(raw: str) -> ClasificacionTurno:
    try:
        data = _extraer_json(raw)
    except (ValueError, json.JSONDecodeError) as exc:
        _log(PREFIJO_S2, f"JSON S2 inválido — fallback basura ({exc})")
        return _clasificacion_basura_fallback()
    perfil_raw = data.get("perfil_intencion")
    if perfil_raw is None and data.get("intencion_arquitecto"):
        from perfil_posibilidad import POS_ROJO, POS_VERDE

        legacy = str(data.get("intencion_arquitecto") or "idea").strip().lower()
        inv_map = {
            "orden": "orden",
            "especificacion": "especificacion",
            "vision": "vision",
            "pregunta": "pregunta",
            "idea": "idea",
            "respuesta": "respuesta",
            "codigo_cristalizado": "especificacion",
        }
        clave = inv_map.get(legacy, "idea")
        perfil_raw = {k: POS_ROJO for k in CLAVES_PERFIL}
        perfil_raw[clave] = POS_VERDE

    from perfil_posibilidad import normalizar_perfil_posibilidad, perfil_todo_rojo

    perfil_norm = normalizar_perfil_posibilidad(perfil_raw, CLAVES_PERFIL)
    if perfil_todo_rojo(perfil_norm):
        hint = str(
            data.get("intencion_dominante")
            or data.get("intencion_arquitecto")
            or ""
        ).strip().lower()
        inv = {
            "orden": "orden",
            "especificacion": "especificacion",
            "vision": "vision",
            "pregunta": "pregunta",
            "idea": "idea",
            "respuesta": "respuesta",
            "confirmacion_negacion": "confirmacion_negacion",
            "codigo_cristalizado": "especificacion",
        }
        clave_hint = inv.get(hint) or (hint if hint in CLAVES_PERFIL else "")
        if clave_hint:
            from perfil_posibilidad import POS_ROJO, POS_VERDE

            perfil_norm = {k: POS_ROJO for k in CLAVES_PERFIL}
            perfil_norm[clave_hint] = POS_VERDE

    perfil = _perfil_completo_desde_norm(perfil_norm)
    if perfil_todo_rojo(perfil):
        dominante = INTENCION_BASURA_IRRECONOCIBLE
    else:
        dominante = _intencion_dominante(perfil)

    radio_raw = data.get("radiografia_ia") or {}
    if not isinstance(radio_raw, dict):
        radio_raw = {}
    pesos = _normalizar_porcentajes(
        {
            "peso_saludo": radio_raw.get("peso_saludo"),
            "peso_explicacion": radio_raw.get("peso_explicacion"),
            "peso_pregunta": radio_raw.get("peso_pregunta"),
        },
        ("peso_saludo", "peso_explicacion", "peso_pregunta"),
    )
    radiografia: RadiografiaIA = {
        "saludo_basura": str(radio_raw.get("saludo_basura") or "").strip(),
        "explicacion_util": str(radio_raw.get("explicacion_util") or "").strip(),
        "pregunta_cierre": str(radio_raw.get("pregunta_cierre") or "").strip(),
        "peso_saludo": pesos["peso_saludo"],
        "peso_explicacion": pesos["peso_explicacion"],
        "peso_pregunta": pesos["peso_pregunta"],
    }

    codigo = str(data.get("codigo_cristalizado") or "").strip()
    if codigo:
        dominante = "codigo_cristalizado"
        intencion_legacy = "codigo_cristalizado"
    elif dominante == INTENCION_BASURA_IRRECONOCIBLE:
        intencion_legacy = "idea"
    else:
        intencion_legacy = MAPEO_INTENCION_LEGACY.get(dominante, "idea")

    ref = data.get("referencia_contexto")
    ra = data.get("responde_a")

    out: ClasificacionTurno = {
        "perfil_intencion": perfil,
        "intencion_dominante": dominante,
        "intencion_arquitecto": intencion_legacy,
        "radiografia_ia": radiografia,
        "texto_arquitecto_limpio": str(
            data.get("texto_arquitecto_limpio") or ""
        ).strip(),
        "codigo_cristalizado": codigo or None,
        "referencia_contexto": str(ref).strip()[:500] if ref else None,
        "responde_a": str(ra).strip()[:120] if ra else None,
    }
    return _enriquecer_perfil_clasificacion(out)


def supervisor_2_clasificar(
    voces: VocesTurno,
    *,
    indice: int = 1,
    total: int = 1,
    pregunta_turno_anterior: str = "",
    llamar_ollama: Callable[[str], str] | None = None,
) -> ClasificacionTurno:
    llamada = llamar_ollama or _llamar_ollama
    anexo = voces["texto_arquitecto"] or ""
    texto_ia = voces["texto_ia"] or ""
    prompt = (
        f"{prompt_supervisor_2(pregunta_turno_anterior=pregunta_turno_anterior)}\n\n"
        f"TURNO {indice}/{total}\n\n"
        f"--- ANEXO MONARCA (SOLO perfil_intencion + texto_arquitecto_limpio) ---\n"
        f"{anexo or '(vacío)'}\n\n"
        f"--- TEXTO IA (SOLO radiografia_ia + codigo_cristalizado) ---\n"
        f"{texto_ia or '(vacío)'}\n--- FIN ---"
    )
    _log(PREFIJO_S2, f"Clasificando turno {indice}/{total} · anexo-only intent · Ollama ({_modelo_aduana()})")
    raw = llamada(prompt)
    clasif = parsear_clasificacion(raw)
    from validacion_codigo import (
        MENSAJE_FORMATO_IRRECONOCIBLE,
        detectar_metadatos_pipeline_reingestados,
    )

    if not clasif.get("texto_arquitecto_limpio"):
        clasif["texto_arquitecto_limpio"] = anexo.strip()

    radio = clasif.get("radiografia_ia") or {}
    if not str(radio.get("explicacion_util") or "").strip() and texto_ia.strip():
        radio = dict(radio)
        radio["explicacion_util"] = texto_ia.strip()
        if not radio.get("peso_explicacion"):
            radio["peso_explicacion"] = 80.0
        clasif["radiografia_ia"] = radio

    texto_voces = f"{anexo}\n{texto_ia}".strip()
    perfil = clasif.get("perfil_intencion") or {}
    from perfil_posibilidad import POS_ROJO, perfil_todo_rojo, resumen_verdes_amarillos

    if detectar_metadatos_pipeline_reingestados(texto_voces):
        clasif["intencion_dominante"] = INTENCION_BASURA_IRRECONOCIBLE
        clasif["intencion_arquitecto"] = "idea"
        clasif["perfil_intencion"] = {k: POS_ROJO for k in CLAVES_PERFIL}
        perfil = clasif["perfil_intencion"]
        _log(
            PREFIJO_S2,
            f"{MENSAJE_FORMATO_IRRECONOCIBLE} Metadatos pipeline re-ingestados — Compostera.",
        )
    elif perfil_todo_rojo(perfil):
        inferido = _inferir_perfil_desde_anexo(anexo)
        if inferido:
            clasif["perfil_intencion"] = inferido
            clasif["intencion_dominante"] = _intencion_dominante(inferido)
            clasif["intencion_arquitecto"] = MAPEO_INTENCION_LEGACY.get(
                clasif["intencion_dominante"], "idea"
            )
            perfil = inferido
            _log(PREFIJO_S2, "Perfil S2 vacío — inferido desde anexo Monarca (heurística)")
        else:
            clasif["intencion_dominante"] = INTENCION_BASURA_IRRECONOCIBLE
            clasif["intencion_arquitecto"] = "idea"
            _log(
                PREFIJO_S2,
                f"{MENSAJE_FORMATO_IRRECONOCIBLE} Perfil S2 sin señal — anexo vacío.",
            )
    clasif = _enriquecer_perfil_clasificacion(clasif)
    perfil = clasif.get("perfil_intencion") or {}
    _log(
        PREFIJO_S2,
        f"Dominante hint={clasif.get('intencion_dominante')} · "
        f"{resumen_verdes_amarillos(perfil)} · "
        f"preg={perfil.get('pregunta')} idea={perfil.get('idea')} "
        f"resp={perfil.get('respuesta')} conf={perfil.get('confirmacion_negacion')}",
    )
    return clasif


# ── S3 · Etiquetador de temas (LLM) ──────────────────────────────────────────


def prompt_supervisor_3(*, temas_conocidos: list[str]) -> str:
    lista = ", ".join(temas_conocidos[:80]) if temas_conocidos else "#General"
    return f"""Eres el Supervisor 3 (Etiquetador de Temas) de la Aduana Monarca.
NO enrutas. NO re-clasificas intenciones. Solo sugieres temas.

GLOSARIO VIVO (S3.5) — etiquetas ya vistas en esta ingest cronológica + manual:
{lista}

REGLA LEXICON:
- Reutiliza etiquetas del glosario cuando el concepto encaje (misma semántica).
- Si el concepto es inédito y no hay etiqueta adecuada, propón UNA nueva con formato #Palabra_Palabra.
- Prefiere reutilizar antes que proliferar sinónimos.

Recibes el paquete ya clasificado (voces + semáforo S2 + radiografía IA).
Devuelve UN objeto JSON:

{{
  "temas_posibilidad": {{
    "#Tema1": "verde",
    "#Tema2": "amarillo"
  }}
}}

Valores: "verde" (tema central del turno), "amarillo" (toca de pasada — revisar), "rojo" (no aplica).
1–4 temas con verde o amarillo. Los rojos pueden omitirse del objeto.

REGLAS:
- Solo hints para el Analista Principal.
- Si mezcla conceptos, multietiqueta con su posibilidad.
- Responde ÚNICAMENTE JSON válido, sin markdown fence."""


def supervisor_3_etiquetar_temas(
    voces: VocesTurno,
    clasificacion: ClasificacionTurno,
    *,
    indice: int = 1,
    total: int = 1,
    temas_conocidos: list[str] | None = None,
    llamar_ollama: Callable[[str], str] | None = None,
) -> tuple[list[str], dict[str, str]]:
    temas_ref = temas_conocidos if temas_conocidos is not None else cargar_temas_conocidos()
    llamada = llamar_ollama or _llamar_ollama
    perfil = clasificacion.get("perfil_intencion") or {}
    radio = clasificacion.get("radiografia_ia") or {}
    from perfil_posibilidad import formatear_perfil_compacto, resumen_verdes_amarillos

    prompt = (
        f"{prompt_supervisor_3(temas_conocidos=temas_ref)}\n\n"
        f"TURNO {indice}/{total}\n\n"
        f"Semáforo Monarca: {formatear_perfil_compacto(perfil)}\n"
        f"{resumen_verdes_amarillos(perfil)}\n"
        f"Dominante hint: {clasificacion.get('intencion_dominante', 'idea')}\n\n"
        f"Monarca: {voces['texto_arquitecto'][:1200]}\n\n"
        f"IA (explicación): {str(radio.get('explicacion_util') or '')[:800]}\n"
        f"IA (cierre): {str(radio.get('pregunta_cierre') or '')[:400]}"
    )
    _log(PREFIJO_S3, f"Etiquetando temas turno {indice}/{total}")
    try:
        data = _extraer_json(llamada(prompt))
    except (ValueError, json.JSONDecodeError) as exc:
        _log(PREFIJO_S3, f"JSON S3 inválido — temas por defecto ({exc})")
        return ["#General"], {"#General": "verde"}
    from perfil_posibilidad import parsear_temas_posibilidad_s3

    temas, pos = parsear_temas_posibilidad_s3(data, temas_ref)
    verdes = [t for t, c in pos.items() if c == "verde"]
    _log(
        PREFIJO_S3,
        f"Temas hint: {', '.join(temas)} · verdes={', '.join(verdes) or '(ninguno)'}",
    )
    try:
        from lexicon_ingesta import registrar_etiquetas_modulo

        nuevas = registrar_etiquetas_modulo(temas, pos, modulo_indice=indice)
        if nuevas:
            _log(PREFIJO_S3, f"S3.5 lexicon · nuevas: {', '.join(nuevas)}")
    except Exception as exc:
        _log(PREFIJO_S3, f"S3.5 lexicon omitido ({exc})")
    return temas, pos


# ── S4 · Ficha Bibliotecario (render de referencia) ───────────────────────────

TIPOS_DOCUMENTO_S4 = frozenset(
    {"regla", "idea", "codigo", "exploracion", "codigo_cristalizado", "pregunta", "vision"}
)


def prompt_supervisor_4() -> str:
    return """Eres el Supervisor 4 (Ficha Bibliotecario) de la Aduana Monarca.
Pre-digestas el módulo para el Bibliotecario 32B (posproducción). NO enrutas.

Redacta una ficha compacta en JSON (5 líneas de contenido útil):

{
  "titulo": "título operativo en 8-12 palabras",
  "etiqueta_primaria": "#Etiqueta_Del_Modulo",
  "tipo_documento": "regla|idea|codigo|exploracion|codigo_cristalizado|pregunta|vision",
  "entidades_clave": ["entidad1", "entidad2", "entidad3"],
  "resumen_bibliotecario": "2-4 frases: qué debe archivar el Bibliotecario y relación madre/hija sugerida"
}

REGLAS:
- etiqueta_primaria debe coincidir con la mejor etiqueta S3 verde.
- entidades_clave: nombres propios, módulos, APIs, estrategias, símbolos (3-6 ítems).
- tipo_documento según intención dominante y presencia de código.
- Responde ÚNICAMENTE JSON válido, sin markdown fence."""


def _ficha_bibliotecario_fallback(
    voces: VocesTurno,
    clasificacion: ClasificacionTurno,
    temas: list[str],
    *,
    temas_posibilidad: dict[str, str] | None = None,
) -> dict[str, Any]:
    pos = dict(temas_posibilidad or {})
    verdes = [t for t in temas if pos.get(t, "verde") == "verde"] or list(temas)
    etiqueta = verdes[0] if verdes else (temas[0] if temas else "#General")
    dominante = str(clasificacion.get("intencion_dominante") or "idea")
    tipo = dominante
    if clasificacion.get("codigo_cristalizado") or dominante == "codigo_cristalizado":
        tipo = "codigo_cristalizado"
    elif dominante == "pregunta":
        tipo = "exploracion"
    arq = (voces.get("texto_arquitecto") or "").strip()
    titulo = arq.split("\n", 1)[0].strip()[:80] if arq else etiqueta.replace("#", "")
    return {
        "titulo": titulo or "Módulo sin título",
        "etiqueta_primaria": etiqueta,
        "tipo_documento": tipo if tipo in TIPOS_DOCUMENTO_S4 else "idea",
        "entidades_clave": [etiqueta.replace("#", "")],
        "resumen_bibliotecario": arq[:400] if arq else "",
        "fuente": "heuristica",
    }


def parsear_ficha_bibliotecario(raw: str) -> dict[str, Any] | None:
    try:
        data = _extraer_json(raw)
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    titulo = str(data.get("titulo") or "").strip()
    etiqueta = str(data.get("etiqueta_primaria") or "").strip()
    if etiqueta and not etiqueta.startswith("#"):
        etiqueta = f"#{etiqueta.lstrip('#')}"
    tipo = str(data.get("tipo_documento") or "idea").lower().strip()
    if tipo not in TIPOS_DOCUMENTO_S4:
        tipo = "idea"
    entidades = data.get("entidades_clave")
    if not isinstance(entidades, list):
        entidades = []
    entidades = [str(e).strip() for e in entidades if str(e).strip()][:8]
    resumen = str(data.get("resumen_bibliotecario") or "").strip()
    if not titulo and not resumen:
        return None
    return {
        "titulo": titulo or "Sin título",
        "etiqueta_primaria": etiqueta or "#General",
        "tipo_documento": tipo,
        "entidades_clave": entidades,
        "resumen_bibliotecario": resumen,
        "fuente": "llm",
    }


def supervisor_4_ficha_bibliotecario(
    voces: VocesTurno,
    clasificacion: ClasificacionTurno,
    temas: list[str],
    *,
    temas_posibilidad: dict[str, str] | None = None,
    indice: int = 1,
    total: int = 1,
    llamar_ollama: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """S4 — ficha de alta fidelidad para el Bibliotecario (post-ingest)."""
    llamada = llamar_ollama or _llamar_ollama
    perfil = clasificacion.get("perfil_intencion") or {}
    radio = clasificacion.get("radiografia_ia") or {}
    pos = dict(temas_posibilidad or {})
    temas_txt = ", ".join(
        f"{t} ({c})" for t, c in pos.items() if c != "rojo"
    ) or ", ".join(temas)

    from perfil_posibilidad import formatear_perfil_compacto, resumen_verdes_amarillos

    prompt = (
        f"{prompt_supervisor_4()}\n\n"
        f"TURNO {indice}/{total}\n\n"
        f"Semáforo Monarca: {formatear_perfil_compacto(perfil)}\n"
        f"{resumen_verdes_amarillos(perfil)}\n"
        f"Dominante hint: {clasificacion.get('intencion_dominante', 'idea')}\n"
        f"Temas S3: {temas_txt}\n\n"
        f"Monarca (completo):\n{voces['texto_arquitecto']}\n\n"
        f"IA explicación:\n{str(radio.get('explicacion_util') or '')}\n"
        f"IA cierre:\n{str(radio.get('pregunta_cierre') or '')}"
    )
    _log(PREFIJO_S4, f"Ficha Bibliotecario · turno {indice}/{total}")
    try:
        raw = llamada(prompt)
        ficha = parsear_ficha_bibliotecario(raw)
        if ficha:
            return ficha
    except (ValueError, json.JSONDecodeError, requests.exceptions.RequestException, OSError) as exc:
        _log(PREFIJO_S4, f"LLM falló — heurística ({exc})")
    return _ficha_bibliotecario_fallback(
        voces, clasificacion, temas, temas_posibilidad=pos
    )


def ensamblar_paquete_turno(
    voces: VocesTurno,
    clasificacion: ClasificacionTurno,
    temas: list[str],
    *,
    temas_posibilidad: dict[str, str] | None = None,
    ficha_bibliotecario: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Paquete unificado para pre_digestor / Analista."""
    radio = dict(clasificacion.get("radiografia_ia") or {})
    pos = dict(temas_posibilidad or {})
    if not pos and temas:
        pos = {t: "verde" for t in temas}
    out: dict[str, Any] = {
        "voces": dict(voces),
        "temas_preliminares": list(temas),
        "temas_posibilidad": pos,
        "perfil_intencion": dict(clasificacion.get("perfil_intencion") or {}),
        "intenciones_verdes": list(clasificacion.get("intenciones_verdes") or []),
        "requiere_revision_s2": bool(clasificacion.get("requiere_revision_s2")),
        "intencion_dominante": clasificacion.get("intencion_dominante") or "idea",
        "intencion_arquitecto": clasificacion.get("intencion_arquitecto") or "idea",
        "radiografia_ia": radio,
        "texto_arquitecto_limpio": clasificacion.get("texto_arquitecto_limpio") or "",
        "referencia_contexto": clasificacion.get("referencia_contexto"),
        "responde_a": clasificacion.get("responde_a"),
        "codigo_cristalizado": clasificacion.get("codigo_cristalizado"),
        "supervisores": (
            "s1_inyeccion_espacial,s1_5_pulido_ortografia,s2_clasificador,"
            "s3_temas,s3_5_lexicon,s4_ficha_bibliotecario"
        ),
    }
    if ficha_bibliotecario:
        out["ficha_bibliotecario"] = dict(ficha_bibliotecario)
    return out
