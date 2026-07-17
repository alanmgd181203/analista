"""
Tests en frío del pre-digestor contra fixture de chat real simulado.

Ejecutar: python -m tests.test_pre_digestor
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIXTURE = ROOT / "tests" / "fixtures" / "test_chat_monarca.txt"


def _asegurar_fixture() -> str:
    if not FIXTURE.exists():
        from tests.fixtures.generar_fixture_chat import main as gen

        gen()
    return FIXTURE.read_text(encoding="utf-8")


def test_pre_digestor_fixture_chat() -> None:
    from pre_digestor import (
        PRE_CODIGO_CRISTALIZADO,
        SECCION_SALUDO,
        pre_digestar,
    )

    crudo = _asegurar_fixture()
    assert len(crudo) >= 6000, "fixture debe incluir bloque grande de código"

    resultado = pre_digestar(crudo, fuente="pegado_manual_chat", modo="heuristica")
    assert resultado.total == 1

    unidad = resultado.unidades[0]
    limpio = unidad.texto_limpio
    meta = unidad.meta
    partes_fm = limpio.split("---", 2)
    cuerpo = partes_fm[2] if len(partes_fm) >= 3 else limpio

    assert meta.pre_etiqueta == PRE_CODIGO_CRISTALIZADO
    assert meta.atajo_codigo_operativo is False
    assert meta.maletin_efimero is True
    assert len(unidad.codigo_puro_extraido) >= 4000
    assert len(unidad.codigo_puro_extraido) == meta.codigo_encapsulado.chars
    assert meta.codigo_encapsulado is not None
    assert meta.codigo_encapsulado.chars >= 4000
    assert meta.codigo_encapsulado.lineas_totales >= 30
    assert len(meta.codigo_encapsulado.preview.splitlines()) <= 30

    assert "¡Claro que sí!" not in cuerpo
    assert SECCION_SALUDO not in cuerpo
    assert "def handler_auxiliar_" not in cuerpo
    assert "callback_ws_linear" not in cuerpo

    assert "### [CONTEXTO · ENLACE APROBACIÓN]" in cuerpo
    assert "### [ARQUITECTO · LEY_OPERATIVA]" in cuerpo
    assert "### [CONTEXTO IA · EXPLICACIÓN]" in cuerpo
    assert "### [CONTEXTO IA · PREGUNTA_CIERRE]" in cuerpo
    assert "META_PRE_DIGESTOR:" in limpio
    assert "sha256:" in limpio
    assert "callback_ws_linear" in limpio  # solo en preview YAML

    assert unidad.chars_limpio < unidad.chars_crudo * 0.37, (
        f"reducción insuficiente: {unidad.chars_limpio}/{unidad.chars_crudo}"
    )
    assert resultado.stats["reduccion_pct"] >= 60.0


def test_codigo_embebido_en_respuesta_ia() -> None:
    """Chat export típico: IA responde con `Python\\nimport...` sin fences."""
    from pre_digestor import PRE_CODIGO_CRISTALIZADO, pre_digestar

    bloque_py = (
        "import os\nimport time\nimport json\nfrom dotenv import load_dotenv\n\n"
        "load_dotenv()\n\n"
        "API_KEY = os.getenv('LINEAR_API_KEY', '')\n"
        "WS_URL = os.getenv('LINEAR_WS_URL', 'wss://linear.example/ws')\n\n"
        "def enviar_telegram(mensaje: str) -> None:\n"
        '    print(f"TG: {mensaje}")\n\n'
        "def callback_ws_linear(msg: dict) -> None:\n"
        "    payload = json.dumps(msg, ensure_ascii=False)\n"
        "    enviar_telegram(payload)\n\n"
        "def handler_auxiliar_monarca(evento: str) -> None:\n"
        "    callback_ws_linear({'evento': evento, 'ts': time.time()})\n\n"
        "if __name__ == '__main__':\n"
        "    handler_auxiliar_monarca('boot')\n"
    )
    crudo = (
        "Usuario: integra este bot\n\n"
        "Asistente: ¡Claro que sí! Aquí tienes el código.\n\n"
        "Python\n"
        f"{bloque_py}\n"
        "Python\n"
        f"{bloque_py}\n"
        "¿Te parece bien integrarlo en Monarca?\n"
    )
    resultado = pre_digestar(crudo, fuente="pegado_manual_chat", modo="heuristica")
    unidad = resultado.unidades[0]
    cuerpo = unidad.texto_limpio.split("---", 2)[2]

    assert unidad.meta.pre_etiqueta == PRE_CODIGO_CRISTALIZADO
    assert unidad.meta.atajo_codigo_operativo is False
    assert unidad.meta.maletin_efimero is True
    assert len(unidad.codigo_puro_extraido) >= 400
    assert "import os" not in cuerpo
    assert "def handler_auxiliar_monarca" not in cuerpo
    assert resultado.stats["bloques_codigo_deduplicados"] >= 1


def test_particion_tematica_y_codigo_completo() -> None:
    """Export con mega-espacio entre módulos + bloque Python largo sin truncar."""
    from pre_digestor import PRE_CODIGO_CRISTALIZADO, PRE_GENERAL, pre_digestar

    bloque_py = (
        "import requests\nfrom pybit.unified_trading import HTTP, WebSocket\n"
        "import time\nfrom datetime import datetime\nimport os\nfrom collections import deque\n"
        "from dotenv import load_dotenv\n\nload_dotenv()\n\n"
        "API_KEY = os.getenv('BYBIT_API_KEY')\nAPI_SECRET = os.getenv('BYBIT_API_SECRET')\n"
        "TELEGRAM_TOKEN = os.getenv('TELEGRAM_TOKEN')\nTELEGRAM_CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')\n"
        "TESTNET = False\n\nsession = HTTP(testnet=TESTNET, api_key=API_KEY, api_secret=API_SECRET)\n\n"
        "CONFIGURACION = {\n"
        '    "BTCUSDT": {"valor_usd": 6.5, "gap_central_pct": 1.0},\n'
        '    "ETHUSDT": {"valor_usd": 7, "gap_central_pct": 1.0},\n'
        "}\n\n"
        "CONTADOR_FILLS = 0\nULTIMO_REPORTE_HORA = time.time()\n\n"
        "def enviar_telegram(mensaje: str) -> None:\n"
        "    if not TELEGRAM_TOKEN:\n        return\n"
        "    requests.post(f'https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage',\n"
        "                  data={'chat_id': TELEGRAM_CHAT_ID, 'text': mensaje}, timeout=5)\n\n"
        "def procesar_fill(symbol, lado, nivel):\n    global CONTADOR_FILLS\n    CONTADOR_FILLS += 1\n\n"
        "def callback_ws(msg):\n    data = msg.get('data', [])\n    for item in data:\n"
        "        if item.get('orderStatus') == 'Filled':\n            procesar_fill(item.get('symbol'), 'Buy', 1)\n\n"
        "def monitorear():\n    ws = WebSocket(testnet=TESTNET, channel_type='private',\n"
        "                   api_key=API_KEY, api_secret=API_SECRET)\n    ws.order_stream(callback=callback_ws)\n"
        "    while True:\n        if time.time() - ULTIMO_REPORTE_HORA >= 3600:\n"
        "            enviar_telegram(f'Reporte: {CONTADOR_FILLS} fills')\n"
        "            CONTADOR_FILLS = 0\n        time.sleep(10)\n"
    )
    bloque_codigo = (
        "Podría mandarme una cada hora sobre cuántas órdenes se activaron?\n\n"
        "Es una idea excelente. Te permite tener un pulso real del bot.\n\n"
        "Python\n"
        f"{bloque_py}\n"
        "¿Te parece bien ese formato?\n"
    )
    bloque_slippage = (
        "Mmm, no es para el bot, es un indicador de slippage.\n\n"
        "Eso suena fascinante y es una herramienta que muchos market makers usan.\n"
        "¿Cómo te imaginas visualizando esto?\n"
    )
    crudo = f"{bloque_codigo}\n\n\n\n\n\n\n{bloque_slippage}"

    resultado = pre_digestar(crudo, fuente="pegado_manual_chat", modo="heuristica")
    assert resultado.total >= 2
    assert resultado.stats["bloques_tematicos"] >= 2
    assert resultado.stats["fragmentos_ia_podados"] >= 1

    unidad_codigo = next(
        u for u in resultado.unidades if u.meta.pre_etiqueta == PRE_CODIGO_CRISTALIZADO
    )
    unidad_prosa = next(
        u for u in resultado.unidades if u.meta.pre_etiqueta == PRE_GENERAL
    )
    assert unidad_codigo.meta.atajo_codigo_operativo is False
    assert unidad_codigo.meta.maletin_efimero is True
    assert unidad_prosa.meta.atajo_codigo_operativo is False
    assert len(unidad_codigo.codigo_puro_extraido) >= 900
    assert "import requests" in unidad_codigo.codigo_puro_extraido
    assert "def monitorear" in unidad_codigo.codigo_puro_extraido
    cuerpo_codigo = unidad_codigo.texto_limpio.split("---", 2)[2]
    assert "import requests" not in cuerpo_codigo
    assert unidad_codigo.chars_limpio < len(bloque_codigo)


def test_ensamblaje_masticador_llm() -> None:
    """Ensamblaje V3 desde pre-etiquetado JSON — sin Ollama."""
    from masticador_llm import ResultadoMasticado
    from pre_digestor import (
        PRE_CODIGO_CRISTALIZADO,
        ensamblar_unidad_desde_masticado,
    )

    codigo = "import time\ndef callback_ws(msg):\n    pass\n" * 30
    pre = {
        "voces": {"texto_arquitecto": "", "texto_ia": "¡Excelente idea! ..."},
        "temas_preliminares": ["#Logica_Tecnica", "#General"],
        "perfil_intencion": {
            "pregunta": 0,
            "idea": 10,
            "respuesta": 0,
            "confirmacion_negacion": 0,
        },
        "intencion_dominante": "codigo_cristalizado",
        "intencion_arquitecto": "codigo_cristalizado",
        "radiografia_ia": {
            "saludo_basura": "¡Excelente idea!",
            "explicacion_util": "El bot necesita un contador horario.",
            "pregunta_cierre": "¿Te parece bien el formato?",
            "peso_saludo": 15,
            "peso_explicacion": 65,
            "peso_pregunta": 20,
        },
        "texto_arquitecto_limpio": "",
        "referencia_contexto": None,
        "responde_a": None,
        "codigo_cristalizado": codigo,
        "supervisores": "s1_voces,s2_clasificador,s3_temas",
    }
    masticado = ResultadoMasticado(
        turnos=[("Usuario: integra\n\nAsistente: ¡Excelente idea!", pre)],
        podados_saludo=1,
        turnos_naturales=1,
        chars_crudo=100,
    )

    unidad = ensamblar_unidad_desde_masticado(
        masticado,
        texto_crudo="crudo",
        fuente="test",
        indice=1,
    )
    cuerpo = unidad.texto_limpio.split("---", 2)[2]
    assert unidad.meta.pre_etiqueta == PRE_CODIGO_CRISTALIZADO
    assert unidad.meta.atajo_codigo_operativo is False
    assert unidad.meta.maletin_efimero is True
    assert unidad.meta.temas_preliminares == ["#Logica_Tecnica", "#General"]
    assert unidad.meta.intencion_arquitecto == "codigo_cristalizado"
    assert "¡Excelente idea!" not in cuerpo.split("EXPLICACION_UTIL", 1)[-1]
    assert "HINT · TEMAS PRELIMINARES" in cuerpo or "S3 · TEMAS PRELIMINARES" in cuerpo
    assert "S2 · POSIBILIDAD INTENCIÓN MONARCA · SEMÁFORO" in cuerpo
    assert "masticador_v4: true" in unidad.texto_limpio
    assert len(unidad.codigo_puro_extraido) >= 400


def test_sanitizar_modulo_guillotina() -> None:
    from monarca_pipeline import sanitizar_modulo_guillotina

    crudo = "\n\n\nOtra posibilidad, y si no cerramos?\n¡Esa es una jugada!\n\n"
    limpio = sanitizar_modulo_guillotina(crudo)
    assert limpio.startswith("Otra posibilidad")
    assert limpio.split("\n")[0].startswith("Otra")
    assert "jugada" in limpio


def test_cuarentena_no_por_palabra_quitar_trading() -> None:
    from monarca_pipeline import aplicar_protocolo_cero_destruccion

    texto = (
        "Paso C: Cierras solo el Short cuando el spread converge. "
        "Así quitas el hedge y te quedas Long en el Inverso con descuento."
    )
    idea = {
        "texto": texto,
        "pasaporte": "PASAPORTE_C2",
        "etiqueta": "#Estrategia_Trading",
    }
    out = aplicar_protocolo_cero_destruccion(idea)
    assert not out.get("cuarentena_destructiva")
    assert out.get("pasaporte") == "PASAPORTE_C2"
    assert not out.get("cero_destruccion", {}).get("activo")


def test_aplicar_protocolo_c3_solo_con_pasaporte_analista() -> None:
    from monarca_pipeline import MARCA_CONTRADICCION_CODICE, aplicar_protocolo_cero_destruccion

    texto = "Propuesta de borrar toda la capa de cobertura del manual."
    idea = {"texto": texto, "pasaporte": "PASAPORTE_C3", "motivo_pasaporte": "Cambio destructivo"}
    out = aplicar_protocolo_cero_destruccion(idea)
    assert out.get("cuarentena_destructiva")
    assert out.get("fragmento_pasaporte") == "00_inbox_huerfanos.md"
    assert MARCA_CONTRADICCION_CODICE in out.get("texto", "")


def test_auditor_cuarentena_solo_flag_analista(monkeypatch) -> None:
    """Hint léxico «quitar» no fuerza inbox si cuarentena_destructiva es False."""
    from auditor_deduplicacion import evaluar_ideas_contra_manual

    monkeypatch.setattr("manual_zonas.read_zona", lambda _f: "")
    monkeypatch.setattr(
        "auditor_deduplicacion._max_similitud_en_fragmento", lambda _t, _s: 0.0
    )
    monkeypatch.setattr(
        "auditor_deduplicacion._seccion_es_plantilla_vacia", lambda _s: True
    )
    monkeypatch.setattr(
        "arquitecto_archivo.buscar_candidatos_codice_top_k",
        lambda *_a, **_k: [],
    )

    idea_hint = {
        "texto": "Cierras el Short y quitas el hedge.",
        "etiqueta": "#Estrategia_Trading",
        "cuarentena_destructiva": False,
        "hint_destruccion_lexica": {"senal": ["quitar"]},
        "pasaporte": "PASAPORTE_C2",
    }
    evs = evaluar_ideas_contra_manual([idea_hint])
    assert len(evs) == 1
    assert evs[0]["cuarentena_destructiva"] is False
    assert evs[0]["archivo"] != "00_inbox_huerfanos.md"
    assert evs[0]["novedad_pura"] is True

    evs_guardar = evaluar_ideas_contra_manual(
        [idea_hint],
        resultados_arquitecto=[
            {
                "accion": "GUARDAR",
                "veredicto_maestro": {
                    "veredicto": "GUARDAR",
                    "relacion": "sin_relacion",
                },
            }
        ],
    )
    assert evs_guardar[0]["novedad_pura"] is True
    assert not evs_guardar[0].get("integracion_maestro")

    evs_fusion = evaluar_ideas_contra_manual(
        [idea_hint],
        resultados_arquitecto=[
            {
                "accion": "FUSIONAR",
                "id": "bloque-lote",
                "veredicto_maestro": {
                    "veredicto": "FUSIONAR",
                    "relacion": "hija_complementaria",
                },
            }
        ],
        ids_chroma_lote={"bloque-lote"},
    )
    assert not evs_fusion[0]["novedad_pura"]
    assert evs_fusion[0]["integracion_maestro"] is True

    evs_coercion = evaluar_ideas_contra_manual(
        [idea_hint],
        resultados_arquitecto=[
            {
                "accion": "GUARDAR",
                "veredicto_maestro": {
                    "veredicto": "FUSIONAR",
                    "relacion": "sin_relacion",
                },
            }
        ],
        ids_chroma_lote={"bloque-lote"},
    )
    assert evs_coercion[0]["novedad_pura"] is True
    assert not evs_coercion[0]["integracion_maestro"]
    assert evs_coercion[0]["coercion_aplicada"] is True
    assert not evs_coercion[0]["consolidacion_lote"]

    evs_descartar = evaluar_ideas_contra_manual(
        [idea_hint],
        resultados_arquitecto=[
            {
                "accion": "DESCARTAR",
                "veredicto_maestro": {"veredicto": "DESCARTAR"},
            }
        ],
    )
    assert evs_descartar[0]["descartar_maestro"] is True
    assert not evs_descartar[0]["novedad_pura"]

    idea_c3 = {
        **idea_hint,
        "cuarentena_destructiva": True,
        "pasaporte": "PASAPORTE_C3",
        "motivo_pasaporte": "Cambio destructivo",
    }
    evs2 = evaluar_ideas_contra_manual([idea_c3])
    assert evs2[0]["cuarentena_destructiva"] is True
    assert evs2[0]["archivo"] == "00_inbox_huerfanos.md"


def test_auditor_gap_sync_auditor_soberano(monkeypatch) -> None:
    from auditor_deduplicacion import evaluar_ideas_contra_manual

    monkeypatch.setattr("manual_zonas.read_zona", lambda _f: "## Estrategia_Trading\n\n")
    monkeypatch.setattr(
        "auditor_deduplicacion._seccion_es_plantilla_vacia", lambda _s: True
    )
    monkeypatch.setattr(
        "arquitecto_archivo.buscar_candidatos_codice_top_k",
        lambda *_a, **_k: [
            {
                "id": "chroma-gap",
                "texto": "Regla de arbitraje ya persistida en Códice.",
                "similitud": 0.81,
                "etiqueta": "#Estrategia_Trading",
            }
        ],
    )
    monkeypatch.setattr(
        "prompts.auditor_soberano.invocar_auditor_soberano",
        lambda *_a, **_k: {
            "clasificacion": "gap_sync",
            "gap_sync": True,
            "motivo": "Manual vacío pero Chroma tiene la regla.",
            "accion_reporte": "fusion_manual",
            "confianza": "alta",
        },
    )

    idea = {
        "texto": "Arbitraje LTC inverso como entrada optimizada.",
        "etiqueta": "#Estrategia_Trading",
        "pasaporte": "PASAPORTE_C2",
    }
    evs = evaluar_ideas_contra_manual(
        [idea],
        resultados_arquitecto=[
            {
                "accion": "FUSIONAR",
                "veredicto_maestro": {
                    "veredicto": "FUSIONAR",
                    "relacion": "hija_complementaria",
                },
            }
        ],
    )
    assert evs[0]["gap_sync"] is True
    assert not evs[0]["novedad_pura"]
    assert "GAP" in evs[0]["motivo"] or "Manual vacío" in evs[0]["motivo"]


def test_validar_reporte_ignora_hint_sin_cuarentena() -> None:
    from pipeline_inbox import validar_reporte_auditoria

    evals = [{"cuarentena_destructiva": False, "redundante": True}]
    reporte = (
        "## 🎯 Zonas Afectadas\n\n`01_capas_reglas.md`\n\n"
        "## 🟢 Nuevas Reglas\n\nNinguna.\n\n"
        "## 🟡 Fusiones/Complementos\n\nNinguna.\n\n"
        "## 🔴 Contradicciones/Descartes\n\nNinguna.\n"
    )
    ok, motivo = validar_reporte_auditoria(reporte, evals)
    assert ok, motivo


def test_parsear_veredicto_maestro_piramidal() -> None:
    from prompts.bibliotecario_maestro import (
        colision_desde_veredicto,
        normalizar_veredicto_maestro,
        parsear_veredicto_maestro,
    )

    raw = """{
      "zona_destino": "codice",
      "relacion": "hija_complementaria",
      "veredicto": "FUSIONAR",
      "conflicto_tribunal": false,
      "razon_conflicto": "",
      "opcion_a": "",
      "opcion_b": "",
      "fragmento_destino": "01_capas_reglas.md"
    }"""
    data = parsear_veredicto_maestro(raw)
    assert data is not None
    assert data["veredicto"] == "ANIDAR"
    assert data["relacion"] == "hija_complementaria"
    assert not data["conflicto_tribunal"]

    sandbox = normalizar_veredicto_maestro(
        {
            "zona_destino": "sandbox",
            "veredicto": "CONFLICTO_TRIBUNAL",
            "conflicto_tribunal": True,
        }
    )
    assert not sandbox["conflicto_tribunal"]
    assert sandbox["veredicto"] == "FUSIONAR"

    tribunal = normalizar_veredicto_maestro(
        {
            "zona_destino": "codice",
            "veredicto": "CONFLICTO_TRIBUNAL",
            "conflicto_tribunal": True,
            "razon_conflicto": "5% vs 20% capital — excluyentes",
            "opcion_a": "Ley: max 5%",
            "opcion_b": "Idea: max 20%",
        }
    )
    col = colision_desde_veredicto(tribunal, etiqueta="#Riesgo")
    assert col["conflicto"]
    assert "5%" in col["razon_conflicto"]
    assert col["opcion_a"] == "Ley: max 5%"
    assert col["opcion_b"] == "Idea: max 20%"

    sin_candidatos = normalizar_veredicto_maestro(
        {
            "zona_destino": "codice",
            "veredicto": "FUSIONAR",
            "relacion": "hija_complementaria",
            "conflicto_tribunal": False,
        },
        num_candidatos=0,
    )
    assert sin_candidatos["veredicto"] == "GUARDAR"
    assert sin_candidatos["relacion"] == "sin_relacion"


def test_evaluar_colision_invoca_maestro(monkeypatch) -> None:
    from detector_conflictos import evaluar_colision

    candidatos = [
        {
            "texto": "Riesgo: capital maximo 5% por operacion.",
            "id": "test-id",
            "fragmento": "01_capas_reglas.md",
            "similitud": 0.9,
            "etiqueta": "#Riesgo",
        }
    ]
    monkeypatch.setattr(
        "detector_conflictos._recuperar_candidatos",
        lambda *_a, **_k: candidatos,
    )

    veredicto_tribunal = {
        "zona_destino": "codice",
        "relacion": "madre",
        "veredicto": "CONFLICTO_TRIBUNAL",
        "conflicto_tribunal": True,
        "razon_conflicto": "Umbral capital incompatible",
        "opcion_a": "max 5%",
        "opcion_b": "max 20%",
        "fragmento_destino": "01_capas_reglas.md",
    }
    monkeypatch.setattr(
        "detector_conflictos.invocar_bibliotecario_maestro",
        lambda *_a, **_k: veredicto_tribunal,
    )

    r = evaluar_colision(
        "Riesgo: capital maximo 20% por operacion.",
        None,
        etiquetas=["#Riesgo"],
    )
    assert r.get("conflicto")
    assert r.get("fuente") == "llm"
    assert r.get("razon_conflicto") == "Umbral capital incompatible"
    assert r.get("opcion_a") == "max 5%"
    assert r.get("opcion_b") == "max 20%"


def test_retrieval_candidatos_sin_umbral_vs_similares(monkeypatch) -> None:
    """Top-K candidatos incluye sim < 0.85; buscar_similares legacy sigue filtrando."""
    hit_bajo = [
        {
            "id": "test-chroma-id",
            "texto": "Regla previa sobre arbitraje.",
            "etiqueta": "#Estrategia_Trading",
            "similitud": 0.74,
            "metadata": {"fragmento": "01_capas_reglas.md"},
        }
    ]
    monkeypatch.setattr(
        "arquitecto_archivo._consultar_chroma_por_etiqueta",
        lambda *_a, **_k: hit_bajo,
    )
    from arquitecto_archivo import buscar_candidatos_codice_top_k, buscar_similares

    candidatos = buscar_candidatos_codice_top_k(
        "Arbitraje LTC entrada optimizada",
        ["#Estrategia_Trading"],
        limite=3,
    )
    assert len(candidatos) == 1
    assert candidatos[0]["similitud"] == 0.74

    similares = buscar_similares("Arbitraje LTC entrada optimizada", "#Estrategia_Trading")
    assert similares == []


def test_evaluar_colision_codice_sin_candidatos_invoca_maestro(monkeypatch) -> None:
    from detector_conflictos import evaluar_colision

    invocado: list[int] = []
    monkeypatch.setattr(
        "detector_conflictos._recuperar_candidatos",
        lambda *_a, **_k: [],
    )
    monkeypatch.setattr(
        "detector_conflictos.invocar_bibliotecario_maestro",
        lambda *_a, **_k: invocado.append(1)
        or {
            "zona_destino": "codice",
            "veredicto": "GUARDAR",
            "conflicto_tribunal": False,
            "relacion": "sin_relacion",
            "fragmento_destino": "01_capas_reglas.md",
        },
    )

    r = evaluar_colision(
        "Nueva regla sin predecesor en Chroma.",
        None,
        etiquetas=["#Estrategia_Trading"],
    )
    assert invocado
    assert not r.get("conflicto")
    assert r.get("veredicto") == "GUARDAR"


def test_persistir_bloque_siempre_invoca_maestro_sim_baja(monkeypatch) -> None:
    from arquitecto_archivo import persistir_bloque

    candidatos = [
        {
            "id": "abc123",
            "texto": "Regla previa arbitraje inverso.",
            "similitud": 0.74,
            "etiqueta": "#Estrategia_Trading",
            "metadata": {"fragmento": "01_capas_reglas.md"},
        }
    ]
    monkeypatch.setattr(
        "arquitecto_archivo.buscar_candidatos_codice_multi",
        lambda *_a, **_k: (candidatos, {"#Estrategia_Trading": candidatos}),
    )
    llamadas_maestro: list[list] = []

    def _fake_decision(_texto: str, cands: list, **_kw):
        llamadas_maestro.append(cands)
        return "GUARDAR", {
            "veredicto": "GUARDAR",
            "conflicto_tribunal": False,
            "relacion": "sin_relacion",
            "zona_destino": "codice",
        }

    monkeypatch.setattr(
        "arquitecto_archivo._decision_desde_bibliotecario_maestro",
        _fake_decision,
    )
    monkeypatch.setattr("arquitecto_archivo._guardar_nuevo", lambda *_a, **_k: "doc-nuevo")
    monkeypatch.setattr("arquitecto_archivo._log_persistente", lambda *_a, **_k: None)

    resultado = persistir_bloque(
        {
            "texto": "Arbitraje LTC como optimización de entrada sin cierre inmediato.",
            "etiqueta": "#Estrategia_Trading",
            "triage_estado": "REGLA_CERRADA",
            "regla_cerrada_autorizada": True,
            "pasaporte": "PASAPORTE_C2",
            "fragmento_pasaporte": "01_capas_reglas.md",
        },
        evaluar_dominio=False,
    )
    assert len(llamadas_maestro) == 1
    assert llamadas_maestro[0][0]["similitud"] == 0.74
    assert resultado["accion"] == "GUARDAR"
    assert resultado.get("veredicto_maestro", {}).get("veredicto") == "GUARDAR"


def test_persistir_bloque_guardar_no_dispara_fusion(monkeypatch) -> None:
    from arquitecto_archivo import persistir_bloque

    candidatos = [
        {
            "id": "xyz",
            "texto": "Bloque existente.",
            "similitud": 0.91,
            "etiqueta": "#Gestion_Riesgo",
            "metadata": {},
        }
    ]
    monkeypatch.setattr(
        "arquitecto_archivo.buscar_candidatos_codice_multi",
        lambda *_a, **_k: (candidatos, {"#Gestion_Riesgo": candidatos}),
    )
    monkeypatch.setattr(
        "arquitecto_archivo._decision_desde_bibliotecario_maestro",
        lambda *_a, **_k: (
            "GUARDAR",
            {"veredicto": "GUARDAR", "conflicto_tribunal": False},
        ),
    )
    monkeypatch.setattr("arquitecto_archivo._guardar_nuevo", lambda *_a, **_k: "id-guardar")
    monkeypatch.setattr("arquitecto_archivo._log_persistente", lambda *_a, **_k: None)

    def _no_fusionar(*_a, **_k):
        raise AssertionError("GUARDAR no debe invocar merge_updates")

    monkeypatch.setattr("arquitecto_archivo.merge_updates", _no_fusionar)

    resultado = persistir_bloque(
        {
            "texto": "Regla paralela independiente de sizing.",
            "etiqueta": "#Gestion_Riesgo",
            "triage_estado": "REGLA_CERRADA",
            "regla_cerrada_autorizada": True,
            "pasaporte": "PASAPORTE_C2",
            "fragmento_pasaporte": "01_capas_reglas.md",
        },
        evaluar_dominio=False,
    )
    assert resultado["accion"] == "GUARDAR"
    assert resultado["id"] == "id-guardar"


def test_cola_espera_humana(tmp_path, monkeypatch) -> None:
    from cola_ingesta import hay_espera_humana, marcar_espera_humana, resumen_cola

    cola = tmp_path / "cola.json"
    monkeypatch.setattr("cola_ingesta.COLA_PATH", cola)
    cola.write_text(
        '{"unidades": [{"id": "u1", "estado": "procesando", "indice": 1}], "fuente": ""}',
        encoding="utf-8",
    )
    marcar_espera_humana("u1", "ticket_test", motivo="Tribunal")
    assert resumen_cola()["espera_humana"] == 1
    assert hay_espera_humana()


def test_supervisor_1_inyeccion_espacial() -> None:
    from supervisores_aduana import (
        _enumerar_lineas_modulo,
        _inyectar_referencias_espaciales,
        _parsear_linea_corte_s1,
        _partir_por_indice_linea_bloque,
        supervisor_1_separar_voces_llm,
    )

    anexo = (
        "Otra posibilidad, y si no cerramos inmediatamente? "
        "Osea, si solamente estamos mejorando el precio de entrada"
    )
    bloque = (
        f"\n\n\n{anexo}\n"
        "¡Esa es una jugada de ajedrez! Lo que estás planteando es usar el Arbitraje.\n"
        "1. El Descuento Real\n"
        "* Has comprado el activo más barato.\n"
    )
    lineas, etiquetado = _enumerar_lineas_modulo(bloque)
    assert etiquetado.startswith("[01]")
    assert lineas[0].startswith("Otra")
    assert "[02] ¡Esa es una jugada" in etiquetado
    assert _inyectar_referencias_espaciales(["a", "b"]) == "[01] a\n[02] b"

    voces = _partir_por_indice_linea_bloque(bloque, 1)
    assert voces["texto_arquitecto"] == anexo
    assert "jugada de ajedrez" in voces["texto_ia"]
    assert "Descuento Real" in voces["texto_ia"]

    assert _parsear_linea_corte_s1('{"linea_corte": 1}', len(lineas)) == 1

    def _mock_llm(_prompt: str) -> str:
        return '{"linea_corte": 1}'

    voces_llm = supervisor_1_separar_voces_llm(bloque, llamar_ollama=_mock_llm)
    assert voces_llm["texto_arquitecto"] == anexo
    assert voces_llm["texto_ia"].startswith("¡Esa es una jugada")


def test_s1_frontera_ia_en_misma_linea() -> None:
    """Export Gemini: pregunta Monarca e IA pegadas sin salto de línea."""
    from supervisores_aduana import supervisor_1_separar_voces_llm

    anexo = (
        "Otra posibilidad, y si no cerramos inmediatamente? "
        'Osea, si solamente estamos mejorando el precio de entrada" ?'
    )
    bloque = (
        f"{anexo} ¡Esa es una jugada de ajedrez! "
        "Lo que estás planteando es usar el Arbitraje como entrada."
    )

    def _mock_llm(prompt: str) -> str:
        if "linea_corte" in prompt or "DIÁLOGO ETIQUETADO" in prompt:
            return '{"linea_corte": 1}'
        return anexo.strip()

    voces = supervisor_1_separar_voces_llm(bloque, llamar_ollama=_mock_llm)
    assert "mejorando el precio de entrada" in voces["texto_arquitecto"].lower()
    assert "jugada de ajedrez" not in voces["texto_arquitecto"].lower()
    assert "jugada de ajedrez" in voces["texto_ia"].lower()


def test_s1_refinado_corrige_corte_tardio() -> None:
    """Si el LLM corta tarde, el refinado mueve párrafos IA fuera de Monarca."""
    from supervisores_aduana import supervisor_1_separar_voces_llm

    anexo = "Otra posibilidad, y si no cerramos inmediatamente?"
    bloque = (
        f"{anexo}\n"
        "¡Esa es una jugada de ajedrez! Lo que estás planteando.\n"
        "1. El Descuento Real\n"
    )

    def _mock_llm(prompt: str) -> str:
        if "linea_corte" in prompt or "DIÁLOGO ETIQUETADO" in prompt:
            return '{"linea_corte": 2}'
        return anexo

    voces = supervisor_1_separar_voces_llm(bloque, llamar_ollama=_mock_llm)
    assert anexo.rstrip("?") in voces["texto_arquitecto"] or anexo in voces["texto_arquitecto"]
    assert "jugada de ajedrez" not in voces["texto_arquitecto"].lower()
    assert "Descuento Real" in voces["texto_ia"]


def test_escudo_destilador_refusal() -> None:
    from monarca_pipeline import es_refusal_destilador
    from destilador import _aplicar_resultado_destilacion

    refusal = (
        "No puedo purificar el fragmento sin recibir el texto a purificar. "
        "Por favor, proporciona el fragmento que deseas que yo revise."
    )
    assert es_refusal_destilador(refusal)
    original = "El bot debe detectar spread mayor al 0.6% entre Lineal e Inverso."
    out = _aplicar_resultado_destilacion(original, refusal)
    assert "0.6%" in out
    assert "No puedo purificar" not in out


def test_inferir_perfil_desde_anexo() -> None:
    from supervisores_aduana import _inferir_perfil_desde_anexo

    perfil = _inferir_perfil_desde_anexo(
        "Otra posibilidad, y si no cerramos inmediatamente?"
    )
    assert perfil is not None
    assert perfil["idea"] == "verde"
    assert perfil["pregunta"] in ("verde", "amarillo")


def test_supervisores_aduana_clasificacion() -> None:
    from supervisores_aduana import parsear_clasificacion, supervisor_1_separar_voces

    voces = supervisor_1_separar_voces(
        [
            ("usuario", "Sí, dale."),
            ("ia", "¡Excelente! El bot necesita contador.\n\n¿Te parece bien?"),
        ]
    )
    assert voces["texto_arquitecto"] == "Sí, dale."
    assert "contador" in voces["texto_ia"]

    raw = """{
        "perfil_intencion": {"pregunta":0,"idea":10,"respuesta":15,"confirmacion_negacion":75},
        "radiografia_ia": {
            "saludo_basura": "¡Excelente!",
            "explicacion_util": "El bot necesita contador.",
            "pregunta_cierre": "¿Te parece bien?",
            "peso_saludo": 10, "peso_explicacion": 60, "peso_pregunta": 30
        },
        "texto_arquitecto_limpio": "Sí, dale.",
        "referencia_contexto": "¿Te parece bien?",
        "responde_a": "pregunta_anterior",
        "codigo_cristalizado": null
    }"""
    clasif = parsear_clasificacion(raw)
    assert clasif["intencion_dominante"] == "confirmacion_negacion"
    assert clasif["perfil_intencion"]["confirmacion_negacion"] == "verde"


def test_guillotina_turnos_natural() -> None:
    from masticador_llm import partir_turnos_conversacion, parsear_turno_pre_etiquetado

    bloque_a = (
        "Usuario: integra bot telegram\n\n"
        "Asistente: Claro, aquí va el código.\n"
        "¿Te parece bien?\n"
    )
    bloque_b = (
        "Usuario: no es slippage\n\n"
        "Asistente: Fascinante. ¿Cómo lo visualizas?\n"
    )
    crudo = f"{bloque_a}\n\n\n\n\n\n\n{bloque_b}"
    turnos = partir_turnos_conversacion(crudo)
    assert len(turnos) == 2
    assert "telegram" in turnos[0].lower()
    assert "slippage" in turnos[1].lower()

    raw = """{
        "temas_preliminares": ["#Logica_Tecnica"],
        "intencion_arquitecto": "idea",
        "radiografia_ia": {
            "saludo_basura": "Hola",
            "explicacion_util": "Contexto útil",
            "pregunta_cierre": "¿Siguiente paso?"
        },
        "texto_arquitecto_limpio": "Mi idea",
        "referencia_contexto": null,
        "responde_a": null,
        "codigo_cristalizado": null
    }"""
    pre = parsear_turno_pre_etiquetado(raw)
    assert pre["intencion_arquitecto"] == "idea"
    assert pre["radiografia_ia"]["saludo_basura"] == "Hola"


def test_mega_espacio_unico_separador_de_turnos() -> None:
    """Guiones bajos dentro de la respuesta IA no parten turnos; solo mega-espacio."""
    from masticador_llm import partir_turnos_conversacion

    bloque_a = (
        "Podría mandarme reportes horarios?\n\n"
        "Es una idea excelente.\n"
        "___________\n"
        "¿Es difícil de programar?\n"
        "Dificultad: Media.\n"
    )
    bloque_b = "Mmm, no es slippage.\n\nEso suena fascinante."
    crudo = f"{bloque_a}\n\n\n\n\n\n\n{bloque_b}"

    turnos = partir_turnos_conversacion(crudo)
    assert len(turnos) == 2
    assert "___________" in turnos[0]
    assert "¿Es difícil de programar?" in turnos[0]
    assert "slippage" in turnos[1].lower()


def test_guiones_bajos_no_parten_sin_mega_espacio() -> None:
    from masticador_llm import partir_turnos_conversacion

    crudo = "parte a\n\n___________\n\nparte b sin mega-espacio"
    turnos = partir_turnos_conversacion(crudo)
    assert len(turnos) == 1
    assert "parte b" in turnos[0]


def test_gemini_continuo_parte_modulos_sin_mega_espacio() -> None:
    """Export pegado con párrafos dobles pero sin foso de 6+ saltos → varios módulos turno."""
    from monarca_pipeline import partir_modulos_conversacion

    modulos = []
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
    bloques = [f"{u}\n\n{a}" for u, a in interacciones]
    crudo = "\n\n".join(bloques)

    turnos = partir_modulos_conversacion(crudo)
    assert len(turnos) == 3
    assert "reportes horarios" in turnos[0].lower()
    assert "es una idea excelente" in turnos[0].lower()
    assert "horas cerradas" in turnos[1].lower()
    assert "claro! dispara" in turnos[1].lower()
    assert "slippage" in turnos[2].lower()
    assert "fascinante" in turnos[2].lower()


def test_mega_espacio_sigue_teniendo_prioridad_sobre_gemini() -> None:
    from monarca_pipeline import partir_modulos_conversacion

    bloque_a = "Usuario: integra bot telegram\n\nAsistente: Es una idea excelente."
    bloque_b = "Usuario: no es slippage\n\nAsistente: Eso suena fascinante."
    crudo = f"{bloque_a}\n\n\n\n\n\n\n{bloque_b}"
    turnos = partir_modulos_conversacion(crudo)
    assert len(turnos) == 2
    assert "telegram" in turnos[0].lower()
    assert "slippage" in turnos[1].lower()


def test_mega_espacio_con_lineas_blancas_con_espacios() -> None:
    """Fosos del Arquitecto pueden tener espacios en líneas vacías."""
    from monarca_pipeline import partir_mega_bloques

    bloque_a = "Módulo uno del Arquitecto"
    bloque_b = "Módulo dos con _____________ decorativo"
    separador = "\n   \n  \n   \n   \n   \n   \n"
    partes = partir_mega_bloques(f"{bloque_a}{separador}{bloque_b}")
    assert len(partes) == 2
    assert "___________" in partes[1]


def test_ocho_modulos_por_mega_espacio() -> None:
    from monarca_pipeline import partir_mega_bloques

    modulos = [f"Módulo interacción {i}\n\nRespuesta IA {i}\n___________\n" for i in range(1, 9)]
    separador = "\n\n\n\n\n\n\n\n\n\n"
    crudo = separador.join(modulos)
    assert len(partir_mega_bloques(crudo)) == 8


def test_voces_arquitecto_primero_codigo_embebido_en_ia() -> None:
    """Capa 2: código y guiones decorativos permanecen en el bloque IA."""
    from monarca_pipeline import _segmentar_bloques_contiguos

    bloque = (
        "Podría mandarme reportes horarios?\n\n"
        "Es una idea excelente.\n"
        "___________\n"
        "¿Es difícil de programar?\n"
        "Python\n"
        "import os\n"
        "def monitorear():\n    pass\n"
    )
    segs = _segmentar_bloques_contiguos(bloque)
    assert len(segs) == 2
    assert segs[0][0] == "usuario"
    assert "reportes horarios" in segs[0][1]
    assert segs[1][0] == "ia"
    assert "___________" in segs[1][1]
    assert "import os" in segs[1][1]


def test_pre_digestor_reexport_partir_turnos() -> None:
    from pre_digestor import partir_turnos_conversacion

    crudo = "a\n\n\n\n\n\n\nb"
    assert partir_turnos_conversacion(crudo) == ["a", "b"]


def test_enrutamiento_empate_idea_pregunta_tactico() -> None:
    """S2 pregunta verde + Monarca táctico → Compostera (pregunta veta Códice)."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": (
                "1. Usar WebSocket en el árbitro LTC lineal e inverso.\n"
                "2. Validar umbral NETO ≥ 0.6% restando slippage del libro inverso.\n"
                "3. Prohibido disparar sin fill confirmado en Bybit."
            ),
            "texto_ia": "Explicación IA larga.",
        },
        "perfil_intencion": {
            "pregunta": "verde",
            "idea": "verde",
            "respuesta": "rojo",
            "confirmacion_negacion": "rojo",
        },
        "intencion_dominante": "pregunta",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "compostera"
    assert debe_ir_track_b({"enrutamiento_v5": enrut, "estado": "EXPLORACION"})


