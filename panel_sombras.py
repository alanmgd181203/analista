import base64
import json
import os
import re
import time
from collections.abc import Callable
from typing import Any

os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
os.environ.setdefault("TQDM_DISABLE", "1")
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

import requests
import streamlit as st

from arquitecto_archivo import leer_log, procesar_lote, re_vectorizar_fragmento, sincronizar_manual_v2
from auditor_consejo import compilar_reporte_supervisor, ejecutar_obreros_paralelos
from auditor_deduplicacion import (
    compilar_reporte_novedad_pura,
    compilar_reporte_sync_atomico_vip,
    compactar_reporte_auditor,
    evaluar_ideas_contra_manual,
    filtrar_zonas_por_novedad,
    formatear_contexto_deduplicacion,
    PROMPT_BOZAL_AUDITOR,
    reporte_carece_de_cambios,
    sanitizar_reporte_auditor,
)
from clasificador import LISTA_MAESTRA_ETIQUETAS, ideas_a_json
from cola_ingesta import (
    encolar_desde_checkpoint,
    encolar_pegado_manual,
    hay_espera_humana,
    limpiar_cola,
    marcar_completado,
    marcar_error,
    marcar_espera_humana,
    marcar_pendiente,
    marcar_procesando,
    liberar_espera_humana_a_pendiente,
    resumen_cola,
    siguiente_pendiente,
)
from consejero_monarca import analizar_consejero_si_pendiente, render_sala_trono_consejero
from dashboard_ejecutivo import construir_resumen_monarca, render_dashboard_ejecutivo, MSG_CONFLICTO_TRIBUNAL, MSG_TUBERIA_DETENIDA
from tribunal_conflictos import (
    DECISION_DEROGAR_A,
    DECISION_DESCARTAR_B,
    DECISION_EXCEPCION,
    listar_pendientes,
    resolver_ticket,
    resumen_tribunal,
)
from memoria_temporal import formatear_linea_temporal, leer_contexto_temporal
from monarca_io import instalar_consola_segura, sanitizar_texto_entrada
from mapa_codice import render_mapa_codice
from manual_indice import construir_contexto_filtrado, fragmentos_desde_lote
from manual_zonas import (
    INBOX_HUERFANOS,
    MANUAL_V2_DIR,
    MANUAL_ZONAS,
    cargar_extensiones,
    compilar_manual,
    ensure_manual_v2_structure,
    inbox_huerfanos_resumen,
    listar_etiquetas_maestras,
    read_zona,
    texto_alerta_inbox_huerfanos,
    write_zona,
)
from monarca_hardware import MAP_WORKERS, PERFIL_HARDWARE
from monarca_modelos import (
    modelo_director,
    modelo_ingeniero,
    modelo_juez_supremo,
    modelo_obrero,
    resumen_roles,
)
from monarca_pipeline import compilar_reporte_gap_sync, PROMPT_BLOQUE_CERO_DESTRUCCION, validar_reporte_auditoria
from carnicero import UMBRAL_DOCUMENTO_MASIVO
from sistema_ui import (
    ICON_ARCHIVO,
    ICON_LEX,
    ICON_RAIZ,
    ICON_SUBTEMA,
    aplicar_entrada_licuadora_pendiente,
    aplicar_tema_sistema,
    marcar_layout_fragua,
    marco_sistema,
    programar_entrada_licuadora,
    render_encabezado_sistema,
    render_pipeline_progreso,
    render_pipeline_traza_log,
    render_pre_digestor_progreso,
    render_resumen_juez,
    _inferir_etapa_pre_digestor,
    sistema_bloque_estado,
    sistema_modulo_activo,
)
from tuberia_paralela import ejecutar_tuberia_paralela

OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = modelo_director()
_INGENIERO = modelo_ingeniero()
_JUEZ_SUPREMO = modelo_juez_supremo()
ROUTER_AUTO = "Router Automático"
VISION_SPECIALTY = "Ojos de Arquitecto (LLaVA)"
CHAT_SPECIALTIES = {
    "Generalista (Llama 3)": modelo_director(),
    "Razonador (Mistral Nemo)": "mistral-nemo:latest",
    "Compacto (Gemma 2)": "gemma2:latest",
    "Ingeniero (Qwen2.5-Coder)": _INGENIERO,
    "Programador Elite (DeepSeek Coder V2)": _JUEZ_SUPREMO,
    VISION_SPECIALTY: "llava:latest",
}
CHAT_SPECIALTY_OPTIONS = [ROUTER_AUTO] + list(CHAT_SPECIALTIES.keys())
MODEL_PULL_NAMES = {
    "llama3:latest": "llama3",
    "mistral-nemo:latest": "mistral-nemo",
    "gemma2:latest": "gemma2",
    "qwen2.5-coder:latest": "qwen2.5-coder",
    "deepseek-coder-v2:latest": "deepseek-coder-v2",
    "llava:latest": "llava",
}
CODE_KEYWORDS = (
    "código",
    "codigo",
    "script",
    "función",
    "funcion",
    "debug",
    "python",
    "error",
    "bug",
    "refactor",
    "syntax",
    "compile",
    "import",
    "def ",
    "class ",
)
REASONING_KEYWORDS = (
    "analiza",
    "estrategia",
    "planifica",
    "arquitectura",
    "diseña",
    "disena",
    "razonamiento",
    "evalúa",
    "evalua",
)
MANUAL_DEFAULT = MANUAL_ZONAS["01_capas_reglas.md"]["default"]

CONSTITUCION_CAPAS = """
CONSTITUCIÓN DE CAPAS (ADN del Analista — definiciones inmutables):
Tu estructura operativa tiene tres niveles de MADUREZ de la información. Clasifica por
«qué tan confiable es para operación real», no por similitud de palabras.

• **Capa 1 — Cimientos / Lógica Madura:** Reglas operativas, variables constantes y
  protocolos base ya probados. Es la verdad consolidada del sistema.
  Regla: solo se modifica si un dato nuevo la contradice explícitamente (→ EVOLUCIONAR).

• **Capa 2 — Estrategia Activa / Evolución:** Variaciones, tácticas de mercado (arbitraje,
  Delta-Neutral, etc.), parámetros ajustables y escenarios específicos en afinación.
  Regla: zona de mayor actividad; aquí viven hijos y nodos provisionales hasta demostrar eficiencia.

• **Capa 3 — Incubación / Huérfanos:** Todo lo valioso sin padre claro o lógica experimental.
  Regla: NADA se descarta; destino exclusivo `00_inbox_huerfanos.md`.

MAPEO A FRAGMENTOS .md (no confundas capa semántica con encabezado legacy):
- Cimientos consolidados → `01_capas_reglas.md` · sección `# CAPA 2: Lógica Madura`
- Estrategia activa / dominio → fragmento temático (`03_gestion_intercambios.md`, etc.)
- Incubación / huérfanos → `00_inbox_huerfanos.md` (Capa 3 semántica)
- Reglas obsoletas tras EVOLUCIONAR → `01_capas_reglas.md` · `# CAPA 1: Ideas Descartadas`
- Visión lejana (sin operación inmediata) → `01_capas_reglas.md` · `# CAPA 3: Visión a Futuro`

Pregunta obligatoria al clasificar: «¿Qué nivel de madurez tiene esta idea?»
- Regla de hierro probada → Capa 1 · Cimientos
- Estrategia que estamos afinando → Capa 2 · Estrategia activa
- Corazonada, matiz aislado o sin madre clara → Capa 3 · Incubación (inbox)
"""

PROMPT_DIRECTRIZ = """Actúa como el Analista Lógico de la Shadow Army.

Objetivo: construir un manual técnico/código operativo a partir de información dispersa.
Trabajas por FRAGMENTOS ZONIFICADOS (archivos .md separados), no reescribes todo el archivero en cada petición.
NO estás resumiendo para ahorrar espacio: estás clasificando, organizando y depurando.
""" + CONSTITUCION_CAPAS + """
Flujo de trabajo:
1. Clasificación de Zona: identificar qué fragmento(s) .md deben actualizarse.
2. La Auditoría: comparar texto nuevo vs el fragmento objetivo y devolver SOLO un Reporte de Cambios.
3. La Fusión: aplicar el reporte aprobado y reescribir ÚNICAMENTE el fragmento .md correspondiente.

Reglas del Analista:
1. Clasifica cada idea por madurez según la Constitución de Capas (Cimientos, Estrategia activa, Incubación).
2. Si una regla nueva contradice un Cimiento (Capa 1), marca EVOLUCIONAR: la regla obsoleta va a
   `# CAPA 1: Ideas Descartadas` y la nueva se consolida en Cimientos o Estrategia activa según madurez.
3. Elimina SOLO redundancia literal (copia/pega del mismo concepto). NO comprimas párrafos ricos en una sola oración.
4. Conserva matices, condiciones, excepciones, ejemplos y contexto operativo de cada idea.
5. Conserva intactos nombres técnicos, variables, comandos, métricas y reglas operativas.
6. Prioriza propuestas innovadoras sobre enfoques viejos o inferiores; descarta lo obsoleto, no lo merely detallado.
7. TÚ eres el revisor: detecta y resuelve conflictos entre reglas viejas y nuevas. NO delegues al usuario frases como "revisar cuidadosamente" o "asegúrate de que no haya conflictos".
8. Si no hay conflictos, dilo en 🔴 con "Ninguna" y explica brevemente qué comparaste. Si los hay, descríbelos con precisión.
9. No agregues saludos, introducciones, disclaimers ni opiniones personales.
10. DEDUPLICACIÓN EVOLUTIVA: antes de proponer fusiones, compara contra el fragmento .md actual.
    Si la idea ya está integrada (mismo concepto, mismos parámetros), márcala en 🔴 como
    "Información Redundante - Descartada". Si la idea es un matiz, una actualización de
    parámetro o una variación técnica sobre un concepto existente, NO la descartes: márcala
    como `EVOLUCIONAR` o `NODO_PROVISIONAL` y sugiere su envío al `00_inbox_huerfanos.md`.
11. PRESERVACIÓN DE MATICES: ante la duda entre descartar por redundancia o conservar por
    novedad sutil, conserva siempre. Es preferible una idea en un nodo provisional que perder
    un matiz operativo valioso.
12. ANÁLISIS DE CONTEXTO OPERATIVO: antes de marcar redundancia, realiza la "Prueba de Contexto".
    NO compares solo palabras — evalúa intencionalidad operativa (embeddings/similitud = mismo
    tema; contexto = ¿reemplazar, ampliar o ejemplificar?). Pregúntate: ¿el fragmento aporta
    variable, excepción, parámetro o caso de uso no documentado? Si SÍ → `EVOLUCIONAR` o
    `NODO_PROVISIONAL` aunque el texto se parezca al existente.
13. Responde en español y en formato Markdown claro."""


def orquestar_tuberia(
    texto_crudo: str,
    contenedor_progreso=None,
    on_progreso=None,
    promocion_tribunal: dict | None = None,
    meta_cola: dict | None = None,
    on_enrut_ejecutado=None,
) -> tuple[list[str], list[str], list[dict], str]:
    """Orquestador: delega en la tubería (secuencial en Streamlit, paralela en CLI)."""
    texto_limpio = sanitizar_texto_entrada(texto_crudo)
    return ejecutar_tuberia_paralela(
        texto_limpio,
        contenedor_progreso=contenedor_progreso,
        on_progreso=on_progreso,
        promocion_tribunal=promocion_tribunal,
        meta_cola=meta_cola,
        on_enrut_ejecutado=on_enrut_ejecutado,
    )


def parse_zonas_from_reporte(reporte: str) -> list[str]:
    encontradas = []
    for archivo in MANUAL_ZONAS:
        if archivo in reporte:
            encontradas.append(archivo)
    return list(dict.fromkeys(encontradas))


def parse_zonas_respuesta(respuesta: str) -> list[str]:
    candidatos = []
    for linea in respuesta.replace(",", "\n").split("\n"):
        limpio = linea.strip().strip("`").strip("-").strip()
        if limpio in MANUAL_ZONAS:
            candidatos.append(limpio)
    return list(dict.fromkeys(candidatos)) or ["01_capas_reglas.md"]


def ejecutar_auditoria_con_deduplicacion(
    texto_procesado: str,
    ideas: list[dict],
    *,
    rechazo_previo: bool = False,
    on_progreso: Callable[[str], None] | None = None,
    ids_chroma_lote: set[str] | None = None,
    resultados_arquitecto: list[dict] | None = None,
) -> tuple[str, list[str], list[dict], bool]:
    """
    Clasifica zonas + genera reporte con memoria de deduplicación.
    Retorna: reporte, zonas_finales, evaluaciones, sin_cambios_reales.
    """
    def avisar(mensaje: str) -> None:
        if on_progreso is not None:
            on_progreso(mensaje)

    avisar("[AUDITOR] Clasificación soberana (veredictos Maestro + gaps físicos)...")
    evaluaciones = evaluar_ideas_contra_manual(
        ideas,
        ids_chroma_lote=ids_chroma_lote,
        resultados_arquitecto=resultados_arquitecto,
    )
    memoria = formatear_contexto_deduplicacion(evaluaciones)

    zonas_indice = fragmentos_desde_lote(ideas)
    if not zonas_indice:
        zonas_indice = ["01_capas_reglas.md"]
    avisar(
        f"[AUDITOR] Índice del lote: {', '.join(f'`{z}`' for z in zonas_indice)}"
    )

    zonas_contenido = construir_contexto_filtrado(zonas_indice, ideas)
    prompt_zonas = build_classify_zones_prompt(
        texto_procesado,
        memoria,
        candidatos=zonas_indice,
    )
    prompt_impacto = build_analisis_impacto_prompt(
        texto_procesado,
        zonas_contenido,
        memoria,
        rechazo_previo=rechazo_previo,
    )

    try:
        resp_zonas, resp_impacto = ejecutar_obreros_paralelos(
            prompt_zonas,
            prompt_impacto,
            on_paso=avisar,
        )
        avisar("[AUDITOR] Supervisor — compilando reporte final...")
        reporte = sanitizar_reporte_auditor(
            compilar_reporte_supervisor(resp_zonas, resp_impacto)
        )
    except (requests.exceptions.RequestException, RuntimeError) as exc:
        avisar(f"[AUDITOR] Consejo falló ({exc}) — modo secuencial de respaldo...")
        clasificacion = call_ollama(prompt_zonas, timeout=60)
        zonas_respaldo = parse_zonas_respuesta(clasificacion)
        zonas_respaldo = [z for z in zonas_respaldo if z in zonas_indice] or list(
            zonas_indice
        )
        ctx_respaldo = construir_contexto_filtrado(zonas_respaldo, ideas)
        reporte = call_ollama(
            build_audit_prompt(
                texto_procesado,
                ctx_respaldo,
                memoria,
                rechazo_previo=rechazo_previo,
            ),
            timeout=120,
        )
        reporte = sanitizar_reporte_auditor(reporte)

    zonas = parse_zonas_respuesta(reporte) or parse_zonas_from_reporte(reporte)
    zonas = [z for z in zonas if z in zonas_indice] or list(zonas_indice)
    zonas = filtrar_zonas_por_novedad(zonas, evaluaciones) or zonas_indice[:1]
    zonas_finales = parse_zonas_from_reporte(reporte) or zonas
    zonas_finales = filtrar_zonas_por_novedad(zonas_finales, evaluaciones)

    valido, motivo_invalido = validar_reporte_auditoria(reporte, evaluaciones)
    if not valido:
        avisar(f"[AUDITOR] Reporte incoherente ({motivo_invalido}) — aplicando corrector...")
        if any(ev.get("sync_atomico_vip") for ev in evaluaciones):
            reporte = compilar_reporte_sync_atomico_vip(evaluaciones)
            zonas_finales = sorted(
                {ev["archivo"] for ev in evaluaciones if ev.get("sync_atomico_vip")}
            )
        elif any(ev.get("gap_sync") for ev in evaluaciones):
            reporte = compilar_reporte_gap_sync(evaluaciones)
            zonas_finales = sorted(
                {ev["archivo"] for ev in evaluaciones if ev.get("gap_sync")}
            )
        elif any(ev.get("novedad_pura") for ev in evaluaciones):
            reporte = compilar_reporte_novedad_pura(evaluaciones)
            zonas_finales = sorted(
                {ev["archivo"] for ev in evaluaciones if ev.get("novedad_pura")}
            )
        elif any(not ev.get("redundante") for ev in evaluaciones):
            zonas_finales = filtrar_zonas_por_novedad(
                list({ev["archivo"] for ev in evaluaciones if not ev.get("redundante")}),
                evaluaciones,
            ) or zonas_finales

    sin_cambios = reporte_carece_de_cambios(reporte, evaluaciones)
    reporte = compactar_reporte_auditor(
        reporte,
        evaluaciones,
        sin_cambios=sin_cambios,
    )
    alerta_inbox = texto_alerta_inbox_huerfanos()
    if alerta_inbox:
        reporte = f"{reporte.rstrip()}\n\n---\n\n## ⚠ Auditoría de Inflexión\n\n{alerta_inbox}"
    return reporte, zonas_finales, evaluaciones, sin_cambios


def check_ollama_connection() -> tuple[bool, str]:
    try:
        response = requests.get("http://localhost:11434", timeout=3)
        response.raise_for_status()
        return True, "Ollama respondiendo en localhost:11434"
    except requests.exceptions.ConnectionError:
        return False, "No se pudo conectar con Ollama. ¿Está ejecutándose `ollama serve`?"
    except requests.exceptions.Timeout:
        return False, "Tiempo de espera agotado al contactar Ollama."
    except requests.exceptions.RequestException as exc:
        return False, f"Error de red con Ollama: {exc}"


def call_ollama(prompt: str, timeout: int = 120, temperature: float = 0.0) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": temperature},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    data = response.json()
    return data.get("response", "").strip()


def image_to_base64(uploaded_file) -> str:
    return base64.b64encode(uploaded_file.getvalue()).decode("utf-8")


