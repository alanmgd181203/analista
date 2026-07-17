"""
Lexicón de Dominio — glosario aprendido desde tus notas.

Sin preset: empieza vacío y crece cuando defines términos en tus notas.
"""

from __future__ import annotations

import os
import re
from datetime import datetime, timezone

from monarca_io import log_terminal

MANUAL_V2_DIR = "manual_v2"
GLOSARIO_ARCHIVO = "00_glosario.md"
INSTRUCCIONES_ARCHIVO = "00_instrucciones_base.md"
GLOSARIO_PATH = os.path.join(MANUAL_V2_DIR, GLOSARIO_ARCHIVO)
INSTRUCCIONES_PATH = os.path.join(MANUAL_V2_DIR, INSTRUCCIONES_ARCHIVO)
LOG_PATH = os.path.join("data", "logs", "lexicon.log")

ARCHIVOS_SISTEMA = frozenset({GLOSARIO_ARCHIVO, INSTRUCCIONES_ARCHIVO})
PREFIJO_LOG = "[LEXICON]"

# Preset Solo Leveling en prompts — desactivado; el vocabulario lo defines tú en las notas.
LEXICON_ACTIVO = False

__all__ = [
    "ARCHIVOS_SISTEMA",
    "GLOSARIO_ARCHIVO",
    "GLOSARIO_PATH",
    "INSTRUCCIONES_ARCHIVO",
    "INSTRUCCIONES_PATH",
    "LEXICON_ACTIVO",
    "aplicar_lexicon",
    "eliminar_archivos_lexicon",
    "ensure_glosario_usuario",
    "ensure_lexicon_files",
    "extraer_mapeos_desde_texto",
    "formatear_vocabulario_prompt",
    "lexicon_activo",
    "listar_mapeos",
    "procesar_instrucciones_lexicon",
    "refactorizar_manual",
    "registrar_mapeos",
    "renombrar_termino_dominio",
    "tiene_mapeos",
]

GLOSARIO_VACIO = """# Glosario del Códice — Lexicón aprendido

> Se completa cuando defines términos en tus notas o editando esta tabla.

## Mapeo técnico → Dominio

| Término técnico | Término del Dominio |
|---|---|

## Términos obsoletos (renombrados)

| Término viejo | Término actual |
|---|---|
"""

