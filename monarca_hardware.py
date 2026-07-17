"""
Perfil de hardware por defecto para Monarca.

Ajustado para: i7 + 32 GB RAM + RTX 4060 8 GB (laptop).
Sobrescribible con MONARCA_MAP_WORKERS y variables OLLAMA_* en monarca_env.bat.
"""

from __future__ import annotations

import os

# 4 hilos: equilibrio VRAM (4060 8GB) + termica laptop i7
MAP_WORKERS_DEFAULT = 4
OLLAMA_PARALLEL_DEFAULT = 4

MAP_WORKERS = max(1, int(os.environ.get("MONARCA_MAP_WORKERS", str(MAP_WORKERS_DEFAULT))))
PERFIL_HARDWARE = os.environ.get(
    "MONARCA_PERFIL",
    "i7 · 32 GB RAM · RTX 4060 8 GB",
)
