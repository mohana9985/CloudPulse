# results/live-mac-20261112

REAL-execution results of the live cluster on one Docker host (Mac, Colima), 12 Nov 2026: grid (45 runs), normal vs failure (30 runs) and scaling (1/2/3 workers). `runs_*.csv` = one row per run, `tasks_*.csv` = one row per task, `per_worker_*.csv` = per-worker counts and resources, `events_*.jsonl` = coordinator events, `*_summary.csv` = aggregated tables, `metadata*.json` = settings and environment. Discussed in [`docs/live_results.md`](../../docs/live_results.md); the run log is [`../live-mac-20261112.log`](../live-mac-20261112.log).

| Scenario | Runs (one row per run) | Per task | Per worker | Events | Summary |
|---|---|---|---|---|---|
| `grid` (3 sizes × 3 seeds × 5 configs = 45 runs) | `runs_grid.csv` | `tasks_grid.csv` | `per_worker_grid.csv` | `events_grid.jsonl` | `algorithm_summary.csv`, `per_worker_summary.csv` |
| `normal` (baseline for the failure test) | `runs_normal.csv` | `tasks_normal.csv` | `per_worker_normal.csv` | `events_normal.jsonl` | `normal_summary.csv` |
| `failure` (W2 killed at t = 5 s, restarted 15 s later) | `runs_failure.csv` | `tasks_failure.csv` | `per_worker_failure.csv` | `events_failure.jsonl` | `failure_summary.csv` |
| `scaling` (1 / 2 / 3 workers) | `runs_scaling.csv` | `tasks_scaling.csv` | `per_worker_scaling.csv` | `events_scaling.jsonl` | `scaling_summary.csv` |

`metadata.json` (grid/normal/failure) and `metadata_scaling.json` hold the setup, worker quotas,
runner host and git commit.

Charts: [`../../charts/live-mac-20261112/`](../../charts/live-mac-20261112/README.md).
