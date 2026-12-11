"""Deep Agents (p. 193): long-running work that can pause, ask a human, and resume.

A deep research agent takes a deliberately broad request. Along the way it:

1. asks you ONE clarifying question (`ask_user` -> the run pauses until you answer),
2. plans, delegates research to subagents, and writes the report to the workspace,
3. asks your approval before publishing (`publish_report` is gated by `interrupt_on`);
   reject it with feedback and it revises and asks again.

Every step is checkpointed to SQLite (state/checkpoints.sqlite), so a paused run survives the
process: type `pause` at any prompt (or use --pause-at-first) and resume it later, even
from another terminal or the next day, with --resume <thread-id>.

    uv run python 09_long_running_agent.py                       # interactive
    uv run python 09_long_running_agent.py "your broad request"
    uv run python 09_long_running_agent.py --auto                # scripted human (demo/CI)
    uv run python 09_long_running_agent.py --auto --pause-at-first
    uv run python 09_long_running_agent.py --resume <thread-id> [--auto]
"""

import argparse
import sqlite3
import uuid
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from harness.agent import DeepAgentHarness
from harness.hitl import ask_user, make_publish_tool
from harness.workspace import WorkspaceBackend
from models import model

STATE_DIR = Path(__file__).resolve().parent / "state"
WORKSPACE = Path(__file__).resolve().parent / "workspace"

LONG_RUNNING_RULES = """\
## Working with the human (this run may last hours and pause between steps)
- If the request is broad or ambiguous, call ask_user ONCE, before planning, with the single
  question whose answer would most change the report. Do not ask anything else unless blocked.
- When the report is written and verified, call publish_report with its /reports/ path.
  Publishing needs human approval. If it is rejected, apply the feedback to the report
  (edit_file), re-verify, and call publish_report again.
- Finish with one line: the published path.
"""

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("request", nargs="?", default="Write me a briefing on agent harnesses.")
parser.add_argument("--resume", metavar="THREAD_ID", help="continue a paused thread")
parser.add_argument("--auto", action="store_true", help="answer prompts with a scripted human")
parser.add_argument("--pause-at-first", action="store_true", help="exit at the first pause (shows durability)")
args = parser.parse_args()

# --- the harness: same guardrails as 06, plus HITL tools and a durable checkpointer --------
STATE_DIR.mkdir(exist_ok=True)
checkpointer = SqliteSaver(sqlite3.connect(STATE_DIR / "checkpoints.sqlite", check_same_thread=False))
backend = WorkspaceBackend(WORKSPACE)
harness = DeepAgentHarness(
    model=model,
    workspace=WORKSPACE,
    checkpointer=checkpointer,
    extra_tools=[ask_user, make_publish_tool(backend)],
    extra_instructions=LONG_RUNNING_RULES,
    interrupt_on={"publish_report": {"allowed_decisions": ["approve", "reject"]}},
)


# --- progress: a long-running agent should show what it is doing -------------------------
def show_progress(update: dict) -> None:
    for node, change in update.items():
        if node == "__interrupt__" or not isinstance(change, dict):
            continue
        for msg in change.get("messages", []) or []:
            for call in getattr(msg, "tool_calls", None) or []:
                a = call["args"]
                if call["name"] == "write_todos":
                    done = sum(t.get("status") == "completed" for t in a.get("todos", []))
                    now = next((t["content"] for t in a.get("todos", []) if t.get("status") == "in_progress"), "-")
                    print(f"  [plan {done}/{len(a.get('todos', []))}] now: {now}")
                elif call["name"] == "task":
                    print(f"  -> delegate to {a.get('subagent_type')}: {a.get('description', '')[:90]}")
                else:
                    target = a.get("file_path") or a.get("path") or a.get("question") or ""
                    print(f"  -> {call['name']}({str(target)[:80]})")


# --- the human side of each pause ---------------------------------------------------------
auto_rejected = False


def answer(interrupt_value: dict) -> object | None:
    """Return the resume value for one interrupt, or None to pause the run."""
    global auto_rejected
    if interrupt_value.get("type") == "question":
        print(f"\n?? Agent asks: {interrupt_value['question']}")
        if args.auto:
            reply = ("Audience: engineering leads deciding whether to adopt a deep-agent framework. "
                     "Focus on planning, subagents, filesystem context and security trade-offs; one page.")
            print(f"   (auto) {reply}")
            return reply
        reply = input("   your answer (or 'pause'): ").strip()
        return None if reply.lower() == "pause" else reply

    decisions = []
    for action in interrupt_value.get("action_requests", []):
        path = action["args"].get("path", "")
        print(f"\n!! Approval needed: {action['name']}({path})")
        try:
            preview = backend.read(path).file_data["content"].splitlines()[:12]
            print("   " + "\n   ".join(preview) + "\n   ...")
        except Exception:  # noqa: BLE001
            print("   (report preview unavailable)")
        if args.auto:
            if not auto_rejected:
                auto_rejected = True
                feedback = "Add a 'Risks and mitigations' section with at least three bullets."
                print(f"   (auto) reject: {feedback}")
                decisions.append({"type": "reject", "message": feedback})
            else:
                print("   (auto) approve")
                decisions.append({"type": "approve"})
            continue
        choice = input("   [a]pprove / [r]eject with feedback / 'pause': ").strip()
        if choice.lower() == "pause":
            return None
        if choice.lower().startswith("a"):
            decisions.append({"type": "approve"})
        else:
            feedback = choice[1:].strip(" :") if choice.lower().startswith("r") else choice
            decisions.append({"type": "reject", "message": feedback or input("   feedback: ")})
    return {"decisions": decisions}


# --- drive the thread until it finishes or the human pauses it ----------------------------
if args.resume:
    thread_id = args.resume
    result = harness.pending(thread_id)
    if not result.messages:
        raise SystemExit(f"No saved thread {thread_id!r} in {STATE_DIR / 'checkpoints.sqlite'}")
    print(f"Resuming thread {thread_id} from {STATE_DIR / 'checkpoints.sqlite'}")
else:
    thread_id = uuid.uuid4().hex[:12]
    print(f"Thread {thread_id}: {args.request}")
    result = harness.run(args.request, thread_id=thread_id, on_event=show_progress)

first_pause = True
while result.paused:
    if args.pause_at_first and first_pause and not args.resume:
        print(f"\n|| Paused (state saved). Resume any time with:\n"
              f"   uv run python 09_long_running_agent.py --resume {thread_id}{' --auto' if args.auto else ''}")
        raise SystemExit(0)
    first_pause = False
    answers = {}
    for intr in result.interrupts:
        value = answer(intr.value)
        if value is None:
            print(f"\n|| Paused (state saved). Resume with: uv run python 09_long_running_agent.py --resume {thread_id}")
            raise SystemExit(0)
        answers[intr.id] = value
    result = harness.resume(thread_id, answers, on_event=show_progress)

print("\n=== Done ===")
print(result.answer)
print(f"\nPlan updates: {len(result.plan_updates)}, delegations: {len(result.delegations)}")
print("Workspace:", ", ".join(result.workspace_files))
