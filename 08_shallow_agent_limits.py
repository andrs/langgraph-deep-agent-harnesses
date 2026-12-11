"""Shallow agents and their limitations (p. 192).

A plain ReAct loop (decide -> call a tool -> append the observation -> repeat) runs the same
audit task at growing horizons: 4, 8, then 16 incident reports. The reports form a linked
chain (each names the next), so the work is sequential, like research where each result
decides the next step. Nothing ever leaves the loop's context, so every model call re-sends
everything read so far. We measure:

- context size per model call (the book's Figure 7.4, "context accumulation")
- total input tokens, the cost proxy: each call re-sends a longer history, so total cost
  grows roughly quadratically with the horizon (4x the reports ~ 13x the tokens)
- accuracy against a known correct answer. A strong model often still scores well at these
  sizes; cost, latency and the context ceiling are what hit first. Push the horizon
  (e.g. 4,16,48) to see how far it holds.

Short horizons are where a shallow agent shines, and that's the point too: don't
over-engineer a task that only needs a few iterations.

    uv run python 08_shallow_agent_limits.py               # horizons 4,8,16
    uv run python 08_shallow_agent_limits.py 4,8,16,32     # push further (more tokens)
"""

import sys

from harness.architectures import build_shallow_agent
from harness.corpus import build_corpus, ground_truth, make_read_report, score, task_prompt
from harness.metrics import ContextMeter
from models import model

HORIZONS = [int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else "4,8,16").split(",")]

rows = []
meters = {}
for n in HORIZONS:
    corpus = build_corpus(n)
    agent = build_shallow_agent(model, [make_read_report(corpus.reports)])
    meter = ContextMeter(main_agent="shallow")
    print(f"Running shallow ReAct agent on {n} reports...", flush=True)
    result = agent.invoke(
        {"messages": [{"role": "user", "content": task_prompt(corpus)}]},
        config={"callbacks": [meter], "recursion_limit": 4 * n + 20},
    )
    graded = score(str(result["messages"][-1].text), ground_truth(corpus.incidents))
    meters[n] = meter
    rows.append((n, len(meter.calls), meter.peak(), meter.total_input(), meter.seconds(), graded))

print("\n=== Shallow agent vs. task horizon ===")
print(f"{'reports':>7} {'model calls':>11} {'peak context':>13} {'total input tok':>16} {'seconds':>8} {'score':>6}")
for n, calls, peak, total, secs, graded in rows:
    print(f"{n:>7} {calls:>11} {peak:>13,} {total:>16,} {secs:>8.1f} {graded['score']:>6}")

base_n, base_total = rows[0][0], rows[0][3] or 1
print("\nGrowth relative to the shortest horizon:")
for n, _, peak, total, _, _ in rows[1:]:
    print(f"  {n // base_n}x the work -> {total / base_total:.1f}x the input tokens, {peak / (rows[0][2] or 1):.1f}x the peak context")

longest = HORIZONS[-1]
print("\n" + meters[longest].chart("shallow", title=f"Context accumulation, {longest} reports (Figure 7.4)"))

print("\nScore detail (SEV1 set F1, confirmed-root-cause accuracy, per-service count accuracy):")
for n, *_, graded in rows:
    print(f"  {n:>3} reports: {graded}")
