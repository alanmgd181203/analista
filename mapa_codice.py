"""
Mapa Neuronal del Códice — grafo interactivo de dependencias ChromaDB.
"""

from __future__ import annotations

import html
import random
import re
import tempfile
from pathlib import Path

import streamlit as st

from arquitecto_archivo import contar_bloques_archivados, exportar_grafo_codice
from manual_zonas import MANUAL_ZONAS, _leer_indice, cargar_extensiones
from sistema_ui import (
    ICON_RAIZ,
    inyectar_malla_en_html_pyvis,
    marco_mapa_neuronal,
    sistema_leyenda_mapa_neuronal,
)


def filtrar_bloques_para_vista(
    bloques: list[dict],
    *,
    fragmento: str | None = None,
    etiqueta: str | None = None,
) -> list[dict]:
    """Filtra el grafo por rama; incluye padres e hijos conectados."""
    if not fragmento and not etiqueta:
        return bloques

    seleccionados: set[str] = set()
    for bloque in bloques:
        if fragmento and bloque.get("fragmento") != fragmento:
            continue
        if etiqueta and bloque.get("etiqueta") != etiqueta:
            continue
        seleccionados.add(bloque["id"])

    if not seleccionados:
        return bloques[:0]

    por_id = {b["id"]: b for b in bloques}
    cambiado = True
    while cambiado:
        cambiado = False
        for bloque in bloques:
            if bloque["id"] in seleccionados:
                continue
            padre = bloque.get("depende_de") or bloque.get("nodo_padre")
            if padre and padre in seleccionados:
                seleccionados.add(bloque["id"])
                cambiado = True
        for bloque in bloques:
            if bloque["id"] in seleccionados:
                padre = bloque.get("depende_de") or bloque.get("nodo_padre")
                if padre and padre in por_id and padre not in seleccionados:
                    seleccionados.add(padre)
                    cambiado = True

    return [b for b in bloques if b["id"] in seleccionados]


def _id_dominio(fragmento: str) -> str:
    return f"dom:{fragmento}"


def _etiqueta_corta(texto: str, max_len: int = 48) -> str:
    linea = texto.strip().split("\n", 1)[0].strip()
    linea = re.sub(r"^\*+\s*", "", linea)
    linea = re.sub(r"\*+$", "", linea)
    linea = linea.replace("**", "").replace("__", "").strip()
    if linea.startswith("#"):
        linea = linea.lstrip("#").strip()
    if len(linea) > max_len:
        return linea[: max_len - 1] + "…"
    return linea or "Bloque"


def _micro_label(texto: str, max_len: int = 18) -> str:
    """Etiqueta corta bajo el nodo; el bloque completo va en title."""
    limpio = texto.strip()
    if len(limpio) > max_len:
        return limpio[: max_len - 1] + "…"
    return limpio


_ETIQUETAS_GENERICAS = frozenset(
    {
        "#general",
        "#shadow_army_general",
        "#gestion_intercambios",
        "#manual_capas",
        "#logica_tecnica",
    }
)


def _etiqueta_es_generica(etiqueta: str) -> bool:
    return etiqueta.strip().lower() in _ETIQUETAS_GENERICAS


def _es_titulo_generico(titulo: str, etiqueta: str) -> bool:
    limpio = re.sub(r"[*#_]", "", titulo).strip().lower()
    if not limpio or limpio in {"bloque", "general", "sin título", "etiqueta"}:
        return True
    tag_legible = etiqueta.lstrip("#").replace("_", " ").lower()
    titulo_l = limpio.replace("_", " ")
    if titulo_l == tag_legible:
        return True
    if "shadow army" in titulo_l and len(titulo_l) <= 24:
        return True
    if tag_legible.startswith(titulo_l) or titulo_l.startswith(tag_legible.split()[0]):
        if len(titulo_l) <= 22:
            return True
    return False


def _titulo_desde_fragmento(fragmento: str) -> str | None:
    if fragmento in MANUAL_ZONAS:
        return MANUAL_ZONAS[fragmento]["titulo"]
    zona = _leer_indice().get("zonas", {}).get(fragmento, {})
    return zona.get("titulo")


