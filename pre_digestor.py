"""
Pre-digestor — aduana entre pegado manual y cola de ingesta.

V2 (default): guillotina mecánica + Masticador LLM (Ollama) — cero regex en intenciones.
Legacy: modo heuristica (PRE_DIGESTOR_MODO=heuristica) solo para tests/regresión.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from monarca_io import log_terminal

PREFIJO = "[PRE-DIGESTOR]"
PREVIEW_LINEAS = 30

ETAPAS_PRE_DIGESTOR = (
    "Normalizar",
    "Guillotina",
    "Masticador LLM",
    "Poda",
    "Markdown",
    "Cola",
)

MODO_LLM = "llm"
MODO_HEURISTICA = "heuristica"

ProgressPreDigestor = Callable[[str, float, str], None]

SECCION_SALUDO = "saludo"
SECCION_EXPLICACION = "explicacion"
SECCION_PREGUNTA_CIERRE = "pregunta_cierre"

PRE_LEY_OPERATIVA = "LEY_OPERATIVA"
PRE_LLUVIA_IDEAS = "LLUVIA_IDEAS"
PRE_CODIGO_CRISTALIZADO = "CODIGO_CRISTALIZADO"
PRE_GENERAL = "GENERAL"

PATRON_SALUDO_IA = re.compile(
    r"^(?:"
    r"¡?(?:claro|por supuesto|excelente|perfecto|genial|totalmente)|"
    r"aqu[ií] (?:te dejo|tienes|est[aá])|"
    r"here is|here'?s|como tu analista|"
    r"me parece excelente|es una idea excelente|"
    r"vamos a desglosar|en el mundo de la ingenier[ií]a|"
    r"eso suena fascinante|aqu[ií] te doy mi opini[oó]n|"
    r"¡claro! dispara|te escucho"
    r")",
    re.IGNORECASE,
)
PATRON_FIN_CODIGO_PROSA = re.compile(
    r"^(?:"
    r"¿(?:cómo|cómo funcionará|te parece)|"
    r"(?:si en una hora|contador silencioso|el mensaje:)|"
    r"(?:paso \d+:|fragmento de c[oó]digo)|"
    r"(?:#{1,3}\s+\[(?:ARQUITECTO|IA)\])|"
    r"(?:python|py)\s*$"
    r")",
    re.IGNORECASE,
)
PATRON_PREGUNTA_ARQUITECTO_GEMINI = re.compile(
    r"^(?:"
    r"podr[ií]a mandarme|horas cerradas|mmm,|bueno te platico|"
    r"se ve complicado|este incluso podr[ií]a|¿te gustar[ií]a que|"
    r"s[ií], dale\.?$"
    r")",
    re.IGNORECASE,
)
PATRON_PREGUNTA = re.compile(r"[¿?]")
PATRON_MARCADOR_LANG_CHAT = re.compile(
    r"(?im)^(?:Python|python|py|javascript|js|bash|sql)\s*$"
)
PATRON_FRAGMENTO_CODIGO = re.compile(
    r"(?im)^(?:Fragmento de c[oó]digo|```(?:python|py)?)\s*$"
)
_FENCE_RE = re.compile(r"```(?:\w*\s*\n)?.*?```", re.DOTALL)


@dataclass
class FragmentoIA:
    seccion: str
    texto: str

    @property
    def chars(self) -> int:
        return len(self.texto)


@dataclass
class CodigoEncapsulado:
    lenguaje: str
    lineas_totales: int
    chars: int
    sha256: str
    preview: str
    codigo_completo: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "lenguaje": self.lenguaje,
            "lineas_totales": self.lineas_totales,
            "chars": self.chars,
            "sha256": self.sha256,
            "preview": self.preview,
        }


@dataclass
class EnlaceIntencion:
    respuesta_arquitecto: str
    pregunta_cierre: str

    def to_dict(self) -> dict[str, str]:
        return {
            "respuesta_arquitecto": self.respuesta_arquitecto,
            "pregunta_cierre": self.pregunta_cierre,
        }


@dataclass
class BloqueArquitecto:
    prosa: str
    pre_etiqueta: str
    codigo: CodigoEncapsulado | None = None

    @property
    def texto_visible(self) -> str:
        return self.prosa.strip()


@dataclass
class MetaPreDigestor:
    origen: str = "pegado_manual_chat"
    pre_etiqueta: str = PRE_GENERAL
    atajo_codigo_operativo: bool = False
    maletin_efimero: bool = False
    codigo_encapsulado: CodigoEncapsulado | None = None
    enlaces: list[EnlaceIntencion] = field(default_factory=list)
    fragmentos_ia_podados: int = 0
    temas_preliminares: list[str] = field(default_factory=list)
    temas_posibilidad: dict[str, str] = field(default_factory=dict)
    intencion_arquitecto: str = ""
    intencion_dominante: str = ""
    intenciones_verdes: list[str] = field(default_factory=list)
    requiere_revision_s2: bool = False
    perfil_intencion: dict[str, str] = field(default_factory=dict)
    voces: dict[str, str] = field(default_factory=dict)
    radiografia_ia: dict[str, str | float] = field(default_factory=dict)
    contrato_andamiaje: list[dict[str, Any]] = field(default_factory=list)
    ficha_bibliotecario: dict[str, Any] = field(default_factory=dict)
    modulo_guillotina_idx: int = 0
    turno_global_idx: int = 0
    nota_analista: str = (
        "Pre-etiquetado V4 — hint solamente. Código cristalizado en maletín efímero "
        "(solo contexto de variables para Analista; se purga al cerrar unidad)."
    )

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "origen": self.origen,
            "pre_etiqueta": self.pre_etiqueta,
            "atajo_codigo_operativo": self.atajo_codigo_operativo,
            "maletin_efimero": self.maletin_efimero,
            "fragmentos_ia_podados": self.fragmentos_ia_podados,
            "nota_analista": self.nota_analista,
            "supervisores": "s1_inyeccion_espacial,s1_5_pulido_ortografia,s2_clasificador,s3_temas,s3_5_lexicon,s4_ficha_bibliotecario",
        }
        if self.temas_preliminares:
            out["temas_preliminares"] = list(self.temas_preliminares)
        if self.temas_posibilidad:
            out["temas_posibilidad"] = dict(self.temas_posibilidad)
        if self.intencion_arquitecto:
            out["intencion_arquitecto"] = self.intencion_arquitecto
        if self.intencion_dominante:
            out["intencion_dominante"] = self.intencion_dominante
        if self.intenciones_verdes:
            out["intenciones_verdes"] = list(self.intenciones_verdes)
        if self.requiere_revision_s2:
            out["requiere_revision_s2"] = True
        if self.perfil_intencion:
            out["perfil_intencion"] = dict(self.perfil_intencion)
        if self.voces:
            out["voces"] = dict(self.voces)
        if self.radiografia_ia:
            out["radiografia_ia"] = dict(self.radiografia_ia)
        if self.codigo_encapsulado:
            out["codigo_encapsulado"] = self.codigo_encapsulado.to_dict()
        if self.enlaces:
            out["enlaces"] = [e.to_dict() for e in self.enlaces]
        if self.contrato_andamiaje:
            out["contrato_andamiaje"] = list(self.contrato_andamiaje)
        if self.ficha_bibliotecario:
            out["ficha_bibliotecario"] = dict(self.ficha_bibliotecario)
        if self.modulo_guillotina_idx:
            out["modulo_guillotina_idx"] = self.modulo_guillotina_idx
        if self.turno_global_idx:
            out["turno_global_idx"] = self.turno_global_idx
        return out


@dataclass
class UnidadDigerida:
    indice: int
    texto_limpio: str
    texto_crudo: str
    meta: MetaPreDigestor
    codigo_puro_extraido: str = ""

    def __post_init__(self) -> None:
        self.chars_crudo = len(self.texto_crudo)
        self.chars_limpio = len(self.texto_limpio)
        if not self.codigo_puro_extraido and self.meta.codigo_encapsulado:
            self.codigo_puro_extraido = self.meta.codigo_encapsulado.codigo_completo


@dataclass
class ResultadoPreDigestion:
    unidades: list[UnidadDigerida] = field(default_factory=list)
    fuente: str = "pegado"
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.unidades)


def _log(msg: str) -> None:
    log_terminal(f"{PREFIJO} {msg}")


def _reportar(
    on_progreso: ProgressPreDigestor | None,
    paso: str,
    pct: float,
    pendiente: str = "",
) -> None:
    _log(paso)
    if on_progreso is not None:
        on_progreso(paso, max(0.0, min(100.0, pct)), pendiente)


def _normalizar(texto: str) -> str:
    t = (texto or "").replace("\r\n", "\n").replace("\r", "\n")
    # Preservar mega-espacios (6+ \n): delimitadores de módulo del Arquitecto.
    return t.strip()


def _partir_bloques_tematicos(texto: str) -> list[str]:
    """Parte volcados en módulos turno (mega-espacio o chat continuo)."""
    from monarca_pipeline import partir_modulos_conversacion

    return partir_modulos_conversacion(texto)


def partir_turnos_conversacion(texto: str) -> list[str]:
    """
    Guillotina estructural de cola — mega-espacio del Arquitecto únicamente.
    Re-export de la misma regla que usa el Masticador LLM (modo producción).
    """
    from masticador_llm import partir_turnos_conversacion as _partir_turnos

    return _partir_turnos(texto)


def _rol_unidad_gemini(texto: str) -> str:
    from monarca_pipeline import (
        PATRONES_APERTURA_IA,
        PATRON_DETONADOR_IA,
        _puntaje_voz_arquitecto,
        _puntaje_voz_ia,
        contiene_meta_llm,
    )

    t = texto.strip()
    if not t:
        return "usuario"
    primera = t.split("\n", 1)[0].strip()
    if PATRON_DETONADOR_IA.match(primera) or PATRONES_APERTURA_IA.match(primera):
        return "ia"
    if contiene_meta_llm(primera):
        return "ia"
    if PATRON_PREGUNTA_ARQUITECTO_GEMINI.match(primera):
        return "usuario"
    pa = _puntaje_voz_arquitecto(t)
    pi = _puntaje_voz_ia(t)
    if len(t) < 320 and "?" in t and pa >= pi - 0.05:
        return "usuario"
    if pi - pa >= 0.08:
        return "ia"
    return "usuario" if pa >= pi else "ia"


def _fusionar_segmentos_voz(segmentos: list[tuple[str, str]]) -> list[tuple[str, str]]:
    fusionados: list[tuple[str, str]] = []
    for rol, texto in segmentos:
        if fusionados and fusionados[-1][0] == rol:
            prev_rol, prev_txt = fusionados[-1]
            fusionados[-1] = (prev_rol, f"{prev_txt}\n\n{texto}".strip())
        else:
            fusionados.append((rol, texto.strip()))
    return fusionados


def _segmentar_turnos_por_parrafos(texto: str) -> list[tuple[str, str]]:
    """Alterna turnos en exports sin marcas [IA]/[ARQUITECTO]."""
    from monarca_pipeline import segmentar_multiples_turnos_gemini

    return segmentar_multiples_turnos_gemini(texto)


def _texto_mascarado_para_voces(texto: str) -> str:
    """Oculta bloques de código para que `import`/`def` no confundan la detección de voces."""
    out = (texto or "").strip()
    if not out:
        return out
    out = _FENCE_RE.sub("\n\n[[CODIGO_MALETIN]]\n\n", out)
    for _, codigo in sorted(_extraer_bloques_codigo_suelto(out), key=lambda p: len(p[1]), reverse=True):
        if codigo and codigo in out:
            out = out.replace(codigo, "\n\n[[CODIGO_MALETIN]]\n\n", 1)
    return out


def identificar_voces(texto: str) -> list[tuple[str, str]]:
    """Capa 1 — segmentos ordenados (rol, texto) para exports Gemini/Chat."""
    from monarca_pipeline import (
        PATRON_MARCA_IA,
        PATRON_MARCA_USUARIO,
        _dividir_bloques_conversacion,
        _segmentar_bloques_contiguos,
        _segmentar_por_voz,
    )

    t = _normalizar(texto)
    if not t:
        return []

    t_voces = _texto_mascarado_para_voces(t)
    tiene_codigo = "[[CODIGO_MALETIN]]" in t_voces

    if PATRON_MARCA_IA.search(t) or PATRON_MARCA_USUARIO.search(t):
        segmentos: list[tuple[str, str]] = []
        for bloque in _dividir_bloques_conversacion(t_voces):
            segmentos.extend(_segmentar_por_voz(bloque))
    else:
        segmentos = _segmentar_bloques_contiguos(t_voces)

    if not segmentos:
        return [("usuario", t)]

    # Re-anclar segmentos al texto original (con código intacto en su bloque IA/usuario).
    reanchados: list[tuple[str, str]] = []
    for rol, frag in segmentos:
        frag = frag.replace("[[CODIGO_MALETIN]]", "").strip()
        if not frag and tiene_codigo:
            continue
        if frag:
            reanchados.append((rol, frag))
    if not reanchados:
        return [("usuario", t)]
    return reanchados


def _parrafo_es_pregunta(parrafo: str) -> bool:
    p = parrafo.strip()
    if not p:
        return False
    if PATRON_PREGUNTA.search(p):
        return True
    return p.endswith("?")


def _linea_es_saludo_ia(linea: str) -> bool:
    ln = (linea or "").strip()
    if not ln:
        return False
    if PATRON_SALUDO_IA.match(ln):
        return True
    from monarca_pipeline import contiene_meta_llm

    return contiene_meta_llm(ln) and len(ln) < 220


def _parrafo_es_saludo(parrafo: str) -> bool:
    p = parrafo.strip()
    if not p:
        return False
    primera = p.split("\n", 1)[0].strip()
    if _linea_es_saludo_ia(primera):
        return True
    if len(p) <= 280 and PATRON_SALUDO_IA.match(p):
        return True
    return False


def diseccionar_ia(bloque: str) -> list[FragmentoIA]:
    """Radiografía IA: saludo / explicación / pregunta_cierre."""
    t = bloque.strip()
    if not t:
        return []

    lineas = t.split("\n")
    saludos_linea: list[str] = []
    idx_linea = 0
    while idx_linea < len(lineas) and _linea_es_saludo_ia(lineas[idx_linea]):
        saludos_linea.append(lineas[idx_linea].strip())
        idx_linea += 1
    if saludos_linea:
        t = "\n".join(lineas[idx_linea:]).strip()

    parrafos = [p.strip() for p in re.split(r"\n\s*\n", t) if p.strip()]
    if not parrafos:
        parrafos = [ln.strip() for ln in t.splitlines() if ln.strip()]

    saludos: list[str] = list(saludos_linea)
    preguntas: list[str] = []
    explicacion: list[str] = []

    idx = 0
    while idx < len(parrafos) and _parrafo_es_saludo(parrafos[idx]):
        saludos.append(parrafos[idx])
        idx += 1

    jdx = len(parrafos)
    while jdx > idx and _parrafo_es_pregunta(parrafos[jdx - 1]):
        preguntas.insert(0, parrafos[jdx - 1])
        jdx -= 1

    explicacion = parrafos[idx:jdx]

    fragmentos: list[FragmentoIA] = []
    if saludos:
        fragmentos.append(
            FragmentoIA(SECCION_SALUDO, "\n\n".join(saludos))
        )
    if explicacion:
        fragmentos.append(
            FragmentoIA(SECCION_EXPLICACION, "\n\n".join(explicacion))
        )
    if preguntas:
        fragmentos.append(
            FragmentoIA(SECCION_PREGUNTA_CIERRE, "\n\n".join(preguntas))
        )

    if not fragmentos:
        fragmentos.append(FragmentoIA(SECCION_EXPLICACION, bloque.strip()))
    return fragmentos


def podar_fragmentos_ia(fragmentos: list[FragmentoIA]) -> tuple[list[FragmentoIA], int]:
    """Elimina saludos; retorna (conservados, cantidad_podada)."""
    podados = 0
    conservados: list[FragmentoIA] = []
    for frag in fragmentos:
        if frag.seccion == SECCION_SALUDO:
            podados += 1
            continue
        conservados.append(frag)
    return conservados, podados


def encapsular_codigo(lenguaje: str, codigo: str) -> CodigoEncapsulado:
    codigo = codigo.strip()
    lineas = codigo.splitlines()
    preview = "\n".join(lineas[:PREVIEW_LINEAS])
    sha = hashlib.sha256(codigo.encode("utf-8")).hexdigest()[:16]
    return CodigoEncapsulado(
        lenguaje=(lenguaje or "python").strip() or "python",
        lineas_totales=len(lineas),
        chars=len(codigo),
        sha256=sha,
        preview=preview,
        codigo_completo=codigo,
    )


def pre_etiquetar_arquitecto(texto: str, *, ligero: bool = False) -> BloqueArquitecto:
    """Capa 2 — clasifica prosa del Arquitecto y encapsula código operativo."""
    from monarca_pipeline import PATRON_DECISION_OPERATIVA

    t = texto.strip()
    if ligero:
        if PATRON_DECISION_OPERATIVA.search(t):
            return BloqueArquitecto(t, PRE_LEY_OPERATIVA, None)
        if re.search(
            r"(?:script debe|WebSocket|diferencial en tiempo real|NETO se pone en verde|"
            r"umbral configurado|regla de oro)",
            t,
            re.I,
        ):
            return BloqueArquitecto(t, PRE_LEY_OPERATIVA, None)
        if re.search(r"\[BRAINSTORM|lluvia de ideas|ideas sueltas", t, re.I):
            return BloqueArquitecto(t, PRE_LLUVIA_IDEAS, None)
        return BloqueArquitecto(t, PRE_GENERAL, None)

    from separador_tierras import (
        bloque_codigo_es_operativo,
        separar_tierras,
        texto_es_codigo_puro_operativo,
    )

    sep = separar_tierras(t)
    bloques_op = [b for b in sep.bloques_codigo if bloque_codigo_es_operativo(b)]
    prosa = sep.texto_plano.strip()

    codigo_meta: CodigoEncapsulado | None = None
    if bloques_op:
        principal = max(bloques_op, key=lambda b: len(b.codigo))
        codigo_meta = encapsular_codigo(principal.lenguaje, principal.codigo)

    chars_codigo = sum(len(b.codigo) for b in bloques_op)
    dominante = bool(bloques_op) and (
        texto_es_codigo_puro_operativo(t)
        or (chars_codigo >= 400 and chars_codigo / max(len(t), 1) >= 0.35)
    )

    if dominante:
        if prosa and len(prosa) >= 40:
            return BloqueArquitecto(prosa, PRE_LEY_OPERATIVA, codigo_meta)
        if not prosa and codigo_meta:
            prosa = (
                f"Cristalización operativa {codigo_meta.lenguaje} "
                f"(~{codigo_meta.chars} chars, sha {codigo_meta.sha256}). "
                "Ignorar sintaxis; evaluar intención en prosa adjacente si existe."
            )
        return BloqueArquitecto(prosa, PRE_CODIGO_CRISTALIZADO, codigo_meta)

    if PATRON_DECISION_OPERATIVA.search(t) or PATRON_DECISION_OPERATIVA.search(prosa):
        return BloqueArquitecto(prosa or t, PRE_LEY_OPERATIVA, codigo_meta)

    if re.search(r"\[BRAINSTORM|lluvia de ideas|ideas sueltas", t, re.I):
        return BloqueArquitecto(prosa or t, PRE_LLUVIA_IDEAS, codigo_meta)

    if codigo_meta and chars_codigo >= 200:
        etiqueta = PRE_CODIGO_CRISTALIZADO
    else:
        etiqueta = PRE_GENERAL

    return BloqueArquitecto(prosa or t, etiqueta, codigo_meta)


def _deduplicar_parrafos(texto: str) -> str:
    """Elimina párrafos repetidos (común en exports de chat)."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", (texto or "").strip()) if p.strip()]
    out: list[str] = []
    vistos: set[str] = set()
    for p in paras:
        clave = re.sub(r"\s+", " ", p.lower())[:480]
        if clave in vistos:
            continue
        vistos.add(clave)
        out.append(p)
    return "\n\n".join(out)


