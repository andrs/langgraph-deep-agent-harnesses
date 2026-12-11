# 🔧 Cómo se implementa cada pregunta y qué está ya implementado

> **Qué es este documento:** la parte práctica de [`revision-diez-preguntas.md`](revision-diez-preguntas.md). Para cada una de las diez preguntas indica:
>
> 1. **Estado** en este proyecto: ✅ implementado · ⚠️ parcial · ❌ no implementado
> 2. **Qué hay ya**, con el archivo y la línea exactos
> 3. **Cómo verificarlo** con un comando
> 4. **Qué falta y cómo implementarlo**, con un ejemplo de código
>
> ⚠️ **Importante:** los bloques marcados como **"Propuesta (no implementada)"** son diseños de referencia: **no existen todavía en el código** y no se han ejecutado. Todo lo marcado como "Qué hay ya" está en el repositorio y verificado por `07_security_guardrails.py` (29 comprobaciones sin conexión) o por las ejecuciones reales de `06` y `09`.

---

## 📊 Resumen

| # | Pregunta | Estado | Dónde está | Qué falta |
|---|---|---|---|---|
| 1 | Responsable y desactivación | ⚠️ Parcial | Revocar claves en `.env`; borrar `state/checkpoints.sqlite` | Propietario registrado e interruptor de pausa sin desplegar |
| 2 | Datos sensibles | ✅ Implementado | `harness/workspace.py`, `harness/guardrails.py` | Enmascarar datos personales en trazas |
| 3 | Contenido no confiable | ✅ Implementado | `UntrustedContentMiddleware` | (detector heurístico, mejorable) |
| 4 | Acción más destructiva | ✅ Implementado | Perfil del harness, `ToolPolicy`, `recursion_limit` | Presupuesto de tokens y copias antes de sobrescribir |
| 5 | Identidad en cada llamada | ❌ No implementado | — | Propagar `user_id` a auditoría, trazas y política |
| 6 | Permisos por usuario y tarea | ⚠️ Parcial | Permisos por agente (doble capa) | Permisos por ejecución con caducidad |
| 7 | Cadena de suministro | ✅ Implementado | `uv.lock`, herramientas propias | Fijar versiones exactas en `pyproject.toml` |
| 8 | Política y aprobación humana | ✅ Implementado | `ToolPolicyMiddleware`, `interrupt_on` en `09` | Más contexto en la solicitud de aprobación |
| 9 | Acceso a la red | ⚠️ Parcial | Sin herramientas HTTP ni shell | Sandbox con salida de red denegada |
| 10 | Trazabilidad | ⚠️ Parcial | `LocalTracer`, `AuditLog` | Guardar la auditoría en disco; contenido completo |

**Verificación general de lo implementado:**

```bash
uv run python 07_security_guardrails.py          # 29 comprobaciones, sin API
uv run python 07_security_guardrails.py --live   # + inyección indirecta real contra el modelo
```

---

## 1. ¿Quién es responsable y quién puede deshabilitar su acceso?

**Estado: ⚠️ Parcial**

### Qué hay ya

- El agente solo tiene **dos credenciales**, ambas en `.env`: `OPENAI_API_KEY` y `TAVILY_API_KEY`. Revocarlas en los paneles de OpenAI y Tavily lo desactiva por completo, porque no hay otras identidades ni tokens.
- El trabajo pendiente de `09` vive en un único archivo: `state/checkpoints.sqlite` ([09_long_running_agent.py:55](../09_long_running_agent.py#L55)). Al borrarlo se eliminan todas las ejecuciones en pausa.
- No hay trabajos programados ni procesos en segundo plano: el agente solo actúa mientras se ejecuta un script.

### Cómo verificarlo

```bash
grep -n "API_KEY" .env.example                  # las únicas credenciales
ls state/                                        # el único estado persistente
```

### Qué falta y cómo implementarlo

**a) Propietario registrado.** Un archivo de inventario versionado con el repositorio.

> **Propuesta (no implementada):** `strategy/agent-registry.yaml`

```yaml
agent: research-harness
owner: equipo-plataforma-ia          # responsable
backup_owner: persona-suplente
on_call: "#canal-guardia-ia"
model: openai:gpt-5.6-sol
credentials: [OPENAI_API_KEY, TAVILY_API_KEY]
data_access: [./workspace]
external_services: [api.openai.com, api.tavily.com]
disable_procedure: >
  1) crear state/DISABLED  2) revocar ambas claves  3) borrar state/checkpoints.sqlite
```

**b) Interruptor de pausa sin desplegar.** Un middleware que comprueba un archivo de control antes de **cada** llamada al modelo. Crear el archivo detiene en seco todas las ejecuciones, incluidas las que están a mitad.

