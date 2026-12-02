# LangGraph y sistemas multi-agente

Repositorio reproducible del curso en español. Construye el escritorio de
excepciones de **Meridian Logistics**, una empresa completamente ficticia con
datos sintéticos. Ninguna demo ejecuta reembolsos ni operaciones reales.

## Preparación en tres comandos

```bash
git clone <URL-DEL-REPOSITORIO>
cd langgraph-agents-course
uv sync --all-extras --python 3.12
```

Python 3.11–3.14 es compatible; las capturas se congelaron con Python 3.12.
Después del primer sync, usa siempre `uv run --frozen` para respetar
`uv.lock`.

## Elegir proveedor

Las demos con modelo aceptan
`--provider anthropic|openai|ollama|claude-sub`, `--max-cost-usd` y
`--capture-dir`.

- `anthropic` es la ruta oficial para estudiantes: `ChatAnthropic` con
  `claude-haiku-5-5`. Define `ANTHROPIC_API_KEY` solo en el entorno.
- `openai` es el segundo proveedor oficial: `ChatOpenAI` con `gpt-6-luna`.
  Define `OPENAI_API_KEY` solo en el entorno.
- Sin `--provider`, se elige Anthropic si existe su clave, después OpenAI y,
  sin claves, `claude-sub`. Ollama solo se activa con `--provider ollama`.

Copia `.env.example` a `.env` solo si tu herramienta carga ese archivo. El
código no imprime ni persiste claves.

### Sin tarjeta: modelos locales

Ollama queda como ruta opcional de estudio y no forma parte de las capturas del
curso. Usa `--provider ollama` con `ChatOllama` y `qwen3.5:4b` en
`http://localhost:11434`; instala Ollama y ejecuta `ollama pull qwen3.5:4b`
fuera de este repo.

### Sin clave de API: usar tu suscripción de Claude Code

`claude-sub` es una alternativa opcional para una sesión local ya autenticada:

```bash
claude login
uv run --frozen python scripts/smoke_providers.py claude-sub
```

La integración usa `langchain-claude-agent-sdk==0.2.0` para invoke, streaming
por bloque y structured output. Para `bind_tools`, el Agent SDK ejecutaría la
tool internamente antes de devolverla; el repo cambia solo esa capacidad a un
wrapper mínimo de `claude -p --output-format json`, desactiva las tools internas
y deja que `ToolNode` ejecute el efecto exactamente una vez.

También se fijó y evaluó `langchain-claude-code==0.1.0`. No es el adaptador
activo: la versión evaluada omite `AIMessage.usage_metadata` y coloca tool calls
fuera de `AIMessage.tool_calls`, lo que rompe el bucle estándar de LangGraph.
La evaluación reproducible está en `scripts/evaluate_claude_sub.py`: `invoke`,
streaming por bloque, structured output por JSON y `bind_tools` con `ToolNode`.

Claude Code añade su propio harness, prompt y caché. Sus tokens, caché, costo y
latencia **no son métricas de Anthropic API** y no deben compararse ni narrarse
como tales. Esta ruta depende de los límites y términos de tu suscripción; no
es la ruta recomendada para un servicio multiusuario.

## Las siete secciones

1. Contrato de grafo: estado, rutas y diffs verificables.
2. Núcleo: reducers, ciclos, tools, checkpoints, streaming y límites.
3. Human-in-the-loop: aprobar, corregir, replay y fork.
4. Memoria: alcance de thread, Store y resumen contrastado con la fuente.
5. Patrones: orchestrator-worker y evaluator-optimizer finito.
6. Multi-agente: baseline, supervisor, handoffs, subgrafos y fallos.
7. Producción: idempotencia, Postgres, servidor local, Studio y entrega.

## Ejecutar cada demo

`PROVIDER` solo afecta las lecciones con modelo. En Windows sin `make`, usa el
comando directo de la última columna.

