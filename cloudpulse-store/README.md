# CloudPulse Store

A lightweight, Docker-based **demonstration e-commerce website** built as the first
component of the university Cloud Computing project
**CloudPulse: Intelligent Cloud Resource Monitoring and Workload Scheduling System**.

> Part of the [CloudPulse monorepo](../README.md); the scheduling simulator is in
> [`../cloudpulse-scheduler/`](../cloudpulse-scheduler/README.md).

The store looks and behaves like a small online shop (browse, search, cart, checkout,
contact form), but no real products are sold and no payments are taken. Its purpose is
to generate realistic web and API traffic that the CloudPulse monitoring (Prometheus + Grafana)
and the **Streamlit dashboard** (`../cloudpulse-scheduler/live/dashboard`) observe and drive:
availability, response times, API performance, traffic, errors and server resource usage.

```bash
cp .env.example .env             # all settings and passwords live only in .env (ignored by Git)
docker compose up --build -d     # start  -> http://localhost   (gateway API: http://localhost:8090/gateway/stats)
docker compose down              # stop
```

**Since November 2026 the CloudPulse scheduling algorithms are applied to the website itself**:
Nginx sends every `/api/*` request to a *scheduling gateway* that routes it to one of three
backend replicas (B1/B2/B3, with real CPU quotas 0.75 / 0.45 / 0.30) using RR, WRR, Least
Loaded, SJF or the FCFS control. The store stays a plain shop; the gateway exposes its numbers
as JSON/Prometheus on <http://localhost:8090/gateway/stats> (the project's scheduling dashboard
is the Streamlit one of the live cluster, see `../cloudpulse-scheduler`). See
[scheduler-gateway/README.md](scheduler-gateway/README.md) and [docs/SCHEDULING.md](docs/SCHEDULING.md).

---

## Contents