def _titulo_nodo(bloque: dict) -> str:
    """Nombre específico del bloque (sub-regla), no la etiqueta padre repetida."""
    texto = bloque.get("texto", "")
    etiqueta = bloque.get("etiqueta", "#General")
    fragmento = bloque.get("fragmento", "")

    candidatos: list[str] = []
    for linea in texto.splitlines():
        s = linea.strip()
        if not s or s.startswith(">") or s in {"...", "…"}:
            continue
        if s.lower().startswith("a continuación") or s.lower().startswith("devuelve solo"):
            continue
        if s.startswith("#"):
            candidatos.append(s.lstrip("#").strip())
        elif s.startswith(("-", "*", "|")) and len(s) > 80:
            continue
        elif len(s) <= 80 and not s.endswith(":"):
            candidatos.append(s)
        if len(candidatos) >= 8:
            break

    for cand in candidatos:
        titulo = _etiqueta_corta(cand, 36)
        if not _es_titulo_generico(titulo, etiqueta):
            return titulo

    titulo_frag = _titulo_desde_fragmento(fragmento)
    if titulo_frag and not _es_titulo_generico(titulo_frag, etiqueta):
        return titulo_frag

    tag = etiqueta.lstrip("#").replace("_", " ")
    if not _etiqueta_es_generica(etiqueta):
        return _etiqueta_corta(tag, 36)

    primer_parrafo = re.sub(r"\s+", " ", texto.strip())[:60]
    if primer_parrafo and not _es_titulo_generico(primer_parrafo, etiqueta):
        return _etiqueta_corta(primer_parrafo, 36)

    return ""


def _label_visible(bloque: dict, *, es_hijo: bool, es_dominio: bool, titulo_dominio: str = "") -> str:
    if es_dominio:
        return _micro_label(titulo_dominio, max_len=16)
    titulo = _titulo_nodo(bloque)
    if not titulo or titulo.strip().lower() in {".", "...", "…", "sin_cambios"}:
        return ""
    if es_hijo:
        return _micro_label(titulo, max_len=20)
    return _micro_label(titulo, max_len=24)


def _pos_inicial(nodo_id: str, *, es_dominio: bool = False, es_hijo: bool = False) -> dict[str, int]:
    """Semilla estable: núcleos a la izquierda, ramas a la derecha (topología orgánica)."""
    rng = random.Random(hash(nodo_id) & 0xFFFFFFFF)
    if es_dominio:
        return {"x": rng.randint(-520, -140), "y": rng.randint(-340, 340)}
    if es_hijo:
        return {"x": rng.randint(100, 540), "y": rng.randint(-420, 420)}
    return {"x": rng.randint(-220, 420), "y": rng.randint(-400, 400)}


def _tooltip_bloque(etiqueta: str, texto: str, *, extra: str = "") -> str:
    cuerpo = html.escape(texto.strip()[:1200]).replace("\n", "<br>")
    prefijo = html.escape(etiqueta)
    nota = f"<br><br><i>{html.escape(extra)}</i>" if extra else ""
    return f"<b>{prefijo}</b><br><br>{cuerpo}{nota}"


_OPCIONES_GRAFO_NEURONAL = """
{
  "configure": {"enabled": false},
  "nodes": {
    "shape": "dot",
    "borderWidth": 0,
    "borderWidthSelected": 1,
    "font": {
      "size": 9,
      "face": "Segoe UI, Helvetica, Arial, sans-serif",
      "color": "#c8d6e5",
      "strokeWidth": 0,
      "align": "center"
    },
    "scaling": {
      "label": {"enabled": true, "min": 8, "max": 11}
    },
    "color": {
      "background": "#00E5FF",
      "border": "#ffffff",
      "highlight": {"background": "#ffffff", "border": "#67f0ff"},
      "hover": {"background": "#7df9ff", "border": "#ffffff"}
    },
    "shadow": {
      "enabled": true,
      "color": "rgba(0, 229, 255, 0.75)",
      "size": 22,
      "x": 0,
      "y": 0
    }
  },
  "edges": {
    "color": {
      "color": "rgba(0, 229, 255, 0.14)",
      "highlight": "rgba(255, 255, 255, 0.55)",
      "hover": "rgba(0, 229, 255, 0.45)"
    },
    "width": 0.65,
    "smooth": {"enabled": true, "type": "continuous", "roundness": 0.55},
    "arrows": {"to": {"enabled": false}},
    "shadow": false
  },
  "layout": {
    "hierarchical": {"enabled": false}
  },
  "physics": {
    "enabled": true,
    "stabilization": {"enabled": true, "iterations": 280, "fit": true},
    "forceAtlas2Based": {
      "gravitationalConstant": -95,
      "centralGravity": 0.001,
      "springLength": 210,
      "springConstant": 0.055,
      "damping": 0.52,
      "avoidOverlap": 1
    },
    "solver": "forceAtlas2Based",
    "timestep": 0.35
  },
  "interaction": {
    "hover": true,
    "tooltipDelay": 80,
    "navigationButtons": true,
    "keyboard": {"enabled": true},
    "zoomView": true,
    "dragView": true
  }
}
"""