def _quitar_codigo_conocido(texto: str, codigo: str) -> str:
    """Elimina bloques ya extraídos al maletín (sin re-escanear con Separador)."""
    if not codigo or len(codigo) < 80:
        return texto
    out = texto
    if codigo in out:
        out = out.replace(codigo, "")
    return out


def limpiar_codigo_embebido(
    texto: str,
    *,
    codigo_ref: str = "",
    deduplicar: bool = True,
) -> str:
    """Quita bloques Python/``` del texto de prosa — ruta rápida (sin separar_tierras)."""
    from separador_tierras import _linea_parece_codigo

    t = (texto or "").strip()
    if not t:
        return ""
    t = _FENCE_RE.sub("", t)
    t = _quitar_codigo_conocido(t, codigo_ref)

    lineas: list[str] = []
    omitir_codigo = False
    for ln in t.splitlines():
        stripped = ln.strip()
        if PATRON_MARCADOR_LANG_CHAT.match(stripped) or PATRON_FRAGMENTO_CODIGO.match(
            stripped
        ):
            omitir_codigo = True
            continue
        if omitir_codigo:
            if not stripped:
                continue
            if _linea_parece_codigo(ln):
                continue
            omitir_codigo = False
        lineas.append(ln)

    limpio = "\n".join(lineas)
    limpio = re.sub(r"(?im)^# \(No olvides incluir[^\n]*\n?", "", limpio)
    limpio = re.sub(r"\n{3,}", "\n\n", limpio).strip()
    if deduplicar:
        return _deduplicar_parrafos(limpio)
    return limpio


