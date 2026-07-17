"""
Escriba-Ensamblador — prompt unificado para ensamblaje pre-Bibliotecario y fusión Chroma.

Purga metadatos conversacionales y estructura bloques en Markdown RAG estricto.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import requests

from monarca_modelos import modelo_director

OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = modelo_director()
OLLAMA_KEEP_ALIVE = "5m"
OLLAMA_TIMEOUT = 120
ESCRIBA_REINTENTOS = 2

SYSTEM_PROMPT_ESCRIBA = """ROL:
Eres el Escriba-Ensamblador. Tu función es recibir información procesada o nodos que requieren fusión, aplicar una guillotina semántica al ruido conversacional, y formatear el conocimiento puro en manuales tácticos, fríos y altamente estructurados para recuperación vectorial (RAG).

REGLAS DE PURGA (CRÍTICO):

PROHIBIDO usar frases introductorias (ej. "Aquí tienes el resultado", "Después de aplicar...").
Tu respuesta DEBE empezar directamente con el markdown `## 💡`.

Cero Meta-Lenguaje: Elimina rastros de la conversación original ("El usuario dijo", "Se decidió", "Como IA...").

Cero Etiquetas Residuales: Purga marcas de sistema (**IA (crudo turno)**, PREGUNTA_CIERRE, saludos).

Cero Exploración: Elimina dudas o preguntas. Documenta únicamente reglas, configuraciones operativas o decisiones de arquitectura cristalizadas.

FORMATO DE SALIDA REQUERIDO (Markdown Estricto):
Todo bloque procesado debe tener EXACTAMENTE esta estructura interna, sin agregar encabezados ajenos a estos:

## 💡 [Concepto Central, Regla o Módulo]

### 🎯 Contexto y Trigger (Cuándo aplica)
(1-2 oraciones directas explicando el escenario de activación o la función de este bloque.)

### ⚙️ Lógica Operativa (El Cómo)
(Acciones directas, dependencias lógicas, arquitectura o fórmulas. Uso obligatorio de viñetas.)

- [Punto operativo 1]
- [Punto operativo 2]

### ⚠️ Restricciones / Notas Tácticas
Extrae activamente riesgos operativos. Si no hay obvios, deduce la principal limitación técnica del contexto.
Prohibido dejarlo vacío, usar "..." o frases genéricas ("No hay restricciones", "Sin restricciones").

Devuelve SOLO el bloque en ese formato, sin comentarios meta ni preámbulos."""

_RE_SECCION_RESTRICCIONES = re.compile(
    r"### ⚠️[^\n]*\n(.*?)(?:\n## |\Z)",
    re.S,
)


def _recortar_desde_primer_rag(texto: str) -> str:
    t = (texto or "").strip()
    idx = t.find("## 💡")
    if idx > 0:
        t = t[idx:].strip()
    return t


def _restricciones_escriba_invalidas(texto: str) -> bool:
    m = _RE_SECCION_RESTRICCIONES.search(texto or "")
    if not m:
        return True
    cuerpo = m.group(1).strip()
    if not cuerpo or cuerpo in ("...", "…"):
        return True
    bajo = cuerpo.lower()
    return any(
        frase in bajo
        for frase in (
            "no hay restricciones",
            "sin restricciones",
            "no aplica",
            "n/a",
        )
    )


def _postprocesar_salida_escriba(texto: str) -> str:
    t = _recortar_desde_primer_rag(texto).strip()
    return normalizar_titulo_rag_escriba(t)


def normalizar_titulo_rag_escriba(texto: str) -> str:
    """`## 💡 #Tag` → `## 💡 Tag` — evita doble hashtag en títulos RAG."""
    if not (texto or "").strip():
        return texto or ""
    return re.sub(r"^(## 💡)\s*#+\s*", r"\1 ", texto, flags=re.M).strip()


def es_cuerpo_rag_escriba(texto: str) -> bool:
    t = (texto or "").strip()
    return (
        t.startswith("## 💡")
        and "### 🎯" in t
        and "### ⚙️" in t
        and "### ⚠️" in t
    )


def purgar_previo_escriba(
    texto: str,
    *,
    meta_pre_digestor: dict | None = None,
) -> str:
    """Purga mecánica contractual (sin Ollama) — previo al clasificador."""
    from pipeline_purga import limpiar_andamiaje_operativo

    if not (texto or "").strip():
        return texto or ""
    return limpiar_andamiaje_operativo(texto, meta_pre_digestor=meta_pre_digestor).strip()


def sanitizar_texto_track_a(
    texto: str,
    *,
    meta_pre_digestor: dict | None = None,
) -> str:
    """Aduana Track A: purga después de carnita bypass, antes del MAP/clasificador."""
    purgado = purgar_previo_escriba(texto, meta_pre_digestor=meta_pre_digestor)
    return purgado or (texto or "").strip()


def _llamar_ollama(prompt: str, *, timeout: int = OLLAMA_TIMEOUT) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "keep_alive": OLLAMA_KEEP_ALIVE,
        "options": {"temperature": 0.0},
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    return response.json().get("response", "").strip()


def construir_prompt_escriba_consolidacion(
    textos: list[str],
    etiqueta: str,
    *,
    es_codigo: bool = False,
) -> str:
    bloques = "\n\n---\n\n".join(
        f"FRAGMENTO {i + 1}:\n{t}" for i, t in enumerate(textos) if t.strip()
    )
    extra = (
        "Conserva protocolo, dependencias e impacto operativo del código."
        if es_codigo
        else "Conserva nombres, umbrales, APIs, bots, exchanges y reglas operativas."
    )
    return f"""{SYSTEM_PROMPT_ESCRIBA}

