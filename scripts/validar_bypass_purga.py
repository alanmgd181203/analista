"""Simula u.10: Traductor → normalizar → purificar (post-parche bypass)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from unittest.mock import patch

from monarca_pipeline import purificar_contenido_manual
from separador_tierras import BloqueCodigo
from traductor_funciones import procesar_bloque
from tuberia_paralela import _normalizar_ideas_lote

sample = (
    "import requests\n"
    "CONTADOR_FILLS = 0\n"
    "ULTIMO_REPORTE_HORA = 0\n\n"
    "def callback_ws(msg):\n"
    "    pass\n\n"
    "def monitorear():\n"
    "    while True:\n"
    "        pass\n"
) + ("    x = 1  # grid\n" * 120)

multi = (
    "### Concepto: Grid y niveles\n"
    "**Objetivo:** Mantener ventana activa de órdenes.\n"
    "**Dependencias:** CONFIGURACION, ESTADO_GRID.\n"
    "**Impacto Operativo:** Fills en Bybit spot.\n"
    "**Protocolo de Gestión:** Rebalancear ventana tras fill.\n\n"
    "### Concepto: WebSocket privado\n"
    "**Objetivo:** Detectar fills en tiempo real.\n"
    "**Dependencias:** order_stream, ORDENES_PROCESADAS_SET.\n"
    "**Impacto Operativo:** Latencia mínima en cursor buy/sell.\n"
    "**Protocolo de Gestión:** Deduplicar orderId antes de procesar_fill.\n\n"
    "### Concepto: Telegram horario\n"
    "**Objetivo:** Reporte consolidado CONTADOR_FILLS cada 3600 s.\n"
    "**Dependencias:** TELEGRAM_TOKEN, enviar_telegram.\n"
    "**Impacto Operativo:** Anti-spam vs alertas por fill.\n"
    "**Protocolo de Gestión:** Reiniciar contador tras envío."
)

bloque = BloqueCodigo(indice=0, lenguaje="python", codigo=sample)
with patch(
    "destilador.traducir_codigo_a_concepto",
    return_value={"texto": multi, "categoria_sugerida": "04_logica_tecnica.md"},
):
    idea = procesar_bloque(bloque)

norm = _normalizar_ideas_lote([idea])[0]
final = purificar_contenido_manual(norm["texto"])

print(f"chars_codigo_origen: {len(sample):,}")
print(f"chars_idea_traductor: {len(idea['texto']):,}")
print(f"conceptos: {idea['texto'].count('### Concepto:')}")
print(f"tiene_fence_python: {'```python' in idea['texto']}")
print(f"chars_manual_final: {len(final):,}")
print(f"codigo_preservado: {'CONTADOR_FILLS' in final and 'def callback_ws' in final}")
assert idea["texto"].count("### Concepto:") >= 3
assert "```python" in final
assert len(final) > len(multi) + 500
print("OK — bypass purga validado en cadena completa")