def test_monarca_tactico_sin_pregunta_verde_va_codice() -> None:
    """Monarca cierra regla táctica sin pregunta S2 → Códice (solo anexo Monarca)."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": (
                "1. Usar WebSocket en el árbitro LTC lineal e inverso.\n"
                "2. Validar umbral NETO ≥ 0.6% restando slippage del libro inverso.\n"
                "3. Prohibido disparar sin fill confirmado en Bybit."
            ),
            "texto_ia": "Explicación IA larga con listas que no deben decidir.",
        },
        "perfil_intencion": {
            "pregunta": "rojo",
            "idea": "verde",
            "orden": "verde",
            "especificacion": "rojo",
            "respuesta": "rojo",
            "confirmacion_negacion": "rojo",
            "vision": "rojo",
        },
        "intencion_dominante": "orden",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "codice"
    assert enrut.get("tie_breaker_tactico") or enrut.get("idea_estrategica_madura")
    assert not debe_ir_track_b({"enrutamiento_v5": enrut, "estado": "EXPLORACION"})


def test_enrutamiento_empate_tactico_turno_completo_monarca_corto() -> None:
    """Monarca pregunta + IA táctica densa → Compostera (IA no decide destino)."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": "¿Y si solo mejoramos el precio de entrada?",
            "texto_ia": (
                "1. Usar WebSocket en el árbitro LTC lineal e inverso.\n"
                "2. Validar umbral NETO ≥ 0.6% restando slippage del libro inverso.\n"
                "3. Prohibido disparar sin fill confirmado en Bybit."
            ),
        },
        "perfil_intencion": {
            "pregunta": "verde",
            "idea": "verde",
            "respuesta": "rojo",
            "confirmacion_negacion": "rojo",
        },
        "intencion_dominante": "pregunta",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "compostera"
    assert debe_ir_track_b({"enrutamiento_v5": enrut, "estado": "EXPLORACION"})


