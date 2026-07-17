#!/usr/bin/env python3
"""
Fase 2 — destilación al 100% desde checkpoint Fase 1, sin Bibliotecario ni Códice.

Checkpoint intermedio en data/staging_fase2/{checkpoint_id}/.
Reanuda automáticamente; permite subconjuntos por ráfaga.
Caja negra en logs_caja_negra/ (auditable por Cursor).

Uso:
  python correr_fase2_destilacion.py --checkpoint-id fundacional_qwen14_v1
  python correr_fase2_destilacion.py --checkpoint-id fundacional_qwen14_v1 --limite-rafagas 10 --reiniciar-staging --forzar-redestilacion
  correr_fase2_prueba_10_gemma_forzado.cmd   # prueba Gemma 27B forzada (10 ráfagas)
  python correr_fase2_destilacion.py --checkpoint-id fundacional_qwen14_v1 --rafagas rafaga_0001,rafaga_0002
"""

from __future__ import annotations

import argparse
import os
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent
CK_DEFAULT = "fundacional_qwen14_v1"
INDICE_ULTIMA_CORRIDA = ROOT / "logs_caja_negra" / "ULTIMA_CORRIDA_FASE2.md"


def _perfil_corrida() -> str:
    return os.environ.get("MONARCA_FASE2_PERFIL", "").strip()


