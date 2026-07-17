"""
Deduplicación de estado para la auditoría del manual.

Compara ideas nuevas contra fragmentos .md y ChromaDB antes del Reporte de Cambios.
Incluye estado GAP_SYNC (Chroma alto + zona baja = pendiente de sync al manual).
"""

from __future__ import annotations

import re
from typing import Any

from manual_indice import extraer_seccion_por_etiqueta
from manual_zonas import contenido_ya_absorbido, fragmento_por_etiqueta, read_zona
from monarca_pipeline import fragmento_permitido, NOTA_CERO_DESTRUCCION

UMBRAL_REDUNDANCIA = 0.82  # legacy — solo metadata informativa en logs; no decide clasificación

VEREDICTOS_INTEGRACION = frozenset({"FUSIONAR", "ANIDAR", "EVOLUCIONAR", "REEMPLAZAR"})
VEREDICTOS_DESCARTE = frozenset({"DESCARTAR", "REGRESION"})

PROMPT_BOZAL_AUDITOR = """
BOZAL DE SALIDA (OBLIGATORIO — PRIORIDAD MÁXIMA):
- TIENES PROHIBIDO imprimir tu cadena de pensamiento, tus instrucciones internas ni protocolos
  (p. ej. «Protocolo de Deduplicación», «Análisis de Contexto Operativo», «Memoria de Estado»,
  «Prueba de Contexto», «Paso 1», «Veredicto automático»).
- TIENES PROHIBIDO repetir secciones: cada encabezado ## aparece UNA sola vez.
- TIENES PROHIBIDO copiar al reporte el bloque MEMORIA DE ESTADO que recibes como contexto.
- Tu ÚNICA salida permitida es la estructura Markdown final acordada (🎯, Capas si aplica, 🟢, 🟡, 🔴).
- Sé ejecutivo: archivo tocado, regla nueva o fusión concreta, y punto. Sin prosa meta.
"""

PATRON_FUGA_PROMPT_AUDITOR = re.compile(
    r"(?im)^(\*\*)?(?:"
    r"ANÁLISIS DE CONTEXTO OPERATIVO|PROTOCOLO DE DEDUPLICACIÓN|PROTOCOLO DE DEDUPLICACIÓN DE ESTADO|"
    r"MEMORIA DE ESTADO|PROTOCOLO DE COORDENADAS|PASO \d+ —|PRUEBA DE CONTEXTO OPERATIVO|"
    r"VEREDICTO AUTOMÁTICO|VEREDICTO GAP_SYNC|Flujo de trabajo:|Reglas del Analista:"
    r")"
)

_ORDEN_SECCIONES_REPORTE = (
    ("zonas", re.compile(r"🎯|zonas afectadas", re.I)),
    ("capas", re.compile(r"capas sugeridas|constitución de capas", re.I)),
    ("verde", re.compile(r"🟢|nuevas reglas", re.I)),
    ("amarillo", re.compile(r"🟡|fusiones", re.I)),
    ("rojo", re.compile(r"🔴|contradicciones|descartes", re.I)),
)


def _contenido_sustantivo_seccion(seccion: str) -> str:
    t = re.sub(r"^#+\s.*", "", seccion, flags=re.M)
    t = re.sub(r"^>\s.*", "", t, flags=re.M)
    return t.strip()


def _seccion_es_plantilla_vacia(seccion: str) -> bool:
    return len(_contenido_sustantivo_seccion(seccion)) < 80


def _seccion_es_nada_util(seccion: str) -> bool:
    """True si la sección solo dice Ninguna / verificado / ruido vacío."""
    cuerpo = _contenido_sustantivo_seccion(seccion).lower().strip()
    if not cuerpo:
        return True
    if re.fullmatch(
        r"(ninguna|ninguno|n/a|na|sin cambios|verificado:?.*)?",
        cuerpo,
        flags=re.I | re.DOTALL,
    ):
        return True
    lineas = [ln.strip().lower() for ln in cuerpo.splitlines() if ln.strip()]
    if not lineas:
        return True
    vacio = {"ninguna", "ninguno", "n/a", "na", "sin", "cambios", "verificado"}
    return all(
        ln == "ninguna"
        or ln.startswith("ninguna —")
        or ln.startswith("verificado:")
        or all(p in vacio or len(p) < 3 for p in re.findall(r"\w+", ln))
        for ln in lineas
    )


