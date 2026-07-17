"""
Columna 1 — Cola de ingesta para documentos segmentados.

Persiste unidades pendientes en data/cola_ingesta.json para procesarlas
una a una en el panel o vía CLI.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from segmentador_documento import ResultadoSegmentacion, segmentar_archivo, segmentar_texto, segmentar_texto_crudo

ROOT = Path(__file__).resolve().parent
COLA_PATH = ROOT / "data" / "cola_ingesta.json"
PREFIJO = "[COLA-INGESTA]"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _cargar() -> dict[str, Any]:
    if not COLA_PATH.exists():
        return {"unidades": [], "fuente": "", "creado_utc": ""}
    try:
        data = json.loads(COLA_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"unidades": [], "fuente": "", "creado_utc": ""}
    except (OSError, json.JSONDecodeError):
        return {"unidades": [], "fuente": "", "creado_utc": ""}


def _guardar(data: dict[str, Any]) -> None:
    COLA_PATH.parent.mkdir(parents=True, exist_ok=True)
    COLA_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def limpiar_cola() -> None:
    if COLA_PATH.exists():
        COLA_PATH.unlink()


def resumen_cola() -> dict[str, int | str]:
    data = _cargar()
    unidades = data.get("unidades") or []
    estados = [u.get("estado", "pendiente") for u in unidades]
    return {
        "total": len(unidades),
        "pendientes": sum(1 for e in estados if e == "pendiente"),
        "procesando": sum(1 for e in estados if e == "procesando"),
        "completadas": sum(1 for e in estados if e == "completado"),
        "errores": sum(1 for e in estados if e == "error"),
        "espera_humana": sum(1 for e in estados if e == "espera_humana"),
        "fuente": str(data.get("fuente") or ""),
        "modo": str(data.get("modo") or ""),
    }


def _vincular_maletin_efimero(entry: dict[str, Any], codigo: str) -> None:
    """Registra código en RAM; persiste solo metadata en la cola JSON."""
    t = (codigo or "").strip()
    if len(t) < 24:
        return
    from maletin_efimero import registrar_maletin
    from validacion_codigo import detectar_codigo_incompleto_en_origen

    uid = str(entry.get("id") or "")
    if not uid:
        return
    incompleto, _ = detectar_codigo_incompleto_en_origen(t)
    if incompleto:
        entry["codigo_incompleto_origen"] = True
    meta_enc = registrar_maletin(uid, t)
    if meta_enc:
        entry["maletin_efimero"] = meta_enc
    meta = entry.get("meta_pre_digestor")
    if isinstance(meta, dict):
        meta = dict(meta)
        meta["maletin_efimero"] = True
        meta["atajo_codigo_operativo"] = False
        entry["meta_pre_digestor"] = meta


def _limpiar_maletin_de_entrada(entry: dict[str, Any]) -> None:
    entry.pop("codigo_puro_extraido", None)
    entry.pop("maletin_efimero", None)


def _purgar_maletin_unidad(unidad_id: str, entry: dict[str, Any] | None = None) -> None:
    from maletin_efimero import purgar_maletin

    purgar_maletin(unidad_id)
    if entry is not None:
        _limpiar_maletin_de_entrada(entry)


def encolar_resultado(
    resultado: ResultadoSegmentacion,
    *,
    reemplazar: bool = True,
    modo: str = "",
) -> dict[str, Any]:
    if reemplazar:
        limpiar_cola()
    total = resultado.total
    unidades = []
    for u in resultado.unidades:
        entry: dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "indice": u.indice,
            "total": total,
            "estado": "pendiente",
            "chars": u.chars,
            "preview": u.preview,
            "texto": u.texto,
            "fecha_inferida": u.fecha_inferida,
            "peso_temporal": u.peso_temporal,
            "procesado_utc": None,
            "error": None,
        }
        if getattr(u, "texto_crudo_unidad", ""):
            entry["texto_crudo_unidad"] = u.texto_crudo_unidad
        codigo_raw = getattr(u, "codigo_puro_extraido", "") or ""
        if codigo_raw:
            _vincular_maletin_efimero(entry, codigo_raw)
        if getattr(u, "meta_pre_digestor", None):
            entry["meta_pre_digestor"] = u.meta_pre_digestor
        if getattr(u, "origen", ""):
            entry["origen"] = u.origen
        unidades.append(entry)
    data = {
        "fuente": resultado.fuente,
        "modo": modo or "",
        "creado_utc": _utc_now(),
        "chars_total": resultado.chars_total,
        "unidades": unidades,
    }
    from lote_tematico import asignar_lotes_en_cola

    data = asignar_lotes_en_cola(data)
    _guardar(data)
    return {
        "encoladas": len(unidades),
        "fuente": resultado.fuente,
        "chars_total": resultado.chars_total,
    }


def encolar_pegado_manual(
    texto: str,
    *,
    reemplazar: bool = True,
    on_progreso: Callable[[str, float, str], None] | None = None,
    checkpoint_dir: str | Path | None = None,
    checkpoint_id: str | None = None,
    export_checkpoint: bool = False,
    solo_checkpoint: bool = False,
    resume: bool | None = None,
) -> dict[str, Any]:
    """Pegado manual → pre-digestor → cola con maletín de código adjunto."""
    import os

    from pre_digestor import pre_digestar

    t = (texto or "").strip()
    if not t:
        return {"encoladas": 0, "fuente": "pegado_manual", "chars_total": 0}

    solo_efectivo = solo_checkpoint or os.environ.get(
        "MONARCA_SOLO_CHECKPOINT", ""
    ).strip().lower() in ("1", "true", "yes")
    export_efectivo = export_checkpoint or solo_efectivo
    ck_dir = checkpoint_dir
    ck_id = checkpoint_id
    if export_efectivo and not ck_dir:
        from staging_checkpoint import CHECKPOINTS_ROOT

        ck_dir = CHECKPOINTS_ROOT

    resultado = pre_digestar(
        t,
        fuente="pegado_manual",
        on_progreso=on_progreso,
        checkpoint_dir=ck_dir if export_efectivo else None,
        checkpoint_id=ck_id if export_efectivo else None,
        resume=resume,
    )

    if solo_efectivo:
        stats = {
            "encoladas": 0,
            "fuente": resultado.fuente,
            "chars_total": resultado.stats.get("chars_crudo", 0),
            "pre_digestor": resultado.stats,
            "solo_checkpoint": True,
            "checkpoint_id": resultado.stats.get("checkpoint_id"),
        }
        if on_progreso is not None:
            if resultado.stats.get("ya_completado"):
                on_progreso(
                    f"Checkpoint ya completado · {stats.get('checkpoint_id', '')}",
                    100.0,
                    "Freno de mano — sin pipeline Analista",
                )
            else:
                on_progreso(
                    f"Fase 1 completada · checkpoint {stats.get('checkpoint_id', '')} · "
                    f"{resultado.stats.get('unidades', 0)} unidad(es)",
                    100.0,
                    "Freno de mano — sin pipeline Analista",
                )
        return stats

    from segmentador_documento import ResultadoSegmentacion, UnidadDocumento

    if on_progreso is not None:
        on_progreso("Encolando unidad predigerida en cola JSON…", 96.0, "Siguiente: pipeline fase 1/4")

    unidades_doc = [
        UnidadDocumento(
            indice=u.indice,
            texto=u.texto_limpio,
            origen="pre_digestor",
            texto_crudo_unidad=u.texto_crudo,
            codigo_puro_extraido=u.codigo_puro_extraido,
            meta_pre_digestor=u.meta.to_dict(),
        )
        for u in resultado.unidades
    ]
    segmentacion = ResultadoSegmentacion(
        unidades=unidades_doc,
        fuente="pegado_manual",
        chars_total=sum(u.chars for u in unidades_doc),
    )
    stats = encolar_resultado(
        segmentacion,
        reemplazar=reemplazar,
        modo="pre_digestado",
    )
    stats["pre_digestor"] = resultado.stats
    if on_progreso is not None:
        on_progreso(
            f"Cola lista · {stats['encoladas']} unidad(es) · {stats['chars_total']:,} chars digeridos",
            100.0,
            "Listo — iniciando pipeline Analista",
        )
    return stats


def encolar_desde_checkpoint(
    checkpoint_id: str,
    *,
    checkpoint_dir: str | Path | None = None,
    limite: int | None = None,
    offset: int = 0,
    limite_rafagas: int | None = None,
    offset_rafagas: int = 0,
    rafagas: str | list[str] | None = None,
    shard_ids_filtrar: list[str] | None = None,
    reemplazar: bool = True,
    modo: str = "simulacion_checkpoint",
    on_progreso: Callable[[str, float, str], None] | None = None,
) -> dict[str, Any]:
    """
    Modo simulación — carga fascículos shard a shard sin re-ejecutar la Aduana.
    Salta pre-digestor/Ollama S; el pipeline usa meta alta fidelidad + V5.
    """
    from staging_checkpoint import (
        CHECKPOINTS_ROOT,
        CheckpointStore,
        fase2_voz_monarca_activo,
        shard_a_entrada_cola,
        texto_entrada_tuberia_desde_shard,
    )

    cid = (checkpoint_id or "").strip()
    if not cid:
        return {"encoladas": 0, "fuente": "checkpoint", "chars_total": 0, "error": "sin_id"}

    store = CheckpointStore(checkpoint_dir or CHECKPOINTS_ROOT, cid)
    rafagas_ids: list[str] | None = None
    if rafagas:
        if isinstance(rafagas, str):
            rafagas_ids = [p.strip() for p in rafagas.replace(";", ",").split(",") if p.strip()]
        else:
            rafagas_ids = [str(r).strip() for r in rafagas if str(r).strip()]

    rafagas_sel: list[dict[str, Any]] = []
    if rafagas_ids or limite_rafagas is not None or offset_rafagas > 0:
        from compilador_rafagas import seleccionar_rafagas_checkpoint

        rafagas_sel, shard_ids = seleccionar_rafagas_checkpoint(
            store,
            limite_rafagas=limite_rafagas,
            offset_rafagas=offset_rafagas,
            rafagas_ids=rafagas_ids,
        )
    else:
        shard_ids = store.listar_shard_ids()
        if offset > 0:
            shard_ids = shard_ids[offset:]
        if limite is not None and limite > 0:
            shard_ids = shard_ids[:limite]

    if shard_ids_filtrar:
        filtro_orden = [str(s).strip() for s in shard_ids_filtrar if str(s).strip()]
        wanted = set(filtro_orden)
        if wanted:
            if rafagas_ids or limite_rafagas is not None or offset_rafagas > 0:
                shard_ids = [s for s in shard_ids if s in wanted]
            else:
                shard_ids = filtro_orden

    if not shard_ids:
        return {
            "encoladas": 0,
            "fuente": f"checkpoint:{cid}",
            "chars_total": 0,
            "error": "sin_shards",
        }

    if reemplazar:
        limpiar_cola()

    total = len(shard_ids)
    unidades: list[dict[str, Any]] = []
    chars_total = 0

    for i, sid in enumerate(shard_ids, start=1):
        if on_progreso is not None:
            pct = 5.0 + (90.0 * (i - 1) / max(1, total))
            on_progreso(
                f"Cargando fascículo {i}/{total} · {sid}",
                pct,
                "Sin Aduana — meta desde checkpoint",
            )
        record = store.cargar_shard(sid)
        uid = uuid.uuid4().hex[:12]
        entry = shard_a_entrada_cola(
            record,
            indice=i,
            total=total,
            unidad_id=uid,
            checkpoint_id=cid,
        )
        if modo == "fase2_destilacion" and fase2_voz_monarca_activo():
            texto_tuberia = texto_entrada_tuberia_desde_shard(
                record,
                solo_voz_monarca=True,
            )
            if texto_tuberia:
                entry["texto"] = texto_tuberia
                entry["texto_fase2_voz_monarca"] = True
        codigo = entry.get("codigo_puro_extraido") or ""
        if codigo:
            _vincular_maletin_efimero(entry, codigo)
        chars_total += int(entry.get("chars") or 0)
        unidades.append(entry)

    data: dict[str, Any] = {
        "fuente": f"checkpoint:{cid}",
        "modo": modo or "simulacion_checkpoint",
        "checkpoint_id": cid,
        "checkpoint_dir": str(store.base.parent),
        "creado_utc": _utc_now(),
        "chars_total": chars_total,
        "unidades": unidades,
        "simulacion": {
            "limite": limite,
            "offset": offset,
            "limite_rafagas": limite_rafagas,
            "offset_rafagas": offset_rafagas,
            "rafagas": rafagas_ids or [],
            "total_shards_disponibles": len(store.listar_shard_ids()),
            "total_shards_encolados": total,
        },
    }
    if rafagas_sel:
        data["rafagas_seleccionadas"] = [
            {"id": r.get("id"), "indice": r.get("indice"), "shard_ids": r.get("shard_ids")}
            for r in rafagas_sel
        ]
    from lote_tematico import asignar_lotes_en_cola

    data = asignar_lotes_en_cola(data)
    _guardar(data)
    if on_progreso is not None:
        etiqueta_modo = "Fase 2 destilación" if modo == "fase2_destilacion" else "Pipeline fase 1/4"
        on_progreso(
            f"Simulación lista · {total} fascículo(s) · {chars_total:,} chars",
            100.0,
            f"{etiqueta_modo} — V5 sin re-masticar",
        )
    return {
        "encoladas": total,
        "fuente": data["fuente"],
        "chars_total": chars_total,
        "checkpoint_id": cid,
        "modo": data["modo"],
        "rafagas_seleccionadas": len(rafagas_sel),
        "shard_ids": shard_ids,
    }


def encolar_texto(
    texto: str,
    *,
    fuente: str = "pegado.txt",
    reemplazar: bool = True,
    modo_crudo: bool = False,
) -> dict[str, Any]:
    from carnicero import UMBRAL_DOCUMENTO_MASIVO

    t = (texto or "").strip()
    if not modo_crudo and len(t) >= UMBRAL_DOCUMENTO_MASIVO:
        return encolar_tematico_cronologico(texto, fuente=fuente, reemplazar=reemplazar)
    if modo_crudo:
        return encolar_resultado(segmentar_texto_crudo(texto, fuente=fuente), reemplazar=reemplazar)
    return encolar_resultado(segmentar_texto(texto, fuente=fuente), reemplazar=reemplazar)


LOTE_ANALISTA_DIR = ROOT / "fixtures" / "lote_analista"


def _es_placeholder_fragmento(texto: str) -> bool:
    """True si el archivo aún no tiene texto crudo del usuario."""
    t = (texto or "").strip()
    if not t:
        return True
    lineas_utiles = [
        ln
        for ln in t.splitlines()
        if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("<!--")
    ]
    cuerpo = "\n".join(lineas_utiles).strip()
    if len(cuerpo) < 40:
        return True
    if "pendiente" in cuerpo.lower() and len(cuerpo) < 120:
        return True
    return False


def encolar_fragmentos_rutas(
    rutas: list[Path],
    *,
    fuente: str = "lote_analista",
    reemplazar: bool = True,
) -> dict[str, Any]:
    """
    Encola cada archivo como UNA unidad (sin segmentador).
    Para pruebas del Analista fragmento a fragmento.
    """
    paths = sorted(rutas, key=lambda p: p.name.lower())
    textos: list[tuple[str, str]] = []
    omitidos: list[str] = []

    for ruta in paths:
        if not ruta.is_file():
            continue
        from monarca_pipeline import leer_archivo_ingesta

        raw = leer_archivo_ingesta(ruta)
        if _es_placeholder_fragmento(raw):
            omitidos.append(ruta.name)
            continue
        textos.append((ruta.name, raw.strip()))

    if reemplazar:
        limpiar_cola()

    total = len(textos)
    unidades: list[dict[str, Any]] = []
    chars_total = 0
    for indice, (nombre, texto) in enumerate(textos, start=1):
        from memoria_temporal import clasificar_peso_temporal, inferir_fecha_desde_texto

        fecha = inferir_fecha_desde_texto(texto)
        unidades.append(
            {
                "id": uuid.uuid4().hex[:12],
                "indice": indice,
                "total": total,
                "estado": "pendiente",
                "chars": len(texto),
                "preview": texto.replace("\n", " ").strip()[:140],
                "texto": texto,
                "fecha_inferida": fecha,
                "peso_temporal": clasificar_peso_temporal(fecha),
                "procesado_utc": None,
                "error": None,
                "origen_archivo": nombre,
            }
        )
        chars_total += len(texto)

    data = {
        "fuente": fuente,
        "modo": "fragmento_individual",
        "creado_utc": _utc_now(),
        "chars_total": chars_total,
        "unidades": unidades,
    }
    from lote_tematico import asignar_lotes_en_cola

    data = asignar_lotes_en_cola(data)
    _guardar(data)
    return {
        "encoladas": len(unidades),
        "omitidos": omitidos,
        "fuente": fuente,
        "chars_total": chars_total,
    }


def encolar_lote_analista(
    directorio: str | Path | None = None,
    *,
    reemplazar: bool = True,
) -> dict[str, Any]:
    """Encola fixtures/lote_analista/fragmento_*.md en orden (1 unidad = 1 archivo)."""
    base = Path(directorio) if directorio else LOTE_ANALISTA_DIR
    if not base.is_dir():
        raise FileNotFoundError(f"No existe el directorio de lote: {base}")
    rutas = sorted(base.glob("fragmento_*.md")) + sorted(base.glob("fragmento_*.txt"))
    if not rutas:
        raise FileNotFoundError(f"Sin fragmento_*.md en `{base}`")
    return encolar_fragmentos_rutas(rutas, fuente="lote_analista", reemplazar=reemplazar)


def encolar_tematico_cronologico(
    texto: str,
    *,
    fuente: str = "pegado_manual",
    reemplazar: bool = True,
) -> dict[str, Any]:
    """Segmenta por tema en orden y encola — procesamiento secuencial (Tribunal + hilo)."""
    from segmentador_documento import segmentar_tematico_cronologico

    resultado = segmentar_tematico_cronologico(texto, fuente=fuente)
    return encolar_resultado(
        resultado,
        reemplazar=reemplazar,
        modo="tematico_cronologico",
    )


def encolar_archivo(ruta: str | Path, *, reemplazar: bool = True, modo_crudo: bool = False) -> dict[str, Any]:
    from monarca_pipeline import leer_archivo_ingesta

    path = Path(ruta)
    texto = leer_archivo_ingesta(path)
    if modo_crudo:
        return encolar_texto(texto, fuente=path.name, reemplazar=reemplazar, modo_crudo=True)
    return encolar_resultado(segmentar_archivo(path), reemplazar=reemplazar)


def listar_unidades_cola(limite: int = 50) -> list[dict[str, Any]]:
    data = _cargar()
    return list((data.get("unidades") or [])[:limite])


def _buscar_unidad(unidad_id: str) -> dict[str, Any] | None:
    for u in _cargar().get("unidades") or []:
        if u.get("id") == unidad_id:
            return u
    return None


def construir_meta_cola(unidad: dict[str, Any], resumen: dict[str, Any] | None = None) -> dict[str, Any]:
    """Contexto de cola para la tubería, incluyendo lote temático S3."""
    from lote_tematico import meta_lote_para_unidad

    res = resumen or resumen_cola()
    uid = str(unidad.get("id") or "")
    modo = res.get("modo") or ""
    ctx: dict[str, Any] = {
        "unidad_id": uid,
        "id": uid,
        "fuente": res.get("fuente") or "documento",
        "indice": unidad.get("indice", 0),
        "total": unidad.get("total", 0),
        "modo_ingesta": modo,
        "texto_crudo_unidad": unidad.get("texto_crudo_unidad") or "",
        "meta_pre_digestor": unidad.get("meta_pre_digestor") or {},
        "codigo_incompleto_origen": bool(unidad.get("codigo_incompleto_origen")),
        "codigo_puro_extraido": unidad.get("codigo_puro_extraido") or "",
        "lote_tematico": meta_lote_para_unidad(unidad),
        "origen": unidad.get("origen") or "",
    }
    if modo == "simulacion_checkpoint" or unidad.get("checkpoint_id"):
        ctx["modo_simulacion"] = True
        ctx["checkpoint_id"] = unidad.get("checkpoint_id") or res.get("checkpoint_id") or ""
        ctx["checkpoint_shard"] = unidad.get("checkpoint_shard") or ""
        import os

        v5_only = os.environ.get("MONARCA_SIM_V5_ONLY", "1").strip().lower() not in (
            "0",
            "false",
            "no",
        )
        ctx["usar_llm_triage"] = not v5_only
    return ctx


def siguiente_pendiente() -> dict[str, Any] | None:
    """Siguiente unidad a procesar; reanuda `procesando` si la corrida se interrumpió."""
    from lote_tematico import asegurar_lotes_en_cola

    asegurar_lotes_en_cola()
    unidades = _cargar().get("unidades") or []
    for u in unidades:
        if u.get("estado") == "procesando":
            return u
    for u in unidades:
        if u.get("estado") == "pendiente":
            return u
    return None


def liberar_unidades_procesando() -> int:
    """Devuelve unidades `procesando` a `pendiente` (corrida interrumpida en panel/CLI)."""
    data = _cargar()
    n = 0
    for u in data.get("unidades") or []:
        if u.get("estado") == "procesando":
            u["estado"] = "pendiente"
            u.pop("procesado_utc", None)
            n += 1
    if n:
        _guardar(data)
    return n


def marcar_procesando(unidad_id: str) -> None:
    data = _cargar()
    for u in data.get("unidades") or []:
        if u.get("id") == unidad_id:
            u["estado"] = "procesando"
            break
    _guardar(data)


def marcar_completado(
    unidad_id: str,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    data = _cargar()
    lote_cerrado: dict[str, Any] | None = None
    for u in data.get("unidades") or []:
        if u.get("id") == unidad_id:
            u["estado"] = "completado"
            u["procesado_utc"] = _utc_now()
            u["error"] = None
            _purgar_maletin_unidad(unidad_id, u)
            if (u.get("lote_tematico") or {}).get("cierra_lote"):
                lote_cerrado = dict(u.get("lote_tematico") or {})
            break
    _guardar(data)
    if lote_cerrado:
        from lote_tematico import cerrar_memoria_banda_lote

        cerrar_memoria_banda_lote(lote_cerrado, on_progreso=on_progreso)


def marcar_completado_por_indice(indice: int) -> bool:
    """Cierra unidad de cola por índice (p. ej. tras promoción Tribunal)."""
    data = _cargar()
    ok = False
    for u in data.get("unidades") or []:
        if int(u.get("indice") or 0) == int(indice):
            u["estado"] = "completado"
            u["procesado_utc"] = _utc_now()
            u["error"] = None
            _purgar_maletin_unidad(str(u.get("id") or ""), u)
            ok = True
            break
    if ok:
        _guardar(data)
    return ok


def marcar_error(unidad_id: str, mensaje: str) -> None:
    data = _cargar()
    for u in data.get("unidades") or []:
        if u.get("id") == unidad_id:
            u["estado"] = "error"
            u["procesado_utc"] = _utc_now()
            u["error"] = mensaje[:500]
            _purgar_maletin_unidad(unidad_id, u)
            break
    _guardar(data)


def marcar_espera_humana(
    unidad_id: str,
    ticket_id: str,
    *,
    motivo: str = "",
) -> None:
    """Pausa unidad hasta resolución del Tribunal en el panel."""
    data = _cargar()
    for u in data.get("unidades") or []:
        if u.get("id") == unidad_id:
            u["estado"] = "espera_humana"
            u["ticket_tribunal"] = (ticket_id or "")[:120]
            u["espera_motivo"] = (motivo or "")[:500]
            u.pop("error", None)
            break
    _guardar(data)


def liberar_espera_humana_a_pendiente(unidad_id: str) -> bool:
    """Tras promoción Tribunal: reanuda la unidad desde cola."""
    data = _cargar()
    ok = False
    for u in data.get("unidades") or []:
        if u.get("id") == unidad_id and u.get("estado") == "espera_humana":
            u["estado"] = "pendiente"
            u.pop("ticket_tribunal", None)
            u.pop("espera_motivo", None)
            u.pop("procesado_utc", None)
            ok = True
            break
    if ok:
        _guardar(data)
    return ok


def hay_espera_humana() -> bool:
    return int(resumen_cola().get("espera_humana") or 0) > 0


def marcar_pendiente(unidad_id: str) -> None:
    """Revierte una unidad interrumpida (p. ej. pausa manual) para reintentar."""
    data = _cargar()
    for u in data.get("unidades") or []:
        if u.get("id") == unidad_id:
            u["estado"] = "pendiente"
            u.pop("procesado_utc", None)
            u.pop("error", None)
            break
    _guardar(data)


def obtener_unidad(unidad_id: str) -> dict[str, Any] | None:
    return _buscar_unidad(unidad_id)
