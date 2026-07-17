"""
Destilador — purificación técnica de fragmentos.
Entrada: str | Salida: str
"""

from __future__ import annotations

import re
from typing import TypedDict

import requests

from monarca_io import log_terminal
from monarca_pipeline import (
    _bloque_es_solo_preguntas,
    contiene_meta_llm,
    detectar_alucinacion_destilador,
    detectar_platica_pre_codigo,
    es_refusal_destilador,
    extirpar_artefactos_json_destilador,
    extirpar_monologo_ia_brainstorm,
    extraer_directrices_usuario,
    filtrar_ruido_conversacion_qa,
    parsear_json_destilador,
    purgar_contenido_codice,
    sanitizar_texto_destilado,
    sintetizar_diseno_tres_piezas,
)
from monarca_pipeline import _PATRON_LINEA_CODIGO  # noqa: SLF001 — purga compartida
from manual_zonas import MANUAL_ZONAS, listar_fragmentos_para_clasificacion

OLLAMA_URL = "http://localhost:11434/api/generate"
from monarca_modelos import modelo_director

OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
SIN_CAMBIOS = "SIN_CAMBIOS"
TIMEOUT = 90
PREFIJO_LOG = "[DESTILADOR]"

PROMPT_DESTILACION_JSON = """Actúa como editor técnico especializado en trading y sistemas automatizados.

TAREA: Purificar el fragmento para el Códice Shadow Army. NO resumir. NO comprimir en 1-2 oraciones.

REGLAS DE PRESERVACIÓN (OBLIGATORIAS):
- Un Códice requiere incisos, contexto y peso de ley — conserva TODAS las explicaciones tácticas.
- Mantén intactas: listas numeradas, viñetas, sub-puntos, variables, umbrales, métricas, prohibiciones (NUNCA/JAMÁS).
- No hay límite superior de tamaño si el texto aporta valor operativo.
- Mantén la estructura exacta: mismos saltos de línea, viñetas, encabezados y orden de ideas.

REGLAS DE PODA (SOLO PAJA CONVERSACIONAL):
- Elimina saludos vacíos ("¡Claro que sí!", "Es una gran idea", "Aquí te dejo").
- Elimina muletillas coloquiales que no aporten regla ni contexto técnico.
- NO elimines párrafos tácticos aunque sean largos.

REGLAS DE ESTILO:
- Corrige gramática y ortografía.
- Estandariza hacia terminología técnica de trading cuando aplique.
- Conserva intactos: nombres propios, bots, variables, métricas, umbrales, comandos y etiquetas.
- Si el autor dice "todavía no código" o planifica funciones, conserva ese tono de diseño.
- CONSERVA el idioma original del fragmento (si está en español, responde en español).
- PROHIBIDO TRADUCIR. REGLA ESTRICTA: MANTÉN EL IDIOMA ORIGINAL (ESPAÑOL SI LA ENTRADA ES ESPAÑOL).
- PROHIBIDO: meta ("aquí está", "fragmento purificado"), pedir más texto, traducir a otro idioma.
- PROHIBIDO ACTuar COMO CHATBOT: si hay preguntas abiertas del Arquitecto, NO las respondas ni inventes respuestas.
- PROHIBIDO inventar reglas, ejemplos, "acciones", "umbrales genéricos" o integraciones que NO estén en el fragmento.
- PROHIBIDO inventar métricas, algoritmos de ML (ej. Random Forest, scikit-learn) o ejemplos financieros genéricos.
- Si el texto no menciona el parámetro exacto para el bot de criptomonedas, escribe "No especificado". NO asumas contexto externo.
- Si hay bloques de código (```python``` o sintaxis import/def/class): NO copies el código. Extrae SOLO la regla algorítmica en prosa Markdown (intención, umbrales, intervalos). Descarta credenciales (.env), tokens y boilerplate.

JERARQUÍA DE AUTORIDAD (OBLIGATORIA):
- El bloque marcado DIRECTRIZ DEL ARQUITECTO tiene peso 100% — es la ley.
- El bloque CONTEXTO IA tiene peso 30% — solo apoyo; NUNCA inventes reglas desde ahí.
- Si hay OVERRIDE o corrección del Arquitecto, invalida suposiciones IA previas.
- Ante conflicto usuario vs IA, gana siempre el Arquitecto. Tú eres taquígrafo, no co-autor.

RESPONDE SOLO JSON VÁLIDO (sin markdown fence):
{{"sin_cambios": true}}
o
{{"sin_cambios": false, "texto_purificado": "..."}}

FRAGMENTO:
{fragmento}"""