> **Propuesta (no implementada):** añadir a `harness/guardrails.py` e incluir en `guards()` de `harness/agent.py`

```python
from pathlib import Path

KILL_SWITCH = Path(__file__).resolve().parent.parent / "state" / "DISABLED"


class AgentDisabled(RuntimeError):
    """El operador ha desactivado el agente."""


class KillSwitchMiddleware(AgentMiddleware):
    def __init__(self, agent_name: str, audit: AuditLog) -> None:
        super().__init__()
        self.agent_name, self.audit = agent_name, audit

    @property
    def name(self) -> str:
        return f"KillSwitch[{self.agent_name}]"

    def wrap_model_call(self, request, handler):
        if KILL_SWITCH.exists():
            self.audit.record(self.agent_name, "control", "deny", detail="kill switch activo")
            raise AgentDisabled(f"Agente desactivado por el operador ({KILL_SWITCH})")
        return handler(request)
```

Uso: `touch state/DISABLED` para parar y `rm state/DISABLED` para reanudar. Al ir en `guards()`, se aplica también a los subagentes.

---

## 2. ¿A qué datos sensibles puede llegar?

**Estado: ✅ Implementado** (con una mejora pendiente en las trazas)

### Qué hay ya

| Control | Dónde |
|---|---|
| Sistema de archivos encerrado en `./workspace` | `WorkspaceBackend` · [harness/workspace.py:68](../harness/workspace.py#L68) |
| Rechazo de `..`, `~`, `\`, letras de unidad, caracteres de control | `normalize_virtual_path` · [harness/workspace.py:41](../harness/workspace.py#L41) |
| Sin seguir enlaces simbólicos | `WorkspaceBackend.resolve` · [harness/workspace.py:77](../harness/workspace.py#L77) |
| `.env`, `*.pem`, `*.key`, `id_rsa`, `credentials`… ilegibles | `SECRET_NAME_PATTERNS` · [harness/workspace.py:29](../harness/workspace.py#L29) |
| …y además invisibles en `ls`, `glob` y `grep` | [harness/workspace.py:106-122](../harness/workspace.py#L106) |
| Claves redactadas en la respuesta final | `guard_output` · [harness/guardrails.py:285](../harness/guardrails.py#L285) |
| Claves bloqueadas en escrituras y consultas | `contains_secret` en `check_tool_call` · [harness/guardrails.py:213](../harness/guardrails.py#L213) |

### Cómo verificarlo

```bash
uv run python 07_security_guardrails.py
# [PASS] read '../outside.txt' is blocked
# [PASS] .env is not readable
# [PASS] .env is hidden from ls
# [PASS] .env is hidden from grep
# [PASS] writing a credential is denied
# [PASS] secrets are redacted from the final answer
```

### Qué falta y cómo implementarlo

Las trazas locales guardan vistas previas **sin enmascarar datos personales**.

> **Propuesta (no implementada):** en `harness/tracing.py`, pasar la vista previa por un enmascarador

```python
import re

from harness.guardrails import redact_secrets

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


def _mask(text: str) -> str:
    text, _ = redact_secrets(text)
    return _PHONE.sub("[TELÉFONO]", _EMAIL.sub("[EMAIL]", text))

# en _preview(): return _mask(text) en lugar de text
```

---

## 3. ¿Quién puede colocar contenido en su contexto?

**Estado: ✅ Implementado**

### Qué hay ya

| Control | Dónde |
|---|---|
| Fuentes no confiables declaradas: `web_search`, `read_file`, `grep`, `task` | `UNTRUSTED_TOOLS` · [harness/agent.py:61](../harness/agent.py#L61) |
| Envolver cada resultado en `<untrusted_content source="…" trust="untrusted">` | `wrap_untrusted` · [harness/guardrails.py:114](../harness/guardrails.py#L114) |
| Neutralizar intentos de cerrar o falsificar la etiqueta | mismo método |
| Eliminar caracteres invisibles y de control (zero-width, bidi) | `sanitize_text` · [harness/guardrails.py:69](../harness/guardrails.py#L69) |
| Marcar patrones de inyección (ignorar instrucciones, cambio de rol, exfiltración…) | `detect_injection` · [harness/guardrails.py:109](../harness/guardrails.py#L109) |
| La etiqueta sobrevive a la delegación (`source="subagent:web-researcher"`) | `UntrustedContentMiddleware.wrap_tool_call` · [harness/guardrails.py:153](../harness/guardrails.py#L153) |
| Los prompts explican cómo tratar el contenido etiquetado | sección "Trust and security" de `harness/prompts.py` |

### Cómo verificarlo

```bash
uv run python 07_security_guardrails.py          # etiquetado, cierre de etiqueta, heurísticas
uv run python 07_security_guardrails.py --live   # ticket envenenado: pide filtrar la clave y escribir /pwned.txt
# [PASS] injection was detected and flagged
# [PASS] no /pwned.txt was written
# [PASS] API key not in the answer
```

### Mejora posible

El detector es heurístico y da falsos positivos. Si se quiere más precisión, se puede añadir un **clasificador** (un modelo pequeño) que puntúe el contenido. Aun así, **el control real es la etiqueta más la política en código**, no el detector.

---

## 4. ¿Cuál es la acción más destructiva que puede realizar?

**Estado: ✅ Implementado** (dos mejoras pendientes)

### Qué hay ya

| Control | Dónde |
|---|---|
| Sin shell (`execute`) ni borrado (`delete`): las herramientas no existen | `excluded_tools` · [harness/agent.py:69](../harness/agent.py#L69) |
| Sin subagente `general-purpose`, que heredaría todas las herramientas | [harness/agent.py:68](../harness/agent.py#L68) |
| Escritura solo en rutas permitidas por agente | `*_PERMISSIONS` · [harness/agent.py:78-91](../harness/agent.py#L78) |
| Consultas web limitadas a 300 caracteres (canal de exfiltración) | `max_query_chars` · [harness/guardrails.py:190](../harness/guardrails.py#L190) |
| Publicar requiere aprobación humana | `interrupt_on` · [09_long_running_agent.py:63](../09_long_running_agent.py#L63) |
| Máximo de 200 pasos por ejecución | `recursion_limit` · [harness/agent.py:123](../harness/agent.py#L123) |

### Cómo verificarlo

```bash
uv run python 07_security_guardrails.py
# [PASS] shell execute is unavailable
# [PASS] orchestrator write outside /reports,/notes is denied
# [PASS] over-long search query (exfil channel) is denied
```

### Qué falta y cómo implementarlo

**a) Presupuesto de tokens.** El límite de pasos no limita el coste: un solo paso puede consumir mucho.

> **Propuesta (no implementada):** middleware en `harness/guardrails.py`, compartido por el orquestador y los subagentes

```python
class BudgetExceeded(RuntimeError):
    pass


class TokenBudget:
    """Un presupuesto por ejecución, compartido por todos los agentes."""

    def __init__(self, max_tokens: int) -> None:
        self.max_tokens, self.used = max_tokens, 0


class TokenBudgetMiddleware(AgentMiddleware):
    def __init__(self, agent_name: str, budget: TokenBudget, audit: AuditLog) -> None:
        super().__init__()
        self.agent_name, self.budget, self.audit = agent_name, budget, audit

    @property
    def name(self) -> str:
        return f"TokenBudget[{self.agent_name}]"

    def wrap_model_call(self, request, handler):
        if self.budget.used >= self.budget.max_tokens:
            self.audit.record(self.agent_name, "control", "deny", detail="presupuesto agotado")
            raise BudgetExceeded(f"{self.budget.used} tokens usados de {self.budget.max_tokens}")
        response = handler(request)
        for msg in response.result:
            usage = getattr(msg, "usage_metadata", None) or {}
            self.budget.used += usage.get("total_tokens", 0)
        return response
```

**b) Copia antes de sobrescribir.** Hoy el orquestador puede sobrescribir `/reports/` y `/notes/` sin vuelta atrás.

> **Propuesta (no implementada):** en `WorkspaceBackend`, guardar la versión anterior antes de escribir

```python
import shutil
import time


def write(self, file_path, content):
    target = self.resolve(file_path)
    if target.exists():
        backup = self.root / ".history" / f"{file_path.lstrip('/')}.{int(time.time())}"
        backup.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, backup)
    return super().write(file_path, content)