| Lección | Target | Comando directo |
|---|---|---|
| lg-1-1 | `make lg-1-1` | `uv run --frozen python -m langgraph_agents_course.s01_graph_contract.lg_1_1` |
| lg-2-1 | `make lg-2-1` | `uv run --frozen python -m langgraph_agents_course.s02_core.lg_2_1` |
| lg-2-2 | `make lg-2-2` | `uv run --frozen python -m langgraph_agents_course.s02_core.lg_2_2` |
| lg-2-3 | `make lg-2-3 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s02_core.lg_2_3 --provider openai` |
| lg-2-4 | `make lg-2-4` | `uv run --frozen python -m langgraph_agents_course.s02_core.lg_2_4` |
| lg-2-5 | `make lg-2-5` | `uv run --frozen python -m langgraph_agents_course.s02_core.lg_2_5` |
| lg-2-6 | `make lg-2-6` | `uv run --frozen python -m langgraph_agents_course.s02_core.lg_2_6` |
| lg-3-1 | `make lg-3-1` | `uv run --frozen python -m langgraph_agents_course.s03_human_in_the_loop.lg_3_1` |
| lg-3-2 | `make lg-3-2` | `uv run --frozen python -m langgraph_agents_course.s03_human_in_the_loop.lg_3_2` |
| lg-3-3 | `make lg-3-3` | `uv run --frozen python -m langgraph_agents_course.s03_human_in_the_loop.lg_3_3` |
| lg-4-1 | `make lg-4-1` | `uv run --frozen python -m langgraph_agents_course.s04_memory.lg_4_1` |
| lg-4-2 | `make lg-4-2 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s04_memory.lg_4_2 --provider openai` |
| lg-5-1 | `make lg-5-1 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s05_patterns.lg_5_1 --provider openai` |
| lg-5-2 | `make lg-5-2 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s05_patterns.lg_5_2 --provider openai` |
| lg-6-1 | `make lg-6-1 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s06_multi_agent.lg_6_1 --provider openai` |
| lg-6-2 | `make lg-6-2 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s06_multi_agent.lg_6_2 --provider openai` |
| lg-6-3 | `make lg-6-3 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s06_multi_agent.lg_6_3 --provider openai` |
| lg-6-4 | `make lg-6-4 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s06_multi_agent.lg_6_4 --provider openai` |
| lg-6-5 | `make lg-6-5 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s06_multi_agent.lg_6_5 --provider openai` |
| lg-7-1 | `make lg-7-1` | `uv run --frozen python -m langgraph_agents_course.s07_production.lg_7_1` |
| lg-7-2 | `make lg-7-2 PROVIDER=openai` | `uv run --frozen python -m langgraph_agents_course.s07_production.lg_7_2 --provider openai` |

Añade `--capture-dir artifacts/lg-X-Y` para conservar el contrato completo:
`command.txt`, `stdout.txt`, `terminal.ansi`, `events.jsonl`, `run.json`,
`cost.json` y `versions.txt`.

## Ejercicios y verificación

Cada sección incluye starter code en `exercises/`, solución de referencia en
`solutions/` y una prueba que verifica comportamiento, no texto bonito.

```bash
uv run --frozen pytest -q tests/exercises/test_section_01.py
uv run --frozen pytest -q tests/exercises/test_section_02.py
uv run --frozen pytest -q tests/exercises/test_section_03.py
uv run --frozen pytest -q tests/exercises/test_section_04.py
uv run --frozen pytest -q tests/exercises/test_section_05.py
uv run --frozen pytest -q tests/exercises/test_section_06.py
uv run --frozen pytest -q tests/exercises/test_section_07.py
```

Suite completa sin red, clave ni GPU:

```bash
make check
# Equivalente multiplataforma:
uv lock --check
uv run --frozen pytest -q -m "not live and not postgres"
```

Los fakes deterministas viven exclusivamente en `tests/fakes.py`; ninguna
captura usa un fake.

## Regenerar capturas

El script recorre las lecciones secuencialmente, espera más de 3500 MB libres
antes de una llamada de modelo y reescribe el layout oficial.

```bash
uv run --frozen python scripts/capture_all.py --provider openai --only lg-2-3 lg-6-2 --output-root artifacts
uv run --frozen python scripts/capture_all.py --provider claude-sub --output-root artifacts
uv run --frozen python scripts/capture_all.py --provider anthropic --output-root artifacts
```

Filtra con `--only lg-2-3 lg-6-2`; inspecciona comandos sin ejecutar con `--dry-run`.
Las capturas editoriales del curso están indexadas en
`video-studio/assets/lg-es/INDEX.md` dentro del workspace de producción.

## Postgres, servidor local y Studio

`lg-7-1` necesita Postgres real. El extra `production` incluye el driver
binario de Windows y dos wheels de servidor local. El demo elige, en orden:
`MERIDIAN_POSTGRES_URI`, un servidor ya disponible en `localhost:5432` o un
PostgreSQL efímero real de `embedded-postgres==18.6.3`. Ese último inicia
`postgres.exe` directamente porque algunos sandboxes de Windows bloquean el
wrapper `pg_ctl`; usa un puerto local libre y elimina su directorio al salir.

Para la opción Docker, solo si tienes más de 3500 MB libres:

```bash
docker compose up -d postgres
uv run --frozen python -m langgraph_agents_course.s07_production.lg_7_1
docker compose down
```

Comprueba memoria antes de iniciar Docker y detenlo al terminar. Persistir
checkpoints no vuelve idempotente un efecto externo. La captura publicada usó
PostgreSQL 18.6.3 real desde el wheel: cuatro procesos de la demo recuperaron
el mismo thread y el ledger conservó exactamente un efecto.

`langgraph dev` usa `langgraph.json` y exporta el grafo `meridian` para
desarrollo local y Studio. No es un despliegue de producción:

```bash
uv run --frozen langgraph dev
```

## Datos, honestidad y licencia

`data/meridian/` contiene casos, clientes, envíos y facturas inventados. Los
outputs débiles o fallidos de un proveedor se conservan y explican; no se
editan a mano. El ledger de reembolsos es local y ficticio, pero su idempotencia
sí se ejecuta y se prueba.

Código y datos ficticios bajo licencia MIT. Copyright 2026 Victor Miguel
Velazquez Espitia.
