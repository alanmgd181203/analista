# Fragmento 03 — Reporte horario Telegram

[DECISIÓN OPERATIVA]

Reporte horario consolidado vía Telegram: variable `CONTADOR_FILLS` incrementa en silencio en cada fill detectado por WebSocket.

Cada **3600 segundos** el bot envía: `📊 Reporte de la hora: N órdenes activadas`, reinicia el contador y evita spam por fill individual.

Un conteo de **0** confirma bot activo en mercado lateral (no es error de conexión).