PROMPT_DESTILACION = """Actúa como editor técnico especializado en trading y sistemas automatizados.

TAREA: Purificar el fragmento para el Códice. NO resumir. NO comprimir en 1-2 oraciones.

REGLAS DE PRESERVACIÓN:
- Conserva TODAS las explicaciones tácticas, listas, sub-puntos, variables y contexto operativo.
- No hay límite de tamaño si el texto aporta valor al Códice.
- Mantén la estructura exacta: mismos saltos de línea, viñetas, encabezados y orden de ideas.

REGLAS DE PODA:
- Elimina SOLO paja conversacional: saludos vacíos, muletillas ("¡Claro!", "gran idea"), redundancias sin valor técnico.

REGLAS DE ESTILO:
- Corrige gramática y ortografía.
- Estandariza el lenguaje hacia terminología técnica de trading cuando aplique.
- Conserva intactos: nombres propios, bots, variables, métricas, umbrales, comandos y etiquetas.
- PROHIBIDO TRADUCIR. REGLA ESTRICTA: MANTÉN EL IDIOMA ORIGINAL (ESPAÑOL SI LA ENTRADA ES ESPAÑOL).
- PROHIBIDO inventar métricas, algoritmos de ML o ejemplos financieros genéricos.
- Si el texto no menciona el parámetro exacto para el bot de criptomonedas, escribe "No especificado". NO asumas contexto externo.

Si el texto ya es impecable y no requiere ningún cambio, responde EXACTAMENTE en una sola línea:
SIN_CAMBIOS

Si requiere cambios, devuelve SOLO el texto purificado, sin comentarios ni introducciones.

FRAGMENTO:
{fragmento}"""

PROMPT_DESTILACION_LEXICON = """Actúa como editor técnico del Códice Shadow Army.

TAREA: Purificar el fragmento. NO resumir. NO comprimir en 1-2 oraciones.

**LEXIcón DEL DOMINIO (usa SIEMPRE el Término del Dominio):**
{lexicon}

REGLAS DE PRESERVACIÓN:
- Conserva TODAS las explicaciones tácticas, listas, sub-puntos, variables y contexto operativo.
- No hay límite de tamaño si el texto aporta valor al Códice.
- Mantén la estructura exacta: mismos saltos de línea, viñetas, encabezados y orden de ideas.

REGLAS DE PODA:
- Elimina SOLO paja conversacional: saludos vacíos y muletillas sin valor técnico.

REGLAS DE ESTILO:
- Corrige gramática y ortografía.
- Sustituye términos técnicos por su equivalente del Lexicón cuando exista.
- Conserva intactos: métricas numéricas, umbrales, pares de trading y etiquetas #Hash.
- PROHIBIDO TRADUCIR. REGLA ESTRICTA: MANTÉN EL IDIOMA ORIGINAL (ESPAÑOL SI LA ENTRADA ES ESPAÑOL).
- PROHIBIDO inventar métricas, algoritmos de ML o ejemplos financieros genéricos.
- Si el texto no menciona el parámetro exacto, escribe "No especificado". NO asumas contexto externo.

Si el texto ya es impecable y no requiere ningún cambio, responde EXACTAMENTE en una sola línea:
SIN_CAMBIOS

Si requiere cambios, devuelve SOLO el texto purificado, sin comentarios ni introducciones.

FRAGMENTO:
{fragmento}"""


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