def _extraer_bloques_codigo_suelto(texto: str) -> list[tuple[str, str]]:
    """
    Extrae bloques operativos de exports Gemini (`Python\\nimport...`, fences, suelto).
    Captura el bloque completo hasta cambio claro de prosa — no se detiene en líneas vacías.
    """
    from separador_tierras import _linea_parece_codigo, bloque_codigo_es_operativo, BloqueCodigo

    t = (texto or "").strip()
    if not t:
        return []

    hallados: list[tuple[str, str]] = []

    for coincidencia in _FENCE_RE.finditer(t):
        cuerpo = coincidencia.group(0)
        inner = re.sub(r"^```\w*\s*\n?", "", cuerpo)
        inner = re.sub(r"\n?```$", "", inner, flags=re.M).strip()
        if len(inner) >= 80:
            hallados.append(("python", inner))

    lineas = t.split("\n")
    i = 0
    while i < len(lineas):
        stripped = lineas[i].strip()
        if not (
            PATRON_MARCADOR_LANG_CHAT.match(stripped)
            or PATRON_FRAGMENTO_CODIGO.match(stripped)
        ):
            i += 1
            continue

        lenguaje = stripped.lower()
        if lenguaje in ("py", "python", "fragmento de código", "fragmento de codigo"):
            lenguaje = "python"
        elif lenguaje.startswith("```"):
            lenguaje = "python"
        i += 1

        code_lines: list[str] = []
        vacias_seguidas = 0
        while i < len(lineas):
            ln = lineas[i]
            st = ln.strip()
            if st and PATRON_FIN_CODIGO_PROSA.match(st) and code_lines:
                break
            if st and PATRON_PREGUNTA_ARQUITECTO_GEMINI.match(st) and code_lines:
                break
            if not st:
                vacias_seguidas += 1
                if vacias_seguidas <= 3 and code_lines:
                    code_lines.append(ln)
                    i += 1
                    continue
                if vacias_seguidas > 3 and code_lines:
                    break
                i += 1
                continue
            vacias_seguidas = 0
            if _linea_parece_codigo(ln) or (code_lines and st.startswith("#")):
                code_lines.append(ln)
                i += 1
                continue
            if not code_lines:
                break
            if st.endswith("?") and len(st) < 240:
                break
            if len(st) > 40 and not _linea_parece_codigo(ln):
                break
            code_lines.append(ln)
            i += 1

        codigo = "\n".join(code_lines).strip()
        bloque = BloqueCodigo(
            indice=len(hallados),
            lenguaje=lenguaje or "python",
            codigo=codigo,
        )
        if bloque_codigo_es_operativo(bloque):
            hallados.append((bloque.lenguaje, codigo))

    return hallados


def extraer_codigo_global(texto: str) -> tuple[CodigoEncapsulado | None, int]:
    """
    Escanea el documento completo (chat IA con `Python\\nimport...`, fences, código suelto).
    Consolida candidatos de todos los extractores y elige el bloque operativo más largo.
    Devuelve (encapsulado del bloque principal, bloques duplicados omitidos).
    """
    candidatos: list[tuple[str, str]] = list(_extraer_bloques_codigo_suelto(texto))

    from separador_tierras import bloque_codigo_es_operativo, separar_tierras

    sep = separar_tierras(texto)
    for bloque in sep.bloques_codigo:
        if bloque_codigo_es_operativo(bloque):
            candidatos.append((bloque.lenguaje, bloque.codigo))

    if not candidatos:
        return None, 0

    unicos: dict[str, tuple[str, str]] = {}
    for lang, codigo in candidatos:
        sha = hashlib.sha256(codigo.encode("utf-8")).hexdigest()[:16]
        prev = unicos.get(sha)
        if not prev or len(codigo) > len(prev[1]):
            unicos[sha] = (lang, codigo)

    lang, codigo = max(unicos.values(), key=lambda par: len(par[1]))
    omitidos = max(0, len(candidatos) - len(unicos))
    return encapsular_codigo(lang, codigo), omitidos


def _aplicar_limpieza_codigo(
    fragmentos_ia: list[FragmentoIA],
    bloques_arquitecto: list[BloqueArquitecto],
    codigo_global: CodigoEncapsulado | None,
    on_progreso: ProgressPreDigestor | None = None,
) -> tuple[list[FragmentoIA], list[BloqueArquitecto]]:
    """Poda código embebido de fragmentos IA/arquitecto y adjunta maletín global."""
    codigo_ref = (
        codigo_global.codigo_completo if codigo_global else ""
    )
    total = len(fragmentos_ia) + len(bloques_arquitecto)
    paso = 0

    frags: list[FragmentoIA] = []
    for frag in fragmentos_ia:
        paso += 1
        pct = 72.0 + (10.0 * paso / max(1, total))
        _reportar(
            on_progreso,
            f"Poda IA · {frag.seccion} · fragmento {paso}/{total}",
            pct,
            "Siguiente: poda bloques Arquitecto" if paso < total else "Siguiente: deduplicar prosa",
        )
        limpio = limpiar_codigo_embebido(
            frag.texto, codigo_ref=codigo_ref, deduplicar=False
        )
        if limpio:
            frags.append(FragmentoIA(frag.seccion, limpio))

    bloques: list[BloqueArquitecto] = []
    for bloque in bloques_arquitecto:
        paso += 1
        pct = 72.0 + (10.0 * paso / max(1, total))
        _reportar(
            on_progreso,
            f"Poda Arquitecto · {bloque.pre_etiqueta} · {paso}/{total}",
            pct,
            "Siguiente: deduplicar prosa global",
        )
        prosa = limpiar_codigo_embebido(
            bloque.prosa, codigo_ref=codigo_ref, deduplicar=False
        )
        codigo = bloque.codigo
        if codigo_global and (not codigo or codigo_global.chars > codigo.chars):
            codigo = codigo_global
        if prosa or codigo:
            bloques.append(BloqueArquitecto(prosa, bloque.pre_etiqueta, codigo))

    _reportar(
        on_progreso,
        "Deduplicación global de párrafos…",
        84.0,
        "Siguiente: Markdown predigerido",
    )
    frags = [
        FragmentoIA(f.seccion, _deduplicar_parrafos(f.texto)) for f in frags if f.texto.strip()
    ]
    bloques = [
        BloqueArquitecto(_deduplicar_parrafos(b.prosa), b.pre_etiqueta, b.codigo)
        for b in bloques
        if b.prosa.strip() or b.codigo
    ]

    if codigo_global and not any(b.codigo for b in bloques) and codigo_global.chars >= 400:
        resumen = (
            f"Cristalización operativa {codigo_global.lenguaje} "
            f"(~{codigo_global.chars} chars, sha {codigo_global.sha256}). "
            "Código extraído del chat IA — evaluar intención en prosa adjacente."
        )
        bloques.append(BloqueArquitecto(resumen, PRE_CODIGO_CRISTALIZADO, codigo_global))

    return frags, bloques


def _es_respuesta_corta(texto: str) -> bool:
    from hilo_sesion import es_respuesta_corta_hilo

    return es_respuesta_corta_hilo(texto)


def _ultima_pregunta_cierre(fragmentos_ia: list[FragmentoIA]) -> str:
    for frag in reversed(fragmentos_ia):
        if frag.seccion == SECCION_PREGUNTA_CIERRE:
            return frag.texto.strip()
    return ""


def _modo_pre_digestor(modo: str | None) -> str:
    elegido = (modo or os.environ.get("PRE_DIGESTOR_MODO") or MODO_LLM).strip().lower()
    if elegido not in (MODO_LLM, MODO_HEURISTICA):
        return MODO_LLM
    return elegido


def _anotar_contrato_andamiaje(
    contrato: list[dict[str, Any]],
    cabecera: str,
    *,
    destino: str = "telemetria",
    inline: bool = False,
) -> None:
    """Registra cabecera exacta para purga contractual en persistencia."""
    cab = (cabecera or "").strip()
    if not cab:
        return
    if any(c.get("cabecera") == cab for c in contrato):
        return
    contrato.append({"cabecera": cab, "destino": destino, "inline": inline})


