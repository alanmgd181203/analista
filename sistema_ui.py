"""
Tema visual «Sistema» — Panel de Sombras (Solo Leveling HUD).
"""

from __future__ import annotations

import html
import json
import re
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import streamlit as st

ICON_RAIZ = "◈"
ICON_ARCHIVO = "▹"
ICON_LEX = "[LEX]"
ICON_SUBTEMA = "◈"
ICON_MODULO = ">_"

TEMA_CSS_PATH = Path(__file__).resolve().parent / "assets" / "sistema_tema.css"


@lru_cache(maxsize=1)
def _cargar_css_sistema() -> str:
    """Lee tema estatico envuelto en <style> para Streamlit."""
    if not TEMA_CSS_PATH.is_file():
        raise FileNotFoundError(f"Tema UI no encontrado: {TEMA_CSS_PATH}")
    return TEMA_CSS_PATH.read_text(encoding="utf-8")



ENTRADA_LICUADORA_KEY = "entrada_licuadora"
ENTRADA_LICUADORA_PENDIENTE_KEY = "entrada_licuadora_pendiente"


def programar_entrada_licuadora(texto: str) -> None:
    """Programa texto para el textarea sin modificar el widget ya instanciado."""
    st.session_state[ENTRADA_LICUADORA_PENDIENTE_KEY] = texto or ""


def aplicar_entrada_licuadora_pendiente() -> None:
    """Aplica texto pendiente antes de instanciar st.text_area(key=entrada_licuadora)."""
    if ENTRADA_LICUADORA_PENDIENTE_KEY not in st.session_state:
        return
    st.session_state[ENTRADA_LICUADORA_KEY] = st.session_state.pop(ENTRADA_LICUADORA_PENDIENTE_KEY)


def aplicar_tema_sistema() -> None:
    """Inyecta CSS del Sistema (llamar tras st.set_page_config)."""
    st.markdown(_cargar_css_sistema(), unsafe_allow_html=True)


def sistema_leyenda_mapa_neuronal() -> None:
    """Leyenda visual alineada con la estética cian/blanco sobre negro."""
    st.markdown(
        """
<div class="mapa-neuronal-leyenda">
  <span><i class="mapa-leyenda-nucleo"></i> Núcleo dominio</span>
  <span><i class="mapa-leyenda-monarca"></i> Regla raíz</span>
  <span><i class="mapa-leyenda-sombra"></i> Sub-regla</span>
  <span><i class="mapa-leyenda-sinapsis"></i> Haz principal</span>
</div>
""",
        unsafe_allow_html=True,
    )


@contextmanager
def marco_mapa_neuronal():
    """Marco con glow tipo red sináptica para el iframe PyVis."""
    st.markdown('<div class="mapa-neuronal-marco">', unsafe_allow_html=True)
    try:
        yield
    finally:
        st.markdown("</div>", unsafe_allow_html=True)


_CSS_MALLA_PYVIS = """
<style>
body {
  margin: 0;
  background: #000;
  background-image:
    radial-gradient(ellipse 65% 50% at 14% 48%, rgba(0,229,255,0.14) 0%, transparent 55%),
    radial-gradient(ellipse 40% 35% at 88% 38%, rgba(255,255,255,0.05) 0%, transparent 50%);
}
body::before {
  content: "";
  position: fixed;
  inset: 0;
  pointer-events: none;
  z-index: 0;
  opacity: 0.26;
  background-image:
    radial-gradient(circle at center, rgba(0,229,255,0.16) 1px, transparent 1px),
    linear-gradient(rgba(0,229,255,0.05) 1px, transparent 1px),
    linear-gradient(90deg, rgba(0,229,255,0.05) 1px, transparent 1px);
  background-size: 48px 48px, 48px 48px, 48px 48px;
}
#mynetwork, .card { position: relative; z-index: 1; }
</style>
"""


