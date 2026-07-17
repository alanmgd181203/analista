"""
Anti-meta LLM, purificación de manual y purga de contenido del Códice.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

FRAGMENTOS_BLOQUEADOS = frozenset(
    {
        "bloque.md",
        "ruta.md",
    }
)

PATRONES_META_LLM = re.compile(
    r"^(aqu[i├¡] est[a├í]|here is|por favor proporciona|fragmento purificado|"
    r"bloque consolidado|como editor t[e├⌐]cnico|```|sin_cambios)",
    re.IGNORECASE | re.MULTILINE,
)

META_INLINE = re.compile(
    r"fragmento purificado|here is the updated|por favor proporciona|"
    r"bloque consolidado|editor t[e├⌐]cnico especializado",
    re.IGNORECASE,
)

def contiene_meta_llm(texto: str) -> bool:
    if not texto or not texto.strip():
        return True
    if META_INLINE.search(texto):
        return True
    primera = texto.strip().split("\n", 1)[0]
    return bool(PATRONES_META_LLM.search(primera))

def _extirpar_meta_apertura_sync(texto: str) -> str:
    """Quita pre├ímbulos conversacionales que Ollama antepone al Markdown."""
    t = texto.lstrip()
    while True:
        nuevo = _PATRON_META_APERTURA_SYNC.sub("", t, count=1)
        if nuevo == t:
            break
        t = nuevo.lstrip()
    return t

def _normalizar_encabezados_bloque_chroma(texto: str) -> str:
    """Convierte encabezados de metadatos Chroma al formato del manual."""

    def _reemplazo(match: re.Match[str]) -> str:
        etiqueta = match.group(1).strip("`").strip()
        if not etiqueta.startswith("#"):
            etiqueta = f"#{etiqueta.lstrip('#')}"
        return f"#### {etiqueta}"

    return _PATRON_ENCABEZADO_BLOQUE_CHROMA.sub(_reemplazo, texto)

def purificar_contenido_manual(contenido: str) -> str:
    """Limpieza gen├⌐rica de salida del pipeline antes de persistir en manual_v2/."""
    if not contenido or not contenido.strip():
        return contenido
    t = extirpar_artefactos_json_destilador(contenido)
    t = extirpar_frontmatter_pipeline_volcado(t)
    t = desenvolver_blockquote_compostera(t)
    if re.match(r"^```", t.strip()) and t.strip().endswith("```"):
        t = re.sub(r"^```[\w]*\s*\n?", "", t.strip())
        t = re.sub(r"\n?```\s*$", "", t.strip())
    t = _extirpar_meta_apertura_sync(t)
    t = extirpar_meta_autoridad(t)
    t = _extirpar_eco_prompt_sync(t)
    for patron in _PATRONES_META_SYNC_LLM:
        t = re.sub(patron, "", t, flags=re.IGNORECASE)
    t = _normalizar_encabezados_bloque_chroma(t)
    t = re.sub(
        r"(?m)^A continuaci[o├│]n, te presento[^\n]*\n+",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"(?m)^Como Arquitecto de Archivo[^\n]+\n+",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"(?m)^Espero que[^\n]+\n+",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"(?m)^Recuerda que, como Arquitecto[^\n]+\n+",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"(?m)^=== (?:DIRECTRIZ DEL ARQUITECTO|CONTEXTO IA|OVERRIDE)[^\n]*\n+", "", t)
    t = extirpar_meta_autoridad(t)
    t = re.sub(r"(?m)^_{3,}\s*$", "", t)
    t = _amputar_servilismo_final(t)
    t = purgar_contenido_codice(t)
    from manual_zonas import deduplicar_esqueleto_manual

    t = deduplicar_esqueleto_manual("", t)
    while "\n\n\n" in t:
        t = t.replace("\n\n\n", "\n\n")
    return t.strip()

def _bloque_es_solo_preguntas(bloque: str) -> bool:
    lineas = [ln.strip() for ln in bloque.split("\n") if ln.strip()]
    if not lineas:
        return True
    return all(ln.endswith("?") for ln in lineas)

_PATRON_ENV_SECRETO = re.compile(
    r"(?m)^(?:TELEGRAM_|BYBIT_|API_KEY|API_SECRET)[^\n]+\n?",
    re.I,
)

def parsear_json_destilador(respuesta: str) -> dict | None:
    """Parsea respuesta JSON estricta del Destilador."""
    if not respuesta or not respuesta.strip():
        return None
    texto = respuesta.strip()
    if texto.upper() == "SIN_CAMBIOS":
        return {"sin_cambios": True, "texto_purificado": ""}
    # Extraer primer objeto JSON
    inicio = texto.find("{")
    fin = texto.rfind("}")
    if inicio < 0 or fin <= inicio:
        return None
    try:
        data = json.loads(texto[inicio : fin + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return data

PATRONES_ALUCINACION_CHATBOT = re.compile(
    r"\b("
    r"considera implementar|te recomiendo que|te sugiero que|puedes configurar|"
    r"podr[ií]as empezar por|una buena opci[oó]n ser[ií]a|lo ideal es que|"
    r"sistema de alertas basado en condiciones|"
    r"precio de (?:una acci[oó]n|las acciones)|umbra[l]? determinado|"
    r"random\s+forest|scikit[\-\s]?learn|"
    r"acciones?\s+(?:de\s+)?(?:\$|usd\s*)?\d+|"
    r"modelo\s+de\s+machine\s+learning|"
    r"entrenar\s+un\s+modelo\s+predictivo"
    r")\b",
    re.IGNORECASE,
)

PATRONES_ANCLA_CONTENIDO = re.compile(
    r"\b[A-ZÁÉÍÓÚÑ][a-záéíóúñ]+\b|\b\d+\b",
    re.IGNORECASE,
)

PATRON_CONTAMINACION = re.compile(
    r"a continuaci[oó]n, te presento|here is the updated|fragmento purificado|"
    r"por favor proporciona el fragmento|como editor t[eé]cnico especializado|"
    r'"sin_cambios"\s*:|"texto_purificado"\s*:|\{\s*"sin_cambios"',
    re.IGNORECASE,
)

PATRON_REFUSAL_DESTILADOR = re.compile(
    r"(?i)(?:"
    r"no puedo purificar|"
    r"sin recibir el texto a purificar|"
    r"proporciona el fragmento que deseas|"
    r"estoy listo para ayudarte|"
    r"por favor,? proporciona el fragmento"
    r")",
)

_MIN_EXPLICACION_UTIL_COMPOSTERA = 40

_PATRONES_META_SYNC_LLM = (
    r"(?m)^Here is the updated Markdown file:\s*\n+",
    r"(?m)^Here'?s the updated Markdown[^\n]*\n+",
    r"(?m)^No se han agregado ni eliminado[^\n]+\n*",
    r"(?m)^Solo se ha(?:n)? integrado[^\n]+\n*",
    r"(?m)^(?:The )?updated Markdown (?:file|document)[^\n]*\n+",
)

_PATRON_BLOQUE_CODIGO = re.compile(r"```[\w]*\s*\n.*?```", re.DOTALL)

_PATRON_BLOQUE_SUPERVISOR_S = re.compile(
    r"(?ms)^### \[S[123] ·[^\n]*\n.*?(?=^### \[|\Z)",
)

_PATRON_ECO_INSTRUCCION_SYNC = re.compile(
    r"(?m)^[ \t]*[-*][ \t]*(?:"
    r"PROTOCOLO CERO DESTRUCCI[ÓO]N|"
    r"Devuelve SOLO el Markdown|"
    r"Prohibido(?: en la salida)?: saludos|"
    r"Mant[eé]n la jerarqu[ií]a Markdown del fragmento|"
    r"NO resumir agresivamente|"
    r"Elimina redundancia literal|"
    r"NO dupliques secciones id[eé]nticas"
    r")[^\n]*\n?",
    re.IGNORECASE,
)

_PATRON_ECO_PROMPT_SYNC = re.compile(
    r"(?ms)\n\s*\*\*Reglas\*\*\s*\n"
    r"(?P<cuerpo>(?:[ \t]*[-*].+\n?)+)"
    r"(?=\n\s*(?:Espero que|Si necesitas|Aqu[ií] tienes|\Z))",
)

_PATRON_ENCABEZADO_BLOQUE_CHROMA = re.compile(
    r"^#{1,4}\s*Bloque\s+\d+\s*\([A-Z_]+\)\s*·\s*(`?#[\w_]+`?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)

_PATRON_HINTS_SUPERVISORES = re.compile(
    r"(?m)^_Hints de los tres supervisores[^\n]*\n?",
)

_PATRON_LINEA_CODIGO = re.compile(
    r"^\s*(?:"
    r"import |from |def |class |@|if __name__|if .+:|elif |else:|"
    r"[A-Z_][A-Z0-9_]*\s*=|session\s*=|ws\s*=|while True|load_dotenv|"
    r"requests\.(?:post|get)|HTTP\(|WebSocket\(|except\b|callback_ws|"
    r"enviar_telegram|enviar_reporte|loop_principal|pass\b|print\(|return |"
    r"f['\"].*reporte|time\.time\(\)|json=\{"
    r")",
    re.I | re.M,
)

_PATRON_META_APERTURA_SYNC = re.compile(
    r"^(?:"
    r"Aqu[ií] te dejo (?:el )?Markdown completo[^\n]*|"
    r"Here is the updated Markdown file:|"
    r"Here'?s the updated Markdown[^\n]*"
    r")\s*\n+",
    re.IGNORECASE | re.MULTILINE,
)

_PATRON_META_PIPELINE = re.compile(
    r"(?i)(?:^|\b)(?:ante conflicto, conserva solo|principio de autoridad|"
    r"directriz del arquitecto|peso 100%|peso 30%|protocolo cero|"
    r"fragmento purificado|sin reescritura llm|como arquitecto de archivo)\b"
)

_PATRON_SEPARADOR_CODIGO = re.compile(r"^\s*#\s*=+\s*", re.I | re.M)

_PATRON_SERVILISMO_LINEA = re.compile(
    r"^(?:"
    r"Espero que (?:esto|esta|el resultado|la integraci[oó]n)[^\n]*|"
    r"Si necesitas algo m[aá]s[^\n]*|"
    r"¡?No dudes en preguntar[^\n]*|"
    r"Aqu[ií] tienes(?: el| la| tu)?[^\n]*|"
    r"Quedo a tu disposici[oó]n[^\n]*|"
    r"Recuerda que,? como Arquitecto[^\n]*|"
    r"A continuaci[oó]n,? te presento[^\n]*|"
    r"Como Arquitecto de Archivo[^\n]*|"
    r"¡?(?:Saludos|Un saludo)[^\n]*"
    r")\.?\s*$",
    re.IGNORECASE,
)

_PAT_BLOQUE_IA_EXPLICACION = re.compile(
    r"(?ms)^\*\*IA \(EXPLICACION_UTIL[^)]*\):\*\*.*?(?=^\*\*(?:Monarca|IA) |\Z)",
)

_PAT_BLOQUE_IA_EXPLICACION_MD = re.compile(
    r"(?ms)^### \[IA · EXPLICACION_UTIL[^\]]*\]\s*\n.*?(?=^### \[|\Z)",
)

_PAT_BLOQUE_IA_TEXTO_COMPLETO = re.compile(
    r"(?ms)^\*\*IA \(TEXTO COMPLETO[^)]*\):\*\*.*?(?=^\*\*(?:Monarca|IA) |\Z)",
)

_PAT_BLOQUE_IA_TEXTO_COMPLETO_MD = re.compile(
    r"(?ms)^### \[IA · TEXTO COMPLETO[^\]]*\]\s*\n.*?(?=^### \[|\Z)",
)

def _amputar_servilismo_final(texto: str) -> str:
    """Elimina líneas conversacionales de cierre al final del archivo."""
    lineas = texto.rstrip().split("\n")
    while lineas:
        ultima = lineas[-1].strip()
        if not ultima:
            lineas.pop()
            continue
        if _PATRON_SERVILISMO_LINEA.match(ultima):
            lineas.pop()
            continue
        break
    return "\n".join(lineas).strip()

def _bloque_tiene_regla_cerrada(texto: str) -> bool:
    tl = texto.lower()
    return (
        ("reporte horario consolidado" in tl and "contador_fills" in tl)
        or ("contador_fills" in tl and "3600" in tl)
    )

def _cuerpo_bloque_ia_marcado(bloque: str) -> str:
    """Texto útil dentro de un bloque ### [IA · …] o **IA (…):**."""
    t = (bloque or "").strip()
    if not t:
        return ""
    lineas = t.splitlines()
    primera = lineas[0].strip()
    if primera.startswith("### [IA ·"):
        return "\n".join(lineas[1:]).strip()
    m = re.match(r"^\*\*IA \([^)]+\):\*\*\s*(.*)$", primera, re.DOTALL)
    if m:
        cola = m.group(1).strip()
        resto = "\n".join(lineas[1:]).strip()
        if cola and resto:
            return f"{cola}\n{resto}".strip()
        return cola or resto
    return t

