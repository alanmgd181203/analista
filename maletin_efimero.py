"""
Maletín efímero — código solo en RAM como contexto de procesamiento.

El script no persiste en cola ni en el códice. Durante la unidad alimenta Analista,
compostera (espejo/reductor) y Traductor con símbolos y conceptos destilados —
nunca bloques ``` de fuente en el árbol. Se purga al cerrar la unidad.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from threading import Lock
from typing import Any

PREFIJO = "[MALETIN-EFIMERO]"
_PREVIEW_LINEAS = 12
_MAX_CONTEXTO_ANALISTA = 1200

_store: dict[str, dict[str, Any]] = {}
_lock = Lock()

_PATRON_DEF = re.compile(r"^\s*def\s+(\w+)\s*\(", re.M)
_PATRON_CLASS = re.compile(r"^\s*class\s+(\w+)", re.M)
_PATRON_IMPORT = re.compile(r"^\s*(?:from\s+\S+\s+)?import\s+(.+)$", re.M)
_PATRON_CONST = re.compile(
    r"^\s*([A-Z][A-Z0-9_]{2,})\s*=",
    re.M,
)
_PATRON_ENV = re.compile(
    r"(?:os\.getenv|os\.environ)\(\s*['\"](\w+)['\"]",
    re.M,
)
_PATRON_LOAD_DOTENV = re.compile(r"load_dotenv\s*\(", re.M)

_PAT_EXPLICACION_UTIL = re.compile(
    r"(\*\*IA \(EXPLICACION_UTIL[^\n]*\*\*\s*)(.*?)"
    r"(?=\n\*\*IA \(TEXTO|\n\*\*IA \(crudo|\n### |\n---\s*\n|\Z)",
    re.DOTALL | re.IGNORECASE,
)
_PAT_ANEXO_MALETIN_LEGACY = re.compile(
    r"\n---\n\n### Apoyo técnico \(maletín[\s\S]*?(?=\n---|\Z)",
    re.IGNORECASE,
)
_PAT_CRISTALIZACION_EFIMERA = re.compile(
    r"\n\[CRISTALIZACIÓN EFÍMERA[\s\S]*?(?=\n### |\n---|\Z)",
    re.IGNORECASE,
)

_STOPWORDS = frozenset(
    """
    el la los las un una unos unas de del al a y o en con por para que es son se su sus
    the and or in with for to is are of a an
    """.split()
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha16(codigo: str) -> str:
    return hashlib.sha256(codigo.encode("utf-8")).hexdigest()[:16]


def metadata_publica(codigo: str, *, lenguaje: str = "python") -> dict[str, Any]:
    """Metadata persistible en cola/frontmatter — sin cuerpo del script."""
    t = (codigo or "").strip()
    lineas = t.splitlines()
    preview = "\n".join(lineas[:_PREVIEW_LINEAS])
    return {
        "lenguaje": (lenguaje or "python").strip() or "python",
        "chars": len(t),
        "lineas_totales": len(lineas),
        "sha256": _sha16(t),
        "preview": preview,
        "efimero": True,
    }


def registrar_maletin(
    unidad_id: str,
    codigo: str,
    *,
    lenguaje: str = "python",
) -> dict[str, Any]:
    """Guarda el script en RAM; devuelve metadata para JSON/YAML."""
    uid = (unidad_id or "").strip()
    t = (codigo or "").strip()
    if not uid or len(t) < 24:
        return {}
    meta = metadata_publica(t, lenguaje=lenguaje)
    with _lock:
        _store[uid] = {
            "codigo": t,
            "lenguaje": meta["lenguaje"],
            "registrado_utc": _utc_now(),
            **meta,
        }
    return meta


def resolver_maletin(unidad_id: str) -> str:
    """Cuerpo completo en RAM (solo uso interno del pipeline)."""
    uid = (unidad_id or "").strip()
    if not uid:
        return ""
    with _lock:
        entry = _store.get(uid)
        if not entry:
            return ""
        return str(entry.get("codigo") or "")


def tiene_maletin(unidad_id: str) -> bool:
    return bool(resolver_maletin(unidad_id))


def purgar_maletin(unidad_id: str) -> bool:
    uid = (unidad_id or "").strip()
    if not uid:
        return False
    with _lock:
        return _store.pop(uid, None) is not None


def contexto_para_analista(codigo: str, *, max_chars: int = _MAX_CONTEXTO_ANALISTA) -> str:
    """
    Extracto operativo para el Analista: símbolos y variables, no el script entero.
    """
    t = (codigo or "").strip()
    if not t:
        return ""

    defs = _PATRON_DEF.findall(t)[:12]
    clases = _PATRON_CLASS.findall(t)[:6]
    imports: list[str] = []
    for m in _PATRON_IMPORT.findall(t)[:8]:
        imports.append(m.strip()[:80])
    consts = list(dict.fromkeys(_PATRON_CONST.findall(t)))[:16]
    envs = list(dict.fromkeys(_PATRON_ENV.findall(t)))[:12]
    dotenv = bool(_PATRON_LOAD_DOTENV.search(t))

    partes: list[str] = ["[CRISTALIZACIÓN EFÍMERA — solo contexto, no idea]"]
    if defs:
        partes.append(f"funciones: {', '.join(defs)}")
    if clases:
        partes.append(f"clases: {', '.join(clases)}")
    if consts:
        partes.append(f"constantes: {', '.join(consts)}")
    if envs:
        partes.append(f"env: {', '.join(envs)}")
    if dotenv:
        partes.append("usa load_dotenv")
    if imports:
        partes.append("imports: " + "; ".join(imports))

    out = "\n".join(partes).strip()
    if len(out) > max_chars:
        return out[: max_chars - 3].rstrip() + "..."
    return out


def _reextraer_desde_crudo(texto_crudo: str) -> str:
    if not (texto_crudo or "").strip():
        return ""
    try:
        from pre_digestor import extraer_codigo_global

        enc, _ = extraer_codigo_global(texto_crudo)
        if enc and enc.chars >= 24:
            return enc.codigo_completo
    except ImportError:
        pass
    return ""


def resolver_desde_cola(ctx: dict[str, Any] | None) -> str:
    """
    Obtiene código para la unidad en curso: RAM → legacy JSON → re-scan del crudo.
    """
    if not ctx:
        return ""
    uid = str(ctx.get("unidad_id") or ctx.get("id") or "").strip()
    if uid:
        en_ram = resolver_maletin(uid)
        if en_ram:
            return en_ram

    legacy = str(ctx.get("codigo_puro_extraido") or "").strip()
    if legacy and uid:
        registrar_maletin(uid, legacy)
        return legacy
    if legacy:
        return legacy

    crudo = str(ctx.get("texto_crudo_unidad") or "").strip()
    if crudo and uid:
        extraido = _reextraer_desde_crudo(crudo)
        if extraido:
            registrar_maletin(uid, extraido)
            return extraido
    return _reextraer_desde_crudo(crudo) if crudo else ""


def _tokens_comparacion(texto: str) -> set[str]:
    return {
        w
        for w in re.findall(r"[\wáéíóúñ]{3,}", (texto or "").lower())
        if w not in _STOPWORDS
    }


def _cuerpo_fragmento(fragmento: str) -> str:
    t = (fragmento or "").strip()
    t = re.sub(r"^\*\*[^:]+:\*\*\s*", "", t)
    t = re.sub(r"^\*\*.+?\*\*:\s*", "", t)
    t = re.sub(r"^[-*]\s+", "", t)
    return t.strip()


def _fragmento_redundante(fragmento: str, prosa: str, *, umbral: float = 0.72) -> bool:
    """True si el fragmento ya está cubierto por la prosa del módulo."""
    cuerpo = _cuerpo_fragmento(fragmento)
    prosa_low = prosa.lower()
    if len(cuerpo) > 24 and cuerpo.lower() in prosa_low:
        return True
    ft = _tokens_comparacion(cuerpo or fragmento)
    if len(ft) < 3:
        return True
    pt = _tokens_comparacion(prosa)
    if not pt:
        return False
    solape = len(ft & pt) / len(ft)
    if solape >= umbral:
        return True
    idents = set(re.findall(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b", cuerpo.lower()))
    if idents and all(ident in prosa_low for ident in idents) and solape >= 0.45:
        return True
    return False


def _prosa_comparable_modulo(destilado: str, prosa_contexto: str = "") -> str:
    """Texto del módulo sin anexos legacy del maletín ni bloques ```."""
    base = (destilado or prosa_contexto or "").strip()
    base = _PAT_ANEXO_MALETIN_LEGACY.sub("", base)
    base = _PAT_CRISTALIZACION_EFIMERA.sub("", base)
    base = re.sub(r"```[\s\S]*?```", " ", base)
    base = re.sub(r"\*\*IA \(TEXTO COMPLETO[^\n]*\*\*:[\s\S]*", " ", base, flags=re.I)
    return re.sub(r"\s+", " ", base).strip()


def _fragmentos_desde_concepto(concepto: str) -> list[str]:
    if not (concepto or "").strip():
        return []
    partes: list[str] = []
    for bloque in re.split(r"(?m)^###\s+Concepto:", concepto):
        bloque = bloque.strip()
        if not bloque:
            continue
        for linea in bloque.splitlines():
            ln = linea.strip()
            if not ln or ln.startswith("#"):
                continue
            if re.match(r"^\*\*\w+", ln):
                partes.append(ln)
            elif len(ln) > 48:
                partes.append(ln)
    if not partes and concepto.strip():
        for parrafo in re.split(r"\n\s*\n", concepto.strip()):
            p = parrafo.strip()
            if len(p) > 40:
                partes.append(p)
    return partes


def _fragmentos_desde_simbolos(simbolos: str, prosa: str) -> list[str]:
    """Ideas mínimas desde símbolos — solo si no están ya en la prosa."""
    if not simbolos:
        return []
    prosa_low = prosa.lower()
    out: list[str] = []
    for linea in simbolos.splitlines():
        ln = linea.strip()
        if not ln or ln.startswith("["):
            continue
        if ":" not in ln:
            continue
        clave, _, resto = ln.partition(":")
        valores = [v.strip() for v in resto.split(",") if v.strip()]
        for val in valores[:8]:
            if val.lower() in prosa_low:
                continue
            if clave.lower().startswith("funcion"):
                out.append(f"Incluye la función {val} en el diseño.")
            elif clave.lower().startswith("const"):
                out.append(f"Variable de configuración relevante: {val}.")
            elif clave.lower() == "env":
                out.append(f"Requiere variable de entorno {val}.")
    return out


def _nota_fragmento_incompleto(
    incompleto: bool,
    detalle: str,
    prosa: str,
) -> str:
    if not incompleto:
        return ""
    if "incompleto" in prosa.lower() or "truncado" in prosa.lower():
        return ""
    nota = "Nota: el fragmento de código en origen venía incompleto — validar antes de operar."
    det = (detalle or "").strip()
    if det and not re.search(r"def\s+\w+|import\s+|\.\.\.", det):
        nota = (
            "Nota: el fragmento de código en origen venía incompleto "
            f"({det[:80]}) — validar antes de operar."
        )
    return nota


def _fusionar_complementos_en_modulo(
    destilado: str,
    complementos: list[str],
    nota_incompleta: str = "",
) -> str:
    base = _PAT_ANEXO_MALETIN_LEGACY.sub("", (destilado or "").strip())
    base = _PAT_CRISTALIZACION_EFIMERA.sub("", base).strip()
    lineas = [c.strip() for c in complementos if c.strip()]
    if nota_incompleta.strip():
        lineas.append(nota_incompleta.strip())
    if not lineas:
        return base
    bloque_nuevo = "\n".join(f"- {ln}" if not ln.startswith("-") else ln for ln in lineas)

    match = _PAT_EXPLICACION_UTIL.search(base)
    if match:
        cuerpo = match.group(2).rstrip()
        insert = f"\n{bloque_nuevo}"
        return base[: match.start(2)] + cuerpo + insert + base[match.end(2) :]

    anexo = f"\n\n**Lógica cristalizada del código:**\n{bloque_nuevo}"
    if "\n---\n" in base:
        return base.replace("\n---\n", f"{anexo}\n\n---\n", 1)
    return base.rstrip() + anexo


def cristalizar_maletin_en_modulo(
    destilado_modulo: str,
    ctx: dict[str, Any] | None,
    *,
    prosa_contexto: str = "",
) -> tuple[str, dict[str, Any]]:
    """
    Analiza el maletín, compara con la prosa del módulo, fusiona solo novedades
  y descarta el código (sin anexo de fuente ni bloques ```).
    """
    codigo = resolver_desde_cola(ctx)
    if not codigo:
        return (destilado_modulo or "").strip(), {
            "accion": "omitido",
            "motivo": "sin maletín en RAM",
            "codigo_descartado": False,
        }

    prosa = _prosa_comparable_modulo(destilado_modulo, prosa_contexto)
    enc = (ctx or {}).get("codigo_encapsulado") or {}
    if not isinstance(enc, dict):
        enc = {}
    lang = str(enc.get("lenguaje") or "python")

    concepto = _concepto_prosa_desde_codigo(
        codigo,
        prosa_contexto=prosa,
        lenguaje=lang,
    )
    simbolos = contexto_para_analista(codigo)

    incompleto = bool((ctx or {}).get("codigo_incompleto_origen"))
    detalle_inc = ""
    if incompleto:
        from validacion_codigo import detectar_codigo_incompleto_en_origen

        inc, detalle_inc = detectar_codigo_incompleto_en_origen(codigo)
        incompleto = inc or incompleto

    candidatos: list[str] = []
    candidatos.extend(_fragmentos_desde_concepto(concepto))
    if not incompleto:
        candidatos.extend(_fragmentos_desde_simbolos(simbolos, prosa))

    vistos: set[str] = set()
    novedades: list[str] = []
    for frag in candidatos:
        norm = re.sub(r"\s+", " ", frag.lower())[:120]
        if norm in vistos:
            continue
        vistos.add(norm)
        if not _fragmento_redundante(frag, prosa):
            novedades.append(frag)

    nota_inc = _nota_fragmento_incompleto(incompleto, detalle_inc, prosa)

    if not novedades and not nota_inc:
        return (destilado_modulo or "").strip(), {
            "accion": "descartado",
            "motivo": "código redundante con la prosa del módulo",
            "codigo_descartado": True,
            "fragmentos": 0,
        }

    fusionado = _fusionar_complementos_en_modulo(
        destilado_modulo or "",
        novedades,
        nota_inc,
    )
    accion = "complementado" if novedades else "pendiente_validacion"
    return fusionado.strip(), {
        "accion": accion,
        "motivo": "ideas del código fusionadas en el módulo"
        if novedades
        else "solo nota de validación por origen incompleto",
        "codigo_descartado": True,
        "fragmentos": len(novedades),
        "incompleto_origen": incompleto,
    }


def contexto_desde_cola(ctx: dict[str, Any] | None) -> str:
    codigo = resolver_desde_cola(ctx)
    if not codigo:
        return ""
    return contexto_para_analista(codigo)


def _concepto_prosa_desde_codigo(
    codigo: str,
    *,
    prosa_contexto: str = "",
    lenguaje: str = "python",
) -> str:
    """Traduce el maletín a protocolo conceptual — sin adjuntar código fuente."""
    from destilador import traducir_codigo_a_concepto
    from monarca_pipeline import es_contenido_meta_pipeline, extirpar_meta_autoridad
    from separador_tierras import BloqueCodigo, bloque_codigo_es_operativo

    t = (codigo or "").strip()
    if not t:
        return ""
    bloque = BloqueCodigo(
        indice=0,
        lenguaje=(lenguaje or "python").strip() or "python",
        codigo=t,
        contexto_antes=(prosa_contexto or "")[:3000],
        contexto_despues="",
    )
    if not bloque_codigo_es_operativo(bloque):
        return ""
    try:
        traduccion = traducir_codigo_a_concepto(
            bloque.contexto_antes,
            bloque.codigo,
            bloque.lenguaje,
        )
        texto = extirpar_meta_autoridad((traduccion.get("texto") or "").strip())
        if not texto or es_contenido_meta_pipeline(texto):
            return ""
        if "```" in texto:
            texto = re.sub(r"```[\s\S]*?```", "", texto).strip()
        return texto
    except Exception:
        return ""


def apoyo_maletin_para_compostera(
    ctx: dict[str, Any] | None,
    *,
    prosa_contexto: str = "",
    incompleto: bool | None = None,
    destilado_modulo: str = "",
) -> str:
    """
    Legacy: si hay destilado_modulo, delega en cristalización (fusión + descarte).
    Sin destilado, devuelve solo extracto interno (Analista / depuración).
    """
    if (destilado_modulo or "").strip():
        fusionado, _ = cristalizar_maletin_en_modulo(
            destilado_modulo,
            ctx,
            prosa_contexto=prosa_contexto,
        )
        return fusionado

    codigo = resolver_desde_cola(ctx)
    if not codigo and ctx:
        simbolos_previos = str(ctx.get("contexto_maletin") or "").strip()
        if simbolos_previos:
            return simbolos_previos

    partes: list[str] = []
    simbolos = contexto_para_analista(codigo) if codigo else ""
    if simbolos:
        partes.append(simbolos)

    enc = (ctx or {}).get("codigo_encapsulado") or {}
    if not isinstance(enc, dict):
        enc = {}
    lang = str(enc.get("lenguaje") or "python")
    if codigo:
        concepto = _concepto_prosa_desde_codigo(
            codigo,
            prosa_contexto=prosa_contexto,
            lenguaje=lang,
        )
        if concepto:
            partes.append(
                "### Apoyo técnico (maletín — sin fuente)\n\n" + concepto
            )

    if incompleto is None:
        incompleto = bool((ctx or {}).get("codigo_incompleto_origen"))
    if incompleto:
        partes.append(
            "⚠️ *Código truncado en origen — no operar sin revisar fuente completa.*"
        )

    return "\n\n".join(p for p in partes if p.strip())


def purgar_desde_cola(ctx: dict[str, Any] | None) -> bool:
    if not ctx:
        return False
    uid = str(ctx.get("unidad_id") or ctx.get("id") or "").strip()
    return purgar_maletin(uid) if uid else False
