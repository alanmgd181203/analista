"""
Masticador LLM — orquestador de la Aduana Monarca (V4 · tres supervisores).

Guillotina NATURAL: turno = [Intervención Arquitecto + Respuesta IA].
Por turno: S1 inyección espacial [N] → S2 clasificador % (solo Monarca) → S3 temas hint.
Sin enrutamiento: Analista Principal → Bibliotecario.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, TypedDict

from monarca_io import log_terminal

from supervisores_aduana import (
    ensamblar_paquete_turno,
    supervisor_1_separar_voces_llm,
    supervisor_2_clasificar,
    supervisor_3_etiquetar_temas,
    supervisor_4_ficha_bibliotecario,
)

PREFIJO = "[MASTICADOR-LLM]"

# Re-export guillotina / segmentación (sin cambios V3)
from supervisores_aduana import cargar_temas_conocidos  # noqa: E402

from monarca_modelos import modelo_obrero

OLLAMA_MODEL = modelo_obrero()

INTENCIONES_ARQUITECTO = frozenset(
    {"orden", "idea", "respuesta", "codigo_cristalizado", "pregunta", "confirmacion_negacion"}
)


class RadiografiaIA(TypedDict, total=False):
    saludo_basura: str
    explicacion_util: str
    pregunta_cierre: str
    peso_saludo: float
    peso_explicacion: float
    peso_pregunta: float


class TurnoPreEtiquetado(TypedDict, total=False):
    """Paquete unificado tras S1+S2+S3 — hints para el Analista."""

    voces: dict[str, str]
    temas_preliminares: list[str]
    perfil_intencion: dict[str, str]
    intencion_dominante: str
    intencion_arquitecto: str
    radiografia_ia: RadiografiaIA
    texto_arquitecto_limpio: str
    referencia_contexto: str | None
    responde_a: str | None
    codigo_cristalizado: str | None
    supervisores: str


def _log(msg: str) -> None:
    log_terminal(f"{PREFIJO} {msg}")


def esquema_json_masticador() -> dict[str, Any]:
    """Contrato paquete V4 — ensamblado por tres supervisores."""
    return {
        "voces": {"texto_arquitecto": "str", "texto_ia": "str"},
        "perfil_intencion": {
            "pregunta": "amarillo",
            "idea": "verde",
            "respuesta": "rojo",
            "confirmacion_negacion": "rojo",
        },
        "intencion_dominante": "idea | pregunta | respuesta | confirmacion_negacion | codigo_cristalizado",
        "radiografia_ia": {
            "saludo_basura": "str",
            "explicacion_util": "str",
            "pregunta_cierre": "str",
            "peso_saludo": 10,
            "peso_explicacion": 70,
            "peso_pregunta": 20,
        },
        "temas_preliminares": ["#TemaExistente"],
        "temas_posibilidad": {"#TemaExistente": "verde"},
        "supervisores": "s1_inyeccion_espacial,s2_clasificador,s3_temas,s3_5_lexicon,s4_ficha_bibliotecario",
    }


def prompt_sistema_masticador(*, temas_conocidos: list[str] | None = None) -> str:
    """Documentación del pipeline V4 (prompts reales en supervisores_aduana.py)."""
    from supervisores_aduana import prompt_supervisor_2, prompt_supervisor_3

    temas = temas_conocidos if temas_conocidos is not None else cargar_temas_conocidos()
    return (
        "Pipeline V4: S1 inyección espacial → S2 clasificador → S3 temas.\n\n"
        f"S2:\n{prompt_supervisor_2()}\n\n"
        f"S3:\n{prompt_supervisor_3(temas_conocidos=temas)}"
    )


def segmentar_voces_para_corte(texto: str) -> list[tuple[str, str]]:
    """Separa voces dentro de un mega-bloque — sin cortar por ___ ni ---."""
    from monarca_pipeline import (
        PATRON_MARCA_IA,
        PATRON_MARCA_USUARIO,
        _dividir_bloques_conversacion,
        _segmentar_bloques_contiguos,
        _segmentar_por_voz,
        normalizar_saltos_linea,
    )

    t = normalizar_saltos_linea(texto).strip()
    if not t:
        return []

    if PATRON_MARCA_IA.search(t) or PATRON_MARCA_USUARIO.search(t):
        segmentos: list[tuple[str, str]] = []
        for bloque in _dividir_bloques_conversacion(t):
            segmentos.extend(_segmentar_por_voz(bloque))
    else:
        segmentos = _segmentar_bloques_contiguos(t)

    return [(r, txt.strip()) for r, txt in segmentos if txt.strip()]


def partir_turnos_conversacion(texto: str) -> list[str]:
    """
    Guillotina de módulos turno (Monarca + IA).
    Mega-espacio del Arquitecto primero; si el pegado es chat continuo (Gemini),
    parte por fronteras pregunta ↔ respuesta IA.
    """
    from monarca_pipeline import partir_modulos_conversacion

    return partir_modulos_conversacion(texto)


def parsear_turno_pre_etiquetado(
    raw: str,
    *,
    temas_conocidos: list[str] | None = None,
) -> TurnoPreEtiquetado:
    """Compat tests: parsea JSON legacy monolítico o delega a S2."""
    from supervisores_aduana import parsear_clasificacion, _normalizar_temas, _extraer_json

    temas_ref = temas_conocidos if temas_conocidos is not None else cargar_temas_conocidos()
    try:
        data = _extraer_json(raw)
    except (ValueError, json.JSONDecodeError):
        data = {}

    if "perfil_intencion" in data or "voces" in data:
        clasif = parsear_clasificacion(raw)
        temas = _normalizar_temas(data.get("temas_preliminares"), temas_ref)
        pos = data.get("temas_posibilidad") if isinstance(data.get("temas_posibilidad"), dict) else None
        voces = data.get("voces") or {}
        return ensamblar_paquete_turno(
            {
                "texto_arquitecto": str(voces.get("texto_arquitecto") or ""),
                "texto_ia": str(voces.get("texto_ia") or ""),
            },
            clasif,
            temas,
            temas_posibilidad=pos,
        )

    clasif = parsear_clasificacion(raw)
    if not clasif.get("texto_arquitecto_limpio") and data.get("texto_arquitecto_limpio"):
        clasif["texto_arquitecto_limpio"] = str(data.get("texto_arquitecto_limpio"))
    temas = _normalizar_temas(data.get("temas_preliminares"), temas_ref)
    return ensamblar_paquete_turno(
        {"texto_arquitecto": clasif.get("texto_arquitecto_limpio") or "", "texto_ia": ""},
        clasif,
        temas,
    )


def masticar_turno_llm(
    turno_crudo: str,
    *,
    indice: int = 1,
    total: int = 1,
    pregunta_turno_anterior: str = "",
    temas_conocidos: list[str] | None = None,
    llamar_ollama: Callable[[str], str] | None = None,
) -> TurnoPreEtiquetado:
    temas_ref = temas_conocidos if temas_conocidos is not None else cargar_temas_conocidos()

    voces = supervisor_1_separar_voces_llm(
        turno_crudo,
        indice=indice,
        total=total,
        llamar_ollama=llamar_ollama,
    )

    clasif = supervisor_2_clasificar(
        voces,
        indice=indice,
        total=total,
        pregunta_turno_anterior=pregunta_turno_anterior,
        llamar_ollama=llamar_ollama,
    )
    temas, temas_pos = supervisor_3_etiquetar_temas(
        voces,
        clasif,
        indice=indice,
        total=total,
        temas_conocidos=temas_ref,
        llamar_ollama=llamar_ollama,
    )
    ficha = supervisor_4_ficha_bibliotecario(
        voces,
        clasif,
        temas,
        temas_posibilidad=temas_pos,
        indice=indice,
        total=total,
        llamar_ollama=llamar_ollama,
    )
    paquete = ensamblar_paquete_turno(
        voces, clasif, temas, temas_posibilidad=temas_pos, ficha_bibliotecario=ficha
    )
    _log(
        f"Turno {indice}/{total} OK · "
        f"{paquete.get('intencion_dominante')} · {', '.join(temas)}"
    )
    return paquete  # type: ignore[return-value]


@dataclass
class ResultadoMasticado:
    turnos: list[tuple[str, TurnoPreEtiquetado]] = field(default_factory=list)
    podados_saludo: int = 0
    turnos_naturales: int = 0
    chars_crudo: int = 0


ProgressMasticador = Callable[[str, float, str], None]


def masticar_texto_llm(
    texto: str,
    *,
    on_progreso: ProgressMasticador | None = None,
    llamar_ollama: Callable[[str], str] | None = None,
    temas_conocidos: list[str] | None = None,
    guillotinar: bool = True,
    partir_turnos: Callable[[str], list[str]] | None = None,
    pregunta_turno_inicial: str = "",
) -> ResultadoMasticado:
    """Procesa prosa con S1→S4. Si ``guillotinar=False``, el texto ya es un módulo."""
    crudo = (texto or "").strip()
    if not crudo:
        return ResultadoMasticado()

    temas_ref = temas_conocidos if temas_conocidos is not None else cargar_temas_conocidos()

    def avisar(paso: str, pct: float, pendiente: str = "") -> None:
        _log(paso)
        if on_progreso:
            on_progreso(paso, pct, pendiente)

    if partir_turnos is not None:
        turnos_crudos = partir_turnos(crudo)
        n = len(turnos_crudos)
        avisar(
            f"Turnos en módulo · {len(crudo):,} chars → {n} turno(s) naturales",
            8.0,
            "Siguiente: S1 → S2 → S3 → S4 (hilo serial)",
        )
    elif guillotinar:
        turnos_crudos = partir_turnos_conversacion(crudo)
        n = len(turnos_crudos)
        avisar(
            f"Guillotina · {len(crudo):,} chars → {n} módulo(s) "
            f"(mega-espacio o turnos Gemini)",
            8.0,
            "Siguiente: S1 inyección espacial → S2 clasificador → S3 temas",
        )
    else:
        turnos_crudos = [crudo]
        n = 1
        avisar(
            f"Módulo ya acotado · {len(crudo):,} chars → S1 → S2 → S3",
            8.0,
            "Separando Monarca vs IA",
        )

    resultados: list[tuple[str, TurnoPreEtiquetado]] = []
    podados = 0
    pregunta_prev = (pregunta_turno_inicial or "").strip()

    for i, turno in enumerate(turnos_crudos, start=1):
        base = 8.0 + (82.0 * (i - 1) / max(1, n))
        avisar(
            f"S1 inyección espacial · turno {i}/{n}",
            base + 8.0,
            "Separando Monarca vs IA",
        )
        avisar(
            f"S2 clasificador · turno {i}/{n} · {len(turno):,} chars",
            base + 38.0,
            f"Ollama ({OLLAMA_MODEL}) · perfil %",
        )
        pre = masticar_turno_llm(
            turno,
            indice=i,
            total=n,
            pregunta_turno_anterior=pregunta_prev,
            temas_conocidos=temas_ref,
            llamar_ollama=llamar_ollama,
        )
        avisar(
            f"S3 temas · turno {i}/{n}",
            base + 72.0,
            "Pre-etiquetado multietiqueta",
        )
        radio = pre.get("radiografia_ia") or {}
        if radio.get("saludo_basura"):
            podados += 1
        pregunta_prev = str(radio.get("pregunta_cierre") or pregunta_prev)
        resultados.append((turno, pre))

    avisar(
        f"Supervisores OK · {n} turno(s) · {podados} saludo(s) podados",
        92.0,
        "Siguiente: ensamblaje Markdown",
    )
    return ResultadoMasticado(
        turnos=resultados,
        podados_saludo=podados,
        turnos_naturales=n,
        chars_crudo=len(crudo),
    )


def partir_bloques_tematicos(texto: str) -> list[str]:
    """Partición por mega-espacio (sin emparejar Arquitecto+IA)."""
    from monarca_pipeline import partir_mega_bloques

    return partir_mega_bloques(texto)


PROMPT_SISTEMA_MASTICADOR = prompt_sistema_masticador()