def _explicacion_util_sustantiva(texto: str, *, min_chars: int = _MIN_EXPLICACION_UTIL_COMPOSTERA) -> bool:
    for pat in (_PAT_BLOQUE_IA_EXPLICACION, _PAT_BLOQUE_IA_EXPLICACION_MD):
        m = pat.search(texto or "")
        if not m:
            continue
        cuerpo = _cuerpo_bloque_ia_marcado(m.group(0))
        if len(cuerpo.strip()) >= min_chars:
            return True
    return False

def _extirpar_eco_prompt_sync(texto: str) -> str:
    """Quita bloques donde el LLM de sync repitió las instrucciones del prompt."""
    t = texto
    match = _PATRON_ECO_PROMPT_SYNC.search(t)
    if match and (
        "PROTOCOLO CERO" in match.group("cuerpo")
        or "Devuelve SOLO el Markdown" in match.group("cuerpo")
    ):
        t = t[: match.start()] + t[match.end() :]
    t = _PATRON_ECO_INSTRUCCION_SYNC.sub("", t)
    t = re.sub(r"(?m)^\*\*Reglas\*\*\s*\n+", "", t)
    return t

def _linea_es_codigo_o_separador(linea: str) -> bool:
    if not linea.strip():
        return False
    if _PATRON_SEPARADOR_CODIGO.match(linea):
        return True
    if _PATRON_LINEA_CODIGO.match(linea):
        return True
    if linea.startswith("    ") and linea.strip():
        return True
    if re.match(r"^\s*#\s*(?:---|\.\.\.|Iniciar|Lógica de|Otros procesos|Mismas monedas)", linea, re.I):
        return True
    if re.match(r"^\s*}\s*$", linea):
        return True
    if re.match(r"^\s*#\s*\([^)]+\)\s*$", linea):
        return True
    return False