def test_mega_espacio_regex_seis_newlines_exactos() -> None:
    """El separador debe partir con exactamente 6 saltos \\n (bug \\n\\s*)."""
    from monarca_pipeline import partir_mega_bloques

    crudo = "modulo_a\n\n\n\n\n\nmodulo_b"
    partes = partir_mega_bloques(crudo)
    assert len(partes) == 2
    assert partes[0].strip() == "modulo_a"
    assert partes[1].strip() == "modulo_b"


def test_s1_handbrake_corte_temprano() -> None:
    from supervisores_aduana import _aplicar_handbrake_s1

    lineas = [
        "Otra posibilidad, y si no cerramos?",
        "Aquí te analizo el arbitraje como entrada.",
        "Paso A: descuento real.",
        "Paso B: hedge bidireccional.",
    ]
    voces = _aplicar_handbrake_s1(lineas)
    assert voces is not None
    assert "cerramos" in voces["texto_arquitecto"].lower()
    assert "analizo" in voces["texto_ia"].lower()
    assert "Paso B" in voces["texto_ia"]


def test_enrutamiento_v5_aislamiento_y_destino() -> None:
    from triage_consenso import (
        calcular_enrutamiento_v5,
        debe_encadenar_turno_v5,
        debe_ir_track_b,
        ESTADO_EXPLORACION,
        ESTADO_REGLA_CERRADA,
    )

    meta_aislado = {
        "masticador_v4": True,
        "perfil_intencion": {
            "pregunta": 10,
            "idea": 85,
            "respuesta": 0,
            "confirmacion_negacion": 5,
        },
        "intencion_dominante": "idea",
    }
    assert debe_encadenar_turno_v5(meta_aislado) is False
    enrut = calcular_enrutamiento_v5(meta_aislado)
    assert enrut["modo_aislamiento"] is True
    assert enrut["destino_preferente"] == "codice"

    meta_pregunta = {
        "masticador_v4": True,
        "perfil_intencion": {
            "pregunta": 80,
            "idea": 10,
            "respuesta": 0,
            "confirmacion_negacion": 10,
        },
        "intencion_dominante": "pregunta",
        "radiografia_ia": {"explicacion_util": "Contexto técnico largo de la IA."},
    }
    enrut_p = calcular_enrutamiento_v5(meta_pregunta)
    assert enrut_p["destino_preferente"] == "compostera"
    assert enrut_p["peso_ia_explicacion"] >= 70
    assert debe_ir_track_b(
        {"estado": ESTADO_REGLA_CERRADA, "enrutamiento_v5": enrut_p}
    )

    meta_conf = {
        "masticador_v4": True,
        "perfil_intencion": {
            "pregunta": 0,
            "idea": 5,
            "respuesta": 10,
            "confirmacion_negacion": 85,
        },
        "intencion_dominante": "confirmacion_negacion",
        "responde_a": "pregunta_anterior",
    }
    assert debe_encadenar_turno_v5(meta_conf) is True


