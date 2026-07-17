"""
Semáforo de posibilidad S2/S3 — verde / amarillo / rojo (sin peso numérico).

Verde: muy probable · Amarillo: revisar · Rojo: poco probable.
"""

from __future__ import annotations

import re
from typing import Any, Literal

Posibilidad = Literal["verde", "amarillo", "rojo"]

CLAVES_PERFIL = (
    "pregunta",
    "idea",
    "respuesta",
    "confirmacion_negacion",
    "orden",
    "especificacion",
    "vision",
)
CLAVES_PERFIL_LEGACY = ("pregunta", "idea", "respuesta", "confirmacion_negacion")
POS_VERDE: Posibilidad = "verde"
POS_AMARILLO: Posibilidad = "amarillo"
POS_ROJO: Posibilidad = "rojo"
POSIBILIDADES: tuple[Posibilidad, ...] = (POS_VERDE, POS_AMARILLO, POS_ROJO)

ETIQUETA_POSIBILIDAD = {
    POS_VERDE: "muy probable",
    POS_AMARILLO: "revisar",
    POS_ROJO: "poco probable",
}

PRIORIDAD_DOMINANTE = (
    "orden",
    "especificacion",
    "vision",
    "confirmacion_negacion",
    "respuesta",
    "idea",
    "pregunta",
)


def _es_color(val: Any) -> bool:
    return str(val or "").strip().lower() in POSIBILIDADES


def _normalizar_color(val: Any, *, default: Posibilidad = POS_ROJO) -> Posibilidad:
    v = str(val or "").strip().lower()
    if _es_color(v):
        return v  # type: ignore[return-value]
    return default


def _parse_float_flexible(val: Any) -> float:
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", ".")
    s = re.sub(r"[%\s]", "", s)
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        m = re.search(r"[\d.]+", s)
        return float(m.group(0)) if m else 0.0


def _pct_a_color(pct: float) -> Posibilidad:
    if pct >= 45.0:
        return POS_VERDE
    if pct >= 18.0:
        return POS_AMARILLO
    return POS_ROJO


def _normalizar_porcentajes_legacy(
    raw: Any,
    claves: tuple[str, ...] = CLAVES_PERFIL,
) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {k: 0.0 for k in claves}
    out: dict[str, float] = {}
    for clave in claves:
        out[clave] = max(0.0, min(100.0, _parse_float_flexible(raw.get(clave))))
    total = sum(out.values())
    if total <= 0:
        return {k: 0.0 for k in claves}
    if abs(total - 100.0) > 0.5:
        factor = 100.0 / total
        out = {k: round(v * factor, 1) for k, v in out.items()}
    return out


def es_perfil_color(perfil: dict[str, Any] | None) -> bool:
    if not perfil:
        return False
    return any(_es_color(v) for v in perfil.values())


def normalizar_perfil_posibilidad(
    raw: Any,
    claves: tuple[str, ...] = CLAVES_PERFIL,
) -> dict[str, Posibilidad]:
    """Acepta colores del LLM o % legacy y devuelve semáforo por clave."""
    if not isinstance(raw, dict):
        return {k: POS_ROJO for k in claves}

    if es_perfil_color(raw):
        return {k: _normalizar_color(raw.get(k), default=POS_ROJO) for k in claves}

    nums = _normalizar_porcentajes_legacy(raw, claves)
    if sum(nums.values()) <= 0:
        return {k: POS_ROJO for k in claves}
    return {k: _pct_a_color(nums[k]) for k in claves}


def intenciones_verdes(perfil: dict[str, Any]) -> list[str]:
    p = normalizar_perfil_posibilidad(perfil)
    return [k for k in CLAVES_PERFIL if p.get(k) == POS_VERDE]


def intenciones_verdes_legacy(perfil: dict[str, Any]) -> list[str]:
    """Verdes solo en las cuatro dimensiones S2 originales (telemetría resumen)."""
    p = normalizar_perfil_posibilidad(perfil)
    return [k for k in CLAVES_PERFIL_LEGACY if p.get(k) == POS_VERDE]


def intenciones_amarillas(perfil: dict[str, Any]) -> list[str]:
    p = normalizar_perfil_posibilidad(perfil)
    return [k for k in CLAVES_PERFIL if p.get(k) == POS_AMARILLO]


def requiere_revision_perfil(perfil: dict[str, Any]) -> bool:
    return bool(intenciones_amarillas(perfil))


def perfil_todo_rojo(perfil: dict[str, Any]) -> bool:
    p = normalizar_perfil_posibilidad(perfil)
    return all(p.get(k) == POS_ROJO for k in CLAVES_PERFIL)


