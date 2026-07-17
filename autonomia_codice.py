"""
Columna 5 v0.1 — Autonomía espejo.

Lee el Códice (Chroma + manual_v2) y valida si una regla simulada
pasa el filtro o choca con ley existente (Tribunal en seco).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PREFIJO = "[AUTONOMIA]"


def validar_regla_contra_codice(
    texto_regla: str,
    *,
    etiqueta: str | None = None,
    usar_llm: bool = True,
) -> dict:
    """
    Simula si un General (Tusk) puede proponer esta regla sin violar el Códice.

    Retorna dict con `aprobada`, `conflicto`, `motivo`, `colision`.
    """
    from arquitecto_archivo import buscar_anclaje_unificado
    from detector_conflictos import evaluar_colision
    from memoria_temporal import registrar_contexto_pegado
    from monarca_pipeline import inferir_etiqueta_por_contenido

    texto = (texto_regla or "").strip()
    if not texto:
        return {"aprobada": False, "motivo": "Texto vacío.", "conflicto": False}

    registrar_contexto_pegado(texto)
    etiqueta_efectiva = etiqueta or inferir_etiqueta_por_contenido(texto) or "#General"
    anclaje = buscar_anclaje_unificado(texto, etiqueta=etiqueta_efectiva)
    colision = evaluar_colision(
        texto,
        anclaje,
        meta_temporal={"fecha_inferida": None, "peso_temporal": "reciente"},
        etiquetas=[etiqueta_efectiva],
    )

    if colision.get("conflicto"):
        return {
            "aprobada": False,
            "conflicto": True,
            "motivo": colision.get("motivo", "Choque con Códice."),
            "etiqueta": etiqueta_efectiva,
            "similitud": colision.get("similitud"),
            "colision": colision,
        }

    sim = float(anclaje.get("sim_max_produccion") or 0.0)
    if sim >= 0.82:
        return {
            "aprobada": True,
            "conflicto": False,
            "motivo": f"Compatible con Códice (sim={sim:.2f}) — posible redundancia, no choque.",
            "etiqueta": etiqueta_efectiva,
            "similitud": sim,
            "colision": colision,
        }

    return {
        "aprobada": True,
        "conflicto": False,
        "motivo": f"Sin choque detectado (sim={sim:.2f}). Regla simulada pasa filtro v0.1.",
        "etiqueta": etiqueta_efectiva,
        "similitud": sim,
        "colision": colision,
    }


def _cmd_validar(texto: str, *, etiqueta: str | None) -> int:
    res = validar_regla_contra_codice(texto, etiqueta=etiqueta)
    estado = "APROBADA" if res.get("aprobada") else "RECHAZADA"
    print(f"{PREFIJO} {estado} · `{res.get('etiqueta')}` · {res.get('motivo')}")
    if res.get("conflicto"):
        print(f"{PREFIJO} Similitud anclaje: {res.get('similitud', 0):.2f}")
        return 2
    return 0 if res.get("aprobada") else 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Columna 5 v0.1 — validar regla simulada contra el Códice"
    )
    parser.add_argument("--texto", metavar="STR", help="Regla a validar")
    parser.add_argument("--archivo", metavar="PATH", help="Archivo con la regla")
    parser.add_argument("--etiqueta", metavar="#Tag", help="Etiqueta opcional")
    args = parser.parse_args()

    if args.archivo:
        texto = Path(args.archivo).read_text(encoding="utf-8", errors="replace")
    elif args.texto:
        texto = args.texto
    else:
        parser.print_help()
        return 1

    return _cmd_validar(texto, etiqueta=args.etiqueta)


if __name__ == "__main__":
    raise SystemExit(main())
