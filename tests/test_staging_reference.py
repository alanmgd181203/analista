"""Tests — render de referencia: checkpoints, lexicon vivo, S4 ficha."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lexicon_ingesta import (
    etiquetas_para_supervisor,
    listar_etiquetas_lexicon,
    registrar_etiquetas_modulo,
    resetear_lexicon,
)
from pre_digestor import MetaPreDigestor, UnidadDigerida, ensamblar_unidad_desde_turno_pre
from staging_checkpoint import CheckpointStore, ShardRecord


@pytest.fixture
def tmp_checkpoint(tmp_path: Path) -> CheckpointStore:
    return CheckpointStore(tmp_path / "ck", "test_fundacional")


@pytest.fixture(autouse=True)
def _limpiar_lexicon():
    resetear_lexicon()
    yield
    resetear_lexicon()


def test_lexicon_registra_y_reutiliza_etiquetas() -> None:
    nuevas = registrar_etiquetas_modulo(
        ["#Arbitraje_Spot"],
        {"#Arbitraje_Spot": "verde", "#General": "rojo"},
        modulo_indice=1,
    )
    assert "#Arbitraje_Spot" in nuevas
    registrar_etiquetas_modulo(
        ["#Arbitraje_Spot"],
        {"#Arbitraje_Spot": "verde"},
        modulo_indice=2,
    )
    lex = listar_etiquetas_lexicon()
    assert lex[0] == "#Arbitraje_Spot"
    merged = etiquetas_para_supervisor(["#General", "#Logica_Tecnica"])
    assert "#Arbitraje_Spot" in merged


def test_checkpoint_shard_sin_truncar_radiografia(tmp_checkpoint: CheckpointStore) -> None:
    tmp_checkpoint.iniciar(fuente="test", crudo_sha256="abc", chars_crudo_total=100)
    explicacion_larga = "X" * 5000
    paquete = {
        "voces": {"texto_arquitecto": "Monarca dice regla", "texto_ia": "IA responde"},
        "temas_preliminares": ["#Estrategia_Trading"],
        "temas_posibilidad": {"#Estrategia_Trading": "verde"},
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
        "intencion_arquitecto": "idea",
        "radiografia_ia": {
            "explicacion_util": explicacion_larga,
            "pregunta_cierre": "¿Confirmas?",
        },
        "ficha_bibliotecario": {
            "titulo": "Regla de prueba",
            "etiqueta_primaria": "#Estrategia_Trading",
            "tipo_documento": "regla",
            "entidades_clave": ["BTC", "API"],
            "resumen_bibliotecario": "Resumen para Bibliotecario.",
            "fuente": "llm",
        },
    }
    unidad = ensamblar_unidad_desde_turno_pre("crudo turno", paquete, fuente="test", indice=1)
    codigo = "def foo():\n    return 42\n" * 30
    unidad.codigo_puro_extraido = codigo

    sid = tmp_checkpoint.guardar_shard(unidad)
    assert sid == "shard_0001.json"

    loaded = tmp_checkpoint.cargar_shard(sid)
    assert len(loaded.texto_crudo_unidad) > 0
    radio = loaded.meta_pre_digestor.get("radiografia_ia") or {}
    assert len(str(radio.get("explicacion_util") or "")) == 5000
    assert loaded.meta_pre_digestor.get("ficha_bibliotecario", {}).get("titulo") == "Regla de prueba"
    assert loaded.codigo_archivo
    assert len(tmp_checkpoint.cargar_codigo(loaded.codigo_archivo or "")) >= len(codigo) - 5

    tmp_checkpoint.finalizar({"unidades": 1})
    manifest = json.loads((tmp_checkpoint.base / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["estado"] == "completado"
    assert manifest["total_shards"] == 1


def test_supervisor_4_ficha_fallback() -> None:
    from supervisores_aduana import supervisor_4_ficha_bibliotecario

    voces = {"texto_arquitecto": "Cerrar regla VIP", "texto_ia": "ok"}
    clasif = {
        "perfil_intencion": {"idea": "verde", "pregunta": "rojo"},
        "intencion_dominante": "idea",
        "intencion_arquitecto": "idea",
        "radiografia_ia": {},
    }
    ficha = supervisor_4_ficha_bibliotecario(
        voces,
        clasif,
        ["#Gestion_Riesgo"],
        temas_posibilidad={"#Gestion_Riesgo": "verde"},
        llamar_ollama=lambda _: "not json",
    )
    assert ficha["etiqueta_primaria"] == "#Gestion_Riesgo"
    assert ficha["titulo"]
    assert ficha["fuente"] == "heuristica"


def test_encolar_desde_checkpoint(tmp_path: Path) -> None:
    from cola_ingesta import COLA_PATH, encolar_desde_checkpoint, limpiar_cola, resumen_cola

    store = CheckpointStore(tmp_path / "ck", "enc_test")
    store.iniciar(fuente="test")
    paquete = {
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
        "radiografia_ia": {"explicacion_util": "contexto largo sin truncar"},
        "ficha_bibliotecario": {
            "titulo": "T",
            "etiqueta_primaria": "#General",
            "tipo_documento": "idea",
            "entidades_clave": ["x"],
            "resumen_bibliotecario": "r",
        },
    }
    unidad = ensamblar_unidad_desde_turno_pre("crudo", paquete, fuente="test", indice=1)
    store.guardar_shard(unidad)
    store.finalizar({})

    cola_backup = COLA_PATH.read_text(encoding="utf-8") if COLA_PATH.exists() else None
    try:
        limpiar_cola()
        stats = encolar_desde_checkpoint("enc_test", checkpoint_dir=tmp_path / "ck")
        assert stats["encoladas"] == 1
        res = resumen_cola()
        assert res["modo"] == "simulacion_checkpoint"
        assert res["pendientes"] == 1
    finally:
        limpiar_cola()
        if cola_backup is not None:
            COLA_PATH.write_text(cola_backup, encoding="utf-8")


def test_meta_pre_digestor_incluye_ficha() -> None:
    meta = MetaPreDigestor(
        ficha_bibliotecario={
            "titulo": "T",
            "etiqueta_primaria": "#General",
            "tipo_documento": "idea",
            "entidades_clave": ["a"],
            "resumen_bibliotecario": "r",
        }
    )
    d = meta.to_dict()
    assert d["ficha_bibliotecario"]["titulo"] == "T"
    assert "s4_ficha" in d["supervisores"]


def test_reanudar_omite_modulos_completados(tmp_checkpoint: CheckpointStore) -> None:
    tmp_checkpoint.iniciar(
        fuente="test.txt",
        crudo_sha256="abc123",
        chars_crudo_total=5000,
    )
    tmp_checkpoint.marcar_modulo_guillotina_completado(3, 10, ultimo_shard_id="shard_0003.json")
    meta = tmp_checkpoint.reanudar(crudo_sha256="abc123", fuente="test.txt")
    assert meta["reanudado"] is True
    assert meta["modulos_omitidos"] == 3
    assert meta["ya_completado"] is False

    meta2 = tmp_checkpoint.iniciar_o_reanudar(
        fuente="test.txt",
        crudo_sha256="abc123",
        chars_crudo_total=5000,
        resume=True,
    )
    assert meta2["modulos_omitidos"] == 3


def test_reanudar_rechaza_sha_distinto(tmp_checkpoint: CheckpointStore) -> None:
    tmp_checkpoint.iniciar(crudo_sha256="original")
    with pytest.raises(ValueError, match="SHA distinto"):
        tmp_checkpoint.reanudar(crudo_sha256="otro_archivo")


def test_iniciar_fresco_limpia_shards_previos(tmp_checkpoint: CheckpointStore) -> None:
    tmp_checkpoint.iniciar(fuente="a")
    paquete_min = {
        "voces": {"texto_arquitecto": "x", "texto_ia": ""},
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
        "radiografia_ia": {},
    }
    u = ensamblar_unidad_desde_turno_pre("c", paquete_min, fuente="t", indice=1)
    tmp_checkpoint.guardar_shard(u)
    assert tmp_checkpoint._contar_shards_en_disco() == 1

    tmp_checkpoint.iniciar_o_reanudar(fuente="b", crudo_sha256="nuevo", resume=False)
    assert tmp_checkpoint._contar_shards_en_disco() == 0
    assert tmp_checkpoint.proximo_indice_shard() == 1


def test_progreso_log_append(tmp_checkpoint: CheckpointStore) -> None:
    tmp_checkpoint.log_progreso("línea de prueba")
    texto = tmp_checkpoint.progreso_log_path.read_text(encoding="utf-8")
    assert "línea de prueba" in texto


def test_encolar_solo_checkpoint_no_toca_cola(monkeypatch: pytest.MonkeyPatch) -> None:
    from cola_ingesta import COLA_PATH, encolar_pegado_manual, limpiar_cola, resumen_cola
    from pre_digestor import ResultadoPreDigestion

    cola_backup = COLA_PATH.read_text(encoding="utf-8") if COLA_PATH.exists() else None
    limpiar_cola()

    def _fake_pre_digestar(*_a, **_k):
        return ResultadoPreDigestion(
            unidades=[],
            fuente="cli",
            stats={
                "unidades": 2,
                "chars_crudo": 100,
                "checkpoint_id": "fund_test",
                "reduccion_pct": 10.0,
            },
        )

    monkeypatch.setattr("pre_digestor.pre_digestar", _fake_pre_digestar)
    try:
        stats = encolar_pegado_manual("texto", solo_checkpoint=True)
        assert stats["solo_checkpoint"] is True
        assert stats["encoladas"] == 0
        assert resumen_cola()["total"] == 0
    finally:
        limpiar_cola()
        if cola_backup is not None:
            COLA_PATH.write_text(cola_backup, encoding="utf-8")


def test_estado_banda_propaga_pregunta() -> None:
    from estado_banda import (
        actualizar_desde_paquete,
        enriquecer_prompt_s2_con_banda,
        normalizar_estado,
        pregunta_para_s2,
    )

    estado = normalizar_estado(None)
    paquete = {
        "radiografia_ia": {"pregunta_cierre": "¿Confirmas el cambio?", "explicacion_util": "ctx"},
        "temas_preliminares": ["#API"],
        "temas_posibilidad": {"#API": "verde"},
        "intencion_dominante": "idea",
    }
    estado = actualizar_desde_paquete(estado, paquete, modulo_guillotina_idx=1)
    assert pregunta_para_s2(estado) == "¿Confirmas el cambio?"
    assert estado["turno_global_idx"] == 1
    prompt = enriquecer_prompt_s2_con_banda("", estado)
    assert "Confirmas" in prompt


def test_compilador_agrupa_dialogo(tmp_checkpoint: CheckpointStore) -> None:
    from compilador_rafagas import agrupar_shards_en_rafagas, compilar_rafagas_checkpoint

    tmp_checkpoint.iniciar(fuente="test")
    paquete_pregunta = {
        "voces": {"texto_arquitecto": "Monarca pide cambio", "texto_ia": "ok"},
        "temas_preliminares": ["#API"],
        "temas_posibilidad": {"#API": "verde"},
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
        "radiografia_ia": {"pregunta_cierre": "¿Confirmas?", "explicacion_util": "detalle"},
        "ficha_bibliotecario": {"titulo": "A", "etiqueta_primaria": "#API"},
    }
    paquete_conf = {
        "voces": {"texto_arquitecto": "Sí, exacto", "texto_ia": ""},
        "temas_preliminares": ["#Otro_Tema"],
        "temas_posibilidad": {"#Otro_Tema": "verde"},
        "perfil_intencion": {
            "pregunta": "rojo",
            "idea": "rojo",
            "respuesta": "rojo",
            "confirmacion_negacion": "verde",
            "orden": "rojo",
            "especificacion": "rojo",
            "vision": "rojo",
        },
        "intencion_dominante": "confirmacion_negacion",
        "radiografia_ia": {},
        "ficha_bibliotecario": {"titulo": "B", "etiqueta_primaria": "#Otro_Tema"},
    }
    u1 = ensamblar_unidad_desde_turno_pre("t1", paquete_pregunta, fuente="t", indice=1)
    u1.meta.modulo_guillotina_idx = 1
    u1.meta.turno_global_idx = 1
    u2 = ensamblar_unidad_desde_turno_pre("t2", paquete_conf, fuente="t", indice=2)
    u2.meta.modulo_guillotina_idx = 2
    u2.meta.turno_global_idx = 2
    tmp_checkpoint.guardar_shard(u1)
    tmp_checkpoint.guardar_shard(u2)

    records = [
        tmp_checkpoint.cargar_shard("shard_0001.json"),
        tmp_checkpoint.cargar_shard("shard_0002.json"),
    ]
    rafagas = agrupar_shards_en_rafagas(records)
    assert len(rafagas) == 1
    assert rafagas[0]["tamano"] == 2

    salida = compilar_rafagas_checkpoint(tmp_checkpoint, generar_fichas=False)
    assert salida["total_rafagas"] == 1
    assert (tmp_checkpoint.base / "rafagas.json").is_file()


def test_partir_turnos_en_modulo_sin_mega_espacio() -> None:
    from monarca_pipeline import partir_turnos_en_modulo

    interacciones = [
        (
            "Podría mandarme reportes horarios?",
            "Es una idea excelente.\n___________\n¿Es difícil de programar?\n"
            "Dificultad: Media. Necesitarás un bot de Telegram y un cronómetro en el loop principal.",
        ),
        (
            "Horas cerradas, pero bueno, al inicio de cada hora del reloj.",
            "¡Claro! Dispara. Eso encaja con el cronómetro consolidado al inicio de cada hora.",
        ),
        (
            "Mmm, no es slippage.",
            "Eso suena fascinante. ¿Cómo lo visualizas en el bot? Cuéntame la regla operativa.",
        ),
    ]
    modulo_unico = "\n\n".join(f"{u}\n\n{a}" for u, a in interacciones)
    turnos = partir_turnos_en_modulo(modulo_unico)
    assert len(turnos) == 3