def dominante_hint(perfil: dict[str, Any]) -> str:
    """Hint cuando hay uno o varios verdes; amarillo si no hay verdes."""
    p = normalizar_perfil_posibilidad(perfil)
    verdes = intenciones_verdes(p)
    if not verdes:
        amarillos = intenciones_amarillas(p)
        if amarillos:
            for k in PRIORIDAD_DOMINANTE:
                if k in amarillos:
                    return k
            return amarillos[0]
        return "basura_irreconocible"
    for k in PRIORIDAD_DOMINANTE:
        if k in verdes:
            return k
    return verdes[0]


def es_posibilidad(perfil: dict[str, Any], clave: str, color: Posibilidad) -> bool:
    p = normalizar_perfil_posibilidad(perfil)
    return p.get(clave) == color


def formatear_perfil_posibilidad(perfil: dict[str, Any]) -> str:
    p = normalizar_perfil_posibilidad(perfil)
    partes = [
        f"{k}={p.get(k, POS_ROJO)} ({ETIQUETA_POSIBILIDAD[p.get(k, POS_ROJO)]})"
        for k in CLAVES_PERFIL
    ]
    return " · ".join(partes)


def formatear_perfil_compacto(perfil: dict[str, Any]) -> str:
    p = normalizar_perfil_posibilidad(perfil)
    return " · ".join(f"{k}={p.get(k, POS_ROJO)}" for k in CLAVES_PERFIL)


def resumen_verdes_amarillos(perfil: dict[str, Any]) -> str:
    v = intenciones_verdes(perfil)
    a = intenciones_amarillas(perfil)
    partes: list[str] = []
    if v:
        partes.append(f"verdes={','.join(v)}")
    if a:
        partes.append(f"amarillos={','.join(a)} (revisar)")
    return " · ".join(partes) or "sin señal clara"


def normalizar_etiqueta_tema(raw: str, temas_conocidos: dict[str, str]) -> str:
    t = str(raw or "").strip()
    if not t:
        return ""
    if not t.startswith("#"):
        t = f"#{t.lstrip('#')}"
    return temas_conocidos.get(t.lower(), t)


def _normalizar_temas_lista(raw: Any, temas_conocidos: list[str]) -> list[str]:
    if not isinstance(raw, list):
        return ["#General"]
    conocidos = {t.lower(): t for t in temas_conocidos}
    out: list[str] = []
    for item in raw:
        t = str(item or "").strip()
        if not t:
            continue
        if not t.startswith("#"):
            t = f"#{t.lstrip('#')}"
        out.append(conocidos.get(t.lower(), t))
    return out[:4] or ["#General"]


def parsear_temas_posibilidad_s3(
    data: dict[str, Any],
    temas_conocidos: list[str],
) -> tuple[list[str], dict[str, Posibilidad]]:
    """
    Devuelve (temas_preliminares, temas_posibilidad).
    temas_preliminares = verdes + amarillos (hints al Analista).
  Lotes S3 usan solo verdes vía etiquetas_s3_verdes().
    """
    conocidos = {t.lower(): t for t in temas_conocidos}
    pos_raw = data.get("temas_posibilidad")
    if isinstance(pos_raw, dict) and pos_raw:
        pos: dict[str, Posibilidad] = {}
        hints: list[str] = []
        for raw_etiq, raw_color in pos_raw.items():
            etiq = normalizar_etiqueta_tema(str(raw_etiq), conocidos)
            if not etiq:
                continue
            color = _normalizar_color(raw_color, default=POS_AMARILLO)
            pos[etiq] = color
            if color in (POS_VERDE, POS_AMARILLO):
                if etiq not in hints:
                    hints.append(etiq)
        if hints:
            return hints[:4], pos

    if isinstance(pos_raw, list):
        pos_list: dict[str, Posibilidad] = {}
        hints_list: list[str] = []
        for item in pos_raw:
            if isinstance(item, dict):
                etiq = normalizar_etiqueta_tema(
                    str(item.get("etiqueta") or item.get("tema") or ""),
                    conocidos,
                )
                color = _normalizar_color(
                    item.get("posibilidad") or item.get("color"),
                    default=POS_VERDE,
                )
            else:
                etiq = normalizar_etiqueta_tema(str(item), conocidos)
                color = POS_VERDE
            if not etiq:
                continue
            pos_list[etiq] = color
            if color in (POS_VERDE, POS_AMARILLO) and etiq not in hints_list:
                hints_list.append(etiq)
        if hints_list:
            return hints_list[:4], pos_list

    temas = _normalizar_temas_lista(data.get("temas_preliminares"), temas_conocidos)
    return temas, {t: POS_VERDE for t in temas}


def etiquetas_s3_verdes(meta: dict[str, Any]) -> list[str]:
    """Etiquetas S3 con posibilidad verde — para lotes temáticos."""
    pos = meta.get("temas_posibilidad") or {}
    if isinstance(pos, dict) and pos:
        return [t for t, c in pos.items() if _normalizar_color(c) == POS_VERDE]
    temas = meta.get("temas_preliminares") or meta.get("temas_s3") or []
    if isinstance(temas, list):
        return [str(t) for t in temas if str(t).strip()]
    return []