REPORTE_SIN_CAMBIOS_COMPACTO = """## ✅ Sincronización Perfecta

Sin conflictos ni cambios pendientes en el manual. El Códice ya refleja lo procesado.

## 🎯 Zonas Afectadas
Ninguna

## 🟢 Nuevas Reglas
Ninguna

## 🟡 Fusiones/Complementos
Ninguna

## 🔴 Contradicciones/Descartes
Ninguna — Verificado: deduplicación contra manual y Chroma; sin novedad operativa."""


def _clasificar_seccion_reporte(encabezado: str) -> str | None:
    for clave, patron in _ORDEN_SECCIONES_REPORTE:
        if patron.search(encabezado):
            return clave
    return None


def sanitizar_reporte_auditor(reporte: str) -> str:
    """
    Elimina prompt leak y secciones duplicadas del reporte del Auditor.
    Conserva una sola copia de 🎯 / Capas / 🟢 / 🟡 / 🔴.
    """
    if not reporte or not reporte.strip():
        return reporte

    partes = re.split(r"(?=^## )", reporte.strip(), flags=re.M)
    secciones: dict[str, str] = {}

    for parte in partes:
        bloque = parte.strip()
        if not bloque or not bloque.startswith("##"):
            continue
        if PATRON_FUGA_PROMPT_AUDITOR.search(bloque):
            continue
        encabezado = bloque.split("\n", 1)[0]
        clave = _clasificar_seccion_reporte(encabezado)
        if clave is None:
            continue
        if clave == "capas" and _seccion_es_nada_util(bloque):
            continue
        if clave not in secciones:
            secciones[clave] = bloque

    if not secciones:
        return reporte.strip()

    ordenadas = [secciones[k] for k, _ in _ORDEN_SECCIONES_REPORTE if k in secciones]
    return "\n\n".join(ordenadas).strip()


def compilar_reporte_novedad_pura(evaluaciones: list[dict]) -> str:
    """Reporte mecánico cuando similitud < umbral: 🟢 reglas nuevas, sin fusiones fantasma."""
    novedades = [ev for ev in evaluaciones if ev.get("novedad_pura")]
    if not novedades:
        novedades = [ev for ev in evaluaciones if not ev.get("redundante") and not ev.get("gap_sync")]
    if not novedades:
        return ""

    from manual_zonas import fragmento_por_etiqueta

    zonas = sorted(
        {
            ev.get("archivo")
            or fragmento_por_etiqueta(ev.get("etiqueta", "#General"))
            for ev in novedades
        }
    )
    reglas = []
    for ev in novedades:
        preview = (ev.get("preview") or "").strip()
        destino = ev.get("archivo") or fragmento_por_etiqueta(
            ev.get("etiqueta", "#General")
        )
        capa = "Capa 2 Estrategia activa"
        reglas.append(
            f"- **{ev.get('etiqueta', '#General').lstrip('#')}** → `{destino}` · {capa}\n"
            f"  {preview[:220]}{'…' if len(preview) > 220 else ''}"
        )

    zonas_txt = "\n".join(
        f"- `{z}` — consolidar reglas nuevas (similitud bajo umbral {UMBRAL_REDUNDANCIA})"
        for z in zonas
    )
    reglas_txt = "\n".join(reglas)

    return f"""## 🎯 Zonas Afectadas
{zonas_txt}

## 🟢 Nuevas Reglas
{reglas_txt}

## 🟡 Fusiones/Complementos
Ninguna

## 🔴 Contradicciones/Descartes
Ninguna — Verificado: similitud zona/chroma por debajo de {UMBRAL_REDUNDANCIA}; no hay redundancia estricta."""


