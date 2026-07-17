"""
Fragmentos zonificados del manual (`manual_v2/`) y mapeo etiqueta → archivo.
"""

from __future__ import annotations

import json
import os
import re

ARCHIVO_MANUAL_LEGACY = "manual_maestro.md"
MANUAL_V2_DIR = "manual_v2"
INDICE_MAESTRO_PATH = os.path.join("data", "indice_maestro.json")

INBOX_HUERFANOS = "00_inbox_huerfanos.md"


def _extraer_idea_central(meta_pre_digestor: dict | None) -> str:
    """Resumen destilado para Ideas Centrales del Manual."""
    meta = dict(meta_pre_digestor or {})
    radio = dict(meta.get("radiografia_ia") or {})
    for clave in ("explicacion_util", "pregunta_cierre"):
        txt = str(radio.get(clave) or "").strip()
        if txt:
            return txt
    voces = dict(meta.get("voces") or {})
    ia = str(voces.get("texto_ia") or "").strip()
    if ia:
        return ia[:2000]
    arq = str(voces.get("texto_arquitecto") or "").strip()
    if arq:
        return arq[:800]
    return ""


def _truncar_campo_yaml(texto: str, max_len: int) -> str:
    t = (texto or "").strip()
    if len(t) <= max_len:
        return t
    return t[: max_len - 1].rstrip() + "…"


def _construir_contexto_intercambio(
    meta_pre_digestor: dict | None,
    *,
    texto_fallback: str = "",
) -> str:
    """Solo Monarca limpio + explicación IA + pregunta IA (sin crudo masivo)."""
    _ = texto_fallback  # obsoleto — no volcar unidad cruda al <details>
    meta = dict(meta_pre_digestor or {})
    voces = dict(meta.get("voces") or {})
    radio = dict(meta.get("radiografia_ia") or {})
    partes: list[str] = []
    monarca = str(voces.get("texto_arquitecto") or "").strip()
    if monarca:
        partes.append(f"**Monarca:**\n{_truncar_campo_yaml(monarca, 500)}")
    ia_exp = str(radio.get("explicacion_util") or "").strip()
    if not ia_exp:
        ia_exp = _truncar_campo_yaml(str(voces.get("texto_ia") or ""), 600)
    elif ia_exp:
        ia_exp = _truncar_campo_yaml(ia_exp, 600)
    if ia_exp:
        partes.append(f"**IA (explicación):**\n{ia_exp}")
    ia_preg = str(radio.get("pregunta_cierre") or "").strip()
    if ia_preg:
        partes.append(f"**IA (pregunta):**\n{ia_preg}")
    if partes:
        return "\n\n".join(partes)
    return ""


_CAMPOS_FRONTMATTER_MANUAL = (
    "origen",
    "pre_etiqueta",
    "intencion_dominante",
    "checkpoint_shard",
    "modulo_guillotina_idx",
)


def _meta_a_yaml_frontmatter(meta_pre_digestor: dict | None) -> str:
    """YAML mínimo para manual (sin telemetría S1-S4 ni perfil_intencion completo)."""
    if not meta_pre_digestor:
        return ""
    export: dict = {}
    for clave in _CAMPOS_FRONTMATTER_MANUAL:
        valor = meta_pre_digestor.get(clave)
        if valor is not None and str(valor).strip():
            export[clave] = valor
    if not export:
        return ""
    try:
        import yaml

        cuerpo = yaml.safe_dump(
            export,
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
        ).strip()
    except Exception:
        cuerpo = json.dumps(export, ensure_ascii=False, indent=2)
    return f"---\n{cuerpo}\n---"