def inyectar_malla_en_html_pyvis(html_content: str) -> str:
    """Fondo neuronal estático en el iframe del grafo (sin animación = sin coste extra)."""
    if _CSS_MALLA_PYVIS.strip() in html_content:
        return html_content
    if "<head>" in html_content:
        return html_content.replace("<head>", f"<head>{_CSS_MALLA_PYVIS}", 1)
    return _CSS_MALLA_PYVIS + html_content


def render_boton_copiar(
    texto: str,
    *,
    key: str,
    label: str = "📋 Copiar al portapapeles",
) -> None:
    """Copia al portapapeles con un clic (Streamlit 1.58 no trae st.copy_button)."""
    import streamlit.components.v1 as components

    if hasattr(st, "copy_button"):
        st.copy_button(label, texto, key=key, use_container_width=True)
        return

    uid = re.sub(r"[^a-zA-Z0-9_]", "_", key)
    payload = json.dumps(texto)
    label_html = html.escape(label)
    components.html(
        f"""
<div style="font-family: system-ui, sans-serif;">
  <button id="btn_{uid}" type="button" style="
    width: 100%; padding: 0.6rem 1rem; cursor: pointer;
    background: linear-gradient(180deg, #0d1117 0%, #151A22 100%);
    color: #00E5FF; border: 1px solid #00E5FF; border-radius: 4px;
    font-weight: 600; letter-spacing: 0.04em;
  ">{label_html}</button>
  <div id="msg_{uid}" style="color:#34d399;font-size:0.85rem;margin-top:6px;display:none;">
    ✓ Copiado al portapapeles
  </div>
</div>
<script>
(function() {{
  const btn = document.getElementById("btn_{uid}");
  const msg = document.getElementById("msg_{uid}");
  const text = {payload};
  btn.addEventListener("click", async function() {{
    try {{
      await navigator.clipboard.writeText(text);
      msg.style.display = "block";
      msg.style.color = "#34d399";
      msg.textContent = "✓ Copiado al portapapeles";
      setTimeout(function() {{ msg.style.display = "none"; }}, 2800);
    }} catch (err) {{
      msg.style.display = "block";
      msg.style.color = "#fbbf24";
      msg.textContent = "Clipboard bloqueado — usa Descargar .md o Ctrl+A abajo";
    }}
  }});
}})();
</script>
""",
        height=78,
    )


@contextmanager
def card_sala_trono():
    """Tarjeta principal — borde cian (Centro de Mando)."""
    try:
        box = st.container(border=True)
    except TypeError:
        box = st.container()
    with box:
        st.markdown('<div class="card-sala-trono-marker"></div>', unsafe_allow_html=True)
        yield


@contextmanager
def card_vista_monarca():
    """Tarjeta Vista Monarca — jerarquía secundaria con acento cian."""
    try:
        box = st.container(border=True)
    except TypeError:
        box = st.container()
    with box:
        st.markdown('<div class="card-vista-monarca-marker"></div>', unsafe_allow_html=True)
        yield


def marcar_expander_utilidad() -> None:
    """Marca expanders de cuarto de máquinas (fondo más apagado)."""
    st.markdown('<div class="expander-utilidad-marker"></div>', unsafe_allow_html=True)


def marcar_layout_fragua() -> None:
    """Activa CSS de lienzo ancho en La Fragua."""
    st.markdown('<div class="fragua-layout-full"></div>', unsafe_allow_html=True)


@contextmanager
def rail_fragua_ingesta():
    """Columna derecha — ingesta + caja negra siempre desplegadas."""
    try:
        box = st.container(border=True)
    except TypeError:
        box = st.container()
    with box:
        st.markdown('<div class="fragua-rail-marker"></div>', unsafe_allow_html=True)
        yield


@contextmanager
def marco_sistema():
    """Panel flotante con borde holográfico (La Licuadora, El Edificio, etc.)."""
    try:
        box = st.container(border=True)
    except TypeError:
        box = st.container()
    with box:
        yield


