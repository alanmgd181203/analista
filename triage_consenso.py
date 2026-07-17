"""
Triage de Consenso — routing semántico Track A (producción) vs Track B (sandbox).

Evalúa el bloque documental completo (Q&A, plática, reglas) y decide destino
por consenso operativo, no por quién habló primero. Regex solo aporta pistas.
"""

from __future__ import annotations

import json
import re
import hashlib
import time
from collections.abc import Callable
from typing import Any

import requests

from monarca_modelos import modelo_director

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_TIMEOUT = 60
OLLAMA_TRIAGE_REINTENTOS = 3
OLLAMA_TRIAGE_REINTENTO_PAUSA_S = 0.6
PREFIJO = "[TRIAGE-CONSENSO]"

_MIN_CHARS_DEDUP = 48


def deduplicar_parrafos_crudos(texto: str) -> str:
    """
    Pre-limpieza nivel cero: elimina párrafos duplicados exactos (hash normalizado).
    Ahorra tokens y evita destilar dos veces el mismo bloque conversacional.
    """
    t = (texto or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not t:
        return t
    bloques = re.split(r"\n\s*\n", t)
    vistos: set[str] = set()
    salida: list[str] = []
    omitidos = 0
    for bloque in bloques:
        crudo = bloque.strip()
        if not crudo:
            continue
        if len(crudo) < _MIN_CHARS_DEDUP:
            salida.append(crudo)
            continue
        norm = re.sub(r"\s+", " ", crudo).strip().lower()
        huella = hashlib.sha256(norm.encode("utf-8")).hexdigest()
        if huella in vistos:
            omitidos += 1
            continue
        vistos.add(huella)
        salida.append(crudo)
    if omitidos:
        _log(f"Pre-limpieza · {omitidos} párrafo(s) duplicado(s) eliminado(s).")
    return "\n\n".join(salida)


ESTADO_EXPLORACION = "EXPLORACION"
ESTADO_CONSENSO_PARCIAL = "CONSENSO_PARCIAL"
ESTADO_REGLA_CERRADA = "REGLA_CERRADA"
ESTADO_CONFLICTO_DETECTADO = "CONFLICTO_DETECTADO"
ESTADO_AMBIGUO = "AMBIGUO"
ESTADOS_VALIDOS = frozenset(
    {
        ESTADO_EXPLORACION,
        ESTADO_CONSENSO_PARCIAL,
        ESTADO_REGLA_CERRADA,
        ESTADO_CONFLICTO_DETECTADO,
        ESTADO_AMBIGUO,
    }
)

PATRON_CIERRE_DISENO_ABIERTO = re.compile(
    r"¿(?:te gustar[ií]a|quieres que|diseñemos|empezamos por definir|qu[eé] te parece si)",
    re.I,
)
PATRON_SOLICITUD_OPINION = re.compile(
    r"(?:^|\n)\s*[^?\n]{0,120}\bopiniones\s*\??\s*$",
    re.I | re.M,
)
PATRON_HIPOTESIS_NO_CERRADA = re.compile(
    r"\b(?:creo|crees|podr[ií]a|quiz[aá]|tal vez|masomenos|m[aá]s o menos|"
    r"sin cerrar|por probar|tentativ|hip[oó]tesis|opiniones)\b",
    re.I,
)
PATRON_MOTIVO_EXPLORATORIO = re.compile(
    r"\b(?:explorator(?:ia|io|ias|ios)|opini[oó]n(?:es)?|"
    r"no hay regla ejecutable|sin regla ejecutable|sin cierre(?: explícito)?|"
    r"brainstorm|no (?:es|hay) (?:una )?regla(?: cerrada| ejecutable)?|"
    r"sugerencia(?:s)?(?: ia)?(?: sin validar)?|"
    r"pl[aá]tica(?: exploratoria)?|pregunta(?:s)? abierta(?:s)?)\b",
    re.I,
)
PATRON_CIERRE_MONARCA = re.compile(
    r"(?im)"
    r"(?:^|\n)\s*"
    r"(?:"
    r"\[(?:DECISIÓN|DECISION)\s+OPERATIVA\]|"
    r"(?:nunca|jam[aá]s|prohibido)\b|"
    r"aplica(?:r)?(?:lo)?\s+as[ií]|"
    r"(?:as[ií]|queda)\s+as[ií]|"
    r"hazlo\s+as[ií]|"
    r"queda\s+(?:cerrado|as[ií])|"
    r"(?:s[ií]|ok)[,.\s]+(?:exacto|aplica|as[ií])"
    r")"
)

AUTORIDAD_MONARCA = "monarca"
AUTORIDAD_IA = "ia"
AUTORIDAD_NINGUNA = "ninguna"
AUTORIDAD_DECISION = "decision_operativa"


def _log(msg: str, on_progreso: Callable[[str], None] | None = None) -> None:
    linea = f"{PREFIJO} {msg}"
    if on_progreso:
        on_progreso(linea)


def _llamar_ollama(prompt: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=OLLAMA_TIMEOUT)
    response.raise_for_status()
    return response.json().get("response", "").strip()


def _resumen_anclaje(anclaje: dict) -> str:
    partes: list[str] = []
    etiqueta = anclaje.get("etiqueta") or "#General"
    partes.append(f"Etiqueta inferida: {etiqueta}")
    sb = anclaje.get("mejor_sandbox")
    if sb:
        partes.append(
            f"Sandbox ({sb.get('similitud', 0):.2f}): "
            f"{(sb.get('texto') or '')[:280]}…"
        )
    prod = anclaje.get("mejor_produccion")
    if prod:
        partes.append(
            f"Códice ({prod.get('similitud', 0):.2f}): "
            f"{(prod.get('texto') or '')[:280]}…"
        )
    if not sb and not prod:
        partes.append("Sin anclaje vectorial previo en Códice ni sandbox.")
    return "\n".join(partes)


UMBRAL_RESPUESTA_MARGINAL_V5 = 5.0
UMBRAL_CONFIRMACION_ENGRAPADO_V5 = 50.0


def _dominante_desde_perfil(perfil: dict[str, Any]) -> str:
    from perfil_posibilidad import dominante_hint

    return dominante_hint(perfil)


def debe_encadenar_turno_v5(meta_pre_digestor: dict[str, Any]) -> bool:
    """
    V5: encadenar si respuesta/confirmación son verdes o amarillos (revisar).
    Ambos rojos → turno aislado.
    """
    if not meta_pre_digestor:
        return False
    from perfil_posibilidad import POS_ROJO, es_posibilidad, normalizar_perfil_posibilidad

    perfil = normalizar_perfil_posibilidad(
        meta_pre_digestor.get("perfil_intencion") or {}
    )
    resp = perfil.get("respuesta", POS_ROJO)
    conf = perfil.get("confirmacion_negacion", POS_ROJO)
    if resp == POS_ROJO and conf == POS_ROJO:
        return False
    if es_posibilidad(perfil, "confirmacion_negacion", "verde"):
        return True
    if es_posibilidad(perfil, "respuesta", "verde"):
        return True
    if es_posibilidad(perfil, "confirmacion_negacion", "amarillo"):
        return True
    if es_posibilidad(perfil, "respuesta", "amarillo"):
        return True
    dominante = str(
        meta_pre_digestor.get("intencion_dominante") or _dominante_desde_perfil(perfil)
    )
    if dominante == "confirmacion_negacion" and conf != POS_ROJO:
        return True
    if dominante == "respuesta" and resp != POS_ROJO:
        return True
    ra = str(meta_pre_digestor.get("responde_a") or "").strip().lower()
    return ra == "pregunta_anterior" and resp != POS_ROJO


_PATRON_PREGUNTA_MONARCA = re.compile(
    r"(?:"
    r"^\s*¿|"
    r"\?\s*$|"
    r"te parece si|"
    r"qu[eé] te parece|"
    r"podr[ií]amos|"
    r"empezamos por|"
    r"cu[aá]nto[s]? |"
    r"cu[aá]l(?:es)? |"
    r"c[oó]mo "
    r")",
    re.I | re.M,
)

_PATRON_ORDEN_MONARCA = re.compile(
    r"(?:"
    r"as[ií] ser[aá]|"
    r"(?<![\w])debe ser(?!\s+mucho)|"
    r"siempre |"
    r"nunca |"
    r"cada hora|"
    r"usa solo|"
    r"implementa(?:r)? |"
    r"pon(?:er)? en producci[oó]n|"
    r"exacto,?\s+dale|"
    r"s[ií],?\s+as[ií]"
    r")",
    re.I,
)

_PATRON_ORDEN_CALIDATIVO = re.compile(
    r"nos\s+debe\s+(?:de\s+)?ser\s+mucho|debe\s+ser\s+mucho",
    re.I,
)

_PATRON_CONFIRMACION_NEGACION_CORTA = re.compile(
    r"(?is)^\s*(?:"
    r"no,?\s+(?:solo|solamente|mejor|prefiero|ser[ií]a|seria)|"
    r"s[ií],?\s+(?:solo|solamente|as[ií]|dale|exacto|correcto|prefiero|mejor)|"
    r"no\s+(?:quiero|hace\s+falta|es\s+necesario|aplica)|"
    r"(?:ok|vale|de\s+acuerdo|confirmo|exacto|correcto)\b"
    r")"
)


def _texto_es_confirmacion_o_negacion_corta(texto: str) -> bool:
    """Negación/confirmación breve del Monarca («No, solo un %…», «Sí, dale»)."""
    t = (texto or "").strip()
    if not t or len(t) > 900:
        return False
    primera = t.split("\n", 1)[0].strip()
    if _PATRON_CONFIRMACION_NEGACION_CORTA.search(primera):
        return True
    try:
        from hilo_sesion import es_aprobacion_monarca, es_respuesta_corta_hilo

        if es_aprobacion_monarca(primera) and len(primera) <= 480:
            return True
        if len(t) <= 480 and es_respuesta_corta_hilo(t):
            return True
    except ImportError:
        pass
    return False


def _orden_monarca_firme(arq: str) -> bool:
    """Orden Monarca operativa — excluye matices cualitativos («nos debe ser mucho»)."""
    if not arq or arq.rstrip().endswith("?"):
        return False
    if _PATRON_ORDEN_CALIDATIVO.search(arq):
        return False
    return bool(_PATRON_ORDEN_MONARCA.search(arq))


def _texto_intervencion_monarca(meta: dict[str, Any]) -> str:
    voces = meta.get("voces") or {}
    arq = str(voces.get("texto_arquitecto") or "").strip()
    limpio = str(meta.get("texto_arquitecto_limpio") or "").strip()
    return limpio or arq


def _texto_turno_completo(meta: dict[str, Any]) -> str:
    """Monarca + IA del turno — para peso táctico cuando la pregunta es corta."""
    voces = meta.get("voces") or {}
    arq = _texto_intervencion_monarca(meta)
    ia = str(voces.get("texto_ia") or "").strip()
    radio = dict(meta.get("radiografia_ia") or {})
    explicacion = str(radio.get("explicacion_util") or "").strip()
    partes: list[str] = []
    if arq:
        partes.append(arq)
    if ia:
        partes.append(ia)
    elif explicacion and explicacion not in arq:
        partes.append(explicacion)
    return "\n\n".join(partes)


def evaluar_intervencion_monarca_v5(
    meta_pre_digestor: dict[str, Any] | None,
    *,
    meta_hilo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Lee la intervención Monarca (S1) con apoyo S2 y hilo — no decide solo por %.
    Retorna tipo, destino sugerido (codice/compostera) y motivo.
    """
    meta = meta_pre_digestor or {}
    arq = _texto_intervencion_monarca(meta)
    if not arq:
        return {"tipo": "sin_voz", "destino": None, "motivo": ""}

    if _marcadores_exploracion_monarca(meta):
        return {
            "tipo": "exploracion_narrativa",
            "destino": "compostera",
            "motivo": (
                "Monarca: narrativa exploratoria — Compostera hasta cierre explícito."
            ),
        }

    from hilo_sesion import es_aprobacion_monarca
    from monarca_pipeline import PATRON_DECISION_OPERATIVA, _bloque_tiene_regla_cerrada

    perfil = dict(meta.get("perfil_intencion") or {})
    dominante = str(
        meta.get("intencion_dominante") or _dominante_desde_perfil(perfil)
    )
    encadenar = debe_encadenar_turno_v5(meta)
    meta_h = meta_hilo or {}
    engrapado = bool(meta_h.get("engrapado") or meta_h.get("engrapado_v4"))
    responde_a = str(meta.get("responde_a") or "").strip().lower()

    if PATRON_DECISION_OPERATIVA.search(arq) or _bloque_tiene_regla_cerrada(arq):
        return {
            "tipo": "orden_cerrada",
            "destino": "codice",
            "motivo": "Monarca: decisión operativa o regla cerrada (lectura literal).",
        }

    if (
        "?" in arq
        and _PATRON_PREGUNTA_MONARCA.search(arq)
        and not _bloque_tiene_regla_cerrada(arq)
    ):
        radio = dict(meta.get("radiografia_ia") or {})
        voces = meta.get("voces") or {}
        tiene_ia = bool(
            str(radio.get("explicacion_util") or "").strip()
            or str(voces.get("texto_ia") or "").strip()
        )
        return {
            "tipo": "pregunta_abierta",
            "destino": "compostera",
            "motivo": (
                "Monarca: pregunta abierta"
                + (
                    " — explicación IA en el turno; no es ley del árbol."
                    if tiene_ia
                    else " — exploración, no es ley del árbol."
                )
            ),
        }

    if dominante == "pregunta" and "?" in arq:
        return {
            "tipo": "pregunta_abierta",
            "destino": "compostera",
            "motivo": "Monarca: perfil pregunta + interrogante en la voz del Arquitecto.",
        }

    if _orden_monarca_firme(arq):
        return {
            "tipo": "orden_cerrada",
            "destino": "codice",
            "motivo": "Monarca: indicación u orden sin interrogante abierto.",
        }

    if encadenar or engrapado or responde_a == "pregunta_anterior":
        if dominante in ("respuesta", "confirmacion_negacion") or es_aprobacion_monarca(arq):
            tipo = "confirmacion" if dominante == "confirmacion_negacion" else "respuesta_encadenada"
            if es_aprobacion_monarca(arq) and tipo != "respuesta_encadenada":
                tipo = "confirmacion"
            return {
                "tipo": tipo,
                "destino": "codice",
                "motivo": (
                    "Monarca: respuesta/confirmación encadenada al turno anterior "
                    f"(S2={dominante}, hilo={'sí' if engrapado else 'perfil'})."
                ),
            }

    if _texto_es_confirmacion_o_negacion_corta(arq):
        return {
            "tipo": "confirmacion",
            "destino": "codice",
            "motivo": (
                "Monarca: confirmación/negación breve con parámetro operativo "
                f"(S2={dominante or 'lectura literal'})."
            ),
        }

    return {"tipo": "indeterminado", "destino": None, "motivo": ""}


def aplicar_lectura_contenido_v5(
    enrut: dict[str, Any],
    meta_pre_digestor: dict[str, Any] | None,
    *,
    meta_hilo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Corrobora o corrige destino V5 leyendo la intervención Monarca."""
    out = dict(enrut)
    meta = meta_pre_digestor or {}
    lectura = evaluar_intervencion_monarca_v5(meta_pre_digestor, meta_hilo=meta_hilo)
    if meta.get("maletin_efimero") and not meta.get("regla_cerrada_autorizada"):
        if lectura.get("destino") == "codice" and lectura.get("tipo") == "orden_cerrada":
            lectura = dict(lectura)
            lectura["destino"] = "compostera"
            lectura["motivo"] = (
                "Maletín efímero — exploración en sandbox hasta cierre explícito del Monarca."
            )
    out["lectura_monarca"] = lectura
    if lectura.get("tipo") and lectura["tipo"] != "indeterminado":
        out["tipo_intervencion_monarca"] = lectura["tipo"]

    pre_et = str((meta_pre_digestor or {}).get("pre_etiqueta") or "")
    estrategica = (
        out.get("idea_estrategica_madura")
        or (meta_pre_digestor or {}).get("idea_estrategica_madura")
        or out.get("pase_vip_estrategico")
    )
    lectura_tipo = str(lectura.get("tipo") or "")
    destino_firme_codice = (
        estrategica
        or out.get("tie_breaker_tactico")
        or out.get("brujula_utopica")
        or (
            lectura_tipo == "orden_cerrada"
            and lectura.get("destino") == "codice"
            and _codice_autorizado_por_monarca(meta, meta_hilo=meta_hilo)
        )
    )
    hint_lluvia = pre_et == "LLUVIA_IDEAS" or bool(out.get("hint_lluvia_compostera"))
    if hint_lluvia and not destino_firme_codice:
        if out.get("destino_preferente") == "codice":
            out["destino_preferente"] = "compostera"
            out.pop("tie_breaker_tactico", None)
            out.pop("idea_estrategica_madura", None)
            out.pop("pase_vip_estrategico", None)
        if out.get("destino_preferente") != "codice":
            out["destino_preferente"] = "compostera"
            out["veto_codice_lluvia"] = True
            if not str(out.get("motivo") or "").startswith("Pre-etiqueta LLUVIA"):
                out["motivo"] = (
                    "Hint LLUVIA_IDEAS — exploración; Compostera salvo cierre Monarca/VIP/brújula."
                )
            return out

    if out.get("tie_breaker_tactico") and out.get("destino_preferente") == "codice":
        return out

    dest = lectura.get("destino")
    if not dest or not lectura.get("motivo"):
        return out

    actual = out.get("destino_preferente")
    if dest == "compostera" and actual == "codice":
        out["destino_preferente"] = "compostera"
        out["corregido_por_contenido"] = True
        out.pop("idea_estrategica_madura", None)
        out.pop("pase_vip_estrategico", None)
        out["motivo"] = (
            f"{lectura['motivo']} (V5: perfil S2 sugirió árbol — anulado por lectura Monarca)."
        )
    elif dest == "codice" and actual in ("compostera", "neutral"):
        if not _codice_autorizado_por_monarca(meta, meta_hilo=meta_hilo):
            return out
        out["destino_preferente"] = "codice"
        out["corregido_por_contenido"] = True
        prev = (out.get("motivo") or "").strip()
        out["motivo"] = f"{lectura['motivo']} · {prev}".strip(" ·")[:320]
    return out


def calcular_enrutamiento_v5(
    meta_pre_digestor: dict[str, Any] | None,
    *,
    meta_hilo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Semáforo V5: aislamiento, encadenamiento y destino preferente (Compostera vs Códice)."""
    if not meta_pre_digestor:
        return {}
    es_v4 = bool(
        meta_pre_digestor.get("masticador_v4") or meta_pre_digestor.get("supervisores")
    )
    if not es_v4:
        return {}

    perfil = dict(meta_pre_digestor.get("perfil_intencion") or {})
    from perfil_posibilidad import (
        es_posibilidad,
        intenciones_verdes,
        normalizar_perfil_posibilidad,
        requiere_revision_perfil,
    )

    perfil_norm = normalizar_perfil_posibilidad(perfil)
    verdes = intenciones_verdes(perfil_norm)
    dominante = str(
        meta_pre_digestor.get("intencion_dominante") or _dominante_desde_perfil(perfil_norm)
    )
    radio = dict(meta_pre_digestor.get("radiografia_ia") or {})

    enrut: dict[str, Any] = {
        "modo_aislamiento": not debe_encadenar_turno_v5(meta_pre_digestor),
        "debe_encadenar": debe_encadenar_turno_v5(meta_pre_digestor),
        "intencion_dominante": dominante,
        "intenciones_verdes_s2": verdes,
        "requiere_revision_s2": requiere_revision_perfil(perfil_norm),
        "destino_preferente": "neutral",
        "peso_arquitecto": 50,
        "peso_ia_explicacion": 50,
        "radiografia_semantica": True,
    }

    def _ret(parcial: dict[str, Any] | None = None) -> dict[str, Any]:
        base = dict(enrut)
        if parcial:
            base.update(parcial)
        if radio.get("explicacion_util") and base.get("destino_preferente") == "compostera":
            base["texto_ia_principal"] = str(radio["explicacion_util"])[:2000]
        return aplicar_lectura_contenido_v5(
            base,
            meta_pre_digestor,
            meta_hilo=meta_hilo,
        )

    if meta_pre_digestor.get("maletin_efimero"):
        return _ret(
            {
                "destino_preferente": "neutral",
                "peso_arquitecto": 70,
                "peso_ia_explicacion": 30,
                "motivo": (
                    "Cristalización en maletín efímero — analizar prosa; "
                    "código solo contexto de variables (se purga al cerrar)."
                ),
            }
        )

    if meta_pre_digestor.get("atajo_codigo_operativo"):
        return _ret(
            {
                "destino_preferente": "codice",
                "peso_arquitecto": 95,
                "peso_ia_explicacion": 5,
                "motivo": "Código cristalizado → Códice vía Traductor (maletín intacto).",
            }
        )

    if dominante == "basura_irreconocible":
        return _ret(
            {
                "destino_preferente": "compostera",
                "peso_arquitecto": 5,
                "peso_ia_explicacion": 5,
                "motivo": (
                    "Formato irreconocible (S2 colapsó o metadatos pipeline re-ingestados) "
                    "→ Compostera segura."
                ),
            }
        )

    pre_et = str(meta_pre_digestor.get("pre_etiqueta") or "")
    hint_lluvia = pre_et == "LLUVIA_IDEAS"
    if hint_lluvia:
        enrut["hint_lluvia_compostera"] = True

    if _detectar_idea_estrategica_madura(meta_pre_digestor, meta_hilo):
        return _ret(
            {
                "destino_preferente": "codice",
                "idea_estrategica_madura": True,
                "pase_vip_estrategico": True,
                "peso_arquitecto": 90,
                "peso_ia_explicacion": 10,
                "motivo": (
                    "Pase VIP estratégico — regla/decisión operativa madura "
                    "(estrategia cristalizada == código validado)."
                ),
            }
        )

    if _detectar_brujula_codice(meta_pre_digestor, meta_hilo):
        return _ret(
            {
                "destino_preferente": "codice",
                "idea_estrategica_madura": True,
                "pase_vip_estrategico": True,
                "brujula_utopica": True,
                "estado_tiempo_hint": "a_futuro",
                "peso_arquitecto": 85,
                "peso_ia_explicacion": 15,
                "motivo": (
                    "Brújula utópica — visión/roadmap al Códice (estado_tiempo=a_futuro); "
                    "anula veto LLUVIA_IDEAS."
                ),
            }
        )

    if (
        es_posibilidad(perfil_norm, "orden", "verde")
        or es_posibilidad(perfil_norm, "especificacion", "verde")
        or dominante in ("orden", "especificacion")
    ):
        if _codice_autorizado_por_monarca(meta_pre_digestor, meta_hilo=meta_hilo):
            return _ret(
                {
                    "destino_preferente": "codice",
                    "intencion_dominante": dominante,
                    "peso_arquitecto": 88,
                    "peso_ia_explicacion": 12,
                    "motivo": (
                        "S2 orden/especificación + cierre Monarca — Códice "
                        "(hint LLUVIA no bloquea regla cerrada)."
                    ),
                }
            )

    if (
        dominante == "pregunta"
        or es_posibilidad(perfil_norm, "pregunta", "verde")
        or (
            es_posibilidad(perfil_norm, "pregunta", "amarillo")
            and not es_posibilidad(perfil_norm, "idea", "verde")
        )
    ):
        return _ret(
            {
                "destino_preferente": "compostera",
                "peso_arquitecto": 20,
                "peso_ia_explicacion": 80,
                "motivo": (
                    "S2 pregunta — Compostera; intervención Monarca es contexto. "
                    "Códice solo tras confirmación en unidad posterior (ráfaga)."
                ),
            }
        )

    arq_monarca = _texto_intervencion_monarca(meta_pre_digestor)
    if (
        not hint_lluvia
        and arq_monarca
        and not arq_monarca.rstrip().endswith("?")
        and (
            es_posibilidad(perfil_norm, "orden", "verde")
            or es_posibilidad(perfil_norm, "especificacion", "verde")
            or (
                es_posibilidad(perfil_norm, "idea", "verde")
                and dominante in ("orden", "especificacion", "idea")
            )
        )
    ):
        from monarca_pipeline import contenido_es_tactico_operativo

        if _codice_autorizado_por_monarca(meta_pre_digestor, meta_hilo=meta_hilo) or (
            _monarca_cierra_regla_vip(meta_pre_digestor)
            and not _marcadores_exploracion_monarca(meta_pre_digestor)
            and contenido_es_tactico_operativo(arq_monarca)
        ):
            return _ret(
                {
                    "destino_preferente": "codice",
                    "intencion_dominante": dominante,
                    "peso_arquitecto": 85,
                    "peso_ia_explicacion": 15,
                    "tie_breaker_tactico": True,
                    "motivo": (
                        "Monarca táctico/orden cerrado — Códice "
                        "(solo anexo Monarca; IA es contexto)."
                    ),
                }
            )

    if pre_et in ("LEY_OPERATIVA", "CODIGO_CRISTALIZADO"):
        return _ret(
            {
                "destino_preferente": "codice",
                "peso_arquitecto": 90,
                "peso_ia_explicacion": 10,
                "motivo": "Pre-etiqueta operativa → Árbol de Leyes.",
            }
        )

    if (
        dominante == "idea"
        and es_posibilidad(perfil_norm, "idea", "verde")
        and not es_posibilidad(perfil_norm, "pregunta", "verde")
    ):
        return _ret(
            {
                "destino_preferente": "codice",
                "peso_arquitecto": 85,
                "peso_ia_explicacion": 15,
                "motivo": "Idea verde sin pregunta verde → Árbol de Leyes; IA soporte.",
            }
        )

    if dominante in ("confirmacion_negacion", "respuesta") and enrut["debe_encadenar"]:
        conf_fuerte = es_posibilidad(perfil_norm, "confirmacion_negacion", "verde")
        if es_posibilidad(perfil_norm, "pregunta", "verde") and not conf_fuerte:
            return _ret(
                {
                    "destino_preferente": "compostera",
                    "peso_arquitecto": 25,
                    "peso_ia_explicacion": 75,
                    "motivo": (
                        "S2 pregunta verde — confirmación débil no basta para Códice; "
                        "Compostera hasta cierre explícito."
                    ),
                }
            )
        return _ret(
            {
                "destino_preferente": "codice" if conf_fuerte else "neutral",
                "peso_arquitecto": 75,
                "peso_ia_explicacion": 25,
                "motivo": "Respuesta/confirmación engrapada — evaluar cierre sobre contexto IA.",
            }
        )

    arq_conf = _texto_intervencion_monarca(meta_pre_digestor)
    conf_corta = _texto_es_confirmacion_o_negacion_corta(arq_conf)
    conf_verde = es_posibilidad(perfil_norm, "confirmacion_negacion", "verde")
    conf_amarillo = es_posibilidad(perfil_norm, "confirmacion_negacion", "amarillo")
    if conf_corta or conf_verde or (conf_amarillo and enrut["debe_encadenar"]):
        return _ret(
            {
                "destino_preferente": "codice",
                "peso_arquitecto": 80 if (conf_verde or conf_corta) else 70,
                "peso_ia_explicacion": 20 if (conf_verde or conf_corta) else 30,
                "motivo": (
                    "Confirmación/negación Monarca — Códice "
                    "(cierre parametrizado sobre contexto IA previo)."
                ),
            }
        )

    if es_posibilidad(perfil_norm, "idea", "verde") or es_posibilidad(
        perfil_norm, "idea", "amarillo"
    ):
        return _ret(
            {
                "destino_preferente": "compostera",
                "peso_arquitecto": 55,
                "peso_ia_explicacion": 45,
                "motivo": "Exploración / idea mixta → Compostera por defecto seguro.",
            }
        )

    if hint_lluvia:
        return _ret(
            {
                "destino_preferente": "compostera",
                "peso_arquitecto": 60,
                "peso_ia_explicacion": 40,
                "veto_codice_lluvia": True,
                "motivo": (
                    "Hint LLUVIA_IDEAS — exploración / lluvia de ideas; "
                    "Compostera por defecto (sin cierre Monarca)."
                ),
            }
        )

    enrut["motivo"] = "Perfil equilibrado — Analista decide sin sesgo fuerte."
    return _ret()


def v5_requiere_juicio_llm(
    meta_pre_digestor: dict[str, Any] | None,
    enrut: dict[str, Any] | None,
) -> bool:
    """
    Bypass V4 se suspende cuando V5 deja conflicto o señales que el Juez LLM debe resolver.
    Destino V5 firme (compostera/codice) sin conflicto LLUVIA → no invocar Juez LLM.
    """
    meta = meta_pre_digestor or {}
    out = enrut or {}
    destino = out.get("destino_preferente")

    if destino in ("neutral", "", None):
        # Maletín efímero: destino V5 ya fijado (Track B + cristalización); sin Juez LLM.
        if meta.get("maletin_efimero"):
            return False
        return True

    if destino in ("codice", "compostera"):
        if out.get("hint_lluvia_compostera"):
            lectura = evaluar_intervencion_monarca_v5(meta)
            if lectura.get("tipo") == "orden_cerrada":
                return True
            from perfil_posibilidad import es_posibilidad, normalizar_perfil_posibilidad

            perfil = normalizar_perfil_posibilidad(meta.get("perfil_intencion") or {})
            if (
                es_posibilidad(perfil, "orden", "verde")
                or es_posibilidad(perfil, "especificacion", "verde")
                or es_posibilidad(perfil, "vision", "verde")
            ):
                return True
            if out.get("tie_breaker_tactico"):
                return True
        return False

    if out.get("requiere_revision_s2"):
        return True
    if out.get("corregido_por_contenido"):
        return True
    return False


def aplicar_enrutamiento_v5(
    resultado: dict[str, Any],
    *,
    meta_pre_digestor: dict[str, Any] | None,
    pistas: dict[str, Any],
    on_progreso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Aplica sesgo de destino V5 sobre el veredicto del Analista."""
    enrut = calcular_enrutamiento_v5(meta_pre_digestor)
    if not enrut:
        return resultado

    out = dict(resultado)
    out["enrutamiento_v5"] = enrut
    pistas_out = dict(pistas or out.get("pistas") or {})
    pistas_out["enrutamiento_v5"] = enrut
    pistas_out["modo_aislamiento"] = enrut.get("modo_aislamiento")
    out["pistas"] = pistas_out

    destino = enrut.get("destino_preferente")
    radio = (meta_pre_digestor or {}).get("radiografia_ia") or {}
    explicacion_ia = str(radio.get("explicacion_util") or enrut.get("texto_ia_principal") or "")

    if destino == "compostera":
        if out.get("estado") == ESTADO_REGLA_CERRADA and not pistas_out.get(
            "decision_operativa"
        ):
            out["estado"] = ESTADO_EXPLORACION
            out["confianza"] = "media"
            out["extraccion"] = ""
        if explicacion_ia and not (out.get("sintesis_sandbox") or "").strip():
            out["sintesis_sandbox"] = explicacion_ia[:1500]
        out["motivo"] = (
            (out.get("motivo") or "") + f" · V5 → Compostera ({enrut.get('motivo', '')[:80]})"
        ).strip(" ·")[:240]

    elif destino == "codice":
        if (
            enrut.get("peso_arquitecto", 0) >= 80
            and enrut.get("intencion_dominante") != "pregunta"
        ):
            pistas_out["decision_operativa"] = True
            out["pistas"] = pistas_out
        out["motivo"] = (
            (out.get("motivo") or "") + f" · V5 → Códice ({enrut.get('motivo', '')[:80]})"
        ).strip(" ·")[:240]

    _log(
        f"V5 · destino={destino} · aislamiento={enrut.get('modo_aislamiento')} · "
        f"encadenar={enrut.get('debe_encadenar')} · "
        f"pesos A={enrut.get('peso_arquitecto')}/IA={enrut.get('peso_ia_explicacion')}",
        on_progreso,
    )
    return out


def _fusionar_pistas_pre_digestor_v4(
    pistas: dict[str, Any],
    meta_pre_digestor: dict[str, Any] | None,
) -> dict[str, Any]:
    """Inyecta hints V4 del pre-digestor en pistas del Analista Principal."""
    if not meta_pre_digestor:
        return pistas
    es_v4 = bool(
        meta_pre_digestor.get("masticador_v4") or meta_pre_digestor.get("supervisores")
    )
    if not es_v4:
        return pistas

    perfil = dict(meta_pre_digestor.get("perfil_intencion") or {})
    radio = dict(meta_pre_digestor.get("radiografia_ia") or {})
    from perfil_posibilidad import (
        es_posibilidad,
        formatear_perfil_compacto,
        normalizar_perfil_posibilidad,
        resumen_verdes_amarillos,
    )

    pnorm = normalizar_perfil_posibilidad(perfil)
    dominante = str(meta_pre_digestor.get("intencion_dominante") or "")

    pistas = dict(pistas)
    pistas.update(
        {
            "pre_digestor_v4": True,
            "perfil_intencion": pnorm,
            "intencion_dominante": dominante,
            "intencion_arquitecto_hint": meta_pre_digestor.get("intencion_arquitecto"),
            "temas_preliminares": list(meta_pre_digestor.get("temas_preliminares") or []),
            "temas_posibilidad": dict(meta_pre_digestor.get("temas_posibilidad") or {}),
            "intenciones_verdes_s2": list(meta_pre_digestor.get("intenciones_verdes") or []),
            "requiere_revision_s2": bool(meta_pre_digestor.get("requiere_revision_s2")),
            "radiografia_ia_hint": {
                k: v
                for k, v in radio.items()
                if k != "saludo_basura" and v
            },
            "semáforo_s2": formatear_perfil_compacto(pnorm),
            "resumen_s2": resumen_verdes_amarillos(pnorm),
        }
    )
    if es_posibilidad(pnorm, "confirmacion_negacion", "verde") or dominante == "confirmacion_negacion":
        pistas["aprobacion_monarca"] = True
    if es_posibilidad(pnorm, "respuesta", "verde") or dominante == "respuesta":
        pistas["respuesta_a_ia_previa"] = True
    enrut = calcular_enrutamiento_v5(meta_pre_digestor)
    if enrut:
        pistas["enrutamiento_v5"] = enrut
        pistas["modo_aislamiento"] = enrut.get("modo_aislamiento")
        if enrut.get("modo_aislamiento"):
            pistas["respuesta_a_ia_previa"] = False
    if pistas.get("engrapado_v4") or pistas.get("hilo_engrapado"):
        pistas["hilo_engrapado"] = True
    return pistas


def _bloque_v5_para_prompt(meta_pre_digestor: dict[str, Any] | None) -> str:
    if not meta_pre_digestor:
        return ""
    es_v4 = bool(
        meta_pre_digestor.get("masticador_v4") or meta_pre_digestor.get("supervisores")
    )
    if not es_v4:
        return ""
    perfil = meta_pre_digestor.get("perfil_intencion") or {}
    radio = meta_pre_digestor.get("radiografia_ia") or {}
    temas = meta_pre_digestor.get("temas_preliminares") or []
    from perfil_posibilidad import formatear_perfil_posibilidad, resumen_verdes_amarillos

    temas_pos = meta_pre_digestor.get("temas_posibilidad") or {}
    temas_txt = (
        ", ".join(f"{t} ({c})" for t, c in temas_pos.items() if c != "rojo")
        if temas_pos
        else (", ".join(temas) if temas else "(sin hint)")
    )
    return f"""
Metadatos PRE-DIGESTOR V5 (supervisores S1-S3 — hints, no veredicto final):
- semáforo S2 Monarca: {formatear_perfil_posibilidad(perfil)}
- {resumen_verdes_amarillos(perfil)}
- intencion_dominante hint: {meta_pre_digestor.get('intencion_dominante', 'idea')}
- temas S3: {temas_txt}
- radiografia_ia (bisturí SEMÁNTICO — explicacion_util COMPLETA; saludo_basura solo etiqueta):
  explicacion={str(radio.get('explicacion_util') or '')[:220]}…
  cierre={str(radio.get('pregunta_cierre') or '')[:120]}

REGLAS V5 ENRUTAMIENTO:
1. respuesta y confirmación rojas → turno AISLADO (sin encadenar al anterior).
2. pregunta verde/amarillo → **siempre** Compostera; Monarca = contexto; Códice solo tras confirmación posterior.
3. idea verde sin pregunta verde → preferir Códice solo si Monarca cierra (no prosa táctica de la IA).
4. dos verdes S2 → analizar ambas lecturas; amarillo siempre revisar.
5. confirmacion/respuesta verde → evaluar bloque engrapado como cierre al turno IA previo.
   Tie-breaker táctico: **solo anexo Monarca** (nunca turno completo con IA). Prohibido si pregunta verde o hint LLUVIA.
6. pre_etiqueta LLUVIA_IDEAS → **hint** a Compostera (exploración), NO veto absoluto.
   El Analista / Juez LLM decide si el hilo maduró a regla cerrada.
   EXCEPCIONES sin LLM obligatorio: Pase VIP (cierre Monarca), Brújula, tie-breaker táctico,
   S2 orden/especificación verde + orden_cerrada Monarca.

§ PASE VIP ESTRATÉGICO — REGLAS INQUEBRANTABLES (lee S2/S3 antes de decidir):
   CONDICIONANTE S2 (OBLIGATORIO):
   Antes de otorgar cualquier Pase VIP, evalúa tono e intención con el semáforo S2.
   Si el texto es exploratorio, lluvia de ideas, plática teórica, o si la intención
   dominante o verde es `pregunta` o `duda`, el Pase VIP queda ESTRICTAMENTE PROHIBIDO.

   DEFINICIÓN ESTRICTA DE VIP:
   El Pase VIP estratégico NO es para hablar *sobre* una estrategia.
   Solo se otorga a: (a) decisiones arquitectónicas finales cerradas por el Monarca,
   (b) código validado listo para producción, o (c) reglas de negocio inmutables.
   Ante la duda → NO es VIP.

   COSTO DE ERROR:
   Otorgar VIP a exploración colapsa la auditoría e inunda el Códice.
   Sé conservador: preferir Compostera antes que Códice VIP con dudas.

   EXCEPCIÓN A — VIP válido: regla táctica definitiva con cierre Monarca explícito
   (`regla_cerrada_autorizada`) — NUNCA por tono afirmativo de la IA sola.
   EXCEPCIÓN B — BRÚJULA UTÓPICA: visión/roadmap (`estado_tiempo_hint=a_futuro`) → Códice
   como norte estratégico, no como ley operativa.
"""


def _bloque_v4_para_prompt(meta_pre_digestor: dict[str, Any] | None) -> str:
    return _bloque_v5_para_prompt(meta_pre_digestor)


def _recoger_pistas(
    texto: str,
    meta_hilo: dict[str, Any] | None = None,
) -> dict[str, Any]:
    from hilo_sesion import es_aprobacion_monarca
    from monarca_pipeline import (
        PATRON_DECISION_OPERATIVA,
        detectar_platica_pre_codigo,
        es_conversacion_qa,
        tiene_frontera_ia,
    )

    t = texto.strip()
    meta = meta_hilo or {}
    from hilo_sesion import SEPARADOR_HILO

    def _aprobacion_en_bloque(cuerpo: str) -> bool:
        if es_aprobacion_monarca(cuerpo):
            return True
        if SEPARADOR_HILO in cuerpo:
            cierre = cuerpo.split(SEPARADOR_HILO)[-1].strip()
            if es_aprobacion_monarca(cierre):
                return True
        lineas = [ln.strip() for ln in cuerpo.splitlines() if ln.strip()]
        return bool(lineas and es_aprobacion_monarca(lineas[-1]))

    aprobacion = _aprobacion_en_bloque(t) or bool(meta.get("aprobacion_monarca"))
    pistas = {
        "decision_operativa": bool(PATRON_DECISION_OPERATIVA.search(t)),
        "platica_exploratoria": detectar_platica_pre_codigo(t),
        "conversacion_qa": es_conversacion_qa(t),
        "frontera_ia": tiene_frontera_ia(t),
        "pregunta_diseno_abierta": _tiene_pregunta_diseno_abierta(t),
        "apertura_diseno_abierta": _tiene_apertura_diseno_abierta(t),
        "solicitud_opinion": bool(PATRON_SOLICITUD_OPINION.search(t)),
        "hipotesis": bool(PATRON_HIPOTESIS_NO_CERRADA.search(t)),
        "aprobacion_monarca": aprobacion,
        "hilo_engrapado": bool(meta.get("engrapado")) or SEPARADOR_HILO in t,
        "engrapado_v4": bool(meta.get("engrapado_v4")),
    }
    return pistas


def _detectar_autoridad_cierre(
    texto: str,
    pistas: dict[str, Any],
    meta_hilo: dict[str, Any] | None = None,
) -> str:
    """Solo el Monarca (o [DECISIÓN OPERATIVA]) puede cerrar ley; la IA = sugerencia."""
    from monarca_pipeline import _puntaje_voz_arquitecto, _puntaje_voz_ia

    if pistas.get("decision_operativa"):
        return AUTORIDAD_DECISION

    if _bloque_cerrado_conocido(texto):
        return AUTORIDAD_MONARCA

    if pistas.get("aprobacion_monarca"):
        return AUTORIDAD_MONARCA

    if PATRON_CIERRE_MONARCA.search(texto) and not pistas.get("solicitud_opinion"):
        ultima = [ln.strip() for ln in texto.strip().splitlines() if ln.strip()][-3:]
        if any(_puntaje_voz_arquitecto(ln) >= _puntaje_voz_ia(ln) for ln in ultima):
            return AUTORIDAD_MONARCA

    lineas = [ln.strip() for ln in texto.strip().splitlines() if ln.strip()]
    if lineas:
        ultimas = lineas[-8:]
        monarca = sum(
            1
            for ln in ultimas
            if _puntaje_voz_arquitecto(ln) > _puntaje_voz_ia(ln) + 0.08
            and not ln.endswith("?")
        )
        ia = sum(
            1
            for ln in ultimas
            if _puntaje_voz_ia(ln) > _puntaje_voz_arquitecto(ln) + 0.12
        )
        if monarca >= 2 and not pistas.get("pregunta_diseno_abierta"):
            return AUTORIDAD_MONARCA
        if ia >= 3 and monarca == 0:
            return AUTORIDAD_IA

    if (meta_hilo or {}).get("engrapado") and pistas.get("aprobacion_monarca"):
        return AUTORIDAD_MONARCA

    return AUTORIDAD_NINGUNA


def _tiene_apertura_diseno_abierta(texto: str) -> bool:
    lineas = [ln.strip() for ln in texto.strip().splitlines() if ln.strip()]
    for ln in lineas[:4]:
        if PATRON_CIERRE_DISENO_ABIERTO.search(ln):
            return True
    return False


def _tiene_pregunta_diseno_abierta(texto: str) -> bool:
    lineas = [ln.strip() for ln in texto.strip().splitlines() if ln.strip()]
    if not lineas:
        return False
    ventana = lineas[-4:]
    return any(
        ln.endswith("?") and PATRON_CIERRE_DISENO_ABIERTO.search(ln) for ln in ventana
    )


def _extraer_decision_operativa(texto: str) -> str:
    from monarca_pipeline import PATRON_DECISION_OPERATIVA

    match = PATRON_DECISION_OPERATIVA.search(texto)
    if not match:
        return texto.strip()
    return texto[match.start() :].strip()


def _parsear_json_llm(respuesta: str) -> dict | None:
    bloque = respuesta.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", bloque, re.DOTALL | re.I)
    if fence:
        bloque = fence.group(1)
    else:
        match = re.search(r"\{[^{}]*\"estado\"[^{}]*\}", bloque, re.DOTALL | re.I)
        if match:
            bloque = match.group(0)
    try:
        data = json.loads(bloque)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    return data


def _normalizar_estado(raw: str) -> str:
    key = (raw or "").strip().upper().replace(" ", "_")
    if key in ESTADOS_VALIDOS:
        return key
    for pref, dest in (
        ("REGLA", ESTADO_REGLA_CERRADA),
        ("EXPLOR", ESTADO_EXPLORACION),
        ("CONSENSO", ESTADO_CONSENSO_PARCIAL),
        ("CONFLICT", ESTADO_CONFLICTO_DETECTADO),
        ("AMBIG", ESTADO_AMBIGUO),
    ):
        if key.startswith(pref):
            return dest
    return ESTADO_AMBIGUO


def _triage_heuristico(
    texto: str,
    anclaje: dict,
    pistas: dict[str, Any],
) -> dict[str, Any]:
    from monarca_pipeline import (
        contenido_es_tactico_operativo,
        inferir_etiqueta_por_contenido,
    )

    t = texto.strip()
    etiqueta = anclaje.get("etiqueta") or inferir_etiqueta_por_contenido(t) or "#General"

    if pistas.get("decision_operativa"):
        return {
            "estado": ESTADO_REGLA_CERRADA,
            "confianza": "alta",
            "extraccion": _extraer_decision_operativa(t),
            "sintesis_sandbox": "",
            "etiqueta": etiqueta,
            "motivo": "Gatillo [DECISIÓN OPERATIVA] detectado.",
            "fuente": "heuristica",
            "autoridad_cierre": AUTORIDAD_DECISION,
        }

    if _bloque_cerrado_conocido(t):
        return {
            "estado": ESTADO_REGLA_CERRADA,
            "confianza": "alta",
            "extraccion": "",
            "sintesis_sandbox": "",
            "etiqueta": inferir_etiqueta_por_contenido(t) or etiqueta,
            "motivo": "Bloque operativo cerrado (Telegram/reporte horario o jerarquía).",
            "fuente": "heuristica",
            "autoridad_cierre": AUTORIDAD_MONARCA,
        }

    if (
        pistas.get("pregunta_diseno_abierta")
        or pistas.get("apertura_diseno_abierta")
        or pistas.get("solicitud_opinion")
        or (pistas.get("hipotesis") and pistas.get("conversacion_qa"))
    ):
        return {
            "estado": ESTADO_EXPLORACION,
            "confianza": "alta",
            "extraccion": "",
            "sintesis_sandbox": "",
            "etiqueta": etiqueta,
            "motivo": "Cierra con pregunta de diseño o pide opiniones — sin consenso cerrado.",
            "fuente": "heuristica",
        }

    sim_sb = float(anclaje.get("sim_max_sandbox") or 0.0)
    if pistas.get("platica_exploratoria") or (
        pistas.get("conversacion_qa") and pistas.get("hipotesis")
    ):
        estado = ESTADO_CONSENSO_PARCIAL if sim_sb >= 0.68 else ESTADO_EXPLORACION
        return {
            "estado": estado,
            "confianza": "media",
            "extraccion": "",
            "sintesis_sandbox": "",
            "etiqueta": anclaje.get("etiqueta") or etiqueta,
            "motivo": "Plática/Q&A exploratoria; pista regex (no veredicto único).",
            "fuente": "heuristica",
        }

    if sim_sb >= 0.72 and pistas.get("hipotesis"):
        return {
            "estado": ESTADO_CONSENSO_PARCIAL,
            "confianza": "media",
            "extraccion": "",
            "sintesis_sandbox": "",
            "etiqueta": anclaje.get("etiqueta") or etiqueta,
            "motivo": f"Rama sandbox existente (sim={sim_sb:.2f}) + lenguaje tentativo.",
            "fuente": "heuristica",
        }

    if contenido_es_tactico_operativo(t) and not pistas.get("hipotesis"):
        autoridad = pistas.get("autoridad_cierre") or AUTORIDAD_NINGUNA
        if re.search(r"\b(?:nunca|jam[aá]s|prohibido)\b", t, re.I) and autoridad in (
            AUTORIDAD_MONARCA,
            AUTORIDAD_DECISION,
        ):
            return {
                "estado": ESTADO_REGLA_CERRADA,
                "confianza": "media",
                "extraccion": "",
                "sintesis_sandbox": "",
                "etiqueta": etiqueta,
                "motivo": "Prohibición explícita validada por voz Monarca.",
                "fuente": "heuristica",
                "autoridad_cierre": autoridad,
            }
        return {
            "estado": ESTADO_CONSENSO_PARCIAL,
            "confianza": "baja",
            "extraccion": "",
            "sintesis_sandbox": "",
            "etiqueta": etiqueta,
            "motivo": "Contenido táctico pero sin cierre explícito — compostera preferida.",
            "fuente": "heuristica",
        }

    return {
        "estado": ESTADO_AMBIGUO,
        "confianza": "baja",
        "extraccion": "",
        "sintesis_sandbox": "",
        "etiqueta": etiqueta,
        "motivo": "Sin consenso claro — sandbox por defecto seguro.",
        "fuente": "heuristica",
    }


def _motivo_indica_exploracion(motivo: str) -> bool:
    return bool(PATRON_MOTIVO_EXPLORATORIO.search(motivo or ""))


def _contenido_es_exploratorio(resultado: dict, pistas: dict[str, Any]) -> bool:
    """Señales duras de que no debe promoverse a REGLA_CERRADA / Chroma producción."""
    motivo = str(resultado.get("motivo") or "")
    if _motivo_indica_exploracion(motivo):
        return True
    if resultado.get("estado") == ESTADO_EXPLORACION:
        return True
    if pistas.get("pregunta_diseno_abierta") or pistas.get("apertura_diseno_abierta"):
        return True
    if pistas.get("solicitud_opinion"):
        return True
    if pistas.get("platica_exploratoria") and not pistas.get("decision_operativa"):
        return True
    if pistas.get("hipotesis") and not pistas.get("decision_operativa"):
        if not pistas.get("aprobacion_monarca"):
            return True
    return False


_PATRON_ORDEN_BRUJULA = re.compile(
    r"(?i)(?:documenta(?:r)?(?:\s+esto)?(?:\s+como)?|anota\s+como\s+br[uú]jula|"
    r"regla\s+a\s+futuro|visi[oó]n\s+a\s+futuro|guarda(?:r)?\s+como\s+br[uú]jula|"
    r"br[uú]jula\s+estrat[eé]gica|como\s+br[uú]jula)"
)

_TEMAS_BRUJULA_S3 = frozenset({"utopico", "utópico", "vision", "visión", "roadmap"})


def _detectar_brujula_codice(
    meta_pre_digestor: dict[str, Any] | None,
    meta_hilo: dict[str, Any] | None = None,
) -> bool:
    """
    Brújula utópica: LLUVIA_IDEAS con visión/roadmap o orden Monarca de documentar
  a futuro → Códice con estado_tiempo=a_futuro (no ley operativa cerrada).
    """
    meta = meta_pre_digestor or {}
    if str(meta.get("pre_etiqueta") or "") != "LLUVIA_IDEAS":
        return False
    if meta.get("brujula_utopica") or meta.get("estado_tiempo_hint") == "a_futuro":
        return True
    temas = meta.get("temas_posibilidad") or {}
    if any(str(t).lower().replace("ó", "o") in _TEMAS_BRUJULA_S3 for t in temas):
        return True
    arq = _texto_intervencion_monarca(meta)
    if arq and _PATRON_ORDEN_BRUJULA.search(arq):
        return True
    turno = _texto_turno_completo(meta)
    if turno and _PATRON_ORDEN_BRUJULA.search(turno):
        return True
    return False


def _vip_prohibido_por_s2(
    meta: dict[str, Any],
    *,
    meta_hilo: dict[str, Any] | None = None,
) -> bool:
    """Pase VIP prohibido si S2 o lectura Monarca indican exploración o pregunta."""
    if _monarca_cierra_regla_vip(meta):
        return False
    from perfil_posibilidad import es_posibilidad, normalizar_perfil_posibilidad

    perfil = normalizar_perfil_posibilidad(meta.get("perfil_intencion") or {})
    dominante = str(
        meta.get("intencion_dominante") or _dominante_desde_perfil(perfil)
    )
    if es_posibilidad(perfil, "pregunta", "verde"):
        return True
    if dominante == "pregunta":
        return True

    lectura = evaluar_intervencion_monarca_v5(meta, meta_hilo=meta_hilo)
    if lectura.get("tipo") in ("pregunta_abierta", "sin_voz", "indeterminado"):
        return True
    if lectura.get("destino") == "compostera":
        return True
    return False


def _codice_autorizado_por_monarca(
    meta: dict[str, Any],
    *,
    meta_hilo: dict[str, Any] | None = None,
) -> bool:
    """Códice solo con cierre Monarca firme — no narrativa exploratoria ni pregunta S2 sola."""
    if _marcadores_exploracion_monarca(meta):
        return False
    lectura = evaluar_intervencion_monarca_v5(meta, meta_hilo=meta_hilo)
    tipo = str(lectura.get("tipo") or "")
    from perfil_posibilidad import es_posibilidad, normalizar_perfil_posibilidad

    perfil = normalizar_perfil_posibilidad(meta.get("perfil_intencion") or {})
    tipos_cierre = ("orden_cerrada", "confirmacion", "respuesta_encadenada")
    if es_posibilidad(perfil, "pregunta", "verde"):
        return tipo in tipos_cierre
    if tipo in tipos_cierre:
        return True
    return bool(_monarca_cierra_regla_vip(meta))


def _marcadores_exploracion_monarca(meta: dict[str, Any]) -> bool:
    """Narrativa exploratoria — no califica para Pase VIP ni Códice fuerte."""
    arq = _texto_intervencion_monarca(meta).lower()
    if not arq:
        return False
    marcadores = (
        "quisiera",
        "algo así",
        "algo asi",
        "te platico",
        "te platicó",
        "opinion",
        "opinión",
        "opiniones",
        "masomenos",
        "más o menos",
        "¿qué te parece",
        "que te parece",
        "podría ser",
        "podria ser",
        "no sé qué",
        "no se que",
        "continúa puliendo",
        "continua puliendo",
        "pulir la estrategia",
        "pulir la estarg",
    )
    return any(m in arq for m in marcadores)


def _monarca_cierra_regla_vip(meta: dict[str, Any]) -> bool:
    """Cierre Monarca suficientemente fuerte para Pase VIP (no IA ni listas del turno)."""
    if _marcadores_exploracion_monarca(meta):
        return False
    from monarca_pipeline import (
        PATRON_DECISION_OPERATIVA,
        _bloque_tiene_regla_cerrada,
        contenido_es_tactico_operativo,
    )

    arq = _texto_intervencion_monarca(meta)
    if not arq or arq.rstrip().endswith("?"):
        return False
    if PATRON_DECISION_OPERATIVA.search(arq) or _bloque_tiene_regla_cerrada(arq):
        return True
    if _orden_monarca_firme(arq) and contenido_es_tactico_operativo(arq):
        return True
    return False


def _detectar_idea_estrategica_madura(
    meta_pre_digestor: dict[str, Any] | None,
    meta_hilo: dict[str, Any] | None = None,
) -> bool:
    """
    Pase VIP estratégico: regla táctica definitiva, decisión de arquitectura cerrada
    o parámetro operativo confirmado — anula veto LLUVIA_IDEAS hacia Códice.
    """
    meta = meta_pre_digestor or {}
    if meta.get("idea_estrategica_madura") or meta.get("regla_cerrada_autorizada"):
        if _marcadores_exploracion_monarca(meta):
            return False
        return bool(_monarca_cierra_regla_vip(meta))
    if _vip_prohibido_por_s2(meta, meta_hilo=meta_hilo):
        return False
    if _marcadores_exploracion_monarca(meta):
        return False
    if _monarca_cierra_regla_vip(meta):
        return True
    from perfil_posibilidad import es_posibilidad, normalizar_perfil_posibilidad

    perfil = normalizar_perfil_posibilidad(meta.get("perfil_intencion") or {})
    pistas = dict(meta.get("pistas") or {})
    arq = _texto_intervencion_monarca(meta)
    if not arq:
        return False
    lectura = evaluar_intervencion_monarca_v5(meta, meta_hilo=meta_hilo)
    if lectura.get("tipo") not in (
        "orden_cerrada",
        "confirmacion",
        "respuesta_encadenada",
    ):
        return False
    if (
        es_posibilidad(perfil, "orden", "verde")
        or es_posibilidad(perfil, "especificacion", "verde")
    ) and _monarca_cierra_regla_vip(meta):
        return True
    if _califica_pase_vip_track_a(arq, pistas) and _monarca_cierra_regla_vip(meta):
        return True
    return False


def _califica_pase_vip_track_a(texto: str, pistas: dict[str, Any]) -> bool:
    """
    Excepción Anti-Quimera: reglas operativas cerradas pasan a Track A (Códice).
    """
    from monarca_pipeline import PATRON_DECISION_OPERATIVA
    from separador_tierras import texto_es_codigo_puro_operativo

    if texto_es_codigo_puro_operativo(texto):
        return False
    if pistas.get("decision_operativa"):
        return True
    if PATRON_DECISION_OPERATIVA.search(texto or ""):
        return True
    if _bloque_cerrado_conocido(texto):
        return True
    return False


def _aplicar_pase_vip_track_a(
    resultado: dict[str, Any],
    texto: str,
    pistas: dict[str, Any],
    autoridad: str,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Promueve a REGLA_CERRADA cuando la firma operativa califica para producción."""
    from monarca_pipeline import (
        es_etiqueta_comodin_prohibida,
        inferir_etiqueta_por_contenido,
        sintetizar_regla_desde_codigo,
    )

    out = dict(resultado)
    out["estado"] = ESTADO_REGLA_CERRADA
    out["confianza"] = "alta"
    out["pase_vip_track_a"] = True
    out["idea_estrategica_madura"] = True
    if pistas.get("decision_operativa"):
        out["autoridad_cierre"] = AUTORIDAD_DECISION
    elif autoridad in (AUTORIDAD_MONARCA, AUTORIDAD_DECISION):
        out["autoridad_cierre"] = autoridad
    else:
        out["autoridad_cierre"] = AUTORIDAD_MONARCA
    if not (out.get("extraccion") or "").strip():
        extraccion = sintetizar_regla_desde_codigo(texto)
        if extraccion:
            out["extraccion"] = extraccion
    etiqueta_operativa = inferir_etiqueta_por_contenido(texto)
    if etiqueta_operativa and not es_etiqueta_comodin_prohibida(etiqueta_operativa):
        out["etiqueta"] = etiqueta_operativa
    out["motivo"] = (
        "Pase VIP Track A: regla operativa cerrada (Telegram/decisión explícita)."
    )[:240]
    _log("PASE VIP · bypass anti-quimera → REGLA_CERRADA (Track A / Códice).", on_progreso)
    return out


def _aplicar_hard_lock_anti_quimera(
    resultado: dict[str, Any],
    pistas: dict[str, Any],
    texto: str = "",
    *,
    meta_pre_digestor: dict[str, Any] | None = None,
    on_progreso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """
    Hard-lock: contenido exploratorio u opinión NUNCA puede quedar REGLA_CERRADA
    ni autorizado para Chroma producción, aunque el LLM o _bloque_cerrado_conocido digan lo contrario.
    Pase VIP: solo cierre explícito del Monarca (nunca prosa táctica de la IA sola).
    """
    meta = meta_pre_digestor or {}
    arq = _texto_intervencion_monarca(meta)
    if arq and not _vip_prohibido_por_s2(meta) and (
        _monarca_cierra_regla_vip(meta) or _califica_pase_vip_track_a(arq, pistas)
    ):
        return _aplicar_pase_vip_track_a(
            resultado,
            arq,
            pistas,
            str(resultado.get("autoridad_cierre") or AUTORIDAD_NINGUNA),
            on_progreso=on_progreso,
        )

    out = dict(resultado)
    exploratorio = _contenido_es_exploratorio(out, pistas)
    estado = out.get("estado", ESTADO_AMBIGUO)
    motivo = str(out.get("motivo") or "")

    contradice = estado == ESTADO_REGLA_CERRADA and (
        exploratorio
        or _motivo_indica_exploracion(motivo)
        or (
            out.get("regla_cerrada_autorizada")
            and not (out.get("extraccion") or "").strip()
            and not pistas.get("decision_operativa")
        )
    )

    if contradice or (exploratorio and estado == ESTADO_REGLA_CERRADA):
        out["estado"] = ESTADO_EXPLORACION
        out["confianza"] = "media"
        out["regla_cerrada_autorizada"] = False
        out["extraccion"] = ""
        if not (out.get("sintesis_sandbox") or "").strip():
            out["sintesis_sandbox"] = motivo[:400] or "Idea exploratoria — compostera (Track B)."
        out["motivo"] = (
            "Hard-lock anti-quimera: exploración/opinión/sin regla ejecutable → compostera."
        )[:240]
        _log(
            "ANTI-QUIMERA · downgrade REGLA_CERRADA → EXPLORACION (sandbox).",
            on_progreso,
        )

    if out.get("estado") != ESTADO_REGLA_CERRADA:
        out["regla_cerrada_autorizada"] = False

    return out


def _bloque_cerrado_conocido(texto: str) -> bool:
    from monarca_pipeline import _bloque_tiene_regla_cerrada, es_jerarquia_notificaciones_telegram

    return _bloque_tiene_regla_cerrada(texto) or es_jerarquia_notificaciones_telegram(texto)


def _previo_tiene_sustancia_tactica(previo: str) -> bool:
    from monarca_pipeline import contenido_es_tactico_operativo

    if contenido_es_tactico_operativo(previo):
        return True
    t = previo.lower()
    return sum(
        1
        for k in (
            "slippage",
            "vwa",
            "neto",
            "ejecut",
            "umbral",
            "websocket",
            "arbitra",
            "inverso",
            "lineal",
            "margen",
        )
        if k in t
    ) >= 2


def _aprobacion_cierra_propuesta_engrapada(texto: str, pistas: dict[str, Any]) -> bool:
    from hilo_sesion import SEPARADOR_HILO, es_aprobacion_monarca, extraer_nucleo_aprobacion

    if not pistas.get("aprobacion_monarca") or not pistas.get("hilo_engrapado"):
        return False
    partes = texto.split(SEPARADOR_HILO)
    if len(partes) < 2:
        return False
    previo = partes[0].strip()
    cierre = partes[-1].strip()
    nucleo = extraer_nucleo_aprobacion(cierre) or cierre
    return (
        _previo_tiene_sustancia_tactica(previo)
        and bool(nucleo)
        and es_aprobacion_monarca(nucleo)
        and not PATRON_SOLICITUD_OPINION.search(nucleo)
    )


def _extraccion_aprobacion_engrapada(texto: str, pistas: dict[str, Any]) -> str:
    """Regla destilada mínima al cerrar propuesta táctica con «aplica así»."""
    from hilo_sesion import SEPARADOR_HILO, extraer_nucleo_aprobacion

    if not _aprobacion_cierra_propuesta_engrapada(texto, pistas):
        return ""
    previo = texto.split(SEPARADOR_HILO)[0].strip()
    nucleo = extraer_nucleo_aprobacion(texto.split(SEPARADOR_HILO)[-1]) or "Aprobado."
    lineas: list[str] = []
    if "cerebro del árbitro" in previo.lower() or "cerebro del arbitro" in previo.lower():
        lineas.append(
            "**Cerebro del Árbitro (aprobado):** monitor dual LTC lineal/inverso vía WebSocket; "
            "línea `DIF | SLIP | NETO | [ESPERANDO/DISPARAR]`; validar NETO ≥ umbral en volatilidad."
        )
    if "vwa" in previo.lower() or "slippage" in previo.lower():
        lineas.append(
            "**Ejecución neta (aprobado):** VWA sobre libro inverso; "
            "NETO = diferencial − slippage − comisiones antes de disparar."
        )
    if not lineas:
        lineas.append(f"**Consenso Monarca:** {nucleo}")
    return "\n\n".join(lineas)


def _aplicar_overrides(
    resultado: dict,
    texto: str,
    pistas: dict[str, Any],
    autoridad: str,
) -> dict:
    """Reglas duras en código — prevalecen sobre el LLM."""

    out = dict(resultado)
    out["autoridad_cierre"] = autoridad
    estado = out.get("estado", ESTADO_AMBIGUO)
    confianza = (out.get("confianza") or "media").lower()

    if pistas.get("decision_operativa"):
        out["estado"] = ESTADO_REGLA_CERRADA
        out["confianza"] = "alta"
        out["autoridad_cierre"] = AUTORIDAD_DECISION
        if not (out.get("extraccion") or "").strip():
            out["extraccion"] = _extraer_decision_operativa(texto)
        out["motivo"] = "Override: [DECISIÓN OPERATIVA]."
        return out

    if _bloque_cerrado_conocido(texto):
        out["estado"] = ESTADO_REGLA_CERRADA
        out["confianza"] = "alta"
        out["autoridad_cierre"] = AUTORIDAD_MONARCA
        return out

    if estado == ESTADO_REGLA_CERRADA and autoridad == AUTORIDAD_IA:
        out["estado"] = ESTADO_CONSENSO_PARCIAL
        out["confianza"] = "media"
        out["extraccion"] = ""
        out["motivo"] = (
            (out.get("motivo") or "") + " · downgrade: cierre solo en voz IA (SUGERENCIA)."
        ).strip(" ·")

    if estado == ESTADO_REGLA_CERRADA and autoridad not in (
        AUTORIDAD_MONARCA,
        AUTORIDAD_DECISION,
    ):
        out["estado"] = ESTADO_CONSENSO_PARCIAL
        out["confianza"] = "media"
        out["extraccion"] = ""
        out["motivo"] = (
            (out.get("motivo") or "") + " · downgrade: sin validación Monarca."
        ).strip(" ·")
        estado = out["estado"]
        confianza = (out.get("confianza") or "media").lower()

    if estado == ESTADO_REGLA_CERRADA:
        if (
            pistas.get("pregunta_diseno_abierta")
            or pistas.get("apertura_diseno_abierta")
            or pistas.get("solicitud_opinion")
        ) and not (
            pistas.get("aprobacion_monarca") and pistas.get("hilo_engrapado")
        ):
            out["estado"] = ESTADO_EXPLORACION
            out["confianza"] = "media"
            out["extraccion"] = ""
            out["motivo"] = (
                (out.get("motivo") or "") + " · downgrade: pregunta abierta al cierre."
            ).strip(" ·")
        elif confianza == "baja" or (
            pistas.get("hipotesis") and not pistas.get("decision_operativa")
        ):
            out["estado"] = ESTADO_CONSENSO_PARCIAL
            out["extraccion"] = ""
            out["motivo"] = (
                (out.get("motivo") or "") + " · downgrade: hipótesis sin cierre duro."
            ).strip(" ·")

    if estado == ESTADO_AMBIGUO and pistas.get("platica_exploratoria"):
        out["estado"] = ESTADO_EXPLORACION

    if _aprobacion_cierra_propuesta_engrapada(texto, pistas) and autoridad in (
        AUTORIDAD_MONARCA,
        AUTORIDAD_DECISION,
    ):
        out["estado"] = ESTADO_REGLA_CERRADA
        out["confianza"] = "alta"
        out["autoridad_cierre"] = AUTORIDAD_MONARCA
        out["motivo"] = "Monarca aprobó propuesta táctica engrapada al hilo."
        if not (out.get("extraccion") or "").strip():
            out["extraccion"] = _extraccion_aprobacion_engrapada(texto, pistas)

    return out


def _triage_llm(
    texto: str,
    anclaje: dict,
    pistas: dict[str, Any],
    meta_pre_digestor: dict[str, Any] | None = None,
) -> dict | None:
    preview = texto.strip()[:4500]
    bloque_v4 = _bloque_v4_para_prompt(meta_pre_digestor)
    prompt = f"""Actúa como Juez de Consenso del pipeline Monarca (Shadow Army) — Analista Principal.

Lee el BLOQUE COMPLETO (preguntas IA + respuestas del Monarca + monólogo).
Decide el RESULTADO de la conversación, NO quién habló primero.
{bloque_v4}
REGLA INQUEBRANTABLE — DESCONFIAR DEL TONO IA:
- Todo lo afirmativo que diga la IA es SUGERENCIA, aunque suene a regla de oro.
- Solo el Monarca (Arquitecto humano) o `[DECISIÓN OPERATIVA]` pueden cerrar LEY.
- Si el cierre viene de la IA sin validación explícita del Monarca → NO es REGLA_CERRADA.

REGLA INQUEBRANTABLE — PASE VIP (calibración semántica):
1. CONDICIONANTE S2: Si intención dominante o verde S2 incluye `pregunta`/`duda`, o el
   turno es exploratorio / lluvia de ideas → Pase VIP PROHIBIDO.
2. VIP ≠ hablar de estrategia: solo decisiones finales, código en producción, reglas
   inmutables. Ante la duda → NO VIP.
3. COSTO DE ERROR: preferir Compostera antes que inundar Códice VIP con dudas.
   Los hints S1-S3 (semáforo, temas, radiografía) tienen prioridad sobre tono afirmativo IA.

Pistas automáticas (solo orientación):
- decisión_operativa: {pistas.get('decision_operativa')}
- platica_exploratoria: {pistas.get('platica_exploratoria')}
- pregunta_diseno_abierta: {pistas.get('pregunta_diseno_abierta')}
- solicitud_opinion: {pistas.get('solicitud_opinion')}
- aprobacion_monarca: {pistas.get('aprobacion_monarca')}
- hilo_engrapado: {pistas.get('hilo_engrapado')}
- pre_digestor_v4: {pistas.get('pre_digestor_v4')}
- semáforo_s2: {pistas.get('semáforo_s2', pistas.get('resumen_s2', ''))}
- intenciones_verdes_s2: {pistas.get('intenciones_verdes_s2', [])}
- requiere_revision_s2: {pistas.get('requiere_revision_s2', False)}
- intencion_dominante: {pistas.get('intencion_dominante', '')}
- temas_preliminares: {pistas.get('temas_preliminares', [])}

Anclaje vectorial previo:
{_resumen_anclaje(anclaje)}

Estados válidos:
- EXPLORACION — ideas abiertas, preguntas al final, opiniones, umbrales tentativos.
- CONSENSO_PARCIAL — avance útil sin regla ejecutable cerrada (incluye sugerencias IA).
- REGLA_CERRADA — SOLO si el Monarca cerró o hay `[DECISIÓN OPERATIVA]`.
- AMBIGUO — no decidable con seguridad.

Responde SOLO JSON válido:
{{
  "estado": "EXPLORACION|CONSENSO_PARCIAL|REGLA_CERRADA|AMBIGUO",
  "confianza": "alta|media|baja",
  "autoridad_cierre": "monarca|ia|ninguna|decision_operativa",
  "extraccion": "regla pura si REGLA_CERRADA validada por Monarca, si no vacío",
  "sintesis_sandbox": "2-4 frases si EXPLORACION o CONSENSO_PARCIAL, si no vacío",
  "etiqueta": "#Etiqueta_Tematica concreta (PROHIBIDO #General o #Varios)",
  "motivo": "una línea"
}}

BLOQUE:
{preview}
"""
    try:
        raw = _llamar_ollama(prompt)
    except (requests.exceptions.RequestException, OSError):
        return None

    data = _parsear_json_llm(raw)
    if not data:
        return None

    from monarca_pipeline import etiqueta_fallback_sandbox, es_etiqueta_comodin_prohibida

    etiqueta_raw = str(
        data.get("etiqueta") or anclaje.get("etiqueta") or ""
    ).strip()
    if not etiqueta_raw or es_etiqueta_comodin_prohibida(etiqueta_raw):
        etiqueta_raw = etiqueta_fallback_sandbox(texto=preview)

    return {
        "estado": _normalizar_estado(str(data.get("estado", ""))),
        "confianza": str(data.get("confianza", "media")).lower(),
        "autoridad_cierre": str(data.get("autoridad_cierre") or AUTORIDAD_NINGUNA).lower(),
        "extraccion": str(data.get("extraccion") or "").strip(),
        "sintesis_sandbox": str(data.get("sintesis_sandbox") or "").strip(),
        "etiqueta": etiqueta_raw,
        "motivo": str(data.get("motivo") or "Triage LLM.").strip()[:240],
        "fuente": "llm",
    }


def _triage_llm_con_reintentos(
    texto: str,
    anclaje: dict,
    pistas: dict[str, Any],
    *,
    on_progreso: Callable[[str], None] | None = None,
    meta_pre_digestor: dict[str, Any] | None = None,
) -> dict | None:
    """Reintenta parseo JSON antes de caer a heurística local."""
    for intento in range(1, OLLAMA_TRIAGE_REINTENTOS + 1):
        resultado = _triage_llm(texto, anclaje, pistas, meta_pre_digestor)
        if resultado:
            if intento > 1:
                _log(f"JSON triage OK en reintento {intento}/{OLLAMA_TRIAGE_REINTENTOS}.", on_progreso)
            return resultado
        if intento < OLLAMA_TRIAGE_REINTENTOS:
            _log(
                f"JSON triage inválido — reintento {intento}/{OLLAMA_TRIAGE_REINTENTOS}…",
                on_progreso,
            )
            time.sleep(OLLAMA_TRIAGE_REINTENTO_PAUSA_S)
    return None


def _aplicar_promocion_tribunal(
    resultado: dict[str, Any],
    promocion: dict[str, Any],
    cuerpo: str,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Tras DEROGAR_A: regla cerrada sin re-escaneo de colisión."""
    extraccion = (promocion.get("extraccion") or "").strip()
    if not extraccion:
        from tribunal_conflictos import _limpiar_cita

        extraccion = _limpiar_cita(cuerpo)

    resultado["estado"] = ESTADO_REGLA_CERRADA
    resultado["confianza"] = "alta"
    resultado["autoridad_cierre"] = AUTORIDAD_DECISION
    resultado["extraccion"] = extraccion
    resultado["regla_cerrada_autorizada"] = True
    resultado["promocion_tribunal"] = promocion
    if promocion.get("etiqueta"):
        resultado["etiqueta"] = promocion["etiqueta"]
    resultado["motivo"] = (
        f"Promoción Tribunal · ticket `{promocion.get('archivo', '?')}` · "
        "Derogar A — adoptar Opción B autorizado por Monarca."
    )[:240]
    _log(
        "Promoción Tribunal — colisión omitida; regla cerrada autorizada.",
        on_progreso,
    )
    return resultado


def _autorizar_regla_cerrada(
    resultado: dict,
    pistas: dict[str, Any],
    autoridad: str,
    texto: str = "",
) -> bool:
    if resultado.get("estado") != ESTADO_REGLA_CERRADA:
        return False
    if resultado.get("pase_vip_track_a"):
        return True
    if _motivo_indica_exploracion(str(resultado.get("motivo") or "")):
        return False
    if _contenido_es_exploratorio(resultado, pistas):
        return False
    if (resultado.get("confianza") or "").lower() != "alta":
        return False
    if autoridad == AUTORIDAD_IA:
        return False
    if _aprobacion_cierra_propuesta_engrapada(texto, pistas) and autoridad in (
        AUTORIDAD_MONARCA,
        AUTORIDAD_DECISION,
    ):
        return True
    if pistas.get("pregunta_diseno_abierta") or pistas.get("apertura_diseno_abierta"):
        return False
    if pistas.get("solicitud_opinion"):
        return False
    if autoridad in (AUTORIDAD_MONARCA, AUTORIDAD_DECISION):
        return True
    if pistas.get("decision_operativa"):
        return True
    if _bloque_cerrado_conocido(texto):
        return True
    return False


def evaluar_triage_consenso(
    texto: str,
    *,
    texto_crudo_unidad: str | None = None,
    on_progreso: Callable[[str], None] | None = None,
    usar_llm: bool = True,
    meta_hilo: dict[str, Any] | None = None,
    promocion_tribunal: dict[str, Any] | None = None,
    meta_pre_digestor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Triage principal: anclaje unificado → LLM → overrides → destino.
    """
    from arquitecto_archivo import buscar_anclaje_unificado
    from monarca_pipeline import etiqueta_fallback_sandbox, inferir_etiqueta_por_contenido

    cuerpo = deduplicar_parrafos_crudos((texto or "").strip())
    cuerpo_crudo = deduplicar_parrafos_crudos((texto_crudo_unidad or texto or "").strip())
    if not cuerpo:
        return {
            "estado": ESTADO_AMBIGUO,
            "confianza": "baja",
            "extraccion": "",
            "sintesis_sandbox": "",
            "etiqueta": etiqueta_fallback_sandbox(),
            "motivo": "Entrada vacía.",
            "fuente": "heuristica",
            "anclaje": {},
            "pistas": {},
            "autoridad_cierre": AUTORIDAD_NINGUNA,
            "regla_cerrada_autorizada": False,
            "meta_hilo": meta_hilo or {},
        }

    from separador_tierras import (
        separar_tierras,
        texto_es_codigo_puro_operativo,
        unidad_es_codigo_dominante,
    )

    texto_codigo = cuerpo_crudo if len(cuerpo_crudo) >= len(cuerpo) else cuerpo
    sep_codigo = separar_tierras(texto_codigo)
    if texto_es_codigo_puro_operativo(texto_codigo) or unidad_es_codigo_dominante(
        texto_codigo, sep_codigo
    ):
        from memoria_temporal import leer_contexto_temporal

        _log(
            "Atajo código operativo — anclaje Chroma y consenso LLM omitidos.",
            on_progreso,
        )
        return {
            "estado": ESTADO_REGLA_CERRADA,
            "confianza": "alta",
            "extraccion": "",
            "sintesis_sandbox": "",
            "etiqueta": "#Logica_Tecnica",
            "motivo": "Código operativo — producción directa vía Traductor (sin consenso LLM).",
            "fuente": "heuristica_codigo",
            "anclaje": {},
            "pistas": {"decision_operativa": True},
            "autoridad_cierre": AUTORIDAD_NINGUNA,
            "regla_cerrada_autorizada": False,
            "pase_vip_track_a": False,
            "atajo_codigo_operativo": True,
            "meta_hilo": meta_hilo or {},
            "meta_temporal": leer_contexto_temporal(),
        }

    etiqueta_prev = inferir_etiqueta_por_contenido(cuerpo)
    anclaje = buscar_anclaje_unificado(cuerpo, etiqueta=etiqueta_prev)
    pistas = _recoger_pistas(cuerpo, meta_hilo=meta_hilo)
    pistas = _fusionar_pistas_pre_digestor_v4(pistas, meta_pre_digestor)
    if meta_hilo and meta_hilo.get("engrapado_v4"):
        pistas["hilo_engrapado"] = True
        pistas["engrapado_v4"] = True
    autoridad = _detectar_autoridad_cierre(cuerpo, pistas, meta_hilo=meta_hilo)
    pistas["autoridad_cierre"] = autoridad

    if meta_hilo and meta_hilo.get("engrapado"):
        _log("Evaluando bloque engrapado al hilo de sesión.", on_progreso)
    if pistas.get("engrapado_v4"):
        _log(
            "Analista V4 · bloque engrapado por perfil respuesta/confirmación.",
            on_progreso,
        )

    _log(
        f"Anclaje · Códice={anclaje.get('sim_max_produccion', 0):.2f} · "
        f"sandbox={anclaje.get('sim_max_sandbox', 0):.2f} · "
        f"`{anclaje.get('etiqueta', '#General')}`",
        on_progreso,
    )

    resultado: dict[str, Any] | None = None
    if usar_llm:
        _log("Evaluando consenso (LLM)...", on_progreso)
        resultado = _triage_llm_con_reintentos(
            cuerpo,
            anclaje,
            pistas,
            on_progreso=on_progreso,
            meta_pre_digestor=meta_pre_digestor,
        )

    cuerpo_decision = cuerpo
    if not resultado:
        _log(
            "LLM no disponible o JSON inválido — heurística local (texto crudo unidad).",
            on_progreso,
        )
        if cuerpo_crudo and cuerpo_crudo != cuerpo:
            etiqueta_h = inferir_etiqueta_por_contenido(cuerpo_crudo)
            anclaje = buscar_anclaje_unificado(cuerpo_crudo, etiqueta=etiqueta_h)
            pistas = _recoger_pistas(cuerpo_crudo, meta_hilo=meta_hilo)
            pistas = _fusionar_pistas_pre_digestor_v4(pistas, meta_pre_digestor)
            autoridad = _detectar_autoridad_cierre(
                cuerpo_crudo, pistas, meta_hilo=meta_hilo
            )
            pistas["autoridad_cierre"] = autoridad
            cuerpo_decision = cuerpo_crudo
        resultado = _triage_heuristico(cuerpo_crudo or cuerpo, anclaje, pistas)
        resultado["autoridad_cierre"] = autoridad
        resultado["extraccion"] = ""
        resultado["sintesis_sandbox"] = ""

    resultado = _aplicar_overrides(resultado, cuerpo_decision, pistas, autoridad)
    autoridad_final = resultado.get("autoridad_cierre") or autoridad
    resultado["anclaje"] = anclaje
    resultado["pistas"] = pistas
    resultado["meta_hilo"] = meta_hilo or {}
    if meta_pre_digestor:
        resultado["meta_pre_digestor"] = meta_pre_digestor
    from memoria_temporal import formatear_linea_temporal, leer_contexto_temporal

    resultado["meta_temporal"] = leer_contexto_temporal()
    if resultado["meta_temporal"]:
        _log(
            f"Temporal · {formatear_linea_temporal(resultado['meta_temporal'])[:100]}",
            on_progreso,
        )

    if promocion_tribunal and promocion_tribunal.get("decision") == "DEROGAR_A":
        resultado = _aplicar_promocion_tribunal(
            resultado,
            promocion_tribunal,
            cuerpo,
            on_progreso=on_progreso,
        )
    else:
        from detector_conflictos import debe_escanear_colision, evaluar_colision_holistica
        from monarca_pipeline import inferir_etiquetas_por_contenido

        etiquetas_colision = inferir_etiquetas_por_contenido(cuerpo)

        if debe_escanear_colision(resultado, texto=cuerpo):
            colision = evaluar_colision_holistica(
                cuerpo,
                etiquetas_colision,
                extraccion=(resultado.get("extraccion") or ""),
                meta_temporal=resultado.get("meta_temporal"),
            )
            resultado["colision"] = colision
            resultado["etiquetas"] = etiquetas_colision
            if colision.get("conflicto"):
                resultado["estado"] = ESTADO_CONFLICTO_DETECTADO
                resultado["regla_cerrada_autorizada"] = False
                resultado["extraccion"] = ""
                resultado["motivo"] = (
                    f"Conflicto Códice vs idea: "
                    f"{(colision.get('razon_conflicto') or colision.get('motivo', ''))[:160]}"
                )
                rama = colision.get("rama_conflicto") or colision.get(
                    "etiqueta", etiqueta_fallback_sandbox(texto=cuerpo)
                )
                _log(
                    f"COLISIÓN HOLÍSTICA · `{rama}` · "
                    f"{colision.get('motivo', '')[:80]}",
                    on_progreso,
                )

    from monarca_pipeline import es_etiqueta_comodin_prohibida

    etiqueta_res = resultado.get("etiqueta") or ""
    if not etiqueta_res or es_etiqueta_comodin_prohibida(str(etiqueta_res)):
        resultado["etiqueta"] = (
            anclaje.get("etiqueta")
            or etiqueta_prev
            or etiqueta_fallback_sandbox(texto=cuerpo)
        )

    resultado = _aplicar_hard_lock_anti_quimera(
        resultado,
        pistas,
        cuerpo_decision,
        meta_pre_digestor=meta_pre_digestor,
        on_progreso=on_progreso,
    )
    resultado["regla_cerrada_autorizada"] = _autorizar_regla_cerrada(
        resultado,
        pistas,
        resultado.get("autoridad_cierre") or autoridad_final,
        texto=cuerpo_decision,
    )
    if resultado.get("regla_cerrada_autorizada") or resultado.get("pase_vip_track_a"):
        resultado["idea_estrategica_madura"] = True

    resultado = aplicar_enrutamiento_v5(
        resultado,
        meta_pre_digestor=meta_pre_digestor,
        pistas=resultado.get("pistas") or pistas,
        on_progreso=on_progreso,
    )

    _log(
        f"Veredicto · {resultado['estado']} · autoridad={autoridad_final} · "
        f"confianza={resultado.get('confianza')} · "
        f"{resultado.get('motivo', '')[:80]}",
        on_progreso,
    )
    return resultado


def debe_ir_track_b(triage: dict[str, Any]) -> bool:
    if triage.get("estado") == ESTADO_CONFLICTO_DETECTADO:
        return False
    if triage.get("pase_vip_track_a") or triage.get("regla_cerrada_autorizada"):
        return False
    if triage.get("idea_estrategica_madura"):
        return False

    enrut = triage.get("enrutamiento_v5") or (triage.get("pistas") or {}).get(
        "enrutamiento_v5"
    ) or {}
    destino = enrut.get("destino_preferente")
    if destino == "compostera":
        return True
    if destino == "codice":
        if triage.get("estado") == ESTADO_EXPLORACION:
            return True
        if triage.get("atajo_codigo_operativo"):
            return False
        if triage.get("estado") == ESTADO_REGLA_CERRADA:
            return False
        return False

    estado = triage.get("estado", ESTADO_AMBIGUO)
    if estado != ESTADO_REGLA_CERRADA:
        return True
    conf = (triage.get("confianza") or "baja").lower()
    pistas = triage.get("pistas") or {}
    if pistas.get("decision_operativa"):
        return False
    if conf != "alta":
        return True
    if pistas.get("pregunta_diseno_abierta") or pistas.get("apertura_diseno_abierta") or pistas.get("solicitud_opinion"):
        return True
    if pistas.get("hipotesis"):
        return True
    return False


def debe_ir_produccion(triage: dict[str, Any]) -> bool:
    return not debe_ir_track_b(triage)


def aplicar_meta_triage(ideas: list[dict], triage: dict[str, Any]) -> list[dict]:
    promocion = triage.get("promocion_tribunal")
    for idea in ideas:
        idea["triage_estado"] = triage.get("estado")
        idea["triage_confianza"] = triage.get("confianza")
        idea["triage_motivo"] = triage.get("motivo")
        idea["triage_fuente"] = triage.get("fuente")
        idea["triage_autoridad"] = triage.get("autoridad_cierre")
        if triage.get("regla_cerrada_autorizada"):
            idea["regla_cerrada_autorizada"] = True
        if triage.get("pase_vip_track_a"):
            idea["pase_vip_track_a"] = True
        if triage.get("atajo_codigo_operativo"):
            idea["atajo_codigo_operativo"] = True
        enrut = triage.get("enrutamiento_v5")
        if enrut:
            idea["enrutamiento_v5"] = dict(enrut)
        meta_pre = triage.get("meta_pre_digestor")
        if meta_pre:
            idea["meta_pre_digestor"] = dict(meta_pre)
        if promocion:
            idea["promocion_tribunal"] = promocion
            if promocion.get("etiqueta"):
                idea["etiqueta"] = promocion["etiqueta"]
            if promocion.get("extraccion"):
                idea["texto"] = promocion["extraccion"]
    return ideas
