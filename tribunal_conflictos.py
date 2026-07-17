"""
Columna 3 — Tribunal de conflictos (cuarentena + tickets + resolución panel).

Genera tickets en data/conflictos_pendientes/ y pausa la rama hasta resolución Monarca.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CONFLICTOS_DIR = ROOT / "data" / "conflictos_pendientes"
INDICE_PATH = CONFLICTOS_DIR / "_indice.json"
PREFIJO = "[TRIBUNAL]"

ESTADO_PENDIENTE = "PENDIENTE_MONARCA"
ESTADO_RESUELTO = "RESUELTO"

DECISION_DEROGAR_A = "DEROGAR_A"
DECISION_DESCARTAR_B = "DESCARTAR_B"
DECISION_EXCEPCION = "EXCEPCION"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug_etiqueta(etiqueta: str) -> str:
    s = etiqueta.lstrip("#").strip() or "General"
    s = re.sub(r"[^\w\-]+", "_", s, flags=re.I)
    return s[:48]


def _cargar_indice() -> dict[str, Any]:
    if not INDICE_PATH.exists():
        return {"tickets": []}
    try:
        data = json.loads(INDICE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"tickets": []}
    except (OSError, json.JSONDecodeError):
        return {"tickets": []}


def _guardar_indice(data: dict[str, Any]) -> None:
    CONFLICTOS_DIR.mkdir(parents=True, exist_ok=True)
    INDICE_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _buscar_en_indice(ticket_id: str) -> tuple[dict[str, Any] | None, int]:
    tickets = _cargar_indice().get("tickets") or []
    clave = (ticket_id or "").strip()
    for i, t in enumerate(tickets):
        if t.get("id") == clave or t.get("archivo") == clave:
            return t, i
    return None, -1


def _nombre_ticket(etiqueta: str) -> str:
    fecha = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    slug = _slug_etiqueta(etiqueta)
    base = CONFLICTOS_DIR / f"{slug}__{fecha}.md"
    if not base.exists():
        return base.name
    n = 2
    while True:
        candidato = CONFLICTOS_DIR / f"{slug}__{fecha}_{n}.md"
        if not candidato.exists():
            return candidato.name
        n += 1


def _linea_temporal(meta_temporal: dict[str, Any] | None) -> str:
    if not meta_temporal:
        return "Sin marca temporal inferida."
    from memoria_temporal import formatear_linea_temporal

    return formatear_linea_temporal(meta_temporal)


def _render_ticket_md(
    *,
    etiqueta: str,
    colision: dict[str, Any],
    texto_entrada: str,
    triage: dict[str, Any],
    meta_temporal: dict[str, Any] | None = None,
    estado: str = ESTADO_PENDIENTE,
    decision: str = "",
    notas_resolucion: str = "",
) -> str:
    estado_triage = triage.get("estado", "?")
    motivo = (
        colision.get("razon_conflicto")
        or colision.get("motivo")
        or "Choque operativo detectado."
    )
    sim = colision.get("similitud", 0.0)
    opcion_a = colision.get("opcion_a") or "(sin extracto)"
    opcion_b = colision.get("opcion_b") or texto_entrada[:800]
    fragmento = colision.get("fragmento") or "—"
    bloque_id = colision.get("bloque_codice_id") or "—"
    temporal = _linea_temporal(meta_temporal)
    rel = colision.get("relacion_temporal") or "desconocido"

    resolucion_md = ""
    if estado == ESTADO_RESUELTO:
        resolucion_md = f"""
> **Resuelto:** {_utc_now()} · Decisión `{decision}`

{notas_resolucion or "Sin notas adicionales."}
"""

    return f"""# Ticket de Conflicto · {etiqueta}

> **Estado:** {estado}  
> **Generado:** {_utc_now()}  
> **Rama pausada:** `{etiqueta}`  
> **Similitud anclaje:** {sim:.2f}  
> **Detector:** {colision.get('fuente', '?')} · confianza {colision.get('confianza', '?')}

