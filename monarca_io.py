"""
Utilidades I/O de Monarca — consola segura y limpieza de texto (Streamlit + Windows).
"""

from __future__ import annotations

import contextlib
import io
import re
import sys

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _StreamSeguro:
    """Envuelve stdout/stderr para que un flush fallido no tumbe Streamlit."""

    def __init__(self, original):
        self._original = original
        self._monarca_safe = True

    def write(self, data) -> int:
        if not data:
            return 0
        try:
            return self._original.write(data)
        except OSError:
            return len(data)

    def flush(self) -> None:
        try:
            self._original.flush()
        except OSError:
            pass

    def isatty(self) -> bool:
        try:
            return self._original.isatty()
        except OSError:
            return False

    def fileno(self):
        try:
            return self._original.fileno()
        except OSError as exc:
            raise exc

    def __getattr__(self, name):
        return getattr(self._original, name)


def instalar_consola_segura() -> None:
    """Instalar una sola vez al arrancar el panel."""
    for nombre in ("stdout", "stderr"):
        actual = getattr(sys, nombre, None)
        if actual is None or getattr(actual, "_monarca_safe", False):
            continue
        setattr(sys, nombre, _StreamSeguro(actual))


def sanitizar_texto_entrada(texto: str) -> str:
    if not texto:
        return ""
    try:
        texto = texto.encode("utf-8", "ignore").decode("utf-8")
    except (UnicodeError, AttributeError):
        texto = str(texto)
    limpio = _CONTROL_CHARS.sub("", texto.replace("\x00", ""))
    return limpio.strip()


def _en_streamlit() -> bool:
    return "streamlit" in sys.modules


@contextlib.contextmanager
def silenciar_consola():
    """Captura salida de librerías sin tocar el stdout de Streamlit."""
    if not _en_streamlit():
        yield
        return

    sink_out = io.StringIO()
    sink_err = io.StringIO()
    with contextlib.redirect_stdout(sink_out), contextlib.redirect_stderr(sink_err):
        yield


def log_terminal(mensaje: str) -> None:
    if _en_streamlit():
        return

    linea = f"{mensaje}\n"
    try:
        for stream in (sys.__stdout__, sys.__stderr__):
            if stream is None:
                continue
            try:
                stream.write(linea)
                stream.flush()
                return
            except (OSError, UnicodeEncodeError, ValueError, AttributeError):
                buffer = getattr(stream, "buffer", None)
                if buffer is not None:
                    buffer.write(linea.encode("utf-8", errors="replace"))
                    buffer.flush()
                    return
    except Exception:
        return