def compilar_reporte_sync_atomico_vip(evaluaciones: list[dict]) -> str:
    """Reporte cuando Pase VIP ya sincronizó la regla al manual — 🟢 Ninguna es correcto."""
    vips = [ev for ev in evaluaciones if ev.get("sync_atomico_vip")]
    if not vips:
        return ""

    zonas = sorted({ev["archivo"] for ev in vips})
    zonas_txt = "\n".join(
        f"- `{z}` — sincronización atómica VIP confirmada (manual coherente con Chroma)"
        for z in zonas
    )

    return f"""## ✅ Sincronización Perfecta

Pase VIP Track A — regla ya en manual físico y Chroma.

## 🎯 Zonas Afectadas
{zonas_txt}

## 🟢 Nuevas Reglas
Ninguna

## 🟡 Fusiones/Complementos
Ninguna

## 🔴 Contradicciones/Descartes
Ninguna — Verificado: sync atómico VIP; manual coherente con Chroma."""


def _motivo_redundancia(
    *,
    sim_zona: float,
    sim_chroma: float,
    archivo: str,
    preview_zona: str,
    indep: dict,
    ctx: dict | None = None,
    gap_sync: bool = False,
) -> str:
    ctx = ctx or {}
    if gap_sync:
        return (
            f"GAP_SYNC — Chroma={sim_chroma} (memoria vectorial) pero Zona={sim_zona} "
            f"(manual `{archivo}` desactualizado). Proponer 🟡 fusión, NO descartar."
        )
    if sim_zona < UMBRAL_REDUNDANCIA and sim_chroma < UMBRAL_REDUNDANCIA:
        if indep.get("moderada"):
            return (
                f"NOVEDAD argumentativa ({indep.get('razones') or 'señales de independencia'}) — "
                f"sim temática zona/chroma {sim_zona}/{sim_chroma} bajo umbral {UMBRAL_REDUNDANCIA}."
            )
        if ctx.get("aprobada"):
            return (
                f"CONTEXTO OPERATIVO ({ctx.get('intencion', '?')}): {ctx.get('razones') or 'matiz detectado'} — "
                f"sim temática {sim_zona}/{sim_chroma}; conservar (Regla 12)."
            )
        return (
            f"NOVEDAD — sim zona={sim_zona}, chroma={sim_chroma} "
            f"(bajo umbral {UMBRAL_REDUNDANCIA}); no duplicado en `{archivo}`."
        )
    if indep.get("moderada"):
        return (
            f"NOVEDAD argumentativa ({indep.get('razones') or 'señales de independencia'}) — "
            f"sim temática zona/chroma {sim_zona}/{sim_chroma} no implica descarte automático."
        )
    if ctx.get("aprobada"):
        return (
            f"CONTEXTO OPERATIVO ({ctx.get('intencion', '?')}): {ctx.get('razones') or 'matiz detectado'} — "
            f"sim temática {sim_zona}/{sim_chroma}; conservar (Regla 12), no descarte por texto."
        )
    return (
        f"Redundancia temática (sim zona={sim_zona}, chroma={sim_chroma} ≥ {UMBRAL_REDUNDANCIA}) — "
        f"ya cubierto en `{archivo}`: «{preview_zona[:80]}…»"
    )


def _max_similitud_en_fragmento(texto: str, contenido: str) -> float:
    from arquitecto_archivo import similitud_coseno

    if not contenido.strip():
        return 0.0

    bloques = [b.strip() for b in re.split(r"\n(?=#{1,4} )", contenido) if b.strip()]
    if not bloques:
        bloques = [contenido]
    if len(bloques) == 1 and len(contenido) > 800:
        bloques.extend(p.strip() for p in contenido.split("\n\n") if len(p.strip()) > 40)

    return max(similitud_coseno(texto, bloque) for bloque in bloques)