def get_best_model(prompt: str, image_attached: bool) -> tuple[str, str]:
    if image_attached:
        return (
            CHAT_SPECIALTIES[VISION_SPECIALTY],
            "Router: imagen detectada → LLaVA",
        )

    prompt_lower = prompt.lower()

    if any(keyword in prompt_lower for keyword in CODE_KEYWORDS):
        model = CHAT_SPECIALTIES["Ingeniero (Qwen2.5-Coder)"]
        if any(kw in prompt_lower for kw in ("debug", "error", "bug", "syntax")):
            return model, "Router: Ingeniero → Qwen2.5-Coder (depuración/código)"
        return model, "Router: Ingeniero → Qwen2.5-Coder (Python/refactor)"

    if any(keyword in prompt_lower for keyword in REASONING_KEYWORDS):
        model = CHAT_SPECIALTIES["Razonador (Mistral Nemo)"]
        return model, "Router: análisis/estrategia → Mistral Nemo"

    if len(prompt.strip()) < 120:
        model = CHAT_SPECIALTIES["Compacto (Gemma 2)"]
        return model, "Router: consulta breve → Gemma 2"

    model = CHAT_SPECIALTIES["Generalista (Llama 3)"]
    return model, "Router: consulta general → Llama 3"


def resolve_chat_model(specialty: str, prompt: str, image_attached: bool) -> tuple[str, str]:
    if specialty == ROUTER_AUTO:
        return get_best_model(prompt, image_attached)

    model_tag = CHAT_SPECIALTIES[specialty]
    if image_attached and model_tag != CHAT_SPECIALTIES[VISION_SPECIALTY]:
        return (
            CHAT_SPECIALTIES[VISION_SPECIALTY],
            f"Imagen adjunta: forzado LLaVA (especialidad manual: {specialty})",
        )
    return model_tag, f"Especialidad manual: {specialty}"


def fetch_installed_models() -> set[str]:
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=3)
        response.raise_for_status()
        return {model["name"] for model in response.json().get("models", [])}
    except requests.exceptions.RequestException:
        return set()


def is_model_installed(model_tag: str, installed: set[str] | None = None) -> bool:
    if installed is None:
        installed = fetch_installed_models()
    if model_tag in installed:
        return True
    base_name = model_tag.split(":")[0]
    return any(name.split(":")[0] == base_name for name in installed)


def show_model_install_warning(model_tag: str) -> None:
    if is_model_installed(model_tag):
        return
    pull_name = MODEL_PULL_NAMES.get(model_tag, model_tag.split(":")[0])
    st.warning(
        f"El modelo `{model_tag}` no está instalado en Ollama. "
        f"Ejecuta en terminal: `ollama pull {pull_name}`"
    )


def build_chat_messages_for_api(history: list[dict]) -> list[dict]:
    api_messages = []
    for message in history:
        entry = {"role": message["role"], "content": message["content"]}
        if message.get("images"):
            entry["images"] = message["images"]
        api_messages.append(entry)
    return api_messages


