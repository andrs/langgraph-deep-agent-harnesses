# 🏗️ Innovación en la capa de aplicación: harnesses de agentes

> **La idea en una frase:** **Agente = Modelo + Harness.** Los modelos mejoran de forma gradual; lo que está cambiando rápido, y donde está buena parte de la ganancia disponible hoy, es la **capa de aplicación**: el *harness* que se construye alrededor del modelo.
>
> **Cómo se ha implementado:** el script [`10_application_layer.py`](../10_application_layer.py) lo **mide**. Ejecuta el mismo modelo sobre la misma tarea con tres capas distintas y compara los resultados contra una respuesta correcta conocida. El paquete [`harness/`](../harness/) es, en sí mismo, un ejemplo de *harness engineering*: todo lo que añade (seguridad, ejecuciones largas, trazas) se consiguió **sin cambiar el modelo**.

---

## 📑 Índice

1. [La idea: por qué la innovación está en la capa de aplicación](#1-la-idea-por-qué-la-innovación-está-en-la-capa-de-aplicación)
2. [Framework, runtime y harness: tres niveles de "ya montado"](#2-framework-runtime-y-harness-tres-niveles-de-ya-montado)
3. [Cómo se ha implementado: el experimento `10`](#3-cómo-se-ha-implementado-el-experimento-10)
4. [Resultados medidos](#4-resultados-medidos)
5. [Cómo leer los resultados (sin hacer trampas)](#5-cómo-leer-los-resultados-sin-hacer-trampas)
6. [El proyecto entero como ejercicio de *harness engineering*](#6-el-proyecto-entero-como-ejercicio-de-harness-engineering)
7. [La capa de aplicación se mueve rápido: lo que nos pasó](#7-la-capa-de-aplicación-se-mueve-rápido-lo-que-nos-pasó)
8. [Decisiones de diseño y alternativas descartadas](#8-decisiones-de-diseño-y-alternativas-descartadas)
9. [Lecciones para producción](#9-lecciones-para-producción)
10. [Cómo reproducirlo](#10-cómo-reproducirlo)

---

## 1. La idea: por qué la innovación está en la capa de aplicación

### Los modelos mejoran, pero de forma incremental

Cada nueva generación de LLM razona algo mejor, amplía sus capacidades y comete menos errores. Pero el progreso es **gradual, no exponencial**. Si una organización espera al "siguiente modelo" para que su agente funcione, está dejando sobre la mesa la mayor parte de la mejora disponible hoy.

### Lo que sí se mueve rápido: el harness

Un **harness de agente** es lo que obtienes cuando alguien ya ha conectado todas las piezas que hacen funcionar a un agente encima de los componentes básicos:

- 📝 prompts por defecto bien diseñados,
- 🔧 gestión de herramientas (ejecución, errores, reintentos),
- 🧭 planificación,
- 📁 acceso a archivos para guardar estado intermedio,
- 🧑‍🤝‍🧑 delegación en subagentes,
- 🗜️ gestión del contexto (resumir, descargar a disco),
- 💾 persistencia, pausa y reanudación,
- 🔒 límites y controles.

Hace cinco años, que un sistema de IA construyera una aplicación funcional y bien acabada desde cero, sin intervención humana, parecía irreal. Hoy existe. El motivo **no son solo modelos mejores**, sino **cómo se aprovechan**: apilando abstracciones sobre los agentes y componiendo agentes dentro de sistemas. Eso es *harness engineering*.

### La fórmula

```text
Agente  =  Modelo  +  Harness
            │           │
            │           └── estado duradero, ejecución de herramientas, acceso al entorno,
            │               gestión del contexto, bucles de retroalimentación, restricciones
            └── inteligencia
```

> 💡 **Consecuencia práctica:** con el mismo modelo, dos harnesses distintos dan agentes con costes, fiabilidad, seguridad y escalabilidad muy diferentes. Este proyecto lo demuestra con números.

---

## 2. Framework, runtime y harness: tres niveles de "ya montado"

| Nivel | Qué te da | Lo que haces tú | En este proyecto |
|---|---|---|---|
| 🧱 **Framework** | **Piezas sueltas**: modelos, mensajes, herramientas | Montarlo todo: el prompt, el bucle, los errores | `langchain`: `init_chat_model`, `@tool`, mensajes |
| ⚙️ **Runtime** | **Gestión de la ejecución**: el bucle, el estado, los checkpoints | Decidir qué capacidades tiene el agente | `langgraph` y `create_agent`: el bucle ReAct, `InMemorySaver`, `SqliteSaver`, `interrupt()`, streaming |
| 🏗️ **Harness** | **El trabajo de montaje ya hecho**: planificación, archivos, subagentes, prompt base | Configurarlo para tu caso | `deepagents` y `create_deep_agent` |
| 🛡️ **Tu harness de aplicación** | Lo específico de tu negocio y tu riesgo | Construirlo | El paquete [`harness/`](../harness/) de este proyecto |

```mermaid
flowchart TB
    M["🧠 Modelo: gpt-5.6-sol<br/>(una sola línea en models.py)"]
    F["🧱 Framework: langchain<br/>init_chat_model · @tool · mensajes"]
    R["⚙️ Runtime: langgraph<br/>bucle · estado · checkpoints · interrupt"]
    H["🏗️ Harness: deepagents<br/>write_todos · archivos · task · prompt base"]
    A["🛡️ Harness de aplicación: harness/<br/>sandbox · políticas · etiquetas de confianza<br/>HITL · trazas · auditoría"]
    M --> F --> R --> H --> A
    A --> APP(["🚀 Scripts 06 · 07 · 09"])
```

Cada nivel se apoya en el anterior. **Ninguno sustituye al modelo**; lo que cambia es cuánto trabajo de montaje ya está hecho y cuánto control tienes.

---

## 3. Cómo se ha implementado: el experimento `10`

### El principio del experimento

Para demostrar que **la capa, y no el modelo, decide cómo escala el trabajo**, hay que fijar todo lo demás:

| Se mantiene igual | Se cambia |
|---|---|
| ✅ El modelo (`gpt-5.6-sol`, el mismo objeto de `models.py`) | 🔄 La capa alrededor del modelo |
| ✅ La tarea (el mismo texto de enunciado) | |
| ✅ Los datos (la misma cadena de 16 informes, semilla fija) | |
| ✅ La herramienta (`read_report`) | |
| ✅ La forma de puntuar (respuesta correcta conocida) | |

### La tarea: una auditoría con respuesta conocida

[`harness/corpus.py`](../harness/corpus.py) genera una **cadena de informes de incidentes** sintéticos y deterministas:

- Cada informe tiene unos 1.700 tokens, casi todo registros de log (como los postmortems reales), y los hechos importantes están enterrados en el texto.
- **Cada informe indica cuál es el siguiente**, con identificadores aleatorios. El trabajo es secuencial: no se puede saber cuál es el informe *k+1* sin leer el *k*, igual que en una investigación real.
- Hay **trampas** sembradas: severidades que se rebajan más adelante en el informe y causas "sospechosas" al principio que no coinciden con la causa confirmada al final.
- `ground_truth()` calcula la respuesta correcta y `score()` puntúa de 0 a 100: F1 del conjunto de incidentes SEV1 (50), exactitud de la causa raíz (25) y recuento por servicio (25).

### Las tres capas, en código

Las tres están en [`harness/architectures.py`](../harness/architectures.py):

**1️⃣ Bloque de framework: montarlo todo a mano, una sola llamada** ([harness/architectures.py:65](../harness/architectures.py#L65))

```python
def run_single_call(model, reports, task, callbacks=None) -> str:
    """Framework building block: stuff everything into one prompt, one model call."""
    corpus = "\n\n".join(f"===== {rid} =====\n{text}" for rid, text in sorted(reports.items()))
    prompt = task + "\n\nYou have no tools; all reports of the investigation are below.\n\n" + corpus
    reply = model.invoke(prompt, config={"callbacks": callbacks or []})
    return str(reply.text)
```

Aquí no hay agente: **tú** has hecho todo el trabajo de recopilación por adelantado y el modelo solo lee y responde.

**2️⃣ Runtime: un bucle ReAct gestionado** ([harness/architectures.py:73](../harness/architectures.py#L73))

```python
def build_shallow_agent(model, tools):
    """Runtime: a plain ReAct tool-calling loop with nothing else around it."""
    return create_agent(model=model, tools=tools, system_prompt=SHALLOW_PROMPT, name="shallow")
```

El runtime gestiona la ejecución: decide → llama a la herramienta → añade la observación → repite. No hay planificación, subagentes ni archivos: **todas las observaciones se acumulan en un único contexto**.

**3️⃣ Harness: planificación, subagentes con contexto aislado y archivos** ([harness/architectures.py:78](../harness/architectures.py#L78))

```python
def build_deep_agent(model, read_report):
    """Harness: planning + isolated subagent contexts + filesystem for intermediate state."""
    analyst = {
        "name": "report-analyst",
        "description": ANALYST_DESCRIPTION,
        "system_prompt": ANALYST_PROMPT,
        "tools": [read_report],                       # solo el analista puede leer informes
        "permissions": [
            FilesystemPermission(operations=["write"], paths=["/findings/**"]),
            FilesystemPermission(operations=["write"], paths=["/**"], mode="deny"),
        ],
    }
    return create_deep_agent(
        model=model,
        # sin herramientas propias: el texto bruto de los informes nunca entra aquí
        system_prompt=ORCHESTRATOR_PROMPT,
        subagents=[analyst],
        middleware=[TodoListMiddleware()],
        name="orchestrator",
    )
```

Cómo trabaja el deep agent:

```mermaid
sequenceDiagram
    autonumber
    participant O as 🧭 Orquestador
    participant A as 🔎 report-analyst
    participant FS as 📁 /findings/
    O->>O: write_todos (recorrer la cadena por tramos, agregar, verificar)
    loop un tramo de hasta 4 informes cada vez
        O->>A: task(ID inicial, archivo /findings/segment-k.jsonl)
        A->>A: read_report ×4 (contexto propio, se descarta al terminar)
        A->>FS: write_file (una línea JSON por informe)
        A-->>O: "wrote 4 findings, next: INC-xxxx"
    end
    O->>FS: read_file de /findings/*.jsonl (archivos pequeños)
    O->>O: calcular la respuesta y verificar duplicados
```

Las tres capacidades del harness se aplican aquí:

| Capacidad | Para qué sirve en esta tarea |
|---|---|
| 🧭 Planificación (`write_todos`) | Mantener el hilo de una tarea larga: tramos, agregación, verificación |
| 🧑‍🤝‍🧑 Subagentes con contexto aislado | El analista absorbe los ~1.700 tokens de cada informe; el orquestador solo recibe una línea |
| 📁 Sistema de archivos | Los hallazgos estructurados se guardan fuera del contexto y se leen al final |

### Cómo se mide: `ContextMeter`

[`harness/metrics.py`](../harness/metrics.py) es un *callback* de LangChain que registra los `input_tokens` de **cada llamada al modelo**. Como cada llamada reenvía la conversación entera, ese número es **el tamaño de la ventana de contexto en ese paso**. Además atribuye cada llamada a su agente con el metadato `lc_agent_name`, que Deep Agents pone en las llamadas de los subagentes. Así se puede medir por separado el contexto del orquestador y el de los analistas.

---

## 4. Resultados medidos

Ejecuciones reales con `gpt-5.6-sol`.

### Con 16 informes

| Capa | Puntuación | Llamadas | Contexto máximo del agente que responde | Contexto máximo en cualquier agente | Tokens de entrada totales | Segundos |
|---|---:|---:|---:|---:|---:|---:|
| 1️⃣ Framework: una llamada | 100 | 1 | 27,706 | 27,706 | 27,706 | 6 |
| 2️⃣ Runtime: bucle ReAct | 100 | 17 | 28,205 | 28,205 | 242,194 | 35 |
| 3️⃣ Harness: deep agent | 100 | 35 | **5,685** | 9,195 | 196,304 | 84 |

### Con 4 informes

| Capa | Puntuación | Llamadas | Contexto máximo del agente que responde | Tokens de entrada totales | Segundos |
|---|---:|---:|---:|---:|---:|
| 1️⃣ Framework: una llamada | 100 | 1 | 7,076 | 7,076 | 3 |
| 2️⃣ Runtime: bucle ReAct | 100 | 5 | 7,259 | 18,860 | 8 |
| 3️⃣ Harness: deep agent | 100 | 14 | 5,126 | 71,526 | 35 |

### La forma de diente de sierra

El gráfico que imprime `10` para el deep agent con 16 informes muestra el efecto del aislamiento de contexto:

```text
  llamada  1 orchestrator   ███████████████████ 3,653
  llamada  3 report-analyst ██████████ 1,964          ← un analista nuevo empieza pequeño
  llamada  4 report-analyst ████████████████████ 3,736
  llamada  5 report-analyst █████████████████████████████ 5,531
  llamada  6 report-analyst ██████████████████████████████████████ 7,275
  llamada  7 report-analyst ███████████████████████████████████████████████ 9,013
  llamada  9 orchestrator   █████████████████████ 3,975   ← el orquestador apenas crece
  llamada 10 report-analyst ██████████ 1,964          ← el siguiente analista vuelve a empezar
  …
  llamada 35 orchestrator   ██████████████████████████████ 5,685
```

Frente a la rampa continua del bucle ReAct, que crece de 272 a 28,379 tokens sin bajar nunca.

---

## 5. Cómo leer los resultados (sin hacer trampas)

El experimento **no** demuestra que "el deep agent siempre gana". Demuestra algo más útil: **la capa determina cómo escala el trabajo**.

| Observación | Qué significa |
|---|---|
| 🎯 **Las tres capas aciertan al 100 %** a estos tamaños | Con un modelo fuerte y ~28k tokens la calidad todavía aguanta. Lo que se rompe primero es el coste, la latencia y el límite de contexto. |
| 📉 **El contexto del orquestador es unas 5 veces menor** (5,685 frente a 28,205) | Los analistas absorben el texto bruto en contextos que se descartan. Con 160 informes, el bucle ReAct no cabría en ninguna ventana de contexto; el orquestador seguiría pequeño. |
| 💸 **El bucle ReAct es cuadrático** (4× trabajo → 12,9× tokens) | Cada paso reenvía todo el historial. El harness también reenvía, pero historiales cortos. |
| 🐢 **El harness es más lento** (84 s frente a 35 s) y hace más llamadas (35 frente a 17) | La coordinación tiene un coste: delegar, escribir y leer archivos, verificar. |
| ⚠️ **Con 4 informes el harness cuesta 3,8 veces más** (71,526 frente a 18,860) | **No hay que sobredimensionar.** Para tareas cortas, un bucle simple es mejor. |
| 🃏 **La llamada única es la más barata**, pero tiene truco | Solo funciona porque **nosotros** recogimos los 16 informes por adelantado y cabían en un prompt. En una tarea real, donde el siguiente paso se descubre en el anterior o el material no cabe, no es posible. |

> 💡 **La conclusión correcta:** la elección de capa es una decisión de ingeniería con compromisos medibles (coste, latencia, contexto, complejidad), no una cuestión de moda. Y en las tres filas **el modelo es el mismo**.

---

## 6. El proyecto entero como ejercicio de *harness engineering*

El experimento `10` mide la idea; el paquete [`harness/`](../harness/) **la practica**. Todo lo que este proyecto añade sobre `create_deep_agent` es capa de aplicación, y ninguna de estas mejoras requirió cambiar de modelo:

| Problema | Solución en la capa de aplicación | Dónde | Evidencia |
|---|---|---|---|
| El agente podría leer o escribir fuera de su zona | `WorkspaceBackend`: un directorio real, a prueba de `..`, `~` y enlaces simbólicos | [harness/workspace.py](../harness/workspace.py) | 12 comprobaciones de `07` |
| El prompt no es un control de seguridad | `ToolPolicyMiddleware`: autoriza cada llamada, **con sus argumentos**, antes de ejecutarla | [harness/guardrails.py](../harness/guardrails.py) | Un modelo programado que siempre ataca es bloqueado |
| Inyección indirecta a través de webs, archivos y subagentes | `UntrustedContentMiddleware`: etiquetas de origen y confianza que sobreviven a la delegación | [harness/guardrails.py](../harness/guardrails.py) | `07 --live` con un ticket envenenado |
| Mínimo privilegio | Herramientas y rutas por agente; sin `execute`, `delete` ni subagente genérico | [harness/agent.py](../harness/agent.py) | `07` |
| Tareas que duran horas y necesitan a una persona | `ask_user`, aprobación con `interrupt_on`, checkpoints en SQLite, `resume()` | [harness/hitl.py](../harness/hitl.py), [harness/agent.py](../harness/agent.py) | `09`: pausa, reanudación en otro proceso, rechazo y aprobación |
| Saber qué hizo el agente | `LocalTracer` (árbol con subagentes) y `AuditLog` | [harness/tracing.py](../harness/tracing.py), [harness/guardrails.py](../harness/guardrails.py) | `traces/*.jsonl` |
| Prompts que generalizan | Identidad, alcance, marco de razonamiento y reglas de confianza | [harness/prompts.py](../harness/prompts.py) | `06`, `09` |
| Cambiar de modelo sin tocar nada más | El modelo se nombra en **una sola línea** | [models.py:15](../models.py#L15) | Todos los scripts lo importan |

La interfaz del harness, para quien lo usa, es de una línea:

```python
from harness.agent import DeepAgentHarness
from models import model

result = DeepAgentHarness(model=model).run("¿Qué son los LangChain Deep Agents y qué riesgos tienen?")
```

Por debajo se planifica, se delega, se investiga en la web con contenido etiquetado, se escriben archivos en un sandbox, se verifica, se redactan secretos y se registra cada decisión. **Eso es lo que significa que un harness "ya ha hecho el trabajo de montaje".**

---

## 7. La capa de aplicación se mueve rápido: lo que nos pasó

Que la capa de aplicación evolucione deprisa no es teoría: lo vivimos al actualizar las dependencias a sus últimas versiones (`deepagents` 0.6.8 → 0.7.49):

| Cambio en la capa | Efecto | Cómo se resolvió |
|---|---|---|
| La planificación (`write_todos`) **dejó de incluirse por defecto** | `06` se ejecutaba bien… pero sin planificar | Activarla explícitamente con `TodoListMiddleware()` |
| Apareció una herramienta nueva, **`delete`** | Más superficie de ataque sin pedirla | Excluirla en el perfil del harness |
| Apareció un **subagente `general-purpose` automático** que hereda todas las herramientas | Rompía el mínimo privilegio | Desactivarlo en el perfil del harness |
| El modelo exige la **Responses API** para usar herramientas con razonamiento | `.content` pasó a ser una lista de bloques | Leer las respuestas con `.text` |

> ⚠️ **Lección:** el harness es una **dependencia versionada con comportamiento**, no una librería inerte. Hay que fijar versiones (`uv.lock`), leer los changelogs y tener pruebas que detecten cambios de comportamiento. Las comprobaciones sin conexión de `07` cumplen ese papel para los controles de seguridad.

---

## 8. Decisiones de diseño y alternativas descartadas

| Decisión | Por qué | Alternativa descartada |
|---|---|---|
| **Una tarea con respuesta correcta conocida** | Puntuar objetivamente, sin "me parece mejor" | Pedir a un LLM que juzgue los informes: subjetivo y caro |
| **Informes encadenados** (cada uno indica el siguiente) | Obliga a trabajo secuencial, como la investigación real | La primera versión tenía `list_reports()`: el modelo pidió los 16 informes **en paralelo** en un paso y la acumulación de contexto no se veía |
| **Trampas en los datos** (severidad rebajada, causa sospechosa ≠ confirmada) | Exigir lectura atenta, no solo ojear las primeras líneas | Datos "limpios": cualquier enfoque acertaría trivialmente |
| **Medir `input_tokens` por llamada** | Es exactamente el tamaño de la ventana de contexto en cada paso | Contar solo el total: oculta dónde crece el contexto |
| **Atribuir por agente** (`lc_agent_name`) | Separar el contexto del orquestador del de los analistas | Una métrica global: ocultaría el diente de sierra |
| **El orquestador sin herramientas de lectura** | Garantiza que el texto bruto nunca entra en su contexto | Darle `read_report` "por si acaso": podría leer informes y perder el aislamiento |
| **Analista limitado a 4 informes por tramo** | Acota el contexto máximo de cada subagente (~9k) | Un solo analista para todo: reproduciría el problema del bucle ReAct |
| **Mostrar el caso en que el harness pierde** (4 informes) | Honestidad: la complejidad tiene coste | Mostrar solo el caso favorable |

---

## 9. Lecciones para producción

1. 🎯 **Antes de cambiar de modelo, revisa el harness.** Muchos problemas de calidad, coste o fiabilidad son de gestión del contexto, no de inteligencia del modelo.
2. 📏 **Mide con una tarea con respuesta conocida.** Sin una puntuación objetiva, las comparaciones entre arquitecturas son opiniones.
3. ⚖️ **Elige la capa según el horizonte de la tarea:**
   - todo cabe y se conoce por adelantado → **una llamada**;
   - pocos pasos → **bucle ReAct** (runtime);
   - muchos pasos, material grande o trabajo que dura horas → **harness** con planificación, subagentes y archivos.
4. 🧩 **Construye tu capa de aplicación encima del harness**, no dentro del prompt: seguridad, identidad, trazas y aprobación humana son código.
5. 🔄 **Trata el harness como una dependencia viva**: fija versiones, lee changelogs y prueba el comportamiento al actualizar.
6. 🔁 **Mantén el modelo intercambiable** (una sola línea): te permite aprovechar mejores modelos sin reescribir nada.

---

## 10. Cómo reproducirlo

> ⚠️ Estos comandos llaman a la API de OpenAI y necesitan crédito en la cuenta.

```bash
# Las tres capas con 16 informes (unos 2 minutos)
uv run python 10_application_layer.py

# Las tres capas con 4 informes: el caso en que el harness no compensa
uv run python 10_application_layer.py 4

# Un horizonte más largo (más tokens): el bucle ReAct crece, el orquestador no
uv run python 10_application_layer.py 24

# Con el árbol de llamadas de cada capa
LOCAL_TRACING=true uv run python 10_application_layer.py 4
```

Archivos implicados:

| Archivo | Papel |
|---|---|
| [`10_application_layer.py`](../10_application_layer.py) | El experimento y el marcador de resultados |
| [`harness/architectures.py`](../harness/architectures.py) | Las tres capas |
| [`harness/corpus.py`](../harness/corpus.py) | Cadena de informes, respuesta correcta y puntuación |
| [`harness/metrics.py`](../harness/metrics.py) | `ContextMeter`: contexto por llamada y por agente |
| [`models.py`](../models.py) | El único lugar donde se nombra el modelo |
