# Mapa de Arquitectura — Analista de Conversaciones (Monarca)

Documento de referencia para modo Ask. Describe la lógica central del proyecto sin reproducir código fuente. Las capas van de ingesta (entrada humana) a persistencia (Códice en `manual_v2/` + ChromaDB), formato **Manual de Ideas** en disco, y auditoría externa vía índice `diagnostico_cursor.md` + par binario en `logs_caja_negra/`.

---

## Capa de interfaz y orquestación

### panel_sombras.py

**Propósito Principal:** Es el punto de entrada interactivo del Analista de Conversaciones. Implementa la aplicación Streamlit «La Fragua» y concentra la orquestación de toda la corrida: ingesta de texto o archivos, ejecución del pipeline paralelo, auditoría con deduplicación, resolución de conflictos en el Tribunal, sincronización del manual zonificado y visualización del mapa neuronal del Códice.

**Flujo de Trabajo:** Al cerrar cada unidad (fase 5) captura escrituras físicas con desglose GUARDAR/ANIDAR/FUSIONAR_V2. **Fase 3:** auditoría ligera si Track A V5 firme sin `requiere_revision_s2`, sin conflicto y sin hint LLUVIA activo (no exige solo `bypass_consenso_v4`). **Fase 4 ráfaga:** `limpiar_buffer_rafaga_compostera` al iniciar lote.

**Dependencias y Conexiones:** Consume `tuberia_paralela`, `cola_ingesta`, `arquitecto_archivo`, `auditor_consejo`, `auditor_deduplicacion`, `clasificador`, `tribunal_conflictos`, `consejero_monarca`, `dashboard_ejecutivo`, `mapa_codice`, `monarca_pipeline`, `sistema_ui`, `memoria_temporal`, `manual_zonas` y `monarca_hardware`. Envía ideas etiquetadas al Arquitecto para persistencia y reportes de auditoría al usuario; delega el volcado técnico a `puente_cursor`.

### sistema_ui.py

**Propósito Principal:** Centraliza la capa visual del sistema en Streamlit bajo la estética «Sistema» (HUD). No contiene lógica de negocio del Analista; provee marcos, CSS, barras de progreso del pipeline y la animación de la licuadora que comunica al usuario en qué fase está el procesamiento.

**Flujo de Trabajo:** Al iniciar la app, `aplicar_tema_sistema` inyecta estilos globales. Durante una corrida, `render_pipeline_progreso` (barra fraccional 25/50/75/90 % por fase + subprogreso intra-fase) y `render_pre_digestor_progreso` (9 etapas S1–S3 con micro-barra por módulo) reflejan latidos reales vía `st.empty()` anti-flicker; `programar_entrada_licuadora` encola mensajes de log que `aplicar_entrada_licuadora_pendiente` muestra en la columna de ingesta. Para el mapa neuronal, `inyectar_malla_en_html_pyvis` enriquece el HTML generado por Pyvis.

**Dependencias y Conexiones:** No importa otros módulos del proyecto. Es consumido por `panel_sombras`, `dashboard_ejecutivo`, `consejero_monarca` y `mapa_codice`.

### dashboard_ejecutivo.py

**Propósito Principal:** Separa la vista humana resumida («Monarca») del volcado técnico destinado a herramientas externas de depuración. Construye resúmenes legibles del progreso y empaqueta la «caja negra» estructurada que alimenta `diagnostico_cursor.md`.

**Flujo de Trabajo:** Recibe el `session_state` de Streamlit tras cada corrida y, según el evento (éxito, conflicto, error, aborto), arma `construir_buzon_analista` con entrada procesada, ideas etiquetadas, traza de la licuadora, fase del pipeline al incidente y metadatos del panel. Ese buzón alimenta el volcado crudo en `logs_caja_negra/`; **no** se inyecta JSON completo en `diagnostico_cursor.md`. `construir_resumen_monarca` produce texto breve para el usuario; `render_dashboard_ejecutivo` pinta la vista compacta sin exponer JSON crudo en la UI principal.

**Dependencias y Conexiones:** Depende de `sistema_ui` para animación de log. Es consumido por `panel_sombras`, `consejero_monarca` y `puente_cursor` (que serializa el buzón a disco).

### consejero_monarca.py

**Propósito Principal:** Actúa como copiloto conversacional post-corrida orientado al operador humano. Ofrece un resumen ejecutivo en lenguaje natural sin duplicar la caja negra técnica, que permanece exclusivamente en `diagnostico_cursor.md`.

**Flujo de Trabajo:** Tras detectar una corrida pendiente de informe, genera un resumen local o consulta Ollama con contexto semántico filtrado (nunca el buzón completo). Al finalizar, invoca `persistir_caja_negra` para garantizar que el volcado técnico quede en disco y muestra al usuario un mensaje que remite a copiar el buzón para Cursor o Gemini.

**Dependencias y Conexiones:** Importa `dashboard_ejecutivo` y `sistema_ui`; usa lazy import de `puente_cursor` para escribir la caja negra. Es invocado desde `panel_sombras` en la «Sala del Trono».

### puente_cursor.py

**Propósito Principal:** Implementa el puente de fricción cero entre Monarca y el IDE. Genera `diagnostico_cursor.md` como **índice ligero** (metadatos + rutas + instrucciones de copia) y la caja negra binaria en `logs_caja_negra/` para auditoría con Cursor o Gemini.

**Flujo de Trabajo:** Tras cada corrida, `inferir_tipo_corrida` clasifica el evento (éxito, conflicto, error, aborto). `construir_buzon_analista` (vía `dashboard_ejecutivo`) arma el payload técnico; `escribir_modulos_caja_negra` persiste **dos archivos por lote** (append en ráfaga):
- `{base}_01_resumen_general.md` — inteligencia acumulada por unidad (S1/S2, tie-breaker, `destino_preferente`, track final, guillotina por unidad; **sin texto crudo**).
- `{base}_02_volcado_crudo.txt` — entrada cruda, JSON de telemetría/buzón (sin `licuadora_log`/`traza_licuadora` duplicados en el JSON) y **una sola** sección de traza licuadora por unidad.

`diagnostico_cursor.md` solo enlaza esos dos archivos e incluye comandos `Get-Content` para exportar a un LLM externo. Prefijo de lote: `caja_negra_rafaga_base` en ráfaga; fallback `caja_negra_ultimo_base` si la ráfaga ya cerró (evita volcados de una sola unidad). `_resolver_enrut_unidad` y `_inferir_track_final` leen el enrutamiento **de la unidad aislada** (`cola_enrutamiento_ejecutado` / `enrutamiento_v5`), no la traza global acumulada. `finalizar_reporte_rafaga_caja_negra` cierra el lote con métricas de escritura física desglosadas (GUARDAR / ANIDAR / FUSIONAR_V2 / Códice).

**Dependencias y Conexiones:** Usa lazy import de `dashboard_ejecutivo` y `cola_ingesta` (cierre de ráfaga). Invocado por `panel_sombras`, `consejero_monarca` y `tuberia_paralela` (conflictos). Salida: `diagnostico_cursor.md` + par de archivos en `logs_caja_negra/`.

### mapa_codice.py

**Propósito Principal:** Visualiza el Códice como grafo interactivo de bloques semánticos almacenados en ChromaDB y reflejados en `manual_v2/`. Permite al operador explorar relaciones entre fragmentos sin leer archivos completos.

**Flujo de Trabajo:** Obtiene bloques exportados desde el Arquitecto, filtra según criterios de vista (`filtrar_bloques_para_vista`), construye nodos y aristas con Pyvis (`construir_grafo_pyvis`) e inyecta estilos de malla vía `sistema_ui`. `render_mapa_codice` embebe el HTML en Streamlit dentro del panel principal.

