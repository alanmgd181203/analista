"""
Walking Skeleton v0.1 — orquestador headless de las 5 columnas.

Columna 1: segmentar (modo crudo o completo)
Columna 2: cursor secuencial + fecha inferida
Columna 3: Tribunal (freno en conflicto)
Columna 4: bucle batch por unidades
Columna 5: validación espejo (autonomia_codice)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent
LOG_DIR = ROOT / "data" / "logs"
DIGESTOR_LOG = LOG_DIR / "digestor.log"
PREFIJO = "[ESQUELETO]"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log(msg: str, *, on_progreso: Callable[[str], None] | None = None) -> None:
    linea = f"{PREFIJO} {msg}"
    from monarca_io import log_terminal

    log_terminal(linea.rstrip())
    if on_progreso:
        try:
            on_progreso(linea)
        except (UnicodeEncodeError, OSError, ValueError):
            pass
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    with DIGESTOR_LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{_utc_now()}] {linea}\n")


@dataclass
class ResultadoUnidad:
    indice: int
    total: int
    estado: str
    detalle: str = ""
    ticket: dict[str, Any] | None = None
    ideas: list[dict] = field(default_factory=list)


@dataclass
class ResultadoDigestion:
    fuente: str
    unidades_total: int
    procesadas: int = 0
    sandbox: int = 0
    produccion: int = 0
    conflictos: int = 0
    errores: int = 0
    detenido_en: int | None = None
    resultados_unidad: list[ResultadoUnidad] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.conflictos == 0 and self.errores == 0

    def resumen_lineas(self) -> list[str]:
        return [
            f"Fuente: `{self.fuente}`",
            f"Unidades: {self.unidades_total} · procesadas: {self.procesadas}",
            f"Producción: {self.produccion} · Sandbox: {self.sandbox} · "
            f"Conflictos: {self.conflictos} · Errores: {self.errores}",
            f"Detenido en unidad: {self.detenido_en or '—'}",
        ]


def _procesar_unidad_produccion(
    ideas: list[dict],
    *,
    on_progreso: Callable[[str], None] | None,
    sincronizar: bool,
) -> bool:
    from arquitecto_archivo import procesar_lote, sincronizar_manual_v2

    produccion = [i for i in ideas if not i.get("modo_brainstorm") and not i.get("modo_conflicto")]
    if not produccion:
        return False
    _log("[COL-4] Arquitecto → ChromaDB + Juez...", on_progreso=on_progreso)
    resultados = procesar_lote(produccion, on_progreso=on_progreso)
    if sincronizar and resultados:
        _log("[COL-4] Sync manual_v2/...", on_progreso=on_progreso)
        sync = sincronizar_manual_v2(resultados)
        _log(f"[COL-4] Sync · {len(sync)} fragmento(s).", on_progreso=on_progreso)
    return bool(resultados)


def procesar_unidad_esqueleto(
    texto: str,
    *,
    fuente: str,
    indice: int,
    total: int,
    on_progreso: Callable[[str], None] | None = None,
    sincronizar: bool = True,
    meta_cola: dict | None = None,
) -> ResultadoUnidad:
    """Pipeline completo de una unidad (Cols 2→3→4)."""
    from memoria_temporal import registrar_contexto_esqueleto
    from tuberia_paralela import ejecutar_tuberia_paralela

    registrar_contexto_esqueleto(
        texto=texto,
        fuente=fuente,
        indice=indice,
        total=total,
    )

    try:
        _, _, ideas, _ = ejecutar_tuberia_paralela(
            texto,
            on_progreso=on_progreso,
            meta_cola=meta_cola,
        )
    except (ValueError, RuntimeError, OSError, UnicodeEncodeError) as exc:
        return ResultadoUnidad(
            indice=indice,
            total=total,
            estado="error",
            detalle=str(exc),
        )

    if any(i.get("modo_conflicto") for i in ideas):
        ticket = next((i.get("ticket") for i in ideas if i.get("ticket")), None)
        return ResultadoUnidad(
            indice=indice,
            total=total,
            estado="conflicto",
            detalle=next(
                (i.get("detalle_conflicto") or i.get("triage_motivo") for i in ideas if i.get("modo_conflicto")),
                "Conflicto Tribunal",
            ),
            ticket=ticket,
            ideas=ideas,
        )

    if any(i.get("modo_brainstorm") for i in ideas):
        archivo = next(
            (i.get("archivo_brainstorm") for i in ideas if i.get("archivo_brainstorm")),
            "sandbox",
        )
        return ResultadoUnidad(
            indice=indice,
            total=total,
            estado="sandbox",
            detalle=f"Track B · `{archivo}`",
            ideas=ideas,
        )

    ok = _procesar_unidad_produccion(ideas, on_progreso=on_progreso, sincronizar=sincronizar)
    return ResultadoUnidad(
        indice=indice,
        total=total,
        estado="produccion" if ok else "sin_cambios",
        detalle="Chroma + sync" if ok else "Sin bloques de producción",
        ideas=ideas,
    )


def digerir_archivo(
    ruta: str | Path,
    *,
    modo_crudo: bool = True,
    detener_en_conflicto: bool = True,
    sincronizar: bool = True,
    on_progreso: Callable[[str], None] | None = None,
) -> ResultadoDigestion:
    """
    Columna 4 v0.1 — digestión headless de documento largo.

    Segmenta → bucle for → frena si Tribunal salta (Col 3).
    """
    path = Path(ruta)
    if not path.exists():
        raise FileNotFoundError(path)

    from segmentador_documento import segmentar_archivo, segmentar_texto_crudo

    texto = path.read_text(encoding="utf-8", errors="replace")
    if modo_crudo:
        segmentacion = segmentar_texto_crudo(texto, fuente=path.name)
    else:
        segmentacion = segmentar_archivo(path)

    _log(
        f"[COL-1] {segmentacion.total} unidad(es) · {segmentacion.chars_total:,} chars · "
        f"modo={'crudo' if modo_crudo else 'completo'}",
        on_progreso=on_progreso,
    )

    salida = ResultadoDigestion(fuente=path.name, unidades_total=segmentacion.total)

    for unidad in segmentacion.unidades:
        _log(
            f"[COL-4] Unidad {unidad.indice}/{segmentacion.total} · {unidad.chars} chars",
            on_progreso=on_progreso,
        )
        res = procesar_unidad_esqueleto(
            unidad.texto,
            fuente=path.name,
            indice=unidad.indice,
            total=segmentacion.total,
            on_progreso=on_progreso,
            sincronizar=sincronizar,
        )
        salida.resultados_unidad.append(res)
        salida.procesadas += 1

        if res.estado == "conflicto":
            salida.conflictos += 1
            salida.detenido_en = unidad.indice
            _log(
                f"[COL-3] FRENO · ticket `{res.ticket.get('archivo') if res.ticket else '?'}` · "
                f"{res.detalle[:120]}",
                on_progreso=on_progreso,
            )
            if detener_en_conflicto:
                break
        elif res.estado == "sandbox":
            salida.sandbox += 1
        elif res.estado == "produccion":
            salida.produccion += 1
        elif res.estado == "error":
            salida.errores += 1
            if detener_en_conflicto:
                salida.detenido_en = unidad.indice
                break

    _log("Digestión finalizada.", on_progreso=on_progreso)
    for linea in salida.resumen_lineas():
        _log(linea, on_progreso=on_progreso)

    reporte_path = LOG_DIR / "ultima_digestion.json"
    reporte_path.write_text(
        json.dumps(
            {
                "fuente": salida.fuente,
                "unidades_total": salida.unidades_total,
                "procesadas": salida.procesadas,
                "produccion": salida.produccion,
                "sandbox": salida.sandbox,
                "conflictos": salida.conflictos,
                "errores": salida.errores,
                "detenido_en": salida.detenido_en,
                "utc": _utc_now(),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return salida


def digerir_cola_persistida(
    *,
    detener_en_conflicto: bool = True,
    sincronizar: bool = True,
    on_progreso: Callable[[str], None] | None = None,
) -> ResultadoDigestion:
    """Procesa unidades pendientes en data/cola_ingesta.json."""
    from cola_ingesta import (
        construir_meta_cola,
        liberar_unidades_procesando,
        marcar_completado,
        marcar_error,
        marcar_procesando,
        resumen_cola,
        siguiente_pendiente,
    )

    res_cola = resumen_cola()
    salida = ResultadoDigestion(
        fuente=str(res_cola.get("fuente") or "cola"),
        unidades_total=int(res_cola.get("total") or 0),
    )
    if not salida.unidades_total:
        _log("[COL-4] Cola vacía.", on_progreso=on_progreso)
        return salida

    liberadas = liberar_unidades_procesando()
    if liberadas:
        _log(
            f"[COL-4] {liberadas} unidad(es) en `procesando` liberada(s) — reanudando cola.",
            on_progreso=on_progreso,
        )

    while True:
        unidad = siguiente_pendiente()
        if not unidad:
            break
        uid = str(unidad["id"])
        marcar_procesando(uid)
        res = procesar_unidad_esqueleto(
            unidad["texto"],
            fuente=str(res_cola.get("fuente") or "cola"),
            indice=int(unidad.get("indice") or 0),
            total=int(unidad.get("total") or 0),
            on_progreso=on_progreso,
            sincronizar=sincronizar,
            meta_cola=construir_meta_cola(unidad, res_cola),
        )
        salida.resultados_unidad.append(res)
        salida.procesadas += 1

        if res.estado == "conflicto":
            salida.conflictos += 1
            salida.detenido_en = int(unidad.get("indice") or 0)
            marcar_error(uid, f"Tribunal: {res.detalle[:200]}")
            if detener_en_conflicto:
                break
        elif res.estado == "error":
            salida.errores += 1
            marcar_error(uid, res.detalle[:200])
            if detener_en_conflicto:
                salida.detenido_en = int(unidad.get("indice") or 0)
                break
        else:
            marcar_completado(uid)
            if res.estado == "sandbox":
                salida.sandbox += 1
            elif res.estado == "produccion":
                salida.produccion += 1

    for linea in salida.resumen_lineas():
        _log(linea, on_progreso=on_progreso)
    return salida