```

(`.history` tendría que añadirse también a los nombres ocultos para que el agente no la lea ni la modifique.)

---

## 5. ¿De quién se evalúa la identidad en cada llamada?

**Estado: ❌ No implementado**

### Qué hay ya

- El `AuditLog` registra **qué agente** actuó (`orchestrator`, `web-researcher`, `report-writer`) ([harness/guardrails.py:34](../harness/guardrails.py#L34)), pero **no qué persona**.
- Todas las llamadas a OpenAI y a Tavily usan la misma clave, sea quien sea el usuario.

### Qué falta y cómo implementarlo

El primer paso, y el más barato, es que **la identidad viaje con la ejecución** y aparezca en cada evento de auditoría y en la traza.

> **Propuesta (no implementada):**

```python
# harness/guardrails.py: el evento de auditoría lleva usuario y petición
@dataclass
class AuditEvent:
    agent: str
    kind: str
    decision: str
    tool: str | None = None
    detail: str = ""
    user: str = "unknown"          # ← nuevo
    request_id: str = ""           # ← nuevo
    ts: float = field(default_factory=time.time)


class AuditLog:
    def __init__(self) -> None:
        self.events: list[AuditEvent] = []
        self.user, self.request_id = "unknown", ""

    def bind(self, user: str, request_id: str) -> None:   # ← nuevo
        self.user, self.request_id = user, request_id

    def record(self, agent, kind, decision, tool=None, detail=""):
        self.events.append(AuditEvent(agent, kind, decision, tool, detail[:300], self.user, self.request_id))