_COLOR_NUCLEO = {
    "background": "#ffffff",
    "border": "#00E5FF",
    "highlight": {"background": "#ffffff", "border": "#67f0ff"},
    "hover": {"background": "#e8fcff", "border": "#ffffff"},
}
_COLOR_MONARCA = {
    "background": "#00E5FF",
    "border": "#ffffff",
    "highlight": {"background": "#67f0ff", "border": "#ffffff"},
    "hover": {"background": "#7df9ff", "border": "#ffffff"},
}
_COLOR_SOMBRA = {
    "background": "#0a1628",
    "border": "#3dd9ff",
    "highlight": {"background": "#122035", "border": "#67f0ff"},
    "hover": {"background": "#152842", "border": "#ffffff"},
}
_SOMBRA_NUCLEO = {
    "enabled": True,
    "color": "rgba(255, 255, 255, 0.95)",
    "size": 38,
    "x": 0,
    "y": 0,
}
_SOMBRA_MONARCA = {
    "enabled": True,
    "color": "rgba(0, 229, 255, 0.85)",
    "size": 28,
    "x": 0,
    "y": 0,
}
_SOMBRA_DOMINIO = _SOMBRA_NUCLEO
_SOMBRA_ACTIVO = _SOMBRA_MONARCA
_SOMBRA_HIJO = {
    "enabled": True,
    "color": "rgba(61, 217, 255, 0.55)",
    "size": 16,
    "x": 0,
    "y": 0,
}
_SOMBRA_OBSOLETO = {
    "enabled": True,
    "color": "rgba(80, 90, 100, 0.35)",
    "size": 6,
    "x": 0,
    "y": 0,
}
_ARISTA_MALLA = {
    "color": "rgba(0, 229, 255, 0.11)",
    "highlight": "rgba(0, 229, 255, 0.35)",
}
_ARISTA_HAZ = {
    "color": "rgba(255, 255, 255, 0.32)",
    "highlight": "rgba(255, 255, 255, 0.75)",
}
_ARISTA_DEPENDENCIA = {
    "color": "rgba(0, 229, 255, 0.42)",
    "highlight": "rgba(103, 240, 255, 0.85)",
}
_ARISTA_SUAVE = {"enabled": True, "type": "continuous", "roundness": 0.45}
_SIN_FLECHA = {"to": {"enabled": False, "scaleFactor": 0.3}}