**Dependencias y Conexiones:** Depende de `arquitecto_archivo`, `manual_zonas` y `sistema_ui`. Es renderizado desde `panel_sombras` como pestaña del edificio.

---

## Capa de ingesta, segmentación y cola

### segmentador_documento.py

**Propósito Principal:** Corresponde a la Columna 1 del walking skeleton: transforma documentos largos o exports de chat en unidades conversacionales digeribles, respetando límites semánticos y temporales antes de encolar.

**Flujo de Trabajo:** Recibe texto crudo o ruta de archivo y aplica `segmentar_texto`, `segmentar_texto_crudo` o `segmentar_tematico_cronologico` según el modo. Cada unidad (`UnidadDocumento`) incluye metadatos de fuente y orden; el resultado (`ResultadoSegmentacion`) alimenta la cola o el esqueleto headless. Opcionalmente consulta `hilo_sesion` para engrapar turnos cortos del Monarca al bloque anterior.

**Dependencias y Conexiones:** Depende de `hilo_sesion` y lazy `memoria_temporal`. Es consumido por `cola_ingesta`, `digerir_documento`, `esqueleto_monarca` y scripts de preparación de stress.

### cola_ingesta.py

**Propósito Principal:** Persiste la cola de trabajo en `data/cola_ingesta.json` para procesar una unidad a la vez de forma determinista, sobreviviendo reinicios de la aplicación.

**Flujo de Trabajo:** Expone encolado por texto pegado, archivo, lote analista, segmentación temática o **`encolar_desde_checkpoint`** (simulación sin Aduana). Cada entrada pasa validaciones (`validacion_codigo`) y puede registrar contexto en `maletin_efimero`. Modo `simulacion_checkpoint` inyecta `modo_simulacion` en `construir_meta_cola` para V5 sin `_triage_llm` (default `MONARCA_SIM_V5_ONLY=1`).

**Dependencias y Conexiones:** Importa `segmentador_documento`; lazy `maletin_efimero` y `validacion_codigo`. Consumido por `panel_sombras`, `digerir_documento`, `esqueleto_monarca` y scripts `preparar_*`.

### pre_digestor.py

**Propósito Principal:** Funciona como aduana entre el pegado manual del usuario y la cola oficial. Normaliza conversaciones crudas, separa voces, encapsula código embebido y pre-etiqueta unidades antes de que entren al pipeline costoso.

**Flujo de Trabajo:** `pre_digestar` recibe texto bruto y elige ruta V2 (Masticador LLM con supervisores S1–S4) o heurística legacy según configuración. Con `checkpoint_dir` / `MONARCA_CHECKPOINT` exporta fascículos vía `staging_checkpoint`. En modo LLM, `partir_modulos_conversacion` aplica guillotina mecánica por **abismo** (6+ saltos de línea consecutivos, `\n{6,}`) antes de desollar código y S1–S4. `ensamblar_unidad_desde_turno_pre` construye Markdown V4, **`ficha_bibliotecario`** (S4) y registra cabeceras de andamiaje en **`contrato_andamiaje`** (`MetaPreDigestor`). Produce `UnidadDigerida` con perfil de intención y `radiografia_ia`; las unidades estandarizadas se encolan.

**Modelo de contrato (purga):** El pre-digestor ensambla voces **sin truncar** (`texto_arquitecto` / `texto_ia` íntegros en ruta operativa); `limpiar_andamiaje_operativo` **resta** cabeceras del contrato + bloques `MARCA_CONTRADICCION_CODICE` (regex de rescate agnóstica al emoji), `**IA (PREGUNTA_CIERRE):**` y marcas legacy; **`_recuperar_carnita_codice`** reinyecta `voces.texto_ia` o reserva EXPLICACION_UTIL si la purga pierde >30 % de caracteres, deja frase sin cerrar o texto muy corto (la compresión agresiva queda en `formatear_manual_de_ideas` / Manual Lite). La UI/telemetría puede seguir usando la conversión legacy.

**Dependencias y Conexiones:** Depende de `monarca_io`; lazy `masticador_llm`, `supervisores_aduana` y `perfil_posibilidad`. Invocado desde `panel_sombras` en ingesta directa; probado en `tests/test_pre_digestor.py`.

### masticador_llm.py

**Propósito Principal:** Orquestador V4 del pre-digestor basado en LLM. Parte la conversación en turnos y coordina tres supervisores especializados por turno para extraer voces, intención y temas antes de la clasificación formal.

**Flujo de Trabajo:** `partir_turnos_conversacion` divide el texto; por cada turno, invoca secuencialmente supervisores S1 (voces), S2 (clasificación/intención) y S3 (temas), ensamblados en `ResultadoMasticado`. `masticar_texto_llm` devuelve unidades pre-etiquetadas listas para `pre_digestor.estandarizar_unidad`.

**Dependencias y Conexiones:** Depende de `monarca_io`, `supervisores_aduana` y `monarca_modelos`. Es consumido exclusivamente por `pre_digestor`.

### supervisores_aduana.py

**Propósito Principal:** Agrupa los tres supervisores del Masticador: separación de voces (S1), pulido y clasificación de intención con semáforo (S2), y etiquetado temático hint (S3). Cada uno es una llamada LLM acotada con prompts especializados.

**Flujo de Trabajo:** `supervisor_2_clasificar` asigna semáforo en **7 dimensiones**; `PerfilIntencion` persiste las siete claves en metadatos (sin truncar a 4). `dominante_hint` prioriza orden → especificación → visión → …

**Dependencias y Conexiones:** Depende de `monarca_io` y `monarca_modelos`. Consumido por `masticador_llm`.

### perfil_posibilidad.py

**Propósito Principal:** Define el semáforo de intención (verde, amarillo, rojo) usado por S2/S3 del pre-digestor y por el agrupador de lotes temáticos. Sustituye pesos numéricos opacos por categorías interpretables para enrutamiento.

**Flujo de Trabajo:** `normalizar_perfil_posibilidad` estandariza la salida del supervisor (7 claves; acepta % legacy en las 4 originales); `dominante_hint` elige la categoría principal con prioridad **orden → especificación → visión → confirmación → respuesta → idea → pregunta**; `etiquetas_s3_verdes` filtra temas de alta confianza. `formatear_perfil_posibilidad` produce texto legible para logs y metadatos de cola.

**Dependencias y Conexiones:** Sin dependencias internas del proyecto. Consumido por `supervisores_aduana`, `pre_digestor` y `lote_tematico`.

### hilo_sesion.py

**Propósito Principal:** Mantiene un buffer de hilo de sesión que engrapa respuestas cortas de aprobación del Monarca al bloque conversacional anterior, evitando fragmentar instrucciones de una sola línea en unidades aisladas.

**Flujo de Trabajo:** `es_aprobacion_monarca` detecta turnos breves; `debe_engrapar_por_perfil_v4` / `debe_preservar_hilo_encadenamiento` gobiernan encadenamiento (solo si `enrutamiento_v5.debe_encadenar` + turno corto). **`reset_aislamiento_unidad`** purga `ultimo_bloque` al inicio de cada unidad de ráfaga (anti bola de nieve); `continua_lote` es metadata S3, **no** arrastra bloques completos. `registrar_hilo_post_proceso` guarda solo el fragmento de la unidad actual. Hints V4 (`pregunta_cierre`, `explicacion_util`) se preservan solo en encadenamiento explícito.

**Dependencias y Conexiones:** Lazy `triage_consenso`. Consumido por `segmentador_documento`, `estado_unidad`, `tuberia_paralela`, `lote_tematico`.

### memoria_temporal.py

**Propósito Principal:** Implementa la Columna 2 del esqueleto: cursor documental con inferencia de fecha y peso temporal (legacy vs reciente) para contextualizar unidades dentro de exports largos.