_SCRIPT_TEMPORIZADOR_VIVO = """
<script>
(function () {
  if (window.__monarcaTemporizadores) return;
  window.__monarcaTemporizadores = true;
  function fmt(seg) {
    var s = Math.max(0, Math.floor(seg));
    if (s >= 3600) {
      var h = Math.floor(s / 3600);
      var m = Math.floor((s % 3600) / 60);
      return h + "h " + m + "m";
    }
    if (s >= 60) {
      var mm = Math.floor(s / 60);
      var ss = s % 60;
      return mm + "m " + ss + "s";
    }
    return s + "s";
  }
  function tick() {
    var now = Date.now() / 1000;
    document.querySelectorAll(".temporizador-vivo").forEach(function (el) {
      var inicio = parseFloat(el.getAttribute("data-inicio") || "0");
      if (!inicio) return;
      var alerta = parseFloat(el.getAttribute("data-alerta") || "0");
      var seg = now - inicio;
      var val = el.querySelector(".temporizador-valor");
      if (val) val.textContent = fmt(seg);
      if (alerta > 0) {
        el.classList.toggle("temporizador-alerta", seg >= alerta);
      }
    });
  }
  tick();
  setInterval(tick, 1000);
})();
</script>
"""


def _html_temporizador_vivo(
    inicio_total: float | None = None,
    inicio_paso: float | None = None,
    *,
    alerta_paso_seg: float = 300,
) -> str:
    """Reloj en vivo (JS) — sigue contando durante llamadas bloqueantes."""
    partes: list[str] = []
    if inicio_total and inicio_total > 0:
        partes.append(
            f'<span class="temporizador-vivo temporizador-total" '
            f'data-inicio="{inicio_total:.3f}" data-alerta="0">'
            f'Total <strong class="temporizador-valor">—</strong></span>'
        )
    if inicio_paso and inicio_paso > 0:
        partes.append(
            f'<span class="temporizador-vivo temporizador-paso" '
            f'data-inicio="{inicio_paso:.3f}" data-alerta="{alerta_paso_seg:.0f}">'
            f'Paso <strong class="temporizador-valor">—</strong></span>'
        )
    if not partes:
        return ""
    return (
        f'<div class="temporizador-barra">{"".join(partes)}</div>'
        f"{_SCRIPT_TEMPORIZADOR_VIVO}"
    )


ETAPAS_PRE_DIGESTOR_DEFAULT: tuple[str, ...] = (
    "Normaliza",
    "Voces",
    "Segmentos",
    "S1",
    "S2",
    "S3",
    "Código",
    "Markdown",
    "Cola",
)

PIPELINE_FASE_INICIO_PCT: dict[int, float] = {1: 25.0, 2: 50.0, 3: 75.0, 4: 90.0}
PIPELINE_FASE_FIN_PCT: dict[int, float] = {1: 50.0, 2: 75.0, 3: 90.0, 4: 100.0}

_CSS_PIPELINE_OBSERVABILIDAD = """
<style>
.pipeline-xp-seg-hecho { opacity: 0.55; filter: saturate(0.75); }
.pipeline-xp-seg-vivo {
  opacity: 1;
  box-shadow: 0 0 14px rgba(0,229,255,0.45);
  border-color: rgba(0,229,255,0.95) !important;
}
.pipeline-xp-seg-pendiente { opacity: 0.28; color: #4b5563 !important; border-color: #1f2937 !important; }
.pre-digestor-etapa-pendiente { opacity: 0.22; color: #4b5563 !important; }
.pre-digestor-micro-track {
  height: 4px; margin: 4px 0 8px; background: rgba(0,229,255,0.08);
  border-radius: 2px; overflow: hidden;
}
.pre-digestor-micro-fill {
  height: 100%; background: linear-gradient(90deg, #00E5FF, #a78bfa);
  transition: width 0.15s ease-out;
}
</style>
"""


