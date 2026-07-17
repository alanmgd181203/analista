"""
Consejero Integrado — copiloto conversacional del Monarca.

Vista humana resumida. La caja negra vive solo en diagnostico_cursor.md (Cursor).
"""

from __future__ import annotations

import json
import re
from typing import Any

import requests
import streamlit as st

from dashboard_ejecutivo import (
    MSG_GATILLO_CURSOR,
    MSG_TUBERIA_DETENIDA,
    construir_payload_ia,
    construir_resumen_monarca,
)
from sistema_ui import programar_entrada_licuadora

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_KEEP_ALIVE = "5m"
CONSEJERO_MODEL = "gemma2:latest"
OLLAMA_TIMEOUT = 90

PROMPT_CONSEJERO = """Eres el Consejero del Monarca en el pipeline Monarca (Shadow Army).

El Monarca NO es programador. NO diagnostiques fallos técnicos ni menciones stacktraces.
Si hubo error de tubería, di solo que el informe quedó guardado para Cursor.

Escribe un informe en español claro, tono respetuoso ("Mi Señor" opcional). Máximo 8 líneas.

Estructura:
1. **Qué pasó** — una frase simple (negocio, no técnica).
2. **Estado** — éxito 🟢, exploración 🟡, conflicto 🔴 o tubería detenida.
3. **Tu siguiente paso** — acción concreta (derogar A, procesar cola, aceptar manual…).

No pegues JSON. No hables de embeddings, HTTP ni excepciones Python.
"""


def _es_fallo_tecnico(state: dict[str, Any]) -> bool:
    if state.get("ultimo_buzon_tipo") == "error_pipeline":
        return True
    if (state.get("ultimo_error_trace") or "").strip():
        return True
    return construir_resumen_monarca(state).get("modo") == "error"


def _informe_vista_monarca(state: dict[str, Any]) -> str:
    """Resumen local — sin Ollama, sin caja negra."""
    r = construir_resumen_monarca(state)
    lineas = [
        f"**Qué pasó:** {r.get('que_paso', '')}",
        f"**Estado:** {r.get('icono', '')} {r.get('titulo', '')}",
    ]
    if r.get("contexto"):
        lineas.append(f"**Siguiente paso:** {r.get('contexto')}")
    return "\n\n".join(lineas)


def _escribir_buzon_corrida(state: dict[str, Any]) -> str:
    """Persiste caja negra en disco; devuelve tipo de corrida."""
    from puente_cursor import persistir_caja_negra

    tipo, path = persistir_caja_negra(state)
    if path is not None:
        st.session_state.ultimo_buzon_tipo = tipo
        st.session_state.buzon_listo = True
        st.session_state.cursor_puente_activo = True
    return tipo


def _informe_tuberia_detenida(state: dict[str, Any]) -> str:
    return (
        f"**Qué pasó:** {MSG_TUBERIA_DETENIDA}\n\n"
        f"**Siguiente paso:** {MSG_GATILLO_CURSOR}"
    )


def _llamar_consejero(prompt: str, *, timeout: int = OLLAMA_TIMEOUT) -> str:
    payload = {
        "model": CONSEJERO_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.25, "num_predict": 384},
    }
    resp = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    resp.raise_for_status()
    return (resp.json().get("response") or "").strip()


def generar_informe_consejero(state: dict[str, Any]) -> str:
    """Solo contexto semántico resumido — nunca la caja negra."""
    resumen = construir_resumen_monarca(state)
    contexto_corto = json.dumps(
        {
            "modo": resumen.get("modo"),
            "titulo": resumen.get("titulo"),
            "que_paso": resumen.get("que_paso"),
            "contexto": resumen.get("contexto"),
        },
        ensure_ascii=False,
    )
    prompt = (
        f"{PROMPT_CONSEJERO}\n\n--- CONTEXTO ---\n{contexto_corto}\n\nInforme:"
    )
    try:
        texto = _llamar_consejero(prompt)
        return texto if len(texto) > 40 else _informe_vista_monarca(state)
    except (requests.exceptions.RequestException, OSError, ValueError):
        return _informe_vista_monarca(state) + "\n\n_(Consejero offline.)_"


def _ticket_activo(state: dict[str, Any]) -> dict[str, Any]:
    ideas = state.get("ideas_etiquetadas") or []
    for idea in ideas:
        if idea.get("modo_conflicto") and idea.get("ticket"):
            return idea["ticket"]
    from tribunal_conflictos import listar_pendientes

    pend = listar_pendientes(1)
    return pend[0] if pend else {}


def _normalizar_orden(texto: str) -> str:
    t = (texto or "").strip().lower()
    t = re.sub(r"[áàä]", "a", t)
    t = re.sub(r"[éèë]", "e", t)
    t = re.sub(r"[íìï]", "i", t)
    t = re.sub(r"[óòö]", "o", t)
    t = re.sub(r"[úùü]", "u", t)
    return t