def _extraer_texto_purificado_robusto(resultado: str) -> str:
    """Extrae texto_purificado aunque el JSON venga truncado o mal formado."""
    parsed = parsear_json_destilador(resultado)
    if parsed is not None:
        if parsed.get("sin_cambios"):
            return ""
        return (parsed.get("texto_purificado") or "").strip()
    match = re.search(
        r'"texto_purificado"\s*:\s*"(.*?)(?:"\s*[,}]|\Z)',
        resultado,
        re.DOTALL,
    )
    if match:
        return match.group(1).replace("\\n", "\n").replace('\\"', '"').strip()
    if "texto_purificado" in resultado and "sin_cambios" in resultado:
        return ""
    return ""


def _finalizar_destilado(texto: str) -> str:
    from lexicon_dominio import aplicar_lexicon
    from monarca_pipeline import extirpar_andamiaje_pre_digestor

    limpio = extirpar_andamiaje_pre_digestor(_aplicar_purga_codigo(texto))
    return aplicar_lexicon(limpio)


def _aplicar_resultado_destilacion(original: str, resultado: str) -> str:
    """JSON estricto primero; fallback texto plano con anti-meta."""
    if es_refusal_destilador(resultado):
        _log("Escudo Destilador — refusal chatbot detectado; se conserva original.")
        return _finalizar_destilado(original)

    texto_json = _extraer_texto_purificado_robusto(resultado)
    if resultado.strip().upper() == "SIN_CAMBIOS" or (
        texto_json == "" and '"sin_cambios": true' in resultado.lower()
    ):
        _log("Texto ya impecable — sin cambios (JSON).")
        return _finalizar_destilado(original)
    if texto_json:
        if contiene_meta_llm(texto_json) or "DIRECTRIZ DEL ARQUITECTO" in texto_json:
            _log("JSON mezcló bloques de autoridad — se conserva original.")
            return _finalizar_destilado(original)
        texto_json = extirpar_artefactos_json_destilador(texto_json)
        if detectar_alucinacion_destilador(original, texto_json):
            _log("Alucinación chatbot detectada — se conserva original.")
            return _finalizar_destilado(original)
        limpio = sanitizar_texto_destilado(original, texto_json)
        if limpio != original:
            _log("Purificación completada (JSON).")
        else:
            _log("JSON inválido o meta — se conserva original.")
        return _finalizar_destilado(limpio)

    if not resultado:
        _log("Respuesta vacía — se conserva el original.")
        return _finalizar_destilado(original)

    if resultado.strip().upper() == SIN_CAMBIOS:
        _log("Texto ya impecable — sin cambios.")
        return _finalizar_destilado(original)

    if contiene_meta_llm(resultado):
        _log("Meta LLM detectada — se conserva el original.")
        return _finalizar_destilado(original)

    limpio = sanitizar_texto_destilado(original, resultado.strip())
    if detectar_alucinacion_destilador(original, limpio):
        _log("Alucinación chatbot detectada — se conserva original.")
        return _finalizar_destilado(original)
    _log("Purificación completada (texto plano).")
    return _finalizar_destilado(limpio)


def _aplicar_purga_codigo(texto: str) -> str:
    """Convierte bloques de código en reglas conceptuales cuando aplica."""
    original = texto.strip()
    if not original:
        return texto
    limpio = purgar_contenido_codice(original)
    if not limpio.strip() and detectar_platica_pre_codigo(original):
        return ""
    return limpio or original


