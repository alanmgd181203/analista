"""
Segmentación conversacional, voz Arquitecto/IA y jerarquía de autoridad.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

PATRON_MARCA_USUARIO = re.compile(
    r"^\s*(?:\[USUARIO\]|\[ARQUITECTO\]|Usuario:|User:|Yo:|Arquitecto:)\s*",
    re.IGNORECASE | re.MULTILINE,
)

PATRON_MARCA_IA = re.compile(
    r"^\s*(?:\[IA\]|\[ASISTENTE\]|Asistente:|Assistant:|Gemini:|Cursor:|AI:|ChatGPT:)\s*",
    re.IGNORECASE | re.MULTILINE,
)

def detectar_platica_pre_codigo(texto: str) -> bool:
    """
    Pista heur├¡stica: pl├ítica de dise├▒o sin regla cerrada.
    Usada por triage_consenso como se├▒al ΓÇö no debe decidir el fork del pipeline sola.
    """
    from pipeline_purga import _bloque_tiene_regla_cerrada
    t = texto.strip()
    if not t or len(t) < 80:
        return False
    if PATRON_DECISION_OPERATIVA.search(t):
        return False
    if _bloque_tiene_regla_cerrada(t):
        return False
    if PATRON_PLATICA_PRE_CODIGO.search(t):
        return True
    if PATRON_APERTURA_PLATICA.search(t[:900]) and (not PATRON_DECISION_OPERATIVA.search(t)):
        return True
    if PATRON_PLATICA_EXPLORATORIA.search(t) and t.count('?') >= 2:
        return True
    monologos = len(PATRON_MONOLOGO_IA_BRAINSTORM.findall(t))
    if monologos >= 2 and t.count('?') >= 2 and (len(t) > 350):
        return True
    if monologos >= 1 and t.count('?') >= 4 and (len(t) > 600):
        return True
    if es_conversacion_qa(t) and len(t) > 500:
        if t.count('?') >= 4 and _puntaje_voz_ia(t) > _puntaje_voz_arquitecto(t) + 0.15:
            return True
        if monologos >= 1 and _puntaje_voz_ia(t) > _puntaje_voz_arquitecto(t):
            return True
    return False


def fragmento_destino_por_etiqueta(etiqueta: str) -> str:
    from pipeline_etiquetas import fragmento_permitido
    from manual_zonas import fragmento_por_etiqueta
    return fragmento_permitido(fragmento_por_etiqueta(etiqueta), verificar_contenido=False)


def debiera_ser_capa2(texto: str, etiqueta: str) -> bool:
    """
    Regla global de madurez: C2 si el destino no es cimientos o el texto es t├íctico.
    Evita whitelists por tema (#Notificaciones, Telegram, etc.).
    """
    from pipeline_etiquetas import FRAGMENTO_CIMIENTOS
    destino = fragmento_destino_por_etiqueta(etiqueta)
    if destino != FRAGMENTO_CIMIENTOS:
        return True
    if contenido_es_cimiento(texto):
        return False
    return contenido_es_tactico_operativo(texto)


def _anclas_estructurales(texto: str) -> list[str]:
    """Anclas de forma (listas, prohibiciones, m├⌐tricas) ΓÇö agn├│sticas al dominio."""
    t = texto.strip()
    anclas: list[str] = []
    anclas.extend(re.findall(r"(?m)^\s*\d+\.\s+\S[^\n]{0,50}", t))
    anclas.extend(re.findall(r"(?m)^\s*[\*\-]\s+\S[^\n]{0,50}", t))
    anclas.extend(re.findall(r"\b(?:nunca|jam[a├í]s|prohibido)\b[^\n]{0,60}", t, re.I))
    anclas.extend(re.findall(r"[:=]\s*\d+(?:\.\d+)?%?", t))
    anclas.extend(re.findall(r"`[a-zA-Z_][\w]*`", t))
    return anclas

def _ratio_mayusculas(texto: str) -> float:
    letras = [c for c in texto if c.isalpha()]
    if not letras:
        return 0.0
    return sum(1 for c in letras if c.isupper()) / len(letras)

def _puntaje_voz_arquitecto(texto: str) -> float:
    """Mayor = m├ís probable que lo escribi├│ el Arquitecto (informal, crudo)."""
    t = texto.strip()
    if not t:
        return 0.0
    score = 0.0
    if "?" in t:
        score += 0.32
    if len(t) < 420:
        score += 0.12
    ratio = _ratio_mayusculas(t)
    if ratio < 0.06:
        score += 0.28
    elif ratio < 0.12:
        score += 0.12
    elif ratio > 0.22:
        score -= 0.18
    if re.search(r"(?m)^\s*\d+\.\s+[a-z├í├⌐├¡├│├║]", t):
        score += 0.2
    if PATRONES_ESTILO_ARQUITECTO.search(t):
        score += 0.22
    if re.search(r'(?m)^que [a-z├í├⌐├¡├│├║]', t):
        score += 0.18
    if re.search(r'\btelegram\b', t, re.I) and "Telegram" not in t:
        score += 0.08
    if re.search(r'\bwhatsapp\b', t, re.I) and "WhatsApp" not in t:
        score += 0.08
    comillas = t.count('"') + t.count("\u201c") + t.count("\u201d")
    if comillas == 1 or (t.endswith(('"', "\u201d", "'")) and comillas <= 2):
        score += 0.14
    if not re.search(r"[.!?:]\s+[A-Z├ü├ë├ì├ô├Ü]", t) and len(t) < 500:
        score += 0.08
    if PATRONES_ESTILO_IA.search(t):
        score -= 0.35
    if PATRONES_APERTURA_IA.match(t.split("\n", 1)[0].strip()):
        score -= 0.4
    return max(0.0, min(1.0, score))

def _puntaje_voz_ia(texto: str) -> float:
    """Mayor = m├ís probable respuesta pulida de IA."""
    t = texto.strip()
    if not t:
        return 0.0
    score = 0.0
    primera = t.split("\n", 1)[0].strip()
    if PATRONES_APERTURA_IA.match(primera):
        score += 0.45
    if PATRONES_ESTILO_IA.search(t):
        score += 0.38
    if re.search(r"(?m)^\s*\d+\.\s+[A-Z├ü├ë├ì├ô├Ü]", t):
        score += 0.18
    if re.search(r"(?m)^\s*\d+\.\s+\S", t):
        score += 0.28
    if re.search(r"(?m)^\s*\*\s+\S", t):
        score += 0.22
    if "Ejemplo:" in t or "ejemplo:" in t:
        score += 0.2
    ratio = _ratio_mayusculas(t)
    if ratio > 0.14 and len(t) > 180:
        score += 0.15
    if len(t) > 450 and "?" not in t:
        score += 0.12
    if re.search(r"\bTe recomiendo\b|\bAqu├¡ te dejo\b|\bmy suggestion\b", t, re.I):
        score += 0.25
    if len(t) < 200 and t.count("?") >= 1 and ratio < 0.1:
        score -= 0.35
    if PATRONES_ESTILO_ARQUITECTO.search(t) and len(t) < 300:
        score -= 0.25
    return max(0.0, min(1.0, score))

def _rol_por_puntajes(texto: str) -> str:
    pa = _puntaje_voz_arquitecto(texto)
    pi = _puntaje_voz_ia(texto)
    if pa - pi >= 0.12 and pa >= UMBRAL_VOZ:
        return "usuario"
    if pi - pa >= 0.12 and pi >= UMBRAL_VOZ:
        return "ia"
    if pi > pa:
        return "ia"
    return "usuario"

def _es_linea_usuario_arquitecto(linea: str) -> bool:
    ln = linea.strip()
    if not ln or re.match(r"^_{3,}$", ln):
        return False
    if PATRON_MARCA_USUARIO.match(ln):
        return True
    if PATRON_DETONADOR_IA.match(ln) or PATRONES_APERTURA_IA.match(ln):
        return False
    if PATRON_CIERRE_IA.search(ln):
        return False
    if PATRONES_ESTILO_IA.search(ln) and not ln.endswith("?"):
        return False
    if ln.endswith("?"):
        return _puntaje_voz_arquitecto(ln) >= _puntaje_voz_ia(ln)
    return _puntaje_voz_arquitecto(ln) > _puntaje_voz_ia(ln) + 0.12

def _segmentar_bloques_contiguos(texto: str) -> list[tuple[str, str]]:
    """
    Frontera dura: preguntas del Arquitecto arriba; desde detonador IA ΓåÆ todo soporte IA.
    Solo rompe el bloque IA con [USUARIO] expl├¡cito o pregunta clara del Arquitecto.
    """
    lineas = texto.split("\n")
    idx_ia = _indice_detonador_ia(lineas)

    if idx_ia is None:
        usuario = [ln for ln in lineas if ln.strip() and _es_linea_usuario_arquitecto(ln)]
        if usuario:
            return [("usuario", "\n".join(usuario).strip())]
        return [("usuario", texto.strip())]

    segmentos: list[tuple[str, str]] = []
    bloque_usuario = "\n".join(lineas[:idx_ia]).strip()
    bloque_usuario = re.sub(r"\n_{3,}\s*$", "", bloque_usuario).strip()
    if bloque_usuario:
        segmentos.append(("usuario", bloque_usuario))

    resto = lineas[idx_ia:]
    buffer_ia: list[str] = []
    buffer_usuario: list[str] = []
    en_ia = True

    for linea in resto:
        ln = linea.strip()
        if PATRON_MARCA_USUARIO.match(ln):
            if buffer_ia:
                segmentos.append(("ia", "\n".join(buffer_ia).strip()))
                buffer_ia = []
            en_ia = False
            buffer_usuario.append(_limpiar_marcas_rol(ln))
            continue
        if not en_ia:
            if PATRON_DETONADOR_IA.match(ln) or PATRONES_APERTURA_IA.match(ln):
                if buffer_usuario:
                    segmentos.append(("usuario", "\n".join(buffer_usuario).strip()))
                    buffer_usuario = []
                en_ia = True
                buffer_ia.append(linea)
            elif _es_linea_usuario_arquitecto(ln):
                buffer_usuario.append(linea)
            elif buffer_usuario:
                buffer_usuario.append(linea)
            continue
        if _es_linea_usuario_arquitecto(ln) and ln.endswith("?"):
            segmentos.append(("ia", "\n".join(buffer_ia).strip()))
            buffer_ia = []
            en_ia = False
            buffer_usuario = [linea]
            continue
        buffer_ia.append(linea)

    if buffer_ia:
        segmentos.append(("ia", "\n".join(buffer_ia).strip()))
    if buffer_usuario:
        segmentos.append(("usuario", "\n".join(buffer_usuario).strip()))

    return segmentos or [("usuario", texto.strip())]

def _limpiar_marcas_rol(bloque: str) -> str:
    texto = bloque.strip()
    texto = PATRON_MARCA_USUARIO.sub("", texto, count=1).strip()
    texto = PATRON_MARCA_IA.sub("", texto, count=1).strip()
    return texto

def _dividir_bloques_conversacion(texto: str) -> list[str]:
    if es_conversacion_qa(texto) or tiene_frontera_ia(texto):
        return [texto.strip()] if texto.strip() else []
    if SEPARADOR_BLOQUES.search(texto):
        partes = [p.strip() for p in SEPARADOR_BLOQUES.split(texto) if p.strip()]
        if len(partes) >= 2:
            return partes
    if PATRON_MARCA_USUARIO.search(texto) or PATRON_MARCA_IA.search(texto):
        partes = re.split(
            r"(?=^\s*(?:\[USUARIO\]|\[ARQUITECTO\]|\[IA\]|Usuario:|Asistente:))",
            texto,
            flags=re.IGNORECASE | re.MULTILINE,
        )
        return [p.strip() for p in partes if p.strip()]
    return [texto.strip()] if texto.strip() else []

def _construir_texto_destilacion_autoridad(
    directrices: list[str],
    soporte_ia: list[str],
    correcciones: list[str],
) -> str:
    partes = [
        "=== DIRECTRIZ DEL ARQUITECTO (peso 100% ΓÇö autoridad absoluta) ===",
        "\n\n".join(directrices),
    ]
    if soporte_ia:
        partes.extend(
            [
                "",
                "=== CONTEXTO IA (peso 30% ΓÇö solo apoyo, NO reglas ni override) ===",
                "\n\n".join(soporte_ia[:4]),
            ]
        )
    if correcciones:
        partes.extend(
            [
                "",
                "=== OVERRIDE ΓÇö correcci├│n del Arquitecto (anula suposiciones IA previas) ===",
                "\n\n".join(correcciones),
            ]
        )
    partes.extend(
        [
            "",
            "PRINCIPIO DE AUTORIDAD: La DIRECTRIZ manda. "
            "El contexto IA solo ayuda a formatear; nunca cambia el sentido. "
            "Ante conflicto, conserva solo la versi├│n del Arquitecto.",
        ]
    )
    return "\n".join(partes)

def parsear_jerarquia_autoridad(texto: str) -> dict:
    """
    Separa voz del Arquitecto (100%) vs IA (30%) por estilo de escritura.
    No requiere etiquetas [USUARIO]/[IA] ΓÇö detecta informal vs pulido.
    """
    texto = texto.strip()
    if not texto:
        return {
            "directrices": [],
            "soporte_ia": [],
            "correcciones": [],
            "texto_priorizado": "",
            "texto_destilacion": "",
            "hubo_separacion": False,
            "hubo_correccion": False,
            "segmentos_voz": [],
        }

    bloques_gruesos = _dividir_bloques_conversacion(texto)
    segmentos_voz: list[tuple[str, str]] = []
    for bloque in bloques_gruesos:
        segmentos_voz.extend(_segmentar_por_voz(bloque))

    if len(segmentos_voz) <= 1 and len(bloques_gruesos) == 1:
        segmentos_voz = _segmentar_por_voz(texto)

    directrices: list[str] = []
    soporte_ia: list[str] = []
    correcciones: list[str] = []

    for rol, limpio in segmentos_voz:
        if not limpio.strip():
            continue
        if rol == "usuario":
            if PATRONES_OVERRIDE_FUERTE.search(limpio) and soporte_ia:
                correcciones.append(limpio)
                soporte_ia.pop()
            elif PATRONES_CORRECCION_USUARIO.search(limpio):
                correcciones.append(limpio)
            directrices.append(limpio.strip())
        else:
            soporte_ia.append(limpio.strip())

    hubo_separacion = len(soporte_ia) > 0 or len(directrices) > 1
    if not directrices:
        directrices = [texto.strip()]
        soporte_ia = []
        hubo_separacion = False

    texto_priorizado = "\n\n".join(directrices)
    texto_destilacion = _construir_texto_destilacion_autoridad(
        directrices,
        soporte_ia,
        correcciones,
    )

    return {
        "directrices": directrices,
        "soporte_ia": soporte_ia,
        "correcciones": correcciones,
        "texto_priorizado": texto_priorizado,
        "texto_destilacion": texto_destilacion,
        "hubo_separacion": hubo_separacion,
        "hubo_correccion": bool(correcciones),
        "segmentos_voz": [{"rol": r, "chars": len(t)} for r, t in segmentos_voz],
    }

def cuerpo_tecnico_para_clasificacion(texto: str) -> str:
    """Prioriza el cuerpo t├⌐cnico sobre preguntas conversacionales iniciales."""
    from pipeline_purga import extirpar_codigo_crudo
    lineas = texto.split('\n')
    i = 0
    while i < len(lineas) and i < 8:
        ln = lineas[i].strip()
        if not ln:
            i += 1
            continue
        if ln.endswith('?') and len(ln) < 220 and (_puntaje_voz_arquitecto(ln) >= 0.35):
            i += 1
            continue
        if re.match('^┬┐?Te (?:parece|gustar)', ln, re.I):
            i += 1
            continue
        break
    cuerpo = '\n'.join(lineas[i:]).strip()
    return extirpar_codigo_crudo(cuerpo) or cuerpo


MEGA_ESPACIO_MIN_SALTOS = 6

PATRONES_APERTURA_IA = re.compile(
    r"^(?:¡)?(?:me parece excelente|tienes toda la raz[oó]n|genial|absolutamente|"
    r"excelente observaci[oó]n|vamos a desglosar|aqu[ií] te dejo|para un bot de trading|"
    r"en el mundo de la ingenier[ií]a|como tu analista|pensando en el comportamiento|"
    r"sin reservas|apruebo este plan|te recomiendo que|here'?s my suggestion|"
    r"la regla de oro|es una idea excelente|eso suena fascinante|"
    r"aqu[ií] te doy mi opini[oó]n|¡claro! dispara|¡totalmente)",
    re.IGNORECASE,
)

PATRONES_CORRECCION_USUARIO = re.compile(
    r"\b("
    r"todav[ií]a no c[oó]digo|primero platicamos|horas cerradas|"
    r"prefieres que|mi idea es|lo correcto es|esto debe ser"
    r")\b",
    re.IGNORECASE,
)

PATRONES_ESTILO_ARQUITECTO = re.compile(
    r"(?m)(?:"
    r"^(?:que|q|ke|xq|xfa|tmb|tb|pls|plis|oye|haber|a ver)\b|"
    r"\beso de\b|\btmb\b|\bxq\b|"
    r"(?:^|\n)que [a-z]|"
    r"\?\s*$"
    r")",
    re.IGNORECASE,
)

PATRONES_ESTILO_IA = re.compile(
    r"(?m)(?:"
    r"[🚨💰📊🛠️⚠️✅❌🚀📈]|"
    r"^\s*\*\s+|"
    r"^\s*\d+\.\s+[🚨💰📊]|"
    r"\bEjemplo:|D[eé]jalo solo en la consola|What you should never|"
    r"ideal notification hierarchy|Te recomiendo que estas lleguen"
    r")",
    re.IGNORECASE,
)

PATRONES_OVERRIDE_FUERTE = re.compile(
    r"\b("
    r"no,?\s*(?:mejor|as[ií])|en realidad no|incorrecto|no es as[ií]|corrijo"
    r")\b",
    re.IGNORECASE,
)

PATRON_APERTURA_PLATICA = re.compile(
    r"bueno te platico|te platico,|ya vez que hay|me fij[eé] en|"
    r"algo as[ií] quisiera|se har[aá] en el futuro|masomenos detectar|"
    r"quisiera que el indicador|en el futuro, por q",
    re.I,
)

PATRON_CIERRE_CONVERSACIONAL_FINAL = re.compile(
    r"(?:\n\s*)*¿?\s*(?:"
    r"Te gustar[ií]a que (?:redactemos|implementemos|creemos|escribamos|desarrollemos)|"
    r"Te parece bien (?:ese formato|que)|"
    r"Quieres que (?:redactemos|implementemos|incluyamos)"
    r")[^\n]*\??\s*$",
    re.IGNORECASE,
)

PATRON_CIERRE_IA = re.compile(
    r"te gustar[ií]a que (?:redactemos|implementemos|creemos|escribamos|desarrollemos)",
    re.IGNORECASE,
)

PATRON_DECISION_OPERATIVA = re.compile(
    r"^\s*\[(?:DECISIÓN|DECISION)\s+OPERATIVA\]",
    re.I | re.M,
)

PATRON_DETONADOR_IA = re.compile(
    r"^(?:"
    r"para un bot de|aqu[ií] te dejo|si el bot |"
    r"es una idea excelente|para implementar esto|"
    r"paso \d+:|en el mundo de la ingenier[ií]a|vamos a desglosar|"
    r"la regla de oro|lo que nunca debes|"
    r"te recomiendo que|here'?s my suggestion|"
    r"excelente observaci[oó]n|pensando en el comportamiento|"
    r"como tu analista|me parece excelente|"
    r"eso suena fascinante|aqu[ií] te doy mi opini[oó]n|"
    r"¡claro! dispara|¡totalmente|te escucho"
    r")",
    re.IGNORECASE,
)

PATRON_FRONTERA_IA_INLINE = re.compile(
    r"(?<=[\?\"\"])\s+("
    r"(?:¡)?(?:Esa es una jugada|Es una idea excelente|Eso suena fascinante|"
    r"Lo que est[aá]s planteando|B[aá]sicamente,?\s+est[aá]s diciendo|"
    r"Aqu[ií] te analizo|Aqu[ií] te dejo|Para implementar esto|Vamos a desglosar|"
    r"Excelente observaci[oó]n|¡Claro!?\s*Dispara|¡Totalmente)"
    r")",
    re.IGNORECASE,
)

PATRON_MONOLOGO_IA_BRAINSTORM = re.compile(
    r"(?m)(?:"
    r"¡claro! dispara|soy todo o[ií]dos|cu[eé]ntame qu[eé] tienes en mente|"
    r"no te limites|he visto desde bots|te doy mi opini[oó]n sincera|"
    r"dispara\. soy|¿prefieres que cuente bloques|¿quieres reportes de balance|"
    r"¿alg[uú]n bot[oó]n en telegram|¿cambio din[aá]mico de par[aá]metros|"
    r"eso suena fascinante|aqu[ií] te doy mi opini[oó]n t[eé]cnica|"
    r"¡totalmente! de hecho|te escucho, suelta|bot centinela|"
    r"mi opini[oó]n de .?amigo desarrollador|market makers"
    r")",
    re.I,
)

PATRON_PLATICA_EXPLORATORIA = re.compile(
    r"no es para el bot|nuevo bot|bot separado|bot centinela|"
    r"contin[uú]o va|cu[eé]ntame m[aá]s sobre|te escucho|suelta la idea|"
    r"eso suena fascinante|aqu[ií] te doy mi opini[oó]n t[eé]cnica|"
    r"mi opini[oó]n de .?amigo desarrollador|"
    r"dificultad:\s*(?:f[aá]cil|media(?:-alta)?)|"
    r"bueno te platico|te platico,|ya vez que hay|"
    r"algo as[ií] quisiera|se har[aá] en el futuro|masomenos detectar|"
    r"quisiera que el indicador|vistazo al futuro|desequilibrio entre",
    re.I,
)

PATRON_PLATICA_PRE_CODIGO = re.compile(
    r"todav[ií]a no c[oó]digo|primero platicamos|sin tirar l[ií]neas de c[oó]digo",
    re.I,
)

PATRON_PREGUNTA_ARQUITECTO_GEMINI = re.compile(
    r"^(?:"
    r"podr[ií]a mandarme|horas cerradas|mmm,|bueno te platico|"
    r"se ve complicado|este incluso podr[ií]a|¿te gustar[ií]a que|"
    r"s[ií], dale\.?$"
    r")",
    re.IGNORECASE,
)

PATRON_SEPARADOR_EXPORT = re.compile(r"^\s*_{10,}\s*$", re.M)

SEPARADOR_BLOQUES = re.compile(r"\n_{5,}\s*\n|\n-{3,}\s*\n")

# Abismo del Arquitecto: 6+ saltos de línea consecutivos (espacios/tabs en líneas vacías OK).
# PROHIBIDO \s* tras \n — tragaría varios \n en una sola repetición y fallaría el corte.
SEPARADOR_MEGA_ESPACIO = re.compile(rf"(?:\n[ \t]*){{{MEGA_ESPACIO_MIN_SALTOS},}}")

UMBRAL_CHARS_PARTIR_CONVERSACION = 400

UMBRAL_VOZ = 0.38

def _clasificar_rol_bloque(bloque: str, rol_previo: str) -> str:
    if PATRON_MARCA_USUARIO.match(bloque):
        return "usuario"
    if PATRON_MARCA_IA.match(bloque):
        return "ia"
    return _rol_por_puntajes(_limpiar_marcas_rol(bloque))

def _directrices_novedosas(directrices: list[str], sintetizado: str) -> list[str]:
    """Quita decisiones ya absorbidas por la síntesis (p. ej. horas cerradas en Cronómetro)."""
    base = (sintetizado or "").lower()
    out: list[str] = []
    for d in directrices:
        dl = d.lower()
        if "horas cerradas" in dl and "horas cerradas" in base:
            corto = re.sub(r"\s+", " ", dl)
            if len(corto) < 80:
                continue
        if dl in base:
            continue
        out.append(d)
    return out

def _extraer_diseno_desde_bloque_ia(bloque: str) -> tuple[str, str]:
    """Ya no promueve listas IA a directriz — la jerarquía numerada de la IA es soporte."""
    return bloque.strip(), ""

def _fusionar_segmentos_lineas(segmentos: list[tuple[str, str]]) -> list[tuple[str, str]]:
    fusionados: list[tuple[str, str]] = []
    for rol, texto in segmentos:
        if fusionados and fusionados[-1][0] == rol:
            prev_rol, prev_txt = fusionados[-1]
            fusionados[-1] = (prev_rol, prev_txt + "\n" + texto)
        else:
            fusionados.append((rol, texto))
    return fusionados

def _fusionar_segmentos_voz_conversacion(
    segmentos: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    fusionados: list[tuple[str, str]] = []
    for rol, texto in segmentos:
        if fusionados and fusionados[-1][0] == rol:
            prev_rol, prev_txt = fusionados[-1]
            fusionados[-1] = (prev_rol, f"{prev_txt}\n\n{texto}".strip())
        else:
            fusionados.append((rol, texto.strip()))
    return fusionados

def _indice_detonador_ia(lineas: list[str]) -> int | None:
    for indice, linea in enumerate(lineas):
        if _linea_es_detonador_ia(linea):
            return indice
        ln = linea.strip()
        if ln and PATRONES_ESTILO_IA.search(ln) and _puntaje_voz_ia(ln) >= 0.42:
            return indice
    return None

def _indice_frontera_respuesta_ia(lineas: list[str]) -> int | None:
    """
    Dentro de un mega-módulo (Arquitecto abre siempre): índice donde empieza la IA.
    Ignora guiones decorativos; no re-parte la respuesta IA por párrafos.
    """
    idx = _indice_detonador_ia(lineas)
    if idx is not None and idx > 0:
        return idx

    for indice, linea in enumerate(lineas):
        if indice == 0:
            continue
        ln = linea.strip()
        if not ln or re.match(r"^_{3,}$", ln):
            continue
        if PATRON_MARCA_IA.match(ln) or PATRONES_APERTURA_IA.match(ln):
            return indice
        if re.match(r"^#{1,6}\s+\S", ln):
            return indice
        if re.match(r"^\*\*[^*]+\*\*", ln) and _puntaje_voz_ia(ln) >= 0.32:
            return indice
        if re.match(r"^\d+\.\s+[A-ZÁÉÍÓÚÑ]", ln):
            return indice
        if ln.lower() in ("python", "py", "javascript", "bash") and indice > 0:
            return indice
        if (
            _puntaje_voz_ia(ln) >= 0.52
            and _puntaje_voz_ia(ln) > _puntaje_voz_arquitecto(ln) + 0.12
        ):
            return indice
    return None

def _linea_es_detonador_ia(linea: str) -> bool:
    ln = linea.strip()
    if not ln or re.match(r"^_{3,}$", ln):
        return False
    ln_norm = re.sub(r"^[¡!]+\s*", "", ln)
    return bool(
        PATRON_DETONADOR_IA.match(ln)
        or PATRON_DETONADOR_IA.match(ln_norm)
        or PATRONES_APERTURA_IA.match(ln)
        or PATRONES_APERTURA_IA.match(ln_norm)
    )

def _modulos_conversacion_plausibles(modulos: list[str]) -> bool:
    if len(modulos) < 2:
        return False
    con_ia = sum(
        1 for m in modulos if _indice_detonador_ia(m.split("\n")) is not None
    )
    return con_ia >= min(2, len(modulos))

def _partir_modulo_continuo_por_lineas(texto: str) -> list[str]:
    """Respaldo: nueva frontera cuando Monarca habla tras una respuesta IA."""
    lineas = texto.split("\n")
    modulos: list[list[str]] = []
    actual: list[str] = []
    fase_ia = False

    for linea in lineas:
        ln = linea.strip()
        if not ln:
            if actual:
                actual.append(linea)
            continue
        if re.match(r"^_{3,}$", ln):
            if actual:
                actual.append(linea)
            continue

        if fase_ia and _es_linea_usuario_arquitecto(linea):
            if actual:
                modulos.append(actual)
            actual = [linea]
            fase_ia = False
            continue

        if not fase_ia and _linea_es_detonador_ia(linea):
            fase_ia = True

        actual.append(linea)

    if actual:
        modulos.append(actual)

    return [
        sanitizar_modulo_guillotina("\n".join(m))
        for m in modulos
        if any(x.strip() for x in m)
    ]

def _recortar_cierre_ia_bloque(bloque: str) -> str:
    """Quita líneas finales de cierre conversacional sin descartar el bloque entero."""
    lineas = bloque.rstrip().split("\n")
    while lineas:
        ultima = lineas[-1].strip()
        if not ultima:
            lineas.pop()
            continue
        if PATRON_CIERRE_IA.search(ultima):
            lineas.pop()
            continue
        if re.match(r"^¿?Te gustar[ií]a que (?:redactemos|implementemos)", ultima, re.I):
            lineas.pop()
            continue
        break
    return "\n".join(lineas).strip()

def _rol_unidad_conversacion(texto: str) -> str:
    """Clasifica un párrafo/unidad en export Gemini continuo."""
    from pipeline_purga import contiene_meta_llm
    t = texto.strip()
    if not t:
        return 'usuario'
    primera = t.split('\n', 1)[0].strip()
    if _linea_es_detonador_ia(primera) or PATRONES_APERTURA_IA.match(primera):
        return 'ia'
    if contiene_meta_llm(primera):
        return 'ia'
    if PATRON_PREGUNTA_ARQUITECTO_GEMINI.match(primera):
        return 'usuario'
    pa = _puntaje_voz_arquitecto(t)
    pi = _puntaje_voz_ia(t)
    if len(t) < 320 and '?' in t and (pa >= pi - 0.05):
        return 'usuario'
    if pi - pa >= 0.08:
        return 'ia'
    return 'usuario' if pa >= pi else 'ia'


def _segmentar_por_voz(texto: str) -> list[tuple[str, str]]:
    """Segmenta en orden (rol, texto) con frontera de bloque contiguo."""
    if PATRON_MARCA_USUARIO.search(texto) or PATRON_MARCA_IA.search(texto):
        partes = re.split(
            r"(?=^\s*(?:\[USUARIO\]|\[ARQUITECTO\]|\[IA\]|Usuario:|Asistente:))",
            texto,
            flags=re.IGNORECASE | re.MULTILINE,
        )
        segmentos: list[tuple[str, str]] = []
        for parte in partes:
            p = parte.strip()
            if not p:
                continue
            if PATRON_MARCA_IA.match(p):
                segmentos.append(("ia", _limpiar_marcas_rol(p)))
            else:
                segmentos.append(("usuario", _limpiar_marcas_rol(p)))
        return segmentos

    if es_conversacion_qa(texto) or _indice_detonador_ia(texto.split("\n")) is not None:
        return _segmentar_bloques_contiguos(texto)

    parrafos = [p.strip() for p in re.split(r"\n\s*\n", texto) if p.strip()]
    unidades = parrafos if len(parrafos) > 1 else [ln.strip() for ln in texto.split("\n") if ln.strip()]
    if not unidades:
        return [("usuario", texto.strip())]

    segmentos: list[tuple[str, str]] = []
    for unidad in unidades:
        segmentos.extend(_segmentar_unidad_por_voz(unidad))
    return _fusionar_segmentos_lineas(segmentos)

def _segmentar_unidad_por_voz(unidad: str) -> list[tuple[str, str]]:
    """Una unidad (párrafo o línea): subdivide si hay mezcla de voces."""
    lineas = [ln.strip() for ln in unidad.split("\n") if ln.strip()]
    if len(lineas) <= 1:
        return [(_rol_por_puntajes(unidad), unidad.strip())]

    roles = [_rol_por_puntajes(ln) for ln in lineas]
    if len(set(roles)) == 1:
        return [(roles[0], unidad.strip())]

    segmentos: list[tuple[str, str]] = []
    rol_prev: str | None = None
    buffer: list[str] = []
    for linea, rol in zip(lineas, roles):
        if rol_prev is None:
            rol_prev = rol
            buffer = [linea]
        elif rol == rol_prev:
            buffer.append(linea)
        else:
            segmentos.append((rol_prev, "\n".join(buffer)))
            rol_prev = rol
            buffer = [linea]
    if buffer and rol_prev:
        segmentos.append((rol_prev, "\n".join(buffer)))
    return segmentos

def _segmentos_a_modulos_turno(segmentos: list[tuple[str, str]]) -> list[str]:
    """Un módulo = intervención Monarca + respuesta IA hasta la siguiente pregunta Monarca."""
    if not segmentos:
        return []
    modulos: list[str] = []
    buf: list[str] = []
    vio_ia = False
    for rol, txt in segmentos:
        if rol == "usuario" and vio_ia and buf:
            modulos.append("\n\n".join(buf).strip())
            buf = [txt]
            vio_ia = False
        else:
            buf.append(txt)
            if rol == "ia":
                vio_ia = True
    if buf:
        modulos.append("\n\n".join(buf).strip())
    return [sanitizar_modulo_guillotina(m) for m in modulos if m.strip()]

def _subdividir_bloque_mezclado(bloque: str) -> list[str]:
    """Parte por cambio de voz (Arquitecto informal vs IA pulida)."""
    segmentos = _segmentar_por_voz(bloque)
    if len(segmentos) <= 1:
        return [bloque]
    return [texto for _, texto in segmentos if texto.strip()]

def _unidades_conversacion_gemini(texto: str) -> list[str]:
    """Párrafos del chat; subdivide bloques IA largos por detonadores y preguntas Monarca."""
    unidades: list[str] = []
    for bloque in re.split(r"\n\s*\n", texto):
        p = bloque.strip()
        if not p:
            continue
        if len(p) > 800 and PATRON_DETONADOR_IA.search(p):
            lineas = p.split("\n")
            buf: list[str] = []
            for linea in lineas:
                ln = linea.strip()
                if buf and _linea_es_detonador_ia(linea):
                    unidades.append("\n".join(buf).strip())
                    buf = [linea]
                elif buf and PATRON_PREGUNTA_ARQUITECTO_GEMINI.match(ln):
                    unidades.append("\n".join(buf).strip())
                    buf = [linea]
                else:
                    buf.append(linea)
            if buf:
                unidades.append("\n".join(buf).strip())
        else:
            unidades.append(p)
    return unidades

def contar_mega_bloques(texto: str) -> int:
    """Cuenta módulos del Arquitecto sin materializar la lista."""
    return len(partir_mega_bloques(texto))

def contenido_es_cimiento(texto: str) -> bool:
    """Lenguaje de constitución / capas — candidato natural a Capa 1."""
    from pipeline_etiquetas import PATRON_CONTENIDO_CIMIENTO
    return bool(PATRON_CONTENIDO_CIMIENTO.search(texto))


def contenido_es_tactico_operativo(texto: str) -> bool:
    """Señales estructurales de reglas operativas (Capa 2), sin depender del tema."""
    from pipeline_etiquetas import PATRON_CONTENIDO_TACTICO
    t = texto.strip()
    if len(t) < 60:
        return False
    hits = len(PATRON_CONTENIDO_TACTICO.findall(t))
    numerados = len(re.findall('(?m)^\\s*\\d+\\.\\s+\\S', t))
    prohibiciones = len(re.findall('\\b(?:nunca|jam[aá]s|prohibido)\\b', t, re.I))
    if numerados >= 2:
        return True
    if numerados >= 1 and prohibiciones >= 1:
        return True
    return hits >= 4


def cortar_lineas_por_coordenadas(lineas: list[str], inicio: int, fin: int) -> str:
    """Corte bisturí sobre texto original — índices 1-based, fin inclusive."""
    if not lineas:
        return ""
    n = len(lineas)
    i0 = max(1, min(int(inicio), n))
    i1 = max(i0, min(int(fin), n))
    return "\n".join(lineas[i0 - 1 : i1]).strip()

def es_basura_analista(texto: str) -> bool:
    """Paja explícita que los analistas pueden descartar — no turnos exploratorios enteros."""
    from pipeline_purga import es_contenido_meta_pipeline
    t = (texto or '').strip()
    if not t:
        return True
    if es_contenido_meta_pipeline(t):
        return True
    if len(t) <= 280:
        from pre_digestor import PATRON_SALUDO_IA
        primera = t.split('\n', 1)[0].strip()
        if PATRON_SALUDO_IA.match(primera) or PATRON_SALUDO_IA.match(t):
            return True
    return False


def es_contenido_no_ingestible(texto: str) -> bool:
    """True si el bloque no debe persistirse en manual_v2/ ni ChromaDB producción."""
    from pipeline_purga import _bloque_tiene_regla_cerrada
    t = texto.strip()
    if not t:
        return True
    if PATRON_DECISION_OPERATIVA.search(t) or _bloque_tiene_regla_cerrada(t):
        return False
    if detectar_platica_pre_codigo(t):
        return True
    if len(t) > 900 and _puntaje_voz_ia(t) >= 0.52:
        if PATRON_MONOLOGO_IA_BRAINSTORM.search(t) and (not contenido_es_tactico_operativo(t)):
            return True
    return False


def es_conversacion_qa(texto: str) -> bool:
    """Historial pegado: preguntas del Arquitecto + bloque de respuesta estructurada."""
    lineas = [ln.strip() for ln in texto.split("\n") if ln.strip()]
    if len(lineas) < 3:
        return False
    hay_pregunta = any(ln.endswith("?") for ln in lineas[:8])
    hay_ia = _indice_detonador_ia(lineas) is not None
    return hay_pregunta and hay_ia

def es_documento_diseno(texto: str) -> bool:
    """Detecta diseños numerados 1. 2. 3. sin partir en carnicero."""
    if es_conversacion_qa(texto):
        return False
    if len(texto) > 12000:
        return False
    numerados = re.findall(r"(?m)^\s*\d+\.\s+\S", texto)
    return len(numerados) >= 2

def expandir_lineas_frontera_ia(lineas: list[str]) -> list[str]:
    """Parte líneas donde Monarca e IA vienen pegados sin salto (S1 inyección espacial)."""
    expandidas: list[str] = []
    for linea in lineas:
        m = PATRON_FRONTERA_IA_INLINE.search(linea)
        if m:
            pos = m.start(1)
            antes = linea[:pos].rstrip()
            despues = linea[pos:].strip()
            if antes:
                expandidas.append(antes)
            if despues:
                expandidas.append(despues)
        else:
            expandidas.append(linea)
    return expandidas

def extraer_directrices_usuario(texto: str) -> list[str]:
    """Solo decisiones cortas del Arquitecto — nunca monólogo IA mal clasificado."""
    directrices: list[str] = []
    vistos: set[str] = set()

    def _aceptar(ln: str) -> bool:
        if not ln or len(ln) < 6 or ln in vistos:
            return False
        if PATRON_PLATICA_PRE_CODIGO.search(ln) and len(ln) < 100:
            return False
        if PATRON_DETONADOR_IA.match(ln) or PATRONES_APERTURA_IA.match(ln):
            return False
        if PATRON_MONOLOGO_IA_BRAINSTORM.search(ln):
            return False
        if _puntaje_voz_ia(ln) > _puntaje_voz_arquitecto(ln) + 0.08:
            return False
        if len(ln) > 220:
            return False
        if re.search(r"twitter|vix|cu[eé]ntame qu[eé] tienes|dime tus ideas|no te limites", ln, re.I):
            return False
        if ln.endswith("?") and len(ln) < 140 and "horas cerradas" not in ln.lower():
            return False
        return True

    for rol, seg in _segmentar_por_voz(texto):
        if rol != "usuario":
            continue
        for ln in seg.split("\n"):
            ln = ln.strip()
            if _aceptar(ln):
                vistos.add(ln)
                directrices.append(ln)

    for ln in re.findall(r"(?m)^[^\n]{8,220}$", texto):
        ln = ln.strip()
        if "horas cerradas" in ln.lower() and _aceptar(ln):
            vistos.add(ln)
            if ln not in directrices:
                directrices.append(ln)

    return directrices[:3]

def inyectar_referencias_espaciales_en_texto(
    texto: str,
    *,
    ancho: int = 2,
) -> tuple[list[str], str]:
    """Devuelve líneas originales + bloque etiquetado para el LLM."""
    lineas = lineas_desde_texto_ingesta(texto)
    return lineas, numerar_lineas_referencia_espacial(lineas, ancho=ancho)

def leer_archivo_ingesta(ruta: str | Path) -> str:
    """
    Fix 1 — lectura directa .txt/.md desde disco.
    Solo unifica saltos de línea; no reescribe ni resume el contenido.
    """
    path = Path(ruta)
    return normalizar_saltos_linea(path.read_text(encoding="utf-8", errors="replace"))

def lineas_desde_texto_ingesta(texto: str) -> list[str]:
    """Líneas físicas del texto ingerido (estructura \\n intacta)."""
    t = normalizar_saltos_linea(texto)
    return t.split("\n") if t else []

def normalizar_saltos_linea(texto: str) -> str:
    """Unifica CRLF/CR sin tocar mega-espacios (delimitadores de módulo)."""
    return (texto or "").replace("\r\n", "\n").replace("\r", "\n")

def numerar_lineas_referencia_espacial(lineas: list[str], *, ancho: int = 2) -> str:
    """Fix 2 — inyección espacial [01], [02]… antes de que la IA lea."""
    if not lineas:
        return ""
    w = max(ancho, len(str(len(lineas))))
    return "\n".join(f"[{i:0{w}d}] {ln}" for i, ln in enumerate(lineas, start=1))

def partir_mega_bloques(texto: str) -> list[str]:
    """
    Parte un volcado en módulos del Arquitecto.
    Único delimitador válido: mega-espacio (6+ saltos de línea, con espacios fantasma OK).
    Prohibido partir por guiones bajos, rayas o asteriscos Markdown.
    """
    t = normalizar_saltos_linea(texto).strip()
    if not t:
        return []
    partes = [
        sanitizar_modulo_guillotina(p)
        for p in SEPARADOR_MEGA_ESPACIO.split(t)
        if p.strip()
    ]
    partes = [p for p in partes if p]
    return partes if partes else [sanitizar_modulo_guillotina(t)]

def texto_tiene_abismo_modulo(texto: str, *, min_saltos: int | None = None) -> bool:
    """True si el volcado contiene un foso de 6+ saltos de línea (delimitador mecánico)."""
    n = min_saltos if min_saltos is not None else MEGA_ESPACIO_MIN_SALTOS
    t = normalizar_saltos_linea(texto)
    return bool(re.search(rf"(?:\n[ \t]*){{{n},}}", t))


def partir_modulos_conversacion(texto: str) -> list[str]:
    """
    Parte un volcado en módulos turno (Monarca + IA).
    1) Mega-espacio del Arquitecto (6+ saltos de línea) — corte estricto, sin IA.
    2) Si queda un bloque largo tipo chat Gemini, fronteras pregunta ↔ respuesta IA.
    """
    franjas = partir_mega_bloques(texto)
    if len(franjas) > 1:
        return franjas
    if texto_tiene_abismo_modulo(texto):
        return franjas

    t = franjas[0] if franjas else normalizar_saltos_linea(texto).strip()
    if not t or len(t) < UMBRAL_CHARS_PARTIR_CONVERSACION:
        return franjas
    if not es_conversacion_qa(t):
        return franjas

    segmentos = segmentar_multiples_turnos_gemini(t)
    modulos = _segmentos_a_modulos_turno(segmentos)
    if _modulos_conversacion_plausibles(modulos):
        return modulos

    modulos_linea = _partir_modulo_continuo_por_lineas(t)
    if _modulos_conversacion_plausibles(modulos_linea):
        return modulos_linea

    return franjas


def partir_turnos_en_modulo(texto: str) -> list[str]:
    """
    Turnos naturales dentro de un módulo guillotina ya acotado.
    No re-parte por mega-espacio (el módulo ya es un bloque físico).
    """
    t = sanitizar_modulo_guillotina(normalizar_saltos_linea(texto).strip())
    if not t:
        return []
    if len(t) < UMBRAL_CHARS_PARTIR_CONVERSACION:
        return [t]
    if not es_conversacion_qa(t):
        return [t]

    segmentos = segmentar_multiples_turnos_gemini(t)
    modulos = _segmentos_a_modulos_turno(segmentos)
    if _modulos_conversacion_plausibles(modulos):
        return modulos

    modulos_linea = _partir_modulo_continuo_por_lineas(t)
    if _modulos_conversacion_plausibles(modulos_linea):
        return modulos_linea

    return [t]


def sanitizar_modulo_guillotina(texto: str) -> str:
    """
    Quita líneas vacías (o solo espacios) al inicio y final del módulo aislado.
    La primera letra del usuario debe caer en el índice 1 al numerar para S1.
    """
    t = normalizar_saltos_linea(texto).strip()
    if not t:
        return ""
    lineas = t.split("\n")
    while lineas and not lineas[0].strip():
        lineas.pop(0)
    while lineas and not lineas[-1].strip():
        lineas.pop()
    return "\n".join(lineas)

def segmentar_multiples_turnos_gemini(texto: str) -> list[tuple[str, str]]:
    """Alterna voces en exports continuos (sin mega-espacio ni marcas de rol)."""
    unidades = _unidades_conversacion_gemini(texto.strip())
    if len(unidades) < 2:
        return []

    segmentos: list[tuple[str, str]] = []
    rol_prev: str | None = None
    buffer: list[str] = []
    for unidad in unidades:
        rol = _rol_unidad_conversacion(unidad)
        if rol_prev and rol != rol_prev and buffer:
            segmentos.append((rol_prev, "\n\n".join(buffer)))
            buffer = [unidad]
        else:
            buffer.append(unidad)
        rol_prev = rol
    if buffer and rol_prev:
        segmentos.append((rol_prev, "\n\n".join(buffer)))
    return _fusionar_segmentos_voz_conversacion(segmentos)

def tiene_frontera_ia(texto: str) -> bool:
    """Texto con respuesta IA estructurada (Q&A o monólogo técnico)."""
    return _indice_detonador_ia(texto.split("\n")) is not None
