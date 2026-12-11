"""A synthetic, deterministic corpus of incident reports with a known correct answer.

Used by 08 and 10 to compare agent architectures on the same long-horizon task with an
objective score. Each report is mostly log noise (as real postmortems are), and the facts
that matter are buried in prose with deliberate traps:

- a report may be triaged SEV1 and later downgraded (the FINAL severity counts)
- a report may name a *suspected* cause early and a different *confirmed* cause later

Reading every report carefully is required; skimming the first lines is not enough.

The reports form a linked investigation: each one names the next report to read, and the
IDs are random, so an agent can only discover report k+1 by reading report k. That makes
the work inherently sequential, like real research where each result decides the next
step, and it is what makes context pile up in a shallow loop.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass

from langchain.tools import tool

SERVICES = ["payments", "search", "auth", "checkout"]
ROOT_CAUSES = ["config change", "capacity", "dependency outage", "bad deploy", "certificate expiry"]
TARGET_SERVICE = "payments"

_HOSTS = ["api-1", "api-2", "worker-3", "db-primary", "edge-7", "cache-2"]
_LOG_MSGS = [
    "GET /v2/orders 200 in {ms}ms",
    "retrying upstream call attempt={n}",
    "connection pool size={n} active={m}",
    "gc pause {ms}ms heap={n}MB",
    "healthcheck ok latency={ms}ms",
    "queue depth={n} consumers={m}",
    "cache miss ratio=0.{n}",
    "POST /v2/charge 502 upstream_timeout after {ms}ms",
    "feature flag evaluated flag=checkout_v{n} value=true",
    "rate limiter tokens={n} refill={m}/s",
]


@dataclass(frozen=True)
class Incident:
    id: str
    service: str
    initial_severity: str
    final_severity: str
    suspected_cause: str
    root_cause: str


def _logs(rng: random.Random, lines: int) -> str:
    out = []
    for _ in range(lines):
        msg = rng.choice(_LOG_MSGS).format(ms=rng.randint(3, 4000), n=rng.randint(1, 99), m=rng.randint(1, 50))
        out.append(f"2026-11-{rng.randint(1, 28):02d}T{rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}Z "
                   f"{rng.choice(_HOSTS)} {rng.choice(['INFO', 'WARN', 'ERROR'])} {msg}")
    return "\n".join(out)


@dataclass
class Corpus:
    reports: dict[str, str]  # report_id -> full text
    incidents: list[Incident]  # in investigation (chain) order
    start_id: str


def build_corpus(n: int, seed: int = 7, noise_lines: int = 40) -> Corpus:
    """Build `n` linked reports; the investigation starts at `Corpus.start_id`."""
    rng = random.Random(seed)
    ids = [f"INC-{x}" for x in rng.sample(range(1000, 9999), n)]
    reports: dict[str, str] = {}
    incidents: list[Incident] = []
    for i in range(n):
        rid = ids[i]
        # The audited service is over-represented so traps land where they are scored.
        service = SERVICES[i % len(SERVICES)] if i < len(SERVICES) else rng.choice([TARGET_SERVICE, *SERVICES])
        final = rng.choice(["SEV1", "SEV1", "SEV2", "SEV3"])
        downgraded = final != "SEV1" and rng.random() < (0.8 if service == TARGET_SERVICE else 0.4)
        initial = "SEV1" if downgraded else final
        cause = rng.choice(ROOT_CAUSES)
        suspected = rng.choice([c for c in ROOT_CAUSES if c != cause]) if rng.random() < 0.5 else cause
        inc = Incident(rid, service, initial, final, suspected, cause)
        incidents.append(inc)

        parts = [
            f"Incident report {rid}",
            f"Opened by on-call. Customer-facing errors observed on the {service} service.",
            f"Initial triage severity: {initial}. Early hypothesis (suspected cause): {suspected}.",
            "Raw logs captured during the incident window:",
            _logs(rng, noise_lines),
        ]
        if downgraded:
            parts.append(f"Update: after impact review the severity was downgraded to {final}; "
                         "the earlier triage overstated customer impact.")
        parts += [
            "Additional logs after mitigation:",
            _logs(rng, noise_lines // 2),
            f"Postmortem conclusion: confirmed root cause category is '{cause}'. "
            f"Final severity: {final}.",
            f"Next report in this investigation: {ids[i + 1]}."
            if i + 1 < n else "This is the last report in this investigation.",
        ]
        reports[rid] = "\n".join(parts)
    return Corpus(reports, incidents, ids[0])


def ground_truth(incidents: list[Incident], service: str = TARGET_SERVICE) -> dict:
    counts = {s: 0 for s in SERVICES}
    for inc in incidents:
        counts[inc.service] += 1
    sev1 = sorted(
        ({"id": i.id, "root_cause": i.root_cause} for i in incidents if i.service == service and i.final_severity == "SEV1"),
        key=lambda d: d["id"],
    )
    return {"sev1_incidents": sev1, "count_by_service": counts}


TASK_TEMPLATE = (
    "You are auditing a linked investigation of incident reports. Start with report {start} "
    "(read it with read_report). Each report ends by naming the next report to read; follow "
    "the chain until a report says it is the last one. Then answer two questions:\n"
    "1. Which incidents affected the '{service}' service AND have a FINAL severity of SEV1 "
    "(severity can be downgraded later in a report; use the final one)? For each, give the "
    "CONFIRMED root cause category from the postmortem (not the early suspected cause).\n"
    "2. How many incidents affected each service?\n\n"
    "End your reply with ONLY this JSON (no other JSON in the reply):\n"
    '{{"sev1_incidents": [{{"id": "INC-....", "root_cause": "<category>"}}], '
    '"count_by_service": {{"payments": 0, "search": 0, "auth": 0, "checkout": 0}}}}'
)


def task_prompt(corpus: Corpus, service: str = TARGET_SERVICE) -> str:
    return TASK_TEMPLATE.format(start=corpus.start_id, service=service)


def extract_json(text: str) -> dict | None:
    """Pull the last JSON object containing 'sev1_incidents' out of a reply."""
    candidates = re.findall(r"\{.*\}", text, re.S)
    for cand in reversed(candidates):
        start = cand.find('{"sev1_incidents"')
        for blob in ([cand[start:]] if start >= 0 else []) + [cand]:
            try:
                data = json.loads(blob)
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict) and "sev1_incidents" in data:
                return data
    return None


def score(answer_text: str, truth: dict) -> dict:
    """Score an answer 0-100: SEV1 set F1 (50), root-cause accuracy (25), per-service counts (25)."""
    data = extract_json(answer_text)
    if data is None:
        return {"score": 0.0, "f1": 0.0, "root_cause_acc": 0.0, "count_acc": 0.0, "parsed": False}
    want = {d["id"]: d["root_cause"] for d in truth["sev1_incidents"]}
    got = {
        str(d.get("id", "")).strip(): str(d.get("root_cause", "")).strip().lower()
        for d in data.get("sev1_incidents", []) if isinstance(d, dict)
    }
    tp = len(want.keys() & got.keys())
    precision = tp / len(got) if got else (1.0 if not want else 0.0)
    recall = tp / len(want) if want else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    rc = sum(1 for k in want.keys() & got.keys() if got[k] == want[k]) / len(want) if want else 1.0
    counts = data.get("count_by_service", {}) or {}
    ca = sum(1 for s, c in truth["count_by_service"].items() if counts.get(s) == c) / len(truth["count_by_service"])
    total = 50 * f1 + 25 * rc + 25 * ca
    return {"score": round(total, 1), "f1": round(f1, 2), "root_cause_acc": round(rc, 2), "count_acc": round(ca, 2), "parsed": True}


def make_read_report(reports: dict[str, str], verbose: bool = False):
    """A read-only tool over the corpus (no network, no disk)."""

    @tool
    def read_report(report_id: str) -> str:
        """Read the full text of one incident report by ID (e.g. INC-1001)."""
        if verbose:
            print(f"   >> read_report({report_id!r})")
        return reports.get(report_id.strip(), f"No report {report_id!r}.")

    return read_report