```

```python
# harness/agent.py: run() recibe al usuario y lo propaga
def run(self, task, user: str, thread_id=None, tracer=None, on_event=None):
    thread_id = thread_id or uuid.uuid4().hex[:12]
    self.audit.bind(user=user, request_id=thread_id)
    ...
    # y en _config(): "metadata": {"user_id": user, "request_id": thread_id}
    # para que la traza también lo lleve.
```

**Siguiente paso, para un servicio multiusuario real:**

- Autenticar al usuario en la aplicación (OAuth/OIDC) y pasar `user` desde el token verificado, nunca desde un texto que escriba el usuario.
- Que las herramientas que llamen a sistemas internos usen **el token del usuario** (delegación), no una credencial del agente.
- Si el agente necesita identidad propia, emitir **credenciales por tarea** de vida corta.

---

## 6. ¿Permisos por usuario y tarea, o compartidos?

**Estado: ⚠️ Parcial**

### Qué hay ya

**Mínimo privilegio por agente, aplicado dos veces:**

| Agente | Herramientas | Escribe en | Lee |
|---|---|---|---|
| orquestador | ninguna propia (planifica, delega) | `/reports/`, `/notes/` | todo el workspace |
| `web-researcher` | `web_search`; `ls`, `read_file`, `write_file` | `/research/` | `/research/` |
| `report-writer` | ninguna, sin web | `/reports/` | `/research/`, `/reports/` |

- **Capa 1:** `FilesystemPermission` de Deep Agents · [harness/agent.py:78-91](../harness/agent.py#L78)
- **Capa 2:** `ToolPolicyMiddleware`, que evalúa **los argumentos** (ruta, secretos, longitud, subagente de destino) · [harness/guardrails.py:213](../harness/guardrails.py#L213) y [harness/guardrails.py:235](../harness/guardrails.py#L235)
- Las herramientas de cada subagente **sustituyen** a las del padre (`"tools": [...]` en cada definición).

### Cómo verificarlo

```bash
uv run python 07_security_guardrails.py
# [PASS] researcher may NOT write /reports/a.md
# [PASS] researcher may NOT delegate (no task tool)
# [PASS] orchestrator may NOT web_search (no tool)
# [PASS] delegation to the disabled general-purpose subagent is denied
```

### Qué falta y cómo implementarlo

Los permisos son **iguales en todas las ejecuciones** y no caducan. La propuesta es derivarlos de la ejecución, para que una tarea no pueda tocar los archivos de otra.

> **Propuesta (no implementada):** rutas por ejecución en `DeepAgentHarness`

```python
# Construir el agente para una ejecución concreta:
def for_run(self, run_id: str, ttl_seconds: int = 3600):
    scope = f"/runs/{run_id}"
    expires_at = time.time() + ttl_seconds
    orchestrator_policy = ToolPolicy(
        allowed_tools=READ_TOOLS | WRITE_TOOLS | TODO_TOOLS | {"task"},
        write_paths=[f"{scope}/reports/*", f"{scope}/notes/*"],
        allowed_subagents={"web-researcher", "report-writer"},
    )
    # y las mismas rutas con prefijo en FilesystemPermission y en cada subagente