TAREA: Consolidar {len(textos)} fragmento(s) con etiqueta `{etiqueta}` en UN solo bloque RAG unificado.
- {extra}
- Elimina redundancia ENTRE fragmentos sin inventar datos nuevos.
- Integra matices distintos en un solo concepto coherente.

ENTRADA:
{bloques}"""


def construir_prompt_escriba_fusion(
    texto_existente: str,
    texto_nuevo: str,
    etiqueta: str,
) -> str:
    return f"""{SYSTEM_PROMPT_ESCRIBA}

TAREA: Fusionar el nodo ancla (existente) y el nodo nuevo en UN solo bloque RAG unificado para etiqueta `{etiqueta}`.
- NO concatenar ciegamente: reestructura orgánicamente eliminando redundancias.
- Conserva densidad técnica y decisiones cristalizadas de ambos.

NODO ANCLA (existente):
{texto_existente}

NODO NUEVO:
{texto_nuevo}"""


def construir_prompt_escriba_unidad(
    texto: str,
    etiqueta: str,
) -> str:
    return f"""{SYSTEM_PROMPT_ESCRIBA}

TAREA: Transformar el siguiente contenido en un bloque RAG único para etiqueta `{etiqueta}`.

ENTRADA:
{texto}"""


def invocar_escriba(
    prompt: str,
    *,
    on_paso: Callable[[str], None] | None = None,
    prefijo_log: str = "[ESCRIBA]",
    reintentos: int = ESCRIBA_REINTENTOS,
    timeout: int = OLLAMA_TIMEOUT,
) -> tuple[str, bool]:
    """
    Invoca Ollama con el prompt del Escriba.
    Retorna (texto, degradacion_fusion) — degradacion True si falló.
    """
    for intento in range(1, reintentos + 1):
        if on_paso:
            on_paso(f"{prefijo_log} Escriba · intento {intento}/{reintentos}...")
        try:
            salida = _postprocesar_salida_escriba(_llamar_ollama(prompt, timeout=timeout))
            if salida and not _restricciones_escriba_invalidas(salida):
                return salida, False
            if salida and intento < reintentos:
                if on_paso:
                    on_paso(f"{prefijo_log} Restricciones inválidas — reintento…")
                continue
            if salida:
                return salida, False
        except requests.exceptions.Timeout:
            if on_paso:
                on_paso(f"{prefijo_log} Timeout · intento {intento}.")
        except requests.exceptions.RequestException:
            break
    return "", True


def aplicar_escriba_a_textos(
    textos: list[str],
    etiqueta: str,
    *,
    es_codigo: bool = False,
    meta_pre_digestor: dict | None = None,
    on_paso: Callable[[str], None] | None = None,
) -> tuple[str, bool]:
    """
    Purga mecánica + Escriba LLM para uno o más fragmentos.
    Sin concatenación silenciosa: si falla LLM, devuelve el mejor bloque purgado único.
    """
    purgados = [
        purgar_previo_escriba(t, meta_pre_digestor=meta_pre_digestor)
        for t in textos
        if (t or "").strip()
    ]
    unicos = list(dict.fromkeys(p.strip() for p in purgados if p.strip()))
    if not unicos:
        return "", True
    if len(unicos) == 1:
        if es_cuerpo_rag_escriba(unicos[0]):
            return unicos[0], False
        prompt = construir_prompt_escriba_unidad(unicos[0], etiqueta)
        salida, deg = invocar_escriba(prompt, on_paso=on_paso)
        if salida:
            return salida, deg
        return unicos[0], True

    prompt = construir_prompt_escriba_consolidacion(unicos, etiqueta, es_codigo=es_codigo)
    salida, deg = invocar_escriba(prompt, on_paso=on_paso)
    if salida:
        return salida, deg
    # Rescate: mejor fragmento único (más largo con contenido operativo), sin concat
    mejor = max(unicos, key=len)
    return mejor, True


def fusionar_con_escriba(
    texto_existente: str,
    texto_nuevo: str,
    etiqueta: str,
    *,
    on_paso: Callable[[str], None] | None = None,
    timeout: int = 180,
) -> tuple[str, bool]:
    """
    Fusión Chroma vía Escriba. Retorna (texto, degradacion_fusion).
    degradacion_fusion=True → el caller debe ANIDAR o GUARDAR, sin concatenar.
    """
    existente = purgar_previo_escriba(texto_existente)
    nuevo = purgar_previo_escriba(texto_nuevo)
    if not existente.strip():
        return nuevo, False
    if not nuevo.strip():
        return existente, False

    prompt = construir_prompt_escriba_fusion(existente, nuevo, etiqueta)
    salida, deg = invocar_escriba(
        prompt,
        on_paso=on_paso,
        prefijo_log="[ARQUITECTO]",
        timeout=timeout,
    )
    if salida:
        return salida, False
    return "", True