def _solapamiento_tematico_notificaciones(texto: str, seccion: str) -> bool:
    """Respaldo cuando el coseno falla pero el tema (reportes/Telegram) ya está documentado."""
    tl = texto.lower()
    sl = seccion.lower()
    claves = (
        "contador",
        "rastreador",
        "reporte",
        "telegram",
        "fill",
        "3600",
        "horas cerradas",
        "puente",
        "cronometro",
        "cronómetro",
    )
    hits_texto = sum(1 for k in claves if k in tl)
    hits_seccion = sum(1 for k in claves if k in sl)
    return hits_texto >= 3 and hits_seccion >= 4


def _resultado_arquitecto_por_indice(
    indice: int,
    resultados_arquitecto: list[dict] | None,
) -> dict | None:
    """Resuelve resultado de persistir_bloque (1-based índice alineado con ideas)."""
    if not resultados_arquitecto:
        return None
    idx = indice - 1
    if 0 <= idx < len(resultados_arquitecto):
        return resultados_arquitecto[idx]
    return None


def _clasificacion_desde_maestro(
    veredicto_maestro: dict | None,
    accion_arquitecto: str,
) -> dict[str, Any]:
    """
    Mapea veredicto del Bibliotecario Maestro a flags de auditoría.

    La acción efectiva del Arquitecto (`accion_arquitecto`) manda sobre el JSON
    original del Maestro (p. ej. coerción FUSIONAR → GUARDAR sin candidatos).
    """
    vm = veredicto_maestro or {}
    veredicto_json = str(vm.get("veredicto") or "").upper()
    accion = str(accion_arquitecto or veredicto_json or "GUARDAR").upper()
    if accion_arquitecto:
        veredicto_efectivo = accion
    else:
        veredicto_efectivo = veredicto_json or "GUARDAR"

    coercion_aplicada = bool(
        accion_arquitecto
        and veredicto_json
        and veredicto_json != accion
    )
    relacion = vm.get("relacion") or "sin_relacion"

    base: dict[str, Any] = {
        "veredicto_maestro": vm or None,
        "accion_arquitecto": accion_arquitecto or veredicto_efectivo,
        "veredicto_semantico": veredicto_efectivo,
        "veredicto_maestro_json": veredicto_json or None,
        "coercion_aplicada": coercion_aplicada,
        "novedad_pura": False,
        "redundante": False,
        "integracion_maestro": False,
        "descartar_maestro": False,
        "motivo_semantico": "",
    }

    if veredicto_efectivo == "GUARDAR":
        base["novedad_pura"] = True
        if coercion_aplicada:
            base["motivo_semantico"] = (
                f"Coerción Arquitecto — Maestro pidió {veredicto_json} sin candidatos; "
                f"ejecutado GUARDAR (relación={relacion})."
            )
        else:
            base["motivo_semantico"] = (
                f"Bibliotecario Maestro · GUARDAR — novedad semántica "
                f"(relación={relacion})."
            )
    elif veredicto_efectivo in VEREDICTOS_INTEGRACION:
        base["integracion_maestro"] = True
        base["motivo_semantico"] = (
            f"Bibliotecario Maestro · {veredicto_efectivo} — integración al Códice "
            f"(relación={relacion}); no es novedad pura ni redundancia estricta."
        )
    elif veredicto_efectivo in VEREDICTOS_DESCARTE:
        base["descartar_maestro"] = True
        base["motivo_semantico"] = (
            f"Bibliotecario Maestro · {veredicto_efectivo} — marcar 🔴 en reporte."
        )
    elif veredicto_efectivo == "CONFLICTO_TRIBUNAL":
        base["motivo_semantico"] = (
            "Bibliotecario Maestro · CONFLICTO_TRIBUNAL — pendiente resolución humana."
        )
    else:
        base["novedad_pura"] = True
        base["motivo_semantico"] = (
            f"Bibliotecario Maestro · {veredicto_efectivo or 'GUARDAR'} (default conservador)."
        )
    return base