**Flujo de Trabajo:** `inferir_fecha_desde_texto` extrae marcas temporales del chat; `clasificar_peso_temporal` asigna relevancia; `registrar_contexto_pegado` y `leer_contexto_temporal` mantienen estado entre unidades. `formatear_linea_temporal` genera prefijos que el clasificador y el Arquitecto pueden usar como contexto.

**Dependencias y Conexiones:** Sin imports locales. Consumido por `panel_sombras`, `segmentador_documento`, `tribunal_conflictos` y `autonomia_codice`.

### maletin_efimero.py

**Propósito Principal:** Almacena bloques de código y contexto técnico efímero solo en RAM durante una corrida, evitando persistir snippets incompletos en Chroma mientras el Traductor y la compostera los procesan.

**Flujo de Trabajo:** `registrar_maletin` asocia código extraído a un ID de unidad; `contexto_para_analista` y `apoyo_maletin_para_compostera` recuperan contexto para prompts; `cristalizar_maletin_en_modulo` convierte en módulo persistible cuando está completo; `purgar_desde_cola` limpia al completar la unidad.

**Dependencias y Conexiones:** Sin imports locales. Consumido por `cola_ingesta`, `tuberia_paralela` y `traductor_funciones`.

### validacion_codigo.py

**Propósito Principal:** Guardia de integridad en la ingesta: detecta código truncado en el origen y rechaza reingesta accidental de metadatos del pipeline (YAML/JSON de caja negra) que contaminarían el Códice.

**Flujo de Trabajo:** `detectar_codigo_incompleto_en_origen` analiza fences y cierres de bloques; `detectar_metadatos_pipeline_reingestados` busca firmas de volcados anteriores. Se invoca al encolar para bloquear o advertir antes de gastar tokens en el pipeline completo.

**Dependencias y Conexiones:** Sin imports locales. Consumido por `cola_ingesta` en lazy import.

### estado_unidad.py

**Propósito Principal:** Resetea selectivamente el lienzo de Streamlit entre unidades de la cola para evitar arrastre de ideas, reportes o flags de la unidad anterior hacia la siguiente.

**Flujo de Trabajo:** `reset_estado_unidad(meta_cola=…)` limpia auditoría/Chroma/ideas y delega **`reset_aislamiento_unidad`** (buffer aislado por unidad). Ya no usa `preservar_hilo` por `continua_lote`.

**Dependencias y Conexiones:** `hilo_sesion`. Invocado desde `panel_sombras` y `tuberia_paralela`.

### lote_tematico.py

**Propósito Principal:** Agrupa unidades consecutivas de la cola en bandas temáticas según concordancia de etiquetas S3, habilitando ensamblaje temático de sesión en lugar de procesar cada fragmento de forma aislada.

**Flujo de Trabajo:** `agrupar_unidades_en_lotes` por concordancia S3; `continua_lote` es **solo metadata** de banda (no preserva buffer). `debe_preservar_hilo_para_unidad` delega en V5 + turno corto. `cerrar_memoria_banda_lote` purga al cerrar lote.

**Dependencias y Conexiones:** Lazy import de `perfil_posibilidad`. Consumido por `tuberia_paralela` y `cola_ingesta`.

---

## Capa pipeline Map-Reduce (La Licuadora)

### tuberia_paralela.py

**Propósito Principal:** Orquestador central de La Licuadora: ejecuta la fase MAP en paralelo (destilación, clasificación por fragmento) y la fase REDUCE secuencial (ensamblaje, pasaportes, persistencia), con soporte para modo brainstorm y escritura del buzón al cierre.

**Flujo de Trabajo:** `ejecutar_tuberia_paralela` recibe texto de una unidad de cola; **`reset_aislamiento_unidad`** purga el buffer hilo al inicio (anti bola de nieve). **`_aplica_bypass_consenso_v4`** omite el Juez LLM solo si `calcular_enrutamiento_v5` devuelve destino firme **y** `v5_requiere_juicio_llm` es falso (conflictos LLUVIA+orden_cerrada, `requiere_revision_s2`, destino neutral o corrección por contenido reactivan `evaluar_triage_consenso`). En bypass V4 Track A: `extraer_carnita_bypass_v4` → **`sanitizar_texto_track_a`** (Escriba mecánico vía `limpiar_andamiaje_operativo`) **antes** del MAP/clasificador; marca `bypass_consenso_v4` en `meta_pre_digestor` (propagado a `cola_contexto` vía panel). Aplica flags, separador, carnicero, MAP, ensamblador Escriba, pasaportes, triage V5 y Arquitecto. **Ruteo soberano:** `calcular_enrutamiento_v5` sin Filtro 2. **Track B post-compostera:** `registrar_hilo_post_proceso` solo si `debe_encadenar_turno_v5` o hilo engrapado — buffer en cero tras unidad aislada.

**Dependencias y Conexiones:** Depende de `carnicero`, `separador_tierras`, `destilador`, `clasificador`, `ensamblador`, `analista_guardia`, `traductor_funciones`, `monarca_pipeline`, `monarca_io`, `monarca_hardware`. Invocado desde `panel_sombras`; es el corazón del procesamiento batch.

### separador_tierras.py

**Propósito Principal:** Separa texto narrativo de bloques fenced de código antes del Carnicero semántico, permitiendo que el Traductor procese código sin contaminar embeddings de prosa conversacional.

**Flujo de Trabajo:** `separar_tierras` parsea el texto en segmentos de prosa y objetos `BloqueCodigo`; `bloque_codigo_es_operativo` filtra snippets triviales; `unidad_es_codigo_dominante` decide si la unidad entera debe ir por vía técnica. La prosa continúa al Carnicero; el código va al maletín y al Traductor.

**Dependencias y Conexiones:** Depende de `monarca_io`. Consumido por `tuberia_paralela` y `traductor_funciones`.

### carnicero.py

**Propósito Principal:** Segmentador semántico basado en embeddings (`sentence-transformers`) que convierte bloques de texto largos en fragmentos cohesivos antes de destilación y clasificación.

**Flujo de Trabajo:** `procesar` embeddea oraciones o párrafos y fusiona por similitud coseno; `presegmentar_masivo` y `fragmentar_conversacion_masiva` optimizan exports grandes; `agrupar_bloques_tematicos_cronologicos` respeta orden temporal en modo stress. Devuelve `list[str]` de fragmentos candidatos.

**Dependencias y Conexiones:** Depende de `monarca_io`. Consumido por `tuberia_paralela`.

### destilador.py

**Propósito Principal:** Purifica cada fragmento eliminando paja conversacional y meta del LLM, conservando reglas técnicas, umbrales y pasos operativos que deben entrar al Códice.

**Flujo de Trabajo:** `procesar` purifica fragmentos: en **V4 Track A** la tubería usa destilación mecánica (`extirpar_andamiaje_pre_digestor`) sin Ollama; en otros casos envía a Ollama con prompt de editor técnico y valida contra patrones anti-meta. `_texto_fallback_v4` reconstruye carnita desde voces S1 si la purga vacía el bloque.

**Dependencias y Conexiones:** Depende de `monarca_io`, `monarca_pipeline`, `manual_zonas` y `monarca_modelos`. Consumido por `tuberia_paralela` y `traductor_funciones`.

### clasificador.py

**Propósito Principal:** Etiquetador multi-etiqueta semántica que asigna de una a tres ramas del manual (`LISTA_MAESTRA_ETIQUETAS`) a cada idea purificada, produciendo objetos `IdeaEtiquetada` listos para ensamblaje y pasaporte.

**Flujo de Trabajo:** `procesar` consulta Ollama con taxonomía viva de `manual_zonas`; `ideas_a_json` serializa para auditoría. Las etiquetas determinan fragmento destino en `manual_v2/` y peso en triage Track A/B.