def formatear_manual_de_ideas(
    cuerpo_destilado: str,
    *,
    texto_crudo: str = "",
    meta_pre_digestor: dict | None = None,
    frontmatter_yaml: str = "",
    incluir_frontmatter: bool | None = None,
) -> str:
    """
    Formato universal Track A / B:
    YAML opcional · Ideas Centrales (cuerpo RAG Escriba o legacy) · Contexto colapsado.
    """
    import os

    from pipeline_purga import (
        desenvolver_blockquote_compostera,
        extirpar_frontmatter_pipeline_volcado,
    )
    from prompts.escriba_ensamblador import es_cuerpo_rag_escriba

    cuerpo = desenvolver_blockquote_compostera(
        extirpar_frontmatter_pipeline_volcado((cuerpo_destilado or "").strip())
    )
    if incluir_frontmatter is None:
        incluir_frontmatter = os.environ.get("MONARCA_MANUAL_FRONTMATTER", "").strip() in (
            "1",
            "true",
            "yes",
        )
    idea_legacy = cuerpo or _extraer_idea_central(meta_pre_digestor)
    contexto = _construir_contexto_intercambio(meta_pre_digestor)
    partes: list[str] = []
    fm = ""
    if incluir_frontmatter:
        fm = (frontmatter_yaml or "").strip() or _meta_a_yaml_frontmatter(meta_pre_digestor)
    if fm:
        if not fm.startswith("---"):
            fm = f"---\n{fm}\n---"
        partes.append(fm)
    if es_cuerpo_rag_escriba(cuerpo):
        partes.append(cuerpo)
    else:
        partes.append("## 💡 Ideas Centrales (Manual)")
        partes.append("")
        partes.append(idea_legacy.strip() or "_Sin extracto semántico._")
    partes.append("")
    partes.append("## 📂 Contexto del Intercambio")
    partes.append("")
    partes.append(
        "<details><summary>Intervención Monarca + contexto IA (colapsado)</summary>"
    )
    partes.append("")
    partes.append(contexto or "_Sin contexto de intercambio._")
    partes.append("")
    partes.append("</details>")
    return "\n".join(partes).strip()


MANUAL_ZONAS = {
    INBOX_HUERFANOS: {
        "titulo": "Inbox · Huérfanos sin madre",
        "descripcion": (
            "Zona de inflexión: ideas con similitud alta al manual que conservan "
            "matices, umbrales o variables no absorbidos por el nodo padre."
        ),
        "default": (
            "# Inbox · Huérfanos sin madre provisional\n\n"
            "> Buffer de ideas en espera. Revisa periódicamente: "
            "¿fusionar, descartar o crear nueva estructura?\n\n"
            "_Sin entradas pendientes._"
        ),
    },
    "01_capas_reglas.md": {
        "titulo": "Capas y Reglas",
        "descripcion": (
            "Constitución de capas: Cimientos (CAPA 2 lógica madura), obsoletas (CAPA 1), "
            "visión (CAPA 3). Clasificación de reglas generales del sistema."
        ),
        "default": (
            "# CAPA 1: Ideas Descartadas\n\n"
            "# CAPA 2: Lógica Madura\n\n"
            "# CAPA 3: Visión a Futuro"
        ),
    },
    "02_perfiles_bots.md": {
        "titulo": "Perfiles de Bots",
        "descripcion": (
            "Perfiles de operación, Tusk, Tank, Igris, Beru, Greed, Capitanes "
            "y comportamiento estratégico de cada bot."
        ),
        "default": (
            "# Perfiles de Operación\n\n"
            "## Bots Activos\n\n"
            "### [Nombre del Bot]\n"
            "- (Reglas y parámetros del bot)"
        ),
    },
    "03_gestion_intercambios.md": {
        "titulo": "Gestión de Intercambios",
        "descripcion": (
            "Exchanges, APIs, slippage, spread, funding rate, arbitraje, "
            "watchlist, notificaciones, liquidez y ejecución de órdenes."
        ),
        "default": (
            "# Gestión de Intercambios\n\n"
            "## Conexiones y APIs\n\n"
            "## Métricas de Mercado\n\n"
            "## Notificaciones y Alertas"
        ),
    },
    "04_logica_tecnica.md": {
        "titulo": "Lógica Técnica",
        "descripcion": (
            "Protocolos operativos destilados de código: objetivo, dependencias, "
            "impacto operativo y protocolo de gestión."
        ),
        "default": (
            "# Lógica Técnica\n\n"
            "> Criterios de ingeniería extraídos de bloques de código.\n\n"
            "## Protocolos\n"
        ),
    },
}

ETIQUETA_A_FRAGMENTO = {
    "#Estrategia_Trading": "01_capas_reglas.md",
    "#Arbitraje_Mercado": "03_gestion_intercambios.md",
    "#Gestion_Riesgo": "01_capas_reglas.md",
    "#Gestion_Intercambios": "03_gestion_intercambios.md",
    "#Infraestructura_API": "03_gestion_intercambios.md",
    "#Notificaciones_Alertas": "03_gestion_intercambios.md",
    "#Perfiles_Bots": "02_perfiles_bots.md",
    "#Arquitectura_Render": "01_capas_reglas.md",
    "#Manual_Capas": "01_capas_reglas.md",
    "#Shadow_Army_General": "01_capas_reglas.md",
    "#Logica_Tecnica": "04_logica_tecnica.md",
    "#General": "01_capas_reglas.md",
}

FRAGMENTO_DEFAULT = "01_capas_reglas.md"

SANDBOX_SUBDIR = "sandbox"

ETIQUETAS_BASE = list(ETIQUETA_A_FRAGMENTO.keys())


