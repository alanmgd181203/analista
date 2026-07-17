"""
Carnicero — segmentación semántica de texto en fragmentos.
Entrada: str | Salida: list[str]
"""

from __future__ import annotations

import os
import queue
import re
from functools import lru_cache

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TQDM_DISABLE", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import numpy as np
from sentence_transformers import SentenceTransformer, util

from monarca_io import log_terminal

MODELO_NOMBRE = "sentence-transformers/multi-qa-MiniLM-L6-cos-v1"
UMBRAL_DEFAULT = 0.45
PREFIJO_LOG = "[CARNICERO]"
UMBRAL_DISENO = 0.95  # casi no cortar documentos de diseño numerados
UMBRAL_DOCUMENTO_MASIVO = 5000
MIN_FRAGMENTO_MASIVO = 700
MAX_FRAGMENTO_MASIVO = 6500

_SEPARADOR_FUERTE = re.compile(r"\n_{5,}\s*\n|\n-{5,}\s*\n")
_PAT_ANCLA_TEMA = re.compile(
    r"(?m)^(?:"
    r"¡totalmente!|eso suena fascinante|bueno te platico|mmm, no es para el bot|"
    r"ya vez que hay|mi opini[oó]n t[eé]cnica|mi veredicto de factibilidad|"
    r"es una estrategia de|la clave:|el fen[oó]meno:|c[oó]mo deber[ií]a funcionar|"
    r"###\s+\S"
    r")",
    re.I,
)
_PAT_NUEVO_TEMA_USUARIO = re.compile(
    r"bueno te platico|mmm, no es para el bot|ya vez que hay|"
    r"masomenos detectar|se ve complicado|no es para el bot",
    re.I,
)


def _log(mensaje: str) -> None:
    log_terminal(f"{PREFIJO_LOG} {mensaje}")


@lru_cache(maxsize=1)
def _cargar_modelo() -> SentenceTransformer:
    try:
        _log(f"Cargando modelo {MODELO_NOMBRE}...")
        return SentenceTransformer(MODELO_NOMBRE)
    except Exception as exc:
        raise RuntimeError(
            f"No se pudo cargar el modelo `{MODELO_NOMBRE}`. "
            "Verifica que sentence-transformers esté instalado."
        ) from exc


def _dividir_oraciones(texto: str) -> list[str]:
    if not texto or not texto.strip():
        return []

    texto_limpio = re.sub(r"\s+", " ", texto.strip())
    partes = re.split(r"(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ0-9\"'])", texto_limpio)
    oraciones = [parte.strip() for parte in partes if parte.strip()]
    if not oraciones and texto_limpio:
        oraciones = [texto_limpio]
    return oraciones


def _similitudes_consecutivas(embeddings: np.ndarray) -> np.ndarray:
    if len(embeddings) < 2:
        return np.array([], dtype=float)

    similitudes = []
    for i in range(len(embeddings) - 1):
        score = util.cos_sim(embeddings[i], embeddings[i + 1]).item()
        similitudes.append(float(score))
    return np.array(similitudes, dtype=float)


def _fusionar_fragmentos_pequenos(partes: list[str], min_chars: int) -> list[str]:
    if not partes:
        return []
    fusionados: list[str] = []
    buf = ""
    for parte in partes:
        p = parte.strip()
        if not p:
            continue
        if not buf:
            buf = p
        elif len(buf) < min_chars:
            buf = f"{buf}\n\n{p}"
        else:
            fusionados.append(buf)
            buf = p
    if buf.strip():
        fusionados.append(buf.strip())
    return fusionados


