# Fragmento 02 — Slippage y ejecución LTC

[DECISIÓN OPERATIVA]

Regla de slippage máximo para arbitraje LTCUSDT: el bot rechaza cualquier arbitraje si el slippage estimado en el libro inverso supera **0.15%** del notional, aunque NETO > 1%.

- Cálculo: VWA sobre los **5 primeros niveles** del order book inverso.
- Variable operativa: `SLIPPAGE_MAX = 0.0015`.
- Log en consola: `SLIP alto — oportunidad descartada` (sin orden enviada).
- Complemento NETO: `NETO = diferencial − slippage − comisiones` antes de evaluar fuego.

Si hay diferencia de 1.2% y el slippage es 0.02%, solo ejecutar si el margen neto real supera el umbral tras descontar slippage y fees.