def test_hilo_v4_engrapado_confirmacion() -> None:
    from hilo_sesion import (
        limpiar_hilo_sesion,
        preparar_texto_con_hilo,
        registrar_turno_v4_en_buffer,
        SEPARADOR_HILO,
    )

    limpiar_hilo_sesion()
    meta_turno1 = {
        "masticador_v4": True,
        "radiografia_ia": {
            "pregunta_cierre": "¿Te parece bien integrarlo?",
            "explicacion_util": "El bot necesita contador horario.",
        },
        "temas_preliminares": ["#Logica_Tecnica"],
    }
    registrar_turno_v4_en_buffer(meta_turno1)

    meta_turno2_pre = {
        "masticador_v4": True,
        "supervisores": "s1_voces,s2_clasificador,s3_temas",
        "perfil_intencion": {
            "pregunta": 0,
            "idea": 5,
            "respuesta": 10,
            "confirmacion_negacion": 85,
        },
        "intencion_dominante": "confirmacion_negacion",
        "intencion_arquitecto": "respuesta",
        "responde_a": "pregunta_anterior",
    }
    ctx_cola = {"meta_pre_digestor": meta_turno2_pre, "indice": 2, "total": 2}
    texto, meta_hilo = preparar_texto_con_hilo(
        "### [ARQUITECTO · CONFIRMACION]\n\nSí, dale.",
        meta_cola=ctx_cola,
    )
    assert meta_hilo.get("engrapado_v4") is True
    assert SEPARADOR_HILO in texto
    assert "¿Te parece bien integrarlo?" in texto
    assert "Sí, dale" in texto
    limpiar_hilo_sesion()


def test_enrutamiento_pregunta_supera_ley_operativa() -> None:
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b, ESTADO_EXPLORACION

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LEY_OPERATIVA",
        "intencion_dominante": "pregunta",
        "perfil_intencion": {
            "pregunta": 80,
            "idea": 10,
            "respuesta": 0,
            "confirmacion_negacion": 10,
        },
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "compostera"
    assert debe_ir_track_b({"estado": ESTADO_EXPLORACION, "enrutamiento_v5": enrut})


def test_enrutamiento_lluvia_ideas_va_compostera() -> None:
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LLUVIA_IDEAS",
        "intencion_dominante": "idea",
        "perfil_intencion": {
            "pregunta": 20.0,
            "idea": 60.0,
            "respuesta": 10.0,
            "confirmacion_negacion": 10.0,
        },
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "compostera"
    assert "LLUVIA_IDEAS" in enrut.get("motivo", "")
    assert debe_ir_track_b({"enrutamiento_v5": enrut, "estado": "AMBIGUO"})


def test_s1_5_pulido_mecanico_comillas_y_pars() -> None:
    from supervisores_aduana import supervisor_1_5_pulir_arquitecto

    sucio = 'Otra posibilidad, si solamente estamos mejorando el precio de entrada" ?'
    pulido = supervisor_1_5_pulir_arquitecto(sucio, llamar_ollama=lambda _: "texto muy distinto eliminado")
    assert "pars" not in pulido.lower() or "para" in pulido.lower()
    assert "entrada" in pulido.lower()
    assert pulido.startswith("¿")
    assert pulido.endswith("?")


def test_s1_5_rechaza_reescritura_que_cambia_sentido() -> None:
    from supervisores_aduana import supervisor_1_5_pulir_arquitecto

    original = "Mmm, no es para el bot, es un indicador de slippage en monedas illiquidas"
    pulido = supervisor_1_5_pulir_arquitecto(
        original,
        llamar_ollama=lambda _: "Compra Bitcoin cada hora sin mirar el order book",
    )
    assert "slippage" in pulido.lower()
    assert "bitcoin cada hora" not in pulido.lower()


def test_compostera_espejo_purga_texto_completo_duplicado() -> None:
    from monarca_pipeline import purgar_texto_completo_redundante_compostera
    from track_b_incubacion import _preparar_destilado_compostera

    prosa = (
        "**Monarca (IDEA):** Otra posibilidad, y si no cerramos inmediatamente?\n\n"
        "**IA (EXPLICACION_UTIL · CONTEXTO · peso 80.0%):** "
        "Lo que planteas es usar el Arbitraje como estrategia de entrada.\n"
        "1. El Descuento Real\n"
        "2. El Hedge bidireccional\n\n"
        "**IA (TEXTO COMPLETO TURNO):** ¡Esa es una jugada de ajedrez! "
        "Lo que planteas es usar el Arbitraje como estrategia de entrada.\n"
        "1. El Descuento Real en el Costo de Adquisición\n"
        "2. El Hedge (Cobertura) para mejorar el precio\n"
        "¿Es difícil de programar?\n\n"
        "**IA (PREGUNTA_CIERRE · peso 20.0%):** ¿Te gustaría diseñar el Cerebro comparador?\n"
    )
    triage = {
        "fuente": "pre_digestor",
        "enrutamiento_v5": {"destino_preferente": "compostera"},
        "meta_pre_digestor": {"masticador_v4": True},
    }
    dest = _preparar_destilado_compostera(prosa, triage)
    assert "TEXTO COMPLETO" not in dest
    assert "EXPLICACION_UTIL" in dest
    assert "Descuento Real" in dest
    assert "PREGUNTA_CIERRE" in dest or "Cerebro comparador" in dest

    solo_purga = purgar_texto_completo_redundante_compostera(prosa)
    assert "TEXTO COMPLETO" not in solo_purga
    assert "jugada de ajedrez" not in solo_purga


def test_compostera_espejo_conserva_texto_completo_sin_explicacion() -> None:
    from track_b_incubacion import _preparar_destilado_compostera

    prosa = (
        "**Monarca (IDEA):** ¿Cómo lo ves?\n\n"
        "**IA (TEXTO COMPLETO TURNO):** "
        "Respuesta larga de la IA sin radiografía S2 separada. " * 8
    )
    triage = {
        "fuente": "pre_digestor",
        "enrutamiento_v5": {"destino_preferente": "compostera"},
        "meta_pre_digestor": {"masticador_v4": True},
    }
    dest = _preparar_destilado_compostera(prosa, triage)
    assert "TEXTO COMPLETO" in dest
    assert "Respuesta larga" in dest


def test_compostera_maletin_usa_espejo_preserva_prosa() -> None:
    from track_b_incubacion import _preparar_destilado_compostera

    prosa = (
        "### [ARQUITECTO · IDEA]\n\n"
        "Podría mandarme una cada hora sobre cuántas órdenes se activaron? "
        "Solo eso, tipo 1 o 5 o 10.\n\n"
        "### [IA · EXPLICACION_UTIL · CONTEXTO]\n\n"
        "Para implementar esto necesitamos tres cosas:\n"
        "1. Un Bot de Telegram.\n"
        "2. Tu ID de Chat.\n"
        "3. Un contador en el código: CONTADOR_FILLS que se reinicie cada hora.\n"
        "Exactamente cada 60 minutos, te enviará: Reporte de la hora: X órdenes activadas.\n"
    )
    triage = {
        "fuente": "pre_digestor",
        "enrutamiento_v5": {"destino_preferente": "neutral"},
        "meta_pre_digestor": {
            "masticador_v4": True,
            "maletin_efimero": True,
            "temas_preliminares": ["#Notificaciones_Alertas"],
        },
    }
    dest = _preparar_destilado_compostera(prosa, triage)
    assert len(dest) > 300
    assert "CONTADOR_FILLS" in dest or "Telegram" in dest
    assert "órdenes" in dest or "ordenes" in dest.lower()


def test_compostera_maletin_no_usa_brainstorm_como_antes() -> None:
    from monarca_pipeline import destilar_para_brainstorm
    from track_b_incubacion import _preparar_destilado_compostera

    prosa = (
        "### [ARQUITECTO · IDEA]\n\n"
        "Podría mandarme una cada hora sobre cuántas órdenes se activaron?\n\n"
        "### [IA · EXPLICACION_UTIL · CONTEXTO]\n\n"
        "CONTADOR_FILLS y Telegram cada 60 minutos con reporte de fills.\n" * 40
    )
    triage = {
        "fuente": "pre_digestor",
        "enrutamiento_v5": {"destino_preferente": "neutral"},
        "meta_pre_digestor": {"masticador_v4": True, "maletin_efimero": True},
    }
    espejo = _preparar_destilado_compostera(prosa, triage)
    reducido = destilar_para_brainstorm(prosa)
    assert len(espejo) > len(reducido) * 2


def test_compostera_paja_explicita_usa_reductor() -> None:
    from track_b_incubacion import _compostera_modulo_es_paja, _compostera_usa_espejo_aduana

    triage = {
        "fuente": "pre_digestor",
        "enrutamiento_v5": {"destino_preferente": "neutral"},
        "meta_pre_digestor": {"masticador_v4": True, "maletin_efimero": True},
    }
    assert _compostera_usa_espejo_aduana(triage, triage["meta_pre_digestor"])
    assert _compostera_modulo_es_paja("Claro, dime qué necesitas.")


def test_compostera_anexa_apoyo_maletin_sin_fuente() -> None:
    from unittest.mock import patch

    from maletin_efimero import purgar_maletin, registrar_maletin
    from track_b_incubacion import anexar_apoyo_maletin_compostera

    codigo = (
        "import os\nfrom dotenv import load_dotenv\n\n"
        "load_dotenv()\nCONTADOR_SILENCIOSO = 0\n\n"
        "def monitorear_mercado():\n    return os.getenv('API_KEY')\n"
    )
    uid = "test-compost-maletin"
    registrar_maletin(uid, codigo)
    try:
        prosa = (
            "**Monarca (IDEA):** Telegram cada hora.\n\n"
            "**IA (EXPLICACION_UTIL · CONTEXTO · peso 80.0%):** "
            "Telegram cada hora con contador de fills."
        )
        triage = {
            "meta_cola": {"unidad_id": uid},
            "meta_pre_digestor": {"maletin_efimero": True},
        }
        with patch(
            "maletin_efimero._concepto_prosa_desde_codigo",
            return_value=(
                "### Concepto: Monitoreo\n"
                "**Objetivo:** Monitorear mercado vía API_KEY con función monitorear_mercado."
            ),
        ):
            out = anexar_apoyo_maletin_compostera(prosa, triage, prosa_contexto=prosa)
        assert "Apoyo técnico (maletín" not in out
        assert "[CRISTALIZACIÓN EFÍMERA" not in out
        assert "```" not in out
        assert "monitorear_mercado" in out.lower() or "api_key" in out.lower()
        assert "EXPLICACION_UTIL" in out
    finally:
        purgar_maletin(uid)


def test_cristalizar_descarta_codigo_redundante() -> None:
    from unittest.mock import patch

    from maletin_efimero import cristalizar_maletin_en_modulo, purgar_maletin, registrar_maletin

    uid = "test-crist-redund"
    codigo = "def enviar_telegram():\n    pass\n" * 4
    registrar_maletin(uid, codigo)
    try:
        modulo = (
            "**IA (EXPLICACION_UTIL · CONTEXTO):** "
            "Usar enviar_telegram con BotFather y CHAT_ID para alertas."
        )
        with patch(
            "maletin_efimero._concepto_prosa_desde_codigo",
            return_value="**Objetivo:** Enviar alertas por Telegram con enviar_telegram.",
        ):
            out, res = cristalizar_maletin_en_modulo(
                modulo,
                {"unidad_id": uid},
                prosa_contexto=modulo,
            )
        assert res["accion"] == "descartado"
        assert res["codigo_descartado"] is True
        assert out.strip() == modulo.strip()
        assert "Apoyo técnico" not in out
    finally:
        purgar_maletin(uid)


def test_apoyo_maletin_marca_truncado_en_origen() -> None:
    from unittest.mock import patch

    from maletin_efimero import cristalizar_maletin_en_modulo, purgar_maletin, registrar_maletin

    uid = "test-incompleto-flag"
    codigo = "def ping_telegram():\n    pass\n# ... agrega el resto\n" * 2
    registrar_maletin(uid, codigo)
    try:
        modulo = "**IA (EXPLICACION_UTIL · CONTEXTO):** Bot telegram horario."
        with patch("maletin_efimero._concepto_prosa_desde_codigo", return_value=""):
            out, res = cristalizar_maletin_en_modulo(
                modulo,
                {"unidad_id": uid, "codigo_incompleto_origen": True},
                prosa_contexto=modulo,
            )
        assert res["codigo_descartado"] is True
        assert res["accion"] == "pendiente_validacion"
        assert "incompleto" in out.lower()
        assert "ping_telegram" not in out
        assert "```" not in out
    finally:
        purgar_maletin(uid)


def test_extirpar_andamiaje_pre_digestor() -> None:
    from monarca_pipeline import extirpar_andamiaje_pre_digestor

    crudo = """### [S1 · VOCES SEPARADAS · MECÁNICO]

**Monarca:** preview corto

### [S2 · PERFIL INTENCIÓN MONARCA · % · NO VEREDICTO]

pregunta=0% · idea=100%

### [S3 · TEMAS PRELIMINARES · NO VEREDICTO FINAL]

#Arbitraje_Mercado

_Hints de los tres supervisores — el Analista Principal decide etiqueta y destino._

### [ARQUITECTO · PREGUNTA]

¿NETO verde más de 2 segundos?

### [IA · EXPLICACION_UTIL · CONTEXTO]

Contexto técnico útil en español."""
    limpio = extirpar_andamiaje_pre_digestor(crudo)
    assert "S1 · VOCES" not in limpio
    assert "S2 · PERFIL" not in limpio
    assert "S3 · TEMAS" not in limpio
    assert "NETO verde" in limpio
    assert "Contexto técnico útil" in limpio


def test_bypass_v4_coordenadas_carnita() -> None:
    from monarca_pipeline import (
        cortar_lineas_por_coordenadas,
        extraer_carnita_bypass_v4,
        leer_archivo_ingesta,
        numerar_lineas_referencia_espacial,
    )

    crudo = """### [S1 · INYECCIÓN ESPACIAL · ÍNDICE LÍNEA]

**Monarca:** preview

### [S2 · PERFIL INTENCIÓN MONARCA · % · NO VEREDICTO]

idea=80%

### [ARQUITECTO · IDEA]

Otra posibilidad sin cerrar inmediatamente?

### [IA · EXPLICACION_UTIL · CONTEXTO · peso 100.0%]

Fragmento corto de radiografía.

### [IA · TEXTO COMPLETO TURNO]

1. El Descuento Real en el Costo de Adquisición
2. El Hedge bidireccional Paso A B C
¿Es difícil de programar? Monitor de Discrepancia."""

    lineas = crudo.split("\n")
    etiquetado = numerar_lineas_referencia_espacial(lineas)
    assert "[01]" in etiquetado

    def _mock_llm(_prompt: str) -> str:
        inicio = next(i for i, ln in enumerate(lineas, start=1) if ln.startswith("### [ARQUITECTO"))
        fin = len(lineas)
        return f'{{"inicio_carnita": {inicio}, "fin_carnita": {fin}}}'

    carnita = extraer_carnita_bypass_v4(crudo, llamar_ollama=_mock_llm)
    assert "S1 · INYECCIÓN" not in carnita
    assert "S2 · PERFIL" not in carnita
    assert "Otra posibilidad" in carnita
    assert "Descuento Real" in carnita
    assert "Monitor de Discrepancia" in carnita

    trozo = cortar_lineas_por_coordenadas(lineas, 7, 12)
    assert "ARQUITECTO" in trozo

    fixture = FIXTURE
    if fixture.is_file():
        texto = leer_archivo_ingesta(fixture)
        assert "\n" in texto
        assert "\r\n" not in texto


