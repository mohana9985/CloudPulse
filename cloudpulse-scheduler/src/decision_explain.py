# Human-readable "why" for each scheduling decision, used by the live coordinator and the
# website scheduling gateway so the dashboard's Live flow view can show the decision log.
# Read-only: it looks at the mirror workers and the scheduler's own decision_log entry and
# never changes scheduler state, so the algorithms behave exactly as before.

from __future__ import annotations

from collections import deque
from typing import Any, Sequence

from .worker import Worker
from .workload_generator import Task


def worker_loads(workers: Sequence[Worker], now: float) -> dict[str, dict[str, Any]]:
    """Per-worker state just BEFORE a decision (what the algorithm saw)."""
    return {
        w.worker_id: {
            "load": round(w.estimated_load(now), 6),
            "outstanding": w.outstanding,
            "accepts": w.can_accept(),
        }
        for w in workers
    }


def _fmt(seconds: float, unit: str) -> str:
    return f"{seconds * 1000:.0f} ms" if unit == "ms" else f"{seconds:.2f} s"


def explain(
    algorithm: str,
    task: Task,
    chosen: str,
    before: dict[str, dict[str, Any]],
    log_entry: dict[str, Any] | None = None,
    pending_before: int | None = None,
    weights: dict[str, int] | None = None,
    unit: str = "s",
) -> str:
    est = _fmt(task.estimated_duration, unit)
    if algorithm == "least_loaded":
        ranked = sorted((v["load"], k) for k, v in before.items() if v["accepts"])
        loads = ", ".join(f"{k} {_fmt(load, unit)}" for load, k in ranked)
        return f"lowest estimated load ({loads})"
    if algorithm == "round_robin":
        skipped = (log_entry or {}).get("skipped", 0)
        extra = f", skipped {skipped} full/down worker{'s' if skipped != 1 else ''}" if skipped else ""
        return f"next worker in the rotation{extra}"
    if algorithm == "weighted_round_robin":
        w = ", ".join(f"{k}×{v}" for k, v in (weights or {}).items())
        return f"smooth weighted rotation ({w})" if w else "smooth weighted rotation"
    waiting = "" if pending_before is None else f" of {pending_before} waiting"
    if algorithm == "shortest_job_first":
        return f"shortest job{waiting} (est {est}) → fastest idle worker {chosen}"
    if algorithm == "fcfs_baseline":
        return f"oldest job{waiting} → fastest idle worker {chosen}"
    return f"chosen by {algorithm}"


class DecisionLog:
    """Bounded, sequence-numbered log the dashboard polls with ``since(seq)``."""

    def __init__(self, maxlen: int = 1000) -> None:
        self.items: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self.seq = 0

    def record(self, **entry: Any) -> dict[str, Any]:
        self.seq += 1
        item = {"seq": self.seq, **entry}
        self.items.append(item)
        return item

    def since(self, seq: int = 0, limit: int = 200) -> list[dict[str, Any]]:
        out = [d for d in self.items if d["seq"] > seq]
        return out[-limit:]
