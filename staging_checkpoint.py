"""
Checkpoints en fascículos — persistencia shardada del pre-digestor (render de referencia).

Cada módulo/unidad se guarda en un mini-archivo JSON sin truncar radiografía ni textos.
El código del maletín se extrae a archivos físicos en codigo/.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CHECKPOINTS_ROOT = ROOT / "data" / "checkpoints"
SHARD_VERSION = 1
PREFIJO = "[STAGING-CHECKPOINT]"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_texto(texto: str) -> str:
    return hashlib.sha256((texto or "").encode("utf-8")).hexdigest()


def _shard_name(indice: int) -> str:
    return f"shard_{indice:04d}.json"


@dataclass
class ShardRecord:
    """Un fascículo — una unidad digerida sin recortes de prompt."""

    indice: int
    texto_crudo_unidad: str
    texto_limpio: str
    meta_pre_digestor: dict[str, Any]
    codigo_puro_extraido: str = ""
    codigo_archivo: str | None = None
    fuente: str = ""
    shard_id: str = ""
    version: int = SHARD_VERSION
    creado_utc: str = field(default_factory=_utc_now)
    lote_tematico: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "version": self.version,
            "shard_id": self.shard_id or _shard_name(self.indice),
            "indice": self.indice,
            "creado_utc": self.creado_utc,
            "fuente": self.fuente,
            "texto_crudo_unidad": self.texto_crudo_unidad,
            "texto_limpio": self.texto_limpio,
            "meta_pre_digestor": self.meta_pre_digestor,
        }
        if self.codigo_puro_extraido:
            out["codigo_puro_extraido"] = self.codigo_puro_extraido
        if self.codigo_archivo:
            out["codigo_archivo"] = self.codigo_archivo
        if self.lote_tematico:
            out["lote_tematico"] = self.lote_tematico
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ShardRecord:
        return cls(
            indice=int(data.get("indice") or 0),
            texto_crudo_unidad=str(data.get("texto_crudo_unidad") or ""),
            texto_limpio=str(data.get("texto_limpio") or ""),
            meta_pre_digestor=dict(data.get("meta_pre_digestor") or {}),
            codigo_puro_extraido=str(data.get("codigo_puro_extraido") or ""),
            codigo_archivo=data.get("codigo_archivo"),
            fuente=str(data.get("fuente") or ""),
            shard_id=str(data.get("shard_id") or ""),
            version=int(data.get("version") or SHARD_VERSION),
            creado_utc=str(data.get("creado_utc") or _utc_now()),
            lote_tematico=data.get("lote_tematico"),
        )


class CheckpointStore:
    """Directorio de fascículos: manifest + shards/ + codigo/."""

    def __init__(
        self,
        base_dir: str | Path | None = None,
        checkpoint_id: str | None = None,
    ) -> None:
        root = Path(base_dir) if base_dir else CHECKPOINTS_ROOT
        cid = (checkpoint_id or "").strip() or datetime.now(timezone.utc).strftime(
            "fundacional_%Y%m%d_%H%M%S"
        )
        self.checkpoint_id = cid
        self.base = root / cid
        self.shards_dir = self.base / "shards"
        self.codigo_dir = self.base / "codigo"
        self.manifest_path = self.base / "manifest.json"
        self.progreso_log_path = self.base / "progreso.log"
        self._shard_count = 0

    def log_progreso(self, mensaje: str) -> None:
        """Telemetría append-only para corridas CLI largas."""
        self.base.mkdir(parents=True, exist_ok=True)
        marca = _utc_now()
        linea = f"[{marca}] {mensaje}\n"
        with open(self.progreso_log_path, "a", encoding="utf-8") as fh:
            fh.write(linea)

    def _contar_shards_en_disco(self) -> int:
        if not self.shards_dir.is_dir():
            return 0
        return len(list(self.shards_dir.glob("shard_*.json")))

    def proximo_indice_shard(self) -> int:
        manifest = self._leer_manifest()
        max_idx = 0
        for s in manifest.get("shards") or []:
            max_idx = max(max_idx, int(s.get("indice") or 0))
        if max_idx <= 0:
            for path in self.shards_dir.glob("shard_*.json") if self.shards_dir.is_dir() else []:
                try:
                    n = int(path.stem.replace("shard_", ""))
                    max_idx = max(max_idx, n)
                except ValueError:
                    continue
        return max_idx + 1

    def iniciar(
        self,
        *,
        fuente: str = "",
        crudo_sha256: str = "",
        chars_crudo_total: int = 0,
        modelo_obrero: str = "",
        extra: dict[str, Any] | None = None,
    ) -> None:
        self.shards_dir.mkdir(parents=True, exist_ok=True)
        self.codigo_dir.mkdir(parents=True, exist_ok=True)
        if self.manifest_path.is_file():
            self._limpiar_fasciculos_en_disco()
        manifest: dict[str, Any] = {
            "version": 1,
            "checkpoint_id": self.checkpoint_id,
            "creado_utc": _utc_now(),
            "estado": "en_progreso",
            "fuente": fuente,
            "crudo_sha256": crudo_sha256,
            "chars_crudo_total": chars_crudo_total,
            "modelo_obrero": modelo_obrero,
            "shards": [],
            "total_shards": 0,
            "modulos_guillotina_completados": 0,
            "modulos_guillotina_total": 0,
            "estado_banda": {},
        }
        if extra:
            manifest["extra"] = extra
        self._escribir_manifest(manifest)
        self.log_progreso(
            f"INICIO checkpoint {self.checkpoint_id} · {chars_crudo_total:,} chars · sha={crudo_sha256[:12]}…"
        )
        from lexicon_ingesta import vincular_checkpoint

        vincular_checkpoint(self.checkpoint_id)

    def _limpiar_fasciculos_en_disco(self) -> None:
        """Borra shards y código previos (solo en inicio fresco, no en reanudar)."""
        if self.shards_dir.is_dir():
            for p in self.shards_dir.glob("shard_*.json"):
                try:
                    p.unlink()
                except OSError:
                    pass
        if self.codigo_dir.is_dir():
            for p in self.codigo_dir.iterdir():
                if p.is_file():
                    try:
                        p.unlink()
                    except OSError:
                        pass
        self._shard_count = 0

    def reanudar(
        self,
        *,
        crudo_sha256: str = "",
        fuente: str = "",
        modelo_obrero: str = "",
    ) -> dict[str, Any]:
        """
        Continúa un checkpoint interrumpido sin resetear shards en disco.
        Devuelve metadatos de reanudación (módulos a omitir, etc.).
        """
        self.shards_dir.mkdir(parents=True, exist_ok=True)
        self.codigo_dir.mkdir(parents=True, exist_ok=True)
        manifest = self._leer_manifest()
        if not manifest:
            raise FileNotFoundError(
                f"No hay manifest para reanudar: {self.manifest_path}"
            )
        prev_sha = str(manifest.get("crudo_sha256") or "")
        if crudo_sha256 and prev_sha and prev_sha != crudo_sha256:
            raise ValueError(
                "El archivo crudo no coincide con el checkpoint (SHA distinto). "
                "Usa --no-resume o un --checkpoint-id nuevo."
            )
        if manifest.get("estado") == "completado":
            omitidos = int(manifest.get("modulos_guillotina_completados") or 0)
            self.log_progreso(f"YA COMPLETADO · {manifest.get('total_shards', 0)} shards")
            return {
                "reanudado": True,
                "ya_completado": True,
                "modulos_omitidos": omitidos,
                "shards_previos": int(manifest.get("total_shards") or 0),
            }
        omitidos = int(manifest.get("modulos_guillotina_completados") or 0)
        self._shard_count = self._contar_shards_en_disco()
        manifest["estado"] = "en_progreso"
        manifest["reanudado_utc"] = _utc_now()
        if fuente:
            manifest["fuente"] = fuente
        if modelo_obrero:
            manifest["modelo_obrero"] = modelo_obrero
        self._escribir_manifest(manifest)
        self.log_progreso(
            f"REANUDAR · omitir módulos 1..{omitidos} · "
            f"{self._shard_count} shard(s) en disco"
        )
        from lexicon_ingesta import vincular_checkpoint

        vincular_checkpoint(self.checkpoint_id)
        return {
            "reanudado": True,
            "ya_completado": False,
            "modulos_omitidos": omitidos,
            "shards_previos": self._shard_count,
            "estado_banda": dict(manifest.get("estado_banda") or {}),
        }

    def iniciar_o_reanudar(
        self,
        *,
        fuente: str = "",
        crudo_sha256: str = "",
        chars_crudo_total: int = 0,
        modelo_obrero: str = "",
        extra: dict[str, Any] | None = None,
        resume: bool = True,
    ) -> dict[str, Any]:
        """Inicia fresco o reanuda si el manifest existe y resume=True."""
        if resume and self.manifest_path.is_file():
            manifest = self._leer_manifest()
            if manifest.get("checkpoint_id") == self.checkpoint_id and manifest.get(
                "estado"
            ) in ("en_progreso", "completado"):
                return self.reanudar(
                    crudo_sha256=crudo_sha256,
                    fuente=fuente,
                    modelo_obrero=modelo_obrero,
                )
        self.iniciar(
            fuente=fuente,
            crudo_sha256=crudo_sha256,
            chars_crudo_total=chars_crudo_total,
            modelo_obrero=modelo_obrero,
            extra=extra,
        )
        return {
            "reanudado": False,
            "ya_completado": False,
            "modulos_omitidos": 0,
            "shards_previos": 0,
        }

    def leer_estado_banda(self) -> dict[str, Any]:
        from estado_banda import normalizar_estado

        manifest = self._leer_manifest()
        return normalizar_estado(manifest.get("estado_banda"))

    def guardar_estado_banda(self, estado: dict[str, Any]) -> None:
        from estado_banda import normalizar_estado

        manifest = self._leer_manifest()
        manifest["estado_banda"] = normalizar_estado(estado)
        self._escribir_manifest(manifest)

    def marcar_modulo_guillotina_completado(
        self,
        modulo_idx: int,
        total_modulos: int,
        *,
        ultimo_shard_id: str = "",
        estado_banda: dict[str, Any] | None = None,
    ) -> None:
        manifest = self._leer_manifest()
        manifest["modulos_guillotina_completados"] = int(modulo_idx)
        manifest["modulos_guillotina_total"] = int(total_modulos)
        if ultimo_shard_id:
            manifest["ultimo_shard_id"] = ultimo_shard_id
        if estado_banda is not None:
            from estado_banda import normalizar_estado

            manifest["estado_banda"] = normalizar_estado(estado_banda)
        self._escribir_manifest(manifest)
        turno_g = int((manifest.get("estado_banda") or {}).get("turno_global_idx") or 0)
        self.log_progreso(
            f"Módulo guillotina {modulo_idx}/{total_modulos} OK · "
            f"shards={manifest.get('total_shards', 0)} · turno_global={turno_g}"
        )

    def _leer_manifest(self) -> dict[str, Any]:
        if not self.manifest_path.exists():
            return {}
        try:
            return json.loads(self.manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _escribir_manifest(self, manifest: dict[str, Any]) -> None:
        manifest["actualizado_utc"] = _utc_now()
        self.base.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _guardar_codigo_fisico(
        self,
        codigo: str,
        *,
        indice: int,
        lenguaje: str = "python",
    ) -> str | None:
        t = (codigo or "").strip()
        if len(t) < 24:
            return None
        sha = _sha256_texto(t)[:16]
        ext = "py" if "python" in (lenguaje or "").lower() or not lenguaje else "txt"
        nombre = f"{_shard_name(indice).replace('.json', '')}_{sha}.{ext}"
        ruta = self.codigo_dir / nombre
        ruta.write_text(t, encoding="utf-8")
        return f"codigo/{nombre}"

    @staticmethod
    def meta_alta_fidelidad(meta_dict: dict[str, Any]) -> dict[str, Any]:
        """Copia meta sin truncar radiografía (persistencia checkpoint)."""
        return dict(meta_dict or {})

    def guardar_shard(
        self,
        unidad: Any,
        *,
        lote_tematico: dict[str, Any] | None = None,
    ) -> str:
        """
        Persiste una UnidadDigerida (pre_digestor) en fascículo independiente.
        Devuelve shard_id.
        """
        indice = int(getattr(unidad, "indice", 0) or 0)
        if indice <= 0:
            self._shard_count += 1
            indice = self._shard_count
        else:
            self._shard_count = max(self._shard_count, indice)

        meta_obj = getattr(unidad, "meta", None)
        if meta_obj is not None and hasattr(meta_obj, "to_dict"):
            meta = self.meta_alta_fidelidad(meta_obj.to_dict())
        else:
            meta = self.meta_alta_fidelidad(dict(getattr(unidad, "meta_pre_digestor", {}) or {}))

        codigo = str(getattr(unidad, "codigo_puro_extraido", "") or "")
        if not codigo and meta.get("codigo_encapsulado"):
            enc = meta.get("codigo_encapsulado") or {}
            codigo = str(enc.get("codigo_completo") or "")

        lenguaje = "python"
        enc_meta = meta.get("codigo_encapsulado")
        if isinstance(enc_meta, dict):
            lenguaje = str(enc_meta.get("lenguaje") or "python")

        codigo_archivo = self._guardar_codigo_fisico(
            codigo, indice=indice, lenguaje=lenguaje
        )

        shard_id = _shard_name(indice)
        record = ShardRecord(
            indice=indice,
            texto_crudo_unidad=str(getattr(unidad, "texto_crudo", "") or ""),
            texto_limpio=str(getattr(unidad, "texto_limpio", "") or ""),
            meta_pre_digestor=meta,
            codigo_puro_extraido=codigo,
            codigo_archivo=codigo_archivo,
            fuente=str(meta.get("origen") or ""),
            shard_id=shard_id,
            lote_tematico=lote_tematico,
        )

        shard_path = self.shards_dir / shard_id
        shard_path.write_text(
            json.dumps(record.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        manifest = self._leer_manifest()
        shards = list(manifest.get("shards") or [])
        entrada = {
            "shard_id": shard_id,
            "indice": indice,
            "chars_crudo": len(record.texto_crudo_unidad),
            "chars_limpio": len(record.texto_limpio),
            "codigo_archivo": codigo_archivo,
            "temas": list(meta.get("temas_preliminares") or [])[:6],
        }
        shards = [s for s in shards if s.get("shard_id") != shard_id]
        shards.append(entrada)
        shards.sort(key=lambda s: int(s.get("indice") or 0))
        manifest["shards"] = shards
        manifest["total_shards"] = len(shards)
        self._escribir_manifest(manifest)
        return shard_id

    def cargar_shard(self, shard_id: str) -> ShardRecord:
        sid = (shard_id or "").strip()
        if not sid.endswith(".json"):
            sid = _shard_name(int(sid)) if sid.isdigit() else sid
        path = self.shards_dir / sid
        if not path.is_file():
            raise FileNotFoundError(f"Fascículo no encontrado: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        record = ShardRecord.from_dict(data)
        if record.codigo_archivo and not record.codigo_puro_extraido:
            codigo_path = self.base / record.codigo_archivo
            if codigo_path.is_file():
                record.codigo_puro_extraido = codigo_path.read_text(encoding="utf-8")
        return record

    def listar_shard_ids(self) -> list[str]:
        manifest = self._leer_manifest()
        if manifest.get("shards"):
            return [
                str(s.get("shard_id"))
                for s in manifest["shards"]
                if s.get("shard_id")
            ]
        if not self.shards_dir.is_dir():
            return []
        return sorted(p.name for p in self.shards_dir.glob("shard_*.json"))

    def cargar_codigo(self, codigo_archivo: str) -> str:
        rel = (codigo_archivo or "").strip().replace("\\", "/")
        if rel.startswith("codigo/"):
            rel = rel[7:]
        path = self.codigo_dir / rel
        if not path.is_file():
            return ""
        return path.read_text(encoding="utf-8")

    def finalizar(self, stats: dict[str, Any] | None = None) -> None:
        manifest = self._leer_manifest()
        import os

        compilar = os.environ.get("MONARCA_COMPILAR_RAFAGAS", "1").strip().lower() not in (
            "0",
            "false",
            "no",
        )
        if compilar and int(manifest.get("total_shards") or 0) > 0:
            try:
                from compilador_rafagas import compilar_rafagas_checkpoint

                rafagas = compilar_rafagas_checkpoint(self)
                manifest = self._leer_manifest()
                manifest["rafagas"] = rafagas.get("rafagas") or []
                manifest["total_rafagas"] = len(manifest["rafagas"])
                self._escribir_manifest(manifest)
                self.log_progreso(
                    f"Compilador ráfagas · {manifest['total_rafagas']} ráfaga(s)"
                )
            except Exception as exc:
                self.log_progreso(f"Compilador ráfagas omitido ({exc})")

        manifest = self._leer_manifest()
        manifest["estado"] = "completado"
        manifest["finalizado_utc"] = _utc_now()
        if stats:
            manifest["stats_ingesta"] = dict(stats)
        self._escribir_manifest(manifest)
        self.log_progreso(
            f"COMPLETADO · {manifest.get('total_shards', 0)} shard(s) · "
            f"módulos={manifest.get('modulos_guillotina_completados', 0)}/"
            f"{manifest.get('modulos_guillotina_total', 0)}"
        )


def resolver_checkpoint_dir(
    checkpoint_dir: str | Path | None = None,
    checkpoint_id: str | None = None,
) -> CheckpointStore | None:
    """Factory: MONARCA_CHECKPOINT_DIR / MONARCA_CHECKPOINT=1 + id opcional."""
    import os

    solo = os.environ.get("MONARCA_SOLO_CHECKPOINT", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    enabled = os.environ.get("MONARCA_CHECKPOINT", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ) or solo
    base = checkpoint_dir or os.environ.get("MONARCA_CHECKPOINT_DIR", "").strip()
    if not base and enabled:
        base = CHECKPOINTS_ROOT
    if not base and not checkpoint_id and not enabled:
        cid_env = os.environ.get("MONARCA_CHECKPOINT_ID", "").strip()
        if not cid_env:
            return None
    cid = checkpoint_id or os.environ.get("MONARCA_CHECKPOINT_ID", "").strip() or None
    return CheckpointStore(base or CHECKPOINTS_ROOT, cid)


# Alias legible
resolve_checkpoint_dir = resolver_checkpoint_dir


def listar_checkpoints(
    base_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Índice ligero de fascículos disponibles (solo manifest, sin cargar shards)."""
    root = Path(base_dir) if base_dir else CHECKPOINTS_ROOT
    if not root.is_dir():
        return []
    salida: list[dict[str, Any]] = []
    for path in sorted(root.iterdir(), key=lambda p: p.name.lower(), reverse=True):
        if not path.is_dir():
            continue
        manifest_path = path / "manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(manifest, dict):
            continue
        salida.append(
            {
                "checkpoint_id": manifest.get("checkpoint_id") or path.name,
                "estado": manifest.get("estado") or "",
                "total_shards": int(manifest.get("total_shards") or 0),
                "fuente": manifest.get("fuente") or "",
                "creado_utc": manifest.get("creado_utc") or "",
                "path": str(path),
            }
        )
    return salida