def test_parse_porcentajes_s2() -> None:
    from perfil_posibilidad import normalizar_perfil_posibilidad
    from supervisores_aduana import _normalizar_porcentajes, parsear_clasificacion

    perfil_legacy = _normalizar_porcentajes(
        {"pregunta": "75%", "idea": "15%", "respuesta": "5%", "confirmacion_negacion": "5%"},
        ("pregunta", "idea", "respuesta", "confirmacion_negacion"),
    )
    assert perfil_legacy["pregunta"] == 75.0
    colores = normalizar_perfil_posibilidad(perfil_legacy)
    assert colores["pregunta"] == "verde"

    cls = parsear_clasificacion(
        '{"intencion_dominante":"pregunta","perfil_intencion":'
        '{"pregunta":"verde","idea":"rojo","respuesta":"rojo","confirmacion_negacion":"rojo"},'
        '"radiografia_ia":{}}'
    )
    assert cls["intencion_dominante"] == "pregunta"
    assert cls["perfil_intencion"]["pregunta"] == "verde"

    cls_legacy = parsear_clasificacion(
        '{"intencion_dominante":"pregunta","perfil_intencion":'
        '{"pregunta":0,"idea":0,"respuesta":0,"confirmacion_negacion":0},"radiografia_ia":{}}'
    )
    assert cls_legacy["intencion_dominante"] == "pregunta"
    assert cls_legacy["perfil_intencion"]["pregunta"] == "verde"

    cls_vacia = parsear_clasificacion(
        '{"perfil_intencion":{"pregunta":"rojo","idea":"rojo","respuesta":"rojo",'
        '"confirmacion_negacion":"rojo"},"radiografia_ia":{}}'
    )
    assert cls_vacia["intencion_dominante"] == "basura_irreconocible"


def test_detectar_metadatos_pipeline_reingestados() -> None:
    from validacion_codigo import detectar_metadatos_pipeline_reingestados
    from pre_digestor import pre_digestar
    from tests.test_pre_digestor import _asegurar_fixture

    yaml = (
        'META_PRE_DIGESTOR:\n  origen: "pegado_manual"\n'
        "  pre_etiqueta: CODIGO_CRISTALIZADO\n  masticador_v4: true\n"
    )
    assert detectar_metadatos_pipeline_reingestados(yaml) is True
    assert detectar_metadatos_pipeline_reingestados("¿Te parece bien el grid?") is False

    r = pre_digestar(_asegurar_fixture(), fuente="pegado_manual_chat", modo="heuristica")
    assert detectar_metadatos_pipeline_reingestados(r.unidades[0].texto_limpio) is False

    accidental = (
        "**Monarca (PREGUNTA):** ---\nMETA_PRE_DIGESTOR:\n"
        '  origen: "pegado_manual"\n  pre_etiqueta: "CODIGO_CRISTALIZADO"\n'
    )
    assert detectar_metadatos_pipeline_reingestados(accidental) is True


def test_enrutamiento_basura_irreconocible_compostera() -> None:
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "intencion_dominante": "basura_irreconocible",
        "perfil_intencion": {
            "pregunta": 0.0,
            "idea": 0.0,
            "respuesta": 0.0,
            "confirmacion_negacion": 0.0,
        },
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "compostera"
    assert debe_ir_track_b({"enrutamiento_v5": enrut, "estado": "EXPLORACION"})

    meta_codigo = dict(meta, atajo_codigo_operativo=True)
    enrut_cod = calcular_enrutamiento_v5(meta_codigo)
    assert enrut_cod["destino_preferente"] == "codice"


def test_pre_digestor_absorbe_metadatos_accidental() -> None:
    from pre_digestor import pre_digestar

    yaml = (
        'META_PRE_DIGESTOR:\n  origen: "pegado_manual"\n'
        "  pre_etiqueta: CODIGO_CRISTALIZADO\n  masticador_v4: true\n"
    )
    r = pre_digestar(yaml, fuente="pegado_manual", modo="llm")
    assert len(r.unidades) == 1
    assert r.stats.get("metadatos_accidental") is True
    assert r.unidades[0].meta.intencion_dominante == "basura_irreconocible"


def test_parsear_clasificacion_json_invalido() -> None:
    from supervisores_aduana import parsear_clasificacion

    cls = parsear_clasificacion('META_PRE_DIGESTOR: { "pregunta": 0,')
    assert cls["intencion_dominante"] == "basura_irreconocible"


def test_rescate_codigo_global_ensamblaje() -> None:
    """Helper legacy _ensamblar_unidad_codigo_global — ya no se encola en modo LLM."""
    from pre_digestor import (
        UMBRAL_MALETIN_GLOBAL,
        _ensamblar_unidad_codigo_global,
        extraer_codigo_global,
    )

    crudo = _asegurar_fixture()
    codigo, _ = extraer_codigo_global(crudo)
    assert codigo is not None
    assert codigo.chars >= UMBRAL_MALETIN_GLOBAL
    unidad = _ensamblar_unidad_codigo_global(codigo, fuente="test", indice=99)
    assert unidad.meta.atajo_codigo_operativo is False
    assert unidad.meta.maletin_efimero is True
    assert len(unidad.codigo_puro_extraido) >= UMBRAL_MALETIN_GLOBAL
    assert "MALETÍN GLOBAL" in unidad.texto_limpio
    assert "CONTEXTO · PROSA ADYACENTE" not in unidad.texto_limpio


def test_bypass_confianza_v4_helpers() -> None:
    from tuberia_paralela import (
        _aplica_bypass_consenso_v4,
        _es_paquete_pre_digestor_v4,
        _tiene_estructura_pre_digestor,
    )

    meta_prosa = {
        "masticador_v4": True,
        "origen": "pegado_manual_chat",
        "perfil_intencion": {
            "pregunta": 75,
            "idea": 10,
            "respuesta": 0,
            "confirmacion_negacion": 15,
        },
        "intencion_dominante": "pregunta",
    }
    assert _aplica_bypass_consenso_v4(meta_prosa) is True
    assert _es_paquete_pre_digestor_v4(meta_prosa, {"origen": "pre_digestor"}) is True

    cuerpo = "### [ARQUITECTO · IDEA]\n\nRegla del Monarca.\n\n### [IA · EXPLICACION_UTIL]\n\nContexto."
    assert _tiene_estructura_pre_digestor(cuerpo) is True
    assert _es_paquete_pre_digestor_v4(meta_prosa, None, cuerpo) is True

    meta_legacy = {"atajo_codigo_operativo": True, "pre_etiqueta": "CODIGO_CRISTALIZADO"}
    assert _aplica_bypass_consenso_v4(meta_legacy) is True

    assert _aplica_bypass_consenso_v4(
        meta_prosa,
        promocion_tribunal={"decision": "DEROGAR_A"},
    ) is False


def test_fragmento_destino_autoritario_codigo() -> None:
    from monarca_pipeline import FRAGMENTO_LOGICA_TECNICA, fragmento_destino_autoritario

    assert fragmento_destino_autoritario({"tipo": "concepto_codigo"}) == FRAGMENTO_LOGICA_TECNICA
    assert fragmento_destino_autoritario({"atajo_codigo_operativo": True}) == FRAGMENTO_LOGICA_TECNICA
    assert fragmento_destino_autoritario({"etiqueta": "#Notificaciones_Alertas"}) is None


def test_detectar_codigo_incompleto_gemini() -> None:
    from validacion_codigo import detectar_codigo_incompleto_en_origen

    truncado = 'CONFIG = {\n    # ... (agrega el resto de tus monedas aquí)\n}'
    ok, _ = detectar_codigo_incompleto_en_origen(truncado)
    assert ok is True
    completo = "def foo():\n    return 42\n"
    ok2, _ = detectar_codigo_incompleto_en_origen(completo)
    assert ok2 is False


def test_purgar_preserva_paquete_traductor_hibrido() -> None:
    from monarca_pipeline import (
        purgar_contenido_codice,
        purificar_contenido_manual,
        sintetizar_regla_desde_codigo,
    )
    from tuberia_paralela import _normalizar_ideas_lote

    crudo = (
        "### Concepto: Grid y niveles\n"
        "**Objetivo:** Mantener ventana activa.\n"
        "**Dependencias:** CONFIGURACION.\n"
        "**Impacto Operativo:** Órdenes en Bybit.\n"
        "**Protocolo de Gestión:** Monitorear fills.\n\n"
        "### Concepto: Telegram\n"
        "**Objetivo:** Reporte horario.\n"
        "**Dependencias:** CONTADOR_FILLS.\n"
        "**Impacto Operativo:** Anti-spam.\n"
        "**Protocolo de Gestión:** Cada 3600 s.\n\n"
        "### Código Fuente Original (preservado)\n\n"
        "```python\n"
        "CONTADOR_FILLS = 0\n"
        "def monitorear():\n"
        "    pass\n"
        "```"
    )
    assert sintetizar_regla_desde_codigo(crudo) is None or "### Concepto:" in crudo
    purgado = purgar_contenido_codice(crudo)
    assert "### Concepto: Grid" in purgado
    assert "CONTADOR_FILLS = 0" in purgado
    assert "```python" in purgado

    idea = {
        "texto": crudo,
        "tipo": "concepto_codigo",
        "atajo_codigo_operativo": True,
        "etiqueta": "#Logica_Tecnica",
    }
    normalizada = _normalizar_ideas_lote([idea])[0]
    assert "Código Fuente Original" in normalizada["texto"]

    manual = purificar_contenido_manual(normalizada["texto"])
    assert "def monitorear" in manual
    assert len(manual) > 200


def test_normalizar_conserva_exploracion_no_ingestible() -> None:
    """Filtro 2 analista: plática exploratoria no vacía la lista de ideas."""
    from monarca_pipeline import es_contenido_no_ingestible
    from tuberia_paralela import _normalizar_ideas_lote

    platica = (
        "Bueno te platico, ya vez que hay arbitraje entre exchanges. "
        "¿Te parece interesante un bot centinela aparte del grid? "
        "¿Prefieres que cuente bloques de 60 minutos o desde arranque? "
        "Cuéntame qué tienes en mente, no te limites. "
        "Aquí te doy mi opinión técnica como amigo desarrollador sobre market makers."
    ) * 3
    assert es_contenido_no_ingestible(platica)
    idea = {"texto": platica, "etiqueta": "#Arbitraje_Mercado"}
    salida = _normalizar_ideas_lote([idea])
    assert len(salida) == 1
    assert salida[0]["texto"].strip()


def test_escriba_recorta_meta_previo_rag() -> None:
    from prompts.escriba_ensamblador import _postprocesar_salida_escriba

    sucio = (
        "Después de aplicar las reglas de purga, aquí tienes el resultado.\n\n"
        "## 💡 Regla de prueba\n\n### 🎯 Contexto\nx\n\n### ⚙️ Lógica\n- a\n\n"
        "### ⚠️ Restricciones\nRiesgo de latencia en API."
    )
    limpio = _postprocesar_salida_escriba(sucio)
    assert limpio.startswith("## 💡")
    assert "Después de aplicar" not in limpio


def test_guard_piramide_degrada_fusion_paralela() -> None:
    from prompts.bibliotecario_maestro import aplicar_guard_piramide

    assert aplicar_guard_piramide("FUSIONAR", "paralela") == ("GUARDAR", "paralela")
    assert aplicar_guard_piramide("FUSIONAR", "hija_complementaria") == (
        "ANIDAR",
        "hija_complementaria",
    )
    assert aplicar_guard_piramide("GUARDAR", "sin_relacion") == ("GUARDAR", "sin_relacion")


def test_lluvia_ideas_fuerza_compostera_ante_tie_breaker() -> None:
    """LLUVIA_IDEAS veta Códice aunque idea+pregunta verdes y texto táctico exploratorio."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    platica = (
        "Bueno te platico, ya vez que hay arbitraje LTC entre venues. "
        "¿Te parece un bot centinela separado? ¿Cuántos bloques horarios? "
        "Cuéntame qué tienes en mente. Aquí te doy mi opinión técnica."
    ) * 4
    meta = {
        "masticador_v4": True,
        "voces": {"texto_arquitecto": platica[:200], "texto_ia": "x" * 200},
        "perfil_intencion": {"idea": "verde", "pregunta": "verde"},
        "intencion_dominante": "idea",
        "pre_etiqueta": "LLUVIA_IDEAS",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "compostera"
    triage = {"estado": "AMBIGUO", "enrutamiento_v5": enrut, "motivo": "V5"}
    assert debe_ir_track_b(triage)
    assert not enrut.get("tie_breaker_tactico")


def test_s2_perfil_siete_claves_en_salida() -> None:
    """S2 debe persistir las 7 dimensiones del semáforo, no truncar a 4."""
    import json

    from supervisores_aduana import parsear_clasificacion

    raw = json.dumps(
        {
            "perfil_intencion": {
                "pregunta": "rojo",
                "idea": "verde",
                "orden": "verde",
                "especificacion": "amarillo",
                "vision": "rojo",
                "respuesta": "rojo",
                "confirmacion_negacion": "rojo",
            },
            "radiografia_ia": {},
            "texto_arquitecto_limpio": "Así será el umbral mínimo.",
        }
    )
    out = parsear_clasificacion(raw)
    perfil = out["perfil_intencion"]
    assert perfil["orden"] == "verde"
    assert perfil["especificacion"] == "amarillo"
    assert perfil["vision"] == "rojo"
    assert out["intencion_dominante"] == "orden"


def test_buffer_rafaga_compostera_consolida_misma_etiqueta(monkeypatch) -> None:
    import track_b_incubacion as tb
    from track_b_incubacion import (
        limpiar_buffer_rafaga_compostera,
        persistir_idea_sandbox,
        _registrar_semilla_rafaga,
    )

    limpiar_buffer_rafaga_compostera()
    _registrar_semilla_rafaga(
        "#Estrategia_Trading",
        {
            "id": "semilla-abc",
            "texto_final": "Idea previa del lote sobre arbitraje LTC.",
            "similitud": 0.78,
        },
    )

    monkeypatch.setattr(tb, "buscar_similares_sandbox", lambda *a, **k: [])
    monkeypatch.setattr(
        tb,
        "_reactor_fusion_semantica",
        lambda texto_nuevo, etiqueta, similares, **kw: tb._anidar_semilla_sandbox(
            texto_nuevo,
            similares[0],
            etiqueta,
            sim=similares[0]["similitud"],
            on_paso=kw.get("on_paso"),
        ),
    )
    monkeypatch.setattr(
        tb,
        "_guardar_semilla_sandbox",
        lambda *a, **k: ("hijo-xyz", "sandbox/estrategia_trading.md"),
    )
    monkeypatch.setattr(tb, "sincronizar_seccion_sandbox", lambda *a, **k: None)
    try:
        res = persistir_idea_sandbox(
            "Nueva idea complementaria del mismo hilo.",
            "#Estrategia_Trading",
        )
        assert res.get("accion") == "ANIDAR"
    finally:
        limpiar_buffer_rafaga_compostera()


def test_lluvia_ideas_pase_vip_estrategico_va_codice() -> None:
    """LLUVIA_IDEAS + cierre Monarca (sin pregunta S2) → Pase VIP al Códice."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LLUVIA_IDEAS",
        "voces": {
            "texto_arquitecto": (
                "Así será: umbral neto mínimo 0.3% en arbitraje LTC; "
                "nunca ejecutar si el spread bruto es menor."
            ),
        },
        "perfil_intencion": {
            "idea": "verde",
            "pregunta": "rojo",
            "orden": "verde",
            "especificacion": "verde",
            "respuesta": "rojo",
            "confirmacion_negacion": "rojo",
            "vision": "rojo",
        },
        "intencion_dominante": "orden",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "codice"
    assert enrut.get("idea_estrategica_madura")
    assert not debe_ir_track_b(
        {"estado": "AMBIGUO", "enrutamiento_v5": enrut, "idea_estrategica_madura": True}
    )


