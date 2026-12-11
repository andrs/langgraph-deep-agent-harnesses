"""A local, file-based tracer: a stand-in for LangSmith that needs no account or network.

It is a LangChain callback handler, the same hook LangSmith uses. It records every
model call, tool call and subagent run (with parent/child links, timings and token usage)
to `traces/<timestamp>.jsonl` and can print the run as a tree:

    agent (12.4s)
    ├─ llm ChatOpenAI (2.1s, 1840 tok)
    ├─ tool write_todos (0.0s)
    ├─ tool task (6.3s)               <- a subagent run
    │  ├─ llm ChatOpenAI (1.2s, 900 tok)
    │  └─ tool web_search (0.8s)
    ...

Enable it for any script by setting `LOCAL_TRACING=true` in `.env` (see `models.py`),
or pass a `LocalTracer()` in `config={"callbacks": [...]}` yourself.
"""

from __future__ import annotations

import atexit
import json
import time
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler

TRACE_DIR = Path(__file__).resolve().parent.parent / "traces"
_PREVIEW = 240


def _preview(value: Any) -> str:
    try:
        text = value if isinstance(value, str) else json.dumps(value, default=str)
    except Exception:  # noqa: BLE001
        text = repr(value)
    text = " ".join(text.split())
    return text if len(text) <= _PREVIEW else text[: _PREVIEW - 3] + "..."


@dataclass
class Run:
    id: str
    parent_id: str | None
    kind: str  # "chain" | "llm" | "tool"
    name: str
    start: float
    end: float | None = None
    inputs: str = ""
    outputs: str = ""
    error: str | None = None
    tokens: int = 0
    children: list[str] = field(default_factory=list)


