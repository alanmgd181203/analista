"""
Dashboard Ejecutivo — Vista Monarca + Caja Negra para IA.

Separa la percepción humana (decisiones) del volcado técnico (debug).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import streamlit as st

from sistema_ui import programar_entrada_licuadora

ROOT = Path(__file__).resolve().parent

# Mensajes solo para el Monarca (sin diagnóstico técnico — eso va al buzón Cursor).
MSG_TUBERIA_DETENIDA = (
    "La tubería se detuvo antes de terminar. "
    "El Analista guardó el volcado completo en `diagnostico_cursor.md` para Cursor."
)
MSG_CONFLICTO_TRIBUNAL = (
    "Dos reglas operativas chocan. El Tribunal espera tu decisión en el chat."
)
MSG_GATILLO_CURSOR = (
    "Copia la caja negra arriba o abre `diagnostico_cursor.md` → **Ctrl+L** (Mac: **Cmd+L**)."
)
MSG_BUZON_CORRIDA = (
    "Caja negra de la última corrida lista — cópiala para Cursor o Gemini."
)


def _esc(texto: str) -> str:
    import html

    return html.escape(str(texto or ""))


def _parse_veredicto_log(log: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for linea in reversed(log or []):
        t = linea.strip()
        if "Veredicto ·" in t:
            resto = t.split("Veredicto ·", 1)[-1].strip()
            partes = [p.strip() for p in resto.split("·")]
            if partes:
                out["estado"] = partes[0]
            for p in partes[1:]:
                if p.startswith("autoridad="):
                    out["autoridad"] = p.split("=", 1)[-1].strip()
                elif p.startswith("confianza="):
                    out["confianza"] = p.split("=", 1)[-1].strip()
                elif p and "motivo" not in out:
                    out["motivo"] = p
        if "COLISIÓN" in t.upper() or "CONFLICTO_DETECTADO" in t.upper():
            out["colision"] = t
        if "[TRIBUNAL]" in t.upper():
            out["tribunal"] = t
    return out


def _resumen_texto_idea(ideas: list[dict]) -> str:
    if not ideas:
        return ""
    texto = (ideas[0].get("texto") or "").strip()
    texto = re.sub(r"\[DECISIÓN OPERATIVA\]", "", texto, flags=re.I).strip()
    texto = re.sub(r"\[BRAINSTORM\][^\n]*", "", texto, flags=re.I).strip()
    lineas = [ln.strip() for ln in texto.splitlines() if ln.strip() and not ln.startswith("---")]
    if not lineas:
        return ""
    frase = lineas[0]
    if len(frase) > 160:
        frase = frase[:157] + "…"
    return frase


def construir_resumen_monarca(state: dict[str, Any]) -> dict[str, Any]:
    """Resumen ejecutivo en lenguaje claro para el operador."""
    fase = int(state.get("pipeline_fase") or 0)
    ideas: list[dict] = list(state.get("ideas_etiquetadas") or [])
    log: list[str] = list(state.get("licuadora_log") or [])
    sync: list[dict] = list(state.get("sync_resultados") or [])
    reporte: str = (state.get("reporte_cambios") or "").strip()
    veredicto = _parse_veredicto_log(log)
    cola_ctx = state.get("cola_contexto") or {}

    if fase in (1, 2, 3, 4):
        nombres = (
            "Destilando conversación",
            "Guardando en memoria (Chroma)",
            "Auditando cambios",
            "Escribiendo en el manual",
        )
        return {
            "modo": "procesando",
            "icono": "⏳",
            "titulo": f"Procesando — fase {fase}/4",
            "que_paso": nombres[fase - 1] + ".",
            "contexto": str(state.get("pipeline_paso") or "")[:140],
            "variante": "info",
        }

    aborto = (state.get("pipeline_aborto_motivo") or "").strip()
    buzon_tipo = str(state.get("ultimo_buzon_tipo") or "")
    if buzon_tipo == "corrida_abortada" or aborto:
        return {
            "modo": "abortado",
            "icono": "⏹",
            "titulo": "Corrida detenida manualmente",
            "que_paso": (
                f"Detenido: {aborto or 'pausa manual'}. "
                "La caja negra quedó lista para auditoría."
            ),
            "contexto": MSG_GATILLO_CURSOR,
            "variante": "warn",
        }

    if state.get("ultimo_buzon_tipo") == "error_pipeline" or (
        state.get("ultimo_error_trace") or ""
    ).strip():
        return {
            "modo": "error",
            "icono": "🔴",
            "titulo": "La tubería se detuvo",
            "que_paso": MSG_TUBERIA_DETENIDA,
            "contexto": MSG_GATILLO_CURSOR,
            "variante": "error",
        }

    if ideas and all(i.get("modo_conflicto") for i in ideas):
        idea = ideas[0]
        ticket = idea.get("ticket") or {}
        return {
            "modo": "conflicto",
            "icono": "🔴",
            "titulo": "Choque de reglas — Tribunal",
            "que_paso": _resumen_texto_idea(ideas) or MSG_CONFLICTO_TRIBUNAL,
            "contexto": "Abajo tienes la explicación completa: por qué chocó, texto A vs B e impacto de cada decisión.",
            "variante": "error",
            "ticket_id": str(ticket.get("id") or ""),
            "ticket_archivo": ticket.get("archivo", ""),
        }

    if ideas and all(i.get("modo_brainstorm") for i in ideas):
        archivo = ideas[0].get("archivo_brainstorm", "sandbox")
        return {
            "modo": "sandbox",
            "icono": "🟡",
            "titulo": "Exploración — caja de arena",
            "que_paso": _resumen_texto_idea(ideas) or "Ideas abiertas sin regla cerrada.",
            "contexto": f"Borrador en `{archivo}`. Aún no es ley del Códice.",
            "variante": "warn",
        }

    estado_tri = veredicto.get("estado", "")
    if estado_tri == "REGLA_CERRADA" or sync:
        destinos = ", ".join(
            f"`{s.get('archivo', '?')}`" for s in sync if s.get("archivo")
        ) or "`manual_v2/`"
        return {
            "modo": "exito",
            "icono": "🟢",
            "titulo": "Regla guardada en el Códice",
            "que_paso": _resumen_texto_idea(ideas) or veredicto.get("motivo", "Consenso cerrado."),
            "contexto": f"Destino: {destinos}. Chroma sincronizado.",
            "variante": "ok",
        }

    if estado_tri == "EXPLORACION":
        return {
            "modo": "sandbox",
            "icono": "🟡",
            "titulo": "Solo exploración",
            "que_paso": _resumen_texto_idea(ideas) or veredicto.get("motivo", "Sin regla cerrada."),
            "contexto": "Vive en Living Backlog / sandbox, no en producción.",
            "variante": "warn",
        }

    if reporte and not state.get("reporte_sin_cambios"):
        zonas = state.get("zonas_objetivo") or []
        zonas_txt = ", ".join(f"`{z}`" for z in zonas[:3]) if zonas else "manual"
        return {
            "modo": "auditoria",
            "icono": "🟠",
            "titulo": "Auditoría lista — tu decisión",
            "que_paso": "La Auditoría propone cambios en el manual.",
            "contexto": f"Fragmentos: {zonas_txt}. Acepta o rechaza abajo.",
            "variante": "warn",
        }

    if state.get("reporte_sin_cambios") and reporte:
        return {
            "modo": "exito",
            "icono": "🟢",
            "titulo": "Sincronización Perfecta",
            "que_paso": "Sin conflictos ni cambios pendientes en el manual.",
            "contexto": "El Códice ya refleja lo procesado. No hace falta fusionar.",
            "variante": "ok",
        }

    if log and veredicto.get("motivo"):
        return {
            "modo": "info",
            "icono": "ℹ️",
            "titulo": "Último procesamiento",
            "que_paso": veredicto.get("motivo", "")[:160],
            "contexto": "",
            "variante": "info",
        }

    msg = (state.get("ejecutivo_msg_pasajero") or "").strip()
    if msg:
        return {
            "modo": "info",
            "icono": "ℹ️",
            "titulo": "Aviso del sistema",
            "que_paso": msg[:200],
            "contexto": "",
            "variante": "info",
        }

    pend = int((state.get("cola_resumen") or {}).get("pendientes") or 0)
    if pend:
        return {
            "modo": "idle",
            "icono": "📋",
            "titulo": "Cola lista",
            "que_paso": f"Tienes {pend} unidad(es) pendiente(s) en la cola.",
            "contexto": "Modo ráfaga — la cola avanza sola hasta Tribunal o fin.",
            "variante": "info",
        }

    return {
        "modo": "idle",
        "icono": "👑",
        "titulo": "Listo para ingerir",
        "que_paso": "Pega texto crudo en **Ingesta de texto · La Licuadora**.",
        "contexto": "El resumen aparecerá aquí después de cada corrida.",
        "variante": "info",
    }


def construir_buzon_analista(
    state: dict[str, Any] | None = None,
    *,
    evento: str = "CORRIDA",
    tipo_corrida: str = "corrida_completa",
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Volcado crudo completo para Cursor/Gemini — traza del Analista sin interpretar.
    Se escribe en diagnostico_cursor.md al terminar cada corrida.
    """
    buzon: dict[str, Any] = {
        "evento": evento,
        "tipo_corrida": tipo_corrida,
        "nota_revisor": (
            "Revisa si el texto crudo fue bien destilado, clasificado y enrutado. "
            "Propón optimizaciones del pipeline. Si hubo error, incluye el patch."
        ),
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if state:
        buzon["resumen_corrida"] = construir_resumen_monarca(state)
        try:
            buzon["estado_panel"] = json.loads(construir_payload_ia(state))
        except json.JSONDecodeError:
            buzon["estado_panel_raw"] = construir_payload_ia(state)
        buzon["traza_licuadora"] = list(state.get("licuadora_log") or [])
        from puente_cursor import resolver_entrada_volcado

        crudo = resolver_entrada_volcado(state, buzon)
        buzon["entrada_procesada"] = crudo[:8000]
        buzon["entrada_cruda_chars"] = len(crudo)
        if (state.get("texto_procesado_ultimo") or "").strip():
            buzon["texto_destilado_ultimo"] = (state.get("texto_procesado_ultimo") or "")[:4000]
        buzon["ideas_completas"] = state.get("ideas_etiquetadas") or []
        buzon["pipeline_fase_al_incidente"] = state.get("pipeline_fase")
        buzon["pipeline_paso_al_incidente"] = state.get("pipeline_paso")
        if state.get("pipeline_aborto_motivo"):
            buzon["aborto_usuario"] = {
                "motivo": state.get("pipeline_aborto_motivo"),
                "fase": state.get("pipeline_fase_al_aborto") or state.get("pipeline_fase"),
                "ultimo_paso": state.get("pipeline_paso"),
            }
        if state.get("reporte_cambios"):
            ideas = list(state.get("ideas_etiquetadas") or [])
            solo_track_b = ideas and all(i.get("modo_brainstorm") for i in ideas)
            if not solo_track_b:
                buzon["reporte_cambios"] = (state.get("reporte_cambios") or "")[:6000]
        if (state.get("ultimo_error_trace") or "").strip():
            buzon["error_trace_resumen"] = (state.get("ultimo_error_trace") or "")[:4000]
    if extra:
        buzon["detalle_incidente"] = extra
    return buzon


def resolver_entrada_cruda(state: dict[str, Any]) -> str:
    """Crudo original de la corrida — sobrevive a reruns sin renderizar el textarea."""
    return (state.get("entrada_cruda_ultima") or state.get("entrada_licuadora") or "").strip()


def construir_payload_ia(state: dict[str, Any]) -> str:
    """Paquete estructurado — solo buzón Cursor / debug interno."""
    from cola_ingesta import resumen_cola
    from memoria_temporal import formatear_linea_temporal, leer_contexto_temporal
    from tribunal_conflictos import listar_pendientes, resumen_tribunal

    hilo: dict[str, Any] = {}
    hilo_path = ROOT / "data" / "hilo_sesion.json"
    if hilo_path.exists():
        try:
            hilo = json.loads(hilo_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            hilo = {"error": "no legible"}

    ideas = state.get("ideas_etiquetadas") or []
    ideas_lite = [
        {
            k: v
            for k, v in idea.items()
            if k
            in (
                "etiqueta",
                "texto",
                "modo_conflicto",
                "modo_brainstorm",
                "triage_estado",
                "triage_motivo",
                "pasaporte",
                "capa_semantica",
                "fragmento_pasaporte",
                "detalle_conflicto",
            )
        }
        for idea in ideas[:5]
    ]
    for idea in ideas_lite:
        if isinstance(idea.get("texto"), str) and len(idea["texto"]) > 800:
            idea["texto"] = idea["texto"][:800] + "…"

    payload = {
        "monarca_debug_v1": True,
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pipeline_fase": state.get("pipeline_fase"),
        "cola": resumen_cola(),
        "cola_unidad_id": state.get("cola_unidad_id"),
        "cola_contexto": state.get("cola_contexto"),
        "cursor_temporal": leer_contexto_temporal(),
        "cursor_temporal_fmt": formatear_linea_temporal(leer_contexto_temporal())
        if leer_contexto_temporal()
        else "",
        "tribunal": resumen_tribunal(),
        "tickets_pendientes": listar_pendientes(5),
        "veredicto_log": _parse_veredicto_log(state.get("licuadora_log") or []),
        "licuadora_log": state.get("licuadora_log") or [],
        "ideas_etiquetadas": ideas_lite,
        "archivo_resultados": state.get("archivo_resultados") or [],
        "sync_resultados": state.get("sync_resultados") or [],
        "reporte_sin_cambios": state.get("reporte_sin_cambios"),
        "zonas_objetivo": state.get("zonas_objetivo") or [],
        "evaluacion_deduplicacion": state.get("evaluacion_deduplicacion") or [],
        "ensamblador_stats": state.get("ensamblador_stats") or {},
        "hilo_sesion": {
            k: v
            for k, v in hilo.items()
            if k != "ultimo_bloque" or len(str(v)) < 500
        },
        "entrada_chars": len(resolver_entrada_cruda(state)),
        "entrada_cruda_guardada": bool((state.get("entrada_cruda_ultima") or "").strip()),
        "mensaje_ui": state.get("ejecutivo_msg_pasajero") or "",
    }
    if isinstance(hilo.get("ultimo_bloque"), str) and len(hilo["ultimo_bloque"]) >= 500:
        payload["hilo_sesion"]["ultimo_bloque_chars"] = len(hilo["ultimo_bloque"])

    return json.dumps(payload, ensure_ascii=False, indent=2)


def _render_tarjeta_monarca(resumen: dict[str, Any]) -> None:
    variante = resumen.get("variante", "info")
    st.markdown(
        f"""
<div class="monarca-dashboard monarca-dashboard-{variante}">
  <div class="monarca-dashboard-emoji">{_esc(resumen.get("icono", ""))}</div>
  <div class="monarca-dashboard-cuerpo">
    <div class="monarca-dashboard-kicker">Vista Monarca</div>
    <div class="monarca-dashboard-titulo">{_esc(resumen.get("titulo", ""))}</div>
    <div class="monarca-dashboard-que"><strong>¿Qué pasó?</strong> {_esc(resumen.get("que_paso", ""))}</div>
    <div class="monarca-dashboard-contexto">{_esc(resumen.get("contexto", ""))}</div>
  </div>
</div>
""",
        unsafe_allow_html=True,
    )


def _render_acciones_monarca(resumen: dict[str, Any], state: dict[str, Any]) -> None:
    modo = resumen.get("modo")

    if modo == "conflicto":
        from tribunal_conflictos import (
            DECISION_DEROGAR_A,
            DECISION_DESCARTAR_B,
            DECISION_EXCEPCION,
            construir_briefing_tribunal,
            resolver_ticket,
            ticket_desde_estado,
        )

        ticket = ticket_desde_estado(state) or {}
        tid = str(ticket.get("id") or resumen.get("ticket_id") or "")
        st.markdown(construir_briefing_tribunal(ticket))
        if not tid:
            st.caption("Revisa el expander «Tribunal · Resolver conflictos» más abajo.")
            return

        st.markdown("**Tu decisión**")
        notas = st.text_input(
            "Notas (opcional — especialmente para *excepción*)",
            key="monarca_conflicto_notas",
            placeholder="Ej.: En paper trading usar B; en real mantener A…",
            label_visibility="collapsed",
        )
        c1, c2, c3 = st.columns(3)
        with c1:
            if st.button(
                "Derogar A — adoptar idea nueva",
                key="monarca_derogar_a",
                type="primary",
                use_container_width=True,
            ):
                res = resolver_ticket(tid, DECISION_DEROGAR_A, notas=notas)
                if res.get("ok"):
                    programar_entrada_licuadora(res.get("texto_promover", ""))
                    st.session_state.promocion_tribunal = res.get("promocion_tribunal") or {}
                    st.session_state.cola_contexto = {}
                st.session_state.ejecutivo_msg_pasajero = res.get("mensaje", res.get("error", ""))
                st.rerun()
        with c2:
            if st.button(
                "Descartar B — mantener Códice",
                key="monarca_descartar_b",
                use_container_width=True,
            ):
                res = resolver_ticket(tid, DECISION_DESCARTAR_B, notas=notas)
                st.session_state.ejecutivo_msg_pasajero = res.get("mensaje", res.get("error", ""))
                st.rerun()
        with c3:
            if st.button("Excepción — matiz documentado", key="monarca_excepcion", use_container_width=True):
                res = resolver_ticket(tid, DECISION_EXCEPCION, notas=notas)
                st.session_state.ejecutivo_msg_pasajero = res.get("mensaje", res.get("error", ""))
                st.rerun()
        return

    if modo == "auditoria":
        st.markdown("**Tu decisión sobre la Auditoría**")
        c1, c2, c3 = st.columns(3)
        with c1:
            fusion_ok = not state.get("reporte_sin_cambios") and bool(state.get("zonas_objetivo"))
            if st.button(
                "Aceptar y actualizar manual",
                key="monarca_aceptar_auditoria",
                type="primary",
                use_container_width=True,
                disabled=not fusion_ok,
            ):
                st.session_state.fusion_pending = True
                st.rerun()
        with c2:
            if st.button("Rechazar reporte", key="monarca_rechazar_auditoria", use_container_width=True):
                st.session_state.reporte_cambios = ""
                st.session_state.zonas_objetivo = []
                st.session_state.reporte_sin_cambios = False
                st.session_state.manual_listo = False
                st.session_state.ejecutivo_msg_pasajero = "Reporte rechazado."
                st.rerun()
        with c3:
            if st.button("Re-analizar", key="monarca_reanalizar", use_container_width=True):
                st.session_state.audit_rechazo_previo = True
                st.session_state.audit_pending = True
                st.rerun()


def render_dashboard_ejecutivo(state: dict[str, Any] | None = None) -> None:
    """Vista Monarca compacta (solo progreso). Caja negra → Consejero."""
    from sistema_ui import card_vista_monarca

    if state is None:
        state = dict(st.session_state)
    from cola_ingesta import resumen_cola

    state = dict(state)
    state["cola_resumen"] = resumen_cola()
    resumen = construir_resumen_monarca(state)
    with card_vista_monarca():
        _render_tarjeta_monarca(resumen)
        if resumen.get("modo") in ("conflicto", "auditoria"):
            _render_acciones_monarca(resumen, state)