def _sospecha_gap_sync_fisico(
    *,
    candidato_chroma: dict | None,
    seccion_vacia: bool,
    ya_absorbido: bool,
    sim_zona: float,
    hit_id: str | None,
    ids_chroma_lote: set[str] | None,
) -> bool:
    """Heurística mínima: ¿vale la pena invocar al Auditor Soberano por gap físico?"""
    if not candidato_chroma:
        return False
    if hit_id and ids_chroma_lote and hit_id in ids_chroma_lote:
        return False
    if seccion_vacia:
        return True
    sim_chroma = float(candidato_chroma.get("similitud") or 0.0)
    if ya_absorbido:
        return False
    if sim_chroma >= 0.35 and sim_zona + 0.12 < sim_chroma:
        return True
    return False


def evaluar_ideas_contra_manual(
    ideas: list[dict],
    *,
    ids_chroma_lote: set[str] | None = None,
    resultados_arquitecto: list[dict] | None = None,
) -> list[dict]:
    """Pre-análisis soberano: veredicto Maestro + gap físico (Auditor LLM)."""
    evaluaciones: list[dict] = []
    for indice, idea in enumerate(ideas, start=1):
        texto = (idea.get("texto") or "").strip()
        if not texto:
            continue

        etiqueta = idea.get("etiqueta", "#General")
        from monarca_pipeline import etiquetas_de_idea, fragmento_destino_autoritario

        etiquetas_idea = etiquetas_de_idea(idea)
        forzado = fragmento_destino_autoritario(idea)
        archivo_destino = fragmento_permitido(
            forzado or fragmento_por_etiqueta(etiquetas_idea[0]),
            verificar_contenido=False,
        )
        archivo_raw = (
            idea.get("fragmento_pasaporte")
            or idea.get("fragmento")
            or archivo_destino
        )
        archivo = fragmento_permitido(archivo_raw, verificar_contenido=False)

        contenido_zona = read_zona(archivo)
        seccion = extraer_seccion_por_etiqueta(contenido_zona, etiqueta)
        seccion_vacia = _seccion_es_plantilla_vacia(seccion)
        if seccion_vacia:
            sim_zona = 0.0
            preview_zona = f"plantilla vacía · {archivo}"
        else:
            sim_zona = _max_similitud_en_fragmento(texto, seccion)
            preview_zona = (
                seccion.strip().split("\n", 1)[0][:90] if seccion.strip() else archivo
            )

        sim_chroma = 0.0
        bloque_chroma = ""
        candidato_chroma: dict | None = None
        try:
            from arquitecto_archivo import buscar_candidatos_codice_top_k

            coincidencias = buscar_candidatos_codice_top_k(
                texto, etiquetas_idea, limite=1
            )
            if coincidencias:
                hit = coincidencias[0]
                candidato_chroma = hit
                hit_id = hit.get("id")
                if ids_chroma_lote and hit_id in ids_chroma_lote:
                    sim_chroma = 0.0
                    candidato_chroma = None
                else:
                    sim_chroma = hit["similitud"]
                bloque_chroma = hit.get("texto", "")[:90]
        except (RuntimeError, OSError, ValueError):
            pass

        ya_absorbido = contenido_ya_absorbido(contenido_zona, texto)
        pase_vip = bool(idea.get("pase_vip_track_a") or idea.get("regla_cerrada_autorizada"))

        resultado_arch = _resultado_arquitecto_por_indice(indice, resultados_arquitecto)
        veredicto_maestro = (resultado_arch or {}).get("veredicto_maestro")
        accion_arquitecto = (resultado_arch or {}).get("accion") or ""
        sem = _clasificacion_desde_maestro(veredicto_maestro, accion_arquitecto)

        cuarentena_real = idea.get("cuarentena_destructiva") is True
        reingesta_absorbida = ya_absorbido and not cuarentena_real
        sync_atomico_vip = pase_vip and ya_absorbido
        gap_sync = False
        veredicto_gap: dict[str, Any] | None = None
        motivo_cuarentena = ""

        novedad_pura = sem["novedad_pura"]
        redundante = sem["redundante"]
        integracion_maestro = sem["integracion_maestro"]
        descartar_maestro = sem["descartar_maestro"]
        coercion_aplicada = sem["coercion_aplicada"]
        consolidacion_lote = False
        motivo = sem["motivo_semantico"]

        if cuarentena_real:
            archivo = "00_inbox_huerfanos.md"
            redundante = False
            novedad_pura = False
            integracion_maestro = False
            descartar_maestro = False
            gap_sync = False
            motivo_cuarentena = (
                idea.get("motivo_pasaporte")
                or (idea.get("cero_destruccion") or {}).get("motivo")
                or "Cuarentena C3 — PASAPORTE_C3 del Analista."
            )
            motivo = (
                f"🔴 CUARENTENA Cero Destrucción — {motivo_cuarentena}. "
                f"{NOTA_CERO_DESTRUCCION} → solo `{archivo}`."
            )
        elif reingesta_absorbida:
            novedad_pura = False
            integracion_maestro = False
            gap_sync = False
            if sync_atomico_vip:
                redundante = False
                motivo = (
                    f"SINCRONIZACIÓN ATÓMICA EXITOSA — regla VIP ya integrada en `{archivo}` "
                    "(contenido absorbido). Manual coherente; 🟢 Ninguna es correcto."
                )
            else:
                redundante = True
                motivo = (
                    f"REINGESTA — contenido ya integrado en `{archivo}` "
                    "(idempotencia mecánica). 🟢 = 'Ninguna'; manual sin cambios."
                )
        elif _sospecha_gap_sync_fisico(
            candidato_chroma=candidato_chroma,
            seccion_vacia=seccion_vacia,
            ya_absorbido=ya_absorbido,
            sim_zona=sim_zona,
            hit_id=(candidato_chroma or {}).get("id"),
            ids_chroma_lote=ids_chroma_lote,
        ):
            from prompts.auditor_soberano import invocar_auditor_soberano

            veredicto_gap = invocar_auditor_soberano(
                texto,
                archivo_manual=archivo,
                excerpt_manual=seccion if not seccion_vacia else contenido_zona[:2000],
                candidato_chroma=candidato_chroma,
                veredicto_maestro=veredicto_maestro,
                accion_arquitecto=accion_arquitecto,
            )
            if veredicto_gap and veredicto_gap.get("gap_sync"):
                gap_sync = True
                novedad_pura = False
                redundante = False
                integracion_maestro = False
                motivo = (
                    veredicto_gap.get("motivo")
                    or f"GAP_SYNC — Chroma={sim_chroma}, manual `{archivo}` desactualizado."
                )
            elif veredicto_gap and veredicto_gap.get("clasificacion") == "reingesta":
                redundante = True
                novedad_pura = False
                motivo = veredicto_gap.get("motivo") or motivo
            elif not veredicto_gap:
                motivo = (
                    f"{motivo} · Auditor Soberano no respondió — sin GAP confirmado."
                )
        elif (
            integracion_maestro
            and ids_chroma_lote
            and resultado_arch
            and accion_arquitecto.upper() in VEREDICTOS_INTEGRACION
        ):
            consolidacion_lote = True
            motivo = (
                f"{motivo} · Lote actual — acción `{accion_arquitecto}` "
                f"ya aplicada en Códice."
            )

        evaluaciones.append(
            {
                "indice": indice,
                "etiqueta": etiqueta,
                "archivo": archivo,
                "archivo_destino": archivo_destino,
                "similitud_zona": round(sim_zona, 3),
                "similitud_chroma": round(sim_chroma, 3),
                "redundante": redundante,
                "gap_sync": gap_sync,
                "novedad_pura": novedad_pura,
                "integracion_maestro": integracion_maestro,
                "descartar_maestro": descartar_maestro,
                "coercion_aplicada": coercion_aplicada,
                "consolidacion_lote": consolidacion_lote,
                "reingesta_absorbida": reingesta_absorbida and not sync_atomico_vip,
                "sync_atomico_vip": sync_atomico_vip,
                "pase_vip_track_a": pase_vip,
                "cuarentena_destructiva": cuarentena_real,
                "motivo_cuarentena": (
                    motivo_cuarentena if cuarentena_real else ""
                ),
                "hint_destruccion_lexica": idea.get("hint_destruccion_lexica"),
                "veredicto_maestro": veredicto_maestro,
                "accion_arquitecto": accion_arquitecto,
                "veredicto_gap": veredicto_gap,
                "motivo": motivo,
                "preview": texto[:140].replace("\n", " "),
            }
        )
    return evaluaciones


