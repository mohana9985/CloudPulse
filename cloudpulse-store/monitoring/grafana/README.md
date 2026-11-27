# `monitoring/grafana/` — Grafana

Contains only [`provisioning/`](provisioning/README.md), mounted read-only at
`/etc/grafana/provisioning` so Grafana starts with its datasource and dashboards already configured.
Sign-up and analytics reporting are disabled in `../../compose.yaml`; the admin password comes only from `.env`.
Host port and bind address: `GRAFANA_PORT` (default 3000) and `GRAFANA_BIND` (default `127.0.0.1`) in
`.env`. On AWS EC2 #1: `GRAFANA_BIND=0.0.0.0`, `GRAFANA_PORT=3001`, security group TCP 3001 from
your IP only, then `http://<EC2-1-public-IP>:3001`.