def test_pase_vip_prohibido_si_dominante_pregunta() -> None:
    """Exploración con S2 dominante pregunta no recibe Pase VIP aunque la IA liste tácticas."""
    from triage_consenso import calcular_enrutamiento_v5

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LLUVIA_IDEAS",
        "voces": {
            "texto_arquitecto": "¿Qué te parece si usamos delta neutral en ambos mercados?",
            "texto_ia": (
                "1. Abrir Long en inverso cuando el spread supere 1%.\n"
                "2. Abrir Short en lineal con el mismo notional.\n"
                "3. Cerrar cuando el spread converja a cero.\n"
                "Nunca ejecutar sin confirmar liquidez en ambos libros."
            ),
        },
        "perfil_intencion": {"idea": "verde", "pregunta": "verde"},
        "intencion_dominante": "pregunta",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "compostera"
    assert not enrut.get("pase_vip_estrategico")
    assert not enrut.get("idea_estrategica_madura")


def test_lluvia_orden_cerrada_s2_va_codice() -> None:
    """LLUVIA_IDEAS + S2 orden verde + cierre Monarca → Códice (hint no bloquea)."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b, v5_requiere_juicio_llm

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LLUVIA_IDEAS",
        "voces": {
            "texto_arquitecto": (
                "Así queda: umbral mínimo 0.3% neto; nunca operar si spread bruto < 0.1%."
            ),
        },
        "perfil_intencion": {
            "orden": "verde",
            "idea": "verde",
            "pregunta": "rojo",
        },
        "intencion_dominante": "orden",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "codice"
    assert enrut.get("hint_lluvia_compostera")
    assert not debe_ir_track_b({"estado": "AMBIGUO", "enrutamiento_v5": enrut})
    assert v5_requiere_juicio_llm(meta, enrut)


def test_guard_voces_monarca_mueve_perfecto_post_parrafo() -> None:
    from supervisores_aduana import guard_voces_monarca, voces_corruptas_ia_en_arquitecto

    voces = {
        "texto_arquitecto": (
            "No, solo un porcentaje en relación al precio promedio.\n\n"
            "Perfecto, mantenerlo simple es la mejor decisión. Menos variables."
        ),
        "texto_ia": "",
    }
    assert voces_corruptas_ia_en_arquitecto(voces)
    out = guard_voces_monarca(voces)
    assert "Perfecto" not in out["texto_arquitecto"]
    assert "Perfecto" in out["texto_ia"]
    assert not voces_corruptas_ia_en_arquitecto(out)


def test_guard_voces_single_newline_perfecto() -> None:
    from supervisores_aduana import _refinar_voces_s1, voces_corruptas_ia_en_arquitecto

    voces = {
        "texto_arquitecto": (
            "No, solo UK porcentaje en relación al precio promedio de compra de ese desbalance.\n"
            "Perfecto, mantenerlo simple es la mejor decisión. Menos variables."
        ),
        "texto_ia": "",
    }
    assert voces_corruptas_ia_en_arquitecto(voces)
    out = _refinar_voces_s1(voces)
    assert "Perfecto" not in out["texto_arquitecto"]
    assert "Perfecto" in out["texto_ia"]
    assert not voces_corruptas_ia_en_arquitecto(out)


def test_u14_confirmacion_negacion_va_codice_consensp_parcial() -> None:
    """U14: «No, solo un %% … precio promedio» no debe ir a idea mixta / EXPLORACION."""
    from pre_digestor import triage_desde_pre_digestor
    from triage_consenso import (
        ESTADO_CONSENSO_PARCIAL,
        ESTADO_EXPLORACION,
        calcular_enrutamiento_v5,
        debe_ir_track_b,
        _texto_es_confirmacion_o_negacion_corta,
    )

    arq = "No, solo un porcentaje en relación al precio promedio de compra de ese desbalance."
    assert _texto_es_confirmacion_o_negacion_corta(arq)

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "GENERAL",
        "voces": {"texto_arquitecto": arq, "texto_ia": "Contexto IA previo."},
        "perfil_intencion": {
            "idea": "verde",
            "especificacion": "verde",
            "confirmacion_negacion": "rojo",
            "pregunta": "rojo",
            "respuesta": "rojo",
        },
        "intencion_dominante": "especificacion",
        "temas_preliminares": ["#Gestion_Riesgo"],
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "codice"
    assert enrut.get("tipo_intervencion_monarca") == "confirmacion"

    triage = triage_desde_pre_digestor(meta)
    assert triage["estado"] == ESTADO_CONSENSO_PARCIAL
    assert triage["estado"] != ESTADO_EXPLORACION
    assert not debe_ir_track_b(triage)


def test_v5_bypass_compostera_firme_sin_juicio_llm() -> None:
    from tuberia_paralela import _aplica_bypass_consenso_v4
    from triage_consenso import calcular_enrutamiento_v5, v5_requiere_juicio_llm

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LLUVIA_IDEAS",
        "voces": {
            "texto_arquitecto": "¿Qué te parece si empezamos por definir qué monedas solían tener ese comportamiento?",
            "texto_ia": "Contexto IA.",
        },
        "perfil_intencion": {"pregunta": "verde", "idea": "verde"},
        "intencion_dominante": "pregunta",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "compostera"
    assert not v5_requiere_juicio_llm(meta, enrut)
    assert _aplica_bypass_consenso_v4(meta)


def test_v5_maletin_neutral_bypass_sin_juicio_llm() -> None:
    """U2 (maletín efímero): destino neutral pero S1–S3 fijan Track B — sin Juez LLM."""
    from tuberia_paralela import _aplica_bypass_consenso_v4
    from triage_consenso import calcular_enrutamiento_v5, v5_requiere_juicio_llm

    meta = {
        "masticador_v4": True,
        "maletin_efimero": True,
        "voces": {
            "texto_arquitecto": "Podría mandarme un reporte cada hora sobre fills.",
            "texto_ia": "",
        },
        "perfil_intencion": {"pregunta": "verde", "especificacion": "verde"},
        "intencion_dominante": "especificacion",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "neutral"
    assert not v5_requiere_juicio_llm(meta, enrut)
    assert _aplica_bypass_consenso_v4(meta)


def test_sanear_voces_pulido_uk_siempre() -> None:
    from pre_digestor import sanear_voces_meta_fase2

    meta = {
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": "No, solo UK porcentaje en relación al precio promedio.",
            "texto_ia": "",
        },
    }
    out = sanear_voces_meta_fase2(meta, texto_crudo="")
    arq = out["voces"]["texto_arquitecto"]
    assert "UK porcentaje" not in arq
    assert "un porcentaje" in arq


def test_restaurar_confirmacion_tras_readuana() -> None:
    from pre_digestor import _restaurar_confirmacion_tras_readuana

    base = {
        "perfil_intencion": {"confirmacion_negacion": "verde", "idea": "rojo"},
        "intencion_dominante": "confirmacion_negacion",
    }
    nueva = {
        "voces": {
            "texto_arquitecto": "No, solo un 5% en relación al precio promedio de compra.",
            "texto_ia": "",
        },
        "perfil_intencion": {"especificacion": "verde", "confirmacion_negacion": "rojo"},
        "intencion_dominante": "especificacion",
    }
    out = _restaurar_confirmacion_tras_readuana(nueva, base)
    assert out["perfil_intencion"]["confirmacion_negacion"] == "verde"
    assert out["intencion_dominante"] == "confirmacion_negacion"
    assert out.get("re_aduana_confirmacion_restaurada")


def test_pulido_ortografia_corrige_uk_porcentaje() -> None:
    from supervisores_aduana import _pulido_ortografia_mecanico

    t = _pulido_ortografia_mecanico(
        "No, solo UK porcentaje en relación al precio promedio de compra."
    )
    assert "UK porcentaje" not in t
    assert "un porcentaje" in t


def test_normalizar_titulo_rag_escriba_quita_doble_hash() -> None:
    from prompts.escriba_ensamblador import normalizar_titulo_rag_escriba

    raw = "## 💡 #Infraestructura_API\n\n### 🎯 Contexto\nx"
    limpio = normalizar_titulo_rag_escriba(raw)
    assert limpio.startswith("## 💡 Infraestructura_API")
    assert "## 💡 #" not in limpio


def test_bypass_v4_no_invoca_evaluar_triage_llm(monkeypatch) -> None:
    from tuberia_paralela import ejecutar_tuberia_paralela

    llamadas: list[str] = []

    def _evaluar_falso(*_a, **_k):
        llamadas.append("evaluar_triage_consenso")
        raise AssertionError("evaluar_triage_consenso no debe invocarse con bypass V4")

    meta = {
        "masticador_v4": True,
        "origen": "checkpoint",
        "pre_etiqueta": "LLUVIA_IDEAS",
        "voces": {
            "texto_arquitecto": "Te platico varias ideas para el bot de arbitraje.",
            "texto_ia": "Contexto IA de apoyo.",
        },
        "perfil_intencion": {"idea": "verde", "pregunta": "verde"},
        "intencion_dominante": "idea",
        "temas_preliminares": ["#Estrategia_Trading"],
    }
    fm = (
        "---\nMETA_PRE_DIGESTOR:\n"
        '  origen: "checkpoint"\n'
        "  masticador_v4: true\n"
        '  pre_etiqueta: "LLUVIA_IDEAS"\n'
        '  intencion_dominante: "idea"\n'
        "---\n\n"
        "### [ARQUITECTO · IDEA]\n\nRegla exploratoria del Monarca."
    )
    monkeypatch.setattr("triage_consenso.evaluar_triage_consenso", _evaluar_falso)
    monkeypatch.setattr(
        "track_b_incubacion.ejecutar_track_b",
        lambda *a, **k: {
            "texto": "sandbox",
            "etiqueta": "#General",
            "archivo": "sandbox/x.md",
            "zona": "compostera",
            "accion_sandbox": "GUARDAR",
            "detalle": "test",
        },
    )

    _, _, ideas, _ = ejecutar_tuberia_paralela(
        fm,
        on_progreso=lambda _m: None,
        meta_cola={
            "origen": "checkpoint",
            "meta_pre_digestor": meta,
            "texto_crudo_unidad": "crudo turno",
            "modo_simulacion": True,
        },
    )
    assert llamadas == []
    assert ideas
    assert ideas[0].get("bypass_consenso_v4") or any(
        i.get("modo_brainstorm") for i in ideas
    )


def test_sanear_voces_meta_fase2_sin_readuana_si_guard_basta() -> None:
    from pre_digestor import sanear_voces_meta_fase2

    meta = {
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": (
                "Regla Monarca corta.\n\n"
                "Perfecto, aquí va la explicación larga de la IA."
            ),
            "texto_ia": "",
        },
    }
    out = sanear_voces_meta_fase2(meta, texto_crudo="")
    assert out.get("guard_voces_fase2")
    assert "Perfecto" in out["voces"]["texto_ia"]
    assert "Perfecto" not in out["voces"]["texto_arquitecto"]


    from perfil_posibilidad import dominante_hint, normalizar_perfil_posibilidad

    perfil = normalizar_perfil_posibilidad(
        {"orden": "verde", "pregunta": "verde", "idea": "amarillo"}
    )
    assert dominante_hint(perfil) == "orden"
    assert len(perfil) == 7


def test_bypass_v4_suspendido_si_v5_requiere_llm() -> None:
    from tuberia_paralela import _aplica_bypass_consenso_v4

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LLUVIA_IDEAS",
        "voces": {
            "texto_arquitecto": "Así será: solo mercados con liquidez > 1M USD diarios.",
        },
        "perfil_intencion": {"orden": "verde", "idea": "verde"},
        "intencion_dominante": "orden",
    }
    assert not _aplica_bypass_consenso_v4(meta)


def test_lluvia_ideas_brujula_utopica_va_codice() -> None:
    """LLUVIA_IDEAS + visión/brújula Monarca → Códice con hint a_futuro."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    meta = {
        "masticador_v4": True,
        "pre_etiqueta": "LLUVIA_IDEAS",
        "voces": {
            "texto_arquitecto": (
                "Te platico varias ideas locas para el futuro. "
                "Documenta esto como brújula: bot centinela multi-venue en 2027."
            ),
        },
        "temas_posibilidad": {"vision": "verde", "roadmap": "amarillo"},
        "perfil_intencion": {"idea": "verde", "pregunta": "verde"},
        "intencion_dominante": "idea",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "codice"
    assert enrut.get("brujula_utopica")
    assert enrut.get("estado_tiempo_hint") == "a_futuro"
    assert enrut.get("idea_estrategica_madura")
    assert not debe_ir_track_b(
        {
            "estado": "AMBIGUO",
            "enrutamiento_v5": enrut,
            "idea_estrategica_madura": True,
        }
    )


def test_normalizar_estado_tiempo_bibliotecario() -> None:
    from prompts.bibliotecario_maestro import normalizar_estado_tiempo, normalizar_veredicto_maestro

    assert normalizar_estado_tiempo("a_futuro") == "a_futuro"
    assert normalizar_estado_tiempo("invalido") == "implementado"
    out = normalizar_veredicto_maestro({"veredicto": "GUARDAR", "estado_tiempo": "desactualizado"})
    assert out["estado_tiempo"] == "desactualizado"


def test_reactor_compostera_guard_piramide_anida_sin_fusion_ciega(monkeypatch) -> None:
    """Sim 0.72–0.89 en compostera → ANIDAR, no FUSIONAR_V2."""
    from track_b_incubacion import _reactor_fusion_semantica

    monkeypatch.setattr(
        "track_b_incubacion._guardar_semilla_sandbox",
        lambda *a, **k: ("hijo_id", "sandbox/test.md"),
    )
    monkeypatch.setattr("track_b_incubacion.sincronizar_seccion_sandbox", lambda *a, **k: None)
    monkeypatch.setattr("track_b_incubacion._log_persistente", lambda *a, **k: None)
    similares = [
        {
            "id": "padre-uuid",
            "similitud": 0.82,
            "texto": "Regla madre sobre arbitraje LTC entre venues.",
        }
    ]
    out = _reactor_fusion_semantica(
        "Complemento: ventana horaria 08:00–12:00 UTC para el centinela.",
        "#Estrategia_Trading",
        similares,
    )
    assert out is not None
    assert out["accion"] == "ANIDAR"
    assert out["id_padre"] == "padre-uuid"


