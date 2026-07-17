"""
S4 Compilador — agrupa shards cronológicos en ráfagas dialogicas.

Tras la Aduana (Fase 1), lee fascículos y produce rafagas.json + ficha S5 por ráfaga.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

PREFIJO = "[COMPILADOR-RAFAGAS]"


def _log(msg: str) -> None:
    print(f"{PREFIJO} {msg}")


def _etiquetas_shard(meta: dict[str, Any]) -> list[str]:
    try:
        from perfil_posibilidad import etiquetas_s3_verdes

        return etiquetas_s3_verdes(meta)
    except ImportError:
        return list(meta.get("temas_preliminares") or [])[:6]


def _enlace_dialogico(meta_prev: dict[str, Any], meta_curr: dict[str, Any]) -> bool:
    """True si el turno actual responde/confirma una pregunta IA del anterior."""
    radio_prev = meta_prev.get("radiografia_ia") or {}
    pregunta = str(radio_prev.get("pregunta_cierre") or "").strip()
    if not pregunta:
        return False

    dominante = str(meta_curr.get("intencion_dominante") or "")
    if dominante in ("respuesta", "confirmacion_negacion"):
        return True

    perfil = meta_curr.get("perfil_intencion") or {}
    try:
        from perfil_posibilidad import es_posibilidad, normalizar_perfil_posibilidad

        pnorm = normalizar_perfil_posibilidad(perfil)
        if es_posibilidad(pnorm, "confirmacion_negacion", "verde"):
            return True
        if es_posibilidad(pnorm, "confirmacion_negacion", "amarillo"):
            return True
        if es_posibilidad(pnorm, "respuesta", "verde"):
            return True
    except ImportError:
        pass

    try:
        from hilo_sesion import es_aprobacion_monarca, es_respuesta_corta_hilo

        voces = meta_curr.get("voces") or {}
        texto_arq = str(voces.get("texto_arquitecto") or "")
        if texto_arq and (es_aprobacion_monarca(texto_arq) or es_respuesta_corta_hilo(texto_arq)):
            return True
    except ImportError:
        pass

    return False


def _continua_rafaga(meta_prev: dict[str, Any], meta_curr: dict[str, Any]) -> bool:
    if _enlace_dialogico(meta_prev, meta_curr):
        return True
    et_prev = _etiquetas_shard(meta_prev)
    et_curr = _etiquetas_shard(meta_curr)
    if et_prev and et_curr:
        try:
            from lote_tematico import comparten_etiqueta_s3

            if comparten_etiqueta_s3(et_curr, et_prev):
                return True
        except ImportError:
            a = {e.lower() for e in et_prev}
            b = {e.lower() for e in et_curr}
            if a & b:
                return True
    mod_prev = int(meta_prev.get("modulo_guillotina_idx") or 0)
    mod_curr = int(meta_curr.get("modulo_guillotina_idx") or 0)
    if mod_prev and mod_curr and mod_prev == mod_curr:
        return True
    return False


def _nueva_rafaga(shard: Any, indice: int) -> dict[str, Any]:
    meta = dict(shard.meta_pre_digestor or {})
    return {
        "id": f"rafaga_{indice:04d}",
        "indice": indice,
        "shard_ids": [shard.shard_id],
        "modulos_guillotina": sorted(
            {int(meta.get("modulo_guillotina_idx") or 0)}
        ),
        "turno_global_inicio": int(meta.get("turno_global_idx") or 0),
        "turno_global_fin": int(meta.get("turno_global_idx") or 0),
        "etiquetas": _etiquetas_shard(meta),
        "ficha_rafaga": dict(meta.get("ficha_bibliotecario") or {}),
    }


def _extender_rafaga(rafaga: dict[str, Any], shard: Any) -> None:
    meta = dict(shard.meta_pre_digestor or {})
    rafaga["shard_ids"].append(shard.shard_id)
    mods = set(rafaga.get("modulos_guillotina") or [])
    m = int(meta.get("modulo_guillotina_idx") or 0)
    if m:
        mods.add(m)
    rafaga["modulos_guillotina"] = sorted(mods)
    tg = int(meta.get("turno_global_idx") or 0)
    if tg:
        rafaga["turno_global_fin"] = tg
    et = set(rafaga.get("etiquetas") or [])
    for e in _etiquetas_shard(meta):
        if e not in et:
            et.add(e)
    rafaga["etiquetas"] = sorted(et)


def agrupar_shards_en_rafagas(records: list[Any]) -> list[dict[str, Any]]:
    """Agrupa fascículos en ráfagas cronológicas."""
    if not records:
        return []

    rafagas: list[dict[str, Any]] = []
    actual: dict[str, Any] | None = None
    meta_prev: dict[str, Any] | None = None

    for shard in records:
        meta = dict(shard.meta_pre_digestor or {})
        if actual is None:
            actual = _nueva_rafaga(shard, len(rafagas) + 1)
            meta_prev = meta
            continue
        if meta_prev and _continua_rafaga(meta_prev, meta):
            _extender_rafaga(actual, shard)
        else:
            rafagas.append(actual)
            actual = _nueva_rafaga(shard, len(rafagas) + 1)
        meta_prev = meta

    if actual is not None:
        rafagas.append(actual)

    for i, r in enumerate(rafagas, start=1):
        r["indice"] = i
        r["total_rafagas"] = len(rafagas)
        r["tamano"] = len(r.get("shard_ids") or [])

    return rafagas


def _voces_agregadas(records: list[Any]) -> dict[str, str]:
    arq: list[str] = []
    ia: list[str] = []
    for rec in records:
        meta = rec.meta_pre_digestor or {}
        voces = meta.get("voces") or {}
        ta = str(voces.get("texto_arquitecto") or "").strip()
        ti = str(voces.get("texto_ia") or "").strip()
        if not ti:
            radio = meta.get("radiografia_ia") or {}
            ti = str(radio.get("explicacion_util") or "").strip()
        if ta:
            arq.append(ta)
        if ti:
            ia.append(ti)
    return {
        "texto_arquitecto": "\n\n---\n\n".join(arq).strip(),
        "texto_ia": "\n\n---\n\n".join(ia).strip(),
    }


def generar_ficha_rafaga(
    rafaga: dict[str, Any],
    records: list[Any],
    *,
    llamar_ollama: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """S5 — ficha Bibliotecario por ráfaga compilada (no por shard suelto)."""
    ids = set(rafaga.get("shard_ids") or [])
    miembros = [r for r in records if r.shard_id in ids]
    if not miembros:
        return dict(rafaga.get("ficha_rafaga") or {})

    voces = _voces_agregadas(miembros)
    ultimo = miembros[-1]
    meta_u = dict(ultimo.meta_pre_digestor or {})
    clasif = {
        "perfil_intencion": meta_u.get("perfil_intencion") or {},
        "intencion_dominante": meta_u.get("intencion_dominante") or "idea",
        "intencion_arquitecto": meta_u.get("intencion_arquitecto") or "",
        "radiografia_ia": meta_u.get("radiografia_ia") or {},
    }
    temas = list(rafaga.get("etiquetas") or _etiquetas_shard(meta_u))
    pos = meta_u.get("temas_posibilidad") if isinstance(meta_u.get("temas_posibilidad"), dict) else {}

    try:
        from supervisores_aduana import supervisor_4_ficha_bibliotecario

        ficha = supervisor_4_ficha_bibliotecario(
            voces,
            clasif,
            temas,
            temas_posibilidad=pos or {},
            indice=int(rafaga.get("indice") or 1),
            total=int(rafaga.get("total_rafagas") or 1),
            llamar_ollama=llamar_ollama,
        )
        ficha["fuente"] = "rafaga_compilada"
        ficha["shard_ids"] = list(ids)
        return ficha
    except ImportError:
        return dict(rafaga.get("ficha_rafaga") or {})


def cargar_rafagas_checkpoint(store: Any) -> list[dict[str, Any]]:
    """Ráfagas desde manifest, rafagas.json o compilación ligera."""
    manifest: dict[str, Any] = {}
    try:
        manifest = store._leer_manifest()  # noqa: SLF001
    except AttributeError:
        pass
    rafagas = list(manifest.get("rafagas") or [])
    if rafagas:
        return rafagas
    ruta = Path(store.base) / "rafagas.json"
    if ruta.is_file():
        try:
            data = json.loads(ruta.read_text(encoding="utf-8"))
            rafagas = list(data.get("rafagas") or [])
            if rafagas:
                return rafagas
        except (OSError, json.JSONDecodeError):
            pass
    compilado = compilar_rafagas_checkpoint(store, generar_fichas=False)
    return list(compilado.get("rafagas") or [])


def seleccionar_rafagas_checkpoint(
    store: Any,
    *,
    limite_rafagas: int | None = None,
    offset_rafagas: int = 0,
    rafagas_ids: list[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """
    Filtra ráfagas y devuelve (rafagas_elegidas, shard_ids_ordenados).
    Orden cronológico preservado; sin duplicar shards.
    """
    rafagas = cargar_rafagas_checkpoint(store)
    if rafagas_ids:
        wanted = {r.strip() for r in rafagas_ids if r and r.strip()}
        seleccionadas = [r for r in rafagas if str(r.get("id") or "") in wanted]
    else:
        seleccionadas = list(rafagas[offset_rafagas:])
        if limite_rafagas is not None and limite_rafagas > 0:
            seleccionadas = seleccionadas[:limite_rafagas]

    shard_ids: list[str] = []
    vistos: set[str] = set()
    for rafaga in seleccionadas:
        for sid in rafaga.get("shard_ids") or []:
            s = str(sid)
            if s and s not in vistos:
                vistos.add(s)
                shard_ids.append(s)
    return seleccionadas, shard_ids


def compilar_rafagas_checkpoint(
    store: Any,
    *,
    llamar_ollama: Callable[[str], str] | None = None,
    generar_fichas: bool = True,
) -> dict[str, Any]:
    """
    Lee todos los shards del checkpoint, agrupa ráfagas y escribe rafagas.json.
    """
    shard_ids = store.listar_shard_ids()
    records = []
    for sid in shard_ids:
        try:
            records.append(store.cargar_shard(sid))
        except (OSError, FileNotFoundError, json.JSONDecodeError):
            continue
    records.sort(key=lambda r: int(r.indice or 0))

    rafagas = agrupar_shards_en_rafagas(records)
    if generar_fichas:
        for rafaga in rafagas:
            ficha = generar_ficha_rafaga(rafaga, records, llamar_ollama=llamar_ollama)
            rafaga["ficha_rafaga"] = ficha

    salida = {
        "checkpoint_id": store.checkpoint_id,
        "total_shards": len(records),
        "total_rafagas": len(rafagas),
        "rafagas": rafagas,
    }
    ruta = Path(store.base) / "rafagas.json"
    ruta.write_text(json.dumps(salida, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(f"{len(rafagas)} ráfaga(s) · {len(records)} shard(s) → {ruta.name}")
    return salida
