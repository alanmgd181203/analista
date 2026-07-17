"""
Columna 1 — Segmentador de documento largo.

Parte archivos .md/.txt en unidades conversacionales (separadores, fechas,
párrafos) y fusiona aprobaciones cortas del Monarca con el bloque anterior.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from hilo_sesion import SEPARADOR_HILO, es_aprobacion_monarca, es_respuesta_corta_hilo

PREFIJO = "[SEGMENTADOR]"

MIN_CHARS_UNIDAD = 80
MAX_CHARS_UNIDAD = 10_000
MIN_CHARS_FUSION = 420

PATRON_SEPARADOR_FUERTE = re.compile(
    r"^\s*(?:-{3,}|_{3,}|={3,}|\*{3,}|#{4,})\s*$",
    re.M,
)
PATRON_ENCABEZADO_BLOQUE = re.compile(
    r"(?im)^\s*(?:"
    r"\[?\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:[ T]\d{1,2}:\d{2})?\]?|"
    r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"(?:lun|mar|mi[eé]|jue|vie|s[aá]b|dom)[^\n]{0,40}\d{2,4}|"
    r"(?:\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)?)\s*[-–—|]"
    r")[^\n]*$",
)
PATRON_SEPARADOR_EXPORT = re.compile(r"^\s*_{10,}\s*$", re.M)
PATRON_ENCABEZADO_MD = re.compile(
    r"^#{1,2}\s+(?![=\-*#|])(?:[^\n]+)$",
    re.M,
)
PATRON_ENCABEZADO_H3 = re.compile(r"^###\s+\S", re.M)
_FENCE_RE = re.compile(r"```(?:\w*)?\s*\n.*?```", re.DOTALL)
PATRON_TURNO_NUEVO = re.compile(
    r"(?im)^(?:"
    r"(?:¿|pregunta:|respuesta:|monarca:|usuario:|ia:|assistant:|user:)|"
    r"\[(?:BRAINSTORM|DECISIÓN OPERATIVA|MODO:)"
    r")",
)


@dataclass
class UnidadDocumento:
    """Fragmento listo para encolar en la tubería."""

    indice: int
    texto: str
    chars: int = 0
    preview: str = ""
    origen: str = "documento"
    fecha_inferida: str | None = None
    peso_temporal: str = "desconocido"
    texto_crudo_unidad: str = ""
    codigo_puro_extraido: str = ""
    meta_pre_digestor: dict | None = None

    def __post_init__(self) -> None:
        self.chars = len(self.texto)
        self.preview = self.texto.replace("\n", " ").strip()[:140]
        if not self.fecha_inferida:
            from memoria_temporal import inferir_fecha_desde_texto

            self.fecha_inferida = inferir_fecha_desde_texto(self.texto)
        if self.peso_temporal == "desconocido":
            from memoria_temporal import clasificar_peso_temporal

            self.peso_temporal = clasificar_peso_temporal(self.fecha_inferida)


@dataclass
class ResultadoSegmentacion:
    unidades: list[UnidadDocumento] = field(default_factory=list)
    fuente: str = ""
    chars_total: int = 0

    @property
    def total(self) -> int:
        return len(self.unidades)


def _normalizar(texto: str) -> str:
    from monarca_pipeline import normalizar_saltos_linea

    return normalizar_saltos_linea(texto).strip()


def _split_por_patron(texto: str, patron: re.Pattern[str]) -> list[str]:
    partes: list[str] = []
    ultimo = 0
    for match in patron.finditer(texto):
        trozo = texto[ultimo : match.start()].strip()
        if trozo:
            partes.append(trozo)
        ultimo = match.end()
    resto = texto[ultimo:].strip()
    if resto:
        partes.append(resto)
    return partes if partes else ([texto.strip()] if texto.strip() else [])


def _split_por_parrafos(texto: str) -> list[str]:
    bloques = re.split(r"\n\s*\n+", texto.strip())
    return [b.strip() for b in bloques if b.strip()]


def _mapa_fences(texto: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for m in _FENCE_RE.finditer(texto or "")]


def _posicion_dentro_fence(pos: int, fences: list[tuple[int, int]]) -> bool:
    return any(inicio <= pos < fin for inicio, fin in fences)


def split_por_patron_seguro(texto: str, patron: re.Pattern[str]) -> list[str]:
    """Parte por anclas (###, ---) sin cortar dentro de bloques ```."""
    t = (texto or "").strip()
    if not t:
        return []
    fences = _mapa_fences(t)
    partes: list[str] = []
    ultimo = 0
    for match in patron.finditer(t):
        if _posicion_dentro_fence(match.start(), fences):
            continue
        trozo = t[ultimo : match.start()].strip()
        if trozo:
            partes.append(trozo)
        ultimo = match.start()
    resto = t[ultimo:].strip()
    if resto:
        partes.append(resto)
    return partes if partes else [t]


def _segmentos_atomicos_respetando_fences(bloque: str) -> list[str]:
    """Cada fence ``` es indivisible; el resto se parte por párrafos."""
    t = (bloque or "").strip()
    if not t:
        return []
    if "```" not in t:
        return _split_por_parrafos(t) or [t]

    segmentos: list[str] = []
    ultimo = 0
    for match in _FENCE_RE.finditer(t):
        antes = t[ultimo : match.start()].strip()
        if antes:
            segmentos.extend(_split_por_parrafos(antes))
        segmentos.append(match.group(0).strip())
        ultimo = match.end()
    resto = t[ultimo:].strip()
    if resto:
        segmentos.extend(_split_por_parrafos(resto))
    return [s for s in segmentos if s.strip()]


def _fusionar_segmentos_hasta_limite(segmentos: list[str], limite: int) -> list[str]:
    salida: list[str] = []
    for trozo in segmentos:
        if not trozo.strip():
            continue
        if not salida:
            salida.append(trozo)
            continue
        if len(salida[-1]) + len(trozo) + 2 <= limite:
            salida[-1] = f"{salida[-1]}\n\n{trozo}"
        elif len(trozo) > limite and "```" not in trozo:
            for i in range(0, len(trozo), limite):
                salida.append(trozo[i : i + limite])
        else:
            salida.append(trozo)
    return salida


def _partir_bloque_grande(bloque: str) -> list[str]:
    if _bloque_codigo_monolitico(bloque):
        if len(bloque) <= MAX_CHARS_UNIDAD:
            return [bloque]
        trozos = re.split(r"\n(?=def )", bloque, flags=re.I)
        if len(trozos) > 1:
            return _fusionar_segmentos_hasta_limite(
                [t.strip() for t in trozos if t.strip()],
                MAX_CHARS_UNIDAD,
            )

    if len(bloque) <= MAX_CHARS_UNIDAD:
        return [bloque]

    sub = split_por_patron_seguro(bloque, PATRON_ENCABEZADO_H3)
    if len(sub) > 1:
        salida: list[str] = []
        for parte in sub:
            salida.extend(_partir_bloque_grande(parte))
        return salida

    atomicos = _segmentos_atomicos_respetando_fences(bloque)
    if len(atomicos) > 1:
        fusionados = _fusionar_segmentos_hasta_limite(atomicos, MAX_CHARS_UNIDAD)
        expandido: list[str] = []
        for trozo in fusionados:
            if len(trozo) <= MAX_CHARS_UNIDAD:
                expandido.append(trozo)
            else:
                expandido.extend(_partir_bloque_grande(trozo))
        return expandido or [bloque[:MAX_CHARS_UNIDAD]]

    salida = []
    for parrafo in _split_por_parrafos(bloque):
        if not parrafo:
            continue
        if not salida:
            salida.append(parrafo)
            continue
        if len(salida[-1]) + len(parrafo) + 2 <= MAX_CHARS_UNIDAD:
            salida[-1] = f"{salida[-1]}\n\n{parrafo}"
        elif len(parrafo) > MAX_CHARS_UNIDAD and "```" not in parrafo:
            for i in range(0, len(parrafo), MAX_CHARS_UNIDAD):
                salida.append(parrafo[i : i + MAX_CHARS_UNIDAD])
        else:
            salida.append(parrafo)
    return salida or [bloque[:MAX_CHARS_UNIDAD]]


def _fusionar_parrafos_pequenos(bloques: list[str]) -> list[str]:
    if not bloques:
        return []
    fusionados: list[str] = []
    for bloque in bloques:
        if not bloque.strip():
            continue
        if (
            fusionados
            and len(bloque) < MIN_CHARS_FUSION
            and len(fusionados[-1]) < MAX_CHARS_UNIDAD
            and not PATRON_TURNO_NUEVO.match(bloque)
            and not es_aprobacion_monarca(bloque)
        ):
            fusionados[-1] = f"{fusionados[-1]}\n\n{bloque}"
        else:
            fusionados.append(bloque)
    return fusionados


def _fusionar_solo_aprobaciones(bloques: list[str]) -> list[str]:
    """v0.1 crudo — solo engrapa «Sí, exacto…», no cualquier bloque corto."""
    salida: list[str] = []
    for bloque in bloques:
        if salida and es_aprobacion_monarca(bloque):
            from hilo_sesion import extraer_nucleo_aprobacion

            nucleo = extraer_nucleo_aprobacion(bloque) or bloque.strip()
            salida[-1] = f"{salida[-1]}{SEPARADOR_HILO}{nucleo}"
        else:
            salida.append(bloque)
    return salida


def _fusionar_aprobaciones_cortas(bloques: list[str]) -> list[str]:
    salida: list[str] = []
    for bloque in bloques:
        if salida and (es_respuesta_corta_hilo(bloque) or es_aprobacion_monarca(bloque)):
            nucleo = bloque.strip()
            if es_aprobacion_monarca(bloque):
                from hilo_sesion import extraer_nucleo_aprobacion

                nucleo = extraer_nucleo_aprobacion(bloque) or nucleo
            salida[-1] = f"{salida[-1]}{SEPARADOR_HILO}{nucleo}"
        else:
            salida.append(bloque)
    return salida


def _descartar_trivia(bloques: list[str]) -> list[str]:
    limpios: list[str] = []
    for bloque in bloques:
        t = bloque.strip()
        if len(t) < MIN_CHARS_UNIDAD and not es_aprobacion_monarca(t):
            if limpios and len(t) > 20:
                limpios[-1] = f"{limpios[-1]}\n\n{t}"
            continue
        limpios.append(t)
    return limpios


def _bloque_codigo_monolitico(texto: str) -> bool:
    """True si el bloque es casi solo código (encolar entero → Traductor)."""
    t = (texto or "").strip()
    if len(t) < 80:
        return False
    try:
        from separador_tierras import bloque_codigo_es_operativo, separar_tierras

        sep = separar_tierras(t)
        prosa = sep.texto_plano.strip()
        bloques = [b for b in sep.bloques_codigo if bloque_codigo_es_operativo(b)]
        if not bloques:
            return False
        chars_codigo = sum(len(b.codigo) for b in bloques)
        ratio = chars_codigo / max(len(t), 1)
        if len(prosa) >= 550:
            return ratio >= 0.88
        if len(prosa) < 120 and ratio >= 0.42:
            return True
        return ratio >= 0.72
    except ImportError:
        return False


def _expandir_bloque_mixto(bloque: str, jerarquia: dict | None = None) -> list[str]:
    """Separa prosa y código en unidades distintas (código → un solo bloque)."""
    t = bloque.strip()
    if not t:
        return []
    if _bloque_codigo_monolitico(t):
        return [t]

    try:
        from separador_tierras import bloque_codigo_es_operativo, separar_tierras
        from carnicero import UMBRAL_DOCUMENTO_MASIVO, agrupar_bloques_tematicos_cronologicos
    except ImportError:
        return [t]

    sep = separar_tierras(t)
    codigos = [b.codigo.strip() for b in sep.bloques_codigo if bloque_codigo_es_operativo(b)]

    if not codigos:
        lineas = t.split("\n")
        inicio_codigo: int | None = None
        for i, ln in enumerate(lineas):
            if re.match(
                r"^\s*(?:import |from |def |class |@|# ={5,}|# -{5,}|CONTADOR_|session\s*=)",
                ln,
                re.I,
            ):
                inicio_codigo = i
                break
        if inicio_codigo is not None and inicio_codigo > 0:
            prosa = "\n".join(lineas[:inicio_codigo]).strip()
            codigo = "\n".join(lineas[inicio_codigo:]).strip()
            salida_fb: list[str] = []
            if prosa and len(prosa) >= MIN_CHARS_UNIDAD:
                salida_fb.append(prosa)
            if codigo:
                salida_fb.append(codigo)
            if salida_fb:
                return salida_fb

    if codigos:
        prosa = sep.texto_plano.strip()
        salida: list[str] = []
        if prosa and len(prosa) >= MIN_CHARS_UNIDAD:
            if len(prosa) >= UMBRAL_DOCUMENTO_MASIVO:
                salida.extend(agrupar_bloques_tematicos_cronologicos(prosa, jerarquia))
            else:
                salida.append(prosa)
        bloque_codigo = "\n\n".join(codigos)
        if bloque_codigo:
            salida.append(bloque_codigo)
        return salida or [t]

    return [t]


def _normalizar_para_dedupe(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").strip())


def _deduplicar_bloques(bloques: list[str]) -> list[str]:
    vistos: set[str] = set()
    salida: list[str] = []
    for bloque in bloques:
        t = bloque.strip()
        if not t:
            continue
        clave = _normalizar_para_dedupe(t)
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(t)
    return salida


def _fusionar_codigo_consecutivo(bloques: list[str]) -> list[str]:
    """Varias secciones `# CONFIG` / `def` seguidas → una sola unidad de cola."""
    salida: list[str] = []
    for bloque in bloques:
        t = bloque.strip()
        if not t:
            continue
        if salida and _bloque_codigo_monolitico(t) and _bloque_codigo_monolitico(salida[-1]):
            salida[-1] = f"{salida[-1]}\n\n{t}"
        else:
            salida.append(t)
    return salida


def _expandir_bloque_a_unidades(bloque: str) -> list[str]:
    t = bloque.strip()
    if not t:
        return []
    if _bloque_codigo_monolitico(t):
        if len(t) <= MAX_CHARS_UNIDAD:
            return [t]
        return _partir_bloque_grande(t)
    return _partir_bloque_grande(t)


def _finalizar_bloques_para_cola(bloques: list[str]) -> list[str]:
    expandido: list[str] = []
    for bloque in bloques:
        expandido.extend(_expandir_bloque_a_unidades(bloque))
    return _deduplicar_bloques(_fusionar_codigo_consecutivo(expandido))


def segmentar_texto_crudo(texto: str, *, fuente: str = "") -> ResultadoSegmentacion:
    """
    Columna 1 v0.1 (Walking Skeleton) — solo `---` y párrafos dobles.

    Sin headers MD ni heurísticas avanzadas; fusiona aprobaciones cortas al bloque previo.
    """
    normalizado = _normalizar(texto)
    if not normalizado:
        return ResultadoSegmentacion(fuente=fuente)

    etapas = _split_por_patron(normalizado, PATRON_SEPARADOR_FUERTE)
    expandido: list[str] = []
    for bloque in etapas:
        if len(bloque) > MAX_CHARS_UNIDAD:
            expandido.extend(_split_por_parrafos(bloque))
        else:
            expandido.append(bloque)

    etapas = _fusionar_solo_aprobaciones([p for p in expandido if p.strip()])
    finales = _finalizar_bloques_para_cola(
        [t for t in etapas if len(t.strip()) >= MIN_CHARS_UNIDAD or es_aprobacion_monarca(t)]
    )

    unidades = [
        UnidadDocumento(indice=i + 1, texto=t, origen=fuente or "texto")
        for i, t in enumerate(finales)
        if t.strip()
    ]
    return ResultadoSegmentacion(
        unidades=unidades,
        fuente=fuente,
        chars_total=len(normalizado),
    )


def segmentar_texto(texto: str, *, fuente: str = "") -> ResultadoSegmentacion:
    """Segmenta texto bruto en unidades conversacionales ordenadas."""
    normalizado = _normalizar(texto)
    if not normalizado:
        return ResultadoSegmentacion(fuente=fuente)

    etapas: list[str] = [normalizado]
    for patron in (
        PATRON_SEPARADOR_EXPORT,
        PATRON_SEPARADOR_FUERTE,
        PATRON_ENCABEZADO_BLOQUE,
        PATRON_ENCABEZADO_MD,
    ):
        expandido: list[str] = []
        for bloque in etapas:
            if patron is PATRON_ENCABEZADO_MD and _bloque_codigo_monolitico(bloque):
                expandido.append(bloque)
                continue
            partes = _split_por_patron(bloque, patron)
            if len(partes) == 1 and len(bloque) > MAX_CHARS_UNIDAD:
                expandido.extend(_split_por_parrafos(bloque))
            else:
                expandido.extend(partes)
        etapas = [p for p in expandido if p.strip()]

    etapas = _fusionar_parrafos_pequenos(etapas)
    etapas = _fusionar_aprobaciones_cortas(etapas)
    etapas = _descartar_trivia(etapas)

    mixtos: list[str] = []
    for bloque in etapas:
        mixtos.extend(_expandir_bloque_mixto(bloque, None))
    finales = _finalizar_bloques_para_cola(mixtos)

    unidades = [
        UnidadDocumento(indice=i + 1, texto=t, origen=fuente or "texto")
        for i, t in enumerate(finales)
        if t.strip()
    ]
    return ResultadoSegmentacion(
        unidades=unidades,
        fuente=fuente,
        chars_total=len(normalizado),
    )


def segmentar_tematico_cronologico(texto: str, *, fuente: str = "") -> ResultadoSegmentacion:
    """
    Documentos masivos: agrupa por tema en orden cronológico para la cola de ingesta.
    No dispara extracción paralela — cada unidad se procesa de uno en uno.
    """
    from carnicero import UMBRAL_DOCUMENTO_MASIVO, agrupar_bloques_tematicos_cronologicos
    from monarca_pipeline import extraer_flags_entrada, parsear_jerarquia_autoridad

    normalizado = _normalizar(texto)
    if not normalizado:
        return ResultadoSegmentacion(fuente=fuente)

    if len(normalizado) < UMBRAL_DOCUMENTO_MASIVO:
        return segmentar_texto(normalizado, fuente=fuente)

    _, cuerpo = extraer_flags_entrada(normalizado)
    jerarquia = parsear_jerarquia_autoridad(cuerpo)

    partes_export = split_por_patron_seguro(cuerpo, PATRON_SEPARADOR_EXPORT)
    bloques: list[str] = []
    if len(partes_export) > 1:
        for parte in partes_export:
            p = parte.strip()
            if not p:
                continue
            bloques.extend(agrupar_bloques_tematicos_cronologicos(p, jerarquia))
    else:
        bloques = agrupar_bloques_tematicos_cronologicos(cuerpo, jerarquia)

    preparados: list[str] = []
    for bloque in bloques:
        t = bloque.strip()
        if not t:
            continue
        for trozo in _expandir_bloque_mixto(t, jerarquia):
            p = trozo.strip()
            if not p:
                continue
            if len(p) > MAX_CHARS_UNIDAD:
                preparados.extend(_partir_bloque_grande(p))
            elif len(p) >= MIN_CHARS_UNIDAD:
                preparados.append(p)
            elif preparados:
                preparados[-1] = f"{preparados[-1]}\n\n{p}"
            else:
                preparados.append(p)

    finales = _finalizar_bloques_para_cola(preparados)

    unidades = [
        UnidadDocumento(
            indice=i + 1,
            texto=t,
            origen=fuente or "tematico_cronologico",
        )
        for i, t in enumerate(finales)
        if t.strip()
    ]
    return ResultadoSegmentacion(
        unidades=unidades,
        fuente=fuente or "tematico_cronologico",
        chars_total=len(normalizado),
    )


def segmentar_archivo(ruta: str | Path) -> ResultadoSegmentacion:
    from monarca_pipeline import leer_archivo_ingesta

    path = Path(ruta)
    texto = leer_archivo_ingesta(path)
    return segmentar_texto(texto, fuente=path.name)


def listar_unidades(resultado: ResultadoSegmentacion, limite: int = 20) -> list[str]:
    lineas: list[str] = []
    for u in resultado.unidades[:limite]:
        lineas.append(f"{u.indice:>3}. [{u.chars:>5} chars] {u.preview}")
    if resultado.total > limite:
        lineas.append(f"... y {resultado.total - limite} unidad(es) más")
    return lineas


if __name__ == "__main__":
    demo = """---
¿Qué monedas además de LTC?

Se ve complicado, opiniones

Es una estrategia sólida. VWA y slippage...

---

Sí, exacto, aplícalo así.
"""
    res = segmentar_texto(demo, fuente="demo.md")
    print(f"{PREFIJO} {res.total} unidad(es) · {res.chars_total} chars")
    for linea in listar_unidades(res):
        print(linea)
