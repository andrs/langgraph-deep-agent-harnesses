# Chapter 7: Agent Harnesses and Deep Agents

Scripts 01–05 add one LangChain Deep Agents capability at a time, as in the book. Scripts 06–07 combine all of them in a harness with security guardrails (`harness/`). Scripts 08–10 cover the chapter's framing sections (pp. 192–194) as measured experiments: why shallow agents break down, what makes a deep agent long-running, and why the harness matters as much as the model.

| Script | What it demonstrates | What changes |
|---|---|---|
| `01_bare_agent.py` | The assembled harness and the invoke contract | Nothing, just a model |
| `02_planning_tool.py` | Explicit planning with `write_todos` | `middleware=[TodoListMiddleware()]` (see below) |
| `03_subagents.py` | Hierarchical delegation and context isolation | `subagents=` |
| `04_filesystem.py` | Offloading intermediate state to files | Built-in, no new argument |
| `05_system_prompt.py` | Shaping behavior and boundaries | `system_prompt=` |
| `06_secure_deep_agent.py` | All four capabilities plus guardrails, writing to a real workspace on disk | `harness.DeepAgentHarness` |
| `07_security_guardrails.py` | Path-traversal, least-privilege and prompt-injection checks | 29 offline checks; `--live` adds an injection scenario |
| `08_shallow_agent_limits.py` | Shallow agents and their limitations (p. 192) | A plain ReAct loop at growing horizons: context accumulation (Figure 7.4), cost, accuracy |
| `09_long_running_agent.py` | Deep Agents are long-running (p. 193) | Asks you a question, waits for approval to publish, survives restarts (SQLite checkpoints) |
| `10_application_layer.py` | Innovation at the application layer (p. 194) | Same model, same task: one call vs. runtime (ReAct) vs. harness (deep agent) |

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
uv run python 08_shallow_agent_limits.py              # horizons 4,8,16 (or e.g. 4,16,32)
uv run python 09_long_running_agent.py                # interactive; --auto for a scripted human
uv run python 10_application_layer.py                 # 16 linked reports (or pass a number)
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
| `hitl.py` | Pause / ask / resume | `ask_user` (`interrupt()`) and `publish_report` (gated by `interrupt_on`); `DeepAgentHarness` takes `checkpointer=`, `extra_tools=`, `interrupt_on=` and has `resume()` / `pending()` |
| `corpus.py` | Long-horizon benchmark | Linked incident-report chain with traps, ground truth, and a 0–100 scorer |
| `metrics.py` | Context accumulation | `ContextMeter`: input tokens per model call, per agent, plus an ASCII chart |
| `architectures.py` | Framework vs. runtime vs. harness | `run_single_call`, `build_shallow_agent`, `build_deep_agent` |

### Least privilege: privilege narrows at every hop

| Agent | Own tools | Can write | Can read |
|---|---|---|---|
| orchestrator | none (plans, delegates, synthesizes) | `/reports/`, `/notes/` | whole workspace |
| `web-researcher` | `web_search`; file tools `ls`, `read_file`, `write_file` only | `/research/` | `/research/` |
| `report-writer` | none; no web access | `/reports/` | `/research/`, `/reports/` |

Each of these limits is enforced twice: by Deep Agents' `FilesystemPermission` rules and by `ToolPolicyMiddleware`. The workspace backend itself cannot leave its root directory. The default `general-purpose` subagent, which would inherit every tool, is disabled, and the `execute` (shell) and `delete` tools are excluded.

`07_security_guardrails.py` proves these limits are enforced in code. A scripted fake model always attempts the attack (writing outside its scope, `../../etc/passwd`, delegating to `general-purpose`, `execute`), and every attempt is denied whatever a real model would have chosen.

## The framing sections as experiments (08–10)

Scripts 08 and 10 share one task with a **known correct answer**, so architectures are scored against ground truth rather than judged by eye. `harness/corpus.py` builds a chain of synthetic incident reports, each roughly 1.7k tokens of logs with the facts buried in prose. Each report names the next one, with random IDs, so the work is sequential: the agent can't find report k+1 without reading report k. Two kinds of traps are planted: severities that are downgraded later in a report, and early "suspected" causes that differ from the confirmed root cause. `harness/metrics.py` records the input-token size of every model call, per agent, which is the context-window size at that step.

**08: Shallow agents and their limitations.** A plain `create_agent` ReAct loop at 4, 8 and 16 reports. Measured on `gpt-5.6-sol`:

| reports | model calls | peak context | total input tokens | score |
|---|---|---|---|---|
| 4 | 5 | 7,264 | 18,880 | 100 |
| 8 | 9 | 14,238 | 65,573 | 100 |
| 16 | 17 | 28,379 | 243,614 | 100 |

Context grows by one report per call, which is the book's Figure 7.4, printed as a bar chart. Four times the work cost 12.9× the input tokens, because every step re-sends the whole history. Accuracy held at this size; cost, latency and the context ceiling are what break first.

**09: Deep Agents are long-running.** The agent receives a broad request. It calls `ask_user`, which pauses the run with LangGraph `interrupt()`. It then plans, delegates research, and drafts the report. Finally it asks for approval: `publish_report` is listed in `interrupt_on`, so it pauses before running. Reject with feedback, and the agent revises and asks again. Every step is checkpointed to `state/checkpoints.sqlite`, so `--pause-at-first` exits the process and `--resume <thread-id>` continues the same thread in a new one. Both paths were verified, including reject-then-approve.

**10: Innovation at the application layer.** Same model, same 16 linked reports, three layers:

| layer | score | model calls | answering agent's peak context | total input tokens |
|---|---|---|---|---|
| framework building block (one call, everything pasted in) | 100 | 1 | 27,706 | 27,706 |
| runtime: `create_agent` ReAct loop | 100 | 17 | 28,205 | 242,194 |
| harness: `create_deep_agent` (plan + analyst subagents + files) | 100 | 35 | 5,685 | 196,304 |

The deep agent's per-call chart is a sawtooth. Each analyst subagent reads four reports in its own context, writes findings to `/findings/*.jsonl`, and is discarded. The orchestrator never sees a raw report. At 4 reports the same harness costs about 3.8× more than the ReAct loop, so don't over-engineer short tasks. The single call is cheapest only because every report could be fetched up front and fit in one prompt.