**Dependencias y Conexiones:** Depende de `monarca_io`, `manual_zonas`, `monarca_pipeline` y `monarca_modelos`. Consumido por `tuberia_paralela` y `panel_sombras`.

### ensamblador.py

**Propósito Principal:** Combiner REDUCE + **Escriba Sanitario** pre-Bibliotecario: purga meta conversacional y estructura bloques en Markdown RAG estricto antes de Chroma.

**Flujo de Trabajo:** `ensamblar_lote` y `ensamblar_tematica_sesion` delegan en **`prompts.escriba_ensamblador`** (`aplicar_escriba_a_textos`): purga mecánica (`limpiar_andamiaje_operativo`) + Ollama con prompt unificado. **Sin concatenación silenciosa** — si el LLM falla, conserva el mejor fragmento purgado único (`degradacion_escriba`). Bloques código/atajo omiten reescritura LLM.

**Dependencias y Conexiones:** Depende de `monarca_pipeline`, `prompts.escriba_ensamblador`. Consumido por `tuberia_paralela`.

### analista_guardia.py

**Propósito Principal:** Capa de pre-arquitectura que emite pasaportes de Capa 1 (cimientos), Capa 2 (estrategia activa) o Capa 3 (incubación/inbox) antes de que el Bibliotecario Maestro decida persistencia en el Arquitecto.

**Flujo de Trabajo:** `emitir_pasaporte` (LLM) dictamina madurez; `aplicar_protocolo_cero_destruccion` **solo decora** cuarentena si ya hay `PASAPORTE_C3` del Analista (el regex `detectar_idea_destructiva` es hint para Auditor, no trigger de ruteo). `emitir_pasaportes_lote` procesa batches post-ensamblaje. El pasaporte acompaña al bloque hasta `persistir_bloque` / `prompts.bibliotecario_maestro`.

**Dependencias y Conexiones:** Depende de `manual_zonas`, `monarca_pipeline`, `monarca_io` y `monarca_modelos`. Consumido por `tuberia_paralela` y `track_b_incubacion`.

### traductor_funciones.py

**Propósito Principal:** Convierte bloques de código operativo en protocolos estandarizados del Códice (apéndices técnicos en prosa estructurada), cerrando el ciclo código → regla persistible.

**Flujo de Trabajo:** `procesar_bloque` toma un `BloqueCodigo`, opcionalmente destila vía `destilador`, mapea a zona del manual y formatea salida. `procesar_bloques` itera maletines; `formatear_apendice_tecnico` genera markdown listo para el Arquitecto.

**Dependencias y Conexiones:** Depende de `destilador`, `separador_tierras`, `manual_zonas`, `monarca_io` y `monarca_pipeline`. Consumido por `tuberia_paralela`.

### triage_consenso.py

**Propósito Principal:** Motor de enrutamiento Track A (producción directa en manual raíz) versus Track B (sandbox/incubación vectorial), basado en consenso semántico y metadatos V5 del pre-digestor.

**Flujo de Trabajo:** `evaluar_triage_consenso` cuando el bypass V4 no aplica. `calcular_enrutamiento_v5`: **pregunta S2 verde → Compostera siempre**; tie-breaker y VIP evalúan **solo anexo Monarca** (IA = contexto). `hint_lluvia_compostera` bloquea tie-breaker salvo cierre Monarca. `v5_requiere_juicio_llm` suspende bypass en conflictos. `_detectar_idea_estrategica_madura` exige cierre Monarca o S2 orden/especificación — nunca prosa táctica de la IA sola.

**Dependencias y Conexiones:** Depende de `monarca_modelos` y `pipeline_conversacion` (`contenido_es_tactico_operativo`). Consumido por `tuberia_paralela`, `track_b_incubacion` y lazy desde `hilo_sesion` y `puente_cursor`.

### track_b_incubacion.py

**Propósito Principal:** Implementa Track B: compostera vectorial que busca semillas similares en zona sandbox de Chroma, fusiona con LLM y purga duplicados antes de promover o mantener en incubación.

**Flujo de Trabajo:** `ejecutar_track_b` destila, consulta Chroma y **buffer ráfaga** (`limpiar_buffer_rafaga_compostera` al inicio del lote) antes de Escriba — misma etiqueta en el lote consolida vía ANIDAR aunque Chroma vaya rezagado. Persiste en sandbox vía `sincronizar_seccion_sandbox`. **`_reactor_fusion_semantica`**: `FUSIONAR_V2` solo con sim ≥ 0.90; sim 0.72–0.89 → `ANIDAR`; sin similitud → `GUARDAR`.

**Dependencias y Conexiones:** Depende de `analista_guardia`, `arquitecto_archivo`, `monarca_modelos`, `manual_zonas` y `monarca_pipeline`. Invocado desde `tuberia_paralela` cuando triage indica Track B.

---

## Capa persistencia, Códice y Tribunal

### arquitecto_archivo.py

**Propósito Principal:** Arquitecto de persistencia: vectoriza en ChromaDB, deduplica contra el Códice existente, aplica decisiones del Bibliotecario Maestro, escribe fragmentos en `manual_v2/` y sincroniza índice maestro con embeddings.

**Flujo de Trabajo:** `procesar_lote` → Bibliotecario Maestro → `_ajustar_decision_piramide` (guard anti-Frankenstein) → `persistir_bloque`. **`merge_updates`** delega en **`fusionar_con_escriba`** — sin concat; fallo → ANIDAR. Prompt §1c **`estado_tiempo`** (`implementado` | `a_futuro` | `desactualizado`) en JSON del Maestro; persiste en Chroma vía `_metadata_bloque` / `_guardar_nuevo`. Hint V5 `estado_tiempo_hint` llega al prompt cuando la Brújula promueve desde triage. **`REEMPLAZAR` / `EVOLUCIONAR`:** telemetría `[⚠️ ARQUITECTO] NODO DESTRUIDO/REEMPLAZADO`; archivado marca `estado_tiempo=desactualizado`.

**Dependencias y Conexiones:** `monarca_io`, `monarca_modelos`, `manual_zonas`, `prompts.bibliotecario_maestro`, `prompts.escriba_ensamblador`.

### manual_zonas.py

**Propósito Principal:** Fuente de verdad del mapa de fragmentos zonificados en `manual_v2/`: define `MANUAL_ZONAS`, resuelve etiqueta → archivo `.md`, lee/escribe zonas y gestiona el inbox de huérfanos (`00_inbox_huerfanos.md`). Provee `formatear_manual_de_ideas` — **formato universal** Track A y Track B.

**Flujo de Trabajo:** `formatear_manual_de_ideas`: YAML ligero + cuerpo RAG Escriba (`## 💡` + `### 🎯/⚙️/⚠️` detectado vía `es_cuerpo_rag_escriba`) **o** legacy `## 💡 Ideas Centrales (Manual)` + `<details>` contexto colapsado.

**Dependencias y Conexiones:** Sin imports locales (stdlib). Consumido por casi toda la capa de persistencia, clasificación, destilación y UI.

### manual_indice.py

**Propósito Principal:** Capa de coordenadas entre etiquetas y fragmentos que evita imports circulares entre pipeline y zonas. Provee contexto filtrado para prompts de auditoría y deduplicación.

**Flujo de Trabajo:** `fragmentos_desde_lote` lista archivos relevantes para un batch de ideas; `extraer_seccion_por_etiqueta` obtiene sección acotada; `construir_contexto_filtrado` arma ventana de manual para obreros del auditor sin cargar todo el Códice.

**Dependencias y Conexiones:** Lazy import de `manual_zonas` y `monarca_pipeline`. Consumido por `auditor_deduplicacion` y `panel_sombras`.