def ejecutar_orden_monarca(orden: str, state: dict[str, Any]) -> tuple[str, bool]:
    t = _normalizar_orden(orden)
    if not t:
        return "Orden vacía.", False

    if any(k in t for k in ("derogar a", "derogar regla", "opcion a", "opción a", "mantener b", "aplica b")):
        from tribunal_conflictos import DECISION_DEROGAR_A, resolver_ticket

        ticket = _ticket_activo(state)
        tid = str(ticket.get("id") or "")
        if not tid:
            return "No hay ticket de conflicto activo.", False
        res = resolver_ticket(tid, DECISION_DEROGAR_A, notas=orden)
        if res.get("ok"):
            programar_entrada_licuadora(res.get("texto_promover", ""))
            st.session_state.promocion_tribunal = res.get("promocion_tribunal") or {}
            st.session_state.cola_contexto = {}
        return res.get("mensaje", res.get("error", "Ticket resuelto.")), True

    if any(k in t for k in ("descartar b", "descartar idea", "opcion b", "opción b", "tirar b", "rechazar b")):
        from tribunal_conflictos import DECISION_DESCARTAR_B, resolver_ticket

        ticket = _ticket_activo(state)
        tid = str(ticket.get("id") or "")
        if not tid:
            return "No hay ticket de conflicto activo.", False
        res = resolver_ticket(tid, DECISION_DESCARTAR_B, notas=orden)
        return res.get("mensaje", res.get("error", "Idea descartada.")), True

    if "excepcion" in t or "excepción" in orden.lower():
        from tribunal_conflictos import DECISION_EXCEPCION, resolver_ticket

        ticket = _ticket_activo(state)
        tid = str(ticket.get("id") or "")
        if not tid:
            return "No hay ticket de conflicto activo.", False
        res = resolver_ticket(tid, DECISION_EXCEPCION, notas=orden)
        return res.get("mensaje", res.get("error", "Excepción registrada.")), True

    if any(k in t for k in ("aceptar manual", "aceptar reporte", "aceptar auditoria", "aceptar auditoría", "fusionar")):
        if state.get("reporte_sin_cambios") or not state.get("zonas_objetivo"):
            return "No hay reporte de auditoría válido para fusionar.", False
        st.session_state.fusion_pending = True
        return "Entendido. Fusionando manual según la Auditoría…", True

    if any(k in t for k in ("rechazar reporte", "rechazar auditoria", "rechazar auditoría")):
        st.session_state.reporte_cambios = ""
        st.session_state.zonas_objetivo = []
        st.session_state.reporte_sin_cambios = False
        st.session_state.manual_listo = False
        return "Reporte de auditoría rechazado.", True

    if "re-analizar" in t or "reanalizar" in t:
        st.session_state.audit_rechazo_previo = True
        st.session_state.audit_pending = True
        return "Re-analizando con la Auditoría…", True

    if any(k in t for k in ("ayuda", "help", "opciones", "que puedo", "qué puedo")):
        return (
            "Puedes ordenarme: **derogar A**, **descartar B**, **excepción**, "
            "**aceptar manual**, **rechazar reporte**, **re-analizar**. "
            "También usa **Ingesta de texto** → «Siguiente en cola»."
        ), False

    return (
        "No reconocí una acción ejecutiva clara. Prueba: *derogar A*, *descartar B*, "
        "*excepción*, *aceptar manual* o *ayuda*."
    ), False


def analizar_consejero_si_pendiente(state: dict[str, Any] | None = None) -> None:
    if not st.session_state.get("consejero_debe_analizar"):
        return
    st.session_state.consejero_debe_analizar = False
    state = dict(state or st.session_state)
    st.session_state.consejero_ultimo_payload = construir_payload_ia(state)
    _escribir_buzon_corrida(state)
    resumen = construir_resumen_monarca(state)
    modo = resumen.get("modo")
    conflicto = modo == "conflicto" or any(
        i.get("modo_conflicto") for i in (state.get("ideas_etiquetadas") or [])
    )

    if _es_fallo_tecnico(state):
        informe = _informe_tuberia_detenida(state)
    elif conflicto:
        from tribunal_conflictos import construir_aviso_conflicto_consejero, ticket_desde_estado

        ticket = ticket_desde_estado(state)
        informe = construir_aviso_conflicto_consejero(ticket)
    else:
        from dashboard_ejecutivo import MSG_BUZON_CORRIDA

        with st.spinner("Consejero resumiendo…"):
            informe = generar_informe_consejero(state)
        informe += f"\n\n_{MSG_BUZON_CORRIDA}_"

    msgs = list(st.session_state.get("consejero_messages") or [])
    msgs.append({"role": "assistant", "content": informe, "tipo": "informe_pipeline"})
    st.session_state.consejero_messages = msgs[-30:]


def render_sala_trono_consejero() -> None:
    from sistema_ui import card_sala_trono

    with card_sala_trono():
        st.markdown("### Sala del Trono · Consejero")
        st.caption(
            "Resumen ejecutivo para ti. Los detalles técnicos van al buzón de Cursor, no aquí."
        )

        msgs: list[dict] = list(st.session_state.get("consejero_messages") or [])
        if not msgs:
            with st.chat_message("assistant"):
                st.markdown(
                    "Mi Señor, estoy listo. Pegue texto en **Ingesta de texto** "
                    "y le daré una vista simple de qué pasó."
                )

        for msg in msgs:
            with st.chat_message(msg.get("role", "assistant")):
                st.markdown(msg.get("content", ""))

        if prompt := st.chat_input("Su orden, Monarca…"):
            msgs.append({"role": "user", "content": prompt})
            st.session_state.consejero_messages = msgs
            respuesta, rerun = ejecutar_orden_monarca(prompt, dict(st.session_state))
            msgs.append({"role": "assistant", "content": respuesta, "tipo": "orden"})
            st.session_state.consejero_messages = msgs[-30:]
            if rerun:
                st.session_state.ejecutivo_msg_pasajero = respuesta
            st.rerun()

        c1, c2 = st.columns(2)
        with c1:
            if st.button("Limpiar chat del Consejero", use_container_width=True, key="btn_limpiar_consejero"):
                st.session_state.consejero_messages = []
                st.rerun()
        with c2:
            if st.button("Re-explicar último resultado", use_container_width=True, key="btn_reinforme_consejero"):
                st.session_state.consejero_debe_analizar = True
                st.rerun()