def formatear_contexto_deduplicacion(evaluaciones: list[dict]) -> str:
    if not evaluaciones:
        return ""

    lineas = [
        "MEMORIA DE ESTADO (veredictos Bibliotecario Maestro + gaps físicos — respétala):",
    ]
    for ev in evaluaciones:
        if ev.get("cuarentena_destructiva"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🔴 CUARENTENA Cero Destrucción — {ev.get('motivo_cuarentena', '')}. "
                f"OBLIGATORIO: 🔴 → `00_inbox_huerfanos.md` (Capa 3). "
                f"PROHIBIDO 🟢 en Capa 1/2. {NOTA_CERO_DESTRUCCION}"
            )
        elif ev.get("descartar_maestro"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🔴 DESCARTE MAESTRO — {ev.get('motivo', 'Bibliotecario Maestro · DESCARTAR')}. "
                "OBLIGATORIO: 🔴 Contradicciones/Descartes con motivo; no proponer 🟢 nuevas."
            )
        elif ev.get("gap_sync"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🔵 GAP_SYNC — {ev.get('motivo', 'manual desactualizado')}. "
                "OBLIGATORIO: proponer 🟡 Fusión hacia ese fragmento."
            )
        elif ev.get("sync_atomico_vip"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🟢 SINCRONIZACIÓN ATÓMICA EXITOSA — {ev.get('motivo', 'VIP ya en manual')}. "
                "OBLIGATORIO: 🟢 Ninguna y 🟡 Ninguna (no proponer fusiones fantasma)."
            )
        elif ev.get("reingesta_absorbida"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🟡 REINGESTA — {ev.get('motivo', 'ya integrado')}. "
                "OBLIGATORIO: 🟢 Nuevas Reglas = 'Ninguna'. 🟡 = 'Ninguna'. "
                "Manual idempotente — no duplicar bloques ####."
            )
        elif ev.get("consolidacion_lote"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🔵 CONSOLIDACIÓN DE LOTE — {ev.get('motivo', 'auto-correlación post-sync')}. "
                "OBLIGATORIO: 🟢 Nuevas Reglas (contenido ya sincronizado); 🟡 = 'Ninguna'."
            )
        elif ev.get("integracion_maestro"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🟡 INTEGRACIÓN MAESTRO — {ev.get('motivo', 'FUSIONAR/ANIDAR/EVOLUCIONAR')}. "
                "OBLIGATORIO: 🟡 Fusiones/Complementos si aplica; 🟢 según narrativa del lote."
            )
        elif ev.get("novedad_pura"):
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🟢 NOVEDAD MAESTRO — {ev.get('motivo', 'GUARDAR semántico')}. "
                "OBLIGATORIO: 🟢 Nuevas Reglas con contenido; 🟡 = 'Ninguna' salvo gap."
            )
        elif ev["redundante"]:
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🟡 REINGESTA — {ev.get('motivo', 'ya integrado')}. "
                "OBLIGATORIO: 🟢 Nuevas Reglas = 'Ninguna'. 🟡 = 'Ninguna'."
            )
        else:
            lineas.append(
                f"- Idea {ev['indice']} · `{ev['archivo']}` · "
                f"🟢 — {ev.get('motivo', 'veredicto Maestro')}."
            )

    if any(ev.get("gap_sync") for ev in evaluaciones):
        lineas.append(
            "\nVEREDICTO GAP_SYNC: Chroma tiene la info; el manual físico NO. "
            "Debes listar zonas en 🎯 y acciones concretas en 🟡 Fusiones."
        )
    elif any(ev.get("integracion_maestro") for ev in evaluaciones):
        lineas.append(
            "\nVEREDICTO INTEGRACIÓN: Bibliotecario Maestro fusionó/anidó en Códice. "
            "Prioriza 🟡 Fusiones/complementos al manual; no dupliques 🟢."
        )
    elif any(ev.get("novedad_pura") for ev in evaluaciones):
        lineas.append(
            "\nVEREDICTO NOVEDAD MAESTRO: 🟢 Nuevas Reglas obligatorias donde aplique; "
            "🟡 Fusiones = 'Ninguna' salvo GAP_SYNC. NO copies esta MEMORIA al reporte."
        )
    return "\n".join(lineas)