def _tokens_significativos(texto: str) -> set[str]:
    stop = frozenset(
        {
            "bot", "bots", "para", "como", "esta", "este", "solo",
            "debe", "deben", "puede", "puedes", "cuando", "donde", "desde",
        }
    )
    return {
        w.lower()
        for w in re.findall(r"[a-záéíóúñ]{5,}", texto, re.IGNORECASE)
        if w.lower() not in stop
    }

def colapsar_tutorial_telegram(texto: str) -> str:
    """Reduce pasos de setup (@BotFather, .env) y prosa conversacional redundante."""
    t = texto
    t = re.sub(
        r"(?ms)^Es una idea excelente\.[^\n]+(?:\n(?!\n)[^\n]+){0,3}",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"(?ms)^Paso \d+:\s*Configurar Telegram\s*\n(?:\d+\.\s+[^\n]+\n?)+",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"(?ms)^Para implementar esto necesitamos(?: tres cosas)?:\s*\n(?:\d+\.\s+[^\n]+\n?)+",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"(?ms)^(?:He añadido|He agregado)[^\n]*(?:CONTADOR_FILLS|loop principal)[^\n]*\n?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"(?m)^(?:\d+\.\s+)?(?:Un Bot de Telegram|Tu ID de Chat|Un contador en el c[oó]digo)[^\n]*\n?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"(?ms)^(?:TELEGRAM_TOKEN|TELEGRAM_CHAT_ID)=[^\n]+\n?",
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(
        r"(?ms)^¿C[oó]mo funcionar[aá]?\?\s*\n(?:\d+\.\s+[^\n]+\n?)+",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"(?ms)^Si en una hora el mercado est[aá] lateral[^\n]+\n?",
        "",
        t,
        flags=re.I,
    )
    tiene_regla = (
        "reporte horario consolidado" in t.lower()
        or "contador_fills" in t.lower()
        or sintetizar_regla_desde_codigo(t) is not None
    )
    if tiene_regla:
        t = re.sub(
            r"(?ms)^\d+\.\s+Contador Silencioso:[^\n]+\n"
            r"\d+\.\s+Reloj de Arena:[^\n]+\n"
            r"\d+\.\s+El Mensaje:[^\n]+\n?",
            "",
            t,
            flags=re.I,
        )
    t = re.sub(
        r"(?m)^(?:Fragmento de c[oó]digo|Paso \d+: El c[oó]digo)[^\n]*\n+",
        "",
        t,
        flags=re.I,
    )
    return t.strip()

def detectar_alucinacion_destilador(original: str, candidato: str) -> bool:
    """
    Detecta cuando Llama responde como chatbot en lugar de purificar.
    Ej.: inventa 'precio de una acción' cuando el original hablaba de 🚨/💰/📊.
    """
    if not candidato or not original:
        return False
    orig = original.strip()
    cand = candidato.strip()
    if cand == orig:
        return False

    if PATRONES_ALUCINACION_CHATBOT.search(cand):
        if not PATRONES_ALUCINACION_CHATBOT.search(orig):
            return True

    anclas_orig = PATRONES_ANCLA_CONTENIDO.findall(orig)
    if len(anclas_orig) >= 2:
        anclas_cand = PATRONES_ANCLA_CONTENIDO.findall(cand)
        if len(anclas_cand) < max(1, len(anclas_orig) // 2):
            return True

    if "?" in orig[:400]:
        respuesta_generica = re.match(
            r"^(?:Para (?:recibir|implementar|configurar)|"
            r"Considera |Te (?:recomiendo|sugiero)|Puedes (?:configurar|usar)|"
            r"Lo ideal es|Una buena opci[oó]n)",
            cand,
            re.IGNORECASE,
        )
        if respuesta_generica and not respuesta_generica.group(0).lower() in orig.lower():
            return True

    tokens_orig = _tokens_significativos(orig)
    tokens_cand = _tokens_significativos(cand)
    if tokens_orig and tokens_cand:
        solapamiento = len(tokens_orig & tokens_cand) / len(tokens_orig)
        if len(orig) > 400 and solapamiento < 0.12 and len(cand) > 80:
            return True

    return False

def es_contenido_meta_pipeline(texto: str) -> bool:
    """True si el bloque es solo meta del pipeline, no regla operativa."""
    if not texto or not texto.strip():
        return True
    t = extirpar_meta_autoridad(texto).strip()
    if not t:
        return True
    if len(t) < 160 and _PATRON_META_PIPELINE.search(t):
        return True
    lineas = [ln.strip() for ln in t.split("\n") if ln.strip()]
    if len(lineas) <= 2 and all(_PATRON_META_PIPELINE.search(ln) for ln in lineas):
        return True
    return False

def es_jerarquia_notificaciones_telegram(texto: str) -> bool:
    """Detecta el bloque de jerarquía 🚨/💰/📊 + NUNCA (Lote 1), no reporte horario."""
    if not texto or not texto.strip():
        return False
    t = texto.lower()
    emojis = sum(1 for e in ("🚨", "💰", "📊") if e in texto)
    if emojis >= 2:
        return True
    if "nunca debes enviar" in t or "nunca telegram" in t:
        return True
    if ("jerarqu" in t or "regla de oro" in t) and "notific" in t and "telegram" in t:
        return True
    if "alertas críticas" in t or "alertas criticas" in t:
        if "ejecuciones" in t or "fills" in t or "resumen de salud" in t:
            return True
    return False

def es_refusal_destilador(texto: str) -> bool:
    """Detecta cuando el Destilador responde como chatbot pidiendo input, no purificando."""
    t = (texto or "").strip()
    if not t:
        return False
    return bool(PATRON_REFUSAL_DESTILADOR.search(t))

def es_texto_traductor_hibrido_preservado(texto: str) -> bool:
    """Matriz multi-concepto + apéndice ```python — no colapsar ni extirpar."""
    if not texto or not texto.strip():
        return False
    return (
        "### Concepto:" in texto
        or "Código Fuente Original" in texto
        or bool(re.search(r"```(?:python|py)\b", texto, re.I))
    )

def extirpar_artefactos_json_destilador(texto: str) -> str:
    """Elimina prefijos/sufijos JSON del Destilador antes de persistir en .md."""
    if not texto or not texto.strip():
        return texto
    t = texto.strip()
    if t.startswith("{") or '"texto_purificado"' in t or '"sin_cambios"' in t:
        parsed = parsear_json_destilador(t)
        if parsed and parsed.get("texto_purificado"):
            t = str(parsed["texto_purificado"]).strip()
        else:
            t = re.sub(
                r'^\s*\{\s*"sin_cambios"\s*:\s*false\s*,?\s*"texto_purificado"\s*:\s*',
                "",
                t,
                flags=re.IGNORECASE,
            )
            t = re.sub(
                r'^\s*\{\s*"sin_cambios"\s*:\s*false\s*,?\s*',
                "",
                t,
                flags=re.IGNORECASE,
            )
            t = re.sub(
                r'^\s*\{\s*"texto_purificado"\s*:\s*',
                "",
                t,
                flags=re.IGNORECASE,
            )
            t = re.sub(r'"\s*\}\s*$', "", t)
            t = re.sub(r"^\s*[\{\[\"]+\s*", "", t)
    t = re.sub(
        r'\{\s*"sin_cambios"\s*:\s*false\s*,?\s*"texto_purificado"\s*:\s*',
        "",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r'"texto_purificado"\s*:\s*', "", t, flags=re.IGNORECASE)
    t = re.sub(r'\s*\}\s*$', "", t)
    return t.strip()

def extirpar_codigo_crudo(texto: str) -> str:
    """Elimina código sintáctico del texto del Códice (el Traductor lo procesa aparte)."""
    if not texto or not texto.strip():
        return texto
    t = _PATRON_BLOQUE_CODIGO.sub("", texto)
    t = _PATRON_ENV_SECRETO.sub("", t)
    lineas = t.split("\n")
    limpias: list[str] = []
    i = 0
    while i < len(lineas):
        if re.match(r"^(?:Python|python|py)\s*$", lineas[i].strip(), re.I):
            i += 1
            while i < len(lineas) and (
                _linea_es_codigo_o_separador(lineas[i])
                or (not lineas[i].strip() and i + 1 < len(lineas))
            ):
                i += 1
            continue
        if _PATRON_SEPARADOR_CODIGO.match(lineas[i]) or _PATRON_LINEA_CODIGO.match(lineas[i]):
            while i < len(lineas) and (
                _linea_es_codigo_o_separador(lineas[i])
                or (not lineas[i].strip() and i + 1 < len(lineas))
            ):
                i += 1
            continue
        limpias.append(lineas[i])
        i += 1
    t = "\n".join(limpias)
    t = re.sub(r"(?m)^(?:Fragmento de c[oó]digo|Paso \d+: El c[oó]digo)[^\n]*\n+", "", t, flags=re.I)
    t = _PATRON_SEPARADOR_CODIGO.sub("", t)
    while "\n\n\n" in t:
        t = t.replace("\n\n\n", "\n\n")
    return t.strip()

_CLAVES_YAML_PIPELINE = frozenset(
    {
        "origen",
        "pre_etiqueta",
        "perfil_intencion",
        "intencion_dominante",
        "intencion_arquitecto",
        "intenciones_verdes",
        "requiere_revision_s2",
        "supervisores",
        "temas_preliminares",
        "temas_posibilidad",
        "nota_analista",
        "maletin_efimero",
        "atajo_codigo_operativo",
        "fragmentos_ia_podados",
        "masticador_v4",
        "voces",
        "radiografia_ia",
        "modulo_guillotina_idx",
        "turno_global_idx",
    }
)


def _bloque_yaml_es_pipeline(bloque: str) -> bool:
    """True si el bloque parece volcado META_PRE_DIGESTOR / telemetría S1-S4."""
    lineas = [ln.strip() for ln in bloque.splitlines() if ln.strip()]
    if not lineas:
        return False
    claves = 0
    for ln in lineas:
        if ln.startswith("META_PRE_DIGESTOR:"):
            return True
        if ":" in ln and not ln.startswith("#") and not ln.startswith(">"):
            clave = ln.split(":", 1)[0].strip().lower()
            if clave in _CLAVES_YAML_PIPELINE:
                claves += 1
    return claves >= 3


def extirpar_frontmatter_pipeline_volcado(texto: str) -> str:
    """Quita frontmatter YAML completo o suelto del pre-digestor en cuerpo de manual."""
    if not (texto or "").strip():
        return texto or ""
    t = texto
    # Bloques --- ... --- con telemetría pipeline
    for _ in range(8):
        match = re.search(r"(?ms)^---\s*\n(.*?)\n---\s*(?:\n|$)", t)
        if not match:
            break
        if _bloque_yaml_es_pipeline(match.group(1)):
            t = t[: match.start()] + t[match.end() :]
        else:
            break
    # YAML suelto al inicio (sin ---) antes del primer encabezado markdown
    cabecera = re.search(r"(?m)^(?:## |#### |# )", t)
    if cabecera and cabecera.start() > 0:
        prefijo = t[: cabecera.start()]
        if _bloque_yaml_es_pipeline(prefijo):
            t = t[cabecera.start() :]
    return t.strip()


def desenvolver_blockquote_compostera(texto: str) -> str:
    """Aplana sub-reglas ANIDAR guardadas como blockquote en compostera."""
    t = (texto or "").strip()
    if not t.startswith("> **Sub-regla"):
        return t
    lineas: list[str] = []
    for ln in t.splitlines():
        if ln.startswith("> "):
            lineas.append(ln[2:])
        elif ln.startswith(">"):
            lineas.append(ln[1:].lstrip())
        elif ln.strip() == ">":
            continue
        else:
            lineas.append(ln)
    return "\n".join(lineas).strip()


def extirpar_meta_autoridad(texto: str) -> str:
    """Quita bloques de jerarquía Q&A y meta del pipeline (no son reglas del Códice)."""
    t = texto
    t = re.sub(r"(?m)^=== (?:DIRECTRIZ DEL ARQUITECTO|CONTEXTO IA|OVERRIDE)[^\n]*\n+", "", t)
    t = re.sub(r"(?m)^PRINCIPIO DE AUTORIDAD:[^\n]+\n+", "", t)
    t = re.sub(
        r"(?m)^Ante conflicto, conserva solo la versi[oó]n del Arquitecto\.?\s*\n?",
        "",
        t,
        flags=re.I,
    )
    t = re.sub(
        r"(?m)^La DIRECTRIZ manda\.[^\n]+\n+",
        "",
        t,
        flags=re.I,
    )
    return t.strip()

def filtrar_miembros_para_ensamblaje(miembros: list[dict]) -> list[dict]:
    """Evita fusionar salida Traductor cuando el bloque principal ya tiene regla completa."""
    if len(miembros) < 2:
        return miembros
    if not any(tiene_regla_sintetizada_completa(m.get("texto", "")) for m in miembros):
        return miembros
    filtrados = [
        m
        for m in miembros
        if m.get("tipo") != "concepto_codigo"
        and m.get("origen") != "bloque_codigo"
    ]
    if filtrados:
        return filtrados
    for m in miembros:
        if tiene_regla_sintetizada_completa(m.get("texto", "")):
            return [m]
    return miembros[:1]

def filtrar_ruido_conversacion_qa(texto: str) -> str:
    """Elimina solo el cierre conversacional IA al final; no parte por separadores ni párrafos."""
    from pipeline_conversacion import PATRON_CIERRE_CONVERSACIONAL_FINAL
    if not texto or not texto.strip():
        return texto
    return PATRON_CIERRE_CONVERSACIONAL_FINAL.sub('', texto.strip()).strip()


def idea_es_codigo_cristalizado(idea: dict) -> bool:
    """Sello diplomático — paquete Traductor / unidad CODIGO_CRISTALIZADO."""
    return bool(
        idea.get("tipo") == "concepto_codigo"
        or idea.get("atajo_codigo_operativo")
    )


_MARCAS_SINTESIS_VALIDAS = (
    "**Puente Telegram:**",
    "**Rastreador",
    "**Cronómetro",
)

_PAT_IA_CRUDO_TURNO = re.compile(r"(?m)^\*\*IA \(crudo turno\):\*\*[^\n]*")
_PAT_MONARCA_ANDAMIAJE = re.compile(r"(?m)^\*\*Monarca(?:\s*\([^)]*\))?:\*\*[^\n]*")
_PAT_DECISION_ARQUITECTO_JUNK = re.compile(
    r"(?m)^\*\*Decisión del Arquitecto:\*\*\s*(?:\*\*IA \(crudo turno\):\*\*[^\n]*|;\s*)*$"
)
_PAT_META_PRE_DIGESTOR_BLOCK = re.compile(
    r"(?ms)^---\s*\nmeta_pre_digestor:.*?\n---\s*\n?",
    re.IGNORECASE,
)
_PAT_TEXTO_COMPLETO_TURNO = re.compile(
    r"(?ms)^### \[IA · TEXTO COMPLETO TURNO\].*?(?=^### |\Z)",
)
_PAT_S2_S3_REMAINS = re.compile(
    r"(?m)^(?:Dominante hint|Verdes múltiples|Revisar amarillos):.*$"
)


_CABECERAS_CONTRADICCION = (
    "🔴 **Contradicción / Riesgo de impacto**",
    "**Contradicción / Riesgo de impacto**",
    "Contradicción / Riesgo de impacto",
)

MARCA_CONTRADICCION_CODICE = "🔴 **Contradicción / Riesgo de impacto**"

_PAT_CONTRADICCION_RESCATE = re.compile(
    r"(?is)"
    r"(?:🔴|≡ƒö┤)?\s*\*{0,2}\s*"
    r"contradicci.{1,6}n\s*/\s*riesgo de impacto\s*\*{0,2}"
    r"[^\n]*"
)

_PAT_PREGUNTA_CIERRE = re.compile(
    r"(?m)^\*\*IA \(PREGUNTA_CIERRE[^)]*\):\*\*[^\n]*(?:\n|$)",
)

_MIN_CARNITA_CODICE = 280

_UMBRAL_PERDIDA_CARNITA = 0.70

_PAT_FRASE_TERMINADA = re.compile(r'[.?!:;"»\)\]]\s*$')

_PAT_ESTRUCTURA_OPERATIVA = re.compile(
    r"(?m)^(?:\d+\.\s+\S|Paso\s+[A-Z]:|\s*[\*\-]\s+\S)",
)

_CABECERAS_LEGACY_TELEMETRIA = (
    "**IA (crudo turno):**",
    "**Monarca:**",
    "**Decisión del Arquitecto:**",
    "Dominante hint:",
    "Verdes múltiples:",
    "Revisar amarillos:",
)


def _podar_lineas_huerfanas(texto: str) -> str:
    """Quita líneas sueltas de un carácter (p. ej. ``E`` tras truncado)."""
    lineas = [
        ln
        for ln in (texto or "").splitlines()
        if ln.strip() and not re.fullmatch(r"[A-Za-z]", ln.strip())
    ]
    return "\n".join(lineas).strip()


def _restar_por_contrato(texto: str, contrato: list[dict]) -> str:
    """Resta bloques por cabecera exacta registrada en el contrato de ensamblaje."""
    t = texto or ""
    for item in contrato or []:
        if str(item.get("destino") or "") == "manual":
            continue
        cab = str(item.get("cabecera") or "").strip()
        if not cab:
            continue
        if cab.startswith("###"):
            patron = re.escape(cab) + r"\s*\n.*?(?=^### \[|\Z)"
            t = re.sub(patron, "", t, flags=re.MULTILINE | re.DOTALL)
        elif item.get("inline"):
            t = re.sub(re.escape(cab) + r"[^\n]*(?:\n|$)", "", t)
        else:
            t = t.replace(cab, "")
    return t


def _restar_cabeceras_contradiccion(texto: str) -> str:
    """Quita líneas de contradicción sin podar el cuerpo táctico que sigue."""
    t = texto or ""
    t = _PAT_CONTRADICCION_RESCATE.sub("", t)
    for cab in _CABECERAS_CONTRADICCION:
        t = re.sub(
            r"(?m)^[^\n]*" + re.escape(cab) + r"[^\n]*(?:\n|$)",
            "",
            t,
        )
    return t.strip()


def _extraer_bloques_explicacion_util(
    texto: str,
    contrato: list[dict] | None = None,
) -> str:
    """Reserva el cuerpo táctico de EXPLICACION_UTIL antes de purgar cabeceras."""
    destinos = {
        str(item.get("cabecera") or "").strip(): str(item.get("destino") or "")
        for item in (contrato or [])
    }
    partes: list[str] = []
    for pat in (_PAT_BLOQUE_IA_EXPLICACION, _PAT_BLOQUE_IA_EXPLICACION_MD):
        for m in pat.finditer(texto or ""):
            bloque = m.group(0)
            primera = bloque.splitlines()[0].strip() if bloque.splitlines() else ""
            if destinos.get(primera) == "telemetria":
                continue
            cuerpo = _cuerpo_bloque_ia_marcado(bloque)
            if cuerpo.strip():
                partes.append(cuerpo.strip())
    return "\n\n".join(partes).strip()


def _frase_cortada_sin_cerrar(texto: str) -> bool:
    """True si el bloque termina a mitad de prosa (sin puntuación de cierre)."""
    s = (texto or "").strip()
    if len(s) < 40:
        return False
    if _PAT_FRASE_TERMINADA.search(s):
        return False
    ultima = s.splitlines()[-1].strip() if s.splitlines() else s
    return bool(re.search(r"\w$", ultima))


def _limpiar_marcas_andamiaje_inline(texto: str) -> str:
    """Quita marcas **Monarca:** / **IA (...):** sin colapsar el cuerpo táctico."""
    t = texto or ""
    t = re.sub(r"(?m)^\*\*Monarca(?:\s*\([^)]*\))?:\*\*\s*", "", t)
    t = re.sub(r"(?m)^\*\*IA \([^)]+\):\*\*\s*", "", t)
    t = _PAT_PREGUNTA_CIERRE.sub("", t)
    return t.strip()


def _recuperar_carnita_codice(
    texto: str,
    meta: dict | None,
    *,
    original: str = "",
    reserva_explicacion: str = "",
) -> str:
    """
    Salvavidas Códice: si la purga mutiló el bloque, reinyecta voces.texto_ia
    o la reserva de EXPLICACION_UTIL (no aplica al Manual Lite).
    """
    t = (texto or "").strip()
    meta = dict(meta or {})
    origen = (original or texto or "").strip()
    orig_len = len(origen)

    perdida_fuerte = orig_len > 120 and len(t) < orig_len * _UMBRAL_PERDIDA_CARNITA
    cortada = _frase_cortada_sin_cerrar(t)
    muy_corta = orig_len > 0 and len(t) < _MIN_CARNITA_CODICE

    if (
        not perdida_fuerte
        and not cortada
        and not muy_corta
        and _PAT_ESTRUCTURA_OPERATIVA.search(t)
        and len(t) >= _MIN_CARNITA_CODICE
    ):
        return t

    voces = dict(meta.get("voces") or {})
    carnita = str(voces.get("texto_ia") or "").strip()
    if not carnita:
        radio = dict(meta.get("radiografia_ia") or {})
        carnita = str(radio.get("explicacion_util") or "").strip()
    if not carnita:
        carnita = (reserva_explicacion or "").strip()
    if not carnita:
        return t

    carnita = _limpiar_marcas_andamiaje_inline(carnita)
    carnita = _restar_cabeceras_contradiccion(carnita)
    if not carnita:
        return t

    if perdida_fuerte or cortada or muy_corta or len(carnita) > len(t):
        return carnita
    return t


def limpiar_andamiaje_operativo(
    texto: str,
    *,
    meta_pre_digestor: dict | None = None,
) -> str:
    """
    Purga contractual de andamiaje antes del Manual de Ideas.
    Resta cabeceras del ``contrato_andamiaje`` en meta y bloques de contradicción.
    Conserva salida válida de ``sintetizar_diseno_tres_piezas``.
    """
    if not texto or not texto.strip():
        return texto or ""

    from pipeline_bypass import extirpar_andamiaje_pre_digestor, sintetizar_diseno_tres_piezas

    meta = dict(meta_pre_digestor or {})
    contrato = list(meta.get("contrato_andamiaje") or [])
    original = texto.strip()
    reserva_explicacion = _extraer_bloques_explicacion_util(original, contrato)
    sintesis = sintetizar_diseno_tres_piezas(original)

    t = _restar_cabeceras_contradiccion(original)
    t = _restar_por_contrato(t, contrato)
    for cab in _CABECERAS_LEGACY_TELEMETRIA:
        if cab.startswith("**"):
            t = re.sub(re.escape(cab) + r"[^\n]*(?:\n|$)", "", t)
    t = extirpar_andamiaje_pre_digestor(t, para_operativo=True)
    t = _PAT_BLOQUE_IA_EXPLICACION.sub("", t)
    t = _PAT_BLOQUE_IA_EXPLICACION_MD.sub("", t)
    t = _PAT_BLOQUE_IA_TEXTO_COMPLETO.sub("", t)
    t = _PAT_BLOQUE_IA_TEXTO_COMPLETO_MD.sub("", t)
    t = _PAT_IA_CRUDO_TURNO.sub("", t)
    t = _PAT_MONARCA_ANDAMIAJE.sub("", t)
    t = _PAT_DECISION_ARQUITECTO_JUNK.sub("", t)
    t = _PAT_S2_S3_REMAINS.sub("", t)
    t = _PAT_PREGUNTA_CIERRE.sub("", t)
    t = re.sub(r"(?m)^\*\*Decisión del Arquitecto:\*\*\s+;\s+.*$", "", t)
    t = _podar_lineas_huerfanas(t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()

    tiene_sintesis = bool(sintesis) and any(m in t for m in _MARCAS_SINTESIS_VALIDAS)
    if sintesis and not tiene_sintesis:
        if not t or any(
            x in original.lower()
            for x in ("ia (crudo turno)", "### [s1", "explicacion_util", "hints de los tres")
        ):
            t = sintesis
    if t.startswith("**Decisión del Arquitecto:**") and sintesis:
        rest = re.sub(r"^\*\*Decisión del Arquitecto:\*\*\s*", "", t).strip()
        if "**IA (crudo turno):**" in rest or len(rest) < 30:
            t = sintesis

    t = _recuperar_carnita_codice(
        t,
        meta,
        original=original,
        reserva_explicacion=reserva_explicacion,
    )
    return _podar_lineas_huerfanas(t.strip() or (sintesis or "").strip())


def sanitizar_track_a_pre_clasificador(
    texto: str,
    *,
    meta_pre_digestor: dict | None = None,
) -> str:
    """Puente Track A: purga post-carnita bypass, pre-MAP/clasificador (delega en Escriba mecánico)."""
    from prompts.escriba_ensamblador import sanitizar_texto_track_a

    return sanitizar_texto_track_a(texto, meta_pre_digestor=meta_pre_digestor)


def purgar_contenido_codice(texto: str, *, preservar_codigo: bool = False) -> str:
    """Purga código crudo y tutoriales redundantes; sintetiza regla cuando aplica."""
    from pipeline_bypass import extirpar_monologo_ia_brainstorm, sintetizar_diseno_tres_piezas
    from pipeline_conversacion import detectar_platica_pre_codigo, es_contenido_no_ingestible, extraer_directrices_usuario
    if not texto or not texto.strip():
        return texto
    if preservar_codigo or es_texto_traductor_hibrido_preservado(texto):
        t = extirpar_meta_autoridad(texto)
        if es_contenido_meta_pipeline(t):
            return ""
        return t.strip()
    texto = extirpar_meta_autoridad(texto)
    if es_contenido_meta_pipeline(texto):
        return ''
    if detectar_platica_pre_codigo(texto):
        directrices = extraer_directrices_usuario(texto)
        sintetizado = sintetizar_diseno_tres_piezas(texto)
        if sintetizado and directrices:
            return f"{sintetizado}\n\n**Decisión del Arquitecto:** {'; '.join(directrices[:3])}"
        if sintetizado and 'horas cerradas' in texto.lower():
            return sintetizado
        if directrices and len(' '.join(directrices)) < 120:
            return f"**Decisión del Arquitecto:** {'; '.join(directrices[:2])}"
        return ''
    regla = sintetizar_regla_desde_codigo(texto)
    limpio = extirpar_codigo_crudo(texto)
    limpio = extirpar_monologo_ia_brainstorm(limpio) if limpio else limpio
    limpio = colapsar_tutorial_telegram(limpio) if limpio else limpio
    limpio = filtrar_ruido_conversacion_qa(limpio) if limpio else limpio
    sintetizado = sintetizar_diseno_tres_piezas(limpio or texto)
    if sintetizado and len(limpio or '') > len(sintetizado) * 2:
        return sintetizado
    if regla:
        return regla
    if es_contenido_no_ingestible(limpio or texto):
        return ''
    if len(limpio) < len(texto.strip()):
        return limpio or texto
    return texto


def construir_espejo_compostera_minimo(meta_pre: dict) -> str:
    """Track B Fase 2: solo voz Monarca + explicacion_util de la Aduana (sin texto_ia crudo)."""
    meta = dict(meta_pre or {})
    voces = dict(meta.get("voces") or {})
    monarca = str(
        meta.get("texto_arquitecto_limpio") or voces.get("texto_arquitecto") or ""
    ).strip()
    radio = dict(meta.get("radiografia_ia") or {})
    exp = str(radio.get("explicacion_util") or "").strip()
    partes: list[str] = []
    if monarca:
        partes.append(f"**Monarca:** {monarca}")
    if exp:
        partes.append(f"**EXPLICACION_UTIL:** {exp}")
    return "\n\n".join(partes).strip()


def purgar_texto_completo_redundante_compostera(
    texto: str,
    *,
    min_explicacion: int = _MIN_EXPLICACION_UTIL_COMPOSTERA,
) -> str:
    """
    Espejo compostera: si EXPLICACION_UTIL ya tiene sustancia, quita TEXTO COMPLETO TURNO.
    El módulo en cola puede llevar ambos; al persistir en sandbox solo una capa IA.
    """
    if not texto or not texto.strip():
        return texto or ""
    if not _explicacion_util_sustantiva(texto, min_chars=min_explicacion):
        return texto.strip()
    t = texto.strip()
    t = _PAT_BLOQUE_IA_TEXTO_COMPLETO.sub("", t)
    t = _PAT_BLOQUE_IA_TEXTO_COMPLETO_MD.sub("", t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()

def sanitizar_texto_destilado(original: str, candidato: str) -> str:
    """Fallback al original si el destilador alucinó meta, JSON o modo chatbot."""
    if not candidato or not candidato.strip():
        return original
    candidato = extirpar_artefactos_json_destilador(candidato)
    if not candidato:
        return original
    if contiene_meta_llm(candidato):
        return original
    if detectar_alucinacion_destilador(original, candidato):
        return original
    if len(candidato.strip()) < max(20, len(original.strip()) * 0.15):
        return original
    return candidato

def sintetizar_regla_desde_codigo(texto: str) -> str | None:
    """Extrae regla de negocio cuando el original mezclaba código con notificaciones."""
    if es_jerarquia_notificaciones_telegram(texto):
        return None
    t = texto.lower()
    if "contador_fills" in t and (
        "3600" in t
        or "reporte de la hora" in t
        or "reporte horario" in t
        or "ultimo_reporte_hora" in t
    ):
        return (
            "**Reporte horario consolidado (Telegram):** Contador silencioso en memoria "
            "(`CONTADOR_FILLS`) incrementa en cada fill detectado por WebSocket. "
            "Cada 3600 segundos envía `📊 Reporte de la hora: N órdenes activadas`, "
            "reinicia el contador y evita spam de notificaciones por fill individual. "
            "Un conteo de 0 confirma bot activo en mercado lateral."
        )
    reporte_horario = (
        "reporte de la hora" in t
        or "reporte horario" in t
        or "cada hora" in t
        or (re.search(r"\breporte\b", t) and re.search(r"\bhora\b", t))
    )
    if reporte_horario and (
        "contador_fills" in t
        or "ultimo_reporte_hora" in t
        or ("3600" in t and "telegram" in t)
    ):
        return (
            "**Reporte horario consolidado (Telegram):** Contador silencioso en memoria "
            "incrementa en cada fill; cada 3600 s envía resumen `📊 Reporte de la hora: N órdenes activadas` "
            "y reinicia el contador para mitigar spam sin perder pulso de actividad."
        )
    return None

def tiene_regla_sintetizada_completa(texto: str) -> bool:
    """True cuando el texto ya contiene regla operativa consolidada (no hace falta Traductor)."""
    if not texto or not texto.strip():
        return False
    if sintetizar_regla_desde_codigo(texto):
        return True
    t = texto.lower()
    return (
        "reporte horario consolidado" in t
        and "contador_fills" in t
        and ("3600" in t or "60 minutos" in t)
    )
