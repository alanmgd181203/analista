"""
Puente Cero Fricción — genera `diagnostico_cursor.md` tras cada corrida.

- Buzón: caja negra completa del Analista (éxito, conflicto o error) para Cursor/Gemini.
- Vista Monarca: resumen humano opcional en panel.
"""

from __future__ import annotations

import json
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DIAGNOSTICO_PATH = ROOT / "diagnostico_cursor.md"
LOGS_CAJA_NEGRA_DIR = ROOT / "logs_caja_negra"
_MAX_TELEMETRIA_CHARS = 150

_INSTRUCCION_CORRIDA = """# INSTRUCCIÓN PARA CURSOR / GEMINI — CAJA NEGRA DE CORRIDA

Eres el revisor externo del pipeline **Monarca (Shadow Army)**.

El Analista **no interpretó** este volcado: solo registró traza, triage, cola, sync y estado.
**Tú** analizas si el texto crudo fue bien destilado, clasificado, enrutado y persistido.

Responde con:
1. **Calidad del procesamiento** — ¿el crudo quedó bien organizado? ¿pérdida de información?
2. **Cuellos de botella / falsos positivos** — triage, colisiones, auditoría, Chroma.
3. **Optimizaciones concretas** — archivos y cambios sugeridos (sin reescribir el manual del Monarca).

**Artefactos:** dos archivos por lote en `logs_caja_negra/`:
- `*_01_resumen_general.md` — inteligencia del proceso (sin crudo)
- `*_02_volcado_crudo.txt` — entrada, JSON y trazas

Este índice (`diagnostico_cursor.md`) no incluye JSON crudo.

Archivos clave: `tuberia_paralela.py`, `triage_consenso.py`, `detector_conflictos.py`,
`arquitecto_archivo.py`, `panel_sombras.py`.

---
"""

_INSTRUCCION_INCIDENTE = """# INSTRUCCIÓN PARA CURSOR / GEMINI — INCIDENTE TÉCNICO

Pipeline Monarca detenido por excepción o fallo duro.

Además del análisis de corrida, determina **causa raíz → archivo → patch** exacto.

Archivos clave: `panel_sombras.py`, `tuberia_paralela.py`, `triage_consenso.py`.

---
"""

_INSTRUCCION_CONFLICTO = """# INSTRUCCIÓN PARA CURSOR / GEMINI — CONFLICTO TRIBUNAL

Dos reglas chocaron. Revisa si el choque es **legítimo** o **falso positivo** del detector.

Indica: ¿Derogar A / Descartar B es correcto? ¿Hay que ajustar `detector_conflictos.py`?

---
"""


def _instruccion_para_tipo(tipo: str) -> str:
    if tipo == "error_pipeline":
        return _INSTRUCCION_INCIDENTE
    if tipo.startswith("conflicto"):
        return _INSTRUCCION_CONFLICTO
    return _INSTRUCCION_CORRIDA