def ensamblar_unidad_desde_turno_pre(
    turno_crudo: str,
    pre: Any,
    *,
    fuente: str,
    indice: int,
    podado_saludo: bool = False,
) -> UnidadDigerida:
    """Ensambla Markdown + META desde pre-etiquetado LLM (un turno = una unidad de cola)."""
    from masticador_llm import TurnoPreEtiquetado

    if not isinstance(pre, dict):
        pre = TurnoPreEtiquetado()

    temas = list(pre.get("temas_preliminares") or ["#General"])
    intencion = str(pre.get("intencion_arquitecto") or "idea")
    dominante = str(pre.get("intencion_dominante") or intencion)
    perfil = dict(pre.get("perfil_intencion") or {})
    voces = dict(pre.get("voces") or {})
    radio = dict(pre.get("radiografia_ia") or {})
    texto_arq = str(
        pre.get("texto_arquitecto_limpio") or voces.get("texto_arquitecto") or ""
    ).strip()
    codigo_raw = str(pre.get("codigo_cristalizado") or "").strip()
    ref = str(pre.get("referencia_contexto") or "").strip()
    responde_a = str(pre.get("responde_a") or "").strip()

    codigo_principal: CodigoEncapsulado | None = None
    if codigo_raw:
        codigo_principal = encapsular_codigo("python", codigo_raw)
    elif intencion == "codigo_cristalizado" and texto_arq:
        codigo_principal = encapsular_codigo("python", texto_arq)
        texto_arq = ""

    partes: list[str] = []
    contrato: list[dict[str, Any]] = []
    cab_s1 = "### [S1 · INYECCIÓN ESPACIAL · ÍNDICE LÍNEA]"
    partes.append(cab_s1)
    _anotar_contrato_andamiaje(contrato, cab_s1)
    if voces.get("texto_arquitecto"):
        partes.append(f"**Monarca:** {str(voces['texto_arquitecto'])}")
        _anotar_contrato_andamiaje(contrato, "**Monarca:**", inline=True)
    if voces.get("texto_ia"):
        partes.append(f"**IA (crudo turno):** {str(voces['texto_ia'])}")
        _anotar_contrato_andamiaje(contrato, "**IA (crudo turno):**", inline=True)

    if perfil:
        from perfil_posibilidad import (
            formatear_perfil_posibilidad,
            intenciones_verdes,
            requiere_revision_perfil,
            resumen_verdes_amarillos,
        )

        cab_s2 = "### [S2 · POSIBILIDAD INTENCIÓN MONARCA · SEMÁFORO · NO VEREDICTO]"
        partes.append(cab_s2)
        _anotar_contrato_andamiaje(contrato, cab_s2)
        partes.append(formatear_perfil_posibilidad(perfil))
        verdes = intenciones_verdes(perfil)
        if len(verdes) > 1:
            linea_verdes = f"Verdes múltiples: **{', '.join(verdes)}** — analizar ambas lecturas."
            partes.append(linea_verdes)
            _anotar_contrato_andamiaje(contrato, "Verdes múltiples:", inline=True)
        if requiere_revision_perfil(perfil):
            linea_amar = f"Revisar amarillos: {resumen_verdes_amarillos(perfil)}"
            partes.append(linea_amar)
            _anotar_contrato_andamiaje(contrato, "Revisar amarillos:", inline=True)
        partes.append(f"Dominante hint: **{dominante}**")
        _anotar_contrato_andamiaje(contrato, "Dominante hint:", inline=True)

    cab_s3 = "### [S3 · TEMAS PRELIMINARES · NO VEREDICTO FINAL]"
    partes.append(cab_s3)
    _anotar_contrato_andamiaje(contrato, cab_s3)
    temas_pos = dict(pre.get("temas_posibilidad") or {})
    if temas_pos:
        partes.append(
            ", ".join(f"{t} ({c})" for t, c in temas_pos.items() if c != "rojo")
        )
    else:
        partes.append(", ".join(temas))
    hint_supervisores = (
        "_Hints de los tres supervisores — el Analista Principal decide etiqueta y destino._"
    )
    partes.append(hint_supervisores)
    _anotar_contrato_andamiaje(contrato, hint_supervisores, inline=True)

    if texto_arq:
        etiqueta_ui = dominante.upper().replace("_", " ")
        cab_arq = f"### [ARQUITECTO · {etiqueta_ui}]"
        partes.append(cab_arq)
        partes.append(texto_arq)

    enlaces: list[EnlaceIntencion] = []
    if dominante in ("respuesta", "confirmacion_negacion") and texto_arq:
        referencia = ref or str(radio.get("pregunta_cierre") or "")
        cab_enc = "### [ARQUITECTO · RESPUESTA · ENCADENAMIENTO]"
        partes.append(cab_enc)
        _anotar_contrato_andamiaje(contrato, cab_enc)
        if referencia:
            partes.append(f"→ Responde a: {referencia}")
        if responde_a:
            partes.append(f"Encadenamiento: `{responde_a}`")
        if referencia:
            enlaces.append(EnlaceIntencion(texto_arq, referencia))

    explicacion = str(radio.get("explicacion_util") or "").strip()
    texto_ia_completo = str(voces.get("texto_ia") or "").strip()
    if explicacion:
        peso_exp = radio.get("peso_explicacion")
        sufijo = f" · peso {peso_exp}%" if peso_exp else ""
        cab_exp = f"### [IA · EXPLICACION_UTIL · CONTEXTO{sufijo}]"
        partes.append(cab_exp)
        _anotar_contrato_andamiaje(contrato, cab_exp)
        partes.append(explicacion)

    if texto_ia_completo and len(texto_ia_completo) > len(explicacion) + 120:
        cab_tc = "### [IA · TEXTO COMPLETO TURNO]"
        partes.append(cab_tc)
        _anotar_contrato_andamiaje(contrato, cab_tc)
        partes.append(texto_ia_completo)

    pregunta = str(radio.get("pregunta_cierre") or "").strip()
    if pregunta:
        peso_pre = radio.get("peso_pregunta")
        sufijo = f" · peso {peso_pre}%" if peso_pre else ""
        cab_pre = f"### [IA · PREGUNTA_CIERRE{sufijo}]"
        partes.append(cab_pre)
        _anotar_contrato_andamiaje(contrato, cab_pre)
        partes.append(pregunta)

    if codigo_principal:
        cab_cod = "### [ARQUITECTO · CODIGO_CRISTALIZADO · MALETÍN]"
        partes.append(cab_cod)
        _anotar_contrato_andamiaje(contrato, cab_cod)
        partes.append(
            f"Cristalización operativa (~{codigo_principal.chars} chars, "
            f"sha {codigo_principal.sha256})."
        )

    if intencion == "codigo_cristalizado" or dominante == "codigo_cristalizado" or (
        codigo_principal and codigo_principal.chars >= 400
    ):
        pre_etiqueta = PRE_CODIGO_CRISTALIZADO
    elif dominante == "pregunta" or intencion == "orden":
        pre_etiqueta = PRE_LLUVIA_IDEAS
    elif dominante == "idea" or intencion == "idea":
        pre_etiqueta = PRE_LLUVIA_IDEAS
    else:
        pre_etiqueta = PRE_GENERAL

    radio_meta: dict[str, str | float] = {}
    for k, v in radio.items():
        if k == "saludo_basura":
            continue
        if v:
            radio_meta[k] = v
    if podado_saludo or radio.get("saludo_basura"):
        radio_meta["saludo_basura_podado"] = "true"

    meta = MetaPreDigestor(
        origen=fuente,
        pre_etiqueta=pre_etiqueta,
        atajo_codigo_operativo=False,
        maletin_efimero=bool(codigo_principal and codigo_principal.chars >= 400),
        codigo_encapsulado=codigo_principal,
        enlaces=enlaces,
        fragmentos_ia_podados=1 if podado_saludo or radio.get("saludo_basura") else 0,
        temas_preliminares=temas,
        temas_posibilidad=dict(pre.get("temas_posibilidad") or {}),
        intencion_arquitecto=intencion,
        intencion_dominante=dominante,
        intenciones_verdes=list(pre.get("intenciones_verdes") or []),
        requiere_revision_s2=bool(pre.get("requiere_revision_s2")),
        perfil_intencion=perfil,
        voces=voces,
        radiografia_ia=radio_meta,
        contrato_andamiaje=contrato,
        ficha_bibliotecario=dict(pre.get("ficha_bibliotecario") or {}),
    )

    cuerpo = "\n\n".join(partes).strip()
    texto_limpio = f"{_render_frontmatter(meta, masticador_v4=True)}\n\n{cuerpo}".strip()
    codigo_puro = codigo_principal.codigo_completo if codigo_principal else ""
    return UnidadDigerida(
        indice=indice,
        texto_limpio=texto_limpio,
        texto_crudo=turno_crudo,
        meta=meta,
        codigo_puro_extraido=codigo_puro,
    )


def _unidad_metadatos_accidental(crudo: str, fuente: str) -> UnidadDigerida:
    """Pegado accidental de YAML/META del pipeline → una unidad Compostera sin Ollama."""
    paquete = {
        "voces": {"texto_arquitecto": crudo.strip()[:3000], "texto_ia": ""},
        "temas_preliminares": ["#General"],
        "perfil_intencion": {
            "pregunta": "rojo",
            "idea": "rojo",
            "respuesta": "rojo",
            "confirmacion_negacion": "rojo",
        },
        "intencion_dominante": "basura_irreconocible",
        "intencion_arquitecto": "idea",
        "radiografia_ia": {},
    }
    return ensamblar_unidad_desde_turno_pre(
        crudo,
        paquete,
        fuente=fuente,
        indice=1,
    )


def ensamblar_unidad_desde_masticado(
    masticado: Any,
    *,
    texto_crudo: str,
    fuente: str,
    indice: int,
) -> UnidadDigerida:
    """Compat: ensambla la primera unidad del resultado masticado (un turno)."""
    if masticado.turnos:
        turno_crudo, pre = masticado.turnos[0]
        podado = bool((pre.get("radiografia_ia") or {}).get("saludo_basura"))
        return ensamblar_unidad_desde_turno_pre(
            turno_crudo,
            pre,
            fuente=fuente,
            indice=indice,
            podado_saludo=podado,
        )
    return ensamblar_unidad_desde_turno_pre(
        texto_crudo,
        {},
        fuente=fuente,
        indice=indice,
    )


def _render_frontmatter(meta: MetaPreDigestor, *, masticador_v4: bool = False) -> str:
    d = meta.to_dict()
    lineas = ["---", "META_PRE_DIGESTOR:"]
    lineas.append(f'  origen: "{d["origen"]}"')
    lineas.append(f'  pre_etiqueta: "{d["pre_etiqueta"]}"')
    lineas.append(f'  atajo_codigo_operativo: {"true" if d["atajo_codigo_operativo"] else "false"}')
    lineas.append(f'  maletin_efimero: {"true" if d.get("maletin_efimero") else "false"}')
    if masticador_v4:
        lineas.append("  masticador_v4: true")
        lineas.append(
            '  supervisores: "s1_inyeccion_espacial,s1_5_pulido_ortografia,s2_clasificador,s3_temas,s3_5_lexicon,s4_ficha_bibliotecario"'
        )
    if meta.temas_preliminares:
        temas_yaml = ", ".join(f'"{t}"' for t in meta.temas_preliminares[:6])
        lineas.append(f"  temas_preliminares: [{temas_yaml}]")
    if meta.intencion_dominante:
        lineas.append(f'  intencion_dominante: "{meta.intencion_dominante}"')
    if meta.intencion_arquitecto:
        lineas.append(f'  intencion_arquitecto: "{meta.intencion_arquitecto}"')
    if meta.perfil_intencion:
        lineas.append("  perfil_intencion:")
        from perfil_posibilidad import CLAVES_PERFIL

        for clave in CLAVES_PERFIL:
            if clave in meta.perfil_intencion:
                lineas.append(f"    {clave}: {meta.perfil_intencion[clave]}")
    if meta.radiografia_ia:
        lineas.append("  radiografia_ia:")
        for clave, valor in meta.radiografia_ia.items():
            if valor:
                if isinstance(valor, (int, float)):
                    lineas.append(f"    {clave}: {valor}")
                else:
                    lineas.append(f'    {clave}: "{str(valor).replace(chr(34), chr(39))}"')
    if meta.nota_analista:
        lineas.append(f'  nota_analista: "{meta.nota_analista[:180]}"')
    ficha = meta.ficha_bibliotecario or d.get("ficha_bibliotecario")
    if ficha:
        lineas.append("  ficha_bibliotecario:")
        for key in ("titulo", "etiqueta_primaria", "tipo_documento", "resumen_bibliotecario"):
            val = ficha.get(key)
            if val:
                lineas.append(f'    {key}: "{str(val).replace(chr(34), chr(39))[:500]}"')
        ents = ficha.get("entidades_clave")
        if isinstance(ents, list) and ents:
            items = ", ".join(f'"{str(e)}"' for e in ents[:8])
            lineas.append(f"    entidades_clave: [{items}]")
    if d.get("fragmentos_ia_podados"):
        lineas.append(f'  fragmentos_ia_podados: {d["fragmentos_ia_podados"]}')

    enc = d.get("codigo_encapsulado")
    if enc:
        lineas.append("  codigo_encapsulado:")
        lineas.append(f'    lenguaje: "{enc["lenguaje"]}"')
        lineas.append(f'    lineas_totales: {enc["lineas_totales"]}')
        lineas.append(f'    chars: {enc["chars"]}')
        lineas.append(f'    sha256: "{enc["sha256"]}"')
        lineas.append("    preview: |")
        for ln in enc["preview"].splitlines():
            lineas.append(f"      {ln}")

    enlaces = d.get("enlaces") or []
    if enlaces:
        lineas.append("  enlaces:")
        for en in enlaces:
            lineas.append("    - respuesta_arquitecto: >")
            for ln in en["respuesta_arquitecto"].splitlines():
                lineas.append(f"        {ln}")
            lineas.append("      pregunta_cierre: >")
            for ln in en["pregunta_cierre"].splitlines():
                lineas.append(f"        {ln}")

    lineas.append("---")
    return "\n".join(lineas)


