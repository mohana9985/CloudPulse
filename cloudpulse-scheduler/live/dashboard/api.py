from __future__ import annotations

import csv
from pathlib import Path

import httpx


class CoordinatorClient:
    def __init__(self, base_url: str, timeout: float = 5.0, client: httpx.Client | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.client = client or httpx.Client(base_url=self.base_url, timeout=timeout)

    def get(self, path: str, **params) -> dict:
        r = self.client.get(path, params=params or None)
        r.raise_for_status()
        return r.json()

    def post(self, path: str, json: dict | None = None, **params) -> dict:
        r = self.client.post(path, json=json, params=params or None)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail", r.text)
            except ValueError:
                detail = r.text
            raise RuntimeError(f"{r.status_code}: {detail}")
        return r.json() if r.content else {}

    def snapshot(self, task_limit: int = 300) -> dict:
        stats = self.get("/scheduler/stats")
        workers = self.get("/workers")["workers"]
        tasks = self.get("/tasks", limit=task_limit, offset=max(0, stats["run"]["submitted"] - task_limit))["tasks"]
        return {
            "stats": stats,
            "workers": workers,
            "tasks": tasks,
            "events": self.get("/events", limit=300)["events"],
            "runs": self.get("/scheduler/runs"),
            "algorithms": self.get("/scheduler/algorithms"),
        }

    def metrics_history(self, worker_ids: list[str], since: float = 0.0) -> list[dict]:
        rows = []
        for wid in worker_ids:
            for s in self.get(f"/workers/{wid}/metrics", since=since)["samples"]:
                rows.append({"worker_id": wid, **s})
        return rows

    def set_algorithm(self, name: str) -> dict:
        return self.post("/scheduler/algorithm", {"algorithm": name})

    def start_workload(self, num_tasks: int, seed: int, load: float, label: str = "") -> dict:
        return self.post("/workloads/start", {"num_tasks": num_tasks, "seed": seed, "load": load, "label": label})

    def reset(self, label: str = "") -> dict:
        return self.post("/scheduler/reset", {"label": label})

    def simulate_outage(self, worker_url: str, seconds: float) -> dict:
        r = httpx.post(f"{worker_url.rstrip('/')}/admin/simulate-outage", params={"seconds": seconds}, timeout=5)
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text}")
        return r.json()


def task_distribution(workers: list[dict]) -> list[dict]:
    return [{"worker_id": w["worker_id"], "assigned": w["assigned_tasks"], "completed": w["completed_tasks"]}
            for w in workers]


