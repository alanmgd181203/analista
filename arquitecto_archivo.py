"""
Arquitecto de Archivo — persistencia, deduplicación y consolidación en ChromaDB.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from collections import defaultdict
from collections.abc import Callable
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any, Literal

import numpy as np
import requests

from monarca_io import log_terminal
from monarca_modelos import modelo_director
from manual_zonas import (
    INBOX_HUERFANOS,
    MANUAL_ZONAS,
    _leer_indice,
    cargar_extensiones,
    fragmento_por_etiqueta,
    integrar_bloques_mecanico,
    listar_etiquetas_maestras,
    read_zona,
    registrar_nueva_zona,
    write_zona,
)

PREFIJO_LOG = "[ARQUITECTO]"

CHROMA_PATH = os.path.join("data", "chroma")
LOG_DIR = os.path.join("data", "logs")
LOG_PATH = os.path.join(LOG_DIR, "arquitecto.log")
COLECCION_NOMBRE = "ideas_manual"
COLECCION_OBSOLETA = "archivo_obsoleto"
EMBEDDING_MODEL = "sentence-transformers/multi-qa-MiniLM-L6-cos-v1"
UMBRAL_SIMILITUD = 0.85
ZONA_SANDBOX = "sandbox"
UMBRAL_SANDBOX_DUPLICADO = 0.95
UMBRAL_SANDBOX_FUSION = 0.72
UMBRAL_SANDBOX_FUSION_ESTRICTA = 0.90
UMBRAL_DOMINIO_EXISTENTE = 0.7
UMBRAL_SUBTEMA = 0.5
UMBRAL_REDUNDANCIA_AUDITOR = 0.82
MAX_ZONAS_DINAMICAS = 48

_PAT_PROTOCOLO_INDEP = re.compile(
    r"(?im)^#{1,4}\s*(?:nuevo\s+protocolo|protocolo\s+nuevo|estrategia\s+nueva|"
    r"dominio\s+nuevo|independiente)\b"
)
_PAT_ARGUMENTO_NUEVO = re.compile(
    r"(?i)\b(yo propongo|propongo|estrategia nueva|variable cr[ií]tica|"
    r"l[oó]gica de ejecuci[oó]n|nuevo enfoque|delta[\s-]?neutral|"
    r"independiente de|separado de|no confundir con)\b"
)
_PAT_SUBREGLA = re.compile(
    r"(?i)\b(sub[\s-]?regla|detalle de|bajo la regla|depende de|"
    r"extensi[oó]n de|anexo de)\b"
)

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_TIMEOUT = 120
OLLAMA_TIMEOUT_FUSION = 90
FUSION_REINTENTOS = 2

DecisionJuez = Literal[
    "FUSIONAR",
    "REEMPLAZAR",
    "DESCARTAR",
    "GUARDAR",
    "ANIDAR",
    "EVOLUCIONAR",
    "REGRESION",
]

logger = logging.getLogger(__name__)

_cliente_chroma = None
_coleccion = None
_coleccion_obsoleta = None
_embedding_fn = None
_chroma_lock = threading.RLock()


def _obtener_embedding_fn():
    global _embedding_fn
    if _embedding_fn is not None:
        return _embedding_fn
    try:
        from chromadb.utils import embedding_functions
    except ImportError as exc:
        raise RuntimeError(
            "ChromaDB no está instalado. Ejecuta: pip install chromadb"
        ) from exc
    _embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name=EMBEDDING_MODEL,
    )
    return _embedding_fn


def _obtener_cliente_chroma():
    global _cliente_chroma
    with _chroma_lock:
        if _cliente_chroma is not None:
            return _cliente_chroma
        try:
            import chromadb
        except ImportError as exc:
            raise RuntimeError(
                "ChromaDB no está instalado. Ejecuta: pip install chromadb"
            ) from exc
        os.makedirs(CHROMA_PATH, exist_ok=True)
        _cliente_chroma = chromadb.PersistentClient(path=CHROMA_PATH)
        return _cliente_chroma


def _obtener_coleccion():
    global _coleccion
    with _chroma_lock:
        if _coleccion is not None:
            return _coleccion

        cliente = _obtener_cliente_chroma()
        embedding_fn = _obtener_embedding_fn()
        _coleccion = cliente.get_or_create_collection(
            name=COLECCION_NOMBRE,
            embedding_function=embedding_fn,
            metadata={"descripcion": "Base de ideas destiladas Shadow Army"},
        )
        _log_terminal(f"Colección `{COLECCION_NOMBRE}` lista en `{CHROMA_PATH}`.")
        return _coleccion


def _obtener_coleccion_obsoleta():
    global _coleccion_obsoleta
    with _chroma_lock:
        if _coleccion_obsoleta is not None:
            return _coleccion_obsoleta

        cliente = _obtener_cliente_chroma()
        embedding_fn = _obtener_embedding_fn()
        _coleccion_obsoleta = cliente.get_or_create_collection(
            name=COLECCION_OBSOLETA,
            embedding_function=embedding_fn,
            metadata={"descripcion": "Cementerio de reglas obsoletas (cold storage)"},
        )
        _log_terminal(f"Colección `{COLECCION_OBSOLETA}` lista (cold storage).")
        return _coleccion_obsoleta


def _log_terminal(mensaje: str) -> None:
    log_terminal(f"{PREFIJO_LOG} {mensaje}")


def _log_persistente(mensaje: str) -> None:
    os.makedirs(LOG_DIR, exist_ok=True)
    marca = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with open(LOG_PATH, "a", encoding="utf-8") as archivo:
        archivo.write(f"[{marca}] {mensaje}\n")
    _log_terminal(mensaje)


def _llamar_ollama(
    prompt: str,
    *,
    timeout: int | None = None,
    model: str | None = None,
) -> str:
    payload = {
        "model": model or OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0},
    }
    response = requests.post(
        OLLAMA_URL,
        json=payload,
        timeout=timeout or OLLAMA_TIMEOUT,
    )
    response.raise_for_status()
    return response.json().get("response", "").strip()


def _obtener_bloque_por_id(doc_id: str) -> dict | None:
    """Lee un bloque activo de ChromaDB por id."""
    coleccion = _obtener_coleccion()
    try:
        datos = coleccion.get(ids=[doc_id], include=["documents", "metadatas"])
    except (ValueError, RuntimeError):
        return None
    if not datos.get("ids"):
        return None
    meta = datos["metadatas"][0] or {}
    return {
        "id": doc_id,
        "texto": (datos["documents"][0] or "").strip(),
        "etiqueta": meta.get("etiqueta", "#General"),
        "metadata": meta,
        "depende_de": meta.get("depende_de") or meta.get("nodo_padre"),
    }


def _contexto_heredado_para_juez(existente: dict, *, max_niveles: int = 3) -> str:
    """
    GraphRAG local: recupera cadena de padres del bloque similar para el Juez.
    """
    meta = existente.get("metadata") or {}
    padre_id = meta.get("depende_de") or meta.get("nodo_padre")
    if not padre_id:
        return ""

    partes = [
        "CONTEXTO HEREDADO (reglas ancestras — usa esto para ANIDAR/EVOLUCIONAR/REGRESION):"
    ]
    visitados = {existente["id"]}
    actual_id: str | None = padre_id
    nivel = 1

    while actual_id and actual_id not in visitados and nivel <= max_niveles:
        bloque_padre = _obtener_bloque_por_id(actual_id)
        if not bloque_padre:
            break
        texto_padre = bloque_padre["texto"][:2200]
        partes.append(
            f"\n--- Regla padre (nivel {nivel}) · `{actual_id[:8]}...` ---\n{texto_padre}"
        )
        visitados.add(actual_id)
        meta_p = bloque_padre.get("metadata") or {}
        actual_id = meta_p.get("depende_de") or meta_p.get("nodo_padre")
        nivel += 1

    return "\n".join(partes) if len(partes) > 1 else ""


def _entrada_candidato_chroma(
    doc_id: str,
    documento: str,
    meta: dict | None,
    distancia: float,
    etiqueta: str,
) -> dict:
    """Construye dict de candidato Chroma con similitud (metadata de retrieval)."""
    similitud = round(1.0 - float(distancia), 4)
    entrada = {
        "id": doc_id,
        "texto": documento,
        "etiqueta": (meta or {}).get("etiqueta", etiqueta),
        "similitud": similitud,
        "metadata": meta or {},
        "fragmento": (meta or {}).get("fragmento", ""),
    }
    entrada["contexto_heredado"] = _contexto_heredado_para_juez(entrada)
    return entrada


def _consultar_chroma_por_etiqueta(
    texto: str,
    etiqueta: str,
    limite: int = 5,
    *,
    fragmento_filtro: str | None = None,
) -> list[dict]:
    """
    Retrieval puro top-K por etiqueta — sin umbral de similitud.

    La similitud se calcula y ordena, pero no descarta candidatos por score bajo.
    """
    coleccion = _obtener_coleccion()
    if coleccion.count() == 0:
        return []

    resultados = coleccion.query(
        query_texts=[texto],
        n_results=min(limite, max(coleccion.count(), 1)),
        where={"etiqueta": etiqueta},
        include=["documents", "metadatas", "distances"],
    )

    candidatos: list[dict] = []
    ids = resultados.get("ids", [[]])[0]
    documentos = resultados.get("documents", [[]])[0]
    metadatos = resultados.get("metadatas", [[]])[0]
    distancias = resultados.get("distances", [[]])[0]

    for doc_id, documento, meta, distancia in zip(ids, documentos, metadatos, distancias):
        if _es_obsoleto(meta):
            continue
        if (meta or {}).get("zona") == ZONA_SANDBOX:
            continue
        candidatos.append(
            _entrada_candidato_chroma(doc_id, documento, meta, distancia, etiqueta)
        )

    candidatos.sort(key=lambda x: x["similitud"], reverse=True)
    if fragmento_filtro:
        filtrados = [
            c
            for c in candidatos
            if (c.get("metadata") or {}).get("fragmento") == fragmento_filtro
        ]
        if filtrados:
            return filtrados
    return candidatos


def buscar_similares(
    texto: str,
    etiqueta: str,
    limite: int = 5,
    *,
    fragmento_filtro: str | None = None,
) -> list[dict]:
    """
    Busca bloques con la misma etiqueta y similitud coseno > UMBRAL_SIMILITUD.

    Legacy para auditoría mecánica; el Bibliotecario usa `_consultar_chroma_por_etiqueta`.
    """
    candidatos = _consultar_chroma_por_etiqueta(
        texto,
        etiqueta,
        limite=limite,
        fragmento_filtro=fragmento_filtro,
    )
    return [c for c in candidatos if c["similitud"] >= UMBRAL_SIMILITUD]


def buscar_candidatos_codice_multi(
    texto: str,
    etiquetas: list[str] | None = None,
    *,
    limite: int = 3,
    fragmento_filtro: str | None = None,
) -> tuple[list[dict], dict[str, list[dict]]]:
    """
    Top-K del Códice por rama — retrieval puro para el Bibliotecario Maestro.

    Retorna (mejores_global, por_rama). Sin filtro UMBRAL_SIMILITUD.
    """
    from monarca_pipeline import normalizar_lista_etiquetas

    ramas = normalizar_lista_etiquetas(etiquetas or ["#General"])
    k = max(limite, 3)
    if len(ramas) <= 1:
        et = ramas[0] if ramas else "#General"
        hits = _consultar_chroma_por_etiqueta(
            texto,
            et,
            limite=k,
            fragmento_filtro=fragmento_filtro,
        )
        return hits[:limite], {et: hits}

    por_rama: dict[str, list[dict]] = {}
    fusion: dict[str, dict] = {}
    for etiqueta in ramas:
        hits = _consultar_chroma_por_etiqueta(
            texto,
            etiqueta,
            limite=k,
            fragmento_filtro=fragmento_filtro,
        )
        por_rama[etiqueta] = hits
        for hit in hits:
            doc_id = hit["id"]
            prev = fusion.get(doc_id)
            if not prev or hit["similitud"] > prev["similitud"]:
                fusion[doc_id] = {**hit, "rama_consulta": etiqueta}

    merged = sorted(fusion.values(), key=lambda x: x["similitud"], reverse=True)
    return merged[:limite], por_rama


def buscar_candidatos_codice_top_k(
    texto: str,
    etiquetas: list[str] | None = None,
    *,
    limite: int = 3,
    fragmento_filtro: str | None = None,
) -> list[dict]:
    """Recupera top-K del Códice para el Bibliotecario — sin umbral de similitud."""
    candidatos, _por_rama = buscar_candidatos_codice_multi(
        texto,
        etiquetas,
        limite=limite,
        fragmento_filtro=fragmento_filtro,
    )
    return candidatos


def buscar_similares_sandbox(
    texto: str,
    etiqueta: str,
    limite: int = 5,
) -> list[dict]:
    """Similitud solo entre vectores de incubación (Track B / Living Backlog)."""
    coleccion = _obtener_coleccion()
    if coleccion.count() == 0:
        return []

    resultados = coleccion.query(
        query_texts=[texto],
        n_results=min(limite, max(coleccion.count(), 1)),
        where={"etiqueta": etiqueta},
        include=["documents", "metadatas", "distances"],
    )

    similares = []
    ids = resultados.get("ids", [[]])[0]
    documentos = resultados.get("documents", [[]])[0]
    metadatos = resultados.get("metadatas", [[]])[0]
    distancias = resultados.get("distances", [[]])[0]

    for doc_id, documento, meta, distancia in zip(ids, documentos, metadatos, distancias):
        if _es_obsoleto(meta):
            continue
        if (meta or {}).get("zona") != ZONA_SANDBOX:
            continue
        similitud = 1.0 - float(distancia)
        if similitud >= UMBRAL_SANDBOX_FUSION:
            similares.append(
                {
                    "id": doc_id,
                    "texto": documento,
                    "etiqueta": meta.get("etiqueta", etiqueta),
                    "similitud": round(similitud, 4),
                    "metadata": meta,
                }
            )

    similares.sort(key=lambda x: x["similitud"], reverse=True)
    return similares


def buscar_anclaje_unificado(
    texto: str,
    etiqueta: str | None = None,
    limite: int = 5,
) -> dict:
    """
    Resonancia temática en Códice (producción) y compostera (sandbox).
    """
    from monarca_pipeline import inferir_etiqueta_por_contenido, normalizar_lista_etiquetas

    etiqueta_efectiva = etiqueta or inferir_etiqueta_por_contenido(texto) or "#General"
    from monarca_pipeline import inferir_etiquetas_por_contenido

    ramas = inferir_etiquetas_por_contenido(texto)
    if etiqueta and etiqueta in ramas:
        ramas = normalizar_lista_etiquetas([etiqueta] + [r for r in ramas if r != etiqueta])
    elif etiqueta:
        ramas = normalizar_lista_etiquetas([etiqueta] + ramas)

    produccion: list[dict] = []
    sandbox: list[dict] = []
    for rama in ramas[:3]:
        produccion.extend(buscar_similares(texto, rama, limite=limite))
        sandbox.extend(buscar_similares_sandbox(texto, rama, limite=limite))

    produccion = sorted(
        {h["id"]: h for h in produccion}.values(),
        key=lambda x: x["similitud"],
        reverse=True,
    )[:limite]
    sandbox = sorted(
        {h["id"]: h for h in sandbox}.values(),
        key=lambda x: x["similitud"],
        reverse=True,
    )[:limite]

    if not produccion and not sandbox and etiqueta_efectiva != "#General":
        produccion = buscar_similares(texto, "#General", limite=limite)
        sandbox = buscar_similares_sandbox(texto, "#General", limite=limite)

    mejor_prod = produccion[0] if produccion else None
    mejor_sb = sandbox[0] if sandbox else None

    if mejor_sb and (not etiqueta or etiqueta == "#General"):
        meta_et = mejor_sb.get("etiqueta")
        if meta_et and meta_et != "#General":
            etiqueta_efectiva = meta_et

    return {
        "etiqueta": etiqueta_efectiva,
        "produccion": produccion,
        "sandbox": sandbox,
        "mejor_produccion": mejor_prod,
        "mejor_sandbox": mejor_sb,
        "sim_max_produccion": float(mejor_prod["similitud"]) if mejor_prod else 0.0,
        "sim_max_sandbox": float(mejor_sb["similitud"]) if mejor_sb else 0.0,
    }


def _resolver_fragmento_desde_idea(idea: dict, etiqueta: str, es_concepto_codigo: bool) -> str:
    """Fragmento destino: pasaporte pre-analítico > categoría código > etiqueta."""
    from monarca_pipeline import (
        corregir_etiqueta_idea,
        destino_sync_por_idea,
        fragmento_destino_autoritario,
        fragmento_permitido,
        veto_cuarentena_c3,
    )

    if veto_cuarentena_c3(idea):
        return fragmento_permitido(INBOX_HUERFANOS, verificar_contenido=False)

    idea = corregir_etiqueta_idea(idea)
    etiqueta = idea.get("etiqueta") or etiqueta

    forzado = fragmento_destino_autoritario(idea)
    if forzado:
        base = fragmento_permitido(forzado, verificar_contenido=False)
        return destino_sync_por_idea(base, idea)

    if idea.get("fragmento_pasaporte"):
        base = fragmento_permitido(idea["fragmento_pasaporte"], verificar_contenido=False)
        return destino_sync_por_idea(base, idea)
    if idea.get("fragmento_sugerido"):
        base = fragmento_permitido(idea["fragmento_sugerido"], verificar_contenido=False)
        return destino_sync_por_idea(base, idea)
    if es_concepto_codigo:
        categoria = idea.get("categoria_sugerida")
        if categoria and categoria in MANUAL_ZONAS:
            base = fragmento_permitido(categoria, verificar_contenido=False)
            return destino_sync_por_idea(base, idea)
        seccion = idea.get("etiqueta_seccion", "#General")
        base = fragmento_permitido(
            fragmento_por_etiqueta(
                seccion if seccion not in ("#General", "#Logica_Tecnica") else "#Logica_Tecnica"
            ),
            verificar_contenido=False,
        )
        return destino_sync_por_idea(base, idea)
    base = fragmento_permitido(fragmento_por_etiqueta(etiqueta), verificar_contenido=False)
    return destino_sync_por_idea(base, idea)


@lru_cache(maxsize=1)
def _modelo_embeddings():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBEDDING_MODEL)


def similitud_coseno(texto_a: str, texto_b: str) -> float:
    if not texto_a.strip() or not texto_b.strip():
        return 0.0
    modelo = _modelo_embeddings()
    embeddings = modelo.encode(
        [texto_a.strip(), texto_b.strip()],
        convert_to_numpy=True,
        show_progress_bar=False,
    )
    return float(np.dot(embeddings[0], embeddings[1]) / (
        np.linalg.norm(embeddings[0]) * np.linalg.norm(embeddings[1]) + 1e-9
    ))


def _mejor_coincidencia_chroma(
    texto: str,
    *,
    etiqueta: str | None = None,
    fragmento: str | None = None,
) -> tuple[float, str | None, str | None]:
    """Búsqueda vectorial acotada por etiqueta o fragmento del índice."""
    coleccion = _obtener_coleccion()
    if coleccion.count() == 0:
        return 0.0, None, None

    where: dict | None = None
    if etiqueta:
        where = {"etiqueta": etiqueta}
    elif fragmento:
        where = {"fragmento": fragmento}

    kwargs: dict = {
        "query_texts": [texto],
        "n_results": min(5, coleccion.count()),
        "include": ["metadatas", "distances"],
    }
    if where is not None:
        kwargs["where"] = where

    resultados = coleccion.query(**kwargs)
    distancias = resultados.get("distances", [[]])[0]
    metadatos = resultados.get("metadatas", [[]])[0]
    if not distancias:
        return 0.0, None, None

    similitud = 1.0 - float(distancias[0])
    meta = metadatos[0] if metadatos else {}
    return similitud, meta.get("etiqueta"), meta.get("fragmento")


def _contar_zonas_dinamicas() -> int:
    return len(_leer_indice().get("zonas", {}))


def _slug_carpeta(archivo: str) -> str:
    return os.path.splitext(os.path.basename(archivo.replace("\\", "/")))[0]


def evaluar_ajuste_dominio(texto: str, etiqueta_asignada: str) -> dict:
    """
    Pirámide de ajuste:
    - sim >= 0.70 → encaja en dominio existente
    - 0.50–0.69 → subtema bajo el fragmento padre más cercano
    - < 0.50    → nuevo dominio raíz
    """
    cargar_extensiones()
    texto = texto.strip()
    if not texto:
        return {"ajuste": "VACIO", "similitud_max": 0.0}

    mejor_sim = 0.0
    mejor_fragmento = None
    mejor_etiqueta = None
    detalle_fragmentos: list[dict] = []

    frag_asignado = fragmento_por_etiqueta(etiqueta_asignada)
    candidatos = [frag_asignado]
    for archivo, meta in MANUAL_ZONAS.items():
        if meta.get("padre") == frag_asignado and archivo not in candidatos:
            candidatos.append(archivo)

    for archivo in candidatos:
        contenido = read_zona(archivo)[:4000]
        sim = similitud_coseno(texto, contenido)
        detalle_fragmentos.append(
            {"archivo": archivo, "titulo": MANUAL_ZONAS[archivo]["titulo"], "similitud": round(sim, 4)}
        )
        if sim > mejor_sim:
            mejor_sim = sim
            mejor_fragmento = archivo
            mejor_etiqueta = etiqueta_asignada

    sim_chroma, etiq_chroma, frag_chroma = _mejor_coincidencia_chroma(
        texto,
        etiqueta=etiqueta_asignada,
        fragmento=frag_asignado,
    )
    if sim_chroma > mejor_sim:
        mejor_sim = sim_chroma
        mejor_fragmento = frag_chroma
        mejor_etiqueta = etiq_chroma

    frag_asignado = fragmento_por_etiqueta(etiqueta_asignada)
    sim_asignado = similitud_coseno(texto, read_zona(frag_asignado)[:4000])
    detalle_fragmentos.append(
        {
            "archivo": frag_asignado,
            "titulo": "Etiqueta asignada",
            "similitud": round(sim_asignado, 4),
        }
    )

    resultado = {
        "ajuste": "DOMINIO_EXISTENTE",
        "similitud_max": round(mejor_sim, 4),
        "fragmento_mejor": mejor_fragmento,
        "etiqueta_mejor": mejor_etiqueta,
        "etiqueta_asignada": etiqueta_asignada,
        "fragmento_asignado": frag_asignado,
        "similitud_asignado": round(sim_asignado, 4),
        "detalle_fragmentos": sorted(
            detalle_fragmentos, key=lambda x: x["similitud"], reverse=True
        ),
    }

    if mejor_sim >= UMBRAL_DOMINIO_EXISTENTE:
        indep = analizar_independencia(texto)
        if indep["protocolo_independiente"] or (
            indep["fuerte"] and not indep["explicitamente_subregla"]
        ):
            nivel = "raiz" if indep["fuerte"] else "subtema"
            propuesta = proponer_nueva_categoria(
                texto,
                etiqueta_asignada,
                mejor_sim,
                nivel=nivel,
                fragmento_padre=mejor_fragmento or frag_asignado if nivel == "subtema" else None,
            )
            resultado["ajuste"] = "NUEVO_DOMINIO" if nivel == "raiz" else "NUEVO_SUBTEMA"
            resultado["propuesta"] = propuesta
            resultado["motivo_independencia"] = indep["razones"]
            return resultado
        return resultado

    umbral_sub = UMBRAL_SUBTEMA
    indep = analizar_independencia(texto)
    if indep["moderada"]:
        umbral_sub = max(0.35, UMBRAL_SUBTEMA - 0.12)

    if mejor_sim >= umbral_sub:
        propuesta = proponer_nueva_categoria(
            texto,
            etiqueta_asignada,
            mejor_sim,
            nivel="subtema",
            fragmento_padre=mejor_fragmento or frag_asignado,
        )
        resultado["ajuste"] = "NUEVO_SUBTEMA"
        resultado["propuesta"] = propuesta
        return resultado

    propuesta = proponer_nueva_categoria(
        texto,
        etiqueta_asignada,
        mejor_sim,
        nivel="raiz",
        fragmento_padre=None,
    )
    resultado["ajuste"] = "NUEVO_DOMINIO"
    resultado["propuesta"] = propuesta
    return resultado


def proponer_nueva_categoria(
    texto: str,
    etiqueta_asignada: str,
    similitud_max: float,
    *,
    nivel: str = "raiz",
    fragmento_padre: str | None = None,
) -> dict:
    """Diseña categoría nueva (raíz o subtema bajo un padre lógico)."""
    cargar_extensiones()
    dominios = "\n".join(
        f"- `{archivo}` ({meta['titulo']}): {meta['descripcion']}"
        for archivo, meta in MANUAL_ZONAS.items()
    )
    etiquetas = ", ".join(listar_etiquetas_maestras())

    padre_txt = ""
    if nivel == "subtema" and fragmento_padre:
        meta_padre = MANUAL_ZONAS.get(fragmento_padre, {})
        carpeta = _slug_carpeta(fragmento_padre)
        padre_txt = f"""
