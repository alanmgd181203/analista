"""Genera tests/fixtures/test_chat_monarca.txt con bloque pybit ~6.7k chars sin fences."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "test_chat_monarca.txt"
TARGET_CODE_CHARS = 6200


def _bloque_codigo_pybit() -> str:
    header = '''import time
import json
from pybit.unified_trading import HTTP
from pybit.unified_trading import WebSocket

API_KEY = "REDACTED"
API_SECRET = "REDACTED"
SYMBOL_LTC_LINEAR = "LTCUSDT"
SYMBOL_LTC_INVERSE = "LTCUSD"

session = HTTP(testnet=False, api_key=API_KEY, api_secret=API_SECRET)

def calcular_diferencial(precio_linear: float, precio_inverse: float) -> float:
    """Spread NETO entre mercado lineal e inverso."""
    if not precio_linear or not precio_inverse:
        return 0.0
    return round(precio_linear - precio_inverse, 6)


def callback_ws_linear(msg: dict) -> None:
    data = msg.get("data") or {}
    precio = float(data.get("lastPrice") or 0)
    estado["ltc_linear"] = precio
    evaluar_arbitraje()


def callback_ws_inverse(msg: dict) -> None:
    data = msg.get("data") or {}
    precio = float(data.get("lastPrice") or 0)
    estado["ltc_inverse"] = precio
    evaluar_arbitraje()


estado = {"ltc_linear": 0.0, "ltc_inverse": 0.0, "neto": 0.0, "ticks": 0}

'''
    lineas = header.splitlines()
    i = 0
    while len("\n".join(lineas)) < TARGET_CODE_CHARS:
        lineas.extend(
            [
                f"def handler_auxiliar_{i}(payload: dict) -> None:",
                f'    """Handler auxiliar #{i} — simula lógica de grid inverso."""',
                f"    tick = payload.get('tick', {i})",
                f"    estado['ticks'] = estado.get('ticks', 0) + 1",
                f"    estado['neto'] = calcular_diferencial(",
                f"        estado.get('ltc_linear', 0.0),",
                f"        estado.get('ltc_inverse', 0.0),",
                f"    )",
                f"    if estado['neto'] > 0.015:",
                f"        print(f'NETO verde {{estado[\"neto\"]}} tick={{tick}}')",
                "",
            ]
        )
        i += 1

    lineas.extend(
        [
            "def evaluar_arbitraje() -> None:",
            "    neto = calcular_diferencial(estado['ltc_linear'], estado['ltc_inverse'])",
            "    estado['neto'] = neto",
            "    if abs(neto) >= 0.02:",
            "        print(f'Alerta arbitraje NETO={neto}')",
            "",
            "if __name__ == '__main__':",
            "    ws_linear = WebSocket(testnet=False, channel_type='linear')",
            "    ws_inverse = WebSocket(testnet=False, channel_type='inverse')",
            "    ws_linear.trade_stream(symbol=SYMBOL_LTC_LINEAR, callback=callback_ws_linear)",
            "    ws_inverse.trade_stream(symbol=SYMBOL_LTC_INVERSE, callback=callback_ws_inverse)",
            "    while True:",
            "        time.sleep(1)",
        ]
    )
    return "\n".join(lineas)


def generar() -> str:
    chat = '''[IA]
¡Claro que sí! Aquí tienes un desglose técnico sobre arbitraje LTC lineal vs inverso.

El bot de Grid tradicional es un coche de calle: compra barato y vende caro en un solo mercado. El arbitraje inverso/lineal es un Fórmula 1: necesitas comparar dos WebSockets en tiempo real para capturar ineficiencias cuando la volatilidad dispara el spread NETO.

La regla de oro: nunca operes con un solo feed de precio. El cerebro compara LTCUSDT (lineal) contra LTCUSD (inverso) y solo actúa cuando el diferencial supera el umbral configurado.

¿Te gustaría que diseñemos primero la estructura de ese "Cerebro" que compare los dos mercados en tiempo real? Es el primer bloque de construcción.

[ARQUITECTO]
Sí, dale.

[ARQUITECTO]
El script debe conectarse a los dos WebSockets (LTC Lineal y LTC Inverso) para calcular el diferencial en tiempo real. Si la volatilidad sube, el NETO se pone en verde.

'''
    codigo = _bloque_codigo_pybit()
    return chat + codigo


def main() -> None:
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    contenido = generar()
    FIXTURE.write_text(contenido, encoding="utf-8")
    code_start = contenido.find("import time")
    code_len = len(contenido) - code_start
    print(f"Fixture escrito: {FIXTURE}")
    print(f"Total chars: {len(contenido)} · bloque código: {code_len}")


if __name__ == "__main__":
    main()
