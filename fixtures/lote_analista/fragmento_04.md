# Fragmento 04 — Cerebro del Árbitro (regla madura)

[DECISIÓN OPERATIVA]

Cerebro del Árbitro para arbitraje LTCUSDT:

- Dos WebSockets: mercado **lineal** e **inverso** en paralelo.
- Consola obligatoria antes de disparar: `DIF | SLIP | NETO | [ESPERANDO/DISPARAR]`.
- Fórmula: `NETO = diferencial − slippage − comisiones`.
- **Solo disparar** si NETO > 1% **y** el operador confirma en consola (estado DISPARAR).

Prohibido ejecutar órdenes sin pasar por esta validación visual.
