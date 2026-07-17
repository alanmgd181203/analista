"""
Curación editorial automática de manual_v2/ (post reparar_manual_checkpoint).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from manual_zonas import (
    MANUAL_V2_DIR,
    MANUAL_ZONAS,
    asegurar_esqueleto_zona,
    deduplicar_esqueleto_manual,
    read_zona,
    write_zona,
    _normalizar_prefijo_esqueleto,
)
from pipeline_purga import (
    desenvolver_blockquote_compostera,
    extirpar_frontmatter_pipeline_volcado,
)

FRAGMENTOS_PRODUCCION = frozenset(
    {
        "00_inbox_huerfanos.md",
        "01_capas_reglas.md",
        "02_perfiles_bots.md",
        "03_gestion_intercambios.md",
        "04_logica_tecnica.md",
    }
)

_MAX_BLOQUES_POR_ARCHIVO_SANDBOX = 16

_PATRON_SUBREGLA_BASURA = re.compile(
    r"(?ms)^#{1,3}\s*\*{0,2}Sub-regla\s*\(Compostera\)\*{0,2}\s*\n+"
    r"(?:\*{0,2}Sub-regla\s*\(Compostera\)\*{0,2}\s*\n+)*"
)

_PATRON_SESION_ESPECIFICA = re.compile(
    r"MILAGRO|Inquisidor|image_cd0709|v\d+\.\d+\.\d+ti|DarkSeed_Core",
    re.I,
)


def limpiar_artefactos_subregla_compostera(texto: str) -> str:
    t = desenvolver_blockquote_compostera((texto or "").strip())
    t = _PATRON_SUBREGLA_BASURA.sub("", t)
    t = re.sub(r"(?m)^\*\*Sub-regla \(Compostera\)\*\*\s*\n+", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _firma_bloque(texto: str) -> str:
    t = limpiar_artefactos_subregla_compostera(texto)
    t = re.sub(r"<!--.*?-->", "", t, flags=re.S)
    t = re.sub(r"<details>.*?</details>", "", t, flags=re.S | re.I)
    m = re.search(r"### 🎯 Contexto y Trigger[^\n]*\n(.*?)(?:### |$)", texto, re.S)
    if m:
        return re.sub(r"\s+", " ", m.group(1).lower())[:320]
    return re.sub(r"\s+", " ", t.lower())[:320]


def _es_bloque_sustantivo(texto: str) -> bool:
    t = limpiar_artefactos_subregla_compostera(texto)
    return len(t) >= 80 and (t.count("### 🎯") >= 1 or t.count("## 💡") >= 1 or len(t) > 200)


def _partir_en_bloques_editoriales(contenido: str) -> tuple[str, list[str]]:
    contenido = contenido.strip()
    if re.search(r"<!--\s*chroma:", contenido, re.I):
        chunks = re.split(r"(?=(?:^|\n)<!-- chroma:)", contenido, flags=re.I | re.M)
        prefijo = chunks[0].strip()
        bloques = [c.strip() for c in chunks[1:] if c.strip()]
        if bloques:
            return prefijo, bloques
    match = re.search(r"(?m)^#### #", contenido)
    if not match:
        return contenido, []
    prefijo = contenido[: match.start()].strip()
    partes = re.split(r"(?m)(?=^#### #)", contenido[match.start() :])
    return prefijo, [p.strip() for p in partes if p.strip()]


def _deduplicar_bloques(
    bloques: list[str],
    *,
    max_bloques: int | None = None,
) -> tuple[list[str], int]:
    vistos: set[str] = set()
    salida: list[str] = []
    omitidos = 0
    candidatos = sorted(
        bloques,
        key=lambda x: (not _es_bloque_sustantivo(x), -len(x)),
    )
    for bloque in candidatos:
        b = limpiar_artefactos_subregla_compostera(bloque)
        if not b:
            omitidos += 1
            continue
        firma = _firma_bloque(b)
        if not firma or firma in vistos:
            omitidos += 1
            continue
        vistos.add(firma)
        salida.append(b)
    if max_bloques and len(salida) > max_bloques:
        omitidos += len(salida) - max_bloques
        salida = salida[:max_bloques]
    return salida, omitidos


def curar_archivo_manual(
    archivo: str,
    *,
    max_bloques: int | None = None,
) -> dict[str, Any]:
    original = read_zona(archivo)
    if len(original) < 300:
        return {
            "archivo": archivo,
            "omitidos": 0,
            "chars_antes": len(original),
            "chars_despues": len(original),
            "modificado": False,
        }

    prefijo, bloques = _partir_en_bloques_editoriales(original)
    omitidos = 0

    if bloques:
        for i, b in enumerate(bloques):
            bloques[i] = extirpar_frontmatter_pipeline_volcado(b)
        nuevos, omitidos = _deduplicar_bloques(bloques, max_bloques=max_bloques)
        t = (prefijo.rstrip() + "\n\n" + "\n\n".join(nuevos)).strip() if nuevos else prefijo
    else:
        t = limpiar_artefactos_subregla_compostera(
            extirpar_frontmatter_pipeline_volcado(original)
        )

    t = deduplicar_esqueleto_manual(archivo, t)
    if archivo in FRAGMENTOS_PRODUCCION:
        t = _normalizar_prefijo_esqueleto(t, archivo)
    t = asegurar_esqueleto_zona(archivo, t)
    if archivo.startswith("sandbox/"):
        meta = MANUAL_ZONAS.get(archivo, {})
        default = meta.get("default", "").strip()
        if re.match(r"^# sandbox/\S+\.md\s*\n", t) and default:
            t = default.strip() + "\n\n" + re.sub(r"^# sandbox/\S+\.md\s*\n", "", t).strip()

    if len(original) > 5000 and len(t) < max(800, len(original) // 8):
        return {
            "archivo": archivo,
            "omitidos": 0,
            "chars_antes": len(original),
            "chars_despues": len(original),
            "modificado": False,
            "omitido_guard": True,
        }

    cambio = t.strip() != original.strip()
    if cambio:
        write_zona(archivo, t)
    return {
        "archivo": archivo,
        "omitidos": omitidos,
        "chars_antes": len(original),
        "chars_despues": len(t),
        "modificado": cambio,
    }


def reforzar_sync_codice_con_meta(
    store: Any,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> int:
    from manual_repair import iterar_destilados_checkpoint, reparar_codice_desde_chroma
    from staging_fase2 import clasificar_track

    destilados = iterar_destilados_checkpoint(store)
    produccion = [d for d in destilados if clasificar_track(d.get("ideas") or []) == "produccion"]
    if on_progreso:
        on_progreso(f"[CURAR] Re-sync Codice · {len(produccion)} shards produccion…")
    return len(reparar_codice_desde_chroma(store, produccion, on_progreso=on_progreso))


def detectar_pendientes_humano(base: Path | None = None) -> list[dict[str, str]]:
    raiz = base or Path(MANUAL_V2_DIR)
    pendientes: list[dict[str, str]] = []

    for path in sorted(raiz.rglob("*.md")):
        rel = path.relative_to(raiz).as_posix()
        texto = path.read_text(encoding="utf-8")
        size = len(texto)

        if size < 250 and rel.startswith("sandbox/") and "semillas" in texto.lower():
            pendientes.append(
                {
                    "prioridad": "baja",
                    "archivo": rel,
                    "tema": "Plantilla vacia (banco de semillas)",
                    "accion": "Esperar ingestas o eliminar si no aplica.",
                }
            )

        if _PATRON_SESION_ESPECIFICA.search(texto):
            pendientes.append(
                {
                    "prioridad": "media",
                    "archivo": rel,
                    "tema": "Referencia de sesion o codigo puntual",
                    "accion": "Validar si es regla estable o nota de laboratorio.",
                }
            )

        if rel == "01_capas_reglas.md":
            m = re.search(r"#### #Estrategia_Trading\s*\n(.*)", texto, re.S)
            if m and len(re.findall(r"^## 💡", m.group(1), re.M)) > 6:
                pendientes.append(
                    {
                        "prioridad": "alta",
                        "archivo": rel,
                        "tema": "Estrategia_Trading cargada en Codice",
                        "accion": "Elegir reglas firmes; mover exploracion a sandbox.",
                    }
                )

        if rel == "sandbox/gestion_riesgo.md":
            cod = raiz / "01_capas_reglas.md"
            if cod.is_file() and "#Gestion_Riesgo" in cod.read_text(encoding="utf-8") and size > 4000:
                pendientes.append(
                    {
                        "prioridad": "alta",
                        "archivo": f"{rel} <-> 01_capas_reglas.md",
                        "tema": "Gestion de riesgo duplicada",
                        "accion": "Definir version canonica y fusionar la otra.",
                    }
                )

        if size > 40000 and rel.startswith("sandbox/"):
            pendientes.append(
                {
                    "prioridad": "media",
                    "archivo": rel,
                    "tema": f"Archivo voluminoso ({size // 1024} KB)",
                    "accion": "Fusionar bloques redundantes manualmente.",
                }
            )

        if rel in FRAGMENTOS_PRODUCCION and "<details>" not in texto.lower():
            pendientes.append(
                {
                    "prioridad": "media",
                    "archivo": rel,
                    "tema": "Codice sin contexto Monarca en details",
                    "accion": "Opcional: enriquecer trazabilidad o aceptar formato MAP.",
                }
            )

    vistos: set[str] = set()
    unicos: list[dict[str, str]] = []
    for p in pendientes:
        k = f"{p['archivo']}|{p['tema']}"
        if k not in vistos:
            vistos.add(k)
            unicos.append(p)
    unicos.sort(key=lambda x: ({"alta": 0, "media": 1, "baja": 2}.get(x["prioridad"], 9), x["archivo"]))
    return unicos


def escribir_listado_pendientes(
    path: Path,
    items: list[dict[str, str]],
    *,
    stats_curacion: dict[str, Any],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lineas = [
        "# Correcciones pendientes — criterio humano + Monarca",
        "",
        f"- **Generado UTC:** {utc}",
        f"- **Archivos modificados (curacion auto):** {stats_curacion.get('archivos_modificados', 0)}",
        f"- **Bloques omitidos (dedupe):** {stats_curacion.get('bloques_omitidos', 0)}",
        f"- **Items revision conjunta:** {len(items)}",
        "",
        "Curacion automatica aplicada. Esta lista requiere **tu criterio**.",
        "",
    ]
    for i, item in enumerate(items, 1):
        lineas.extend(
            [
                f"## {i}. [{item['prioridad'].upper()}] {item['tema']}",
                "",
                f"- **Donde:** `{item['archivo']}`",
                f"- **Accion:** {item['accion']}",
                "",
            ]
        )
    if not items:
        lineas.append("_Sin pendientes automaticos — spot-check opcional._\n")
    lineas.extend(
        [
            "## Siguiente paso juntos",
            "",
            "1. Items **ALTA** en el chat (yo propongo, tu apruebas).",
            "2. Promover/fusionar en Fragua o editando `.md`.",
            "3. Si tocas Chroma: `reparar_manual_checkpoint.cmd`.",
            "",
        ]
    )
    path.write_text("\n".join(lineas), encoding="utf-8")


def ejecutar_curacion_editorial(
    store: Any | None = None,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    base = Path(MANUAL_V2_DIR)
    resultados: list[dict[str, Any]] = []
    for path in sorted(base.rglob("*.md")):
        rel = path.relative_to(base).as_posix()
        max_b = _MAX_BLOQUES_POR_ARCHIVO_SANDBOX if (
            rel.startswith("sandbox/")
            and rel not in ("sandbox/incubacion.md", "sandbox/manual_capas.md", "sandbox/perfiles_bots.md")
        ) else None
        res = curar_archivo_manual(rel, max_bloques=max_b)
        resultados.append(res)
        if res.get("modificado") and on_progreso:
            on_progreso(
                f"[CURAR] `{rel}` dup={res.get('omitidos', 0)} "
                f"{res['chars_antes']}->{res['chars_despues']} chars"
            )
        if res.get("omitido_guard") and on_progreso:
            on_progreso(f"[CURAR] `{rel}` guard — sin cambios (evita destruccion)")

    codice_sync = reforzar_sync_codice_con_meta(store, on_progreso=on_progreso) if store else 0
    stats = {
        "archivos_procesados": len(resultados),
        "archivos_modificados": sum(1 for r in resultados if r.get("modificado")),
        "bloques_omitidos": sum(r.get("omitidos", 0) for r in resultados),
        "codice_sync_fragmentos": codice_sync,
    }
    return {"stats": stats, "resultados": resultados, "pendientes": detectar_pendientes_humano(base)}
