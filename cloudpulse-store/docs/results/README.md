# docs/results

Raw tables behind [`SCHEDULING.md`](../SCHEDULING.md) sections 2–3: Locust comparison of the gateway algorithms on 14 Nov 2026 (40 and 150 users). `*.md` = summary per load level, `*.gateway.json` = the gateway's own run statistics for each algorithm. Produced by `load-testing/compare_algorithms.sh`.

| File | Contents |
|---|---|
| `compare-20261114-40users.md` | Summary table, 40 Locust users (light load) |
| `compare-20261114-150users.md` | Summary table, 150 Locust users |
| `compare-20261114-150users-<algorithm>.gateway.json` | Gateway run statistics at 150 users, one file each for `round_robin`, `weighted_round_robin`, `least_loaded`, `shortest_job_first`, `fcfs_baseline` |

Measured with local Docker (one host).
