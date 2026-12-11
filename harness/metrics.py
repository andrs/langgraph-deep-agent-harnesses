"""Measure context accumulation: the input-token size of every model call, per agent.

Each model call re-sends the whole conversation, so `input_tokens` of call N is the size
of the agent's context window at step N. In a shallow ReAct loop it only grows; in a deep
agent the orchestrator stays small because subagents absorb raw tool output in their own,
short-lived contexts (context accumulation vs. context isolation).
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from langchain_core.callbacks import BaseCallbackHandler


@dataclass
class ModelCall:
    agent: str
    input_tokens: int
    output_tokens: int
    cached_tokens: int


class ContextMeter(BaseCallbackHandler):
    """Callback that records one `ModelCall` per chat-model invocation."""

    raise_error = False
    run_inline = True

    def __init__(self, main_agent: str = "main") -> None:
        self.main_agent = main_agent
        self.calls: list[ModelCall] = []
        self._agent_by_run: dict[str, str] = {}
        self.started = time.time()
        self.ended: float | None = None

    def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kwargs):  # noqa: ANN001
        # Deep Agents tags subagent model calls with lc_agent_name; the main agent's calls are untagged
        # (or tagged with the main agent's own name).
        name = (metadata or {}).get("lc_agent_name") or self.main_agent
        self._agent_by_run[str(run_id)] = name

    def on_llm_end(self, response, *, run_id, **kwargs):  # noqa: ANN001
        agent = self._agent_by_run.pop(str(run_id), self.main_agent)
        for gens in response.generations:
            for gen in gens:
                usage = getattr(getattr(gen, "message", None), "usage_metadata", None) or {}
                details = usage.get("input_token_details") or {}
                self.calls.append(
                    ModelCall(agent, usage.get("input_tokens", 0), usage.get("output_tokens", 0), details.get("cache_read", 0))
                )
        self.ended = time.time()

    # -- summaries ----------------------------------------------------------
    def agents(self) -> list[str]:
        seen: list[str] = []
        for c in self.calls:
            if c.agent not in seen:
                seen.append(c.agent)
        return seen

    def for_agent(self, agent: str | None) -> list[ModelCall]:
        return [c for c in self.calls if agent is None or c.agent == agent]

    def peak(self, agent: str | None = None) -> int:
        return max((c.input_tokens for c in self.for_agent(agent)), default=0)

    def total_input(self) -> int:
        return sum(c.input_tokens for c in self.calls)

    def total_output(self) -> int:
        return sum(c.output_tokens for c in self.calls)

    def seconds(self) -> float:
        return (self.ended or time.time()) - self.started

    def chart(self, agent: str | None = None, width: int = 48, title: str | None = None) -> str:
        """ASCII bar chart of context size per model call (context accumulation)."""
        calls = self.for_agent(agent)
        if not calls:
            return "(no model calls)"
        top = max(c.input_tokens for c in calls) or 1
        lines = [title or f"Context size per model call ({agent or 'all agents'})"]
        for i, c in enumerate(calls, 1):
            bar = "█" * max(1, round(width * c.input_tokens / top))
            who = "" if agent else f" {c.agent[:14]:<14}"
            lines.append(f"  call {i:>2}{who} {bar} {c.input_tokens:,}")
        return "\n".join(lines)
