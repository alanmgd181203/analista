#!/usr/bin/env python3
"""
CLI blindado — Fase 1 (Aduana / render de referencia) sin Streamlit.

Uso:
  python ingest_checkpoint.py historial.txt --checkpoint-id fundacional_v1

Variables de entorno útiles:
  MONARCA_MODEL_OBRERO=gemma2:27b
  MONARCA_CHECKPOINT_DIR=data/checkpoints
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _configurar_entorno(args: argparse.Namespace) -> None:
    os.environ.setdefault("MONARCA_SOLO_CHECKPOINT", "1")
    os.environ.setdefault("MONARCA_CHECKPOINT", "1")
    if args.checkpoint_id:
        os.environ["MONARCA_CHECKPOINT_ID"] = args.checkpoint_id.strip()
    if args.checkpoint_dir:
        os.environ["MONARCA_CHECKPOINT_DIR"] = str(args.checkpoint_dir)
    if args.no_resume:
        os.environ["MONARCA_CHECKPOINT_RESUME"] = "0"
    else:
        os.environ.setdefault("MONARCA_CHECKPOINT_RESUME", "1")
    if args.modelo:
        os.environ["MONARCA_MODEL_OBRERO"] = args.modelo.strip()
    else:
        os.environ.setdefault("MONARCA_MODEL_OBRERO", "gemma2:27b")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingesta Fase 1 — pre-digestor con fascículos en disco (freno de mano)."
    )
    parser.add_argument(
        "archivo",
        type=Path,
        help="Ruta al archivo .txt o .md con el historial crudo",
    )
    parser.add_argument(
        "--checkpoint-id",
        default="",
        help="ID del fascículo (ej. fundacional_v1). Vacío = timestamp automático",
    )
    parser.add_argument(
        "--checkpoint-dir",
        type=Path,
        default=ROOT / "data" / "checkpoints",
        help="Directorio raíz de checkpoints (default: data/checkpoints)",
    )
    parser.add_argument(
        "--modelo",
        default="",
        help="Modelo Ollama para Aduana (ej. gemma2:27b). Default: MONARCA_MODEL_OBRERO",
    )
    parser.add_argument(
        "--no-resume",
        action="store_true",
        help="Reiniciar desde cero aunque exista manifest (borra fascículos previos)",
    )
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    _configurar_entorno(args)

    ruta = args.archivo.expanduser().resolve()
    if not ruta.is_file():
        print(f"ERROR: archivo no encontrado: {ruta}", file=sys.stderr)
        return 1

    from pipeline_conversacion import leer_archivo_ingesta
    from pre_digestor import pre_digestar

    print(f"[INGEST] Leyendo {ruta} …", flush=True)
    texto = leer_archivo_ingesta(ruta)
    if not (texto or "").strip():
        print("ERROR: archivo vacío", file=sys.stderr)
        return 1

    ck_id = (args.checkpoint_id or os.environ.get("MONARCA_CHECKPOINT_ID", "")).strip() or None
    ck_dir = args.checkpoint_dir

    store = None
    try:
        from staging_checkpoint import CheckpointStore

        store = CheckpointStore(ck_dir, ck_id)
        store.log_progreso(
            f"CLI inicio · archivo={ruta.name} · chars={len(texto):,} · id={store.checkpoint_id}"
        )
        print(
            f"[INGEST] Checkpoint `{store.checkpoint_id}` → {store.base}",
            flush=True,
        )
    except ImportError:
        pass

    def on_progreso(paso: str, pct: float, pendiente: str = "") -> None:
        linea = f"[{pct:5.1f}%] {paso}"
        if pendiente:
            linea += f" → {pendiente}"
        print(linea, flush=True)
        if store is not None:
            store.log_progreso(f"{pct:.0f}% {paso}")

    try:
        resultado = pre_digestar(
            texto,
            fuente=ruta.name,
            on_progreso=on_progreso,
            checkpoint_dir=ck_dir,
            checkpoint_id=ck_id,
            resume=not args.no_resume,
        )
    except KeyboardInterrupt:
        print("\n[INGEST] Interrumpido — reanuda con el mismo --checkpoint-id", flush=True)
        if store is not None:
            store.log_progreso("INTERRUMPIDO por usuario")
        return 130
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        if store is not None:
            store.log_progreso(f"ERROR: {exc}")
        return 1

    stats = resultado.stats
    ck = stats.get("checkpoint_id") or (store.checkpoint_id if store else "?")

    if stats.get("ya_completado"):
        print(
            f"[INGEST] Checkpoint `{ck}` ya estaba completado "
            f"({stats.get('shards_previos', 0)} fascículo(s)).",
            flush=True,
        )
        return 0

    unidades = stats.get("unidades", len(resultado.unidades))
    reduccion = stats.get("reduccion_pct", 0)
    print(
        f"[INGEST] Fase 1 OK · checkpoint `{ck}` · {unidades} unidad(es) · "
        f"−{reduccion}% peso muerto · sin pipeline Analista",
        flush=True,
    )
    if store is not None:
        print(f"[INGEST] Log: {store.progreso_log_path}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