def construir_grafo_pyvis(bloques: list[dict]):
    from pyvis.network import Network

    net = Network(
        height="680px",
        width="100%",
        directed=True,
        bgcolor="#000000",
        font_color="#a8c5d8",
    )
    net.set_options(_OPCIONES_GRAFO_NEURONAL)

    _font_mini = {"size": 9, "color": "#c8d6e5", "face": "Segoe UI", "strokeWidth": 0}

    dominios_vistos: set[str] = set()
    for bloque in bloques:
        frag = bloque.get("fragmento", "01_capas_reglas.md")
        if frag not in dominios_vistos and frag in MANUAL_ZONAS:
            dominios_vistos.add(frag)
            titulo = MANUAL_ZONAS[frag]["titulo"]
            desc = MANUAL_ZONAS[frag].get("descripcion", "")
            pos = _pos_inicial(_id_dominio(frag), es_dominio=True)
            net.add_node(
                _id_dominio(frag),
                label=_label_visible({}, es_hijo=False, es_dominio=True, titulo_dominio=titulo),
                title=_tooltip_bloque(titulo, desc, extra=f"Núcleo · {frag}"),
                size=36,
                shape="dot",
                color=_COLOR_NUCLEO,
                shadow=_SOMBRA_NUCLEO,
                font={**_font_mini, "color": "#ffffff"},
                x=pos["x"],
                y=pos["y"],
            )

    for bloque in bloques:
        nodo_id = bloque["id"]
        obsoleto = bloque.get("obsoleto", False)
        etiqueta = bloque.get("etiqueta", "#General")
        es_hijo = bool(bloque.get("depende_de") or bloque.get("nodo_padre"))

        if obsoleto or bloque.get("en_cementerio"):
            color = {"background": "#1a1f28", "border": "#3d4854"}
            shadow = _SOMBRA_OBSOLETO
            size = 8
            extra = "Sinapsis apagada · obsoleto"
        elif es_hijo:
            color = _COLOR_SOMBRA
            shadow = _SOMBRA_HIJO
            size = 12
            extra = "Sub-regla · nodo periférico"
        else:
            color = _COLOR_MONARCA
            shadow = _SOMBRA_ACTIVO
            size = 18
            extra = "Regla raíz · haz activo"

        titulo_visible = _titulo_nodo(bloque) or etiqueta.lstrip("#").replace("_", " ")
        pos = _pos_inicial(nodo_id, es_hijo=es_hijo)
        net.add_node(
            nodo_id,
            label=_label_visible(bloque, es_hijo=es_hijo, es_dominio=False),
            title=_tooltip_bloque(titulo_visible, bloque.get("texto", ""), extra=extra),
            size=size,
            shape="dot",
            color=color,
            shadow=shadow,
            font=_font_mini if es_hijo else {**_font_mini, "color": "#e2faff"},
            x=pos["x"],
            y=pos["y"],
        )

        frag = bloque.get("fragmento", "01_capas_reglas.md")
        if frag in MANUAL_ZONAS:
            ancho = 2.2 if not es_hijo and not obsoleto else 0.85
            net.add_edge(
                _id_dominio(frag),
                nodo_id,
                color=_ARISTA_HAZ if ancho > 1.5 else _ARISTA_MALLA,
                width=ancho,
                smooth=_ARISTA_SUAVE,
                arrows=_SIN_FLECHA,
                title="Sinapsis · dominio",
            )

        padre = bloque.get("depende_de") or bloque.get("nodo_padre")
        if padre and padre != nodo_id:
            net.add_edge(
                padre,
                nodo_id,
                color=_ARISTA_DEPENDENCIA,
                width=1.35,
                dashes=[6, 4],
                smooth=_ARISTA_SUAVE,
                arrows=_SIN_FLECHA,
                title="Dependencia (ANIDAR)",
            )

        obsoleto_por = bloque.get("obsoleto_por")
        if obsoleto and obsoleto_por:
            net.add_edge(
                obsoleto_por,
                nodo_id,
                color={"color": "rgba(99, 110, 114, 0.35)"},
                width=0.5,
                dashes=[2, 8],
                smooth=_ARISTA_SUAVE,
                arrows=_SIN_FLECHA,
                title="Reemplazado por evolución",
            )

    return net