def filtrar_zonas_por_novedad(
    zonas: list[str],
    evaluaciones: list[dict],
) -> list[str]:
    """Quita zonas donde todas las ideas evaluadas ya están documentadas."""
    if not evaluaciones:
        return zonas

    archivos_con_novedad = {
        ev["archivo"]
        for ev in evaluaciones
        if not ev["redundante"]
        or ev.get("gap_sync")
        or ev.get("novedad_pura")
        or ev.get("integracion_maestro")
        or ev.get("sync_atomico_vip")
    }
    archivos_con_novedad = {
        fragmento_permitido(a, verificar_contenido=True) for a in archivos_con_novedad
    }
    if not archivos_con_novedad:
        return []

    return [z for z in zonas if fragmento_permitido(z) in archivos_con_novedad]


def reporte_carece_de_cambios(
    reporte: str,
    evaluaciones: list[dict] | None = None,
) -> bool:
    """True cuando no hay nada que fusionar."""
    if evaluaciones:
        if any(ev.get("sync_atomico_vip") for ev in evaluaciones):
            return all(ev.get("sync_atomico_vip") for ev in evaluaciones)
        if any(ev.get("gap_sync") for ev in evaluaciones):
            return False
        if any(ev.get("integracion_maestro") for ev in evaluaciones):
            return False
        if any(not ev["redundante"] for ev in evaluaciones):
            return False
        if all(ev["redundante"] for ev in evaluaciones):
            return True

    reporte_lower = reporte.lower()
    if any(
        m in reporte_lower
        for m in (
            "información redundante - descartada",
            "informacion redundante - descartada",
            "información ya existente",
            "informacion ya existente",
        )
    ):
        if "🟢" in reporte and "🟡" in reporte:
            verde = reporte.split("## 🟢", 1)[-1].split("##", 1)[0].lower()
            amarillo = reporte.split("## 🟡", 1)[-1].split("##", 1)[0].lower()
            if "ninguna" in verde and "ninguna" in amarillo:
                return True

    if evaluaciones:
        return False

    zonas = reporte.split("## 🎯", 1)
    if len(zonas) > 1:
        bloque_zonas = zonas[1].split("##", 1)[0].lower()
        if "ninguna" in bloque_zonas and ".md" not in bloque_zonas:
            return True

    return False


def compactar_reporte_auditor(
    reporte: str,
    evaluaciones: list[dict] | None = None,
    *,
    sin_cambios: bool = False,
) -> str:
    """
    Reporte ejecutivo compacto cuando no hay acción pendiente.
    Elimina secciones vacías (p. ej. Capas sugeridas = Ninguna).
    """
    if sin_cambios:
        if evaluaciones and any(ev.get("sync_atomico_vip") for ev in evaluaciones):
            return sanitizar_reporte_auditor(
                compilar_reporte_sync_atomico_vip(evaluaciones)
            )
        return REPORTE_SIN_CAMBIOS_COMPACTO
    return sanitizar_reporte_auditor(reporte)
