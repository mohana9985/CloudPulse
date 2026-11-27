# Deployment

Files used to run CloudPulse Store on an **AWS EC2 Ubuntu** instance. The code reaches the
instance only through GitHub (`git clone` / `git pull` of the monorepo
<https://github.com/mohana9985/CloudPulse>); every IP, password and per-machine setting lives only in
`cloudpulse-store/.env` (created from the committed template `.env.example`, ignored by Git).

| Guide | When |
|---|---|
| [`../docs/AWS_TWO_EC2.md`](../docs/AWS_TWO_EC2.md) | **In use, running on AWS**: two instances — store (this folder) on EC2 #1 + dashboard/scheduler (`cloudpulse-scheduler`) on EC2 #2 |
| [`../docs/AWS_DEPLOYMENT.md`](../docs/AWS_DEPLOYMENT.md) | Single instance, plus details on SSH, HTTPS, costs, troubleshooting |
| [`aws/README.md`](aws/README.md) | The scripts in detail and the **port map** (local Docker vs AWS) |

| File | Run where | What it does |
|---|---|---|
| `aws/ec2-setup.sh` | On the EC2 instance, once | Installs Docker Engine + Compose plugin, enables log rotation, adds swap on small instances |
| `aws/deploy.sh` | On the EC2 instance, every deploy/update | `git pull` at the repository root, creates `.env` from `.env.example` if missing, replaces the placeholder Grafana password with a random one, checks the two-EC2 settings in `.env`, `docker compose up --build -d`, waits for `/api/ready`, prints URLs |
| `aws/nginx-site.conf` | Host Nginx, optional | Reverse proxy for HTTPS with a domain + Let's Encrypt certificate |
| [`aws/README.md`](aws/README.md) | — | Script details and the local-vs-AWS port map |

These scripts **never create AWS resources** and never spend money. You create the
EC2 instance yourself in the AWS console and stop/terminate it yourself. They take no IPs or
passwords as arguments; only `--no-pull` and `--monitoring` (same as `COMPOSE_PROFILES=monitoring`
in `.env`).

## Quick version

```bash
# On your computer (macOS/Linux; Windows PowerShell: ssh -i $HOME\.ssh\cloudpulse-key.pem ...)
ssh -i ~/.ssh/cloudpulse-key.pem ubuntu@<EC2-public-IP>

# On the instance (first time)
git clone https://github.com/mohana9985/CloudPulse.git cloudpulse
cd cloudpulse/cloudpulse-store
bash deployment/aws/ec2-setup.sh
exit                                                 # log out so the docker group applies

ssh -i ~/.ssh/cloudpulse-key.pem ubuntu@<EC2-public-IP>
cd cloudpulse/cloudpulse-store
cp .env.example .env && chmod 600 .env && nano .env  # two EC2s: uncomment the Two-EC2 block
bash deployment/aws/deploy.sh                        # pulls, builds, starts

# Every update later: push to GitHub from your computer, then on the instance
bash deployment/aws/deploy.sh
```

Then open `http://<EC2-public-IP>/`.

Windows: protect the downloaded key once with
`icacls $HOME\.ssh\cloudpulse-key.pem /inheritance:r /grant:r "$($env:USERNAME):R"` (the
equivalent of `chmod 400`); the `ssh` commands are otherwise identical in PowerShell.

## Ports

| Port | Open to | Why |
|---|---|---|
| 22 (SSH) | **Your IP only** (`x.x.x.x/32`) | Administration |
| 80 (HTTP) | `0.0.0.0/0` | Website + API + monitoring endpoints |
| 443 (HTTPS) | `0.0.0.0/0` | Only if you enable HTTPS |
| 3001 (Grafana) | **Your IP only** | Optional: Grafana in the browser without a terminal (`GRAFANA_BIND=0.0.0.0`, `GRAFANA_PORT=3001` in `.env`) |

Two-EC2 setup ([`../docs/AWS_TWO_EC2.md`](../docs/AWS_TWO_EC2.md)): additionally 8090 (gateway), 8095
(loadgen) and 9090 (Prometheus), with the **dashboard instance's security group** as the source —
never `0.0.0.0/0`.

Never open 8000 (backend) or 9090 (Prometheus) to the internet, and Grafana only to your own IP.
The backend is not published at all; Prometheus and Grafana bind to `127.0.0.1` unless `.env` sets
`PROMETHEUS_BIND` / `GRAFANA_BIND`. Every host port is a `.env` setting (`HTTP_PORT`,
`GATEWAY_PORT`, `LOADGEN_PORT`, `PROMETHEUS_PORT`, `GRAFANA_PORT`); the full map is in
[`aws/README.md`](aws/README.md#port-map-local-docker-vs-aws).

Grafana on AWS, no terminal: set `GRAFANA_BIND=0.0.0.0` and `GRAFANA_PORT=3001` in the instance's
`.env`, run `docker compose up -d grafana`, add the 3001 "My IP" rule, and open
`http://<EC2-public-IP>:3001`. To reach Prometheus (bound to `127.0.0.1`) from your computer, use
a plain SSH port forward; 9091 keeps it apart from a local Prometheus on 9090:

```bash
ssh -i ~/.ssh/cloudpulse-key.pem -N -L 9091:127.0.0.1:9090 ubuntu@<EC2-public-IP>   # then http://localhost:9091
```

The public IP changes on every stop/start unless an Elastic IP is attached; update your bookmarks
and the EC2 #2 `GRAFANA_PUBLIC_URL` then.
