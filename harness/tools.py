"""External tools. Only subagents get these; the orchestrator has none of its own."""

from __future__ import annotations

import os

from langchain.tools import tool

# Used when TAVILY_API_KEY is not set, so the examples still run offline.
OFFLINE_CORPUS = [
    {
        "title": "Deep Agents overview (offline corpus)",
        "url": "https://docs.langchain.com/oss/python/deepagents/overview",
        "content": "Deep Agents is an agent harness built on LangGraph. create_deep_agent adds a "
        "planning tool (write_todos), a virtual filesystem, subagents via the task tool, "
        "and a detailed base system prompt.",
    },
    {
        "title": "Context engineering with filesystems (offline corpus)",
        "url": "https://blog.langchain.com/how-agents-can-use-filesystems-for-context-engineering/",
        "content": "Agents can write intermediate results to files and read back only what they "
        "need, which keeps the context window small on long-horizon tasks.",
    },
    {
        "title": "OWASP Top 10 for Agentic Applications 2026 (offline corpus)",
        "url": "https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/",
        "content": "ASI01 Agent Goal Hijack covers untrusted content changing an agent's objective, "
        "for example indirect prompt injection in retrieved documents.",
    },
]


def _offline_search(query: str, max_results: int) -> list[dict]:
    words = {w for w in query.lower().split() if len(w) > 3}
    scored = sorted(
        OFFLINE_CORPUS,
        key=lambda d: -sum(w in (d["title"] + d["content"]).lower() for w in words),
    )
    return scored[:max_results]


@tool
def web_search(query: str, max_results: int = 4) -> str:
    """Search the web for a short query. Returns titles, URLs and text snippets."""
    max_results = max(1, min(int(max_results), 5))
    print(f">> [web-researcher] web_search(query={query!r})")
    if os.getenv("TAVILY_API_KEY"):
        from langchain_tavily import TavilySearch

        raw = TavilySearch(max_results=max_results, topic="general").invoke({"query": query})
        results = raw.get("results", []) if isinstance(raw, dict) else []
    else:
        results = _offline_search(query, max_results)
    if not results:
        return "No results."
    # Compact output keeps the subagent's context small (context engineering).
    return "\n\n".join(
        f"[{i}] {r.get('title', '').strip()}\nURL: {r.get('url', '')}\n{(r.get('content') or '').strip()[:700]}"
        for i, r in enumerate(results, 1)
    )