def _pipeline_pct_global(
    fase_actual: int,
    sub_pct: float,
    *,
    completado: bool = False,
) -> float:
    """Barra fraccional: 25/50/75/90 % al inicio de cada fase + subprogreso intra-fase."""
    if completado:
        return 100.0
    fase = max(1, min(4, int(fase_actual or 1)))
    lo = PIPELINE_FASE_INICIO_PCT.get(fase, 25.0)
    hi = PIPELINE_FASE_FIN_PCT.get(fase, 100.0)
    sub = max(0.0, min(100.0, float(sub_pct or 0)))
    return lo + (hi - lo) * (sub / 100.0)


def _inferir_etapa_pre_digestor(paso: str, pct: float) -> tuple[int, float]:
    """Índice de etapa aduana + micro-progreso 0–100 (resetea al cambiar módulo)."""
    etapas = ETAPAS_PRE_DIGESTOR_DEFAULT
    n = len(etapas)
    p = (paso or "").lower()
    idx = 0
    if any(k in p for k in ("encol", "cola json", "listo — pipeline", "pipeline fase 1")):
        idx = n - 1
    elif any(k in p for k in ("markdown", "ensambl", "unidad(es)")):
        idx = 7
    elif any(k in p for k in ("maletín", "maletin", "desoll", "código", "codigo")):
        idx = 6
    elif "s3" in p or "temas" in p:
        idx = 5
    elif "s2" in p or "clasificador" in p:
        idx = 4
    elif "s1" in p or "inyección" in p or "inyeccion" in p or "espacial" in p:
        idx = 3
    elif any(
        k in p
        for k in ("guillotina", "módulo", "modulo", "partición", "particion", "segment")
    ):
        idx = 2
    elif any(k in p for k in ("masticador", "voz", "voces", "turno")):
        idx = 1
    elif any(k in p for k in ("normaliz", "chars")):
        idx = 0

    banda = 100.0 / max(1, n)
    micro = ((float(pct) - idx * banda) / banda) * 100.0
    if "turno" in p:
        m_turno = re.search(r"turno\s+(\d+)\s*/\s*(\d+)", p, re.I)
        if m_turno:
            i, t = int(m_turno.group(1)), max(1, int(m_turno.group(2)))
            micro = max(micro, (i / t) * 100.0)
    m_mod = re.search(r"módulo\s+(\d+)\s*/\s*(\d+)", p, re.I) or re.search(
        r"modulo\s+(\d+)\s*/\s*(\d+)", p, re.I
    )
    if m_mod and idx <= 2:
        i, t = int(m_mod.group(1)), max(1, int(m_mod.group(2)))
        micro = max(micro, (i / t) * 100.0)
    return min(n - 1, max(0, idx)), max(0.0, min(100.0, micro))


