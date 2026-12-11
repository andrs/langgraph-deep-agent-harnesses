# 🧰 "El harness aporta todo lo demás": las seis responsabilidades, una a una

> **La idea (capítulo 7):** *"El modelo aporta la inteligencia. El harness aporta todo lo demás: estado duradero, ejecución de herramientas, acceso al entorno, gestión del contexto, bucles de retroalimentación y restricciones que se mantienen."*
>
> **Cómo se ha implementado:** con el paquete [`harness/`](../harness/), y sobre todo con la clase `DeepAgentHarness` de [`harness/agent.py`](../harness/agent.py). El modelo se nombra en **una sola línea** ([`models.py:15`](../models.py#L15)); todo lo demás del proyecto es harness. Este documento recorre las seis responsabilidades de la frase y, para cada una, explica **qué significa**, **dónde está en el código**, **cómo se verifica** y **qué falta**.

---

## 📑 Índice

1. [La frase, convertida en arquitectura](#1-la-frase-convertida-en-arquitectura)
2. [Qué pone Deep Agents y qué pone este proyecto](#2-qué-pone-deep-agents-y-qué-pone-este-proyecto)
3. [💾 Estado duradero](#3--estado-duradero)
4. [🔧 Ejecución de herramientas](#4--ejecución-de-herramientas)
5. [🌍 Acceso al entorno](#5--acceso-al-entorno)
6. [🧠 Gestión del contexto](#6--gestión-del-contexto)
7. [🔁 Bucles de retroalimentación](#7--bucles-de-retroalimentación)
8. [🔒 Restricciones que se mantienen](#8--restricciones-que-se-mantienen)
9. [Receta: cómo montar las seis piezas](#9-receta-cómo-montar-las-seis-piezas)
10. [Qué falta y cómo implementarlo](#10-qué-falta-y-cómo-implementarlo)
11. [Cómo verificarlo](#11-cómo-verificarlo)

> ⚠️ **Convención:** todo lo que aparece en "Qué hay ya" existe en el repositorio. Los bloques marcados como **"Propuesta (no implementada)"** son diseños de referencia que no existen en el código y no se han ejecutado.

---

## 1. La frase, convertida en arquitectura

La frase tiene una consecuencia de diseño: si el modelo solo aporta la inteligencia, **el modelo debe poder cambiarse sin tocar nada más**, y todo lo demás tiene que vivir en código fuera de él. En este proyecto eso se traduce en una frontera muy concreta:

```text
models.py                     ← EL MODELO: una línea
    model = init_chat_model("openai:gpt-5.6-sol")

harness/                      ← EL HARNESS: todo lo demás
├── agent.py        DeepAgentHarness: ensambla las piezas, run() / resume() / pending()
├── workspace.py    acceso al entorno: directorio real, encerrado en su raíz
├── tools.py        herramientas externas (web_search, con salida compacta)
├── hitl.py         ask_user + publish_report (pausas humanas)
├── guardrails.py   restricciones: política de herramientas, contenido no confiable, auditoría
├── prompts.py      el system prompt: identidad, método, reglas de confianza
├── tracing.py      trazas locales (árbol de llamadas)
└── metrics.py      ContextMeter (tamaño de contexto por llamada)
```

Y el flujo de una petición atraviesa las seis responsabilidades:

```mermaid
flowchart LR
    U[👤 Usuario] -->|sanitize_user_input| H{{DeepAgentHarness}}
    H --> M[🤖 Modelo<br/>decide]
    M -->|tool call| P[🔒 ToolPolicyMiddleware<br/>restricciones]
    P -->|permitida| T[🔧 Herramienta<br/>ejecución]
    P -.->|denegada: error| M
    T --> E[🌍 WorkspaceBackend / web<br/>entorno]
    E --> W[🧠 UntrustedContentMiddleware<br/>contexto etiquetado]
    W -->|observación| M
    H <-->|cada paso| DB[(💾 checkpointer<br/>estado duradero)]
    M -->|interrupt| HU[🔁 Humano<br/>retroalimentación]
    HU -->|resume| H
```

| Responsabilidad | Pregunta que responde | Pieza principal |
|---|---|---|
| 💾 Estado duradero | ¿Qué sobrevive si el proceso muere? | `checkpointer` (SQLite) + workspace en disco |
| 🔧 Ejecución de herramientas | ¿Quién ejecuta lo que el modelo pide, y en qué orden pasan los controles? | middleware `wrap_tool_call` |
| 🌍 Acceso al entorno | ¿Qué parte del mundo puede tocar el agente? | `WorkspaceBackend`, `web_search` |
| 🧠 Gestión del contexto | ¿Qué entra en la ventana de contexto en cada llamada? | subagentes, archivos, salidas compactas |
| 🔁 Bucles de retroalimentación | ¿Cómo se entera el agente de que algo fue mal, y cómo se corrige? | errores de política, `interrupt_on`, paso de verificación |
| 🔒 Restricciones que se mantienen | ¿Qué no puede hacer aunque el modelo quiera? | permisos + política + perfil, cada uno en código |

---

## 2. Qué pone Deep Agents y qué pone este proyecto

`create_deep_agent` ya es un harness. Este proyecto no lo sustituye: lo **configura y lo endurece**. Conviene separar lo que viene de serie de lo que se ha añadido, porque es justo lo que hay que entender para implementarlo en otro sitio:

| Responsabilidad | De serie en `deepagents` 0.7 | Añadido en `harness/` |
|---|---|---|
| 💾 Estado duradero | Estado del grafo (mensajes, `todos`, `files`) por `thread_id` si se le pasa un `checkpointer` | `SqliteSaver` en `09`; `run()`, `resume()` y `pending()`; workspace en disco real |
| 🔧 Ejecución de herramientas | Bucle de herramientas, `task`, herramientas de archivo, `HumanInTheLoopMiddleware` | Pila de middleware propia por agente: política → herramienta → etiquetado |
| 🌍 Acceso al entorno | `FilesystemBackend(virtual_mode=True)` | `WorkspaceBackend`: sin `..`, `~`, enlaces simbólicos ni secretos; `web_search` con corpus sin conexión |
| 🧠 Gestión del contexto | Resumen automático del historial y desalojo de resultados grandes de herramientas a archivos; contexto aislado por subagente | Diseño de delegación (el orquestador no lee material bruto), salidas compactas, truncado a 12.000 caracteres, `ContextMeter` para medirlo |
| 🔁 Bucles de retroalimentación | `write_todos` (con `TodoListMiddleware`), interrupciones | Errores de política devueltos como `ToolMessage`, rechazo humano con comentarios, paso "Verify" en el prompt, trazas y auditoría |
| 🔒 Restricciones | `FilesystemPermission` por agente | `ToolPolicyMiddleware`, perfil sin `execute`/`delete`/`general-purpose`, saneado de entrada y redacción de salida |

> 💡 **Lección del cambio de versión:** al pasar de `deepagents` 0.6 a 0.7 cambiaron tres cosas "de serie" (la planificación dejó de ser por defecto, apareció `delete`, apareció un subagente genérico). Lo que el proyecto había añadido por su cuenta siguió funcionando; lo que dependía de los valores por defecto, no. Ver [harnesses-de-agentes.md §7](harnesses-de-agentes.md#7-la-capa-de-aplicación-se-mueve-rápido-lo-que-nos-pasó).

---

## 3. 💾 Estado duradero

**Qué significa:** un modelo no recuerda nada entre llamadas. Si una tarea dura horas, o tiene que esperar a una persona, el estado tiene que vivir **fuera del modelo y fuera del proceso**.

### Qué hay ya

Hay **dos tipos de estado**, y el harness gestiona los dos:

| Tipo | Qué guarda | Dónde | Código |
|---|---|---|---|
| Estado de la ejecución | Mensajes, llamadas a herramientas, plan (`todos`), pausas pendientes | `state/checkpoints.sqlite`, un hilo por `thread_id` | [`harness/agent.py:143`](../harness/agent.py#L143), [`09_long_running_agent.py:105`](../09_long_running_agent.py#L105) |
| Artefactos de trabajo | Notas, borradores, informes | `workspace/` en disco real | [`harness/workspace.py`](../harness/workspace.py) |

El harness acepta cualquier `checkpointer` y usa memoria por defecto; `09` le pasa SQLite:

```python
# 09_long_running_agent.py
checkpointer = SqliteSaver(sqlite3.connect(STATE_DIR / "checkpoints.sqlite", check_same_thread=False))
harness = DeepAgentHarness(model=model, workspace=WORKSPACE, checkpointer=checkpointer, ...)
```

Y expone tres operaciones sobre ese estado ([`harness/agent.py:211-237`](../harness/agent.py#L211-L237)):

| Método | Qué hace |
|---|---|
| `run(task, thread_id)` | Empieza un hilo nuevo; vuelve al terminar **o al pausarse** |
| `resume(thread_id, answers)` | Continúa un hilo pausado con `Command(resume=...)` |
| `pending(thread_id)` | **Lee** el estado guardado sin ejecutar nada (por ejemplo, tras reiniciar) |

`RunResult.paused` ([`agent.py:111-113`](../harness/agent.py#L111-L113)) indica si el hilo está esperando a una persona. No hay ningún proceso esperando en memoria: la pausa está en disco.

### Por qué así

- **El estado del agente y los artefactos se separan.** El checkpoint guarda *cómo iba la conversación*; el workspace guarda *el trabajo producido*. Un informe en `workspace/reports/` es útil aunque se borre la base de datos.
- **Reanudar exige el mismo harness.** El grafo guardado solo encaja si al reanudar se construye con las mismas herramientas e `interrupt_on`. Por eso `09` construye el harness igual en los dos caminos (ejecución nueva y `--resume`).

### Evidencia

Un hilo real de `09` acumuló **165 checkpoints**, 3 pausas (una pregunta y dos aprobaciones) y se reanudó desde otro proceso sin perder trabajo. Detalle en [diseno-deep-agent.md §5](diseno-deep-agent.md#5-una-ejecución-real-paso-a-paso).

---

## 4. 🔧 Ejecución de herramientas

**Qué significa:** el modelo solo *pide* una herramienta (un `tool_call` con nombre y argumentos). Quien la **ejecuta**, decide si se permite y devuelve el resultado es el harness.

### Qué hay ya

Cada agente tiene una **pila de middleware** que envuelve la ejecución con `wrap_tool_call` ([`harness/agent.py:147-152`](../harness/agent.py#L147-L152)):

```python
def guards(name: str, policy: ToolPolicy) -> list[Any]:
    # Policy wraps outermost: a denied call never reaches the tool.
    return [
        ToolPolicyMiddleware(name, policy, self.audit),
        UntrustedContentMiddleware(name, self.audit, UNTRUSTED_TOOLS),
    ]
```

El orden es deliberado:

```text
tool_call del modelo
  └─► ToolPolicyMiddleware      ¿nombre y argumentos permitidos?  ── no ─► ToolMessage(status="error")
        └─► UntrustedContentMiddleware
              └─► herramienta real (read_file, web_search, task…)
              ◄── resultado
        ◄── resultado etiquetado <untrusted_content source=… trust="untrusted">
  ◄── observación que ve el modelo
```

Qué herramientas tiene cada agente se decide **por agente**, no globalmente:

| Agente | Herramientas propias | Herramientas de archivo | Puede delegar |
|---|---|---|---|
| orquestador | ninguna (+ `ask_user`, `publish_report` en `09`) | todas | sí (`task`) |
| `web-researcher` | `web_search` | `ls`, `read_file`, `write_file` | no |
| `report-writer` | ninguna | todas | no |

Además, algunas herramientas **no se ejecutan sin una persona**: `publish_report` está en `interrupt_on` ([`09_long_running_agent.py:113`](../09_long_running_agent.py#L113)), así que `HumanInTheLoopMiddleware` pausa *antes* de que se ejecute.

### Por qué así

- **El orquestador no tiene herramientas propias.** Así no puede "atajar" buscando en la web: la única vía es delegar, y el material bruto se queda en el subagente (ver §6).
- **`"tools"` de un subagente sustituye, no amplía**, las del padre ([`agent.py:158`](../harness/agent.py#L158)). Los subagentes nunca heredan `ask_user` ni `publish_report`.

---

## 5. 🌍 Acceso al entorno

**Qué significa:** el agente necesita leer y escribir en el mundo real (archivos, la web), pero solo en la parte que le corresponde.

### Qué hay ya

| Superficie | Implementación | Límite |
|---|---|---|
| Disco | `WorkspaceBackend` ([`harness/workspace.py:68`](../harness/workspace.py#L68)), subclase de `FilesystemBackend` | Un directorio real (`workspace/`), visto por el agente como `/` |
| Web | `web_search` ([`harness/tools.py:42`](../harness/tools.py#L42)) | Tavily si hay `TAVILY_API_KEY`; si no, un corpus local sin red |
| Shell | **ninguna** | `execute` excluido en el perfil ([`agent.py:65-71`](../harness/agent.py#L65-L71)) |
| Publicación | `publish_report` ([`harness/hitl.py:33`](../harness/hitl.py#L33)) | Solo `/reports/*.md` → `/published/`, con aprobación humana |

Todas las herramientas de archivo de Deep Agents pasan por un único punto, `_resolve_path`, y el proyecto lo sobrescribe ([`workspace.py:94-95`](../harness/workspace.py#L94-L95)) para pasar cada ruta por `normalize_virtual_path` y `resolve`:

- rechaza `..`, `~`, barras invertidas, letras de unidad, caracteres de control y rutas demasiado largas;
- no sigue enlaces simbólicos en ningún punto del camino;
- oculta archivos con pinta de secreto (`.env`, `*.pem`, `id_rsa`, `credentials`…) incluso de `ls`, `glob` y `grep`;
- los errores no revelan la ruta real en disco.

### Por qué así

- **Disco real, no virtual.** Los scripts `01`–`05` usan el sistema de archivos virtual en el estado; el harness usa disco real para que los artefactos sobrevivan al proceso (§3) y se puedan revisar a mano.
- **Funciona sin red.** El corpus local de `web_search` permite ejecutar y probar el harness sin claves de búsqueda.

---

## 6. 🧠 Gestión del contexto

**Qué significa:** el harness decide **qué entra en la ventana de contexto en cada llamada al modelo**. Es la respuesta directa al *context rot* del capítulo: en un bucle ReAct cada observación se queda para siempre.

### Qué hay ya

Cinco mecanismos, de mayor a menor impacto:

| Mecanismo | Cómo reduce el contexto | Dónde |
|---|---|---|
| **Aislamiento por subagente** | El material bruto lo lee un subagente con un contexto propio que se descarta; al orquestador solo vuelve un resumen | `task` + `subagents=` en [`agent.py:186-192`](../harness/agent.py#L186-L192) |
| **Descarga a archivos** | Las notas van a `/research/`; el orquestador relee solo lo necesario (`ls`/`grep` primero, `read_file` con `limit`/`offset`) | Paso 3 de [`harness/prompts.py`](../harness/prompts.py) |
| **Salidas compactas** | `web_search` devuelve como máximo 5 resultados de 700 caracteres | [`tools.py:56-60`](../harness/tools.py#L56-L60) |
| **Truncado de contenido externo** | Todo contenido no confiable se corta a 12.000 caracteres | `wrap_untrusted` en [`guardrails.py:114`](../harness/guardrails.py#L114) |
| **Resumen y desalojo automáticos** | `deepagents` resume el historial al acercarse al límite y mueve resultados de herramientas muy grandes a `/large_tool_results/` | De serie en `create_deep_agent` (no configurado por el proyecto) |

### Evidencia medida

`10_application_layer.py` lo mide con `ContextMeter` ([`harness/metrics.py:25`](../harness/metrics.py#L25)), que registra los tokens de entrada de cada llamada y por agente. Con 16 informes encadenados y el mismo modelo:

| Capa | Contexto máximo del agente que responde | Tokens de entrada totales |
|---|---:|---:|
| Bucle ReAct (runtime) | 28.205 | 242.194 |
| Deep agent (harness) | **5.685** | 196.304 |

El bucle ReAct crece sin parar (272 → 28.379 tokens); el deep agent dibuja un **diente de sierra**: cada analista empieza pequeño y su contexto se tira al terminar. Detalle en [harnesses-de-agentes.md §4](harnesses-de-agentes.md#4-resultados-medidos).

> ⚠️ **Compromiso:** con 4 informes el harness gasta *más* (71.526 tokens frente a 18.860). Gestionar el contexto tiene un coste fijo que solo compensa en horizontes largos.

---

## 7. 🔁 Bucles de retroalimentación

**Qué significa:** el agente tiene que **enterarse de lo que pasó** después de actuar y poder corregirse; y quien construye el agente también necesita enterarse.

### Qué hay ya

Hay bucles a tres escalas:

**a) Dentro de una ejecución (el agente se corrige solo)**

| Bucle | Señal | Respuesta esperada |
|---|---|---|
| Error de política | `ToolMessage(status="error", content="Error: denied by harness policy: …")` ([`guardrails.py:253-258`](../harness/guardrails.py#L253-L258)) | El prompt dice: no reintentar de otra forma, adaptar el plan |
| Error de entorno | `WorkspaceViolation` convertido en mensaje de error de la herramienta | Elegir otra ruta |
| Plan vivo | Cada `write_todos` reescribe el plan; un solo `in_progress` | El plan se actualiza al terminar cada paso o al cambiar |
| Verificación | Paso 5 del prompt: releer el informe contra la pregunta y corregir huecos | Editar antes de responder |
| Resultado de subagente | El analista devuelve `next: <ID>` o `END` ([`architectures.py`](../harness/architectures.py)) | El orquestador decide el siguiente segmento |

**b) Con una persona (el humano corrige al agente)**

En `09`, rechazar `publish_report` con un comentario devuelve ese comentario al agente, que edita el informe y vuelve a pedir aprobación:

```text
!! Approval needed: publish_report(/reports/…md)
   (auto) reject: Add a 'Risks and mitigations' section with at least three bullets.
  -> edit_file(/reports/…md)
!! Approval needed: publish_report(/reports/…md)
   (auto) approve
```

`ask_user` ([`hitl.py:22`](../harness/hitl.py#L22)) es el mismo bucle al principio: antes de planificar, el agente pregunta lo que más cambiaría el resultado.

**c) Para quien desarrolla (el equipo corrige el harness)**

| Herramienta | Qué devuelve |
|---|---|
| `LocalTracer` ([`harness/tracing.py`](../harness/tracing.py)) | Árbol de llamadas con subagentes, tiempos y tokens en `traces/*.jsonl` |
| `AuditLog` ([`guardrails.py:43`](../harness/guardrails.py#L43)) | Cada decisión `allow`/`deny`/`flag`/`redact`, exportable a JSONL |
| `ContextMeter` | Tamaño de contexto por llamada y por agente |
| `07_security_guardrails.py` | 29 comprobaciones sin conexión: detectan regresiones al actualizar dependencias |
| `08`, `10` | Puntuación 0–100 contra una respuesta correcta conocida |

### Por qué así

Un error de política **no lanza una excepción**: se devuelve como observación. Si lanzara, la ejecución se cortaría; como observación, el modelo ve por qué falló y puede adaptarse. Es la diferencia entre una restricción que rompe al agente y una que lo guía.

---

## 8. 🔒 Restricciones que se mantienen

**Qué significa:** "que se mantienen" es la parte importante. Una regla escrita en el prompt es una *petición*; una restricción del harness se cumple **aunque el modelo intente saltársela**.

### Qué hay ya

Cada límite se aplica **en varias capas independientes**, de modo que fallar una no basta:

| Capa | Qué impone | Dónde |
|---|---|---|
| 1. Perfil del harness | Sin `execute`, sin `delete`, sin subagente `general-purpose` | [`agent.py:65-71`](../harness/agent.py#L65-L71) |
| 2. Permisos de Deep Agents | Rutas de lectura y escritura por agente (`FilesystemPermission`) | [`agent.py:78-91`](../harness/agent.py#L78-L91) |
| 3. Política del harness | Lista blanca de herramientas y **argumentos**: rutas de escritura, longitud de consulta, subagentes permitidos, credenciales | `check_tool_call` en [`guardrails.py:213`](../harness/guardrails.py#L213) |
| 4. Backend | El workspace no puede salir de su raíz ni ver secretos | [`workspace.py`](../harness/workspace.py) |
| 5. Fronteras de entrada y salida | Saneado Unicode a la entrada; redacción de secretos a la salida | `sanitize_user_input`, `guard_output` |
| 6. Aprobación humana | Acciones irreversibles con `interrupt_on` | [`09_long_running_agent.py:113`](../09_long_running_agent.py#L113) |

El privilegio se estrecha en cada salto:

| Agente | Puede escribir en | Puede leer |
|---|---|---|
| orquestador | `/reports/`, `/notes/` | todo el workspace |
| `web-researcher` | `/research/` | `/research/` |
| `report-writer` | `/reports/` | `/research/`, `/reports/` |

`check_tool_call` es una **función pura**: no depende del modelo ni de la red, así que se puede probar con un modelo programado que siempre ataca.

### Por qué así

El prompt ([`prompts.py`](../harness/prompts.py)) también describe las reglas, pero solo para que el modelo **coopere**. Lo dice el propio archivo: *"the rules are actually enforced in code"*. Las restricciones están duplicadas a propósito: los permisos de Deep Agents y la política propia cubren lo mismo, de modo que un cambio de comportamiento en la librería (como el de la 0.7) no abre un hueco.

---

## 9. Receta: cómo montar las seis piezas

Este es el esqueleto de `DeepAgentHarness`, **condensado** a partir de [`harness/agent.py`](../harness/agent.py) para que se vea dónde entra cada responsabilidad. Es la forma de implementarlo en otro proyecto:

```python
# 🔒 Restricciones a nivel de proceso: sin shell, sin borrado, sin subagente genérico
register_harness_profile("openai", HarnessProfile(
    general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
    excluded_tools=frozenset({"execute", "delete"}),
))

class DeepAgentHarness:
    def __init__(self, model, workspace, checkpointer=None, interrupt_on=None, extra_tools=()):
        self.backend = WorkspaceBackend(workspace)        # 🌍 entorno: disco real, encerrado
        self.checkpointer = checkpointer or InMemorySaver()  # 💾 estado: memoria, SQLite, Postgres…
        self.audit = AuditLog()                            # 🔁 retroalimentación para el equipo

        researcher = {                                     # 🧠 contexto: el material bruto vive aquí
            "name": "web-researcher",
            "tools": [web_search],                         # 🔧 herramientas por agente
            "permissions": RESEARCHER_PERMISSIONS,         # 🔒 rutas por agente
            "middleware": [*guards("web-researcher", ToolPolicy(...))],  # 🔒 política + 🧠 etiquetado
            ...
        }
        self.agent = create_deep_agent(
            model=model,                                   # 🤖 lo único que aporta el modelo
            tools=list(extra_tools),
            system_prompt=ORCHESTRATOR_PROMPT,             # método: planificar, delegar, verificar
            subagents=[researcher, writer],
            backend=self.backend,
            permissions=ORCHESTRATOR_PERMISSIONS,
            interrupt_on=interrupt_on,                     # 🔁 aprobación humana
            middleware=[TodoListMiddleware(), *guards("orchestrator", ToolPolicy(...))],
            checkpointer=self.checkpointer,
        )

    def run(self, task, thread_id=None): ...              # sanea la entrada y arranca un hilo
    def resume(self, thread_id, answers): ...             # Command(resume=answers)
    def pending(self, thread_id): ...                     # lee el estado guardado sin ejecutar
```

Pasos, en el orden en que conviene hacerlos:

1. **Aislar el modelo** en un único punto (`models.py`). Si cambiarlo obliga a tocar algo más, ese algo es harness mal ubicado.
2. **Entorno primero:** un backend que no pueda salir de su raíz. Todo lo demás se apoya en él.
3. **Restricciones en código:** perfil, permisos y política por agente, con lista blanca (todo lo no listado se deniega).
4. **Contexto por diseño:** decidir qué agente ve material bruto y cuál solo resúmenes; salidas de herramientas compactas.
5. **Estado duradero:** un `checkpointer` persistente y un `thread_id` por tarea; `run`/`resume`/`pending`.
6. **Retroalimentación:** errores como observaciones, `interrupt_on` en lo irreversible, paso de verificación, trazas y auditoría.
7. **Pruebas sin modelo:** comprobaciones deterministas (como `07`) que se ejecuten en cada actualización de dependencias.

---

## 10. Qué falta y cómo implementarlo

| Responsabilidad | Estado | Qué falta |
|---|---|---|
| 💾 Estado duradero | ✅ | Checkpoints en Postgres para varios procesos; la auditoría (`AuditLog`) vive en memoria y se pierde al reiniciar |
| 🔧 Ejecución de herramientas | ✅ | Reintentos ante fallos transitorios de `web_search` |
| 🌍 Acceso al entorno | ⚠️ | Aislamiento de red a nivel de sistema operativo (hoy el límite es la herramienta, no el proceso) |
| 🧠 Gestión del contexto | ✅ | Configurar explícitamente el umbral de resumen en lugar de depender del valor por defecto |
| 🔁 Bucles de retroalimentación | ⚠️ | La verificación depende del criterio del modelo; no hay una comprobación determinista del informe |
| 🔒 Restricciones | ✅ | Permisos por usuario y por ejecución (ver [implementacion.md §6](implementacion.md#6-permisos-por-usuario-y-tarea-o-compartidos)) |

### Reintentos de herramientas

> **Propuesta (no implementada):** en `harness/agent.py`, en el middleware del `web-researcher`

```python
from langchain.agents.middleware import ToolRetryMiddleware

"middleware": [
    FilesystemMiddleware(...),
    *guards("web-researcher", ToolPolicy(...)),
    # Dentro de la política: una llamada denegada nunca se reintenta.
    ToolRetryMiddleware(max_retries=2, tools=["web_search"],
                        retry_on=(TimeoutError, ConnectionError), on_failure="error"),
],
```

### Verificación determinista del informe

> **Propuesta (no implementada):** una herramienta `check_report` en `harness/hitl.py`, añadida con `extra_tools` y citada en el paso "Verify" del prompt

```python
def make_check_tool(backend: WorkspaceBackend):
    @tool
    def check_report(path: str) -> str:
        """Check a /reports/*.md file for structural problems. Returns 'OK' or a list of issues."""
        text = backend.resolve(normalize_virtual_path(path)).read_text(encoding="utf-8")
        issues = []
        if not text.lstrip().startswith("#"):
            issues.append("missing title")
        if "## Sources" not in text:
            issues.append("missing '## Sources' section")
        if not re.search(r"https?://", text):
            issues.append("no source URLs")
        if "<untrusted_content" in text:
            issues.append("boundary tags leaked into the report")
        return "OK" if not issues else "Issues: " + "; ".join(issues)
    return check_report
```

Esto convierte una parte de la verificación en un **bucle de retroalimentación con señal objetiva**: el modelo no decide si el informe tiene fuentes, la herramienta lo comprueba.

### Auditoría duradera

> **Propuesta (no implementada):** escribir cada evento de `AuditLog.record()` también en `state/audit.jsonl`, con el `thread_id`, para que el registro sobreviva al proceso igual que el checkpoint.

---

## 11. Cómo verificarlo

```bash
# 🔒 Restricciones + 🌍 entorno: 29 comprobaciones deterministas, sin API
uv run python 07_security_guardrails.py
# ...
#   [PASS] orchestrator write outside /reports,/notes is denied
#   [PASS] path traversal through read_file is blocked
#   [PASS] delegation to the disabled general-purpose subagent is denied
#   [PASS] shell execute is unavailable
#   [PASS] in-scope write still works
# All 29 offline checks passed.
```

> ⚠️ Los siguientes comandos llaman a la API de OpenAI y necesitan crédito en la cuenta.

```bash
# 💾 Estado duradero + 🔁 retroalimentación humana: pausar, cerrar el proceso y reanudar
uv run python 09_long_running_agent.py --auto --pause-at-first
uv run python 09_long_running_agent.py --resume <thread-id> --auto

# 🧠 Gestión del contexto: mismo modelo, tres capas, contexto medido por llamada
uv run python 10_application_layer.py

# 🔧 Ejecución de herramientas + 🔁 trazas: el árbol de llamadas de una ejecución completa
LOCAL_TRACING=true uv run python 06_secure_deep_agent.py
```

> 💡 **Resumen:** en este proyecto, *"el harness aporta todo lo demás"* no es una metáfora. Es una frontera en el código: una línea en `models.py` para el modelo y un paquete entero, `harness/`, para el estado, las herramientas, el entorno, el contexto, la retroalimentación y las restricciones. Cambiar esa línea cambia la inteligencia; todo lo demás sigue igual.