def presegmentar_masivo(texto: str) -> list[str]:
    """
    Cortes heurísticos antes del embedding — separadores, anclas de tema, tamaño.
    Respeta bloques ``` y headers ### sin partir código.
    """
    from segmentador_documento import PATRON_ENCABEZADO_H3, split_por_patron_seguro

    t = (texto or "").strip()
    if len(t) < UMBRAL_DOCUMENTO_MASIVO:
        return [t] if t else []

    try:
        from separador_tierras import bloque_codigo_es_operativo, separar_tierras

        sep = separar_tierras(t)
        prosa = sep.texto_plano.strip()
        bloques = [b for b in sep.bloques_codigo if bloque_codigo_es_operativo(b)]
        if bloques:
            chars_codigo = sum(len(b.codigo) for b in bloques)
            ratio = chars_codigo / max(len(t), 1)
            if len(prosa) < 120 and ratio >= 0.42:
                _log("Bloque código — monolito (sin presegmentar por anclas).")
                return [t]
            if len(prosa) < 550 and ratio >= 0.72:
                _log("Bloque código — monolito (sin presegmentar por anclas).")
                return [t]
    except ImportError:
        pass

    partes = split_por_patron_seguro(t, _SEPARADOR_FUERTE)
    if len(partes) > 1:
        return _fusionar_fragmentos_pequenos(partes, MIN_FRAGMENTO_MASIVO)

    por_h3 = split_por_patron_seguro(t, PATRON_ENCABEZADO_H3)
    if len(por_h3) > 1:
        return _fusionar_fragmentos_pequenos(por_h3, MIN_FRAGMENTO_MASIVO)

    cortes: list[str] = []
    ultimo = 0
    fences = [(m.start(), m.end()) for m in re.finditer(r"```(?:\w*)?\s*\n.*?```", t, re.DOTALL)]

    def _en_fence(pos: int) -> bool:
        return any(a <= pos < b for a, b in fences)

    for match in _PAT_ANCLA_TEMA.finditer(t):
        if _en_fence(match.start()):
            continue
        if match.start() - ultimo >= MIN_FRAGMENTO_MASIVO:
            cortes.append(t[ultimo : match.start()].strip())
            ultimo = match.start()
    cola = t[ultimo:].strip()
    if cola:
        cortes.append(cola)
    cortes = [c for c in cortes if len(c) >= MIN_FRAGMENTO_MASIVO]
    if len(cortes) > 1:
        return cortes

    if len(t) > MAX_FRAGMENTO_MASIVO:
        from segmentador_documento import _partir_bloque_grande

        trozos = _partir_bloque_grande(t)
        return _fusionar_fragmentos_pequenos(trozos, MIN_FRAGMENTO_MASIVO)
    return [t]


def _fragmentar_por_segmentos_voz(jerarquia: dict | None) -> list[str]:
    """Agrupa turnos usuario+IA cuando el Arquitecto abre un tema nuevo."""
    if not jerarquia:
        return []
    segmentos = jerarquia.get("segmentos_voz") or []
    if len(segmentos) < 3:
        return []

    chunks: list[str] = []
    buf: list[str] = []
    buf_len = 0

    for rol, txt in segmentos:
        fragmento = (txt or "").strip()
        if not fragmento:
            continue
        if (
            rol == "usuario"
            and buf
            and _PAT_NUEVO_TEMA_USUARIO.search(fragmento[:160])
        ):
            chunks.append("\n\n".join(buf).strip())
            buf = []
            buf_len = 0
        buf.append(fragmento)
        buf_len += len(fragmento)
        if buf_len >= MAX_FRAGMENTO_MASIVO:
            chunks.append("\n\n".join(buf).strip())
            buf = []
            buf_len = 0

    if buf:
        chunks.append("\n\n".join(buf).strip())

    return [c for c in chunks if len(c) >= MIN_FRAGMENTO_MASIVO]


def fragmentar_conversacion_masiva(
    texto: str,
    jerarquia: dict | None = None,
    *,
    umbral: float = UMBRAL_DEFAULT,
) -> list[str]:
    """
    Deprecated — usar agrupar_bloques_tematicos_cronologicos + cola de ingesta.
    Mantenido por compatibilidad de imports; no llama al pipeline en paralelo.
    """
    _ = umbral
    return agrupar_bloques_tematicos_cronologicos(texto, jerarquia)