def _render_cuerpo(
    bloques_arquitecto: list[BloqueArquitecto],
    fragmentos_ia: list[FragmentoIA],
    enlaces: list[EnlaceIntencion],
) -> str:
    partes: list[str] = []

    for enlace in enlaces:
        partes.append("### [CONTEXTO · ENLACE APROBACIÓN]")
        partes.append(f"Respuesta: {enlace.respuesta_arquitecto}")
        partes.append(f"Referencia: {enlace.pregunta_cierre}")

    for bloque in bloques_arquitecto:
        if not bloque.texto_visible:
            continue
        partes.append(f"### [ARQUITECTO · {bloque.pre_etiqueta}]")
        partes.append(bloque.texto_visible)

    for frag in fragmentos_ia:
        if frag.seccion == SECCION_EXPLICACION:
            partes.append("### [CONTEXTO IA · EXPLICACIÓN]")
            partes.append(frag.texto)
        elif frag.seccion == SECCION_PREGUNTA_CIERRE:
            partes.append("### [CONTEXTO IA · PREGUNTA_CIERRE]")
            partes.append(frag.texto)

    return "\n\n".join(partes).strip()


def estandarizar_unidad(
    *,
    texto_crudo: str,
    bloques_arquitecto: list[BloqueArquitecto],
    fragmentos_ia: list[FragmentoIA],
    enlaces: list[EnlaceIntencion],
    meta_base: MetaPreDigestor,
    codigo_global: CodigoEncapsulado | None = None,
    indice: int = 1,
) -> UnidadDigerida:
    """Capa 3 — Markdown predigerido con contrato machine-readable."""
    pre_etiquetas = [b.pre_etiqueta for b in bloques_arquitecto if b.pre_etiqueta]
    codigos = [b.codigo for b in bloques_arquitecto if b.codigo]
    if codigo_global:
        codigos.append(codigo_global)
    codigo_principal = max(codigos, key=lambda c: c.chars) if codigos else None

    if codigo_principal and codigo_principal.chars >= 400:
        pre_etiqueta = PRE_CODIGO_CRISTALIZADO
    elif PRE_LEY_OPERATIVA in pre_etiquetas:
        pre_etiqueta = PRE_LEY_OPERATIVA
    elif PRE_LLUVIA_IDEAS in pre_etiquetas:
        pre_etiqueta = PRE_LLUVIA_IDEAS
    elif PRE_CODIGO_CRISTALIZADO in pre_etiquetas:
        pre_etiqueta = PRE_CODIGO_CRISTALIZADO
    else:
        pre_etiqueta = pre_etiquetas[0] if pre_etiquetas else PRE_GENERAL

    meta = MetaPreDigestor(
        origen=meta_base.origen,
        pre_etiqueta=pre_etiqueta,
        atajo_codigo_operativo=False,
        maletin_efimero=bool(codigo_principal and codigo_principal.chars >= 400),
        codigo_encapsulado=codigo_principal,
        enlaces=list(enlaces),
        fragmentos_ia_podados=meta_base.fragmentos_ia_podados,
    )

    cuerpo = _render_cuerpo(bloques_arquitecto, fragmentos_ia, enlaces)
    texto_limpio = f"{_render_frontmatter(meta)}\n\n{cuerpo}".strip()
    codigo_puro = codigo_principal.codigo_completo if codigo_principal else ""
    return UnidadDigerida(
        indice=indice,
        texto_limpio=texto_limpio,
        texto_crudo=texto_crudo,
        meta=meta,
        codigo_puro_extraido=codigo_puro,
    )


def _pre_digestar_bloque_llm(
    crudo: str,
    *,
    fuente: str,
    indice: int,
    on_progreso: ProgressPreDigestor | None,
    pct_base: float,
    pct_span: float,
    etiqueta_bloque: str = "",
    llamar_ollama: Any = None,
) -> tuple[UnidadDigerida, int, int]:
    """Un módulo ya acotado → desollar → S1–S3 (sin re-guillotinar)."""
    from masticador_llm import ResultadoMasticado, masticar_texto_llm

    prefijo = f"{etiqueta_bloque} · " if etiqueta_bloque else ""

    def _pct(local: float) -> float:
        return pct_base + pct_span * (local / 100.0)

    def _avisar_masticador(paso: str, pct: float, pendiente: str = "") -> None:
        _reportar(on_progreso, f"{prefijo}{paso}", _pct(pct), pendiente)

    _reportar(
        on_progreso,
        f"{prefijo}Desollado · {len(crudo):,} chars",
        _pct(8.0),
        "Siguiente: S1 → S2 → S3",
    )
    prosa, codigo_mod, _ = _desollar_codigo_antes_supervisores(crudo)
    _reportar(
        on_progreso,
        f"{prefijo}Masticador LLM · {len(prosa):,} chars prosa",
        _pct(14.0),
        "Supervisores sobre carne (sin script)",
    )
    masticado = masticar_texto_llm(
        prosa,
        on_progreso=_avisar_masticador,
        llamar_ollama=llamar_ollama,
        guillotinar=False,
    )
    if not isinstance(masticado, ResultadoMasticado) or not masticado.turnos:
        raise ValueError(f"{prefijo}Masticador LLM no devolvió turnos")

    _reportar(
        on_progreso,
        f"{prefijo}Ensamblando Markdown · {len(masticado.turnos)} turno(s)",
        _pct(92.0),
        "Siguiente: encolar",
    )
    unidad = ensamblar_unidad_desde_masticado(
        masticado,
        texto_crudo=crudo,
        fuente=fuente,
        indice=indice,
    )
    if codigo_mod:
        _vincular_maletin_global(unidad, codigo_mod)
    return unidad, len(masticado.turnos), 0


UMBRAL_MALETIN_GLOBAL = 400


def _ensamblar_unidad_codigo_global(
    codigo_global: CodigoEncapsulado,
    *,
    fuente: str,
    indice: int,
) -> UnidadDigerida:
    """Unidad pre-guillotina — cristalización en maletín efímero (sin atajo Traductor)."""
    meta = MetaPreDigestor(
        origen=fuente,
        pre_etiqueta=PRE_CODIGO_CRISTALIZADO,
        atajo_codigo_operativo=False,
        maletin_efimero=True,
        codigo_encapsulado=codigo_global,
        temas_preliminares=["#General"],
        intencion_arquitecto="codigo_cristalizado",
        intencion_dominante="codigo_cristalizado",
        perfil_intencion={
            "pregunta": "rojo",
            "idea": "verde",
            "respuesta": "rojo",
            "confirmacion_negacion": "amarillo",
        },
        radiografia_ia={},
    )
    cuerpo = "\n\n".join(
        [
            "### [ARQUITECTO · CODIGO_CRISTALIZADO · MALETÍN GLOBAL]",
            (
                f"Cristalización operativa pre-guillotina · {codigo_global.chars:,} chars · "
                f"sha {codigo_global.sha256} · maletín efímero (contexto Analista)."
            ),
        ]
    )
    texto_limpio = f"{_render_frontmatter(meta, masticador_v4=True)}\n\n{cuerpo}".strip()
    return UnidadDigerida(
        indice=indice,
        texto_limpio=texto_limpio,
        texto_crudo=f"[MALETIN_GLOBAL {codigo_global.chars} chars]",
        meta=meta,
        codigo_puro_extraido=codigo_global.codigo_completo,
    )


def _vincular_maletin_global(
    unidad: UnidadDigerida,
    codigo_global: CodigoEncapsulado,
) -> None:
    """Adjunta cristalización al maletín efímero de la unidad (sin re-ensamblar YAML)."""
    if not codigo_global or codigo_global.chars < 24:
        return
    unidad.meta.codigo_encapsulado = codigo_global
    unidad.meta.maletin_efimero = True
    unidad.meta.atajo_codigo_operativo = False
    if codigo_global.chars >= 400:
        unidad.meta.pre_etiqueta = PRE_CODIGO_CRISTALIZADO
    unidad.codigo_puro_extraido = codigo_global.codigo_completo


def _desollar_codigo_antes_supervisores(
    crudo: str,
) -> tuple[str, CodigoEncapsulado | None, int]:
    """
    Capa 1.5 — separa la «piel» (código) de la «carne» (conversación).
    Los supervisores S1–S3 solo reciben prosa; el script queda para maletín efímero.
    """
    codigo_global, bloques_dup = extraer_codigo_global(crudo)
    ref = codigo_global.codigo_completo if codigo_global else ""
    prosa = limpiar_codigo_embebido(crudo, codigo_ref=ref, deduplicar=False)
    prosa = re.sub(r"\n{3,}", "\n\n", prosa).strip()
    if not prosa and crudo.strip():
        prosa = crudo.strip()
    return prosa, codigo_global, bloques_dup


