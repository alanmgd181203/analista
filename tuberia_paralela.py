"""
Tubería Map-Reduce para La Licuadora.

MAP (paralelo): Destilador + Etiquetador procesan fragmentos en lotes vía hilos.
REDUCE (secuencial): Traductor de código, Arquitecto y escritura .md — un solo flujo.

Variables de entorno:
  MONARCA_MAP_WORKERS  — hilos simultáneos (default 4)
  OLLAMA_NUM_PARALLEL  — peticiones paralelas en Ollama (default = MAP_WORKERS)
  MONARCA_SOLO_DESTILACION — 1 = Fase 2: tubería sin Chroma/Códice (Track B diferido)
"""

from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TQDM_DISABLE", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

from monarca_hardware import MAP_WORKERS, PERFIL_HARDWARE

os.environ.setdefault("OLLAMA_NUM_PARALLEL", str(MAP_WORKERS))

from carnicero import (
    UMBRAL_DOCUMENTO_MASIVO,
    procesar as carnicero_procesar,
)
from clasificador import procesar as clasificador_procesar
from ensamblador import ensamblar_lote, ensamblar_tematica_sesion
from analista_guardia import emitir_pasaportes_lote
from monarca_io import sanitizar_texto_entrada, silenciar_consola
from monarca_pipeline import (
    append_brainstorm,
    archivo_brainstorm,
    es_basura_analista,
    es_contenido_meta_pipeline,
    es_conversacion_qa,
    idea_es_codigo_cristalizado,
    purgar_contenido_codice,
    tiene_frontera_ia,
    es_modo_brainstorm,
    es_modo_diseno,
    extraer_flags_entrada,
    parsear_jerarquia_autoridad,
)
from destilador import procesar as destilador_procesar
from traductor_funciones import procesar_bloques
from separador_tierras import separar_tierras

PREFIJO_ORQUESTADOR = "[ORQUESTADOR]"
logger = logging.getLogger(__name__)

_PATRON_ESTRUCTURA_PRE_DIGESTOR = re.compile(
    r"### \[(?:ARQUITECTO|Monarca|S1 ·|IA ·)",
    re.I,
)

_JERARQUIA_VACIA: dict = {
    "directrices": [],
    "soporte_ia": [],
    "correcciones": [],
    "texto_priorizado": "",
    "texto_destilacion": "",
    "hubo_separacion": False,
    "hubo_correccion": False,
    "segmentos_voz": [],
}