def call_ollama_chat(model: str, messages: list[dict], timeout: int = 120) -> str:
    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
    }
    response = requests.post(OLLAMA_CHAT_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    data = response.json()
    return data.get("message", {}).get("content", "").strip()


def build_classify_zones_prompt(
    texto_crudo: str,
    memoria_deduplicacion: str = "",
    candidatos: list[str] | None = None,
) -> str:
    cargar_extensiones()
    archivos = candidatos or list(MANUAL_ZONAS.keys())
    archivos = [a for a in archivos if a in MANUAL_ZONAS and not a.startswith("00_")]
    if not archivos:
        archivos = ["01_capas_reglas.md"]

    zonas_desc = "\n".join(
        f"- `{archivo}` → {MANUAL_ZONAS[archivo]['descripcion']}"
        for archivo in archivos
    )
    indice_nota = (
        f"\nÍNDICE DEL LOTE (solo puedes elegir entre estos {len(archivos)} archivo(s), "
        "derivados de las etiquetas de la Etiquetadora):\n"
        + ", ".join(f"`{a}`" for a in archivos)
        + "\n"
    )
    memoria_bloque = f"\n\n{memoria_deduplicacion}\n" if memoria_deduplicacion else ""
    return f"""{PROMPT_BOZAL_AUDITOR}

{PROMPT_DIRECTRIZ}

{PROMPT_BLOQUE_CERO_DESTRUCCION}

CLASIFICACIÓN DE ZONA

Analiza el texto nuevo y decide qué fragmento(s) del manual deben actualizarse.
Usa el ÍNDICE DEL LOTE como sistema de coordenadas — NO explores archivos fuera de la lista.
Si la MEMORIA DE ESTADO marca ideas SIMILARES (inbox), incluye `00_inbox_huerfanos.md` solo si hay matices;
NO descartes matices por similitud temática.
{indice_nota}{memoria_bloque}
REGLA DE PRECISIÓN: elige el **MÍNIMO** número de archivos estrictamente necesarios.
- Solo bots/perfiles → `02_perfiles_bots.md`
- Solo exchanges/métricas/notificaciones → `03_gestion_intercambios.md`
- Solo capas, reglas generales o descartes → `01_capas_reglas.md`
- NO selecciones los 3 archivos por defecto si el texto no lo exige.

TEXTO NUEVO DEL USUARIO:
{texto_crudo}

FRAGMENTOS DISPONIBLES:
{zonas_desc}

Devuelve EXACTAMENTE este formato Markdown:

## 🎯 Zonas Afectadas
- `archivo.md` — una línea de justificación por archivo
Si todo es redundante según MEMORIA DE ESTADO: escribe "Ninguna".

## Capas sugeridas (Constitución de Capas — madurez semántica)
Para cada idea: Capa 1 Cimientos, Capa 2 Estrategia activa o Capa 3 Incubación (`00_inbox_huerfanos.md`) — motivo en una línea.
Si no hay novedad: escribe "Ninguna".

Prohibido: saludos, manual reescrito u otras secciones (🟢🟡🔴 las genera otro obrero)."""


def build_analisis_impacto_prompt(
    texto_crudo: str,
    zonas_contenido: dict[str, str],
    memoria_deduplicacion: str = "",
    rechazo_previo: bool = False,
) -> str:
    """Obrero Impacto: novedades, fusiones, contradicciones e impacto operativo."""
    fragmentos = "\n\n".join(
        f"### FRAGMENTO `{archivo}` ({MANUAL_ZONAS[archivo]['titulo']})\n{contenido}"
        for archivo, contenido in zonas_contenido.items()
    )
    memoria_bloque = f"\n\n{memoria_deduplicacion}\n" if memoria_deduplicacion else ""
    rechazo_bloque = (
        "\n\nATENCIÓN: el usuario RECHAZÓ el reporte anterior por redundancia. "
        "Re-aplica Reglas 10-12: descarta solo copias literales; matices → `00_inbox_huerfanos.md`. "
        "No repitas fusiones obvias ni relleno.\n"
        if rechazo_previo
        else ""
    )
    return f"""{PROMPT_BOZAL_AUDITOR}

{PROMPT_DIRECTRIZ}

{PROMPT_BLOQUE_CERO_DESTRUCCION}

PASO 1 — ANÁLISIS DE IMPACTO (solo lectura; otro obrero elige zonas/capas)

Tu única tarea: evaluar impacto operativo, novedades, fusiones legítimas y descartes.
TÚ comparas CONTEXTO OPERATIVO (intención, parámetros, reglas) — no solo palabras sueltas.
El usuario solo aprueba o rechaza.

PRUEBA DE CONTEXTO OPERATIVO (Regla 12 — ejecutar ANTES de marcar redundancia):
Para cada idea, determina la intención: ¿reemplazar, ampliar, ejemplificar o repetir?
Pregunta obligatoria: ¿Aporta variable, excepción, parámetro nuevo o caso de uso no documentado?
- Mismo tema + distinto umbral/paso/fórmula → EVOLUCIONAR o NODO_PROVISIONAL (NO descarte).
- Mismo tema + regla operativa superior (ej. arbitraje genérico vs bot con umbral 1.5%) → EVOLUCIONAR.
- Solo parafraseo vacío con mismos parámetros → redundancia estricta.

PROTOCOLO DE DEDUPLICACIÓN (obligatorio — Reglas 10, 11 y 12):
1. Copia literal o parafraseo vacío (mismos parámetros) → 🔴 "Información Redundante - Descartada"
   (cita archivo y regla existente). NO sugieras fusión si ya está integrado.
2. Matiz, umbral distinto, variación técnica o versión 2.0 sobre concepto existente → NO descartes.
   Marca en 🟢 o 🟡 como `EVOLUCIONAR` / `NODO_PROVISIONAL` y remite a `00_inbox_huerfanos.md`.
3. Ante duda → conserva (Regla 11). Detalla impacto operativo (riesgos, umbrales, slippage, etc.).
{memoria_bloque}{rechazo_bloque}
TEXTO NUEVO DEL USUARIO:
{texto_crudo}

FRAGMENTOS OBJETIVO A REVISAR:
{fragmentos}

Devuelve ÚNICAMENTE estas tres secciones en Markdown:

## 🟢 Nuevas Reglas
Qué es totalmente nuevo. Indica madurez (Capa 1 Cimientos / Capa 2 Estrategia activa / Capa 3 Incubación) y archivo .md destino.
2-4 líneas por idea con detalle técnico. Si la MEMORIA indica NOVEDAD PURA, esta sección es OBLIGATORIA con al menos una viñeta concreta (nunca dejar vacía ni solo "Ninguna"). Si no hay novedad real: "Ninguna".

## 🟡 Fusiones/Complementos
Superposición con reglas existentes que aporta detalle NO presente aún.
Indica archivo destino. Si no hay: "Ninguna".

## 🔴 Contradicciones/Descartes
Conflictos reales e información redundante descartada (solo copias literales o parámetros idénticos).
Formato redundancia estricta: "Información Redundante - Descartada: [concepto] — ya en `[archivo.md]`".
Formato matiz/provisional: "NODO_PROVISIONAL → `00_inbox_huerfanos.md`: [matiz] — relacionado con `[archivo.md]` — diferencia: [umbral/variable/paso nuevo]".
Incluye análisis de impacto/riesgo operativo cuando haya contradicción o trade-off.
Si no hay: "Ninguna" y "Verificado: [qué comparaste]".

PROHIBIDO: pedir al usuario que revise algo, saludos, manual reescrito o sección 🎯 Zonas."""


def build_audit_prompt(
    texto_crudo: str,
    zonas_contenido: dict[str, str],
    memoria_deduplicacion: str = "",
    rechazo_previo: bool = False,
) -> str:
    fragmentos = "\n\n".join(
        f"### FRAGMENTO `{archivo}` ({MANUAL_ZONAS[archivo]['titulo']})\n{contenido}"
        for archivo, contenido in zonas_contenido.items()
    )
    memoria_bloque = f"\n\n{memoria_deduplicacion}\n" if memoria_deduplicacion else ""
    rechazo_bloque = (
        "\n\nATENCIÓN: el usuario RECHAZÓ el reporte anterior por redundancia. "
        "Re-aplica Reglas 10-12: descarta solo copias literales; matices → `00_inbox_huerfanos.md`. "
        "No repitas fusiones obvias ni relleno.\n"
        if rechazo_previo
        else ""
    )
    return f"""{PROMPT_BOZAL_AUDITOR}

{PROMPT_DIRECTRIZ}

{PROMPT_BLOQUE_CERO_DESTRUCCION}

PASO 1 — LA AUDITORÍA (solo fragmentos objetivo)

PROTOCOLO DE COORDENADAS (índice + etiquetas del lote):
- Solo recibes las secciones del .md que corresponden a las etiquetas detectadas.
- NO asumas contenido de otras zonas del manual que no aparecen abajo.

PRUEBA DE CONTEXTO OPERATIVO (Regla 12 — ANTES de cualquier descarte):
Evalúa intencionalidad operativa, no coincidencia léxica. Similitud semántica (embeddings)
solo indica mismo dominio temático; NO autoriza descarte si cambian parámetros, pasos o reglas.
¿El fragmento reemplaza, amplía o ejemplifica lo existente? ¿Aporta variable/excepción/caso nuevo?
- SÍ → 🟢/🟡 como EVOLUCIONAR o NODO_PROVISIONAL → `00_inbox_huerfanos.md`
- NO (copia literal, mismos parámetros) → 🔴 redundancia estricta

PROTOCOLO DE DEDUPLICACIÓN DE ESTADO (obligatorio — Reglas 10, 11 y 12):
1. Compara cada idea del texto nuevo contra el contenido actual de los fragmentos .md.
2. Copia literal o parámetros idénticos → 🔴 "Información Redundante - Descartada"
   (cita archivo y regla existente). NO la pongas en 🟡 Fusiones.
3. Matiz, umbral distinto, variación técnica o evolución sobre concepto existente → NO descartes.
   Marca `EVOLUCIONAR` o `NODO_PROVISIONAL` y remite a `00_inbox_huerfanos.md` (zona de inflexión).
4. Ante duda entre redundancia y novedad sutil → conserva (Regla 11).
5. Si NO hay novedad real ni matices en ningún fragmento → 🟢 "Ninguna", 🟡 "Ninguna", 🔴 solo descartes estrictos.
6. NUNCA sugieras fusión si el concepto ya está integrado en el destino.
{memoria_bloque}{rechazo_bloque}
Compara el texto nuevo con los fragmentos indicados abajo.
TÚ realizas la auditoría completa: conflictos, duplicados y descartes. El usuario solo aprueba o rechaza tu reporte.
NO generes el manual completo. NO reescribas los fragmentos. NO incluyas contenido final.

TEXTO NUEVO DEL USUARIO:
{texto_crudo}

FRAGMENTOS OBJETIVO A REVISAR:
{fragmentos}

Devuelve ÚNICAMENTE un "Reporte de Cambios" en Markdown con EXACTAMENTE estas secciones:

## 🎯 Zonas Afectadas
Lista SOLO los archivos .md que realmente deben modificarse (mínimo necesario) y una línea de justificación por archivo.
Si todo es redundante, escribe "Ninguna".

## 🟢 Nuevas Reglas
Qué información es totalmente nueva. Indica madurez (Capa 1 Cimientos / Capa 2 Estrategia activa / Capa 3 Incubación) y **en qué archivo .md** iría cada aporte.
Resume con **suficiente detalle** (2-4 líneas por idea). No reduzcas párrafos a una sola frase.
Si no hay novedad, escribe exactamente "Ninguna".

## 🟡 Fusiones/Complementos
Ideas que se superponen con reglas existentes pero aportan detalle NO presente aún.
Indica el archivo .md destino de cada fusión.
Si no hay fusiones legítimas, escribe exactamente "Ninguna".

## 🔴 Contradicciones/Descartes
TÚ comparaste reglas viejas vs nuevas. Lista conflictos reales y solo redundancia estricta (copia/parámetros idénticos).
Formato OBLIGATORIO redundancia estricta: "Información Redundante - Descartada: [concepto] — ya en `[archivo.md]` — regla existente: «[cita breve]» — motivo: [qué parámetro coincide]".
Formato matiz/provisional: "NODO_PROVISIONAL → `00_inbox_huerfanos.md`: [matiz] — madre sugerida `[archivo.md]` — diferencia: [umbral/variable/paso nuevo]".
Si descartas algo, la razón debe ser verificable (mismos parámetros, no solo tema similar).
Si no hay conflictos ni redundancia estricta, escribe "Ninguna" y añade "Verificado: [qué comparaste]".

PROHIBIDO en todo el reporte:
- Pedir al usuario que revise, verifique o "asegure" nada (eso es TU trabajo).
- Frases vagas tipo "es importante revisar cuidadosamente los archivos".
- Relleno obvio que no aporta reglas operativas concretas.
- Saludos, manual reescrito o bloques finales de fragmentos."""


def build_fusion_prompt(
    archivo: str,
    zona_actual: str,
    reporte_cambios: str,
) -> str:
    meta = MANUAL_ZONAS[archivo]
    return f"""{PROMPT_DIRECTRIZ}

PASO 2 — LA FUSIÓN DE FRAGMENTO

El usuario aprobó el Reporte de Cambios (conflictos ya auditados por ti).
Aplica el reporte y reescribe ÚNICAMENTE el fragmento `{archivo}` ({meta['titulo']}).
NO pidas revisiones al usuario. NO generes otros archivos. NO generes índice global.

FRAGMENTO ACTUAL (`{archivo}`):
{zona_actual}

REPORTE DE CAMBIOS APROBADO:
{reporte_cambios}

REGLAS DE FORMATO DEL FRAGMENTO:

1. JERARQUÍA MARKDOWN
   - `#` → Título principal del fragmento o capas (si es `01_capas_reglas.md`).
   - `##` → Subtemas principales.
   - `###` → Sub-subtemas específicos (ej. nombre de bot, métrica, exchange).

2. ZONIFICACIÓN INTERNA
   - Agrupa bajo subtemas lógicos; no dejes ideas sueltas bajo el título raíz.

3. DENSIDAD INFORMATIVA
   - Varias viñetas por concepto si hace falta.
   - Conserva matices, excepciones, nombres técnicos y variables intactos.
   - Elimina duplicados literales, NO elimines detalle útil.

4. DEDUPLICACIÓN DE ESTADO (Reglas 10 y 11)
   - NO añadas párrafos que repitan conceptos ya presentes con los mismos parámetros.
   - Si el reporte marcó algo como redundante estricto o descartado, NO lo incluyas.
   - Entradas `NODO_PROVISIONAL` / `00_inbox_huerfanos.md` NO se fusionan aquí — el Arquitecto las resuelve aparte.

Devuelve ÚNICAMENTE el Markdown completo y actualizado de `{archivo}`.
Prohibido: saludos, explicaciones, reportes o contenido de otros fragmentos."""


def init_session_state() -> None:
    defaults = {
        "reporte_cambios": "",
        "manual_listo": False,
        "zonas_objetivo": [],
        "manual_compilado": "",
        "mostrar_vista_previa": False,
        "fragmentos_carnicero": [],
        "fragmentos_destilados": [],
        "ideas_etiquetadas": [],
        "conceptos_codigo": [],
        "archivo_resultados": [],
        "sync_resultados": [],
        "chat_messages": [],
        "chat_specialty": ROUTER_AUTO,
        "mensaje_fusion": "",
        "fusion_pending": False,
        "texto_procesado_ultimo": "",
        "evaluacion_deduplicacion": [],
        "reporte_sin_cambios": False,
        "audit_pending": False,
        "audit_rechazo_previo": False,
        "ensamblador_stats": {},
        "mensaje_auditoria": "",
        "licuadora_log": [],
        "pipeline_fase": 0,
        "pipeline_sub_pct": 0.0,
        "pipeline_paso": "",
        "cola_unidad_id": "",
        "cola_modo_rafaga": False,
        "caja_negra_rafaga_base": "",
        "caja_negra_ultimo_base": "",
        "rafaga_sync_buffer": [],
        "cola_enrutamiento_ejecutado": {},
        "cola_escrituras_unidad": {"sandbox": 0, "codice": 0},
        "cola_escrituras_detalle": {
            "guardar": 0,
            "anidar": 0,
            "fusion_v2": 0,
        },
        "cola_escritas_codice": 0,
        "cola_sandbox_compostera": 0,
        "cola_semillas_guardar": 0,
        "cola_consolidaciones_anidar": 0,
        "cola_fusiones_v2": 0,
        "modo_conflicto_ultimo": {},
        "cola_contexto": {},
        "ejecutivo_msg_pasajero": "",
        "consejero_messages": [],
        "consejero_debe_analizar": False,
        "consejero_ultimo_payload": "",
        "cursor_puente_activo": False,
        "ultimo_buzon_tipo": "",
        "ultimo_error_trace": "",
        "buzon_listo": False,
        "entrada_cruda_ultima": "",
        "pipeline_detener_solicitado": False,
        "pipeline_aborto_motivo": "",
        "pipeline_fase_al_aborto": 0,
        "pipeline_inicio_ts": 0.0,
        "pipeline_paso_inicio_ts": 0.0,
        "pipeline_paso_anterior": "",
        "pre_digestor_inicio_ts": 0.0,
        "pre_digestor_paso_inicio_ts": 0.0,
        "pre_digestor_paso_anterior": "",
        "modo_ingesta_ui": "estandar",
        "export_checkpoint_ui": False,
        "checkpoint_id_ui": "",
        "sim_checkpoint_id_ui": "",
        "sim_limite_modulos_ui": 20,
        "sim_offset_modulos_ui": 0,
        "cola_modo_simulacion": False,
        "sim_checkpoint_activo": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _cargar_lexicon():
    """Importa lexicon_dominio completo (recarga si quedó a medias por imports circulares)."""
    import importlib
    import lexicon_dominio

    if not hasattr(lexicon_dominio, "tiene_mapeos"):
        return importlib.reload(lexicon_dominio)
    return lexicon_dominio


def render_sidebar() -> None:
    with st.sidebar:
        st.title("Centro de Mando")

        ollama_ok, ollama_msg = check_ollama_connection()
        if ollama_ok:
            primera = (ollama_msg or "OK").split("\n")[0].strip()
            sistema_bloque_estado("Ollama en línea", primera)
        else:
            sistema_bloque_estado("Ollama offline", ollama_msg, variante="error")
            st.caption("Arranca Ollama con `iniciar_ollama.bat` antes de procesar.")

        res_cola = resumen_cola()
        if res_cola.get("total"):
            pend = int(res_cola.get("pendientes") or 0)
            sistema_bloque_estado(
                "Cola de ingesta",
                f"{pend} pendiente(s) · {res_cola.get('completadas', 0)} completada(s).",
                variante="warn" if pend else "ok",
            )

        trib = resumen_tribunal()
        pend_trib = int(trib.get("pendientes") or 0)
        if pend_trib:
            sistema_bloque_estado(
                "Tribunal",
                f"{pend_trib} ticket(s) pendiente(s) — resuelve en La Fragua.",
                variante="warn",
            )

        ensure_manual_v2_structure()
        cargar_extensiones()
        if os.path.isdir(MANUAL_V2_DIR):
            st.caption(f"`{MANUAL_V2_DIR}/` · {len(MANUAL_ZONAS)} fragmentos indexados.")
        else:
            sistema_bloque_estado(
                "Ruta no encontrada",
                f"{MANUAL_V2_DIR}/ no existe. Se creará al iniciar la app.",
                variante="warn",
            )

        st.divider()

        with st.expander("Prompt interno (solo lectura)", expanded=False):
            st.caption("Directriz del Analista — referencia del pipeline, no editable.")
            st.text_area(
                "Reglas del Analista",
                value=PROMPT_DIRECTRIZ,
                height=220,
                disabled=True,
                label_visibility="collapsed",
            )

        with st.expander("Hardware y modelos", expanded=False):
            st.caption(
                f"Map-Reduce: **{MAP_WORKERS}** hilos · {PERFIL_HARDWARE} · "
                f"`OLLAMA_NUM_PARALLEL={MAP_WORKERS}`"
            )
            roles = resumen_roles()
            st.caption(
                "**Enrutador:** "
                f"Director `{roles['Director'].split(':')[0]}` · "
                f"Juez `{roles['Juez Supremo'].split(':')[0]}` · "
                f"Ingeniero `{roles['Ingeniero'].split(':')[0]}`"
            )

        with st.expander("Fragmentos del manual", expanded=False):
            if os.path.isdir(MANUAL_V2_DIR):
                for archivo, meta in MANUAL_ZONAS.items():
                    ruta = os.path.join(MANUAL_V2_DIR, archivo)
                    if os.path.exists(ruta):
                        sistema_modulo_activo(archivo, meta["titulo"])

        try:
            lex = _cargar_lexicon()
            if lex.tiene_mapeos() or os.path.exists(lex.GLOSARIO_PATH):
                with st.expander("Lexicón aprendido", expanded=False):
                    st.caption(
                        f"`{lex.GLOSARIO_ARCHIVO}` · {len(lex.listar_mapeos())} mapeo(s)."
                    )
                    if st.button(
                        "Refactorizar manual (barrido)",
                        use_container_width=True,
                        key="btn_refactor_lex_sidebar",
                    ):
                        try:
                            n = lex.refactorizar_manual()
                            if n:
                                sistema_bloque_estado(
                                    "Glosario aplicado",
                                    f"Barrido completado en {n} archivo(s).",
                                )
                            else:
                                sistema_bloque_estado(
                                    "Sin cambios",
                                    "Manual ya coherente con el glosario.",
                                    variante="warn",
                                )
                        except OSError as exc:
                            st.error(f"No se pudo refactorizar: {exc}")
        except (ImportError, AttributeError):
            pass


def render_edificio() -> None:
    cargar_extensiones()
    ensure_manual_v2_structure()
    st.subheader("El Edificio")
    st.caption("Fragmentos zonificados en `manual_v2/` (pirámide: raíz → subtemas)")

    lex = _cargar_lexicon()

    for titulo, ruta in (
        (lex.GLOSARIO_ARCHIVO, lex.GLOSARIO_PATH),
        (lex.INSTRUCCIONES_ARCHIVO, lex.INSTRUCCIONES_PATH),
    ):
        if os.path.exists(ruta) and (lex.tiene_mapeos() or titulo == lex.GLOSARIO_ARCHIVO):
            with st.expander(f"{ICON_LEX} {titulo} · Lexicón", expanded=False):
                with open(ruta, "r", encoding="utf-8") as f:
                    st.markdown(f.read())

    raices = sorted(
        (a, m)
        for a, m in MANUAL_ZONAS.items()
        if "/" not in a.replace("\\", "/") and not a.startswith("00_")
    )
    subtemas_por_padre: dict[str, list[tuple[str, dict]]] = {}
    for archivo, meta in MANUAL_ZONAS.items():
        if "/" in archivo.replace("\\", "/"):
            padre = meta.get("padre") or archivo.split("/")[0]
            subtemas_por_padre.setdefault(padre, []).append((archivo, meta))

    for archivo, meta in raices:
        hijos = subtemas_por_padre.pop(archivo, [])
        titulo = f"{ICON_RAIZ} {meta['titulo']}" if hijos else f"{ICON_ARCHIVO} {meta['titulo']}"
        with st.expander(f"{titulo} (`{archivo}`)", expanded=False):
            st.markdown(read_zona(archivo))
            for sub_archivo, sub_meta in sorted(hijos, key=lambda x: x[0]):
                st.markdown(f"**{ICON_ARCHIVO} {sub_meta['titulo']}** (`{sub_archivo}`)")
                st.markdown(read_zona(sub_archivo))

    for padre, hijos in sorted(subtemas_por_padre.items()):
        with st.expander(f"{ICON_SUBTEMA} Subtemas · `{padre}/`", expanded=False):
            for sub_archivo, sub_meta in sorted(hijos, key=lambda x: x[0]):
                st.markdown(f"**{sub_meta['titulo']}** (`{sub_archivo}`)")
                st.markdown(read_zona(sub_archivo))

    st.divider()

    col_preview, col_download = st.columns(2)
    with col_preview:
        if st.button("Generar Vista Previa", type="primary", use_container_width=True):
            st.session_state.manual_compilado = compilar_manual()
            st.session_state.mostrar_vista_previa = True
            st.rerun()

    with col_download:
        if st.session_state.manual_compilado:
            st.download_button(
                "Descargar Markdown compilado",
                data=st.session_state.manual_compilado,
                file_name="manual_compilado.md",
                mime="text/markdown",
                use_container_width=True,
            )

    if st.session_state.mostrar_vista_previa and st.session_state.manual_compilado:
        st.markdown("### Vista Previa Compilada")
        st.markdown(st.session_state.manual_compilado)


def _mostrar_reporte_auditoria(
    reporte: str,
    *,
    sin_cambios: bool = False,
) -> None:
    """Muestra el reporte sin st.markdown (evita crash DOM con HTML del LLM)."""
    if sin_cambios or reporte.strip().startswith("## ✅ Sincronización Perfecta"):
        st.success("**Sincronización Perfecta — Sin conflictos.** Manual coherente; no hay fusiones pendientes.")
        with st.expander("Detalle técnico del Auditor (opcional)", expanded=False):
            st.text_area(
                "Reporte de auditoría",
                value=reporte,
                height=180,
                disabled=True,
                label_visibility="collapsed",
            )
        return
    st.markdown("### Reporte de Cambios (La Auditoría)")
    lineas = max(12, min(28, reporte.count("\n") + 2))
    st.text_area(
        "Reporte de auditoría",
        value=reporte,
        height=lineas * 22,
        disabled=True,
        label_visibility="collapsed",
    )


PIPELINE_FASES = (
    "Tubería Map-Reduce · Carnicero → Ensamblador → Analista de Guardia",
    "Arquitecto · Juez validador (ChromaDB + pasaporte)",
    "Auditoría · deduplicación + reporte de cambios",
    "Sincronización manual_v2/",
)


def _registrar_contexto_ingesta(texto: str) -> None:
    """Columna 2 — cursor temporal antes del triage."""
    _persistir_entrada_cruda(texto)
    from memoria_temporal import registrar_contexto_pegado, registrar_contexto_unidad

    ctx = st.session_state.get("cola_contexto") or {}
    if ctx.get("fuente"):
        cursor = registrar_contexto_unidad(
            texto=texto,
            fuente=str(ctx.get("fuente") or "documento"),
            indice=int(ctx.get("indice") or 0),
            total=int(ctx.get("total") or 0),
        )
    else:
        cursor = registrar_contexto_pegado(texto)
    _append_licuadora_log(f"[TEMPORAL] {formatear_linea_temporal(cursor)}")


def _render_tribunal_resolucion(*, inline: bool = False) -> None:
    pendientes = listar_pendientes(15)
    if not pendientes:
        if inline:
            st.caption("Sin tickets pendientes.")
        return

    def _cuerpo() -> None:
        from tribunal_conflictos import listar_pendientes as _lp

        pendientes_local = _lp(30)
        if not pendientes_local:
            st.caption("Sin tickets pendientes.")
            return
        st.caption(
            "La explicación del choque está en **Vista Monarca** (arriba). "
            "Aquí solo repetimos los botones por si necesitas resolver desde abajo."
        )
        for t in pendientes_local:
            tid = str(t.get("id") or "")
            notas = st.text_input(
                "Notas de resolución",
                key=f"tribunal_notas_{tid}",
                placeholder="Matiz, excepción o contexto…",
                label_visibility="collapsed",
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                if st.button(
                    "Derogar A",
                    key=f"trib_derogar_{tid}",
                    type="primary",
                    use_container_width=True,
                ):
                    res = resolver_ticket(tid, DECISION_DEROGAR_A, notas=notas)
                    if res.get("ok"):
                        programar_entrada_licuadora(res.get("texto_promover", ""))
                        promo = dict(res.get("promocion_tribunal") or {})
                        uid = st.session_state.get("cola_unidad_id")
                        if uid:
                            promo["cola_unidad_id"] = uid
                            liberar_espera_humana_a_pendiente(str(uid))
                        st.session_state.promocion_tribunal = promo
                        st.session_state.cola_contexto = {}
                        st.session_state.ejecutivo_msg_pasajero = res.get("mensaje", "Ticket resuelto.")
                    else:
                        st.session_state.ejecutivo_msg_pasajero = res.get("error", "Error al resolver.")
                    st.session_state.consejero_debe_analizar = True
                    st.rerun()
            with c2:
                if st.button(
                    "Descartar B",
                    key=f"trib_descartar_{tid}",
                    use_container_width=True,
                ):
                    res = resolver_ticket(tid, DECISION_DESCARTAR_B, notas=notas)
                    st.session_state.ejecutivo_msg_pasajero = res.get(
                        "mensaje", res.get("error", "Ticket resuelto.")
                    )
                    st.session_state.consejero_debe_analizar = True
                    st.rerun()
            with c3:
                if st.button(
                    "Excepción",
                    key=f"trib_excepcion_{tid}",
                    use_container_width=True,
                ):
                    res = resolver_ticket(tid, DECISION_EXCEPCION, notas=notas)
                    st.session_state.ejecutivo_msg_pasajero = res.get(
                        "mensaje", res.get("error", "Ticket resuelto.")
                    )
                    st.session_state.consejero_debe_analizar = True
                    st.rerun()
            st.divider()

    if inline:
        _cuerpo()
    else:
        with st.expander("Tribunal · Resolver conflictos", expanded=False):
            _cuerpo()


def _contar_bloques_sync_codice(sync_resultados: list | None) -> int:
    """Bloques efectivamente escritos en manual_v2/ (producción)."""
    total = 0
    for item in sync_resultados or []:
        if item.get("accion") == "SINCRONIZADO":
            total += int(item.get("bloques") or 0)
    return total


def _mensaje_fin_cola(*, rafaga: bool) -> str:
    res = resumen_cola()
    procesadas = int(res.get("completadas") or 0)
    sandbox = int(st.session_state.get("cola_sandbox_compostera") or 0)
    escritas = int(st.session_state.get("cola_escritas_codice") or 0)
    guardar = int(st.session_state.get("cola_semillas_guardar") or 0)
    anidar = int(st.session_state.get("cola_consolidaciones_anidar") or 0)
    fusion = int(st.session_state.get("cola_fusiones_v2") or 0)
    resumen = (
        f"Unidades procesadas: {procesadas} | "
        f"Sandbox/Compostera: {sandbox} "
        f"(GUARDAR={guardar}, ANIDAR={anidar}, FUSIONAR_V2={fusion}) | "
        f"Códice: {escritas}"
    )
    if rafaga:
        return f"Modo ráfaga completado — {resumen}."
    return f"Cola completada — {resumen}."


def _cola_actualizar_enrutamiento_ejecutado(ideas: list[dict]) -> None:
    """Guarda el enrutamiento V5 real de la tubería (post Filtro 2)."""
    for idea in ideas or []:
        enrut = idea.get("enrutamiento_v5")
        if not enrut:
            continue
        enrut = dict(enrut)
        st.session_state.cola_enrutamiento_ejecutado = enrut
        ctx = dict(st.session_state.get("cola_contexto") or {})
        meta = dict(ctx.get("meta_pre_digestor") or {})
        meta["enrutamiento_v5"] = enrut
        idea_meta = dict(idea.get("meta_pre_digestor") or {})
        if idea.get("bypass_consenso_v4") or idea_meta.get("bypass_consenso_v4"):
            meta["bypass_consenso_v4"] = True
        if idea.get("regla_cerrada_autorizada") or idea_meta.get("regla_cerrada_autorizada"):
            meta["regla_cerrada_autorizada"] = True
        if idea.get("idea_estrategica_madura") or idea_meta.get("idea_estrategica_madura"):
            meta["idea_estrategica_madura"] = True
        if enrut.get("idea_estrategica_madura"):
            meta["idea_estrategica_madura"] = True
        ctx["meta_pre_digestor"] = meta
        st.session_state.cola_contexto = ctx
        return


def _cola_capturar_escrituras_fisicas() -> None:
    """Cuenta solo persistencias físicas exitosas (Chroma / manual_v2)."""
    sandbox = 0
    codice = 0
    guardar = 0
    anidar = 0
    fusion_v2 = 0
    for idea in st.session_state.get("ideas_etiquetadas") or []:
        if idea.get("modo_brainstorm"):
            acc = str(idea.get("accion_sandbox") or "").upper()
            if acc == "GUARDAR":
                sandbox += 1
                guardar += 1
            elif acc == "ANIDAR":
                sandbox += 1
                anidar += 1
            elif acc in ("FUSIONAR_V2", "FUSIONAR"):
                sandbox += 1
                fusion_v2 += 1
    for r in st.session_state.get("archivo_resultados") or []:
        acc = str(r.get("accion") or "").upper()
        if acc not in ("GUARDAR", "FUSIONAR", "REEMPLAZAR", "ANIDAR", "EVOLUCIONAR"):
            continue
        if str(r.get("zona") or "").lower() == "sandbox":
            sandbox += 1
            if acc == "GUARDAR":
                guardar += 1
            elif acc == "ANIDAR":
                anidar += 1
            elif acc in ("FUSIONAR", "FUSIONAR_V2", "EVOLUCIONAR"):
                fusion_v2 += 1
        else:
            codice += 1
    codice += _contar_bloques_sync_codice(st.session_state.get("sync_resultados"))
    st.session_state.cola_escrituras_unidad = {"sandbox": sandbox, "codice": codice}
    st.session_state.cola_escrituras_detalle = {
        "guardar": guardar,
        "anidar": anidar,
        "fusion_v2": fusion_v2,
    }


def _cola_registrar_destino_unidad() -> None:
    """Acumula métricas binarias tras escritura física confirmada."""
    esc = dict(st.session_state.get("cola_escrituras_unidad") or {})
    det = dict(st.session_state.get("cola_escrituras_detalle") or {})
    sandbox = int(esc.get("sandbox") or 0)
    codice = int(esc.get("codice") or 0)
    if sandbox:
        st.session_state.cola_sandbox_compostera = (
            int(st.session_state.get("cola_sandbox_compostera") or 0) + sandbox
        )
        st.session_state.cola_semillas_guardar = (
            int(st.session_state.get("cola_semillas_guardar") or 0)
            + int(det.get("guardar") or 0)
        )
        st.session_state.cola_consolidaciones_anidar = (
            int(st.session_state.get("cola_consolidaciones_anidar") or 0)
            + int(det.get("anidar") or 0)
        )
        st.session_state.cola_fusiones_v2 = (
            int(st.session_state.get("cola_fusiones_v2") or 0)
            + int(det.get("fusion_v2") or 0)
        )
    if codice:
        st.session_state.cola_escritas_codice = (
            int(st.session_state.get("cola_escritas_codice") or 0) + codice
        )
    st.session_state.cola_escrituras_unidad = {"sandbox": 0, "codice": 0}
    st.session_state.cola_escrituras_detalle = {"guardar": 0, "anidar": 0, "fusion_v2": 0}
    st.session_state.pop("cola_enrutamiento_ejecutado", None)


def _cola_marcar_error_si_activa(mensaje: str) -> None:
    uid = st.session_state.get("cola_unidad_id")
    if uid:
        marcar_error(str(uid), mensaje)
        st.session_state.cola_unidad_id = ""


def _cola_marcar_espera_humana_si_activa(ticket: dict | None, motivo: str = "") -> None:
    uid = st.session_state.get("cola_unidad_id")
    if not uid:
        return
    tid = str((ticket or {}).get("id") or "")
    marcar_espera_humana(str(uid), tid, motivo=motivo)
    st.session_state.tribunal_ticket_ultimo = dict(ticket or {})
    st.session_state.cola_unidad_id = ""


def _archivo_tiene_conflicto_tribunal(resultados: list | None) -> bool:
    return any(
        r.get("accion") == "CONFLICTO_TRIBUNAL" for r in (resultados or [])
    )


def _primer_ticket_conflicto_arquitecto(resultados: list | None) -> dict:
    for r in resultados or []:
        if r.get("accion") == "CONFLICTO_TRIBUNAL":
            return dict(r.get("ticket") or {})
    return {}


def _pipeline_en_conflicto_tribunal() -> bool:
    ideas = st.session_state.get("ideas_etiquetadas") or []
    if any(i.get("modo_conflicto") for i in ideas):
        return True
    return _archivo_tiene_conflicto_tribunal(
        st.session_state.get("archivo_resultados")
    )


def _cola_finalizar_unidad_ok() -> None:
    uid = st.session_state.get("cola_unidad_id")
    if not uid:
        return
    marcar_completado(str(uid))
    st.session_state.cola_unidad_id = ""
    res = resumen_cola()
    if st.session_state.get("cola_modo_rafaga"):
        _append_licuadora_log(
            f"[COLA-RAFAGA] Unidad OK · {res['completadas']}/{res['total']} · "
            f"{res['pendientes']} pendiente(s) · "
            f"Sandbox={int(st.session_state.get('cola_sandbox_compostera') or 0)} · "
            f"Códice={int(st.session_state.get('cola_escritas_codice') or 0)}"
        )
        return
    extra = (
        f" Cola: {res['pendientes']} unidad(es) restante(s)."
        if res["pendientes"]
        else " Cola de documento completada."
    )
    prev = st.session_state.get("mensaje_auditoria") or ""
    st.session_state.mensaje_auditoria = (prev + extra).strip()


def _meta_pre_digestor_sesion() -> dict:
    ctx = dict(st.session_state.get("cola_contexto") or {})
    return dict(ctx.get("meta_pre_digestor") or {})


def _purgar_texto_pre_auditor() -> None:
    """Purga fantasmas conversacionales antes del Auditor y del contrato."""
    from prompts.escriba_ensamblador import sanitizar_texto_track_a

    meta = _meta_pre_digestor_sesion()
    txt = str(st.session_state.get("texto_procesado_ultimo") or "")
    if txt.strip():
        st.session_state.texto_procesado_ultimo = sanitizar_texto_track_a(
            txt, meta_pre_digestor=meta
        )
    ideas = list(st.session_state.get("ideas_etiquetadas") or [])
    if not ideas:
        return
    purgadas: list[dict] = []
    for idea in ideas:
        fix = dict(idea)
        t = str(fix.get("texto") or "")
        if t.strip():
            fix["texto"] = sanitizar_texto_track_a(t, meta_pre_digestor=meta)
        purgadas.append(fix)
    st.session_state.ideas_etiquetadas = purgadas


def _omitir_consejo_auditoria_ligera() -> bool:
    """Track A validado sin conflicto explícito → sin Obreros/Supervisor."""
    if any(i.get("modo_brainstorm") for i in (st.session_state.ideas_etiquetadas or [])):
        return False
    if _archivo_tiene_conflicto_tribunal(st.session_state.get("archivo_resultados")):
        return False
    if any(i.get("modo_conflicto") for i in (st.session_state.ideas_etiquetadas or [])):
        return False
    meta = _meta_pre_digestor_sesion()
    if not meta.get("masticador_v4"):
        return False
    enrut = dict(st.session_state.get("cola_enrutamiento_ejecutado") or {})
    if enrut.get("destino_preferente") == "compostera":
        return False
    if enrut.get("requiere_revision_s2") or enrut.get("corregido_por_contenido"):
        return False
    ideas = st.session_state.get("ideas_etiquetadas") or []
    bypass = bool(
        meta.get("bypass_consenso_v4")
        or meta.get("atajo_codigo_operativo")
        or any(i.get("bypass_consenso_v4") for i in ideas)
    )
    if not bypass:
        idea_meta = next(
            (dict(i.get("meta_pre_digestor") or {}) for i in ideas if i.get("meta_pre_digestor")),
            {},
        )
        bypass = bool(idea_meta.get("bypass_consenso_v4"))
    if bypass:
        return True
  # V5 firme a Códice sin amarillos S2 ni corrección por contenido → auditoría ligera.
    if enrut.get("destino_preferente") == "codice" and not enrut.get("hint_lluvia_compostera"):
        return True
    return False


def _flush_rafaga_sync_buffer(*, reportar: Callable[[str], None] | None = None) -> None:
    buf = list(st.session_state.get("rafaga_sync_buffer") or [])
    if not buf:
        return
    if reportar:
        reportar(f"[SYNC] Ráfaga — consolidando {len(buf)} bloque(s) al manual…")
    try:
        st.session_state.sync_resultados = sincronizar_manual_v2(buf)
    except requests.exceptions.Timeout:
        st.session_state.sync_resultados = []
        if reportar:
            reportar("[SYNC] Timeout — ChromaDB quedó actualizado.")
    except requests.exceptions.RequestException as exc:
        st.session_state.sync_resultados = []
        if reportar:
            reportar(f"[SYNC] Error: {exc}")
    except OSError as exc:
        st.session_state.sync_resultados = []
        if reportar:
            reportar(f"[SYNC] Error de escritura: {exc}")
    st.session_state.rafaga_sync_buffer = []


def _detener_modo_rafaga(motivo: str = "") -> None:
    base = str(st.session_state.get("caja_negra_rafaga_base") or "").strip()
    if base:
        from puente_cursor import finalizar_reporte_rafaga_caja_negra

        finalizar_reporte_rafaga_caja_negra(dict(st.session_state), base=base)
        st.session_state.caja_negra_ultimo_base = base
    _flush_rafaga_sync_buffer(reportar=_append_licuadora_log)
    st.session_state.cola_modo_rafaga = False
    st.session_state.caja_negra_rafaga_base = ""
    if motivo:
        _append_licuadora_log(f"[COLA-RAFAGA] Detenido · {motivo}")


def _intentar_siguiente_cola_automatica() -> bool:
    """
    Modo ráfaga: arranca la siguiente unidad sin clic del Monarca.
    Solo se invoca tras corrida OK; el Tribunal frena antes de llamar aquí.
    """
    if not st.session_state.get("cola_modo_rafaga"):
        return False
    if resumen_tribunal().get("pendientes", 0) > 0:
        _detener_modo_rafaga("Tribunal pendiente")
        return False
    if hay_espera_humana():
        _detener_modo_rafaga("Espera humana — Tribunal")
        return False

    res = resumen_cola()
    pendientes = int(res.get("pendientes") or 0)
    if pendientes <= 0:
        _detener_modo_rafaga()
        st.session_state.mensaje_auditoria = _mensaje_fin_cola(rafaga=True)
        st.session_state.consejero_debe_analizar = True
        return False

    unidad = siguiente_pendiente()
    if not unidad:
        return False

    ollama_ok, ollama_msg = check_ollama_connection()
    if not ollama_ok:
        _detener_modo_rafaga(ollama_msg)
        st.session_state.mensaje_auditoria = ollama_msg
        return False

    _iniciar_procesamiento_cola(unidad, res)
    _append_licuadora_log(
        f"[COLA-RAFAGA] Auto · unidad {unidad['indice']}/{unidad['total']} · "
        f"{pendientes} restante(s)"
    )
    return True


def _actualizar_temporizador_paso(paso: str, *, prefijo: str = "pipeline") -> None:
    """Reinicia reloj de paso cuando cambia la traza; mantiene reloj total."""
    key_ant = f"{prefijo}_paso_anterior"
    key_paso_ts = f"{prefijo}_paso_inicio_ts"
    key_total_ts = f"{prefijo}_inicio_ts"
    if not float(st.session_state.get(key_total_ts) or 0):
        st.session_state[key_total_ts] = time.time()
    anterior = str(st.session_state.get(key_ant) or "")
    if paso != anterior:
        st.session_state[key_ant] = paso
        st.session_state[key_paso_ts] = time.time()
    elif not float(st.session_state.get(key_paso_ts) or 0):
        st.session_state[key_paso_ts] = time.time()


def _ts_temporizador_pipeline() -> tuple[float | None, float | None]:
    total = float(st.session_state.get("pipeline_inicio_ts") or 0)
    paso = float(st.session_state.get("pipeline_paso_inicio_ts") or 0)
    return (total or None, paso or None)


def _persistir_entrada_cruda(texto: str) -> None:
    """Guarda el pegado original antes de reruns que no renderizan el textarea."""
    crudo = (texto or "").strip()
    if crudo:
        st.session_state.entrada_cruda_ultima = crudo


def _reset_estado_auditor_unidad() -> None:
    """Evita que Track B arrastre reportes del Track A de la unidad anterior."""
    from estado_unidad import reset_estado_unidad

    reset_estado_unidad()


def _reset_marcadores_corrida() -> None:
    st.session_state.ultimo_error_trace = ""
    st.session_state.ultimo_buzon_tipo = ""
    st.session_state.buzon_listo = False
    st.session_state.pipeline_reingesta_absorbida = False
    st.session_state.alerta_codigo_incompleto = False
    st.session_state.pop("caja_negra_ultima_unidad_volcada", None)
    _reset_estado_auditor_unidad()


def _lote_es_reingesta_absorbida(resultados: list | None) -> bool:
    """True si todos los bloques fueron OMITIDOS por duplicidad vectorial."""
    if not resultados:
        return False
    return all(
        r.get("accion") == "OMITIDO" and r.get("reingesta_absorbida")
        for r in resultados
    )


def _decorar_paso_reingesta(paso: str) -> str:
    """Prefija [REINGESTA] cuando el flujo aborta limpiamente por duplicidad vectorial."""
    p = (paso or "").strip()
    if not p or p.startswith("[REINGESTA]"):
        return p
    low = p.lower()
    if (
        "reingesta absorbida" in low
        or ("omitido" in low and "duplicado" in low)
        or ("omitido" in low and "sim=" in low)
    ):
        return f"[REINGESTA] {p}"
    return p


def _iniciar_procesamiento_cola(unidad: dict, res: dict) -> None:
    """Arranca pipeline para una unidad de cola (orden cronológico preservado)."""
    from cola_ingesta import construir_meta_cola
    from estado_unidad import reset_estado_unidad

    ctx = construir_meta_cola(unidad, res)
    reset_estado_unidad(on_progreso=None, meta_cola=ctx)
    st.session_state.cola_unidad_id = unidad["id"]
    st.session_state.cola_contexto = ctx
    marcar_procesando(str(unidad["id"]))
    _reset_marcadores_corrida()
    from validacion_codigo import (
        MENSAJE_FORMATO_IRRECONOCIBLE,
        MENSAJE_HUD,
        detectar_codigo_incompleto_en_origen,
        detectar_metadatos_pipeline_reingestados,
    )

    from maletin_efimero import resolver_desde_cola

    ctx_incompleto = {
        "unidad_id": unidad["id"],
        "id": unidad["id"],
        "texto_crudo_unidad": unidad.get("texto_crudo_unidad") or "",
        "codigo_puro_extraido": unidad.get("codigo_puro_extraido") or "",
    }
    codigo_col = resolver_desde_cola(ctx_incompleto)
    incompleto, _ = detectar_codigo_incompleto_en_origen(codigo_col)
    st.session_state.alerta_codigo_incompleto = incompleto

    if detectar_metadatos_pipeline_reingestados(unidad.get("texto") or ""):
        _append_licuadora_log(
            f"{MENSAJE_FORMATO_IRRECONOCIBLE} Metadatos pipeline en unidad — esperar Compostera."
        )
    _persistir_entrada_cruda(unidad["texto"])
    programar_entrada_licuadora(unidad["texto"])
    st.session_state.pipeline_fase = 1
    st.session_state.licuadora_log = []
    st.session_state.pipeline_sub_pct = 0.0
    st.session_state.pipeline_paso = ""
    st.session_state.pipeline_detener_solicitado = False
    st.session_state.pipeline_aborto_motivo = ""
    st.session_state.pipeline_fase_al_aborto = 0
    ahora = time.time()
    st.session_state.pipeline_inicio_ts = ahora
    st.session_state.pipeline_paso_inicio_ts = ahora
    st.session_state.pipeline_paso_anterior = ""
    _append_licuadora_log(
        f"[COLA] Unidad {unidad['indice']}/{unidad['total']} · "
        f"{unidad['chars']} chars"
    )
    if incompleto:
        _append_licuadora_log(MENSAJE_HUD)


def _persistir_caja_negra_panel(state: dict | None = None) -> str:
    """Escribe caja negra en disco y actualiza session_state."""
    from puente_cursor import persistir_caja_negra

    snap = state if state is not None else st.session_state
    tipo, path = persistir_caja_negra(snap)
    if path is not None:
        st.session_state.ultimo_buzon_tipo = tipo
        st.session_state.buzon_listo = True
        st.session_state.cursor_puente_activo = True
        _append_licuadora_log(f"[BUZON] Caja negra lista · tipo={tipo}")
    else:
        _append_licuadora_log("[BUZON] No se pudo escribir diagnostico_cursor.md")
    return tipo


def _render_caja_negra_contenido() -> None:
    """Volcado de corrida — sin expander (va dentro de Ingesta + caja negra)."""
    from dashboard_ejecutivo import MSG_BUZON_CORRIDA, construir_payload_ia
    from puente_cursor import (
        DIAGNOSTICO_PATH,
        diagnostico_existe,
        leer_buzon_cursor,
        persistir_caja_negra,
        render_panel_buzon,
    )

    listo = diagnostico_existe() and bool(leer_buzon_cursor().strip())
    tipo_buzon = str(st.session_state.get("ultimo_buzon_tipo") or "")
    if tipo_buzon == "corrida_abortada":
        st.warning(
            "Última corrida **detenida manualmente** — el buzón incluye fase, último paso y traza completa."
        )
    st.caption(
        "Volcado completo de la **última corrida**. Copia todo y pégalo en Cursor o Gemini "
        "para auditar cómo el Analista procesó el texto crudo."
    )
    contenido = leer_buzon_cursor().strip() if listo else ""
    if contenido:
        render_panel_buzon(key_prefix="fragua", inline=True, contenido=contenido)
    else:
        payload = (st.session_state.get("consejero_ultimo_payload") or "").strip()
        if payload:
            st.warning(
                "Hay datos en sesión pero falta el archivo `.md`. "
                "Pulsa **Regenerar caja negra**."
            )
            from sistema_ui import render_boton_copiar

            render_boton_copiar(
                payload,
                key="fragua_copy_json_sesion",
                label="📋 Copiar JSON de sesión (parcial)",
            )
        else:
            st.info(
                "Aún no hay corrida terminada en esta sesión. "
                "Pega texto arriba → **Procesar** → el buzón aparecerá aquí al terminar."
            )

    c1, c2 = st.columns(2)
    with c1:
        if st.button(
            "🔄 Regenerar caja negra",
            key="btn_regenerar_buzon",
            use_container_width=True,
        ):
            snap = st.session_state
            tipo, path = persistir_caja_negra(snap)
            if path is not None:
                st.session_state.ultimo_buzon_tipo = tipo
                st.session_state.buzon_listo = True
                st.session_state.consejero_ultimo_payload = construir_payload_ia(snap)
                st.session_state.ejecutivo_msg_pasajero = MSG_BUZON_CORRIDA
            else:
                st.session_state.ejecutivo_msg_pasajero = (
                    "No se pudo escribir diagnostico_cursor.md — revisa permisos de carpeta."
                )
            st.rerun()
    with c2:
        st.caption(f"Archivo: `{DIAGNOSTICO_PATH.name}` · pestaña **La Fragua**")


def _render_ingesta_y_caja_negra(*, pend: dict, pipeline_activo: bool) -> None:
    """Entrada (pegado/archivo) y volcado de corrida — rail derecho, siempre visible."""
    from puente_cursor import diagnostico_existe, leer_buzon_cursor
    from sistema_ui import rail_fragua_ingesta

    listo_buzon = diagnostico_existe() and bool(leer_buzon_cursor().strip())
    badge_partes: list[str] = []
    if pend["cola"]:
        badge_partes.append(f"{pend['cola']} en cola")
    elif pend["promover"]:
        badge_partes.append("¡acción pendiente!")
    elif listo_buzon:
        badge_partes.append("buzón listo")
    badge = " · ".join(badge_partes) if badge_partes else None
    if pend["cola"] or pend["promover"]:
        nivel_badge = "amarillo"
    elif listo_buzon:
        nivel_badge = "azul"
    else:
        nivel_badge = "ninguno"
    titulo = _titulo_con_badge("Ingesta y caja negra", badge, nivel=nivel_badge)

    with rail_fragua_ingesta():
        import html as html_mod

        st.markdown(
            f'<p class="fragua-rail-titulo">{html_mod.escape(titulo)}</p>',
            unsafe_allow_html=True,
        )
        st.caption("Pega o sube texto · procesa · copia el buzón para Cursor/Gemini.")
        st.markdown('<p class="fragua-rail-subtitulo">Entrada</p>', unsafe_allow_html=True)
        _render_entrada_ingesta(pipeline_activo=pipeline_activo, compacto=True)
        st.divider()
        st.markdown('<p class="fragua-rail-subtitulo">Caja negra</p>', unsafe_allow_html=True)
        _render_caja_negra_contenido()


def _emitir_puente_cursor_error(exc: BaseException, *, fase: int = 0) -> None:
    import traceback

    texto = (st.session_state.get("entrada_licuadora") or "").strip()
    if texto:
        _persistir_entrada_cruda(texto)

    try:
        from puente_cursor import generar_desde_excepcion

        st.session_state.ultimo_error_trace = traceback.format_exc()
        st.session_state.ultimo_buzon_tipo = "error_pipeline"
        generar_desde_excepcion(
            exc,
            state=dict(st.session_state),
            contexto_extra={"fase_pipeline": fase},
        )
        st.session_state.cursor_puente_activo = True
        st.session_state.buzon_listo = True
        _append_licuadora_log("[PUENTE-CURSOR] diagnostico_cursor.md listo · Ctrl+L en Cursor.")
    except OSError:
        pass


def _append_licuadora_log(paso: str) -> None:
    log = list(st.session_state.get("licuadora_log") or [])
    log.append(paso)
    st.session_state.licuadora_log = log[-100:]


def _abortar_pipeline(motivo: str) -> None:
    """Detiene el pipeline, marca cola y vuelca caja negra para auditoría."""
    fase = int(st.session_state.get("pipeline_fase") or 0)
    paso = str(st.session_state.get("pipeline_paso") or "")
    _append_licuadora_log(f"[PIPELINE] Detenido · {motivo}")
    if fase:
        _append_licuadora_log(
            f"[PIPELINE] Interrupción fase {fase}/{len(PIPELINE_FASES)} · "
            f"último paso: {paso[:180] or '—'}"
        )
    st.session_state.pipeline_aborto_motivo = motivo
    st.session_state.pipeline_fase_al_aborto = fase
    st.session_state.ultimo_error_trace = (
        f"Pipeline abortado manualmente.\n"
        f"Fase: {fase} · Motivo: {motivo}\n"
        f"Último paso registrado: {paso or '(sin paso)'}\n"
    )
    _detener_modo_rafaga(motivo)
    es_pausa_manual = "manual" in motivo.lower() or "pausa" in motivo.lower()
    uid = str(st.session_state.get("cola_unidad_id") or "")
    if es_pausa_manual and uid:
        marcar_pendiente(uid)
    else:
        _cola_marcar_error_si_activa(f"Detenido: {motivo}")
    st.session_state.pipeline_fase = 0
    st.session_state.pipeline_sub_pct = 0.0
    st.session_state.pipeline_paso = ""
    st.session_state.pipeline_detener_solicitado = False
    tipo = _persistir_caja_negra_panel()
    st.session_state.mensaje_auditoria = (
        f"Pipeline detenido en fase {fase or '?'}. "
        f"Caja negra lista (`{tipo}`) — rail **Copiar buzón**."
    )
    st.session_state.consejero_debe_analizar = True
    st.session_state.ejecutivo_msg_pasajero = st.session_state.mensaje_auditoria


def _inferir_sub_pct_fase(fase: int, paso: str) -> float:
    """Progreso 0–100 dentro de la fase actual (para rellenar el tramo XP)."""
    p = paso.upper()
    m_frag = re.search(r"FRAGMENTO\s+(\d+)\s*/\s*(\d+)", paso, re.I)
    m_bloque = re.search(r"BLOQUE\s+(\d+)\s*/\s*(\d+)", paso, re.I)

    if fase == 1:
        if m_frag and "DESTILADOR" in p:
            i, t = int(m_frag.group(1)), max(1, int(m_frag.group(2)))
            return 18.0 + (42.0 * i / t)
        if m_frag and "ETIQUETADORA" in p:
            i, t = int(m_frag.group(1)), max(1, int(m_frag.group(2)))
            return 58.0 + (24.0 * i / t)
        if "ENSAMBLADOR" in p:
            return 88.0
        if "ANALISTA" in p or "PASAPORTE" in p:
            return 94.0
        if "TRADUCTOR" in p or "LOGICA_TECNICA" in p:
            return 82.0
        if "CARNICERO" in p:
            return 12.0
        if "SEPARADOR" in p or "LEXICON" in p:
            return 8.0
        if "MAP" in p and "ETIQUETADOR" in p:
            return 55.0
        if "MAP" in p and "DESTILADOR" in p:
            return 16.0
        if "TUBER" in p or "LICUADORA" in p:
            return 4.0
        return 6.0

    if fase == 2:
        if m_bloque:
            i, t = int(m_bloque.group(1)), max(1, int(m_bloque.group(2)))
            return 22.0 + (72.0 * i / t)
        if "CONECTANDO" in p or "EMBEDDINGS" in p:
            return 14.0
        if "LISTO" in p or "PROCESANDO SECUENCIAL" in p:
            return 20.0
        if "COMPLETADO" in p or "LOTE COMPLETADO" in p:
            return 100.0
        if "INICIANDO" in p:
            return 8.0
        return 12.0

    if fase == 3:
        if "PRE-AN" in p or "REDUNDANCIA" in p:
            return 18.0
        if "ÍNDICE" in p or "INDICE" in p:
            return 32.0
        if "OBRERO" in p or "PARALELO" in p:
            return 52.0
        if "SUPERVISOR" in p or "COMPILANDO" in p:
            return 78.0
        if "COMPLETADO" in p or "LOTE COMPLETADO" in p:
            return 100.0
        return 24.0

    if fase == 4:
        if "INTEGRANDO" in p:
            return 45.0
        if "SINCRONIZADO" in p or "OMITIDA" in p:
            return 100.0
        return 25.0

    return 0.0


def _resolver_texto_pipeline() -> str:
    """Texto para el pipeline — fallback si el textarea quedó vacío tras rerun."""
    t = (st.session_state.get("entrada_licuadora") or "").strip()
    if t:
        return t
    ctx = st.session_state.get("cola_contexto") or {}
    for clave in ("texto", "texto_crudo_unidad"):
        v = (ctx.get(clave) or "").strip()
        if v:
            return v
    return (st.session_state.get("entrada_cruda_ultima") or "").strip()


def _encolar_y_arrancar_pegado(texto_crudo: str) -> None:
    """Pre-digestor → cola → fase 1 con feedback visible paso a paso."""
    crudo = (texto_crudo or "").strip()
    n_chars = len(crudo)
    placeholder_hud = st.empty()
    placeholder_traza = st.empty()
    traza_pre: list[str] = []
    st.session_state.pre_digestor_inicio_ts = time.time()
    st.session_state.pre_digestor_paso_inicio_ts = 0.0
    st.session_state.pre_digestor_paso_anterior = ""

    def on_pre(paso: str, pct: float, pendiente: str = "") -> None:
        traza_pre.append(paso)
        _actualizar_temporizador_paso(paso, prefijo="pre_digestor")
        etapa_idx, micro_pct = _inferir_etapa_pre_digestor(paso, pct)
        total_ts, paso_ts = (
            float(st.session_state.get("pre_digestor_inicio_ts") or 0) or None,
            float(st.session_state.get("pre_digestor_paso_inicio_ts") or 0) or None,
        )
        with placeholder_hud.container():
            render_pre_digestor_progreso(
                paso_actual=paso,
                pct=pct,
                pendiente=pendiente,
                traza=None,
                etapa_idx=etapa_idx,
                micro_pct=micro_pct,
                inicio_total_ts=total_ts,
                inicio_paso_ts=paso_ts,
            )
        with placeholder_traza.container():
            render_pipeline_traza_log(traza_pre, max_lineas=12, titulo="Traza pre-digestor")

    try:
        import os

        export_ck = bool(st.session_state.get("export_checkpoint_ui"))
        ck_id = (st.session_state.get("checkpoint_id_ui") or "").strip() or None
        modo_ui = st.session_state.get("modo_ingesta_ui") or "estandar"
        solo_ck = modo_ui == "render" or os.environ.get(
            "MONARCA_SOLO_CHECKPOINT", ""
        ).strip().lower() in ("1", "true", "yes")
        stats = encolar_pegado_manual(
            crudo,
            reemplazar=True,
            on_progreso=on_pre,
            export_checkpoint=export_ck,
            checkpoint_id=ck_id,
            solo_checkpoint=solo_ck,
        )
    except json.JSONDecodeError as exc:
        placeholder_hud.empty()
        placeholder_traza.empty()
        st.error(
            "Pre-digestor falló: Ollama devolvió JSON inválido. "
            f"({exc}) — Pega conversación cruda, no metadatos YAML ni JSON de la caja negra."
        )
        _append_licuadora_log(f"[PRE-DIGESTOR] JSONDecodeError UI: {exc}")
        return
    except ValueError as exc:
        placeholder_hud.empty()
        placeholder_traza.empty()
        st.error(f"Pre-digestor falló: {exc}")
        _append_licuadora_log(f"[PRE-DIGESTOR] ValueError UI: {exc}")
        return
    except Exception as exc:
        placeholder_hud.empty()
        placeholder_traza.empty()
        st.error(f"Pre-digestor falló: {exc}")
        _append_licuadora_log(f"[PRE-DIGESTOR] Error UI: {exc}")
        return

    placeholder_hud.empty()
    placeholder_traza.empty()

    if stats.get("solo_checkpoint"):
        ck = stats.get("checkpoint_id") or (stats.get("pre_digestor") or {}).get(
            "checkpoint_id", ""
        )
        pre = stats.get("pre_digestor") or {}
        if pre.get("ya_completado"):
            st.session_state.mensaje_auditoria = (
                f"Checkpoint `{ck}` ya completado — {pre.get('shards_previos', 0)} fascículo(s)."
            )
            st.info(
                f"Render de referencia ya finalizado (`{ck}`). "
                "Usa modo **Simulación desde checkpoint** para Fase 2."
            )
        else:
            shards = pre.get("unidades", 0)
            st.session_state.mensaje_auditoria = (
                f"Fase 1 (Aduana) completada · checkpoint `{ck}` · {shards} unidad(es) · "
                "pipeline Analista NO iniciado."
            )
            st.success(
                f"Render de referencia guardado en `data/checkpoints/{ck}/` "
                f"({shards} fascículo(s)). Reinicia con el mismo ID para reanudar si se interrumpe."
            )
        _append_licuadora_log(
            f"[UI] Solo checkpoint OK · {n_chars:,} chars → id={ck}"
        )
        st.rerun()
        return

    unidad = siguiente_pendiente()
    if not unidad:
        st.session_state.mensaje_auditoria = (
            "Pre-digestor vacío — revisa el texto pegado."
        )
        st.warning("No se generó ninguna unidad. ¿El pegado tiene contenido?")
        return

    res = resumen_cola()
    rafaga = n_chars >= UMBRAL_DOCUMENTO_MASIVO
    st.session_state.cola_modo_rafaga = rafaga
    if rafaga:
        st.session_state.cola_escritas_codice = 0
        st.session_state.cola_sandbox_compostera = 0
        st.session_state.cola_semillas_guardar = 0
        st.session_state.cola_consolidaciones_anidar = 0
        st.session_state.cola_fusiones_v2 = 0
        from track_b_incubacion import limpiar_buffer_rafaga_compostera

        limpiar_buffer_rafaga_compostera()
        from puente_cursor import nuevo_base_caja_negra_rafaga

        st.session_state.caja_negra_rafaga_base = nuevo_base_caja_negra_rafaga()
        st.session_state.caja_negra_ultimo_base = st.session_state.caja_negra_rafaga_base
        st.session_state.rafaga_sync_buffer = []
    _iniciar_procesamiento_cola(unidad, res)
    reduccion = (stats.get("pre_digestor") or {}).get("reduccion_pct", 0)
    modo_txt = "ráfaga" if rafaga else "manual"
    st.session_state.mensaje_auditoria = (
        f"Pre-digestor · −{reduccion}% peso muerto · "
        f"unidad {unidad['indice']}/{unidad['total']} · modo {modo_txt} · "
        f"pipeline fase 1/4 iniciada."
    )
    _append_licuadora_log(
        f"[UI] Procesar OK · {n_chars:,} chars crudo → "
        f"{unidad['chars']:,} digeridos · atajo="
        f"{((stats.get('pre_digestor') or {}).get('atajo_codigo_operativo'))}"
    )
    st.rerun()


def _encolar_desde_checkpoint_y_arrancar(
    checkpoint_id: str,
    *,
    limite: int | None = None,
    offset: int = 0,
) -> None:
    """Simulación — fascículos en disco → cola → pipeline (V5 sin re-masticar)."""
    cid = (checkpoint_id or "").strip()
    if not cid:
        st.warning("Selecciona o escribe un ID de checkpoint.")
        return

    placeholder_hud = st.empty()
    placeholder_traza = st.empty()
    traza_pre: list[str] = []

    def on_pre(paso: str, pct: float, pendiente: str = "") -> None:
        traza_pre.append(paso)
        with placeholder_hud.container():
            st.progress(min(1.0, pct / 100.0), text=paso[:120])
        with placeholder_traza.container():
            render_pipeline_traza_log(traza_pre, max_lineas=10, titulo="Traza simulación")

    try:
        stats = encolar_desde_checkpoint(
            cid,
            limite=limite,
            offset=offset,
            reemplazar=True,
            on_progreso=on_pre,
        )
    except FileNotFoundError as exc:
        placeholder_hud.empty()
        placeholder_traza.empty()
        st.error(f"Checkpoint no encontrado: {exc}")
        return
    except Exception as exc:
        placeholder_hud.empty()
        placeholder_traza.empty()
        st.error(f"Error cargando checkpoint: {exc}")
        return

    placeholder_hud.empty()
    placeholder_traza.empty()
    if stats.get("error"):
        st.warning(f"No se encolaron fascículos ({stats.get('error')}).")
        return

    unidad = siguiente_pendiente()
    if not unidad:
        st.warning("Checkpoint vacío — sin fascículos en el rango solicitado.")
        return

    res = resumen_cola()
    st.session_state.cola_modo_simulacion = True
    st.session_state.sim_checkpoint_activo = cid
    _iniciar_procesamiento_cola(unidad, res)
    st.session_state.mensaje_auditoria = (
        f"Simulación · checkpoint `{cid}` · "
        f"{stats.get('encoladas', 0)} fascículo(s) · pipeline V5 (sin Aduana)."
    )
    _append_licuadora_log(
        f"[SIM-CHECKPOINT] {cid} · {stats.get('encoladas')} unidad(es) · "
        f"offset={offset} limite={limite}"
    )
    st.rerun()


def _listar_checkpoints_ui() -> list[dict]:
    try:
        from staging_checkpoint import listar_checkpoints

        return listar_checkpoints()
    except Exception:
        return []


def _render_progreso_cola(*, fase_pipeline: int = 0) -> None:
    """Barra de avance global de la cola (modo ráfaga o manual)."""
    res = resumen_cola()
    total = int(res.get("total") or 0)
    if total <= 0:
        return
    hechas = int(res.get("completadas") or 0)
    pendientes = int(res.get("pendientes") or 0)
    ratio = min(1.0, hechas / max(1, total))
    rafaga = bool(st.session_state.get("cola_modo_rafaga"))
    titulo = "Modo ráfaga" if rafaga else "Cola de ingesta"
    st.progress(
        ratio,
        text=(
            f"{titulo} · {hechas}/{total} unidades · "
            f"{pendientes} pendiente(s)"
        ),
    )
    ctx = st.session_state.get("cola_contexto") or {}
    if st.session_state.get("alerta_codigo_incompleto"):
        from validacion_codigo import MENSAJE_HUD

        st.markdown(
            f'<div class="monarca-alerta-codigo-incompleto">{MENSAJE_HUD}</div>',
            unsafe_allow_html=True,
        )
    if fase_pipeline in (1, 2, 3, 4) and ctx.get("indice"):
        paso = str(st.session_state.get("pipeline_paso") or "").strip()
        extra = f" · `{paso[:120]}`" if paso else ""
        st.caption(
            f"Procesando unidad **{ctx['indice']}/{ctx.get('total', '?')}** — "
            f"fase **{fase_pipeline}/4**{extra}"
        )
    elif fase_pipeline in (1, 2, 3, 4):
        paso = str(st.session_state.get("pipeline_paso") or "").strip()
        if paso:
            st.caption(f"Fase **{fase_pipeline}/4** · `{paso[:140]}`")
    elif rafaga and pendientes > 0 and fase_pipeline == 0:
        st.caption("Ráfaga en curso: la siguiente unidad arranca sola…")


def _refresh_pipeline_hud_live(
    live: Any,
    fase: int,
    *,
    paso: str | None = None,
    sub_pct: float | None = None,
    traza_live: Any | None = None,
    completado: bool = False,
) -> None:
    """Repinta barra XP + traza durante ejecución bloqueante (mismo run Streamlit)."""
    if live is None:
        return
    paso_ui = (
        paso
        if paso is not None
        else str(st.session_state.get("pipeline_paso") or PIPELINE_FASES[fase - 1])
    )
    sub = (
        sub_pct
        if sub_pct is not None
        else float(st.session_state.get("pipeline_sub_pct") or 0)
    )
    total_ts, paso_ts = _ts_temporizador_pipeline()
    with live.container():
        if st.session_state.get("alerta_codigo_incompleto"):
            from validacion_codigo import MENSAJE_HUD

            st.markdown(
                f'<div class="monarca-alerta-codigo-incompleto">{MENSAJE_HUD}</div>',
                unsafe_allow_html=True,
            )
        render_pipeline_progreso(
            fase,
            PIPELINE_FASES,
            sub_pct=sub,
            paso_reciente=paso_ui,
            completado=completado,
            inicio_total_ts=total_ts,
            inicio_paso_ts=paso_ts,
        )
    if traza_live is not None:
        traza = list(st.session_state.get("licuadora_log") or [])
        ctx = st.session_state.get("cola_contexto") or {}
        titulo_traza = "Traza en vivo"
        if ctx.get("indice"):
            titulo_traza = (
                f"Traza · unidad {ctx.get('indice')}/{ctx.get('total', '?')}"
            )
        with traza_live.container():
            render_pipeline_traza_log(traza, titulo=titulo_traza)


def _render_pipeline_hud(
    fase_actual: int,
    *,
    sub_pct: float = 0.0,
    paso_reciente: str = "",
    completado: bool = False,
) -> None:
    hud_col, stop_col = st.columns([5, 1], gap="small")
    total_ts, paso_ts = _ts_temporizador_pipeline()
    with hud_col:
        render_pipeline_progreso(
            fase_actual,
            PIPELINE_FASES,
            sub_pct=sub_pct,
            paso_reciente=paso_reciente,
            completado=completado,
            inicio_total_ts=total_ts,
            inicio_paso_ts=paso_ts,
        )
    with stop_col:
        st.markdown('<div style="height:0.35rem"></div>', unsafe_allow_html=True)
        if st.button(
            "⏹ Detener",
            key="btn_detener_pipeline",
            use_container_width=True,
            help="Para al terminar la fase actual (p. ej. una llamada Ollama en curso).",
        ):
            st.session_state.pipeline_detener_solicitado = True
            st.rerun()

    traza = list(st.session_state.get("licuadora_log") or [])
    ctx = st.session_state.get("cola_contexto") or {}
    titulo_traza = "Traza en vivo"
    if ctx.get("indice"):
        titulo_traza = (
            f"Traza · unidad {ctx.get('indice')}/{ctx.get('total', '?')}"
        )
    render_pipeline_traza_log(traza, titulo=titulo_traza)
    st.caption(
        "Reloj **Total** / **Paso** arriba — el paso se reinicia al cambiar la traza. "
        "Si **Paso** supera ~5 min sin nueva línea, puede estar atascado (Ollama). "
        "**Detener** genera caja negra al parar."
    )


def _run_pipeline_fase(
    fase: int,
    texto_crudo: str,
    *,
    live_hud: Any = None,
    live_traza: Any = None,
) -> None:
    """Ejecuta una sola fase del pipeline (un run de Streamlit = un DOM limpio)."""

    def reportar(paso: str) -> None:
        paso = _decorar_paso_reingesta(paso)
        _append_licuadora_log(paso)
        st.session_state.pipeline_sub_pct = _inferir_sub_pct_fase(fase, paso)
        st.session_state.pipeline_paso = paso
        _actualizar_temporizador_paso(paso, prefijo="pipeline")
        _refresh_pipeline_hud_live(
            live_hud,
            fase,
            paso=paso,
            sub_pct=st.session_state.pipeline_sub_pct,
            traza_live=live_traza,
        )

    _refresh_pipeline_hud_live(
        live_hud,
        fase,
        paso=f"[PIPELINE] Iniciando fase {fase}/4…",
        sub_pct=0.0,
        traza_live=live_traza,
    )
    reportar(f"[PIPELINE] Fase {fase}/4 · {PIPELINE_FASES[fase - 1][:72]}…")

    if fase == 1:
        _registrar_contexto_ingesta(texto_crudo)
        reportar("[LICUADORA] Verificando Ollama... OK")
        reportar("[LICUADORA] Tubería Map-Reduce...")
        promocion = st.session_state.get("promocion_tribunal")
        if not isinstance(promocion, dict) or not promocion.get("decision"):
            promocion = None
        ctx_cola = st.session_state.get("cola_contexto") or {}
        meta_cola = ctx_cola if (
            ctx_cola.get("fuente") or ctx_cola.get("codigo_puro_extraido")
        ) else None

        def _snap_enrut_ejecutado(enrut: dict) -> None:
            st.session_state.cola_enrutamiento_ejecutado = dict(enrut)
            ctx = dict(st.session_state.get("cola_contexto") or {})
            meta = dict(ctx.get("meta_pre_digestor") or {})
            meta["enrutamiento_v5"] = dict(enrut)
            ctx["meta_pre_digestor"] = meta
            st.session_state.cola_contexto = ctx

        fragmentos_raw, fragmentos_puros, ideas, texto_procesado = orquestar_tuberia(
            texto_crudo,
            on_progreso=reportar,
            promocion_tribunal=promocion,
            meta_cola=meta_cola,
            on_enrut_ejecutado=_snap_enrut_ejecutado,
        )
        ensamblados = sum(1 for i in ideas if i.get("ensamblado_de", 0) > 1)
        st.session_state.ensamblador_stats = {
            "bloques_salida": len(ideas),
            "grupos_fusionados": ensamblados,
            "fragmentos_raw": len(fragmentos_raw),
        }
        st.session_state.fragmentos_carnicero = fragmentos_raw
        st.session_state.fragmentos_destilados = fragmentos_puros
        st.session_state.ideas_etiquetadas = ideas
        st.session_state.conceptos_codigo = [
            i for i in ideas if i.get("tipo") == "concepto_codigo"
        ]
        st.session_state.texto_procesado_ultimo = texto_procesado
        _cola_actualizar_enrutamiento_ejecutado(ideas)
        ctx_meta = dict((st.session_state.get("cola_contexto") or {}).get("meta_pre_digestor") or {})
        for idea in ideas:
            if ctx_meta and not idea.get("meta_pre_digestor"):
                idea["meta_pre_digestor"] = dict(ctx_meta)
        st.session_state.ideas_etiquetadas = ideas
        if any(i.get("modo_brainstorm") for i in ideas):
            from monarca_pipeline import destilar_para_brainstorm, detectar_platica_pre_codigo

            crudo = texto_crudo.strip()
            ideas_fijas: list[dict] = []
            for idea in ideas:
                fix = dict(idea)
                t = (fix.get("texto") or "").strip()
                if not t or detectar_platica_pre_codigo(t) or detectar_platica_pre_codigo(crudo):
                    fix["texto"] = destilar_para_brainstorm(crudo) or t
                ideas_fijas.append(fix)
            ideas = ideas_fijas
            st.session_state.ideas_etiquetadas = ideas
            st.session_state.texto_procesado_ultimo = ideas[0]["texto"] if ideas else texto_procesado
            archivo = next(
                (i.get("archivo_brainstorm") for i in ideas if i.get("archivo_brainstorm")),
                "00_brainstorming.md",
            )
            st.session_state.modo_brainstorm_ultimo = archivo
        elif any(i.get("modo_conflicto") for i in ideas):
            st.session_state.modo_conflicto_ultimo = ideas[0].get("ticket") or {}
        return

    if fase == 2:
        ideas = st.session_state.ideas_etiquetadas
        if not ideas:
            reportar("[ARQUITECTO] Sin ideas en lote — Chroma omitido.")
            st.session_state.archivo_resultados = []
            st.session_state.pipeline_reingesta_absorbida = False
            return
        if any(i.get("modo_brainstorm") for i in ideas):
            reportar("[TRACK-B] Chroma producción omitido — idea ya en Living Backlog.")
            st.session_state.archivo_resultados = [
                {
                    "accion": i.get("accion_sandbox") or "SANDBOX",
                    "etiqueta": i.get("etiqueta", "#General"),
                    "zona": i.get("zona", "sandbox"),
                    "detalle": i.get("detalle_sandbox") or "Track B — sin sync al Códice.",
                }
                for i in ideas
                if i.get("modo_brainstorm")
            ]
            return
        reportar("[ARQUITECTO] ChromaDB + Juez Bibliotecario...")
        try:
            resultados = procesar_lote(
                ideas,
                on_progreso=reportar,
            )
            st.session_state.archivo_resultados = resultados
            for r in resultados:
                if r.get("accion") != "CONFLICTO_TRIBUNAL":
                    continue
                ticket = dict(r.get("ticket") or {})
                colision = r.get("colision") or {}
                st.session_state.tribunal_ticket_ultimo = ticket
                detalle = (
                    colision.get("razon_conflicto")
                    or colision.get("motivo")
                    or r.get("detalle", "")
                )
                st.session_state.ideas_etiquetadas = [
                    {
                        **dict(idea),
                        "modo_conflicto": True,
                        "ticket": ticket,
                        "detalle_conflicto": detalle,
                    }
                    for idea in ideas
                ]
                break
            reingesta = _lote_es_reingesta_absorbida(resultados)
            st.session_state.pipeline_reingesta_absorbida = reingesta
            if reingesta:
                st.session_state.reporte_sin_cambios = True
                st.session_state.zonas_objetivo = []
                st.session_state.reporte_cambios = ""
                st.session_state.evaluacion_deduplicacion = []
                st.session_state.manual_listo = True
                st.session_state.sync_resultados = []
                reportar(
                    "[REINGESTA] Lote absorbido por duplicidad vectorial — "
                    "Auditoría y Sync omitidos (Códice ya coherente)."
                )
        except RuntimeError as exc:
            st.session_state.archivo_resultados = []
            st.session_state.pipeline_reingesta_absorbida = False
            reportar(f"[ARQUITECTO] Error ChromaDB: {exc}")
        except requests.exceptions.Timeout:
            reportar(
                "[ARQUITECTO] Timeout parcial — bloques reformados por fusión segura."
            )
        return

    if fase == 3:
        ideas_f3 = st.session_state.ideas_etiquetadas or []
        if not ideas_f3 and not (st.session_state.archivo_resultados or []):
            reportar(
                "[AUDITOR] Sin ideas ni bloques Chroma — Consejo LLM omitido."
            )
            st.session_state.evaluacion_deduplicacion = []
            st.session_state.reporte_sin_cambios = True
            st.session_state.zonas_objetivo = []
            st.session_state.reporte_cambios = ""
            st.session_state.manual_listo = True
            st.session_state.mensaje_auditoria = (
                "Sin sustancia extraída — auditoría del Códice omitida."
            )
            return
        if any(i.get("modo_brainstorm") for i in ideas_f3):
            reportar(
                "[TRACK-B] Auditoría pesada omitida — unidad en Compostera "
                "(sin Consejo LLM ni deduplicación del Códice)."
            )
            st.session_state.evaluacion_deduplicacion = []
            st.session_state.reporte_sin_cambios = True
            st.session_state.zonas_objetivo = []
            st.session_state.reporte_cambios = ""
            st.session_state.manual_listo = True
            st.session_state.mensaje_auditoria = (
                "Track B — Living Backlog. Auditoría del Códice y sync omitidos."
            )
            return
        if st.session_state.get("pipeline_reingesta_absorbida"):
            reportar(
                "[REINGESTA] Auditoría omitida — lote ya absorbido por duplicidad vectorial."
            )
            st.session_state.evaluacion_deduplicacion = []
            st.session_state.reporte_sin_cambios = True
            st.session_state.zonas_objetivo = []
            st.session_state.reporte_cambios = ""
            st.session_state.manual_listo = True
            return
        _purgar_texto_pre_auditor()
        if _omitir_consejo_auditoria_ligera():
            reportar(
                "[AUDITOR] Modo ligero — bypass V4 Track A sin conflicto; "
                "Consejo LLM (Obreros + Supervisor) omitido."
            )
            st.session_state.evaluacion_deduplicacion = []
            st.session_state.reporte_sin_cambios = True
            st.session_state.zonas_objetivo = []
            st.session_state.reporte_cambios = ""
            st.session_state.manual_listo = True
            st.session_state.mensaje_auditoria = (
                "Auditoría ligera — contenido validado por Aduana V4; sync en fase 4."
            )
            return
        reportar("[AUDITOR] Deduplicación + reporte de cambios...")
        reporte, zonas_finales, evaluaciones, sin_cambios = (
            ejecutar_auditoria_con_deduplicacion(
                st.session_state.texto_procesado_ultimo,
                st.session_state.ideas_etiquetadas,
                on_progreso=reportar,
                ids_chroma_lote={
                    r.get("id")
                    for r in (st.session_state.archivo_resultados or [])
                    if r.get("id")
                },
                resultados_arquitecto=st.session_state.archivo_resultados or [],
            )
        )
        st.session_state.evaluacion_deduplicacion = evaluaciones
        st.session_state.reporte_sin_cambios = sin_cambios
        st.session_state.zonas_objetivo = zonas_finales
        st.session_state.reporte_cambios = reporte
        st.session_state.manual_listo = True
        if sin_cambios or not zonas_finales:
            inbox = inbox_huerfanos_resumen()
            extra_inbox = ""
            if inbox["tiene_pendientes"]:
                extra_inbox = (
                    f" Revisa `{INBOX_HUERFANOS}` ({inbox['entradas']} en espera)."
                )
            if sin_cambios and any(
                ev.get("sync_atomico_vip") for ev in evaluaciones
            ):
                st.session_state.mensaje_auditoria = (
                    "Sincronización Perfecta — Sin conflictos. "
                    "Pase VIP confirmado; manual coherente con Chroma."
                    f"{extra_inbox}"
                )
            elif sin_cambios:
                st.session_state.mensaje_auditoria = (
                    "Sincronización Perfecta — Sin cambios reales en el manual. "
                    "Los matices van al inbox de huérfanos si aplican."
                    f"{extra_inbox} Usa «Rechazar y re-analizar» si crees que hubo error."
                )
            else:
                st.session_state.mensaje_auditoria = (
                    "Reporte sin cambios reales — similitud alta con el manual. "
                    "Los matices van al inbox de huérfanos, no se pierden."
                    f"{extra_inbox} Usa «Rechazar y re-analizar» si crees que hubo error."
                )
        else:
            zonas_txt = ", ".join(f"`{z}`" for z in zonas_finales)
            st.session_state.mensaje_auditoria = (
                f"Reporte generado para zona(s): {zonas_txt}. Revísalo antes de fusionar."
            )
        return

    if fase == 4:
        if any(
            i.get("modo_brainstorm")
            for i in (st.session_state.ideas_etiquetadas or [])
        ):
            reportar("[TRACK-B] Sync al Códice omitido — solo Living Backlog.")
            st.session_state.sync_resultados = []
            return
        if not st.session_state.archivo_resultados:
            reportar("[SYNC] Sin resultados de ChromaDB — fase omitida.")
            st.session_state.sync_resultados = []
            return
        resultados = list(st.session_state.archivo_resultados or [])
        if st.session_state.get("cola_modo_rafaga"):
            buf = list(st.session_state.get("rafaga_sync_buffer") or [])
            buf.extend(resultados)
            st.session_state.rafaga_sync_buffer = buf
            reportar(
                f"[SYNC] Ráfaga — {len(resultados)} bloque(s) en buffer "
                f"(total {len(buf)}); escritura diferida al cierre del lote."
            )
            st.session_state.sync_resultados = []
            reportar("[LICUADORA] Lote completado.")
            return
        reportar("[SYNC] Integrando manual_v2/...")
        try:
            st.session_state.sync_resultados = sincronizar_manual_v2(resultados)
            reportar("[SYNC] Manual sincronizado.")
        except requests.exceptions.Timeout:
            st.session_state.sync_resultados = []
            reportar("[SYNC] Timeout — ChromaDB quedó actualizado.")
        except requests.exceptions.RequestException as exc:
            st.session_state.sync_resultados = []
            reportar(f"[SYNC] Error: {exc}")
        except OSError as exc:
            st.session_state.sync_resultados = []
            reportar(f"[SYNC] Error de escritura: {exc}")
        reportar("[LICUADORA] Lote completado.")
        return


def _ejecutar_pipeline_licuadora(
    texto_crudo: str,
    *,
    on_fase: Callable[[int, str], None] | None = None,
    on_paso_reciente: Callable[[str], None] | None = None,
) -> None:
    """Legacy: ejecuta las 4 fases seguidas (solo tests/CLI)."""
    for fase in range(1, 5):
        if on_fase:
            on_fase(fase, PIPELINE_FASES[fase - 1])
        _run_pipeline_fase(fase, texto_crudo)


def _procesar_colas_licuadora(
    *,
    pipeline_live: Any = None,
    pipeline_traza_live: Any = None,
) -> None:
    """Colas de procesamiento, re-análisis y fusión — un run por fase (DOM estable)."""
    if st.session_state.get("pipeline_detener_solicitado"):
        _abortar_pipeline("Pausa manual del Monarca")
        st.rerun()
        return

    fase = int(st.session_state.get("pipeline_fase") or 0)

    if fase == 5:
        conflicto = _pipeline_en_conflicto_tribunal()
        if conflicto:
            _detener_modo_rafaga("Conflicto Tribunal")
            ticket = st.session_state.get("tribunal_ticket_ultimo") or {}
            if not ticket:
                ticket = _primer_ticket_conflicto_arquitecto(
                    st.session_state.get("archivo_resultados")
                )
            motivo = MSG_CONFLICTO_TRIBUNAL
            if any(
                i.get("modo_conflicto")
                for i in (st.session_state.ideas_etiquetadas or [])
            ):
                ticket = ticket or (
                    (st.session_state.ideas_etiquetadas or [{}])[0].get("ticket") or {}
                )
            _cola_marcar_espera_humana_si_activa(ticket, motivo=motivo)
            if not st.session_state.get("mensaje_auditoria"):
                st.session_state.mensaje_auditoria = MSG_CONFLICTO_TRIBUNAL
        else:
            if not sum(
                int(v) for v in (st.session_state.get("cola_escrituras_unidad") or {}).values()
            ):
                _cola_capturar_escrituras_fisicas()
            _cola_registrar_destino_unidad()
            _cola_finalizar_unidad_ok()
            promo = st.session_state.get("promocion_tribunal") or {}
            idx = promo.get("unidad_indice")
            if idx:
                from cola_ingesta import marcar_completado_por_indice

                marcar_completado_por_indice(int(idx))
            st.session_state.pop("promocion_tribunal", None)
        st.session_state.pipeline_aborto_motivo = ""
        st.session_state.pipeline_fase_al_aborto = 0
        _persistir_caja_negra_panel()
        if not conflicto and not st.session_state.get("cola_modo_rafaga"):
            st.session_state.consejero_debe_analizar = True
        st.session_state.pipeline_fase = 0
        st.session_state.pipeline_sub_pct = 0
        st.session_state.pipeline_paso = ""
        if not conflicto:
            _intentar_siguiente_cola_automatica()
        st.rerun()
        return

    if fase in (1, 2, 3, 4):
        texto = _resolver_texto_pipeline()
        if fase == 1 and texto:
            _persistir_entrada_cruda(texto)
        if fase == 1 and not texto:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = "Introduce texto antes de procesar."
            st.rerun()
            return
        if fase == 1:
            ollama_ok, ollama_msg = check_ollama_connection()
            if not ollama_ok:
                st.session_state.pipeline_fase = 0
                st.session_state.mensaje_auditoria = ollama_msg
                st.rerun()
                return

        titulo_fase = PIPELINE_FASES[fase - 1]
        _refresh_pipeline_hud_live(
            pipeline_live,
            fase,
            sub_pct=0.0,
            traza_live=pipeline_traza_live,
        )
        try:
            _run_pipeline_fase(
                fase,
                texto,
                live_hud=pipeline_live,
                live_traza=pipeline_traza_live,
            )
            if fase == 1 and st.session_state.get("modo_brainstorm_ultimo"):
                _cola_capturar_escrituras_fisicas()
                st.session_state.pipeline_fase = 5
                archivo_bs = st.session_state.modo_brainstorm_ultimo
                _reset_estado_auditor_unidad()
                st.session_state.mensaje_auditoria = (
                    f"Plática pre-código → borrador en `{archivo_bs}`. "
                    "Sin auditoría ni ChromaDB (aún no es regla del Códice). "
                    "Cuando cierres decisiones, ingiere un lote formal."
                )
                st.session_state.modo_brainstorm_ultimo = ""
            elif fase == 1 and st.session_state.get("modo_conflicto_ultimo"):
                ticket = st.session_state.modo_conflicto_ultimo or {}
                _detener_modo_rafaga("Conflicto Tribunal")
                st.session_state.pipeline_fase = 5
                st.session_state.mensaje_auditoria = MSG_CONFLICTO_TRIBUNAL
                st.session_state.tribunal_ticket_ultimo = dict(ticket)
                st.session_state.modo_conflicto_ultimo = {}
            elif fase == 2 and _archivo_tiene_conflicto_tribunal(
                st.session_state.get("archivo_resultados")
            ):
                ticket = _primer_ticket_conflicto_arquitecto(
                    st.session_state.get("archivo_resultados")
                )
                _detener_modo_rafaga("Conflicto Tribunal")
                st.session_state.pipeline_fase = 5
                st.session_state.mensaje_auditoria = MSG_CONFLICTO_TRIBUNAL
                st.session_state.tribunal_ticket_ultimo = dict(ticket)
            else:
                if fase == 2 and st.session_state.get("pipeline_reingesta_absorbida"):
                    st.session_state.pipeline_fase = 5
                    if not st.session_state.get("mensaje_auditoria"):
                        st.session_state.mensaje_auditoria = (
                            "Reingesta absorbida — duplicidad vectorial ≥ umbral. "
                            "Auditoría y sync omitidos; el Códice ya contenía este lote."
                        )
                else:
                    _refresh_pipeline_hud_live(
                        pipeline_live,
                        fase,
                        sub_pct=100.0,
                        paso=f"[PIPELINE] Fase {fase}/4 completada",
                        traza_live=pipeline_traza_live,
                        completado=(fase >= 4),
                    )
                    st.session_state.pipeline_fase = fase + 1
            st.session_state.pipeline_sub_pct = 0
            st.session_state.pipeline_paso = ""
        except requests.exceptions.ConnectionError as exc:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = MSG_TUBERIA_DETENIDA
            _detener_modo_rafaga("Ollama offline")
            _cola_marcar_error_si_activa("Ollama offline")
            _emitir_puente_cursor_error(exc, fase=fase)
            st.session_state.consejero_debe_analizar = True
        except requests.exceptions.Timeout as exc:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = MSG_TUBERIA_DETENIDA
            _detener_modo_rafaga("Timeout Ollama")
            _cola_marcar_error_si_activa("Timeout Ollama")
            _emitir_puente_cursor_error(exc, fase=fase)
            st.session_state.consejero_debe_analizar = True
        except requests.exceptions.HTTPError as exc:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = MSG_TUBERIA_DETENIDA
            _detener_modo_rafaga(f"HTTP {exc}")
            _cola_marcar_error_si_activa(f"HTTP {exc}")
            _emitir_puente_cursor_error(exc, fase=fase)
            st.session_state.consejero_debe_analizar = True
        except (KeyError, ValueError) as exc:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = MSG_TUBERIA_DETENIDA
            _detener_modo_rafaga(str(exc))
            _cola_marcar_error_si_activa(str(exc))
            _emitir_puente_cursor_error(exc, fase=fase)
            st.session_state.consejero_debe_analizar = True
        except requests.exceptions.RequestException as exc:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = MSG_TUBERIA_DETENIDA
            _detener_modo_rafaga(str(exc))
            _cola_marcar_error_si_activa(str(exc))
            _emitir_puente_cursor_error(exc, fase=fase)
            st.session_state.consejero_debe_analizar = True
        except OSError as exc:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = MSG_TUBERIA_DETENIDA
            _detener_modo_rafaga(str(exc))
            _cola_marcar_error_si_activa(str(exc))
            _emitir_puente_cursor_error(exc, fase=fase)
            st.session_state.consejero_debe_analizar = True
        except RuntimeError as exc:
            st.session_state.pipeline_fase = 0
            st.session_state.mensaje_auditoria = MSG_TUBERIA_DETENIDA
            _detener_modo_rafaga(str(exc))
            _cola_marcar_error_si_activa(str(exc))
            _emitir_puente_cursor_error(exc, fase=fase)
            st.session_state.consejero_debe_analizar = True
        st.rerun()
        return

    if st.session_state.get("audit_pending"):
        st.session_state.audit_pending = False
        rechazo = st.session_state.audit_rechazo_previo
        st.session_state.audit_rechazo_previo = False
        with st.spinner("Re-analizando con análisis de contexto operativo (Reglas 10-12)..."):
            try:
                reporte, zonas_finales, evaluaciones, sin_cambios = (
                    ejecutar_auditoria_con_deduplicacion(
                        st.session_state.texto_procesado_ultimo,
                        st.session_state.ideas_etiquetadas,
                        rechazo_previo=rechazo,
                        resultados_arquitecto=st.session_state.archivo_resultados or [],
                        ids_chroma_lote={
                            r.get("id")
                            for r in (st.session_state.archivo_resultados or [])
                            if r.get("id")
                        },
                    )
                )
                st.session_state.evaluacion_deduplicacion = evaluaciones
                st.session_state.reporte_sin_cambios = sin_cambios
                st.session_state.zonas_objetivo = zonas_finales
                st.session_state.reporte_cambios = reporte
                if sin_cambios or not zonas_finales:
                    st.session_state.mensaje_auditoria = (
                        "Re-análisis: sin cambios reales. Entrada redundante — no fusiones."
                    )
                else:
                    zonas_txt = ", ".join(f"`{z}`" for z in zonas_finales)
                    st.session_state.mensaje_auditoria = (
                        f"Re-análisis completado · reporte para: {zonas_txt}"
                    )
            except requests.exceptions.RequestException as exc:
                st.session_state.mensaje_auditoria = f"No se pudo re-analizar: {exc}"
        st.rerun()

    if st.session_state.get("fusion_pending"):
        if st.session_state.reporte_sin_cambios or not st.session_state.zonas_objetivo:
            st.session_state.fusion_pending = False
            st.session_state.mensaje_auditoria = (
                "Fusión bloqueada: el reporte no tiene cambios reales o no hay zonas objetivo."
            )
            st.rerun()

        st.session_state.fusion_pending = False
        zonas = st.session_state.zonas_objetivo or ["01_capas_reglas.md"]
        actualizados: list[str] = []
        errores: list[str] = []

        with st.spinner(f"Fusionando {len(zonas)} fragmento(s)..."):
            try:
                for archivo in zonas:
                    zona_actual = read_zona(archivo)
                    prompt = build_fusion_prompt(
                        archivo,
                        zona_actual,
                        st.session_state.reporte_cambios,
                    )
                    nuevo_fragmento = call_ollama(
                        prompt,
                        timeout=180,
                        temperature=0.15,
                    )
                    if not nuevo_fragmento.strip():
                        errores.append(
                            f"Ollama devolvió vacío para `{archivo}`. "
                            "No se aplicaron cambios en ese fragmento."
                        )
                        continue
                    write_zona(archivo, nuevo_fragmento)
                    actualizados.append(archivo)
                    try:
                        curacion = re_vectorizar_fragmento(archivo)
                        _append_licuadora_log(
                            f"[AUTO-CURA] `{archivo}` — {curacion.get('detalle', 'ok')}"
                        )
                    except (RuntimeError, OSError, ValueError) as exc:
                        errores.append(f"Auto-cura `{archivo}`: {exc}")
            except requests.exceptions.ConnectionError:
                errores.append(
                    "No se pudo conectar con Ollama al actualizar el manual. "
                    "Verifica que el servicio siga activo."
                )
            except requests.exceptions.Timeout:
                errores.append("Tiempo de espera agotado al generar el manual final.")
            except requests.exceptions.HTTPError as exc:
                errores.append(f"Error HTTP al actualizar el manual: {exc}")
            except (KeyError, ValueError) as exc:
                errores.append(f"Respuesta inválida de Ollama al actualizar: {exc}")
            except requests.exceptions.RequestException as exc:
                errores.append(f"Error de conexión al actualizar el manual: {exc}")

        if actualizados:
            st.session_state.reporte_cambios = ""
            st.session_state.manual_listo = False
            st.session_state.zonas_objetivo = []
            st.session_state.reporte_sin_cambios = False
            st.session_state.mostrar_vista_previa = False
            st.session_state.mensaje_fusion = (
                "Fragmentos actualizados: "
                + ", ".join(f"`{z}`" for z in actualizados)
            )
            st.session_state.consejero_debe_analizar = True
        elif errores:
            st.session_state.mensaje_auditoria = " · ".join(errores)
        else:
            st.session_state.mensaje_auditoria = "Ningún fragmento pudo actualizarse."
        st.rerun()


def _contenido_archivo_subido(uploaded) -> str:
    """Fix 1 — ingesta directa desde upload: solo normaliza saltos de línea."""
    from monarca_pipeline import normalizar_saltos_linea

    raw = uploaded.getvalue().decode("utf-8", errors="replace")
    return normalizar_saltos_linea(raw).strip()


def _resolver_texto_entrada_ingesta(texto_crudo: str, uploaded) -> tuple[str, str]:
    """
    Texto efectivo para procesar: editor primero; si vacío, archivo subido.
    Devuelve (texto, origen) donde origen es 'editor' | 'archivo' | ''.
    """
    t = (texto_crudo or "").strip()
    if t:
        return t, "editor"
    if uploaded is not None:
        cache = (st.session_state.get("entrada_upload_cache") or "").strip()
        if cache and st.session_state.get("entrada_upload_nombre") == uploaded.name:
            return cache, "archivo"
        contenido = _contenido_archivo_subido(uploaded)
        if contenido:
            st.session_state.entrada_upload_cache = contenido
            st.session_state.entrada_upload_nombre = uploaded.name
            return contenido, "archivo"
    return "", ""


def _render_entrada_ingesta(*, pipeline_activo: bool, compacto: bool = False) -> None:
    """Entrada unificada: texto crudo pegado o cargado desde archivo."""
    from sistema_ui import marcar_expander_utilidad

    if not compacto:
        marcar_expander_utilidad()
        st.caption(
            "Pega o carga **texto crudo** tal cual sale del chat (export, notas, .md). "
            "**Render referencia** guarda fascículos en disco (S1–S4). "
            "**Simulación** carga un checkpoint sin re-ejecutar la Aduana."
        )

    modo_opts = {
        "estandar": "Estándar (pre-digestor en RAM)",
        "render": "Render referencia (fascículos en disco)",
        "simulacion": "Simulación desde checkpoint",
    }
    modo_prev = st.session_state.get("modo_ingesta_ui") or "estandar"
    modo_labels = list(modo_opts.values())
    modo_keys = list(modo_opts.keys())
    try:
        modo_idx = modo_keys.index(modo_prev)
    except ValueError:
        modo_idx = 0
    modo_label = st.radio(
        "Modo de ingesta",
        modo_labels,
        index=modo_idx,
        horizontal=True,
        key="radio_modo_ingesta",
        disabled=pipeline_activo,
    )
    modo_ui = modo_keys[modo_labels.index(modo_label)]
    st.session_state.modo_ingesta_ui = modo_ui

    if modo_ui == "render":
        st.session_state.export_checkpoint_ui = True
        ck_def = st.session_state.get("checkpoint_id_ui") or ""
        st.session_state.checkpoint_id_ui = st.text_input(
            "ID del fascículo (opcional)",
            value=ck_def,
            placeholder="fundacional_v1 — vacío = timestamp automático",
            disabled=pipeline_activo,
            key="input_checkpoint_id_render",
        )
        st.caption(f"Obrero Aduana: `{modelo_obrero()}` · shards en `data/checkpoints/`")
    else:
        st.session_state.export_checkpoint_ui = False

    if modo_ui == "simulacion":
        checkpoints = _listar_checkpoints_ui()
        ids = [c.get("checkpoint_id", "") for c in checkpoints if c.get("checkpoint_id")]
        if ids:
            prev = st.session_state.get("sim_checkpoint_id_ui") or ids[0]
            try:
                sel_idx = ids.index(prev)
            except ValueError:
                sel_idx = 0
            elegido = st.selectbox(
                "Checkpoint disponible",
                ids,
                index=sel_idx,
                disabled=pipeline_activo,
                key="select_sim_checkpoint",
            )
            st.session_state.sim_checkpoint_id_ui = elegido
            meta = next((c for c in checkpoints if c.get("checkpoint_id") == elegido), {})
            if meta:
                st.caption(
                    f"`{meta.get('estado', '?')}` · {meta.get('total_shards', 0)} fascículo(s) · "
                    f"{meta.get('creado_utc', '')[:19]}"
                )
        else:
            st.session_state.sim_checkpoint_id_ui = st.text_input(
                "ID de checkpoint (manual)",
                value=st.session_state.get("sim_checkpoint_id_ui") or "",
                disabled=pipeline_activo,
                key="input_sim_checkpoint_manual",
            )
            st.caption("No hay checkpoints en `data/checkpoints/` — ingiere primero en modo Render.")
        c_sim1, c_sim2 = st.columns(2)
        with c_sim1:
            st.session_state.sim_limite_modulos_ui = int(
                st.number_input(
                    "Máx. módulos (0 = todos)",
                    min_value=0,
                    max_value=500,
                    value=int(st.session_state.get("sim_limite_modulos_ui") or 20),
                    step=5,
                    disabled=pipeline_activo,
                    key="num_sim_limite",
                )
            )
        with c_sim2:
            st.session_state.sim_offset_modulos_ui = int(
                st.number_input(
                    "Offset (saltar N fascículos)",
                    min_value=0,
                    max_value=500,
                    value=int(st.session_state.get("sim_offset_modulos_ui") or 0),
                    step=1,
                    disabled=pipeline_activo,
                    key="num_sim_offset",
                )
            )

    texto_crudo = st.text_area(
        "Entrada de información",
        height=165 if compacto else 200,
        placeholder="Pega aquí el historial o las reglas en bruto…",
        label_visibility="collapsed",
        key="entrada_licuadora",
    )

    uploaded = st.file_uploader(
        "O sube un archivo .md / .txt",
        type=["md", "txt"],
        key="entrada_upload",
    )
    if uploaded is not None:
        contenido_upload = _contenido_archivo_subido(uploaded)
        st.session_state.entrada_upload_cache = contenido_upload
        st.session_state.entrada_upload_nombre = uploaded.name
        st.caption(
            f"`{uploaded.name}` · {len(contenido_upload):,} caracteres — "
            "listo para **Procesar** (ingesta directa desde archivo, sin pegar en el editor). "
            "Opcional: «Cargar archivo en el editor» para previsualizar."
        )
        if st.button(
            "Cargar archivo en el editor",
            key="btn_cargar_upload",
            use_container_width=True,
            disabled=pipeline_activo,
        ):
            programar_entrada_licuadora(contenido_upload)
            _persistir_entrada_cruda(contenido_upload)
            st.rerun()

    if st.button(
        "Procesar",
        type="primary",
        use_container_width=True,
        disabled=pipeline_activo,
        key="btn_procesar_entrada",
    ):
        modo_ui = st.session_state.get("modo_ingesta_ui") or "estandar"
        if modo_ui == "simulacion":
            lim = int(st.session_state.get("sim_limite_modulos_ui") or 0)
            off = int(st.session_state.get("sim_offset_modulos_ui") or 0)
            _encolar_desde_checkpoint_y_arrancar(
                str(st.session_state.get("sim_checkpoint_id_ui") or ""),
                limite=lim if lim > 0 else None,
                offset=off,
            )
        else:
            texto_efectivo, origen = _resolver_texto_entrada_ingesta(texto_crudo, uploaded)
            if not texto_efectivo:
                st.warning(
                    "Introduce texto en el editor o sube un archivo .md / .txt antes de procesar."
                )
            else:
                ollama_ok, ollama_msg = check_ollama_connection()
                if not ollama_ok:
                    st.error(ollama_msg)
                else:
                    if origen == "archivo":
                        _persistir_entrada_cruda(texto_efectivo)
                        programar_entrada_licuadora(texto_efectivo)
                    _encolar_y_arrancar_pegado(texto_efectivo)

    if pipeline_activo:
        if st.button(
            "⏹ Detener pipeline",
            key="btn_detener_pipeline_rail",
            use_container_width=True,
            type="secondary",
        ):
            st.session_state.pipeline_detener_solicitado = True
            st.rerun()
        st.caption(
            "Detiene al acabar la fase en curso y genera **caja negra** para depurar."
        )

    res = resumen_cola()
    if res["total"]:
        st.divider()
        sistema_bloque_estado(
            "Cola de ingesta",
            f"`{res['fuente']}` · {res['pendientes']} pendiente(s) · "
            f"{res['completadas']} completada(s) · {res['errores']} error(es).",
        )
        pendiente = siguiente_pendiente()
        if pendiente:
            st.caption(
                f"Siguiente: #{pendiente.get('indice')}/{pendiente.get('total')} · "
                f"{pendiente.get('preview', '')[:100]}"
            )
        if st.session_state.get("cola_modo_rafaga") and pipeline_activo:
            st.info("Modo ráfaga activo — procesando cola automáticamente…")
        cq1, cq2, cq3 = st.columns(3)
        with cq1:
            if st.button(
                "Continuar cola (ráfaga)",
                key="btn_cola_siguiente",
                type="primary",
                use_container_width=True,
                disabled=pipeline_activo or not res["pendientes"],
            ):
                unidad = siguiente_pendiente()
                if not unidad:
                    st.session_state.mensaje_auditoria = (
                        "No hay unidades pendientes en la cola."
                    )
                    st.rerun()
                ollama_ok, ollama_msg = check_ollama_connection()
                if not ollama_ok:
                    st.error(ollama_msg)
                else:
                    st.session_state.cola_modo_rafaga = True
                    _iniciar_procesamiento_cola(unidad, res)
                    st.session_state.mensaje_auditoria = (
                        f"Modo ráfaga · unidad {unidad['indice']}/{unidad['total']} — "
                        "el resto continúa solo."
                    )
                    st.rerun()
        with cq2:
            if st.button(
                "Detener ráfaga",
                key="btn_detener_rafaga",
                use_container_width=True,
                disabled=not st.session_state.get("cola_modo_rafaga"),
            ):
                _detener_modo_rafaga("Pausa manual del Monarca")
                st.session_state.mensaje_auditoria = (
                    "Modo ráfaga detenido. Usa «Continuar cola (ráfaga)» para reanudar."
                )
                st.rerun()
        with cq3:
            if st.button(
                "Vaciar cola",
                key="btn_vaciar_cola",
                use_container_width=True,
                disabled=pipeline_activo,
            ):
                _detener_modo_rafaga("Cola vaciada")
                limpiar_cola()
                st.session_state.cola_unidad_id = ""
                st.session_state.mensaje_auditoria = "Cola de ingesta vaciada."
                st.rerun()


def _titulo_con_badge(label: str, badge: str | None = None, *, nivel: str = "amarillo") -> str:
    """Prefijo visual tipo notificación en títulos de expander."""
    iconos = {"rojo": "🔴", "amarillo": "🟡", "naranja": "🟠", "azul": "🔵", "ninguno": "⚪"}
    icono = iconos.get(nivel, "🟡")
    if badge:
        return f"{icono} {label} · {badge}"
    return label


def _calcular_pendientes_fragua(state: dict) -> dict:
    trib = resumen_tribunal()
    cola = resumen_cola()
    resumen = construir_resumen_monarca(state)
    entrada = (state.get("entrada_licuadora") or "").strip()
    fase = int(state.get("pipeline_fase") or 0)
    promover = bool(entrada) and fase == 0 and "[DECISIÓN OPERATIVA]" in entrada.upper()
    auditoria = bool(
        (state.get("reporte_cambios") or "").strip()
        and not state.get("reporte_sin_cambios")
        and fase == 0
    )
    buzon = False
    try:
        from puente_cursor import diagnostico_existe

        buzon = diagnostico_existe()
    except OSError:
        buzon = False
    conflicto = resumen.get("modo") == "conflicto" or trib["pendientes"] > 0
    mantenimiento = 0
    if state.get("ideas_etiquetadas"):
        mantenimiento += 1
    if state.get("conceptos_codigo"):
        mantenimiento += 1
    if state.get("archivo_resultados"):
        mantenimiento += 1
    if state.get("sync_resultados"):
        mantenimiento += 1
    if state.get("fragmentos_destilados"):
        mantenimiento += 1
    if (state.get("reporte_cambios") or "").strip():
        mantenimiento += 1
    return {
        "tribunal": trib["pendientes"],
        "cola": cola["pendientes"],
        "conflicto": conflicto,
        "promover": promover,
        "auditoria": auditoria,
        "buzon": buzon,
        "mantenimiento": mantenimiento,
    }


def _render_bandeja_atencion(p: dict) -> None:
    """Indicadores claros de dónde actuar — solo lo del Monarca."""
    lineas: list[tuple[str, str, str]] = []
    if p["conflicto"] or p["tribunal"]:
        n = p["tribunal"] or 1
        lineas.append(
            (
                "rojo",
                "Tribunal",
                f"{'1 ticket' if n == 1 else f'{n} tickets'} — **Vista Monarca** arriba tiene la explicación y los botones.",
            )
        )
    if p["promover"]:
        lineas.append(
            (
                "amarillo",
                "Promover regla",
                "Texto con `[DECISIÓN OPERATIVA]` cargado — abre **Ingesta y caja negra** y pulsa **Procesar**.",
            )
        )
    if p["cola"]:
        rafaga = st.session_state.get("cola_modo_rafaga")
        lineas.append(
            (
                "amarillo",
                "Cola",
                (
                    f"**{p['cola']}** pendiente(s) — "
                    + (
                        "modo **ráfaga** devorando la cola…"
                        if rafaga
                        else "**Continuar cola (ráfaga)** en Ingesta y caja negra."
                    )
                ),
            )
        )
    if p["auditoria"]:
        lineas.append(
            (
                "naranja",
                "Auditoría",
                "Hay cambios propuestos — decide en **Vista Monarca** (aceptar / rechazar).",
            )
        )
    if p["buzon"]:
        lineas.append(
            (
                "azul",
                "Caja negra",
                "Última corrida volcada en **Ingesta y caja negra** — **Copiar buzón** para Cursor o Gemini.",
            )
        )
    if not lineas:
        return

    filas_html = []
    for nivel, titulo, texto in lineas:
        filas_html.append(
            f'<div class="monarca-alerta-linea">'
            f'<span class="monarca-alerta-dot monarca-dot-{nivel}"></span>'
            f"<strong>{titulo}</strong> — {texto}</div>"
        )
    st.markdown(
        f'<div class="monarca-bandeja-atencion"><h4>Requiere tu atención</h4>'
        f"{''.join(filas_html)}</div>",
        unsafe_allow_html=True,
    )


def _render_mantenimiento_analista(state: dict, p: dict) -> None:
    """Logs internos del Analista — ocultos por defecto; no sustituyen al buzón."""
    if p["mantenimiento"] <= 0:
        return
    titulo = _titulo_con_badge(
        "Analista · logs internos (no necesarios para decidir)",
        f"{p['mantenimiento']} bloque(s)",
        nivel="ninguno",
    )
    with st.expander(titulo, expanded=False):
        from sistema_ui import marcar_expander_utilidad

        marcar_expander_utilidad()
        st.caption(
            "Esto es ruido operativo del pipeline (Chroma, fragmentos, auditoría cruda). "
            "Para depurar código usa **Copiar buzón**; para gobernar usa **Vista Monarca**."
        )

        if state.get("ideas_etiquetadas"):
            solo_conflicto = all(i.get("modo_conflicto") for i in state.get("ideas_etiquetadas") or [])
            solo_brainstorm = all(i.get("modo_brainstorm") for i in state.get("ideas_etiquetadas") or [])
            if solo_brainstorm:
                with st.expander("Caja de arena · borrador", expanded=False):
                    from monarca_pipeline import destilar_para_brainstorm, detectar_platica_pre_codigo

                    for i, idea in enumerate(state.get("ideas_etiquetadas") or [], start=1):
                        archivo_bs = idea.get("archivo_brainstorm", "00_brainstorming.md")
                        texto_mostrar = (idea.get("texto") or "").strip()
                        if len(texto_mostrar) > 600 and detectar_platica_pre_codigo(texto_mostrar):
                            crudo = state.get("entrada_licuadora", texto_mostrar)
                            texto_mostrar = destilar_para_brainstorm(crudo) or texto_mostrar
                        st.markdown(f"**Entrada {i}** · `{archivo_bs}`")
                        st.text_area(
                            f"Borrador {i}",
                            value=texto_mostrar,
                            height=120,
                            disabled=True,
                            label_visibility="collapsed",
                        )
            elif not solo_conflicto:
                with st.expander("Tubería · ideas fragmentadas", expanded=False):
                    for i, idea in enumerate(state.get("ideas_etiquetadas") or [], start=1):
                        ens = idea.get("ensamblado_de")
                        pas = idea.get("pasaporte", "")
                        capa = idea.get("capa_semantica", "")
                        sufijo = f" · ensamblado ×{ens}" if ens and ens > 1 else ""
                        pas_txt = f" · `{pas}` ({capa})" if pas else ""
                        st.markdown(f"**Fragmento {i}** · `{idea['etiqueta']}`{pas_txt}{sufijo}")
                        st.text_area(
                            f"Idea {i}",
                            value=idea["texto"],
                            height=80,
                            disabled=True,
                            label_visibility="collapsed",
                        )

        if state.get("conceptos_codigo"):
            with st.expander("Traductor #Logica_Tecnica", expanded=False):
                for concepto in state.get("conceptos_codigo") or []:
                    st.markdown(f"**`{concepto.get('etiqueta', '#Logica_Tecnica')}`**")
                    st.markdown(concepto.get("texto", ""))

        if state.get("archivo_resultados"):
            with st.expander("ChromaDB · Arquitecto", expanded=False):
                for res in state.get("archivo_resultados") or []:
                    st.caption(f"{res.get('accion')} · {res.get('detalle', '')}")
                log_reciente = leer_log(12)
                for linea in log_reciente:
                    st.caption(linea)

        if state.get("sync_resultados"):
            with st.expander("Sync manual_v2", expanded=False):
                for sync in state.get("sync_resultados") or []:
                    st.caption(f"{sync.get('archivo')} · {sync.get('detalle', '')}")

        if state.get("fragmentos_destilados"):
            with st.expander("Destilador · fragmentos", expanded=False):
                for i, puro in enumerate(state.get("fragmentos_destilados") or [], start=1):
                    st.text_area(f"F{i}", value=puro[:800], height=60, disabled=True, label_visibility="collapsed")

        if (state.get("reporte_cambios") or "").strip():
            with st.expander("Auditoría · volcado crudo", expanded=False):
                _mostrar_reporte_auditoria(
                    state.get("reporte_cambios") or "",
                    sin_cambios=bool(state.get("reporte_sin_cambios")),
                )


def render_licuadora() -> None:
    marcar_layout_fragua()
    aplicar_entrada_licuadora_pendiente()

    fase = int(st.session_state.get("pipeline_fase") or 0)
    _render_progreso_cola(fase_pipeline=fase)

    pipeline_live = None
    pipeline_traza_live = None
    if fase in (1, 2, 3, 4):
        sistema_bloque_estado(
            "Pipeline activo",
            f"Fase {fase}/4 — {PIPELINE_FASES[fase - 1][:90]}",
            variante="warn",
        )
        hud_row, stop_col = st.columns([5, 1], gap="small")
        with stop_col:
            st.markdown('<div style="height:0.35rem"></div>', unsafe_allow_html=True)
            if st.button(
                "⏹ Detener",
                key="btn_detener_pipeline",
                use_container_width=True,
                help="Para al terminar la fase actual (p. ej. una llamada Ollama en curso).",
            ):
                st.session_state.pipeline_detener_solicitado = True
                st.rerun()
        pipeline_live = hud_row.empty()
        pipeline_traza_live = st.empty()
        _refresh_pipeline_hud_live(
            pipeline_live,
            fase,
            sub_pct=float(st.session_state.get("pipeline_sub_pct") or 0),
            traza_live=pipeline_traza_live,
        )
        st.caption(
            "La traza se actualiza en vivo durante triage, Carnicero, Destilador y auditor. "
            "Si el último paso no cambia >5 min, usa **Detener**."
        )

    _procesar_colas_licuadora(
        pipeline_live=pipeline_live,
        pipeline_traza_live=pipeline_traza_live,
    )

    if st.session_state.get("mensaje_auditoria"):
        st.session_state.ejecutivo_msg_pasajero = st.session_state.mensaje_auditoria
        st.session_state.mensaje_auditoria = ""

    analizar_consejero_si_pendiente()

    pend = _calcular_pendientes_fragua(dict(st.session_state))

    col_main, col_rail = st.columns([2.1, 1], gap="large")

    with col_main:
        st.markdown('<div class="fragua-grid-marker"></div>', unsafe_allow_html=True)
        st.markdown('<div class="fragua-main-marker"></div>', unsafe_allow_html=True)
        st.subheader("La Fragua")

        render_dashboard_ejecutivo()

        _render_bandeja_atencion(pend)

        render_sala_trono_consejero()

        if st.session_state.get("mensaje_fusion"):
            st.session_state.ejecutivo_msg_pasajero = st.session_state.mensaje_fusion
            st.session_state.mensaje_fusion = ""

        if pend["tribunal"] > 0:
            with st.expander(
                _titulo_con_badge(
                    "Tribunal · botones extra",
                    f"{pend['tribunal']} pendiente",
                    nivel="rojo",
                ),
                expanded=False,
            ):
                from sistema_ui import marcar_expander_utilidad

                marcar_expander_utilidad()
                _render_tribunal_resolucion(inline=True)

        _render_mantenimiento_analista(dict(st.session_state), pend)

    with col_rail:
        _render_ingesta_y_caja_negra(pend=pend, pipeline_activo=fase in (1, 2, 3, 4))

    if st.session_state.get("audit_pending") or st.session_state.get("fusion_pending"):
        return
    if int(st.session_state.get("pipeline_fase") or 0) in (1, 2, 3, 4):
        return


def render_chat_arquitecto() -> None:
    st.subheader("Chat de Arquitecto")
    st.caption("Router de modelos · conversación persistente · texto e imágenes")

    if st.session_state.chat_specialty not in CHAT_SPECIALTY_OPTIONS:
        st.session_state.chat_specialty = ROUTER_AUTO

    specialty = st.selectbox(
        "Especialidad",
        options=CHAT_SPECIALTY_OPTIONS,
        index=CHAT_SPECIALTY_OPTIONS.index(st.session_state.chat_specialty),
        help=(
            "Router Automático elige el modelo según tu mensaje. "
            "También puedes forzar una especialidad manualmente."
        ),
    )
    st.session_state.chat_specialty = specialty

    if specialty == ROUTER_AUTO:
        st.info(
            "Router activo: **LLaVA** (imagen) · **DeepSeek/Qwen** (código) · "
            "**Mistral Nemo** (estrategia) · **Gemma 2** (consultas breves) · "
            "**Llama 3** (general)."
        )
        installed = fetch_installed_models()
        missing = [
            label
            for label, tag in CHAT_SPECIALTIES.items()
            if not is_model_installed(tag, installed)
        ]
        if missing:
            pulls = " · ".join(
                f"`ollama pull {MODEL_PULL_NAMES[CHAT_SPECIALTIES[label]]}`"
                for label in missing
            )
            st.warning(f"Modelos no instalados detectados: {', '.join(missing)}. {pulls}")
    else:
        show_model_install_warning(CHAT_SPECIALTIES[specialty])

    uploaded_image = st.file_uploader(
        "Adjuntar captura (opcional)",
        type=["png", "jpg", "jpeg", "webp", "gif"],
        help="Las capturas se convierten a base64 y se envían a LLaVA para análisis visual.",
    )

    col_clear, _ = st.columns([1, 3])
    with col_clear:
        if st.button("Limpiar conversación", use_container_width=True):
            st.session_state.chat_messages = []
            st.rerun()

    for message in st.session_state.chat_messages:
        with st.chat_message(message["role"]):
            for img_b64 in message.get("images", []):
                st.image(base64.b64decode(img_b64), use_container_width=True)
            if message.get("routing"):
                st.caption(message["routing"])
            st.markdown(message["content"])

    if prompt := st.chat_input("Escribe tu consulta al Arquitecto..."):
        image_attached = uploaded_image is not None
        images = [image_to_base64(uploaded_image)] if image_attached else []

        model_tag, routing_reason = resolve_chat_model(
            specialty,
            prompt,
            image_attached,
        )

        if not is_model_installed(model_tag):
            pull_name = MODEL_PULL_NAMES.get(model_tag, model_tag.split(":")[0])
            st.session_state.chat_messages.append(
                {
                    "role": "user",
                    "content": prompt,
                    "images": images,
                    "routing": routing_reason,
                }
            )
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": (
                        f"⚠️ El modelo `{model_tag}` no está instalado. "
                        f"Ejecuta: `ollama pull {pull_name}`"
                    ),
                }
            )
            st.rerun()
            return

        st.session_state.chat_messages.append(
            {
                "role": "user",
                "content": prompt,
                "images": images,
                "routing": routing_reason,
            }
        )

        try:
            api_messages = build_chat_messages_for_api(st.session_state.chat_messages)
            with st.spinner(f"El Arquitecto está pensando ({model_tag})..."):
                response = call_ollama_chat(model_tag, api_messages)
            if not response:
                response = "*(El modelo devolvió una respuesta vacía.)*"
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": response,
                    "routing": f"Respondido con `{model_tag}`",
                }
            )
        except requests.exceptions.ConnectionError:
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": "❌ No se pudo conectar con Ollama en http://localhost:11434.",
                }
            )
        except requests.exceptions.Timeout:
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": "❌ Tiempo de espera agotado. El modelo puede estar cargando.",
                }
            )
        except requests.exceptions.HTTPError as exc:
            pull_name = MODEL_PULL_NAMES.get(model_tag, model_tag.split(":")[0])
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": (
                        f"❌ Ollama respondió con error HTTP: {exc}. "
                        f"Si el modelo no está instalado, ejecuta: `ollama pull {pull_name}`"
                    ),
                }
            )
        except (KeyError, ValueError) as exc:
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": f"❌ Respuesta inesperada de Ollama: {exc}",
                }
            )
        except requests.exceptions.RequestException as exc:
            st.session_state.chat_messages.append(
                {
                    "role": "assistant",
                    "content": f"❌ Error al comunicarse con Ollama: {exc}",
                }
            )

        st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="Panel de Sombras",
        page_icon="🌑",
        layout="wide",
        initial_sidebar_state="expanded",
    )

    instalar_consola_segura()
    aplicar_tema_sistema()
    init_session_state()
    ensure_manual_v2_structure()

    render_encabezado_sistema()

    render_sidebar()

    tab_manual, tab_edificio, tab_mapa, tab_chat = st.tabs(
        ["La Fragua", "El Edificio", "Mapa del Códice", "Chat de Arquitecto"]
    )

    with tab_manual:
        render_licuadora()

    with tab_edificio:
        with marco_sistema():
            render_edificio()

    with tab_mapa:
        render_mapa_codice()

    with tab_chat:
        render_chat_arquitecto()


if __name__ == "__main__":
    main()