def _escribir_indice_ultima_corrida(
    *,
    checkpoint_id: str,
    caja: Any,
    staging_resumen: dict[str, Any],
    stats_track: dict[str, int],
    unidades_procesadas: int,
) -> None:
    """Puntero fijo para auditoría en Ask mode (Cursor)."""
    if not caja.habilitada or not caja.base_lote:
        return

    from monarca_hardware import MAP_WORKERS
    from monarca_modelos import modelo_director
    from puente_cursor import DIAGNOSTICO_PATH, LOGS_CAJA_NEGRA_DIR

    base = caja.base_lote
    perfil = _perfil_corrida() or "default"
    modelo = os.environ.get("MONARCA_MODEL_DIRECTOR") or modelo_director()
    forzar = os.environ.get("MONARCA_FORZAR_DESTILADOR_OLLAMA", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    v5_only = os.environ.get("MONARCA_SIM_V5_ONLY", "1").strip().lower() not in (
        "0",
        "false",
        "no",
    )
    omitidos = int(stats_track.get("omitido") or 0)
    errores = int(stats_track.get("error") or 0)
    redestilados = sum(
        n for k, n in stats_track.items() if k not in ("omitido", "error")
    )

    lineas = [
        "# Última corrida Fase 2 — índice para auditoría",
        "",
        f"- **Perfil:** `{perfil}`",
        f"- **Modelo Director (destilador/escriba/clasificador):** `{modelo}`",
        f"- **Destilador Ollama forzado:** `{forzar}`",
        f"- **Analista LLM (no solo V5):** `{not v5_only}`",
        f"- **Checkpoint fuente (Fase 1 / Aduana):** `{checkpoint_id}`",
        f"- **Ráfagas en lote:** {staging_resumen.get('rafagas_seleccionadas', '?')}",
        f"- **MAP workers:** `{MAP_WORKERS}`",
        f"- **Lote caja negra:** `{base}`",
        f"- **Unidades procesadas:** {unidades_procesadas}",
        f"- **Re-destilados:** {redestilados} · **Omitidos:** {omitidos} · **Errores:** {errores}",
        f"- **Staging:** `{staging_resumen.get('fase2_completados', 0)}`/"
        f"`{staging_resumen.get('objetivo_shards', '?')}` · "
        f"estado `{staging_resumen.get('estado_fase2', '?')}`",
        "",
        "## Archivos a abrir (en orden)",
        "",
        f"1. `{INDICE_ULTIMA_CORRIDA.relative_to(ROOT).as_posix()}` (este archivo)",
        f"2. `logs_caja_negra/{base}_01_resumen_general.md` — resumen por unidad + pie de cierre",
        f"3. `logs_caja_negra/{base}_02_volcado_crudo.txt` — trazas tubería (BYPASS, Destilador, Escriba…)",
        f"4. `{DIAGNOSTICO_PATH.name}` — índice raíz del proyecto",
        f"5. `data/staging_fase2/{checkpoint_id}/destilados/` — JSON destilados persistidos",
        "",
        "## Tracks (esta corrida)",
        "",
    ]
    if stats_track:
        for track, cnt in sorted(stats_track.items()):
            lineas.append(f"- `{track}`: **{cnt}**")
    else:
        lineas.append("- _Sin unidades._")
    lineas.extend(
        [
            "",
            "## Criterios go/no-go (antes de corrida completa)",
            "",
            "- **Re-destilados** = unidades procesadas (sin omitidos por staging viejo)",
            "- **Errores** = 0",
            "- Volcado: trazas **Destilador** en unidades aplicables (Track A y/o B)",
            "- Narrativa exploratoria Monarca (`te platico`, `algo así quisiera`) → **compostera**, no Códice",
            "- Resumen: Track B cuando `modo_brainstorm`, aunque destino V5 sea `neutral`",
            "- `[BYPASS-V4]` / **P1**: sin `Evaluando consenso (LLM)` cuando S1–S3 deciden",
            "- `[VOZ-GUARD]` en unidades con muletillas IA; U14 (`shard_0014`) → **produccion** / Track A",
            "- `entrada_procesada` y ENTRADA CRUDA alineados con voces saneadas (sin UK/Perfecto en bloque Monarca)",
            "- Ritmo esperado: **~2,4 min/unidad** (gemma2:27b, MAP workers=1)",
            "- Auditoría cualitativa **≥ ~90** → `correr_fase2_prueba_20_gemma_forzado.cmd`",
            "",
            "## Nota para Ask mode",
            "",
            "Fase 1 (meta S1–S4) viene del checkpoint Qwen 14B. "
            f"Fase 2 destiló con **{modelo}** como Director. "
            "Si `Re-destilados` es 0, la corrida solo re-leyó staging previo.",
            "",
            f"_Generado UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}_",
            "",
        ]
    )

    LOGS_CAJA_NEGRA_DIR.mkdir(parents=True, exist_ok=True)
    INDICE_ULTIMA_CORRIDA.write_text("\n".join(lineas), encoding="utf-8")
    print(
        f"[FASE2] Índice auditoría → {INDICE_ULTIMA_CORRIDA.relative_to(ROOT)}",
        flush=True,
    )


def _entorno(*, con_analista: bool = False) -> None:
    os.environ.setdefault("MONARCA_SOLO_DESTILACION", "1")
    os.environ.setdefault("MONARCA_FASE2_VOZ_MONARCA", "1")
    if con_analista:
        os.environ["MONARCA_SIM_V5_ONLY"] = "0"
    else:
        os.environ.setdefault("MONARCA_SIM_V5_ONLY", "1")
    os.environ.setdefault("MONARCA_CHECKPOINT_DIR", str(ROOT / "data" / "checkpoints"))
    os.environ.setdefault("MONARCA_TIMEOUT_OBRERO", "900")
    os.environ.setdefault("MONARCA_OLLAMA_KEEP_ALIVE", "30m")


def _triage_desde_ideas(ideas: list[dict[str, Any]]) -> dict[str, Any]:
    if not ideas:
        return {}
    base = dict(ideas[0])
    snap: dict[str, Any] = {}
    for k in (
        "triage_estado",
        "triage_motivo",
        "enrutamiento_v5",
        "bypass_consenso_v4",
        "regla_cerrada_autorizada",
        "meta_pre_digestor",
    ):
        if base.get(k) is not None:
            snap[k] = base[k]
    if base.get("etiqueta"):
        snap["etiqueta"] = base["etiqueta"]
    if base.get("etiquetas"):
        snap["etiquetas"] = base["etiquetas"]
    return snap


def _procesar_unidad(
    unidad: dict[str, Any],
    staging: Any,
    caja: Any,
    *,
    forzar_redestilacion: bool = False,
    on_progreso: Callable[[str], None] | None = None,
) -> str:
    from cola_ingesta import (
        construir_meta_cola,
        marcar_completado,
        marcar_error,
        marcar_procesando,
        resumen_cola,
    )
    from staging_fase2 import construir_record_destilado
    from tuberia_paralela import ejecutar_tuberia_paralela

    shard_id = str(unidad.get("checkpoint_shard") or "")
    meta_cola = construir_meta_cola(unidad, resumen_cola())
    caja.preparar_unidad(unidad, meta_cola)

    if staging.esta_completado_fase2(shard_id) and not forzar_redestilacion:
        if on_progreso:
            on_progreso(f"[FASE2] Omitido (ya en staging) · {shard_id}")
        caja.registrar_omitido(unidad, shard_id, staging=staging)
        marcar_completado(str(unidad["id"]))
        return "omitido"

    marcar_procesando(str(unidad["id"]))
    texto = str(unidad.get("texto") or "")

    def avisar(msg: str) -> None:
        if on_progreso:
            on_progreso(msg)

    try:
        fragmentos_raw, destilados, ideas, texto_procesado = ejecutar_tuberia_paralela(
            texto,
            on_progreso=avisar,
            meta_cola=meta_cola,
        )
    except Exception as exc:
        err = traceback.format_exc()
        staging.registrar_error_fase2(shard_id, str(exc))
        marcar_error(str(unidad["id"]), str(exc))
        caja.registrar_resultado_unidad(
            unidad=unidad,
            ideas=[],
            texto_procesado="",
            fragmentos_raw=[],
            fragmentos_destilados=[],
            track="error",
            shard_id=shard_id,
            error=err,
        )
        return "error"

    if isinstance(meta_cola, dict) and meta_cola.get("meta_pre_digestor"):
        ctx = dict(caja.state.get("cola_contexto") or {})
        ctx["meta_pre_digestor"] = dict(meta_cola["meta_pre_digestor"])
        caja.state["cola_contexto"] = ctx
        from puente_cursor import _entrada_desde_voces_meta

        entrada_saneada = _entrada_desde_voces_meta(ctx["meta_pre_digestor"])
        if entrada_saneada:
            caja.state["entrada_licuadora"] = entrada_saneada

    triage = _triage_desde_ideas(ideas)
    texto_brainstorm = texto
    if any(i.get("modo_brainstorm") for i in ideas):
        texto_brainstorm = str(ideas[0].get("texto") or texto_procesado or texto)

    record = construir_record_destilado(
        unidad=unidad,
        meta_cola=meta_cola,
        fragmentos_raw=fragmentos_raw,
        fragmentos_destilados=destilados,
        ideas=ideas,
        texto_procesado=texto_procesado,
        triage=triage,
        texto_brainstorm=texto_brainstorm,
    )
    staging.guardar_destilado(record)
    marcar_completado(str(unidad["id"]))
    track = str(record.get("track") or "ok")
    caja.registrar_resultado_unidad(
        unidad=unidad,
        ideas=ideas,
        texto_procesado=texto_procesado,
        fragmentos_raw=fragmentos_raw,
        fragmentos_destilados=destilados,
        track=track,
        shard_id=shard_id,
    )
    return track


def main() -> int:
    parser = argparse.ArgumentParser(description="Fase 2 — destilación con staging")
    parser.add_argument("--checkpoint-id", default=CK_DEFAULT)
    parser.add_argument("--checkpoint-dir", type=Path, default=None)
    parser.add_argument("--limite-rafagas", type=int, default=None)
    parser.add_argument("--offset-rafagas", type=int, default=0)
    parser.add_argument("--rafagas", default="", help="IDs separados por coma")
    parser.add_argument("--limite", type=int, default=None, help="Límite de shards (sin filtro ráfaga)")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--no-encolar", action="store_true", help="Usar cola actual sin re-encolar")
    parser.add_argument(
        "--sin-caja-negra",
        action="store_true",
        help="Omitir logs_caja_negra/ y diagnostico_cursor.md",
    )
    parser.add_argument(
        "--forzar-redestilacion",
        action="store_true",
        help="Re-ejecutar tubería aunque el shard ya esté en staging",
    )
    parser.add_argument(
        "--reiniciar-staging",
        action="store_true",
        help="Purgar destilados del lote antes de encolar (requiere re-destilación)",
    )
    parser.add_argument(
        "--solo-pendientes",
        action="store_true",
        help="Solo re-encolar shards del manifest sin destilado (reintento tras corrida)",
    )
    parser.add_argument(
        "--con-analista",
        action="store_true",
        help="Desactiva MONARCA_SIM_V5_ONLY (pipeline Analista completo)",
    )
    args = parser.parse_args()

    limite_env = os.environ.get("MONARCA_FASE2_LIMITE_RAFAGAS", "").strip()
    if args.limite_rafagas is None and limite_env.isdigit():
        args.limite_rafagas = int(limite_env)

    _entorno(con_analista=args.con_analista)
    ck_id = args.checkpoint_id.strip()
    ck_dir = args.checkpoint_dir or (ROOT / "data" / "checkpoints")

    from caja_negra_fase2 import RegistroCajaNegraFase2
    from cola_ingesta import (
        encolar_desde_checkpoint,
        liberar_unidades_procesando,
        resumen_cola,
        siguiente_pendiente,
    )
    from compilador_rafagas import seleccionar_rafagas_checkpoint
    from staging_checkpoint import CheckpointStore
    from staging_fase2 import StagingFase2Store

    store_ck = CheckpointStore(ck_dir, ck_id)
    rafagas_ids = [p.strip() for p in args.rafagas.split(",") if p.strip()] or None
    rafagas_sel, shard_objetivo = seleccionar_rafagas_checkpoint(
        store_ck,
        limite_rafagas=args.limite_rafagas,
        offset_rafagas=args.offset_rafagas,
        rafagas_ids=rafagas_ids,
    )
    if not shard_objetivo and args.limite:
        shard_objetivo = store_ck.listar_shard_ids()[args.offset : args.offset + args.limite]

    staging = StagingFase2Store(ck_id, checkpoint_dir=ck_dir)
    meta_ini = staging.iniciar_o_reanudar(
        fuente_checkpoint=f"checkpoint:{ck_id}",
        checkpoint_dir=ck_dir,
        rafagas_seleccionadas=rafagas_sel,
        shard_ids_objetivo=shard_objetivo,
    )

    if args.solo_pendientes:
        pendientes = staging.listar_shards_pendientes_fase2()
        if not pendientes:
            print("[FASE2] Sin shards pendientes — staging al día.", flush=True)
            resumen = staging.resumen()
            print(
                f"[FASE2] Staging {resumen['fase2_completados']}/"
                f"{resumen['objetivo_shards']} · estado={resumen['estado_fase2']}",
                flush=True,
            )
            return 0
        n_purg = staging.purgar_shards_fase2(pendientes)
        print(
            f"[FASE2] Reintento · {len(pendientes)} shard(s) pendiente(s) · "
            f"{n_purg} destilado(s) purgado(s)",
            flush=True,
        )
        shard_objetivo = pendientes
        manifest_rafagas = staging._leer_manifest().get("rafagas_seleccionadas")
        if isinstance(manifest_rafagas, list) and manifest_rafagas:
            rafagas_sel = manifest_rafagas

    if args.reiniciar_staging and shard_objetivo and not args.solo_pendientes:
        n_fuera = staging.purgar_fuera_objetivo(shard_objetivo)
        n_purgados = staging.purgar_shards_fase2(shard_objetivo)
        print(
            f"[FASE2] Staging reiniciado · {n_purgados} destilado(s) purgado(s) "
            f"de {len(shard_objetivo)} shard(s) objetivo"
            + (f" · {n_fuera} fuera de objetivo" if n_fuera else ""),
            flush=True,
        )

    print(
        f"[FASE2] Lote · {len(rafagas_sel)} ráfaga(s) · {len(shard_objetivo)} shard(s)",
        flush=True,
    )

    caja = RegistroCajaNegraFase2(
        checkpoint_id=ck_id,
        habilitada=not args.sin_caja_negra,
        rafagas_n=len(rafagas_sel),
        shards_objetivo=len(shard_objetivo),
        perfil_corrida=_perfil_corrida(),
    )

    modelo_dir = os.environ.get("MONARCA_MODEL_DIRECTOR", "")
    if modelo_dir:
        print(f"[FASE2] Director (MAP): {modelo_dir}", flush=True)

    print(
        f"\n[FASE2] Destilación · `{ck_id}` · "
        f"objetivo={len(shard_objetivo)} shard(s) · "
        f"reanudado={meta_ini.get('reanudado')}",
        flush=True,
    )
    print(f"[FASE2] Staging → {staging.base}", flush=True)
    if caja.habilitada and caja.base_lote:
        print(f"[FASE2] Caja negra → logs_caja_negra/{caja.base_lote}_*\n", flush=True)
    else:
        print(flush=True)

    if not args.no_encolar:
        encolar_kwargs: dict[str, Any] = {
            "checkpoint_dir": ck_dir,
            "limite": args.limite,
            "offset": args.offset,
            "limite_rafagas": args.limite_rafagas,
            "offset_rafagas": args.offset_rafagas,
            "rafagas": args.rafagas or None,
            "modo": "fase2_destilacion",
        }
        if args.solo_pendientes:
            encolar_kwargs["shard_ids_filtrar"] = shard_objetivo
            encolar_kwargs["limite_rafagas"] = None
            encolar_kwargs["rafagas"] = None
        stats = encolar_desde_checkpoint(ck_id, **encolar_kwargs)
        if stats.get("error"):
            print(f"ERROR encolado: {stats['error']}", file=sys.stderr)
            return 1
        print(
            f"[FASE2] Cola · {stats['encoladas']} unidad(es) · "
            f"ráfagas={stats.get('rafagas_seleccionadas', 0)}",
            flush=True,
        )

    liberadas = liberar_unidades_procesando()
    if liberadas:
        print(
            f"[FASE2] Cola · {liberadas} unidad(es) `procesando` liberada(s) — reanudando",
            flush=True,
        )

    stats_track: dict[str, int] = {}
    n = 0
    while True:
        unidad = siguiente_pendiente()
        if not unidad:
            break
        n += 1
        sid = unidad.get("checkpoint_shard", "?")
        print(
            f"\n[FASE2] Unidad {unidad.get('indice')}/{unidad.get('total')} · {sid}",
            flush=True,
        )

        avisar = caja.fabricar_on_progreso(on_print=print)
        estado = _procesar_unidad(
            unidad,
            staging,
            caja,
            forzar_redestilacion=args.forzar_redestilacion or args.reiniciar_staging,
            on_progreso=avisar,
        )
        stats_track[estado] = stats_track.get(estado, 0) + 1

    resumen = staging.resumen()
    cola = resumen_cola()
    caja.finalizar_lote(
        staging_resumen=resumen,
        stats_track=stats_track,
        unidades_procesadas=n,
    )
    _escribir_indice_ultima_corrida(
        checkpoint_id=ck_id,
        caja=caja,
        staging_resumen=resumen,
        stats_track=stats_track,
        unidades_procesadas=n,
    )
    print(
        f"\n[FASE2] Fin · procesadas={n} · "
        f"staging {resumen['fase2_completados']}/{resumen['objetivo_shards']} · "
        f"estado={resumen['estado_fase2']}",
        flush=True,
    )
    print(f"[FASE2] Tracks: {stats_track}", flush=True)
    print(f"[FASE2] Cola · completadas={cola.get('completadas')} errores={cola.get('errores')}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
