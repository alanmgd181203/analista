"""
Walking Skeleton v0.1 — digestor headless de las 5 columnas.

Columna 1 · Segmentador (crudo: --- y párrafos)
Columna 2 · Memoria temporal (bloque_N + fecha)
Columna 3 · Tribunal (freno + ticket)
Columna 4 · Batch (bucle for por unidades)
Columna 5 · Autonomía (validar regla vs Códice)

Ejemplos:
  python digerir_documento.py historial.md --digierir
  python digerir_documento.py historial.md --digierir --continuar-tras-conflicto
  python digerir_documento.py --digierir-cola
  python digerir_documento.py --encolar-lote-analista
  python digerir_documento.py --estado-cola
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autonomia_codice import validar_regla_contra_codice
from cola_ingesta import (
    encolar_archivo,
    encolar_lote_analista,
    encolar_tematico_cronologico,
    encolar_texto,
    limpiar_cola,
    listar_unidades_cola,
    resumen_cola,
    siguiente_pendiente,
)
from esqueleto_monarca import digerir_archivo, digerir_cola_persistida
from segmentador_documento import (
    listar_unidades,
    segmentar_archivo,
    segmentar_tematico_cronologico,
    segmentar_texto,
    segmentar_texto_crudo,
)


def _cmd_segmentar(
    ruta: Path,
    *,
    encolar: bool,
    reemplazar: bool,
    modo_crudo: bool,
) -> int:
    if not ruta.exists():
        print(f"Archivo no encontrado: {ruta}", file=sys.stderr)
        return 1
    if modo_crudo:
        texto = ruta.read_text(encoding="utf-8", errors="replace")
        resultado = segmentar_texto_crudo(texto, fuente=ruta.name)
    else:
        resultado = segmentar_archivo(ruta)
    print(
        f"[SEGMENTADOR] {resultado.fuente} · {resultado.total} unidad(es) · "
        f"{resultado.chars_total:,} chars · modo={'crudo' if modo_crudo else 'completo'}"
    )
    for linea in listar_unidades(resultado, limite=30):
        print(linea)
    if encolar:
        if modo_crudo:
            stats = encolar_texto(
                ruta.read_text(encoding="utf-8", errors="replace"),
                fuente=ruta.name,
                reemplazar=reemplazar,
                modo_crudo=True,
            )
        else:
            stats = encolar_archivo(ruta, reemplazar=reemplazar, modo_crudo=False)
        print(
            f"[COLA] Encoladas {stats['encoladas']} unidad(es) desde `{stats['fuente']}` "
            f"({stats['chars_total']:,} chars)."
        )
    return 0


def _cmd_encolar_lote_analista(*, reemplazar: bool) -> int:
    try:
        stats = encolar_lote_analista(reemplazar=reemplazar)
    except FileNotFoundError as exc:
        print(f"[COLA] {exc}", file=sys.stderr)
        return 1
    omit = stats.get("omitidos") or []
    print(
        f"[COLA] Lote analista · {stats['encoladas']} fragmento(s) encolado(s) "
        f"({stats['chars_total']:,} chars)."
    )
    if omit:
        print(f"[COLA] Omitidos (vacíos/plantilla): {', '.join(omit)}")
    if stats["encoladas"] == 0:
        print(
            "[COLA] Pega texto en fixtures/lote_analista/fragmento_01..05.md y vuelve a encolar.",
            file=sys.stderr,
        )
        return 1
    return _cmd_estado()


def _cmd_estado() -> int:
    res = resumen_cola()
    if not res["total"]:
        print("[COLA] Vacía.")
        return 0
    print(
        f"[COLA] `{res['fuente']}` · total={res['total']} · "
        f"pendientes={res['pendientes']} · completadas={res['completadas']} · errores={res['errores']}"
    )
    for u in listar_unidades_cola(20):
        estado = u.get("estado", "?")
        print(
            f"  {u.get('indice', '?'):>3}/{u.get('total', '?')} [{estado}] "
            f"{u.get('chars', 0):>5} · {u.get('preview', '')[:100]}"
        )
    sig = siguiente_pendiente()
    if sig:
        print(f"[COLA] Siguiente pendiente: #{sig.get('indice')} · id={sig.get('id')}")
    return 0


def _cmd_digierir(
    ruta: Path | None,
    *,
    modo_crudo: bool,
    detener_en_conflicto: bool,
    sin_sync: bool,
) -> int:
    if ruta is None:
        print("Indica un archivo .md/.txt para --digierir", file=sys.stderr)
        return 1
    try:
        resultado = digerir_archivo(
            ruta,
            modo_crudo=modo_crudo,
            detener_en_conflicto=detener_en_conflicto,
            sincronizar=not sin_sync,
        )
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"[ESQUELETO] Error: {exc}", file=sys.stderr)
        return 1

    if resultado.conflictos:
        return 2
    if resultado.errores:
        return 1
    return 0


def _cmd_digierir_cola(*, detener_en_conflicto: bool, sin_sync: bool) -> int:
    try:
        resultado = digerir_cola_persistida(
            detener_en_conflicto=detener_en_conflicto,
            sincronizar=not sin_sync,
        )
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"[ESQUELETO] Error: {exc}", file=sys.stderr)
        return 1
    if resultado.conflictos:
        return 2
    if resultado.errores:
        return 1
    return 0


def _cmd_validar(texto: str, *, etiqueta: str | None) -> int:
    res = validar_regla_contra_codice(texto, etiqueta=etiqueta)
    estado = "APROBADA" if res.get("aprobada") else "RECHAZADA"
    print(f"[AUTONOMIA] {estado} · `{res.get('etiqueta')}` · {res.get('motivo')}")
    return 2 if res.get("conflicto") else (0 if res.get("aprobada") else 1)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Walking Skeleton v0.1 — 5 columnas headless (Monarca)"
    )
    parser.add_argument("archivo", nargs="?", help="Ruta a .md o .txt")
    parser.add_argument(
        "--digierir",
        action="store_true",
        help="Columna 4: segmentar + procesar todo el archivo (frena en conflicto)",
    )
    parser.add_argument(
        "--digierir-cola",
        action="store_true",
        help="Procesar cola persistida (data/cola_ingesta.json)",
    )
    parser.add_argument(
        "--continuar-tras-conflicto",
        action="store_true",
        help="No detener el bucle batch ante un ticket Tribunal",
    )
    parser.add_argument(
        "--sin-sync",
        action="store_true",
        help="Chroma sí, pero omitir sync manual_v2/ (prueba seca)",
    )
    parser.add_argument("--solo-segmentar", action="store_true", help="Solo listar unidades")
    parser.add_argument("--encolar", action="store_true", help="Encolar en data/cola_ingesta.json")
    parser.add_argument(
        "--encolar-tematico",
        action="store_true",
        help="Segmentación temática cronológica → cola (documentos largos)",
    )
    parser.add_argument("--modo-crudo", action="store_true", help="Segmentador v0.1 (--- y párrafos)")
    parser.add_argument("--append", action="store_true", help="Añadir a cola sin borrarla")
    parser.add_argument("--estado-cola", action="store_true", help="Estado de la cola")
    parser.add_argument("--vaciar-cola", action="store_true", help="Vaciar cola")
    parser.add_argument(
        "--encolar-lote-analista",
        action="store_true",
        help="Encolar fixtures/lote_analista/fragmento_*.md (1 archivo = 1 unidad)",
    )
    parser.add_argument("--validar", action="store_true", help="Columna 5: validar regla vs Códice")
    parser.add_argument("--texto", metavar="STR", help="Texto inline (segmentar o validar)")
    parser.add_argument("--etiqueta", metavar="#Tag", help="Etiqueta para --validar")
    args = parser.parse_args()

    detener = not args.continuar_tras_conflicto
    modo_crudo = args.modo_crudo or args.digierir or args.digierir_cola

    if args.vaciar_cola:
        limpiar_cola()
        print("[COLA] Vaciada.")
        return 0

    if args.estado_cola:
        return _cmd_estado()

    if args.encolar_lote_analista:
        return _cmd_encolar_lote_analista(reemplazar=not args.append)

    if args.validar:
        if args.texto:
            return _cmd_validar(args.texto, etiqueta=args.etiqueta)
        if args.archivo:
            texto = Path(args.archivo).read_text(encoding="utf-8", errors="replace")
            return _cmd_validar(texto, etiqueta=args.etiqueta)
        print("Usa --texto o un archivo con --validar", file=sys.stderr)
        return 1

    if args.digierir_cola:
        return _cmd_digierir_cola(detener_en_conflicto=detener, sin_sync=args.sin_sync)

    if args.digierir:
        if not args.archivo:
            print("Indica archivo: python digerir_documento.py notas.md --digierir", file=sys.stderr)
            return 1
        return _cmd_digierir(
            Path(args.archivo),
            modo_crudo=modo_crudo,
            detener_en_conflicto=detener,
            sin_sync=args.sin_sync,
        )

    if args.texto:
        if args.encolar_tematico:
            resultado = segmentar_tematico_cronologico(args.texto, fuente="stdin")
        else:
            fn = segmentar_texto_crudo if modo_crudo else segmentar_texto
            resultado = fn(args.texto, fuente="stdin")
        print(f"[SEGMENTADOR] {resultado.total} unidad(es)")
        for linea in listar_unidades(resultado):
            print(linea)
        if args.encolar and not args.solo_segmentar:
            if args.encolar_tematico:
                stats = encolar_tematico_cronologico(
                    args.texto, fuente="stdin.txt", reemplazar=not args.append
                )
            else:
                stats = encolar_texto(args.texto, fuente="stdin.txt", reemplazar=not args.append)
            print(f"[COLA] Encoladas {stats['encoladas']} unidad(es).")
        return 0

    if not args.archivo:
        parser.print_help()
        return 1

    encolar = bool(args.encolar)
    if not args.solo_segmentar and not encolar and not args.digierir:
        args.solo_segmentar = True
    if args.solo_segmentar:
        encolar = False
    return _cmd_segmentar(
        Path(args.archivo),
        encolar=encolar,
        reemplazar=not args.append,
        modo_crudo=modo_crudo,
    )


if __name__ == "__main__":
    raise SystemExit(main())