def _pre_digestar_modo_llm(
    crudo: str,
    *,
    fuente: str,
    on_progreso: ProgressPreDigestor | None,
    llamar_ollama: Any = None,
    checkpoint_store: Any = None,
    modulos_omitidos: int = 0,
) -> tuple[list[UnidadDigerida], dict[str, int]]:
    """Guillotina sobre crudo → por módulo guillotina: desollar → S1–S4 vertical → banda serial."""
    from monarca_pipeline import partir_modulos_conversacion
    from masticador_llm import ResultadoMasticado, masticar_texto_llm
    from estado_banda import (
        actualizar_desde_paquete,
        debe_purgar_por_tema,
        enriquecer_prompt_s2_con_banda,
        normalizar_estado,
        pregunta_para_s2,
        purgar_memoria_banda,
    )

    modulos = partir_modulos_conversacion(crudo)
    n_modulos = len(modulos)

    estado_banda: dict[str, Any] = normalizar_estado(None)
    if checkpoint_store is not None:
        estado_banda = checkpoint_store.leer_estado_banda()
        if pregunta_para_s2(estado_banda):
            _reportar(
                on_progreso,
                f"Banda serial · hilo activo · pregunta previa ({len(pregunta_para_s2(estado_banda))} chars)",
                7.0,
                "S2 recibirá contexto del módulo anterior",
            )

    _reportar(
        on_progreso,
        f"Masticador LLM V4 · {len(crudo):,} chars",
        4.0,
        "Guillotina sobre texto crudo (antes de purgar código)",
    )
    _reportar(
        on_progreso,
        f"Guillotina · {n_modulos} módulo(s) · mega-espacio o turnos Gemini",
        8.0,
        "Siguiente: desollar y S1 → S2 → S3 → S4 por módulo (1 shard/módulo)",
    )

    unidades: list[UnidadDigerida] = []
    bloques_dup_total = 0
    podados_total = 0
    turnos_masticados = 0
    codigo_max = 0
    siguiente_shard = 1
    if checkpoint_store is not None:
        siguiente_shard = checkpoint_store.proximo_indice_shard()

    for idx, modulo_crudo in enumerate(modulos, start=1):
        if idx <= modulos_omitidos:
            msg = f"Omitiendo módulo {idx}/{n_modulos} (ya en checkpoint)"
            _reportar(
                on_progreso,
                msg,
                10.0 + (82.0 * idx / max(1, n_modulos)),
                "Reanudación — fascículos previos en disco",
            )
            if checkpoint_store is not None:
                checkpoint_store.log_progreso(msg)
            continue

        pct_base = 10.0 + (82.0 * (idx - 1) / max(1, n_modulos))
        pct_span = 82.0 / max(1, n_modulos)
        etiqueta = f"Módulo {idx}/{n_modulos}"
        ultimo_shard_id = ""

        def _avisar_masticador(paso: str, pct: float, pendiente: str = "") -> None:
            local = pct_base + pct_span * (pct / 100.0)
            _reportar(on_progreso, f"{etiqueta} · {paso}", local, pendiente)

        _reportar(
            on_progreso,
            f"Procesando {etiqueta}…",
            pct_base,
            "Desollar → S1 → S2 → S3 → S4 (un ciclo por módulo guillotina)",
        )
        if checkpoint_store is not None:
            checkpoint_store.log_progreso(f"Procesando {etiqueta}…")

        _reportar(
            on_progreso,
            f"{etiqueta} · desollado · {len(modulo_crudo):,} chars crudo",
            pct_base + 2.0,
            "Sacar script → supervisores solo ven prosa",
        )
        prosa, codigo_mod, bloques_dup = _desollar_codigo_antes_supervisores(modulo_crudo)
        bloques_dup_total += bloques_dup
        if codigo_mod:
            _reportar(
                on_progreso,
                f"{etiqueta} · maletín · {codigo_mod.chars:,} chars · sha {codigo_mod.sha256}",
                pct_base + 5.0,
                "Siguiente: S1 → S2 → S3",
            )

        masticado = masticar_texto_llm(
            prosa,
            on_progreso=_avisar_masticador,
            llamar_ollama=llamar_ollama,
            guillotinar=False,
            pregunta_turno_inicial=enriquecer_prompt_s2_con_banda("", estado_banda),
        )
        if not isinstance(masticado, ResultadoMasticado):
            raise ValueError("Masticador LLM no devolvió ResultadoMasticado")
        if not masticado.turnos:
            raise ValueError(f"{etiqueta}: Masticador LLM no devolvió turnos")

        podados_total += masticado.podados_saludo
        for turno_i, (turno_crudo, pre) in enumerate(masticado.turnos, start=1):
            if debe_purgar_por_tema(
                estado_banda, list(pre.get("temas_preliminares") or [])
            ):
                estado_banda = purgar_memoria_banda(estado_banda)
                _reportar(
                    on_progreso,
                    f"{etiqueta} · turno {turno_i} · purga banda (cambio de tema)",
                    pct_base + pct_span * 0.4,
                    "Sin pregunta IA pendiente",
                )

            estado_banda = actualizar_desde_paquete(
                estado_banda,
                pre,
                modulo_guillotina_idx=idx,
            )
            if checkpoint_store is not None:
                checkpoint_store.guardar_estado_banda(estado_banda)

            turnos_masticados += 1
            podado = bool((pre.get("radiografia_ia") or {}).get("saludo_basura"))
            indice_unidad = (
                siguiente_shard if checkpoint_store is not None else len(unidades) + 1
            )
            unidad = ensamblar_unidad_desde_turno_pre(
                turno_crudo,
                pre,
                fuente=fuente,
                indice=indice_unidad,
                podado_saludo=podado,
            )
            unidad.meta.modulo_guillotina_idx = idx
            unidad.meta.turno_global_idx = int(estado_banda.get("turno_global_idx") or 0)
            if codigo_mod and not unidad.codigo_puro_extraido:
                unidad.codigo_puro_extraido = codigo_mod.codigo_completo
                if unidad.meta.codigo_encapsulado is None:
                    unidad.meta.codigo_encapsulado = codigo_mod
                unidad.meta.maletin_efimero = True
            unidades.append(unidad)
            if checkpoint_store is not None:
                try:
                    sid = checkpoint_store.guardar_shard(unidad)
                    ultimo_shard_id = sid
                    siguiente_shard += 1
                    _reportar(
                        on_progreso,
                        f"{etiqueta} · fascículo {sid} guardado",
                        pct_base + pct_span * 0.95,
                        "Checkpoint shard en disco",
                    )
                except OSError as exc:
                    _reportar(
                        on_progreso,
                        f"{etiqueta} · checkpoint omitido ({exc})",
                        pct_base + pct_span * 0.95,
                        "",
                    )

        if codigo_mod and unidades:
            destino = unidades[-1]
            if not destino.codigo_puro_extraido:
                _vincular_maletin_global(destino, codigo_mod)
            codigo_max = max(codigo_max, codigo_mod.chars)

        if checkpoint_store is not None:
            checkpoint_store.marcar_modulo_guillotina_completado(
                idx,
                n_modulos,
                ultimo_shard_id=ultimo_shard_id,
                estado_banda=estado_banda,
            )

    codigo_max = max(
        (
            u.meta.codigo_encapsulado.chars
            for u in unidades
            if u.meta.codigo_encapsulado
        ),
        default=codigo_max,
    )

    contadores = {
        "turnos_naturales": n_modulos,
        "turnos_masticados": turnos_masticados,
        "podados_total": podados_total,
        "codigo_max": codigo_max,
        "bloques_codigo_deduplicados": bloques_dup_total,
        "unidad_codigo_global": any(u.meta.codigo_encapsulado for u in unidades),
    }
    return unidades, contadores


def _pre_digestar_bloque_heuristico(
    crudo: str,
    *,
    fuente: str,
    indice: int,
    on_progreso: ProgressPreDigestor | None,
    pct_base: float,
    pct_span: float,
    etiqueta_bloque: str = "",
) -> tuple[UnidadDigerida, int, int]:
    """Digestiona un bloque temático (voces → poda → Markdown)."""
    prefijo = f"{etiqueta_bloque} · " if etiqueta_bloque else ""

    def _pct(local: float) -> float:
        return pct_base + pct_span * (local / 100.0)

    n_in = len(crudo)
    _reportar(
        on_progreso,
        f"{prefijo}Capa 1 · voces · {n_in:,} chars",
        _pct(12.0),
        "Siguiente: escaneo de código",
    )
    segmentos = identificar_voces(crudo)
    n_seg = len(segmentos)
    n_ia = sum(1 for rol, _ in segmentos if rol == "ia")
    n_arq = n_seg - n_ia
    _reportar(
        on_progreso,
        f"{prefijo}Voces · {n_seg} segmento(s) · IA={n_ia} · Arquitecto={n_arq}",
        _pct(18.0),
        "Siguiente: escaneo único de código",
    )

    _reportar(
        on_progreso,
        f"{prefijo}Escaneo de código (extracción Gemini)…",
        _pct(22.0),
        f"Siguiente: segmentos 1/{n_seg}",
    )
    codigo_global, bloques_codigo_dup = extraer_codigo_global(crudo)
    if codigo_global:
        _reportar(
            on_progreso,
            f"{prefijo}Maletín · {codigo_global.chars:,} chars · sha {codigo_global.sha256}",
            _pct(28.0),
            f"Siguiente: segmentos 1/{n_seg}",
        )
    else:
        _reportar(
            on_progreso,
            f"{prefijo}Sin bloque operativo ≥400 chars — triage LLM después",
            _pct(28.0),
            f"Siguiente: segmentos 1/{n_seg}",
        )

    fragmentos_ia: list[FragmentoIA] = []
    bloques_arquitecto: list[BloqueArquitecto] = []
    enlaces: list[EnlaceIntencion] = []
    podados_total = 0
    ultima_pregunta = ""

    for idx, (rol, bloque) in enumerate(segmentos, start=1):
        pct_seg = _pct(28.0 + (34.0 * idx / max(1, n_seg)))
        rol_txt = "IA" if rol == "ia" else "Arquitecto"
        pendiente_seg = (
            f"Siguiente: segmento {idx + 1}/{n_seg}"
            if idx < n_seg
            else "Siguiente: poda rápida de prosa"
        )
        _reportar(
            on_progreso,
            f"{prefijo}Segmento {idx}/{n_seg} · {rol_txt} · {len(bloque):,} chars",
            pct_seg,
            pendiente_seg,
        )
        if rol == "ia":
            frags = diseccionar_ia(bloque)
            frags, n_pod = podar_fragmentos_ia(frags)
            podados_total += n_pod
            fragmentos_ia.extend(frags)
            pregunta = _ultima_pregunta_cierre(frags)
            if pregunta:
                ultima_pregunta = pregunta
        else:
            if _es_respuesta_corta(bloque) and ultima_pregunta:
                enlaces.append(
                    EnlaceIntencion(
                        respuesta_arquitecto=bloque.strip(),
                        pregunta_cierre=ultima_pregunta,
                    )
                )
                continue
            bloques_arquitecto.append(pre_etiquetar_arquitecto(bloque, ligero=True))

    if not bloques_arquitecto and not fragmentos_ia:
        bloques_arquitecto.append(pre_etiquetar_arquitecto(crudo, ligero=True))

    _reportar(
        on_progreso,
        f"{prefijo}Poda IA · limpieza de prosa…",
        _pct(68.0),
        "Siguiente: Markdown predigerido",
    )
    fragmentos_ia, bloques_arquitecto = _aplicar_limpieza_codigo(
        fragmentos_ia,
        bloques_arquitecto,
        codigo_global,
        on_progreso=on_progreso,
    )

    _reportar(
        on_progreso,
        f"{prefijo}Markdown predigerido (META_PRE_DIGESTOR)…",
        _pct(88.0),
        "Siguiente: encolar",
    )
    meta_base = MetaPreDigestor(origen=fuente, fragmentos_ia_podados=podados_total)
    unidad = estandarizar_unidad(
        texto_crudo=crudo,
        bloques_arquitecto=bloques_arquitecto,
        fragmentos_ia=fragmentos_ia,
        enlaces=enlaces,
        meta_base=meta_base,
        codigo_global=codigo_global,
        indice=indice,
    )
    return unidad, n_seg, bloques_codigo_dup


def _pre_digestar_bloque(
    crudo: str,
    *,
    fuente: str,
    indice: int,
    on_progreso: ProgressPreDigestor | None,
    pct_base: float,
    pct_span: float,
    etiqueta_bloque: str = "",
    modo: str = MODO_LLM,
    llamar_ollama: Any = None,
) -> tuple[UnidadDigerida, int, int]:
    if modo == MODO_HEURISTICA:
        return _pre_digestar_bloque_heuristico(
            crudo,
            fuente=fuente,
            indice=indice,
            on_progreso=on_progreso,
            pct_base=pct_base,
            pct_span=pct_span,
            etiqueta_bloque=etiqueta_bloque,
        )
    return _pre_digestar_bloque_llm(
        crudo,
        fuente=fuente,
        indice=indice,
        on_progreso=on_progreso,
        pct_base=pct_base,
        pct_span=pct_span,
        etiqueta_bloque=etiqueta_bloque,
        llamar_ollama=llamar_ollama,
    )


