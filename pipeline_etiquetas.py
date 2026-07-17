"""
Inferencia de etiquetas, fragmentos destino y grafo multi-rama.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

PATRON_CONTENIDO_TACTICO = re.compile(
    r"(?m)"
    r"(?:^\s*\d+\.\s+\S|"
    r"^\s*[\*\-]\s+\S|"
    r"^\s*#{1,3}\s+\S|"
    r"\b(?:ejemplo|umbral|slippage|spread|funding|grid|drawdown|"
    r"websocket|fill|orden|par[a├í]metro|prohibido|nunca|jam[a├í]s)\b|"
    r"[:=]\s*\d+(?:\.\d+)?%?|"
    r"`[a-zA-Z_][\w]*`\s*\(|"
    r"[≡ƒÜ¿≡ƒÆ░≡ƒôè≡ƒ¢á∩╕ÅΓÜá∩╕ÅΓ£àΓ¥î≡ƒÜÇ≡ƒôê])",
    re.IGNORECASE,
)

PATRON_CONTENIDO_CIMIENTO = re.compile(
    r"\b(?:capa 1|capa 2|capa 3|constituci[o├│]n de capas|l[o├│]gica madura|"
    r"protocolo base|variable constante|regla consolidada|"
    r"ideas descartadas|visi[o├│]n a futuro)\b",
    re.IGNORECASE,
)

def inferir_etiqueta_por_contenido(texto: str) -> str | None:
    """Heur├¡stica agn├│stica: prioriza se├▒ales t├⌐cnicas del cuerpo sobre preguntas iniciales."""
    from pipeline_conversacion import contenido_es_tactico_operativo, cuerpo_tecnico_para_clasificacion
    cuerpo = cuerpo_tecnico_para_clasificacion(texto)
    t = cuerpo.lower()
    if not t.strip():
        return None
    senales_arbitraje = sum((1 for k in ('inverso', 'lineal', 'arbitraje', 'convergencia', 'desequilibrio', 'diferencial', 'ltcusdt', 'ltcusd', 'neto', 'slippage', 'vwa', 'cerebro del arbitro', 'cerebro del ├írbitro') if k in t))
    if senales_arbitraje >= 2 or ('inverso' in t and 'lineal' in t):
        return '#Arbitraje_Mercado'
    senales_notif = sum((1 for k in ('telegram', 'enviar_telegram', 'contador_fills', 'reporte de la hora', 'reporte horario', 'botfather', 'userinfobot', 'chat_id', 'telegram_token', 'notificaciones silenciosas') if k in t))
    senales_liquidez = sum((1 for k in ('slippage', 'liquidez', 'order book', 'libro de ├│rdenes', 'bid-ask', 'spread') if k in t))
    if senales_liquidez >= 2 and senales_notif <= 2:
        return '#Gestion_Riesgo'
    if senales_notif >= 2 or ('telegram' in t and 'fill' in t):
        return '#Notificaciones_Alertas'
    if any((k in t for k in ('bybit', 'webhook', 'endpoint', 'websocket', 'pybit'))) and senales_notif >= 1:
        return '#Notificaciones_Alertas'
    if re.search('^\\s*(?:import |def )', cuerpo, re.M) and cuerpo.count('def ') >= 2:
        return '#Logica_Tecnica'
    if contenido_es_tactico_operativo(cuerpo) and senales_notif >= 1:
        return '#Notificaciones_Alertas'
    return None


def inferir_etiquetas_por_contenido(texto: str) -> list[str]:
    """Heur├¡stica multi-rama: slippage + arbitraje ΓåÆ dos etiquetas, no una sola."""
    from pipeline_conversacion import cuerpo_tecnico_para_clasificacion
    tags: list[str] = []
    prim = inferir_etiqueta_por_contenido(texto)
    if prim:
        tags.append(prim)
    cuerpo = cuerpo_tecnico_para_clasificacion(texto).lower()
    if not cuerpo.strip():
        return tags or ['#General']
    reglas: list[tuple[str, tuple[str, ...], int]] = [('#Arbitraje_Mercado', ('arbitraje', 'inverso', 'lineal', 'ltcusdt', 'convergencia'), 2), ('#Gestion_Riesgo', ('slippage', 'liquidez', 'spread', 'order book', 'vwa'), 2), ('#Notificaciones_Alertas', ('telegram', 'contador_fills', 'reporte horario', 'chat_id', 'botfather'), 2), ('#Infraestructura_API', ('websocket', 'pybit', 'endpoint', 'bybit'), 2), ('#Logica_Tecnica', ('def ', 'import ', 'class '), 1)]
    for etiqueta, keys, min_hits in reglas:
        if etiqueta in tags:
            continue
        score = sum((1 for k in keys if k in cuerpo))
        if etiqueta == '#Logica_Tecnica' and re.search('^\\s*def ', cuerpo, re.M):
            score = max(score, 2)
        if score >= min_hits:
            tags.append(etiqueta)
    return tags[:3] if tags else ['#General']


def etiqueta_primaria_s3_firme(idea: dict, meta: dict | None = None) -> str | None:
    """Primera etiqueta verde de S3 (o primer tema si no hay semáforo)."""
    meta = dict(meta or idea.get("meta_pre_digestor") or {})
    temas = list(meta.get("temas_preliminares") or [])
    pos = dict(meta.get("temas_posibilidad") or {})
    verdes = [t for t in temas if str(pos.get(t) or "").lower() == "verde"]
    prim = verdes[0] if verdes else (temas[0] if temas else "")
    if not prim or es_etiqueta_comodin_prohibida(prim):
        return None
    norm = normalizar_lista_etiquetas([prim])
    return norm[0] if norm else None


def etiqueta_autoridad_firme(idea: dict, *, meta: dict | None = None) -> bool:
    """
    True cuando S3 o el clasificador LLM fijaron primaria no-comodín.
    La heurística por keywords no puede sobreescribirla.
    """
    if idea.get("etiqueta_autoridad_firme"):
        return True
    auth = str(idea.get("etiqueta_autoridad") or "").lower()
    if auth in ("s3", "clasificador", "llm"):
        return True
    etiqueta = (idea.get("etiqueta") or "").strip()
    if not etiqueta or es_etiqueta_comodin_prohibida(etiqueta):
        return False
    s3_prim = etiqueta_primaria_s3_firme(idea, meta)
    if s3_prim:
        actual = normalizar_lista_etiquetas([etiqueta])
        if actual and actual[0] == s3_prim:
            return True
    if idea.get("clasificador_llm"):
        return True
    return False


def veto_cuarentena_c3(idea: dict) -> bool:
    """Veto absoluto: cuarentena C3 (Analista) manda sobre S3, V5 y heurística de destino."""
    if idea.get("cuarentena_destructiva"):
        return True
    if str(idea.get("pasaporte") or "").upper() == "PASAPORTE_C3":
        return True
    return False


def destino_sync_por_idea(archivo: str, idea: dict) -> str:
    """Evita sync táctico en cimientos por error de etiqueta catch-all."""
    from pipeline_conversacion import debiera_ser_capa2, fragmento_destino_por_etiqueta
    from pipeline_inbox import INBOX_CERO_DESTRUCCION

    if veto_cuarentena_c3(idea):
        if archivo in (INBOX_CERO_DESTRUCCION, "00_inbox_huerfanos.md"):
            return archivo
        return INBOX_CERO_DESTRUCCION

    meta = idea.get("meta_pre_digestor") or {}
    autoridad = etiqueta_autoridad_firme(idea, meta=meta)
    etiqueta = idea.get("etiqueta") or "#General"
    texto = (idea.get("texto") or "").strip()
    destino_etiqueta = fragmento_destino_por_etiqueta(etiqueta)

    if autoridad:
        if destino_etiqueta and archivo != destino_etiqueta:
            return destino_etiqueta
        return archivo or destino_etiqueta

    heuristica = inferir_etiqueta_por_contenido(texto)
    if heuristica and heuristica != etiqueta and es_etiqueta_comodin_prohibida(etiqueta):
        destino_etiqueta = fragmento_destino_por_etiqueta(heuristica)
    if archivo == FRAGMENTO_CIMIENTOS and destino_etiqueta != FRAGMENTO_CIMIENTOS:
        return destino_etiqueta
    if etiqueta == "#Shadow_Army_General" and heuristica:
        return fragmento_destino_por_etiqueta(heuristica)
    if (
        debiera_ser_capa2(texto, heuristica or etiqueta)
        and archivo == FRAGMENTO_CIMIENTOS
        and es_etiqueta_comodin_prohibida(etiqueta)
    ):
        return (
            destino_etiqueta
            if destino_etiqueta != FRAGMENTO_CIMIENTOS
            else "03_gestion_intercambios.md"
        )
    return archivo


def corregir_etiqueta_idea(idea: dict) -> dict:
    """
    Corrige etiqueta/destino cuando el cuerpo técnico contradice el catch-all
    (#Shadow_Army_General) o la pregunta inicial sesgó al clasificador.
    Respeta autoridad S3 / clasificador LLM sobre heurísticas ciegas.
    """
    from pipeline_conversacion import fragmento_destino_por_etiqueta
    from pipeline_flags import detectar_tema_sesion, etiqueta_por_tema

    bloque = dict(idea)
    texto = (bloque.get("texto") or "").strip()
    if not texto:
        return bloque
    meta = bloque.get("meta_pre_digestor") or {}
    if veto_cuarentena_c3(bloque):
        from pipeline_inbox import INBOX_CERO_DESTRUCCION

        bloque["fragmento_pasaporte"] = INBOX_CERO_DESTRUCCION
        return bloque
    autoridad = etiqueta_autoridad_firme(bloque, meta=meta)
    etiqueta_actual = bloque.get("etiqueta") or etiqueta_fallback_sandbox(texto=texto)
    heuristica = inferir_etiqueta_por_contenido(texto)
    if not heuristica:
        tema = bloque.get("tema_sesion") or detectar_tema_sesion(texto)
        if tema:
            heuristica = etiqueta_por_tema(tema)
    multi = inferir_etiquetas_por_contenido(texto)
    if multi:
        base = etiquetas_de_idea(bloque) if bloque.get("etiquetas") else [etiqueta_actual]
        if autoridad:
            prim = etiqueta_actual
            sec = [e for e in multi if e != prim]
            merged = normalizar_lista_etiquetas([prim] + [e for e in base if e != prim] + sec)
        else:
            merged = normalizar_lista_etiquetas(base + multi)
        bloque["etiquetas"] = merged
        bloque["etiqueta"] = merged[0]
        bloque["etiqueta_principal"] = merged[0]
        bloque["etiquetas_secundarias"] = merged[1:]
    if autoridad:
        frag = fragmento_destino_por_etiqueta(bloque.get("etiqueta") or etiqueta_actual)
        bloque["fragmento_sugerido"] = frag
        if not bloque.get("pasaporte"):
            bloque["fragmento_pasaporte"] = frag
        return bloque
    heuristica = bloque.get("etiqueta") or etiqueta_actual
    if not heuristica or heuristica == etiqueta_actual:
        if bloque.get("etiquetas"):
            return bloque
        return bloque
    catch_all = etiqueta_actual in ("#Shadow_Army_General",) or es_etiqueta_comodin_prohibida(
        etiqueta_actual
    )
    if catch_all or not es_etiqueta_comodin_prohibida(heuristica):
        bloque["etiqueta_original"] = etiqueta_actual
        bloque["etiqueta"] = heuristica
        frag = fragmento_destino_por_etiqueta(heuristica)
        bloque["fragmento_sugerido"] = frag
        bloque["fragmento_pasaporte"] = frag
        if bloque.get("etiquetas"):
            bloque["etiquetas"] = normalizar_lista_etiquetas(
                [heuristica] + [e for e in bloque["etiquetas"] if e != heuristica]
            )
            bloque["etiqueta_principal"] = bloque["etiquetas"][0]
            bloque["etiquetas_secundarias"] = bloque["etiquetas"][1:]
    return bloque


def fragmento_permitido(archivo: str, *, verificar_contenido: bool=False) -> str:
    """Redirige fragmentos bloqueados o desconocidos al default seguro."""
    from pipeline_purga import FRAGMENTOS_BLOQUEADOS, PATRON_CONTAMINACION
    from manual_zonas import FRAGMENTO_DEFAULT, MANUAL_ZONAS, read_zona
    if not archivo or archivo in FRAGMENTOS_BLOQUEADOS:
        return FRAGMENTO_DEFAULT
    if archivo not in MANUAL_ZONAS:
        return FRAGMENTO_DEFAULT
    if verificar_contenido:
        try:
            preview = read_zona(archivo)[:600]
            if PATRON_CONTAMINACION.search(preview):
                return FRAGMENTO_DEFAULT
        except OSError:
            return FRAGMENTO_DEFAULT
    return archivo


def hash_texto(texto: str) -> str:
    return hashlib.sha256(texto.strip().encode("utf-8")).hexdigest()[:16]

ETIQUETAS_COMODIN_PROHIBIDAS = frozenset({"general", "varios"})

FRAGMENTO_CIMIENTOS = "01_capas_reglas.md"

FRAGMENTO_LOGICA_TECNICA = "04_logica_tecnica.md"

def es_etiqueta_comodin_prohibida(etiqueta: str) -> bool:
    """Comodines (#General, #Varios) no pueden enrutar al Códice de producción."""
    return (etiqueta or "").strip().lower().lstrip("#") in ETIQUETAS_COMODIN_PROHIBIDAS

def etiqueta_fallback_sandbox(*, texto: str = "") -> str:
    """Etiqueta concreta de la taxonomía viva; si no hay señal → sandbox seguro."""
    if texto.strip():
        candidata = inferir_etiqueta_por_contenido(texto)
        if candidata and not es_etiqueta_comodin_prohibida(candidata):
            return candidata
        for etiqueta in inferir_etiquetas_por_contenido(texto):
            if not es_etiqueta_comodin_prohibida(etiqueta):
                return etiqueta
    from manual_zonas import listar_etiquetas_maestras

    for etiqueta in listar_etiquetas_maestras():
        if not es_etiqueta_comodin_prohibida(etiqueta):
            return etiqueta
    return "#Gestion_Intercambios"

def etiqueta_principal_de_idea(idea: dict) -> str:
    """Nodo principal del grafo (texto completo en sync)."""
    explicit = (idea.get("etiqueta_principal") or "").strip()
    if explicit:
        return normalizar_lista_etiquetas([explicit])[0]
    return etiquetas_de_idea(idea)[0]

def etiquetas_de_idea(idea: dict) -> list[str]:
    """Lista de ramas del grafo para una idea (compat: `etiqueta` única)."""
    raw = idea.get("etiquetas")
    if isinstance(raw, list) and raw:
        return normalizar_lista_etiquetas(raw)
    prim = (idea.get("etiqueta_principal") or idea.get("etiqueta") or "#General").strip()
    sec = idea.get("etiquetas_secundarias") or []
    if isinstance(sec, list) and sec:
        return normalizar_lista_etiquetas([prim] + list(sec))
    return normalizar_lista_etiquetas([prim])

def etiquetas_secundarias_de_idea(idea: dict) -> list[str]:
    """Ramas indirectas — solo punteros en manual_v2/."""
    sec = idea.get("etiquetas_secundarias")
    if isinstance(sec, list) and sec:
        return normalizar_lista_etiquetas(sec)
    todas = etiquetas_de_idea(idea)
    principal = etiqueta_principal_de_idea(idea)
    return [e for e in todas if e != principal]

def expandir_sync_grafo(resultado: dict) -> list[dict]:
    """
    Nodo principal → texto completo en su fragmento.
    Nodos secundarios → puntero corto (sin duplicar párrafos).
    """
    from manual_zonas import fragmento_por_etiqueta

    secundarias = etiquetas_secundarias_de_idea(resultado)
    if not secundarias:
        r = dict(resultado)
        r["etiqueta_principal"] = etiqueta_principal_de_idea(resultado)
        r["nodo_grafo"] = "principal"
        return [r]

    principal = etiqueta_principal_de_idea(resultado)
    texto_full = (resultado.get("texto_final") or resultado.get("texto") or "").strip()
    doc_id = str(resultado.get("id") or "")

    nodo_principal = dict(resultado)
    nodo_principal["etiqueta"] = principal
    nodo_principal["etiqueta_principal"] = principal
    nodo_principal["etiquetas"] = etiquetas_de_idea(resultado)
    nodo_principal["etiquetas_secundarias"] = secundarias
    nodo_principal["fragmento"] = fragmento_por_etiqueta(principal)
    nodo_principal["texto_final"] = texto_full
    nodo_principal["nodo_grafo"] = "principal"
    salida = [nodo_principal]

    for sec in secundarias:
        puntero = dict(resultado)
        puntero["etiqueta"] = sec
        puntero["etiqueta_principal"] = principal
        puntero["etiquetas_secundarias"] = secundarias
        puntero["fragmento"] = fragmento_por_etiqueta(sec)
        puntero["texto_final"] = formatear_puntero_grafo(principal, doc_id=doc_id or None)
        puntero["nodo_grafo"] = "puntero"
        puntero["accion"] = "PUNTERO_GRAFO"
        salida.append(puntero)
    return salida

def formatear_puntero_grafo(
    etiqueta_principal: str,
    *,
    doc_id: str | None = None,
) -> str:
    """Enlace indirecto (línea tenue) hacia el nodo principal."""
    ref = etiqueta_principal
    sufijo = f" · `{doc_id[:8]}…`" if doc_id else ""
    return f"[🔗 Ref: Ver regla en {ref}{sufijo}]"

def fragmento_destino_autoritario(idea: dict) -> str | None:
    """Código cristalizado → siempre `04_logica_tecnica.md` (ignora categoría del Traductor)."""
    if idea.get("tipo") == "concepto_codigo" or idea.get("atajo_codigo_operativo"):
        return FRAGMENTO_LOGICA_TECNICA
    return None

def fragmento_seguro_por_etiqueta(etiqueta: str) -> str:
    from pipeline_conversacion import fragmento_destino_por_etiqueta
    return fragmento_destino_por_etiqueta(etiqueta)


def normalizar_lista_etiquetas(
    tags: list | None,
    *,
    default: str | None = None,
    texto: str = "",
) -> list[str]:
    """Valida y deduplica etiquetas contra la taxonomía viva."""
    from manual_zonas import listar_etiquetas_maestras

    maestras = {e.lower(): e for e in listar_etiquetas_maestras()}
    out: list[str] = []
    for raw in tags or []:
        t = str(raw or "").strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = f"#{t}"
        clave = t.lower().lstrip("#")
        if clave in ETIQUETAS_COMODIN_PROHIBIDAS:
            continue
        canon = maestras.get(clave)
        if not canon:
            for etiqueta in maestras.values():
                if etiqueta.lower() == t.lower():
                    canon = etiqueta
                    break
        if canon and not es_etiqueta_comodin_prohibida(canon) and canon not in out:
            out.append(canon)
    if out:
        return out
    candidato = default if default and not es_etiqueta_comodin_prohibida(default) else None
    return [candidato or etiqueta_fallback_sandbox(texto=texto)]
