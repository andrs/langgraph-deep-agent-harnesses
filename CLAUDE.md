# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Companion code for Chapter 7 ("Agent Harnesses and Deep Agents") of a book on AI agents with LangChain/LangGraph. It is one project inside a larger book repo; sibling directories (`../project-hello-world`, `../project-search-agent`, `../project-agents-under-the-hood`) hold earlier chapters, and `../ERRATA.md` lists places where the repo intentionally differs from the printed book's code (check it before "fixing" code to match the book).

Five standalone scripts (01–05) each add one Deep Agents capability on top of `deepagents.create_deep_agent`. They are teaching examples: keep them short, linear, and readable — they mirror code printed in the book, so changes should stay faithful to what the chapter shows. `06_secure_deep_agent.py` and `07_security_guardrails.py` use the `harness/` package (all four capabilities + security guardrails); `08`–`10` are measured experiments for pp. 192–194 (shallow limits, long-running HITL, framework vs. runtime vs. harness). See README for the module map and recorded results. OpenAI is the only model provider.

## Commands

Requires Python 3.11+ (`.python-version`) and `uv`.

```bash
cp .env.example .env        # set OPENAI_API_KEY; optional TAVILY_API_KEY, LOCAL_TRACING=true
uv sync
uv run python 01_bare_agent.py   # run any one example: 01_ … 07_
uv run python 07_security_guardrails.py   # offline guardrail checks (no API calls); --live adds a model run
```

There is no test suite, linter, or build step. `07_security_guardrails.py` (offline) is the closest thing to unit tests, for `harness/`. Otherwise "testing" a change means running the affected script against a live model (needs a valid API key and network).

## Architecture

- **`models.py` is the single place a model is named** (`init_chat_model("openai:gpt-5.6-sol")`) and also calls `load_dotenv()` and, if `LOCAL_TRACING=true`, `harness.tracing.enable_local_tracing()` (a callback-based local stand-in for LangSmith; LangSmith itself is not used). Every script does `from models import model`.
- **Each script is a delta on the previous one**, all built on `create_deep_agent(model=...)`:
  - `01_bare_agent.py` — the bare harness and the invoke contract: input `{"messages": [...]}`, answer in `result["messages"][-1].text`.
  - `02_planning_tool.py` — `write_todos` tool, enabled with `middleware=[TodoListMiddleware()]` (no longer default in deepagents ≥0.7); the script reconstructs plan evolution by scanning `tool_calls` in `result["messages"]`.
  - `03_subagents.py` — `subagents=[{name, description, system_prompt, tools}]`; the coordinator has no tools of its own and delegates via the built-in `task` tool. `lookup_fact` is a `@tool` backed by a local `FACTS` dict (no network).
  - `04_filesystem.py` — built-in file tools write to a virtual filesystem held in agent state, read back via `result["files"]` (values may be dicts with a `content` key or plain strings) — nothing touches the real disk.
  - `05_system_prompt.py` — `system_prompt=` shaping scope/behavior (OrderDesk persona), run over an in-scope and an out-of-scope question.
- Filesystem and `task` tools come from the harness itself — they are not declared in these scripts. Planning (`write_todos`) needs `TodoListMiddleware` since deepagents 0.7.
- `harness/__init__.py` must stay import-free: `models.py` imports `harness.tracing`, and `harness.agent` is imported alongside `models` by scripts, so a package-level re-export would create an import cycle.
- `08`/`10` use `harness/corpus.py`: a *linked* chain of reports (random IDs, each names the next) so work is sequential; ground truth + `score()` give an objective 0–100. Changing `build_corpus` defaults (seed, noise) changes the README's recorded numbers. `harness/metrics.ContextMeter` attributes calls via the `lc_agent_name` callback metadata (subagents set it; the main agent does not).
- `09` resumes threads by id from `state/checkpoints.sqlite`; the harness built on resume must be identical (same tools, `interrupt_on`) or the saved graph state won't match. Resume values are `{interrupt.id: value}`: a string for `ask_user`, `{"decisions": [...]}` for `interrupt_on` approvals.
- `harness/agent.py` calls `register_harness_profile("openai", ...)` at import, which disables the default `general-purpose` subagent and excludes `execute`/`delete` for **every** OpenAI deep agent in that process.

## Gotchas

- Versions: `pyproject.toml` uses latest-at-time minimums (`deepagents>=0.7.49`, `langchain>=1.6.0`, `langgraph>=1.3.2`, `langchain-openai>=1.8.8`); `uv.lock` is authoritative. The book was verified on `deepagents==0.6.8`, so behavior differences are listed in README ("Differences from the book"). Deep Agents APIs move quickly.
- `gpt-5.6-sol` rejects tool calls with reasoning on Chat Completions, so the model must use the Responses API — final answers are content-block lists; read them with `.text`, not `.content`.
- `summary/` holds generated study guides of book Chapters 2–7 (English `chapter_NN_*.md` plus Spanish `*_es.md` translations). They are documentation, not code; English and Spanish versions are meant to stay structurally parallel with identical code blocks.
