"""Assemble the full Deep Agent harness: planning, subagents, disk-backed workspace,
system prompt, and security guardrails, behind one `DeepAgentHarness.run(task)` call.

Privilege narrows at every hop (user -> orchestrator -> subagent -> tool -> workspace):

| agent          | own tools  | file tools                    | may write    | may read             |
|----------------|------------|-------------------------------|--------------|----------------------|
| orchestrator   | (none)     | ls, read_file, write_file,    | /reports/,   | whole workspace      |
|                |            | edit_file, glob, grep         | /notes/      |                      |
| web-researcher | web_search | ls, read_file, write_file     | /research/   | /research/           |
| report-writer  | (none)     | ls, read_file, write_file,    | /reports/    | /research/, /reports/|
|                |            | edit_file, glob, grep         |              |                      |

Each limit is enforced twice: by Deep Agents' `FilesystemPermission` rules and by this
harness's `ToolPolicyMiddleware`, and the workspace backend itself cannot leave its root.
The default `general-purpose` subagent (which would inherit every tool) is disabled, and
`execute` (shell) and `delete` are excluded.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from deepagents import (
    FilesystemMiddleware,
    FilesystemPermission,
    GeneralPurposeSubagentProfile,
    HarnessProfile,
    create_deep_agent,
    register_harness_profile,
)
from langchain.agents.middleware import TodoListMiddleware
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, Interrupt

from harness.guardrails import (
    AuditLog,
    ToolPolicy,
    ToolPolicyMiddleware,
    UntrustedContentMiddleware,
    guard_output,
    sanitize_user_input,
)
from harness.prompts import (
    ORCHESTRATOR_PROMPT,
    RESEARCHER_DESCRIPTION,
    RESEARCHER_PROMPT,
    WRITER_DESCRIPTION,
    WRITER_PROMPT,
)
from harness.tools import web_search
from harness.tracing import LocalTracer
from harness.workspace import WorkspaceBackend

DEFAULT_WORKSPACE = Path(__file__).resolve().parent.parent / "workspace"
UNTRUSTED_TOOLS = {"web_search", "read_file", "grep", "task"}

# Least privilege at the harness level: no auto-added general-purpose subagent
# (it would inherit all of the orchestrator's tools), no shell `execute`, no `delete`.
register_harness_profile(
    "openai",
    HarnessProfile(
        general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),
        excluded_tools=frozenset({"execute", "delete"}),
    ),
)


def _perm(ops: list[str], paths: list[str], mode: str = "allow") -> FilesystemPermission:
    return FilesystemPermission(operations=ops, paths=paths, mode=mode)


ORCHESTRATOR_PERMISSIONS = [
    _perm(["write"], ["/reports/**", "/notes/**"]),
    _perm(["write"], ["/**"], "deny"),
    _perm(["read"], ["/**"]),
]
RESEARCHER_PERMISSIONS = [
    _perm(["read", "write"], ["/research/**"]),
    _perm(["read", "write"], ["/**"], "deny"),
]
WRITER_PERMISSIONS = [
    _perm(["write"], ["/reports/**"]),
    _perm(["read"], ["/research/**", "/reports/**"]),
    _perm(["read", "write"], ["/**"], "deny"),
]

TODO_TOOLS = {"write_todos"}
READ_TOOLS = {"ls", "read_file", "glob", "grep"}
WRITE_TOOLS = {"write_file", "edit_file"}


@dataclass
class RunResult:
    answer: str
    plan_updates: list[list[dict[str, Any]]]
    final_todos: list[dict[str, Any]]
    delegations: list[dict[str, str]]
    workspace_files: list[str]
    audit: AuditLog
    tracer: LocalTracer
    thread_id: str
    messages: list[Any] = field(repr=False, default_factory=list)
    interrupts: list[Interrupt] = field(default_factory=list)  # pending human input, if paused

    @property
    def paused(self) -> bool:
        return bool(self.interrupts)


class DeepAgentHarness:
    """Application-layer harness around `create_deep_agent`."""

    def __init__(
        self,
        model: Any,
        workspace: str | Path = DEFAULT_WORKSPACE,
        recursion_limit: int = 200,
        extra_subagents: list[dict[str, Any]] | None = None,
        extra_tools: list[Any] | None = None,
        extra_instructions: str = "",
        interrupt_on: dict[str, Any] | None = None,
        checkpointer: BaseCheckpointSaver | None = None,
    ) -> None:
        """
        Args:
            extra_tools: orchestrator tools (e.g. `ask_user`, `publish_report`); they are added to
                its policy allowlist. Subagents never inherit them.
            extra_instructions: appended to the orchestrator system prompt.
            interrupt_on: tools that need human approval before they run (HumanInTheLoopMiddleware).
            checkpointer: where paused/finished threads live. Defaults to memory; pass a
                SQLite/Postgres saver to resume a thread from another process, hours later.
        """
        self.backend = WorkspaceBackend(workspace)
        self.workspace = self.backend.root
        self.audit = AuditLog()
        self.recursion_limit = recursion_limit
        self.checkpointer = checkpointer or InMemorySaver()
        extra_tools = list(extra_tools or [])
        extra_tool_names = {t.name for t in extra_tools}

        def guards(name: str, policy: ToolPolicy) -> list[Any]:
            # Policy wraps outermost: a denied call never reaches the tool.
            return [
                ToolPolicyMiddleware(name, policy, self.audit),
                UntrustedContentMiddleware(name, self.audit, UNTRUSTED_TOOLS),
            ]

        researcher = {
            "name": "web-researcher",
            "description": RESEARCHER_DESCRIPTION,
            "system_prompt": RESEARCHER_PROMPT,
            "tools": [web_search],  # replaces, never extends, the parent's tools
            "permissions": RESEARCHER_PERMISSIONS,
            "middleware": [
                FilesystemMiddleware(
                    backend=self.backend,
                    tools=["ls", "read_file", "write_file"],
                    permissions=RESEARCHER_PERMISSIONS,
                ),
                *guards(
                    "web-researcher",
                    ToolPolicy(
                        allowed_tools={"web_search", "ls", "read_file", "write_file"} | TODO_TOOLS,
                        write_paths=["/research/*"],
                    ),
                ),
            ],
        }
        writer = {
            "name": "report-writer",
            "description": WRITER_DESCRIPTION,
            "system_prompt": WRITER_PROMPT,
            "tools": [],
            "permissions": WRITER_PERMISSIONS,
            "middleware": guards(
                "report-writer",
                ToolPolicy(allowed_tools=READ_TOOLS | WRITE_TOOLS | TODO_TOOLS, write_paths=["/reports/*"]),
            ),
        }
        subagents = [researcher, writer, *(extra_subagents or [])]

        self.agent = create_deep_agent(
            model=model,
            tools=extra_tools,
            system_prompt=ORCHESTRATOR_PROMPT + (f"\n{extra_instructions}" if extra_instructions else ""),
            subagents=subagents,
            interrupt_on=interrupt_on,
            backend=self.backend,
            permissions=ORCHESTRATOR_PERMISSIONS,
            middleware=[
                TodoListMiddleware(),  # write_todos: opt-in since deepagents 0.7
                *guards(
                    "orchestrator",
                    ToolPolicy(
                        allowed_tools=READ_TOOLS | WRITE_TOOLS | TODO_TOOLS | {"task"} | extra_tool_names,
                        write_paths=["/reports/*", "/notes/*"],
                        allowed_subagents={s["name"] for s in subagents},
                    ),
                ),
            ],
            checkpointer=self.checkpointer,
            name="orchestrator",
        )

    def run(
        self,
        task: str,
        thread_id: str | None = None,
        tracer: LocalTracer | None = None,
        on_event: Callable[[dict], None] | None = None,
    ) -> RunResult:
        """Start a long-horizon task. Returns when it finishes or pauses for human input."""
        task = sanitize_user_input(task)
        self.audit.record("user", "input", "allow", detail=task[:200])
        thread_id = thread_id or uuid.uuid4().hex[:12]
        return self._drive({"messages": [{"role": "user", "content": task}]}, thread_id, tracer, on_event)

    def resume(
        self,
        thread_id: str,
        answers: dict[str, Any],
        tracer: LocalTracer | None = None,
        on_event: Callable[[dict], None] | None = None,
    ) -> RunResult:
        """Continue a paused thread. `answers` maps each pending interrupt id to its answer."""
        self.audit.record("user", "input", "allow", detail=f"resume {thread_id}: {str(answers)[:160]}")
        return self._drive(Command(resume=answers), thread_id, tracer, on_event)

    def pending(self, thread_id: str) -> RunResult:
        """Load a thread's saved state (e.g. after a restart) without running anything."""
        return self._result(thread_id, LocalTracer())

    def _config(self, thread_id: str, tracer: LocalTracer) -> dict[str, Any]:
        return {
            "configurable": {"thread_id": thread_id},
            "callbacks": [tracer],
            "recursion_limit": self.recursion_limit,
        }

    def _drive(self, payload: Any, thread_id: str, tracer: LocalTracer | None, on_event: Any) -> RunResult:
        tracer = tracer or LocalTracer()
        config = self._config(thread_id, tracer)
        if on_event:  # stream node-by-node progress, as a long-running agent should
            for update in self.agent.stream(payload, config=config, stream_mode="updates"):
                on_event(update)
        else:
            self.agent.invoke(payload, config=config)
        return self._result(thread_id, tracer)

    def _result(self, thread_id: str, tracer: LocalTracer) -> RunResult:
        snapshot = self.agent.get_state({"configurable": {"thread_id": thread_id}})
        values = snapshot.values or {}
        messages = values.get("messages", [])
        plan_updates: list[list[dict[str, Any]]] = []
        delegations: list[dict[str, str]] = []
        for message in messages:
            for call in getattr(message, "tool_calls", None) or []:
                if call["name"] == "write_todos":
                    plan_updates.append(call["args"].get("todos", []))
                elif call["name"] == "task":
                    delegations.append(
                        {
                            "subagent": call["args"].get("subagent_type", "?"),
                            "brief": call["args"].get("description", "")[:160],
                        }
                    )
        interrupts = list(snapshot.interrupts or [])
        answer = "" if interrupts or not messages else str(messages[-1].text)
        return RunResult(
            answer=guard_output(answer, self.audit),
            plan_updates=plan_updates,
            final_todos=values.get("todos", []),
            delegations=delegations,
            workspace_files=self.list_workspace(),
            audit=self.audit,
            tracer=tracer,
            thread_id=thread_id,
            messages=messages,
            interrupts=interrupts,
        )

    def list_workspace(self) -> list[str]:
        return sorted(
            "/" + p.relative_to(self.workspace).as_posix() for p in self.workspace.rglob("*") if p.is_file()
        )