1. [Objectives](#objectives)
2. [Technology stack](#technology-stack)
3. [Architecture](#architecture)
4. [Folder structure](#folder-structure)
5. [Prerequisites](#prerequisites)
6. [Local installation](#local-installation)
7. [Docker commands](#docker-commands)
8. [Website URLs](#website-urls)
9. [API endpoint summary](#api-endpoint-summary)
10. [Database](#database)
11. [Monitoring](#monitoring)
12. [Load testing](#load-testing)
13. [AWS deployment](#aws-deployment)
14. [Testing](#testing)
15. [Troubleshooting](#troubleshooting)
16. [Limitations](#limitations)
17. [Future improvements](#future-improvements)

## Objectives

1. Run on a local MacBook (Apple Silicon, 8 GB RAM).
2. Use a proper frontend / backend architecture (React SPA + FastAPI REST API).
3. Provide realistic user interactions and API endpoints.
4. Run with Docker and Docker Compose; deploy to AWS EC2 Ubuntu.
5. Accept external HTTP requests for monitoring.
6. Expose health checks and Prometheus performance metrics.
7. Support automated load testing with Locust across different traffic patterns.
8. Stay simple enough for a two-person university project to explain fully.

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | React 18, Vite, JavaScript, Tailwind CSS, React Router, Axios |
| Backend | Python 3.11, FastAPI, Pydantic, SQLAlchemy 2, Uvicorn |
| Database | SQLite (Docker named volume); swappable via `DATABASE_URL` |
| Infrastructure | Docker, Docker Compose, Nginx, AWS EC2 Ubuntu |
| Testing / monitoring | Pytest, HTTPX, Locust, Prometheus Python client, optional Prometheus + Grafana |

## Architecture

```
Browser / Locust / CloudPulse Dashboard
            │  HTTP :80 (only public port)
            ▼
┌──────── frontend container: Nginx ────────┐
│  /        → React build (static files)    │
│  /api/*   → proxy to gateway:8090         │
└───────────────────┬───────────────────────┘
                    │ internal Docker network
                    ▼
┌──── gateway container: scheduling gateway (FastAPI + httpx) ────┐
│  1 request = 1 task · RR / WRR / LL / SJF / FCFS (unchanged     │
│  classes from cloudpulse-scheduler/src/schedulers)              │
│  health probes · retry on connection failure                    │
│  own port 127.0.0.1:8090: /gateway/* API (stats, metrics, switch) │
└──────┬──────────────────────┬──────────────────────┬────────────┘
       ▼                      ▼                      ▼
┌ backend-1 (B1) ┐   ┌ backend-2 (B2) ┐   ┌ backend-3 (B3) ┐   FastAPI replicas
│ 0.75 CPU, 4 sl.│   │ 0.45 CPU, 2 sl.│   │ 0.30 CPU, 2 sl.│   (same image, same code)
└───────┬────────┘   └───────┬────────┘   └───────┬────────┘
        └────────────────────┼────────────────────┘
                             ▼
             SQLite (WAL) on volume "sqlite_data"

loadgen container (127.0.0.1:8095): website workload generator driven by the Streamlit
dashboard; sends shopper API requests to the frontend, so they are scheduled like browser clicks.

Optional profile "monitoring": Prometheus (every 5 s: backend-1/2/3 /api/metrics,
gateway /gateway/metrics, loadgen /metrics, live coordinator) → Grafana (store, gateway +
website workload, live cluster dashboards)
```

Because Nginx serves both the website and the API from the same origin, the browser
never makes cross-origin requests — **no CORS configuration is needed**. The backend ports are
never published; the gateway (8090), loadgen (8095), Prometheus (9090) and Grafana (3000) bind to
`127.0.0.1` by default. Every host port and bind address is a `.env` setting (`HTTP_PORT`,
`GATEWAY_PORT`, `LOADGEN_PORT`, `PROMETHEUS_PORT`, `GRAFANA_PORT`, `*_BIND`). In the two-EC2 setup
8090/8095/9090 listen for the dashboard instance only, and Grafana can be published on 3001 for
your IP only ([docs/AWS_TWO_EC2.md](docs/AWS_TWO_EC2.md)). Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[docs/SCHEDULING.md](docs/SCHEDULING.md).

## Folder structure

```
cloudpulse-store/
├── frontend/                  React + Vite app, built and served by Nginx
│   ├── public/products/       24 local SVG product images (no external image services)
│   ├── src/
│   │   ├── components/        Navbar, Footer, ProductCard, ProductGrid, SearchBar, ...
│   │   ├── pages/             Home, Products, ProductDetails, Cart, Checkout,
│   │   │                      OrderConfirmation, About, Contact, NotFound
│   │   ├── context/           CartContext (cart state + localStorage)
│   │   ├── services/api.js    All API calls (Axios, base URL /api)
│   │   ├── hooks/, utils/     useFetch, formatting, validation
│   │   └── App.jsx, main.jsx, index.css
│   ├── Dockerfile             Multi-stage: Node build → Nginx
│   └── nginx.conf             SPA routing + /api reverse proxy (to the gateway)
├── scheduler-gateway/         Scheduling gateway: routes /api/* to backend-1/2/3 with the
│   ├── gateway/               CloudPulse algorithms (config, dispatcher, app)
│   ├── tests/                 24 pytest tests (scheduling, proxying, outage, crash trigger)
│   └── Dockerfile             built from the monorepo root (imports cloudpulse-scheduler/src)
├── loadgen/                   Website workload generator (FastAPI :8095) driven by the dashboard
│   ├── loadgen/               app (start/stop/status API, /metrics), engine (seeded plan)
│   └── tests/                 17 pytest tests
├── backend/                   FastAPI service (run as three replicas backend-1/2/3)
│   ├── app/
│   │   ├── api/               health, products, orders, contact, monitoring, chaos (failure demo) routers
│   │   ├── core/              config (env vars), metrics (Prometheus)
│   │   ├── database/          connection, models, seed (24 products)
│   │   ├── schemas/           Pydantic request/response models
│   │   ├── services/          product, order, contact business logic
│   │   └── main.py
│   ├── tests/                 pytest suite (38 tests)
│   ├── requirements.txt       Runtime dependencies
│   ├── requirements-dev.txt   + pytest, httpx
│   └── Dockerfile
├── monitoring/                Prometheus scrape config, Grafana datasource + dashboards (store, gateway, scheduler)
├── load-testing/              Locust scenarios, runner script, compare_algorithms.sh, summarisers
├── deployment/                aws/: EC2 setup/deploy scripts, host Nginx config for HTTPS, port map
├── docs/                      Architecture, API, local setup, AWS (single + two EC2), testing, scheduling
├── compose.yaml
├── compose.two-host.yaml      Two-EC2 overlay, switched on from .env (COMPOSE_FILE)
├── .env.example               Configuration template (placeholders only; real values in .env)
├── .gitignore
└── README.md
```

## Prerequisites

* **macOS:** Docker Desktop for Mac (Apple Silicon) — or OrbStack / Colima. Give it ~3-4 GB RAM.
* **Windows 10/11:** Docker Desktop for Windows with the WSL 2 backend (`winget install Docker.DockerDesktop`).
* Optional for development/testing: Python 3.11, Node.js 20.19+ (22 recommended), Git.
  Windows: `winget install Python.Python.3.11`, `winget install OpenJS.NodeJS.LTS`, `winget install Git.Git`.

## Local installation

```bash
cd cloudpulse-store
cp .env.example .env            # required (passwords live only in .env)
docker compose up --build -d
docker compose ps               # wait until backend-1/2/3, gateway and frontend are "healthy"
open http://localhost
```

Windows (PowerShell; translation table in the [root README](../README.md#windows-powershell)):

```powershell
cd cloudpulse-store
Copy-Item .env.example .env
docker compose up --build -d
docker compose ps
Start-Process http://localhost
```

If port 80 is busy on Windows (IIS / "World Wide Web Publishing Service"), set `HTTP_PORT=8080`
in `.env`, run `docker compose up -d` again and open <http://localhost:8080>. Any other busy port
is changed the same way (`GATEWAY_PORT`, `LOADGEN_PORT`, `PROMETHEUS_PORT`, `GRAFANA_PORT` in
`.env`); the URLs below assume the defaults.

Development without Docker (hot reload), tests and Colima setup:
see [docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md).

## Docker commands

The `docker compose` commands are identical on macOS, Linux and Windows PowerShell.

| Task | Command |
|---|---|
| Build and start | `docker compose up --build -d` |
| Stop (keep data) | `docker compose down` |
| Stop and **delete database** | `docker compose down -v` |
| Status / health | `docker compose ps` |
| Logs | `docker compose logs -f` / `docker compose logs -f gateway backend-1` |
| Restart a backend replica | `docker compose restart backend-2` |
| Simulate a replica failure | `docker compose kill backend-2` … `docker compose start backend-2` (watch `/gateway/events`), or the dashboard's *Real crash* / *Graceful outage* buttons |
| Change the start-up algorithm | Set `ALGORITHM=round_robin` in `.env`, then `docker compose up -d gateway` (or at runtime: `POST /gateway/algorithm`) |
| Container CPU/RAM | `docker stats` |
| Start with Prometheus + Grafana | `docker compose --profile monitoring up --build -d` (or `COMPOSE_PROFILES=monitoring` in `.env`) |
| Stop including monitoring | `docker compose --profile monitoring down` |

## Website URLs

| URL | Purpose |
|---|---|
| <http://localhost> | Website |
| <http://localhost:8090/gateway/stats> | Scheduling gateway statistics (JSON) |
| <http://localhost:8090/gateway/docs> | Scheduling gateway API (Swagger UI) |
| <http://localhost:8090/gateway/metrics> | Scheduling gateway Prometheus metrics |
| <http://localhost:8095/loadgen/status> | Website workload generator status (driven from the Streamlit dashboard) |
| <http://localhost/api/docs> | API documentation (Swagger UI) |
| <http://localhost/api/redoc> | API documentation (ReDoc) |
| <http://localhost/api/health> | Health check |
| <http://localhost/api/ready> | Readiness check (database) |
| <http://localhost/api/metrics> | Prometheus metrics (of whichever replica the gateway picks) |
| <http://localhost/api/stats> | JSON statistics |
| <http://localhost/nginx-health> | Nginx liveness |
| <http://localhost:9090> | Prometheus (monitoring profile only) |
| <http://localhost:3000> | Grafana (monitoring profile only; login from `GRAFANA_ADMIN_USER` / `GRAFANA_ADMIN_PASSWORD` in `.env`) |

On AWS (EC2 #1) the website is `http://<EC2-1-public-IP>/` and Grafana
`http://<EC2-1-public-IP>:3001`; the gateway, loadgen and Prometheus stay private. Full map:
[deployment/aws/README.md](deployment/aws/README.md#port-map-local-docker-vs-aws).

## API endpoint summary

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Status, service name, timestamp |
| GET | `/api/ready` | App + database readiness (503 if not ready) |
| GET | `/api/products` | All products; optional `category`, `q`, `sort`, `page`, `page_size` |
| GET | `/api/products/{product_id}` | Product details (404 if unknown) |
| GET | `/api/products/search?q=` | Case-insensitive search |
| GET | `/api/categories` | Categories with product counts |
| POST | `/api/orders` | Create demonstration order (stock checked, transactional) |
| GET | `/api/orders/{order_id}` | Order details |
| GET | `/api/orders` | Recent orders |
| POST | `/api/contact` | Validate and store contact message |
| GET | `/api/metrics` | Prometheus metrics |
| GET | `/api/stats` | Request/product/order/contact totals and uptime |

Full request/response examples: [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md).

## Database

SQLite file `/app/data/cloudpulse.db` inside the backend container, stored on the
Docker named volume `sqlite_data`, so it survives restarts and rebuilds.

| Table | Columns |
|---|---|
| `products` | id, name, description, price, category, image_path, stock_quantity, created_at |
| `orders` | id, customer_name, email, address, total_amount, status, created_at |
| `order_items` | id, order_id → orders, product_id → products, quantity, unit_price |
| `contact_messages` | id, name, email, subject, message, created_at |

* Tables are created automatically at startup.
* **24 demo products** in 6 categories are seeded only if the table is empty (no duplicates on restart).
* Orders run in one transaction with an atomic stock check (`409` on insufficient stock,
  `404` on unknown product, full rollback on any error).
* Switch to PostgreSQL later by changing `DATABASE_URL` and adding a driver — no code changes.
* Reset everything: `docker compose down -v && docker compose up -d`.

## Monitoring

The backend records, for every request, using route templates as labels
(e.g. `/api/products/{product_id}`) to keep cardinality low:

| Metric | Meaning |
|---|---|
| `cloudpulse_http_requests_total` | Request count by method, endpoint, status |
| `cloudpulse_http_request_duration_seconds` | Latency histogram by method, endpoint |
| `cloudpulse_http_errors_total` | Responses with status ≥ 400 |
| `cloudpulse_http_requests_in_progress` | Active requests |
| `cloudpulse_app_uptime_seconds` | Process uptime |
| `cloudpulse_orders_created_total`, `cloudpulse_contact_messages_total` | Business events |
| `process_*` | Backend CPU time, memory, open files (from prometheus_client) |

Monitoring tools can poll `/api/health`, `/api/ready`, `/api/stats` and scrape `/api/metrics`.
The optional `monitoring` profile starts Prometheus and Grafana with three provisioned dashboards:
*Application Overview* (requests/s, error rate, p50/p95/p99 latency, in-flight requests, orders
per minute), *Request Scheduling Gateway* (per-replica share, queue wait, health, plus the
*Website workload* row) and *Live Cluster* (scheduler workers). No endpoint exposes secrets or
configuration. Details: [monitoring/](monitoring/README.md).

On a public server you may restrict `/api/metrics` to your monitoring server's IP —
see the commented example in `frontend/nginx.conf`.

## Load testing

Four Locust scenarios in [`load-testing/`](load-testing/README.md):
`BrowsingUser`, `SearchUser`, `OrderUser`, `MixedWorkloadUser`.

```bash
cd load-testing
python3.11 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
locust -f locustfile.py --host http://localhost             # web UI at http://localhost:8089
./run_scenarios.sh http://localhost 20 5 1m                 # all scenarios headless + summary table
```

Results (RPS, average, median, p95, failure %, total requests) are read from Locust's
own CSV output. Record only numbers from your own runs.

## AWS deployment

**Successfully deployed and running on AWS** on **two EC2 instances** — this store (with the monitoring
profile) on EC2 #1, the Streamlit dashboard + live scheduler cluster on EC2 #2 — both cloned from
GitHub and configured **only through `.env`** (IPs and passwords are never committed). Step by
step: [docs/AWS_TWO_EC2.md](docs/AWS_TWO_EC2.md).

```bash
ssh -i ~/.ssh/cloudpulse-key.pem ubuntu@<EC2-1-public-IP>
git clone https://github.com/mohana9985/CloudPulse.git cloudpulse
cd cloudpulse/cloudpulse-store
bash deployment/aws/ec2-setup.sh       # installs Docker; then log out and back in
cp .env.example .env && chmod 600 .env && nano .env   # two EC2s: uncomment the Two-EC2 block
bash deployment/aws/deploy.sh          # git pull, build, start, health check, print URLs
```

From Windows the `ssh` line is the same in PowerShell, with the key at
`$HOME\.ssh\cloudpulse-key.pem` (protect it once with
`icacls $HOME\.ssh\cloudpulse-key.pem /inheritance:r /grant:r "$($env:USERNAME):R"`). Everything
after `ssh` runs on the Ubuntu instance, so it is the same for every computer.

`deploy.sh` pulls at the repository root (works in the monorepo), replaces the placeholder Grafana
password with a random one, and stops if the two-EC2 block is on but `SCHEDULER_HOST` is still the
placeholder. To update: push from your computer, then re-run `deploy.sh` on the instance.

Grafana without a terminal: in EC2 #1 `.env` set `GRAFANA_BIND=0.0.0.0` and `GRAFANA_PORT=3001`,
run `docker compose up -d grafana`, and allow TCP 3001 from **My IP** only in the security group;
then open `http://<EC2-1-public-IP>:3001`.

Security group: SSH 22 from **your IP only**, HTTP 80 (and HTTPS 443) from anywhere; in the
two-EC2 setup also 8090/8095/9090 from the dashboard instance's security group only, and 3001
(Grafana) from your IP only. Backend and Prometheus ports are never public. Single instance, HTTPS with Let's Encrypt and cost
advice: [docs/AWS_DEPLOYMENT.md](docs/AWS_DEPLOYMENT.md).

> **Cost warning:** running EC2 instances, their EBS disks and any Elastic IP are billed.
> Stop the instances when not in use and terminate them when the project is finished.
> Free Tier eligibility is not assumed.

## Testing

```bash
cd backend
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -v                               # 38 tests, temporary database
cd ../frontend && npm ci && npm run build
```

Windows (PowerShell):

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -v       # 38 tests, temporary database
cd ..\frontend; npm ci; npm run build
```

System checks (endpoints, browser flow, persistence after restart, metrics):
[docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md).

## Troubleshooting

| Problem | Solution |
|---|---|
| `Cannot connect to the Docker daemon` | Start Docker Desktop (or `colima start` on macOS) |
| `required variable GRAFANA_ADMIN_PASSWORD is missing a value` | No `.env`: `cp .env.example .env` (set the password there) |
| `required variable SCHEDULER_HOST is missing a value` | `.env` enables the two-EC2 overlay (`COMPOSE_FILE`) without `SCHEDULER_HOST`; set it or comment the block out |
| `port is already allocated` / port 80 busy | Set `HTTP_PORT=8080` in `.env`, open <http://localhost:8080> (other ports: `GATEWAY_PORT`, `LOADGEN_PORT`, `PROMETHEUS_PORT`, `GRAFANA_PORT`) |
| Grafana on AWS does not open | EC2 #1 `.env` needs `GRAFANA_BIND=0.0.0.0` + `GRAFANA_PORT=3001`, then `docker compose up -d grafana`; security group TCP 3001 from your current IP; the public IP changes after a stop/start |
| Website loads but shows "Cannot reach the server" | Backend or gateway unhealthy: `docker compose ps`, `docker compose logs gateway backend-1` |
| `502 Bad Gateway` right after start | Backend still starting; wait for `(healthy)` |
| Changes not visible | Rebuild: `docker compose up --build -d`; hard-refresh the browser |
| Products show "Out of stock" after many load tests | Expected; reset with `docker compose down -v && docker compose up -d` |
| Slow first build on 8 GB Mac | Close other apps; give Docker 3-4 GB RAM; later builds use the cache |
| `npm run dev` API errors | Backend must run on port 8000 (`uvicorn app.main:app --reload --port 8000`) |

## Limitations

* Demonstration only: no payments, user accounts, authentication or admin interface.
* SQLite allows one writer at a time; heavy concurrent ordering queues writes (fine for this project, a limit worth measuring).
* One Uvicorn worker per container (keeps metrics exact; limits CPU parallelism).
* `total_api_requests` in `/api/stats` resets when the backend restarts (database totals do not).
* Product images are simple local SVG placeholders.
* HTTPS requires your own domain.

## Future improvements

* PostgreSQL (e.g. Amazon RDS) for concurrent writes; Prometheus multiprocess mode with several workers.
* Horizontal scaling across instances behind an Application Load Balancer / Auto Scaling group (today the three replicas share one host).
* CI pipeline (GitHub Actions) running tests and building images; images pushed to Amazon ECR.
* Structured JSON logs and log shipping (CloudWatch Logs).
* Simple admin page to restock products between load tests.

## License

MIT — see the repository [LICENSE](../LICENSE).
