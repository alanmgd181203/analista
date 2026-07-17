"""
Separador de Tierras — extrae bloques de código Markdown intactos antes del Carnicero.

Contenedores sagrados: texto → licuadora | código → Traductor de Funciones (conceptos).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from monarca_io import log_terminal

PREFIJO_LOG = "[SEPARADOR]"
CODE_FENCE_RE = re.compile(r"```(\w*)\s*\n(.*?)```", re.DOTALL)
BARE_LANG_LINE = re.compile(r"^(?:Python|python|py|javascript|js|bash|sql)\s*$", re.I)
CODE_LINE = re.compile(
    r"^\s*(?:"
    r"import |from |def |class |@|if __name__|# =+|# -+|"
    r"[A-Z_][A-Z0-9_]*\s*=|session\s*=|ws\s*=|while True:|while\s+True|"
    r"try:|except\b|return |load_dotenv|requests\.|HTTP\(|WebSocket\("
    r")",
    re.I,
)
PROSE_BREAK_LINE = re.compile(
    r"^(?:¿|Si en una hora|C[oó]mo funcionar[aá]|El Mensaje:|Contador Silencioso:)",
    re.I,
)
_PATRON_CODIGO_OPERATIVO = re.compile(
    r"\b(?:def |import |class |while True|requests\.|CONTADOR_|enviar_telegram|"
    r"callback_ws|WebSocket\(|session\s*=)\b",
    re.I,
)


@dataclass
class BloqueCodigo:
    """Bloque de código extraído sin modificar."""

    indice: int
    lenguaje: str
    codigo: str
    contexto_antes: str = ""
    contexto_despues: str = ""


@dataclass
class SeparacionTierras:
    """Resultado del split texto/código."""

    segmentos_texto: list[str] = field(default_factory=list)
    bloques_codigo: list[BloqueCodigo] = field(default_factory=list)

    @property
    def texto_plano(self) -> str:
        return "\n\n".join(s for s in self.segmentos_texto if s.strip())

    @property
    def tiene_codigo(self) -> bool:
        return bool(self.bloques_codigo)

    @property
    def tiene_texto(self) -> bool:
        return bool(self.texto_plano.strip())


def bloque_codigo_es_operativo(bloque: BloqueCodigo) -> bool:
    """Descarta bloques que son tablas markdown o meta del pipeline, no código de bot."""
    codigo = (bloque.codigo or "").strip()
    if len(codigo) < 24:
        return False
    if not _PATRON_CODIGO_OPERATIVO.search(codigo):
        return False
    if re.search(r"^\s*\|", codigo, re.M) and codigo.count("|") >= 4:
        return False
    if re.search(r"(?:PRINCIPIO DE AUTORIDAD|DIRECTRIZ DEL ARQUITECTO|Fixes aplicados)", codigo, re.I):
        return False
    ctx = f"{bloque.contexto_antes}\n{bloque.contexto_despues}"
    if "PRINCIPIO DE AUTORIDAD" in ctx and not re.search(r"\bdef ", codigo):
        return False
    return True


def _ratio_lineas_codigo(texto: str) -> float:
    lineas = [(ln or "").rstrip() for ln in (texto or "").splitlines()]
    utiles = [ln for ln in lineas if ln.strip()]
    if not utiles:
        return 0.0
    codigo = sum(1 for ln in utiles if _linea_parece_codigo(ln))
    return codigo / len(utiles)


def _inicio_run_codigo_suelto(linea: str) -> bool:
    ln = (linea or "").strip()
    if not ln:
        return False
    return bool(
        re.match(
            r"(?:def |import |from |class |@|callback_ws|CONTADOR_|while True|"
            r"load_dotenv|session\s*=|ws\s*=)",
            ln,
            re.I,
        )
    )


def _escaneo_codigo_suelto(
    segmento: str,
    indice_base: int,
) -> tuple[list[str], list[BloqueCodigo]]:
    """Extrae runs `def`/`import` sin fences ni línea sola `Python`."""
    if not segmento.strip():
        return [], []

    lineas = segmento.split("\n")
    segmentos_texto: list[str] = []
    bloques: list[BloqueCodigo] = []
    buf_texto: list[str] = []
    i = 0

    while i < len(lineas):
        if _inicio_run_codigo_suelto(lineas[i]) or (
            buf_texto
            and not buf_texto[-1].strip()
            and _inicio_run_codigo_suelto(lineas[i])
        ):
            if buf_texto:
                trozo = "\n".join(buf_texto).strip()
                if trozo:
                    segmentos_texto.append(trozo)
                buf_texto = []

            code_lines: list[str] = []
            while i < len(lineas):
                ln = lineas[i]
                if PROSE_BREAK_LINE.match(ln.strip()):
                    break
                if _linea_parece_codigo(ln) or (not ln.strip() and code_lines):
                    code_lines.append(ln)
                    i += 1
                    continue
                if not code_lines:
                    break
                if ln.strip() and not _linea_parece_codigo(ln):
                    break
                code_lines.append(ln)
                i += 1

            codigo = "\n".join(code_lines).strip()
            lineas_codigo = [ln for ln in code_lines if ln.strip()]
            if len(lineas_codigo) >= 5 and _PATRON_CODIGO_OPERATIVO.search(codigo):
                ctx_antes = segmentos_texto[-1][-800:] if segmentos_texto else ""
                ctx_despues = "\n".join(lineas[i : i + 8])[:800]
                bloques.append(
                    BloqueCodigo(
                        indice=indice_base + len(bloques),
                        lenguaje="python",
                        codigo=codigo,
                        contexto_antes=ctx_antes,
                        contexto_despues=ctx_despues,
                    )
                )
            else:
                buf_texto.extend(code_lines if code_lines else [lineas[i]])
                if code_lines and i < len(lineas):
                    continue
            continue

        buf_texto.append(lineas[i])
        i += 1

    if buf_texto:
        trozo = "\n".join(buf_texto).strip()
        if trozo:
            segmentos_texto.append(trozo)
    return segmentos_texto, bloques


def _refinar_segmentos_texto(
    segmentos: list[str],
    bloques: list[BloqueCodigo],
) -> tuple[list[str], list[BloqueCodigo]]:
    """Segunda pasada: código suelto dentro de segmentos de prosa."""
    textos: list[str] = []
    codigos = list(bloques)
    for seg in segmentos:
        partes, extra = _escaneo_codigo_suelto(seg, len(codigos))
        textos.extend(partes)
        codigos.extend(extra)
    return textos, codigos


def texto_es_codigo_puro_operativo(texto: str) -> bool:
    """True si la unidad es casi solo código de bot (no regla Telegram/decisión)."""
    t = (texto or "").strip()
    if len(t) < 80:
        return False
    from monarca_pipeline import PATRON_DECISION_OPERATIVA, es_jerarquia_notificaciones_telegram

    if PATRON_DECISION_OPERATIVA.search(t) or es_jerarquia_notificaciones_telegram(t):
        return False
    sep = separar_tierras(t)
    bloques_op = [b for b in sep.bloques_codigo if bloque_codigo_es_operativo(b)]
    if bloques_op:
        chars_codigo = sum(len(b.codigo) for b in bloques_op)
        if chars_codigo / max(len(t), 1) >= 0.45:
            return True
    return _ratio_lineas_codigo(t) >= 0.62 and bool(
        re.search(r"\b(?:def |import |callback_ws)\b", t, re.I)
    )


def unidad_es_codigo_dominante(
    texto: str,
    separacion: SeparacionTierras | None = None,
) -> bool:
    """
    True si la unidad debe ir a Track A vía Traductor (#Logica_Tecnica),
    aunque el triage la marque como exploración/brainstorm.
    """
    t = (texto or "").strip()
    if len(t) < 80:
        return False
    sep = separacion if separacion is not None else separar_tierras(t)
    bloques_op = [b for b in sep.bloques_codigo if bloque_codigo_es_operativo(b)]
    if bloques_op:
        chars_codigo = sum(len(b.codigo) for b in bloques_op)
        chars_texto = len(sep.texto_plano.strip())
        ratio = chars_codigo / max(len(t), 1)

        if ratio >= 0.32:
            return True
        if chars_texto < 480 and chars_codigo >= 120:
            return True
        if len(bloques_op) >= 2 and chars_codigo >= 200:
            return True

    if _ratio_lineas_codigo(t) >= 0.55 and _PATRON_CODIGO_OPERATIVO.search(t):
        return True
    if re.match(r"^\s*def ", t, re.I) and _ratio_lineas_codigo(t) >= 0.5:
        return True
    return False


def _log(mensaje: str) -> None:
    log_terminal(f"{PREFIJO_LOG} {mensaje}")


def _linea_parece_codigo(linea: str) -> bool:
    ln = linea.rstrip()
    if not ln.strip():
        return True
    if CODE_LINE.match(ln):
        return True
    if ln.strip().startswith("#") and not ln.strip().startswith("# "):
        return False
    if re.match(r"^\s{4,}\S", ln):
        return True
    if re.match(r"^\s*(?:for |if |elif |else:|pass\b|continue\b|break\b)", ln):
        return True
    return False


def _partir_python_sin_fence(segmento: str, indice_base: int) -> tuple[list[str], list[BloqueCodigo]]:
    """Extrae bloques precedidos por línea sola 'Python' sin fences Markdown."""
    if not segmento.strip():
        return [], []

    lineas = segmento.split("\n")
    segmentos_texto: list[str] = []
    bloques: list[BloqueCodigo] = []
    buf_texto: list[str] = []
    i = 0

    while i < len(lineas):
        if BARE_LANG_LINE.match(lineas[i].strip()):
            if buf_texto:
                trozo = "\n".join(buf_texto).strip()
                if trozo:
                    segmentos_texto.append(trozo)
                buf_texto = []

            lenguaje = lineas[i].strip().lower()
            if lenguaje == "py":
                lenguaje = "python"
            i += 1
            code_lines: list[str] = []
            while i < len(lineas):
                ln = lineas[i]
                if PROSE_BREAK_LINE.match(ln.strip()):
                    break
                if _linea_parece_codigo(ln) or (not ln.strip() and code_lines):
                    code_lines.append(ln)
                    i += 1
                    continue
                if not code_lines:
                    break
                if ln.strip() and not _linea_parece_codigo(ln):
                    break
                code_lines.append(ln)
                i += 1

            codigo = "\n".join(code_lines).strip()
            lineas_codigo = [ln for ln in code_lines if ln.strip()]
            if len(lineas_codigo) >= 5:
                ctx_antes = segmentos_texto[-1][-800:] if segmentos_texto else ""
                ctx_despues = lineas[i][:800] if i < len(lineas) else ""
                bloques.append(
                    BloqueCodigo(
                        indice=indice_base + len(bloques),
                        lenguaje=lenguaje or "python",
                        codigo=codigo,
                        contexto_antes=ctx_antes,
                        contexto_despues=ctx_despues,
                    )
                )
            else:
                buf_texto.append(lineas[i - len(code_lines) - 1])
                buf_texto.extend(code_lines)
            continue

        buf_texto.append(lineas[i])
        i += 1

    if buf_texto:
        trozo = "\n".join(buf_texto).strip()
        if trozo:
            segmentos_texto.append(trozo)
    return segmentos_texto, bloques


def separar_tierras(texto: str) -> SeparacionTierras:
    """
    Identifica bloques ``` y los separa del texto natural.

    El código NO pasa por el Destilador; el texto sí.
    """
    if not texto or not texto.strip():
        _log("Entrada vacía — sin separación.")
        return SeparacionTierras()

    segmentos: list[str] = []
    bloques: list[BloqueCodigo] = []
    coincidencias = list(CODE_FENCE_RE.finditer(texto))

    if not coincidencias:
        segmentos_finales, bloques_bare = _partir_python_sin_fence(texto.strip(), 0)
        segmentos_finales, bloques_bare = _refinar_segmentos_texto(
            segmentos_finales,
            bloques_bare,
        )
        bloques_bare = [b for b in bloques_bare if bloque_codigo_es_operativo(b)]
        return SeparacionTierras(
            segmentos_texto=segmentos_finales,
            bloques_codigo=bloques_bare,
        )

    ultimo_fin = 0
    for indice, coincidencia in enumerate(coincidencias):
        antes = texto[ultimo_fin : coincidencia.start()].strip()
        if antes:
            segmentos.append(antes)

        lenguaje = (coincidencia.group(1) or "text").strip().lower()
        codigo = coincidencia.group(2)
        if codigo.endswith("\n"):
            codigo = codigo[:-1]

        if indice + 1 < len(coincidencias):
            despues = texto[coincidencia.end() : coincidencias[indice + 1].start()].strip()
        else:
            despues = texto[coincidencia.end() :].strip()

        bloques.append(
            BloqueCodigo(
                indice=indice,
                lenguaje=lenguaje,
                codigo=codigo,
                contexto_antes=antes[-800:] if antes else "",
                contexto_despues=despues[:800],
            )
        )
        ultimo_fin = coincidencia.end()

    resto = texto[coincidencias[-1].end() :].strip()
    if resto:
        segmentos.append(resto)

    segmentos_expandidos: list[str] = []
    bloques_extra: list[BloqueCodigo] = []
    for seg in segmentos:
        partes, bare = _partir_python_sin_fence(seg, len(bloques) + len(bloques_extra))
        segmentos_expandidos.extend(partes)
        bloques_extra.extend(bare)

    bloques.extend(bloques_extra)
    segmentos_expandidos, bloques = _refinar_segmentos_texto(segmentos_expandidos, bloques)
    bloques = [b for b in bloques if bloque_codigo_es_operativo(b)]
    _log(
        f"Separación: {len(segmentos_expandidos)} segmento(s) texto, "
        f"{len(bloques)} bloque(s) código."
    )
    return SeparacionTierras(segmentos_texto=segmentos_expandidos, bloques_codigo=bloques)
