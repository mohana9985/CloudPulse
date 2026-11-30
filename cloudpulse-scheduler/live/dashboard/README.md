# live/dashboard

Streamlit dashboard (port 8501), two pages. Both open on a **Live flow** tab that visualises the
work while it runs (see below).

| File | Purpose |
|---|---|
| `app.py` | Entry point and page navigation |
| `website_page.py` | **Website workload** (default): sends shopper traffic to the CloudPulse Store through `loadgen`, shows gateway scheduling, per-replica load, failures (graceful outage / real crash) and run comparison |
| `cluster_page.py` | **Compute cluster**: the live scheduler's workers, tasks, events and algorithm comparison |
| `api.py` | HTTP clients for the coordinator, gateway, loadgen and Prometheus, plus the pure Live flow payload builders (`cluster_flow_data`, `website_flow_data`, `cluster_segments`, `website_segments`) (no Streamlit imports, unit-tested) |
| `flow_view.py` | Live flow tab: registers the animated component (Streamlit components v2, no iframe) and draws the timeline (Altair Gantt chart) |
| `flow_assets/flow.js`, `flow_assets/flow.css` | The animated diagram, decision log and failure alerts (plain JavaScript + SVG, no build step) |

Settings come from environment variables set by compose (from `../../.env`): `COORDINATOR_URL`,
`GATEWAY_URL`, `LOADGEN_URL`, `PROMETHEUS_URL`, `GRAFANA_PUBLIC_URL`, `BACKEND_CPU_LIMITS`. Same host:
`compose.monitoring.yaml` points them at the store's containers; two EC2s: `compose.two-host.yaml`
points them at `STORE_HOST`.

## Live flow tab

| Part | What it shows | Data source |
|---|---|---|
| Counters | submitted / waiting / queued / running / completed / failed / retries (website: received, in flight, req/s) | `/scheduler/stats`, `/gateway/stats` |
| Flow diagram | Waiting queue → scheduler (active algorithm) → each worker (status, busy slots, queued tasks, CPU % of its limit, completed) → Done. Every new assignment is a dot moving to the chosen worker, coloured by that worker (1st blue, 2nd purple, 3rd teal: W1/W2/W3 or B1/B2/B3); finished work moves to Done (green, red on error); a failed worker turns red and its tasks move back to the queue | `/scheduler/decisions`, `/gateway/decisions`, tasks, events, Prometheus (website CPU) |
| Alerts | Last four failure / recovery events, pinned so they do not scroll away | coordinator / gateway events |
| Decision log | Newest first: task, size or route, estimate, chosen worker and **why** (e.g. LL lists every worker's estimated load; RR says if it skipped full workers; SJF/FCFS say how many were waiting) | decision log |
| Timeline | Gantt chart: one bar per execution attempt per worker (cluster: last 90 s; website: latest 400 requests), coloured by task type or outcome | task history, `/gateway/recent` |

Waits at the website gateway last only milliseconds (all 8 backend slots busy for a moment), so a
snapshot every 2 s would nearly always show 0 waiting. The website queue box therefore shows the
**peak** queue length of the last 5 s, the current length and how many requests had to wait in
this run (`backlog_peak_5s`, `waited_run` from `/gateway/stats`). On the compute cluster, RR, WRR
and LL hand every task to a worker on arrival, so tasks wait in the **worker queues** (small tokens
in each worker box) and the central "Waiting tasks" box only fills with SJF and FCFS.

The diagram keeps its state between refreshes (`DASHBOARD_REFRESH_SECONDS`, default 2 s) and
spreads the dots of each refresh over that interval; at high request rates at most 40 dots are
drawn per refresh (a sample), while counters and the log show every decision. The decision log
is read-only: it observes the schedulers and does not change what they decide.

**Reading the colours.** Blue = the fastest worker (W1 / B1, 0.75 CPU), so with WRR, LL or SJF
most dots are blue: these algorithms send more work to the faster machine (WRR weights 5:3:2 aim
at about 50 / 30 / 20 %). With Round Robin the three colours are about equal, because RR ignores
speed.

## Sidebar inputs and limits

| Page | Input | Range (default) |
|---|---|---|
| Website workload | Requests | 1 - 100 000 (3 000) |
| Website workload | Arrival rate (requests / second) | 1 - 300 (200) |
| Website workload | Seed | 0 - 1 000 000 (42) |
| Website workload | Max requests in flight | 1 - 500 (200) |
| Website workload | Replica down for (seconds) | 1 - 300 (15) |
| Compute cluster | Tasks | 1 - 1 000 (40) |
| Compute cluster | Seed | 0 - 10 000 (42) |
| Compute cluster | Offered load (ρ) | 0.2 - 2.0 (0.85) |
| Compute cluster | Outage seconds | 5 - 300 (20) |

A larger value (for example 3 000 000 requests) is rejected by the input box, and the loadgen API
enforces the same request limit (`422`). The cap keeps a run short (100 000 requests at
300 req/s already take about 6 minutes) and bounds the per-request records kept in memory. For a
demo, 3 000 - 20 000 requests at 100 - 200 req/s finish in under 2 minutes.

## Why "failed" and the gateway's errors differ

The two services count different things:

| Number | Counted by | Means |
|---|---|---|
| Sent / OK / **Errors** (Website workload run) | loadgen (client side) | Final answers the shopper received; an error is a 5xx, network error or unexpected 4xx |
| `run.errors` in `/gateway/stats` | gateway | Every failed **attempt** (sum of the per-replica errors), including attempts the gateway then retried successfully on another replica |
| `counters.retries` | gateway | Requests re-dispatched to another replica after a failed connection (these end as OK for the shopper) |
| `counters.errors` | gateway | Requests that finally failed (backend 5xx is returned, not retried) |

So `run.errors` = retried-and-recovered attempts + real failures (example run: 15 = 9 retries
+ 6 failures; the page showed 6 errors). The dashboard's Errors count uses the loadgen number, i.e. what the
user saw. Run numbers also differ (loadgen run #2, gateway run #3) because each service numbers
its own runs.