def render_pipeline_progreso(
    fase_actual: int,
    fases: tuple[str, ...],
    *,
    sub_pct: float = 0.0,
    paso_reciente: str = "",
    completado: bool = False,
    inicio_total_ts: float | None = None,
    inicio_paso_ts: float | None = None,
) -> None:
    """Barra tipo XP + segmentos del pipeline (4 fases)."""
    total = max(1, len(fases))
    if completado:
        pct_global = 100.0
        fase_ui = total
    else:
        fase_ui = max(1, min(fase_actual, total))
        pct_global = _pipeline_pct_global(fase_ui, sub_pct, completado=False)
    xp = int(round(pct_global))
    activo = not completado and sub_pct < 99.5
    fill_class = "pipeline-xp-fill pipeline-xp-fill-activo" if activo else "pipeline-xp-fill"

    segmentos: list[str] = []
    for indice, titulo in enumerate(fases, start=1):
        if completado or indice < fase_ui:
            clase = "pipeline-xp-seg pipeline-xp-seg-ok pipeline-xp-seg-hecho"
            marca = "◈"
        elif indice == fase_ui and not completado:
            clase = "pipeline-xp-seg pipeline-xp-seg-activo pipeline-xp-seg-vivo"
            marca = "▸"
        else:
            clase = "pipeline-xp-seg pipeline-xp-seg-pendiente"
            marca = "·"
        corto = titulo.split("·", 1)[0].strip()[:28]
        segmentos.append(
            f'<div class="{clase}">{marca} {indice}/{total}<br>{_esc_html(corto)}</div>'
        )

    if completado:
        paso_txt = "Pipeline completado — revisa el reporte de auditoría."
        paso_html = _esc_html(paso_txt)
    elif paso_reciente:
        paso_txt = paso_reciente[:280]
        if paso_txt.startswith("[REINGESTA]"):
            resto = paso_txt[len("[REINGESTA]"):].strip()
            paso_html = (
                '<span class="pipeline-reingesta-tag">[REINGESTA]</span> '
                f"<strong>▸</strong> {_esc_html(resto)}"
            )
        else:
            paso_html = f"<strong>▸</strong> {_esc_html(paso_txt)}"
    else:
        paso_html = f"<strong>▸</strong> {_esc_html(fases[fase_ui - 1][:280])}"

    ticks = "".join('<div class="pipeline-xp-tick"></div>' for _ in range(total))
    fase_label = f"{fase_ui}/{total}" if not completado else f"{total}/{total}"
    reloj_html = ""
    if not completado:
        reloj_html = _html_temporizador_vivo(inicio_total_ts, inicio_paso_ts)

    st.markdown(
        f"""
{_CSS_PIPELINE_OBSERVABILIDAD}
<div class="pipeline-xp-panel">
  <div class="pipeline-xp-header">
    <div class="pipeline-xp-titulo">Pipeline en curso</div>
    <div class="pipeline-xp-counter">{xp} XP <span>· Fase {fase_label}</span></div>
  </div>
  {reloj_html}
  <div class="pipeline-xp-track-wrap">
    <div class="pipeline-xp-track">
      <div class="{fill_class}" style="width:{pct_global:.1f}%;"></div>
    </div>
    <div class="pipeline-xp-ticks">{ticks}</div>
  </div>
  <div class="pipeline-xp-segmentos">{"".join(segmentos)}</div>
  <div class="pipeline-xp-paso">{paso_html}</div>
</div>
""",
        unsafe_allow_html=True,
    )


def _clase_linea_traza(linea: str, *, activa: bool) -> str:
    if activa:
        return "pipeline-traza-linea pipeline-traza-linea-activa"
    upper = linea.upper()
    if any(x in upper for x in ("ERROR", "DETENIDO", "CONFLICTO", "TIMEOUT", "FALLO")):
        return "pipeline-traza-linea"
    if linea.startswith("[") or "OK" in upper or "COMPLET" in upper:
        return "pipeline-traza-linea pipeline-traza-linea-ok"
    return "pipeline-traza-linea"


def render_pipeline_traza_log(
    lineas: list[str],
    *,
    max_lineas: int = 18,
    titulo: str = "Traza en vivo",
) -> None:
    """Terminal compacta con los últimos pasos del pipeline."""
    recientes = [ln.strip() for ln in lineas if (ln or "").strip()][-max_lineas:]
    if not recientes:
        st.markdown(
            f"""
<div class="pipeline-traza-panel">
  <div class="pipeline-traza-titulo">{_esc_html(titulo)}</div>
  <div class="pipeline-traza-vacio">Esperando primer paso del Analista…</div>
</div>
""",
            unsafe_allow_html=True,
        )
        return

    filas: list[str] = []
    ultimo_idx = len(recientes) - 1
    for idx, linea in enumerate(recientes):
        clase = _clase_linea_traza(linea, activa=(idx == ultimo_idx))
        filas.append(f'<div class="{clase}">{_esc_html(linea[:320])}</div>')

    st.markdown(
        f"""
<div class="pipeline-traza-panel">
  <div class="pipeline-traza-titulo">{_esc_html(titulo)} · {len(recientes)} paso(s)</div>
  {"".join(filas)}
</div>
""",
        unsafe_allow_html=True,
    )