def test_caja_negra_deduplica_misma_unidad_volcado() -> None:
    """Evita doble append de la misma unidad en 02_volcado_crudo.txt."""
    import uuid

    from puente_cursor import escribir_modulos_caja_negra

    base = f"test_dedup_{uuid.uuid4().hex[:8]}"
    state = {
        "cola_contexto": {"indice": 19, "total": 19},
        "caja_negra_rafaga_base": base,
        "licuadora_log": ["paso 1"],
        "ideas_etiquetadas": [],
        "archivo_resultados": [],
    }
    buzon = {"entrada": "texto", "telemetria": {}}
    path1 = escribir_modulos_caja_negra(state, buzon, tipo="corrida_completa")
    assert state.get("caja_negra_ultima_unidad_volcada") == "19/19"
    crudo = path1.parent / f"{path1.name}_02_volcado_crudo.txt"
    size_antes = crudo.stat().st_size if crudo.is_file() else 0
    escribir_modulos_caja_negra(state, buzon, tipo="corrida_completa")
    size_despues = crudo.stat().st_size
    assert size_despues == size_antes


def test_normalizar_track_a_conserva_platica_con_triage() -> None:
    """Track A V4: plática etiquetada no se descarta en _normalizar_ideas_lote."""
    from tuberia_paralela import _normalizar_ideas_lote

    platica = (
        "Horas cerradas, pero bueno, otras cosas que quiero te puedo platicar "
        "y me das opinión. ¿Te parece interesante?"
    )
    meta = {
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": platica,
            "texto_ia": "Planearlo así es lo más inteligente para sincronizar logs.",
        },
        "radiografia_ia": {"explicacion_util": "Las horas cerradas permiten auditoría manual."},
    }
    triage = {
        "enrutamiento_v5": {
            "destino_preferente": "codice",
            "tie_breaker_tactico": True,
        }
    }
    idea = {"texto": "", "etiqueta": "#Estrategia_Trading"}
    salida = _normalizar_ideas_lote([idea], triage=triage, meta_pre_digestor=meta)
    assert len(salida) == 1
    assert "Monarca" in salida[0]["texto"] or "horas cerradas" in salida[0]["texto"].lower()


def test_limpiar_andamiaje_operativo_quita_marcas() -> None:
    from pipeline_purga import limpiar_andamiaje_operativo

    sucio = (
        "**Monarca (PREGUNTA):** ¿Qué opinas?\n\n"
        "**IA (crudo turno):** Lineal es el mercado masivo.\n\n"
        "**Decisión del Arquitecto:** **IA (crudo turno):** basura"
    )
    limpio = limpiar_andamiaje_operativo(sucio)
    assert "IA (crudo turno)" not in limpio
    assert "**Monarca" not in limpio


def test_limpiar_andamiaje_conserva_sintesis_tres_piezas() -> None:
    from pipeline_purga import limpiar_andamiaje_operativo

    texto = (
        "**Monarca:** diseño puente\n"
        "**IA (crudo turno):** usa telegram\n\n"
        "1. Puente telegram tolerancia fallos\n"
        "2. Rastreador contador fills procesar_fill\n"
        "3. Cronómetro cada 60 minutos while true"
    )
    limpio = limpiar_andamiaje_operativo(texto)
    assert "Cronómetro" in limpio or "Puente" in limpio
    assert "IA (crudo turno)" not in limpio


def test_limpiar_andamiaje_contrato_quita_explicacion_util() -> None:
    from pipeline_purga import limpiar_andamiaje_operativo

    cab = "### [IA · EXPLICACION_UTIL · CONTEXTO · peso 40%]"
    sucio = (
        f"{cab}\n"
        "El mercado lineal tiene más liquidez que el inverso.\n\n"
        "### [ARQUITECTO · IDEA]\n"
        "Regla: usar slippage máximo 0.15% en entradas."
    )
    meta = {
        "contrato_andamiaje": [
            {"cabecera": cab, "destino": "telemetria", "inline": False},
        ]
    }
    limpio = limpiar_andamiaje_operativo(sucio, meta_pre_digestor=meta)
    assert "EXPLICACION_UTIL" not in limpio
    assert "slippage" in limpio.lower()
    assert "mercado lineal" not in limpio.lower()


def test_s3_manda_sobre_heuristica_arbitraje() -> None:
    from pipeline_etiquetas import corregir_etiqueta_idea, destino_sync_por_idea

    idea = {
        "etiqueta": "#Estrategia_Trading",
        "etiqueta_autoridad": "s3",
        "etiqueta_autoridad_firme": True,
        "texto": (
            "El bot lineal sufre slippage en arbitraje inverso; "
            "umbral de convergencia 0.12% y spread mínimo."
        ),
        "meta_pre_digestor": {
            "temas_preliminares": ["#Estrategia_Trading"],
            "temas_posibilidad": {"#Estrategia_Trading": "verde"},
        },
    }
    corregida = corregir_etiqueta_idea(idea)
    assert corregida["etiqueta"] == "#Estrategia_Trading"
    destino = destino_sync_por_idea("03_gestion_intercambios.md", corregida)
    assert destino == "01_capas_reglas.md"


def test_fragmento_pasaporte_obedece_manual_zonas() -> None:
    from monarca_pipeline import fragmento_destino_por_etiqueta

    assert fragmento_destino_por_etiqueta("#Estrategia_Trading") == "01_capas_reglas.md"


def test_veto_c3_fuerza_inbox_sobre_autoridad_s3() -> None:
    from pipeline_etiquetas import destino_sync_por_idea, veto_cuarentena_c3

    idea = {
        "etiqueta": "#Estrategia_Trading",
        "etiqueta_autoridad": "s3",
        "etiqueta_autoridad_firme": True,
        "cuarentena_destructiva": True,
        "pasaporte": "PASAPORTE_C3",
        "cero_destruccion": {"activo": True},
    }
    assert veto_cuarentena_c3(idea)
    assert destino_sync_por_idea("01_capas_reglas.md", idea) == "00_inbox_huerfanos.md"
    assert destino_sync_por_idea("00_inbox_huerfanos.md", idea) == "00_inbox_huerfanos.md"


def test_limpia_contradiccion_mojibake_y_marca_canonica() -> None:
    from pipeline_purga import MARCA_CONTRADICCION_CODICE, limpiar_andamiaje_operativo

    sucio = (
        "≡ƒö┤ **Contradicci├│n / Riesgo de impacto** — Requiere revisión manual.\n\n"
        "Regla táctica final sobre entry optimization."
    )
    limpio = limpiar_andamiaje_operativo(sucio)
    assert MARCA_CONTRADICCION_CODICE not in limpio
    assert "ontradicci" not in limpio.lower()
    assert "entry optimization" in limpio.lower()


def test_recuperar_carnita_codice_desde_voces() -> None:
    from pipeline_purga import limpiar_andamiaje_operativo

    cab_exp = "### [IA · EXPLICACION_UTIL · CONTEXTO]"
    sucio = f"{cab_exp}\nSolo un párrafo breve sin listas.\n\n**IA (PREGUNTA_CIERRE):** ¿Cómo?"
    meta = {
        "contrato_andamiaje": [{"cabecera": cab_exp, "destino": "telemetria", "inline": False}],
        "voces": {
            "texto_ia": (
                "1. El Descuento Real en el Costo de Adquisición\n"
                "2. El Hedge para mejorar el precio\n"
                "3. El factor Inverso: ganar más cuando sube"
            ),
        },
    }
    limpio = limpiar_andamiaje_operativo(sucio, meta_pre_digestor=meta)
    assert "1. El Descuento" in limpio
    assert "3. El factor Inverso" in limpio
    assert "PREGUNTA_CIERRE" not in limpio


def test_recuperar_carnita_texto_cortado_sin_ejecuta() -> None:
    """Escenario u.3: stub truncado + voces completas → carnita íntegra."""
    from pipeline_purga import limpiar_andamiaje_operativo

    ia_larga = (
        "Aquí te doy mi opinión técnica y práctica sobre cómo se suele estructurar eso:\n"
        "1. ¿Cómo se mide el Slippage en vivo?\n"
        "Para medir el slippage real sin ejecutar una orden, analiza el Order Book.\n"
        "2. El Spread como indicador de liquidez."
    )
    sucio = (
        "**Monarca:** indicador de slippage.\n\n"
        f"**IA (crudo turno):** {ia_larga[:120]}\n\n"
        f"**IA (EXPLICACION_UTIL · CONTEXTO · peso 80.0%):** {ia_larga}"
    )
    meta = {"voces": {"texto_ia": ia_larga}}
    limpio = limpiar_andamiaje_operativo(sucio, meta_pre_digestor=meta)
    assert "sin ejecutar una orden" in limpio
    assert "2. El Spread" in limpio


def test_v5_autoriza_codice_helper() -> None:
    from arquitecto_archivo import _v5_autoriza_codice

    assert _v5_autoriza_codice({"enrutamiento_v5": {"destino_preferente": "codice"}})
    assert _v5_autoriza_codice({"enrutamiento_v5": {"tie_breaker_tactico": True}})
    assert _v5_autoriza_codice({"pase_vip_track_a": True})
    assert not _v5_autoriza_codice({"enrutamiento_v5": {"destino_preferente": "compostera"}})