### lexicon_dominio.py

**Propósito Principal:** Glosario aprendido que mapea términos técnicos del dominio del usuario a vocabulario normalizado del Códice, reduciendo ambigüedad en clasificación y refactorización del manual.

**Flujo de Trabajo:** `extraer_mapeos_desde_texto` detecta pares en notas del usuario; `registrar_mapeos` persiste; `aplicar_lexicon` transforma texto antes de clasificar o persistir; `refactorizar_manual` propaga cambios de terminología en zonas existentes.

**Dependencias y Conexiones:** Depende de `monarca_io`. Consumido por `panel_sombras` y `preparar_entorno`.

### auditor_deduplicacion.py

**Propósito Principal:** Pre-auditoría soberana: clasifica ideas según la **acción efectiva** del Arquitecto (`accion` en `archivo_resultados`), no el JSON crudo del Maestro cuando hubo coerción (FUSIONAR → GUARDAR sin candidatos). Detecta GAP_SYNC vía `prompts.auditor_soberano` y alimenta memoria al Consejo LLM.

**Flujo de Trabajo:** `evaluar_ideas_contra_manual` recibe `resultados_arquitecto`; `_clasificacion_desde_maestro` prioriza `accion_arquitecto` sobre `veredicto_maestro.veredicto` y expone `coercion_aplicada`; `filtrar_zonas_por_novedad` reduce contexto; `formatear_contexto_deduplicacion` arma memoria para obreros. Consejo LLM siempre corre (sin bypass mecánico por umbral).

**Dependencias y Conexiones:** Depende de `manual_indice`, `manual_zonas`, `monarca_pipeline`, `arquitecto_archivo` (retrieval) y `prompts.auditor_soberano`. Consumido por `auditor_consejo` y `panel_sombras`.

### auditor_consejo.py

**Propósito Principal:** Ejecuta dos obreros Ollama en paralelo que redactan reportes de auditoría sobre las ideas procesadas, más un supervisor que compila un informe único sin modificar Chroma ni el manual.

**Flujo de Trabajo:** `ejecutar_obreros_paralelos` lanza hilos con contexto deduplicado; `llamar_obrero_con_reintentos` tolera fallos de Ollama; `compilar_reporte_supervisor` fusiona visiones y aplica `sanitizar_reporte_auditor` de deduplicación. El reporte alimenta la UI de revisión humana pre-sync.

**Dependencias y Conexiones:** Depende de `monarca_modelos` y `auditor_deduplicacion`. Invocado desde `panel_sombras` tras La Licuadora.

### prompts/bibliotecario_maestro.py

**Propósito Principal:** Prompt Maestro soberano del Bibliotecario — único juez semántico para colisión, veredicto y jerarquía piramidal (Madre/Hija).

**Flujo de Trabajo:** `construir_prompt_maestro` empaqueta idea + top-K Chroma + zona destino; con **0 candidatos** inyecta §3.1 Regla de Hierro (solo `GUARDAR`); §1 **Pirámide vs Fusión** — `FUSIONAR` solo misma regla táctica; derivados/adyacentes → `GUARDAR`/`ANIDAR`; `aplicar_guard_piramide` degrada `FUSIONAR` si `relacion` es `paralela`/`sin_relacion`. `invocar_bibliotecario_maestro` llama Ollama y normaliza con `num_candidatos=len(candidatos)`; default de fallo JSON: `GUARDAR` (no `FUSIONAR`). Sandbox/compostera: `conflicto_tribunal` siempre false.

**Dependencias y Conexiones:** Depende de `monarca_modelos`. Consumido por `detector_conflictos` y `arquitecto_archivo`.

### prompts/escriba_ensamblador.py

**Propósito Principal:** Prompt unificado **Escriba-Ensamblador** — purga meta conversacional y formato Markdown RAG estricto para ensamblaje pre-Bibliotecario y fusión Chroma.

**Flujo de Trabajo:** `sanitizar_texto_track_a` / `purgar_previo_escriba` (mecánico vía `limpiar_andamiaje_operativo`); `aplicar_escriba_a_textos` y `fusionar_con_escriba` (Ollama). Post-proceso `_recortar_desde_primer_rag` (guillotina meta); validación `### ⚠️` sin genéricos. Sin concatenación silenciosa — fallo → `degradacion_fusion` / mejor fragmento único. Plantilla: `## 💡` · `### 🎯 Contexto y Trigger` · `### ⚙️ Lógica Operativa` · `### ⚠️ Restricciones`.

**Dependencias y Conexiones:** `pipeline_purga`, `monarca_modelos`. Consumido por `ensamblador`, `arquitecto_archivo`, `tuberia_paralela`, `track_b_incubacion`, `manual_zonas`, `panel_sombras` (purga pre-auditoría).

### detector_conflictos.py

**Propósito Principal:** Columna 3 fase 1: recuperación Chroma (top-3, sin umbral) + delegación al Prompt Maestro antes de persistir.

**Flujo de Trabajo:** `_recuperar_candidatos` → `evaluar_colision` / `evaluar_colision_holistica` invocan `invocar_bibliotecario_maestro`. Python solo parsea JSON y enruta; no hay regex ni umbrales de decisión. `debe_escanear_colision` gatea solo destino Códice (no similitud).

**Dependencias y Conexiones:** Depende de `arquitecto_archivo` (retrieval), `prompts.bibliotecario_maestro` y `monarca_modelos`. Consumido por `triage_consenso`, `arquitecto_archivo`, `esqueleto_monarca` y `autonomia_codice`.

### tribunal_conflictos.py

**Propósito Principal:** Cuarentena de conflictos: registra tickets en `data/conflictos_pendientes/` hasta que el Monarca decida derogar regla A, descartar propuesta B o declarar excepción.

**Flujo de Trabajo:** `registrar_ticket` persiste JSON con briefing; `listar_pendientes` y `resumen_tribunal` alimentan la UI; `construir_briefing_tribunal` resume para humano sin stacktrace (eso va al buzón); `resolver_ticket` aplica decisión y desbloquea persistencia. Constantes `DECISION_DEROGAR_A`, `DECISION_DESCARTAR_B` y `DECISION_EXCEPCION` tipifican resoluciones.

**Dependencias y Conexiones:** Lazy import de `memoria_temporal`. Consumido por `panel_sombras` y `esqueleto_monarca`.

---

## Capa núcleo e infraestructura

### monarca_pipeline.py

**Propósito Principal:** Fachada de retrocompatibilidad (~416 líneas, 194 símbolos en `__all__`). No contiene lógica de negocio: re-exporta explícitamente funciones y constantes desde los seis submódulos `pipeline_*` para que los consumidores externos sigan importando desde `monarca_pipeline` sin cambios.

**Flujo de Trabajo:** Al importar el módulo, delega en `pipeline_flags`, `pipeline_conversacion`, `pipeline_purga`, `pipeline_etiquetas`, `pipeline_inbox` y `pipeline_bypass`. No orquesta corridas ni ejecuta transformaciones; actúa como punto de entrada único y estable del contrato público del pipeline compartido.

**Dependencias y Conexiones:** Importa únicamente los seis submódulos del pipeline. Consumido transversalmente por `tuberia_paralela`, `pre_digestor`, `masticador_llm`, `supervisores_aduana`, `destilador`, `clasificador`, `ensamblador`, `analista_guardia`, `traductor_funciones`, `triage_consenso`, `track_b_incubacion`, `arquitecto_archivo`, `auditor_deduplicacion`, `panel_sombras`, `segmentador_documento`, `cola_ingesta`, `manual_indice`, `manual_zonas`, `separador_tierras`, `hilo_sesion`, `maletin_efimero`, `autonomia_codice` y tests de regresión.

