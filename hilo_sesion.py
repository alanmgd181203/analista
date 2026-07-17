"""
Buffer de hilo (Thread Buffer) — memoria a corto plazo entre ingestas.

Engrapa respuestas cortas del Monarca («Sí, exacto, aplícalo así») al último
bloque conversacional para que el Juez de Consenso no evalúe frases aisladas.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
HILO_PATH = ROOT / "data" / "hilo_sesion.json"
PREFIJO = "[HILO-SESION]"

HILO_MAX_CHARS = 12_000
HILO_MAX_CHARS_ENGRAPADO = 2_400
ENTRADA_CORTA_MAX = 480
SEPARADOR_HILO = "\n\n--- hilo ---\n\n"

PATRON_APROBACION_MONARCA = re.compile(
    r"(?is)"
    r"(?:^|\n)\s*"
    r"(?:"
    r"s[ií](?:p)?[,.\s]+(?:exacto|correcto|as[ií]|dale|va)|"
    r"(?:ok|vale|perfecto|de acuerdo|aprobado|confirmo)[,.\s]+|"
    r"(?:exacto|correcto)[,.\s]+(?:aplica|aplicar|as[ií])|"
    r"aplica(?:r)?(?:lo)?\s+as[ií]|"
    r"(?:as[ií]|queda)\s+(?:queda\s+)?as[ií]|"
    r"hazlo\s+as[ií]|"
    r"(?:s[ií]|ok),?\s*(?:exacto|aplica)"
    r")"
)


def _log(msg: str, on_progreso: Callable[[str], None] | None = None) -> None:
    linea = f"{PREFIJO} {msg}"
    if on_progreso:
        on_progreso(linea)


def _cargar_estado() -> dict[str, Any]:
    if not HILO_PATH.exists():
        return {}
    try:
        data = json.loads(HILO_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _guardar_estado(estado: dict[str, Any]) -> None:
    HILO_PATH.parent.mkdir(parents=True, exist_ok=True)
    HILO_PATH.write_text(
        json.dumps(estado, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def limpiar_hilo_sesion() -> None:
    if HILO_PATH.exists():
        HILO_PATH.unlink()


def reset_buffer_hilo_sesion(
    *,
    preservar_cursor: bool = True,
    preservar_encadenamiento_v4: bool = False,
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    """
    Purga el buffer conversacional entre unidades de cola.
    Preserva cursor documental (Columna 2).
    Con preservar_encadenamiento_v4 solo mantiene hints V4 (pregunta_cierre / contexto IA),
    nunca ultimo_bloque acumulado (anti bola de nieve).
    """
    estado = _cargar_estado()
    cursor = estado.get("cursor_documento") if preservar_cursor else None
    nuevo: dict[str, Any] = {}
    if cursor:
        nuevo["cursor_documento"] = cursor
    if preservar_encadenamiento_v4:
        for clave in (
            "ultima_pregunta_cierre_ia",
            "ultimo_contexto_ia",
            "ultima_etiqueta_hint",
        ):
            if estado.get(clave):
                nuevo[clave] = estado[clave]
    _guardar_estado(nuevo)
    _log(
        "Buffer purgado — unidad aislada"
        + (" · hints V4 encadenamiento preservados" if preservar_encadenamiento_v4 else ""),
        on_progreso,
    )


def es_turno_engrapable_corto(
    texto: str,
    meta_pre_digestor: dict[str, Any] | None = None,
) -> bool:
    """Turno corto apto para encadenar — nunca turnos largos ni conceptos nuevos."""
    t = (texto or "").strip()
    if not t:
        return False
    if len(t) > ENTRADA_CORTA_MAX and not es_aprobacion_monarca(t):
        return False
    meta = meta_pre_digestor or {}
    if es_respuesta_corta_hilo(t) or es_aprobacion_monarca(t):
        return True
    if debe_engrapar_por_perfil_v4(meta) and len(t) <= ENTRADA_CORTA_MAX:
        return True
    return False


def debe_preservar_hilo_encadenamiento(
    meta_cola: dict[str, Any] | None = None,
    *,
    meta_pre_digestor: dict[str, Any] | None = None,
    texto_unidad: str = "",
) -> bool:
    """
    Excepción anti-reset: solo si V5 debe_encadenar Y el turno es corto/engrapado.
    """
    meta_pre = dict(
        meta_pre_digestor
        or (meta_cola or {}).get("meta_pre_digestor")
        or {}
    )
    if not meta_pre:
        return False
    try:
        from triage_consenso import calcular_enrutamiento_v5

        enrut = calcular_enrutamiento_v5(meta_pre)
        if not enrut.get("debe_encadenar"):
            return False
    except ImportError:
        return False
    texto = texto_unidad or str((meta_cola or {}).get("texto_crudo_unidad") or "")
    if not texto:
        texto = str((meta_cola or {}).get("texto") or "")
    return es_turno_engrapable_corto(texto, meta_pre)


def reset_aislamiento_unidad(
    meta_cola: dict[str, Any] | None = None,
    *,
    texto_unidad: str = "",
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    """Guillotina bola de nieve: reset estricto al iniciar cada unidad de ráfaga."""
    preservar_v4 = debe_preservar_hilo_encadenamiento(
        meta_cola,
        texto_unidad=texto_unidad,
    )
    reset_buffer_hilo_sesion(
        preservar_cursor=True,
        preservar_encadenamiento_v4=preservar_v4,
        on_progreso=on_progreso,
    )


def actualizar_cursor_documento(cursor: dict[str, Any]) -> None:
    """Columna 2 — cursor de documento largo en el mismo JSON del hilo."""
    estado = _cargar_estado()
    estado["cursor_documento"] = cursor
    if not estado.get("ultimo_bloque"):
        estado.setdefault("ultima_etiqueta", "#General")
    _guardar_estado(estado)


def leer_cursor_documento() -> dict[str, Any]:
    return dict(_cargar_estado().get("cursor_documento") or {})


def es_respuesta_corta_hilo(texto: str) -> bool:
    t = texto.strip()
    if not t:
        return False
    if es_aprobacion_monarca(t):
        return len(t) <= 900
    nucleo = extraer_nucleo_aprobacion(t)
    return bool(nucleo and len(t) <= ENTRADA_CORTA_MAX)


def es_aprobacion_monarca(texto: str) -> bool:
    t = texto.strip()
    if not t or len(t) > 900:
        return False
    return bool(PATRON_APROBACION_MONARCA.search(t))


def extraer_nucleo_aprobacion(texto: str) -> str:
    """Primera línea/frase de cierre del Monarca (ignora meta-comentarios posteriores)."""
    t = (texto or "").strip()
    if not t:
        return ""
    lineas = [ln.strip() for ln in t.splitlines() if ln.strip()]
    for ln in lineas[:4]:
        if es_aprobacion_monarca(ln):
            return ln
    if es_aprobacion_monarca(t):
        match = PATRON_APROBACION_MONARCA.search(t)
        if match:
            return t[: match.end()].strip().split("\n")[0].strip()
    return ""


def _truncar_bloque(texto: str, max_chars: int = HILO_MAX_CHARS) -> str:
    t = texto.strip()
    if len(t) <= max_chars:
        return t
    return t[-max_chars:]


def _temas_compatibles_engrapado(etiqueta_nueva: str, etiqueta_prev: str) -> bool:
    from monarca_pipeline import es_etiqueta_comodin_prohibida

    if es_etiqueta_comodin_prohibida(etiqueta_nueva) or es_etiqueta_comodin_prohibida(
        etiqueta_prev
    ):
        return True
    return etiqueta_nueva == etiqueta_prev


def debe_engrapar_por_perfil_v4(meta_pre_digestor: dict[str, Any]) -> bool:
    """V5: encadenar solo cuando respuesta/confirmación lo justifican (no si respuesta≈0%)."""
    try:
        from triage_consenso import debe_encadenar_turno_v5

        return debe_encadenar_turno_v5(meta_pre_digestor)
    except ImportError:
        perfil = meta_pre_digestor.get("perfil_intencion") or {}
        from perfil_posibilidad import es_posibilidad, normalizar_perfil_posibilidad

        pnorm = normalizar_perfil_posibilidad(perfil)
        return (
            es_posibilidad(pnorm, "confirmacion_negacion", "verde")
            or es_posibilidad(pnorm, "respuesta", "verde")
            or es_posibilidad(pnorm, "confirmacion_negacion", "amarillo")
            or es_posibilidad(pnorm, "respuesta", "amarillo")
        )


def _engrapar_turno_v4(
    texto_monarca: str,
    meta_pre: dict[str, Any],
    *,
    meta: dict[str, Any],
    on_progreso: Callable[[str], None] | None = None,
    estado: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """Engrapa intervención Monarca a pregunta_cierre / contexto IA del turno previo."""
    buf = estado if estado is not None else _cargar_estado()
    pregunta_prev = str(buf.get("ultima_pregunta_cierre_ia") or "").strip()
    explicacion_prev = str(buf.get("ultimo_contexto_ia") or "").strip()
    ref_meta = str(meta_pre.get("referencia_contexto") or "").strip()
    if ref_meta:
        pregunta_prev = ref_meta

    perfil = meta_pre.get("perfil_intencion") or {}
    from perfil_posibilidad import es_posibilidad, normalizar_perfil_posibilidad

    pnorm = normalizar_perfil_posibilidad(perfil)
    conf_ok = es_posibilidad(pnorm, "confirmacion_negacion", "verde") or es_posibilidad(
        pnorm, "confirmacion_negacion", "amarillo"
    )
    dominante = str(meta_pre.get("intencion_dominante") or "")

    if not pregunta_prev and not explicacion_prev:
        meta["motivo"] = "V4: perfil respuesta/confirmación sin turno IA previo en buffer."
        return texto_monarca, meta

    partes_ctx: list[str] = []
    if pregunta_prev:
        partes_ctx.append(f"[IA · PREGUNTA PREVIA · TURNO ANTERIOR]\n{pregunta_prev}")
    if explicacion_prev:
        partes_ctx.append(
            f"[IA · CONTEXTO PREVIO · TURNO ANTERIOR]\n{explicacion_prev[:1600]}"
        )
    ctx = "\n\n".join(partes_ctx)
    nucleo = extraer_nucleo_aprobacion(texto_monarca) or texto_monarca.strip()[:400]
    engrapado = f"{ctx}{SEPARADOR_HILO}{nucleo}"
    engrapado = _truncar_bloque(engrapado, HILO_MAX_CHARS)

    meta.update(
        {
            "engrapado": True,
            "engrapado_v4": True,
            "nucleo_aprobacion": nucleo,
            "aprobacion_monarca": conf_ok
            or dominante == "confirmacion_negacion"
            or es_aprobacion_monarca(texto_monarca),
            "pregunta_cierre_previa": pregunta_prev[:500],
            "motivo": (
                "V4 Analista: Monarca respuesta/confirmación engrapada a "
                "pregunta_cierre del turno anterior."
            ),
            "chars_total": len(engrapado),
        }
    )
    _log(
        f"V4 engrapado · conf={pnorm.get('confirmacion_negacion')} · «{nucleo[:40]}…» + ctx IA previo",
        on_progreso,
    )
    return engrapado, meta


def registrar_turno_v4_en_buffer(
    meta_pre_digestor: dict[str, Any] | None,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    """Persiste pregunta_cierre y explicación IA para encadenar el siguiente turno."""
    meta = meta_pre_digestor or {}
    if not (meta.get("masticador_v4") or meta.get("supervisores")):
        return
    radio = meta.get("radiografia_ia") or {}
    pregunta = str(radio.get("pregunta_cierre") or "").strip()
    explicacion = str(radio.get("explicacion_util") or "").strip()
    if not pregunta and not explicacion:
        return

    estado = _cargar_estado()
    if pregunta:
        estado["ultima_pregunta_cierre_ia"] = pregunta[:800]
    if explicacion:
        estado["ultimo_contexto_ia"] = explicacion[:2400]
    temas = meta.get("temas_preliminares") or []
    if temas:
        estado["ultima_etiqueta_hint"] = temas[0]
    _guardar_estado(estado)
    _log(
        f"V4 buffer turno · pregunta={len(pregunta)} · explicación={len(explicacion)} chars",
        on_progreso,
    )


def preparar_texto_con_hilo(
    texto_nuevo: str,
    *,
    on_progreso: Callable[[str], None] | None = None,
    estado: dict[str, Any] | None = None,
    meta_cola: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    """
    Si la entrada es corta/aprobación — o perfil V4 respuesta/confirmación —,
    engrapa al contexto previo del hilo.
    Retorna (texto_para_triage, meta_hilo).
    """
    from monarca_pipeline import PATRON_DECISION_OPERATIVA, inferir_etiqueta_por_contenido

    nuevo = (texto_nuevo or "").strip()
    meta_pre = dict((meta_cola or {}).get("meta_pre_digestor") or {})
    es_v4 = bool(meta_pre.get("masticador_v4") or meta_pre.get("supervisores"))

    meta: dict[str, Any] = {
        "engrapado": False,
        "entrada_corta": es_respuesta_corta_hilo(nuevo),
        "aprobacion_monarca": es_aprobacion_monarca(nuevo),
        "texto_nuevo": nuevo,
        "modo_cola": bool(meta_cola),
        "pre_digestor_v4": es_v4,
    }
    if es_v4 and meta_pre:
        meta["perfil_intencion"] = dict(meta_pre.get("perfil_intencion") or {})
        meta["intencion_dominante"] = meta_pre.get("intencion_dominante") or ""
        meta["radiografia_ia"] = dict(meta_pre.get("radiografia_ia") or {})

    if not nuevo:
        from memoria_temporal import enriquecer_meta_hilo

        return nuevo, enriquecer_meta_hilo(meta)

    if es_v4 and debe_engrapar_por_perfil_v4(meta_pre):
        engrapado, meta_v4 = _engrapar_turno_v4(
            nuevo,
            meta_pre,
            meta=meta,
            on_progreso=on_progreso,
            estado=estado,
        )
        from memoria_temporal import enriquecer_meta_hilo

        return engrapado, enriquecer_meta_hilo(meta_v4)

    if es_v4 and meta_pre:
        try:
            from triage_consenso import calcular_enrutamiento_v5

            enrut = calcular_enrutamiento_v5(meta_pre)
            if enrut.get("modo_aislamiento"):
                meta["motivo"] = "V5: turno aislado (respuesta≈0%) — sin encadenar."
                meta["modo_aislamiento"] = True
        except ImportError:
            pass

    if meta_cola:
        lote = dict((meta_cola or {}).get("lote_tematico") or {})
        if lote.get("continua_lote"):
            meta["lote_tematico"] = lote
            meta["motivo"] = (
                f"Lote temático {lote.get('posicion')}/{lote.get('tamano_lote')} "
                f"· banda S3 (metadata) — buffer NO se arrastra por continua_lote."
            )
        else:
            meta["motivo"] = "Cola secuencial — primera unidad del lote temático."
        if SEPARADOR_HILO in nuevo and es_aprobacion_monarca(
            nuevo.split(SEPARADOR_HILO)[-1].strip()
        ):
            cierre = nuevo.split(SEPARADOR_HILO)[-1].strip()
            meta.update(
                {
                    "engrapado": True,
                    "aprobacion_monarca": True,
                    "nucleo_aprobacion": extraer_nucleo_aprobacion(cierre) or cierre,
                    "motivo": "Aprobación Monarca dentro de la misma unidad de cola.",
                }
            )
        if not lote.get("continua_lote"):
            from memoria_temporal import enriquecer_meta_hilo

            return nuevo, enriquecer_meta_hilo(meta)

    if SEPARADOR_HILO in nuevo:
        cierre = nuevo.split(SEPARADOR_HILO)[-1].strip()
        if es_aprobacion_monarca(cierre):
            meta.update(
                {
                    "engrapado": True,
                    "aprobacion_monarca": True,
                    "nucleo_aprobacion": extraer_nucleo_aprobacion(cierre) or cierre,
                    "motivo": "Bloque engrapado por segmentador (Columna 1).",
                }
            )
            from memoria_temporal import enriquecer_meta_hilo

            return nuevo, enriquecer_meta_hilo(meta)

    if PATRON_DECISION_OPERATIVA.search(nuevo) and len(nuevo) > 80:
        meta["motivo"] = "Decisión operativa explícita — sin engrapar."
        from memoria_temporal import enriquecer_meta_hilo

        return nuevo, enriquecer_meta_hilo(meta)

    buf = estado if estado is not None else _cargar_estado()
    previo = (buf.get("ultimo_bloque") or "").strip()
    if not previo:
        meta["motivo"] = "Sin buffer previo."
        from memoria_temporal import enriquecer_meta_hilo

        return nuevo, enriquecer_meta_hilo(meta)

    if not meta["entrada_corta"] or not meta["aprobacion_monarca"]:
        meta["motivo"] = "Sin aprobación Monarca explícita — no engrapar."
        from memoria_temporal import enriquecer_meta_hilo

        return nuevo, enriquecer_meta_hilo(meta)

    etiqueta_nueva = inferir_etiqueta_por_contenido(nuevo) or "#General"
    etiqueta_prev = buf.get("ultima_etiqueta") or "#General"
    if not _temas_compatibles_engrapado(etiqueta_nueva, etiqueta_prev):
        meta["motivo"] = "Tema distinto — no engrapar respuesta corta."
        from memoria_temporal import enriquecer_meta_hilo

        return nuevo, enriquecer_meta_hilo(meta)

    if len(previo) > HILO_MAX_CHARS_ENGRAPADO:
        meta["motivo"] = (
            f"Buffer previo ({len(previo)} chars) excede límite de engrapado "
            f"({HILO_MAX_CHARS_ENGRAPADO}) — no engrapar."
        )
        from memoria_temporal import enriquecer_meta_hilo

        return nuevo, enriquecer_meta_hilo(meta)

    nucleo = extraer_nucleo_aprobacion(nuevo) or nuevo.strip()[:220]
    meta["nucleo_aprobacion"] = nucleo
    engrapado = f"{previo}{SEPARADOR_HILO}{nucleo}"
    engrapado = _truncar_bloque(engrapado)
    meta.update(
        {
            "engrapado": True,
            "motivo": "Respuesta corta engrapada al hilo de sesión.",
            "chars_previo": len(previo),
            "chars_total": len(engrapado),
        }
    )
    _log(
        f"Engrapado · «{nucleo[:48]}…» + {len(previo)} → {len(engrapado)} chars",
        on_progreso,
    )
    from memoria_temporal import enriquecer_meta_hilo

    return engrapado, enriquecer_meta_hilo(meta)


def registrar_hilo_post_proceso(
    *,
    texto_nuevo: str,
    texto_evaluado: str,
    triage: dict[str, Any] | None = None,
    meta_hilo: dict[str, Any] | None = None,
    meta_cola: dict[str, Any] | None = None,
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    """Actualiza el buffer tras una corrida exitosa de la tubería."""
    nuevo = (texto_nuevo or "").strip()
    evaluado = (texto_evaluado or nuevo).strip()
    if not evaluado and not nuevo:
        return

    triage = triage or {}
    meta = meta_hilo or {}
    meta_pre = dict((meta_cola or {}).get("meta_pre_digestor") or {})
    registrar_turno_v4_en_buffer(meta_pre, on_progreso=on_progreso)

    if meta.get("modo_cola") or meta_cola:
        fragmento = (nuevo or evaluado).strip()
        # Anti bola de nieve: nunca acumular unidades completas en ultimo_bloque.
        bloque = _truncar_bloque(fragmento)
    elif meta.get("engrapado") and meta.get("nucleo_aprobacion"):
        previo = evaluado.split(SEPARADOR_HILO)[0].strip()
        bloque = _truncar_bloque(
            f"{previo}{SEPARADOR_HILO}{meta['nucleo_aprobacion'].strip()}"
        )
    else:
        bloque = _truncar_bloque(evaluado)

    previo_estado = _cargar_estado()
    estado = {
        "ultimo_bloque": bloque,
        "ultima_etiqueta": triage.get("etiqueta") or "#General",
        "ultimo_estado": triage.get("estado") or "",
        "autoridad_cierre": triage.get("autoridad_cierre") or "",
        "actualizado_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "chars": len(bloque),
    }
    if previo_estado.get("cursor_documento"):
        estado["cursor_documento"] = previo_estado["cursor_documento"]
    _guardar_estado(estado)
    _log(
        f"Buffer actualizado · {estado['chars']} chars · `{estado['ultima_etiqueta']}`",
        on_progreso,
    )


def leer_hilo_sesion() -> dict[str, Any]:
    return _cargar_estado()