def render_pre_digestor_progreso(
    *,
    paso_actual: str,
    pct: float,
    pendiente: str = "",
    traza: list[str] | None = None,
    etapas: tuple[str, ...] | None = None,
    inicio_total_ts: float | None = None,
    inicio_paso_ts: float | None = None,
    etapa_idx: int | None = None,
    micro_pct: float | None = None,
) -> None:
    """Barra de progreso del pre-digestor (aduana mecánica — latidos reales)."""
    if etapas is None:
        etapas = ETAPAS_PRE_DIGESTOR_DEFAULT
    n = len(etapas)
    if etapa_idx is None or micro_pct is None:
        etapa_idx, micro_pct = _inferir_etapa_pre_digestor(paso_actual, pct)
    idx_activo = min(n - 1, max(0, int(etapa_idx)))
    micro = max(0.0, min(100.0, float(micro_pct)))
    pct_global = ((idx_activo + micro / 100.0) / n) * 100.0

    celdas: list[str] = []
    for i, nombre in enumerate(etapas):
        if pct_global >= 99.5 or i < idx_activo:
            clase = "pre-digestor-etapa pre-digestor-etapa-ok"
            marca = "◈"
        elif i == idx_activo:
            clase = "pre-digestor-etapa pre-digestor-etapa-activa"
            marca = "▸"
        else:
            clase = "pre-digestor-etapa pre-digestor-etapa-pendiente"
            marca = "·"
        corto = nombre[:9]
        celdas.append(f'<div class="{clase}">{marca}<br>{_esc_html(corto)}</div>')

    pend_html = ""
    if pendiente:
        pend_html = (
            f'<div class="pre-digestor-pendiente">'
            f"<strong>Falta:</strong> {_esc_html(pendiente)}</div>"
        )

    reloj_html = _html_temporizador_vivo(inicio_total_ts, inicio_paso_ts)

    st.markdown(
        f"""
{_CSS_PIPELINE_OBSERVABILIDAD}
<div class="pre-digestor-panel">
  <div class="pre-digestor-header">
    <div class="pre-digestor-titulo">Pre-digestor · aduana mecánica</div>
    <div class="pre-digestor-counter">{int(round(pct_global))}%</div>
  </div>
  {reloj_html}
  <div class="pre-digestor-track">
    <div class="pre-digestor-fill" style="width:{pct_global:.1f}%;"></div>
  </div>
  <div class="pre-digestor-micro-track">
    <div class="pre-digestor-micro-fill" style="width:{micro:.1f}%;"></div>
  </div>
  <div class="pre-digestor-etapas">{"".join(celdas)}</div>
  <div class="pre-digestor-paso"><strong>▸</strong> {_esc_html(paso_actual[:280])}</div>
  {pend_html}
</div>
""",
        unsafe_allow_html=True,
    )
    if traza:
        render_pipeline_traza_log(traza, max_lineas=10, titulo="Traza pre-digestor")


def sistema_bloque_estado(
    titulo: str,
    cuerpo: str,
    *,
    variante: str = "ok",
) -> None:
    """Alerta HUD (sin st.success verde). variante: ok | warn | error."""
    clase_extra = ""
    if variante == "warn":
        clase_extra = " sistema-estado-warn"
    elif variante == "error":
        clase_extra = " sistema-estado-error"
    st.markdown(
        f"""
<div class="sistema-estado{clase_extra}">
  <div class="sistema-estado-titulo">{html.escape(titulo)}</div>
  <div class="sistema-estado-cuerpo">{html.escape(cuerpo)}</div>
</div>
""",
        unsafe_allow_html=True,
    )