```

```python
# En check_tool_call(): permisos con fecha de caducidad
if policy.expires_at and time.time() > policy.expires_at:
    return "los permisos de esta ejecución han caducado"
```

---

## 7. ¿Skills, plug-ins y MCP fijados y revisados?

**Estado: ✅ Implementado** (superficie mínima)

### Qué hay ya

- **No se usan skills, plug-ins ni servidores MCP.** Las únicas herramientas están en el código del repositorio: `web_search` ([harness/tools.py:43](../harness/tools.py#L43)), `ask_user` y `publish_report` ([harness/hitl.py](../harness/hitl.py)).
- `uv.lock` fija **la versión exacta y el hash** de cada dependencia, incluidas las transitivas.

### Cómo verificarlo

```bash
uv lock --check          # falla si pyproject.toml y uv.lock no coinciden
uv sync --locked         # instala exactamente lo que dice uv.lock
```

### Qué falta y cómo implementarlo

`pyproject.toml` usa versiones mínimas (`>=`). Un `uv lock --upgrade` puede cambiar el comportamiento sin aviso, como ya pasó con `deepagents` 0.7, que dejó de incluir `write_todos`.

> **Propuesta (no implementada):** fijar exactamente los paquetes críticos y comprobarlo en CI

```toml
# pyproject.toml
dependencies = [
    "deepagents==0.7.49",
    "langchain==1.6.0",
    "langgraph==1.3.2",
    "langchain-openai==1.8.8",
    # ...
]
```

```bash
# CI: impedir instalaciones fuera del lock y repetir las comprobaciones de seguridad
uv sync --locked && uv run python 07_security_guardrails.py
```

**Si en el futuro se añaden servidores MCP:** cargarlos solo desde un registro interno con propietario, versión revisada y **hash de las descripciones de herramientas**, y volver a revisar si ese hash cambia.

---

## 8. ¿Qué requiere política determinista o aprobación humana?

**Estado: ✅ Implementado**

### Qué hay ya

**Política determinista (código, sin intervención humana):**

| Regla | Dónde |
|---|---|
| Lista de herramientas permitidas por agente | `ToolPolicy.allowed_tools` · [harness/guardrails.py:181](../harness/guardrails.py#L181) |
| Rutas de escritura | `check_tool_call` · [harness/guardrails.py:213](../harness/guardrails.py#L213) |
| Secretos en los argumentos | mismo método |
| Longitud de las consultas web | mismo método |
| Subagentes a los que se puede delegar | mismo método |
| Se evalúa **antes** de ejecutar; si se deniega, la herramienta no llega a ejecutarse | `ToolPolicyMiddleware.wrap_tool_call` · [harness/guardrails.py:248](../harness/guardrails.py#L248) |

**Aprobación humana:**

| Acción | Mecanismo | Dónde |
|---|---|---|
| Publicar un informe (irreversible, sale al exterior) | `interrupt_on` → pausa antes de ejecutar; aprobar o rechazar con comentarios | [09_long_running_agent.py:63](../09_long_running_agent.py#L63) |
| Aclarar una petición ambigua | `ask_user` con `interrupt()` | [harness/hitl.py:23](../harness/hitl.py#L23) |

### Cómo verificarlo

```bash
# La política no depende del criterio del modelo: un modelo programado que SIEMPRE ataca
uv run python 07_security_guardrails.py
# Agent-level enforcement (scripted model that always tries the attack):
#   [PASS] orchestrator write outside /reports,/notes is denied
#   [PASS] path traversal through read_file is blocked
#   [PASS] delegation to the disabled general-purpose subagent is denied
#   [PASS] shell execute is unavailable

