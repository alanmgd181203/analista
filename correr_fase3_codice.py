#!/usr/bin/env python3
"""
Fase 3 — Bibliotecario + Códice + Compostera desde staging Fase 2.

Procesa por ráfaga en orden cronológico. No re-ejecuta destilación.

Uso:
  correr_fase3_completa.cmd
  correr_fase3_reanudar.cmd
  correr_fase3_prueba_10.cmd
  python correr_fase3_codice.py --checkpoint-id fundacional_qwen14_v1 --limite-rafagas 10
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent
CK_DEFAULT = "fundacional_qwen14_v1"
INDICE_ULTIMA_CORRIDA = ROOT / "logs_caja_negra" / "ULTIMA_CORRIDA_FASE3.md"


def _entorno() -> None:
    os.environ.pop("MONARCA_SOLO_DESTILACION", None)
    os.environ.pop("MONARCA_FORZAR_DESTILADOR_OLLAMA", None)
    os.environ.pop("MONARCA_FASE2_VOZ_MONARCA", None)
    os.environ.setdefault("MONARCA_SIM_V5_ONLY", "1")
    os.environ.setdefault("MONARCA_CHECKPOINT_DIR", str(ROOT / "data" / "checkpoints"))
    os.environ.setdefault("MONARCA_MODEL_DIRECTOR", "llama3:latest")
    os.environ.setdefault("MONARCA_MODEL_BIBLIOTECARIO", "llama3:latest")
    os.environ.setdefault("MONARCA_TIMEOUT_OBRERO", "900")
    os.environ.setdefault("MONARCA_TIMEOUT_BIBLIOTECARIO", "600")
    os.environ.setdefault("MONARCA_OLLAMA_KEEP_ALIVE", "30m")


def _escribir_indice_ultima_corrida(
    *,
    checkpoint_id: str,
    staging_resumen: dict[str, Any],
    stats: dict[str, int],
    limite_rafagas: int | None,
) -> None:
    INDICE_ULTIMA_CORRIDA.parent.mkdir(parents=True, exist_ok=True)
    lineas = [
        "# Última corrida Fase 3 — índice para auditoría",
        "",
        f"- **Checkpoint:** `{checkpoint_id}`",
        f"- **Generado UTC:** {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"- **Modelo:** `{os.environ.get('MONARCA_MODEL_BIBLIOTECARIO') or os.environ.get('MONARCA_MODEL_DIRECTOR', 'llama3:latest')}`",
        f"- **Límite ráfagas:** {limite_rafagas if limite_rafagas else 'todas (185)'}",
        f"- **Staging Fase 2:** `{staging_resumen.get('fase2_completados')}`/"
        f"`{staging_resumen.get('objetivo_shards')}` · `{staging_resumen.get('estado_fase2')}`",
        f"- **Fase 3 completados:** `{staging_resumen.get('fase3_completados')}`/"
        f"`{staging_resumen.get('objetivo_shards')}` · `{staging_resumen.get('estado_fase3')}`",
        f"- **Errores Fase 3:** {staging_resumen.get('errores_fase3', 0)}",
        "",
        "## Tracks procesados (esta corrida)",
        "",
    ]
    for track, cnt in sorted(stats.items()):
        lineas.append(f"- `{track}`: **{cnt}**")
    lineas.extend(
        [
            "",
            "## Archivos",
            "",
            f"- `{INDICE_ULTIMA_CORRIDA.relative_to(ROOT).as_posix()}` (este archivo)",
            f"- `logs_caja_negra/FASE2_COMPLETADA.md` — referencia Fase 2",
            f"- `data/staging_fase2/{checkpoint_id}/manifest.json`",
            "",
            "## Reanudar",
            "",
            "```bat",
            "correr_fase3_completa.cmd",
            "correr_fase3_reanudar.cmd",
            "```",
            "",
        ]
    )
    INDICE_ULTIMA_CORRIDA.write_text("\n".join(lineas), encoding="utf-8")


def _persistir_unidad(
    record: dict[str, Any],
    staging: Any,
    *,
    on_progreso: Callable[[str], None] | None = None,
    sincronizar: bool = False,
) -> str:
    shard_id = str(record.get("shard_id") or "")
    ideas = list(record.get("ideas") or [])
    track = str(record.get("track") or "")

    def avisar(msg: str) -> None:
        if on_progreso:
            on_progreso(msg)

    if track == "conflicto" or any(i.get("modo_conflicto") for i in ideas):
        avisar(f"[FASE3] Conflicto Tribunal · {shard_id} — omitido (espera humana)")
        staging.marcar_fase3_completado(shard_id, detalle="conflicto_omitido")
        return "conflicto"

    if track == "brainstorm" or any(i.get("modo_brainstorm") for i in ideas):
        from track_b_incubacion import ejecutar_track_b

        texto = str(record.get("texto_brainstorm") or record.get("texto_procesado") or "")
        triage = dict(record.get("triage_compostera") or record.get("triage") or {})
        avisar(f"[FASE3] Track B · {shard_id} · Chroma sandbox + sync")
        resultado = ejecutar_track_b(texto, on_progreso=avisar, triage=triage, solo_destilacion=False)
        staging.marcar_fase3_completado(
            shard_id,
            resultados=[resultado],
            detalle=str(resultado.get("accion_sandbox") or ""),
        )
        return "brainstorm"

    from arquitecto_archivo import procesar_lote, sincronizar_manual_v2

    produccion = [i for i in ideas if not i.get("modo_brainstorm") and not i.get("modo_conflicto")]
    if not produccion:
        avisar(f"[FASE3] Sin ideas producción · {shard_id}")
        staging.marcar_fase3_completado(shard_id, detalle="sin_ideas")
        return "vacio"

    avisar(f"[FASE3] Track A · {shard_id} · Bibliotecario + Chroma")
    try:
        resultados = procesar_lote(produccion, on_progreso=avisar)
    except Exception as exc:
        staging.registrar_error_fase3(shard_id, str(exc))
        return "error"

    if sincronizar and resultados:
        from manual_repair import enriquecer_resultados_sync

        avisar("[FASE3] Sync manual_v2/…")
        sincronizar_manual_v2(enriquecer_resultados_sync(resultados, produccion))

    staging.marcar_fase3_completado(shard_id, resultados=resultados)
    return "produccion"


def main() -> int:
    parser = argparse.ArgumentParser(description="Fase 3 — Códice desde staging")
    parser.add_argument("--checkpoint-id", default=CK_DEFAULT)
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument("--limite-rafagas", type=int, default=None)
    parser.add_argument("--offset-rafagas", type=int, default=0)
    parser.add_argument("--rafagas", default="", help="IDs separados por coma")
    parser.add_argument("--sync", action="store_true", help="Sincronizar manual_v2 tras cada unidad")
    parser.add_argument("--incluir-completados", action="store_true")
    args = parser.parse_args()

    _entorno()
    ck_id = args.checkpoint_id.strip()
    ck_dir = args.checkpoint_dir or (ROOT / "data" / "checkpoints")
    rafagas_ids = [p.strip() for p in args.rafagas.split(",") if p.strip()] or None

    from staging_fase2 import StagingFase2Store

    staging = StagingFase2Store(ck_id, checkpoint_dir=ck_dir)
    resumen_prev = staging.resumen()
    if resumen_prev["fase2_completados"] == 0:
        print(
            "ERROR: staging Fase 2 vacío — ejecuta correr_fase2_destilacion.py primero.",
            file=sys.stderr,
        )
        return 1

    pendientes = staging.iterar_pendientes_fase3(
        limite_rafagas=args.limite_rafagas,
        offset_rafagas=args.offset_rafagas,
        rafagas_ids=rafagas_ids,
        omitir_completados=not args.incluir_completados,
    )

    print(
        f"\n[FASE3] Códice · `{ck_id}` · pendientes={len(pendientes)} · "
        f"staging {resumen_prev['fase2_completados']}/{resumen_prev['objetivo_shards']}",
        flush=True,
    )
    print(f"[FASE3] Staging → {staging.base}\n", flush=True)

    if not pendientes:
        print("[FASE3] Nada pendiente — Fase 3 ya completada o sin destilados.", flush=True)
        return 0

    stats: dict[str, int] = {}
    rafaga_actual = ""
    for record in pendientes:
        rid = str(record.get("rafaga_id") or "")
        if rid and rid != rafaga_actual:
            rafaga_actual = rid
            print(f"\n[FASE3] ── Ráfaga {rafaga_actual} ──", flush=True)

        shard_id = record.get("shard_id", "?")
        print(
            f"\n[FASE3] Shard {record.get('indice')}/{record.get('total')} · {shard_id}",
            flush=True,
        )

        def avisar(msg: str) -> None:
            print(msg, flush=True)

        estado = _persistir_unidad(
            record,
            staging,
            on_progreso=avisar,
            sincronizar=args.sync,
        )
        stats[estado] = stats.get(estado, 0) + 1

    resumen = staging.resumen()
    _escribir_indice_ultima_corrida(
        checkpoint_id=ck_id,
        staging_resumen=resumen,
        stats=stats,
        limite_rafagas=args.limite_rafagas,
    )
    print(
        f"\n[FASE3] Fin · {stats} · "
        f"fase3={resumen['fase3_completados']}/{resumen['objetivo_shards']} · "
        f"estado={resumen['estado_fase3']}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
