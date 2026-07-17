#!/usr/bin/env python3
"""
Reparación manual_v2/ — aplica blindajes de código al contenido existente.

No re-corre Fase 1/2/3 completas. Reconstruye:
  - sandbox/ desde Chroma + meta staging (brainstorm)
  - Códice producción desde Chroma + meta staging (producción)

Uso:
  reparar_manual_checkpoint.cmd
  python reparar_manual_checkpoint.py --checkpoint-id fundacional_qwen14_v1
  python reparar_manual_checkpoint.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CK_DEFAULT = "fundacional_qwen14_v1"
INDICE = ROOT / "logs_caja_negra" / "REPARACION_MANUAL.md"


def _entorno() -> None:
    os.environ.setdefault("MONARCA_CHECKPOINT_DIR", str(ROOT / "data" / "checkpoints"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Reparar manual_v2 desde staging + Chroma")
    parser.add_argument("--checkpoint-id", default=CK_DEFAULT)
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    _entorno()
    ck_id = args.checkpoint_id.strip()
    ck_dir = args.checkpoint_dir or (ROOT / "data" / "checkpoints")

    from manual_repair import escribir_indice_reparacion, ejecutar_reparacion
    from staging_fase2 import StagingFase2Store

    store = StagingFase2Store(ck_id, checkpoint_dir=ck_dir)
    resumen = store.resumen()
    if resumen["fase3_completados"] == 0:
        print(
            "ERROR: Fase 3 sin completar — ejecuta correr_fase3_completa.cmd primero.",
            file=sys.stderr,
        )
        return 1

    print(
        f"\n[REPARAR] checkpoint=`{ck_id}` · "
        f"fase3={resumen['fase3_completados']}/{resumen['objetivo_shards']}",
        flush=True,
    )

    def avisar(msg: str) -> None:
        print(msg, flush=True)

    stats = ejecutar_reparacion(store, dry_run=args.dry_run, on_progreso=avisar)
    escribir_indice_reparacion(INDICE, checkpoint_id=ck_id, stats=stats)
    print(f"\n[REPARAR] Fin · {stats} · índice: {INDICE.relative_to(ROOT)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