def _destilar_qa_mecanico(jerarquia: dict, *, fragmento: str = "") -> str | None:
    """Q&A con soporte IA: ensambla sin reescritura LLM (evita modo chatbot)."""
    if not jerarquia.get("hubo_separacion") or not jerarquia.get("soporte_ia"):
        return None
    cuerpo = (fragmento or "").strip()
    soporte_raw = "\n\n".join(jerarquia.get("soporte_ia") or [])
    if detectar_platica_pre_codigo(cuerpo or soporte_raw):
        directrices = extraer_directrices_usuario(cuerpo or soporte_raw)
        if directrices:
            return _aplicar_purga_codigo("\n\n".join(directrices[:4])) or None
        return None
    if fragmento.strip():
        frag = fragmento.strip()
        soporte = soporte_raw
        if soporte and frag not in soporte and len(frag) < len(soporte) * 0.55:
            return _aplicar_purga_codigo(frag) or None
    partes: list[str] = []
    directrices = [
        d
        for d in jerarquia.get("directrices") or []
        if d.strip() and not _bloque_es_solo_preguntas(d)
        and not all(ln.strip().endswith("?") for ln in d.split("\n") if ln.strip())
    ]
    if fragmento.strip() and len(directrices) > 1:
        frag = fragmento.strip()
        relevantes = [
            d for d in directrices
            if d[:160] in frag or frag[:160] in d
        ]
        if relevantes:
            directrices = relevantes[:2]
        else:
            directrices = [min(directrices, key=lambda d: abs(len(d) - len(frag)))]
    if directrices:
        partes.append("\n\n".join(directrices))
    soporte_limpio = extirpar_monologo_ia_brainstorm(soporte_raw)
    sintetizado = sintetizar_diseno_tres_piezas(soporte_limpio or soporte_raw)
    if sintetizado:
        partes.append(sintetizado)
    elif soporte_limpio:
        partes.append(_aplicar_purga_codigo(soporte_limpio) or "")
    if jerarquia.get("correcciones"):
        partes.append("\n\n".join(jerarquia["correcciones"]))
    texto = filtrar_ruido_conversacion_qa(
        "\n\n".join(p.strip() for p in partes if p and p.strip())
    )
    texto = _aplicar_purga_codigo(texto or "")
    return texto or None


def _construir_entrada_destilador(texto: str, jerarquia: dict | None) -> tuple[str, str]:
    """Retorna (entrada_prompt, original_comparacion)."""
    base = _aplicar_purga_codigo(texto)
    if jerarquia and jerarquia.get("hubo_separacion"):
        ref = jerarquia.get("texto_destilacion") or base
        return ref, base
    return base, base


def procesar(texto: str, *, jerarquia: dict | None = None) -> str:
    """
    Purifica un fragmento de texto.

    Args:
        texto: Fragmento de entrada.

    Returns:
        Texto destilado (string). Si falla o ya es impecable, retorna el original.
    """
    if not texto or not texto.strip():
        _log("Entrada vacía — sin cambios.")
        return texto

    from lexicon_dominio import aplicar_lexicon, formatear_vocabulario_prompt, lexicon_activo
    from monarca_pipeline import extirpar_andamiaje_pre_digestor

    texto = extirpar_andamiaje_pre_digestor(aplicar_lexicon(texto))
    texto = _aplicar_purga_codigo(texto)
    entrada_prompt, original_ref = _construir_entrada_destilador(texto, jerarquia)
    if jerarquia and jerarquia.get("hubo_separacion"):
        mecanico = _destilar_qa_mecanico(jerarquia, fragmento=texto)
        if mecanico:
            _log(
                f"Q&A autoridad · {len(jerarquia.get('directrices', []))} directriz(es) + "
                f"{len(jerarquia.get('soporte_ia', []))} soporte IA — sin reescritura LLM."
            )
            return _finalizar_destilado(mecanico)
        _log(
            f"Jerarquía Arquitecto: {len(jerarquia.get('directrices', []))} directriz(es), "
            f"{len(jerarquia.get('soporte_ia', []))} soporte IA"
            + (" · override" if jerarquia.get("hubo_correccion") else "")
        )
    if lexicon_activo():
        _log("Lexicón aplicado (entrada)...")
    _log("Limpiando grasa (JSON estricto)...")
    try:
        if lexicon_activo():
            prompt = PROMPT_DESTILACION_LEXICON.format(
                fragmento=entrada_prompt,
                lexicon=formatear_vocabulario_prompt(),
            )
        else:
            prompt = PROMPT_DESTILACION_JSON.format(fragmento=entrada_prompt)
        resultado = _llamar_ollama(prompt)
        return _aplicar_resultado_destilacion(original_ref, resultado)

    except requests.exceptions.RequestException as exc:
        _log(f"Error de red ({exc}) — se conserva el original.")
        return _finalizar_destilado(texto)
    except (KeyError, ValueError) as exc:
        _log(f"Respuesta inválida ({exc}) — se conserva el original.")
        return _finalizar_destilado(texto)