def _avisar_trazabilidad(
    mensaje: str,
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    logger.info(mensaje)
    if on_progreso is not None:
        try:
            on_progreso(mensaje)
        except (UnicodeEncodeError, OSError, ValueError):
            from monarca_io import log_terminal

            log_terminal(mensaje)


def _tiene_estructura_pre_digestor(cuerpo: str) -> bool:
    return bool(_PATRON_ESTRUCTURA_PRE_DIGESTOR.search(cuerpo or ""))


def _es_paquete_pre_digestor_v4(
    meta_pre_digestor: dict | None,
    meta_cola: dict | None = None,
    cuerpo: str = "",
) -> bool:
    """Paquete con sello Aduana V4 — monobloque garantizado, sin re-segmentar voces."""
    if not meta_pre_digestor:
        return False
    es_v4 = bool(
        meta_pre_digestor.get("masticador_v4") or meta_pre_digestor.get("supervisores")
    )
    if not es_v4:
        return False
    if meta_cola and str(meta_cola.get("origen") or "") in ("pre_digestor", "checkpoint"):
        return True
    if meta_cola and meta_cola.get("modo_simulacion"):
        return True
    if meta_pre_digestor.get("origen"):
        return True
    return _tiene_estructura_pre_digestor(cuerpo)


def _aplica_bypass_consenso_v4(
    meta_pre_digestor: dict | None,
    *,
    promocion_tribunal: dict | None = None,
    meta_cola: dict | None = None,
    meta_hilo: dict | None = None,
) -> bool:
    """
    Confía en S1–S3 + enrutamiento V5; omite Juez LLM salvo ambigüedad real.
    Evalúa V5 antes de evaluar_triage_consenso — destino firme compostera/codice
    sin v5_requiere_juicio_llm → bypass directo.
    """
    if not meta_pre_digestor:
        return False
    if promocion_tribunal and promocion_tribunal.get("decision"):
        return False
    es_v4 = bool(
        meta_pre_digestor.get("masticador_v4") or meta_pre_digestor.get("supervisores")
    )
    if not es_v4:
        return bool(meta_pre_digestor.get("atajo_codigo_operativo"))
    from triage_consenso import calcular_enrutamiento_v5, v5_requiere_juicio_llm

    enrut = calcular_enrutamiento_v5(meta_pre_digestor, meta_hilo=meta_hilo)
    if not enrut:
        return False
    if v5_requiere_juicio_llm(meta_pre_digestor, enrut):
        return False
    destino = enrut.get("destino_preferente")
    if destino in ("codice", "compostera"):
        return True
    return destino == "neutral" and bool(meta_pre_digestor.get("maletin_efimero"))


def _triage_desde_pre_digestor_enriquecido(
    meta_pre_digestor: dict,
    meta_hilo: dict,
    *,
    on_progreso: Callable[[str], None] | None = None,
) -> dict:
    from pre_digestor import triage_desde_pre_digestor
    from triage_consenso import _fusionar_pistas_pre_digestor_v4

    triage = triage_desde_pre_digestor(meta_pre_digestor)
    triage["meta_hilo"] = meta_hilo
    triage["pistas"] = _fusionar_pistas_pre_digestor_v4(
        triage.get("pistas") or {},
        meta_pre_digestor,
    )
    if meta_hilo.get("engrapado_v4"):
        triage["pistas"]["hilo_engrapado"] = True
        triage["pistas"]["engrapado_v4"] = True
    from triage_consenso import calcular_enrutamiento_v5

    enrut = calcular_enrutamiento_v5(meta_pre_digestor, meta_hilo=meta_hilo)
    triage["enrutamiento_v5"] = enrut
    triage.setdefault("pistas", {})["enrutamiento_v5"] = enrut
    destino = enrut.get("destino_preferente", "neutral")
    _avisar_trazabilidad(
        "[BYPASS-V4] Consenso LLM/Chroma omitidos — confianza Aduana S1–S3 "
        f"· destino V5={destino} · pre_etiqueta={meta_pre_digestor.get('pre_etiqueta', 'GENERAL')}",
        on_progreso,
    )
    _avisar_trazabilidad(
        f"[BYPASS-V4] Perfil dominante={enrut.get('intencion_dominante', '?')} · "
        f"encadenar={'sí' if enrut.get('debe_encadenar') else 'no'} · "
        f"aislamiento={'sí' if enrut.get('modo_aislamiento') else 'no'}",
        on_progreso,
    )
    if enrut.get("corregido_por_contenido") or enrut.get("tipo_intervencion_monarca"):
        _avisar_trazabilidad(
            f"[BYPASS-V4] Lectura Monarca · tipo={enrut.get('tipo_intervencion_monarca', '?')} "
            f"· corregido={'sí' if enrut.get('corregido_por_contenido') else 'no'}",
            on_progreso,
        )
    return triage


def _refinar_enrutamiento_v5_en_triage(
    triage: dict,
    meta_pre_digestor: dict | None,
    meta_hilo: dict | None,
) -> dict:
    """Re-calcula V5 con contexto hilo (consenso LLM u otras rutas)."""
    if not meta_pre_digestor:
        return triage
    from triage_consenso import calcular_enrutamiento_v5

    enrut = calcular_enrutamiento_v5(
        meta_pre_digestor,
        meta_hilo=meta_hilo or triage.get("meta_hilo"),
    )
    out = dict(triage)
    out["enrutamiento_v5"] = enrut
    pistas = dict(out.get("pistas") or {})
    pistas["enrutamiento_v5"] = enrut
    out["pistas"] = pistas
    return out


def _sanear_meta_voces_antes_triage(
    meta_pre_digestor: dict | None,
    *,
    texto_crudo: str = "",
    on_progreso: Callable[[str], None] | None = None,
) -> dict | None:
    """Guard voz Monarca + re-Aduana opcional (Fase 2) antes del triage."""
    if not isinstance(meta_pre_digestor, dict):
        return meta_pre_digestor
    from pre_digestor import sanear_voces_meta_fase2

    def _avisar(msg: str, _pct: float = 0.0, _pend: str = "") -> None:
        _avisar_trazabilidad(msg, on_progreso)

    return sanear_voces_meta_fase2(
        meta_pre_digestor,
        texto_crudo=texto_crudo,
        on_progreso=_avisar if on_progreso else None,
    )


def _autoridad_exige_segmentacion(jerarquia: dict | None) -> bool:
    """Hard-lock: varios segmentos de voz → prohibido monobloque en Carnicero."""
    if not jerarquia:
        return False
    directrices = jerarquia.get("directrices") or []
    soporte = jerarquia.get("soporte_ia") or []
    segmentos = jerarquia.get("segmentos_voz") or []
    if len(directrices) > 1 or len(segmentos) > 1:
        return True
    if jerarquia.get("hubo_separacion") and soporte:
        return True
    return False


def _fragmentar_segmento_unico(
    texto: str,
    umbral: float,
    *,
    monobloque: bool,
    omitir_separador: bool = False,
) -> tuple[list[str], list]:
    """Separador de Tierras + Carnicero sobre un segmento de texto natural."""
    if omitir_separador:
        seg = (texto or "").strip()
        if not seg:
            return [], []
        if monobloque:
            return [seg], []
        trozos = carnicero_procesar(seg, umbral=umbral)
        return (trozos if trozos else [seg]), []

    separacion = separar_tierras(texto)
    fragmentos: list[str] = []

    if separacion.tiene_texto:
        if monobloque:
            segmentos = [s.strip() for s in separacion.segmentos_texto if s.strip()]
            if segmentos:
                fragmentos.append("\n\n".join(segmentos))
        else:
            for segmento in separacion.segmentos_texto:
                seg = segmento.strip()
                if not seg:
                    continue
                if monobloque:
                    fragmentos.append(seg)
                    continue
                try:
                    from separador_tierras import texto_es_codigo_puro_operativo

                    if texto_es_codigo_puro_operativo(seg):
                        fragmentos.append(seg)
                        continue
                except ImportError:
                    pass
                trozos = carnicero_procesar(seg, umbral=umbral)
                if trozos:
                    fragmentos.extend(trozos)
                else:
                    fragmentos.append(seg)

    if not fragmentos and not separacion.bloques_codigo and texto.strip():
        fragmentos = [texto.strip()]

    return fragmentos, separacion.bloques_codigo


def _fragmentar_texto(
    texto: str,
    umbral: float,
    *,
    monobloque: bool = False,
    jerarquia: dict | None = None,
    omitir_separador: bool = False,
) -> tuple[list[str], list]:
    """Separador de Tierras + Carnicero solo sobre texto natural."""
    if _autoridad_exige_segmentacion(jerarquia) and not omitir_separador:
        partes = list(jerarquia.get("directrices") or [])
        partes.extend(jerarquia.get("soporte_ia") or [])
        fragmentos: list[str] = []
        bloques_codigo: list = []
        for parte in partes:
            p = (parte or "").strip()
            if not p:
                continue
            frags, codes = _fragmentar_segmento_unico(
                p, umbral, monobloque=False, omitir_separador=False
            )
            fragmentos.extend(frags)
            bloques_codigo.extend(codes)
        if fragmentos or bloques_codigo:
            return fragmentos, bloques_codigo

    return _fragmentar_segmento_unico(
        texto,
        umbral,
        monobloque=monobloque,
        omitir_separador=omitir_separador,
    )


def ejecutar_modo_brainstorm(
    texto_crudo: str,
    on_progreso: Callable[[str], None] | None = None,
    triage: dict | None = None,
    *,
    solo_destilacion: bool | None = None,
) -> dict:
    """Track B — Living Backlog: destila, indexa Chroma sandbox y sync temático."""
    from staging_fase2 import solo_destilacion_activo
    from track_b_incubacion import ejecutar_track_b

    if solo_destilacion is None:
        solo_destilacion = solo_destilacion_activo()

    if on_progreso:
        motivo = (triage or {}).get("motivo", "")
        on_progreso(
            "[TRACK-B] Triage → Living Backlog (Chroma capa 3, sin sync al Códice)."
            + (f" · {motivo[:80]}" if motivo else "")
        )
    return ejecutar_track_b(
        texto_crudo,
        on_progreso=on_progreso,
        triage=triage,
        solo_destilacion=solo_destilacion,
    )


def _traducir_codigo(
    bloques_codigo: list,
    workers: int,
    *,
    apendice_completo: bool = True,
) -> list[dict]:
    if not bloques_codigo:
        return []
    return procesar_bloques(
        bloques_codigo,
        workers=workers,
        apendice_completo=apendice_completo,
    )


def _bloque_codigo_desde_maletin(
    maletin: str,
    meta_pre_digestor: dict | None,
    contexto: str,
) -> list:
    """Reconstruye BloqueCodigo operativo desde el maletín oculto de la cola."""
    from separador_tierras import BloqueCodigo, bloque_codigo_es_operativo

    codigo = (maletin or "").strip()
    if not codigo:
        return []
    enc = (meta_pre_digestor or {}).get("codigo_encapsulado") or {}
    bloque = BloqueCodigo(
        indice=0,
        lenguaje=str(enc.get("lenguaje") or "python"),
        codigo=codigo,
        contexto_antes=(contexto or "")[:3000],
        contexto_despues="",
    )
    if bloque_codigo_es_operativo(bloque):
        return [bloque]
    return []


def _aplicar_maletin_a_bloques(bloques: list, maletin: str) -> list:
    if not maletin or not bloques:
        return bloques
    principal = max(bloques, key=lambda b: len(b.codigo))
    if len(maletin.strip()) > len(principal.codigo):
        principal.codigo = maletin.strip()
    return bloques


def _normalizar_ideas_lote(
    ideas: list[dict],
    triage: dict | None = None,
    meta_pre_digestor: dict | None = None,
) -> list[dict]:
    """Purga meta/código residual; en Track A V4 conserva carnita S1 aunque suene plática."""
    salida: list[dict] = []
    autorizado = bool(triage and triage.get("regla_cerrada_autorizada"))
    meta = dict(meta_pre_digestor or {})
    enrut = dict((triage or {}).get("enrutamiento_v5") or {})
    destino_codice = enrut.get("destino_preferente") == "codice"
    pase_track_a = bool(
        destino_codice
        and (
            bool(enrut.get("tie_breaker_tactico"))
            or bool(meta.get("masticador_v4"))
            or autorizado
        )
    )

    for idea in ideas:
        raw = (idea.get("texto") or "").strip()
        if idea_es_codigo_cristalizado(idea):
            texto = raw
        elif pase_track_a:
            from monarca_pipeline import extirpar_andamiaje_pre_digestor

            texto = raw or _texto_fallback_v4(meta)
            if texto:
                limpio = extirpar_andamiaje_pre_digestor(texto).strip()
                texto = limpio or texto
            if not texto:
                texto = _texto_fallback_v4(meta)
        else:
            purgado = purgar_contenido_codice(raw).strip()
            if purgado:
                texto = purgado
            elif raw and not es_basura_analista(raw):
                texto = raw
            else:
                texto = ""
            if not texto or es_basura_analista(texto):
                fallback = _texto_fallback_v4(meta)
                if fallback and not es_basura_analista(fallback):
                    texto = fallback
                else:
                    continue
        if not texto.strip():
            continue
        bloque = dict(idea)
        bloque["texto"] = texto
        if meta and not bloque.get("meta_pre_digestor"):
            bloque["meta_pre_digestor"] = dict(meta)
        if autorizado:
            bloque["triage_estado"] = triage.get("estado")
            bloque["regla_cerrada_autorizada"] = True
        salida.append(bloque)
    return salida


def _texto_fallback_v4(meta: dict) -> str:
    """Reconstruye carnita operativa desde voces S1 cuando el destilador vacía."""
    from monarca_pipeline import extirpar_andamiaje_pre_digestor

    voces = dict(meta.get("voces") or {})
    radio = dict(meta.get("radiografia_ia") or {})
    partes: list[str] = []
    monarca = str(voces.get("texto_arquitecto") or "").strip()
    if monarca:
        partes.append(f"**Monarca:** {monarca}")
    ia_exp = str(radio.get("explicacion_util") or voces.get("texto_ia") or "").strip()
    if ia_exp:
        partes.append(f"**IA:** {ia_exp[:2500]}")
    t = "\n\n".join(partes).strip()
    if t:
        limpio = extirpar_andamiaje_pre_digestor(t)
        return limpio.strip() or t
    return ""


def _priorizar_etiqueta_s3(
    ideas: list[dict],
    meta_pre_digestor: dict | None,
) -> list[dict]:
    """Alinea etiqueta primaria con temas S3 (verde > primer tema)."""
    if not ideas:
        return ideas
    meta = dict(meta_pre_digestor or {})
    temas = list(meta.get("temas_preliminares") or [])
    pos = dict(meta.get("temas_posibilidad") or {})
    verdes = [t for t in temas if str(pos.get(t) or "").lower() == "verde"]
    primaria = verdes[0] if verdes else (temas[0] if temas else "")
    if not primaria:
        return ideas
    from pipeline_etiquetas import normalizar_lista_etiquetas

    for idea in ideas:
        if idea.get("tipo") == "concepto_codigo":
            continue
        sec = [e for e in (idea.get("etiquetas") or []) if e != primaria]
        idea["etiqueta"] = primaria
        idea["etiquetas"] = normalizar_lista_etiquetas([primaria] + sec)
        idea["etiqueta_autoridad"] = "s3"
        idea["etiqueta_autoridad_firme"] = True
    return ideas


def _dominio_codigo_cristalizado(
    triage: dict | None,
    meta_pre_digestor: dict | None = None,
) -> bool:
    """True si el perfil de intención aplasta hacia código operativo."""
    meta = meta_pre_digestor or {}
    if meta.get("maletin_efimero"):
        return False
    if triage and triage.get("atajo_codigo_operativo"):
        return True
    if meta.get("atajo_codigo_operativo"):
        return True
    if str(meta.get("intencion_dominante") or "").lower() == "codigo_cristalizado":
        return True
    if str(meta.get("intencion_arquitecto") or "").lower() == "codigo_cristalizado":
        return True
    enrut = (triage or {}).get("enrutamiento_v5") or {}
    if enrut.get("intencion_dominante") == "codigo_cristalizado":
        return True
    return False


def _alinear_etiquetas_codigo_dominante(
    ideas: list[dict],
    *,
    triage: dict | None = None,
    meta_pre_digestor: dict | None = None,
) -> list[dict]:
    """
    Si el dominio es código cristalizado, hereda la etiqueta del Traductor
    para unificar el encabezado Markdown del lote intra-sesión.
    """
    if not ideas or not _dominio_codigo_cristalizado(triage, meta_pre_digestor):
        return ideas
    etiqueta_traductor = next(
        (
            i.get("etiqueta")
            for i in ideas
            if i.get("tipo") == "concepto_codigo" and i.get("etiqueta")
        ),
        "#Logica_Tecnica",
    )
    for idea in ideas:
        if idea.get("tipo") == "concepto_codigo":
            continue
        idea["etiqueta"] = etiqueta_traductor
        if idea.get("etiquetas"):
            idea["etiquetas"] = [etiqueta_traductor]
    return ideas


@dataclass
class EstadoParalelo:
    lock: threading.Lock = field(default_factory=threading.Lock)
    logs: list[str] = field(default_factory=list)
    fragmentos_encolados: int = 0
    fragmentos_destilados: int = 0
    fragmentos_etiquetados: int = 0
    etapa_por_fragmento: dict[int, str] = field(default_factory=dict)
    error: str | None = None
    terminado: bool = False


def _workers_efectivos(total_fragmentos: int, workers: int | None = None) -> int:
    limite = workers if workers is not None else MAP_WORKERS
    return max(1, min(limite, total_fragmentos))


def _ejecutar_tuberia_map_reduce(
    texto_limpio: str,
    contenedor_progreso=None,
    umbral_carnicero: float = 0.45,
    on_progreso: Callable[[str], None] | None = None,
    workers: int | None = None,
    triage: dict | None = None,
    meta_cola: dict | None = None,
    maletin_codigo: str = "",
    meta_pre_digestor: dict | None = None,
) -> tuple[list[str], list[str], list[dict], str]:
    """
    Carnicero (secuencial) → MAP paralelo (Destilador + Etiquetador) → REDUCE secuencial (Traductor).
    """
    workers = workers or MAP_WORKERS
    estado = EstadoParalelo()
    logs: list[str] = []
    log_lock = threading.Lock()
    modo = f"Map-Reduce · {PERFIL_HARDWARE} · {min(workers, 99)} hilos"

    def registrar(mensaje: str) -> None:
        with log_lock:
            logs.append(mensaje)
            if len(logs) > 50:
                del logs[:-50]

    def snapshot(indice_actual: int | None = None, etapa: str = "") -> dict:
        with estado.lock:
            etapas = dict(estado.etapa_por_fragmento)
            if indice_actual is not None and etapa:
                etapas[indice_actual] = etapa
            return {
                "logs": list(logs),
                "encolados": estado.fragmentos_encolados,
                "destilados": estado.fragmentos_destilados,
                "etiquetados": estado.fragmentos_etiquetados,
                "etapas": etapas,
                "activa": indice_actual is not None,
                "error": None,
                "modo": modo,
            }

    def refrescar_ui(indice: int | None = None, etapa: str = "", final: bool = False) -> None:
        if contenedor_progreso is None:
            return
        with contenedor_progreso.container():
            _render_progreso_ui(snapshot(indice, etapa), final=final)

    def avisar(mensaje: str) -> None:
        registrar(mensaje)
        if on_progreso is not None:
            on_progreso(mensaje)

    def marcar_etapa(indice: int, etapa: str) -> None:
        with estado.lock:
            estado.etapa_por_fragmento[indice] = etapa

    avisar(
        f"{PREFIJO_ORQUESTADOR} {modo} "
        f"({len(texto_limpio)} caracteres) — Separador de Tierras..."
    )
    refrescar_ui(etapa="iniciando")

    flags, cuerpo_flags = extraer_flags_entrada(texto_limpio)
    paquete_v4 = _es_paquete_pre_digestor_v4(
        meta_pre_digestor,
        meta_cola,
        cuerpo_flags,
    )
    if paquete_v4:
        avisar(
            "[BYPASS-V4] Monobloque forzado — parsear_jerarquia_autoridad omitido "
            "(estructura ### [ARQUITECTO · …] de Aduana S1)."
        )
        jerarquia = dict(_JERARQUIA_VACIA)
        monobloque = True
        exige_segmentacion = False
        omitir_separador_v4 = True
        texto_carnicero = cuerpo_flags
    else:
        monobloque = es_modo_diseno(flags, cuerpo_flags)
        jerarquia = parsear_jerarquia_autoridad(cuerpo_flags)
        es_qa = es_conversacion_qa(cuerpo_flags)
        historial_ia = es_qa or tiene_frontera_ia(cuerpo_flags)
        exige_segmentacion = _autoridad_exige_segmentacion(jerarquia)
        if exige_segmentacion:
            monobloque = False
        elif meta_cola and meta_cola.get("modo_ingesta") == "tematico_cronologico":
            monobloque = True
        elif historial_ia and len(cuerpo_flags) < UMBRAL_DOCUMENTO_MASIVO:
            monobloque = True
        omitir_separador_v4 = False
        if historial_ia:
            texto_carnicero = cuerpo_flags
        elif jerarquia.get("hubo_separacion"):
            texto_carnicero = jerarquia["texto_destilacion"]
        else:
            texto_carnicero = cuerpo_flags

    atajo_pre = bool(
        (triage or {}).get("atajo_codigo_operativo")
        or (meta_pre_digestor or {}).get("atajo_codigo_operativo")
    )
    omitir_separador = omitir_separador_v4 or atajo_pre
    if omitir_separador and not omitir_separador_v4 and atajo_pre:
        monobloque = True
        avisar(
            "[PRE-DIGESTOR] Map-Reduce monobloque — Separador omitido (atajo código legacy)."
        )
    elif omitir_separador_v4:
        avisar(
            "[BYPASS-V4] Separador/Carnicero en monobloque — sin re-escaneo de "
            f"{len(cuerpo_flags):,} chars."
        )

    if jerarquia.get("hubo_separacion"):
        seg = jerarquia.get("segmentos_voz") or []
        avisar(
            f"[AUTORIDAD] Bloque contiguo · {len(jerarquia.get('directrices', []))} directriz(es) · "
            f"IA soporte={len(jerarquia.get('soporte_ia', []))}"
            + (f" · {len(seg)} segmento(s)" if seg else "")
            + (" · override" if jerarquia.get("hubo_correccion") else "")
        )

    with silenciar_consola():
        fragmentos_raw, bloques_codigo = _fragmentar_texto(
            texto_carnicero,
            umbral_carnicero,
            monobloque=monobloque,
            jerarquia=jerarquia,
            omitir_separador=omitir_separador,
        )

    if exige_segmentacion:
        n_seg = len(jerarquia.get("segmentos_voz") or []) or (
            len(jerarquia.get("directrices") or []) + len(jerarquia.get("soporte_ia") or [])
        )
        avisar(
            f"[CARNICERO] Autoridad · {n_seg} segmento(s) — "
            "segmentación obligatoria (monobloque bloqueado)."
        )
    elif meta_cola and meta_cola.get("modo_ingesta") == "tematico_cronologico":
        avisar("[CARNICERO] Bloque temático de cola — digestión monobloque (sin fragmentar).")
    elif paquete_v4:
        avisar("[BYPASS-V4] Carnicero omitido — 1 monobloque Aduana (sin embeddings).")
    elif monobloque:
        avisar("[CARNICERO] Modo diseño — documento monobloque (sin fragmentar).")

    if bloques_codigo:
        avisar(
            f"[SEPARADOR] {len(bloques_codigo)} bloque(s) de código en prosa "
            "(no maletín efímero — re-parse local)."
        )

    if not fragmentos_raw and bloques_codigo:
        avisar("[CARNICERO] Entrada solo código — saltando licuadora de texto.")
    elif not fragmentos_raw:
        fragmentos_raw = [texto_limpio]

    total = len(fragmentos_raw)
    estado.fragmentos_encolados = total
    avisar(f"[CARNICERO] {total} fragmento(s) de texto detectados.")
    refrescar_ui(etapa="carnicero")

    destilados: list[str] = []
    ideas: list[dict] = []

    if total > 0:
        hilos = _workers_efectivos(total, workers)
        enrut = (triage or {}).get("enrutamiento_v5") or {}
        from staging_fase2 import forzar_destilador_ollama_activo

        forzar_dest = forzar_destilador_ollama_activo()
        omitir_destilador_v4 = bool(
            paquete_v4
            and enrut.get("destino_preferente") == "compostera"
            and not forzar_dest
        )
        destilador_mecanico_v4 = bool(
            paquete_v4
            and enrut.get("destino_preferente") == "codice"
            and not forzar_dest
        )
        if paquete_v4 and not omitir_destilador_v4:
            from monarca_pipeline import extirpar_andamiaje_pre_digestor

            fragmentos_raw = [
                extirpar_andamiaje_pre_digestor(f) for f in fragmentos_raw
            ]
        if omitir_destilador_v4:
            avisar(
                "[BYPASS-V4] Destilador Ollama omitido — destino Compostera "
                "(S2 ya podó saludos; texto directo a Etiquetador)."
            )
            destilados = list(fragmentos_raw)
        elif destilador_mecanico_v4:
            avisar(
                "[BYPASS-V4] Destilador mecánico V4 — conserva carnita S1 "
                "(sin reescritura Ollama)."
            )
            destilados = [f.strip() or f for f in fragmentos_raw]
        else:
            avisar(
                f"[MAP] Lanzando {min(workers, total)} Destilador(es) en paralelo "
                f"sobre {total} fragmento(s)..."
            )
            refrescar_ui(etapa="map-destilador")

            destilados_por_indice: dict[int, str] = {}

            def _destilar(indice: int, fragmento: str) -> tuple[int, str]:
                with silenciar_consola():
                    jfrag = (
                        jerarquia
                        if jerarquia.get("hubo_separacion") and total == 1
                        else None
                    )
                    return indice, destilador_procesar(fragmento, jerarquia=jfrag)

            with ThreadPoolExecutor(max_workers=hilos) as pool:
                futures = [
                    pool.submit(_destilar, indice, fragmento)
                    for indice, fragmento in enumerate(fragmentos_raw)
                ]
                for future in as_completed(futures):
                    indice, destilado = future.result()
                    destilados_por_indice[indice] = destilado
                    with estado.lock:
                        estado.fragmentos_destilados = len(destilados_por_indice)
                    marcar_etapa(indice, "destilado")
                    refrescar_ui(indice, "destilado")
                    avisar(f"[DESTILADOR] Fragmento {indice + 1}/{total} listo.")

            destilados = [destilados_por_indice[i] for i in range(total)]

        avisar(
            f"[MAP] Lanzando {min(workers, total)} Etiquetador(es) en paralelo..."
        )
        refrescar_ui(etapa="map-etiquetador")

        ideas_por_indice: dict[int, dict] = {}

        def _etiquetar(indice: int, destilado: str) -> tuple[int, dict]:
            with silenciar_consola():
                return indice, clasificador_procesar(destilado)

        with ThreadPoolExecutor(max_workers=hilos) as pool:
            futures = [
                pool.submit(_etiquetar, indice, destilado)
                for indice, destilado in enumerate(destilados)
            ]
            for future in as_completed(futures):
                indice, idea = future.result()
                ideas_por_indice[indice] = idea
                with estado.lock:
                    estado.fragmentos_etiquetados = len(ideas_por_indice)
                marcar_etapa(indice, "completo")
                refrescar_ui(indice, "completo")
                avisar(
                    f"[ETIQUETADORA] Fragmento {indice + 1}/{total} → "
                    f"{', '.join(idea.get('etiquetas') or [idea.get('etiqueta', '#General')])}"
                )

        ideas = [ideas_por_indice[i] for i in range(total)]

    if bloques_codigo:
        n_bloques = len(bloques_codigo)
        hilos_codigo = _workers_efectivos(n_bloques, workers)
        avisar(
            f"[MAP] Traductor de código: {hilos_codigo} hilo(s) en paralelo "
            f"sobre {n_bloques} bloque(s)..."
        )
        refrescar_ui(etapa="map-traductor")
        ideas_codigo = _traducir_codigo(bloques_codigo, workers)
        ideas_codigo = [
            idea
            for idea in ideas_codigo
            if idea.get("texto", "").strip()
            and not es_contenido_meta_pipeline(idea.get("texto", ""))
        ]
        if ideas_codigo:
            avisar(
                f"[TRADUCTOR] {len(ideas_codigo)} bloque(s) → "
                f"#Logica_Tecnica (matriz multi-concepto + apéndice crudo)."
            )
        ideas.extend(ideas_codigo)

    ideas = _normalizar_ideas_lote(
        ideas,
        triage=triage,
        meta_pre_digestor=meta_pre_digestor,
    )
    ideas = _priorizar_etiqueta_s3(ideas, meta_pre_digestor)
    ideas = _alinear_etiquetas_codigo_dominante(
        ideas,
        triage=triage,
        meta_pre_digestor=meta_pre_digestor,
    )

    if ideas and triage:
        from triage_consenso import aplicar_meta_triage

        ideas = aplicar_meta_triage(ideas, triage)
        if triage.get("regla_cerrada_autorizada"):
            for idea in ideas:
                idea["regla_cerrada_autorizada"] = True

    saltar_ensamblador = bool(
        triage
        and triage.get("atajo_codigo_operativo")
        and len(ideas) == 1
        and ideas[0].get("tipo") == "concepto_codigo"
    )

    if ideas and saltar_ensamblador:
        avisar(
            "[ENSAMBLADOR] Atajo código operativo — 1 bloque Traductor; "
            "sin fusión ni pasaportes."
        )
    elif ideas:
        avisar(
            f"[ENSAMBLADOR] Pre-consolidación intra-lote ({len(ideas)} fragmento(s))..."
        )
        refrescar_ui(etapa="combiner")
        ideas, stats_ens = ensamblar_lote(ideas, on_progreso=avisar)
        if stats_ens["grupos_fusionados"]:
            avisar(
                f"[ENSAMBLADOR] {stats_ens['entrada']} → {stats_ens['salida']} bloque(s) · "
                f"{stats_ens['grupos_fusionados']} grupo(s) fusionado(s) · "
                f"{stats_ens['fragmentos_absorbidos']} fragmento(s) absorbido(s)."
            )
        else:
            avisar("[ENSAMBLADOR] Sin grupos repetidos por etiqueta — lote intacto.")

        avisar(
            f"[ENSAMBLADOR] Fusión temática de sesión ({len(ideas)} bloque(s))..."
        )
        ideas, stats_tema = ensamblar_tematica_sesion(ideas, on_progreso=avisar)
        if stats_tema.get("temas_fusionados", 0) > 0:
            avisar(
                f"[ENSAMBLADOR] {stats_tema['temas_fusionados']} tema(s) unificado(s) · "
                f"{stats_tema['entrada']} → {stats_tema['salida']} bloque(s)."
            )

        avisar(
            f"[ANALISTA-GUARDIA] Pre-arquitectura · pasaportes Capa 1/2/3 "
            f"({len(ideas)} bloque(s))..."
        )
        ctx_maletin = str((meta_pre_digestor or {}).get("contexto_maletin") or "").strip()
        if ctx_maletin:
            for idea in ideas:
                idea.setdefault("contexto_maletin", ctx_maletin)
        refrescar_ui(etapa="pasaportes")
        ideas, stats_pas = emitir_pasaportes_lote(ideas, on_progreso=avisar)
        avisar(
            f"[ANALISTA-GUARDIA] {stats_pas['total']} pasaporte(s) · "
            f"C1={stats_pas['c1']} · C2={stats_pas['c2']} · C3={stats_pas['c3']}"
        )

    avisar(f"{PREFIJO_ORQUESTADOR} Tubería Map-Reduce finalizada.")
    refrescar_ui(final=True)

    texto_final = "\n\n".join(idea["texto"].strip() for idea in ideas if idea["texto"].strip())
    return fragmentos_raw, destilados, ideas, texto_final or texto_limpio


def _finalizar_maletin_efimero(
    meta_cola: dict | None,
    on_progreso: Callable[[str], None] | None = None,
) -> None:
    from maletin_efimero import purgar_desde_cola

    ctx = dict(meta_cola or {})
    if ctx.get("id") and not ctx.get("unidad_id"):
        ctx["unidad_id"] = ctx["id"]
    if purgar_desde_cola(ctx):
        _avisar_trazabilidad(
            "[MALETIN-EFIMERO] Cristalización purgada de RAM.",
            on_progreso,
        )


def ejecutar_tuberia_paralela(
    texto_crudo: str,
    contenedor_progreso=None,
    umbral_carnicero: float = 0.45,
    on_progreso: Callable[[str], None] | None = None,
    workers: int | None = None,
    promocion_tribunal: dict | None = None,
    meta_cola: dict | None = None,
    on_enrut_ejecutado: Callable[[dict], None] | None = None,
) -> tuple[list[str], list[str], list[dict], str]:
    """
    Ejecuta la tubería Map-Reduce (Streamlit y CLI usan el mismo camino).
    """
    from estado_unidad import reset_estado_unidad

    lote = dict((meta_cola or {}).get("lote_tematico") or {})
    texto_unidad_reset = str(
        (meta_cola or {}).get("texto_crudo_unidad")
        or texto_crudo
        or ""
    )
    reset_estado_unidad(
        on_progreso=on_progreso,
        meta_cola=meta_cola,
    )
    if lote:
        _avisar_trazabilidad(
            f"[LOTE-TEMATICO] Lote {lote.get('indice', '?')}/{lote.get('total_lotes', '?')} "
            f"· módulo {lote.get('posicion', '?')}/{lote.get('tamano_lote', '?')} "
            f"· {'continúa banda' if lote.get('continua_lote') else 'nuevo lote'} "
            f"· {', '.join(lote.get('etiquetas') or []) or 'sin S3'}",
            on_progreso,
        )

    from triage_consenso import deduplicar_parrafos_crudos

    texto_limpio = deduplicar_parrafos_crudos(sanitizar_texto_entrada(texto_crudo))
    if not texto_limpio:
        raise ValueError("El texto de entrada quedó vacío tras la limpieza.")

    from pre_digestor import (
        extraer_cuerpo_sin_frontmatter,
        parsear_frontmatter_pre_digestor,
    )

    meta_fm = parsear_frontmatter_pre_digestor(texto_limpio)
    meta_pre_digestor = (meta_cola or {}).get("meta_pre_digestor") or meta_fm
    if isinstance(meta_pre_digestor, dict):
        meta_pre_digestor = dict(meta_pre_digestor)
    elif meta_pre_digestor is None:
        meta_pre_digestor = {}

    ctx_cola = dict(meta_cola or {})
    if ctx_cola.get("id") and not ctx_cola.get("unidad_id"):
        ctx_cola["unidad_id"] = ctx_cola["id"]
    from maletin_efimero import contexto_desde_cola

    contexto_maletin = contexto_desde_cola(ctx_cola)
    if contexto_maletin:
        meta_pre_digestor["contexto_maletin"] = contexto_maletin
        meta_pre_digestor["maletin_efimero"] = True
        meta_pre_digestor["atajo_codigo_operativo"] = False
        _avisar_trazabilidad(
            f"[MALETIN-EFIMERO] Contexto Analista · {len(contexto_maletin)} chars "
            "(script en RAM — no va al Códice)",
            on_progreso,
        )
    texto_crudo_unidad = str((meta_cola or {}).get("texto_crudo_unidad") or "")

    meta_pre_digestor = _sanear_meta_voces_antes_triage(
        meta_pre_digestor,
        texto_crudo=texto_crudo_unidad or texto_crudo,
        on_progreso=on_progreso,
    )
    if isinstance(meta_pre_digestor, dict) and meta_cola is not None:
        meta_cola = dict(meta_cola)
        meta_cola["meta_pre_digestor"] = meta_pre_digestor

    cuerpo_digerido = ""
    if meta_fm:
        _, cuerpo_digerido = extraer_cuerpo_sin_frontmatter(texto_limpio)
        flags, cuerpo = extraer_flags_entrada(cuerpo_digerido or texto_limpio)
    else:
        flags, cuerpo = extraer_flags_entrada(texto_limpio)

    from hilo_sesion import preparar_texto_con_hilo, registrar_hilo_post_proceso
    from triage_consenso import (
        aplicar_meta_triage,
        debe_ir_track_b,
        evaluar_triage_consenso,
    )

    texto_triage, meta_hilo = preparar_texto_con_hilo(
        cuerpo,
        on_progreso=on_progreso,
        meta_cola=meta_cola,
    )

    if _aplica_bypass_consenso_v4(
        meta_pre_digestor,
        promocion_tribunal=promocion_tribunal,
        meta_cola=meta_cola,
        meta_hilo=meta_hilo,
    ):
        if isinstance(meta_pre_digestor, dict):
            meta_pre_digestor = dict(meta_pre_digestor)
            meta_pre_digestor["bypass_consenso_v4"] = True
        triage = _triage_desde_pre_digestor_enriquecido(
            meta_pre_digestor,
            meta_hilo,
            on_progreso=on_progreso,
        )
        _avisar_trazabilidad(
            "[BYPASS-V4] Consenso LLM omitido — triage desde pre-digestor enriquecido",
            on_progreso,
        )
        _avisar_trazabilidad(
            "[BYPASS-V4] Ruteo post-triage — evaluando Track A vs Track B…",
            on_progreso,
        )
    else:
        triage = evaluar_triage_consenso(
            texto_triage,
            texto_crudo_unidad=texto_crudo_unidad or cuerpo,
            on_progreso=on_progreso,
            meta_hilo=meta_hilo,
            promocion_tribunal=promocion_tribunal,
            meta_pre_digestor=meta_pre_digestor,
            usar_llm=True,
        )

    triage = _refinar_enrutamiento_v5_en_triage(
        triage,
        meta_pre_digestor if isinstance(meta_pre_digestor, dict) else None,
        meta_hilo,
    )
    if isinstance(meta_pre_digestor, dict) and meta_pre_digestor.get("bypass_consenso_v4"):
        triage = dict(triage)
        triage["bypass_consenso_v4"] = True

    enrut_ejecutado = dict(triage.get("enrutamiento_v5") or {})
    if enrut_ejecutado and on_enrut_ejecutado:
        on_enrut_ejecutado(enrut_ejecutado)
    if isinstance(meta_pre_digestor, dict) and meta_pre_digestor:
        triage = dict(triage)
        triage["meta_pre_digestor"] = meta_pre_digestor

    from triage_consenso import ESTADO_CONFLICTO_DETECTADO

    if triage.get("estado") == ESTADO_CONFLICTO_DETECTADO:
        from tribunal_conflictos import registrar_ticket

        colision = triage.get("colision") or {}
        ticket = registrar_ticket(
            texto_triage,
            triage,
            colision,
            meta_temporal=triage.get("meta_temporal"),
        )
        if on_progreso:
            on_progreso(
                f"[TRIBUNAL] Conflicto detectado · ticket `{ticket.get('archivo')}` · "
                f"rama `{ticket.get('etiqueta')}` pausada — sin escritura al Códice."
            )
        try:
            from puente_cursor import generar_desde_conflicto_tuberia

            generar_desde_conflicto_tuberia(
                texto=texto_triage,
                triage=triage,
                colision=colision,
                ticket=ticket,
            )
            if on_progreso:
                on_progreso("[PUENTE-CURSOR] diagnostico_cursor.md actualizado para Ctrl+L.")
        except OSError:
            pass
        registrar_hilo_post_proceso(
            texto_nuevo=cuerpo,
            texto_evaluado=texto_triage,
            triage=triage,
            meta_hilo=meta_hilo,
            meta_cola=meta_cola,
            on_progreso=on_progreso,
        )
        idea = {
            "texto": texto_triage,
            "etiqueta": triage.get("etiqueta", "#General"),
            "modo_conflicto": True,
            "ticket": ticket,
            "triage_estado": ESTADO_CONFLICTO_DETECTADO,
            "triage_motivo": triage.get("motivo"),
            "detalle_conflicto": colision.get("motivo", ""),
        }
        _finalizar_maletin_efimero(meta_cola, on_progreso)
        return [], [], [idea], texto_triage

    ir_produccion = not debe_ir_track_b(triage)
    paquete_v4 = _es_paquete_pre_digestor_v4(meta_pre_digestor, meta_cola, cuerpo)

    from separador_tierras import (
        SeparacionTierras,
        separar_tierras,
        texto_es_codigo_puro_operativo,
        unidad_es_codigo_dominante,
    )

    atajo_pre = bool(
        meta_pre_digestor and meta_pre_digestor.get("atajo_codigo_operativo")
    )
    maletin_activo = bool(meta_pre_digestor.get("maletin_efimero"))
    if paquete_v4 and not atajo_pre:
        _avisar_trazabilidad(
            f"[BYPASS-V4] Separador omitido en ruteo — prosa Aduana "
            f"({len(cuerpo):,} chars, sin re-escaneo).",
            on_progreso,
        )
        separacion_codigo = SeparacionTierras(
            segmentos_texto=[cuerpo.strip()] if cuerpo.strip() else [],
            bloques_codigo=[],
        )
        codigo_dominante = False
    else:
        if on_progreso:
            on_progreso(f"[SEPARADOR] Escaneo código ({len(cuerpo):,} chars)…")
        separacion_codigo = separar_tierras(cuerpo)
        codigo_dominante = unidad_es_codigo_dominante(cuerpo, separacion_codigo)
    if (
        not maletin_activo
        and (codigo_dominante or texto_es_codigo_puro_operativo(cuerpo))
    ):
        if on_progreso:
            n_bloques = len(
                [b for b in separacion_codigo.bloques_codigo if b.codigo.strip()]
            )
            on_progreso(
                "[RUTEO-CODIGO] Unidad código-dominante → Track A "
                f"({n_bloques} bloque(s) → #Logica_Tecnica vía Traductor)."
            )
        ir_produccion = True
        triage = dict(triage)
        triage["atajo_codigo_operativo"] = True
        if texto_es_codigo_puro_operativo(cuerpo):
            triage["pase_vip_track_a"] = False
            triage["regla_cerrada_autorizada"] = False
            triage["extraccion"] = ""
        triage["motivo"] = (
            (triage.get("motivo") or "")
            + " · atajo código operativo → producción vía Traductor."
        ).strip(" ·")[:240]

    if ir_produccion and es_modo_brainstorm(flags) and on_progreso:
        on_progreso(
            "[TRIAGE-CONSENSO] Flag [BRAINSTORM] ignorado — consenso cerrado → producción."
        )

    if not ir_produccion:
        enrut = triage.get("enrutamiento_v5") or {}
        from staging_fase2 import forzar_destilador_ollama_activo

        msg_omit = (
            "Map-Reduce/Carnicero/Destilador Ollama omitidos."
            if not forzar_destilador_ollama_activo()
            else "Track B — destilación vía Track B (Escriba + Destilador forzado si aplica)."
        )
        _avisar_trazabilidad(
            "[BYPASS-V4] Track B · Compostera directa "
            f"(destino={enrut.get('destino_preferente', 'compostera')}) — {msg_omit}",
            on_progreso,
        )
        texto_brainstorm = (cuerpo_digerido or cuerpo).strip() if meta_fm else texto_limpio
        if meta_hilo.get("engrapado") and not meta_cola:
            texto_brainstorm = texto_triage
        if es_modo_brainstorm(flags) and on_progreso and not meta_hilo.get("engrapado"):
            on_progreso("[TRACK-B] Flag [BRAINSTORM] — Living Backlog.")
        triage_compostera = dict(triage)
        if meta_cola:
            triage_compostera["meta_cola"] = dict(meta_cola)
            if meta_cola.get("codigo_incompleto_origen"):
                triage_compostera["codigo_incompleto_origen"] = True
        if isinstance(meta_pre_digestor, dict) and meta_pre_digestor:
            triage_compostera["meta_pre_digestor"] = dict(meta_pre_digestor)
        resultado = ejecutar_modo_brainstorm(
            texto_brainstorm,
            on_progreso=on_progreso,
            triage=triage_compostera,
        )
        from triage_consenso import debe_encadenar_turno_v5

        encadenar_hilo = bool(
            meta_hilo.get("engrapado")
            or (
                isinstance(meta_pre_digestor, dict)
                and debe_encadenar_turno_v5(meta_pre_digestor)
            )
        )
        if encadenar_hilo:
            registrar_hilo_post_proceso(
                texto_nuevo=cuerpo,
                texto_evaluado=texto_limpio,
                triage=triage,
                meta_hilo=meta_hilo,
                meta_cola=meta_cola,
                on_progreso=on_progreso,
            )
        idea = {
            "texto": resultado["texto"],
            "etiqueta": resultado.get("etiqueta", triage.get("etiqueta", "#General")),
            "modo_brainstorm": True,
            "archivo_brainstorm": resultado["archivo"],
            "zona": resultado.get("zona"),
            "accion_sandbox": resultado.get("accion_sandbox"),
            "detalle_sandbox": resultado.get("detalle"),
            "triage_estado": triage.get("estado"),
            "triage_motivo": triage.get("motivo"),
            "enrutamiento_v5": dict(triage.get("enrutamiento_v5") or {}),
            "meta_pre_digestor": dict(meta_pre_digestor) if meta_pre_digestor else {},
            "bypass_consenso_v4": bool(triage.get("bypass_consenso_v4")),
            "idea_estrategica_madura": bool(triage.get("idea_estrategica_madura")),
        }
        _finalizar_maletin_efimero(meta_cola, on_progreso)
        return [], [], [idea], resultado["texto"]

    from lexicon_dominio import procesar_instrucciones_lexicon

    aprendidos = procesar_instrucciones_lexicon(texto_limpio)
    if aprendidos and on_progreso is not None:
        terminos = ", ".join(f"`{a}`→`{b}`" for a, b in aprendidos[:5])
        on_progreso(f"[LEXICON] Aprendido: {terminos}")

    texto_produccion = (cuerpo_digerido or cuerpo).strip() if meta_fm else texto_limpio
    paquete_v4_prod = _es_paquete_pre_digestor_v4(
        meta_pre_digestor if isinstance(meta_pre_digestor, dict) else None,
        meta_cola,
        cuerpo,
    )
    from staging_fase2 import forzar_destilador_ollama_activo

    if paquete_v4_prod and not forzar_destilador_ollama_activo():
        from monarca_pipeline import extraer_carnita_bypass_v4
        from prompts.escriba_ensamblador import sanitizar_texto_track_a

        texto_produccion = extraer_carnita_bypass_v4(texto_produccion)
        texto_produccion = sanitizar_texto_track_a(
            texto_produccion,
            meta_pre_digestor=meta_pre_digestor if isinstance(meta_pre_digestor, dict) else None,
        )
        _avisar_trazabilidad(
            f"[BYPASS-V4] Carnita + Escriba mecánico · "
            f"{len(texto_produccion):,} chars (sin meta conversacional).",
            on_progreso,
        )
    elif paquete_v4_prod and forzar_destilador_ollama_activo():
        from monarca_pipeline import extraer_carnita_bypass_v4

        texto_produccion = extraer_carnita_bypass_v4(texto_produccion)
        _avisar_trazabilidad(
            f"[BYPASS-V4] Carnita S1 · {len(texto_produccion):,} chars — "
            "Destilador Ollama forzado (sin Escriba mecánico).",
            on_progreso,
        )
    extraccion = (triage.get("extraccion") or "").strip()
    if extraccion and not triage.get("atajo_codigo_operativo"):
        if on_progreso:
            on_progreso("[TRIAGE-CONSENSO] Producción con regla extraída del consenso.")
        texto_produccion = extraccion

    if paquete_v4:
        _avisar_trazabilidad(
            f"[BYPASS-V4] Track A · Map-Reduce monobloque ({len(texto_produccion):,} chars)…",
            on_progreso,
        )

    fragmentos_raw, destilados, ideas, texto_final = _ejecutar_tuberia_map_reduce(
        texto_produccion,
        contenedor_progreso=contenedor_progreso,
        umbral_carnicero=umbral_carnicero,
        on_progreso=on_progreso,
        workers=workers,
        triage=triage,
        meta_cola=meta_cola,
        maletin_codigo="",
        meta_pre_digestor=meta_pre_digestor if isinstance(meta_pre_digestor, dict) else None,
    )
    ideas = aplicar_meta_triage(ideas, triage)
    registrar_hilo_post_proceso(
        texto_nuevo=cuerpo,
        texto_evaluado=texto_limpio,
        triage=triage,
        meta_hilo=meta_hilo,
        meta_cola=meta_cola,
        on_progreso=on_progreso,
    )
    _finalizar_maletin_efimero(meta_cola, on_progreso)
    return fragmentos_raw, destilados, ideas, texto_final


def _render_progreso_ui(snapshot: dict, final: bool = False) -> None:
    import streamlit as st

    modo = snapshot.get("modo", "paralelo")
    titulo = "Tubería completada" if final else "Tubería en curso..."
    st.markdown(f"**{titulo}** · `{modo}`")

    col1, col2, col3 = st.columns(3)
    col1.metric("Carnicero (encolados)", snapshot["encolados"])
    col2.metric("Destilador (listos)", snapshot["destilados"])
    col3.metric("Etiquetador (listos)", snapshot["etiquetados"])

    if snapshot["etapas"]:
        st.caption("Estado por fragmento:")
        for idx in sorted(snapshot["etapas"].keys()):
            st.text(f"  · Fragmento {idx + 1}: {snapshot['etapas'][idx]}")

    with st.expander("Logs de terminal", expanded=not final):
        for linea in snapshot["logs"][-12:]:
            st.text(linea)
