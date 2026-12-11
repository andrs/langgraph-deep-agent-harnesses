"""All four capabilities plus guardrails, behind one application-layer harness.

The orchestrator plans with write_todos, delegates subtopics to a web-researcher
subagent (its only route to the web), keeps notes in a real workspace directory on
disk, has a report-writer subagent draft the report, then verifies it.
"""

import sys

from harness.agent import DeepAgentHarness
from models import model

QUESTION = sys.argv[1] if len(sys.argv) > 1 else (
    "What are LangChain Deep Agents, and what are the top security risks "
    "(per the OWASP Top 10 for Agentic Applications 2026) of giving such an agent "
    "web search and file access? Cover the two subtopics separately."
)

harness = DeepAgentHarness(model=model)
result = harness.run(
    "Produce a short sourced report answering this question. Research each subtopic "
    f"with a separate researcher delegation.\n\nQuestion: {QUESTION}"
)

print("=== Plan updates ===")
for n, todos in enumerate(result.plan_updates, 1):
    print(f"--- Plan update #{n} ---")
    for todo in todos:
        mark = {"completed": "[x]", "in_progress": "[~]"}.get(todo.get("status"), "[ ]")
        print(f"  {mark} {todo.get('content')}")

print("\n=== Delegations (orchestrator -> subagent) ===")
for d in result.delegations:
    print(f"  -> {d['subagent']}: {d['brief']}")

print(f"\n=== Workspace on disk: {harness.workspace} ===")
for path in result.workspace_files:
    print(f"  {path}")

print("\n=== Final answer ===")
print(result.answer)

print("\n=== Policy decisions that were not plain 'allow' ===")
for e in result.audit.denied() or []:
    print(f"  [{e.decision}] {e.agent} {e.tool or e.kind}: {e.detail}")
if not result.audit.denied():
    print("  (none)")

print("\n=== Trace ===")
print(result.tracer.report())
