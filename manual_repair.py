"""
Reparación de manual_v2/ desde staging + Chroma (post Fase 3).

No re-ejecuta Fase 1/2/3 completas ni duplica vectores: re-formatea disco
con las reglas actuales de purga y Manual de Ideas.
"""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from manual_zonas import (
    MANUAL_ZONAS,
    MANUAL_V2_DIR,
    asegurar_esqueleto_zona,
    formatear_manual_de_ideas,
    read_zona,
    write_zona,
    _normalizar_prefijo_esqueleto,
)
from pipeline_purga import (
    desenvolver_blockquote_compostera,
    purificar_contenido_manual,
)
from staging_fase2 import StagingFase2Store, clasificar_track

FRAGMENTOS_PRODUCCION = frozenset(
    {
        "00_inbox_huerfanos.md",
        "01_capas_reglas.md",
        "02_perfiles_bots.md",
        "03_gestion_intercambios.md",
        "04_logica_tecnica.md",
    }
)

_MAX_BLOQUES_POR_ETIQUETA_SANDBOX = 24


def _es_archivo_sandbox(fragmento: str) -> bool:
    f = (fragmento or "").replace("\\", "/").strip()
    return f.startswith("sandbox/") and f.endswith(".md")


def purgar_archivos_manual_existentes(
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> int:
    """Pasa purificación mecánica sobre todo manual_v2/ (incl. archivos sin Chroma)."""
    base = Path(MANUAL_V2_DIR)
    if not base.is_dir():
        return 0
    n = 0
    for path in sorted(base.rglob("*.md")):
        rel = path.relative_to(base).as_posix()
        original = path.read_text(encoding="utf-8")
        limpio = purificar_contenido_manual(original)
        if rel in FRAGMENTOS_PRODUCCION:
            limpio = _normalizar_prefijo_esqueleto(limpio, rel)
        limpio = asegurar_esqueleto_zona(rel, limpio)
        if limpio.strip() != original.strip():
            write_zona(rel, limpio)
            n += 1
            if on_progreso:
                on_progreso(f"[REPARAR] purga `{rel}`")
    return n


def _similitud_tokens(a: str, b: str) -> float:
    wa = {w for w in re.findall(r"[a-zA-Z0-9_]{4,}", (a or "").lower())}
    wb = {w for w in re.findall(r"[a-zA-Z0-9_]{4,}", (b or "").lower())}
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def meta_desde_destilado(record: dict[str, Any]) -> dict[str, Any]:
    triage = dict(record.get("triage_compostera") or record.get("triage") or {})
    meta = dict(triage.get("meta_pre_digestor") or {})
    if meta:
        return meta
    for idea in record.get("ideas") or []:
        m = idea.get("meta_pre_digestor")
        if isinstance(m, dict) and m:
            return dict(m)
    return {}


def texto_crudo_desde_destilado(record: dict[str, Any]) -> str:
    return str(
        record.get("texto_brainstorm")
        or record.get("texto_procesado")
        or record.get("texto_crudo")
        or ""
    ).strip()


def resolver_meta_para_texto(
    texto: str,
    destilados: list[dict[str, Any]],
) -> dict[str, Any]:
    mejor: dict[str, Any] = {}
    mejor_score = 0.0
    for rec in destilados:
        meta = meta_desde_destilado(rec)
        candidatos = [
            texto_crudo_desde_destilado(rec),
            str(rec.get("texto_procesado") or ""),
            " ".join(str(i.get("texto") or "") for i in (rec.get("ideas") or [])),
        ]
        for cand in candidatos:
            score = _similitud_tokens(texto, cand)
            if score > mejor_score:
                mejor_score = score
                mejor = meta
    return mejor if mejor_score >= 0.12 else {}


def enriquecer_resultados_sync(
    resultados: list[dict[str, Any]],
    ideas: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Adjunta meta_pre_digestor a resultados de Chroma antes de sincronizar_manual_v2."""
    metas: list[dict[str, Any]] = []
    for idea in ideas:
        m = idea.get("meta_pre_digestor")
        if isinstance(m, dict) and m:
            metas.append(dict(m))
    salida: list[dict[str, Any]] = []
    for resultado in resultados:
        r = dict(resultado)
        if r.get("meta_pre_digestor"):
            salida.append(r)
            continue
        texto = str(r.get("texto_final") or r.get("texto") or "")
        mejor_meta: dict[str, Any] = {}
        mejor = 0.0
        for meta in metas:
            score = max(
                _similitud_tokens(texto, str(meta.get("voces", {}).get("texto_arquitecto") or "")),
                _similitud_tokens(texto, str(meta.get("radiografia_ia", {}).get("explicacion_util") or "")),
            )
            if score > mejor:
                mejor = score
                mejor_meta = meta
        if mejor_meta:
            r["meta_pre_digestor"] = mejor_meta
        salida.append(r)
    return salida


def listar_documentos_chroma(
    *,
    zona: str | None = None,
    fragmento: str | None = None,
) -> list[dict[str, Any]]:
    from arquitecto_archivo import ZONA_SANDBOX, _es_obsoleto, _obtener_coleccion

    coleccion = _obtener_coleccion()
    if coleccion.count() == 0:
        return []
    datos = coleccion.get(include=["documents", "metadatas"])
    salida: list[dict[str, Any]] = []
    for doc_id, documento, meta in zip(
        datos.get("ids") or [],
        datos.get("documents") or [],
        datos.get("metadatas") or [],
    ):
        meta = dict(meta or {})
        if _es_obsoleto(meta):
            continue
        z = str(meta.get("zona") or "")
        frag = str(meta.get("fragmento") or "")
        if zona == ZONA_SANDBOX and z != ZONA_SANDBOX:
            continue
        if zona == "codice" and z == ZONA_SANDBOX:
            continue
        if fragmento and frag != fragmento:
            continue
        salida.append(
            {
                "id": doc_id,
                "texto": desenvolver_blockquote_compostera((documento or "").strip()),
                "etiqueta": str(meta.get("etiqueta") or "#General"),
                "fragmento": frag,
                "depende_de": meta.get("depende_de") or meta.get("nodo_padre"),
                "metadata": meta,
            }
        )
    return salida


def _formatear_bloque_chroma_manual(
    doc: dict[str, Any],
    *,
    meta: dict[str, Any],
    texto_crudo: str,
    es_hijo: bool,
) -> str:
    from track_b_incubacion import _formatear_subregla_manual_compostera

    texto = purificar_contenido_manual(doc.get("texto") or "")
    if es_hijo:
        cuerpo = _formatear_subregla_manual_compostera(texto)
    else:
        cuerpo = texto
    return formatear_manual_de_ideas(
        cuerpo,
        texto_crudo=texto_crudo or texto,
        meta_pre_digestor=meta or None,
    )


def reconstruir_archivo_sandbox(
    archivo: str,
    destilados_brainstorm: list[dict[str, Any]],
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> int:
    """Reescribe un archivo sandbox desde Chroma + meta de staging."""
    from arquitecto_archivo import ZONA_SANDBOX

    docs = listar_documentos_chroma(zona=ZONA_SANDBOX, fragmento=archivo)
    if not docs:
        if on_progreso:
            on_progreso(f"[REPARAR] sandbox `{archivo}` — sin docs Chroma, omitido")
        return 0

    por_etiqueta: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for doc in docs:
        por_etiqueta[doc["etiqueta"]].append(doc)

    meta_zona = MANUAL_ZONAS.get(archivo, {})
    partes = [meta_zona.get("default", f"# {archivo}\n").strip()]

    bloques = 0
    vistos_texto: set[str] = set()
    for etiqueta in sorted(por_etiqueta):
        partes.append(f"\n#### {etiqueta}\n")
        candidatos = sorted(
            por_etiqueta[etiqueta],
            key=lambda d: str(d.get("id") or ""),
        )
        # Hijos después de padres; raíces sin depende_de primero
        raices = [d for d in candidatos if not d.get("depende_de")]
        hijos = [d for d in candidatos if d.get("depende_de")]
        ordenados = raices + hijos
        agregados_etiqueta = 0
        for doc in ordenados:
            if agregados_etiqueta >= _MAX_BLOQUES_POR_ETIQUETA_SANDBOX:
                break
            firma = re.sub(r"\s+", " ", (doc.get("texto") or "")[:240]).lower()
            if firma in vistos_texto:
                continue
            vistos_texto.add(firma)
            es_hijo = bool(doc.get("depende_de"))
            meta = resolver_meta_para_texto(doc["texto"], destilados_brainstorm)
            crudo = texto_crudo_desde_destilado(
                next(
                    (
                        r
                        for r in destilados_brainstorm
                        if _similitud_tokens(doc["texto"], texto_crudo_desde_destilado(r)) >= 0.12
                    ),
                    {},
                )
            )
            fmt = _formatear_bloque_chroma_manual(
                doc,
                meta=meta,
                texto_crudo=crudo,
                es_hijo=es_hijo,
            )
            partes.append(fmt.strip())
            partes.append(f"\n<!-- chroma:{doc['id']} -->\n")
            bloques += 1
            agregados_etiqueta += 1

    contenido = "\n".join(partes).strip()
    write_zona(archivo, contenido)
    if on_progreso:
        on_progreso(f"[REPARAR] sandbox `{archivo}` — {bloques} bloque(s)")
    return bloques


def reparar_codice_desde_chroma(
    store: StagingFase2Store,
    destilados_produccion: list[dict[str, Any]],
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> list[dict[str, Any]]:
    from arquitecto_archivo import (
        exportar_resultados_codice_desde_chroma,
        sincronizar_manual_v2,
    )

    resultados = exportar_resultados_codice_desde_chroma()
    ideas: list[dict[str, Any]] = []
    for rec in destilados_produccion:
        ideas.extend(rec.get("ideas") or [])
    enriquecidos = enriquecer_resultados_sync(resultados, ideas)
    if on_progreso:
        on_progreso(
            f"[REPARAR] Códice — {len(enriquecidos)} bloque(s) Chroma, sync manual_v2/…"
        )
    sync = sincronizar_manual_v2(enriquecidos)
    for archivo in ("01_capas_reglas.md", "02_perfiles_bots.md", "03_gestion_intercambios.md", "04_logica_tecnica.md"):
        contenido = read_zona(archivo)
        normalizado = _normalizar_prefijo_esqueleto(contenido, archivo)
        if normalizado.strip() != contenido.strip():
            write_zona(archivo, normalizado)
    return sync


def iterar_destilados_checkpoint(store: StagingFase2Store) -> list[dict[str, Any]]:
    return store.iterar_destilados_checkpoint()


def ejecutar_reparacion(
    store: StagingFase2Store,
    *,
    dry_run: bool = False,
    on_progreso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    destilados = iterar_destilados_checkpoint(store)
    brainstorm = [d for d in destilados if clasificar_track(d.get("ideas") or []) == "brainstorm"]
    produccion = [d for d in destilados if clasificar_track(d.get("ideas") or []) == "produccion"]

    stats = {
        "destilados": len(destilados),
        "brainstorm": len(brainstorm),
        "produccion": len(produccion),
        "sandbox_archivos": 0,
        "sandbox_bloques": 0,
        "archivos_purgados": 0,
        "codice_fragmentos": 0,
        "dry_run": dry_run,
    }

    if dry_run:
        from arquitecto_archivo import ZONA_SANDBOX

        sandbox_archivos = sorted(
            {
                str(d.get("fragmento") or "")
                for d in listar_documentos_chroma(zona=ZONA_SANDBOX)
                if _es_archivo_sandbox(str(d.get("fragmento") or ""))
            }
        )
        stats["sandbox_archivos"] = len(sandbox_archivos)
        if on_progreso:
            on_progreso(
                f"[REPARAR] dry-run · destilados={stats['destilados']} · "
                f"sandbox_archivos={stats['sandbox_archivos']} · "
                f"produccion={stats['produccion']}"
            )
        return stats

    stats["archivos_purgados"] = purgar_archivos_manual_existentes(on_progreso=on_progreso)

    from arquitecto_archivo import ZONA_SANDBOX

    sandbox_archivos = sorted(
        {
            str(d.get("fragmento") or "")
            for d in listar_documentos_chroma(zona=ZONA_SANDBOX)
            if _es_archivo_sandbox(str(d.get("fragmento") or ""))
        }
    )
    stats["sandbox_archivos"] = len(sandbox_archivos)

    for archivo in sandbox_archivos:
        stats["sandbox_bloques"] += reconstruir_archivo_sandbox(
            archivo,
            brainstorm,
            on_progreso=on_progreso,
        )

    sync = reparar_codice_desde_chroma(store, produccion, on_progreso=on_progreso)
    stats["codice_fragmentos"] = len(sync)

    store.registrar_reparacion_manual(stats)

    return stats


def escribir_indice_reparacion(
    path: Path,
    *,
    checkpoint_id: str,
    stats: dict[str, Any],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lineas = [
        "# Reparación manual — checkpoint fundacional",
        "",
        f"- **Generado UTC:** {utc}",
        f"- **Checkpoint:** `{checkpoint_id}`",
        f"- **Modo:** {'dry-run' if stats.get('dry_run') else 'aplicado'}",
        f"- **Destilados:** {stats.get('destilados', 0)}",
        f"- **Sandbox archivos:** {stats.get('sandbox_archivos', 0)}",
        f"- **Sandbox bloques:** {stats.get('sandbox_bloques', 0)}",
        f"- **Códice fragmentos sync:** {stats.get('codice_fragmentos', 0)}",
        f"- **Archivos purgados:** {stats.get('archivos_purgados', 0)}",
        "",
        "## Comando",
        "",
        "```bat",
        "reparar_manual_checkpoint.cmd",
        "```",
        "",
    ]
    path.write_text("\n".join(lineas), encoding="utf-8")
