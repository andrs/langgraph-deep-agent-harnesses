# Chapter 7: Agent Harnesses and Deep Agents

Scripts 01–05 add one LangChain Deep Agents capability at a time, as in the book. Scripts 06–07 combine all of them in a harness with security guardrails (`harness/`).

| Script | What it demonstrates | What changes |
|---|---|---|
| `01_bare_agent.py` | The assembled harness and the invoke contract | Nothing, just a model |
| `02_planning_tool.py` | Explicit planning with `write_todos` | `middleware=[TodoListMiddleware()]` (see below) |
| `03_subagents.py` | Hierarchical delegation and context isolation | `subagents=` |
| `04_filesystem.py` | Offloading intermediate state to files | Built-in, no new argument |
| `05_system_prompt.py` | Shaping behavior and boundaries | `system_prompt=` |
| `06_secure_deep_agent.py` | All four capabilities plus guardrails, writing to a real workspace on disk | `harness.DeepAgentHarness` |
| `07_security_guardrails.py` | Path-traversal, least-privilege and prompt-injection checks | 29 offline checks; `--live` adds an injection scenario |

## Run it

You need Python 3.11 or newer, an OpenAI API key, and [uv](https://docs.astral.sh/uv/).

```bash
cd project-agent-harnesses
cp .env.example .env   # set OPENAI_API_KEY=sk-... (optional: TAVILY_API_KEY, LOCAL_TRACING)
uv sync
uv run python 01_bare_agent.py
uv run python 06_secure_deep_agent.py                 # optional: pass your own question as an argument
uv run python 07_security_guardrails.py               # offline checks, no API calls
uv run python 07_security_guardrails.py --live        # + live indirect-injection scenario
```

OpenAI is the only model provider. `06` uses Tavily for web search when `TAVILY_API_KEY` is set. Without a key it falls back to a small offline corpus.

## Which model the examples use

Every script imports one shared model object, `from models import model`. `models.py` is the only place a model is named (`openai:gpt-5.6-sol`).

## Differences from the book (latest library versions)

The book was verified against `deepagents==0.6.8`. This project uses the latest releases (`deepagents 0.7.49`, `langchain 1.6.0`, `langgraph 1.3.2`, `langchain-openai 1.8.8`). Exact versions are in `uv.lock`. Two things changed:

- **Planning is now opt-in.** `create_deep_agent` no longer adds `write_todos` by default. `02_planning_tool.py` passes `middleware=[TodoListMiddleware()]` to get it back.
- **`message.content` is a list of content blocks.** `gpt-5.6-sol` only accepts tool calls with reasoning on the Responses API, and that API returns content blocks. Scripts print `result["messages"][-1].text` instead of `.content`.

## The harness (`harness/`)

| Module | Chapter 7 concept | What it does |
|---|---|---|
| `agent.py` | Agent = Model + Harness | `DeepAgentHarness.run(task)`: cleans the input, runs the long-horizon loop (checkpointer, thread id, recursion limit), extracts the plan snapshots and delegations, then guards the output |
| `prompts.py` | Large system prompt | Orchestrator, researcher and writer prompts. Each covers identity and scope (including what it is *not*), a plan/delegate/offload/synthesize/verify framework, filesystem conventions, and trust rules |
| `workspace.py` | Filesystem as context engine | `WorkspaceBackend`: a real directory (`./workspace`) behind the built-in `ls` / `read_file` / `write_file` / `edit_file` / `glob` / `grep` tools (`ls` is the `list_dir` equivalent). Rejects `..`, `~`, absolute host paths, null bytes and backslashes. Refuses symlinks and hides `.env` and key files |
| `guardrails.py` | Agent security | `ToolPolicyMiddleware` authorizes every tool call (name **and** arguments) before it runs. `UntrustedContentMiddleware` wraps search results, file reads and subagent answers in `<untrusted_content source=… trust="untrusted">` and flags injection patterns. Secrets are redacted from output and blocked from writes and search queries. An `AuditLog` records every decision |
| `tracing.py` | "Watching the agent work" | `LocalTracer`: a local stand-in for LangSmith. It records every model call, tool call and subagent run to `traces/*.jsonl` and prints a run tree. Set `LOCAL_TRACING=true` in `.env` to trace any script (01–07) |
| `tools.py` | — | `web_search` (Tavily, offline fallback). Only the researcher subagent gets it |

### Least privilege: privilege narrows at every hop

| Agent | Own tools | Can write | Can read |
|---|---|---|---|
| orchestrator | none (plans, delegates, synthesizes) | `/reports/`, `/notes/` | whole workspace |
| `web-researcher` | `web_search`; file tools `ls`, `read_file`, `write_file` only | `/research/` | `/research/` |
| `report-writer` | none; no web access | `/reports/` | `/research/`, `/reports/` |

Each of these limits is enforced twice: by Deep Agents' `FilesystemPermission` rules and by `ToolPolicyMiddleware`. The workspace backend itself cannot leave its root directory. The default `general-purpose` subagent, which would inherit every tool, is disabled, and the `execute` (shell) and `delete` tools are excluded.

`07_security_guardrails.py` proves these limits are enforced in code. A scripted fake model always attempts the attack (writing outside its scope, `../../etc/passwd`, delegating to `general-purpose`, `execute`), and every attempt is denied whatever a real model would have chosen.
