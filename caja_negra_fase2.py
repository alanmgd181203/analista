"""
Caja negra headless para corridas CLI Fase 2 (destilación con staging).

Escribe en logs_caja_negra/ (legible por Cursor) sin depender de Streamlit.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

PREFIJO = "[CAJA-NEGRA-FASE2]"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class RegistroCajaNegraFase2:
    """Acumula state compatible con puente_cursor por unidad y lote."""

    def __init__(
        self,
        *,
        checkpoint_id: str,
        habilitada: bool = True,
        rafagas_n: int = 0,
        shards_objetivo: int = 0,
        perfil_corrida: str = "",
    ) -> None:
        self.habilitada = bool(habilitada)
        self.checkpoint_id = checkpoint_id
        self.base_lote = ""
        self.state: dict[str, Any] = {}
        self.stats_track: dict[str, int] = {}
        self._unidad_inicio_utc = ""
        self.perfil_corrida = (perfil_corrida or "").strip()
        if not self.habilitada:
            return
        from monarca_modelos import modelo_director
        from puente_cursor import LOGS_CAJA_NEGRA_DIR, nuevo_base_caja_negra_rafaga

        tipo_lote = "fase2_destilacion"
        if self.perfil_corrida:
            tipo_lote = f"fase2_destilacion_{self.perfil_corrida}"
        self.base_lote = nuevo_base_caja_negra_rafaga(tipo_lote)
        modelo = os.environ.get("MONARCA_MODEL_DIRECTOR") or modelo_director()
        self.state = {
            "caja_negra_rafaga_base": self.base_lote,
            "caja_negra_ultimo_base": self.base_lote,
            "licuadora_log": [],
            "pipeline_fase": 1,
            "pipeline_paso": "Fase 2 — destilación (sin Códice)",
            "modo_corrida": tipo_lote,
            "checkpoint_id": checkpoint_id,
            "fase2_rafagas_lote": rafagas_n,
            "fase2_shards_objetivo": shards_objetivo,
            "fase2_track_contadores": {},
            "fase2_perfil": self.perfil_corrida,
            "fase2_modelo_director": modelo,
            "archivo_resultados": [],
            "ideas_etiquetadas": [],
        }
        LOGS_CAJA_NEGRA_DIR.mkdir(parents=True, exist_ok=True)

    @property
    def ruta_resumen(self) -> Path | None:
        if not self.base_lote:
            return None
        from puente_cursor import LOGS_CAJA_NEGRA_DIR

        return LOGS_CAJA_NEGRA_DIR / f"{self.base_lote}_01_resumen_general.md"

    def log(self, mensaje: str) -> None:
        if not self.habilitada:
            return
        log = list(self.state.get("licuadora_log") or [])
        log.append(mensaje)
        self.state["licuadora_log"] = log[-120:]

    def preparar_unidad(
        self,
        unidad: dict[str, Any],
        meta_cola: dict[str, Any],
    ) -> None:
        if not self.habilitada:
            return
        self._unidad_inicio_utc = _utc_now()
        self.state["licuadora_log"] = []
        self.state.pop("caja_negra_ultima_unidad_volcada", None)
        self.state.pop("fase2_tuberia_ejecutada", None)
        self.state.pop("fase2_omitido_staging", None)
        self.state.pop("fase2_destilado_previo", None)
        ctx = dict(meta_cola)
        if unidad.get("texto_crudo_unidad"):
            ctx.setdefault("texto_crudo_unidad", unidad["texto_crudo_unidad"])
        self.state["cola_contexto"] = ctx
        self.state["cola_unidad_id"] = str(unidad.get("id") or "")
        crudo = str(
            unidad.get("texto")
            or unidad.get("texto_crudo_unidad")
            or ""
        )
        self.state["entrada_cruda_ultima"] = crudo
        self.state["entrada_licuadora"] = crudo
        shard = str(unidad.get("checkpoint_shard") or "")
        self.log(
            f"[FASE2] Unidad {unidad.get('indice')}/{unidad.get('total')} · {shard} · "
            f"inicio={self._unidad_inicio_utc}"
        )

    def registrar_resultado_unidad(
        self,
        *,
        unidad: dict[str, Any],
        ideas: list[dict[str, Any]],
        texto_procesado: str,
        fragmentos_raw: list[str],
        fragmentos_destilados: list[str],
        track: str,
        shard_id: str,
        error: str = "",
    ) -> None:
        if not self.habilitada:
            return

        self.state["ideas_etiquetadas"] = list(ideas)
        self.state["texto_procesado_ultimo"] = texto_procesado
        self.state["fragmentos_destilados"] = fragmentos_destilados
        self.state["fragmentos_carnicero"] = fragmentos_raw

        enrut = {}
        for idea in ideas:
            enrut = dict(idea.get("enrutamiento_v5") or enrut)
            if enrut:
                break
        if enrut:
            self.state["cola_enrutamiento_ejecutado"] = enrut

        self.stats_track[track] = self.stats_track.get(track, 0) + 1
        contadores = dict(self.state.get("fase2_track_contadores") or {})
        contadores[track] = contadores.get(track, 0) + 1
        self.state["fase2_track_contadores"] = contadores
        self.state["fase2_tuberia_ejecutada"] = True
        self.state["fase2_unidad_fin_utc"] = _utc_now()

        self.log(
            f"[FASE2] Track={track} · shard={shard_id} · "
            f"fin={self.state['fase2_unidad_fin_utc']}"
        )
        if error:
            self.log(f"[FASE2] ERROR · {error[:300]}")
            self.state["ultimo_error_trace"] = error[:4000]

        self._escribir_unidad(error_trace=error)

    def registrar_omitido(
        self,
        unidad: dict[str, Any],
        shard_id: str,
        *,
        staging: Any | None = None,
    ) -> None:
        if not self.habilitada:
            return
        self.stats_track["omitido"] = self.stats_track.get("omitido", 0) + 1
        contadores = dict(self.state.get("fase2_track_contadores") or {})
        contadores["omitido"] = contadores.get("omitido", 0) + 1
        self.state["fase2_track_contadores"] = contadores
        self.state["fase2_tuberia_ejecutada"] = False
        self.state["fase2_omitido_staging"] = True
        self.state["fase2_unidad_fin_utc"] = _utc_now()

        ideas: list[dict[str, Any]] = []
        track = "omitido"
        texto_procesado = ""
        fragmentos_raw: list[str] = []
        fragmentos_destilados: list[str] = []
        if staging is not None:
            try:
                previo = staging.cargar_destilado(shard_id)
                self.state["fase2_destilado_previo"] = {
                    "guardado_utc": previo.get("guardado_utc"),
                    "track": previo.get("track"),
                }
                ideas = list(previo.get("ideas") or [])
                track = str(previo.get("track") or "omitido")
                texto_procesado = str(previo.get("texto_procesado") or "")
                fragmentos_raw = list(previo.get("fragmentos_raw") or [])
                fragmentos_destilados = list(previo.get("fragmentos_destilados") or [])
            except (OSError, FileNotFoundError, ValueError):
                pass

        self.state["ideas_etiquetadas"] = ideas
        self.state["texto_procesado_ultimo"] = texto_procesado
        self.state["fragmentos_destilados"] = fragmentos_destilados
        self.state["fragmentos_carnicero"] = fragmentos_raw

        enrut = {}
        for idea in ideas:
            enrut = dict(idea.get("enrutamiento_v5") or enrut)
            if enrut:
                break
        if enrut:
            self.state["cola_enrutamiento_ejecutado"] = enrut

        guardado = (self.state.get("fase2_destilado_previo") or {}).get("guardado_utc", "?")
        self.log(
            f"[FASE2] OMITIDO staging previo · shard={shard_id} · "
            f"tubería NO ejecutada · destilado={guardado} · track_previo={track}"
        )
        self._escribir_unidad()

    def _escribir_unidad(self, *, error_trace: str = "") -> None:
        from dashboard_ejecutivo import construir_buzon_analista
        from puente_cursor import escribir_modulos_caja_negra

        buzon = construir_buzon_analista(
            self.state,
            evento="FASE2_DESTILACION",
            tipo_corrida="fase2_destilacion",
            extra={
                "fase2": {
                    "checkpoint_id": self.checkpoint_id,
                    "solo_destilacion": True,
                    "shard": (self.state.get("cola_contexto") or {}).get(
                        "checkpoint_shard"
                    ),
                    "tuberia_ejecutada": bool(self.state.get("fase2_tuberia_ejecutada")),
                    "omitido_staging": bool(self.state.get("fase2_omitido_staging")),
                    "unidad_inicio_utc": self._unidad_inicio_utc or _utc_now(),
                    "unidad_fin_utc": self.state.get("fase2_unidad_fin_utc") or _utc_now(),
                    "destilado_previo": self.state.get("fase2_destilado_previo"),
                },
            },
        )
        if self.state.get("fase2_omitido_staging"):
            buzon["nota_revisor"] = (
                "OMITIDO: la tubería Fase 2 NO se ejecutó en esta corrida. "
                "Los datos mostrados provienen del destilado en staging previo."
            )
        escribir_modulos_caja_negra(
            self.state,
            buzon,
            tipo="fase2_destilacion",
            error_trace=error_trace,
        )

    def finalizar_lote(
        self,
        *,
        staging_resumen: dict[str, Any],
        stats_track: dict[str, int],
        unidades_procesadas: int,
    ) -> Path | None:
        if not self.habilitada:
            return None

        from puente_cursor import (
            DIAGNOSTICO_PATH,
            finalizar_reporte_rafaga_caja_negra,
            persistir_caja_negra,
        )

        self.state["fase2_resumen_lote"] = {
            "utc": _utc_now(),
            "checkpoint_id": self.checkpoint_id,
            "unidades_corrida": unidades_procesadas,
            "tracks": dict(stats_track),
            "staging": dict(staging_resumen),
        }
        self.log(
            f"[FASE2] Cierre lote · procesadas={unidades_procesadas} · "
            f"tracks={stats_track}"
        )

        finalizar_reporte_rafaga_caja_negra(self.state, base=self.base_lote)
        self._append_pie_fase2(staging_resumen, stats_track, unidades_procesadas)

        tipo, path = persistir_caja_negra(self.state)
        if path and unidades_procesadas >= int(
            staging_resumen.get("objetivo_shards") or 0
        ):
            self._purgar_lotes_parciales_mismo_perfil()
        if path:
            print(
                f"{PREFIJO} Índice → {DIAGNOSTICO_PATH.name} · "
                f"lote `{self.base_lote}`",
                flush=True,
            )
            if self.ruta_resumen:
                print(
                    f"{PREFIJO} Resumen → logs_caja_negra/{self.ruta_resumen.name}",
                    flush=True,
                )
        return path

    def _append_pie_fase2(
        self,
        staging_resumen: dict[str, Any],
        stats_track: dict[str, int],
        unidades_procesadas: int,
    ) -> None:
        path = self.ruta_resumen
        if path is None or not path.is_file():
            return
        lineas = [
            "",
            "---",
            "",
            "## Cierre Fase 2 — destilación (sin Códice)",
            "",
            f"- **Checkpoint:** `{self.checkpoint_id}`",
            f"- **Modelo Director:** `{self.state.get('fase2_modelo_director', '?')}`",
            f"- **Perfil corrida:** `{self.state.get('fase2_perfil') or 'default'}`",
            f"- **Unidades en esta corrida:** {unidades_procesadas}",
            f"- **Staging completados:** "
            f"{staging_resumen.get('fase2_completados', 0)}/"
            f"{staging_resumen.get('objetivo_shards', '?')}",
            f"- **Estado staging:** `{staging_resumen.get('estado_fase2', '?')}`",
            f"- **Ráfagas en lote:** {staging_resumen.get('rafagas_seleccionadas', 0)}",
            "",
            "### Distribución de tracks (esta corrida)",
            "",
        ]
        if stats_track:
            omitidos = int(stats_track.get("omitido") or 0)
            errores = int(stats_track.get("error") or 0)
            redestilados = sum(
                n for k, n in stats_track.items() if k not in ("omitido", "error")
            )
            lineas.extend(
                [
                    "",
                    "### Re-destilación vs omitidos",
                    "",
                    f"- **Re-destilados (tubería ejecutada):** {redestilados}",
                    f"- **Omitidos (staging previo):** {omitidos}",
                    f"- **Errores:** {errores}",
                ]
            )
            for track, n in sorted(stats_track.items()):
                lineas.append(f"- `{track}`: **{n}**")
        else:
            lineas.append("- _Sin unidades procesadas._")
        lineas.extend(
            [
                "",
                "### Nota",
                "",
                "Fase 2 no escribe al Códice ni Chroma producción. "
                "Track B quedó en `PENDIENTE_FASE3` hasta `correr_fase3_codice.py`.",
                "",
            ]
        )
        try:
            contenido = path.read_text(encoding="utf-8")
            if "## Cierre Fase 2" not in contenido:
                path.write_text(contenido.rstrip() + "\n".join(lineas), encoding="utf-8")
        except OSError:
            pass

    def _purgar_lotes_parciales_mismo_perfil(self) -> None:
        """Elimina lotes incompletos previos del mismo perfil (evita confusión en auditoría)."""
        if not self.base_lote:
            return
        from puente_cursor import LOGS_CAJA_NEGRA_DIR

        sufijo = f"_fase2_destilacion_{self.perfil_corrida}" if self.perfil_corrida else "_fase2_destilacion"
        if not LOGS_CAJA_NEGRA_DIR.is_dir():
            return
        bases_vistos: set[str] = set()
        for path in sorted(LOGS_CAJA_NEGRA_DIR.glob(f"*{sufijo}_01_resumen_general.md")):
            base = path.name.replace("_01_resumen_general.md", "")
            if base == self.base_lote or base in bases_vistos:
                continue
            bases_vistos.add(base)
            for patron in (
                f"{base}_01_resumen_general.md",
                f"{base}_02_volcado_crudo.txt",
            ):
                p = LOGS_CAJA_NEGRA_DIR / patron
                if p.is_file():
                    try:
                        p.unlink()
                    except OSError:
                        pass

    def fabricar_on_progreso(
        self,
        on_print: Callable[[str], None] | None = None,
    ) -> Callable[[str], None]:
        def avisar(msg: str) -> None:
            if on_print:
                on_print(msg)
            self.log(msg)

        return avisar
