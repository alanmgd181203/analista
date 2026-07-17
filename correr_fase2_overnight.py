#!/usr/bin/env python3
"""
Fase 2 overnight — TODAS las ráfagas del checkpoint + reintentos + informe Fase 3.

Checkpoint fundacional_qwen14_v1: ~185 ráfagas · ~308 shards (~13 h a ~2,6 min/shard).

Uso:
  correr_fase2_overnight_gemma27.cmd
  python correr_fase2_overnight.py --checkpoint-id fundacional_qwen14_v1
  python correr_fase2_overnight.py --limite-rafagas 20   # subconjunto prueba
  python correr_fase2_overnight.py --desde-cero          # forzar wipe staging

Tras crash: correr_fase2_reanudar_gemma27.cmd (solo pendientes, sin wipe).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CK_DEFAULT = "fundacional_qwen14_v1"
INFORME_FASE3 = ROOT / "logs_caja_negra" / "PREPARACION_FASE3.md"
MAX_REINTENTOS = 3


def decidir_modo_pase1(
    resumen: dict[str, Any],
    *,
    desde_cero: bool = False,
) -> str:
    """'resumir' si hay progreso en staging; 'desde_cero' si corrida nueva o --desde-cero."""
    if desde_cero:
        return "desde_cero"
    if (
        int(resumen.get("fase2_completados") or 0) > 0
        and resumen.get("estado_fase2") == "en_progreso"
    ):
        return "resumir"
    return "desde_cero"


def _construir_cmd_pase1(
    py: str,
    ck_id: str,
    *,
    modo: str,
    limite_rafagas: int | None,
) -> list[str]:
    cmd = [py, "correr_fase2_destilacion.py", "--checkpoint-id", ck_id]
    if modo == "resumir":
        cmd.append("--solo-pendientes")
    else:
        cmd.extend(["--reiniciar-staging", "--forzar-redestilacion"])
    if limite_rafagas:
        cmd.extend(["--limite-rafagas", str(limite_rafagas)])
    return cmd


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run(cmd: list[str]) -> int:
    print(f"\n>>> {' '.join(cmd)}\n", flush=True)
    return subprocess.run(cmd, cwd=ROOT).returncode


def _escala_checkpoint(checkpoint_id: str) -> tuple[int, int]:
    from compilador_rafagas import cargar_rafagas_checkpoint, seleccionar_rafagas_checkpoint
    from staging_checkpoint import CHECKPOINTS_ROOT, CheckpointStore

    ck_dir = os.environ.get("MONARCA_CHECKPOINT_DIR") or CHECKPOINTS_ROOT
    store = CheckpointStore(ck_dir, checkpoint_id)
    rafagas = cargar_rafagas_checkpoint(store)
    _, shards = seleccionar_rafagas_checkpoint(store)
    return len(rafagas), len(shards)


def _escribir_informe_fase3(
    *,
    checkpoint_id: str,
    resumen: dict[str, Any],
    pendientes: list[str],
    pasos: list[str],
    rafagas_totales: int,
    shards_totales: int,
) -> None:
    INFORME_FASE3.parent.mkdir(parents=True, exist_ok=True)
    listo = resumen.get("estado_fase2") == "completado" and not pendientes
    lineas = [
        "# Preparación Fase 3 — post corrida overnight Fase 2",
        "",
        f"- **Generado UTC:** {_utc()}",
        f"- **Checkpoint:** `{checkpoint_id}`",
        f"- **Escala checkpoint:** {rafagas_totales} ráfagas · {shards_totales} shards",
        f"- **Perfil:** `{os.environ.get('MONARCA_FASE2_PERFIL', 'default')}`",
        f"- **Modelo Director:** `{os.environ.get('MONARCA_MODEL_DIRECTOR', '?')}`",
        "",
        "## Estado staging Fase 2",
        "",
        f"- Shards objetivo: **{resumen.get('objetivo_shards', '?')}**",
        f"- Completados: **{resumen.get('fase2_completados', '?')}**",
        f"- Estado: `{resumen.get('estado_fase2', '?')}`",
        f"- Errores Fase 2 (manifest): **{resumen.get('errores_fase2', 0)}**",
        f"- Pendientes tras reintentos: **{len(pendientes)}**",
        "",
        "## Pasos ejecutados (overnight)",
        "",
    ]
    for p in pasos:
        lineas.append(f"- {p}")
    lineas.extend(
        [
            "",
            "## Siguiente paso",
            "",
        ]
    )
    if listo:
        lineas.extend(
            [
                "Fase 2 **completa**. Ejecutar Fase 3 (Bibliotecario + Códice):",
                "",
                "```bat",
                "correr_fase3_codice.cmd",
                "```",
                "",
                "Corrida Fase 3 por subconjunto:",
                "",
                "```bat",
                f"python correr_fase3_codice.py --checkpoint-id {checkpoint_id} --limite-rafagas 10",
                "```",
            ]
        )
    else:
        lineas.extend(
            [
                "Quedaron shards pendientes. Revisar `data/staging_fase2/"
                f"{checkpoint_id}/progreso_fase2.log` y caja negra.",
                "",
                "Reintento manual:",
                "",
                "```bat",
                f"python correr_fase2_destilacion.py --checkpoint-id {checkpoint_id} "
                "--solo-pendientes --forzar-redestilacion",
                "```",
            ]
        )
        if pendientes:
            lineas.append("")
            lineas.append("Shards pendientes:")
            for sid in pendientes[:30]:
                lineas.append(f"- `{sid}`")
            if len(pendientes) > 30:
                lineas.append(f"- … y {len(pendientes) - 30} más")
    lineas.append("")
    INFORME_FASE3.write_text("\n".join(lineas), encoding="utf-8")
    print(f"\n[OVERNIGHT] Informe Fase 3 → {INFORME_FASE3}", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Fase 2 overnight — todas las ráfagas del checkpoint + reintentos"
    )
    parser.add_argument("--checkpoint-id", default=CK_DEFAULT)
    parser.add_argument(
        "--limite-rafagas",
        type=int,
        default=None,
        help="Subconjunto (prueba). Sin flag = todas las ráfagas del checkpoint.",
    )
    parser.add_argument("--max-reintentos", type=int, default=MAX_REINTENTOS)
    parser.add_argument("--sin-preflight", action="store_true")
    parser.add_argument(
        "--desde-cero",
        action="store_true",
        help="Forzar wipe staging + redestilación (ignora progreso previo)",
    )
    args = parser.parse_args()

    ck_id = args.checkpoint_id.strip()
    pasos: list[str] = []
    py = sys.executable

    rafagas_ck, shards_ck = _escala_checkpoint(ck_id)
    if args.limite_rafagas:
        from compilador_rafagas import seleccionar_rafagas_checkpoint
        from staging_checkpoint import CHECKPOINTS_ROOT, CheckpointStore

        ck_dir = os.environ.get("MONARCA_CHECKPOINT_DIR") or CHECKPOINTS_ROOT
        _, shards_sel = seleccionar_rafagas_checkpoint(
            CheckpointStore(ck_dir, ck_id),
            limite_rafagas=args.limite_rafagas,
        )
        print(
            f"[OVERNIGHT] Subconjunto · {args.limite_rafagas} ráfaga(s) · "
            f"{len(shards_sel)} shard(s)",
            flush=True,
        )
    else:
        print(
            f"[OVERNIGHT] Corrida COMPLETA · {rafagas_ck} ráfaga(s) · "
            f"{shards_ck} shard(s) · estimado ~{shards_ck * 2.6 / 60:.1f} h",
            flush=True,
        )

    if not args.sin_preflight:
        rc = _run([py, "preparar_fase2_gemma27.py"])
        pasos.append(f"Preflight Ollama/gemma2:27b → exit {rc}")
        if rc != 0:
            print("[OVERNIGHT] ABORT — preflight falló (¿Ollama apagado?)", flush=True)
            return rc

    from staging_fase2 import StagingFase2Store

    staging = StagingFase2Store(ck_id)
    resumen_previo = staging.resumen()
    modo_p1 = decidir_modo_pase1(resumen_previo, desde_cero=args.desde_cero)

    if modo_p1 == "resumir":
        print(
            f"\n[OVERNIGHT] *** RESUMIENDO *** · "
            f"{resumen_previo['fase2_completados']}/{resumen_previo['objetivo_shards']} "
            f"shard(s) · estado={resumen_previo['estado_fase2']}\n",
            flush=True,
        )
    else:
        print(
            "\n[OVERNIGHT] *** DESDE CERO *** · reiniciar staging + redestilación forzada\n",
            flush=True,
        )

    cmd_p1 = _construir_cmd_pase1(
        py, ck_id, modo=modo_p1, limite_rafagas=args.limite_rafagas
    )
    rc1 = _run(cmd_p1)
    alcance = (
        f"{args.limite_rafagas} ráfagas (subconjunto)"
        if args.limite_rafagas
        else f"TODAS ({rafagas_ck} ráfagas · {shards_ck} shards)"
    )
    etiqueta_p1 = "solo pendientes" if modo_p1 == "resumir" else "reiniciar staging"
    pasos.append(f"Pase 1 · {alcance} · {etiqueta_p1} → exit {rc1}")
    for intento in range(1, args.max_reintentos + 1):
        pendientes = staging.listar_shards_pendientes_fase2()
        if not pendientes:
            pasos.append(f"Reintento {intento}: sin pendientes — OK")
            break
        rc = _run(
            [
                py,
                "correr_fase2_destilacion.py",
                "--checkpoint-id",
                ck_id,
                "--solo-pendientes",
                "--forzar-redestilacion",
            ]
        )
        pasos.append(
            f"Reintento {intento} · {len(pendientes)} shard(s) → exit {rc}"
        )
        if rc != 0:
            print(f"[OVERNIGHT] Reintento {intento} terminó con error {rc}", flush=True)

    resumen = staging.resumen()
    pendientes_final = staging.listar_shards_pendientes_fase2()
    _escribir_informe_fase3(
        checkpoint_id=ck_id,
        resumen=resumen,
        pendientes=pendientes_final,
        pasos=pasos,
        rafagas_totales=rafagas_ck,
        shards_totales=shards_ck,
    )

    if pendientes_final:
        print(
            f"\n[OVERNIGHT] FIN con pendientes: {len(pendientes_final)} shard(s)",
            flush=True,
        )
        return 1 if rc1 != 0 else 0

    print(
        f"\n[OVERNIGHT] FIN OK · Fase 2 {resumen['fase2_completados']}/"
        f"{resumen['objetivo_shards']} · listo para Fase 3",
        flush=True,
    )
    return 0 if rc1 == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
