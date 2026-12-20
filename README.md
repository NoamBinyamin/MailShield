# MailShield

**Scans an email for phishing signs and explains what it found.**

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?logo=flask&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-232F3E?logo=amazonwebservices&logoColor=white)
![Terraform](https://img.shields.io/badge/Terraform-7B42BC?logo=terraform&logoColor=white)

Upload an `.eml`, `.txt` or `.html` email and get a risk level (Low, Medium or
High) with the evidence behind it: the exact link, sender or attachment that
looks suspicious. Every scan is saved to a history list.

<img width="1650" height="815" alt="MailShield main page" src="https://github.com/user-attachments/assets/f2d5cb44-9546-43cd-b983-1a69fccfa2bb" />

## Highlights

- **Explains every verdict.** 8 checks in 4 groups (links, sender, content,
  attachments). Each finding shows what triggered it, and the overall risk is
  the most serious finding.
- **Keeps running when a server fails.** 2 servers in 2 availability zones
  behind a load balancer. A failed server is replaced automatically.
- **Infrastructure as code.** The whole AWS environment is built with Terraform.
- **No secrets in the code.** Servers use an IAM role, the database password is
  stored encrypted, and the database has no public address.
- **Monitored.** A CloudWatch dashboard, JSON logs and email alerts.

## What it checks

![Four groups, eight checks](docs/images/slide-checks.png)

<img width="1161" height="892" alt="Scan result" src="https://github.com/user-attachments/assets/eaf9764d-4f4b-4883-bf38-1e86c93a9a70" />

### How the URL checks work

The parser collects every link in the email, from HTML `<a href>` tags and from
plain text. Each link is parsed once with `urllib.parse.urlsplit`. Links that
are not `http`/`https`, or can't be parsed, are skipped.

| Check | What it does | Flagged example | Risk |
|---|---|---|---|
| **IP Address** | Tries to read the host as an IP address (Python `ipaddress`, IPv4 and IPv6). An IP hides who owns the site. | `http://185.23.44.10/login` | Medium |
| **HTTP** | Flags links with the `http` scheme: the connection is not encrypted. | `http://shop-deals.com/cart` | Low |
| **Display Mismatch** | HTML links only. If the visible text looks like an address, compares its host with the host the link really opens. Text like "Click here" is not compared. | Shows `www.paypal.com`, opens `paypal-verify.net/login` | High |
| **Domain Similarity** | Takes the registered domain (`tldextract`: `login.paypa1.com` → `paypa1.com`) and measures its **Levenshtein distance** (the number of single-letter edits) to about 25 well-known domains. Exactly 1 edit is flagged; 0 is the real domain. | `paypa1.com` is 1 edit from `paypal.com` | High |

The threshold stays at 1 edit to avoid false alarms. For the same reason,
short or common-word domains are left out of the list: `gmail.com` would flag
the real `email.com`, and `ebay.com` would flag `bay.com`.

## App architecture

How one email moves through the code, from upload to the result page.

![App architecture](docs/images/slide-app-architecture.png)

## Cloud architecture on AWS

![Cloud architecture](docs/images/slide-cloud-architecture.png)

The Terraform code is split in two, so the slow parts are built only once:

| Folder | What it builds | Lifetime |
|---|---|---|
| `infra/foundation` | Network, database, budget | Created once, stays up |
| `infra/app` | Servers, load balancer, monitoring | Created and destroyed for each demo |

### Resilience: what happens when a server fails

The load balancer and the 2 servers run in two availability zones (separate
data centers). When one server fails, the other keeps serving users while the
failed one is replaced, with no one stepping in.

| When | What happens | Setting |
|---|---|---|
| 0 s | A server stops answering `GET /health` | |
| ~30 s | The load balancer sees 2 failed checks in a row and sends all traffic to the other server. Requests already running get 30 s to finish. | Check every `15` s, `unhealthy_threshold = 2`, `deregistration_delay = 30` |
| Right after | The Auto Scaling Group terminates the server and launches a new one | `health_check_type = "ELB"`, `min = max = 2` |
| ~2 min | Email alert: fewer than 2 healthy servers | Alarm on `HealthyHostCount < 2` for 2 minutes |
| A few min | The new server installs itself from S3. After 2 successful checks it gets traffic again, and an "OK" email is sent. | `health_check_grace_period = 300`, `healthy_threshold = 2` |

Why it is set up this way:
- **The health check is `/health`, not `/health/db`.** Replacing servers won't
  fix a database outage, so a database problem must not mark servers as broken.
- **The 300 s grace period** lets a new server finish installing before its
  health checks count, so it isn't replaced while still starting.
- **If a whole zone fails,** the load balancer and server in the other zone keep
  working, and the replacement starts in the zone that still works.

> [!NOTE]
> **Known limit:** the database runs in one zone (Single-AZ) to keep costs low.
> In production I would turn on Multi-AZ, which keeps a standby copy in the
> second zone.

## Security

- **Layered network access.** Only the load balancer is reachable from the
  internet. The servers accept traffic only from it, and the database only from
  the servers.
- **No SSH and no stored keys.** Servers get temporary credentials from an IAM
  role. Admin access goes through SSM Session Manager.
- **Secrets stay out of the code.** Terraform generates the database password
  and stores it encrypted in Parameter Store.
- **Encrypted at rest**, and the app runs as a non-root user.
- Secrets and Terraform state files are never committed to Git.

## Monitoring

| What | Details |
|---|---|
| **Dashboard** `mailshield` | Healthy servers, requests, HTTP status codes, CPU and memory |
| **Logs** | `/mailshield/app` (app activity, JSON) and `/mailshield/setup` (server installation) |
| **Email alerts** | Fewer than 2 healthy servers, 5+ server errors (5xx) in 5 minutes, spending near the budget |

<img width="2536" height="1016" alt="CloudWatch dashboard" src="https://github.com/user-attachments/assets/6af93da0-0178-4364-8193-fee282bd92f5" />

## Run locally

```
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. Locally, history is saved to a SQLite file.

To scan emails straight from Gmail, download an OAuth client file from Google
Cloud Console and save it as `credentials.json` next to `app.py`. Access is
read-only.

## Deploy to AWS

Requires Terraform and the AWS CLI. In both `infra` folders, copy
`terraform.tfvars.example` to `terraform.tfvars` and set your email.

```
# 1. Network and database (once; RDS takes ~10 minutes)
cd infra/foundation
terraform init
terraform apply

# 2. Package the app (from the project root)
git archive --format=tar.gz -o infra/app/app.tar.gz HEAD -- . ":(exclude)infra"

# 3. Servers, load balancer and monitoring
cd infra/app
terraform init
terraform apply
```

Open the `app_url` that Terraform prints, and confirm the alert email from AWS.

## Project structure

```
app.py               Flask web app: upload, Gmail, history
main.py              Scan engine: parse → analyze → score
email_parser.py      Turns a raw email into EmailData
analyzers/           The 8 checks, in 4 analyzers
domain_utils.py      Registered domain and look-alike detection
risk_engine.py       Severity per finding and overall risk
history_manager.py   Scan history: SQLite locally, PostgreSQL on AWS
gmail_client.py      Reads emails from Gmail (read-only)
logger.py            JSON logs
infra/foundation/    Terraform: network, database, budget
infra/app/           Terraform: servers, load balancer, monitoring
```
