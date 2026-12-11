# ⏸️ Deep Agents: diseño del agente de larga duración

> **La idea:** un deep agent no es un bucle ReAct más grande. Es un sistema pensado para **tareas largas**, de minutos, horas o incluso días, que puede **pausar la ejecución, pedir información a una persona y reanudarse** cuando la recibe.
>
> **Cómo se ha implementado:** [`09_long_running_agent.py`](../09_long_running_agent.py), sobre el harness del proyecto ([`harness/agent.py`](../harness/agent.py) y [`harness/hitl.py`](../harness/hitl.py)). El agente recibe una petición deliberadamente ambigua, **pregunta** antes de planificar, investiga con subagentes, redacta un informe y **pide aprobación** antes de publicarlo. Cada paso se guarda en SQLite, así que la ejecución sobrevive a que el proceso termine.

---

## 📑 Índice

1. [De dónde salen los datos de este documento](#1-de-dónde-salen-los-datos-de-este-documento)
2. [Qué hace a un agente "deep" y de larga duración](#2-qué-hace-a-un-agente-deep-y-de-larga-duración)
3. [Arquitectura](#3-arquitectura)
4. [Los cuatro mecanismos clave](#4-los-cuatro-mecanismos-clave)
5. [Una ejecución real, paso a paso](#5-una-ejecución-real-paso-a-paso)
6. [Los otros dos hilos guardados](#6-los-otros-dos-hilos-guardados)
7. [Decisiones de diseño y por qué](#7-decisiones-de-diseño-y-por-qué)
8. [Qué se ha verificado y cómo](#8-qué-se-ha-verificado-y-cómo)
9. [Limitaciones y mejoras](#9-limitaciones-y-mejoras)
10. [Cómo reproducirlo](#10-cómo-reproducirlo)

---

## 1. De dónde salen los datos de este documento

> 📌 **Contexto:** mientras se escribía este documento, la cuenta de OpenAI se quedó **sin crédito**: la API responde `429 - You have no credits remaining`. Por eso **no se ha hecho ninguna ejecución nueva**. Todo lo que se muestra procede de **ejecuciones reales anteriores**, recuperadas de tres fuentes que se pueden comprobar:

| Fuente | Qué contiene | Cómo se obtuvo |
|---|---|---|
| 🗄️ **`state/checkpoints.sqlite`** | El **estado completo** de cada ejecución de `09`: todos los mensajes, llamadas a herramientas, respuestas del humano, plan y pausas pendientes | Se leyó **sin llamar a la API** con `harness.pending(thread_id)`, el mismo método que usa `--resume` (ver [§10](#10-cómo-reproducirlo)) |
| 📄 **Registro del proceso 1** | Salida de `09 --auto --pause-at-first`: el agente pregunta y el proceso termina | Guardado al ejecutarlo |
| 📄 **Registro del proceso 2** | Salida de `09 --resume 70d54e478352 --auto`: la reanudación en un proceso nuevo hasta la publicación | Guardado al ejecutarlo |

**Por qué estos datos son fiables:**

- La base de datos de checkpoints es exactamente lo que el agente usa para reanudarse. No es un resumen ni un log aparte: es **su estado real**.
- Los registros de consola y la base de datos **coinciden**: las mismas herramientas, en el mismo orden, con los mismos argumentos.
- El informe publicado ya no está en disco, porque la carpeta `workspace/` se limpió después, pero su contenido y su publicación constan en la base de datos y en el registro.

> 💡 **Esto también demuestra el diseño:** que se pueda reconstruir una ejecución entera **días después y sin acceso al modelo** es precisamente la propiedad de durabilidad que este documento describe.

---

## 2. Qué hace a un agente "deep" y de larga duración

Un bucle ReAct normal recibe una petición y trabaja de un tirón hasta responder. Funciona muy bien para tareas cortas, pero una tarea larga tiene necesidades distintas:

| Necesidad | Por qué un bucle simple no basta | Mecanismo en este proyecto |
|---|---|---|
| ❓ **Aclarar antes de trabajar** | Con una petición ambigua, el agente adivina y puede trabajar horas en la dirección equivocada | `ask_user` pausa y pregunta |
| ✋ **Aprobación antes de actuar fuera** | Publicar, enviar o pagar es irreversible | `publish_report` está en `interrupt_on` |
| 💾 **Sobrevivir al proceso** | Una persona puede tardar horas en contestar; el proceso no puede esperar en memoria | Checkpoints en SQLite por `thread_id` |
| 🔁 **Incorporar comentarios** | "No" sin más obliga a empezar de cero | El rechazo con comentarios vuelve al agente como observación |
| 🧭 **Mantener el hilo** | Las tareas largas pierden el rumbo | Plan explícito (`write_todos`) |
| 🧑‍🤝‍🧑 **No ahogarse en contexto** | Cada resultado acumulado encarece y degrada | Subagentes con contexto aislado y notas en archivos |
| 👁️ **Ver el progreso** | Nadie confía en una caja negra que tarda minutos | Streaming de cada paso (`show_progress`) |

Los **agentes de investigación profunda** son el ejemplo típico (las funciones de *deep research* de varios productos, o proyectos abiertos como GPT Researcher). Este proyecto implementa uno pequeño, con todos los mecanismos visibles.

---

## 3. Arquitectura

```mermaid
flowchart TB
    U([👤 Persona]) <-->|"pregunta / respuesta<br/>aprobar / rechazar"| APP

    subgraph APP["🖥️ 09_long_running_agent.py: el lado humano"]
        CLI["CLI: --auto · --pause-at-first · --resume"]
        ANS["answer(): convierte cada pausa en una respuesta"]
        PROG["show_progress(): muestra cada paso"]
    end

    APP -->|"run() / resume() / pending()"| H

    subgraph H["⚙️ DeepAgentHarness"]
        O["🧭 Orquestador<br/>write_todos · archivos · task<br/>+ ask_user · publish_report"]
        R["🔎 web-researcher"]
        W["✍️ report-writer"]
        HITL["✋ HumanInTheLoopMiddleware<br/>interrupt_on: publish_report"]
        O --> R
        O --> W
        O --- HITL
    end

    H <-->|"guarda cada paso"| DB[("💾 state/checkpoints.sqlite<br/>un hilo por thread_id")]
    H --> WS["📁 workspace/<br/>/research/ · /reports/ · /published/"]
```

| Componente | Archivo | Responsabilidad |
|---|---|---|
| `DeepAgentHarness` | [harness/agent.py](../harness/agent.py) | Construye el agente; `run()`, `resume()` y `pending()` |
| `ask_user` | [harness/hitl.py](../harness/hitl.py) | Herramienta que **pausa** con `interrupt()` y devuelve la respuesta humana |
| `make_publish_tool` | [harness/hitl.py](../harness/hitl.py) | Copia `/reports/x.md` a `/published/x.md`; **solo se ejecuta tras aprobación** |
| `SqliteSaver` | [09_long_running_agent.py:55](../09_long_running_agent.py#L55) | Persistencia duradera de cada paso |
| `interrupt_on` | [09_long_running_agent.py:63](../09_long_running_agent.py#L63) | Qué herramientas requieren aprobación humana |
| `LONG_RUNNING_RULES` | [09_long_running_agent.py](../09_long_running_agent.py) | Instrucciones añadidas al prompt del orquestador: cuándo preguntar y cómo publicar |
| `answer()` | [09_long_running_agent.py:90](../09_long_running_agent.py#L90) | El lado humano: interactivo o simulado (`--auto`) |
| `show_progress()` | [09_long_running_agent.py:68](../09_long_running_agent.py#L68) | Muestra el plan, las delegaciones y las llamadas mientras ocurren |

---

## 4. Los cuatro mecanismos clave

### 4.1 💾 Persistencia: checkpoints por hilo

```python
# 09_long_running_agent.py
checkpointer = SqliteSaver(sqlite3.connect(STATE_DIR / "checkpoints.sqlite", check_same_thread=False))
harness = DeepAgentHarness(model=model, workspace=WORKSPACE, checkpointer=checkpointer, ...)
```

- Cada ejecución tiene un **`thread_id`** (por ejemplo, `70d54e478352`).
- LangGraph guarda un **checkpoint** después de **cada paso**: cada llamada al modelo, cada herramienta y cada pausa. La ejecución real de la sección 5 generó **165 checkpoints**.
- Si el proceso termina, sea por una pausa, un error o un cierre, el siguiente proceso abre la misma base de datos y continúa desde el último checkpoint.
- Por defecto el harness usa memoria (`InMemorySaver`), que sirve para un solo proceso. `09` le pasa SQLite. En producción sería **Postgres** u otro almacén compartido: el código del agente no cambia, solo el `checkpointer`.

### 4.2 ❓ Preguntar: `ask_user` con `interrupt()`

```python
# harness/hitl.py
@tool
def ask_user(question: str) -> str:
    """Ask the human ONE concise clarifying question and wait for the answer. ..."""
    answer = interrupt({"type": "question", "question": question})
    return f"Human answer: {answer}"
```

- `interrupt()` **detiene la ejecución dentro de la herramienta** y guarda el estado.
- La pregunta sale hacia la aplicación como un `Interrupt` con su `id`.
- Al reanudar, `interrupt()` **devuelve la respuesta de la persona** y la herramienta termina normalmente.
- Para el modelo, la respuesta humana es **una observación más** del ciclo ReAct: la persona forma parte del entorno.

### 4.3 ✋ Aprobar: `interrupt_on` antes de una acción irreversible

```python
# 09_long_running_agent.py
interrupt_on={"publish_report": {"allowed_decisions": ["approve", "reject"]}},
```

- La pausa ocurre **antes** de ejecutar `publish_report`, no después: aquí no vale ejecutar y revisar más tarde.
- La persona ve la acción y una **vista previa del informe**, y decide:
  - `{"type": "approve"}` → la herramienta se ejecuta;
  - `{"type": "reject", "message": "…"}` → la herramienta **no** se ejecuta y el agente recibe el motivo como observación.
- **¿Por qué dos mecanismos distintos?** `ask_user` es una decisión **del modelo** (él elige preguntar). `interrupt_on` es una **política del harness**: el modelo no puede saltársela, porque la pausa ocurre fuera de su control.

### 4.4 🔁 Reanudar: `resume()` y `pending()`

```python
# harness/agent.py
def resume(self, thread_id, answers, tracer=None, on_event=None) -> RunResult:
    """Continue a paused thread. `answers` maps each pending interrupt id to its answer."""
    return self._drive(Command(resume=answers), thread_id, tracer, on_event)

def pending(self, thread_id) -> RunResult:
    """Load a thread's saved state (e.g. after a restart) without running anything."""
    return self._result(thread_id, LocalTracer())
```

- `answers` es un diccionario **`{id_de_la_pausa: respuesta}`**. Así cada respuesta va a su pausa, aunque haya varias a la vez.
  - Para `ask_user`, la respuesta es un texto.
  - Para `interrupt_on`, es `{"decisions": [{"type": "approve"}]}` o `{"decisions": [{"type": "reject", "message": "…"}]}`.
- `pending()` **lee sin ejecutar**: recupera qué pregunta o aprobación está esperando un hilo, incluso desde otro proceso y días después.
- El bucle de `09` es sencillo: *mientras el resultado esté en pausa → obtener respuestas → `resume()`*.

---

## 5. Una ejecución real, paso a paso

**Hilo `70d54e478352`**, reconstruido desde `state/checkpoints.sqlite`. Se ejecutó en **dos procesos distintos**, con el humano simulado (`--auto`).

**Petición:** *"Write me a briefing on agent harnesses."* (deliberadamente ambigua)

### 🖥️ Proceso 1: pregunta y termina

```text
Thread 70d54e478352: Write me a briefing on agent harnesses.
  -> ask_user(Who is the briefing for, and should "agent harnesses" mean AI coding-agent runti…)

|| Paused (state saved). Resume any time with:
   uv run python 09_long_running_agent.py --resume 70d54e478352 --auto
```

El agente **no empezó a planificar**: primero preguntó lo que más cambiaba el resultado (el público y el alcance), y el proceso terminó con el estado guardado.

### 🖥️ Proceso 2: se reanuda en un proceso nuevo y termina el trabajo

| # | Qué pasó | Tipo | Dato real |
|---|---|---|---|
| 1 | Reanuda desde SQLite | 💾 | `Resuming thread 70d54e478352 from …/state/checkpoints.sqlite` |
| 2 | Recibe la respuesta a su pregunta | ❓→👁️ | *"Audience: engineering leads deciding whether to adopt a deep-agent framework. Focus on planning, subagents, filesystem context and security trade-offs; one page."* |
| 3 | **Planifica** (3 tareas) | 🧭 | `[en curso] Research…` · `[pendiente] Draft a one-page sourced briefing…` · `[pendiente] Verify the briefing, address gaps, and publish it` |
| 4 | **Delega 3 investigaciones en paralelo** | 🧑‍🤝‍🧑 | planificación y subagentes · contexto en archivos · seguridad |
| 5 | Los investigadores hacen **9 búsquedas** | 🔎 | p. ej. `site:docs.langchain.com deep agents subagents planning middleware docs` |
| 6 | Recibe **solo los resúmenes** de cada subagente | 👁️ | *"Orchestrator–worker architectures dynamically decompose unpredictable tasks…"* |
| 7 | Actualiza el plan: investigación ✅ | 🧭 | `[completada] Research…` · `[en curso] Draft…` |
| 8 | Delega la redacción | 🧑‍🤝‍🧑 | `report-writer` → `/reports/agent-harnesses-briefing.md` |
| 9 | **Verifica**: relee el informe y las 3 notas | 📁 | `read_file` × 4 |
| 10 | Corrige un detalle | ✏️ | `edit_file` (una referencia de las fuentes) |
| 11 | Pide publicar → **pausa de aprobación** | ✋ | `publish_report(/reports/agent-harnesses-briefing.md)` |
| 12 | El humano **rechaza con comentarios** | ❌ | *"Add a 'Risks and mitigations' section with at least three bullets."* |
| 13 | El agente recibe el rechazo como observación | 👁️ | `User rejected the tool call for publish_report with reason: …` |
| 14 | Añade la sección y vuelve a verificar | ✏️ | `edit_file` + `read_file` |
| 15 | Pide publicar otra vez → **pausa** | ✋ | `publish_report(...)` |
| 16 | El humano **aprueba** | ✅ | `{"type": "approve"}` |
| 17 | Se ejecuta la publicación | 📤 | `Published /reports/agent-harnesses-briefing.md to /published/agent-harnesses-briefing.md.` |
| 18 | Plan completado y respuesta final | 🏁 | *"The briefing recommends a bounded, sandboxed pilot for workloads that genuinely require dynamic planning, subagents, and filesystem-backed context…"* |

**Cifras del hilo:** 38 mensajes, 4 actualizaciones del plan, 4 delegaciones (3 de investigación y 1 de redacción), 2 pausas de aprobación, 1 pregunta, **165 checkpoints**. Hubo 3 pausas en total (la pregunta y las dos aprobaciones), y en ninguna se perdió trabajo.

**El comentario se aplicó de verdad.** Antes de limpiar `workspace/` se comprobó que el informe publicado contenía la sección pedida:

```text
## Risks and mitigations
- **Runaway or low-quality decomposition:** planners may duplicate work, omit coverage, or fan out excessively. …
- **Stale, poisoned, or overgrown context:** durable files can preserve incorrect assumptions or injected instructions. …
- **Privilege amplification:** a compromised planner may reach sensitive data or actions through a more capable worker or custom tool. …
- **Opaque failures and cost variance:** distributed model and tool calls complicate debugging and forecasting. …
```

---

## 6. Los otros dos hilos guardados

La base de datos contiene **tres hilos**. Los otros dos muestran dos situaciones reales de un sistema de larga duración.

### ⏸️ Hilo `dd4636b16e10`: una pregunta que sigue esperando

| | |
|---|---|
| Estado | **En pausa** (6 checkpoints, 2 mensajes) |
| Pregunta pendiente | *"Should the briefing cover AI agent harnesses broadly, or focus on coding-agent harnesses (e.g., tools, sandboxes, context management, evaluation, and orchestration)?"* |
| Origen | Una ejecución de `09 --auto --pause-at-first` lanzada para comprobar las instrucciones de `run.md` |

Este hilo lleva horas esperando una respuesta, y `pending()` puede recuperar la pregunta exacta en cualquier momento. Es lo que significa *"puede pausar y reanudarse cuando recibe la información"*: no hay ningún proceso esperando, el estado está en disco. Cuando vuelva a haber crédito, se puede retomar con `--resume dd4636b16e10`.

Además, la misma petición produjo **una pregunta distinta** que en el hilo anterior. Las preguntas no están programadas: el modelo decide qué necesita saber.

### ⚠️ Hilo `a13bdf56c084`: una ejecución interrumpida por un error

| | |
|---|---|
| Estado | **No en pausa**: 3 checkpoints, 1 mensaje (solo la petición del usuario) |
| Siguiente paso guardado | `next: ('model',)`: iba a llamar al modelo |
| Hora | 17:36 UTC, durante el periodo sin crédito de la API |
| Interpretación más probable | La primera llamada al modelo falló con el error `429` por falta de crédito |

Este hilo enseña dos cosas:

1. ✅ **La durabilidad funciona también ante errores:** la petición y el punto exacto donde se paró quedaron guardados. No se perdió nada.
2. ❌ **Limitación real del harness actual:** `resume()` está pensado para **pausas** (`interrupt`), no para **errores**. Este hilo no tiene ninguna pausa pendiente, así que `--resume` no sabe continuarlo. Ver la mejora propuesta en la [sección 9](#9-limitaciones-y-mejoras).

---

## 7. Decisiones de diseño y por qué

| Decisión | Por qué | Alternativa descartada |
|---|---|---|
| **SQLite** como checkpointer en `09` | Sobrevive al proceso; un solo archivo, sin servidor | Memoria (`InMemorySaver`): se pierde al cerrar el proceso |
| **`thread_id` por ejecución** | Varias tareas independientes en la misma base de datos (ya hay 3) | Un único estado global: no se podrían tener varias tareas en curso |
| **Dos mecanismos de pausa** (`ask_user` y `interrupt_on`) | Preguntar es decisión del modelo; aprobar es política del sistema y no se puede saltar | Pedir en el prompt "pide permiso antes de publicar": no es un control real |
| **Publicar separado de escribir** | Escribir en `/reports/` es reversible e interno; publicar es la acción que sale fuera | Aprobar cada `write_file`: demasiadas pausas, que generan fatiga de aprobación |
| **Aprobación antes de ejecutar** | Una acción irreversible no se puede revisar a posteriori | Ejecutar y revisar después |
| **Rechazo con comentarios** | El agente corrige en vez de empezar de cero (comprobado: añadió la sección pedida) | Solo sí o no: obligaría a repetir todo el trabajo |
| **Respuestas por `id` de pausa** | Funciona aunque haya varias pausas a la vez | Una respuesta global: ambigua con varias pausas |
| **Preguntar UNA vez, antes de planificar** | Aclarar barato al principio; no interrumpir a la persona constantemente | Preguntar cuando surja: interrupciones continuas |
| **Las reglas en `extra_instructions`** | `09` reutiliza el harness de `06` y solo añade su comportamiento | Un harness distinto: duplicaría todas las protecciones |
| **`publish_report` fuera de los permisos de escritura del orquestador** | El orquestador no puede escribir en `/published/` por sí mismo; solo la herramienta aprobada puede | Dar permiso de escritura en `/published/`: saltaría la aprobación |
| **Humano simulado (`--auto`)** | Pruebas repetibles sin intervención; rechaza una vez para probar el bucle de corrección | Solo modo interactivo: imposible de automatizar |
| **`--pause-at-first`** | Demuestra la durabilidad: el proceso termina de verdad y otro lo continúa | Reanudar dentro del mismo proceso: no demostraría nada |
| **Streaming del progreso** | Una tarea de varios minutos sin feedback parece colgada | `invoke()` silencioso hasta el final |

---

## 8. Qué se ha verificado y cómo

| Comprobación | Cómo | Resultado |
|---|---|---|
| El agente pregunta antes de planificar | Ejecución real, proceso 1 | ✅ `ask_user` es la primera acción |
| El proceso puede terminar en una pausa | `--pause-at-first` | ✅ Terminó con el estado guardado |
| **Otro proceso** reanuda el hilo | `--resume 70d54e478352 --auto` | ✅ Continuó desde la pregunta |
| La respuesta humana llega al agente | Estado en SQLite | ✅ `Human answer: Audience: engineering leads…` |
| Publicar se pausa **antes** de ejecutarse | Ejecución real | ✅ 2 pausas de aprobación |
| El rechazo no ejecuta la herramienta | Estado en SQLite | ✅ `User rejected the tool call…`, sin publicar |
| El agente aplica el comentario | Contenido del informe publicado | ✅ Sección *Risks and mitigations* con 4 puntos |
| La aprobación ejecuta la herramienta | Estado en SQLite | ✅ `Published … to /published/…` |
| Todo el flujo sin modelo real | Prueba con un modelo programado y SQLite, con dos instancias del harness | ✅ Pregunta, reinicio, rechazo, aprobación y publicación solo tras aprobar |
| Las ejecuciones se pueden auditar a posteriori sin API | `pending()` sobre `state/checkpoints.sqlite` | ✅ Este documento se escribió así |
| Los controles de seguridad no se rompieron al añadir esto | `07_security_guardrails.py` | ✅ 29/29 |

---

## 9. Limitaciones y mejoras

| Limitación | Impacto | Mejora propuesta |
|---|---|---|
| **`--resume` no recupera ejecuciones que fallaron** (solo las que están en pausa) | Un error de API, como el del hilo `a13bdf56c084`, deja el hilo parado | Añadir `harness.continue_run(thread_id)` que llame a `agent.invoke(None, config)` para reintentar desde el último checkpoint |
| **Reanudar exige un harness idéntico** | Si cambian las herramientas o `interrupt_on`, el estado guardado no encaja | Versionar el harness y guardar su versión junto al hilo |
| **SQLite es local** | No sirve con varias máquinas | `PostgresSaver`; el código del agente no cambia |
| **Las aprobaciones no muestran identidad ni impacto** | Más riesgo de aprobar sin leer | Ver la pregunta 8 en [implementacion.md](implementacion.md) |
| **No hay caducidad de los hilos** | Las pausas olvidadas se acumulan (`dd4636b16e10`) | Expirar hilos tras N días y avisar al responsable |
| **No hay notificaciones** | La persona tiene que estar mirando la terminal | Enviar la pregunta por correo o chat; responder con `--resume` |
| **Solo el orquestador puede preguntar** | Un subagente bloqueado no puede pedir ayuda | Que el subagente devuelva "bloqueado: necesito X" y el orquestador pregunte |

> 💡 **Esbozo de la primera mejora (no implementada):**
>
> ```python
> def continue_run(self, thread_id, tracer=None, on_event=None) -> RunResult:
>     """Reintentar un hilo que se detuvo por un error, desde su último checkpoint."""
>     return self._drive(None, thread_id, tracer, on_event)   # None = continuar, sin nueva entrada
> ```

---

## 10. Cómo reproducirlo

### Con crédito en la API

```bash
# Modo interactivo: respondes tú
uv run python 09_long_running_agent.py

# Humano simulado: responde, rechaza una vez y aprueba
uv run python 09_long_running_agent.py --auto

# Demostrar la durabilidad entre procesos
uv run python 09_long_running_agent.py --auto --pause-at-first
uv run python 09_long_running_agent.py --resume <thread-id> --auto

# Retomar el hilo que sigue esperando respuesta
uv run python 09_long_running_agent.py --resume dd4636b16e10
```

### Sin crédito: inspeccionar las ejecuciones guardadas

Este es el método usado para escribir este documento. Lee `state/checkpoints.sqlite` **sin hacer ninguna llamada al modelo**:

```python
# uv run python inspeccionar_hilos.py
import sqlite3, tempfile
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from harness.agent import DeepAgentHarness
from harness.hitl import ask_user, make_publish_tool
from harness.workspace import WorkspaceBackend
from models import model  # crear el objeto no llama a la API

conn = sqlite3.connect("state/checkpoints.sqlite", check_same_thread=False)
print("hilos:", [r[0] for r in conn.execute("select distinct thread_id from checkpoints")])

# El harness debe construirse igual que en 09 (mismas herramientas e interrupt_on)
ws = Path(tempfile.mkdtemp()) / "ws"
h = DeepAgentHarness(
    model=model, workspace=ws, checkpointer=SqliteSaver(conn),
    extra_tools=[ask_user, make_publish_tool(WorkspaceBackend(ws))],
    interrupt_on={"publish_report": {"allowed_decisions": ["approve", "reject"]}},
)

r = h.pending("70d54e478352")
print(f"{len(r.messages)} mensajes · en pausa: {r.paused} · "
      f"{len(r.plan_updates)} planes · {len(r.delegations)} delegaciones")
for m in r.messages:
    for call in getattr(m, "tool_calls", None) or []:
        print("acción:", call["name"])
    if m.type == "tool" and m.name in ("ask_user", "publish_report"):
        print("   observación:", str(m.content)[:120])
```

> ⚠️ `state/checkpoints.sqlite` contiene **conversaciones completas**, incluidos los resultados de búsqueda y los textos de los informes. Está en `.gitignore` y no debe compartirse.
