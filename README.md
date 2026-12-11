<div align="center">

# 🤖 Agent Harnesses & Deep Agents

**Chapter 7 companion code: from a bare LangChain Deep Agent to a secure, long-running, measurable agent harness.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/uv-package%20manager-DE5FE9?logo=uv&logoColor=white)](https://docs.astral.sh/uv/)
[![LangChain](https://img.shields.io/badge/LangChain-1.6.0-1C3C3C?logo=langchain&logoColor=white)](https://python.langchain.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-1.3.2-1C3C3C?logo=langgraph&logoColor=white)](https://langchain-ai.github.io/langgraph/)
[![Deep Agents](https://img.shields.io/badge/deepagents-0.7.49-0A7E8C)](https://docs.langchain.com/oss/python/deepagents/overview)
[![OpenAI](https://img.shields.io/badge/OpenAI-gpt--5.6--sol-412991?logo=openai&logoColor=white)](https://platform.openai.com/)
[![Tavily](https://img.shields.io/badge/Tavily-web%20search-0052FF)](https://tavily.com/)
[![SQLite](https://img.shields.io/badge/SQLite-checkpoints-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](../LICENSE)

</div>

---

> **Agent = Model + Harness.** The model supplies intelligence. The harness supplies everything else: planning, delegation, context management, durable state, and constraints that actually hold.

This project is one chapter of a larger book repository. It goes from the five scripts printed in the book (**01–05**) to a production-structured harness with security guardrails (**06–07**), then turns the chapter's framing sections into **measured experiments** with a known correct answer (**08–10**).

---

## ✨ Key Features

- 🧭 **Planning tool**: `write_todos` plans that are structured data you can inspect, updated step by step.
- 🧑‍🤝‍🧑 **Subagents with isolated contexts**: specialists absorb raw tool output; the coordinator only sees results.
- 📁 **Filesystem as context engine**: intermediate state goes to files (virtual or a real sandboxed directory), not the prompt.
- 📝 **Engineered system prompts**: identity, scope, a reasoning framework, and trust rules.
- 🔒 **Security enforced in code, not prompts**:
  - path-traversal-proof workspace
  - per-agent tool allowlists that check arguments too
  - untrusted-content labelling against indirect prompt injection
  - secret redaction and an audit log
- ⏸️ **Long-running and human-in-the-loop**: the agent asks you questions and waits for approval before publishing. It pauses, then resumes from a SQLite checkpoint, even in a new process.
- 📊 **Measured, not claimed**: a benchmark with ground truth scores a one-call setup, a ReAct loop and a deep agent on the same task. It records context size, tokens and accuracy.
- 🔭 **Local tracing**: a LangSmith-style run tree and JSONL traces, with no account or network required.
- 🧪 **29 offline guardrail checks** that run without an API key.

---

## 🏗️ Architecture Overview

The full harness (`harness/`, used by **06**, **07** and **09**). Every arrow that crosses a trust boundary passes a policy checkpoint (🛡️).

```mermaid
flowchart TB
    U([👤 User]) -->|task| IN["🛡️ Input guard<br/>sanitize, length cap"]
    IN --> O

    subgraph H["⚙️ DeepAgentHarness"]
        O["🧭 Orchestrator<br/>write_todos · file tools · task"]
        R["🔎 web-researcher<br/>web_search · ls/read/write"]
        W["✍️ report-writer<br/>ls/read/write/edit/glob/grep"]
        O -->|"🛡️ task (allowlisted subagents)"| R
        O -->|"🛡️ task"| W
        R -.->|"🛡️ result labelled untrusted"| O
        W -.->|"🛡️ result labelled untrusted"| O
    end

    R -->|"🛡️ tool policy"| T[(🌐 Tavily search)]
    T -.->|"🛡️ wrapped as untrusted_content"| R

    subgraph FS["📁 WorkspaceBackend: ./workspace (sandboxed)"]
        RS["/research/"]
        RP["/reports/"]
        NT["/notes/"]
        PB["/published/"]
    end

    R -->|write| RS
    W -->|read| RS
    W -->|write| RP
    O -->|read all · write| NT
    O -->|"⏸️ publish_report (human approval)"| PB

    O --> OUT["🛡️ Output guard<br/>secret redaction"] --> U
    H -.-> TR["🔭 LocalTracer + AuditLog<br/>traces/*.jsonl"]
    H -.-> CP[("💾 Checkpointer<br/>memory or SQLite")]
```

### 🔐 Least privilege at every hop

| Agent | Own tools | Can write | Can read |
|---|---|---|---|
| 🧭 orchestrator | none (plans, delegates, synthesizes) | `/reports/`, `/notes/` | whole workspace |
| 🔎 `web-researcher` | `web_search`; file tools `ls`, `read_file`, `write_file` only | `/research/` | `/research/` |
| ✍️ `report-writer` | none, and no web access | `/reports/` | `/research/`, `/reports/` |

Each limit is enforced **twice**: once by Deep Agents' `FilesystemPermission` rules and once by the harness's `ToolPolicyMiddleware`. The workspace backend itself cannot leave its root directory. The default `general-purpose` subagent, which would inherit every tool, is disabled, and the `execute` (shell) and `delete` tools are excluded.

> 🔒 **Security note:** a system prompt *tells* the model the policy; deterministic code *enforces* it. `07_security_guardrails.py` proves this with a scripted model that always attempts the attack, and every attempt is denied whatever a real model would choose.

---

## 🔄 Flows

### 1️⃣ Research flow: `06_secure_deep_agent.py`

```mermaid
sequenceDiagram
    autonumber
    actor U as 👤 User
    participant O as 🧭 Orchestrator
    participant R as 🔎 web-researcher
    participant W as ✍️ report-writer
    participant FS as 📁 Workspace
    U->>O: research question
    O->>O: write_todos (plan)
    par one delegation per subtopic
        O->>R: task(subtopic A, notes path)
        R->>R: web_search ×1–3 (results wrapped as untrusted)
        R->>FS: write /research/a.md
        R-->>O: 3–5 bullets + URLs
    and
        O->>R: task(subtopic B, notes path)
        R->>FS: write /research/b.md
        R-->>O: 3–5 bullets + URLs
    end
    O->>W: task(draft report from notes)
    W->>FS: read /research/*, write /reports/x.md
    W-->>O: report path
    O->>FS: read report, verify against question
    O-->>U: summary + report path (secrets redacted)
```

### 2️⃣ Pause, ask, resume: `09_long_running_agent.py`

```mermaid
sequenceDiagram
    autonumber
    actor U as 👤 Human
    participant A as 🧭 Deep agent
    participant CP as 💾 SQLite checkpoint
    U->>A: "Write me a briefing on agent harnesses."
    A->>CP: save state
    A-->>U: ⏸️ ask_user: "Who is the audience?"
    Note over U,CP: process may exit here (--pause-at-first)<br/>and resume later with --resume THREAD_ID
    U->>A: answer (resume)
    A->>A: plan → delegate research → draft → verify
    A-->>U: ⏸️ approve publish_report(/reports/x.md)?
    U->>A: ❌ reject: "Add a Risks section"
    A->>A: edit_file, re-verify
    A-->>U: ⏸️ approve publish_report again?
    U->>A: ✅ approve
    A->>A: copy to /published/x.md
    A-->>U: done: published path
```

### 3️⃣ Same model, three layers: `10_application_layer.py`

```mermaid
flowchart LR
    M{{"🧠 Same model<br/>gpt-5.6-sol"}}
    M --> L1["1️⃣ Framework building block<br/>all reports pasted in, one call"]
    M --> L2["2️⃣ Runtime<br/>create_agent ReAct loop:<br/>every report piles into one context"]
    M --> L3["3️⃣ Harness<br/>create_deep_agent: plan +<br/>analyst subagents + /findings/ files"]
    L1 --> S[["📊 Score vs. ground truth<br/>calls · peak context · tokens"]]
    L2 --> S
    L3 --> S
```

---

## 🚀 Quick Start

> 💡 **Tip:** you need Python **3.11+**, [uv](https://docs.astral.sh/uv/) and an **OpenAI API key**. A Tavily key is optional: without one, `06` uses a small offline corpus.

**1. Get the code**

```bash
git clone https://github.com/PacktPublishing/AI-Agents-and-Harnesses-Foundations
cd AI-Agents-and-Harnesses-Foundations/project-agent-harnesses
```

**2. Install uv** (skip if you already have it)

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**3. Configure your keys**

```bash
cp .env.example .env
```

Then edit `.env`:

```bash
OPENAI_API_KEY=sk-...       # required
TAVILY_API_KEY=tvly-...     # optional: live web search for 06 / 09
LOCAL_TRACING=true          # optional: run tree + traces/*.jsonl
```

**4. Install dependencies** (creates an isolated `.venv`)

```bash
uv sync
```

**5. Run your first deep agent**

```bash
uv run python 01_bare_agent.py
```

> 🔒 **Security warning:** `.env` is gitignored. Never commit it, never paste keys into issues, and rotate any key that has been shared in plain text.

### ⚙️ Configuration

| Variable | Required | Used by | Purpose |
|---|---|---|---|
| `OPENAI_API_KEY` | ✅ | all scripts (except offline `07`) | the only model provider |
| `TAVILY_API_KEY` | ➖ | `06`, `09` | live web search for the researcher subagent |
| `LOCAL_TRACING` | ➖ | any script | `true` prints a run tree at exit and writes `traces/*.jsonl` |

The model is named in exactly one place, `models.py` (`init_chat_model("openai:gpt-5.6-sol")`). Change that line to use a different OpenAI model.

---

## 🔌 Testing Connectivity

Check each dependency independently before running the longer examples.

**🧪 Offline: harness and guardrails (no API key, no network)**

```bash
uv run python 07_security_guardrails.py
# → All 29 offline checks passed.
```

**🧠 OpenAI: reads `OPENAI_API_KEY` from `.env` through `models.py`**

```bash
uv run python -c "from models import model; print('OpenAI OK:', model.invoke('Reply with the word pong.').text)"
# → OpenAI OK: pong
```

**🌐 Tavily: reads `TAVILY_API_KEY` from `.env`**

```bash
uv run python -c "from dotenv import load_dotenv; load_dotenv(); from langchain_tavily import TavilySearch; r = TavilySearch(max_results=1).invoke({'query': 'LangChain deep agents'}); print('Tavily OK:', r['results'][0]['url'])"
# → Tavily OK: https://...
```

> 💡 **Tip:** keys are only ever loaded from `.env` by `python-dotenv`. They are never hardcoded, and the output guard redacts them if a model ever repeats one.

---

## 🧪 Examples

### 📖 Chapter examples (book pp. 196–213)

| Script | Demonstrates | What changes |
|---|---|---|
| `01_bare_agent.py` | The assembled harness and the invoke contract | Nothing, just a model |
| `02_planning_tool.py` | Explicit planning with `write_todos` | `middleware=[TodoListMiddleware()]` |
| `03_subagents.py` | Hierarchical delegation and context isolation | `subagents=` |
| `04_filesystem.py` | Offloading intermediate state to files | Built-in, no new argument |
| `05_system_prompt.py` | Shaping behavior and boundaries | `system_prompt=` |

### 🔒 Harness & security

| Command | What it does |
|---|---|
| `uv run python 06_secure_deep_agent.py ["question"]` | Plan, delegate research, write a sourced report to `workspace/` |
| `uv run python 07_security_guardrails.py` | 29 offline checks: traversal, authorization, injection labels, redaction |
| `uv run python 07_security_guardrails.py --live` | Plus a live indirect prompt injection scenario |

### 📊 Measured experiments (book pp. 192–194)

| Command | Book section |
|---|---|
| `uv run python 08_shallow_agent_limits.py [4,8,16]` | Shallow agents and their limitations |
| `uv run python 09_long_running_agent.py [--auto] [--pause-at-first] [--resume ID]` | Deep Agents: pause, ask, resume |
| `uv run python 10_application_layer.py [16]` | Innovation at the application layer |

> 📘 See [`run.md`](run.md) for every command and flag, where outputs go, and cleanup.

### 📈 Recorded results on `gpt-5.6-sol`

**08: a shallow ReAct loop accumulates context.** The reports form a linked chain, so the work is sequential.

| Reports | Model calls | Peak context | Total input tokens | Score |
|---:|---:|---:|---:|---:|
| 4 | 5 | 7,264 | 18,880 | 100 |
| 8 | 9 | 14,238 | 65,573 | 100 |
| 16 | 17 | 28,379 | 243,614 | 100 |

Four times the work cost **12.9×** the tokens, because every step re-sends the whole history. That is the book's Figure 7.4, which the script prints as a chart.

**10: same model, same 16 reports, three layers.**

| Layer | Score | Calls | Answering agent's peak context | Total input tokens |
|---|---:|---:|---:|---:|
| 1️⃣ One call, everything pasted in | 100 | 1 | 27,706 | 27,706 |
| 2️⃣ Runtime: ReAct loop | 100 | 17 | 28,205 | 242,194 |
| 3️⃣ Harness: deep agent | 100 | 35 | **5,685** | 196,304 |

> 💡 **Reading it honestly:** the deep agent keeps its coordinator's context about 5× smaller, because analyst subagents absorb the raw reports and are discarded. At 4 reports, though, the same harness costs about 3.8× *more* than the ReAct loop, so don't over-engineer short tasks. The single call is cheapest only because every report could be fetched up front and fit in one prompt.

---

## ⚠️ Differences from the Book

The book was verified on `deepagents==0.6.8`. This project uses the latest releases (exact versions in `uv.lock`). Two behaviors changed:

| Change | What this repo does |
|---|---|
| 🧭 `write_todos` is no longer added by default (deepagents ≥ 0.7) | `02` passes `middleware=[TodoListMiddleware()]` |
| 💬 `gpt-5.6-sol` only accepts tool calls with reasoning on the Responses API, which returns content blocks | Scripts read answers with `.text` instead of `.content` |

See also [`../ERRATA.md`](../ERRATA.md) for corrections to the printed code.

---

## 📁 Repository Structure

```text
project-agent-harnesses/
├── 01_bare_agent.py            # bare harness + invoke contract
├── 02_planning_tool.py         # write_todos plan snapshots
├── 03_subagents.py             # coordinator → fact-researcher subagent
├── 04_filesystem.py            # virtual filesystem in agent state
├── 05_system_prompt.py         # OrderDesk persona: scope and boundaries
├── 06_secure_deep_agent.py     # full harness: research → report
├── 07_security_guardrails.py   # 29 offline checks (+ --live injection test)
├── 08_shallow_agent_limits.py  # p.192: context accumulation vs. horizon
├── 09_long_running_agent.py    # p.193: ask_user, approval, SQLite resume
├── 10_application_layer.py     # p.194: one call vs. runtime vs. harness
├── models.py                   # the ONE place the model is named
├── harness/
│   ├── agent.py                # DeepAgentHarness: run / resume / pending
│   ├── prompts.py              # orchestrator + subagent system prompts
│   ├── workspace.py            # sandboxed WorkspaceBackend (traversal-proof)
│   ├── guardrails.py           # tool policy, untrusted labels, redaction, audit
│   ├── hitl.py                 # ask_user (interrupt) + publish_report (approval)
│   ├── tools.py                # web_search (Tavily, offline fallback)
│   ├── tracing.py              # LocalTracer: LangSmith-style local traces
│   ├── corpus.py               # linked incident reports + ground truth + scorer
│   ├── metrics.py              # ContextMeter: tokens per call, per agent
│   └── architectures.py        # single call / ReAct runtime / deep harness
├── run.md                      # every command and flag
├── pyproject.toml · uv.lock    # dependencies (uv)
├── .env.example                # copy to .env
├── workspace/                  # 🔸 generated: agent files (gitignored)
├── traces/                     # 🔸 generated: LOCAL_TRACING output (gitignored)
└── state/                      # 🔸 generated: SQLite checkpoints (gitignored)
```

---

## 🤝 Contributing

Contributions are welcome. Keep the teaching intent intact:

1. 📖 **Scripts 01–05 mirror the printed book.** Keep them short and linear, and record deliberate deviations in this README or `../ERRATA.md`.
2. 🧩 **Put reusable logic in `harness/`** and keep `harness/__init__.py` import-free, because `models.py` imports `harness.tracing`.
3. 🔒 **Security changes need a check.** Add a case to `07_security_guardrails.py`, preferably an offline one using the scripted model.
4. 🧪 **Before opening a PR**, run the offline checks plus any script you touched:

   ```bash
   uv run python 07_security_guardrails.py
   uv run python <the-script-you-changed>.py
   ```

5. 📊 If you change `harness/corpus.py` defaults, re-run `08` and `10` and update the recorded results above.

> 💡 **Tip:** there is no test suite or linter. Offline `07` is the unit-test layer for `harness/`; everything else is verified against a live model.

---

## 📜 License

Released under the [MIT License](../LICENSE). Copyright © 2026 Packt.

<div align="center">

**Built with 🦜 LangChain · 🕸️ LangGraph · 🤖 Deep Agents · 🧠 OpenAI**

</div>