def load_csv_rows(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def find_live_results(results_dir: Path) -> list[Path]:
    if not results_dir.is_dir():
        return []
    return sorted(results_dir.glob("live-*/algorithm_summary.csv"), key=lambda p: p.stat().st_mtime, reverse=True)


class WebsiteClient:

    def __init__(self, gateway_url: str, loadgen_url: str, prometheus_url: str | None = None,
                 timeout: float = 5.0, transport: httpx.BaseTransport | None = None) -> None:
        self.gateway = CoordinatorClient(gateway_url, client=httpx.Client(
            base_url=gateway_url.rstrip("/"), timeout=timeout, transport=transport))
        self.loadgen = CoordinatorClient(loadgen_url, client=httpx.Client(
            base_url=loadgen_url.rstrip("/"), timeout=timeout, transport=transport))
        self.prom = None if not prometheus_url else httpx.Client(
            base_url=prometheus_url.rstrip("/"), timeout=timeout, transport=transport)

    def snapshot(self) -> dict:
        return {
            "gateway": self.gateway.get("/gateway/stats"),
            "events": self.gateway.get("/gateway/events", limit=100)["events"],
            "gateway_runs": self.gateway.get("/gateway/runs")["runs"],
            "loadgen": self.loadgen.get("/loadgen/status"),
            "recent": self.loadgen.get("/loadgen/recent", limit=150)["items"],
            "loadgen_runs": self.loadgen.get("/loadgen/runs")["runs"],
        }

    def mixes(self) -> dict:
        return self.loadgen.get("/loadgen/config")["mixes"]

    def set_algorithm(self, name: str) -> dict:
        return self.gateway.post("/gateway/algorithm", {"algorithm": name})

    def start(self, num_requests: int, rate: float, mix: str, seed: int, max_concurrency: int,
              fresh_run: bool = True) -> dict:
        algo = self.gateway.get("/gateway/stats")["algorithm"]
        label = f"{algo} | {mix} | seed {seed}"
        if fresh_run:
            self.gateway.post("/gateway/reset", {"label": ""})
        return self.loadgen.post("/loadgen/start", {"num_requests": num_requests, "rate": rate, "mix": mix,
                                                    "seed": seed, "max_concurrency": max_concurrency,
                                                    "label": label})

    def stop(self) -> dict:
        return self.loadgen.post("/loadgen/stop")

    def simulate_outage(self, backend_id: str, seconds: float) -> dict:
        return self.gateway.post(f"/gateway/backends/{backend_id}/outage", {"seconds": seconds})

    def crash_backend(self, backend_id: str, down_seconds: float) -> dict:
        return self.gateway.post(f"/gateway/backends/{backend_id}/crash", {"down_seconds": down_seconds})

    def prom_instant(self, expr: str) -> dict[str, float]:
        if self.prom is None:
            return {}
        try:
            r = self.prom.get("/api/v1/query", params={"query": expr})
            r.raise_for_status()
            return {s["metric"].get("replica", "?"): float(s["value"][1]) for s in r.json()["data"]["result"]}
        except (httpx.HTTPError, KeyError, ValueError):
            return {}

    def prom_range(self, expr: str, minutes: float = 10, step: int = 5) -> list[dict]:
        if self.prom is None:
            return []
        import time as _time
        end = _time.time()
        try:
            r = self.prom.get("/api/v1/query_range",
                              params={"query": expr, "start": end - minutes * 60, "end": end, "step": step})
            r.raise_for_status()
            rows = []
            for s in r.json()["data"]["result"]:
                rep = s["metric"].get("replica", "?")
                rows += [{"time": float(t), "replica": rep, "value": float(v)} for t, v in s["values"]]
            return rows
        except (httpx.HTTPError, KeyError, ValueError):
            return []


BACKEND_CPU_QUERY = 'rate(process_cpu_seconds_total{job="cloudpulse-store-backend"}[1m])'
BACKEND_MEM_QUERY = 'process_resident_memory_bytes{job="cloudpulse-store-backend"}'


def parse_cpu_limits(text: str) -> dict[str, float]:
    out = {}
    for part in (text or "").split(","):
        k, _, v = part.partition("=")
        try:
            out[k.strip()] = float(v)
        except ValueError:
            continue
    return {k: v for k, v in out.items() if k and v > 0}


def backend_rows(backends: list[dict], cpu_cores: dict[str, float], mem_bytes: dict[str, float],
                 cpu_limits: dict[str, float]) -> list[dict]:
    total = sum(b["completed"] for b in backends) or 1
    rows = []
    for b in backends:
        bid = b["backend_id"]
        cores, limit = cpu_cores.get(bid), cpu_limits.get(bid)
        outage = b.get("simulated_outage_remaining_s") or 0
        rows.append({
            "backend": bid,
            "status": "healthy" if b["healthy"] else (f"outage ({outage:.0f}s left)" if outage else "DOWN (crashed)"),
            "CPU limit (cores)": limit,
            "CPU % of limit": None if cores is None or not limit else round(100 * cores / limit, 1),
            "memory MB": None if bid not in mem_bytes else round(mem_bytes[bid] / 2**20, 1),
            "slots": b["slots"],
            "in flight": b["inflight"],
            "assigned": b["assigned"],
            "completed": b["completed"],
            "share %": round(100 * b["completed"] / total, 1),
            "errors": b["errors"],
            "avg wait ms": b["avg_wait_ms"],
            "avg service ms": b["avg_service_ms"],
            "p95 service ms": b["p95_service_ms"],
        })
    return rows


def comparison_rows(runs: list[dict]) -> list[dict]:
    rows = []
    for r in runs:
        row = {"run": r["run_id"], "algorithm": r.get("algorithm") or "?", "mix": r["mix"], "seed": r["seed"],
               "state": r["state"], "requests": r["completed"], "target req/s": r["target_rate_rps"],
               "achieved req/s": r["achieved_rps"], "avg ms": r["avg_ms"], "p50 ms": r["p50_ms"],
               "p95 ms": r["p95_ms"], "p99 ms": r["p99_ms"], "error %": r["error_rate_pct"]}
        for k, v in (r.get("share_per_backend") or {}).items():
            row[f"{k} %"] = v
        rows.append(row)
    return rows


# ---------------------------------------------------------------- Live flow view data
# Pure functions: they turn API snapshots into the payload the animated flow component
# (live/dashboard/flow_view.py) draws, plus the per-worker timeline (Gantt) rows.

ALGO_SHORT = {"round_robin": "RR", "weighted_round_robin": "WRR", "least_loaded": "LL",
              "shortest_job_first": "SJF", "fcfs_baseline": "FCFS"}
ALGO_NAMES = {"round_robin": "Round Robin", "weighted_round_robin": "Weighted Round Robin",
              "least_loaded": "Least Loaded", "shortest_job_first": "Shortest Job First",
              "fcfs_baseline": "FCFS (control baseline)"}

_CLUSTER_EVENT_TEXT = {
    "worker_unavailable": ("warn", "{w} missed heartbeats → no new tasks"),
    "worker_failed": ("fail", "{w} FAILED ({reason}) → its tasks go back to the queue"),
    "worker_recovered": ("ok", "{w} recovered → receives tasks again"),
    "worker_available": ("ok", "{w} heartbeats back → available"),
    "task_requeued": ("retry", "task #{task} sent back to the queue (was on {w})"),
    "task_failed": ("fail", "task #{task} failed on {w} ({reason})"),
}
_GATEWAY_EVENT_TEXT = {
    "backend_unavailable": ("fail", "{w} unhealthy → taken out of rotation"),
    "backend_recovered": ("ok", "{w} healthy again → back in rotation"),
    "backend_outage_simulated": ("warn", "{w} outage simulated ({seconds}s)"),
    "request_retried": ("retry", "request #{task} cut off on {w} → retried on another replica"),
}


def _flow_events(events: list[dict], table: dict, run_id: int, worker_key: str) -> list[dict]:
    out = []
    for e in events:
        if e.get("run_id") != run_id or e["type"] not in table:
            continue
        kind, tpl = table[e["type"]]
        w = e.get(worker_key) or "-"
        out.append({
            "key": f'{e["t"]}-{e["type"]}-{w}-{e.get("task_id")}',
            "t": e["t"], "kind": kind, "worker_id": w,
            "requeue": e["type"] in ("task_requeued", "request_retried"),
            "text": tpl.format(w=w, task=e.get("task_id"), reason=e.get("reason", ""), seconds=e.get("seconds", "")),
        })
    return sorted(out, key=lambda x: x["t"])


def _decision_text(d: dict, unit: str) -> str:
    if unit == "ms":
        return f'request #{d["task_id"]} {d["label"]} (est {d["estimated_ms"]:.0f} ms) → {d["worker_id"]}'
    retry = f' · attempt {d["attempt"]}' if d.get("attempt", 1) > 1 else ""
    return f'task #{d["task_id"]} {d["label"]} (est {d["estimated_seconds"]:.2f} s) → {d["worker_id"]}{retry}'


def _decisions(decisions: list[dict], run_id: int, unit: str, limit: int = 80) -> list[dict]:
    rows = [d for d in decisions if d.get("run_id") == run_id][-limit:]
    return [{"seq": d["seq"], "t": d["t"], "task_id": d["task_id"], "worker_id": d["worker_id"],
             "reason": d["reason"], "text": _decision_text(d, unit)} for d in rows]


def cluster_flow_data(snap: dict, decisions: list[dict], interval: float) -> dict:
    stats, workers, tasks = snap["stats"], snap["workers"], snap["tasks"]
    run, by = stats["run"], stats["tasks_by_status"]
    state = {"active": "ok", "unavailable": "warn", "failed": "down"}
    wrows = []
    for w in workers:
        m = w.get("metrics") or {}
        status = w["status"]
        if status == "unavailable":
            status = f'late {w["last_heartbeat_age_seconds"]:.0f}s'
        wrows.append({
            "id": w["worker_id"], "state": state.get(w["status"], "warn"), "status": status.upper(),
            "caption": f'capacity {w["capacity"]:g} · weight {w["weight"]}',
            "slots_total": 1, "slots_used": 1 if w["busy"] else 0, "queued": w["queue_length"],
            "cpu": m.get("cpu_percent_of_limit"), "completed": w["completed_tasks"],
        })
    done = [t for t in tasks if t["status"] in ("completed", "failed") and t.get("worker_id")]
    completions = [{"key": f'{t["task_id"]}-{t["attempts"]}', "worker_id": t["worker_id"],
                    "ok": t["status"] == "completed"} for t in done[-150:]]
    tput = run["throughput_tasks_per_second"]
    return {
        "mode": "cluster", "interval": interval, "run_key": f'cluster-{run["run_id"]}',
        "algorithm": ALGO_NAMES.get(stats["algorithm"], stats["algorithm"]),
        "algorithm_short": ALGO_SHORT.get(stats["algorithm"], stats["algorithm"][:4].upper()),
        "rate_caption": "" if tput is None else f"{tput:.2f} tasks/s",
        "queue_title": "Waiting tasks",
        "queue": {"count": by["pending"], "caption": (
            "central queue: waits for an idle worker" if stats.get("dispatch_mode") == "central_queue"
            else f'{by["queued"]} wait in worker queues →')},
        "workers": wrows,
        "done": {"ok": run["completed"], "failed": run["failed"]},
        "counters": [
            {"label": "submitted", "value": str(run["submitted"])},
            {"label": "waiting", "value": str(by["pending"])},
            {"label": "queued on workers", "value": str(by["queued"])},
            {"label": "running", "value": str(by["running"])},
            {"label": "completed", "value": str(run["completed"])},
            {"label": "failed", "value": str(run["failed"])},
            {"label": "retries", "value": str(run["retries"])},
        ],
        "decisions": _decisions(decisions, run["run_id"], "s"),
        "completions": completions,
        "events": _flow_events(snap["events"], _CLUSTER_EVENT_TEXT, run["run_id"], "worker_id")[-60:],
    }


def website_flow_data(gw: dict, events: list[dict], recent: list[dict], decisions: list[dict],
                      cpu_pct: dict[str, float], interval: float, loadgen_run: dict | None = None) -> dict:
    run_id = gw["run_id"]
    # The gateway's per-run "errors" also counts attempts that were cut off and then retried
    # successfully on another replica. Shoppers only see the loadgen's failed requests, so use those.
    if loadgen_run is not None:
        failed = loadgen_run["completed"] - loadgen_run["ok"]
    else:
        failed = sum(1 for r in recent if not r.get("ok"))
    wrows = []
    for b in gw["backends"]:
        outage = b.get("simulated_outage_remaining_s") or 0
        if b["healthy"]:
            st_, status = "ok", "HEALTHY"
        else:
            st_, status = ("warn", f"OUTAGE {outage:.0f}s") if outage else ("down", "DOWN")
        wrows.append({
            "id": b["backend_id"], "state": st_, "status": status,
            "caption": f'{b["slots"]} slots · capacity {b["capacity"]:g}',
            "slots_total": b["slots"], "slots_used": b["inflight"], "queued": 0,
            "cpu": cpu_pct.get(b["backend_id"]), "completed": b["completed"],
        })
    completions = [{"key": str(r["task_id"]), "worker_id": r["backend_id"], "ok": bool(r["ok"])}
                   for r in recent if r.get("backend_id")]
    return {
        "mode": "website", "interval": interval, "run_key": f"website-{run_id}",
        "algorithm": ALGO_NAMES.get(gw["algorithm"], gw["algorithm"]),
        "algorithm_short": ALGO_SHORT.get(gw["algorithm"], gw["algorithm"][:4].upper()),
        "rate_caption": f'{gw["throughput_rps_30s"]:.1f} req/s (30 s)',
        "queue_title": "Waiting (peak of last 5 s)",
        "queue": {"count": gw.get("backlog_peak_5s", gw["backlog"]),
                  "caption": f'now {gw["backlog"]} · {gw.get("waited_run", 0)} waited this run'},
        "workers": wrows,
        "done": {"ok": gw["run"]["completed"], "failed": failed},
        "counters": [
            {"label": "received", "value": str(gw["counters"]["received"])},
            {"label": "had to wait (run)", "value": str(gw.get("waited_run", 0))},
            {"label": "in flight", "value": str(gw["inflight"])},
            {"label": "completed (run)", "value": str(gw["run"]["completed"])},
            {"label": "failed requests", "value": str(failed)},
            {"label": "retried OK on another replica", "value": str(sum(
                1 for e in events if e.get("run_id") == run_id and e["type"] == "request_retried"))},
            {"label": "req/s (30 s)", "value": f'{gw["throughput_rps_30s"]:.1f}'},
        ],
        "decisions": _decisions(decisions, run_id, "ms"),
        "completions": completions,
        "events": _flow_events(events, _GATEWAY_EVENT_TEXT, run_id, "backend_id")[-60:],
    }


def cluster_segments(tasks: list[dict], now: float, window: float = 90.0) -> list[dict]:
    """One bar per execution attempt: delivered -> completed / interrupted (or now if running)."""
    rows = []
    for t in tasks:
        hist = t.get("history") or []
        for i, h in enumerate(hist):
            if h["event"] != "delivered":
                continue
            end_ev = next((x for x in hist[i + 1:]), None)
            end = end_ev["t"] if end_ev else now
            outcome = "running" if end_ev is None else {"completed": "completed", "error": "error"}.get(
                end_ev["event"], "interrupted")
            if end < now - window:
                continue
            rows.append({"worker": h["worker_id"], "start": h["t"], "end": max(end, h["t"] + 0.02),
                         "task": f'#{t["task_id"]}', "type": t.get("size_class") or t["task_type"],
                         "outcome": outcome, "attempt": h.get("attempt", 1)})
    return rows


def website_segments(recent: list[dict]) -> list[dict]:
    rows = []
    for r in recent:
        if r.get("backend_id") is None or r.get("wait_ms") is None or r.get("service_ms") is None:
            continue
        start = r["arrived"] + r["wait_ms"] / 1000
        rows.append({"worker": r["backend_id"], "start": round(start, 4),
                     "end": round(start + max(r["service_ms"], 0.5) / 1000, 4), "task": f'#{r["task_id"]}',
                     "type": r["route"], "outcome": "completed" if r["ok"] else "error", "attempt": r["attempts"]})
    return rows
