# MailShield

A web app that scans an email for phishing signs and explains what it found.
Upload an `.eml`, `.txt` or `.html` email and get a risk level (Low, Medium
or High) with the evidence behind it. Every scan is saved to a history list.

**Built with:** Python and Flask, deployed on AWS with Terraform.

<img width="1650" height="815" alt="mainpng" src="https://github.com/user-attachments/assets/f2d5cb44-9546-43cd-b983-1a69fccfa2bb" />

**Contents:**
[What it checks](#what-it-checks) ·
[How the URL checks work](#how-the-url-checks-work) ·
[App architecture](#app-architecture) ·
[Cloud architecture](#cloud-architecture-on-aws) ·
[Resilience](#resilience-what-happens-when-a-server-fails) ·
[Run locally](#run-locally) ·
[Deploy to AWS](#deploy-to-aws) ·
[Monitoring](#monitoring) ·
[Security](#security)

## What it checks

Each threat found in phishing research is mapped to one check. The checks fall
into four groups: links, sender, content and attachments.

![Four groups, eight checks](docs/images/slide-checks.png)

The overall risk level is the level of the most serious finding, so one
serious sign is enough to mark an email as High.

<img width="1161" height="892" alt="mail scan" src="https://github.com/user-attachments/assets/eaf9764d-4f4b-4883-bf38-1e86c93a9a70" />

## How the URL checks work

The parser collects every link in the email, from HTML `<a href>` tags and from
plain text. Each link is parsed once (`urllib.parse.urlsplit`). Links that are
not `http`/`https`, or that can't be parsed, are skipped.

| Check | What it does | Example that is flagged | Risk |
|---|---|---|---|
| **IP Address** | Tries to read the link's host as an IP address (Python `ipaddress`, IPv4 and IPv6). If it is one, the link hides who owns the site. | `http://185.23.44.10/login` | Medium |
| **HTTP** | Flags links whose scheme is `http`, meaning the connection is not encrypted. | `http://shop-deals.com/cart` | Low |
| **Display Mismatch** | Only for HTML links. If the visible text of the link looks like an address, it extracts the host from it and compares it with the host the link really opens. Text like "Click here" is not compared. | Text shows `www.paypal.com`, link opens `https://paypal-verify.net/login` | High |
| **Domain Similarity** | Takes the registered domain of the host (`tldextract`, so `login.paypa1.com` becomes `paypa1.com`). Then it measures the **Levenshtein distance**, the number of single-letter edits between two strings, to a list of about 25 well-known domains (banks, PayPal, Microsoft, Amazon and others). A distance of exactly 1 is flagged. A distance of 0 is the real domain. | `paypa1.com` is 1 edit from `paypal.com` (`l` → `1`) | High |

The threshold is kept at 1 edit to avoid false alarms. For the same reason,
short or common-word domains are left out of the list: `gmail.com` would flag
the real `email.com`, and `ebay.com` would flag `bay.com`.

## App architecture

How one email moves through the code, from upload to the result page.

![App architecture](docs/images/slide-app-architecture.png)

## Cloud architecture on AWS

![Cloud architecture](docs/images/slide-cloud-architecture.png)

The infrastructure is split into two Terraform folders:
- **`infra/foundation`**: network, database and budget. Created once and stays up.
- **`infra/app`**: servers, load balancer and monitoring. Created and destroyed for each demo.

### Resilience: what happens when a server fails

There are 2 servers, one in each availability zone (two separate data
centers). The load balancer also runs in both zones. So when one server fails,
the other keeps serving users while the failed one is replaced automatically.

| When | What happens | The setting behind it |
|---|---|---|
| 0 s | A server stops answering `GET /health` | |
| ~30 s | The load balancer sees 2 failed checks in a row and stops sending traffic to it. All users now go to the other server. | Health check every `15` s, `unhealthy_threshold = 2` |
| | Requests already running on the failed server get time to finish | `deregistration_delay = 30` |
| right after | The Auto Scaling Group sees the load balancer's verdict, terminates the server and launches a new one | `health_check_type = "ELB"`, `min = max = 2` |
| ~2 min | An email alert: fewer than 2 healthy servers | Alarm on `HealthyHostCount < 2` for 2 minutes |
| a few min | The new server downloads the code from S3 and starts. After 2 successful checks it gets traffic again, and an "OK" email is sent. | `health_check_grace_period = 300`, `healthy_threshold = 2` |

A few choices that make this work:
- **The health check is `/health`, not `/health/db`.** If the database is down,
  replacing servers won't fix it. So a database problem must not mark healthy
  servers as broken.
- **The grace period (300 s)** gives a new server time to install itself before
  its health checks count, so it is not replaced while it is still starting.
- **A whole zone failing:** the load balancer and the server in the other zone
  keep working, and the Auto Scaling Group starts the replacement in the
  zone that still works.
- **Known limit:** the database runs in one zone (Single-AZ) to keep costs low.
  In production I would turn on Multi-AZ, which keeps a standby copy in the
  second zone.

## Run locally

```
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000. Locally, history is saved to a SQLite file.

## Deploy to AWS

Requires Terraform and the AWS CLI. In both folders, copy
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

## Monitoring

| What | Details |
|---|---|
| **Dashboard** `mailshield` | Healthy servers, requests, HTTP status codes, CPU and memory |
| **Logs** | `/mailshield/app` (app activity, JSON) and `/mailshield/setup` (server installation) |
| **Email alerts** | Fewer than 2 healthy servers, 5 or more server errors (5xx) in 5 minutes, spending near the budget |

<img width="2536" height="1016" alt="dashboard" src="https://github.com/user-attachments/assets/6af93da0-0178-4364-8193-fee282bd92f5" />

## Security

- Only the load balancer is reachable from the internet. The servers accept
  traffic only from it, and the database only from the servers.
- No SSH port and no stored keys. Servers use an IAM role with temporary credentials.
- The database password is generated by Terraform and stored encrypted, never in the code.
- Data is encrypted at rest, and the app runs as a non-root user.
- Secrets and Terraform state files are never committed to Git.
