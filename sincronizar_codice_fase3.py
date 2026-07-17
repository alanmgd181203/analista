#!/usr/bin/env python3
"""
Sync Códice producción: Chroma → manual_v2/ (post Fase 3 sin --sync).

La corrida Fase 3 persiste Track A en Chroma vía `procesar_lote` pero solo escribe
`manual_v2/01-04` si se pasó `--sync`. Este script cierra esa brecha sin re-procesar
Compostera ni duplicar vectores.

Uso:
  sincronizar_codice_fase3.cmd
  python sincronizar_codice_fase3.py --checkpoint-id fundacional_qwen14_v1
  python sincronizar_codice_fase3.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CK_DEFAULT = "fundacional_qwen14_v1"
INDICE_SYNC = ROOT / "logs_caja_negra" / "SYNC_CODICE_FASE3.md"


def _entorno() -> None:
    os.environ.setdefault("MONARCA_CHECKPOINT_DIR", str(ROOT / "data" / "checkpoints"))


def _tamano_fragmentos() -> dict[str, int]:
    from manual_zonas import MANUAL_V2_DIR

    base = ROOT / MANUAL_V2_DIR
    if not base.is_dir():
        return {}
    out: dict[str, int] = {}
    for path in sorted(base.glob("*.md")):
        if path.name.startswith("00_") or path.name[:2].isdigit():
            out[path.name] = path.stat().st_size
    return out


def _escribir_indice(
    *,
    checkpoint_id: str,
    staging_resumen: dict[str, Any],
    n_chroma: int,
    sync_resultados: list[dict],
    tamanos_antes: dict[str, int],
    tamanos_despues: dict[str, int],
    dry_run: bool,
) -> None:
    INDICE_SYNC.parent.mkdir(parents=True, exist_ok=True)
    utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lineas = [
        "# Sync Códice Fase 3 — Chroma → manual_v2/",
        "",
        f"- **Generado UTC:** {utc}",
        f"- **Checkpoint:** `{checkpoint_id}`",
        f"- **Modo:** {'dry-run (sin escritura)' if dry_run else 'sync aplicado'}",
        f"- **Fase 3:** `{staging_resumen.get('fase3_completados')}`/"
        f"`{staging_resumen.get('objetivo_shards')}` · `{staging_resumen.get('estado_fase3')}`",
        f"- **Bloques Chroma producción:** {n_chroma}",
        f"- **Fragmentos actualizados:** {len(sync_resultados)}",
        "",
    ]
    if sync_resultados:
        lineas.append("## Fragmentos sincronizados")
        lineas.append("")
        for item in sync_resultados:
            lineas.append(
                f"- `{item.get('archivo')}` · {item.get('bloques', 0)} bloque(s)"
            )
        lineas.append("")
    if tamanos_antes or tamanos_despues:
        lineas.extend(["## Tamaños manual_v2/ (producción)", ""])
        archivos = sorted(set(tamanos_antes) | set(tamanos_despues))
        for nombre in archivos:
            antes = tamanos_antes.get(nombre, 0)
            despues = tamanos_despues.get(nombre, 0)
            delta = despues - antes
            signo = "+" if delta >= 0 else ""
            lineas.append(
                f"- `{nombre}`: {antes} → {despues} bytes ({signo}{delta})"
            )
        lineas.append("")
    lineas.extend(
        [
            "## Comando",
            "",
            "```bat",
            "sincronizar_codice_fase3.cmd",
            "```",
            "",
        ]
    )
    INDICE_SYNC.write_text("\n".join(lineas), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Sync Códice producción Chroma → manual_v2/ (post Fase 3)"
    )
    parser.add_argument("--checkpoint-id", default=CK_DEFAULT)
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Solo listar bloques Chroma y fragmentos afectados; no escribir",
    )
    args = parser.parse_args()

    _entorno()
    ck_id = args.checkpoint_id.strip()
    ck_dir = args.checkpoint_dir or (ROOT / "data" / "checkpoints")

    from staging_fase2 import StagingFase2Store

    staging = StagingFase2Store(ck_id, checkpoint_dir=ck_dir)
    resumen = staging.resumen()

    if resumen["fase3_completados"] == 0:
        print(
            "ERROR: Fase 3 sin shards completados — ejecuta correr_fase3_completa.cmd primero.",
            file=sys.stderr,
        )
        return 1

    from arquitecto_archivo import (
        exportar_resultados_codice_desde_chroma,
        sincronizar_manual_v2,
    )

    print(
        f"\n[SYNC-CODICE] checkpoint=`{ck_id}` · "
        f"fase3={resumen['fase3_completados']}/{resumen['objetivo_shards']} · "
        f"estado={resumen['estado_fase3']}",
        flush=True,
    )

    resultados = exportar_resultados_codice_desde_chroma()
    print(f"[SYNC-CODICE] Bloques Chroma producción: {len(resultados)}", flush=True)

    if not resultados:
        print(
            "[SYNC-CODICE] Sin bloques producción en Chroma — nada que sincronizar.",
            flush=True,
        )
        _escribir_indice(
            checkpoint_id=ck_id,
            staging_resumen=resumen,
            n_chroma=0,
            sync_resultados=[],
            tamanos_antes=_tamano_fragmentos(),
            tamanos_despues=_tamano_fragmentos(),
            dry_run=args.dry_run,
        )
        return 0

    fragmentos = sorted({r.get("fragmento", "?") for r in resultados})
    print(f"[SYNC-CODICE] Fragmentos destino: {', '.join(fragmentos)}", flush=True)

    if args.dry_run:
        for r in resultados[:5]:
            print(
                f"  · {r.get('accion')} · {r.get('etiqueta')} → {r.get('fragmento')}",
                flush=True,
            )
        if len(resultados) > 5:
            print(f"  … y {len(resultados) - 5} más", flush=True)
        _escribir_indice(
            checkpoint_id=ck_id,
            staging_resumen=resumen,
            n_chroma=len(resultados),
            sync_resultados=[],
            tamanos_antes=_tamano_fragmentos(),
            tamanos_despues=_tamano_fragmentos(),
            dry_run=True,
        )
        print(f"\n[SYNC-CODICE] Dry-run OK — índice: {INDICE_SYNC.relative_to(ROOT)}", flush=True)
        return 0

    tamanos_antes = _tamano_fragmentos()
    print("[SYNC-CODICE] Integrando manual_v2/ (transacción atómica)…", flush=True)
    from manual_repair import enriquecer_resultados_sync, iterar_destilados_checkpoint

    destilados = iterar_destilados_checkpoint(staging)
    ideas_prod: list[dict] = []
    for rec in destilados:
        if str(rec.get("track") or "") == "produccion" or any(
            not i.get("modo_brainstorm") for i in (rec.get("ideas") or [])
        ):
            ideas_prod.extend(
                i
                for i in (rec.get("ideas") or [])
                if not i.get("modo_brainstorm") and not i.get("modo_conflicto")
            )
    resultados_sync = enriquecer_resultados_sync(resultados, ideas_prod)
    sync_resultados = sincronizar_manual_v2(resultados_sync)
    tamanos_despues = _tamano_fragmentos()

    staging.registrar_sync_codice(
        bloques=len(resultados),
        fragmentos=len(sync_resultados),
    )

    _escribir_indice(
        checkpoint_id=ck_id,
        staging_resumen=resumen,
        n_chroma=len(resultados),
        sync_resultados=sync_resultados,
        tamanos_antes=tamanos_antes,
        tamanos_despues=tamanos_despues,
        dry_run=False,
    )

    print(
        f"\n[SYNC-CODICE] Fin · {len(sync_resultados)} fragmento(s) · "
        f"índice: {INDICE_SYNC.relative_to(ROOT)}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