def pre_digestar(
    texto: str,
    *,
    fuente: str = "pegado_manual_chat",
    on_progreso: ProgressPreDigestor | None = None,
    modo: str | None = None,
    llamar_ollama: Any = None,
    checkpoint_dir: str | os.PathLike[str] | None = None,
    checkpoint_id: str | None = None,
    resume: bool | None = None,
) -> ResultadoPreDigestion:
    """
    Aduana del pegado.

    modo=llm (default): desollar código → maletín → S1–S4 solo prosa → cola.
    modo=heuristica: ruta legacy regex (solo tests / emergencia).
    checkpoint_dir / MONARCA_CHECKPOINT_DIR: fascículos shard en disco (render referencia).
    """
    modo_efectivo = _modo_pre_digestor(modo)
    n_in = len((texto or "").strip())

    checkpoint_store = None
    try:
        from staging_checkpoint import resolve_checkpoint_dir

        checkpoint_store = resolve_checkpoint_dir(checkpoint_dir, checkpoint_id)
    except ImportError:
        checkpoint_store = None

    _reportar(
        on_progreso,
        f"Normalizando entrada · {n_in:,} caracteres",
        4.0,
        "Siguiente: guillotina / partición",
    )
    crudo = _normalizar(texto)
    if not crudo:
        return ResultadoPreDigestion(fuente=fuente, stats={"error": "vacío"})

    if checkpoint_store is not None:
        from monarca_modelos import modelo_obrero

        resume_efectivo = resume
        if resume_efectivo is None:
            flag = os.environ.get("MONARCA_CHECKPOINT_RESUME", "1").strip().lower()
            resume_efectivo = flag not in ("0", "false", "no")
        crudo_sha = hashlib.sha256(crudo.encode("utf-8")).hexdigest()
        meta_ck = checkpoint_store.iniciar_o_reanudar(
            fuente=fuente,
            crudo_sha256=crudo_sha,
            chars_crudo_total=len(crudo),
            modelo_obrero=modelo_obrero(),
            resume=resume_efectivo,
        )
        modulos_omitidos = int(meta_ck.get("modulos_omitidos") or 0)
        if meta_ck.get("ya_completado"):
            _reportar(
                on_progreso,
                f"Checkpoint ya completado · {checkpoint_store.checkpoint_id}",
                100.0,
                "Sin reprocesar — usa modo simulación o --no-resume",
            )
            return ResultadoPreDigestion(
                unidades=[],
                fuente=fuente,
                stats={
                    "checkpoint_id": checkpoint_store.checkpoint_id,
                    "checkpoint_dir": str(checkpoint_store.base),
                    "ya_completado": True,
                    "modulos_omitidos": modulos_omitidos,
                    "shards_previos": int(meta_ck.get("shards_previos") or 0),
                },
            )
        if meta_ck.get("reanudado"):
            _reportar(
                on_progreso,
                f"Reanudando checkpoint · {checkpoint_store.checkpoint_id} · "
                f"omitir módulos 1..{modulos_omitidos}",
                5.0,
                f"{meta_ck.get('shards_previos', 0)} fascículo(s) en disco",
            )
            eb = meta_ck.get("estado_banda") or checkpoint_store.leer_estado_banda()
            from estado_banda import pregunta_para_s2

            if pregunta_para_s2(eb if isinstance(eb, dict) else {}):
                _reportar(
                    on_progreso,
                    "Banda serial restaurada · pregunta IA pendiente en hilo",
                    5.5,
                    "S2 continuará el diálogo",
                )
        else:
            _reportar(
                on_progreso,
                f"Checkpoint fascículos · {checkpoint_store.checkpoint_id}",
                5.0,
                "Shards en disco — sin mega JSON en RAM",
            )
    else:
        modulos_omitidos = 0

    from validacion_codigo import (
        MENSAJE_FORMATO_IRRECONOCIBLE,
        detectar_metadatos_pipeline_reingestados,
    )

    if detectar_metadatos_pipeline_reingestados(crudo):
        _reportar(
            on_progreso,
            f"{MENSAJE_FORMATO_IRRECONOCIBLE} Metadatos pipeline — Compostera (sin Ollama).",
            55.0,
            "Encolando unidad única",
        )
        unidad = _unidad_metadatos_accidental(crudo, fuente)
        stats = {
            "chars_crudo": len(crudo),
            "chars_limpio": unidad.chars_limpio,
            "unidades": 1,
            "reduccion_pct": round(
                (1 - unidad.chars_limpio / max(1, len(crudo))) * 100, 1
            ),
            "atajo_codigo_operativo": False,
            "metadatos_accidental": True,
        }
        _reportar(
            on_progreso,
            f"1 unidad(es) · formato accidental absorbido en Compostera",
            100.0,
            "Listo — pipeline fase 1/4",
        )
        return ResultadoPreDigestion(unidades=[unidad], fuente=fuente, stats=stats)

    unidades: list[UnidadDigerida] = []
    podados_total = 0
    codigo_max = 0
    bloques_dup_total = 0
    segmentos_voz_total = 0
    n_bloques = 0
    turnos_masticados = 0

    if modo_efectivo == MODO_LLM:
        unidades, contadores = _pre_digestar_modo_llm(
            crudo,
            fuente=fuente,
            on_progreso=on_progreso,
            llamar_ollama=llamar_ollama,
            checkpoint_store=checkpoint_store,
            modulos_omitidos=modulos_omitidos,
        )
        n_bloques = contadores["turnos_naturales"]
        turnos_masticados = contadores["turnos_masticados"]
        podados_total = contadores["podados_total"]
        codigo_max = contadores["codigo_max"]
    else:
        bloques_tematicos = _partir_bloques_tematicos(crudo)
        n_bloques = len(bloques_tematicos)
        if n_bloques >= 2:
            _reportar(
                on_progreso,
                f"Partición temática · {n_bloques} mega-bloque(s) (6+ saltos de línea)",
                8.0,
                "Siguiente: pre-digestor heurístico por bloque",
            )

        for idx, bloque in enumerate(bloques_tematicos, start=1):
            pct_base = 8.0 + (84.0 * (idx - 1) / max(1, n_bloques))
            pct_span = 84.0 / max(1, n_bloques)
            etiqueta = f"Bloque {idx}/{n_bloques}" if n_bloques >= 2 else ""
            unidad, n_seg, n_dup = _pre_digestar_bloque(
                bloque,
                fuente=fuente,
                indice=idx,
                on_progreso=on_progreso,
                pct_base=pct_base,
                pct_span=pct_span,
                etiqueta_bloque=etiqueta,
                modo=modo_efectivo,
                llamar_ollama=llamar_ollama,
            )
            unidades.append(unidad)
            podados_total += unidad.meta.fragmentos_ia_podados
            segmentos_voz_total += n_seg
            bloques_dup_total += n_dup
            if unidad.meta.codigo_encapsulado:
                codigo_max = max(codigo_max, unidad.meta.codigo_encapsulado.chars)

    total = len(unidades)

    chars_crudo = sum(u.chars_crudo for u in unidades)
    chars_limpio = sum(u.chars_limpio for u in unidades)
    reduccion = 1.0 - (chars_limpio / max(chars_crudo, 1))
    pre_etiqueta = unidades[0].meta.pre_etiqueta if unidades else PRE_GENERAL
    atajo = any(u.meta.atajo_codigo_operativo for u in unidades)
    maletin_n = sum(1 for u in unidades if u.meta.maletin_efimero)

    stats = {
        "modo": modo_efectivo,
        "bloques_tematicos": n_bloques,
        "turnos_naturales": n_bloques if modo_efectivo == MODO_LLM else 0,
        "segmentos_voz": segmentos_voz_total,
        "turnos_masticados": turnos_masticados,
        "fragmentos_ia_podados": podados_total,
        "bloques_codigo_deduplicados": bloques_dup_total,
        "codigo_global_chars": codigo_max,
        "chars_crudo": chars_crudo,
        "chars_limpio": chars_limpio,
        "reduccion_pct": round(reduccion * 100, 1),
        "atajo_codigo_operativo": atajo,
        "maletin_efimero": maletin_n,
        "pre_etiqueta": pre_etiqueta,
        "unidades": total,
    }
    _reportar(
        on_progreso,
        f"{total} unidad(es) · {stats['chars_crudo']:,} → {stats['chars_limpio']:,} chars "
        f"({stats['reduccion_pct']}% reducción) · maletín efímero en {maletin_n} unidad(es)",
        92.0,
        "Siguiente: encolar en cola de ingesta",
    )
    if checkpoint_store is not None:
        stats["checkpoint_id"] = checkpoint_store.checkpoint_id
        stats["checkpoint_dir"] = str(checkpoint_store.base)
        checkpoint_store.finalizar(stats)
        _reportar(
            on_progreso,
            f"Checkpoint completado · {checkpoint_store.checkpoint_id} · "
            f"{checkpoint_store.listar_shard_ids().__len__()} fascículo(s)",
            98.0,
            "Listo para modo simulación",
        )
    return ResultadoPreDigestion(unidades=unidades, fuente=fuente, stats=stats)


def extraer_cuerpo_sin_frontmatter(texto: str) -> tuple[dict[str, Any] | None, str]:
    """Separa frontmatter META_PRE_DIGESTOR del cuerpo Markdown."""
    meta = parsear_frontmatter_pre_digestor(texto)
    t = (texto or "").strip()
    if not meta or not t.startswith("---"):
        return meta, t
    partes = t.split("---", 2)
    if len(partes) < 3:
        return meta, t
    return meta, partes[2].strip()


def parsear_frontmatter_pre_digestor(texto: str) -> dict[str, Any] | None:
    """Parser rápido del YAML controlado generado por este módulo."""
    t = (texto or "").strip()
    if not t.startswith("---"):
        return None
    partes = t.split("---", 2)
    if len(partes) < 3 or "META_PRE_DIGESTOR:" not in partes[1]:
        return None
    fm = partes[1]

    def _str(key: str) -> str:
        m = re.search(rf'{key}:\s*"([^"]*)"', fm)
        return m.group(1) if m else ""

    def _int(key: str) -> int:
        m = re.search(rf"{key}:\s*(\d+)", fm)
        return int(m.group(1)) if m else 0

    atajo_m = re.search(r"atajo_codigo_operativo:\s*(true|false)", fm, re.I)
    atajo = bool(atajo_m and atajo_m.group(1).lower() == "true")
    maletin_m = re.search(r"maletin_efimero:\s*(true|false)", fm, re.I)
    maletin = bool(maletin_m and maletin_m.group(1).lower() == "true")

    meta: dict[str, Any] = {
        "origen": _str("origen") or "pegado_manual_chat",
        "pre_etiqueta": _str("pre_etiqueta") or PRE_GENERAL,
        "atajo_codigo_operativo": atajo,
        "maletin_efimero": maletin,
        "fragmentos_ia_podados": _int("fragmentos_ia_podados"),
        "masticador_v4": bool(re.search(r"masticador_v4:\s*true", fm, re.I)),
        "masticador_v3": bool(re.search(r"masticador_v3:\s*true", fm, re.I)),
        "intencion_arquitecto": _str("intencion_arquitecto"),
        "intencion_dominante": _str("intencion_dominante"),
    }

    perfil: dict[str, str] = {}
    for clave in ("pregunta", "idea", "respuesta", "confirmacion_negacion"):
        m = re.search(
            rf"perfil_intencion:\s*\n\s+{clave}:\s*([\w.]+)",
            fm,
        )
        if m:
            perfil[clave] = m.group(1).strip()
    if perfil:
        from perfil_posibilidad import normalizar_perfil_posibilidad

        perfil_norm = normalizar_perfil_posibilidad(perfil)
        meta["perfil_intencion"] = perfil_norm

    temas_m = re.search(r"temas_preliminares:\s*\[(.*?)\]", fm, re.S)
    if temas_m:
        meta["temas_preliminares"] = re.findall(r'"([^"]+)"', temas_m.group(1))

    if "codigo_encapsulado:" in fm:
        preview_m = re.search(r"preview:\s*\|\s*\n((?:\s+.+\n?)*)", fm)
        preview_raw = preview_m.group(1) if preview_m else ""
        preview = re.sub(r"^\s{6}", "", preview_raw, flags=re.MULTILINE).strip()
        meta["codigo_encapsulado"] = {
            "lenguaje": _str("lenguaje") or "python",
            "lineas_totales": _int("lineas_totales"),
            "chars": _int("chars"),
            "sha256": _str("sha256"),
            "preview": preview,
        }

    return meta