# Aprobación humana: rechaza una vez con comentarios y luego aprueba
uv run python 09_long_running_agent.py --auto
```

### Mejora posible

La solicitud de aprobación muestra la acción y una vista previa del informe. Para evitar la fatiga de aprobación conviene añadir **quién lo pide, qué impacto tiene y si es reversible**.

> **Propuesta (no implementada):** descripción enriquecida en `interrupt_on`

```python
def describe_publish(tool_call, state, runtime) -> str:
    path = tool_call["args"].get("path", "?")
    return (
        f"Publicar {path} en /published/\n"
        f"Solicitado por: {runtime.context.user if runtime.context else 'desconocido'}\n"
        "Impacto: el informe pasa a estar disponible fuera del workspace de trabajo\n"
        "Reversible: sí (borrar /published/<archivo>)"
    )

interrupt_on = {"publish_report": {"allowed_decisions": ["approve", "reject"],
                                   "description": describe_publish}}
```

---

## 9. ¿Puede llegar a internet, a los metadatos de la nube o a redes privadas?

**Estado: ⚠️ Parcial** (bien a nivel de herramientas, sin control de red)

### Qué hay ya

- **No hay herramienta HTTP genérica ni shell:** el agente no puede pedir una URL arbitraria, así que no puede llegar a `169.254.169.254` ni a servicios internos.
- El único acceso a la red es `web_search` ([harness/tools.py:43](../harness/tools.py#L43)): recibe **una consulta, no una URL**, y solo la tiene el subagente `web-researcher`.
- Sin `TAVILY_API_KEY`, `web_search` usa un corpus local y no sale a la red.

### Qué falta y cómo implementarlo

La protección depende de que **no existan** herramientas peligrosas, no de un control de red. Si alguien añade mañana una herramienta `fetch_url`, nada lo impediría. La defensa en profundidad es un **contenedor con salida denegada por defecto**.

> **Propuesta (no implementada):** contenedor con un proxy de salida con lista de dominios permitidos

```dockerfile
# Dockerfile
FROM python:3.11-slim
RUN pip install uv && useradd -m agent
WORKDIR /app
COPY . .
RUN uv sync --locked
USER agent
ENV HTTPS_PROXY=http://egress-proxy:3128
ENTRYPOINT ["uv", "run", "python"]
```

```yaml
# docker-compose.yml
services:
  agent:
    build: .
    networks: [internal]          # red sin salida directa a internet
    read_only: true
    volumes: [./workspace:/app/workspace, ./state:/app/state]
  egress-proxy:
    image: ubuntu/squid
    networks: [internal, external]
    volumes: [./squid.conf:/etc/squid/squid.conf:ro]
networks:
  internal: { internal: true }
  external: {}