## Jerarquía temporal (Columna 2)

- Contexto unidad: {temporal}
- Relación A vs B: `{rel}`

## Análisis

{motivo}

Triage previo: `{estado_triage}` · {triage.get('motivo', '')[:200]}

## Opción A — Ley actual (Códice)

Fragmento: `{fragmento}` · bloque `{bloque_id}`

{opcion_a}

## Opción B — Idea nueva

{opcion_b}

## Resolución (Monarca)

Marca una opción en el panel o edita este archivo:

- [ ] **Derogar A** — adoptar Opción B (promover tras `[DECISIÓN OPERATIVA]`)
- [ ] **Descartar B** — mantener Códice intacto
- [ ] **Excepción** — conviven con matiz documentado abajo

**Notas de resolución:**

{resolucion_md}
---

## Entrada cruda (referencia)

```
{texto_entrada[:3500]}
```
"""


def registrar_ticket(
    texto_entrada: str,
    triage: dict[str, Any],
    colision: dict[str, Any],
    *,
    meta_temporal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Escribe ticket Markdown y actualiza índice."""
    CONFLICTOS_DIR.mkdir(parents=True, exist_ok=True)
    etiqueta = str(colision.get("etiqueta") or triage.get("etiqueta") or "#General")
    nombre = _nombre_ticket(etiqueta)
    ruta = CONFLICTOS_DIR / nombre
    temporal = meta_temporal or triage.get("meta_temporal") or {}
    contenido = _render_ticket_md(
        etiqueta=etiqueta,
        colision=colision,
        texto_entrada=texto_entrada,
        triage=triage,
        meta_temporal=temporal,
    )
    ruta.write_text(contenido, encoding="utf-8")

    meta = {
        "id": nombre.replace(".md", ""),
        "archivo": nombre,
        "ruta": str(ruta.relative_to(ROOT)).replace("\\", "/"),
        "etiqueta": etiqueta,
        "estado": ESTADO_PENDIENTE,
        "creado_utc": _utc_now(),
        "motivo": motivo[:300],
        "razon_conflicto": (colision.get("razon_conflicto") or motivo)[:1200],
        "similitud": colision.get("similitud"),
        "opcion_a": (colision.get("opcion_a") or "")[:1200],
        "opcion_b": (colision.get("opcion_b") or "")[:1200],
        "texto_entrada": texto_entrada[:4000],
        "fragmento": colision.get("fragmento"),
        "bloque_codice_id": colision.get("bloque_codice_id"),
        "meta_temporal": temporal,
        "relacion_temporal": colision.get("relacion_temporal"),
    }
    indice = _cargar_indice()
    tickets = list(indice.get("tickets") or [])
    tickets.append(meta)
    indice["tickets"] = tickets[-200:]
    _guardar_indice(indice)
    return meta


def obtener_ticket(ticket_id: str) -> dict[str, Any] | None:
    ticket, _ = _buscar_en_indice(ticket_id)
    return ticket


def listar_pendientes(limite: int = 30) -> list[dict[str, Any]]:
    tickets = _cargar_indice().get("tickets") or []
    return [t for t in tickets if t.get("estado") == ESTADO_PENDIENTE][-limite:]


def rama_bloqueada(etiqueta: str) -> bool:
    et = etiqueta.strip().lower()
    for t in listar_pendientes(100):
        if (t.get("etiqueta") or "").strip().lower() == et:
            return True
    return False


def resumen_tribunal() -> dict[str, int]:
    tickets = _cargar_indice().get("tickets") or []
    pend = sum(1 for t in tickets if t.get("estado") == ESTADO_PENDIENTE)
    resu = sum(1 for t in tickets if t.get("estado") == ESTADO_RESUELTO)
    return {"total": len(tickets), "pendientes": pend, "resueltos": resu}