PROMPT_TRADUCCION_CODIGO = """Actúa como un **Arquitecto de Sistemas Senior** y **Estandarizador del Códice** Shadow Army.

TAREA: Extrae la lógica del código y destílala en un protocolo operativo estandarizado. NO interpretes libremente: normaliza terminología.

**RESTRICCIONES ABSOLUTAS:**
- **Prohibido:** Mostrar, citar, corregir o guardar código.
- **Prohibido:** Referencias a rutas de scripts o archivos de código fuente.
- **Prohibido:** Relleno, saludos o explicaciones meta.

**FORMATO DE SALIDA (Markdown estricto — exactamente cinco bloques):**

**Objetivo:** [¿Qué problema resuelve esta lógica?]
**Dependencias:** [Datos, APIs, estados o módulos necesarios]
**Impacto Operativo:** [Efecto en trading, bots, cuenta o arquitectura]
**Protocolo de Gestión:** [Acción concreta del sistema u operador]
**Categoría sugerida:** [UN solo archivo .md de la lista inferior]

{lexicon_bloque}

Si el CONTEXTO menciona bot, estrategia, exchange o par, ancla Objetivo e Impacto Operativo a esa realidad.

**FRAGMENTOS DISPONIBLES (elige UNO para Categoría sugerida):**
{catalogo_fragmentos}

**CONTEXTO:** {contexto}
**LENGUAJE:** {lenguaje}
**CÓDIGO (Inferencia — NO copiar):** {preview}"""

UMBRAL_MULTI_CONCEPTO = 1000

PROMPT_TRADUCCION_CODIGO_LARGO = """Actúa como un **Arquitecto de Sistemas Senior** y **Estandarizador del Códice** Shadow Army.

TAREA: El script supera {total_lineas} líneas. Extrae una **MATRIZ DE CONCEPTOS** (2 a 5 bloques) agrupando estrictamente por **DOMINIOS DE NEGOCIO OPERATIVO** del bot — lo que un Arquitecto reconoce al leer el manual, NO lo que un intérprete Python ve en imports.

**CRITERIO DE AGRUPACIÓN (OBLIGATORIO):**
- Agrupa por subsistemas operativos: Grid/niveles/órdenes, WebSocket/callbacks/fills, Telegram/notificaciones, monitoreo/reportes horarios, gestión de riesgo/estado, etc.
- **Prohibido** titular conceptos por capas técnicas o librerías: "Imports", "Time", "Datetime", "Collections", "Deque", "Configuración", "Dependencias externas", "Módulos Python".
- Ejemplos válidos de títulos: `### Concepto: Lógica del Grid`, `### Concepto: WebSockets y Fills`, `### Concepto: Alertas Telegram`.
- Cada concepto debe describir QUÉ hace el bot en ese dominio (órdenes, fills, alertas), no QUÉ módulo importa.

**RESTRICCIONES ABSOLUTAS:**
- **Prohibido:** Mostrar, citar, corregir o guardar código.
- **Prohibido:** Referencias a rutas de scripts o archivos de código fuente.
- **Prohibido:** Un solo párrafo genérico — DEBES cubrir al menos 2 dominios de negocio distintos del script.
- **Prohibido:** Relleno, saludos o explicaciones meta.

**FORMATO DE SALIDA (Markdown estricto):**

Repite este bloque por cada dominio detectado (mínimo 2, máximo 5):

### Concepto: [Dominio de negocio operativo — ej. Lógica del Grid]
**Objetivo:** [¿Qué problema resuelve?]
**Dependencias:** [Datos, APIs, estados o módulos necesarios]
**Impacto Operativo:** [Efecto en trading, bots, cuenta o arquitectura]
**Protocolo de Gestión:** [Acción concreta del sistema u operador]

Al final, una sola línea:
**Categoría sugerida:** `04_logica_tecnica.md`

{lexicon_bloque}

Si el CONTEXTO menciona bot, estrategia, exchange o par, ancla cada concepto a esa realidad.

**CONTEXTO:** {contexto}
**LENGUAJE:** {lenguaje}
**CÓDIGO (Inferencia — NO copiar — {total_lineas} líneas):** {preview}"""


