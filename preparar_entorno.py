"""
Prepara Monarca para un ciclo limpio de análisis de información.
- Restaura manual_v2/ a plantillas vacías
- Elimina ChromaDB y logs del Arquitecto
- Verifica dependencias Python y conexión Ollama
"""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
CHROMA_DIR = DATA_DIR / "chroma"
LOG_DIR = DATA_DIR / "logs"
INDICE_MAESTRO = DATA_DIR / "indice_maestro.json"
MANUAL_DIR = ROOT / "manual_v2"
LEGACY_MANUAL = ROOT / "manual_maestro.md"
ZONAS_BASE = (
    "01_capas_reglas.md",
    "02_perfiles_bots.md",
    "03_gestion_intercambios.md",
    "04_logica_tecnica.md",
)

DEPENDENCIAS = (
    "streamlit",
    "requests",
    "sentence_transformers",
    "numpy",
    "chromadb",
)

MODELOS_OLLAMA_MINIMOS = (
    "llama3:latest",
)


def _log(mensaje: str) -> None:
    print(mensaje, flush=True)


def resetear_manual() -> None:
    sys.path.insert(0, str(ROOT))
    from manual_zonas import MANUAL_ZONAS, write_zona

    if MANUAL_DIR.exists():
        for subdir in MANUAL_DIR.iterdir():
            if subdir.is_dir():
                shutil.rmtree(subdir)
                _log(f"  OK eliminado manual_v2/{subdir.name}/")
        for ruta in MANUAL_DIR.glob("*.md"):
            if ruta.name not in ZONAS_BASE:
                ruta.unlink()
                _log(f"  OK eliminado manual_v2/{ruta.name}")

    for archivo in ZONAS_BASE:
        write_zona(archivo, MANUAL_ZONAS[archivo]["default"])
        _log(f"  OK manual_v2/{archivo} restaurado")

    from lexicon_dominio import eliminar_archivos_lexicon

    eliminar_archivos_lexicon()

    if INDICE_MAESTRO.exists():
        INDICE_MAESTRO.unlink()
        _log("  OK eliminado data/indice_maestro.json")

    if LEGACY_MANUAL.exists():
        LEGACY_MANUAL.unlink()
        _log("  OK eliminado manual_maestro.md (legacy)")

    from manual_zonas import ensure_sandbox_estructura

    ensure_sandbox_estructura()
    _log("  OK manual_v2/sandbox/ — banco de semillas recreado")


def resetear_datos_vectoriales() -> None:
    if CHROMA_DIR.exists():
        shutil.rmtree(CHROMA_DIR)
        _log("  OK eliminado data/chroma/")

    log_path = LOG_DIR / "arquitecto.log"
    if log_path.exists():
        log_path.unlink()
        _log("  OK eliminado data/logs/arquitecto.log")

    digestor_log = LOG_DIR / "digestor.log"
    if digestor_log.exists():
        digestor_log.unlink()
        _log("  OK eliminado data/logs/digestor.log")


def verificar_dependencias() -> list[str]:
    faltantes = []
    for paquete in DEPENDENCIAS:
        if importlib.util.find_spec(paquete) is None:
            faltantes.append(paquete.replace("_", "-"))
    return faltantes


def instalar_dependencias() -> None:
    _log("Instalando dependencias Python...")
    subprocess.check_call(
        [sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")],
    )
    _log("  OK pip install -r requirements.txt")


def verificar_ollama() -> tuple[bool, list[str]]:
    try:
        import requests
    except ImportError:
        return False, ["requests no instalado"]

    try:
        response = requests.get("http://localhost:11434", timeout=5)
        response.raise_for_status()
    except requests.exceptions.RequestException as exc:
        return False, [f"Ollama no responde: {exc}"]

    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=10)
        response.raise_for_status()
        modelos = {
            item.get("name", "")
            for item in response.json().get("models", [])
        }
    except requests.exceptions.RequestException as exc:
        return False, [f"No se pudo listar modelos: {exc}"]

    faltantes = [m for m in MODELOS_OLLAMA_MINIMOS if m not in modelos]
    if faltantes:
        return False, [f"Modelo requerido no instalado: {', '.join(faltantes)}"]

    return True, sorted(modelos)


def main() -> int:
    _log("")
    _log("========================================")
    _log("  Monarca — Preparar entorno limpio")
    _log("========================================")
    _log("")

    _log("[1/5] Restaurando manual_v2/ e índice maestro...")
    resetear_manual()

    _log("")
    _log("[2/5] Limpiando ChromaDB y logs...")
    resetear_datos_vectoriales()

    from hilo_sesion import limpiar_hilo_sesion

    limpiar_hilo_sesion()
    _log("  OK eliminado data/hilo_sesion.json")

    from cola_ingesta import limpiar_cola

    limpiar_cola()
    _log("  OK eliminado data/cola_ingesta.json")

    from tribunal_conflictos import limpiar_tribunal

    limpiar_tribunal()
    _log("  OK eliminado data/conflictos_pendientes/")

    diag = ROOT / "diagnostico_cursor.md"
    if diag.exists():
        diag.unlink()
        _log("  OK eliminado diagnostico_cursor.md")

    _log("")
    _log("[3/5] Limpiando caché Python del proyecto...")
    cache = ROOT / "__pycache__"
    if cache.exists():
        shutil.rmtree(cache)
        _log("  OK eliminado __pycache__/")

    _log("")
    _log("[4/5] Verificando dependencias Python...")
    faltantes = verificar_dependencias()
    if faltantes:
        _log(f"  Faltan: {', '.join(faltantes)}")
        instalar_dependencias()
    else:
        _log("  OK todas las dependencias presentes")

    _log("")
    _log("[5/5] Verificando Ollama...")
    ok, info = verificar_ollama()
    if ok:
        _log("  OK Ollama activo")
        for modelo in info[:8]:
            _log(f"    · {modelo}")
        if len(info) > 8:
            _log(f"    · ... y {len(info) - 8} más")
    else:
        for linea in info:
            _log(f"  AVISO: {linea}")
        _log("  Ejecuta en otra terminal: ollama serve")
        _log("  Luego instala el modelo mínimo: ollama pull llama3")

    _log("")
    _log("Listo. Inicia el panel con:")
    _log("  python -m streamlit run panel_sombras.py")
    _log("  o doble clic en iniciar_panel.bat")
    _log("")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