### pipeline_flags.py

**Propósito Principal:** Flags de entrada, modos brainstorm/diseño y agrupación temática de sesión (12 símbolos, ~133 líneas). Centraliza el parseo de directivas al inicio del volcado (`[BRAINSTORM]`, `[MODO:…]`) y la lógica de enrutamiento temático hacia archivos `00_brainstorm*.md`.

**Flujo de Trabajo:** `extraer_flags_entrada` separa metadatos del cuerpo; `es_modo_brainstorm` y `es_modo_diseno` deciden la ruta de procesamiento; `detectar_tema_sesion`, `agrupar_ideas_por_tema` y `etiqueta_por_tema` agrupan ideas por banda temática; `append_brainstorm` persiste resúmenes en el archivo brainstorm correspondiente.

**Dependencias y Conexiones:** Imports perezosos hacia `pipeline_conversacion` cuando requiere heurísticas de documento de diseño. Consumido vía fachada `monarca_pipeline` por `tuberia_paralela`, `segmentador_documento` y `panel_sombras`.

### pipeline_conversacion.py

**Propósito Principal:** Segmentación conversacional, voz Arquitecto/IA y jerarquía de autoridad (75 símbolos, ~1.102 líneas). Es el submódulo más voluminoso: guillotina por mega-espacio, partición de exports Gemini continuos, inyección espacial `[01]`/`[02]` y clasificación de roles conversacionales.

**Flujo de Trabajo:** `partir_mega_bloques` y `partir_modulos_conversacion` dividen volcados en módulos turno usando el **abismo** del Arquitecto (6+ `\n` consecutivos, espacios en líneas vacías permitidos); solo si no hay abismo aplica segmentación Gemini. `sanitizar_modulo_guillotina` limpia bordes antes de S1; `segmentar_multiples_turnos_gemini` alterna voces sin marcas explícitas; `numerar_lineas_referencia_espacial` y `cortar_lineas_por_coordenadas` soportan el corte bisturí de supervisores; `_segmentar_bloques_contiguos`, `_puntaje_voz_arquitecto`/`_puntaje_voz_ia` y `parsear_jerarquia_autoridad` resuelven autoridad y destino por contenido.

**Dependencias y Conexiones:** Imports perezosos hacia `pipeline_etiquetas` y `pipeline_purga` para evitar ciclos circulares. Consumido vía fachada por `pre_digestor`, `masticador_llm`, `supervisores_aduana`, `triage_consenso`, `cola_ingesta`, `segmentador_documento` y `separador_tierras`.

### pipeline_purga.py

**Propósito Principal:** Anti-meta LLM, purificación de manual y purga de contenido del Códice (54 símbolos, ~780 líneas). Elimina artefactos conversacionales, servilismo, ecos de prompt y código crudo antes de persistir en `manual_v2/`.

**Flujo de Trabajo:** `limpiar_andamiaje_operativo` purga contractual + `_recuperar_carnita_codice`; consumido por **`prompts.escriba_ensamblador.sanitizar_texto_track_a`** en bypass V4 (post-carnita, pre-MAP). `purgar_contenido_codice` sintetiza bloques legacy; `MARCA_CONTRADICCION_CODICE` unifica inyección y purga.

**Dependencias y Conexiones:** Imports perezosos hacia `pipeline_bypass` y `pipeline_conversacion`. Consumido vía fachada por `destilador`, `tuberia_paralela`, `traductor_funciones`, `manual_zonas`, `track_b_incubacion` y `maletin_efimero`.

### pipeline_etiquetas.py

**Propósito Principal:** Inferencia de etiquetas, fragmentos destino y grafo multi-rama (21 símbolos, ~309 líneas). Traduce contenido técnico en etiquetas de taxonomía viva y decide el archivo `.md` destino en `manual_v2/`.

**Flujo de Trabajo:** **`veto_cuarentena_c3`** tiene prioridad absoluta sobre S3/V5/heurística cuando el Analista dictaminó **`PASAPORTE_C3`** / `cuarentena_destructiva` (sin auto-trigger regex). Jerarquía de destino: **Veto C3 > S3/clasificador (`etiqueta_autoridad_firme`) > heurística catch-all**. `inferir_etiqueta_por_contenido` solo corrige comodines; `corregir_etiqueta_idea` respeta autoridad S3 y no mueve fragmento si hay veto C3; `expandir_sync_grafo` gestiona ramas indirectas del grafo.

**Dependencias y Conexiones:** Imports perezosos hacia `pipeline_conversacion`, `pipeline_flags` y `pipeline_purga`. Consumido vía fachada por `clasificador`, `triage_consenso`, `arquitecto_archivo`, `auditor_deduplicacion`, `detector_conflictos`, `autonomia_codice` y `hilo_sesion`.

### pipeline_inbox.py

**Propósito Principal:** Protocolo cero destrucción, inbox anti-duplicado y validación de reportes (20 símbolos, ~330 líneas). Protege el Códice contra ideas destructivas y evita duplicados en `00_inbox_huerfanos.md`.

**Flujo de Trabajo:** `detectar_idea_destructiva` es **hint léxico** para `validar_reporte_auditoria` (no ruteo); `aplicar_protocolo_cero_destruccion` inyecta **`MARCA_CONTRADICCION_CODICE`** solo con `PASAPORTE_C3` del Analista; `fragmento_sync_permitido` refuerza el veto C3 en sync; `escudo_duplicados_inbox` y `inbox_permite_anexar` aplican cuarentena por similitud (`UMBRAL_DEDUP_INBOX`); `compilar_reporte_gap_sync` genera reportes accionables cuando Chroma tiene información que el manual no refleja.

**Dependencias y Conexiones:** Imports perezosos hacia `pipeline_etiquetas` y `pipeline_purga`. Consumido vía fachada por `analista_guardia`, `arquitecto_archivo`, `panel_sombras` y `auditor_deduplicacion`.

### pipeline_bypass.py

**Propósito Principal:** Brainstorm, síntesis temática y meta-triage del pre-digestor (12 símbolos, ~287 líneas). Atiende rutas especiales de Track A/B que evitan el pipeline MAP completo o condensan pláticas exploratorias.

**Flujo de Trabajo:** `destilar_para_brainstorm` resume para `00_brainstorm*.md`; `extraer_carnita_bypass_v4` extrae coordenadas conversacionales útiles sin reescritura LLM; `extirpar_andamiaje_pre_digestor(texto, para_operativo=False|True)` limpia metadatos S1/S2/S3 — con `para_operativo=True` conserva cabeceras `### […]` originales para la purga contractual; `sintetizar_diseno_tres_piezas` y `sintetizar_idea_arbitraje_mercado` colapsan diseños extensos; `extirpar_meta_triage_destilado` purga comentarios meta en salida compostera Track B.

**Dependencias y Conexiones:** Imports perezosos hacia `pipeline_conversacion` y `pipeline_purga`. Consumido vía fachada por `tuberia_paralela`, `pre_digestor`, `masticador_llm`, `panel_sombras` y `destilador`.

### monarca_modelos.py

**Propósito Principal:** Enrutador de modelos Ollama locales: asigna rol Director (generalista), Juez Supremo (selector UI / ingeniería) e Ingeniero (código) según tipo de tarea.

**Flujo de Trabajo:** `modelo_director`, `modelo_juez_supremo` y `modelo_ingeniero` leen configuración de entorno; `resumen_roles` documenta asignación para UI (`modelo_juez_supremo` solo selector en panel — sin escalado pairwise). `requiere_juez_supremo` eliminado. Todos los módulos LLM consultan aquí en lugar de hardcodear nombres de modelo.

