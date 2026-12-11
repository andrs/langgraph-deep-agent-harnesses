# How to run

Every command runs from this folder (`project-agent-harnesses/`). Commands marked **API** call the OpenAI model and cost tokens.

## 1. Prerequisites

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/): `curl -LsSf https://astral.sh/uv/install.sh | sh`
- An OpenAI API key

## 2. Configure

```bash
cp .env.example .env
```

Edit `.env`:

```
OPENAI_API_KEY=sk-...        # required
TAVILY_API_KEY=tvly-...      # optional: live web search in 06 (offline corpus without it)
LOCAL_TRACING=true           # optional: write traces/*.jsonl and print a run tree
```

`.env` is gitignored. Never commit it.

## 3. Install

```bash
uv sync
```

## 4. Check the setup (no API calls)

```bash
uv run python 07_security_guardrails.py
```

Expect `All 29 offline checks passed.`

## 5. Run every example

### Chapter examples, 01–05 (pp. 196–213)

| Command | What it does | API |
|---|---|---|
| `uv run python 01_bare_agent.py` | Bare agent answers "What is an LLM?" | yes |
| `uv run python 02_planning_tool.py` | Prints the `write_todos` plan evolving, update by update | yes |
| `uv run python 03_subagents.py` | Coordinator delegates each topic to a fact-researcher subagent | yes |
| `uv run python 04_filesystem.py` | Writes notes to the virtual filesystem, then prints them | yes |
| `uv run python 05_system_prompt.py` | OrderDesk persona answers an in-scope and an out-of-scope question | yes |

### Full harness, 06–07 (security and guardrails)

| Command | What it does | API |
|---|---|---|
| `uv run python 06_secure_deep_agent.py` | Plan, delegate to researcher and writer subagents, write a report to `workspace/` | yes |
| `uv run python 06_secure_deep_agent.py "your question"` | Same, with your own research question | yes |
| `uv run python 07_security_guardrails.py` | 29 offline checks: path traversal, tool authorization, injection labelling, redaction | no |
| `uv run python 07_security_guardrails.py --live` | Offline checks, plus a live prompt-injection scenario | yes |

### Measured experiments, 08–10 (pp. 192–194)

| Command | What it does | API |
|---|---|---|
| `uv run python 08_shallow_agent_limits.py` | Shallow ReAct agent on 4, 8 and 16 reports: context growth, cost, score (~1 min) | yes |
| `uv run python 08_shallow_agent_limits.py 4,16,32` | Same, custom horizons (cost grows roughly quadratically) | yes |
| `uv run python 09_long_running_agent.py` | Interactive long-running agent: answers its questions, approves publishing | yes |
| `uv run python 09_long_running_agent.py "your request"` | Same, with your own broad request | yes |
| `uv run python 09_long_running_agent.py --auto` | Scripted human: answers the question, rejects publishing once, then approves | yes |
| `uv run python 09_long_running_agent.py --auto --pause-at-first` | Stops at the first pause and prints the resume command | yes |
| `uv run python 09_long_running_agent.py --resume <thread-id>` | Continues a paused thread (interactive) | yes |
| `uv run python 09_long_running_agent.py --resume <thread-id> --auto` | Continues a paused thread with the scripted human | yes |
| `uv run python 10_application_layer.py` | One call vs. ReAct loop vs. deep agent on 16 linked reports (~2 min) | yes |
| `uv run python 10_application_layer.py 4` | Same at 4 reports, where the harness is overkill | yes |

### Tracing

Set `LOCAL_TRACING=true` in `.env` and any script prints a run tree and writes `traces/*.jsonl`. To trace one run without editing `.env`:

```bash
LOCAL_TRACING=true uv run python 01_bare_agent.py
```

### Pausing and resuming (09)

1. Start: `uv run python 09_long_running_agent.py --auto --pause-at-first`
2. Note the `Thread <id>:` line it prints at the start.
3. Resume later, even from another terminal:
   `uv run python 09_long_running_agent.py --resume <thread-id> --auto`

In interactive mode, type `pause` at any prompt to stop; the printed command resumes the run.

## 6. Where outputs go

| Path | Created by | Notes |
|---|---|---|
| `workspace/` | 06, 07 `--live`, 09 | Harness files. Persists between runs. Delete the folder to start clean. |
| `workspace/published/` | 09 | Reports you approved for publishing. |
| `traces/` | any script with `LOCAL_TRACING=true` | One JSON-lines file per run. |
| `state/checkpoints.sqlite` | 09 | Saved threads. Delete it to forget paused runs. |

## 7. Cleanup

```bash
rm -rf workspace traces        # generated outputs
rm -f state/checkpoints.sqlite # forget all paused 09 threads
```

## 8. Troubleshooting

- **`OPENAI_API_KEY` not set, or 401**: check that `.env` is in this folder and the key is valid.
- **`uv: command not found`**: restart the shell, or run `export PATH=$HOME/.local/bin:$PATH`.
- **`--resume` says no saved thread**: the thread ID is wrong, or `state/checkpoints.sqlite` was deleted.
- **`--resume` fails after changing the code**: the saved run was built with the old harness; start a new run.