class LocalTracer(BaseCallbackHandler):
    """Collect a run tree in memory and persist it as JSON lines."""

    raise_error = False
    run_inline = True  # keep parent/child order deterministic

    def __init__(self, trace_dir: Path | str = TRACE_DIR) -> None:
        self.runs: dict[str, Run] = {}
        self.roots: list[str] = []
        self.trace_dir = Path(trace_dir)
        self.path: Path | None = None

    # -- bookkeeping -------------------------------------------------------
    def _start(self, run_id: UUID, parent_run_id: UUID | None, kind: str, name: str, inputs: Any) -> None:
        rid, pid = str(run_id), str(parent_run_id) if parent_run_id else None
        self.runs[rid] = Run(rid, pid, kind, name, time.time(), inputs=_preview(inputs))
        if pid and pid in self.runs:
            self.runs[pid].children.append(rid)
        else:
            self.roots.append(rid)

    def _end(self, run_id: UUID, outputs: Any = None, error: BaseException | None = None, tokens: int = 0) -> None:
        run = self.runs.get(str(run_id))
        if run is None:
            return
        run.end = time.time()
        run.outputs = _preview(outputs) if outputs is not None else ""
        run.error = repr(error) if error else None
        run.tokens = tokens

    # -- chains (graph, nodes, subagents) ----------------------------------
    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, **kwargs):  # noqa: ANN001
        name = kwargs.get("name") or (serialized or {}).get("name") or "chain"
        self._start(run_id, parent_run_id, "chain", name, inputs)

    def on_chain_end(self, outputs, *, run_id, **kwargs):  # noqa: ANN001
        self._end(run_id, outputs if not isinstance(outputs, dict) else list(outputs))

    def on_chain_error(self, error, *, run_id, **kwargs):  # noqa: ANN001
        self._end(run_id, error=error)

    # -- models ------------------------------------------------------------
    def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, **kwargs):  # noqa: ANN001
        name = kwargs.get("name") or (serialized or {}).get("name") or "chat_model"
        last = messages[0][-1] if messages and messages[0] else None
        self._start(run_id, parent_run_id, "llm", name, getattr(last, "content", ""))

    def on_llm_start(self, serialized, prompts, *, run_id, parent_run_id=None, **kwargs):  # noqa: ANN001
        self._start(run_id, parent_run_id, "llm", (serialized or {}).get("name", "llm"), prompts)

    def on_llm_end(self, response, *, run_id, **kwargs):  # noqa: ANN001
        tokens, text = 0, ""
        for gens in response.generations:
            for gen in gens:
                msg = getattr(gen, "message", None)
                usage = getattr(msg, "usage_metadata", None) or {}
                tokens += usage.get("total_tokens", 0)
                calls = [c["name"] for c in (getattr(msg, "tool_calls", None) or [])]
                text = f"tool_calls={calls}" if calls else (getattr(gen, "text", "") or "")
        self._end(run_id, text, tokens=tokens)

    def on_llm_error(self, error, *, run_id, **kwargs):  # noqa: ANN001
        self._end(run_id, error=error)

    # -- tools -------------------------------------------------------------
    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, **kwargs):  # noqa: ANN001
        name = kwargs.get("name") or (serialized or {}).get("name") or "tool"
        self._start(run_id, parent_run_id, "tool", name, kwargs.get("inputs") or input_str)

    def on_tool_end(self, output, *, run_id, **kwargs):  # noqa: ANN001
        self._end(run_id, getattr(output, "content", output))

    def on_tool_error(self, error, *, run_id, **kwargs):  # noqa: ANN001
        self._end(run_id, error=error)

    # -- reporting ---------------------------------------------------------
    def save(self) -> Path | None:
        if not self.runs:
            return None
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        if self.path is None:
            self.path = self.trace_dir / f"{datetime.now():%Y%m%d-%H%M%S}-{id(self) % 10000:04d}.jsonl"
        with self.path.open("w", encoding="utf-8") as fh:
            for run in self.runs.values():
                fh.write(json.dumps(asdict(run)) + "\n")
        return self.path

    def stats(self) -> dict[str, int]:
        kinds = [r.kind for r in self.runs.values()]
        return {
            "llm_calls": kinds.count("llm"),
            "tool_calls": kinds.count("tool"),
            "subagent_runs": sum(1 for r in self.runs.values() if r.kind == "tool" and r.name == "task"),
            "total_tokens": sum(r.tokens for r in self.runs.values()),
            "errors": sum(1 for r in self.runs.values() if r.error),
        }

    def render_tree(self) -> str:
        """Show the root graph runs plus every model and tool call, nested by causality."""
        lines: list[str] = []

        def visible_children(rid: str) -> list[str]:
            out: list[str] = []
            for cid in self.runs[rid].children:
                child = self.runs[cid]
                if child.kind in {"llm", "tool"}:
                    out.append(cid)
                else:  # flatten LangGraph's internal node/chain runs
                    out.extend(visible_children(cid))
            return out

        def label(run: Run) -> str:
            dur = f"{(run.end or time.time()) - run.start:.1f}s"
            extra = f", {run.tokens} tok" if run.tokens else ""
            err = "  !! " + run.error[:80] if run.error else ""
            tag = {"llm": "llm ", "tool": "tool ", "chain": ""}[run.kind]
            hint = ""
            if run.kind == "tool":
                hint = f"  {run.inputs[:90]}"
            return f"{tag}{run.name} ({dur}{extra}){err}{hint}"

        def walk(rid: str, prefix: str, last: bool) -> None:
            run = self.runs[rid]
            lines.append(f"{prefix}{'└─ ' if last else '├─ '}{label(run)}")
            kids = visible_children(rid)
            for i, cid in enumerate(kids):
                walk(cid, prefix + ("   " if last else "│  "), i == len(kids) - 1)

        for rid in self.roots:
            run = self.runs[rid]
            lines.append(label(run))
            kids = visible_children(rid)
            for i, cid in enumerate(kids):
                walk(cid, "", i == len(kids) - 1)
        return "\n".join(lines)

    def report(self) -> str:
        path = self.save()
        s = self.stats()
        return (
            f"{self.render_tree()}\n\n"
            f"[trace] {s['llm_calls']} model calls, {s['tool_calls']} tool calls, "
            f"{s['subagent_runs']} subagent runs, {s['total_tokens']} tokens, {s['errors']} errors"
            + (f"\n[trace] saved to {path}" if path else "")
        )


_tracer_var: ContextVar[LocalTracer | None] = ContextVar("local_tracer", default=None)
_global_tracer: LocalTracer | None = None


def enable_local_tracing() -> LocalTracer:
    """Attach one `LocalTracer` to every LangChain run in this process (like LANGSMITH_TRACING)."""
    global _global_tracer
    if _global_tracer is not None:
        return _global_tracer
    from langchain_core.tracers.context import register_configure_hook

    _global_tracer = LocalTracer()
    _tracer_var.set(_global_tracer)
    register_configure_hook(_tracer_var, inheritable=True)
    atexit.register(lambda: _global_tracer.runs and print("\n===== Local trace =====\n" + _global_tracer.report()))
    return _global_tracer