def construir_promocion_tribunal(ticket: dict[str, Any]) -> dict[str, Any]:
    """Metadata para La Licuadora tras DEROGAR_A — evita re-detectar colisión."""
    opcion_b = (ticket.get("opcion_b") or ticket.get("texto_entrada") or "").strip()
    return {
        "decision": DECISION_DEROGAR_A,
        "ticket_id": ticket.get("id"),
        "archivo": ticket.get("archivo"),
        "etiqueta": ticket.get("etiqueta", "#General"),
        "fragmento": ticket.get("fragmento"),
        "bloque_codice_id": ticket.get("bloque_codice_id"),
        "extraccion": _limpiar_cita(opcion_b),
        "opcion_a_preview": (ticket.get("opcion_a") or "")[:500],
        "unidad_indice": (ticket.get("meta_temporal") or {}).get("unidad_indice"),
    }


def _texto_promover_derogar_a(ticket: dict[str, Any], notas: str) -> str:
    cuerpo = (ticket.get("opcion_b") or ticket.get("texto_entrada") or "").strip()
    if not cuerpo:
        cuerpo = "Adoptar Opción B del ticket de conflicto."
    encabezado = "[DECISIÓN OPERATIVA]"
    if notas.strip():
        return f"{encabezado}\n{notas.strip()}\n\n{cuerpo}"
    return f"{encabezado}\nDerogación de Opción A del ticket `{ticket.get('archivo', '?')}`. Adoptar:\n\n{cuerpo}"


def resolver_ticket(
    ticket_id: str,
    decision: str,
    *,
    notas: str = "",
) -> dict[str, Any]:
    """
    Resuelve ticket desde el panel.

    DEROGAR_A → devuelve texto listo para La Licuadora con [DECISIÓN OPERATIVA].
    DESCARTAR_B → mantiene Códice; desbloquea rama.
    EXCEPCION → cierra ticket; Monarca documenta matiz en notas.
    """
    ticket, idx = _buscar_en_indice(ticket_id)
    if not ticket:
        return {"ok": False, "error": f"Ticket no encontrado: {ticket_id}"}
    if ticket.get("estado") != ESTADO_PENDIENTE:
        return {"ok": False, "error": "El ticket ya fue resuelto."}

    decision = (decision or "").strip().upper()
    if decision not in (DECISION_DEROGAR_A, DECISION_DESCARTAR_B, DECISION_EXCEPCION):
        return {"ok": False, "error": f"Decisión inválida: {decision}"}

    notas = (notas or "").strip()
    ticket["estado"] = ESTADO_RESUELTO
    ticket["decision"] = decision
    ticket["resuelto_utc"] = _utc_now()
    ticket["notas_resolucion"] = notas[:2000]

    indice = _cargar_indice()
    tickets = list(indice.get("tickets") or [])
    if 0 <= idx < len(tickets):
        tickets[idx] = ticket
    indice["tickets"] = tickets
    _guardar_indice(indice)

    ruta = CONFLICTOS_DIR / ticket.get("archivo", "")
    if ruta.exists():
        colision_stub = {
            "motivo": ticket.get("motivo"),
            "similitud": ticket.get("similitud"),
            "opcion_a": ticket.get("opcion_a"),
            "opcion_b": ticket.get("opcion_b"),
            "fragmento": ticket.get("fragmento"),
            "bloque_codice_id": ticket.get("bloque_codice_id"),
            "fuente": "resuelto",
            "confianza": "—",
            "relacion_temporal": ticket.get("relacion_temporal"),
        }
        triage_stub = {"estado": "CONFLICTO_DETECTADO", "motivo": ticket.get("motivo", "")}
        ruta.write_text(
            _render_ticket_md(
                etiqueta=ticket.get("etiqueta", "#General"),
                colision=colision_stub,
                texto_entrada=ticket.get("texto_entrada", ""),
                triage=triage_stub,
                meta_temporal=ticket.get("meta_temporal"),
                estado=ESTADO_RESUELTO,
                decision=decision,
                notas_resolucion=notas,
            ),
            encoding="utf-8",
        )

    resultado: dict[str, Any] = {
        "ok": True,
        "decision": decision,
        "ticket_id": ticket.get("id"),
        "etiqueta": ticket.get("etiqueta"),
        "texto_promover": "",
        "mensaje": "",
    }

    if decision == DECISION_DEROGAR_A:
        resultado["texto_promover"] = _texto_promover_derogar_a(ticket, notas)
        resultado["promocion_tribunal"] = construir_promocion_tribunal(ticket)
        resultado["mensaje"] = (
            f"Ticket `{ticket.get('archivo')}` resuelto · Derogar A. "
            "Texto cargado en La Licuadora con [DECISIÓN OPERATIVA] — pulsa Procesar."
        )
    elif decision == DECISION_DESCARTAR_B:
        try:
            from track_b_incubacion import archivar_idea_rechazada_tribunal

            archivo_sb = archivar_idea_rechazada_tribunal(ticket, notas=notas)
        except (OSError, RuntimeError, ValueError):
            archivo_sb = ""
        resultado["sandbox_archivo"] = archivo_sb
        extra = (
            f" Idea B archivada en `{archivo_sb}` (Banco de Semillas)."
            if archivo_sb
            else ""
        )
        resultado["mensaje"] = (
            f"Ticket `{ticket.get('archivo')}` resuelto · Descartar B. "
            f"Rama `{ticket.get('etiqueta')}` desbloqueada; Códice intacto.{extra}"
        )
    else:
        resultado["mensaje"] = (
            f"Ticket `{ticket.get('archivo')}` resuelto · Excepción documentada. "
            f"Rama `{ticket.get('etiqueta')}` desbloqueada."
        )

    return resultado


