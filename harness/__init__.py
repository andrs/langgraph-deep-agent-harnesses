"""A production-structured Deep Agent harness built on `deepagents.create_deep_agent`.

Modules:
- `workspace`  - a filesystem backend locked to one directory on disk (path-traversal safe).
- `guardrails` - input/output boundaries, untrusted-content labelling, tool authorization.
- `tracing`    - a local, file-based tracer (stand-in for LangSmith).
- `prompts`    - the orchestrator and subagent system prompts.
- `tools`      - the web search tool (Tavily, with an offline fallback).
- `agent`      - assembles everything into `DeepAgentHarness`.

Import from the submodules directly (e.g. `from harness.agent import DeepAgentHarness`);
this package file stays import-free so `models.py` can load `harness.tracing` without cycles.
"""