**Dependencias y Conexiones:** Sin imports locales. Consumido por clasificador, destilador, ensamblador, analista_guardia, arquitecto_archivo, auditor_consejo, masticador_llm, supervisores_aduana, triage_consenso, track_b_incubacion y detector_conflictos.

### monarca_io.py

**Propósito Principal:** Capa de E/S segura: consola compatible Windows/Streamlit, sanitización de entrada Unicode y logging unificado a terminal.

**Flujo de Trabajo:** `instalar_consola_segura` configura stdout al arranque; `sanitizar_texto_entrada` normaliza pegados; `log_terminal` escribe trazas con prefijos de módulo; `silenciar_consola` suprime ruido de librerías en corrida batch.

**Dependencias y Conexiones:** Sin imports locales. Consumido transversalmente por pipeline, UI, pre-digestor y Arquitecto.

### monarca_hardware.py

**Propósito Principal:** Perfil de hardware por defecto (i7, 32 GB RAM, RTX 4060) que define paralelismo MAP y concurrencia Ollama sin que cada módulo calcule workers ad hoc.

**Flujo de Trabajo:** Exporta `MAP_WORKERS`, `OLLAMA_PARALLEL_DEFAULT` y `PERFIL_HARDWARE` como constantes leídas al importar. `tuberia_paralela` y `auditor_consejo` ajustan pools de hilos según estos valores.

**Dependencias y Conexiones:** Sin imports locales. Consumido por `tuberia_paralela`, `panel_sombras` y `auditor_consejo`.

---

## Walking skeleton, autonomía y CLI

### esqueleto_monarca.py

**Propósito Principal:** Orquestador headless de las cinco columnas del walking skeleton v0.1: segmentación, cursor temporal, Tribunal, batch por unidades de cola y validación espejo, ejecutable sin Streamlit.

**Flujo de Trabajo:** `digerir_archivo` segmenta y procesa un export; `digerir_cola_persistida` drena `data/cola_ingesta.json` unidad a unidad con `procesar_unidad_esqueleto`; registra resultados en `data/logs/digestor.log` y reporte JSON. Invoca pipeline completo, detector de conflictos y sync manual al cerrar lote.

**Dependencias y Conexiones:** Lazy `monarca_io`; invoca `segmentador_documento`, `cola_ingesta`, `arquitecto_archivo`, `detector_conflictos`, `tribunal_conflictos` y `autonomia_codice`. Consumido por `digerir_documento.py`.

### digerir_documento.py

**Propósito Principal:** CLI operativa del digestor: punto de entrada por terminal para segmentar, encolar, procesar cola y consultar estado sin levantar el panel Streamlit.

**Flujo de Trabajo:** Argumentos `--encolar`, `--digierir`, `--estado-cola`, `--encolar-lote-analista` enrutan a `cola_ingesta` y `esqueleto_monarca`. Soporta modo crudo vs segmentación completa, append vs reemplazo de cola y flag para omitir sync manual en pruebas secas.

**Dependencias y Conexiones:** Depende de `autonomia_codice`, `cola_ingesta`, `esqueleto_monarca` y `segmentador_documento`. Invocado desde scripts `preparar_*` y operadores en terminal.

### autonomia_codice.py

**Propósito Principal:** Columna 5 del esqueleto: valida en seco si una regla simulada es coherente con el Códice persistido, ejercitando Tribunal y detector sin escribir en producción.

**Flujo de Trabajo:** `validar_regla_contra_codice` carga contexto temporal, busca anclajes en Chroma vía Arquitecto, ejecuta `evaluar_colision` y devuelve veredicto estructurado para logs del digestor.

**Dependencias y Conexiones:** Lazy import de `arquitecto_archivo`, `detector_conflictos`, `memoria_temporal` y `monarca_pipeline`. Consumido por `digerir_documento` y `esqueleto_monarca`.

---

## Scripts operativos de entorno y prueba

### preparar_entorno.py

**Propósito Principal:** Reset de laboratorio: restaura plantillas vacías de `manual_v2/`, limpia Chroma, logs, cola, buzón opcional y verifica que Ollama responda antes de una corrida limpia.

**Flujo de Trabajo:** Secuencia `[1/5]` a `[5/5]`: manual e índice maestro, datos vectoriales, archivos de estado JSON, dependencias pip y chequeo Ollama. Usa `manual_zonas` y `lexicon_dominio` para recrear estructura de zonas y glosario.

**Dependencias y Conexiones:** Depende de `manual_zonas` y `lexicon_dominio`. Invocado por `reiniciar_prueba.py` y `preparar_prueba_demo.py`.

### preparar_lote_prueba.py / preparar_corrida_stress.py / preparar_prueba_demo.py / reiniciar_prueba.py

**Propósito Principal:** Atajos de operación para encolar fixtures de prueba (lote analista de 5 fragmentos o export stress 25k), ejecutar demo completa o reiniciar panel Streamlit en puerto 8501 con entorno limpio.

**Flujo de Trabajo:** Cada script es un `main` delgado: encola vía `cola_ingesta` o delega subprocess a `preparar_entorno`, `preparar_corrida_stress` y `digerir_documento`. `reiniciar_prueba.py` además mata procesos Streamlit previos y relanza `panel_sombras`.

**Dependencias y Conexiones:** Dependen de `cola_ingesta`, `segmentador_documento` y scripts hermanos por subprocess. No participan en corrida productiva del panel; aceleran QA y demos.

### scripts/validar_bypass_purga.py

**Propósito Principal:** Script de regresión que simula la unidad 10 del pipeline (Traductor → normalización → purificación) para validar que el parche bypass de purga no reintroduce meta ni pierde contenido operativo.

**Flujo de Trabajo:** Ejecuta `procesar_bloque`, `_normalizar_ideas_lote` y `purificar_contenido_manual` con mocks de destilador; asserta invariantes esperados. Se corre manualmente tras cambios en `monarca_pipeline` o traductor.

**Dependencias y Conexiones:** Importa `monarca_pipeline`, `separador_tierras`, `traductor_funciones` y `tuberia_paralela`. Aislado del runtime Streamlit.

### tests/test_pre_digestor.py

**Propósito Principal:** Suite de pruebas en frío del pre-digestor contra fixture de chat real exportado, verificando voces, código embebido y metadatos V4 sin levantar Ollama en modo mock.

**Flujo de Trabajo:** Carga `tests/fixtures/test_chat_monarca.txt`, invoca `pre_digestar` con configuración controlada y asserta conteos de unidades, perfiles y encapsulado de código. Protege la aduana de ingesta ante regresiones.

**Dependencias y Conexiones:** Depende de `pre_digestor` y generador en `tests/fixtures/generar_fixture_chat.py`. No conecta al pipeline completo ni a persistencia.

### staging_checkpoint.py / lexicon_ingesta.py (Render de referencia)

**Propósito Principal:** Persistencia shardada de la Aduana (fascículos JSON + código en `codigo/`) y glosario vivo de etiquetas S3.5 para ingest fundacional 1.6M sin mega JSON en RAM.