def _limpiar_cita(texto: str) -> str:
    t = (texto or "").strip()
    t = re.sub(r"\[DECISIÓN OPERATIVA\]", "", t, flags=re.I).strip()
    t = re.sub(r"\[BRAINSTORM\][^\n]*", "", t, flags=re.I).strip()
    return t


def _humanizar_choque(ticket: dict[str, Any]) -> str:
    """Narrativa clara del choque — sin regex ni jerga del detector."""
    a_raw = (ticket.get("opcion_a") or "").lower()
    b_raw = (ticket.get("opcion_b") or "").lower()
    etiqueta = ticket.get("etiqueta") or "#General"
    frag = ticket.get("fragmento") or "manual_v2/"

    if "cerebro" in a_raw and ("inmediat" in b_raw or "sin esperar" in b_raw):
        return f"""El sistema detectó que **dos instrucciones operativas no pueden obedecerse a la vez** en la rama **{etiqueta}**.

**La ley que ya tienes guardada** (Opción A, en `{frag}`) dice, en esencia: *antes de ejecutar un arbitraje, el bot debe pasar por el **Cerebro del Árbitro*** — es decir, un monitor en consola que muestra la línea `DIF | SLIP | NETO | [ESPERANDO/DISPARAR]`. Solo cuando ese monitor confirma que el NETO es aceptable (y el contexto de volatilidad lo permite) se dispara la orden. Es un flujo **prudente**: primero observar, luego actuar.

**La idea que acabas de ingerir** (Opción B) dice lo contrario en lo importante: *en cuanto aparezca una oportunidad con NETO ≥ 0.5%, el bot debe ejecutar **de inmediato***, **sin** esperar esa validación humana o visual en consola.

El choque no es un error de Python ni un bug del panel. Es una **contradicción de diseño**: o el bot espera al Cerebro del Árbitro, o dispara solo con el número NETO. No puede hacer las dos cosas simultáneamente con la misma regla."""

    if ("neto" in a_raw or "umbral" in a_raw) and ("neto" in b_raw or "umbral" in b_raw):
        return f"""En la rama **{etiqueta}** hay **dos reglas distintas** sobre el **umbral NETO** o sobre **en qué momento** debe ejecutarse el bot.

Una regla ya está publicada en el Códice (`{frag}`). La otra acaba de llegar con la última ingesta. El Tribunal las comparó y concluyó que, tal como están redactadas, **no pueden convivir**: el bot recibiría órdenes opuestas para la misma situación de mercado."""

    return f"""En la rama **{etiqueta}** la **idea nueva contradice** una regla que ya forma parte del Códice (`{frag}`).

El Analista no reescribe el manual solo porque tú pegaste texto nuevo: cuando la nueva instrucción choca con una ley existente, **pausa la rama** y te pide decidir cuál de las dos versiones manda. Hasta que no elijas, nada de esto se escribe en producción — así evitamos que el bot tenga reglas contradictorias en silencio."""


