"""
Staging Fase 2 — destilación completa sin Bibliotecario ni persistencia al Códice.

Cada unidad procesada por la tubería (V5 + MAP + Escriba + pasaportes) se serializa
en destilados/ para que Fase 3 ejecute Arquitecto / Track B por ráfaga.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent
STAGING_FASE2_ROOT = ROOT / "data" / "staging_fase2"
PREFIJO = "[STAGING-FASE2]"
VERSION = 1


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _log(msg: str) -> None:
    print(f"{PREFIJO} {msg}")


def _rafaga_por_shard(rafagas: list[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for r in rafagas:
        rid = str(r.get("id") or "")
        for sid in r.get("shard_ids") or []:
            out[str(sid)] = rid
    return out


class StagingFase2Store:
    """Checkpoint intermedio entre Aduana (Fase 1) y Códice (Fase 3)."""

    def __init__(
        self,
        checkpoint_id: str,
        *,
        checkpoint_dir: str | Path | None = None,
    ) -> None:
        cid = (checkpoint_id or "").strip()
        if not cid:
            raise ValueError("checkpoint_id requerido")
        self.checkpoint_id = cid
        self.base = STAGING_FASE2_ROOT / cid
        self.destilados_dir = self.base / "destilados"
        self.manifest_path = self.base / "manifest.json"
        self.progreso_log_path = self.base / "progreso_fase2.log"

    def log_progreso(self, mensaje: str) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        linea = f"[{_utc_now()}] {mensaje}\n"
        with open(self.progreso_log_path, "a", encoding="utf-8") as fh:
            fh.write(linea)

    def _leer_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.is_file():
            return {}
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def _escribir_manifest(self, manifest: dict[str, Any]) -> None:
        self.base.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def iniciar_o_reanudar(
        self,
        *,
        fuente_checkpoint: str,
        checkpoint_dir: str | Path | None = None,
        rafagas_seleccionadas: list[dict[str, Any]] | None = None,
        shard_ids_objetivo: list[str] | None = None,
    ) -> dict[str, Any]:
        manifest = self._leer_manifest()
        if not manifest:
            manifest = {
                "version": VERSION,
                "checkpoint_id": self.checkpoint_id,
                "fuente_checkpoint": fuente_checkpoint,
                "checkpoint_dir": str(checkpoint_dir or ""),
                "creado_utc": _utc_now(),
                "actualizado_utc": _utc_now(),
                "estado_fase2": "en_progreso",
                "estado_fase3": "pendiente",
                "rafagas_seleccionadas": [],
                "shard_ids_objetivo": [],
                "fase2_completados": [],
                "fase3_completados": [],
                "errores_fase2": [],
                "errores_fase3": [],
            }
        manifest["actualizado_utc"] = _utc_now()
        if rafagas_seleccionadas is not None:
            manifest["rafagas_seleccionadas"] = [
                {
                    "id": r.get("id"),
                    "indice": r.get("indice"),
                    "tamano": r.get("tamano"),
                    "shard_ids": list(r.get("shard_ids") or []),
                }
                for r in rafagas_seleccionadas
            ]
        if shard_ids_objetivo is not None:
            manifest["shard_ids_objetivo"] = list(shard_ids_objetivo)
        self.destilados_dir.mkdir(parents=True, exist_ok=True)
        self._escribir_manifest(manifest)
        completados = len(manifest.get("fase2_completados") or [])
        objetivo = len(manifest.get("shard_ids_objetivo") or [])
        self.log_progreso(
            f"Iniciado/reanudado · objetivo={objetivo} shard(s) · "
            f"fase2={completados} listo(s)"
        )
        return {
            "reanudado": completados > 0,
            "fase2_completados": completados,
            "objetivo": objetivo,
        }

    def purgar_shards_fase2(self, shard_ids: list[str]) -> int:
        """Elimina destilados y saca shards de fase2_completados (re-destilación)."""
        manifest = self._leer_manifest()
        completados = list(manifest.get("fase2_completados") or [])
        purgados = 0
        for raw in shard_ids:
            sid = (raw or "").strip()
            if not sid:
                continue
            path = self.destilados_dir / _nombre_destilado(sid)
            if path.is_file():
                path.unlink()
                purgados += 1
            if sid in completados:
                completados.remove(sid)
        manifest["fase2_completados"] = completados
        objetivo = manifest.get("shard_ids_objetivo") or []
        if objetivo and len(completados) < len(objetivo):
            manifest["estado_fase2"] = "en_progreso"
        elif not completados:
            manifest["estado_fase2"] = "pendiente"
        manifest["actualizado_utc"] = _utc_now()
        self._escribir_manifest(manifest)
        if purgados:
            self.log_progreso(f"Purgados {purgados} destilado(s) · re-destilación")
        return purgados

    def purgar_fuera_objetivo(self, shard_ids_objetivo: list[str]) -> int:
        """Quita destilados y entradas de manifest que no pertenecen al lote actual."""
        objetivo = {(s or "").strip() for s in shard_ids_objetivo if (s or "").strip()}
        if not objetivo:
            return 0
        manifest = self._leer_manifest()
        extras = [
            s
            for s in (manifest.get("fase2_completados") or [])
            if s not in objetivo
        ]
        n = self.purgar_shards_fase2(extras) if extras else 0
        if self.destilados_dir.is_dir():
            for path in self.destilados_dir.glob("*_destilado.json"):
                sid = path.name.replace("_destilado.json", ".json")
                if sid not in objetivo and path.is_file():
                    try:
                        path.unlink()
                        n += 1
                    except OSError:
                        pass
        return n

    def esta_completado_fase2(self, shard_id: str) -> bool:
        manifest = self._leer_manifest()
        sid = (shard_id or "").strip()
        if sid in (manifest.get("fase2_completados") or []):
            return True
        return (self.destilados_dir / f"{_nombre_destilado(sid)}").is_file()

    def esta_completado_fase3(self, shard_id: str) -> bool:
        manifest = self._leer_manifest()
        return (shard_id or "").strip() in (manifest.get("fase3_completados") or [])

    def guardar_destilado(self, record: dict[str, Any]) -> str:
        sid = str(record.get("shard_id") or record.get("checkpoint_shard") or "")
        if not sid:
            raise ValueError("shard_id requerido en destilado")
        self.destilados_dir.mkdir(parents=True, exist_ok=True)
        nombre = _nombre_destilado(sid)
        path = self.destilados_dir / nombre
        payload = dict(record)
        payload["version"] = VERSION
        payload["guardado_utc"] = _utc_now()
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        manifest = self._leer_manifest()
        completados = list(manifest.get("fase2_completados") or [])
        if sid not in completados:
            completados.append(sid)
        manifest["fase2_completados"] = completados
        manifest["actualizado_utc"] = _utc_now()
        objetivo = manifest.get("shard_ids_objetivo") or []
        if objetivo and len(completados) >= len(objetivo):
            manifest["estado_fase2"] = "completado"
        else:
            manifest["estado_fase2"] = "en_progreso"
        self._escribir_manifest(manifest)
        self.log_progreso(
            f"Destilado · {sid} · track={record.get('track', '?')} · "
            f"{len(completados)}/{len(objetivo) or '?'}"
        )
        return nombre

    def registrar_error_fase2(self, shard_id: str, error: str) -> None:
        manifest = self._leer_manifest()
        errores = list(manifest.get("errores_fase2") or [])
        errores.append({"shard_id": shard_id, "error": error[:500], "utc": _utc_now()})
        manifest["errores_fase2"] = errores[-50:]
        manifest["actualizado_utc"] = _utc_now()
        self._escribir_manifest(manifest)
        self.log_progreso(f"ERROR fase2 · {shard_id} · {error[:120]}")

    def cargar_destilado(self, shard_id: str) -> dict[str, Any]:
        path = self.destilados_dir / _nombre_destilado(shard_id)
        if not path.is_file():
            raise FileNotFoundError(f"Destilado no encontrado: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}

    def marcar_fase3_completado(
        self,
        shard_id: str,
        *,
        resultados: list[dict[str, Any]] | None = None,
        detalle: str = "",
    ) -> None:
        sid = (shard_id or "").strip()
        manifest = self._leer_manifest()
        completados = list(manifest.get("fase3_completados") or [])
        if sid not in completados:
            completados.append(sid)
        manifest["fase3_completados"] = completados
        manifest["actualizado_utc"] = _utc_now()
        objetivo = manifest.get("shard_ids_objetivo") or []
        if objetivo and len(completados) >= len(objetivo):
            manifest["estado_fase3"] = "completado"
        else:
            manifest["estado_fase3"] = "en_progreso"
        if resultados is not None:
            manifest.setdefault("ultimos_resultados_fase3", {})[sid] = {
                "utc": _utc_now(),
                "n": len(resultados),
                "detalle": detalle[:200],
            }
        self._escribir_manifest(manifest)
        self.log_progreso(
            f"Fase3 OK · {sid} · {len(completados)}/{len(objetivo) or '?'}"
        )

    def registrar_sync_codice(
        self,
        *,
        bloques: int,
        fragmentos: int,
    ) -> None:
        manifest = self._leer_manifest()
        manifest["codice_sync_utc"] = _utc_now()
        manifest["codice_sync_bloques"] = bloques
        manifest["codice_sync_fragmentos"] = fragmentos
        manifest["actualizado_utc"] = _utc_now()
        self._escribir_manifest(manifest)
        self.log_progreso(
            f"Sync Códice OK · {bloques} bloque(s) · {fragmentos} fragmento(s)"
        )

    def registrar_reparacion_manual(self, stats: dict[str, Any]) -> None:
        manifest = self._leer_manifest()
        manifest["manual_reparacion_utc"] = _utc_now()
        manifest["manual_reparacion_stats"] = dict(stats)
        manifest["actualizado_utc"] = _utc_now()
        self._escribir_manifest(manifest)
        self.log_progreso(
            f"Reparación manual OK · sandbox={stats.get('sandbox_bloques', 0)} · "
            f"codice={stats.get('codice_fragmentos', 0)}"
        )

    def registrar_checkpoint_fundacional_cerrado(
        self,
        *,
        notas: str = "",
        evaluacion_operativa: str = "",
        evaluacion_editorial: str = "",
    ) -> None:
        """Sella el pipeline fundacional F1→F3 como cerrado (sin re-correr Analista)."""
        manifest = self._leer_manifest()
        manifest["checkpoint_fundacional_cerrado_utc"] = _utc_now()
        manifest["checkpoint_fundacional_estado"] = "cerrado"
        if notas:
            manifest["checkpoint_fundacional_notas"] = notas[:500]
        if evaluacion_operativa:
            manifest["evaluacion_operativa"] = evaluacion_operativa[:80]
        if evaluacion_editorial:
            manifest["evaluacion_editorial"] = evaluacion_editorial[:80]
        manifest["actualizado_utc"] = _utc_now()
        self._escribir_manifest(manifest)
        self.log_progreso("Checkpoint fundacional CERRADO")

    def iterar_destilados_checkpoint(self) -> list[dict[str, Any]]:
        manifest = self._leer_manifest()
        shard_ids = list(manifest.get("shard_ids_objetivo") or [])
        salida: list[dict[str, Any]] = []
        for sid in shard_ids:
            if not self.esta_completado_fase2(sid):
                continue
            try:
                salida.append(self.cargar_destilado(sid))
            except FileNotFoundError:
                continue
        return salida

    def registrar_error_fase3(self, shard_id: str, error: str) -> None:
        manifest = self._leer_manifest()
        errores = list(manifest.get("errores_fase3") or [])
        errores.append({"shard_id": shard_id, "error": error[:500], "utc": _utc_now()})
        manifest["errores_fase3"] = errores[-50:]
        manifest["actualizado_utc"] = _utc_now()
        self._escribir_manifest(manifest)
        self.log_progreso(f"ERROR fase3 · {shard_id} · {error[:120]}")

    def iterar_pendientes_fase3(
        self,
        *,
        limite_rafagas: int | None = None,
        offset_rafagas: int = 0,
        rafagas_ids: list[str] | None = None,
        omitir_completados: bool = True,
    ) -> list[dict[str, Any]]:
        """Orden cronológico por ráfaga → shard dentro de ráfaga."""
        from compilador_rafagas import seleccionar_rafagas_checkpoint
        from staging_checkpoint import CHECKPOINTS_ROOT, CheckpointStore

        manifest = self._leer_manifest()
        ck_dir = manifest.get("checkpoint_dir") or CHECKPOINTS_ROOT
        store = CheckpointStore(ck_dir, self.checkpoint_id)

        if manifest.get("rafagas_seleccionadas") and not rafagas_ids and not limite_rafagas:
            rafagas = manifest["rafagas_seleccionadas"]
            shard_ids = list(manifest.get("shard_ids_objetivo") or [])
        else:
            rafagas, shard_ids = seleccionar_rafagas_checkpoint(
                store,
                limite_rafagas=limite_rafagas,
                offset_rafagas=offset_rafagas,
                rafagas_ids=rafagas_ids,
            )

        mapa_rafaga = _rafaga_por_shard(rafagas)
        salida: list[dict[str, Any]] = []
        for sid in shard_ids:
            if omitir_completados and self.esta_completado_fase3(sid):
                continue
            if not self.esta_completado_fase2(sid):
                continue
            rec = self.cargar_destilado(sid)
            rec["rafaga_id"] = mapa_rafaga.get(sid, "")
            salida.append(rec)
        return salida

    def listar_shards_pendientes_fase2(self) -> list[str]:
        """Shards del lote objetivo sin destilado válido (reintento overnight)."""
        manifest = self._leer_manifest()
        objetivo = [str(s).strip() for s in (manifest.get("shard_ids_objetivo") or []) if str(s).strip()]
        if not objetivo:
            return []
        completados = {str(s).strip() for s in (manifest.get("fase2_completados") or [])}
        errores = {
            str(e.get("shard_id") or "").strip()
            for e in (manifest.get("errores_fase2") or [])
            if str(e.get("shard_id") or "").strip()
        }
        pendientes: list[str] = []
        for sid in objetivo:
            if sid not in completados or sid in errores:
                pendientes.append(sid)
        return pendientes

    def resumen(self) -> dict[str, Any]:
        manifest = self._leer_manifest()
        objetivo = len(manifest.get("shard_ids_objetivo") or [])
        f2 = len(manifest.get("fase2_completados") or [])
        f3 = len(manifest.get("fase3_completados") or [])
        return {
            "checkpoint_id": self.checkpoint_id,
            "base": str(self.base),
            "estado_fase2": manifest.get("estado_fase2", "pendiente"),
            "estado_fase3": manifest.get("estado_fase3", "pendiente"),
            "objetivo_shards": objetivo,
            "fase2_completados": f2,
            "fase3_completados": f3,
            "rafagas_seleccionadas": len(manifest.get("rafagas_seleccionadas") or []),
            "errores_fase2": len(manifest.get("errores_fase2") or []),
            "errores_fase3": len(manifest.get("errores_fase3") or []),
        }


def _nombre_destilado(shard_id: str) -> str:
    sid = (shard_id or "").strip()
    if sid.endswith(".json"):
        return sid.replace(".json", "_destilado.json")
    return f"{sid}_destilado.json"


def clasificar_track(ideas: list[dict[str, Any]]) -> str:
    if any(i.get("modo_conflicto") for i in ideas):
        return "conflicto"
    if any(i.get("modo_brainstorm") for i in ideas):
        return "brainstorm"
    return "produccion"


def construir_record_destilado(
    *,
    unidad: dict[str, Any],
    meta_cola: dict[str, Any],
    fragmentos_raw: list[str],
    fragmentos_destilados: list[str],
    ideas: list[dict],
    texto_procesado: str,
    triage: dict[str, Any] | None = None,
    texto_brainstorm: str = "",
) -> dict[str, Any]:
    shard_id = str(
        unidad.get("checkpoint_shard")
        or (meta_cola.get("checkpoint_shard") if meta_cola else "")
        or ""
    )
    track = clasificar_track(ideas)
    rec: dict[str, Any] = {
        "shard_id": shard_id,
        "unidad_id": str(unidad.get("id") or ""),
        "indice": int(unidad.get("indice") or 0),
        "total": int(unidad.get("total") or 0),
        "checkpoint_id": str(unidad.get("checkpoint_id") or meta_cola.get("checkpoint_id") or ""),
        "track": track,
        "fragmentos_raw": list(fragmentos_raw or []),
        "fragmentos_destilados": list(fragmentos_destilados or []),
        "ideas": ideas,
        "texto_procesado": texto_procesado,
        "meta_cola": dict(meta_cola or {}),
        "triage": dict(triage or {}),
    }
    if track == "brainstorm":
        rec["texto_brainstorm"] = (texto_brainstorm or texto_procesado or "").strip()
        rec["triage_compostera"] = dict(triage or {})
        if meta_cola:
            rec["triage_compostera"]["meta_cola"] = dict(meta_cola)
            if meta_cola.get("meta_pre_digestor"):
                rec["triage_compostera"]["meta_pre_digestor"] = dict(
                    meta_cola["meta_pre_digestor"]
                )
    return rec


def solo_destilacion_activo() -> bool:
    import os

    return os.environ.get("MONARCA_SOLO_DESTILACION", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _env_flag(name: str) -> bool:
    import os

    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def forzar_destilador_ollama_activo() -> bool:
    """Fase 2: obliga Destilador Ollama (sin mecánico V4 ni omit compostera)."""
    return _env_flag("MONARCA_FORZAR_DESTILADOR_OLLAMA")


def compostera_solo_explicacion_util_activo() -> bool:
    """Espejo Track B: Monarca + explicacion_util (sin texto_ia completo)."""
    return _env_flag("MONARCA_COMPOSTERA_SOLO_EXPLICACION_UTIL")
