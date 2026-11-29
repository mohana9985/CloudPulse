# scheduler-gateway/tests

Pytest suite for the scheduling gateway: **27 tests**, no Docker needed (fake backends).

| File | Tests | Covers |
|---|---|---|
| `test_dispatcher.py` | 14 | Route-key normalisation; RR rotation, WRR weights, LL least estimated work, SJF short-before-long, FCFS arrival order; waiting when all slots are busy and the queue timeout; unhealthy replica skipped and rejoining; EWMA estimates learning from observed service time; no algorithm switch with a backlog; reset archives a run; stats shape; waiting requests counted and peak backlog remembered |
| `test_app.py` | 13 | Through the HTTP proxy to fake backends: trace headers, POST bodies forwarded, RR spread, backend 5xx counted but not retried, connection failure re-dispatched to another replica, concurrent requests distributed and queued, control endpoints, simulated outage (+ validation) and recovery, crash trigger (+ errors), decision log (`/gateway/decisions`: one entry per dispatch incl. the retry, reasons, `since_seq`) |
| `conftest.py` | — | Puts `cloudpulse-scheduler/` and the gateway on `sys.path`, short queue timeout and health interval, shared `settings` fixture |
| `__init__.py` | — | Makes the folder a package |

```bash
cd cloudpulse-store/scheduler-gateway
.venv/bin/python -m pytest          # 27 passed
```

Windows (PowerShell) — see the [translation table](../../../README.md#windows-powershell):

```powershell
cd cloudpulse-store\scheduler-gateway
.venv\Scripts\python -m pytest       # 27 passed
```

Setup of `.venv`: [`../README.md`](../README.md#run-the-tests).