def _leer_indice() -> dict:
    if not os.path.exists(INDICE_MAESTRO_PATH):
        return {"zonas": {}, "etiquetas": {}}
    with open(INDICE_MAESTRO_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _guardar_indice(indice: dict) -> None:
    os.makedirs(os.path.dirname(INDICE_MAESTRO_PATH), exist_ok=True)
    with open(INDICE_MAESTRO_PATH, "w", encoding="utf-8") as f:
        json.dump(indice, f, ensure_ascii=False, indent=2)


def cargar_extensiones() -> None:
    """Fusiona zonas y etiquetas dinámicas desde el índice maestro."""
    indice = _leer_indice()
    for archivo, meta in indice.get("zonas", {}).items():
        MANUAL_ZONAS[archivo] = meta
    for etiqueta, archivo in indice.get("etiquetas", {}).items():
        ETIQUETA_A_FRAGMENTO[etiqueta] = archivo


PAT_ETIQUETA_EN_MANUAL = re.compile(r"(?<!\w)(#[A-Za-z][\w]{2,})")


def escanear_etiquetas_desde_manual() -> set[str]:
    """Etiquetas presentes hoy en manual_v2/ (cabeceros y anclas #Tag)."""
    encontradas: set[str] = set()
    if not os.path.isdir(MANUAL_V2_DIR):
        return encontradas
    for dirpath, _, filenames in os.walk(MANUAL_V2_DIR):
        for nombre in filenames:
            if not nombre.endswith(".md"):
                continue
            ruta = os.path.join(dirpath, nombre)
            try:
                with open(ruta, encoding="utf-8") as f:
                    contenido = f.read()
            except OSError:
                continue
            for coincidencia in PAT_ETIQUETA_EN_MANUAL.finditer(contenido):
                tag = coincidencia.group(1)
                if tag.lower() not in ("#general",):
                    encontradas.add(tag)
    return encontradas


def formatear_taxonomia_viva() -> str:
    """Árbol fragmento → etiquetas para prompts del etiquetador."""
    cargar_extensiones()
    escaneadas = escanear_etiquetas_desde_manual()
    por_fragmento: dict[str, list[str]] = {}
    todas = set(ETIQUETAS_BASE) | set(ETIQUETA_A_FRAGMENTO.keys()) | escaneadas
    for et in sorted(todas):
        frag = ETIQUETA_A_FRAGMENTO.get(et, FRAGMENTO_DEFAULT)
        por_fragmento.setdefault(frag, []).append(et)
    lineas = [
        "TAXONOMÍA VIVA (manual_v2/ + índice maestro — escaneada al iniciar corrida):",
        "",
    ]
    for archivo in sorted(por_fragmento.keys(), key=lambda a: (a.startswith("00_"), a)):
        meta = MANUAL_ZONAS.get(archivo, {})
        titulo = meta.get("titulo", archivo)
        tags = ", ".join(sorted(por_fragmento[archivo]))
        lineas.append(f"- `{archivo}` · {titulo}: {tags}")
    extras = sorted(escaneadas - set(ETIQUETA_A_FRAGMENTO.keys()) - set(ETIQUETAS_BASE))
    if extras:
        lineas.append("")
        lineas.append(f"Etiquetas en archivos sin mapeo fijo: {', '.join(extras)}")
    return "\n".join(lineas)


def listar_etiquetas_maestras() -> list[str]:
    cargar_extensiones()
    vistas = set(ETIQUETAS_BASE)
    vistas.update(ETIQUETA_A_FRAGMENTO.keys())
    vistas.update(escanear_etiquetas_desde_manual())
    base_orden = [e for e in ETIQUETAS_BASE if e in vistas]
    extras = sorted(e for e in vistas if e not in ETIQUETAS_BASE)
    return base_orden + extras


def listar_fragmentos_para_clasificacion() -> str:
    """Catálogo de fragmentos .md para Categoría sugerida del Traductor."""
    from lexicon_dominio import ARCHIVOS_SISTEMA
    from monarca_pipeline import FRAGMENTOS_BLOQUEADOS, PATRON_CONTAMINACION

    cargar_extensiones()
    raices: list[str] = []
    anidadas: list[str] = []
    for archivo, meta in sorted(MANUAL_ZONAS.items()):
        if archivo in ARCHIVOS_SISTEMA or archivo.startswith("00_"):
            continue
        if archivo in FRAGMENTOS_BLOQUEADOS:
            continue
        try:
            preview = read_zona(archivo)[:400]
            if PATRON_CONTAMINACION.search(preview):
                continue
        except OSError:
            continue
        linea = (
            f"- `{archivo}` — **{meta['titulo']}**: "
            f"{meta['descripcion'][:120]}"
        )
        if "/" in archivo.replace("\\", "/"):
            anidadas.append(linea)
        else:
            raices.append(linea)
    return "\n".join(raices + anidadas)


def _slug_archivo(nombre: str) -> str:
    limpio = re.sub(r"[^\w\s-]", "", nombre.lower())
    limpio = re.sub(r"[\s_]+", "_", limpio).strip("_")
    return limpio or "nueva_categoria"


def _siguiente_prefijo_archivo() -> str:
    cargar_extensiones()
    numeros = []
    for archivo in MANUAL_ZONAS:
        base = os.path.basename(archivo.replace("\\", "/"))
        match = re.match(r"^(\d+)_", base)
        if match:
            numeros.append(int(match.group(1)))
    siguiente = max(numeros, default=3) + 1
    return f"{siguiente:02d}"


def registrar_nueva_zona(
    titulo: str,
    descripcion: str,
    etiqueta: str,
    *,
    archivo: str | None = None,
    contenido_inicial: str | None = None,
    fragmento_padre: str | None = None,
    nivel: str = "raiz",
) -> dict:
    """
    Crea fragmento en manual_v2/ (raíz o subtema en subcarpeta) e índice maestro.
    """
    cargar_extensiones()

    if not etiqueta.startswith("#"):
        etiqueta = f"#{etiqueta}"

    if archivo is None:
        slug = _slug_archivo(titulo)
        if nivel == "subtema" and fragmento_padre:
            carpeta = _slug_carpeta(fragmento_padre)
            archivo = f"{carpeta}/{slug}.md"
        else:
            prefijo = _siguiente_prefijo_archivo()
            archivo = f"{prefijo}_{slug}.md"

    archivo = archivo.replace("\\", "/")
    if not archivo.endswith(".md"):
        archivo = f"{archivo}.md"

    if archivo in MANUAL_ZONAS:
        raise ValueError(f"El archivo `{archivo}` ya existe en el manual.")

    default = contenido_inicial or f"# {titulo}\n\n{descripcion.strip()}\n"
    meta = {
        "titulo": titulo,
        "descripcion": descripcion.strip(),
        "default": default,
        "origen": "expansion_arquitecto",
        "nivel": nivel,
    }
    if fragmento_padre:
        meta["padre"] = fragmento_padre

    ensure_manual_v2_structure()
    write_zona(archivo, default)

    indice = _leer_indice()
    indice.setdefault("zonas", {})[archivo] = meta
    indice.setdefault("etiquetas", {})[etiqueta] = archivo
    _guardar_indice(indice)

    MANUAL_ZONAS[archivo] = meta
    ETIQUETA_A_FRAGMENTO[etiqueta] = archivo

    return {
        "archivo": archivo,
        "titulo": titulo,
        "etiqueta": etiqueta,
        "descripcion": descripcion,
        "nivel": nivel,
        "padre": fragmento_padre,
    }


def fragmento_por_etiqueta(etiqueta: str) -> str:
    cargar_extensiones()
    return ETIQUETA_A_FRAGMENTO.get(etiqueta, FRAGMENTO_DEFAULT)


def slug_etiqueta(etiqueta: str) -> str:
    return etiqueta.lstrip("#").lower().replace(" ", "_")


def archivo_sandbox_por_etiqueta(etiqueta: str) -> str:
    """
    Árbol en la Sombra — ruta relativa bajo manual_v2/ que espeja la rama del Códice.
    Ej: #Gestion_Riesgo → sandbox/gestion_riesgo.md
    """
    slug = slug_etiqueta(etiqueta)
    if slug in ("general", ""):
        return f"{SANDBOX_SUBDIR}/incubacion.md"
    return f"{SANDBOX_SUBDIR}/{slug}.md"


def fragmento_codice_espejo(etiqueta: str) -> str:
    """Fragmento activo del Códice que esta rama de sombra refleja (para injertos futuros)."""
    return fragmento_por_etiqueta(etiqueta)


def ensure_sandbox_estructura() -> None:
    """Crea manual_v2/sandbox/*.md — banco de semillas por etiqueta taxonómica."""
    ensure_manual_v2_structure()
    base = os.path.join(MANUAL_V2_DIR, SANDBOX_SUBDIR)
    os.makedirs(base, exist_ok=True)
    cargar_extensiones()
    for etiqueta in listar_etiquetas_maestras():
        ruta_rel = archivo_sandbox_por_etiqueta(etiqueta)
        ruta_abs = os.path.join(MANUAL_V2_DIR, ruta_rel.replace("/", os.sep))
        if os.path.exists(ruta_abs):
            continue
        codice = fragmento_codice_espejo(etiqueta)
        meta_codice = MANUAL_ZONAS.get(codice, {})
        titulo = meta_codice.get("titulo", codice)
        default = (
            f"# Banco de Semillas · {etiqueta}\n\n"
            f"> Árbol en la Sombra — espejo de `{codice}` ({titulo}).\n"
            f"> Track B · semillas invernando hasta injerto futuro.\n\n"
        )
        os.makedirs(os.path.dirname(ruta_abs), exist_ok=True)
        with open(ruta_abs, "w", encoding="utf-8") as f:
            f.write(default)


cargar_extensiones()


def ensure_manual_v2_structure() -> None:
    from lexicon_dominio import ensure_lexicon_files, lexicon_activo

    os.makedirs(MANUAL_V2_DIR, exist_ok=True)
    if lexicon_activo():
        ensure_lexicon_files()
    for archivo, meta in MANUAL_ZONAS.items():
        ruta = os.path.join(MANUAL_V2_DIR, archivo.replace("/", os.sep))
        if not os.path.exists(ruta):
            os.makedirs(os.path.dirname(ruta), exist_ok=True)
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(meta["default"])
    _migrar_manual_legacy_si_aplica()


def _migrar_manual_legacy_si_aplica() -> None:
    if not os.path.exists(ARCHIVO_MANUAL_LEGACY):
        return
    destino = os.path.join(MANUAL_V2_DIR, "01_capas_reglas.md")
    with open(ARCHIVO_MANUAL_LEGACY, "r", encoding="utf-8") as f:
        legacy = f.read().strip()
    if not legacy:
        return
    with open(destino, "r", encoding="utf-8") as f:
        actual = f.read().strip()
    if actual == MANUAL_ZONAS["01_capas_reglas.md"]["default"]:
        with open(destino, "w", encoding="utf-8") as f:
            f.write(legacy)


def read_zona(archivo: str) -> str:
    ensure_manual_v2_structure()
    ruta = os.path.join(MANUAL_V2_DIR, archivo.replace("/", os.sep))
    with open(ruta, "r", encoding="utf-8") as f:
        contenido = f.read()
    if not contenido.strip():
        contenido = MANUAL_ZONAS[archivo]["default"]
        write_zona(archivo, contenido)
    return contenido


def _slug_carpeta(archivo: str) -> str:
    return os.path.splitext(os.path.basename(archivo.replace("\\", "/")))[0]


def _normalizar_header_etiqueta(etiqueta: str) -> str:
    e = (etiqueta or "#General").strip()
    if not e.startswith("#"):
        e = f"#{e}"
    return f"#### {e}"


def _texto_ya_integrado(contenido: str, texto: str) -> bool:
    if not texto.strip():
        return True
    norm = re.sub(r"\s+", " ", texto.strip().lower())
    cuerpo = re.sub(r"\s+", " ", contenido.lower())
    if norm in cuerpo:
        return True
    if len(norm) > 100 and norm[:100] in cuerpo:
        return True
    if len(norm) > 60 and norm[:60] in cuerpo:
        return True
    if "contador_fills" in norm and "contador_fills" in cuerpo:
        if "3600" in norm or "reporte de la hora" in norm or "reporte horario" in norm:
            # El rastreador también menciona CONTADOR_FILLS; no confundir con reporte horario.
            if any(
                k in cuerpo
                for k in ("3600", "reporte de la hora", "reporte horario consolidado")
            ):
                return True
    from monarca_pipeline import es_jerarquia_notificaciones_telegram

    if es_jerarquia_notificaciones_telegram(texto) and es_jerarquia_notificaciones_telegram(
        contenido
    ):
        return True
    return False


def _normalizar_texto_integracion(texto: str, etiqueta: str) -> str:
    """Quita header #### redundante si el bloque ya trae etiqueta."""
    header = _normalizar_header_etiqueta(etiqueta)
    t = texto.strip()
    if t.lower().startswith(header.lower()):
        return t[len(header) :].strip()
    return t


def _fin_bloque_etiqueta(contenido: str, inicio_cuerpo: int) -> int:
    resto = contenido[inicio_cuerpo:]
    match = re.search(r"(?m)^(?:#### |## )", resto)
    if match and match.start() > 0:
        return inicio_cuerpo + match.start()
    return len(contenido)


def _ancla_seccion_por_etiqueta(contenido: str, archivo: str, etiqueta: str) -> int | None:
    e = etiqueta.lstrip("#").lower()
    if archivo == "03_gestion_intercambios.md" and "notificaciones" in e:
        match = re.search(r"(?m)^## Notificaciones y Alertas\s*$", contenido, re.I)
        if match:
            return match.end()
    return None


def _retirar_texto_obsoleto(contenido: str, texto_obsoleto: str) -> str:
    """Quita del manual el bloque sustituido por EVOLUCIONAR/REEMPLAZAR."""
    t = (texto_obsoleto or "").strip()
    if not t or not contenido.strip():
        return contenido
    if t in contenido:
        out = contenido.replace(t, "", 1)
        return re.sub(r"\n{3,}", "\n\n", out.strip())
    needle = t[:100] if len(t) > 100 else t
    idx = contenido.find(needle)
    if idx < 0:
        return contenido
    start = contenido.rfind("\n\n", 0, idx)
    start = 0 if start < 0 else start
    end = contenido.find("\n\n#### ", idx)
    if end < 0:
        end = contenido.find("\n\n## ", idx)
    if end < 0:
        end = len(contenido)
    out = (contenido[:start] + contenido[end:]).strip()
    return re.sub(r"\n{3,}", "\n\n", out)


def _anexar_bajo_etiqueta(contenido: str, etiqueta: str, texto_nuevo: str, archivo: str) -> str:
    """Inyección determinista: anexa bajo #### #Etiqueta sin reescribir el archivo."""
    header = _normalizar_header_etiqueta(etiqueta)
    texto_nuevo = _normalizar_texto_integracion(texto_nuevo, etiqueta)
    if not texto_nuevo or _texto_ya_integrado(contenido, texto_nuevo):
        return contenido

    match = re.search(re.escape(header) + r"\s*\n", contenido, re.I | re.M)
    if match:
        fin = _fin_bloque_etiqueta(contenido, match.end())
        return (
            contenido[:fin].rstrip()
            + "\n\n"
            + texto_nuevo
            + ("\n" + contenido[fin:].lstrip() if fin < len(contenido) else "")
        ).strip()

    ancla = _ancla_seccion_por_etiqueta(contenido, archivo, etiqueta)
    if ancla is not None:
        return (
            contenido[:ancla].rstrip()
            + f"\n\n{header}\n{texto_nuevo}\n"
            + contenido[ancla:].lstrip()
        ).strip()

    return f"{contenido.rstrip()}\n\n{header}\n{texto_nuevo}".strip()


def _extirpar_meta_fusion_sync(contenido: str) -> str:
    """Quita artefactos de sync LLM (FUSIÓN DE FRAGMENTO, eco de reporte, etc.)."""
    t = contenido
    for patron in (
        r"(?ms)^\*\*FUSI[ÓO]N DE FRAGMENTO\*\*\s*\n+.*?(?=^#### |\Z)",
        r"(?m)^\*\*Fusionado con reporte aprobado\*\*\s*\n(?:.*\n)*?(?=^#### |\Z)",
        r"(?m)^Fragmento actualizado \(`[^`]+\`\):\s*\n+",
    ):
        t = re.sub(patron, "", t, flags=re.I)
    return t.strip()


def _normalizar_prefijo_esqueleto(contenido: str, archivo: str) -> str:
    """
    Si hay bloques #### #Etiqueta, descarta basura entre el esqueleto y el primer ####.
    Corrige duplicados de ## secciones y preámbulos de sync sin editar el manual a mano.
    """
    meta = MANUAL_ZONAS.get(archivo) if archivo else None
    if not meta:
        return contenido
    match = re.search(r"(?m)^#### #\S+", contenido)
    if not match:
        return contenido
    cuerpo = contenido[match.start() :].strip()
    return f"{meta['default'].strip()}\n\n{cuerpo}".strip()


def contenido_ya_absorbido(contenido: str, texto: str) -> bool:
    """API pública: el fragmento ya está integrado en el manual (sync idempotente)."""
    return _texto_ya_integrado(contenido, texto)


def _podar_platica_incrustada(contenido: str) -> str:
    """Elimina párrafos de plática pre-código que no son reglas del Códice."""
    from monarca_pipeline import (
        PATRON_MONOLOGO_IA_BRAINSTORM,
        PATRON_PLATICA_PRE_CODIGO,
        _bloque_tiene_regla_cerrada,
    )

    if not PATRON_PLATICA_PRE_CODIGO.search(contenido):
        return contenido
    parrafos = [p.strip() for p in re.split(r"\n\s*\n", contenido) if p.strip()]
    limpios: list[str] = []
    for p in parrafos:
        if PATRON_PLATICA_PRE_CODIGO.search(p) and not _bloque_tiene_regla_cerrada(p):
            continue
        if PATRON_MONOLOGO_IA_BRAINSTORM.search(p) and p.count("?") >= 2:
            continue
        limpios.append(p)
    return "\n\n".join(limpios).strip()


def _fusionar_headers_etiqueta_duplicados(contenido: str) -> str:
    """Colapsa varios #### #MismaEtiqueta en un solo bloque."""
    matches = list(re.finditer(r"(?m)^(#### (#\S+)\s*\n)", contenido))
    if len(matches) < 2:
        return contenido

    agrupados: dict[str, dict] = {}
    orden: list[str] = []
    hay_dup = False
    for i, match in enumerate(matches):
        etiqueta = match.group(2).lower()
        cuerpo = contenido[match.end() : matches[i + 1].start() if i + 1 < len(matches) else len(contenido)]
        cuerpo = cuerpo.strip()
        if etiqueta in agrupados:
            hay_dup = True
            if cuerpo and cuerpo not in agrupados[etiqueta]["cuerpo"]:
                agrupados[etiqueta]["cuerpo"] = f"{agrupados[etiqueta]['cuerpo']}\n\n{cuerpo}".strip()
        else:
            orden.append(etiqueta)
            agrupados[etiqueta] = {"header": match.group(1).strip(), "cuerpo": cuerpo}

    if not hay_dup:
        return contenido

    prefijo = contenido[: matches[0].start()].rstrip()
    bloques = [f"{agrupados[et]['header']}\n{agrupados[et]['cuerpo']}".strip() for et in orden]
    return "\n\n".join([p for p in [prefijo, *bloques] if p]).strip()


def _colapsar_esqueletos_duplicados(contenido: str, default: str, raiz: str) -> str:
    """Elimina repeticiones del esqueleto (# título + ## secciones)."""
    partes = re.split(re.escape(raiz), contenido)
    if len(partes) <= 2:
        return contenido

    cuerpos = [p.strip() for p in partes[1:] if p.strip()]
    if not cuerpos:
        return default

    merged = "\n\n".join(cuerpos)
    merged = re.sub(re.escape(default.strip()), "", merged, flags=re.I).strip()
    return f"{default.strip()}\n\n{merged}".strip()


def deduplicar_esqueleto_manual(archivo: str, contenido: str) -> str:
    """Quita meta LLM, esqueletos repetidos y headers #### duplicados."""
    t = contenido.strip()
    for patron in (
        r"(?m)^Here is the updated Markdown file:\s*\n+",
        r"(?m)^No se han agregado ni eliminado[^\n]+\n*",
        r"(?m)^Solo se ha(?:n)? integrado[^\n]+\n*",
    ):
        t = re.sub(patron, "", t, flags=re.I)

    t = _extirpar_meta_fusion_sync(t)

    meta = MANUAL_ZONAS.get(archivo) if archivo else None
    if meta:
        default = meta["default"].strip()
        raiz = _titulo_raiz_esqueleto(default)
        if raiz and t.count(raiz) > 1:
            t = _colapsar_esqueletos_duplicados(t, default, raiz)
        t = _normalizar_prefijo_esqueleto(t, archivo)

    t = _fusionar_headers_etiqueta_duplicados(t)
    t = _podar_platica_incrustada(t)
    return t.strip()


def integrar_bloques_mecanico(
    archivo: str,
    contenido_actual: str,
    cambios: list[dict],
) -> str:
    """
    Sync determinista: anexa cada bloque bajo su #### #Etiqueta sin LLM.
    """
    from monarca_pipeline import purificar_contenido_manual

    base = deduplicar_esqueleto_manual(archivo, contenido_actual.strip())
    base = asegurar_esqueleto_zona(archivo, base)

    for cambio in cambios:
        if cambio.get("accion") in ("EVOLUCIONAR", "REEMPLAZAR"):
            obsoleto = (cambio.get("texto_obsoleto") or "").strip()
            if obsoleto:
                base = _retirar_texto_obsoleto(base, obsoleto)
        etiqueta = cambio.get("etiqueta") or "#General"
        texto = purificar_contenido_manual((cambio.get("texto_final") or "").strip())
        if not texto or _texto_ya_integrado(base, texto):
            continue
        base = _anexar_bajo_etiqueta(base, etiqueta, texto, archivo)

    base = deduplicar_esqueleto_manual(archivo, base)
    return asegurar_esqueleto_zona(archivo, base)


def _titulo_raiz_esqueleto(default: str) -> str | None:
    for linea in default.split("\n"):
        if linea.startswith("# ") and not linea.startswith("## "):
            return linea.strip()
    return None


def _inferir_etiqueta_bloque(archivo: str, texto: str) -> str | None:
    """Infiere encabezado #### cuando el sync devolvió solo prosa."""
    t = texto.lower()
    if archivo == "03_gestion_intercambios.md":
        if any(
            k in t
            for k in (
                "telegram",
                "notific",
                "reporte de la hora",
                "contador_fills",
                "enviar_telegram",
            )
        ):
            return "#Notificaciones_Alertas"
        if any(k in t for k in ("api", "webhook", "bybit", "websocket", "exchange")):
            return "#Infraestructura_API"
    candidatos = [e for e, frag in ETIQUETA_A_FRAGMENTO.items() if frag == archivo]
    return candidatos[0] if len(candidatos) == 1 else None


def asegurar_esqueleto_zona(archivo: str, contenido: str) -> str:
    """
    Restaura el esqueleto Markdown del fragmento si el sync/LLM devolvió solo prosa.
    """
    cargar_extensiones()
    meta = MANUAL_ZONAS.get(archivo)
    if not meta:
        return contenido.strip()

    default = meta["default"].strip()
    t = contenido.strip()
    if not t:
        return default

    raiz = _titulo_raiz_esqueleto(default)
    if raiz and t.startswith(raiz):
        return t

    cuerpo = t
    if not re.search(r"(?m)^#{2,4}\s", cuerpo):
        etiqueta = _inferir_etiqueta_bloque(archivo, cuerpo)
        if etiqueta:
            cuerpo = f"#### {etiqueta}\n{cuerpo}"

    return f"{default}\n\n{cuerpo}".strip()


def sanitizar_escritura_manual(archivo: str, contenido: str) -> str:
    """
    Limpieza al persistir manual_v2/: quita meta de sync/LLM sin re-ingestar el archivo.
    No aplica purgar_contenido_codice (colapsaría bloques ya integrados).
    """
    from monarca_pipeline import (
        _amputar_servilismo_final,
        _extirpar_eco_prompt_sync,
        _extirpar_meta_apertura_sync,
        extirpar_artefactos_json_destilador,
        extirpar_meta_autoridad,
    )

    t = (contenido or "").strip()
    if not t:
        return t
    from pipeline_purga import extirpar_frontmatter_pipeline_volcado

    t = extirpar_artefactos_json_destilador(t)
    t = extirpar_frontmatter_pipeline_volcado(t)
    t = extirpar_meta_autoridad(t)
    t = _extirpar_meta_apertura_sync(t)
    t = _extirpar_eco_prompt_sync(t)
    t = _amputar_servilismo_final(t)
    while "\n\n\n" in t:
        t = t.replace("\n\n\n", "\n\n")
    t = deduplicar_esqueleto_manual(archivo, t)
    return asegurar_esqueleto_zona(archivo, t).strip()


def write_zona(archivo: str, contenido: str) -> None:
    ensure_manual_v2_structure()
    ruta = os.path.join(MANUAL_V2_DIR, archivo.replace("/", os.sep))
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    limpio = sanitizar_escritura_manual(archivo, contenido)
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(limpio.strip())


def _contar_entradas_inbox(contenido: str) -> int:
    """Cuenta bloques huérfanos anexados (encabezados con fecha UTC)."""
    return len(re.findall(r"^## \d{4}-\d{2}-\d{2} ", contenido, re.M))


def inbox_huerfanos_resumen() -> dict:
    """Estado del buffer de huérfanos para alertas en auditoría."""
    ensure_manual_v2_structure()
    contenido = read_zona(INBOX_HUERFANOS)
    entradas = _contar_entradas_inbox(contenido)
    return {
        "archivo": INBOX_HUERFANOS,
        "entradas": entradas,
        "tiene_pendientes": entradas > 0,
        "preview": contenido.strip()[-400:] if entradas else "",
    }


def texto_alerta_inbox_huerfanos() -> str | None:
    resumen = inbox_huerfanos_resumen()
    if not resumen["tiene_pendientes"]:
        return None
    n = resumen["entradas"]
    return (
        f"⚠ HAY INFORMACIÓN HÍBRIDA EN ESPERA ({n} entrada(s) en `{INBOX_HUERFANOS}`): "
        "¿Deseas fusionar, descartar o crear una nueva estructura?"
    )


def compilar_manual() -> str:
    ensure_manual_v2_structure()
    partes = [
        "# Manual Maestro Compilado",
        "",
        "> Vista previa unificada de todos los fragmentos zonificados.",
        "",
    ]
    for archivo, meta in MANUAL_ZONAS.items():
        if archivo.startswith("00_"):
            continue
        contenido = read_zona(archivo).strip()
        partes.extend(
            [
                "---",
                "",
                f"## 📁 {meta['titulo']} (`{archivo}`)",
                "",
                contenido,
                "",
            ]
        )
    return "\n".join(partes).strip()
