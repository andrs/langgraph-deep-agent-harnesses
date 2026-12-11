"""Human-in-the-loop tools for long-running deep agents (p. 193).

Deep agents "can pause execution, ask for user input, and resume once they get it". Two
LangGraph mechanisms make that possible, and both need a checkpointer to hold the paused
state:

- `ask_user` calls `interrupt()` itself: the run stops, the question surfaces to the
  application, and the human's answer becomes the tool's return value on resume.
- `publish_report` is an irreversible, outward-facing action. It is listed in
  `interrupt_on`, so Deep Agents' HumanInTheLoopMiddleware pauses *before* it runs and a human
  approves or rejects it (with feedback the agent can act on).
"""

from __future__ import annotations

from langchain.tools import tool
from langgraph.types import interrupt

from harness.workspace import WorkspaceBackend, WorkspaceViolation, normalize_virtual_path


@tool
def ask_user(question: str) -> str:
    """Ask the human ONE concise clarifying question and wait for the answer.

    Use only when the answer would materially change the work. The run pauses until the
    human replies, which may take minutes or days.
    """
    answer = interrupt({"type": "question", "question": question})
    return f"Human answer: {answer}"


def make_publish_tool(backend: WorkspaceBackend):
    """`publish_report(path)`: copy a finished report from /reports/ to /published/."""

    @tool
    def publish_report(path: str) -> str:
        """Publish a finished report (a /reports/*.md file) to /published/. Requires human approval."""
        try:
            virtual = normalize_virtual_path(path)
        except WorkspaceViolation as exc:
            return f"Error: {exc}"
        if not (virtual.startswith("/reports/") and virtual.endswith(".md")):
            return "Error: only /reports/*.md files can be published."
        source = backend.resolve(virtual)
        if not source.is_file():
            return f"Error: {virtual} does not exist."
        target = backend.resolve("/published/" + virtual.removeprefix("/reports/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        return f"Published {virtual} to /published/{virtual.removeprefix('/reports/')}."

    return publish_report
