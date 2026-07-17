#!/usr/bin/env python3
"""Curación editorial automática + listado de pendientes humanos."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CK_DEFAULT = "fundacional_qwen14_v1"
LISTADO = ROOT / "logs_caja_negra" / "CORRECCIONES_PENDIENTES_HUMANO.md"


def _entorno() -> None:
    os.environ.setdefault("MONARCA_CHECKPOINT_DIR", str(ROOT / "data" / "checkpoints"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Curación editorial manual_v2/")
    parser.add_argument("--checkpoint-id", default=CK_DEFAULT)
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    args = parser.parse_args()

    _entorno()
    from manual_editorial import escribir_listado_pendientes, ejecutar_curacion_editorial
    from staging_fase2 import StagingFase2Store

    store = StagingFase2Store(args.checkpoint_id.strip(), checkpoint_dir=args.checkpoint_dir)

    print(f"\n[CURAR] Editorial · checkpoint=`{args.checkpoint_id}`\n", flush=True)

    def avisar(msg: str) -> None:
        print(msg, flush=True)

    out = ejecutar_curacion_editorial(store, on_progreso=avisar)
    escribir_listado_pendientes(LISTADO, out["pendientes"], stats_curacion=out["stats"])
    print(f"\n[CURAR] Fin · {out['stats']}", flush=True)
    print(f"[CURAR] Listado humano: {LISTADO.relative_to(ROOT)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
