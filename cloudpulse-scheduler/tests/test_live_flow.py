# Live flow view: decision log ("why") in the coordinator + payload builders for the dashboard.
import asyncio

import pytest
from fastapi.testclient import TestClient

from live.dashboard.api import (
    CoordinatorClient, cluster_flow_data, cluster_segments, website_flow_data, website_segments,
)
from src.decision_explain import DecisionLog, explain
from src.workload_generator import Task

from .test_live_cluster import beat, make
from .test_live_services import coordinator, register


def _task(est=1.0):
    return Task(task_id=1, arrival_time=0.0, estimated_duration=est, actual_duration=est, task_type="small")


def test_explain_texts_per_algorithm():
    before = {"W1": {"load": 2.0, "outstanding": 2, "accepts": True},
              "W2": {"load": 0.5, "outstanding": 1, "accepts": True},
              "W3": {"load": 0.1, "outstanding": 0, "accepts": False}}
    assert explain("least_loaded", _task(), "W2", before) == "lowest estimated load (W2 0.50 s, W1 2.00 s)"
    assert explain("least_loaded", _task(), "W2", before, unit="ms").startswith("lowest estimated load (W2 500 ms")
    assert explain("round_robin", _task(), "W1", before, {"skipped": 0}) == "next worker in the rotation"
    assert "skipped 2 full/down workers" in explain("round_robin", _task(), "W1", before, {"skipped": 2})
    assert explain("weighted_round_robin", _task(), "W1", before, weights={"W1": 5, "W2": 3}) == \
        "smooth weighted rotation (W1×5, W2×3)"
    assert explain("shortest_job_first", _task(0.25), "W1", before, pending_before=4) == \
        "shortest job of 4 waiting (est 0.25 s) → fastest idle worker W1"
    assert explain("fcfs_baseline", _task(), "W1", before, pending_before=1) == \
        "oldest job of 1 waiting → fastest idle worker W1"


def test_decision_log_is_bounded_and_sequenced():
    log = DecisionLog(maxlen=3)
    for i in range(5):
        log.record(task_id=i)
    assert [d["seq"] for d in log.items] == [3, 4, 5]
    assert [d["task_id"] for d in log.since(3)] == [3, 4]
    assert [d["seq"] for d in log.since(0, limit=1)] == [5]


@pytest.mark.parametrize("algorithm", ["round_robin", "weighted_round_robin", "least_loaded",
                                       "shortest_job_first", "fcfs_baseline"])
def test_cluster_logs_one_decision_per_assignment(algorithm):
    c, clock = make(algorithm)

    async def run():
        for est in (3.0, 1.0, 2.0, 0.5, 1.5, 2.5):
            c.submit("sha256_chain", 1000, estimated_seconds=est, size_class="small")
        await asyncio.gather(*(c.poll(wid, 0.05) for wid in ("W1", "W2", "W3")))  # idle workers ask for work

    asyncio.run(run())
    decisions = list(c.decisions.items)
    assigned = [t for t in c.tasks.values() if t.worker_id]
    assert len(decisions) == len(assigned) >= 3
    for d in decisions:
        assert c.tasks[d["task_id"]].worker_id == d["worker_id"]
        assert d["reason"] and d["algorithm"] == algorithm and d["run_id"] == 1
        assert set(d["loads"]) == {"W1", "W2", "W3"}


def test_cluster_least_loaded_reason_names_the_lowest_load():
    c, _ = make("least_loaded")
    c.submit("sha256_chain", 1000, estimated_seconds=2.0)
    c.submit("sha256_chain", 1000, estimated_seconds=2.0)
    first, second = list(c.decisions.items)
    assert first["worker_id"] == "W1" and first["reason"].startswith("lowest estimated load (W1 0.00 s")
    assert second["worker_id"] == "W2" and second["loads"]["W1"] == pytest.approx(2.0)


def test_decisions_endpoint_and_cluster_flow_payload():
    app = coordinator(algorithm="round_robin")
    tc = TestClient(app)
    register(tc)
    api = CoordinatorClient("http://testserver", client=tc)
    api.post("/tasks/submit", {"tasks": [{"task_type": "sha256_chain", "units": 1000}] * 4})
    dec = api.get("/scheduler/decisions")
    assert dec["latest_seq"] == 4 and [d["worker_id"] for d in dec["decisions"]] == ["W1", "W2", "W3", "W1"]
    assert api.get("/scheduler/decisions", since_seq=3)["decisions"][0]["task_id"] == 4

    data = cluster_flow_data(api.snapshot(), dec["decisions"], 2.0)
    assert data["algorithm_short"] == "RR" and data["run_key"] == "cluster-1"
    assert [w["id"] for w in data["workers"]] == ["W1", "W2", "W3"]
    assert data["workers"][0]["queued"] == 2 and data["workers"][0]["state"] == "ok"
    assert data["decisions"][0]["text"].startswith("task #1 ") and "→ W1" in data["decisions"][0]["text"]
    assert {c["label"]: c["value"] for c in data["counters"]}["submitted"] == "4"