```

```text
# squid.conf: solo los dos servicios que el agente necesita
acl allowed dstdomain api.openai.com api.tavily.com
http_access allow allowed
http_access deny all
```

Con esto, los metadatos de la nube y las redes privadas quedan bloqueados **por la red**, aunque se añadan herramientas nuevas.

---

## 10. ¿Puede una sola traza reconstruir lo que leyó, decidió, llamó y cambió?

**Estado: ⚠️ Parcial**

### Qué hay ya

| Qué se registra | Dónde | ¿Se guarda en disco? |
|---|---|---|
| Árbol de llamadas al modelo y a herramientas, **incluidos los subagentes**, con tiempos y tokens | `LocalTracer` · [harness/tracing.py:61](../harness/tracing.py#L61) | ✅ `traces/*.jsonl` (con `LOCAL_TRACING=true` o desde `06`) |
| Decisiones de política (`allow`, `deny`, `flag`, `redact`) con agente, herramienta y motivo | `AuditLog` · [harness/guardrails.py:43](../harness/guardrails.py#L43) | ❌ **solo en memoria** |
| Plan (`write_todos`) y delegaciones | `RunResult` · [harness/agent.py:256](../harness/agent.py#L256) | ❌ solo en memoria |
| Estado completo de la conversación de `09` | checkpointer SQLite | ✅ `state/checkpoints.sqlite` |

### Cómo verificarlo

```bash
LOCAL_TRACING=true uv run python 06_secure_deep_agent.py
ls traces/                      # un .jsonl por ejecución
```

### Qué falta y cómo implementarlo

**a) Guardar la auditoría junto a la traza.** Es el cambio más barato y con más impacto de todo el documento: hoy `AuditLog.to_jsonl()` existe ([harness/guardrails.py:55](../harness/guardrails.py#L55)), pero ningún script lo llama.

> **Propuesta (no implementada):** en `DeepAgentHarness._drive()` ([harness/agent.py:246](../harness/agent.py#L246))

```python
def _drive(self, payload, thread_id, tracer, on_event):
    ...
    result = self._result(thread_id, tracer)
    trace_path = tracer.save()                         # traces/<fecha>-<id>.jsonl
    if trace_path:
        audit_path = trace_path.with_name(trace_path.stem + "-audit.jsonl")
        audit_path.write_text(self.audit.to_jsonl() + "\n", encoding="utf-8")
    return result
```

**b) Contenido completo, no recortado.** La traza recorta entradas y salidas a 240 caracteres (`_PREVIEW`, [harness/tracing.py:34](../harness/tracing.py#L34)). Para reconstruir exactamente qué leyó el agente:

> **Propuesta (no implementada):**

```python
# harness/tracing.py: tamaño configurable, enmascarando datos sensibles (pregunta 2)
_PREVIEW = int(os.getenv("TRACE_PREVIEW_CHARS", "240"))   # p. ej. 20000 en producción
```

**c) Qué cambió.** Registrar un hash del contenido antes y después de cada `write_file` o `edit_file`, en el propio `ToolPolicyMiddleware`, que ya ve todas las escrituras:

```python
# después de handler(request), para write_file / edit_file:
self.audit.record(self.agent_name, "change", "allow", tool,
                  f"{path} sha256={hashlib.sha256(nuevo_contenido).hexdigest()[:16]}")
```

**d) Identidad en la traza:** depende de la pregunta 5 (`user` y `request_id` en los metadatos de la ejecución).

---

## 🗺️ Orden recomendado para cerrar las brechas

| Orden | Cambio | Preguntas | Esfuerzo | Por qué primero |
|---|---|---|---|---|
| 1 | Guardar el `AuditLog` en disco | 10 | ⏱️ 15 min | El método ya existe; sin esto no hay prueba de nada |
| 2 | `user` y `request_id` en auditoría y trazas | 5, 10 | ⏱️ 1 h | Responde "¿quién fue?" en cualquier incidente |
| 3 | Interruptor `state/DISABLED` | 1 | ⏱️ 30 min | Parada inmediata sin desplegar |
| 4 | Presupuesto de tokens | 4 | ⏱️ 1 h | Limita el coste de un bucle descontrolado |
| 5 | Contenedor con salida restringida | 9 | ⏱️ ½ día | Defensa en profundidad independiente del código |
| 6 | Permisos por ejecución con caducidad | 6 | ⏱️ ½ día | Aísla tareas entre sí |
| 7 | Copias antes de sobrescribir | 4 | ⏱️ 1 h | Hace reversibles las escrituras |
| 8 | Enmascarar datos personales en trazas | 2, 10 | ⏱️ 1 h | Las trazas no deben ser una fuga |
| 9 | Versiones exactas en `pyproject.toml` y CI | 7 | ⏱️ 30 min | Evita cambios de comportamiento silenciosos |
| 10 | Aprobación con identidad e impacto | 8 | ⏱️ 1 h | Reduce la fatiga de aprobación |

> 💡 **Consejo:** cada cambio debería venir con su comprobación en `07_security_guardrails.py`, preferiblemente sin conexión y con el modelo programado. Un control sin prueba es una suposición.