def _impactos_decision(ticket: dict[str, Any]) -> str:
    frag = ticket.get("fragmento") or "manual_v2/"
    etiqueta = ticket.get("etiqueta") or "#General"
    a = _limpiar_cita(ticket.get("opcion_a") or "")
    b = _limpiar_cita(ticket.get("opcion_b") or ticket.get("texto_entrada") or "")

    extra_derogar = ""
    extra_descartar = ""
    if "cerebro" in a.lower() and ("inmediat" in b.lower() or "sin esperar" in b.lower()):
        extra_derogar = (
            "\n\nEn la práctica, el bot sería **más agresivo**: dispararía con NETO ≥ 0.5% "
            "sin pasar por la consola del Cerebro del Árbitro. Ganas velocidad; pierdes la "
            "capa de confirmación visual antes de cada disparo."
        )
        extra_descartar = (
            "\n\nEn la práctica, **nada cambia** respecto a lo que aprobaste en la unidad anterior: "
            "sigue obligatorio el monitor DIF | SLIP | NETO antes de ejecutar. La variante "
            "«disparo inmediato al 0.5%» queda archivada y no entra al manual."
        )

    return f"""---

### Tus tres caminos posibles

Lee cada opción con calma. **Solo una** cierra el ticket y desbloquea la rama `{etiqueta}`.

---

#### 1 · Derogar A — adoptar la idea nueva (Opción B)

**Qué significa:** le dices al sistema que la ley vieja en `{frag}` **ya no manda**, y que la **Opción B** pasa a ser la regla oficial.

**Qué hace el pipeline después:** el ticket se cierra, se carga la Opción B en La Licuadora con `[DECISIÓN OPERATIVA]` y, cuando tú proceses de nuevo, el Analista intentará **escribir esa nueva ley** en el Códice en lugar de la anterior.{extra_derogar}

**Cuándo tiene sentido:** si revisaste la Opción B abajo y concluyes que **esa** es la filosofía que quieres para el bot a partir de ahora.

---

#### 2 · Descartar B — mantener el Códice tal cual (Opción A)

**Qué significa:** la ley que **ya está** en `{frag}` **se queda intacta**. La idea conflictiva se **tira**; no entra al manual.

**Qué hace el pipeline después:** el ticket se cierra, la rama `{etiqueta}` se desbloquea y el bot sigue obedeciendo **solo** la Opción A. No hay re-procesamiento obligatorio.{extra_descartar}

**Cuándo tiene sentido:** si la ingesta fue una prueba, un borrador o simplemente **no** quieres cambiar la regla que acabas de consolidar.

---

#### 3 · Excepción — conviven con un matiz que tú documentas

**Qué significa:** no eliges ganador absoluto entre A y B. En su lugar, **documentas cuándo aplica cada una** en el campo de notas (por ejemplo: «En paper trading usar B; en cuenta real mantener A» o «B solo si NETO > 1%»).

**Qué hace el pipeline después:** el ticket se cierra y la rama se desbloquea, pero **ninguna opción se promueve sola** al Códice. Tú (o una ingesta posterior bien redactada) debes plasmar el matiz en una regla unificada.

**Cuándo tiene sentido:** cuando **ambas** ideas tienen valor en **contextos distintos** y quieres dejar constancia antes de redactar la ley final.

---

### Cómo ordenarlo

En el panel usa los botones, o en el chat escribe: **derogar A**, **descartar B** o **excepción**. Si eliges excepción, escribe el matiz en las notas antes de confirmar."""


