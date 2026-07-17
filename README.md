# Analista (Monarca)

Pipeline de **ingesta → destilación → Códice** para convertir conversaciones largas en un manual zonificado (`manual_v2/`) + ChromaDB.

> Repo público de estructura. **Sin** conversaciones personales, checkpoints fundacionales ni staging. Cada colaboradora arranca limpia con `preparar_entorno.py`.

## Requisitos

- Python 3.10+
- [Ollama](https://ollama.com) corriendo (`ollama serve`)
- Modelo mínimo: `ollama pull llama3`

```bat
pip install -r requirements.txt
python preparar_entorno.py
iniciar_panel.bat
```

O:

```bat
python -m streamlit run panel_sombras.py
```

## Estructura

| Ruta | Rol |
|------|-----|
| `panel_sombras.py` | UI Streamlit («La Fragua») |
| `tuberia_paralela.py` | Pipeline 5 fases |
| `pre_digestor.py` | Aduana / checkpoint shards |
| `staging_fase2.py` / `correr_fase2_*.py` | Destilación batch |
| `correr_fase3_codice.py` | Persistencia Códice + Compostera |
| `manual_zonas.py` / `manual_v2/` | Manual zonificado (plantillas) |
| `arquitecto_archivo.py` | Chroma + escritura física |
| `prompts/` | Prompts Bibliotecario / Auditor / Escriba |
| `mapa_arquitectura.md` | **Índice de módulos** (léelo primero) |
| `tests/` | Regresión pipeline |

## Datos locales (no van a git)

Tras clonar, `preparar_entorno.py` deja:

- `manual_v2/` en plantillas vacías
- `data/` listo (Chroma se crea al primer uso)

No subas: `1M.txt`, `data/checkpoints/`, `data/staging_fase2/`, `data/chroma/`, volcados de `logs_caja_negra/`.

## Fases batch (referencia)

```bat
REM Fase 1 — Aduana / fascículos
ingest_checkpoint.py historial.txt --checkpoint-id mi_checkpoint

REM Fase 2 — Destilación (staging)
correr_fase2_destilacion.cmd

REM Fase 3 — Códice (con --sync en scripts completa)
correr_fase3_completa.cmd
```

Mantenimiento sin mega-corrida:

```bat
sincronizar_codice_fase3.cmd
reparar_manual_checkpoint.cmd
curar_manual_editorial.cmd
```

## Colaboración

1. Clonar este repo
2. `pip install -r requirements.txt`
3. `python preparar_entorno.py`
4. Leer `mapa_arquitectura.md`
5. Abrir issues/PRs sobre el pipeline Analista (no mezclar con ShadowHarmy)

## Licencia / uso

Código del Analista de Conversaciones — proyecto Monarca. Continuar desarrollo sobre esta estructura limpia.