def agrupar_bloques_tematicos_cronologicos(
    texto: str,
    jerarquia: dict | None = None,
) -> list[str]:
    """
    Recorre el documento de arriba abajo y agrupa párrafos por cambio de tema.
    Salida ordenada para encolar en cola_ingesta (un bloque = una corrida).
    """
    t = (texto or "").strip()
    if not t:
        return []
    if len(t) < UMBRAL_DOCUMENTO_MASIVO:
        return [t]

    por_voz = _fragmentar_por_segmentos_voz(jerarquia)
    if len(por_voz) > 1:
        _log(f"Agrupación cronológica · {len(por_voz)} bloque(s) por voz.")
        return por_voz

    bloques = presegmentar_masivo(t)
    if len(bloques) > 1:
        _log(f"Agrupación cronológica · {len(bloques)} bloque(s) temático(s).")
        return bloques
    return [t]


def procesar(
    texto: str,
    umbral: float = UMBRAL_DEFAULT,
    *,
    forzar_monobloque: bool = False,
) -> list[str]:
    """
    Segmenta texto en chunks semánticos.

    Args:
        texto: Texto bruto de entrada.
        umbral: Corte cuando similitud coseno entre oraciones consecutivas < umbral.
        forzar_monobloque: Modo diseño — no fragmentar (documento numerado).

    Returns:
        Lista de fragmentos (strings).
    """
    if not texto or not texto.strip():
        _log("Entrada vacía — sin fragmentos.")
        return []

    if forzar_monobloque:
        _log("Modo diseño — documento monobloque (sin segmentar).")
        return [texto.strip()]

    if umbral < 0.0 or umbral > 1.0:
        raise ValueError("`umbral` debe estar entre 0.0 y 1.0.")

    _log("Segmentando texto...")
    oraciones = _dividir_oraciones(texto)
    if not oraciones:
        return []
    if len(oraciones) == 1:
        _log("Fragmento 1 procesado (texto de una sola oración).")
        return [oraciones[0]]

    modelo = _cargar_modelo()
    embeddings = modelo.encode(
        oraciones,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    similitudes = _similitudes_consecutivas(embeddings)

    chunks: list[str] = []
    chunk_actual = [oraciones[0]]

    for indice, similitud in enumerate(similitudes, start=1):
        if similitud < umbral:
            chunks.append(" ".join(chunk_actual))
            chunk_actual = [oraciones[indice]]
        else:
            chunk_actual.append(oraciones[indice])

    if chunk_actual:
        chunks.append(" ".join(chunk_actual))

    for i, _ in enumerate(chunks, start=1):
        _log(f"Fragmento {i} procesado.")

    _log(f"Total: {len(chunks)} fragmento(s).")
    return chunks


def producir_en_cola(
    texto: str,
    cola: queue.Queue,
    umbral: float = UMBRAL_DEFAULT,
) -> int:
    """
    Modo productor: encola fragmentos (índice, texto) conforme se detectan cortes.
    El consumidor puede empezar antes de que termine todo el documento.
    """
    if not texto or not texto.strip():
        _log("Entrada vacía — sin fragmentos.")
        return 0

    if umbral < 0.0 or umbral > 1.0:
        raise ValueError("`umbral` debe estar entre 0.0 y 1.0.")

    _log("Productor iniciado — segmentando texto...")
    oraciones = _dividir_oraciones(texto)
    if not oraciones:
        return 0

    emitidos = 0

    if len(oraciones) == 1:
        cola.put((0, oraciones[0]))
        _log("Fragmento 1 encolado (oración única).")
        return 1

    modelo = _cargar_modelo()
    embeddings = modelo.encode(
        oraciones,
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    similitudes = _similitudes_consecutivas(embeddings)

    chunk_actual = [oraciones[0]]
    for indice, similitud in enumerate(similitudes, start=1):
        if similitud < umbral:
            fragmento = " ".join(chunk_actual)
            cola.put((emitidos, fragmento))
            emitidos += 1
            _log(f"Fragmento {emitidos} encolado.")
            chunk_actual = [oraciones[indice]]
        else:
            chunk_actual.append(oraciones[indice])

    if chunk_actual:
        cola.put((emitidos, " ".join(chunk_actual)))
        emitidos += 1
        _log(f"Fragmento {emitidos} encolado.")

    _log(f"Productor finalizado — {emitidos} fragmento(s) en cola.")
    return emitidos