def construir_briefing_tribunal(ticket: dict[str, Any]) -> str:
    """
    Informe legible y desarrollado para el Monarca.
    Sin JSON ni stacktrace (eso vive en diagnostico_cursor.md).
    """
    if not ticket:
        return (
            "Hay un conflicto pendiente pero no encontré el ticket en el índice. "
            "Abre el expander **Tribunal · tickets pendientes** más abajo."
        )

    a = _limpiar_cita(ticket.get("opcion_a") or "(sin extracto del Códice)")
    b = _limpiar_cita(ticket.get("opcion_b") or ticket.get("texto_entrada") or "(sin idea nueva)")
    frag = ticket.get("fragmento") or "manual_v2/"
    etiqueta = ticket.get("etiqueta") or "#General"
    temporal = _linea_temporal(ticket.get("meta_temporal"))
    archivo_ticket = ticket.get("archivo") or "?"

    return f"""## Tribunal — explicación del choque

**Rama pausada:** {etiqueta}  
**Ticket:** `{archivo_ticket}`  
**Fragmento del Códice implicado:** `{frag}`

---

### Por qué el sistema se detuvo

Cuando ingieres texto con `[DECISIÓN OPERATIVA]`, el Analista lo trata como **ley candidata**. Antes de escribir en el manual, compara esa candidata con lo que **ya existe** en el Códice para la misma rama temática.

En este caso encontró **contradicción directa**. Por eso no verás cambios nuevos en `{frag}` hasta que **tú** resuelvas el ticket: el pipeline prefiere **pausar** a mezclar dos reglas opuestas.

---

### ¿Qué chocó exactamente?

{_humanizar_choque(ticket)}

---

### Texto completo de cada versión

Así puedes leerlas lado a lado y decidir con criterio.

**Opción A — Ley actual del Códice** (lo que el bot obedecería hoy si no haces nada)

> {a}

**Opción B — Idea nueva** (lo que intentaste ingresar y chocó)

> {b}

**De dónde salió la Opción B:** {temporal}

---

{_impactos_decision(ticket)}
"""


def construir_aviso_conflicto_consejero(ticket: dict[str, Any] | None) -> str:
    """Mensaje corto para el chat — el briefing largo vive solo en Vista Monarca."""
    if not ticket:
        return (
            "**Conflicto detectado.** Abre **Vista Monarca** arriba: ahí está la explicación "
            "completa y los botones para decidir."
        )
    etiqueta = ticket.get("etiqueta") or "#General"
    return f"""**Conflicto en {etiqueta}** — el Tribunal espera tu decisión.

La explicación desarrollada (qué chocó, texto A vs B e impacto de cada camino) está **solo en Vista Monarca**, justo arriba de este chat, con los botones para resolver.

**No confundas los nombres:**
- **Derogar A** = adoptar la **idea nueva** (Opción B en el briefing)
- **Descartar B** = **mantener** la ley del Códice (Opción A)

Puedes usar esos botones o escribir aquí: *derogar A*, *descartar B* o *excepción*."""


def ticket_desde_estado(state: dict[str, Any]) -> dict[str, Any] | None:
    """Ticket activo desde ideas_etiquetadas o índice de pendientes."""
    for idea in state.get("ideas_etiquetadas") or []:
        if idea.get("modo_conflicto") and idea.get("ticket"):
            return idea["ticket"]
    pend = listar_pendientes(1)
    return pend[0] if pend else None


def limpiar_tribunal() -> None:
    if CONFLICTOS_DIR.exists():
        for f in CONFLICTOS_DIR.iterdir():
            if f.is_file():
                f.unlink()