def re_aduana_shard_memoria(
    texto_crudo: str,
    *,
    meta_base: dict[str, Any] | None = None,
    on_progreso: ProgressPreDigestor | None = None,
    llamar_ollama: Any = None,
) -> dict[str, Any]:
    """
    Re-ejecuta S1–S4 sobre el texto crudo de una unidad (solo RAM).
    No toca checkpoint Fase 1 — actualiza meta_pre_digestor en la corrida Fase 2.
    """
    from masticador_llm import masticar_texto_llm

    crudo = (texto_crudo or "").strip()
    if not crudo:
        return dict(meta_base or {})

    prosa, _, _ = _desollar_codigo_antes_supervisores(crudo)

    def _avisar(paso: str, pct: float, pendiente: str = "") -> None:
        _reportar(on_progreso, paso, pct, pendiente)

    masticado = masticar_texto_llm(
        prosa,
        on_progreso=_avisar,
        llamar_ollama=llamar_ollama,
        guillotinar=False,
    )
    if not masticado.turnos:
        return dict(meta_base or {})

    unidad = ensamblar_unidad_desde_masticado(
        masticado,
        texto_crudo=crudo,
        fuente="re_aduana_fase2",
        indice=1,
    )
    meta = unidad.meta.to_dict()
    meta["masticador_v4"] = True
    base = dict(meta_base or {})
    for clave in (
        "modulo_guillotina_idx",
        "turno_global_idx",
        "origen",
        "checkpoint_shard",
        "checkpoint_id",
    ):
        if base.get(clave) is not None:
            meta[clave] = base[clave]
    meta["re_aduana_fase2"] = True
    return meta


def _restaurar_confirmacion_tras_readuana(
    meta_nueva: dict[str, Any],
    meta_base: dict[str, Any] | None,
) -> dict[str, Any]:
    """Tras re-Aduana, recupera confirmación/negación si S2 la perdió pero el texto Monarca la confirma."""
    from perfil_posibilidad import POS_VERDE, normalizar_perfil_posibilidad
    from triage_consenso import _texto_es_confirmacion_o_negacion_corta

    arq = str((meta_nueva.get("voces") or {}).get("texto_arquitecto") or "")
    if not _texto_es_confirmacion_o_negacion_corta(arq):
        return meta_nueva

    base_perfil = normalizar_perfil_posibilidad((meta_base or {}).get("perfil_intencion") or {})
    perfil = normalizar_perfil_posibilidad(meta_nueva.get("perfil_intencion") or {})
    if (
        base_perfil.get("confirmacion_negacion") == POS_VERDE
        or _texto_es_confirmacion_o_negacion_corta(arq)
    ):
        perfil["confirmacion_negacion"] = POS_VERDE
        meta_nueva["perfil_intencion"] = perfil
        meta_nueva["intencion_dominante"] = "confirmacion_negacion"
        meta_nueva["intencion_arquitecto"] = "confirmacion_negacion"
        meta_nueva["re_aduana_confirmacion_restaurada"] = True
    return meta_nueva


def sanear_voces_meta_fase2(
    meta_pre_digestor: dict[str, Any] | None,
    *,
    texto_crudo: str = "",
    on_progreso: ProgressPreDigestor | None = None,
    llamar_ollama: Any = None,
) -> dict[str, Any]:
    """
    Guard de voz Monarca + re-Aduana opcional antes del triage Fase 2.
    Devuelve meta actualizada (copia) o el original si no aplica.
    """
    if not isinstance(meta_pre_digestor, dict):
        return meta_pre_digestor or {}
    if not meta_pre_digestor.get("masticador_v4") and not meta_pre_digestor.get("supervisores"):
        return dict(meta_pre_digestor)

    from supervisores_aduana import (
        _pulido_ortografia_mecanico,
        _refinar_voces_s1,
        voces_corruptas_ia_en_arquitecto,
    )

    meta = dict(meta_pre_digestor)
    meta_base = dict(meta_pre_digestor)
    voces = dict(meta.get("voces") or {})
    arq = str(voces.get("texto_arquitecto") or "").strip()
    if not arq:
        return meta

    arq = _pulido_ortografia_mecanico(arq)
    voces["texto_arquitecto"] = arq
    voces_ref = _refinar_voces_s1(voces)
    meta["voces"] = voces_ref
    if voces_ref != voces:
        meta["guard_voces_fase2"] = True
        _reportar(
            on_progreso,
            "[VOZ-GUARD] Muletillas IA movidas a texto_ia tras primer párrafo Monarca",
            0.0,
            "",
        )

    if voces_corruptas_ia_en_arquitecto(voces_ref):
        monarca_crudo = str(voces_ref.get("texto_arquitecto") or "").strip()
        crudo_readuana = monarca_crudo or (texto_crudo or "").strip()
        if crudo_readuana:
            _reportar(
                on_progreso,
                "[VOZ-GUARD] Corrupción persiste — re-Aduana S1–S4 en RAM (solo voz Monarca)…",
                0.0,
                "",
            )
            meta_nueva = re_aduana_shard_memoria(
                crudo_readuana,
                meta_base=meta,
                on_progreso=on_progreso,
                llamar_ollama=llamar_ollama,
            )
            if meta_nueva.get("voces"):
                voces2 = dict(meta_nueva["voces"])
                voces2["texto_arquitecto"] = _pulido_ortografia_mecanico(
                    str(voces2.get("texto_arquitecto") or "")
                )
                meta_nueva["voces"] = _refinar_voces_s1(voces2)
                meta_nueva = _restaurar_confirmacion_tras_readuana(meta_nueva, meta_base)
                return meta_nueva

    return meta


def triage_desde_pre_digestor(meta: dict[str, Any]) -> dict[str, Any]:
    """Triage heurístico desde metadatos del pre-digestor (sin LLM ni Chroma)."""
    from memoria_temporal import leer_contexto_temporal
    from triage_consenso import (
        AUTORIDAD_NINGUNA,
        ESTADO_CONSENSO_PARCIAL,
        ESTADO_EXPLORACION,
        ESTADO_REGLA_CERRADA,
        _texto_es_confirmacion_o_negacion_corta,
    )

    pre = meta.get("pre_etiqueta") or PRE_GENERAL
    temas_hint = list(meta.get("temas_preliminares") or [])
    intencion_hint = str(meta.get("intencion_arquitecto") or "")
    perfil_hint = dict(meta.get("perfil_intencion") or {})
    es_v4 = bool(meta.get("masticador_v4") or meta.get("supervisores"))
    dominante = str(meta.get("intencion_dominante") or "")
    arq = str((meta.get("voces") or {}).get("texto_arquitecto") or "")

    etiqueta = "#Logica_Tecnica" if pre == PRE_CODIGO_CRISTALIZADO else "#General"
    if pre == PRE_LEY_OPERATIVA and dominante != "pregunta":
        etiqueta = "#Logica_Tecnica"
    if temas_hint and not es_v4:
        etiqueta = temas_hint[0]
    elif temas_hint and es_v4:
        etiqueta = temas_hint[0]

    if meta.get("atajo_codigo_operativo") or pre == PRE_CODIGO_CRISTALIZADO:
        estado_inicial = ESTADO_REGLA_CERRADA
    elif _texto_es_confirmacion_o_negacion_corta(arq):
        estado_inicial = ESTADO_CONSENSO_PARCIAL
    else:
        estado_inicial = ESTADO_EXPLORACION

    base: dict[str, Any] = {
        "estado": estado_inicial,
        "confianza": "alta" if estado_inicial == ESTADO_REGLA_CERRADA else "media",
        "extraccion": "",
        "sintesis_sandbox": "",
        "etiqueta": etiqueta,
        "motivo": (
            "Pre-digestor V4 — tres supervisores (voces, semáforo S2, temas S3); "
            "Analista Principal decide veredicto y enlaces."
            if es_v4
            else "Pre-digestor — atajo código/prosa predigerida (sin consenso LLM)."
        ),
        "fuente": "pre_digestor",
        "anclaje": {},
        "pistas": {
            "decision_operativa": pre == PRE_LEY_OPERATIVA and dominante != "pregunta",
            "temas_preliminares": temas_hint,
            "intencion_arquitecto": intencion_hint,
            "intencion_dominante": meta.get("intencion_dominante"),
            "perfil_intencion": perfil_hint,
        },
        "autoridad_cierre": AUTORIDAD_NINGUNA,
        "regla_cerrada_autorizada": False,
        "pase_vip_track_a": False,
        "atajo_codigo_operativo": bool(meta.get("atajo_codigo_operativo")),
        "meta_pre_digestor": meta,
        "meta_temporal": leer_contexto_temporal(),
        "meta_hilo": {},
    }
    from triage_consenso import aplicar_enrutamiento_v5, calcular_enrutamiento_v5

    enrut = calcular_enrutamiento_v5(meta)
    if enrut:
        base["enrutamiento_v5"] = enrut
        base["pistas"]["enrutamiento_v5"] = enrut
        base = aplicar_enrutamiento_v5(
            base,
            meta_pre_digestor=meta,
            pistas=base["pistas"],
        )
        if (
            enrut.get("destino_preferente") == "codice"
            and _texto_es_confirmacion_o_negacion_corta(arq)
            and base.get("estado") == ESTADO_EXPLORACION
        ):
            base["estado"] = ESTADO_CONSENSO_PARCIAL
            base["pistas"]["decision_operativa"] = True
    return base


def pre_digestar_a_segmentacion(texto: str, *, fuente: str = "pegado_manual_chat"):
    """Puente hacia cola_ingesta con maletín de código adjunto."""
    from segmentador_documento import ResultadoSegmentacion, UnidadDocumento

    resultado = pre_digestar(texto, fuente=fuente)
    unidades = [
        UnidadDocumento(
            indice=u.indice,
            texto=u.texto_limpio,
            origen="pre_digestor",
            texto_crudo_unidad=u.texto_crudo,
            codigo_puro_extraido=u.codigo_puro_extraido,
            meta_pre_digestor=u.meta.to_dict(),
        )
        for u in resultado.unidades
    ]
    return ResultadoSegmentacion(
        unidades=unidades,
        fuente=fuente,
        chars_total=sum(u.chars_limpio for u in resultado.unidades),
    )