_PATRONES_MAPEO: list[re.Pattern[str]] = [
    re.compile(
        r"(?:de ahora en adelante|daqui en adelante)[,:]?\s+"
        r"['\"]?(.+?)['\"]?\s+(?:es|ser[aá]|llamaremos|entendemos como)\s+"
        r"['\"]?(.+?)['\"]?(?:[.\n]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b([\w-]{2,40})\s+lo entenderemos (?:como|con)\s+['\"]?([\w-]+)['\"]?(?:[.\n]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"entenderemos\s+['\"]?([\w-]{2,40})['\"]?\s+(?:como|con)\s+['\"]?([\w-]+)['\"]?(?:[.\n]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"llamemos\s+(?:a\s+)?['\"]?([\w-]{2,40})['\"]?\s+(?:como|por|con)\s+['\"]?([\w-]+)['\"]?(?:[.\n]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"renombrar\s+['\"]?([\w-]{2,40})['\"]?\s+(?:a|por|como|con)\s+['\"]?([\w-]+)['\"]?(?:[.\n]|$)",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$",
        re.MULTILINE,
    ),
]


def lexicon_activo() -> bool:
    """Modo preset completo (Solo Leveling en prompts)."""
    return LEXICON_ACTIVO


def _log(mensaje: str) -> None:
    log_terminal(f"{PREFIJO_LOG} {mensaje}")


def _log_persistente(mensaje: str) -> None:
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    marca = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{marca}] {mensaje}\n")
    _log(mensaje)


def _leer_archivo(ruta: str) -> str:
    if not os.path.exists(ruta):
        return ""
    with open(ruta, "r", encoding="utf-8") as f:
        return f.read()


def _parsear_tabla(contenido: str, encabezados_validos: tuple[str, ...]) -> list[tuple[str, str]]:
    filas: list[tuple[str, str]] = []
    for linea in contenido.splitlines():
        if not linea.strip().startswith("|"):
            continue
        if re.match(r"^\|\s*-+", linea):
            continue
        partes = [p.strip() for p in linea.split("|")[1:-1]]
        if len(partes) < 2:
            continue
        if partes[0].lower() in encabezados_validos:
            continue
        filas.append((partes[0], partes[1]))
    return filas


def ensure_glosario_usuario() -> None:
    """Crea glosario vacío si aún no existe."""
    os.makedirs(MANUAL_V2_DIR, exist_ok=True)
    if not os.path.exists(GLOSARIO_PATH):
        with open(GLOSARIO_PATH, "w", encoding="utf-8") as f:
            f.write(GLOSARIO_VACIO)
        _log(f"Creado `{GLOSARIO_PATH}` (vacío, listo para aprender).")


def cargar_glosario() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    if not os.path.exists(GLOSARIO_PATH):
        return [], []
    contenido = _leer_archivo(GLOSARIO_PATH)
    cuerpo = contenido.split("## Términos obsoletos")[0]
    mapeo = _parsear_tabla(cuerpo, ("término técnico", "termino tecnico"))
    obsoletos_raw = (
        contenido.split("## Términos obsoletos")[-1]
        if "obsoletos" in contenido.lower()
        else ""
    )
    obsoletos = _parsear_tabla(obsoletos_raw, ("término viejo", "termino viejo"))
    return mapeo, obsoletos


def tiene_mapeos() -> bool:
    mapeo, obsoletos = cargar_glosario()
    return bool(mapeo or obsoletos)


def invalidar_cache_glosario() -> None:
    return


def eliminar_archivos_lexicon() -> None:
    for ruta in (GLOSARIO_PATH, INSTRUCCIONES_PATH, LOG_PATH):
        if os.path.exists(ruta):
            os.remove(ruta)
            _log(f"Eliminado `{ruta}`.")


def _normalizar_par(origen: str, destino: str) -> tuple[str, str] | None:
    a = origen.strip().strip("\"'`")
    b = destino.strip().strip("\"'`").rstrip(".")
    if len(a) < 2 or len(b) < 2:
        return None
    if a.lower() in ("término técnico", "termino tecnico", "término viejo"):
        return None
    return a, b


def extraer_mapeos_desde_texto(texto: str) -> list[tuple[str, str]]:
    """Detecta definiciones de términos en notas naturales."""
    if not texto or not texto.strip():
        return []

    vistos: set[tuple[str, str]] = set()
    resultados: list[tuple[str, str]] = []

    for patron in _PATRONES_MAPEO:
        for match in patron.finditer(texto):
            par = _normalizar_par(match.group(1), match.group(2))
            if par and par not in vistos:
                vistos.add(par)
                resultados.append(par)

    return resultados


def registrar_mapeos(pares: list[tuple[str, str]]) -> int:
    """Añade o actualiza entradas en 00_glosario.md."""
    if not pares:
        return 0

    ensure_glosario_usuario()
    mapeo_dict = dict(cargar_glosario()[0])
    nuevos = 0
    for origen, destino in pares:
        if mapeo_dict.get(origen) != destino:
            mapeo_dict[origen] = destino
            nuevos += 1

    if nuevos == 0:
        return 0

    _, obsoletos = cargar_glosario()
    lineas_mapeo = "\n".join(f"| {k} | {v} |" for k, v in sorted(mapeo_dict.items()))
    lineas_obs = "\n".join(f"| {k} | {v} |" for k, v in obsoletos) if obsoletos else ""

    contenido = (
        "# Glosario del Códice — Lexicón aprendido\n\n"
        "> Definido por tus notas y editable a mano.\n\n"
        "## Mapeo técnico → Dominio\n\n"
        "| Término técnico | Término del Dominio |\n|---|---|\n"
        f"{lineas_mapeo}\n\n"
        "## Términos obsoletos (renombrados)\n\n"
        "| Término viejo | Término actual |\n|---|---|\n"
    )
    if lineas_obs:
        contenido += f"{lineas_obs}\n"

    with open(GLOSARIO_PATH, "w", encoding="utf-8") as f:
        f.write(contenido)

    for origen, destino in pares:
        _log_persistente(f"Mapeo aprendido: `{origen}` → `{destino}`.")
    return nuevos


def procesar_instrucciones_lexicon(texto: str) -> list[tuple[str, str]]:
    """Extrae y registra mapeos declarados en el texto de entrada."""
    pares = extraer_mapeos_desde_texto(texto)
    if pares:
        registrar_mapeos(pares)
        _log(f"{len(pares)} término(s) aprendido(s) del texto de entrada.")
    return pares


def _reemplazos_ordenados(pares: list[tuple[str, str]]) -> list[tuple[str, str]]:
    return sorted(pares, key=lambda p: len(p[0]), reverse=True)


def aplicar_lexicon(texto: str) -> str:
    """Aplica mapeos aprendidos y renombres obsoletos."""
    if not texto or not texto.strip():
        return texto

    mapeo, obsoletos = cargar_glosario()
    if not mapeo and not obsoletos:
        return texto

    resultado = texto
    for viejo, nuevo in _reemplazos_ordenados(obsoletos):
        if viejo and viejo in resultado:
            resultado = resultado.replace(viejo, nuevo)
    for origen, destino in _reemplazos_ordenados(mapeo):
        if origen and origen in resultado:
            resultado = resultado.replace(origen, destino)
    return resultado


def formatear_vocabulario_prompt() -> str:
    if not lexicon_activo():
        return ""
    mapeo, _ = cargar_glosario()
    if not mapeo:
        return "(Glosario vacío.)"
    lineas = [f"- `{tec}` → **{dom}**" for tec, dom in mapeo[:40]]
    return "\n".join(lineas)


def listar_mapeos() -> list[tuple[str, str]]:
    mapeo, _ = cargar_glosario()
    return list(mapeo)


def renombrar_termino_dominio(viejo: str, nuevo: str) -> int:
    """Registra renombre global y refactoriza el manual."""
    ensure_glosario_usuario()
    contenido = _leer_archivo(GLOSARIO_PATH)

    if "## Términos obsoletos" not in contenido:
        contenido = contenido.rstrip() + (
            "\n\n## Términos obsoletos (renombrados)\n\n"
            "| Término viejo | Término actual |\n|---|---|\n"
        )
    if f"| {viejo} |" not in contenido:
        contenido += f"| {viejo} | {nuevo} |\n"
        with open(GLOSARIO_PATH, "w", encoding="utf-8") as f:
            f.write(contenido)
        _log_persistente(f"Renombre registrado: `{viejo}` → `{nuevo}`.")

    mapeo, _ = cargar_glosario()
    actualizado = {k: (nuevo if v == viejo else v) for k, v in mapeo.items()}
    if actualizado != dict(mapeo):
        registrar_mapeos(list(actualizado.items()))

    return refactorizar_manual()


def refactorizar_manual() -> int:
    """Barrido selectivo del manual con el glosario vigente."""
    if not tiene_mapeos():
        return 0

    modificados = 0
    if not os.path.isdir(MANUAL_V2_DIR):
        return 0

    for nombre in os.listdir(MANUAL_V2_DIR):
        if not nombre.endswith(".md") or nombre in ARCHIVOS_SISTEMA:
            continue
        ruta = os.path.join(MANUAL_V2_DIR, nombre)
        with open(ruta, "r", encoding="utf-8") as f:
            original = f.read()
        actualizado = aplicar_lexicon(original)
        if actualizado != original:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(actualizado)
            modificados += 1
            _log_persistente(f"Refactorizado `{nombre}`.")

    if modificados:
        _log_persistente(f"Barrido completado — {modificados} archivo(s).")
    return modificados


# Compatibilidad con ensure_manual_v2_structure
def ensure_lexicon_files() -> None:
    ensure_glosario_usuario()