def sistema_modulo_activo(archivo: str, titulo: str) -> None:
    """Línea de módulo en sidebar — sin palomitas."""
    st.markdown(
        f"""
<div class="sistema-modulo">
  <span class="sistema-modulo-activo">{ICON_MODULO} [ACTIVO]</span>
  <code>{html.escape(archivo)}</code> — {html.escape(titulo)}
</div>
""",
        unsafe_allow_html=True,
    )


_VEREDICTO_CHIP = {
    "ANIDAR": "",
    "EVOLUCIONAR": "",
    "GUARDAR": "",
    "FUSIONAR": "warn",
    "DESCARTAR": "warn",
    "NODO_PROVISIONAL_SIN_MADRE": "warn",
    "REEMPLAZAR": "warn",
    "OMITIDO": "warn",
    "REGRESION": "error",
    "ERROR": "error",
    "SUBTEMA_CREADO": "",
    "CATEGORIA_CREADA": "",
}


def _esc_html(texto: str) -> str:
    return html.escape(str(texto or ""))


def render_resumen_juez(resultados: list[dict]) -> None:
    """Mini-resumen HUD de veredictos del Bibliotecario (ChromaDB)."""
    if not resultados:
        return

    from collections import Counter

    conteo = Counter(r.get("accion", "?") for r in resultados)
    orden = (
        "EVOLUCIONAR",
        "ANIDAR",
        "REGRESION",
        "NODO_PROVISIONAL_SIN_MADRE",
        "GUARDAR",
        "FUSIONAR",
        "DESCARTAR",
        "REEMPLAZAR",
        "OMITIDO",
        "ERROR",
    )
    chips: list[str] = []
    vistos: set[str] = set()
    for accion in orden:
        if accion in conteo:
            vistos.add(accion)
            clase = _VEREDICTO_CHIP.get(accion, "")
            suf = f" juez-chip-{clase}" if clase else ""
            chips.append(f'<span class="juez-chip{suf}">{accion}: {conteo[accion]}</span>')
    for accion, n in sorted(conteo.items()):
        if accion not in vistos:
            clase = _VEREDICTO_CHIP.get(accion, "warn")
            suf = f" juez-chip-{clase}" if clase else ""
            chips.append(f'<span class="juez-chip{suf}">{accion}: {n}</span>')

    filas: list[str] = []
    for res in resultados:
        accion = res.get("accion", "?")
        etiqueta = res.get("etiqueta", "")
        motivo = res.get("motivo_inbox") or res.get("motivo_descarte") or res.get("detalle", "")
        sim = res.get("similitud")
        extra = f" · sim={sim:.2f}" if isinstance(sim, (int, float)) else ""
        clase_acc = _VEREDICTO_CHIP.get(accion, "")
        suf_acc = f" juez-accion-{clase_acc}" if clase_acc else ""
        filas.append(
            f'<div class="juez-fila">'
            f'<span class="juez-accion{suf_acc}">{_esc_html(accion)}</span>'
            f'<span class="juez-detalle">'
            f'<code>{_esc_html(etiqueta)}</code>{_esc_html(extra)} — {_esc_html(motivo)}'
            f"</span></div>"
        )

    st.markdown(
        f"""
<div class="juez-panel">
  <div class="juez-panel-titulo">Veredictos del Juez · Bibliotecario</div>
  <div class="juez-chips">{"".join(chips)}</div>
  <div class="juez-lista">{"".join(filas)}</div>
</div>
""",
        unsafe_allow_html=True,
    )


def render_encabezado_sistema() -> None:
    """Título HUD con efecto typewriter."""
    st.markdown(
        """
<div class="sistema-header">
  <div>
    <span class="sistema-typewriter">PANEL DE SOMBRAS</span><span class="sistema-cursor">▌</span>
  </div>
  <div class="sistema-subtitulo">
    <span>SHADOW ARMY</span> · LA FRAGUA (procesar) · EL EDIFICIO (manual) · MAPA · CHAT
  </div>
</div>
""",
        unsafe_allow_html=True,
    )