def _timestamp_corrida_base(tipo: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    return f"{ts}_{tipo}"


def nuevo_base_caja_negra_rafaga(tipo: str = "corrida_completa") -> str:
    """Prefijo compartido del lote (ráfaga o corrida única)."""
    return _timestamp_corrida_base(tipo)


def _resolver_enrut_unidad(
    state: dict[str, Any] | None,
    meta: dict[str, Any],
) -> dict[str, Any]:
    """Enrutamiento ejecutado de la unidad aislada (no traza global)."""
    ejecutado = dict((state or {}).get("cola_enrutamiento_ejecutado") or {})
    if ejecutado:
        return ejecutado
    enrut = dict(meta.get("enrutamiento_v5") or {})
    if enrut:
        return enrut
    try:
        from triage_consenso import calcular_enrutamiento_v5

        return calcular_enrutamiento_v5(meta) or {}
    except Exception:
        return {}


def _asegurar_dir_caja_negra() -> Path:
    try:
        LOGS_CAJA_NEGRA_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise OSError(f"No se pudo crear {LOGS_CAJA_NEGRA_DIR}") from exc
    return LOGS_CAJA_NEGRA_DIR


def _meta_pre_digestor_efectiva(state: dict[str, Any] | None) -> dict[str, Any]:
    """Meta post-pipeline (voces saneadas) si existe; si no, la del contexto de cola."""
    if not state:
        return {}
    for idea in reversed(state.get("ideas_etiquetadas") or []):
        meta = idea.get("meta_pre_digestor")
        if isinstance(meta, dict) and (meta.get("voces") or meta.get("guard_voces_fase2")):
            return dict(meta)
    ctx = dict(state.get("cola_contexto") or {})
    meta = ctx.get("meta_pre_digestor")
    return dict(meta) if isinstance(meta, dict) else {}


def _entrada_desde_voces_meta(meta: dict[str, Any]) -> str:
    """Entrada Fase 2 alineada con voces post-VOZ-GUARD (solo bloque Monarca)."""
    voces = dict(meta.get("voces") or {})
    arq = str(voces.get("texto_arquitecto") or "").strip()
    if not arq:
        return ""
    return f"**Monarca:** {arq}"


def _fase2_voz_monarca_activo() -> bool:
    import os

    return os.environ.get("MONARCA_FASE2_VOZ_MONARCA", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def resolver_entrada_volcado(
    state: dict[str, Any] | None,
    buzon: dict[str, Any] | None = None,
) -> str:
    """Texto de entrada para volcado — prioriza voces saneadas tras pipeline Fase 2."""
    buzon = buzon or {}
    if state:
        if _fase2_voz_monarca_activo():
            meta = _meta_pre_digestor_efectiva(state)
            desde_voces = _entrada_desde_voces_meta(meta)
            if desde_voces:
                return desde_voces
            lic = str(state.get("entrada_licuadora") or "").strip()
            if lic:
                return lic
        ctx = dict(state.get("cola_contexto") or {})
        unidad = str(ctx.get("texto_crudo_unidad") or "").strip()
        if unidad and not _fase2_voz_monarca_activo():
            return unidad
        from dashboard_ejecutivo import resolver_entrada_cruda

        crudo = resolver_entrada_cruda(state)
        if crudo:
            return crudo
    return str(buzon.get("entrada_procesada") or buzon.get("entrada_cruda") or "")


def _resolver_entrada_completa(
    state: dict[str, Any] | None,
    buzon: dict[str, Any],
) -> str:
    """Nivel 1 — texto original íntegro de la unidad/corrida."""
    return resolver_entrada_volcado(state, buzon)


def _truncar_telemetria(val: Any) -> Any:
    if isinstance(val, str):
        s = val.strip()
        if len(s) <= _MAX_TELEMETRIA_CHARS:
            return s
        return s[: _MAX_TELEMETRIA_CHARS - 1] + "…"
    if isinstance(val, dict):
        return {str(k): _truncar_telemetria(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_truncar_telemetria(x) for x in val]
    return val


def _contar_bloques_guillotina(texto: str) -> int:
    if not (texto or "").strip():
        return 0
    try:
        from monarca_pipeline import partir_modulos_conversacion

        partes = partir_modulos_conversacion(texto)
        return len(partes) if partes else 1
    except Exception:
        return 1


def _perfil_s2_flags(meta: dict[str, Any]) -> dict[str, bool]:
    perfil = dict(meta.get("perfil_intencion") or {})
    verdes = set(meta.get("intenciones_verdes") or [])

    def _es_verde(clave: str) -> bool:
        v = str(perfil.get(clave) or "").strip().lower()
        return v == "verde" or clave in verdes

    return {
        "idea_verde": _es_verde("idea"),
        "pregunta_verde": _es_verde("pregunta"),
        "respuesta_amarillo": str(perfil.get("respuesta") or "").strip().lower() == "amarillo",
        "requiere_revision_s2": bool(meta.get("requiere_revision_s2")),
    }


def _estimar_s1_linea_corte(meta: dict[str, Any]) -> int | None:
    voces = dict(meta.get("voces") or {})
    arq = str(voces.get("texto_arquitecto") or "").strip()
    if not arq:
        return None
    return max(1, len([ln for ln in arq.split("\n") if ln.strip()]))


def _inferir_track_final(
    enrut: dict[str, Any],
    *,
    state: dict[str, Any] | None = None,
) -> str:
    """Track final: prioriza ejecución real (ideas) sobre destino_preferente V5."""
    ideas = list((state or {}).get("ideas_etiquetadas") or [])
    if any(i.get("modo_brainstorm") for i in ideas):
        return "Track B (Compostera)"
    if any(i.get("modo_conflicto") for i in ideas):
        return "Track (conflicto / tribunal)"

    dest = str(enrut.get("destino_preferente") or "neutral")
    if dest == "codice":
        return "Track A (Códice)"
    if dest == "compostera":
        return "Track B (Compostera)"
    if enrut.get("maletin_efimero") or dest == "neutral":
        return "Track (neutral / exploración)"
    return f"Track ({dest})"


def _construir_bloques_telemetria(
    state: dict[str, Any] | None,
    buzon: dict[str, Any],
    entrada: str,
) -> list[dict[str, Any]]:
    meta = _meta_pre_digestor_efectiva(state)
    enrut = _resolver_enrut_unidad(state, meta)
    ctx = dict((state or {}).get("cola_contexto") or {})

    flags = _perfil_s2_flags(meta)
    voces = dict(meta.get("voces") or {})
    tie_tactico = bool(enrut.get("tie_breaker_tactico")) or (
        "peso táctico" in str(enrut.get("motivo") or "").lower()
    ) or (
        flags["idea_verde"]
        and flags["pregunta_verde"]
        and enrut.get("intencion_dominante") == "idea"
    )

    indice = int(ctx.get("indice") or 1)
    total = int(ctx.get("total") or 1)
    track = _inferir_track_final(enrut, state=state)
    dominante_final = str(
        enrut.get("intencion_dominante")
        or meta.get("intencion_dominante")
        or ""
    )

    bloque = {
        "indice": indice,
        "total_unidad": total,
        "s1_linea_corte": _estimar_s1_linea_corte(meta),
        "s2_idea_verde": flags["idea_verde"],
        "s2_pregunta_verde": flags["pregunta_verde"],
        "s2_respuesta_amarillo": flags["respuesta_amarillo"],
        "tie_breaker_tactico": tie_tactico,
        "intencion_dominante": _truncar_telemetria(dominante_final or "?"),
        "destino_preferente": _truncar_telemetria(str(enrut.get("destino_preferente") or "")),
        "track_final": track,
        "texto_monarca": _truncar_telemetria(str(voces.get("texto_arquitecto") or "")),
        "texto_ia": _truncar_telemetria(str(voces.get("texto_ia") or "")),
        "motivo_enrutamiento": _truncar_telemetria(str(enrut.get("motivo") or "")),
    }
    return [bloque] if meta or entrada.strip() else []


def _construir_telemetria_logica(
    state: dict[str, Any] | None,
    buzon: dict[str, Any],
    *,
    tipo: str,
    entrada: str,
) -> dict[str, Any]:
    bloques = _construir_bloques_telemetria(state, buzon, entrada)
    ctx = dict((state or {}).get("cola_contexto") or {})
    texto_unidad = entrada.strip()
    if state:
        unidad = str(ctx.get("texto_crudo_unidad") or "").strip()
        if unidad:
            texto_unidad = unidad

    payload: dict[str, Any] = {
        "timestamp_utc": buzon.get("timestamp_utc")
        or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "tipo_corrida": tipo,
        "guillotina": {
            "bloques_detectados_unidad": _contar_bloques_guillotina(texto_unidad),
            "bloques_unidad_actual": len(bloques) or 1,
            "unidad_indice": int(ctx.get("indice") or 0),
            "unidad_total": int(ctx.get("total") or 0),
        },
        "bloques": bloques,
        "metricas_rafaga": {
            "unidades_procesadas": int(
                ((state or {}).get("cola") or {}).get("completadas")
                or ctx.get("indice")
                or 0
            ),
            "sandbox_compostera": int((state or {}).get("cola_sandbox_compostera") or 0),
            "escritas_codice": int((state or {}).get("cola_escritas_codice") or 0),
            "semillas_guardar": int((state or {}).get("cola_semillas_guardar") or 0),
            "consolidaciones_anidar": int(
                (state or {}).get("cola_consolidaciones_anidar") or 0
            ),
            "fusiones_v2": int((state or {}).get("cola_fusiones_v2") or 0),
        },
        "pipeline_fase": buzon.get("pipeline_fase_al_incidente"),
        "pipeline_paso": _truncar_telemetria(str(buzon.get("pipeline_paso_al_incidente") or "")),
    }
    return _truncar_telemetria(payload)


def _construir_seccion_reporte_unidad(
    state: dict[str, Any] | None,
    buzon: dict[str, Any],
    *,
    tipo: str,
    entrada: str,
) -> str:
    """Bloque Nivel 3 por unidad (para append en ráfaga)."""
    telem = _construir_telemetria_logica(state, buzon, tipo=tipo, entrada=entrada)
    guill = telem.get("guillotina") or {}
    bloques = list(telem.get("bloques") or [])
    ctx = dict((state or {}).get("cola_contexto") or {})
    indice = int(ctx.get("indice") or guill.get("unidad_indice") or 1)
    total = int(ctx.get("total") or guill.get("unidad_total") or 1)

    lineas = [
        f"## Unidad {indice}/{total}",
        "",
        f"- **UTC:** {telem.get('timestamp_utc')}",
        f"- **Guillotina (unidad):** {guill.get('bloques_detectados_unidad', guill.get('bloques_detectados_pegado', 0))} bloque(s)",
        "",
        "### Veredicto S2",
        "",
    ]

    if not bloques:
        lineas.append("_Sin metadatos de aduana._")
    else:
        for b in bloques:
            flags = []
            if b.get("s2_idea_verde"):
                flags.append("Idea=Verde")
            if b.get("s2_pregunta_verde"):
                flags.append("Pregunta=Verde")
            if b.get("s2_respuesta_amarillo"):
                flags.append("Respuesta=Amarillo")
            tie = " · **tie-breaker táctico: Sí**" if b.get("tie_breaker_tactico") else ""
            lineas.append(
                f"- S2: {', '.join(flags) or 'sin semáforo'} · "
                f"dominante `{b.get('intencion_dominante', '?')}` · "
                f"S1 línea ~{b.get('s1_linea_corte', '?')}{tie}"
            )
            if b.get("motivo_enrutamiento"):
                lineas.append(f"- Motivo: {b.get('motivo_enrutamiento')}")
            if b.get("destino_preferente"):
                lineas.append(f"- Destino V5: `{b.get('destino_preferente')}`")

    lineas.extend(["", "### Track final", ""])
    if bloques:
        for b in bloques:
            lineas.append(f"- → **{b.get('track_final', 'desconocido')}**")
    else:
        lineas.append("- Sin bloques etiquetados.")

    return "\n".join(lineas)


def _construir_cabecera_resumen_lote(tipo: str, base: str) -> str:
    return "\n".join(
        [
            f"# Resumen general — {tipo}",
            "",
            f"- **Prefijo lote:** `{base}`",
            f"- **Inicio (UTC):** {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
            "",
            "Inteligencia del proceso (sin texto crudo):",
            "",
        ]
    )


def _construir_volcado_crudo_unidad(
    state: dict[str, Any] | None,
    buzon: dict[str, Any],
    *,
    tipo: str,
    entrada: str,
    telemetria: dict[str, Any],
    error_trace: str = "",
) -> str:
    ctx = dict((state or {}).get("cola_contexto") or {})
    indice = int(ctx.get("indice") or 1)
    total = int(ctx.get("total") or 1)
    traza = list(buzon.get("traza_licuadora") or buzon.get("licuadora_log") or [])
    buzon_volcado = {
        k: v
        for k, v in buzon.items()
        if k not in ("licuadora_log", "traza_licuadora", "veredicto_log")
    }
    partes = [
        f"===== UNIDAD {indice}/{total} · {telemetria.get('timestamp_utc')} =====",
        "",
        "----- ENTRADA CRUDA -----",
        entrada,
        "",
        "----- TELEMETRÍA JSON -----",
        json.dumps(telemetria, ensure_ascii=False, indent=2),
        "",
        "----- BUZÓN TÉCNICO (JSON, sin traza duplicada) -----",
        json.dumps(buzon_volcado, ensure_ascii=False, indent=2),
    ]
    if traza:
        partes.extend(["", "----- TRAZA LICUADORA -----", *traza[-40:]])
    if (error_trace or "").strip():
        partes.extend(["", "----- ERROR TRACE -----", error_trace.strip()])
    partes.append("")
    return "\n".join(partes)


def _construir_pie_resumen_lote(state: dict[str, Any] | None) -> str:
    st = state or {}
    metricas = {
        "sandbox_compostera": int(st.get("cola_sandbox_compostera") or 0),
        "escritas_codice": int(st.get("cola_escritas_codice") or 0),
        "semillas_guardar": int(st.get("cola_semillas_guardar") or 0),
        "consolidaciones_anidar": int(st.get("cola_consolidaciones_anidar") or 0),
        "fusiones_v2": int(st.get("cola_fusiones_v2") or 0),
    }
    procesadas = 0
    try:
        from cola_ingesta import resumen_cola

        procesadas = int(resumen_cola().get("completadas") or 0)
    except Exception:
        procesadas = metricas["sandbox_compostera"] + metricas["escritas_codice"]
    return "\n".join(
        [
            "",
            "---",
            "",
            "## Cierre del lote",
            "",
            f"- Unidades procesadas: **{procesadas}**",
            f"- Escrituras físicas Sandbox/Compostera: **{metricas['sandbox_compostera']}**",
            f"  - Semillas GUARDAR: **{metricas['semillas_guardar']}**",
            f"  - Consolidaciones ANIDAR: **{metricas['consolidaciones_anidar']}**",
            f"  - Fusiones FUSIONAR_V2: **{metricas['fusiones_v2']}**",
            f"- Escrituras físicas Códice: **{metricas['escritas_codice']}**",
            "",
        ]
    )


def finalizar_reporte_rafaga_caja_negra(
    state: dict[str, Any] | None,
    *,
    base: str | None = None,
) -> Path | None:
    """Append pie de lote al resumen general al terminar la ráfaga."""
    base_lote = (base or str((state or {}).get("caja_negra_rafaga_base") or "")).strip()
    if not base_lote:
        return None
    dest = _asegurar_dir_caja_negra()
    path = dest / f"{base_lote}_01_resumen_general.md"
    if not path.is_file():
        return None
    pie = _construir_pie_resumen_lote(state)
    try:
        contenido = path.read_text(encoding="utf-8")
        if "## Cierre del lote" not in contenido:
            path.write_text(contenido.rstrip() + pie, encoding="utf-8")
    except OSError:
        return None
    return path


def _construir_veredicto_indice(
    state: dict[str, Any] | None,
    ctx: dict[str, Any],
    tipo: str,
) -> str:
    pref = str(ctx.get("modulos_caja_negra") or "").strip().replace("\\", "/")
    if pref.startswith("logs_caja_negra/"):
        pref = pref.split("logs_caja_negra/", 1)[-1]
    lineas = [
        "## Cómo auditar con un LLM externo\n",
        "",
        "Copia **estos dos archivos** del lote (PowerShell / bash):\n",
        "",
    ]
    if pref:
        lineas.extend(
            [
                f"```powershell\n",
                f"Get-Content logs_caja_negra\\{pref}_01_resumen_general.md\n",
                f"Get-Content logs_caja_negra\\{pref}_02_volcado_crudo.txt\n",
                "```\n",
                "",
                f"- **Resumen (sin crudo):** `logs_caja_negra/{pref}_01_resumen_general.md`\n",
                f"- **Volcado técnico:** `logs_caja_negra/{pref}_02_volcado_crudo.txt`\n",
            ]
        )
    else:
        lineas.append("- Artefactos en `logs_caja_negra/` tras la próxima persistencia.\n")
    if state:
        sandbox = int(state.get("cola_sandbox_compostera") or 0)
        codice = int(state.get("cola_escritas_codice") or 0)
        guardar = int(state.get("cola_semillas_guardar") or 0)
        anidar = int(state.get("cola_consolidaciones_anidar") or 0)
        fusion = int(state.get("cola_fusiones_v2") or 0)
        lineas.append(
            f"- **Escrituras físicas del lote:** Sandbox={sandbox} "
            f"(GUARDAR={guardar}, ANIDAR={anidar}, FUSIONAR_V2={fusion}) · "
            f"Códice={codice}\n"
        )
    lineas.append(f"- **Tipo corrida:** `{tipo}`\n")
    return "".join(lineas)


def escribir_modulos_caja_negra(
    state: dict[str, Any] | None,
    buzon: dict[str, Any],
    *,
    tipo: str,
    error_trace: str = "",
) -> Path:
    """
    Dos artefactos por lote en logs_caja_negra/:
    - {base}_01_resumen_general.md — inteligencia acumulada (sin crudo)
    - {base}_02_volcado_crudo.txt — entrada, JSON y trazas
    """
    dest = _asegurar_dir_caja_negra()
    entrada = _resolver_entrada_completa(state, buzon)
    base_lote = str((state or {}).get("caja_negra_rafaga_base") or "").strip()
    if not base_lote:
        base_lote = str((state or {}).get("caja_negra_ultimo_base") or "").strip()
    if not base_lote:
        base_lote = _timestamp_corrida_base(tipo)

    ctx_unidad = (state or {}).get("cola_contexto") or {}
    clave_unidad = ""
    if ctx_unidad.get("indice") is not None:
        clave_unidad = f"{ctx_unidad.get('indice')}/{ctx_unidad.get('total')}"
    if clave_unidad and clave_unidad == str(
        (state or {}).get("caja_negra_ultima_unidad_volcada") or ""
    ):
        return dest / base_lote

    if state is not None:
        state["caja_negra_ultimo_base"] = base_lote
        if clave_unidad:
            state["caja_negra_ultima_unidad_volcada"] = clave_unidad

    tipo_efectivo = str((state or {}).get("modo_corrida") or tipo)
    telemetria = _construir_telemetria_logica(
        state, buzon, tipo=tipo_efectivo, entrada=entrada
    )
    if (error_trace or "").strip():
        telemetria["error_trace"] = error_trace.strip()

    path_resumen = dest / f"{base_lote}_01_resumen_general.md"
    path_crudo = dest / f"{base_lote}_02_volcado_crudo.txt"
    seccion = _construir_seccion_reporte_unidad(
        state, buzon, tipo=tipo_efectivo, entrada=entrada
    )
    volcado = _construir_volcado_crudo_unidad(
        state,
        buzon,
        tipo=tipo,
        entrada=entrada,
        telemetria=telemetria,
        error_trace=error_trace,
    )

    if not path_resumen.is_file():
        path_resumen.write_text(
            _construir_cabecera_resumen_lote(tipo, base_lote) + "\n\n" + seccion,
            encoding="utf-8",
        )
    else:
        with path_resumen.open("a", encoding="utf-8") as fh:
            fh.write("\n\n---\n\n")
            fh.write(seccion)

    with path_crudo.open("a", encoding="utf-8") as fh:
        if path_crudo.stat().st_size > 0:
            fh.write("\n")
        fh.write(volcado)

    return dest / base_lote


def generar_payload_cursor(
    estado_json: str | dict[str, Any],
    error_trace: str = "",
    contexto: dict[str, Any] | None = None,
    *,
    traza: list[str] | None = None,
    state: dict[str, Any] | None = None,
) -> Path:
    """
    Sobrescribe `diagnostico_cursor.md` en la raíz del proyecto.
    Índice ligero: metadatos, veredicto y punteros a `logs_caja_negra/`.
    """
    ctx = dict(contexto or {})
    tipo = ctx.get("tipo") or "corrida_completa"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    if isinstance(estado_json, dict):
        try:
            mod_base = escribir_modulos_caja_negra(
                state,
                estado_json,
                tipo=tipo,
                error_trace=error_trace,
            )
            ctx["modulos_caja_negra"] = mod_base.name
        except OSError:
            pass

    lineas = [
        _instruccion_para_tipo(tipo),
        "## METADATOS\n",
        f"- **Tipo:** `{tipo}`\n",
        f"- **Generado:** {ts}\n",
    ]
    pref = str(ctx.get("modulos_caja_negra") or "").strip()
    if pref:
        lineas.append(
            f"- **Resumen (IA):** `logs_caja_negra/{pref}_01_resumen_general.md`\n"
        )
        lineas.append(
            f"- **Volcado crudo:** `logs_caja_negra/{pref}_02_volcado_crudo.txt`\n"
        )
    else:
        lineas.append("- **Artefactos:** carpeta `logs_caja_negra/`.\n")
    if ctx.get("fase_pipeline"):
        lineas.append(f"- **Fase pipeline:** {ctx['fase_pipeline']}\n")
    if ctx.get("archivo_sugerido"):
        lineas.append(f"- **Revisar primero:** `{ctx['archivo_sugerido']}`\n")
    if ctx.get("ticket_archivo"):
        lineas.append(f"- **Ticket Tribunal:** `{ctx['ticket_archivo']}`\n")

    lineas.append("\n---\n\n")
    lineas.append(_construir_veredicto_indice(state, ctx, tipo))

    if (error_trace or "").strip():
        lineas.append("\n---\n\n## STACKTRACE / EXCEPCIÓN\n\n```\n")
        lineas.append(error_trace.strip())
        lineas.append("\n```\n")

    lineas.append(
        "\n---\n\n"
        "**Uso:** copia este índice + los dos archivos del lote a Gemini/Cursor.\n"
    )

    DIAGNOSTICO_PATH.write_text("".join(lineas), encoding="utf-8")
    return DIAGNOSTICO_PATH


def inferir_tipo_corrida(state: dict[str, Any] | None) -> str:
    """Clasifica la corrida recién terminada para metadatos del buzón."""
    if not state:
        return "corrida_completa"
    if (state.get("pipeline_aborto_motivo") or "").strip():
        return "corrida_abortada"
    if (state.get("ultimo_error_trace") or "").strip():
        return "error_pipeline"
    ideas = state.get("ideas_etiquetadas") or []
    if any(i.get("modo_conflicto") for i in ideas):
        return "conflicto_tribunal"
    from dashboard_ejecutivo import construir_resumen_monarca

    modo = construir_resumen_monarca(state).get("modo", "")
    if modo == "conflicto":
        return "conflicto_tribunal"
    if modo == "sandbox":
        return "corrida_exploracion"
    if modo == "auditoria":
        return "corrida_auditoria"
    if modo == "exito":
        return "corrida_ok"
    if modo == "error":
        return "error_pipeline"
    return "corrida_completa"


def escribir_buzon_corrida(
    state: dict[str, Any],
    *,
    tipo: str | None = None,
    error_trace: str = "",
) -> Path:
    """Escribe la caja negra completa de la corrida (éxito, conflicto o error)."""
    tipo_final = tipo or inferir_tipo_corrida(state)
    return generar_desde_panel(state, error_trace=error_trace, tipo=tipo_final)


def generar_desde_panel(
    state: dict[str, Any],
    *,
    error_trace: str = "",
    tipo: str = "corrida_completa",
) -> Path:
    """Buzón completo desde estado Streamlit."""
    from dashboard_ejecutivo import construir_buzon_analista

    buzon = construir_buzon_analista(state, evento=tipo.upper(), tipo_corrida=tipo)
    ticket = {}
    for idea in state.get("ideas_etiquetadas") or []:
        if idea.get("ticket"):
            ticket = idea["ticket"]
            break

    ctx = {
        "tipo": tipo,
        "archivo_sugerido": _archivo_sugerido(tipo, buzon),
        "ticket_archivo": ticket.get("archivo"),
        "fase_pipeline": state.get("pipeline_fase"),
    }
    traza = list(state.get("licuadora_log") or [])
    return generar_payload_cursor(
        buzon,
        error_trace=error_trace,
        contexto=ctx,
        traza=traza,
        state=state,
    )


def generar_desde_conflicto_tuberia(
    *,
    texto: str,
    triage: dict[str, Any],
    colision: dict[str, Any],
    ticket: dict[str, Any],
    traza: list[str] | None = None,
) -> Path:
    """Headless: conflicto detectado en tuberia_paralela."""
    from dashboard_ejecutivo import construir_buzon_analista

    buzon = construir_buzon_analista(
        None,
        evento="CONFLICTO_DETECTADO",
        extra={
            "texto_evaluado": texto,
            "triage_completo": triage,
            "colision": colision,
            "ticket": {
                k: ticket.get(k)
                for k in ("id", "archivo", "etiqueta", "motivo", "opcion_a", "opcion_b")
            },
        },
    )
    return generar_payload_cursor(
        buzon,
        contexto={
            "tipo": "conflicto_tribunal",
            "archivo_sugerido": "detector_conflictos.py",
            "ticket_archivo": ticket.get("archivo"),
        },
        traza=traza,
        state=None,
    )


def generar_desde_excepcion(
    exc: BaseException,
    *,
    contexto_extra: dict[str, Any] | None = None,
    state: dict[str, Any] | None = None,
) -> Path:
    """Pipeline falló con excepción Python — volcado completo para Cursor."""
    from dashboard_ejecutivo import construir_buzon_analista

    trace = traceback.format_exc()
    extra = dict(contexto_extra or {})
    extra["excepcion"] = f"{type(exc).__name__}: {exc}"
    buzon = construir_buzon_analista(
        state,
        evento="ERROR_PIPELINE",
        extra=extra,
    )
    ctx = {
        "tipo": "error_pipeline",
        "archivo_sugerido": "panel_sombras.py",
        "fase_pipeline": (contexto_extra or {}).get("fase_pipeline"),
    }
    traza = list((state or {}).get("licuadora_log") or [])
    return generar_payload_cursor(
        buzon,
        error_trace=trace,
        contexto=ctx,
        traza=traza,
        state=state,
    )


def _archivo_sugerido(tipo: str, payload: dict[str, Any]) -> str:
    if tipo.startswith("conflicto"):
        return "detector_conflictos.py"
    if tipo == "error_pipeline":
        return "panel_sombras.py"
    if tipo == "corrida_auditoria":
        return "auditor_consejo.py"
    if tipo in ("corrida_ok", "corrida_completa"):
        return "tuberia_paralela.py"
    return "triage_consenso.py"


def mensaje_gatillo_cursor() -> str:
    """Una línea para el Monarca — sin volcado técnico."""
    from dashboard_ejecutivo import MSG_GATILLO_CURSOR

    return MSG_GATILLO_CURSOR


def diagnostico_existe() -> bool:
    return DIAGNOSTICO_PATH.is_file()


def leer_buzon_cursor() -> str:
    """Contenido completo de diagnostico_cursor.md (vacío si no existe)."""
    if not diagnostico_existe():
        return ""
    try:
        return DIAGNOSTICO_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""


def persistir_caja_negra(state: dict[str, Any]) -> tuple[str, Path | None]:
    """Escribe diagnostico_cursor.md; devuelve (tipo_corrida, ruta|None)."""
    tipo = str(state.get("modo_corrida") or inferir_tipo_corrida(state))
    error_trace = str(state.get("ultimo_error_trace") or "")
    try:
        return tipo, escribir_buzon_corrida(state, tipo=tipo, error_trace=error_trace)
    except OSError:
        return tipo, None


def render_panel_buzon(
    *,
    key_prefix: str = "buzon",
    inline: bool = False,
    contenido: str | None = None,
) -> None:
    """
    UI para copiar/descargar el buzón técnico (Cursor, Gemini, etc.).
    Si `contenido` se pasa, no exige archivo en disco.
    """
    import streamlit as st

    from dashboard_ejecutivo import MSG_GATILLO_CURSOR
    from sistema_ui import render_boton_copiar

    if contenido is None:
        if not diagnostico_existe():
            return
        contenido = leer_buzon_cursor()
    if not (contenido or "").strip():
        return

    def _cuerpo() -> None:
        st.caption(
            "Caja negra de la **última corrida** (éxito o fallo). "
            "Copia todo y pégalo en Cursor (**Ctrl+L**) o Gemini para auditar el Analista."
        )
        c1, c2 = st.columns(2)
        with c1:
            render_boton_copiar(
                contenido,
                key=f"{key_prefix}_copy_buzon",
                label="📋 Copiar buzón completo",
            )
        with c2:
            st.download_button(
                "💾 Descargar diagnostico_cursor.md",
                data=contenido,
                file_name=DIAGNOSTICO_PATH.name,
                mime="text/markdown",
                key=f"{key_prefix}_download_buzon",
                use_container_width=True,
            )
        st.caption(f"Archivo en disco: `{DIAGNOSTICO_PATH.name}` · {MSG_GATILLO_CURSOR}")

    if inline:
        _cuerpo()
    else:
        with st.expander("📋 Buzón técnico — copiar para Cursor / Gemini", expanded=False):
            _cuerpo()