def fase2_voz_monarca_activo() -> bool:
    import os

    return os.environ.get("MONARCA_FASE2_VOZ_MONARCA", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def texto_entrada_tuberia_desde_shard(
    record: ShardRecord,
    *,
    solo_voz_monarca: bool = False,
) -> str:
    """Texto que alimenta la tubería Fase 2 (opcionalmente solo voz Monarca)."""
    if not solo_voz_monarca:
        return (record.texto_limpio or record.texto_crudo_unidad or "").strip()

    meta = dict(record.meta_pre_digestor or {})
    voces = dict(meta.get("voces") or {})
    monarca = str(
        meta.get("texto_arquitecto_limpio") or voces.get("texto_arquitecto") or ""
    ).strip()
    if monarca:
        return f"**Monarca:** {monarca}"
    return (record.texto_limpio or record.texto_crudo_unidad or "").strip()


def shard_a_entrada_cola(
    record: ShardRecord,
    *,
    indice: int,
    total: int,
    unidad_id: str,
    checkpoint_id: str,
) -> dict[str, Any]:
    """Convierte fascículo en entrada de cola_ingesta (sin mega JSON)."""
    meta = dict(record.meta_pre_digestor or {})
    meta["checkpoint_id"] = checkpoint_id
    meta["checkpoint_shard"] = record.shard_id
    codigo = record.codigo_puro_extraido or ""
    preview = record.texto_limpio.replace("\n", " ").strip()[:140]
    entry: dict[str, Any] = {
        "id": unidad_id,
        "indice": indice,
        "total": total,
        "estado": "pendiente",
        "chars": len(record.texto_limpio or record.texto_crudo_unidad),
        "preview": preview,
        "texto": record.texto_limpio,
        "texto_crudo_unidad": record.texto_crudo_unidad,
        "meta_pre_digestor": meta,
        "origen": "checkpoint",
        "checkpoint_id": checkpoint_id,
        "checkpoint_shard": record.shard_id,
        "procesado_utc": None,
        "error": None,
    }
    if record.lote_tematico:
        entry["lote_tematico"] = dict(record.lote_tematico)
    if codigo:
        entry["codigo_puro_extraido"] = codigo
    return entry
