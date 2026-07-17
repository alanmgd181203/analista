"""Tests — staging Fase 2/3 y filtro por ráfagas."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from compilador_rafagas import agrupar_shards_en_rafagas, seleccionar_rafagas_checkpoint
from pre_digestor import ensamblar_unidad_desde_turno_pre
from staging_checkpoint import CheckpointStore, ShardRecord
from staging_fase2 import StagingFase2Store, clasificar_track, construir_record_destilado


def _paquete_minimo() -> dict:
    return {
        "voces": {"texto_arquitecto": "Regla", "texto_ia": ""},
        "temas_preliminares": ["#General"],
        "perfil_intencion": {
            "pregunta": "rojo",
            "idea": "verde",
            "respuesta": "rojo",
            "confirmacion_negacion": "rojo",
            "orden": "rojo",
            "especificacion": "rojo",
            "vision": "rojo",
        },
        "intencion_dominante": "idea",
        "radiografia_ia": {"explicacion_util": "ctx"},
        "ficha_bibliotecario": {
            "titulo": "T",
            "etiqueta_primaria": "#General",
            "tipo_documento": "idea",
            "entidades_clave": ["x"],
            "resumen_bibliotecario": "r",
        },
        "modulo_guillotina_idx": 1,
        "turno_global_idx": 1,
    }


def _shard(store: CheckpointStore, indice: int, modulo: int, turno: int) -> str:
    paquete = _paquete_minimo()
    paquete["modulo_guillotina_idx"] = modulo
    paquete["turno_global_idx"] = turno
    unidad = ensamblar_unidad_desde_turno_pre(f"crudo {indice}", paquete, fuente="test", indice=indice)
    return store.guardar_shard(unidad)


def test_seleccionar_rafagas_limite(tmp_path: Path) -> None:
    store = CheckpointStore(tmp_path / "ck", "raf_test")
    store.iniciar(fuente="test")
    _shard(store, 1, 1, 1)
    _shard(store, 2, 1, 2)
    _shard(store, 3, 2, 3)
    store.finalizar({})

    rafagas, shard_ids = seleccionar_rafagas_checkpoint(store, limite_rafagas=1)
    assert len(rafagas) == 1
    assert len(shard_ids) >= 1
    assert shard_ids[0].startswith("shard_")


def test_staging_fase2_guardar_y_reanudar(tmp_path: Path) -> None:
    staging = StagingFase2Store("stg_test", checkpoint_dir=tmp_path / "ck")
    staging.iniciar_o_reanudar(
        fuente_checkpoint="checkpoint:stg_test",
        checkpoint_dir=tmp_path / "ck",
        shard_ids_objetivo=["shard_0001.json"],
    )
    record = construir_record_destilado(
        unidad={
            "id": "u1",
            "indice": 1,
            "total": 1,
            "checkpoint_shard": "shard_0001.json",
            "checkpoint_id": "stg_test",
        },
        meta_cola={"checkpoint_shard": "shard_0001.json"},
        fragmentos_raw=["a"],
        fragmentos_destilados=["b"],
        ideas=[{"texto": "idea", "etiqueta": "#General"}],
        texto_procesado="procesado",
    )
    assert clasificar_track(record["ideas"]) == "produccion"
    staging.guardar_destilado(record)
    assert staging.esta_completado_fase2("shard_0001.json")
    loaded = staging.cargar_destilado("shard_0001.json")
    assert loaded["texto_procesado"] == "procesado"
    resumen = staging.resumen()
    assert resumen["fase2_completados"] == 1
    assert resumen["estado_fase2"] == "completado"


def test_staging_listar_shards_pendientes_fase2(tmp_path: Path) -> None:
    import uuid

    cid = f"pend_test_{uuid.uuid4().hex[:8]}"
    staging = StagingFase2Store(cid, checkpoint_dir=tmp_path / "ck")
    staging.iniciar_o_reanudar(
        fuente_checkpoint=f"checkpoint:{cid}",
        shard_ids_objetivo=["shard_0001.json", "shard_0002.json"],
    )
    assert staging.listar_shards_pendientes_fase2() == [
        "shard_0001.json",
        "shard_0002.json",
    ]
    staging.guardar_destilado(
        construir_record_destilado(
            unidad={"checkpoint_shard": "shard_0001.json"},
            meta_cola={"checkpoint_shard": "shard_0001.json"},
            fragmentos_raw=["a"],
            fragmentos_destilados=["b"],
            ideas=[{"texto": "x"}],
            texto_procesado="ok",
        )
    )
    assert staging.listar_shards_pendientes_fase2() == ["shard_0002.json"]


def test_staging_fase2_purgar_shards(tmp_path: Path) -> None:
    staging = StagingFase2Store("purge_test", checkpoint_dir=tmp_path / "ck")
    staging.iniciar_o_reanudar(
        fuente_checkpoint="checkpoint:purge_test",
        shard_ids_objetivo=["shard_0001.json", "shard_0002.json"],
    )
    for sid in ("shard_0001.json", "shard_0002.json"):
        staging.guardar_destilado(
            construir_record_destilado(
                unidad={"checkpoint_shard": sid, "checkpoint_id": "purge_test"},
                meta_cola={"checkpoint_shard": sid},
                fragmentos_raw=["a"],
                fragmentos_destilados=["b"],
                ideas=[{"texto": "x"}],
                texto_procesado="ok",
            )
        )
    assert staging.esta_completado_fase2("shard_0001.json")
    n = staging.purgar_shards_fase2(["shard_0001.json"])
    assert n == 1
    assert not staging.esta_completado_fase2("shard_0001.json")
    assert staging.esta_completado_fase2("shard_0002.json")


def test_texto_entrada_tuberia_solo_monarca() -> None:
    from staging_checkpoint import ShardRecord, texto_entrada_tuberia_desde_shard

    record = ShardRecord(
        indice=1,
        texto_crudo_unidad="crudo completo",
        texto_limpio="**Monarca:** hola\n\n**IA:** respuesta larga",
        meta_pre_digestor={
            "voces": {"texto_arquitecto": "solo monarca", "texto_ia": "ia"},
        },
        shard_id="shard_0001.json",
    )
    assert "**Monarca:** solo monarca" == texto_entrada_tuberia_desde_shard(
        record,
        solo_voz_monarca=True,
    )
    assert record.texto_limpio == texto_entrada_tuberia_desde_shard(
        record,
        solo_voz_monarca=False,
    )


def test_encolar_fase2_voz_monarca(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from cola_ingesta import COLA_PATH, encolar_desde_checkpoint, limpiar_cola

    monkeypatch.setenv("MONARCA_FASE2_VOZ_MONARCA", "1")
    store = CheckpointStore(tmp_path / "ck", "voz_raf")
    store.iniciar(fuente="test")
    _shard(store, 1, 1, 1)
    store.finalizar({})

    cola_backup = COLA_PATH.read_text(encoding="utf-8") if COLA_PATH.exists() else None
    try:
        limpiar_cola()
        encolar_desde_checkpoint(
            "voz_raf",
            checkpoint_dir=tmp_path / "ck",
            limite_rafagas=1,
            modo="fase2_destilacion",
        )
        data = json.loads(COLA_PATH.read_text(encoding="utf-8"))
        unidad = data["unidades"][0]
        assert unidad.get("texto_fase2_voz_monarca") is True
        assert unidad["texto"].startswith("**Monarca:**")
    finally:
        limpiar_cola()
        if cola_backup is not None:
            COLA_PATH.write_text(cola_backup, encoding="utf-8")


def test_construir_espejo_compostera_minimo() -> None:
    from pipeline_purga import construir_espejo_compostera_minimo

    meta = {
        "voces": {"texto_arquitecto": "¿Telegram o WhatsApp?", "texto_ia": "x" * 500},
        "radiografia_ia": {"explicacion_util": "Contexto util resumido."},
    }
    espejo = construir_espejo_compostera_minimo(meta)
    assert "**Monarca:**" in espejo
    assert "EXPLICACION_UTIL" in espejo
    assert "x" * 100 not in espejo


def test_vip_bloqueado_exploracion_narrativa() -> None:
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "GENERAL",
        "voces": {
            "texto_arquitecto": (
                "Bueno te platico, algo así quisiera que el indicador hiciera "
                "detectar desequilibrio inverso vs normal."
            ),
        },
        "perfil_intencion": {
            "idea": "verde",
            "especificacion": "verde",
            "pregunta": "rojo",
            "orden": "verde",
        },
        "intencion_dominante": "especificacion",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert not enrut.get("pase_vip_estrategico")
    assert enrut.get("destino_preferente") == "compostera"
    triage = {"enrutamiento_v5": enrut, "motivo": enrut.get("motivo", "")}
    assert debe_ir_track_b(triage)


def test_u5_volcado_exploracion_compostera() -> None:
    """U5 real: te platico / algo así quisiera — no Códice aunque termine en «meta una orden»."""
    from triage_consenso import ESTADO_EXPLORACION, calcular_enrutamiento_v5, debe_ir_track_b

    monarca = (
        "Bueno te platico, ya ves que hay inverso y el normal, pero me fijé en el crash "
        "del año pasado cuando bitcoin pasó como de 120k a 105k en horas, que en volatilidad "
        "extrema o grande, al precio de entrada del inverso casi siempre queda atrás que el "
        "precio de entrada del normal en ese tiempo creo era litcoin el que estuve operando, "
        "o sea, con el tiempo se equilibraba ya que el normal es el mercado más activo, el que "
        "se ajusta es el que quedó medio abandonado entonces esa es. Una oportunidad de comprar "
        "barato, como tal, se wue hará en el futuro, por q se quedó como pausado y mucho de eso, "
        "es por el libro de órdenes, entonces algo así quisiera que el indicador hiciera, o sea "
        "Masomenos detectar ese desequilibrio entre la misma moneda en el inverso y en el normal "
        "par aprovechar ese vista al futuro o sea algo así de, litcoin está un 1% deseauilibrafo, "
        "y pues si solo es indicador pues que avise, pero sino, que meta una orden"
    )
    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "GENERAL",
        "voces": {"texto_arquitecto": monarca},
        "perfil_intencion": {
            "pregunta": "verde",
            "idea": "amarillo",
            "especificacion": "verde",
            "orden": "rojo",
        },
        "intencion_dominante": "especificacion",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "compostera"
    triage = {
        "enrutamiento_v5": enrut,
        "estado": ESTADO_EXPLORACION,
        "motivo": "exploracion",
    }
    assert debe_ir_track_b(triage)


def test_u10_algo_asi_compostera() -> None:
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": (
                "Algo así, continúa puliendo la estrategia, por qué no pasa nada, "
                "vamos a acumular esa moneda, las comisiones casi siempre se anulan"
            ),
        },
        "perfil_intencion": {
            "idea": "verde",
            "especificacion": "verde",
            "orden": "amarillo",
        },
        "intencion_dominante": "especificacion",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "compostera"
    assert debe_ir_track_b({"enrutamiento_v5": enrut})


def test_exploracion_llm_anula_track_a() -> None:
    from triage_consenso import ESTADO_EXPLORACION, debe_ir_track_b

    triage = {
        "estado": ESTADO_EXPLORACION,
        "enrutamiento_v5": {"destino_preferente": "codice"},
    }
    assert debe_ir_track_b(triage)


def test_orden_calificativo_no_es_orden_cerrada() -> None:
    from triage_consenso import evaluar_intervencion_monarca_v5

    meta = {
        "voces": {
            "texto_arquitecto": (
                "El desbalance nos debe ser mucho, tipo de un 55 porciento long "
                "y 45 short máximo"
            ),
        },
        "perfil_intencion": {"especificacion": "verde", "idea": "verde"},
        "intencion_dominante": "especificacion",
    }
    lectura = evaluar_intervencion_monarca_v5(meta)
    assert lectura.get("tipo") != "orden_cerrada"


def test_forzar_destilador_env_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    from staging_fase2 import forzar_destilador_ollama_activo

    monkeypatch.delenv("MONARCA_FORZAR_DESTILADOR_OLLAMA", raising=False)
    assert not forzar_destilador_ollama_activo()
    monkeypatch.setenv("MONARCA_FORZAR_DESTILADOR_OLLAMA", "1")
    assert forzar_destilador_ollama_activo()


def test_encolar_desde_checkpoint_limite_rafagas(tmp_path: Path) -> None:
    from cola_ingesta import COLA_PATH, encolar_desde_checkpoint, limpiar_cola, resumen_cola

    store = CheckpointStore(tmp_path / "ck", "enc_raf")
    store.iniciar(fuente="test")
    for i in range(1, 5):
        _shard(store, i, 1 if i <= 2 else 2, i)
    store.finalizar({})

    cola_backup = COLA_PATH.read_text(encoding="utf-8") if COLA_PATH.exists() else None
    try:
        limpiar_cola()
        stats = encolar_desde_checkpoint(
            "enc_raf",
            checkpoint_dir=tmp_path / "ck",
            limite_rafagas=1,
            modo="fase2_destilacion",
        )
        assert stats["encoladas"] >= 1
        assert stats["modo"] == "fase2_destilacion"
        assert stats["rafagas_seleccionadas"] == 1
        res = resumen_cola()
        assert res["modo"] == "fase2_destilacion"
    finally:
        limpiar_cola()
        if cola_backup is not None:
            COLA_PATH.write_text(cola_backup, encoding="utf-8")


def test_clasificar_track_brainstorm() -> None:
    ideas = [{"modo_brainstorm": True, "texto": "x"}]
    assert clasificar_track(ideas) == "brainstorm"


def test_track_b_solo_destilacion_sin_persistir(monkeypatch: pytest.MonkeyPatch) -> None:
    from track_b_incubacion import ejecutar_track_b

    monkeypatch.setattr(
        "track_b_incubacion._preparar_destilado_compostera",
        lambda *a, **k: "texto destilado de prueba",
    )
    monkeypatch.setattr(
        "track_b_incubacion.persistir_idea_sandbox",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no debe persistir")),
    )
    monkeypatch.setattr(
        "track_b_incubacion.buscar_similares_sandbox",
        lambda *a, **k: [],
    )
    monkeypatch.setattr(
        "prompts.escriba_ensamblador.aplicar_escriba_a_textos",
        lambda textos, *a, **k: (textos[0], False),
    )

    out = ejecutar_track_b("cuerpo", triage={"etiqueta": "#General"}, solo_destilacion=True)
    assert out["accion_sandbox"] == "PENDIENTE_FASE3"
    assert out["texto"]


def test_caja_negra_fase2_escribe_lote(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import uuid

    import puente_cursor as pc
    from caja_negra_fase2 import RegistroCajaNegraFase2

    dest = tmp_path / "caja_negra"
    monkeypatch.setattr(pc, "LOGS_CAJA_NEGRA_DIR", dest)

    base = f"test_fase2_{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(pc, "nuevo_base_caja_negra_rafaga", lambda _t: base)
    monkeypatch.setattr(
        pc,
        "persistir_caja_negra",
        lambda state: ("fase2_destilacion", dest / "diag.md"),
    )

    caja = RegistroCajaNegraFase2(
        checkpoint_id="ck_test",
        rafagas_n=2,
        shards_objetivo=1,
    )
    unidad = {
        "id": "u1",
        "indice": 1,
        "total": 1,
        "checkpoint_shard": "shard_0001.json",
        "texto": "entrada prueba",
        "texto_crudo_unidad": "crudo prueba",
    }
    meta = {"indice": 1, "total": 1, "checkpoint_shard": "shard_0001.json"}
    caja.preparar_unidad(unidad, meta)
    caja.registrar_resultado_unidad(
        unidad=unidad,
        ideas=[{"texto": "idea", "etiqueta": "#General", "enrutamiento_v5": {"destino_preferente": "codice"}}],
        texto_procesado="salida",
        fragmentos_raw=["a"],
        fragmentos_destilados=["b"],
        track="produccion",
        shard_id="shard_0001.json",
    )
    caja.finalizar_lote(
        staging_resumen={"fase2_completados": 1, "objetivo_shards": 1, "estado_fase2": "completado"},
        stats_track={"produccion": 1},
        unidades_procesadas=1,
    )

    resumen = dest / f"{base}_01_resumen_general.md"
    crudo = dest / f"{base}_02_volcado_crudo.txt"
    assert resumen.is_file()
    assert crudo.is_file()
    texto_res = resumen.read_text(encoding="utf-8")
    assert "fase2_destilacion" in texto_res
    assert "Track A" in texto_res or "produccion" in texto_res.lower()


def test_inferir_track_final_brainstorm_con_destino_neutral() -> None:
    from puente_cursor import _construir_bloques_telemetria, _inferir_track_final

    enrut = {"destino_preferente": "neutral", "intencion_dominante": "idea"}
    state = {
        "ideas_etiquetadas": [{"modo_brainstorm": True, "texto": "x"}],
        "cola_contexto": {"meta_pre_digestor": {"enrutamiento_v5": enrut}},
    }
    assert _inferir_track_final(enrut, state=state) == "Track B (Compostera)"
    bloques = _construir_bloques_telemetria(state, {}, "entrada")
    assert bloques[0]["track_final"] == "Track B (Compostera)"


def test_resumen_unidad_muestra_track_b_no_neutral() -> None:
    from puente_cursor import _construir_seccion_reporte_unidad

    state = {
        "cola_contexto": {
            "indice": 3,
            "total": 10,
            "meta_pre_digestor": {
                "voces": {"texto_arquitecto": "Monarca", "texto_ia": ""},
                "enrutamiento_v5": {"destino_preferente": "neutral"},
            },
        },
        "ideas_etiquetadas": [{"modo_brainstorm": True, "texto": "idea"}],
    }
    seccion = _construir_seccion_reporte_unidad(state, {}, tipo="fase2", entrada="x")
    assert "Track B (Compostera)" in seccion
    assert "neutral / exploración" not in seccion


def test_limpiar_artefactos_subregla_compostera() -> None:
    from manual_editorial import limpiar_artefactos_subregla_compostera

    texto = (
        "### **Sub-regla (Compostera)**\n\n"
        "**Sub-regla (Compostera)**\n\n"
        "## 💡 Gestion_Riesgo\n"
        "### 🎯 Contexto\n"
        "Regla real.\n"
    )
    out = limpiar_artefactos_subregla_compostera(texto)
    assert "Sub-regla (Compostera)" not in out
    assert "Regla real" in out


def test_extirpar_frontmatter_pipeline_volcado() -> None:
    from pipeline_purga import extirpar_frontmatter_pipeline_volcado

    texto = (
        "---\n"
        "origen: 1M.txt\n"
        "pre_etiqueta: LLUVIA_IDEAS\n"
        "perfil_intencion:\n"
        "  pregunta: verde\n"
        "  idea: rojo\n"
        "supervisores: s1,s2\n"
        "---\n\n"
        "## Ideas reales\n"
        "Contenido util.\n"
    )
    limpio = extirpar_frontmatter_pipeline_volcado(texto)
    assert "perfil_intencion" not in limpio
    assert "Contenido util" in limpio


def test_formatear_manual_sin_frontmatter_por_defecto() -> None:
    from manual_zonas import formatear_manual_de_ideas

    meta = {
        "origen": "test",
        "pre_etiqueta": "LLUVIA_IDEAS",
        "perfil_intencion": {"pregunta": "verde"},
        "voces": {"texto_arquitecto": "¿Telegram o WhatsApp?"},
    }
    out = formatear_manual_de_ideas(
        "## Regla\n\nTexto MAP.",
        meta_pre_digestor=meta,
    )
    assert "perfil_intencion" not in out
    assert "¿Telegram o WhatsApp?" in out
    assert "<details>" in out


def test_enriquecer_resultados_sync_meta() -> None:
    from manual_repair import enriquecer_resultados_sync

    ideas = [
        {
            "texto": "Regla de riesgo con umbral 0.012",
            "meta_pre_digestor": {
                "voces": {"texto_arquitecto": "Regla de riesgo con umbral 0.012"},
            },
        }
    ]
    resultados = [
        {
            "accion": "GUARDAR",
            "texto_final": "Regla de riesgo con umbral 0.012 en Beru.",
            "etiqueta": "#Gestion_Riesgo",
            "fragmento": "01_capas_reglas.md",
        }
    ]
    out = enriquecer_resultados_sync(resultados, ideas)
    assert out[0].get("meta_pre_digestor")


def test_exportar_resultados_codice_desde_chroma(monkeypatch: pytest.MonkeyPatch) -> None:
    from arquitecto_archivo import ZONA_SANDBOX, exportar_resultados_codice_desde_chroma

    class _ColeccionFalsa:
        def count(self) -> int:
            return 2

        def get(self, *, include: list[str]) -> dict:
            _ = include
            return {
                "ids": ["prod-1", "sb-1"],
                "documents": ["Regla firme de prueba.", "semilla sandbox"],
                "metadatas": [
                    {
                        "etiqueta": "#Gestion_Riesgo",
                        "fragmento": "01_capas_reglas.md",
                    },
                    {"etiqueta": "#General", "zona": ZONA_SANDBOX},
                ],
            }

    monkeypatch.setattr(
        "arquitecto_archivo._obtener_coleccion",
        lambda: _ColeccionFalsa(),
    )
    out = exportar_resultados_codice_desde_chroma()
    assert len(out) == 1
    assert out[0]["accion"] == "GUARDAR"
    assert out[0]["fragmento"] == "01_capas_reglas.md"
    assert "Regla firme" in out[0]["texto_final"]


def test_resolver_entrada_volcado_voces_saneadas(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from puente_cursor import resolver_entrada_volcado

    monkeypatch.setenv("MONARCA_FASE2_VOZ_MONARCA", "1")
    meta_saneada = {
        "guard_voces_fase2": True,
        "voces": {
            "texto_arquitecto": (
                "No, solo un porcentaje en relación al precio promedio de compra de ese desbalance."
            ),
            "texto_ia": (
                "Perfecto, mantenerlo simple es la mejor decisión. Menos variables significan menos errores."
            ),
        },
    }
    state = {
        "entrada_licuadora": (
            "**Monarca:** No, solo UK porcentaje en relación al precio promedio de compra de ese desbalance.\n"
            "Perfecto, mantenerlo simple es la mejor decisión. Menos variables significan menos errores."
        ),
        "ideas_etiquetadas": [{"meta_pre_digestor": meta_saneada}],
        "cola_contexto": {
            "meta_pre_digestor": {
                "voces": {
                    "texto_arquitecto": (
                        "No, solo UK porcentaje en relación al precio promedio de compra de ese desbalance.\n"
                        "Perfecto, mantenerlo simple es la mejor decisión."
                    ),
                    "texto_ia": "",
                }
            }
        },
    }
    entrada = resolver_entrada_volcado(state, {})
    assert "UK porcentaje" not in entrada
    assert "Perfecto" not in entrada
    assert "un porcentaje" in entrada
    assert entrada.startswith("**Monarca:**")