MODO: SUBTEMA (rama bajo dominio existente)
PADRE: `{fragmento_padre}` ({meta_padre.get('titulo', '')})
CARPETA: `{carpeta}/slug.md`"""
    else:
        padre_txt = """
MODO: DOMINIO RAÍZ (nueva rama principal, ej: 04_nuevo_dominio.md)"""

    prompt = f"""Actúa como Arquitecto de Archivo del ecosistema Shadow Army.

Organiza el manual como PIRÁMIDE: pocos dominios raíz, subtemas en subcarpetas.
Similitud con dominios actuales: {similitud_max:.2f}.
{padre_txt}

ETIQUETA PROVISIONAL: {etiqueta_asignada}
DOMINIOS: {dominios}
ETIQUETAS: {etiquetas}

BLOQUE:
{texto[:2500]}

Devuelve SOLO JSON:
{{"nombre":"...","etiqueta":"#Etiqueta","archivo":"ruta.md","titulo":"...","descripcion":"...","justificacion":"..."}}

nivel esperado: "{nivel}". Subtema → archivo dentro de carpeta padre. Raíz → NN_slug.md."""

    try:
        respuesta = _llamar_ollama(prompt)
        match = re.search(r"\{.*\}", respuesta, re.DOTALL)
        if match:
            propuesta = json.loads(match.group())
            if not str(propuesta.get("etiqueta", "")).startswith("#"):
                propuesta["etiqueta"] = f"#{propuesta.get('etiqueta', 'Nueva_Categoria')}"
            propuesta["nivel"] = nivel
            if nivel == "subtema" and fragmento_padre:
                carpeta = _slug_carpeta(fragmento_padre)
                slug = re.sub(
                    r"[^a-z0-9_]",
                    "",
                    propuesta.get("nombre", "subtema").lower().replace(" ", "_"),
                ) or "subtema"
                propuesta["archivo"] = f"{carpeta}/{slug}.md"
                propuesta["fragmento_padre"] = fragmento_padre
            return propuesta
    except (requests.exceptions.RequestException, json.JSONDecodeError, KeyError) as exc:
        _log_persistente(f"Propuesta de categoría falló ({exc}) — fallback local.")

    slug = re.sub(r"[^a-z0-9_]", "", etiqueta_asignada.lower().lstrip("#")) or "nuevo_dominio"
    fallback = {
        "nombre": etiqueta_asignada.lstrip("#").replace("_", " "),
        "etiqueta": etiqueta_asignada if etiqueta_asignada != "#General" else f"#{slug.title()}",
        "titulo": etiqueta_asignada.lstrip("#").replace("_", " "),
        "descripcion": "Dominio creado por expansión estructural del Arquitecto.",
        "justificacion": "Similitud insuficiente con fragmentos existentes.",
        "nivel": nivel,
    }
    if nivel == "subtema" and fragmento_padre:
        carpeta = _slug_carpeta(fragmento_padre)
        fallback["archivo"] = f"{carpeta}/{slug}.md"
        fallback["fragmento_padre"] = fragmento_padre
    else:
        fallback["archivo"] = f"04_{slug}.md"
    return fallback


def _aplicar_expansion_automatica(evaluacion: dict, idea: dict) -> dict:
    """Crea rama/subtema sin pedir confirmación al usuario."""
    cargar_extensiones()
    propuesta = evaluacion.get("propuesta", {})
    etiqueta_prop = propuesta.get("etiqueta", idea.get("etiqueta", "#General"))

    indice = _leer_indice().get("etiquetas", {})
    if etiqueta_prop in indice:
        idea_copy = dict(idea)
        idea_copy["etiqueta"] = etiqueta_prop
        return persistir_bloque(idea_copy, evaluar_dominio=False)

    if _contar_zonas_dinamicas() >= MAX_ZONAS_DINAMICAS:
        _log_persistente(
            f"Límite de {MAX_ZONAS_DINAMICAS} zonas dinámicas — "
            "integrando en dominio asignado."
        )
        return persistir_bloque(idea, evaluar_dominio=False)

    return confirmar_nueva_categoria(
        propuesta,
        idea,
        nivel=evaluacion.get("ajuste", "NUEVO_DOMINIO"),
    )


def confirmar_nueva_categoria(
    propuesta: dict,
    idea: dict,
    *,
    nivel: str = "NUEVO_DOMINIO",
) -> dict:
    """
    Crea la subcarpeta/fragmento, registra en índice maestro y persiste el bloque.
    """
    texto = idea.get("texto", "").strip()
    if not texto:
        return {"accion": "ERROR", "detalle": "Bloque vacío — no se creó la categoría."}

    zona = registrar_nueva_zona(
        titulo=propuesta.get("titulo", propuesta.get("nombre", "Nueva Categoría")),
        descripcion=propuesta.get("descripcion", ""),
        etiqueta=propuesta.get("etiqueta", "#General"),
        archivo=propuesta.get("archivo"),
        fragmento_padre=propuesta.get("fragmento_padre"),
        nivel="subtema" if nivel == "NUEVO_SUBTEMA" else "raiz",
        contenido_inicial=(
            f"# {propuesta.get('titulo', propuesta.get('nombre', 'Nueva Categoría'))}\n\n"
            f"> {propuesta.get('descripcion', '').strip()}\n\n"
            f"## {propuesta.get('etiqueta', '#General').lstrip('#')}\n\n"
            f"{texto}"
        ),
    )

    idea_nueva = {"texto": texto, "etiqueta": zona["etiqueta"]}
    resultado = persistir_bloque(idea_nueva, evaluar_dominio=False)
    es_subtema = nivel == "NUEVO_SUBTEMA"
    resultado["accion"] = "SUBTEMA_CREADO" if es_subtema else "CATEGORIA_CREADA"
    resultado["propuesta"] = propuesta
    resultado["zona"] = zona
    tipo = "Subtema" if es_subtema else "Dominio raíz"
    resultado["detalle"] = (
        f"{tipo} auto-creado: `{zona['archivo']}` · etiqueta `{zona['etiqueta']}`."
    )
    _log_persistente(resultado["detalle"])
    return resultado


def rechazar_propuesta_y_persistir(idea: dict) -> dict:
    """Compatibilidad — persiste sin expandir estructura."""
    return persistir_bloque(idea, evaluar_dominio=False)


def _preview_bloque(texto: str, max_len: int = 100) -> str:
    linea = texto.strip().split("\n", 1)[0].strip()
    if len(linea) > max_len:
        return linea[: max_len - 1] + "…"
    return linea or "bloque sin título"


def analizar_independencia(texto: str) -> dict:
    """
    Señales de que el fragmento debe ser nodo raíz / madre, no hijo anidado.
    Exportado para auditoría y UI.
    """
    t = texto.strip()
    razones: list[str] = []
    protocolo = bool(_PAT_PROTOCOLO_INDEP.search(t))
    argumento = bool(_PAT_ARGUMENTO_NUEVO.search(t))
    subregla = bool(_PAT_SUBREGLA.search(t))

    if protocolo:
        razones.append("encabezado de protocolo/estrategia independiente")
    if argumento:
        razones.append("marcadores argumentativos (propuesta/lógica nueva)")
    if subregla:
        razones.append("marcado explícito como sub-regla")

    fuerte = (protocolo or (argumento and not subregla)) and len(t) > 80
    moderada = argumento or protocolo

    return {
        "fuerte": fuerte,
        "moderada": moderada and not subregla,
        "protocolo_independiente": protocolo,
        "explicitamente_subregla": subregla,
        "razones": "; ".join(razones) if razones else "",
    }


def prueba_contexto_operativo(texto_nuevo: str, texto_existente: str) -> dict:
    """
    Prueba de Contexto Operativo (Regla 12): ¿hay novedad lógica pese a similitud temática?
    Exportado para Juez, auditoría y UI.
    """
    nuevo = texto_nuevo.strip()
    existente = texto_existente.strip()
    if not nuevo or not existente:
        return {
            "aprobada": bool(nuevo),
            "intencion": "ampliar" if nuevo else "redundante",
            "razones": "",
            "parametros_nuevos": [],
        }

    razones: list[str] = []
    params_nuevos: list[str] = []

    nums_nuevo = set(re.findall(r"\d+(?:[.,]\d+)?%?", nuevo, flags=re.I))
    nums_exist = set(re.findall(r"\d+(?:[.,]\d+)?%?", existente, flags=re.I))
    diff_nums = sorted(nums_nuevo - nums_exist, key=str)
    if diff_nums:
        params_nuevos.extend(diff_nums[:8])
        razones.append(f"parámetros numéricos distintos ({', '.join(diff_nums[:4])})")

    if _logica_ejecucion_distinta(nuevo, existente):
        razones.append("pasos/umbrales/fórmulas operativas no presentes en la regla existente")

    patrones_contexto = (
        r"(?i)\b(excepci[oó]n|salvo|excepto|siempre que|a menos que|cuando|caso de uso|"
        r"ejemplo operativo|variable|constante|timeout|intervalo)\b[^.\n]{0,60}"
    )
    for match in re.finditer(patrones_contexto, nuevo):
        frag = match.group(0).strip().lower()
        if len(frag) > 12 and frag not in existente.lower():
            razones.append(f"contexto operativo nuevo: «{match.group(0).strip()[:50]}…»")
            break

    indep = analizar_independencia(nuevo)
    if indep.get("moderada") and indep.get("razones"):
        razones.append(indep["razones"])

    aprobada = bool(razones)
    if params_nuevos and diff_nums:
        intencion = "reemplazar"
    elif _logica_ejecucion_distinta(nuevo, existente):
        intencion = "ampliar"
    elif any("ejemplo" in r.lower() or "caso" in r.lower() for r in razones):
        intencion = "ejemplificar"
    elif aprobada:
        intencion = "ampliar"
    else:
        intencion = "redundante"

    return {
        "aprobada": aprobada,
        "intencion": intencion,
        "razones": "; ".join(dict.fromkeys(razones)),
        "parametros_nuevos": params_nuevos,
    }


def _logica_ejecucion_distinta(texto_nuevo: str, texto_existente: str) -> bool:
    """Heurística: pasos/umbrales/fórmulas en el nuevo que no aparecen en el padre."""
    existente_l = texto_existente.lower()
    candidatos = re.findall(
        r"(?im)(?:^|\n)\s*(?:[-*]|\d+\.)\s*[^\n]{12,120}|"
        r"(?:umbral|delta|spread|slippage|ratio|fórmula|formula|paso)\s*[^\n]{8,80}",
        texto_nuevo,
    )
    for frag in candidatos[:12]:
        frag_l = frag.strip().lower()
        if len(frag_l) < 14:
            continue
        if frag_l not in existente_l and frag_l[:40] not in existente_l:
            return True
    return False


def _motivo_descarte(existente: dict, similitud: float, *, veredicto: str) -> str:
    prev = _preview_bloque(existente.get("texto", ""), 90)
    frag = (existente.get("metadata") or {}).get("fragmento", "?")
    return (
        f"{veredicto}: sim={similitud:.2f} vs bloque `{existente['id'][:8]}…` "
        f"en `{frag}` — regla existente: «{prev}»"
    )


def _es_obsoleto(meta: dict | None) -> bool:
    if not meta:
        return False
    valor = meta.get("obsoleto")
    return valor is True or str(valor).lower() in ("true", "1", "yes", "si")


def _normalizar_colision_para_ticket(colision: dict) -> dict:
    """Asegura payload íntegro para registrar_ticket (A, B, razón)."""
    out = dict(colision)
    razon = (out.get("razon_conflicto") or out.get("motivo") or "").strip()
    out["razon_conflicto"] = razon[:1200]
    out["motivo"] = razon[:300] if razon else out.get("motivo", "")
    if not out.get("opcion_a") and out.get("veredicto_maestro"):
        vm = out["veredicto_maestro"]
        out["opcion_a"] = vm.get("opcion_a", "")
        out["opcion_b"] = vm.get("opcion_b", "")
    return out


def _resultado_conflicto_tribunal(
    texto: str,
    idea: dict,
    etiquetas: list[str],
    colision_h: dict,
    *,
    etiqueta: str,
    paso: Callable[[str], None] | None = None,
) -> dict:
    """Registra ticket en disco y devuelve acción CONFLICTO_TRIBUNAL."""
    from memoria_temporal import leer_contexto_temporal
    from tribunal_conflictos import registrar_ticket

    colision_norm = _normalizar_colision_para_ticket(colision_h)
    meta_temporal = leer_contexto_temporal()
    triage_stub = {
        "etiqueta": etiqueta,
        "etiquetas": etiquetas,
        "extraccion": idea.get("extraccion") or "",
        "estado": "CONFLICTO_DETECTADO",
        "meta_temporal": meta_temporal,
    }
    ticket = registrar_ticket(
        texto,
        triage_stub,
        colision_norm,
        meta_temporal=meta_temporal,
    )
    rama = colision_norm.get("rama_conflicto") or colision_norm.get("etiqueta", etiqueta)
    if paso:
        paso(
            f"[ARQUITECTO] Tribunal · rama `{rama}` — "
            f"ticket `{ticket.get('archivo')}` · sin escritura al Códice."
        )
    return {
        "accion": "CONFLICTO_TRIBUNAL",
        "etiqueta": etiqueta,
        "etiquetas": etiquetas,
        "fragmento": fragmento_por_etiqueta(etiqueta),
        "colision": colision_norm,
        "ticket": ticket,
        "detalle": colision_norm.get("razon_conflicto")
        or colision_norm.get("motivo", "Conflicto multi-rama."),
    }


def _estado_tiempo_desde_fuentes(
    veredicto_maestro: dict[str, Any] | None,
    idea: dict | None = None,
) -> str:
    """estado_tiempo del Bibliotecario o hint V5 (Brújula); fallback implementado."""
    from prompts.bibliotecario_maestro import normalizar_estado_tiempo

    if veredicto_maestro and veredicto_maestro.get("estado_tiempo"):
        return normalizar_estado_tiempo(str(veredicto_maestro["estado_tiempo"]))
    idea = idea or {}
    meta = dict(idea.get("meta_pre_digestor") or {})
    enrut = dict(idea.get("enrutamiento_v5") or meta.get("enrutamiento_v5") or {})
    hint = enrut.get("estado_tiempo_hint") or meta.get("estado_tiempo_hint")
    if hint:
        return normalizar_estado_tiempo(str(hint))
    return "implementado"


def _estado_tiempo_hint_desde_idea(idea: dict | None) -> str:
    idea = idea or {}
    meta = dict(idea.get("meta_pre_digestor") or {})
    enrut = dict(idea.get("enrutamiento_v5") or meta.get("enrutamiento_v5") or {})
    return str(enrut.get("estado_tiempo_hint") or meta.get("estado_tiempo_hint") or "")


def _decision_desde_bibliotecario_maestro(
    texto: str,
    candidatos: list[dict],
    *,
    etiquetas: list[str],
    zona_destino: str,
    pasaporte: str = "",
    capa_semantica: str = "",
    fragmento_sugerido: str = "",
    extraccion: str = "",
    estado_tiempo_hint: str = "",
) -> tuple[str, dict[str, Any] | None]:
    """Invoca Prompt Maestro y devuelve (DecisionJuez, veredicto_json)."""
    from prompts.bibliotecario_maestro import (
        invocar_bibliotecario_maestro,
        veredicto_a_decision_juez,
    )

    veredicto = invocar_bibliotecario_maestro(
        texto,
        candidatos,
        etiquetas=etiquetas,
        zona_destino=zona_destino,
        extraccion=extraccion,
        pasaporte=pasaporte,
        capa_semantica=capa_semantica,
        fragmento_sugerido=fragmento_sugerido,
        estado_tiempo_hint=estado_tiempo_hint,
    )
    if not veredicto:
        return "GUARDAR", None
    if veredicto.get("conflicto_tribunal"):
        return "CONFLICTO_TRIBUNAL", veredicto
    return veredicto_a_decision_juez(veredicto), veredicto


def _adjuntar_veredicto_maestro(
    resultado: dict,
    veredicto_maestro: dict[str, Any] | None,
) -> dict:
    if veredicto_maestro:
        resultado["veredicto_maestro"] = veredicto_maestro
    return resultado


def _decision_requiere_candidato(decision: str) -> bool:
    return decision in (
        "FUSIONAR",
        "ANIDAR",
        "EVOLUCIONAR",
        "REEMPLAZAR",
        "DESCARTAR",
        "REGRESION",
    )


def _ajustar_decision_piramide(
    decision: str,
    veredicto_maestro: dict[str, Any] | None,
    candidato: dict | None,
) -> str:
    """Guard Python: no FUSIONAR por similitud vectorial si no es la misma regla."""
    if decision != "FUSIONAR":
        return decision
    rel = str((veredicto_maestro or {}).get("relacion") or "").lower()
    if rel in ("paralela", "sin_relacion"):
        return "GUARDAR"
    if rel == "hija_complementaria":
        return "ANIDAR"
    sim = float((candidato or {}).get("similitud") or 0.0)
    if sim < 0.88:
        return "ANIDAR"
    return decision


def _resultado_guardar_nuevo(
    texto: str,
    idea: dict,
    *,
    etiqueta: str,
    etiquetas: list[str],
    fragmento: str,
    pasaporte: str,
    veredicto_maestro: dict[str, Any] | None = None,
    detalle: str = "",
    paso: Callable[[str], None] | None = None,
    similitud: float | None = None,
) -> dict:
    if paso:
        paso(f"[ARQUITECTO] Guardando bloque nuevo · `{etiqueta}`...")
    estado_tiempo = _estado_tiempo_desde_fuentes(veredicto_maestro, idea)
    doc_id = _guardar_nuevo(
        texto,
        etiqueta,
        fragmento_override=fragmento,
        pasaporte=pasaporte or None,
        etiquetas=etiquetas,
        estado_tiempo=estado_tiempo,
    )
    _log_persistente(f"Nuevo bloque guardado ({doc_id}) con etiqueta {etiqueta}.")
    resultado: dict[str, Any] = {
        "accion": "GUARDAR",
        "etiqueta": etiqueta,
        "etiquetas": etiquetas,
        "fragmento": fragmento,
        "id": doc_id,
        "texto_final": texto,
        "pasaporte": pasaporte,
        "cuarentena_destructiva": bool(idea.get("cuarentena_destructiva")),
        "meta_pre_digestor": dict(idea.get("meta_pre_digestor") or {}),
        "detalle": detalle or "Entrada independiente — Bibliotecario Maestro · GUARDAR.",
    }
    if similitud is not None:
        resultado["similitud"] = similitud
    return _adjuntar_veredicto_maestro(resultado, veredicto_maestro)


def merge_updates(
    texto_existente: str,
    texto_nuevo: str,
    etiqueta: str,
    *,
    on_paso: Callable[[str], None] | None = None,
) -> tuple[str, bool]:
    """
    Consolida dos bloques similares vía Escriba-Ensamblador (prompt unificado).
    Retorna (texto_fusionado, degradacion_fusion).
    Si degradacion_fusion=True el caller debe ANIDAR o GUARDAR — sin concatenar.
    """
    from prompts.escriba_ensamblador import fusionar_con_escriba

    fusionado, degradacion = fusionar_con_escriba(
        texto_existente,
        texto_nuevo,
        etiqueta,
        on_paso=on_paso,
        timeout=OLLAMA_TIMEOUT_FUSION,
    )
    if degradacion and on_paso:
        on_paso(
            "[ARQUITECTO] Fusión Escriba agotada — degradacion_fusion=true "
            "(rescate ANIDAR/GUARDAR, sin concatenación)."
        )
    return fusionado, degradacion


def _reformar_bloque_seguro(
    idea: dict,
    *,
    on_paso: Callable[[str], None] | None = None,
) -> dict:
    """
    Rescate cuando Ollama falla o expira: nunca descarta el bloque nuevo.
    Guarda directo o concatena con el similar existente.
    """
    texto = idea.get("texto", "").strip()
    etiqueta = idea.get("etiqueta", "#General")
    fragmento = fragmento_por_etiqueta(etiqueta)

    if not texto:
        return {
            "accion": "OMITIDO",
            "etiqueta": etiqueta,
            "fragmento": fragmento,
            "detalle": "Texto vacío — no se guardó.",
        }

    if on_paso:
        on_paso("[ARQUITECTO] Reformando bloque (rescate sin Juez)...")

    similares = buscar_similares(texto, etiqueta)
    if not similares:
        doc_id = _guardar_nuevo(texto, etiqueta)
        _log_persistente(
            f"Rescate: nuevo bloque guardado ({doc_id}) tras fallo Ollama · {etiqueta}."
        )
        return {
            "accion": "GUARDAR",
            "etiqueta": etiqueta,
            "fragmento": fragmento,
            "id": doc_id,
            "texto_final": texto,
            "detalle": "Rescate — guardado directo (Ollama no respondió).",
        }

    existente = similares[0]
    fusionado, degradacion = merge_updates(
        existente["texto"],
        texto,
        etiqueta,
        on_paso=on_paso,
    )
    if degradacion or not fusionado.strip():
        doc_id = _guardar_nuevo(
            texto,
            etiqueta,
            depende_de=existente["id"],
            estado_tiempo=_estado_tiempo_desde_fuentes(veredicto_maestro, idea),
        )
        texto_anidado = _formatear_bloque_anidado(texto)
        _log_persistente(
            f"Rescate degradacion_fusion: sub-regla {doc_id} anidada bajo {existente['id']}."
        )
        return {
            "accion": "ANIDAR",
            "etiqueta": etiqueta,
            "fragmento": fragmento,
            "id": doc_id,
            "id_padre": existente["id"],
            "texto_final": texto_anidado,
            "similitud": existente["similitud"],
            "degradacion_fusion": True,
            "detalle": "Rescate — fusión Escriba falló; ANIDAR sin concatenación.",
        }

    version = int(existente.get("metadata", {}).get("version", 1))
    _actualizar_bloque(existente["id"], fusionado, etiqueta, version)
    _log_persistente(
        f"Rescate: bloque reformado por fusión Escriba con {existente['id']} "
        f"(etiqueta {etiqueta}, sim={existente['similitud']})."
    )
    return {
        "accion": "FUSIONAR",
        "etiqueta": etiqueta,
        "fragmento": fragmento,
        "id": existente["id"],
        "texto_final": fusionado,
        "similitud": existente["similitud"],
        "detalle": "Rescate — fusión Escriba tras fallo del Juez.",
    }


def _metadata_bloque(
    etiqueta: str,
    version: int,
    *,
    actualizado: bool = False,
    depende_de: str | None = None,
    obsoleto: bool = False,
    obsoleto_por: str | None = None,
    provisional_sin_madre: bool = False,
    similar_a: str | None = None,
    fragmento_override: str | None = None,
    pasaporte: str | None = None,
    zona: str | None = None,
    capa: int | None = None,
    estado: str | None = None,
    etiquetas_extra: list[str] | None = None,
    codice_espejo: str | None = None,
    estado_tiempo: str | None = None,
) -> dict:
    fragmento = fragmento_override or fragmento_por_etiqueta(etiqueta)
    from monarca_pipeline import fragmento_permitido

    fragmento = fragmento_permitido(fragmento, verificar_contenido=False)
    meta: dict = {
        "etiqueta": etiqueta,
        "fragmento": fragmento,
        "version": version,
    }
    if depende_de:
        meta["depende_de"] = depende_de
        meta["nodo_padre"] = depende_de
    if obsoleto:
        meta["obsoleto"] = True
    if obsoleto_por:
        meta["obsoleto_por"] = obsoleto_por
    if provisional_sin_madre:
        meta["provisional_sin_madre"] = True
        meta["estado"] = "NODO_PROVISIONAL_SIN_MADRE"
    if similar_a:
        meta["similar_a"] = similar_a
    if pasaporte:
        meta["pasaporte"] = pasaporte
    if zona:
        meta["zona"] = zona
    if capa is not None:
        meta["capa"] = capa
    if estado and "estado" not in meta:
        meta["estado"] = estado
    extras = [e for e in (etiquetas_extra or []) if e and e != etiqueta]
    if extras:
        meta["etiquetas"] = ",".join(extras)
    if codice_espejo:
        meta["codice_espejo"] = codice_espejo
    if estado_tiempo:
        meta["estado_tiempo"] = estado_tiempo
    marca = datetime.now(timezone.utc).isoformat()
    if actualizado:
        meta["actualizado"] = marca
    else:
        meta["creado"] = marca
    return meta


def _titulo_bloque(texto: str) -> str:
    primera = texto.strip().split("\n", 1)[0].strip()
    if primera.startswith("#"):
        return primera.lstrip("#").strip()[:80]
    return (primera[:60] or "Sub-regla").strip()


def _formatear_bloque_anidado(texto_hijo: str) -> str:
    titulo = _titulo_bloque(texto_hijo)
    return f"### {titulo}\n\n{texto_hijo.strip()}"


def _listar_hijos(padre_id: str) -> list[str]:
    coleccion = _obtener_coleccion()
    try:
        resultados = coleccion.get(
            where={"depende_de": padre_id},
            include=[],
        )
    except (ValueError, RuntimeError):
        return []
    return list(resultados.get("ids") or [])


def _marcar_obsoleto(doc_id: str, *, obsoleto_por: str | None = None) -> None:
    """Compatibilidad — delega en cold storage."""
    _archivar_bloque(doc_id, obsoleto_por=obsoleto_por)


def _archivar_bloque(doc_id: str, *, obsoleto_por: str | None = None) -> bool:
    """Mueve bloque de la colección activa al cementerio `archivo_obsoleto`."""
    coleccion = _obtener_coleccion()
    try:
        datos = coleccion.get(ids=[doc_id], include=["documents", "metadatas"])
    except (ValueError, RuntimeError):
        return False
    if not datos.get("ids"):
        return False

    documento = datos["documents"][0]
    meta = dict(datos["metadatas"][0] or {})
    meta["obsoleto"] = True
    meta["archivado"] = datetime.now(timezone.utc).isoformat()
    meta["estado_tiempo"] = "desactualizado"
    if obsoleto_por:
        meta["obsoleto_por"] = obsoleto_por

    cementerio = _obtener_coleccion_obsoleta()
    try:
        cementerio.add(ids=[doc_id], documents=[documento], metadatas=[meta])
    except (ValueError, RuntimeError):
        cementerio.update(ids=[doc_id], documents=[documento], metadatas=[meta])

    coleccion.delete(ids=[doc_id])
    _log_persistente(
        f"Cold storage: `{doc_id}` movido a `{COLECCION_OBSOLETA}`"
        + (f" · reemplazado por `{obsoleto_por}`" if obsoleto_por else "")
        + "."
    )
    return True


def _propagar_obsolescencia(padre_id: str, reemplazo_id: str) -> list[str]:
    """Archiva en cementerio los bloques que dependían del padre."""
    archivados: list[str] = []
    for hijo_id in _listar_hijos(padre_id):
        if hijo_id == reemplazo_id:
            continue
        if _archivar_bloque(hijo_id, obsoleto_por=reemplazo_id):
            archivados.append(hijo_id)
        for nieto_id in _listar_hijos(hijo_id):
            if _archivar_bloque(nieto_id, obsoleto_por=reemplazo_id):
                archivados.append(nieto_id)
    return archivados


def _guardar_nuevo(
    texto: str,
    etiqueta: str,
    *,
    depende_de: str | None = None,
    provisional_sin_madre: bool = False,
    similar_a: str | None = None,
    fragmento_override: str | None = None,
    pasaporte: str | None = None,
    zona: str | None = None,
    capa: int | None = None,
    estado: str | None = None,
    etiquetas: list[str] | None = None,
    codice_espejo: str | None = None,
    estado_tiempo: str | None = None,
) -> str:
    from monarca_pipeline import normalizar_lista_etiquetas

    coleccion = _obtener_coleccion()
    doc_id = str(uuid.uuid4())
    todas = normalizar_lista_etiquetas(etiquetas or [etiqueta])
    primaria = todas[0] if todas else etiqueta
    coleccion.add(
        ids=[doc_id],
        documents=[texto],
        metadatas=[
            _metadata_bloque(
                primaria,
                version=1,
                depende_de=depende_de,
                provisional_sin_madre=provisional_sin_madre,
                similar_a=similar_a,
                fragmento_override=fragmento_override,
                pasaporte=pasaporte,
                zona=zona,
                capa=capa,
                estado=estado,
                etiquetas_extra=todas,
                codice_espejo=codice_espejo,
                estado_tiempo=estado_tiempo,
            )
        ],
    )
    return doc_id


def _formatear_entrada_inbox(
    *,
    etiqueta: str,
    texto: str,
    motivo: str,
    existente: dict,
    fragmento_origen: str,
    doc_id: str,
) -> str:
    marca = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sim = existente.get("similitud")
    sim_txt = f" · sim={sim:.2f}" if isinstance(sim, (int, float)) else ""
    preview_padre = (existente.get("texto") or "").strip().split("\n", 1)[0][:90]
    return (
        f"## {marca} · `{etiqueta}`{sim_txt}\n\n"
        f"**Estado:** `NODO_PROVISIONAL_SIN_MADRE`\n"
        f"**ChromaDB:** `{doc_id}`\n"
        f"**Madre sugerida:** `{existente['id'][:8]}…` en `{fragmento_origen}`\n"
        f"**Motivo (Juez → inbox):** {motivo}\n"
        f"**Extracto nodo padre:** «{preview_padre}…»\n\n"
        f"{texto.strip()}"
    )


def _registrar_duplicado_inbox_omitido(
    info: dict,
    *,
    on_paso: Callable[[str], None] | None = None,
) -> None:
    from monarca_pipeline import MSG_DUPLICADO_CUARENTENA

    mensaje = (
        f"{MSG_DUPLICADO_CUARENTENA} "
        f"(sim={info.get('similitud', '?')} ≥ {info.get('umbral', '?')})"
    )
    _log_persistente(mensaje)
    _log_terminal(mensaje)
    if on_paso:
        on_paso(f"[ARQUITECTO] {mensaje}")


def _append_inbox_huerfano(
    bloque: str,
    *,
    texto_nucleo: str | None = None,
    on_paso: Callable[[str], None] | None = None,
) -> bool:
    """Anexa al inbox. Retorna False si el escudo de duplicados bloquea la entrada."""
    from monarca_pipeline import inbox_permite_anexar, MSG_DUPLICADO_CUARENTENA

    permitido, info = inbox_permite_anexar(texto_nucleo or bloque)
    if not permitido:
        _registrar_duplicado_inbox_omitido(info, on_paso=on_paso)
        return False

    contenido = read_zona(INBOX_HUERFANOS)
    default = MANUAL_ZONAS[INBOX_HUERFANOS]["default"].strip()
    if not contenido.strip() or contenido.strip() == default:
        base = default.replace("_Sin entradas pendientes._", "").rstrip()
        nuevo = f"{base}\n\n---\n\n{bloque.strip()}"
    else:
        nuevo = f"{contenido.rstrip()}\n\n---\n\n{bloque.strip()}"
    write_zona(INBOX_HUERFANOS, nuevo)
    return True


def _enviar_provisional_sin_madre(
    texto: str,
    etiqueta: str,
    fragmento: str,
    existente: dict,
    motivo: str,
    *,
    on_paso: Callable[[str], None] | None = None,
) -> dict:
    from monarca_pipeline import inbox_permite_anexar, MSG_DUPLICADO_CUARENTENA

    permitido, info = inbox_permite_anexar(texto)
    if not permitido:
        _registrar_duplicado_inbox_omitido(info, on_paso=on_paso)
        return {
            "accion": "OMITIDO",
            "etiqueta": etiqueta,
            "fragmento": INBOX_HUERFANOS,
            "fragmento_origen": fragmento,
            "similitud_inbox": info.get("similitud"),
            "detalle": (
                f"{MSG_DUPLICADO_CUARENTENA} — sim inbox="
                f"{info.get('similitud')} ≥ {info.get('umbral')}."
            ),
        }

    if on_paso:
        on_paso(
            "[ARQUITECTO] Zona de inflexión — "
            f"inbox `{INBOX_HUERFANOS}` (sin descarte por similitud)..."
        )
    doc_id = _guardar_nuevo(
        texto,
        etiqueta,
        provisional_sin_madre=True,
        similar_a=existente["id"],
        fragmento_override=INBOX_HUERFANOS,
    )
    entrada = _formatear_entrada_inbox(
        etiqueta=etiqueta,
        texto=texto,
        motivo=motivo,
        existente=existente,
        fragmento_origen=fragmento,
        doc_id=doc_id,
    )
    if not _append_inbox_huerfano(entrada, texto_nucleo=texto, on_paso=on_paso):
        _eliminar_bloque(doc_id)
        from monarca_pipeline import MSG_DUPLICADO_CUARENTENA

        return {
            "accion": "OMITIDO",
            "etiqueta": etiqueta,
            "fragmento": INBOX_HUERFANOS,
            "fragmento_origen": fragmento,
            "similitud_inbox": info.get("similitud"),
            "detalle": f"{MSG_DUPLICADO_CUARENTENA} — entrada ya en inbox.",
        }
    _log_persistente(
        f"INBOX huérfano {doc_id} (etiqueta {etiqueta}, sim={existente['similitud']}) "
        f"— similar a {existente['id']}; no descartado."
    )
    return {
        "accion": "NODO_PROVISIONAL_SIN_MADRE",
        "etiqueta": etiqueta,
        "fragmento": INBOX_HUERFANOS,
        "fragmento_origen": fragmento,
        "id": doc_id,
        "id_existente": existente["id"],
        "similitud": existente["similitud"],
        "texto_final": entrada,
        "detalle": (
            "Zona de inflexión — conservado en inbox por matices no absorbidos "
            f"por `{existente['id'][:8]}…`."
        ),
        "motivo_inbox": motivo,
    }


def _actualizar_bloque(doc_id: str, texto: str, etiqueta: str, version: int) -> None:
    coleccion = _obtener_coleccion()
    coleccion.update(
        ids=[doc_id],
        documents=[texto],
        metadatas=[_metadata_bloque(etiqueta, version=version + 1, actualizado=True)],
    )


def _actualizar_bloque_preservando_meta(doc_id: str, texto: str, meta_existente: dict) -> None:
    """Actualiza documento sin perder metadata (p. ej. zona sandbox / capa 3)."""
    coleccion = _obtener_coleccion()
    meta = dict(meta_existente or {})
    meta["version"] = int(meta.get("version") or 1) + 1
    meta["actualizado"] = datetime.now(timezone.utc).isoformat()
    coleccion.update(ids=[doc_id], documents=[texto], metadatas=[meta])


def _eliminar_bloque(doc_id: str) -> None:
    coleccion = _obtener_coleccion()
    coleccion.delete(ids=[doc_id])


def _v5_autoriza_codice(idea: dict) -> bool:
    """True si V5 o flags de triage obligan persistencia en Códice producción."""
    if idea.get("pase_vip_track_a") or idea.get("regla_cerrada_autorizada"):
        return True
    enrut = dict(idea.get("enrutamiento_v5") or {})
    if enrut.get("destino_preferente") == "codice":
        return True
    if enrut.get("tie_breaker_tactico"):
        return True
    return False


def persistir_bloque(
    idea: dict,
    *,
    evaluar_dominio: bool = True,
    on_paso: Callable[[str], None] | None = None,
) -> dict:
    """
    Persiste un bloque {'texto', 'etiqueta'} aplicando búsqueda semántica y el Juez.

    Returns:
        Resumen de la acción ejecutada.
    """
    def paso(mensaje: str) -> None:
        if on_paso is not None:
            on_paso(mensaje)

    texto_raw = idea.get("texto", "").strip()
    from monarca_pipeline import etiquetas_de_idea
    from pipeline_purga import limpiar_andamiaje_operativo

    etiquetas = etiquetas_de_idea(idea)
    etiqueta = etiquetas[0]
    es_concepto_codigo = idea.get("tipo") == "concepto_codigo"
    pasaporte = idea.get("pasaporte", "")
    capa_semantica = idea.get("capa_semantica", "")
    fragmento_pasaporte = idea.get("fragmento_pasaporte", "")

    v5_codice = _v5_autoriza_codice(idea)
    from monarca_pipeline import veto_cuarentena_c3

    c3_veto = veto_cuarentena_c3(idea)
    texto = limpiar_andamiaje_operativo(
        texto_raw,
        meta_pre_digestor=idea.get("meta_pre_digestor"),
    )
    if v5_codice and not texto.strip() and not c3_veto:
        from monarca_pipeline import purgar_contenido_codice

        texto = purgar_contenido_codice(texto_raw).strip()

    if not texto:
        return {
            "accion": "OMITIDO",
            "etiqueta": etiqueta,
            "fragmento": fragmento_por_etiqueta(etiqueta),
            "detalle": "Texto vacío — no se guardó.",
        }

    from monarca_pipeline import detectar_platica_pre_codigo, es_contenido_no_ingestible

    if idea.get("triage_estado") == "REGLA_CERRADA" or idea.get("regla_cerrada_autorizada"):
        pass
    elif c3_veto:
        paso(
            "[ARQUITECTO] Veto C3 — cuarentena destructiva → inbox "
            "(anula V5 / tie-breaker táctico)."
        )
    elif v5_codice:
        if detectar_platica_pre_codigo(texto) or es_contenido_no_ingestible(texto):
            paso(
                "[ARQUITECTO] V5 → Códice — plática absorbida por limpieza mecánica "
                "(sin desvío a sandbox)."
            )
    elif detectar_platica_pre_codigo(texto) or es_contenido_no_ingestible(texto):
        paso(
            "[ARQUITECTO] Exploración sin regla cerrada — sandbox "
            "(Bibliotecario decide duplicados; no basura silenciosa)."
        )
        from track_b_incubacion import persistir_idea_sandbox

        resultado_sb = persistir_idea_sandbox(
            texto,
            etiqueta,
            on_paso=on_paso,
            meta_pre_digestor=idea.get("meta_pre_digestor"),
        )
        resultado_sb.setdefault("etiqueta", etiqueta)
        resultado_sb.setdefault("fragmento", fragmento_por_etiqueta(etiqueta))
        return resultado_sb

    promocion = idea.get("promocion_tribunal") or {}
    if len(etiquetas) > 1 and not promocion.get("decision"):
        from detector_conflictos import evaluar_colision_holistica
        from memoria_temporal import leer_contexto_temporal

        colision_h = evaluar_colision_holistica(
            texto,
            etiquetas,
            extraccion=(idea.get("extraccion") or ""),
            meta_temporal=leer_contexto_temporal(),
            pasaporte=pasaporte,
            capa_semantica=capa_semantica,
            fragmento_sugerido=fragmento_pasaporte or fragmento_por_etiqueta(etiqueta),
        )
        if colision_h.get("conflicto"):
            return _resultado_conflicto_tribunal(
                texto,
                idea,
                etiquetas,
                colision_h,
                etiqueta=etiqueta,
                paso=paso,
            )

    fragmento_destino = _resolver_fragmento_desde_idea(idea, etiqueta, es_concepto_codigo)

    if fragmento_destino == INBOX_HUERFANOS:
        from monarca_pipeline import inbox_permite_anexar, MSG_DUPLICADO_CUARENTENA

        permitido, info = inbox_permite_anexar(texto)
        if not permitido:
            _registrar_duplicado_inbox_omitido(info, on_paso=paso)
            return {
                "accion": "OMITIDO",
                "etiqueta": etiqueta,
                "fragmento": INBOX_HUERFANOS,
                "similitud_inbox": info.get("similitud"),
                "detalle": (
                    f"{MSG_DUPLICADO_CUARENTENA} — sim inbox="
                    f"{info.get('similitud')} ≥ {info.get('umbral')}."
                ),
            }

    if evaluar_dominio and not es_concepto_codigo and not pasaporte:
        paso(f"[ARQUITECTO] Evaluando dominio · `{etiqueta}`...")
        evaluacion = evaluar_ajuste_dominio(texto, etiqueta)
        ajuste = evaluacion.get("ajuste")
        if ajuste in ("NUEVO_DOMINIO", "NUEVO_SUBTEMA"):
            paso(f"[ARQUITECTO] Expansión estructural · {ajuste}...")
            return _aplicar_expansion_automatica(evaluacion, idea)
    elif pasaporte and on_paso:
        paso(
            f"[ARQUITECTO] Pasaporte {pasaporte} · "
            f"{capa_semantica or 'pre-clasificado'} → `{fragmento_destino}`"
        )

    fragmento = fragmento_destino
    bloque_derogar = (promocion.get("bloque_codice_id") or "").strip()
    if promocion.get("decision") == "DEROGAR_A" and bloque_derogar:
        existente_tribunal = _obtener_bloque_por_id(bloque_derogar)
        if existente_tribunal:
            frag_promo = (promocion.get("fragmento") or fragmento or "").strip()
            if frag_promo:
                fragmento = frag_promo
            et_promo = (promocion.get("etiqueta") or "").strip()
            if et_promo:
                etiqueta = et_promo
            texto_promo = (promocion.get("extraccion") or "").strip()
            if texto_promo:
                texto = texto_promo
            paso(
                f"[ARQUITECTO] Tribunal · Derogar A — evolucionando "
                f"{existente_tribunal['id'][:8]}... · `{etiqueta}`"
            )
            doc_id = _guardar_nuevo(
                texto,
                etiqueta,
                fragmento_override=fragmento,
                pasaporte=pasaporte or None,
            )
            _archivar_bloque(existente_tribunal["id"], obsoleto_por=doc_id)
            hijos_obsoletos = _propagar_obsolescencia(existente_tribunal["id"], doc_id)
            detalle_extra = ""
            if hijos_obsoletos:
                detalle_extra = f" · {len(hijos_obsoletos)} dependiente(s) obsoleto(s)"
            _log_persistente(
                f"TRIBUNAL DEROGAR_A: {existente_tribunal['id']} → obsoleto; "
                f"nueva regla {doc_id} (ticket {promocion.get('archivo', '?')})"
                f"{detalle_extra}."
            )
            return {
                "accion": "EVOLUCIONAR",
                "etiqueta": etiqueta,
                "fragmento": fragmento,
                "id_anterior": existente_tribunal["id"],
                "id_nuevo": doc_id,
                "id": doc_id,
                "hijos_obsoletos": hijos_obsoletos,
                "texto_final": texto,
                "texto_obsoleto": existente_tribunal.get("texto", ""),
                "similitud": 1.0,
                "detalle": (
                    "Tribunal · Derogar A — Opción B promovida; "
                    f"regla anterior obsoleta{detalle_extra}."
                ),
                "promocion_tribunal": promocion,
            }
        paso(
            f"[ARQUITECTO] Tribunal · bloque `{bloque_derogar[:8]}...` no encontrado — "
            "Juez estándar."
        )

    paso(
        f"[ARQUITECTO] Buscando candidatos ChromaDB · "
        f"{', '.join(etiquetas)} (zona `{fragmento}`)..."
    )
    candidatos, por_rama = buscar_candidatos_codice_multi(
        texto,
        etiquetas,
        limite=3,
        fragmento_filtro=fragmento if pasaporte else None,
    )
    for rama, hits in por_rama.items():
        paso(f"[ARQUITECTO] Rama `{rama}` · {len(hits)} candidato(s).")

    paso("[ARQUITECTO] Bibliotecario Maestro · veredicto soberano...")
    decision, veredicto_maestro = _decision_desde_bibliotecario_maestro(
        texto,
        candidatos,
        etiquetas=etiquetas,
        zona_destino="codice",
        pasaporte=pasaporte,
        capa_semantica=capa_semantica,
        fragmento_sugerido=fragmento_pasaporte or fragmento,
        extraccion=idea.get("extraccion") or "",
        estado_tiempo_hint=_estado_tiempo_hint_desde_idea(idea),
    )

    existente = candidatos[0] if candidatos else None
    decision = _ajustar_decision_piramide(decision, veredicto_maestro, existente)

    if _decision_requiere_candidato(decision) and not existente:
        paso(
            f"[ARQUITECTO] Maestro → {decision} sin candidatos — "
            "GUARDAR (novedad pura)."
        )
        decision = "GUARDAR"

    if decision == "GUARDAR":
        detalle_guardar = "Bibliotecario Maestro · GUARDAR — entrada independiente."
        if veredicto_maestro and veredicto_maestro.get("relacion"):
            detalle_guardar += f" · relación={veredicto_maestro['relacion']}"
        if pasaporte:
            detalle_guardar += f" · {pasaporte}"
        return _resultado_guardar_nuevo(
            texto,
            idea,
            etiqueta=etiqueta,
            etiquetas=etiquetas,
            fragmento=fragmento,
            pasaporte=pasaporte,
            veredicto_maestro=veredicto_maestro,
            detalle=detalle_guardar,
            paso=paso,
            similitud=existente.get("similitud") if existente else None,
        )

    if decision == "CONFLICTO_TRIBUNAL" and veredicto_maestro:
        from prompts.bibliotecario_maestro import colision_desde_veredicto

        colision_m = colision_desde_veredicto(
            veredicto_maestro,
            etiqueta=etiqueta,
            candidato=existente,
            similitud=(existente or {}).get("similitud", 0.0),
        )
        return _adjuntar_veredicto_maestro(
            _resultado_conflicto_tribunal(
                texto,
                idea,
                etiquetas,
                colision_m,
                etiqueta=etiqueta,
                paso=paso,
            ),
            veredicto_maestro,
        )

    if decision == "DESCARTAR":
        motivo = _motivo_descarte(
            existente,
            existente["similitud"],
            veredicto="DESCARTAR",
        )
        return _adjuntar_veredicto_maestro(
            _enviar_provisional_sin_madre(
                texto,
                etiqueta,
                fragmento,
                existente,
                motivo,
                on_paso=on_paso,
            ),
            veredicto_maestro,
        )

    if decision == "REGRESION":
        _log_persistente(
            f"REGRESIÓN detectada — bloque nuevo rechazado vs {existente['id']} "
            f"(etiqueta {etiqueta}, sim={existente['similitud']})."
        )
        return _adjuntar_veredicto_maestro(
            {
                "accion": "REGRESION",
                "etiqueta": etiqueta,
                "fragmento": fragmento,
                "id_existente": existente["id"],
                "similitud": existente["similitud"],
                "detalle": _motivo_descarte(
                    existente, existente["similitud"], veredicto="REGRESIÓN"
                ),
                "motivo_descarte": _motivo_descarte(
                    existente, existente["similitud"], veredicto="REGRESIÓN"
                ),
            },
            veredicto_maestro,
        )

    if decision == "ANIDAR":
        paso(f"[ARQUITECTO] Anidando sub-regla bajo {existente['id'][:8]}... · `{etiqueta}`")
        estado_tiempo = _estado_tiempo_desde_fuentes(veredicto_maestro, idea)
        doc_id = _guardar_nuevo(
            texto, etiqueta, depende_de=existente["id"], estado_tiempo=estado_tiempo
        )
        texto_anidado = _formatear_bloque_anidado(texto)
        _log_persistente(
            f"Sub-regla anidada {doc_id} → depende_de {existente['id']} "
            f"(etiqueta {etiqueta}, sim={existente['similitud']})."
        )
        return _adjuntar_veredicto_maestro(
            {
                "accion": "ANIDAR",
                "etiqueta": etiqueta,
                "fragmento": fragmento,
                "id": doc_id,
                "id_padre": existente["id"],
                "texto_final": texto_anidado,
                "similitud": existente["similitud"],
                "detalle": "Sub-regla dependiente — colgada del bloque padre sin fusionar.",
            },
            veredicto_maestro,
        )

    if decision == "EVOLUCIONAR":
        paso(f"[ARQUITECTO] Evolucionando regla · archivando {existente['id'][:8]}... · `{etiqueta}`")
        estado_tiempo = _estado_tiempo_desde_fuentes(veredicto_maestro, idea)
        doc_id = _guardar_nuevo(texto, etiqueta, estado_tiempo=estado_tiempo)
        paso(
            f"[⚠️ ARQUITECTO] NODO DESTRUIDO/REEMPLAZADO: {existente['id']} -> {doc_id}"
        )
        _archivar_bloque(existente["id"], obsoleto_por=doc_id)
        hijos_obsoletos = _propagar_obsolescencia(existente["id"], doc_id)
        detalle_extra = ""
        if hijos_obsoletos:
            detalle_extra = f" · {len(hijos_obsoletos)} dependiente(s) obsoleto(s)"
        _log_persistente(
            f"EVOLUCIÓN: {existente['id']} → obsoleto; nueva regla {doc_id} "
            f"(etiqueta {etiqueta}, sim={existente['similitud']}){detalle_extra}."
        )
        return _adjuntar_veredicto_maestro(
            {
                "accion": "EVOLUCIONAR",
                "etiqueta": etiqueta,
                "fragmento": fragmento,
                "id_anterior": existente["id"],
                "id_nuevo": doc_id,
                "hijos_obsoletos": hijos_obsoletos,
                "texto_final": texto,
                "texto_obsoleto": existente.get("texto", ""),
                "similitud": existente["similitud"],
                "detalle": (
                    "Evolución tecnológica — regla anterior obsoleta; "
                    f"nueva regla operativa{detalle_extra}."
                ),
            },
            veredicto_maestro,
        )

    if decision == "REEMPLAZAR":
        paso(f"[ARQUITECTO] Reemplazando bloque existente · `{etiqueta}`...")
        _eliminar_bloque(existente["id"])
        estado_tiempo = _estado_tiempo_desde_fuentes(veredicto_maestro, idea)
        doc_id = _guardar_nuevo(texto, etiqueta, estado_tiempo=estado_tiempo)
        paso(
            f"[⚠️ ARQUITECTO] NODO DESTRUIDO/REEMPLAZADO: {existente['id']} -> {doc_id}"
        )
        _log_persistente(
            f"Se reemplazó {existente['id']} por {doc_id} "
            f"(etiqueta {etiqueta}) — nueva versión más completa."
        )
        return _adjuntar_veredicto_maestro(
            {
                "accion": "REEMPLAZAR",
                "etiqueta": etiqueta,
                "fragmento": fragmento,
                "id_anterior": existente["id"],
                "id_nuevo": doc_id,
                "texto_final": texto,
                "similitud": existente["similitud"],
                "detalle": "Bloque anterior eliminado; nueva versión persistida.",
            },
            veredicto_maestro,
        )

    # FUSIONAR
    fusionado, degradacion = merge_updates(
        existente["texto"],
        texto,
        etiqueta,
        on_paso=on_paso,
    )
    if degradacion or not fusionado.strip():
        paso(
            "[ARQUITECTO] Fusión degradada — ANIDAR como hijo "
            "(degradacion_fusion=true, sin concatenación)..."
        )
        doc_id = _guardar_nuevo(
            texto,
            etiqueta,
            depende_de=existente["id"],
            estado_tiempo=_estado_tiempo_desde_fuentes(veredicto_maestro, idea),
        )
        texto_anidado = _formatear_bloque_anidado(texto)
        _log_persistente(
            f"Fusión Escriba falló — anidado {doc_id} bajo {existente['id']} "
            f"(etiqueta {etiqueta})."
        )
        return _adjuntar_veredicto_maestro(
            {
                "accion": "ANIDAR",
                "etiqueta": etiqueta,
                "fragmento": fragmento,
                "id": doc_id,
                "id_padre": existente["id"],
                "texto_final": texto_anidado,
                "similitud": existente["similitud"],
                "degradacion_fusion": True,
                "detalle": "Fusión Escriba agotada — sub-regla anidada sin Frankenstein.",
            },
            veredicto_maestro,
        )

    version = int(existente.get("metadata", {}).get("version", 1))
    _actualizar_bloque(existente["id"], fusionado, etiqueta, version)
    _log_persistente(
        f"Se fusionó bloque nuevo con {existente['id']} por redundancia "
        f"(etiqueta {etiqueta}, sim={existente['similitud']})."
    )
    return _adjuntar_veredicto_maestro(
        {
            "accion": "FUSIONAR",
            "etiqueta": etiqueta,
            "fragmento": fragmento,
            "id": existente["id"],
            "texto_final": fusionado,
            "similitud": existente["similitud"],
            "detalle": "Bloques consolidados en versión maestra (Escriba RAG).",
        },
        veredicto_maestro,
    )


def procesar_lote(
    ideas: list[dict],
    *,
    evaluar_expansion: bool = True,
    on_progreso: Callable[[str], None] | None = None,
) -> list[dict]:
    """Procesa ideas etiquetadas: deduplicación, Juez y detección de nuevos dominios."""
    total = len(ideas)

    def avisar(mensaje: str) -> None:
        _log_terminal(mensaje.replace("[ARQUITECTO] ", ""))
        if on_progreso is not None:
            on_progreso(mensaje)

    avisar(f"[ARQUITECTO] Iniciando lote ({total} idea(s))...")
    avisar("[ARQUITECTO] Conectando ChromaDB y cargando modelo de embeddings...")
    _obtener_coleccion()
    avisar("[ARQUITECTO] ChromaDB listo — procesando secuencialmente.")

    resultados = []
    for indice, idea in enumerate(ideas, start=1):
        if idea.get("modo_brainstorm") or idea.get("zona") == ZONA_SANDBOX:
            avisar(
                f"[ARQUITECTO] Bloque {indice}/{total} · Track B — "
                "ya indexado en sandbox (omitido en producción)."
            )
            resultados.append(
                {
                    "accion": idea.get("accion_sandbox") or "SANDBOX",
                    "etiqueta": idea.get("etiqueta", "#General"),
                    "zona": ZONA_SANDBOX,
                    "detalle": idea.get("detalle_sandbox")
                    or "Living Backlog — no pasa por Juez de producción.",
                }
            )
            continue
        etiqueta = idea.get("etiqueta", "#General")
        avisar(f"[ARQUITECTO] Bloque {indice}/{total} · `{etiqueta}`...")
        try:
            with _chroma_lock:
                resultado = persistir_bloque(
                    idea,
                    evaluar_dominio=evaluar_expansion,
                    on_paso=on_progreso,
                )
            resultados.append(resultado)
            avisar(
                f"[ARQUITECTO] Bloque {indice}/{total} → "
                f"{resultado.get('accion', '?')} · {resultado.get('detalle', '')[:60]}"
            )
            if resultado.get("accion") == "CONFLICTO_TRIBUNAL":
                avisar(
                    f"[ARQUITECTO] Tribunal — deteniendo lote intra-unidad "
                    f"({indice}/{total} procesado(s))."
                )
                break
        except Exception as exc:
            _log_persistente(
                f"Error al persistir bloque ({exc}) — reformando por rescate seguro."
            )
            avisar(
                f"[ARQUITECTO] Bloque {indice}/{total} → fallo ({exc}) — reformando..."
            )
            try:
                with _chroma_lock:
                    resultado = _reformar_bloque_seguro(idea, on_paso=on_progreso)
                resultados.append(resultado)
                avisar(
                    f"[ARQUITECTO] Bloque {indice}/{total} → "
                    f"{resultado.get('accion', '?')} (rescate) · "
                    f"{resultado.get('detalle', '')[:60]}"
                )
            except Exception as exc_rescate:
                _log_persistente(f"Rescate falló ({exc_rescate}).")
                resultados.append(
                    {
                        "accion": "ERROR",
                        "etiqueta": etiqueta,
                        "detalle": str(exc_rescate),
                    }
                )
                avisar(
                    f"[ARQUITECTO] Bloque {indice}/{total} → ERROR rescate: {exc_rescate}"
                )
    avisar(f"[ARQUITECTO] Lote completado — {len(resultados)} operación(es).")
    return resultados


def exportar_grafo_codice(*, incluir_cementerio: bool = False) -> list[dict]:
    """
    Exporta bloques ChromaDB para el mapa de dependencias.
    Por defecto solo reglas activas; incluir_cementerio=True añade archivo_obsoleto.
    """
    grafo = _exportar_bloques_coleccion(_obtener_coleccion(), obsoleto_forzado=False)
    if incluir_cementerio:
        try:
            cementerio = _exportar_bloques_coleccion(
                _obtener_coleccion_obsoleta(),
                obsoleto_forzado=True,
            )
            ids_vistos = {b["id"] for b in grafo}
            for bloque in cementerio:
                if bloque["id"] not in ids_vistos:
                    grafo.append(bloque)
        except RuntimeError:
            pass
    return grafo


def contar_bloques_archivados() -> int:
    try:
        return _obtener_coleccion_obsoleta().count()
    except RuntimeError:
        return 0


def _exportar_bloques_coleccion(coleccion, *, obsoleto_forzado: bool) -> list[dict]:
    total = coleccion.count()
    if total == 0:
        return []

    datos = coleccion.get(
        limit=total,
        include=["documents", "metadatas"],
    )
    ids = datos.get("ids") or []
    documentos = datos.get("documents") or []
    metadatos = datos.get("metadatas") or []

    grafo: list[dict] = []
    for doc_id, documento, meta in zip(ids, documentos, metadatos):
        meta = meta or {}
        padre = meta.get("depende_de") or meta.get("nodo_padre")
        obsoleto = obsoleto_forzado or _es_obsoleto(meta)
        grafo.append(
            {
                "id": doc_id,
                "id_nodo": doc_id,
                "etiqueta": meta.get("etiqueta", "#General"),
                "fragmento": meta.get("fragmento") or fragmento_por_etiqueta(
                    meta.get("etiqueta", "#General")
                ),
                "texto": (documento or "").strip(),
                "depende_de": padre,
                "nodo_padre": padre,
                "obsoleto": obsoleto,
                "obsoleto_por": meta.get("obsoleto_por"),
                "version": meta.get("version", 1),
                "en_cementerio": obsoleto_forzado,
            }
        )
    return grafo


def leer_log(limit: int = 30) -> list[str]:
    if not os.path.exists(LOG_PATH):
        return []
    with open(LOG_PATH, "r", encoding="utf-8") as archivo:
        lineas = archivo.readlines()
    return [l.strip() for l in lineas[-limit:] if l.strip()]


ACCIONES_SINCRONIZABLES = frozenset(
    {
        "GUARDAR",
        "FUSIONAR",
        "REEMPLAZAR",
        "ANIDAR",
        "EVOLUCIONAR",
        "CATEGORIA_CREADA",
        "SUBTEMA_CREADO",
        "PUNTERO_GRAFO",
    }
)


def exportar_resultados_codice_desde_chroma() -> list[dict]:
    """
    Construye payloads para `sincronizar_manual_v2` desde Chroma producción.

    Omite sandbox y bloques obsoletos. Útil tras Fase 3 sin `--sync` cuando
  Chroma ya tiene los 21 (o N) bloques Track A pero `manual_v2/01-04` sigue en plantilla.
    """
    coleccion = _obtener_coleccion()
    if coleccion.count() == 0:
        return []

    datos = coleccion.get(include=["documents", "metadatas"])
    resultados: list[dict] = []
    for doc_id, documento, meta in zip(
        datos.get("ids") or [],
        datos.get("documents") or [],
        datos.get("metadatas") or [],
    ):
        meta = dict(meta or {})
        if _es_obsoleto(meta):
            continue
        if meta.get("zona") == ZONA_SANDBOX:
            continue
        texto_raw = (documento or "").strip()
        if not texto_raw:
            continue
        etiqueta = str(meta.get("etiqueta") or "#General")
        depende_de = meta.get("depende_de") or meta.get("nodo_padre")
        if depende_de:
            accion = "ANIDAR"
            texto_final = _formatear_bloque_anidado(texto_raw)
        else:
            accion = "GUARDAR"
            texto_final = texto_raw
        entrada: dict = {
            "accion": accion,
            "etiqueta": etiqueta,
            "fragmento": meta.get("fragmento") or fragmento_por_etiqueta(etiqueta),
            "texto_final": texto_final,
            "id": doc_id,
        }
        if depende_de:
            entrada["id_padre"] = str(depende_de)
        resultados.append(entrada)
    return resultados


def _formatear_bloques_para_integracion(cambios: list[dict]) -> str:
    from manual_zonas import formatear_manual_de_ideas

    partes = []
    for i, cambio in enumerate(cambios, start=1):
        accion = cambio.get("accion", "N/A")
        nota = ""
        if accion == "ANIDAR" and cambio.get("id_padre"):
            nota = f"\n> Jerarquía: sub-regla dependiente de `{cambio['id_padre'][:8]}...`"
        elif accion == "EVOLUCIONAR" and cambio.get("id_anterior"):
            nota = (
                f"\n> Evolución: reemplaza regla obsoleta `{cambio['id_anterior'][:8]}...`"
            )
        elif accion == "NODO_PROVISIONAL_SIN_MADRE" and cambio.get("id_existente"):
            nota = (
                f"\n> Huérfano provisional — madre sugerida `{cambio['id_existente'][:8]}...`"
            )
        from pipeline_purga import limpiar_andamiaje_operativo

        texto_final = limpiar_andamiaje_operativo(
            str(cambio.get("texto_final", "") or "").strip(),
            meta_pre_digestor=cambio.get("meta_pre_digestor"),
        )
        meta = dict(cambio.get("meta_pre_digestor") or {})
        if meta or texto_final:
            texto_final = formatear_manual_de_ideas(
                texto_final,
                meta_pre_digestor=meta or None,
            )
        partes.append(
            f"#### {cambio.get('etiqueta', '#General')}{nota}\n"
            f"{texto_final}"
        )
    return "\n\n".join(partes)


def _integrar_en_fragmento(archivo: str, contenido_actual: str, cambios: list[dict]) -> str:
    if archivo == INBOX_HUERFANOS:
        anexos = [
            c.get("texto_final", "").strip()
            for c in cambios
            if c.get("texto_final", "").strip()
        ]
        if not anexos:
            return contenido_actual
        default = MANUAL_ZONAS[INBOX_HUERFANOS]["default"].strip()
        if not contenido_actual.strip() or contenido_actual.strip() == default:
            base = default.replace("_Sin entradas pendientes._", "").rstrip()
            return f"{base}\n\n---\n\n" + "\n\n---\n\n".join(anexos)
        return f"{contenido_actual.rstrip()}\n\n---\n\n" + "\n\n---\n\n".join(anexos)

    if not cambios:
        return contenido_actual

    _log_persistente(f"Sync mecánico · `{archivo}` · {len(cambios)} bloque(s) — sin reescritura LLM.")
    return integrar_bloques_mecanico(archivo, contenido_actual, cambios)


def sincronizar_manual_v2(resultados: list[dict]) -> list[dict]:
    """
    Propaga bloques persistidos en ChromaDB a los fragmentos `manual_v2/`.
    Transacción atómica: prepara todos los fragmentos y escribe al final, o rollback.
    Multi-etiqueta: nodo principal (texto) + punteros en ramas secundarias.
    """
    from lexicon_dominio import aplicar_lexicon
    from monarca_pipeline import (
        expandir_sync_grafo,
        fragmento_sync_permitido,
        purificar_contenido_manual,
    )

    if any(r.get("accion") == "CONFLICTO_TRIBUNAL" for r in resultados):
        _log_terminal(
            "Sync abortado — conflicto Tribunal pendiente (transacción atómica)."
        )
        return []

    por_fragmento: dict[str, list[dict]] = defaultdict(list)
    for resultado in resultados:
        if resultado.get("zona") == ZONA_SANDBOX:
            continue
        if resultado.get("accion") not in ACCIONES_SINCRONIZABLES:
            continue

        texto_final = purificar_contenido_manual(
            aplicar_lexicon(resultado.get("texto_final", "").strip())
        )
        if not texto_final:
            continue
        base = dict(resultado)
        base["texto_final"] = texto_final
        if resultado.get("cuarentena_destructiva") is True:
            base["cuarentena_destructiva"] = True

        for nodo in expandir_sync_grafo(base):
            texto_nodo = (nodo.get("texto_final") or "").strip()
            if not texto_nodo:
                continue
            archivo = fragmento_sync_permitido(
                nodo.get("fragmento")
                or fragmento_por_etiqueta(nodo.get("etiqueta", "#General")),
                nodo,
            )
            nodo = dict(nodo)
            nodo["fragmento"] = archivo
            nodo["texto_final"] = texto_nodo
            por_fragmento[archivo].append(nodo)

    if not por_fragmento:
        _log_terminal("Sin bloques nuevos para sincronizar en manual_v2/.")
        return []

    snapshots: dict[str, str] = {}
    pending: dict[str, str] = {}
    sync_plan: list[tuple[str, list[dict]]] = []

    for archivo, cambios in por_fragmento.items():
        if archivo not in MANUAL_ZONAS:
            _log_persistente(f"Fragmento desconocido `{archivo}` — omitido.")
            continue

        if archivo == INBOX_HUERFANOS:
            from monarca_pipeline import inbox_permite_anexar, MSG_DUPLICADO_CUARENTENA

            cambios_filtrados: list[dict] = []
            for cambio in cambios:
                permitido, info = inbox_permite_anexar(cambio.get("texto_final", ""))
                if not permitido:
                    _registrar_duplicado_inbox_omitido(info)
                    continue
                cambios_filtrados.append(cambio)
            cambios = cambios_filtrados
            if not cambios:
                continue

        contenido_actual = read_zona(archivo)
        snapshots[archivo] = contenido_actual
        _log_terminal(f"Sincronizando `{archivo}` con {len(cambios)} bloque(s)...")
        contenido_nuevo = _integrar_en_fragmento(archivo, contenido_actual, cambios)
        if contenido_nuevo.strip() != contenido_actual.strip():
            pending[archivo] = contenido_nuevo
            sync_plan.append((archivo, cambios))

    if not pending:
        _log_terminal("Sync atómico — sin cambios netos en manual_v2/.")
        return []

    sync_resultados: list[dict] = []
    try:
        for archivo, contenido in pending.items():
            write_zona(archivo, contenido)
    except OSError as exc:
        _log_persistente(f"Sync atómico FALLÓ — rollback: {exc}")
        for archivo in pending:
            if archivo in snapshots:
                try:
                    write_zona(archivo, snapshots[archivo])
                except OSError:
                    pass
        return [
            {
                "archivo": "*",
                "accion": "ERROR",
                "bloques": 0,
                "detalle": f"Transacción revertida: {exc}",
            }
        ]

    for archivo, cambios in sync_plan:
        _log_persistente(
            f"Sincronizado `{archivo}` con {len(cambios)} bloque(s) desde ChromaDB."
        )
        sync_resultados.append(
            {
                "archivo": archivo,
                "accion": "SINCRONIZADO",
                "bloques": len(cambios),
                "detalle": f"Fragmento `{archivo}` actualizado (sync atómico).",
            }
        )

    _log_terminal(
        f"Sincronización manual_v2/ atómica — {len(sync_resultados)} fragmento(s)."
    )
    return sync_resultados


def re_vectorizar_fragmento(archivo: str) -> dict:
    """
    Auto-cura vectorial (post-fusión): purga vectores del fragmento y re-indexa desde .md.
    """
    from monarca_pipeline import fragmento_permitido

    archivo = fragmento_permitido(archivo, verificar_contenido=False)
    if archivo not in MANUAL_ZONAS:
        return {"archivo": archivo, "eliminados": 0, "reindexados": 0, "detalle": "Fragmento desconocido."}

    coleccion = _obtener_coleccion()
    eliminados: list[str] = []
    try:
        datos = coleccion.get(where={"fragmento": archivo}, include=["metadatas"])
        eliminados = list(datos.get("ids") or [])
    except (ValueError, RuntimeError):
        pass

    if eliminados:
        coleccion.delete(ids=eliminados)

    contenido = read_zona(archivo)
    partes = [
        p.strip()
        for p in re.split(r"\n(?=#{2,3} )", contenido)
        if p.strip() and len(p.strip()) > 35
    ]
    if len(partes) <= 1 and contenido.strip():
        partes = [p.strip() for p in contenido.split("\n\n") if len(p.strip()) > 80] or [contenido.strip()]

    reindexados = 0
    for parte in partes[:40]:
        etiqueta = "#General"
        for etq in listar_etiquetas_maestras():
            if etq.lower().lstrip("#") in parte.lower():
                etiqueta = etq
                break
        _guardar_nuevo(parte, etiqueta, fragmento_override=archivo)
        reindexados += 1

    _log_persistente(
        f"Auto-cura `{archivo}`: {len(eliminados)} vector(es) purgados, "
        f"{reindexados} re-indexado(s) desde manual."
    )
    return {
        "archivo": archivo,
        "eliminados": len(eliminados),
        "reindexados": reindexados,
        "detalle": f"Purgados {len(eliminados)} · re-indexados {reindexados}.",
    }
