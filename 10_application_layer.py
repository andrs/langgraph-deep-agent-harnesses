"""Innovation at the application layer (p. 194): Agent = Model + Harness.

Same model, same task, same tools, three layers around the model:

1. Framework building block: you assemble everything yourself: all reports pasted into
   one prompt, one model call. (Possible only because we can fetch every report up front
   and they fit in one context window.)
2. Runtime (shallow agent): `create_agent` manages the ReAct execution loop; every
   observation accumulates in one context.
3. Harness (deep agent): `create_deep_agent` with planning, an analyst subagent whose
   context is thrown away after each chain segment, and a filesystem for findings.

The scoreboard compares accuracy against the known answer, model calls, the peak context of
the agent that answers, the peak context anywhere, and total input tokens. The point isn't
that one layer always wins. It's that the layer, not the model, decides how the work
scales.

    uv run python 10_application_layer.py          # 16 linked reports
    uv run python 10_application_layer.py 24       # a longer horizon
"""

import sys

from harness.architectures import build_deep_agent, build_shallow_agent, run_single_call
from harness.corpus import build_corpus, ground_truth, make_read_report, score, task_prompt
from harness.metrics import ContextMeter
from models import model

N = int(sys.argv[1]) if len(sys.argv) > 1 else 16
corpus = build_corpus(N)
truth = ground_truth(corpus.incidents)
task = task_prompt(corpus)
rows = []

# 1. Framework building block -------------------------------------------------
print(f"[1/3] Framework building block: one call with all {N} reports in the prompt...", flush=True)
meter = ContextMeter(main_agent="model")
answer = run_single_call(model, corpus.reports, task, callbacks=[meter])
rows.append(("1 framework (one call)", meter, "model", score(answer, truth)))

# 2. Runtime: shallow ReAct loop ----------------------------------------------
print("[2/3] Runtime: shallow ReAct loop with read_report...", flush=True)
meter = ContextMeter(main_agent="shallow")
shallow = build_shallow_agent(model, [make_read_report(corpus.reports)])
result = shallow.invoke(
    {"messages": [{"role": "user", "content": task}]},
    config={"callbacks": [meter], "recursion_limit": 4 * N + 20},
)
rows.append(("2 runtime (ReAct loop)", meter, "shallow", score(str(result["messages"][-1].text), truth)))

# 3. Harness: deep agent ------------------------------------------------------
print("[3/3] Harness: deep agent (plan + analyst subagents + filesystem)...", flush=True)
meter = ContextMeter(main_agent="orchestrator")
deep = build_deep_agent(model, make_read_report(corpus.reports, verbose=False))
result = deep.invoke(
    {"messages": [{"role": "user", "content": task}]},
    config={"callbacks": [meter], "recursion_limit": 300},
)
deep_meter = meter
rows.append(("3 harness (deep agent)", meter, "orchestrator", score(str(result["messages"][-1].text), truth)))

# Scoreboard ------------------------------------------------------------------
print(f"\n=== Agent = Model + Harness: same model, {N} linked reports ===")
print(f"{'layer':<24} {'score':>6} {'calls':>6} {'answering-agent peak':>21} {'peak anywhere':>14} {'total input':>12} {'sec':>6}")
for label, m, main, graded in rows:
    print(
        f"{label:<24} {graded['score']:>6} {len(m.calls):>6} {m.peak(main):>21,} {m.peak():>14,} "
        f"{m.total_input():>12,} {m.seconds():>6.0f}"
    )

print("\nScore detail:")
for label, _, _, graded in rows:
    print(f"  {label:<24} {graded}")

print("\n" + deep_meter.chart(None, title="Deep agent: context size per model call, by agent"))
plan_updates = sum(
    1 for msg in result["messages"] for call in (getattr(msg, "tool_calls", None) or []) if call["name"] == "write_todos"
)
delegations = sum(
    1 for msg in result["messages"] for call in (getattr(msg, "tool_calls", None) or []) if call["name"] == "task"
)
print(f"\nDeep agent: {plan_updates} plan updates, {delegations} subagent delegations, "
      f"findings files: {sorted(p for p in result.get('files', {}) if p.startswith('/findings/'))}")

# How to read the scoreboard -------------------------------------------------
(_, one, _, _), (_, react, _, _), (_, harness_m, _, _) = rows
print("\nHow to read this:")
print(f"- The answering agent's context: ReAct loop peaked at {react.peak('shallow'):,} tokens and keeps growing with "
      f"the horizon; the orchestrator peaked at {harness_m.peak('orchestrator'):,} because analysts absorb the raw "
      f"reports in contexts that are thrown away (the sawtooth above).")
print(f"- Cost: ReAct re-sends its whole history every step ({react.total_input():,} input tokens); the harness "
      f"spent {harness_m.total_input():,} and pays coordination overhead in calls and latency.")
print(f"- One call ({one.total_input():,} tokens) is cheapest *here* only because every report could be fetched up "
      "front and fits in one prompt. Real long-horizon work (discovering the next step from the last one, "
      "or more material than a context window holds) doesn't allow that.")
print("- Same model in all three rows. What changed is the harness: that is innovation at the application layer.")
