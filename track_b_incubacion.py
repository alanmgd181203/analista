"""
Track B — Living Backlog (Reactor de Fusión Semántica / Capa 3).

Compostera vectorial: Búsqueda → Fusión (LLM) → Purga de obsoletos.
Evolución sobre acumulación — no append de párrafos primitivos.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone

import requests

# Buffer en memoria: semillas compostera del lote ráfaga actual (Chroma puede ir rezagado).
_BUFFER_SEMILLAS_RAFAGA: dict[str, dict] = {}


def limpiar_buffer_rafaga_compostera() -> None:
    """Llamar al iniciar ráfaga — evita GUARDAR duplicado en la misma corrida."""
    _BUFFER_SEMILLAS_RAFAGA.clear()


def _registrar_semilla_rafaga(etiqueta: str, registro: dict) -> None:
    etiq = str(etiqueta or "").strip().lower()
    if etiq:
        _BUFFER_SEMILLAS_RAFAGA[etiq] = dict(registro)


def _semilla_rafaga_previa(etiqueta: str) -> dict | None:
    etiq = str(etiqueta or "").strip().lower()
    prev = _BUFFER_SEMILLAS_RAFAGA.get(etiq)
    return dict(prev) if prev else None


from analista_guardia import PASAPORTE_C3
from arquitecto_archivo import (
    UMBRAL_SANDBOX_DUPLICADO,
    UMBRAL_SANDBOX_FUSION,
    UMBRAL_SANDBOX_FUSION_ESTRICTA,
    ZONA_SANDBOX,
    _eliminar_bloque,
    _guardar_nuevo,
    _log_persistente,
    buscar_similares_sandbox,
    prueba_contexto_operativo,
)
from monarca_modelos import modelo_director
from manual_zonas import (
    archivo_sandbox_por_etiqueta,
    ensure_sandbox_estructura,
    fragmento_codice_espejo,
    read_zona,
    write_zona,
)
from monarca_pipeline import (
    destilar_para_brainstorm,
    es_basura_analista,
    extirpar_andamiaje_pre_digestor,
    extirpar_meta_triage_destilado,
    extraer_flags_entrada,
    inferir_etiqueta_por_contenido,
    inferir_etiquetas_por_contenido,
    normalizar_lista_etiquetas,
    purgar_texto_completo_redundante_compostera,
)

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_TIMEOUT = 90
PREFIJO = "[TRACK-B]"

_PARES_CONTRADICTORIOS = (
    (r"horas cerradas", r"60 min|desde arranque|bloques de 60"),
    (r"bot separado|bot centinela|nuevo bot", r"mismo bot|mezclar.*grid|integrar.*grid"),
    (r"pausar|detener el grid", r"continuar operando|sin pausar"),
    (r"spot\b", r"perpetual|perp\b"),
)


def _etiqueta_desde_texto(cuerpo: str) -> str:
    return inferir_etiqueta_por_contenido(cuerpo) or "#General"


def _es_paquete_aduana_v4(triage: dict | None, meta_pre: dict) -> bool:
    return bool(
        (triage or {}).get("fuente") == "pre_digestor"
        or meta_pre.get("masticador_v4")
        or meta_pre.get("supervisores")
    )


def _compostera_usa_espejo_aduana(triage: dict | None, meta_pre: dict) -> bool:
    """
    Espejo del árbol: texto Aduana íntegro (sin reductor brainstorm).
    Aplica a destino compostera, maletín efímero o neutral V4.
    """
    if not _es_paquete_aduana_v4(triage, meta_pre):
        return False
    enrut = (triage or {}).get("enrutamiento_v5") or {}
    destino = enrut.get("destino_preferente")
    if destino == "compostera":
        return True
    if meta_pre.get("maletin_efimero"):
        return True
    if destino == "neutral":
        return True
    return False


def _compostera_modulo_es_paja(cuerpo_limpio: str) -> bool:
    muestra = extirpar_meta_triage_destilado(cuerpo_limpio) or cuerpo_limpio
    return es_basura_analista(muestra)


def _preparar_destilado_compostera(
    cuerpo: str,
    triage: dict | None,
    *,
    on_aviso: Callable[[str], None] | None = None,
) -> str:
    """Elige espejo Aduana vs reductor brainstorm según sustancia del turno."""
    meta_pre = dict((triage or {}).get("meta_pre_digestor") or {})
    cuerpo_limpio = extirpar_andamiaje_pre_digestor((cuerpo or "").strip())

    if _compostera_modulo_es_paja(cuerpo_limpio):
        if on_aviso:
            on_aviso(
                f"{PREFIJO} Paja explícita — reductor (no espejo del árbol)."
            )
        destilado = extirpar_meta_triage_destilado(
            destilar_para_brainstorm(cuerpo_limpio)
        )
        return destilado.strip()

    if _compostera_usa_espejo_aduana(triage, meta_pre):
        from staging_fase2 import compostera_solo_explicacion_util_activo

        if compostera_solo_explicacion_util_activo():
            from pipeline_purga import construir_espejo_compostera_minimo

            espejo = construir_espejo_compostera_minimo(meta_pre)
            detalle = "Monarca + EXPLICACION_UTIL"
        else:
            detalle = "maletín efímero" if meta_pre.get("maletin_efimero") else "Aduana V4"
            espejo = purgar_texto_completo_redundante_compostera(cuerpo_limpio)
        if on_aviso:
            on_aviso(
                f"{PREFIJO} Espejo compostera — {detalle}; "
                "sin TEXTO COMPLETO duplicado."
            )
        if not espejo.strip() and compostera_solo_explicacion_util_activo():
            espejo = purgar_texto_completo_redundante_compostera(cuerpo_limpio)
        return extirpar_meta_triage_destilado(espejo).strip()

    if on_aviso:
        on_aviso(f"{PREFIJO} Compostera — destilación relajada (legado).")
    return extirpar_meta_triage_destilado(
        destilar_para_brainstorm(cuerpo)
    ).strip()


def _ctx_maletin_desde_triage(triage: dict | None) -> dict:
    """Une meta_cola, meta_pre y flags de incompleto para resolver el maletín."""
    meta_pre = dict((triage or {}).get("meta_pre_digestor") or {})
    ctx = dict((triage or {}).get("meta_cola") or {})
    if not ctx.get("unidad_id") and not ctx.get("id"):
        uid = str(
            meta_pre.get("unidad_id")
            or (triage or {}).get("unidad_id")
            or ""
        ).strip()
        if uid:
            ctx["unidad_id"] = uid
    if meta_pre.get("contexto_maletin") and not ctx.get("contexto_maletin"):
        ctx["contexto_maletin"] = meta_pre["contexto_maletin"]
    if meta_pre.get("codigo_encapsulado"):
        ctx.setdefault("codigo_encapsulado", meta_pre["codigo_encapsulado"])
    if (triage or {}).get("codigo_incompleto_origen") or meta_pre.get(
        "codigo_incompleto_origen"
    ):
        ctx["codigo_incompleto_origen"] = True
    return ctx


def _tiene_maletin_en_triage(triage: dict | None) -> bool:
    meta_pre = (triage or {}).get("meta_pre_digestor") or {}
    if meta_pre.get("maletin_efimero") or meta_pre.get("contexto_maletin"):
        return True
    from maletin_efimero import resolver_desde_cola

    return bool(resolver_desde_cola(_ctx_maletin_desde_triage(triage)))


def anexar_apoyo_maletin_compostera(
    destilado: str,
    triage: dict | None,
    *,
    prosa_contexto: str = "",
    on_aviso: Callable[[str], None] | None = None,
) -> str:
    """Cristaliza el maletín en la prosa del módulo; el código no se persiste."""
    if not _tiene_maletin_en_triage(triage):
        return (destilado or "").strip()

    from maletin_efimero import cristalizar_maletin_en_modulo

    ctx = _ctx_maletin_desde_triage(triage)
    fusionado, resumen = cristalizar_maletin_en_modulo(
        destilado or "",
        ctx,
        prosa_contexto=prosa_contexto or (destilado or "")[:6000],
    )
    if on_aviso:
        accion = resumen.get("accion")
        if accion == "descartado":
            on_aviso(
                f"{PREFIJO} Cristalización — código analizado y descartado "
                "(ya cubierto por la prosa del módulo)."
            )
        elif accion == "complementado":
            n = int(resumen.get("fragmentos") or 0)
            on_aviso(
                f"{PREFIJO} Cristalización — {n} complemento(s) fusionados "
                "en el módulo; código descartado."
            )
        elif accion == "pendiente_validacion":
            on_aviso(
                f"{PREFIJO} Cristalización — origen incompleto; "
                "nota de validación sin código fuente."
            )
    return fusionado.strip()


def _archivo_sandbox(etiqueta: str) -> str:
    ensure_sandbox_estructura()
    return archivo_sandbox_por_etiqueta(etiqueta)


def _guardar_semilla_sandbox(
    texto: str,
    etiqueta: str,
    *,
    estado: str = "brainstorm",
    etiquetas: list[str] | None = None,
    depende_de: str | None = None,
) -> tuple[str, str]:
    """Persiste semilla en Chroma (zona sandbox) + ruta del árbol en la sombra."""
    archivo = _archivo_sandbox(etiqueta)
    espejo = fragmento_codice_espejo(etiqueta)
    todas = normalizar_lista_etiquetas(etiquetas or [etiqueta])
    doc_id = _guardar_nuevo(
        texto,
        etiqueta,
        pasaporte=PASAPORTE_C3,
        zona=ZONA_SANDBOX,
        capa=3,
        estado=estado,
        fragmento_override=archivo,
        etiquetas=todas,
        codice_espejo=espejo,
        depende_de=depende_de,
    )
    return doc_id, archivo


def _formatear_subregla_manual_compostera(texto: str) -> str:
    """Sub-regla ANIDAR legible en manual (sin blockquote profundo)."""
    from arquitecto_archivo import _titulo_bloque
    from pipeline_purga import desenvolver_blockquote_compostera

    cuerpo = desenvolver_blockquote_compostera((texto or "").strip())
    if cuerpo.startswith("### "):
        return cuerpo
    titulo = _titulo_bloque(cuerpo)
    return f"### {titulo}\n\n{cuerpo}"


def _formatear_bloque_anidado_sandbox(texto: str) -> str:
    """Legacy blockquote — solo para compatibilidad Chroma antiguo."""
    cuerpo = (texto or "").strip()
    if cuerpo.startswith("> **Sub-regla"):
        return cuerpo
    return f"> **Sub-regla (Compostera)**\n>\n> {cuerpo.replace(chr(10), chr(10) + '> ')}"


def _anidar_semilla_sandbox(
    texto_nuevo: str,
    existente: dict,
    etiqueta: str,
    *,
    sim: float,
    on_paso: Callable[[str], None] | None = None,
) -> dict:
    """Guard de pirámide Track B: concepto complementario → nodo hijo, no FUSIONAR_V2."""
    padre_id = existente["id"]
    doc_id, archivo = _guardar_semilla_sandbox(
        texto_nuevo.strip(),
        etiqueta,
        estado="brainstorm_hijo",
        depende_de=padre_id,
    )
    texto_manual = _formatear_subregla_manual_compostera(texto_nuevo)
    sincronizar_seccion_sandbox(
        archivo,
        etiqueta,
        texto_manual,
        doc_id,
        modo_anidar=True,
    )
    msg = (
        f"{PREFIJO} Guard pirámide · sim={sim:.2f} — ANIDAR bajo "
        f"`{padre_id[:8]}…` (sin fusión ciega)."
    )
    if on_paso:
        on_paso(msg)
    _log_persistente(msg.replace(f"{PREFIJO} ", ""))
    return {
        "accion": "ANIDAR",
        "etiqueta": etiqueta,
        "archivo": archivo,
        "id": doc_id,
        "id_padre": padre_id,
        "texto_final": texto_manual,
        "similitud": sim,
        "zona": ZONA_SANDBOX,
        "detalle": f"Sub-regla anidada en compostera (sim={sim:.2f}, anti-Frankenstein).",
    }


def _detectar_contradiccion_sandbox(texto_a: str, texto_b: str) -> bool:
    a, b = texto_a.lower(), texto_b.lower()
    for p1, p2 in _PARES_CONTRADICTORIOS:
        if re.search(p1, a) and re.search(p2, b):
            return True
        if re.search(p1, b) and re.search(p2, a):
            return True
    return False


def _empaquetar_alternativas(texto_a: str, texto_b: str) -> str:
    a = texto_a.strip()
    b = texto_b.strip()
    if "**[Alternativa A]**" in a:
        return f"{a}\n\n**[Alternativa B]**\n{b}"
    return f"**[Alternativa A]**\n{a}\n\n**[Alternativa B]**\n{b}"


def _llamar_ollama(prompt: str) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.15},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=OLLAMA_TIMEOUT)
    response.raise_for_status()
    return (response.json().get("response") or "").strip()


def _sintetizar_fusion_llm(textos: list[str], etiqueta: str) -> str:
    """
    Sintetizador activo: fusiona semillas en un Nodo V2 denso (pirámide semántica).
    """
    bloques = []
    for i, t in enumerate(textos, start=1):
        t = t.strip()
        if t:
            bloques.append(f"=== SEMILLA {i} ===\n{t[:2200]}")
    if not bloques:
        return ""
    if len(bloques) == 1:
        return bloques[0].split("\n", 1)[-1].strip()

    prompt = f"""Actúa como Reactor de Fusión Semántica (Compostera Track B).

