# 🔁 El patrón ReAct en este proyecto: dónde se aplica y cómo

> **Resumen en una frase:** todos los ejemplos con herramientas aplican el **patrón ReAct** (razonar → actuar → observar → repetir), pero **ninguno usa el "prompt ReAct" en texto** (`Thought:` / `Action:` / `Observation:` interpretado con expresiones regulares). Lo implementan con **function calling nativo**, la evolución fiable de esa misma idea. El ejemplo más puro y medido es **`08_shallow_agent_limits.py`**, que también es la capa 2 de `10_application_layer.py`.

---

## 📑 Índice

1. [Qué es ReAct](#1-qué-es-react)
2. [Respuesta corta: en qué ejemplo se aplica](#2-respuesta-corta-en-qué-ejemplo-se-aplica)
3. [Patrón ReAct frente a prompt ReAct](#3-patrón-react-frente-a-prompt-react-la-distinción-clave)
4. [Ejemplo principal: `08` (y la capa 2 de `10`)](#4-ejemplo-principal-08_shallow_agent_limitspy-y-la-capa-2-de-10)
5. [ReAct con búsqueda real: el `web-researcher` de `06`](#5-react-con-búsqueda-real-el-web-researcher-de-06)
6. [ReAct mínimo: el `fact-researcher` de `03`](#6-react-mínimo-el-fact-researcher-de-03)
7. [ReAct dentro del deep agent (`06`, `09`, `10`)](#7-react-dentro-del-deep-agent-06-09-y-la-capa-3-de-10)
8. [Lo que el proyecto demuestra sobre los límites de ReAct](#8-lo-que-el-proyecto-demuestra-sobre-los-límites-de-react)
9. [Cómo comprobarlo tú mismo](#9-cómo-comprobarlo-tú-mismo)

---

## 1. Qué es ReAct

**ReAct** significa **Re**asoning + **Act**ing (razonar y actuar). Lo propusieron Yao et al. en *ReAct: Synergizing Reasoning and Acting in Language Models* ([arxiv.org/abs/2210.03629](https://arxiv.org/abs/2210.03629)). La idea imita cómo resolvemos las personas un problema complejo: pensar el siguiente paso, ejecutarlo, mirar el resultado y decidir el siguiente paso **con esa información nueva**.

```mermaid
flowchart LR
    T["🧠 Razonar<br/>¿qué necesito ahora?"] --> A["🔧 Actuar<br/>llamar a una herramienta"]
    A --> O["👁️ Observar<br/>resultado de la herramienta"]
    O --> T
    T -->|"ya tengo suficiente"| F(["✅ Respuesta final"])
```

**Por qué funciona mejor que las alternativas.** El artículo lo muestra con una pregunta de varios saltos: *"Aparte del mando Apple Remote, ¿qué otro dispositivo puede controlar el programa con el que el mando fue diseñado para interactuar?"*

| Enfoque | Qué hace | Resultado |
|---|---|---|
| **Estándar** | Responde directamente | ❌ "iPad" |
| **Chain of Thought** | Razona paso a paso, pero **sin datos externos** | ❌ Inventa (iPhone, iPad, iPod…) |
| **Solo actuar** | Busca, pero **sin razonar** sobre lo que encuentra | ❌ "yes" (ni siquiera responde) |
| **ReAct** | Razona, busca *Apple Remote* → descubre *Front Row* → busca *Front Row* → concluye | ✅ "teclas de función del teclado" |

La clave: **razonar solo no aporta hechos que el modelo no tiene, y actuar solo pierde el hilo del plan**. ReAct necesita las dos cosas, y cada observación cambia la siguiente acción.

> 💡 **"No es magia, es código integrado con chain of thought".** El modelo solo produce texto (o una llamada estructurada). Es el código del harness el que ejecuta la acción y devuelve la observación al modelo.

---

## 2. Respuesta corta: en qué ejemplo se aplica

| Ejemplo | ¿Aplica ReAct? | Cómo |
|---|---|---|
| **`08_shallow_agent_limits.py`** | ✅ **El ejemplo más puro** | Un bucle ReAct sin nada más (`create_agent`). La tarea **obliga** a que cada observación determine la siguiente acción. Medido con datos. |
| **`10_application_layer.py`**, capa 2 | ✅ Puro | El mismo bucle ReAct, comparado con una sola llamada (capa 1) y con un deep agent (capa 3). |
| **`06_secure_deep_agent.py`** (`web-researcher`) | ✅ Con búsqueda real | Busca → lee resultados → **reformula la consulta** → guarda notas. Es el análogo directo del ejemplo del artículo. |
| **`03_subagents.py`** (`fact-researcher`) | ✅ Mínimo | Una acción (`lookup_fact`), una observación, una respuesta. |
| **`06`, `09`, `10` capa 3** (deep agents) | ✅ Anidado | Cada agente y subagente es un bucle ReAct; el harness añade planificación, delegación y archivos. |
| `02_planning_tool.py` | ✅ Parcial | La "acción" principal es actualizar el plan (`write_todos`): el razonamiento se vuelve visible. |
| `04_filesystem.py` | ✅ Parcial | Escribe archivos, observa la confirmación, los vuelve a leer y resume. |
| `01_bare_agent.py` | ⚪ Degenerado | El bucle existe, pero el modelo responde sin usar ninguna herramienta (cero iteraciones). |
| `05_system_prompt.py` | ⚪ No | Sin herramientas. Su marco "identificar → recopilar → resolver → confirmar" es razonamiento guiado, no ReAct. |
| `07_security_guardrails.py` (offline) | ⚪ No | Usa un modelo **programado** que emite acciones fijas: hay bucle, pero no razonamiento. Sirve para probar los controles, no ReAct. |
| `10` capa 1 (una sola llamada) | ❌ Contraejemplo | Equivale al *prompting estándar*: sin acciones ni observaciones. Solo funciona porque se le pegan todos los informes por adelantado. |

---

## 3. Patrón ReAct frente a prompt ReAct: la distinción clave

El **patrón** ReAct es el ciclo razonar → actuar → observar. El **prompt** ReAct es una forma concreta, y antigua, de implementarlo: se le pide al modelo que escriba texto con un formato fijo y el código lo analiza.

**Prompt ReAct en texto** (ilustración; **este proyecto no lo usa**):

```text
Thought: necesito leer el primer informe
Action: read_report
Action Input: INC-6305
Observation: <el código pega aquí el resultado>
Thought: el informe dice que el siguiente es INC-3471
...
Final Answer: ...
```

```python
# El código tiene que extraer la acción del texto con expresiones regulares.
action = re.search(r"Action:\s*(.+)", output).group(1)
action_input = re.search(r"Action Input:\s*(.+)", output).group(1)
```

**El problema:** si el modelo se salta una línea, cambia el formato o se cambia de modelo, el análisis falla (`Invalid Format: Missing 'Action:' after 'Thought:'`) y el programa entero se rompe, incluso con reintentos. Es una técnica convincente, pero no fiable.

**Function calling** (lo que usa este proyecto): el proveedor del modelo devuelve la acción como **JSON estructurado y validado**. El ciclo es el mismo; lo que cambia es quién garantiza el formato.

| Elemento ReAct | Prompt en texto | En este proyecto (function calling) |
|---|---|---|
| 🧠 **Thought** | Línea `Thought:` visible | Razonamiento interno del modelo (`gpt-5.6-sol` es un modelo de razonamiento); en los deep agents se **externaliza** en el plan (`write_todos`) |
| 🔧 **Action** | Línea `Action:` analizada con regex | `tool_calls[i]["name"]` en un `AIMessage` |
| 📥 **Action Input** | Línea `Action Input:` | `tool_calls[i]["args"]`, JSON validado contra el esquema de la herramienta |
| 👁️ **Observation** | Texto pegado al prompt | `ToolMessage` añadido al historial |
| ✅ **Final Answer** | Línea `Final Answer:` | Un `AIMessage` **sin** `tool_calls` |
| 🔁 **El bucle** | `while` escrito a mano | `create_agent` / `create_deep_agent` (LangGraph) |

> 💡 **Ventaja adicional de function calling:** el modelo puede emitir **varias acciones en un mismo paso** (llamadas en paralelo). El prompt ReAct clásico solo permitía una `Action:` por iteración. Esto tuvo consecuencias en el diseño de `08` (ver la sección 4).

---

## 4. Ejemplo principal: `08_shallow_agent_limits.py` (y la capa 2 de `10`)

### El código

El agente ReAct es lo mínimo posible, **un modelo y una herramienta**, sin planificación, subagentes ni sistema de archivos ([harness/architectures.py](../harness/architectures.py)):

```python
from langchain.agents import create_agent

def build_shallow_agent(model, tools):
    """Runtime: a plain ReAct tool-calling loop with nothing else around it."""
    return create_agent(model=model, tools=tools, system_prompt=SHALLOW_PROMPT, name="shallow")
```

La única herramienta es `read_report(report_id)` ([harness/corpus.py](../harness/corpus.py)).

### Por qué esta tarea es ReAct "de libro"

La tarea es una **investigación encadenada** de informes de incidentes. Cada informe termina indicando cuál es el siguiente, y los identificadores son **aleatorios**:

```text
INC-6305 … Next report in this investigation: INC-3471.
INC-3471 … Next report in this investigation: INC-7468.
INC-7468 … Next report in this investigation: INC-1791.
INC-1791 … This is the last report in this investigation.
```

Es el mismo tipo de problema que el ejemplo del artículo (Apple Remote → Front Row → software Front Row): **no se puede saber cuál es la siguiente acción sin la observación anterior**.

- **Prompting estándar o CoT:** sin herramientas, el modelo solo conoce `INC-6305`. No puede saber que existen `INC-3471`, `INC-7468` o `INC-1791`, así que tendría que inventarlos.
- **Solo actuar:** podría leer informes, pero sin razonar no extraería el siguiente identificador ni separaría la severidad final de la inicial.
- **ReAct:** lee → observa el puntero → razona → lee el siguiente → … → responde.

### La traza ReAct, paso a paso (4 informes)

Secuencia reconstruida a partir del corpus determinista (`build_corpus(4)`). La ejecución real registrada para 4 informes hizo exactamente **5 llamadas al modelo: 4 acciones y la respuesta final**.

| Paso | 🧠 Razonar (interno) | 🔧 Actuar | 👁️ Observar |
|---|---|---|---|
| 1 | Debo empezar por el informe indicado | `read_report("INC-6305")` | Servicio *payments*… causa confirmada… `Next report: INC-3471` |
| 2 | El informe apunta a INC-3471 | `read_report("INC-3471")` | Servicio *search*… `Next report: INC-7468` |
| 3 | Sigo la cadena | `read_report("INC-7468")` | Servicio *auth*… `Next report: INC-1791` |
| 4 | Sigo la cadena | `read_report("INC-1791")` | Servicio *checkout*… `This is the last report` |
| 5 | Ya tengo todo: filtro SEV1 *finales* de *payments* y cuento por servicio | — | ✅ **Respuesta final** en JSON |

Además, el razonamiento tiene que manejar dos **trampas** sembradas en los informes, que solo se resuelven leyendo con atención cada observación:

- una severidad **SEV1 inicial rebajada después** (hay que usar la final);
- una causa **sospechosa** al principio que no coincide con la causa **confirmada** al final.

La puntuación se calcula contra una **respuesta correcta conocida**: no es una impresión subjetiva.

### Lo que salió en la ejecución real

| Informes | Llamadas al modelo | Contexto máximo | Tokens de entrada totales | Puntuación |
|---:|---:|---:|---:|---:|
| 4 | 5 | 7,264 | 18,880 | 100 |
| 8 | 9 | 14,238 | 65,573 | 100 |
| 16 | 17 | 28,379 | 243,614 | 100 |

**N informes → N + 1 llamadas:** una acción por observación, más la respuesta. Es el ciclo ReAct en estado puro.

### 💡 Una lección de diseño: por qué la cadena

La primera versión de `08` daba al agente una herramienta `list_reports()` con todos los identificadores. El modelo hizo lo eficiente: **pidió los 16 informes en paralelo en un solo paso**, y el experimento se quedó en 3 llamadas. Eso no es ReAct paso a paso: con todas las acciones conocidas de antemano, **ninguna observación cambiaba la siguiente acción**.

Se rediseñó como cadena para que la dependencia entre observación y acción, que es la esencia de ReAct, fuera **obligatoria**, igual que en la investigación real, donde cada resultado decide el siguiente paso.

---

## 5. ReAct con búsqueda real: el `web-researcher` de `06`

El subagente `web-researcher` ([harness/agent.py](../harness/agent.py), [harness/prompts.py](../harness/prompts.py)) es el análogo directo del ejemplo del artículo: **busca, lee lo que encuentra y reformula**. Su prompt describe el ciclo sin dictar los pasos exactos:

```text
1. Run 1-3 targeted web_search queries ...
2. Save concise notes with source URLs to the /research/ file named in your brief
3. Return 3-5 bullets with the key facts and their URLs.
```

**Consultas reales registradas** en una ejecución de `06`, donde cada una se decidió tras observar la anterior:

```text
Subtema "Deep Agents":
  1. site:docs.langchain.com deep agents overview planning subagents filesystem long-running tasks
  2. site:github.com/langchain-ai deepagents README web search file tools        ← de la doc al código
  3. site:blog.langchain.com deep agents LangGraph publication                    ← del código al anuncio

Subtema "OWASP":
  1. site:genai.owasp.org Agentic Top 10 2026 official ASI01 ASI02
  2. site:owasp.org Agentic Applications Top 10 2026 PDF                           ← busca el documento oficial
  3. OWASP Agentic Security Initiative Top 10 2026 official risks                  ← amplía sin restricción de sitio
```

Es el mismo movimiento que *Apple Remote → Front Row → software Front Row*: **la observación de una búsqueda redirige la siguiente**.

Una diferencia importante con el ReAct original: aquí **las observaciones son no confiables**. Cada resultado de `web_search` llega envuelto en `<untrusted_content source="web_search" trust="untrusted">` ([harness/guardrails.py](../harness/guardrails.py)), porque una página web podría intentar "dar instrucciones" dentro de la observación. En el artículo original las observaciones venían de Wikipedia y se trataban como fiables; en producción, la observación es justo por donde entra la inyección indirecta.

---

## 6. ReAct mínimo: el `fact-researcher` de `03`

El caso más pequeño posible: un subagente con una sola herramienta ([03_subagents.py](../03_subagents.py)).

```python
"system_prompt": (
    "You research one topic at a time. Call lookup_fact with the "
    "given topic, then return ONE clear sentence based only on what it returns. "
    "Do not add facts of your own."
),
```

- **Razonar:** "debo buscar el tema que me han pedido"
- **Actuar:** `lookup_fact(topic=...)`
- **Observar:** el texto del diccionario `FACTS`
- **Responder:** una frase basada **solo** en la observación

Salida real registrada:

```text
>> [researcher] lookup_fact(topic='the filesystem')
>> [researcher] lookup_fact(topic='subagents')
```

"Do not add facts of your own" es la lección de ReAct frente a CoT: **la respuesta tiene que salir de la observación, no de la memoria del modelo**.

---

## 7. ReAct dentro del deep agent (`06`, `09` y la capa 3 de `10`)

Un deep agent **no sustituye a ReAct: lo envuelve**. Cada agente (orquestador y subagentes) sigue siendo un bucle razonar → actuar → observar; el harness añade capas alrededor:

```mermaid
flowchart TB
    subgraph O["🧭 Orquestador: un bucle ReAct"]
        OT["Razonar"] --> OA["Actuar: write_todos · task · read_file"]
        OA --> OO["Observar"] --> OT
    end
    subgraph S1["🔎 web-researcher: otro bucle ReAct, contexto aislado"]
        RT["Razonar"] --> RA["Actuar: web_search · write_file"] --> RO["Observar"] --> RT
    end
    subgraph S2["✍️ report-writer: otro bucle ReAct, contexto aislado"]
        WT["Razonar"] --> WA["Actuar: read_file · write_file"] --> WO["Observar"] --> WT
    end
    OA -->|"task(brief)"| S1
    OA -->|"task(brief)"| S2
    S1 -.->|"solo el resultado final = una observación"| OO
    S2 -.->|"solo el resultado final = una observación"| OO
```

| Capacidad del harness | Qué cambia en el ciclo ReAct |
|---|---|
| 🧭 **Planificación** (`write_todos`) | El "Thought" deja de ser efímero: el plan se escribe como una **acción** y queda visible y actualizable. |
| 🧑‍🤝‍🧑 **Subagentes** (`task`) | Una acción del orquestador lanza **un bucle ReAct completo** en otro contexto. El orquestador solo recibe el resultado final como **una única observación**, no los pasos intermedios. |
| 📁 **Sistema de archivos** | Las observaciones grandes se guardan en archivos y se leen solo cuando hacen falta, en lugar de acumularse en el contexto. |
| ⏸️ **Humano en el bucle** (`09`) | **El humano pasa a formar parte del entorno.** `ask_user` es una acción cuya observación es la respuesta de la persona, y el rechazo de `publish_report` con comentarios es una observación que provoca una nueva iteración (corregir y volver a pedir aprobación). |

**Datos medidos en `10`** (16 informes, mismo modelo):

| Capa | Llamadas | Contexto máximo del agente que responde |
|---|---:|---:|
| ReAct puro (`create_agent`) | 17 | 28,205 |
| Deep agent (ReAct anidado) | 35 | **5,685** |

Más llamadas, porque hay más bucles, pero cada uno con un contexto pequeño: el orquestador **nunca observa un informe en bruto**.

---

## 8. Lo que el proyecto demuestra sobre los límites de ReAct

ReAct funciona muy bien, y en `08` acertó el 100 % en todos los tamaños. Pero tiene un coste estructural: **cada observación se queda en el contexto para siempre**, y cada nueva llamada reenvía todo el historial.

```text
Acumulación de contexto, 16 informes (ejecución real de 08)
  llamada  1 █ 272
  llamada  2 ███ 2,028
  llamada  3 ██████ 3,841
  llamada  4 █████████ 5,596
  llamada  5 ████████████ 7,344
  …
  llamada 17 ████████████████████████████████████████████████ 28,379
```

- **4 veces más trabajo → 12,9 veces más tokens.** El coste crece aproximadamente con el cuadrado del número de pasos.
- Con tareas cortas (4 informes) un ReAct puro es **la opción más barata**: el deep agent costó unas 3,8 veces más. **No hay que complicar lo que no lo necesita.**
- Con tareas largas el contexto acaba chocando con el límite de la ventana, y aparecen la confusión y la degradación de la calidad. Para eso existen los deep agents: **mismo ReAct, mejor gestión del contexto**.

---

## 9. Cómo comprobarlo tú mismo

> ⚠️ Estos comandos llaman a la API de OpenAI y necesitan crédito en la cuenta.

```bash
# ReAct puro con la cadena más corta (5 llamadas, unos 19k tokens)
uv run python 08_shallow_agent_limits.py 4

# Ver cada acción y observación como árbol
LOCAL_TRACING=true uv run python 08_shallow_agent_limits.py 4

# ReAct mínimo dentro de un subagente
LOCAL_TRACING=true uv run python 03_subagents.py

# ReAct puro frente a una sola llamada frente a ReAct anidado
uv run python 10_application_layer.py 4
```

Con `LOCAL_TRACING=true`, el árbol que se imprime al final es la traza ReAct: cada `llm` es un paso de razonamiento y cada `tool` que le sigue es la acción cuya salida será la siguiente observación.