class ResultadoTraduccion(TypedDict):
    texto: str
    categoria_sugerida: str | None


CATEGORIA_RE = re.compile(
    r"\*\*Categor[ií]a sugerida:\*\*\s*`?([^\n`*]+)`?",
    re.IGNORECASE,
)
CONCEPTO_BLOQUE_RE = re.compile(
    r"(?im)^###\s*Concepto:\s*(.+?)\s*\n(.*?)(?=^###\s*Concepto:|\*\*Categor[ií]a sugerida|\Z)",
    re.DOTALL,
)


def _bloque_vocabulario_codigo() -> str:
    from lexicon_dominio import formatear_vocabulario_prompt, lexicon_activo, listar_mapeos

    if lexicon_activo():
        vocab = formatear_vocabulario_prompt()
        if vocab:
            return f"**VOCABULARIO DEL LEXICÓN (OBLIGATORIO):**\n{vocab}"
        return ""
    mapeos = listar_mapeos()
    if not mapeos:
        return ""
    lineas = [f"- `{a}` → `{b}`" for a, b in mapeos[:30]]
    return "**LEXICÓN APRENDIDO (usar solo estos términos si aparecen):**\n" + "\n".join(lineas)


def traducir_codigo_a_concepto(
    contexto: str,
    codigo: str,
    lenguaje: str = "text",
) -> ResultadoTraduccion:
    """
    Estandariza código en protocolo operativo (+ matriz multi-concepto si >1k chars).
    El código original se adjunta en capa Traductor; aquí solo destila semántica.
    """
    from lexicon_dominio import aplicar_lexicon

    contexto_limpio = aplicar_lexicon((contexto or "").strip())
    lineas_codigo = codigo.splitlines()
    preview = "\n".join(lineas_codigo[:40])
    if len(lineas_codigo) > 40:
        preview += f"\n# ... ({len(lineas_codigo) - 40} línea(s) más en el script)"

    if not codigo.strip():
        _log("Bloque de código vacío — sin traducción.")
        return {
            "texto": (
                "**Objetivo:** Bloque de código vacío.\n"
                "**Dependencias:** N/A\n"
                "**Impacto Operativo:** Ninguno.\n"
                "**Protocolo de Gestión:** Omitir — sin lógica que evaluar."
            ),
            "categoria_sugerida": "04_logica_tecnica.md",
        }

    es_largo = len(codigo.strip()) >= UMBRAL_MULTI_CONCEPTO
    _log(
        "Estandarizando código → "
        + ("matriz multi-concepto…" if es_largo else "protocolo operativo…")
    )
    try:
        if es_largo:
            prompt = PROMPT_TRADUCCION_CODIGO_LARGO.format(
                total_lineas=len(lineas_codigo),
                lexicon_bloque=_bloque_vocabulario_codigo(),
                contexto=contexto_limpio or "(sin contexto previo)",
                lenguaje=lenguaje or "text",
                preview=preview,
            )
        else:
            prompt = PROMPT_TRADUCCION_CODIGO.format(
                catalogo_fragmentos=listar_fragmentos_para_clasificacion(),
                lexicon_bloque=_bloque_vocabulario_codigo(),
                contexto=contexto_limpio or "(sin contexto previo)",
                lenguaje=lenguaje or "text",
                preview=preview,
            )
        resultado = _llamar_ollama(prompt)
        if resultado.strip() and ("Objetivo" in resultado or "Concepto:" in resultado):
            _log("Estandarización completada.")
            parsed = _parsear_traduccion(resultado.strip(), es_largo=es_largo)
            parsed["texto"] = aplicar_lexicon(parsed["texto"])
            parsed["categoria_sugerida"] = "04_logica_tecnica.md"
            return parsed
    except requests.exceptions.RequestException as exc:
        _log(f"Error de red al traducir ({exc}) — fallback heurístico.")

    texto_fallback = (
        _conceptos_heuristicos_multi(codigo, lenguaje, contexto_limpio)
        if es_largo
        else _concepto_heuristico(codigo, lenguaje, contexto_limpio)
    )
    return {
        "texto": aplicar_lexicon(texto_fallback),
        "categoria_sugerida": "04_logica_tecnica.md",
    }