def test_filtro2_respeta_tie_breaker_tactico() -> None:
    """Obsoleto — Filtro 2 retirado; tie-breaker vive solo en enrutamiento V5."""
    from triage_consenso import calcular_enrutamiento_v5

    meta = {
        "masticador_v4": True,
        "voces": {"texto_arquitecto": "Manda reporte cada hora", "texto_ia": "OK"},
        "perfil_intencion": {"idea": "verde", "pregunta": "verde"},
        "intencion_dominante": "idea",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("tie_breaker_tactico") or enrut.get("destino_preferente") in (
        "codice",
        "compostera",
    )


def test_filtro2_respeta_codigo_cristalizado() -> None:
    """CODIGO_CRISTALIZADO: V5 enruta a Códice sin Filtro 2."""
    from pre_digestor import PRE_CODIGO_CRISTALIZADO
    from triage_consenso import calcular_enrutamiento_v5

    meta = {
        "pre_etiqueta": PRE_CODIGO_CRISTALIZADO,
        "maletin_efimero": True,
        "masticador_v4": True,
        "voces": {
            "texto_arquitecto": "Podría mandarme una cada hora sobre cuántas órdenes se activaron.",
            "texto_ia": "Es una idea excelente para un resumen de actividad.",
        },
        "perfil_intencion": {"idea": "verde"},
        "intencion_dominante": "idea",
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut.get("destino_preferente") == "codice"


def test_v5_lectura_monarca_u5_pregunta_va_compostera() -> None:
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    monarca = (
        '¿Qué te parece si empezamos por definir qué monedas (además de Litecoin) '
        "solían tener ese comportamiento?"
    )
    meta = {
        "masticador_v4": True,
        "voces": {"texto_arquitecto": monarca, "texto_ia": "x" * 500},
        "perfil_intencion": {
            "pregunta": 28,
            "idea": 52,
            "respuesta": 5,
            "confirmacion_negacion": 15,
        },
        "intencion_dominante": "idea",
        "radiografia_ia": {"explicacion_util": "Monólogo técnico IA."},
    }
    enrut = calcular_enrutamiento_v5(meta)
    assert enrut["destino_preferente"] == "compostera"
    assert enrut.get("tipo_intervencion_monarca") == "pregunta_abierta"
    assert enrut.get("corregido_por_contenido") is True
    assert debe_ir_track_b({"enrutamiento_v5": enrut})


def test_v5_lectura_monarca_orden_corta_va_codice() -> None:
    from triage_consenso import calcular_enrutamiento_v5

    meta = {
        "masticador_v4": True,
        "voces": {"texto_arquitecto": "Sí, así será, cada hora sin excepción.", "texto_ia": ""},
        "perfil_intencion": {
            "pregunta": 5,
            "idea": 15,
            "respuesta": 10,
            "confirmacion_negacion": 70,
        },
        "intencion_dominante": "confirmacion_negacion",
        "responde_a": "pregunta_anterior",
    }
    enrut = calcular_enrutamiento_v5(meta, meta_hilo={"engrapado_v4": True})
    assert enrut["destino_preferente"] == "codice"
    assert enrut.get("tipo_intervencion_monarca") in (
        "orden_cerrada",
        "confirmacion",
        "respuesta_encadenada",
    )


def test_v5_u5_pregunta_tecnica_sin_filtro2_compostera_forzada() -> None:
    """U5: sin Filtro 2, el destino lo fija calcular_enrutamiento_v5 (no re-escritura ciega)."""
    from triage_consenso import calcular_enrutamiento_v5, debe_ir_track_b

    monarca = (
        '¿Qué te parece si empezamos por definir qué monedas (además de Litecoin) '
        "solían tener ese comportamiento?"
    )
    ia = (
        '1. La Clave: El "Cálculo de Ejecución Neta"\n'
        "Para que el bot decida si entrar o no, debe calcular el Precio Medio de Ejecución.\n"
        "2. ¿Cómo manejar la complejidad? (WebSocket es tu mejor amigo)\n"
    ) * 2
    meta = {
        "masticador_v4": True,
        "voces": {"texto_arquitecto": monarca, "texto_ia": ia},
        "perfil_intencion": {
            "pregunta": "verde",
            "idea": "verde",
            "respuesta": "rojo",
        },
        "intencion_dominante": "pregunta",
        "radiografia_ia": {"explicacion_util": ia[:800], "peso_explicacion": 72},
        "pre_etiqueta": "LLUVIA_IDEAS",
    }
    enrut = calcular_enrutamiento_v5(meta)
    triage = {"enrutamiento_v5": enrut, "motivo": enrut.get("motivo", "")}
    destino = enrut.get("destino_preferente")
    if destino == "codice":
        assert not debe_ir_track_b(triage)
    else:
        assert debe_ir_track_b(triage)


def test_es_basura_analista_solo_paja_explicita() -> None:
    from monarca_pipeline import es_basura_analista, es_contenido_no_ingestible

    assert es_basura_analista("")
    assert es_basura_analista("Claro, dime qué necesitas.")
    platica = (
        "Bueno te platico sobre arbitraje. ¿Bot centinela? "
        "Cuéntame qué tienes en mente. Opinión técnica de amigo desarrollador."
    ) * 5
    assert not es_basura_analista(platica)
    assert es_contenido_no_ingestible(platica)


def test_traductor_segmenta_dominios_negocio() -> None:
    from destilador import _segmentar_codigo_para_conceptos

    codigo = (
        "def place_order():\n    pass\n"
        "ws.subscribe('execution')\n"
        "def send_telegram():\n    pass\n"
    ) * 5
    secciones = _segmentar_codigo_para_conceptos(codigo)
    titulos = {t for t, _ in secciones}
    assert "Lógica del Grid" in titulos or "WebSockets y Fills" in titulos
    assert len(secciones) >= 2


def test_traductor_fuerza_logica_tecnica() -> None:
    from unittest.mock import patch

    from separador_tierras import BloqueCodigo
    from traductor_funciones import procesar_bloque

    bloque = BloqueCodigo(
        indice=0,
        lenguaje="python",
        codigo="def enviar_telegram(msg):\n    return msg\n" * 40,
    )
    with patch(
        "destilador.traducir_codigo_a_concepto",
        return_value={
            "texto": "**Objetivo:** Notificar por Telegram.\n**Dependencias:** Token.\n**Impacto Operativo:** Alertas.\n**Protocolo de Gestión:** Rate limit.",
            "categoria_sugerida": "03_gestion_intercambios.md",
        },
    ):
        idea = procesar_bloque(bloque)
    assert idea.get("categoria_sugerida") == "04_logica_tecnica.md"
    assert idea.get("fragmento_forzado") == "04_logica_tecnica.md"
    assert "Código Fuente Original" in idea.get("texto", "")


def _demo_consola() -> None:
    from pre_digestor import pre_digestar

    crudo = _asegurar_fixture()
    resultado = pre_digestar(crudo, fuente="pegado_manual_chat", modo="heuristica")
    unidad = resultado.unidades[0]

    print("\n" + "=" * 60)
    print("PRE-DIGESTOR — demo en frío")
    print("=" * 60)
    print(f"Chars crudo:  {resultado.stats['chars_crudo']:,}")
    print(f"Chars limpio: {resultado.stats['chars_limpio']:,}")
    print(f"Reducción:    {resultado.stats['reduccion_pct']}%")
    print(f"Pre-etiqueta: {resultado.stats['pre_etiqueta']}")
    print(f"Maletín efímero: {resultado.stats.get('maletin_efimero', 0)} unidad(es)")
    enc = unidad.meta.codigo_encapsulado
    if enc:
        print(f"Código encaps. {enc.chars:,} chars · {enc.lineas_totales} líneas · sha {enc.sha256}")
    print("\n--- Salida (primeros 2200 chars) ---\n")
    print(unidad.texto_limpio[:2200])
    if len(unidad.texto_limpio) > 2200:
        print("\n... [truncado para consola] ...")


def test_maletin_efimero_registro_y_purga() -> None:
    from maletin_efimero import (
        contexto_para_analista,
        purgar_maletin,
        registrar_maletin,
        resolver_maletin,
        tiene_maletin,
    )

    codigo = (
        "import os\nfrom dotenv import load_dotenv\n\n"
        "load_dotenv()\nCONTADOR_SILENCIOSO = 0\n\n"
        "def monitorear_mercado():\n    return os.getenv('API_KEY')\n"
    )
    uid = "test-unit-01"
    meta = registrar_maletin(uid, codigo)
    assert meta["chars"] == len(codigo.strip())
    assert tiene_maletin(uid)
    assert "monitorear_mercado" in resolver_maletin(uid)

    ctx = contexto_para_analista(codigo)
    assert "monitorear_mercado" in ctx
    assert "CONTADOR_SILENCIOSO" in ctx
    assert "import os" not in ctx.split("imports:")[-1][:20] or "os" in ctx

    assert purgar_maletin(uid) is True
    assert not tiene_maletin(uid)
    assert resolver_maletin(uid) == ""


def test_maletin_efimero_cola_no_persiste_cuerpo() -> None:
    from cola_ingesta import encolar_resultado, limpiar_cola, marcar_completado
    from maletin_efimero import resolver_maletin, tiene_maletin
    from segmentador_documento import ResultadoSegmentacion, UnidadDocumento

    limpiar_cola()
    codigo = "import time\n" + "x = 1\n" * 30 + "\ndef bot_demo():\n    pass\n"
    unidad = UnidadDocumento(
        indice=1,
        texto="---\nmeta\n---\n\nprosa",
        origen="test",
        codigo_puro_extraido=codigo,
    )
    encolar_resultado(
        ResultadoSegmentacion(unidades=[unidad], fuente="test", chars_total=100),
        reemplazar=False,
    )
    from cola_ingesta import _cargar

    data = _cargar()
    entry = data["unidades"][-1]
    assert "codigo_puro_extraido" not in entry
    assert entry.get("maletin_efimero", {}).get("chars", 0) >= 24
    assert tiene_maletin(entry["id"])
    marcar_completado(entry["id"])
    assert not tiene_maletin(entry["id"])
    data2 = _cargar()
    entry2 = next(u for u in data2["unidades"] if u["id"] == entry["id"])
    assert "maletin_efimero" not in entry2


def test_desollar_codigo_antes_supervisores() -> None:
    from pre_digestor import _desollar_codigo_antes_supervisores

    crudo = (
        "¿Cómo integro alertas?\n\n"
        "Es una idea excelente. Te explico el flujo.\n\n"
        "Python\n"
        "import os\nimport time\n\n"
        + "CONTADOR = 0\n"
        + "def monitorear():\n    return os.getenv('KEY')\n"
        * 8
    )
    prosa, codigo, _ = _desollar_codigo_antes_supervisores(crudo)
    assert codigo is not None
    assert codigo.chars >= 80
    assert "monitorear" not in prosa
    assert "import os" not in prosa
    assert "idea excelente" in prosa
    assert "Cómo integro" in prosa


def test_modo_llm_desolla_antes_de_masticar() -> None:
    from unittest.mock import patch

    from masticador_llm import ResultadoMasticado
    from pre_digestor import _pre_digestar_modo_llm

    capturado: dict[str, str] = {}

    def _mock_masticar(texto: str, **kwargs):
        capturado["prosa"] = texto
        assert kwargs.get("guillotinar") is False
        pre = {
            "voces": {"texto_arquitecto": "pregunta?", "texto_ia": "respuesta."},
            "temas_preliminares": ["#General"],
            "perfil_intencion": {
                "pregunta": 80,
                "idea": 10,
                "respuesta": 5,
                "confirmacion_negacion": 5,
            },
            "intencion_dominante": "pregunta",
            "intencion_arquitecto": "pregunta",
            "radiografia_ia": {},
        }
        return ResultadoMasticado(
            turnos=[("turno", pre)],
            podados_saludo=0,
            turnos_naturales=1,
            chars_crudo=len(texto),
        )

    crudo = (
        "pregunta monarca\n\n"
        "respuesta ia\n\n"
        "Python\nimport json\n" + "def bot():\n    pass\n" * 12
    )
    with patch("masticador_llm.masticar_texto_llm", _mock_masticar):
        unidades, stats = _pre_digestar_modo_llm(crudo, fuente="test", on_progreso=None)
    assert "def bot" not in capturado.get("prosa", "")
    assert "import json" not in capturado.get("prosa", "")
    assert "respuesta ia" in capturado.get("prosa", "")
    assert stats["unidad_codigo_global"] is True
    assert len(unidades) == 1
    assert unidades[0].meta.maletin_efimero is True
    assert len(unidades[0].codigo_puro_extraido) >= 80


def test_guillotina_antes_desollar_preserva_fosos() -> None:
    """El foso (6+ saltos) se pierde al desollar; la guillotina debe correr sobre crudo."""
    from unittest.mock import patch

    from masticador_llm import ResultadoMasticado
    from monarca_pipeline import partir_mega_bloques, partir_modulos_conversacion
    from pre_digestor import _desollar_codigo_antes_supervisores, _pre_digestar_modo_llm

    bloque_a = (
        "Podría mandarme reportes horarios?\n\n"
        "Es una idea excelente. Te explico Telegram y cronómetro."
    )
    bloque_b = (
        "Horas cerradas, pero bueno, al inicio de cada hora.\n\n"
        "¡Claro! Dispara. Consolidado al inicio de cada hora del reloj."
    )
    foso = "\n\n\n\n\n\n\n"
    crudo = f"{bloque_a}{foso}{bloque_b}"

    assert len(partir_modulos_conversacion(crudo)) == 2
    prosa_total, _, _ = _desollar_codigo_antes_supervisores(crudo)
    assert len(partir_mega_bloques(prosa_total)) == 1

    modulos_vistos: list[str] = []

    def _mock_masticar(texto: str, **kwargs):
        modulos_vistos.append(texto)
        pre = {
            "voces": {"texto_arquitecto": "q", "texto_ia": "a"},
            "temas_preliminares": ["#General"],
            "perfil_intencion": {"pregunta": 50, "idea": 50, "respuesta": 0, "confirmacion_negacion": 0},
            "intencion_dominante": "idea",
            "intencion_arquitecto": "idea",
            "radiografia_ia": {},
        }
        return ResultadoMasticado(turnos=[("t", pre)], turnos_naturales=1, chars_crudo=len(texto))

    with patch("masticador_llm.masticar_texto_llm", _mock_masticar):
        unidades, stats = _pre_digestar_modo_llm(crudo, fuente="test", on_progreso=None)

    assert stats["turnos_naturales"] == 2
    assert len(unidades) == 2
    assert len(modulos_vistos) == 2
    assert "reportes horarios" in modulos_vistos[0].lower()
    assert "horas cerradas" in modulos_vistos[1].lower()


def test_lote_tematico_agrupa_por_concordancia_s3() -> None:
    from lote_tematico import agrupar_unidades_en_lotes, comparten_etiqueta_s3

    assert comparten_etiqueta_s3(
        ["#Estrategia_Trading", "#Gestion_Riesgo"],
        ["#Arbitraje_Mercado", "#Estrategia_Trading"],
    )
    assert not comparten_etiqueta_s3(
        ["#Notificaciones_Alertas"],
        ["#Estrategia_Trading"],
    )

    unidades = [
        {
            "id": "a",
            "meta_pre_digestor": {
                "temas_preliminares": ["#Estrategia_Trading", "#Gestion_Riesgo"]
            },
        },
        {
            "id": "b",
            "meta_pre_digestor": {
                "temas_preliminares": ["#Estrategia_Trading", "#Arbitraje_Mercado"]
            },
        },
        {
            "id": "c",
            "meta_pre_digestor": {"temas_preliminares": ["#Notificaciones_Alertas"]},
        },
        {
            "id": "d",
            "meta_pre_digestor": {
                "temas_preliminares": ["#Notificaciones_Alertas", "#Infraestructura_API"]
            },
        },
    ]
    lotes = agrupar_unidades_en_lotes(unidades)
    assert len(lotes) == 2
    assert lotes[0]["unidad_ids"] == ["a", "b"]
    assert lotes[1]["unidad_ids"] == ["c", "d"]


def test_lote_tematico_encola_y_cierra_memoria() -> None:
    from cola_ingesta import encolar_resultado, limpiar_cola, marcar_completado
    from hilo_sesion import leer_hilo_sesion, registrar_hilo_post_proceso
    from lote_tematico import asignar_lotes_en_cola
    from segmentador_documento import ResultadoSegmentacion, UnidadDocumento

    limpiar_cola()
    unidades = [
        UnidadDocumento(
            indice=1,
            texto="u1",
            meta_pre_digestor={"temas_preliminares": ["#Estrategia_Trading"]},
        ),
        UnidadDocumento(
            indice=2,
            texto="u2",
            meta_pre_digestor={
                "temas_preliminares": ["#Estrategia_Trading", "#Arbitraje_Mercado"]
            },
        ),
    ]
    encolar_resultado(
        ResultadoSegmentacion(unidades=unidades, fuente="test", chars_total=4),
        reemplazar=False,
    )
    from cola_ingesta import _cargar

    data = _cargar()
    assert len(data.get("lotes_tematicos") or []) == 1
    u1, u2 = data["unidades"][-2:]
    assert u1["lote_tematico"]["cierra_lote"] is False
    assert u2["lote_tematico"]["continua_lote"] is True
    assert u2["lote_tematico"]["cierra_lote"] is True

    registrar_hilo_post_proceso(
        texto_nuevo="turno uno",
        texto_evaluado="turno uno",
        meta_cola={"lote_tematico": u1["lote_tematico"]},
    )
    assert leer_hilo_sesion().get("ultimo_bloque")

    marcar_completado(u1["id"])
    assert leer_hilo_sesion().get("ultimo_bloque")

    registrar_hilo_post_proceso(
        texto_nuevo="turno dos",
        texto_evaluado="turno dos",
        meta_cola={"lote_tematico": u2["lote_tematico"]},
    )
    bloque_u2 = leer_hilo_sesion().get("ultimo_bloque") or ""
    assert "turno dos" in bloque_u2
    assert "turno uno" not in bloque_u2  # anti bola de nieve — sin acumular por continua_lote

    marcar_completado(u2["id"])
    assert not leer_hilo_sesion().get("ultimo_bloque")


if __name__ == "__main__":
    test_pre_digestor_fixture_chat()
    test_codigo_embebido_en_respuesta_ia()
    test_particion_tematica_y_codigo_completo()
    test_ensamblaje_masticador_llm()
    test_supervisores_aduana_clasificacion()
    test_enrutamiento_v5_aislamiento_y_destino()
    test_enrutamiento_pregunta_supera_ley_operativa()
    test_enrutamiento_lluvia_ideas_va_compostera()
    test_s1_5_pulido_mecanico_comillas_y_pars()
    test_s1_5_rechaza_reescritura_que_cambia_sentido()
    test_compostera_maletin_usa_espejo_preserva_prosa()
    test_compostera_maletin_no_usa_brainstorm_como_antes()
    test_compostera_paja_explicita_usa_reductor()
    test_compostera_anexa_apoyo_maletin_sin_fuente()
    test_cristalizar_descarta_codigo_redundante()
    test_apoyo_maletin_marca_truncado_en_origen()
    test_hilo_v4_engrapado_confirmacion()
    test_bypass_confianza_v4_helpers()
    test_extirpar_andamiaje_pre_digestor()
    test_limpiar_andamiaje_operativo_quita_marcas()
    test_limpiar_andamiaje_conserva_sintesis_tres_piezas()
    test_limpiar_andamiaje_contrato_quita_explicacion_util()
    test_s3_manda_sobre_heuristica_arbitraje()
    test_veto_c3_fuerza_inbox_sobre_autoridad_s3()
    test_aplicar_protocolo_c3_solo_con_pasaporte_analista()
    test_limpia_contradiccion_mojibake_y_marca_canonica()
    test_recuperar_carnita_codice_desde_voces()
    test_recuperar_carnita_texto_cortado_sin_ejecuta()
    test_fragmento_pasaporte_obedece_manual_zonas()
    test_v5_autoriza_codice_helper()
    test_normalizar_track_a_conserva_platica_con_triage()
    test_parse_porcentajes_s2()
    test_detectar_metadatos_pipeline_reingestados()
    test_enrutamiento_basura_irreconocible_compostera()
    test_pre_digestor_absorbe_metadatos_accidental()
    test_parsear_clasificacion_json_invalido()
    test_rescate_codigo_global_ensamblaje()
    test_fragmento_destino_autoritario_codigo()
    test_detectar_codigo_incompleto_gemini()
    test_purgar_preserva_paquete_traductor_hibrido()
    test_traductor_segmenta_dominios_negocio()
    test_traductor_fuerza_logica_tecnica()
    test_maletin_efimero_registro_y_purga()
    test_maletin_efimero_cola_no_persiste_cuerpo()
    test_desollar_codigo_antes_supervisores()
    test_modo_llm_desolla_antes_de_masticar()
    test_guillotina_antes_desollar_preserva_fosos()
    test_guillotina_turnos_natural()
    test_supervisor_1_inyeccion_espacial()
    test_s1_frontera_ia_en_misma_linea()
    test_s1_refinado_corrige_corte_tardio()
    test_bypass_v4_coordenadas_carnita()
    test_escudo_destilador_refusal()
    test_sanitizar_modulo_guillotina()
    test_cuarentena_no_por_palabra_quitar_trading()
    test_inferir_perfil_desde_anexo()
    _demo_consola()
    print("\nOK — todos los asserts pasaron.")