**Flujo de Trabajo:**
- **Modo ingesta render:** `pre_digestar(..., checkpoint_dir=...)` → S1–S4 por módulo → `shard_NNNN.json` + manifest.
- **CLI nocturno:** `ingest_checkpoint.py historial.txt --checkpoint-id fundacional_v1` — sin Streamlit; inyecta `MONARCA_SOLO_CHECKPOINT=1` y escribe `progreso.log`.
- **Reanudación:** `CheckpointStore.iniciar_o_reanudar()` / `reanudar()` — omite módulos guillotina 1..N ya marcados en manifest; índices shard continúan con `proximo_indice_shard()`.
- **Banda serial:** `estado_banda.py` persiste `ultima_pregunta_cierre_ia` en manifest entre módulos; S2 recibe hilo cross-módulo. Cada módulo guillotina = un intercambio Monarca+IA = un ciclo S1→S4 = un shard (`guillotinar=False` en masticador, sin segunda guillotina interna).
- **Compilador ráfagas:** al `finalizar()` checkpoint, `compilador_rafagas.py` agrupa shards dialogicos → `rafagas.json` + ficha S5 por ráfaga.
- **Freno de mano:** con `MONARCA_SOLO_CHECKPOINT=1` (o `solo_checkpoint` en cola/panel modo Render) termina tras Aduana sin `_iniciar_procesamiento_cola`.
- **Lexicon:** tras S3, `registrar_etiquetas_modulo` actualiza `data/lexicon_ingesta.json`; el siguiente módulo recibe etiquetas acumuladas.
- **Modo simulación:** `cola_ingesta.encolar_desde_checkpoint` carga fascículos → pipeline con `modo_simulacion` + V5 (`MONARCA_SIM_V5_ONLY=1` omite `_triage_llm`). Soporta `--limite-rafagas` / `--rafagas` para subconjuntos.
- **Panel:** radio Estándar / Render referencia / Simulación desde checkpoint.

**Dependencias:** `pre_digestor`, `estado_banda`, `compilador_rafagas`, `supervisores_aduana` (S3.5, S4/S5), `cola_ingesta`, `ingest_checkpoint.py` (CLI), `monarca_modelos` (`MONARCA_MODEL_OBRERO`, etc.).

### estado_banda.py / compilador_rafagas.py

**Propósito:** Memoria corta serial entre módulos guillotina (pregunta IA → confirmación Monarca cross-módulo) y agrupación posterior en ráfagas dialogicas con ficha consolidada.

**Variables:** `MONARCA_BANDA_PURGA_TEMA` (purga opcional al cambiar tema sin pregunta pendiente), `MONARCA_COMPILAR_RAFAGAS` (default 1).

### ingest_checkpoint.py (Motor CLI Fase 1)

**Propósito Principal:** Corrida larga de Aduana (ej. 1.6M tokens, `gemma2:27b`) fuera del panel — mínima RAM, telemetría en consola y `data/checkpoints/{id}/progreso.log`.

**Flujo de Trabajo:** Lee `.txt`/`.md` → `pre_digestar` con checkpoint → detiene sin encolar ni pipeline Analista. Re-ejecutar con el mismo `--checkpoint-id` reanuda módulos pendientes.

**Variables:** `MONARCA_SOLO_CHECKPOINT`, `MONARCA_CHECKPOINT`, `MONARCA_CHECKPOINT_ID`, `MONARCA_CHECKPOINT_RESUME`, `MONARCA_MODEL_OBRERO`.

### staging_fase2.py / correr_fase2_destilacion.py / correr_fase3_codice.py (Fases 2 y 3)

**Propósito Principal:** Separar destilación (V5 + MAP + Escriba + pasaportes) de persistencia al Códice (Bibliotecario + Chroma + Compostera). Checkpoint intermedio para iterar calidad Fase 2 sin gastar GPU en Fase 3.

**Flujo de Trabajo:**
- **Fase 2:** `correr_fase2_destilacion.cmd --checkpoint-id <id>` → `encolar_desde_checkpoint` (modo `fase2_destilacion`) → tubería con `MONARCA_SOLO_DESTILACION=1` → `data/staging_fase2/{id}/destilados/`.
- **Subconjuntos:** `--limite-rafagas 20` o `--rafagas rafaga_0001,rafaga_0002` filtran shards vía `compilador_rafagas.seleccionar_rafagas_checkpoint`.
- **Reanudación:** omite shards ya en staging; log en `progreso_fase2.log`.
- **Caja negra:** cada corrida escribe `logs_caja_negra/{ts}_fase2_destilacion_01/02` + `diagnostico_cursor.md` (flag `--sin-caja-negra` para omitir).
- **Fase 3:** `correr_fase3_codice.cmd` lee staging por ráfaga cronológica → Track A `procesar_lote` / Track B `ejecutar_track_b` (persistencia real).
- **Track B en Fase 2:** `solo_destilacion=True` evita Chroma/sandbox hasta Fase 3.

**Variables:** `MONARCA_SOLO_DESTILACION`, `MONARCA_SIM_V5_ONLY`.

### tests/test_staging_reference.py

**Propósito Principal:** Regresión de fascículos, lexicon rolling, S4 ficha y `encolar_desde_checkpoint`.

---

## Artefactos de salida indispensables (fuera del código)

| Artefacto | Rol |
|-----------|-----|
| `diagnostico_cursor.md` | Índice ligero de la última corrida — metadatos, rutas y cómo copiar los dos archivos del lote a un LLM externo (sin JSON crudo embebido) |
| `logs_caja_negra/{base}_01_resumen_general.md` | Resumen acumulado del lote (ráfaga: append por unidad) — S1/S2, tie-breaker, destino V5, track, guillotina por unidad, cierre con contadores GUARDAR/ANIDAR/FUSIONAR_V2 |
| `logs_caja_negra/{base}_02_volcado_crudo.txt` | Volcado técnico acumulado — entrada cruda, JSON telemetría/buzón (traza deduplicada) y traza licuadora única por unidad |
| `manual_v2/**/*.md` | Códice zonificado — bloques en formato **Manual de Ideas** (idea central visible + crudo en `<details>`) |
| `manual_v2/sandbox/*.md` | Compostera Track B — mismo formato Manual de Ideas |
| `manual_v2/00_inbox_huerfanos.md` | Inbox de huérfanos Capa 3 — matices e ideas sin madre clara |
| `data/cola_ingesta.json` | Cola persistente de unidades pendientes |
| `data/checkpoints/{id}/` | Fascículos render referencia (`manifest.json`, `shards/`, `codigo/`, `progreso.log`) |
| `data/lexicon_ingesta.json` | Glosario vivo S3.5 — etiquetas acumuladas en ingest cronológica |
| `data/chroma/` | Vector store del Códice |
| `data/conflictos_pendientes/` | Tickets del Tribunal en cuarentena |

### Auditoría con LLM externo (flujo recomendado)

1. Abrir `diagnostico_cursor.md` en la raíz — confirma tipo de corrida y prefijo `{base}` del lote.
2. Copiar a Gemini/Cursor:
   - `logs_caja_negra/{base}_01_resumen_general.md` (diagnóstico rápido, bajo consumo de tokens).
   - `logs_caja_negra/{base}_02_volcado_crudo.txt` solo si hace falta evidencia de entrada o traza.
3. No mezclar pegados globales con métricas de una sola unidad: el resumen lista unidades `N/M` del lote ráfaga.

> **Nota:** Los artefactos legacy de tres niveles (`*_01_entrada_completa.txt`, `*_02_telemetria_logica.json`, `*_03_reporte_gemini.md`) pueden existir en corridas anteriores; el formato vigente es el par binario anterior.

---

## Mantenimiento post Fase 3 (sin mega corrida)

### sincronizar_codice_fase3.py / .cmd

**Propósito:** Re-exporta bloques Chroma de producción → `manual_v2/01–04` si Fase 3 corrió sin `--sync`.

### reparar_manual_checkpoint.py / .cmd

**Propósito:** Purga fugas de pipeline + rebuild sandbox desde staging/Chroma sin re-correr F1–F3.

### curar_manual_editorial.py / manual_editorial.py / .cmd

**Propósito:** Dedupe editorial de sandbox/Códice y listado de ítems que requieren criterio humano.

### pipeline_purga.py (extirpaciones)

**Propósito:** Quita frontmatter YAML de volcado y blockquotes Compostera antes de escribir manual.

**Variables útiles:** ver `correr_fase3_completa.cmd` (incluye `--sync`). Arranque limpio: `preparar_entorno.py`.