def _parsear_traduccion(respuesta: str, *, es_largo: bool = False) -> ResultadoTraduccion:
    normalizado = _normalizar_concepto(respuesta)
    categoria = _extraer_categoria(normalizado) or "04_logica_tecnica.md"
    bloques = CONCEPTO_BLOQUE_RE.findall(normalizado)
    if bloques:
        partes: list[str] = []
        for titulo, cuerpo in bloques:
            c = cuerpo.strip()
            if not c:
                continue
            partes.append(f"### Concepto: {titulo.strip()}\n{c}")
        if partes:
            cuerpo = "\n\n".join(partes)
            return {"texto": cuerpo, "categoria_sugerida": "04_logica_tecnica.md"}
    cuerpo = CATEGORIA_RE.sub("", normalizado).strip()
    return {"texto": cuerpo, "categoria_sugerida": categoria}


def _extraer_categoria(texto: str) -> str | None:
    match = CATEGORIA_RE.search(texto)
    if not match:
        return None
    candidato = match.group(1).strip().replace("\\", "/")
    if not candidato.endswith(".md"):
        candidato = f"{candidato}.md"
    if candidato in MANUAL_ZONAS:
        return candidato
    for archivo in MANUAL_ZONAS:
        if archivo.endswith(candidato) or candidato in archivo:
            return archivo
    return None


def _inferir_categoria_heuristica(contexto: str, codigo: str) -> str:
    """Código operativo → siempre Lógica Técnica (enrutamiento autoritario)."""
    return "04_logica_tecnica.md"


_DOMINIOS_NEGOCIO_RE: list[tuple[str, re.Pattern[str]]] = [
    ("Lógica del Grid", re.compile(r"grid|nivel|rango|place_order|BASE_ORDER|moneda", re.I)),
    (
        "WebSockets y Fills",
        re.compile(r"websocket|callback|execution|subscribe|fill|order\.|ws\.", re.I),
    ),
    ("Alertas Telegram", re.compile(r"telegram|send_message|notif|reporte.*hora|chat_id", re.I)),
    (
        "Monitoreo y Bucles",
        re.compile(r"while\s+True|time\.sleep|monitore|bucle|intervalo|3600", re.I),
    ),
    (
        "Gestión de Órdenes",
        re.compile(r"cancel|amend|order_id|qty|side|position", re.I),
    ),
]


def _inferir_dominio_negocio_linea(linea: str) -> str | None:
    for titulo, patron in _DOMINIOS_NEGOCIO_RE:
        if patron.search(linea):
            return titulo
    return None


