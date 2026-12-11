"""Three ways to put the same model to work, from building blocks to a full harness.

The book (p. 194): *frameworks* hand you building blocks, *runtimes* manage execution, and a
*harness* has already done the assembly work. Each builder below runs the same task with
the same model, so any difference in the result comes from the layer around the model.

1. `run_single_call`   - framework building block: you assemble the prompt and call the model once.
2. `build_shallow_agent` - runtime: `langchain.agents.create_agent`, a plain ReAct loop
   (decide -> call tool -> observation appended to context -> repeat). No planning, no
   subagents, no filesystem; every observation stays in one growing context.
3. `build_deep_agent`  - harness: `create_deep_agent` with planning, an analyst subagent with
   an isolated context, and a filesystem for intermediate findings.
"""

from __future__ import annotations

from typing import Any

from deepagents import FilesystemPermission, create_deep_agent
from langchain.agents import create_agent
from langchain.agents.middleware import TodoListMiddleware

SHALLOW_PROMPT = (
    "You are an analyst. Use your tools to read the reports you need, then answer exactly in "
    "the requested format."
)

ORCHESTRATOR_PROMPT = """\
You are the lead incident auditor. You coordinate; you do NOT read reports yourself (you have
no tool for it). The reports form a chain: each one names the next.

## How you work
1. Plan with write_todos (e.g. "walk the chain in segments", "aggregate", "verify") and keep it
   updated as you go.
2. Walk the chain in segments: delegate to the `report-analyst` subagent with the task tool,
   giving it the starting report ID and the findings file /findings/segment-<k>.jsonl.
   It reads up to 4 linked reports and returns the next unread ID, or END.
   Delegate the next segment from that ID; repeat until END.
3. Read the /findings/ files (they are small) and compute the answer from them only.
4. Verify: findings contain no duplicate IDs and the chain ended with END. Then reply in the
   format the user asked for.

Keep your own context small: raw reports never belong in it.
"""

ANALYST_DESCRIPTION = (
    "Follows the incident-report chain for up to 4 reports from a given starting ID, writes one "
    "JSON line per report to the given /findings/ file, and returns the next unread report ID "
    "(or END)."
)

ANALYST_PROMPT = """\
You extract facts from a chain of incident reports. Starting from the ID in your brief, read at
most 4 reports, following each report's "Next report" pointer. For each report extract:
- service
- final_severity: if the severity was downgraded later in the report, use the final value
- root_cause: the CONFIRMED category from the postmortem conclusion, never the suspected cause
Write all lines to the findings file named in your brief with ONE write_file call, one JSON
object per line, e.g.
{"id": "INC-1234", "service": "payments", "final_severity": "SEV1", "root_cause": "bad deploy"}
Reply with only: "wrote <n> findings to <path>; next: <next unread ID or END>".
"""


def run_single_call(model: Any, reports: dict[str, str], task: str, callbacks: list | None = None) -> str:
    """Framework building block: stuff everything into one prompt, one model call."""
    corpus = "\n\n".join(f"===== {rid} =====\n{text}" for rid, text in sorted(reports.items()))
    prompt = task + "\n\nYou have no tools; all reports of the investigation are below.\n\n" + corpus
    reply = model.invoke(prompt, config={"callbacks": callbacks or []})
    return str(reply.text)


def build_shallow_agent(model: Any, tools: list) -> Any:
    """Runtime: a plain ReAct tool-calling loop with nothing else around it."""
    return create_agent(model=model, tools=tools, system_prompt=SHALLOW_PROMPT, name="shallow")


def build_deep_agent(model: Any, read_report: Any) -> Any:
    """Harness: planning + isolated subagent contexts + filesystem for intermediate state."""
    analyst = {
        "name": "report-analyst",
        "description": ANALYST_DESCRIPTION,
        "system_prompt": ANALYST_PROMPT,
        "tools": [read_report],
        "permissions": [
            FilesystemPermission(operations=["write"], paths=["/findings/**"]),
            FilesystemPermission(operations=["write"], paths=["/**"], mode="deny"),
        ],
    }
    return create_deep_agent(
        model=model,
        # No tools of its own: only the analyst can read reports, so raw text stays out of here.
        system_prompt=ORCHESTRATOR_PROMPT,
        subagents=[analyst],
        middleware=[TodoListMiddleware()],
        name="orchestrator",
    )