def render_mapa_codice() -> None:
    """Pestaña del mapa neuronal interactivo."""
    cargar_extensiones()
    st.subheader("Mapa Neuronal del Códice")
    st.caption(
        "Topología sináptica · núcleos blancos · reglas cian · malla sobre negro · "
        "pasa el ratón para detalle completo"
    )
    sistema_leyenda_mapa_neuronal()

    incluir_cementerio = st.checkbox(
        "Incluir cementerio (`archivo_obsoleto`)",
        value=False,
        help="Muestra reglas archivadas por EVOLUCIONAR (cold storage).",
    )

    try:
        bloques_todos = exportar_grafo_codice(incluir_cementerio=incluir_cementerio)
        archivados_total = contar_bloques_archivados()
    except RuntimeError as exc:
        st.warning(f"ChromaDB no disponible: {exc}")
        return

    if not bloques_todos:
        st.info(
            "El mapa está vacío. Procesa notas en **La Licuadora** para poblar ChromaDB. "
            "Las aristas cyan aparecen cuando el Juez **ANIDA** sub-reglas."
        )
        return

    col_f1, col_f2 = st.columns(2)
    fragmentos_opciones = ["— Todos los dominios —"] + sorted(
        {b.get("fragmento", "") for b in bloques_todos if b.get("fragmento")}
    )
    etiquetas_opciones = ["— Todas las etiquetas —"] + sorted(
        {b.get("etiqueta", "#General") for b in bloques_todos},
        key=lambda e: e.lower(),
    )

    with col_f1:
        frag_sel = st.selectbox("Filtrar por dominio (.md)", fragmentos_opciones)
    with col_f2:
        etiq_sel = st.selectbox("Filtrar por etiqueta", etiquetas_opciones)

    fragmento_filtro = None if frag_sel.startswith("—") else frag_sel
    etiqueta_filtro = None if etiq_sel.startswith("—") else etiq_sel

    bloques = filtrar_bloques_para_vista(
        bloques_todos,
        fragmento=fragmento_filtro,
        etiqueta=etiqueta_filtro,
    )

    if not bloques:
        st.warning("Ningún nodo coincide con ese filtro. Prueba otra rama o etiqueta.")
        return

    if len(bloques) > 80 and not fragmento_filtro and not etiqueta_filtro:
        st.warning(
            f"Hay {len(bloques)} nodos — usa los filtros arriba para evitar lag en el navegador."
        )

    activos = sum(1 for b in bloques if not b.get("obsoleto"))
    anidados = sum(1 for b in bloques if b.get("depende_de"))
    obsoletos = sum(1 for b in bloques if b.get("obsoleto"))
    dominios = len({b.get("fragmento") for b in bloques})

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Nodos visibles", len(bloques))
    c2.metric("Activos", activos)
    c3.metric("Sub-reglas", anidados)
    c4.metric("Obsoletos", obsoletos)
    c5.metric("En cementerio", archivados_total)

    net = construir_grafo_pyvis(bloques)
    with tempfile.NamedTemporaryFile(
        suffix=".html",
        delete=False,
        mode="w",
        encoding="utf-8",
    ) as tmp:
        net.save_graph(tmp.name)
        html_path = Path(tmp.name)
    html_content = html_path.read_text(encoding="utf-8")
    html_path.unlink(missing_ok=True)
    html_content = inyectar_malla_en_html_pyvis(html_content)
    with marco_mapa_neuronal():
        st.components.v1.html(html_content, height=700, scrolling=False)

    st.markdown("**Inspeccionar nodo**")
    opciones = {
        f"{b.get('etiqueta', '#?')} · {_etiqueta_corta(b.get('texto', ''), 40)}"
        f"{' [OBSOLETO]' if b.get('obsoleto') else ''}": b
        for b in bloques
    }
    for frag, meta in MANUAL_ZONAS.items():
        if not frag.startswith("00_"):
            opciones[f"{ICON_RAIZ} {meta['titulo']} · `{frag}`"] = {
                "id": _id_dominio(frag),
                "texto": meta.get("descripcion", ""),
                "etiqueta": meta["titulo"],
                "fragmento": frag,
                "tipo": "dominio",
            }

    etiqueta_sel = st.selectbox(
        "Selecciona un nodo del grafo",
        options=list(opciones.keys()),
        label_visibility="collapsed",
    )
    nodo = opciones[etiqueta_sel]

    if nodo.get("tipo") == "dominio":
        st.markdown(f"### Dominio · `{nodo['fragmento']}`")
        st.markdown(nodo.get("texto", ""))
    else:
        cols = st.columns(2)
        cols[0].caption(f"ID: `{nodo['id'][:12]}…`")
        cols[1].caption(f"Fragmento: `{nodo.get('fragmento', '?')}`")
        if nodo.get("depende_de"):
            st.info(f"Depende de: `{nodo['depende_de']}`")
        if nodo.get("obsoleto"):
            st.warning(
                f"Bloque obsoleto"
                + (
                    f" · reemplazado por `{nodo['obsoleto_por'][:12]}…`"
                    if nodo.get("obsoleto_por")
                    else ""
                )
            )
        st.markdown(nodo.get("texto", ""))