Fusiona las semillas en UN solo Nodo V2 evolucionado. Regla: **evolución sobre acumulación**.
- NO copies párrafos enteros ni concatenes; sintetiza.
- Encabezado obligatorio: `### Macro: [concepto unificado en 3-8 palabras]`
- Viñetas densas con lo esencial operativo de todas las semillas.
- Elimina redundancia literal; conserva matices únicos.
- Español técnico; sin saludos ni meta-comentarios.
- Etiqueta temática: {etiqueta}

{"\n\n".join(bloques)}

Devuelve SOLO el Markdown del Nodo V2."""

    try:
        salida = _llamar_ollama(prompt)
        if salida and len(salida) > 40:
            if not salida.lstrip().startswith("#"):
                salida = f"### Macro: {etiqueta.lstrip('#').replace('_', ' ')}\n\n{salida}"
            return salida.strip()
    except (requests.exceptions.RequestException, OSError, ValueError, KeyError):
        pass

    # Fallback determinista si Ollama no responde
    unidos = "\n\n".join(t.strip() for t in textos if t.strip())
    titulo = etiqueta.lstrip("#").replace("_", " ")
    return f"### Macro: {titulo}\n\n{unidos[:1800]}".strip()


def _purgar_marcadores_chroma(archivo: str, ids: list[str]) -> None:
    """Quita secciones huérfanas del .md cuando sus nodos Chroma fueron purgados."""
    if not ids:
        return
    contenido = read_zona(archivo)
    original = contenido
    for doc_id in ids:
        marcador = f"<!-- chroma:{doc_id} -->"
        if marcador not in contenido:
            continue
        patron = (
            rf"(?ms)(?:^|\n)(####[^\n]+\n(?:.*?\n)*?{re.escape(marcador)}\s*\n?)"
        )
        contenido = re.sub(patron, "\n", contenido)
        contenido = contenido.replace(marcador, "")
    contenido = re.sub(r"\n{3,}", "\n\n", contenido).strip()
    if contenido != original.strip():
        write_zona(archivo, contenido)


def _purgar_nodos_chroma(ids: list[str]) -> None:
    for doc_id in ids:
        if doc_id:
            _eliminar_bloque(doc_id)


def sincronizar_seccion_sandbox(
    archivo: str,
    etiqueta: str,
    cuerpo: str,
    doc_id: str,
    *,
    texto_crudo: str = "",
    meta_pre_digestor: dict | None = None,
    modo_anidar: bool = False,
) -> None:
    """Escribe o actualiza bloque temático en el árbol en la sombra."""
    from manual_zonas import MANUAL_ZONAS, formatear_manual_de_ideas
    from pipeline_purga import purificar_contenido_manual

    ensure_sandbox_estructura()
    if archivo not in MANUAL_ZONAS:
        titulo = etiqueta.lstrip("#").replace("_", " ").title()
        MANUAL_ZONAS[archivo] = {
            "titulo": f"Incubación · {titulo}",
            "descripcion": "Living Backlog — Reactor de Fusión Semántica (Capa 3).",
            "default": (
                f"# Incubación · {titulo}\n\n"
                "> Track B · Compostera — evolución sobre acumulación.\n\n"
            ),
        }

    cuerpo_limpio = purificar_contenido_manual((cuerpo or "").strip())
    cuerpo_fmt = formatear_manual_de_ideas(
        cuerpo_limpio,
        texto_crudo=texto_crudo or cuerpo_limpio,
        meta_pre_digestor=meta_pre_digestor,
    )
    header = f"#### {etiqueta}"
    marcador = f"<!-- chroma:{doc_id} -->"
    bloque = f"{header}\n\n{cuerpo_fmt.strip()}\n\n{marcador}"
    contenido = read_zona(archivo)
    match = re.search(re.escape(header) + r"\s*\n", contenido, re.I | re.M)
    if match and modo_anidar:
        fin = len(contenido)
        resto = contenido[match.end() :]
        siguiente = re.search(r"(?m)^(?:#### |---\s*$)", resto)
        if siguiente and siguiente.start() > 0:
            fin = match.end() + siguiente.start()
        insertar = f"\n\n{cuerpo_fmt.strip()}\n\n{marcador}\n"
        nuevo = (
            contenido[:fin].rstrip()
            + insertar
            + (contenido[fin:].lstrip() if fin < len(contenido) else "")
        )
        write_zona(archivo, nuevo.strip())
        return
    if match:
        fin = len(contenido)
        resto = contenido[match.end() :]
        siguiente = re.search(r"(?m)^(?:#### |---\s*$)", resto)
        if siguiente and siguiente.start() > 0:
            fin = match.end() + siguiente.start()
        nuevo = contenido[: match.start()].rstrip() + "\n\n" + bloque + "\n"
        if fin < len(contenido):
            nuevo += contenido[fin:].lstrip()
        write_zona(archivo, nuevo.strip())
        return

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    write_zona(
        archivo,
        contenido.rstrip() + f"\n\n---\n\n## {stamp}\n\n{bloque}\n",
    )


def _reactor_fusion_semantica(
    texto_nuevo: str,
    etiqueta: str,
    similares: list[dict],
    *,
    on_paso: Callable[[str], None] | None = None,
) -> dict | None:
    """
    Ciclo: Búsqueda → Fusión LLM → Nodo V2 → Purga de semillas obsoletas.
    Retorna None si no aplica fusión (llamar semilla nueva o paralela).
    """
    if not similares:
        return None

    existente = similares[0]
    sim = existente["similitud"]
    previo = (existente.get("texto") or "").strip()

    if sim >= UMBRAL_SANDBOX_DUPLICADO:
        return {
            "accion": "OMITIDO",
            "detalle": f"Duplicado en compostera (sim={sim:.2f}).",
            "similitud": sim,
            "id_existente": existente["id"],
            "texto_final": previo,
        }

    if _detectar_contradiccion_sandbox(texto_nuevo, previo):
        fusionado = _empaquetar_alternativas(previo, texto_nuevo)
        doc_id = existente["id"]
        from arquitecto_archivo import _actualizar_bloque_preservando_meta

        _actualizar_bloque_preservando_meta(
            doc_id, fusionado, existente.get("metadata") or {}
        )
        return {
            "accion": "ALTERNATIVAS",
            "texto_final": fusionado,
            "id": doc_id,
            "similitud": sim,
            "detalle": f"Contradicción temática — alternativas conservadas (sim={sim:.2f}).",
            "nodos_purgados": [],
        }

    ctx = prueba_contexto_operativo(texto_nuevo, previo)
    if sim < UMBRAL_SANDBOX_FUSION and not ctx.get("aprobada"):
        return None

    # Guard pirámide (espejo Track A): FUSIONAR_V2 solo si es la misma idea (sim casi idéntica).
    if sim < UMBRAL_SANDBOX_FUSION_ESTRICTA:
        return _anidar_semilla_sandbox(
            texto_nuevo,
            existente,
            etiqueta,
            sim=sim,
            on_paso=on_paso,
        )

    if not ctx.get("aprobada") and sim < UMBRAL_SANDBOX_DUPLICADO:
        return _anidar_semilla_sandbox(
            texto_nuevo,
            existente,
            etiqueta,
            sim=sim,
            on_paso=on_paso,
        )

    # Recolectar semillas afines para macro-fusión (solo sim >= UMBRAL_SANDBOX_FUSION_ESTRICTA)
    semillas: list[str] = [previo, texto_nuevo]
    ids_purgar: list[str] = [existente["id"]]
    vistos_texto = {re.sub(r"\s+", " ", previo.lower())}

    for candidato in similares[1:4]:
        cid = candidato.get("id")
        if not cid or cid in ids_purgar:
            continue
        if candidato.get("similitud", 0) < UMBRAL_SANDBOX_FUSION_ESTRICTA:
            continue
        ct = (candidato.get("texto") or "").strip()
        if not ct:
            continue
        norm = re.sub(r"\s+", " ", ct.lower())
        if norm in vistos_texto:
            ids_purgar.append(cid)
            continue
        if _detectar_contradiccion_sandbox(texto_nuevo, ct):
            continue
        semillas.append(ct)
        ids_purgar.append(cid)
        vistos_texto.add(norm)

    nodo_v2 = _sintetizar_fusion_llm(semillas, etiqueta)
    if not nodo_v2:
        return None

    archivo = _archivo_sandbox(etiqueta)
    _purgar_nodos_chroma(ids_purgar)
    _purgar_marcadores_chroma(archivo, ids_purgar)

    doc_id, archivo = _guardar_semilla_sandbox(
        nodo_v2,
        etiqueta,
        estado="nodo_v2",
        etiquetas=[etiqueta],
    )
    sincronizar_seccion_sandbox(archivo, etiqueta, nodo_v2, doc_id)

    n_fusionadas = len(ids_purgar)
    msg = (
        f"{PREFIJO} Reactor · {n_fusionadas} idea(s) fusionada(s) en Nodo V2 "
        f"· purgadas {n_fusionadas} semilla(s) obsoleta(s)."
    )
    if on_paso:
        on_paso(msg)
    _log_persistente(
        f"Reactor fusión · Nodo V2 `{doc_id[:8]}…` · {etiqueta} · "
        f"semillas purgadas={n_fusionadas} · sim={sim:.2f}."
    )

    return {
        "accion": "FUSIONAR_V2",
        "etiqueta": etiqueta,
        "archivo": archivo,
        "id": doc_id,
        "texto_final": nodo_v2,
        "similitud": sim,
        "zona": ZONA_SANDBOX,
        "nodos_purgados": ids_purgar,
        "semillas_fusionadas": n_fusionadas,
        "detalle": (
            f"Reactor semántico · {n_fusionadas} semilla(s) → Nodo V2 "
            f"(sim={sim:.2f})."
        ),
    }


def persistir_idea_sandbox(
    texto_destilado: str,
    etiqueta: str,
    *,
    on_paso: Callable[[str], None] | None = None,
    texto_crudo: str = "",
    meta_pre_digestor: dict | None = None,
) -> dict:
    """Compostera: semilla nueva o ciclo Reactor (fusión + purga)."""

    def paso(msg: str) -> None:
        if on_paso:
            on_paso(msg)
        _log_persistente(msg.replace(f"{PREFIJO} ", ""))

    texto = texto_destilado.strip()
    if not texto:
        return {"accion": "OMITIDO", "detalle": "Borrador vacío tras destilación."}

    paso(f"{PREFIJO} Persistiendo en Chroma sandbox · `{etiqueta}`…")

    archivo = _archivo_sandbox(etiqueta)
    similares = buscar_similares_sandbox(texto, etiqueta, limite=6)

    prev_rafaga = _semilla_rafaga_previa(etiqueta)
    if not similares and prev_rafaga:
        similares = [
            {
                "id": prev_rafaga.get("id") or prev_rafaga.get("id_padre") or "",
                "texto": prev_rafaga.get("texto_final") or prev_rafaga.get("texto") or "",
                "similitud": float(prev_rafaga.get("similitud") or 0.78),
                "metadata": prev_rafaga.get("metadata") or {},
            }
        ]
        paso(
            f"{PREFIJO} Buffer ráfaga · misma etiqueta `{etiqueta}` — "
            "consolidar bajo semilla previa del lote."
        )

    reactor = _reactor_fusion_semantica(
        texto, etiqueta, similares, on_paso=on_paso
    )
    if reactor:
        reactor.setdefault("archivo", archivo)
        reactor.setdefault("etiqueta", etiqueta)
        reactor.setdefault("zona", ZONA_SANDBOX)
        if reactor.get("id"):
            _registrar_semilla_rafaga(etiqueta, reactor)
        return reactor

    if not similares:
        paso(f"{PREFIJO} Semilla nueva · `{etiqueta}` → {archivo_sandbox_por_etiqueta(etiqueta)}")
        doc_id, archivo = _guardar_semilla_sandbox(texto, etiqueta, estado="brainstorm")
        sincronizar_seccion_sandbox(
            archivo,
            etiqueta,
            texto,
            doc_id,
            texto_crudo=texto_crudo,
            meta_pre_digestor=meta_pre_digestor,
        )
        out = {
            "accion": "GUARDAR",
            "etiqueta": etiqueta,
            "archivo": archivo,
            "id": doc_id,
            "texto_final": texto,
            "zona": ZONA_SANDBOX,
            "detalle": "Semilla Capa 3 indexada en Chroma (sandbox).",
        }
        _registrar_semilla_rafaga(etiqueta, out)
        return out

    existente = similares[0]
    sim = existente["similitud"]
    paso(f"{PREFIJO} Tema paralelo sim={sim:.2f} — bloque independiente")
    doc_id, archivo = _guardar_semilla_sandbox(texto, etiqueta, estado="brainstorm")
    sincronizar_seccion_sandbox(
        archivo,
        etiqueta,
        texto,
        doc_id,
        texto_crudo=texto_crudo,
        meta_pre_digestor=meta_pre_digestor,
    )
    out = {
        "accion": "GUARDAR",
        "etiqueta": etiqueta,
        "archivo": archivo,
        "id": doc_id,
        "texto_final": texto,
        "zona": ZONA_SANDBOX,
        "detalle": "Idea paralela en sandbox (sin fusionar).",
    }
    _registrar_semilla_rafaga(etiqueta, out)
    return out


def ejecutar_track_b(
    texto_crudo: str,
    on_progreso: Callable[[str], None] | None = None,
    triage: dict | None = None,
    *,
    solo_destilacion: bool = False,
) -> dict:
    """Pipeline Track B: destila, reactor semántico, sync temático."""

    def avisar(msg: str) -> None:
        if on_progreso:
            on_progreso(msg)

    _, cuerpo = extraer_flags_entrada(texto_crudo)

    meta_pre = dict((triage or {}).get("meta_pre_digestor") or {})
    destilado = _preparar_destilado_compostera(
        cuerpo,
        triage,
        on_aviso=avisar,
    )
    from staging_fase2 import forzar_destilador_ollama_activo

    if forzar_destilador_ollama_activo() and destilado.strip():
        from destilador import procesar as destilador_procesar

        avisar(f"{PREFIJO} Destilador Ollama forzado (Fase 2)…")
        purgado = destilador_procesar(destilado)
        if purgado and purgado.strip():
            destilado = purgado.strip()
    if _tiene_maletin_en_triage(triage):
        avisar(
            f"{PREFIJO} Maletín efímero → cristalización en módulo "
            "(comparar, complementar, descartar código)."
        )
    destilado = anexar_apoyo_maletin_compostera(
        destilado,
        triage,
        prosa_contexto=cuerpo,
        on_aviso=avisar,
    )
    if not destilado:
        avisar(f"{PREFIJO} Sin sustancia tras poda — omitido.")
        etiqueta_vacia = _etiqueta_desde_texto(cuerpo)
        return {
            "archivo": "",
            "texto": "",
            "etiqueta": etiqueta_vacia,
            "modo": "track_b",
            "accion_sandbox": "OMITIDO",
            "detalle": "Módulo sin sustancia (paja explícita).",
            "id_chroma": None,
            "zona": ZONA_SANDBOX,
            "semillas_fusionadas": 0,
            "nodos_purgados": [],
        }

    etiqueta = (triage or {}).get("etiqueta") or _etiqueta_desde_texto(cuerpo)
    temas_s3 = meta_pre.get("temas_preliminares") or []
    if temas_s3 and _compostera_usa_espejo_aduana(triage, meta_pre):
        etiquetas = normalizar_lista_etiquetas(
            list(temas_s3) + inferir_etiquetas_por_contenido(destilado)
        )
    else:
        etiquetas = normalizar_lista_etiquetas(
            (triage or {}).get("etiquetas") or inferir_etiquetas_por_contenido(destilado)
        )
    if etiqueta not in etiquetas:
        etiquetas = normalizar_lista_etiquetas([etiqueta] + etiquetas)
    etiqueta = etiquetas[0]
    anclaje = (triage or {}).get("anclaje") or {}
    if anclaje.get("etiqueta") and anclaje.get("sim_max_sandbox", 0) >= 0.65:
        etiqueta = anclaje["etiqueta"]
        etiquetas = normalizar_lista_etiquetas([etiqueta] + etiquetas[1:])
    avisar(f"{PREFIJO} Etiqueta temática: `{etiqueta}` · ramas: {', '.join(etiquetas)}")

    similares_previos = buscar_similares_sandbox(destilado, etiqueta, limite=6)
    omitir_escriba = False
    if similares_previos:
        sim_prev = float(similares_previos[0].get("similitud") or 0.0)
        if sim_prev >= UMBRAL_SANDBOX_FUSION:
            omitir_escriba = True
            avisar(
                f"{PREFIJO} Chroma sim={sim_prev:.2f} — guard pirámide previo; "
                "Escriba omitido (evita semilla redundante)."
            )

    if not omitir_escriba:
        from prompts.escriba_ensamblador import aplicar_escriba_a_textos

        destilado_rag, deg_escriba = aplicar_escriba_a_textos(
            [destilado],
            etiqueta,
            meta_pre_digestor=meta_pre,
            on_paso=on_progreso,
        )
        if destilado_rag.strip():
            destilado = destilado_rag.strip()
        if deg_escriba:
            avisar(f"{PREFIJO} Escriba degradado — usando mejor bloque purgado disponible.")

    if solo_destilacion:
        archivo = _archivo_sandbox(etiqueta)
        avisar(
            f"{PREFIJO} Solo destilación — Chroma/sandbox diferido a Fase 3 · `{etiqueta}`"
        )
        return {
            "archivo": archivo,
            "texto": destilado,
            "etiqueta": etiqueta,
            "modo": "track_b",
            "accion_sandbox": "PENDIENTE_FASE3",
            "detalle": "Destilado en staging — persistencia sandbox en Fase 3.",
            "id_chroma": None,
            "zona": ZONA_SANDBOX,
            "semillas_fusionadas": 0,
            "nodos_purgados": [],
            "etiquetas": etiquetas,
        }

    resultado = persistir_idea_sandbox(
        destilado,
        etiqueta,
        on_paso=on_progreso,
        texto_crudo=cuerpo,
        meta_pre_digestor=meta_pre,
    )
    resultado["etiquetas"] = etiquetas
    archivo = resultado.get("archivo") or _archivo_sandbox(etiqueta)
    accion = resultado.get("accion", "?")

    if accion == "FUSIONAR_V2":
        n = resultado.get("semillas_fusionadas", 0)
        avisar(
            f"{PREFIJO} {n} idea(s) fusionada(s) en Nodo V2 → `{archivo}` "
            f"(semillas obsoletas purgadas)."
        )
    else:
        avisar(
            f"{PREFIJO} {accion} → `{archivo}` (Chroma zona={ZONA_SANDBOX})"
        )

    return {
        "archivo": archivo,
        "texto": resultado.get("texto_final") or destilado,
        "etiqueta": etiqueta,
        "modo": "track_b",
        "accion_sandbox": resultado.get("accion"),
        "detalle": resultado.get("detalle", ""),
        "id_chroma": resultado.get("id"),
        "zona": ZONA_SANDBOX,
        "semillas_fusionadas": resultado.get("semillas_fusionadas", 0),
        "nodos_purgados": resultado.get("nodos_purgados") or [],
    }


def archivar_idea_rechazada_tribunal(
    ticket: dict,
    *,
    notas: str = "",
) -> str:
    """
    Descartar B → semilla archivada en la rama equivalente del Sandbox (no basurero plano).
    """
    etiqueta = str(ticket.get("etiqueta") or "#General")
    texto = (ticket.get("opcion_b") or ticket.get("texto_entrada") or "").strip()
    if not texto:
        return ""
    encabezado = f"**Rechazada por Tribunal** · ticket `{ticket.get('archivo', '?')}`"
    if notas.strip():
        encabezado += f"\n**Notas:** {notas.strip()[:400]}"
    cuerpo = f"{encabezado}\n\n{texto}"
    destilado = destilar_para_brainstorm(cuerpo)
    resultado = persistir_idea_sandbox(
        destilado,
        etiqueta,
        on_paso=None,
    )
    return str(resultado.get("archivo") or _archivo_sandbox(etiqueta))