def test_cluster_flow_shows_failed_worker_and_requeue_event():
    c, clock = make("round_robin")
    c.submit("sha256_chain", 1000, estimated_seconds=1.0)
    clock.t += 11
    beat(c, "W2")
    beat(c, "W3")
    c.check_health()
    snap = {"stats": c.stats(), "workers": [c.worker_view(c.workers[k]) for k in sorted(c.workers)],
            "tasks": [t.to_dict() for t in c.tasks.values()], "events": list(c.events)}
    data = cluster_flow_data(snap, list(c.decisions.items), 2.0)
    assert data["workers"][0]["state"] == "down"
    kinds = {e["text"].split(" ")[0]: e for e in data["events"]}
    assert any(e["requeue"] for e in data["events"]) and kinds["W1"]["kind"] in ("warn", "fail")


def test_cluster_segments_cover_each_attempt():
    tasks = [
        {"task_id": 1, "task_type": "x", "size_class": "small", "history": [
            {"t": 1.0, "event": "delivered", "worker_id": "W1", "attempt": 1},
            {"t": 2.0, "event": "interrupted", "worker_id": "W1", "attempt": 1},
            {"t": 3.0, "event": "delivered", "worker_id": "W2", "attempt": 2},
            {"t": 4.5, "event": "completed", "worker_id": "W2", "attempt": 2}]},
        {"task_id": 2, "task_type": "x", "size_class": "", "history": [
            {"t": 5.0, "event": "delivered", "worker_id": "W3", "attempt": 1}]},
    ]
    rows = cluster_segments(tasks, now=6.0)
    assert [(r["worker"], r["start"], r["end"], r["outcome"]) for r in rows] == [
        ("W1", 1.0, 2.0, "interrupted"), ("W2", 3.0, 4.5, "completed"), ("W3", 5.0, 6.0, "running")]
    assert cluster_segments(tasks, now=200.0) == [rows[2] | {"end": 200.0}]


def test_website_flow_payload_and_segments():
    gw = {"run_id": 3, "algorithm": "least_loaded", "backlog": 2, "backlog_peak_5s": 9, "waited_run": 40, "inflight": 3, "throughput_rps_30s": 50.0,
          "run": {"completed": 10, "errors": 1}, "counters": {"received": 15, "retries": 1},
          "backends": [
              {"backend_id": "B1", "healthy": True, "slots": 4, "inflight": 3, "capacity": 1.0, "completed": 8,
               "simulated_outage_remaining_s": 0},
              {"backend_id": "B2", "healthy": False, "slots": 2, "inflight": 0, "capacity": 0.6, "completed": 2,
               "simulated_outage_remaining_s": 0},
              {"backend_id": "B3", "healthy": False, "slots": 2, "inflight": 0, "capacity": 0.4, "completed": 0,
               "simulated_outage_remaining_s": 12.0}]}
    events = [{"t": 9.0, "run_id": 3, "type": "request_retried", "backend_id": "B2", "task_id": 7},
              {"t": 1.0, "run_id": 2, "type": "backend_unavailable", "backend_id": "B1"}]
    recent = [{"task_id": 7, "route": "GET /api/products", "backend_id": "B1", "arrived": 8.0, "wait_ms": 10.0,
               "service_ms": 20.0, "ok": True, "attempts": 2}]
    decisions = [{"seq": 9, "t": 8.0, "run_id": 3, "task_id": 7, "label": "GET /api/products",
                  "estimated_ms": 6.0, "worker_id": "B1", "reason": "lowest estimated load", "attempt": 2}]
    data = website_flow_data(gw, events, recent, decisions, {"B1": 42.0}, 2.0)
    assert data["done"]["failed"] == 0                  # retried request succeeded: not a failure
    assert data["queue"] == {"count": 9, "caption": "now 2 · 40 waited this run"}
    counters = {c["label"]: c["value"] for c in data["counters"]}
    assert counters["retried OK on another replica"] == "1"
    with_lg = website_flow_data(gw, events, recent, decisions, {}, 2.0, {"completed": 10, "ok": 8})
    assert with_lg["done"]["failed"] == 2
    assert [w["state"] for w in data["workers"]] == ["ok", "down", "warn"]
    assert data["workers"][0]["slots_used"] == 3 and data["workers"][0]["cpu"] == 42.0
    assert data["workers"][2]["status"] == "OUTAGE 12s"
    assert len(data["events"]) == 1 and data["events"][0]["requeue"]     # other run's event dropped
    assert data["decisions"][0]["text"] == "request #7 GET /api/products (est 6 ms) → B1"
    assert data["completions"] == [{"key": "7", "worker_id": "B1", "ok": True}]
    seg = website_segments(recent)[0]
    assert seg["worker"] == "B1" and seg["start"] == pytest.approx(8.01) and seg["end"] == pytest.approx(8.03)