def _segmentar_codigo_para_conceptos(codigo: str) -> list[tuple[str, str]]:
    """Agrupa el script por dominios de negocio para fallback multi-concepto."""
    buckets: dict[str, list[str]] = {}
    orden: list[str] = []
    for ln in codigo.splitlines():
        dominio = _inferir_dominio_negocio_linea(ln) or "Núcleo operativo"
        if dominio not in buckets:
            buckets[dominio] = []
            orden.append(dominio)
        buckets[dominio].append(ln)

    out: list[tuple[str, str]] = []
    for titulo in orden:
        chunk = "\n".join(buckets[titulo]).strip()
        if len(chunk) >= 40:
            out.append((titulo, chunk))

    if len(out) >= 2:
        return out[:5]

    lineas = codigo.splitlines()
    secciones: list[tuple[str, list[str]]] = []
    titulo_actual = "Núcleo operativo"
    buffer: list[str] = []

    def _flush() -> None:
        nonlocal buffer, titulo_actual
        chunk = "\n".join(buffer).strip()
        if chunk:
            secciones.append((titulo_actual, chunk.splitlines()))
        buffer = []

    for ln in lineas:
        st = ln.strip()
        if re.match(r"^#\s+[A-ZÁÉÍÓÚ]", st) and len(st) < 80:
            _flush()
            titulo_actual = st.lstrip("#").strip()[:48] or titulo_actual
            continue
        if st.startswith("def ") and len(buffer) > 12:
            _flush()
            titulo_actual = st[4:].split("(")[0].strip() or "Función"
        buffer.append(ln)

    _flush()
    if len(secciones) <= 1:
        return [("Script completo", codigo.strip())]

    fallback: list[tuple[str, str]] = []
    for titulo, chunk_lines in secciones:
        chunk = "\n".join(chunk_lines).strip()
        if len(chunk) >= 80:
            fallback.append((titulo, chunk))
    return fallback or [("Script completo", codigo.strip())]


def _concepto_heuristico_para_chunk(
    chunk: str,
    lenguaje: str,
    titulo: str,
) -> str:
    lineas = [l for l in chunk.splitlines() if l.strip() and not l.strip().startswith("#")]
    accion = lineas[0][:100] if lineas else titulo[:80]
    return (
        f"**Objetivo:** Subsistema `{titulo}` — {accion}.\n"
        f"**Dependencias:** Módulos y APIs referenciados en este fragmento.\n"
        f"**Impacto Operativo:** Afecta el comportamiento operativo del bot en `{titulo}`.\n"
        f"**Protocolo de Gestión:** Validar precondiciones; registrar desviaciones en el Códice."
    )


def _conceptos_heuristicos_multi(codigo: str, lenguaje: str, contexto: str) -> str:
    partes: list[str] = []
    for titulo, chunk in _segmentar_codigo_para_conceptos(codigo)[:5]:
        partes.append(
            f"### Concepto: {titulo}\n"
            f"{_concepto_heuristico_para_chunk(chunk, lenguaje, titulo)}"
        )
    return "\n\n".join(partes)


def _normalizar_concepto(texto: str) -> str:
    """Valida las cuatro secciones del protocolo operativo."""
    requeridas = ("Objetivo", "Dependencias", "Impacto Operativo", "Protocolo de Gestión")
    if all(k in texto for k in requeridas):
        return texto
    if "Impacto:" in texto and "Impacto Operativo" not in texto:
        return texto.replace("**Impacto:**", "**Impacto Operativo:**", 1)
    return texto


def _concepto_heuristico(codigo: str, lenguaje: str, contexto: str) -> str:
    lineas = [l for l in codigo.splitlines() if l.strip() and not l.strip().startswith("#")]
    accion = lineas[0][:100] if lineas else "operación técnica"
    ctx = contexto[:120] if contexto else "sin contexto adicional"
    return (
        f"**Objetivo:** Implementa lógica `{lenguaje}` relacionada con: {accion}.\n"
        f"**Dependencias:** Inferidas del contexto: {ctx}.\n"
        f"**Impacto Operativo:** Modifica el comportamiento operativo del bot o sistema descrito.\n"
        f"**Protocolo de Gestión:** Validar condiciones previas antes de activar; "
        f"monitorear resultado y registrar desviaciones en el Códice."
    )
