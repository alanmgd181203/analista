"""
Consejo de Auditoría — dos obreros Ollama en paralelo + supervisor de reporte.

No toca ChromaDB ni escrituras en disco; solo acelera la generación del reporte.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

OLLAMA_URL = "http://localhost:11434/api/generate"
from monarca_modelos import modelo_director

OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
AUDITOR_TIMEOUT = 60
AUDITOR_REINTENTOS = 2


from auditor_deduplicacion import sanitizar_reporte_auditor


def _llamar_ollama(prompt: str, *, timeout: int) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json().get("response", "").strip()


def _registrar_log(
    log: list[str] | None,
    log_lock: threading.Lock | None,
    mensaje: str,
) -> None:
    if log is not None and log_lock is not None:
        with log_lock:
            log.append(mensaje)


def _vaciar_log(
    log: list[str],
    log_lock: threading.Lock,
    on_paso: Callable[[str], None] | None,
) -> None:
    if on_paso is None:
        return
    with log_lock:
        pendientes = list(log)
        log.clear()
    for mensaje in pendientes:
        on_paso(mensaje)


def llamar_obrero_con_reintentos(
    nombre: str,
    prompt: str,
    *,
    timeout: int = AUDITOR_TIMEOUT,
    reintentos: int = AUDITOR_REINTENTOS,
    log: list[str] | None = None,
    log_lock: threading.Lock | None = None,
) -> str:
    ultimo_error: Exception | None = None
    for intento in range(1, reintentos + 1):
        _registrar_log(
            log,
            log_lock,
            f"[AUDITOR] {nombre} · intento {intento}/{reintentos}...",
        )
        try:
            return _llamar_ollama(prompt, timeout=timeout)
        except requests.exceptions.Timeout as exc:
            ultimo_error = exc
            if intento < reintentos:
                _registrar_log(
                    log,
                    log_lock,
                    f"[AUDITOR] {nombre} sin respuesta — reintentando...",
                )
        except requests.exceptions.RequestException as exc:
            ultimo_error = exc
            if intento < reintentos:
                _registrar_log(
                    log,
                    log_lock,
                    f"[AUDITOR] {nombre} error — reintentando...",
                )
    raise ultimo_error or RuntimeError(f"{nombre} agotó reintentos")


def ejecutar_obreros_paralelos(
    prompt_zonas: str,
    prompt_impacto: str,
    *,
    on_paso: Callable[[str], None] | None = None,
) -> tuple[str, str]:
    """Lanza Obrero Zonas/Capas y Obrero Impacto al mismo tiempo."""
    resultados: dict[str, str] = {}
    log: list[str] = []
    log_lock = threading.Lock()

    if on_paso:
        on_paso("[AUDITOR] Consejo en paralelo — Zonas/Capas + Impacto...")

    with ThreadPoolExecutor(max_workers=2) as pool:
        futuros = {
            pool.submit(
                llamar_obrero_con_reintentos,
                "Obrero Zonas/Capas",
                prompt_zonas,
                log=log,
                log_lock=log_lock,
            ): "zonas",
            pool.submit(
                llamar_obrero_con_reintentos,
                "Obrero Impacto",
                prompt_impacto,
                log=log,
                log_lock=log_lock,
            ): "impacto",
        }
        for futuro in as_completed(futuros):
            _vaciar_log(log, log_lock, on_paso)
            clave = futuros[futuro]
            resultados[clave] = futuro.result()
            _vaciar_log(log, log_lock, on_paso)

    _vaciar_log(log, log_lock, on_paso)
    if on_paso:
        on_paso("[AUDITOR] Obreros completados.")

    return resultados["zonas"], resultados["impacto"]


def _extraer_bloque_seccion(texto: str, titulo_parcial: str) -> str | None:
    """Extrae un bloque ## ... hasta el siguiente ## o fin."""
    patron = rf"(##[^\n]*{re.escape(titulo_parcial)}[^\n]*\n.*?)(?=\n## |\Z)"
    match = re.search(patron, texto, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else None


def _bloque_zonas(respuesta_zonas: str) -> str:
    bloque = _extraer_bloque_seccion(respuesta_zonas, "🎯")
    if bloque:
        return bloque
    limpio = respuesta_zonas.strip()
    if not limpio:
        return "## 🎯 Zonas Afectadas\nNinguna"
    return f"## 🎯 Zonas Afectadas\n{limpio}"


def _bloque_capas(respuesta_zonas: str) -> str | None:
    capas = _extraer_bloque_seccion(respuesta_zonas, "Capas")
    if not capas:
        return None
    from auditor_deduplicacion import _seccion_es_nada_util

    if _seccion_es_nada_util(capas):
        return None
    return capas


def _bloque_impacto(respuesta_impacto: str, emoji: str, titulo: str) -> str:
    bloque = _extraer_bloque_seccion(respuesta_impacto, emoji)
    if bloque:
        return bloque
    return f"## {emoji} {titulo}\nNinguna"


def compilar_reporte_supervisor(respuesta_zonas: str, respuesta_impacto: str) -> str:
    """Supervisor: ensambla el Markdown final del Reporte de Cambios."""
    partes = [_bloque_zonas(respuesta_zonas)]
    capas = _bloque_capas(respuesta_zonas)
    if capas:
        partes.append(capas)
    partes.extend(
        [
            _bloque_impacto(respuesta_impacto, "🟢", "Nuevas Reglas"),
            _bloque_impacto(respuesta_impacto, "🟡", "Fusiones/Complementos"),
            _bloque_impacto(respuesta_impacto, "🔴", "Contradicciones/Descartes"),
        ]
    )
    return sanitizar_reporte_auditor("\n\n".join(partes))
